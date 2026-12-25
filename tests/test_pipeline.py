"""End-to-end and unit tests for the Coffee CRM CSV-to-SQLite ETL pipeline."""

from __future__ import annotations

import csv
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from coffee_crm.extract import extract_customers_csv, extract_transactions_csv  # noqa: E402
from coffee_crm.pipeline import run_pipeline  # noqa: E402
from coffee_crm.schema import CUSTOMERS_HE_TO_EN, TRANSACTIONS_HE_TO_EN  # noqa: E402
from coffee_crm.transform import normalize_israeli_mobile, parse_date_to_iso  # noqa: E402


class CoffeeCrmPipelineTests(unittest.TestCase):
    def test_baseline_csv_headers_match_exact_hebrew_schema(self) -> None:
        customers = extract_customers_csv(PROJECT_ROOT / "data" / "raw" / "customers.csv")
        transactions = extract_transactions_csv(PROJECT_ROOT / "data" / "raw" / "transactions.csv")

        self.assertEqual(len(customers.rows), 5)
        self.assertEqual(set(customers.header_map.values()), set(CUSTOMERS_HE_TO_EN.values()))
        self.assertEqual(
            set(transactions.header_map.values()),
            set(TRANSACTIONS_HE_TO_EN.values()),
        )

    def test_date_and_phone_normalization(self) -> None:
        self.assertEqual(parse_date_to_iso("27/03/2026"), "2026-03-27")
        self.assertEqual(parse_date_to_iso("2026-12-25"), "2026-12-25")

        self.assertEqual(normalize_israeli_mobile("0523418901"), ("0523418901", "+972523418901"))
        self.assertEqual(normalize_israeli_mobile("052-341-8901"), ("0523418901", "+972523418901"))
        self.assertEqual(normalize_israeli_mobile("+972523418901"), ("0523418901", "+972523418901"))
        self.assertEqual(normalize_israeli_mobile("523418901"), ("0523418901", "+972523418901"))

    def test_end_to_end_pipeline_points_and_sms_targeting(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            db_path = tmp / "coffee_crm.db"
            out_csv = tmp / "sms_targets.csv"

            result = run_pipeline(
                db_path=db_path,
                output_csv=out_csv,
                as_of_date="2026-12-25",
            )

            self.assertEqual(result.customers_loaded, 5)
            self.assertEqual(result.transactions_loaded, 14)

            # Verify expected 3 SMS targets out of 5 baseline customers:
            # - 7154904001 (Noa): 38.5 pts, 33d inactive -> Win-Back VIP
            # - 7154904003 (Dana): 24.0 pts, 46d inactive -> Win-Back VIP
            # - 7154904002 (Omer): 18.0 pts (Canceled 40 ILS excluded!), 14d inactive -> Points Ready
            # Excluded:
            # - 7154904004 (Itai): visited 1d ago (too recent)
            # - 7154904005 (Maya): only 4.5 pts (below 15.0 threshold)
            target_cards = [t.card_number for t in result.targets]
            self.assertEqual(target_cards, ["7154904001", "7154904003", "7154904002"])

            by_card = {t.card_number: t for t in result.targets}
            self.assertAlmostEqual(by_card["7154904001"].available_points, 38.5)
            self.assertEqual(by_card["7154904001"].segment, "Win-Back VIP")

            # Omer has 3 completed sales (65+55+60=180 -> 18.0 pts) and 1 Canceled sale (40 -> 0 pts)
            self.assertAlmostEqual(by_card["7154904002"].available_points, 18.0)
            self.assertEqual(by_card["7154904002"].completed_orders, 3)
            self.assertEqual(by_card["7154904002"].segment, "Points Ready to Redeem")

            # Verify CSV output exists and preserves Hebrew text & leading zero phones
            with out_csv.open("r", encoding="utf-8-sig", newline="") as fh:
                exported_rows = list(csv.DictReader(fh))
            self.assertEqual(len(exported_rows), 3)
            self.assertTrue(exported_rows[0]["mobile_phone"].startswith("05"))
            self.assertIn("נקודות", exported_rows[0]["suggested_sms_he"])

            # Verify SQLite analytical views and idempotency on second run
            result_second = run_pipeline(
                db_path=db_path,
                output_csv=out_csv,
                as_of_date="2026-12-25",
            )
            self.assertEqual(result_second.run_id, 2)

            conn = sqlite3.connect(db_path)
            try:
                cust_count = conn.execute("SELECT COUNT(*) FROM dim_customers").fetchone()[0]
                tx_count = conn.execute("SELECT COUNT(*) FROM fact_transactions").fetchone()[0]
                canceled_pts = conn.execute(
                    "SELECT SUM(points_earned) FROM fact_transactions WHERE status = 'Canceled'"
                ).fetchone()[0]
            finally:
                conn.close()

            self.assertEqual(cust_count, 5)
            self.assertEqual(tx_count, 14)
            self.assertEqual(canceled_pts, 0.0)

    def test_missing_hebrew_column_raises_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_csv = Path(tmpdir) / "bad_customers.csv"
            bad_csv.write_text("מס פנימי,שם\n1,בדיקה\n", encoding="utf-8-sig")

            with self.assertRaises(ValueError) as ctx:
                extract_customers_csv(bad_csv)
            self.assertIn("Missing required Hebrew CSV columns", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
