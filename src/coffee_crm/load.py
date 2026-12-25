"""Load stage: initialize SQLite schema/views, record staging audit rows, and upsert cleaned data."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_SQL = PROJECT_ROOT / "sql" / "schema.sql"
DEFAULT_VIEWS_SQL = PROJECT_ROOT / "sql" / "analytics_views.sql"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect_db(db_path: Path | str) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def initialize_database(
    conn: sqlite3.Connection,
    schema_sql_path: Path = DEFAULT_SCHEMA_SQL,
    views_sql_path: Path = DEFAULT_VIEWS_SQL,
) -> None:
    """Create warehouse tables, indexes, and analytical SQL views."""
    conn.executescript(schema_sql_path.read_text(encoding="utf-8"))
    conn.executescript(views_sql_path.read_text(encoding="utf-8"))
    conn.commit()


def start_etl_run(
    conn: sqlite3.Connection,
    customers_file: Path,
    transactions_file: Path,
    as_of_date: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO etl_runs (
            started_at, customers_file, transactions_file, as_of_date, status
        ) VALUES (?, ?, ?, ?, 'running')
        """,
        (utc_now_iso(), str(customers_file), str(transactions_file), as_of_date),
    )
    conn.commit()
    return int(cursor.lastrowid)


def finish_etl_run(
    conn: sqlite3.Connection,
    run_id: int,
    *,
    customers_raw_count: int,
    transactions_raw_count: int,
    customers_loaded: int,
    transactions_loaded: int,
    sms_targets_generated: int,
    status: str = "success",
) -> None:
    conn.execute(
        """
        UPDATE etl_runs
        SET finished_at = ?,
            customers_raw_count = ?,
            transactions_raw_count = ?,
            customers_loaded = ?,
            transactions_loaded = ?,
            sms_targets_generated = ?,
            status = ?
        WHERE run_id = ?
        """,
        (
            utc_now_iso(),
            customers_raw_count,
            transactions_raw_count,
            customers_loaded,
            transactions_loaded,
            sms_targets_generated,
            status,
            run_id,
        ),
    )
    conn.commit()


def load_raw_staging(
    conn: sqlite3.Connection,
    run_id: int,
    table_name: str,
    raw_rows: list[dict[str, str]],
) -> None:
    if table_name not in {"stg_customers_raw", "stg_transactions_raw"}:
        raise ValueError(f"Unsupported staging table: {table_name}")

    now = utc_now_iso()
    payload = [
        (run_id, idx, json.dumps(row, ensure_ascii=False), now)
        for idx, row in enumerate(raw_rows, start=1)
    ]
    conn.executemany(
        f"""
        INSERT INTO {table_name} (run_id, row_number, raw_json, ingested_at)
        VALUES (?, ?, ?, ?)
        """,
        payload,
    )
    conn.commit()


def upsert_customers(conn: sqlite3.Connection, customers: list[dict[str, Any]]) -> int:
    now = utc_now_iso()
    rows = [
        (
            c["card_number"],
            c["internal_id"],
            c["join_date"],
            c["customer_name"],
            c["branch"],
            c["national_id"],
            c["customer_group"],
            c["mobile_phone"],
            c["mobile_phone_e164"],
            c["email"],
            now,
        )
        for c in customers
    ]
    conn.executemany(
        """
        INSERT INTO dim_customers (
            card_number, internal_id, join_date, customer_name, branch,
            national_id, customer_group, mobile_phone, mobile_phone_e164,
            email, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(card_number) DO UPDATE SET
            internal_id = excluded.internal_id,
            join_date = excluded.join_date,
            customer_name = excluded.customer_name,
            branch = excluded.branch,
            national_id = excluded.national_id,
            customer_group = excluded.customer_group,
            mobile_phone = excluded.mobile_phone,
            mobile_phone_e164 = excluded.mobile_phone_e164,
            email = excluded.email,
            updated_at = excluded.updated_at
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def upsert_transactions(conn: sqlite3.Connection, transactions: list[dict[str, Any]]) -> int:
    now = utc_now_iso()
    rows = [
        (
            t["simply_transaction_id"],
            t["transaction_id"],
            t["card_number"],
            t["branch"],
            t["pos_station"],
            t["status"],
            t["is_completed"],
            t["transaction_date"],
            t["transaction_time"],
            t["transaction_ts"],
            t["member_name"],
            t["mobile_phone"],
            t["customer_group"],
            t["transaction_type"],
            t["cashier"],
            t["total_amount"],
            t["total_items"],
            t["age"],
            t["gender"],
            t["points_earned"],
            t["points_redeemed"],
            t["net_points"],
            now,
        )
        for t in transactions
    ]
    conn.executemany(
        """
        INSERT INTO fact_transactions (
            simply_transaction_id, transaction_id, card_number, branch,
            pos_station, status, is_completed, transaction_date, transaction_time,
            transaction_ts, member_name, mobile_phone, customer_group,
            transaction_type, cashier, total_amount, total_items, age, gender,
            points_earned, points_redeemed, net_points, loaded_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(simply_transaction_id) DO UPDATE SET
            transaction_id = excluded.transaction_id,
            card_number = excluded.card_number,
            branch = excluded.branch,
            pos_station = excluded.pos_station,
            status = excluded.status,
            is_completed = excluded.is_completed,
            transaction_date = excluded.transaction_date,
            transaction_time = excluded.transaction_time,
            transaction_ts = excluded.transaction_ts,
            member_name = excluded.member_name,
            mobile_phone = excluded.mobile_phone,
            customer_group = excluded.customer_group,
            transaction_type = excluded.transaction_type,
            cashier = excluded.cashier,
            total_amount = excluded.total_amount,
            total_items = excluded.total_items,
            age = excluded.age,
            gender = excluded.gender,
            points_earned = excluded.points_earned,
            points_redeemed = excluded.points_redeemed,
            net_points = excluded.net_points,
            loaded_at = excluded.loaded_at
        """,
        rows,
    )
    conn.commit()
    return len(rows)
