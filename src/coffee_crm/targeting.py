"""SMS targeting engine: query SQL loyalty view, segment customers, build messages, and export."""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import CrmConfig
from .load import utc_now_iso


@dataclass(frozen=True)
class SmsTarget:
    card_number: str
    customer_name: str
    mobile_phone: str
    mobile_phone_e164: str
    favorite_branch: str
    completed_orders: int
    total_spend: float
    available_points: float
    points_value_ils: float
    last_purchase_date: str
    days_since_last_visit: int
    segment: str
    priority_score: float
    suggested_sms_he: str
    suggested_sms_en: str


TARGETING_QUERY = """
SELECT
    card_number,
    customer_name,
    mobile_phone,
    mobile_phone_e164,
    COALESCE(favorite_branch, 'הסניף הקרוב אליך') AS favorite_branch,
    completed_orders,
    total_spend,
    available_points,
    ROUND(available_points * :shekel_per_point, 2) AS points_value_ils,
    last_purchase_date,
    CAST(julianday(:as_of_date) - julianday(last_purchase_date) AS INTEGER) AS days_since_last_visit,
    CASE
        WHEN available_points >= :vip_points
             AND (julianday(:as_of_date) - julianday(last_purchase_date)) >= :winback_days
            THEN 'Win-Back VIP'
        WHEN available_points >= :min_points
             AND (julianday(:as_of_date) - julianday(last_purchase_date)) >= :min_days
            THEN 'Points Ready to Redeem'
        ELSE 'Loyalty Reminder'
    END AS segment,
    ROUND(
        (available_points * 2.0)
        + MIN(CAST(julianday(:as_of_date) - julianday(last_purchase_date) AS REAL), 90.0) * 0.5
        + (completed_orders * 3.0),
        2
    ) AS priority_score
FROM v_customer_loyalty_summary
WHERE mobile_phone_e164 IS NOT NULL
  AND last_purchase_date IS NOT NULL
  AND available_points >= :min_points
  AND CAST(julianday(:as_of_date) - julianday(last_purchase_date) AS INTEGER) >= :min_days
ORDER BY priority_score DESC, available_points DESC, days_since_last_visit DESC
LIMIT :max_targets;
"""


def _first_name(full_name: str) -> str:
    parts = (full_name or "").strip().split()
    return parts[0] if parts else "חבר יקר"


def generate_sms_targets(
    conn: sqlite3.Connection,
    run_id: int,
    as_of_date: str,
    config: CrmConfig,
) -> list[SmsTarget]:
    """Identify target customers via SQL, build personalized SMS drafts, and persist to SQLite."""
    sms_cfg = config.sms_targeting
    loyalty_cfg = config.loyalty

    rows = conn.execute(
        TARGETING_QUERY,
        {
            "as_of_date": as_of_date,
            "shekel_per_point": loyalty_cfg.shekel_per_point,
            "min_points": sms_cfg.min_available_points,
            "min_days": sms_cfg.min_days_since_last_visit,
            "vip_points": sms_cfg.vip_points_threshold,
            "winback_days": sms_cfg.winback_days_threshold,
            "max_targets": sms_cfg.max_targets_per_run,
        },
    ).fetchall()

    targets: list[SmsTarget] = []
    now = utc_now_iso()

    for row in rows:
        fmt_ctx = {
            "first_name": _first_name(row["customer_name"]),
            "customer_name": row["customer_name"],
            "available_points": float(row["available_points"]),
            "points_value_ils": float(row["points_value_ils"]),
            "favorite_branch": row["favorite_branch"],
            "days_since_last_visit": int(row["days_since_last_visit"]),
        }

        target = SmsTarget(
            card_number=row["card_number"],
            customer_name=row["customer_name"],
            mobile_phone=row["mobile_phone"],
            mobile_phone_e164=row["mobile_phone_e164"],
            favorite_branch=row["favorite_branch"],
            completed_orders=int(row["completed_orders"]),
            total_spend=float(row["total_spend"]),
            available_points=float(row["available_points"]),
            points_value_ils=float(row["points_value_ils"]),
            last_purchase_date=row["last_purchase_date"],
            days_since_last_visit=int(row["days_since_last_visit"]),
            segment=row["segment"],
            priority_score=float(row["priority_score"]),
            suggested_sms_he=sms_cfg.sms_template_he.format(**fmt_ctx),
            suggested_sms_en=sms_cfg.sms_template_en.format(**fmt_ctx),
        )
        targets.append(target)

    if targets:
        conn.executemany(
            """
            INSERT INTO sms_target_recommendations (
                run_id, as_of_date, card_number, customer_name, mobile_phone,
                mobile_phone_e164, favorite_branch, completed_orders, total_spend,
                available_points, points_value_ils, last_purchase_date,
                days_since_last_visit, segment, priority_score,
                suggested_sms_he, suggested_sms_en, generated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id,
                    as_of_date,
                    t.card_number,
                    t.customer_name,
                    t.mobile_phone,
                    t.mobile_phone_e164,
                    t.favorite_branch,
                    t.completed_orders,
                    t.total_spend,
                    t.available_points,
                    t.points_value_ils,
                    t.last_purchase_date,
                    t.days_since_last_visit,
                    t.segment,
                    t.priority_score,
                    t.suggested_sms_he,
                    t.suggested_sms_en,
                    now,
                )
                for t in targets
            ],
        )
        conn.commit()

    return targets


def export_sms_targets_csv(targets: list[SmsTarget], output_path: Path | str) -> Path:
    """Export SMS target recommendations as UTF-8-SIG CSV so Hebrew renders cleanly in Excel."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "card_number",
        "customer_name",
        "mobile_phone",
        "mobile_phone_e164",
        "favorite_branch",
        "completed_orders",
        "total_spend",
        "available_points",
        "points_value_ils",
        "last_purchase_date",
        "days_since_last_visit",
        "segment",
        "priority_score",
        "suggested_sms_he",
        "suggested_sms_en",
    ]

    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for target in targets:
            writer.writerow(asdict(target))

    return path
