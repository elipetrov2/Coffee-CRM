-- Coffee CRM SQLite Schema
-- Supports raw staging, cleaned English dimensional/fact tables,
-- ETL audit history, and actionable SMS targeting recommendations.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS etl_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    customers_file TEXT NOT NULL,
    transactions_file TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    customers_raw_count INTEGER DEFAULT 0,
    transactions_raw_count INTEGER DEFAULT 0,
    customers_loaded INTEGER DEFAULT 0,
    transactions_loaded INTEGER DEFAULT 0,
    sms_targets_generated INTEGER DEFAULT 0,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stg_customers_raw (
    stage_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    row_number INTEGER NOT NULL,
    raw_json TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES etl_runs(run_id)
);

CREATE TABLE IF NOT EXISTS stg_transactions_raw (
    stage_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    row_number INTEGER NOT NULL,
    raw_json TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES etl_runs(run_id)
);

CREATE TABLE IF NOT EXISTS dim_customers (
    card_number TEXT PRIMARY KEY,
    internal_id TEXT,
    join_date TEXT,
    customer_name TEXT NOT NULL,
    branch TEXT,
    national_id TEXT,
    customer_group TEXT,
    mobile_phone TEXT,
    mobile_phone_e164 TEXT,
    email TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_transactions (
    simply_transaction_id TEXT PRIMARY KEY,
    transaction_id TEXT,
    card_number TEXT NOT NULL,
    branch TEXT,
    pos_station TEXT,
    status TEXT NOT NULL,
    is_completed INTEGER NOT NULL CHECK (is_completed IN (0, 1)),
    transaction_date TEXT NOT NULL,
    transaction_time TEXT,
    transaction_ts TEXT NOT NULL,
    member_name TEXT,
    mobile_phone TEXT,
    customer_group TEXT,
    transaction_type TEXT,
    cashier TEXT,
    total_amount REAL NOT NULL DEFAULT 0.0,
    total_items REAL NOT NULL DEFAULT 0.0,
    age INTEGER,
    gender TEXT,
    points_earned REAL NOT NULL DEFAULT 0.0,
    points_redeemed REAL NOT NULL DEFAULT 0.0,
    net_points REAL NOT NULL DEFAULT 0.0,
    loaded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fact_transactions_card
    ON fact_transactions(card_number);

CREATE INDEX IF NOT EXISTS idx_fact_transactions_date
    ON fact_transactions(transaction_date);

CREATE INDEX IF NOT EXISTS idx_fact_transactions_completed
    ON fact_transactions(is_completed, transaction_type);

CREATE TABLE IF NOT EXISTS sms_target_recommendations (
    recommendation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    as_of_date TEXT NOT NULL,
    card_number TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    mobile_phone TEXT NOT NULL,
    mobile_phone_e164 TEXT NOT NULL,
    favorite_branch TEXT,
    completed_orders INTEGER NOT NULL,
    total_spend REAL NOT NULL,
    available_points REAL NOT NULL,
    points_value_ils REAL NOT NULL,
    last_purchase_date TEXT,
    days_since_last_visit INTEGER NOT NULL,
    segment TEXT NOT NULL,
    priority_score REAL NOT NULL,
    suggested_sms_he TEXT NOT NULL,
    suggested_sms_en TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES etl_runs(run_id),
    FOREIGN KEY (card_number) REFERENCES dim_customers(card_number)
);

CREATE INDEX IF NOT EXISTS idx_sms_targets_run
    ON sms_target_recommendations(run_id, priority_score DESC);
