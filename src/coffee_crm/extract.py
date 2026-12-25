"""Extract stage: read raw Hebrew CSV exports safely without losing leading zeros."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .schema import (
    CUSTOMERS_HE_TO_EN,
    TRANSACTIONS_HE_TO_EN,
    validate_headers,
)

# Common encodings produced by Israeli POS/CRM systems and Excel exports
CANDIDATE_ENCODINGS = ("utf-8-sig", "utf-8", "cp1255", "iso-8859-8")


@dataclass(frozen=True)
class ExtractedTable:
    source_path: Path
    encoding: str
    header_map: dict[str, str]
    rows: list[dict[str, str]]


def _read_csv_with_fallback(path: Path) -> tuple[str, list[str], list[dict[str, str]]]:
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")

    last_error: Exception | None = None
    for encoding in CANDIDATE_ENCODINGS:
        try:
            with path.open("r", encoding=encoding, newline="") as fh:
                reader = csv.DictReader(fh)
                if reader.fieldnames is None:
                    raise ValueError(f"CSV file is empty or missing headers: {path}")
                headers = list(reader.fieldnames)
                rows = [
                    {k: (v if v is not None else "") for k, v in row.items() if k is not None}
                    for row in reader
                    if any((v or "").strip() for v in row.values())
                ]
                return encoding, headers, rows
        except UnicodeDecodeError as exc:
            last_error = exc

    raise UnicodeDecodeError(
        "utf-8",
        b"",
        0,
        1,
        f"Unable to decode {path} using {CANDIDATE_ENCODINGS}: {last_error}",
    )


def extract_customers_csv(path: Path | str) -> ExtractedTable:
    """Extract raw customer rows and validate exact Hebrew column headers."""
    csv_path = Path(path)
    encoding, headers, rows = _read_csv_with_fallback(csv_path)
    header_map = validate_headers(headers, CUSTOMERS_HE_TO_EN, dataset_name="customers")
    return ExtractedTable(
        source_path=csv_path,
        encoding=encoding,
        header_map=header_map,
        rows=rows,
    )


def extract_transactions_csv(path: Path | str) -> ExtractedTable:
    """Extract raw transaction rows and validate exact Hebrew column headers."""
    csv_path = Path(path)
    encoding, headers, rows = _read_csv_with_fallback(csv_path)
    header_map = validate_headers(headers, TRANSACTIONS_HE_TO_EN, dataset_name="transactions")
    return ExtractedTable(
        source_path=csv_path,
        encoding=encoding,
        header_map=header_map,
        rows=rows,
    )
