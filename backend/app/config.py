"""Runtime configuration. Everything is local; paths can be overridden by env vars."""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent

DEFAULT_DATASET_DIR = REPO_ROOT / "Dataset"
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "visit_companion.db"

CSV_FILES = (
    "bdms.csv",
    "outlets.csv",
    "billing-monthly.csv",
    "visit-log.csv",
)


def get_dataset_dir() -> Path:
    return Path(os.getenv("DATASET_DIR", str(DEFAULT_DATASET_DIR))).resolve()


def get_db_path() -> Path:
    return Path(os.getenv("DATABASE_PATH", str(DEFAULT_DB_PATH))).resolve()


def get_business_date_override() -> str | None:
    value = os.getenv("DEMO_BUSINESS_DATE", "").strip()
    return value or None
