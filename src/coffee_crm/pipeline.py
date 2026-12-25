"""End-to-end Coffee CRM ETL pipeline and CLI entrypoint."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from .config import CrmConfig, load_config
from .extract import extract_customers_csv, extract_transactions_csv
from .load import (
    PROJECT_ROOT,
    connect_db,
    finish_etl_run,
    initialize_database,
    load_raw_staging,
    start_etl_run,
    upsert_customers,
    upsert_transactions,
)
from .targeting import SmsTarget, export_sms_targets_csv, generate_sms_targets
from .transform import transform_customers, transform_transactions


@dataclass(frozen=True)
class PipelineResult:
    run_id: int
    as_of_date: str
    db_path: Path
    output_csv_path: Path
    customers_raw_count: int
    transactions_raw_count: int
    customers_loaded: int
    transactions_loaded: int
    targets: list[SmsTarget]


def run_pipeline(
    customers_csv: Path | str = PROJECT_ROOT / "data" / "raw" / "customers.csv",
    transactions_csv: Path | str = PROJECT_ROOT / "data" / "raw" / "transactions.csv",
    db_path: Path | str = PROJECT_ROOT / "data" / "db" / "coffee_crm.db",
    output_csv: Path | str = PROJECT_ROOT / "data" / "output" / "sms_targets.csv",
    config_path: Path | str | None = PROJECT_ROOT / "config" / "crm_config.json",
    as_of_date: str | None = None,
    min_points: float | None = None,
    min_days: int | None = None,
) -> PipelineResult:
    """Execute full Extract -> Transform -> Load -> SQL SMS Targeting pipeline."""
    customers_path = Path(customers_csv)
    transactions_path = Path(transactions_csv)
    sqlite_path = Path(db_path)
    out_csv_path = Path(output_csv)
    effective_as_of = as_of_date or date.today().isoformat()

    config: CrmConfig = load_config(config_path)
    if min_points is not None or min_days is not None:
        sms_cfg = config.sms_targeting
        config = replace(
            config,
            sms_targeting=replace(
                sms_cfg,
                min_available_points=(
                    min_points if min_points is not None else sms_cfg.min_available_points
                ),
                min_days_since_last_visit=(
                    min_days if min_days is not None else sms_cfg.min_days_since_last_visit
                ),
            ),
        )

    # 1. EXTRACT
    extracted_customers = extract_customers_csv(customers_path)
    extracted_transactions = extract_transactions_csv(transactions_path)

    # 2. TRANSFORM (Hebrew -> English, clean, dedup, compute loyalty points)
    cleaned_customers = transform_customers(extracted_customers)
    cleaned_transactions = transform_transactions(extracted_transactions, config.loyalty)

    # 3. LOAD & TARGETING (SQLite)
    conn = connect_db(sqlite_path)
    run_id = -1
    try:
        initialize_database(conn)
        run_id = start_etl_run(conn, customers_path, transactions_path, effective_as_of)

        load_raw_staging(conn, run_id, "stg_customers_raw", extracted_customers.rows)
        load_raw_staging(conn, run_id, "stg_transactions_raw", extracted_transactions.rows)

        customers_loaded = upsert_customers(conn, cleaned_customers)
        transactions_loaded = upsert_transactions(conn, cleaned_transactions)

        targets = generate_sms_targets(conn, run_id, effective_as_of, config)
        exported_path = export_sms_targets_csv(targets, out_csv_path)

        finish_etl_run(
            conn,
            run_id,
            customers_raw_count=len(extracted_customers.rows),
            transactions_raw_count=len(extracted_transactions.rows),
            customers_loaded=customers_loaded,
            transactions_loaded=transactions_loaded,
            sms_targets_generated=len(targets),
            status="success",
        )
    except Exception:
        if run_id != -1:
            finish_etl_run(
                conn,
                run_id,
                customers_raw_count=len(extracted_customers.rows),
                transactions_raw_count=len(extracted_transactions.rows),
                customers_loaded=0,
                transactions_loaded=0,
                sms_targets_generated=0,
                status="failed",
            )
        raise
    finally:
        conn.close()

    return PipelineResult(
        run_id=run_id,
        as_of_date=effective_as_of,
        db_path=sqlite_path,
        output_csv_path=exported_path,
        customers_raw_count=len(extracted_customers.rows),
        transactions_raw_count=len(extracted_transactions.rows),
        customers_loaded=customers_loaded,
        transactions_loaded=transactions_loaded,
        targets=targets,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Coffee CRM: CSV-to-SQLite ETL & SMS Loyalty Points Targeting Pipeline"
    )
    parser.add_argument(
        "--customers",
        default=str(PROJECT_ROOT / "data" / "raw" / "customers.csv"),
        help="Path to raw customers CSV (Hebrew headers)",
    )
    parser.add_argument(
        "--transactions",
        default=str(PROJECT_ROOT / "data" / "raw" / "transactions.csv"),
        help="Path to raw transactions CSV (Hebrew headers)",
    )
    parser.add_argument(
        "--db",
        default=str(PROJECT_ROOT / "data" / "db" / "coffee_crm.db"),
        help="Path to target SQLite database file",
    )
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "data" / "output" / "sms_targets.csv"),
        help="Path to output SMS targets CSV file",
    )
    parser.add_argument(
        "--config",
        default=str(PROJECT_ROOT / "config" / "crm_config.json"),
        help="Path to CRM JSON configuration file",
    )
    parser.add_argument(
        "--as-of",
        dest="as_of_date",
        default=None,
        help="Reference date YYYY-MM-DD for inactivity calculation (default: today)",
    )
    parser.add_argument(
        "--min-points",
        type=float,
        default=None,
        help="Override minimum available points required for SMS targeting",
    )
    parser.add_argument(
        "--min-days",
        type=int,
        default=None,
        help="Override minimum days since last visit for SMS targeting",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = run_pipeline(
        customers_csv=args.customers,
        transactions_csv=args.transactions,
        db_path=args.db,
        output_csv=args.output,
        config_path=args.config,
        as_of_date=args.as_of_date,
        min_points=args.min_points,
        min_days=args.min_days,
    )

    print("=== Coffee CRM ETL Run Summary ===")
    print(f"Run ID:              {result.run_id}")
    print(f"As-of Date:          {result.as_of_date}")
    print(f"Customers loaded:    {result.customers_loaded} (raw rows: {result.customers_raw_count})")
    print(
        f"Transactions loaded: {result.transactions_loaded} "
        f"(raw rows: {result.transactions_raw_count})"
    )
    print(f"SQLite Database:     {result.db_path}")
    print(f"SMS Targets CSV:     {result.output_csv_path}")
    print(f"Suggested SMS count: {len(result.targets)}")

    if result.targets:
        print("\n--- Suggested SMS Targets ---")
        for idx, t in enumerate(result.targets, start=1):
            print(
                f"{idx}. [{t.segment}] Card {t.card_number} | {t.mobile_phone} | "
                f"Points: {t.available_points:.1f} (ILS {t.points_value_ils:.1f}) | "
                f"Inactive: {t.days_since_last_visit}d | Score: {t.priority_score:.1f}"
            )
    else:
        print("\nNo customers met the SMS targeting criteria for this run.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
