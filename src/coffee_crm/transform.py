"""Transform stage: Hebrew-to-English column mapping, data cleaning, deduplication, and points calculation."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from .config import LoyaltyConfig
from .extract import ExtractedTable

DATE_INPUT_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y")


def parse_date_to_iso(value: str) -> str | None:
    """Convert DD/MM/YYYY (or ISO) date strings to YYYY-MM-DD."""
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    for fmt in DATE_INPUT_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: '{value}'")


def parse_time_str(value: str) -> str:
    """Normalize HH:MM:SS (or HH:MM) time strings."""
    cleaned = (value or "").strip()
    if not cleaned:
        return "00:00:00"
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(cleaned, fmt).strftime("%H:%M:%S")
        except ValueError:
            continue
    raise ValueError(f"Unrecognized time format: '{value}'")


def normalize_israeli_mobile(value: str) -> tuple[str | None, str | None]:
    """Normalize Israeli mobile numbers into (local_05XXXXXXXX, e164_+9725XXXXXXXX).

    Returns (None, None) if missing or invalid for SMS delivery.
    """
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return None, None

    if digits.startswith("972") and len(digits) == 12 and digits[3] == "5":
        local = "0" + digits[3:]
        return local, "+" + digits
    if digits.startswith("05") and len(digits) == 10:
        return digits, "+972" + digits[1:]
    if digits.startswith("5") and len(digits) == 9:
        local = "0" + digits
        return local, "+972" + digits

    # Preserve non-standard phone locally, but do not mark E.164 SMS-ready
    return digits, None


def parse_float(value: str, default: float = 0.0) -> float:
    cleaned = (value or "").strip().replace(",", "")
    if not cleaned:
        return default
    return float(cleaned)


def parse_optional_int(value: str) -> int | None:
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    return int(float(cleaned))


def _rename_row(row: dict[str, str], header_map: dict[str, str]) -> dict[str, str]:
    renamed: dict[str, str] = {}
    for he_key, en_key in header_map.items():
        renamed[en_key] = (row.get(he_key) or "").strip()
    return renamed


def transform_customers(extracted: ExtractedTable) -> list[dict[str, Any]]:
    """Map Hebrew customer columns to English, clean values, and deduplicate by card_number."""
    deduped: dict[str, dict[str, Any]] = {}

    for raw_row in extracted.rows:
        row = _rename_row(raw_row, extracted.header_map)
        card_number = row["card_number"]
        if not card_number:
            continue

        local_phone, e164_phone = normalize_israeli_mobile(row["mobile_phone"])
        join_date_iso = parse_date_to_iso(row["join_date"])

        cleaned = {
            "card_number": card_number,
            "internal_id": row["internal_id"] or None,
            "join_date": join_date_iso,
            "customer_name": row["customer_name"],
            "branch": row["branch"] or None,
            "national_id": row["national_id"] or None,
            "customer_group": row["customer_group"] or None,
            "mobile_phone": local_phone,
            "mobile_phone_e164": e164_phone,
            "email": row["email"].lower() or None,
        }

        # Keep latest record when duplicate card_numbers exist in the batch
        deduped[card_number] = cleaned

    return list(deduped.values())


def transform_transactions(
    extracted: ExtractedTable,
    loyalty_config: LoyaltyConfig,
) -> list[dict[str, Any]]:
    """Map Hebrew transaction columns to English, clean values, deduplicate, and compute points."""
    completed_set = {s.lower() for s in loyalty_config.completed_statuses}
    sale_types = {t.lower() for t in loyalty_config.sale_transaction_types}
    redeem_types = {t.lower() for t in loyalty_config.redeem_transaction_types}

    deduped: dict[str, dict[str, Any]] = {}

    for raw_row in extracted.rows:
        row = _rename_row(raw_row, extracted.header_map)
        simply_tx_id = row["simply_transaction_id"] or row["transaction_id"]
        if not simply_tx_id:
            continue

        tx_date_iso = parse_date_to_iso(row["transaction_date"])
        if tx_date_iso is None:
            raise ValueError(f"Transaction {simply_tx_id} is missing a transaction date")
        tx_time = parse_time_str(row["transaction_time"])
        tx_ts = f"{tx_date_iso} {tx_time}"

        status = row["status"]
        tx_type = row["transaction_type"]
        is_completed = 1 if status.lower() in completed_set else 0

        total_amount = round(parse_float(row["total_amount"], 0.0), 2)
        total_items = round(parse_float(row["total_items"], 0.0), 2)
        age = parse_optional_int(row["age"])
        local_phone, _ = normalize_israeli_mobile(row["mobile_phone"])

        points_earned = 0.0
        points_redeemed = 0.0
        if is_completed:
            tx_type_lower = tx_type.lower()
            if tx_type_lower in redeem_types or total_amount < 0:
                points_redeemed = round(abs(total_amount), 2)
            elif tx_type_lower in sale_types or not tx_type_lower:
                points_earned = round(total_amount * loyalty_config.points_per_shekel, 2)

        net_points = round(points_earned - points_redeemed, 2)

        cleaned = {
            "simply_transaction_id": simply_tx_id,
            "transaction_id": row["transaction_id"] or simply_tx_id,
            "card_number": row["card_number"],
            "branch": row["branch"] or None,
            "pos_station": row["pos_station"] or None,
            "status": status,
            "is_completed": is_completed,
            "transaction_date": tx_date_iso,
            "transaction_time": tx_time,
            "transaction_ts": tx_ts,
            "member_name": row["member_name"] or None,
            "mobile_phone": local_phone,
            "customer_group": row["customer_group"] or None,
            "transaction_type": tx_type or None,
            "cashier": row["cashier"] or None,
            "total_amount": total_amount,
            "total_items": total_items,
            "age": age,
            "gender": row["gender"] or None,
            "points_earned": points_earned,
            "points_redeemed": points_redeemed,
            "net_points": net_points,
        }

        deduped[simply_tx_id] = cleaned

    return list(deduped.values())
