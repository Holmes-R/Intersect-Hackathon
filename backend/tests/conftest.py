from __future__ import annotations

import csv
import os
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = REPO_ROOT / "Dataset"

BDM_HEADER = ["BDM Code", "Name", "Territory", "Phone", "Joined"]
OUTLET_HEADER = [
    "Outlet Code", "Outlet Name", "Type", "Town", "Owner Name", "Phone",
    "Onboarded", "Credit Days", "Latitude", "Longitude", "Status",
]
BILLING_HEADER = ["Outlet Code", "Month", "Units", "Value"]
VISIT_HEADER = [
    "Visit ID", "BDM Code", "BDM Name", "Outlet Code", "Outlet Name", "Visit Date",
    "Check In", "Duration (mins)", "Purpose", "Remarks",
]


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def write_mini_dataset(directory: Path, *, include_conflicts: bool = False) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    if include_conflicts:
        write_csv(
            directory / "bdms.csv",
            BDM_HEADER,
            [
                ["BDM001", "Asha R", "Chennai", "9000000001", "2022-01-01"],
                ["BDM001", "Asha R", "Chennai", "9000000001", "2022-01-01"],
                ["BDM002", "Bala M", "Atlantis", "9000000002", "2022-02-02"],
                ["BDM003", "Chitra S", "Madras", "9000000003", "2022-03-03"],
            ],
        )
        write_csv(
            directory / "outlets.csv",
            OUTLET_HEADER,
            [
                ["OA0001", "Alpha Mobile", "General Trade", "Madras", "Owner A", "9000000011", "01/02/2024", "30 days", "13.0", "80.2", "Active"],
                ["OA0002", "  Beta   Telecom  ", "General Trade", "Atlantis", "Owner B", "9000000012", "22-Jul-21", "COD", "", "", ""],
                ["OA0001", "Conflicting Alpha", "General Trade", "Madras", "Owner X", "9000000013", "2024-02-01", "0", "", "", "Hold"],
                ["OA0002", "  Beta   Telecom  ", "General Trade", "Atlantis", "Owner B", "9000000012", "22-Jul-21", "COD", "", "", ""],
                ["OA0003", "Gamma Phones", "Unknown Type", "Unknown Town", "Owner C", "12ab", "not-a-date", "weekly", "not-a-lat", "80.1", "Paused"],
            ],
        )
        write_csv(
            directory / "billing-monthly.csv",
            BILLING_HEADER,
            [
                ["OA0001", "2026-02", "10", "620000"],
                ["OA0001", "2026-02", "11", "620000"],
                ["OA0999", "2026-02", "1", "62000"],
                ["OA0001", "2026-13", "1", "62000"],
                ["OA0002", "2026-02", "0", "0"],
            ],
        )
        write_csv(
            directory / "visit-log.csv",
            VISIT_HEADER,
            [
                ["V00001", "BDM001", "Asha R", "OA0001", "Alpha Mobile", "05/05/2026", "10:00", "30", "followup", "discussed scheme"],
                ["V00001", "BDM001", "Asha R", "OA0001", "Alpha Mobile", "05/05/2026", "10:00", "30", "followup", "discussed scheme"],
                ["V00002", "BDM999", "Ghost", "OA0001", "Alpha Mobile", "05/05/2026", "10:30", "10", "Order", ""],
                ["V00003", "BDM001", "Asha R", "OA9999", "Ghost Shop", "05/05/2026", "11:00", "10", "Order", ""],
                ["V00004", "BDM001", "Asha R", "OA0001", "Alpha Mobile", "31/02/2026", "11:30", "10", "Order", ""],
                ["V00001", "BDM001", "Asha R", "OA0001", "Alpha Mobile", "06/05/2026", "12:00", "20", "Complaint", "changed"],
                ["V00005", "BDM002", "Bala M", "OA0002", "", "2026-05-07", "25:99", "abc", "Tea", ""],
            ],
        )
    else:
        write_csv(
            directory / "bdms.csv",
            BDM_HEADER,
            [
                ["BDM001", "Asha R", "Chennai", "9000000001", "2022-01-01"],
                ["BDM002", "Bala M", "Atlantis", "9000000002", "2022-02-02"],
            ],
        )
        write_csv(
            directory / "outlets.csv",
            OUTLET_HEADER,
            [
                ["OA0001", "Alpha Mobile", "General Trade", "Madras", "Owner A", "9000000011", "01/02/2024", "30 days", "13.0", "80.2", "Active"],
                ["OA0002", "Beta Telecom", "General Trade", "Atlantis", "Owner B", "9000000012", "22-Jul-21", "COD", "", "", "Active"],
            ],
        )
        write_csv(
            directory / "billing-monthly.csv",
            BILLING_HEADER,
            [["OA0001", "2026-02", "3", "186000"]],
        )
        write_csv(
            directory / "visit-log.csv",
            VISIT_HEADER,
            [["V00001", "BDM001", "Asha R", "OA0001", "Alpha Mobile", "05/05/2026", "10:00", "30", "followup", ""]],
        )


def db_connect() -> sqlite3.Connection:
    path = os.environ["DATABASE_PATH"]
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "app.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("DATASET_DIR", str(DATASET_DIR))
    monkeypatch.delenv("DEMO_BUSINESS_DATE", raising=False)
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def auth(code: str) -> dict[str, str]:
    return {"X-Demo-BDM": code}
