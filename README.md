# Coffee CRM — CSV-to-SQLite ETL & SMS Loyalty Targeting Pipeline

A lightweight, zero-dependency Python + SQLite ETL pipeline designed for coffee shop loyalty clubs. It ingests raw Hebrew POS/CRM CSV exports (matching the exact exported table headers), transforms and loads them into a clean English relational SQLite warehouse, computes each member's available points balance, and recommends high-priority customers to message via SMS to drive repeat visits and increase sales.

---

## Architecture

```text
data/raw/customers.csv     (Hebrew headers) ──┐
                                              ├──► Extract (UTF-8-SIG / CP1255, header validation)
data/raw/transactions.csv  (Hebrew headers) ──┘          │
                                                         ▼
                                               Transform (Hebrew → English mapping,
                                               DD/MM/YYYY → ISO dates, 05X → +972 E.164,
                                               deduplication, Canceled exclusion, points calc)
                                                         │
                                                         ▼
                                               Load → SQLite Warehouse (data/db/coffee_crm.db)
                                                 • stg_customers_raw / stg_transactions_raw
                                                 • dim_customers / fact_transactions
                                                 • v_customer_loyalty_summary / v_branch_performance
                                                 • sms_target_recommendations / etl_runs
                                                         │
                                                         ▼
                                               Export → data/output/sms_targets.csv
                                                 (Prioritized SMS list with personalized Hebrew & English copy)
```

---

## Source CSV Schemas (Hebrew → English Mapping)

### 1. Customers (`data/raw/customers.csv`)

| Exact Hebrew Header | English Warehouse Column | Notes |
| --- | --- | --- |
| `מס פנימי` | `internal_id` | Internal member ID |
| `ת.הצטרפות` | `join_date` | Parsed from `DD/MM/YYYY` → `YYYY-MM-DD` |
| `שם` | `customer_name` | Member full name |
| `סניף` | `branch` | Registration branch |
| `כרטיס` | `card_number` | **Primary key** & join key to transactions |
| `ת.ז` | `national_id` | Stored as text to preserve leading zeros |
| `קבוצה` | `customer_group` | Loyalty club group |
| `טלפון נייד` | `mobile_phone` / `mobile_phone_e164` | Normalized to `05XXXXXXXX` & `+9725XXXXXXXX` |
| `אימייל` | `email` | Lowercased email address |

### 2. Transactions (`data/raw/transactions.csv`)

| Exact Hebrew Header | English Warehouse Column | Notes |
| --- | --- | --- |
| `סניף` | `branch` | Branch where sale occurred |
| `עמדה` | `pos_station` | POS terminal number |
| `מספר עסקה סימפלי` | `simply_transaction_id` | **Primary key** (deduplication key) |
| `מספר עסקה` | `transaction_id` | POS transaction number |
| `סטטוס` | `status` | Only `Complete` earns points (`Canceled` excluded) |
| `תאריך` | `transaction_date` | Parsed from `DD/MM/YYYY` → `YYYY-MM-DD` |
| `שעה` | `transaction_time` | Combined into `transaction_ts` |
| `שם חבר` | `member_name` | Member name on receipt |
| `כרטיס` | `card_number` | Join key to `dim_customers.card_number` |
| `טלפון נייד` | `mobile_phone` | Member phone on receipt |
| `קבוצה` | `customer_group` | Loyalty club group |
| `סוג עסקה` | `transaction_type` | e.g., `Sale_Tran` (earns points), `Redeem_Tran` (redeems) |
| `קופאי` | `cashier` | Cashier login ID |
| `סה"כ` | `total_amount` | Transaction amount (ILS) |
| `סה"כ פריטים` | `total_items` | Number of items in basket |
| `גיל` | `age` | Member age |
| `מין` | `gender` | Member gender |

---

## Loyalty & SMS Targeting Logic

Rules are configured in [`config/crm_config.json`](config/crm_config.json):

- **Points Earning**: `Complete` `Sale_Tran` transactions earn `points_per_shekel` (default `0.10`, i.e., 10% cashback in points where `1 point = ₪1`). `Canceled` transactions earn `0` points.
- **SMS Eligibility**:
  1. Valid Israeli mobile phone (`+9725XXXXXXXX`).
  2. `available_points >= 15.0` (meaningful balance worth coming back for).
  3. `days_since_last_visit >= 7` (avoids spamming customers who just visited).
- **Segments & Priority Score**:
  - `Win-Back VIP`: `available_points >= 20` and inactive `21+` days.
  - `Points Ready to Redeem`: `available_points >= 15` and inactive `7+` days.
  - Ranked by `priority_score` combining points balance, inactivity duration, and repeat order history.

---

## Quick Start

Requires **Python 3.10+** (standard library only — no external packages required).

```bash
# Run the full ETL & SMS targeting pipeline on the baseline 5-customer CSVs
python scripts/run_etl.py --as-of 2026-12-25
```

Custom input files or thresholds:

```bash
python scripts/run_etl.py \
  --customers path/to/customers_export.csv \
  --transactions path/to/transactions_export.csv \
  --min-points 15 \
  --min-days 7
```

Run the test suite:

```bash
python -m unittest discover -s tests -v
```

---

## Project Structure

```text
Coffee-CRM/
├── config/crm_config.json         # Loyalty & SMS targeting thresholds and templates
├── data/
│   ├── raw/
│   │   ├── customers.csv          # Baseline 5 synthetic customers (exact Hebrew headers)
│   │   └── transactions.csv       # Baseline transactions for all 5 customers (exact Hebrew headers)
│   ├── db/                        # Generated SQLite database (coffee_crm.db)
│   └── output/                    # Generated SMS target CSV (sms_targets.csv)
├── sql/
│   ├── schema.sql                 # Staging, dimension, fact, audit, and recommendation tables
│   └── analytics_views.sql        # Customer loyalty & branch performance SQL views
├── src/coffee_crm/
│   ├── config.py                  # Config dataclasses & JSON loader
│   ├── schema.py                  # Exact Hebrew -> English header mappings & validation
│   ├── extract.py                 # Encoding-safe CSV reader (UTF-8-SIG / CP1255)
│   ├── transform.py               # Cleaning, normalization, dedup & points calculation
│   ├── load.py                    # SQLite schema init & idempotent upserts
│   ├── targeting.py               # SQL targeting query, Hebrew/English SMS copy & CSV export
│   └── pipeline.py                # End-to-end pipeline & CLI entrypoint
├── scripts/run_etl.py             # Convenience CLI runner
└── tests/test_pipeline.py         # Unit & end-to-end integration tests
```
