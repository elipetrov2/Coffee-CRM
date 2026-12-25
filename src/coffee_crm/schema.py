"""Exact Hebrew source CSV column definitions and English target mappings."""

from __future__ import annotations

# Table 1: Customers CSV exact Hebrew headers -> English warehouse columns
CUSTOMERS_HE_TO_EN: dict[str, str] = {
    "מס פנימי": "internal_id",
    "ת.הצטרפות": "join_date",
    "שם": "customer_name",
    "סניף": "branch",
    "כרטיס": "card_number",
    "ת.ז": "national_id",
    "קבוצה": "customer_group",
    "טלפון נייד": "mobile_phone",
    "אימייל": "email",
}

# Table 2: Transactions CSV exact Hebrew headers -> English warehouse columns
TRANSACTIONS_HE_TO_EN: dict[str, str] = {
    "סניף": "branch",
    "עמדה": "pos_station",
    "מספר עסקה סימפלי": "simply_transaction_id",
    "מספר עסקה": "transaction_id",
    "סטטוס": "status",
    "תאריך": "transaction_date",
    "שעה": "transaction_time",
    "שם חבר": "member_name",
    "כרטיס": "card_number",
    "טלפון נייד": "mobile_phone",
    "קבוצה": "customer_group",
    "סוג עסקה": "transaction_type",
    "קופאי": "cashier",
    'סה"כ': "total_amount",
    'סה"כ פריטים': "total_items",
    "גיל": "age",
    "מין": "gender",
}


def normalize_header(header: str) -> str:
    """Normalize minor CSV export artifacts (BOM, extra whitespace, Hebrew gershayim)."""
    cleaned = header.replace("\ufeff", "").strip()
    cleaned = cleaned.replace("״", '"').replace("”", '"').replace("“", '"')
    cleaned = " ".join(cleaned.split())
    return cleaned


def validate_headers(
    actual_headers: list[str],
    expected_mapping: dict[str, str],
    dataset_name: str,
) -> dict[str, str]:
    """Validate that all required Hebrew columns are present and return normalized header map.

    Returns a mapping of {original_header_in_file: english_column_name}.
    """
    normalized_expected = {normalize_header(he): en for he, en in expected_mapping.items()}
    file_header_map: dict[str, str] = {}
    found_normalized: set[str] = set()

    for raw_header in actual_headers:
        norm = normalize_header(raw_header)
        if norm in normalized_expected:
            file_header_map[raw_header] = normalized_expected[norm]
            found_normalized.add(norm)

    missing = [
        he for he in expected_mapping.keys() if normalize_header(he) not in found_normalized
    ]
    if missing:
        raise ValueError(
            f"[{dataset_name}] Missing required Hebrew CSV columns: {missing}. "
            f"Found headers: {actual_headers}"
        )

    return file_header_map
