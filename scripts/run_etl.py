"""Convenience CLI runner for the Coffee CRM ETL pipeline."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coffee_crm.pipeline import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
