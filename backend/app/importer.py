"""Repeatable, read-only CSV import into SQLite.

The four source CSVs are never written to. Importing is idempotent:
- the same dataset hash is skipped unless --force is supplied;
- a forced re-import upserts master rows and replaces only source-owned
  billing/visit tables inside one transaction;
- app_visits, commitments and other user-entered data are never touched.

Malformed, orphaned, ambiguous or conflicting records are skipped and written
to import_issues for reporting rather than silently guessed.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import json
import logging
import re
import sqlite3
import sys
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .config import CSV_FILES, get_dataset_dir, get_db_path
from .db import connect, get_meta, init_db, set_meta
from .normalize import (
    base_outlet_name_key,
    collapse_ws,
    normalize_coordinates,
    normalize_credit_terms,
    normalize_key,
    normalize_outlet_type,
    normalize_phone,
    normalize_purpose,
    normalize_status,
    normalize_town,
    parse_check_in,
    parse_date_supported,
    parse_month,
    parse_non_negative_int,
)

logger = logging.getLogger("visit_companion.importer")

EXPECTED_HEADERS: dict[str, tuple[str, ...]] = {
    "bdms.csv": ("BDM Code", "Name", "Territory", "Phone", "Joined"),
    "outlets.csv": (
        "Outlet Code",
        "Outlet Name",
        "Type",
        "Town",
        "Owner Name",
        "Phone",
        "Onboarded",
        "Credit Days",
        "Latitude",
        "Longitude",
        "Status",
    ),
    "billing-monthly.csv": ("Outlet Code", "Month", "Units", "Value"),
    "visit-log.csv": (
        "Visit ID",
        "BDM Code",
        "BDM Name",
        "Outlet Code",
        "Outlet Name",
        "Visit Date",
        "Check In",
        "Duration (mins)",
        "Purpose",
        "Remarks",
    ),
}


class ImportFileError(RuntimeError):
    """Fatal error: a required source file is missing or has wrong headers."""


@dataclass
class ImportSummary:
    skipped: bool
    dataset_hash: str
    run_id: Optional[int]
    counts: dict[str, int]
    issue_count: int = 0
    issues_by_category: dict[str, int] = field(default_factory=dict)
    issues_by_severity: dict[str, int] = field(default_factory=dict)
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "skipped": self.skipped,
            "dataset_hash": self.dataset_hash,
            "run_id": self.run_id,
            "counts": self.counts,
            "issue_count": self.issue_count,
            "issues_by_category": self.issues_by_category,
            "issues_by_severity": self.issues_by_severity,
            "message": self.message,
        }


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def compute_dataset_hash(data_dir: Path) -> str:
    digest = hashlib.sha256()
    for filename in CSV_FILES:
        path = data_dir / filename
        if not path.is_file():
            raise ImportFileError(f"Missing required dataset file: {path}")
        digest.update(filename.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def read_table(
    data_dir: Path,
    filename: str,
    issues: list[dict[str, str]],
) -> list[tuple[int, dict[str, str]]]:
    path = data_dir / filename
    if not path.is_file():
        raise ImportFileError(f"Missing required dataset file: {path}")
    expected = EXPECTED_HEADERS[filename]
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ImportFileError(f"{filename} is empty") from exc
        header = tuple(h.strip() for h in header)
        if header != expected:
            raise ImportFileError(
                f"{filename} has unexpected header {header!r}; expected {expected!r}"
            )
        rows: list[tuple[int, dict[str, str]]] = []
        for line_no, record in enumerate(reader, start=2):
            if not record:
                continue
            if len(record) != len(expected):
                add_issue(
                    issues,
                    "error",
                    "malformed_csv_row",
                    filename,
                    f"line:{line_no}",
                    f"Expected {len(expected)} columns, found {len(record)}; row skipped.",
                )
                continue
            rows.append((line_no, dict(zip(expected, record))))
        return rows


def add_issue(
    issues: list[dict[str, str]],
    severity: str,
    category: str,
    entity: str,
    entity_id: str,
    detail: str,
) -> None:
    issues.append(
        {
            "severity": severity,
            "category": category,
            "entity": entity,
            "entity_id": str(entity_id),
            "detail": detail,
        }
    )


def _upsert(conn: sqlite3.Connection, table: str, data: dict[str, Any], pk: str) -> None:
    columns = list(data.keys())
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(f"{col} = excluded.{col}" for col in columns if col != pk)
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT({pk}) DO UPDATE SET {updates}",
        tuple(data[col] for col in columns),
    )


# ---------------------------------------------------------------------------
# Source row normalisation
# ---------------------------------------------------------------------------


def _normalize_bdms(
    rows: Iterable[tuple[int, dict[str, str]]],
    issues: list[dict[str, str]],
) -> dict[str, dict[str, Any]]:
    bdms: dict[str, dict[str, Any]] = {}
    signatures: dict[str, tuple[str, ...]] = {}
    for line_no, row in rows:
        code = collapse_ws(row["BDM Code"])
        if not code:
            add_issue(
                issues, "error", "invalid_bdm_code", "bdms.csv", f"line:{line_no}",
                "Blank BDM Code; row skipped.",
            )
            continue
        signature = tuple(row[col] for col in EXPECTED_HEADERS["bdms.csv"])
        if code in signatures:
            if signature == signatures[code]:
                add_issue(
                    issues, "warning", "duplicate_bdm_identical", "bdm", code,
                    f"Duplicate identical BDM row at line {line_no}; extra row skipped.",
                )
            else:
                add_issue(
                    issues, "error", "conflicting_bdm_duplicate", "bdm", code,
                    f"Conflicting duplicate BDM Code at line {line_no}; first occurrence kept.",
                )
            continue
        signatures[code] = signature

        name_raw = row["Name"]
        name = collapse_ws(name_raw)
        if not name:
            add_issue(
                issues, "warning", "missing_bdm_name", "bdm", code,
                "BDM name is blank.",
            )
        territory_raw = row["Territory"]
        territory = normalize_town(territory_raw)
        if territory is None:
            add_issue(
                issues, "warning", "unmatched_town", "bdm", code,
                f"Territory {territory_raw!r} has no town mapping; BDM is not assigned a territory.",
            )
        phone_norm, phone_status = normalize_phone(row["Phone"])
        if phone_status == "invalid":
            add_issue(
                issues, "warning", "invalid_phone", "bdm", code,
                f"BDM phone {row['Phone']!r} could not be normalised; raw value kept.",
            )
        joined_raw = row["Joined"]
        joined_date, joined_format, joined_status = parse_date_supported(
            joined_raw, allow_dd_mon_yy=False
        )
        if joined_status == "invalid":
            add_issue(
                issues, "error", "invalid_joined_date", "bdm", code,
                f"Joined date {joined_raw!r} is not in a supported format.",
            )
        bdms[code] = {
            "bdm_code": code,
            "name_raw": name_raw,
            "name": name,
            "territory_raw": territory_raw,
            "territory": territory,
            "phone_raw": row["Phone"],
            "phone_normalized": phone_norm,
            "phone_status": phone_status,
            "joined_raw": joined_raw,
            "joined_date": joined_date,
            "joined_format": joined_format,
            "joined_status": joined_status,
        }
    return bdms


def _territory_index(
    bdms: dict[str, dict[str, Any]],
    issues: list[dict[str, str]],
) -> dict[str, list[str]]:
    index: dict[str, list[str]] = defaultdict(list)
    for code, bdm in bdms.items():
        if bdm["territory"]:
            index[bdm["territory"]].append(code)
    for territory, codes in index.items():
        if len(codes) > 1:
            add_issue(
                issues, "error", "ambiguous_territory_assignment", "territory",
                territory,
                f"Multiple BDMs claim {territory}: {', '.join(sorted(codes))}; outlets in this town are left unassigned.",
            )
    return index


def _normalize_outlets(
    rows: Iterable[tuple[int, dict[str, str]]],
    territory_index: dict[str, list[str]],
    issues: list[dict[str, str]],
) -> tuple[dict[str, dict[str, Any]], list[tuple[str, str, list[str]]]]:
    outlets: dict[str, dict[str, Any]] = {}
    signatures: dict[str, tuple[str, ...]] = {}

    for line_no, row in rows:
        code = collapse_ws(row["Outlet Code"])
        if not code:
            add_issue(
                issues, "error", "invalid_outlet_code", "outlets.csv", f"line:{line_no}",
                "Blank Outlet Code; row skipped.",
            )
            continue
        signature = tuple(row[col] for col in EXPECTED_HEADERS["outlets.csv"])
        if code in signatures:
            if signature == signatures[code]:
                add_issue(
                    issues, "warning", "duplicate_outlet_identical", "outlet", code,
                    f"Duplicate identical outlet row at line {line_no}; extra row skipped.",
                )
            else:
                add_issue(
                    issues, "error", "conflicting_outlet_duplicate", "outlet", code,
                    f"Conflicting duplicate Outlet Code at line {line_no}; first occurrence kept.",
                )
            continue
        signatures[code] = signature

        name_raw = row["Outlet Name"]
        name = collapse_ws(name_raw)
        name_missing = 1 if not name else 0
        if name_missing:
            add_issue(
                issues, "warning", "missing_outlet_name", "outlet", code,
                "Outlet name is blank; display falls back to the outlet code.",
            )

        outlet_type_raw = row["Type"]
        outlet_type, outlet_type_status = normalize_outlet_type(outlet_type_raw)
        if outlet_type_status == "unknown":
            add_issue(
                issues, "warning", "unknown_outlet_type", "outlet", code,
                f"Unrecognised outlet type {outlet_type_raw!r}; raw value kept as display value.",
            )

        town_raw = row["Town"]
        town = normalize_town(town_raw)
        if town is None:
            add_issue(
                issues, "warning", "unmatched_town", "outlet", code,
                f"Town {town_raw!r} has no mapping; outlet is placed in the unassigned group.",
            )
            assigned_bdm = None
            territory_status = "unmatched_town"
        else:
            candidates = territory_index.get(town, [])
            if not candidates:
                assigned_bdm = None
                territory_status = "no_bdm_for_town"
            elif len(candidates) > 1:
                assigned_bdm = None
                territory_status = "ambiguous_territory"
            else:
                assigned_bdm = candidates[0]
                territory_status = "assigned"

        phone_norm, phone_status = normalize_phone(row["Phone"])
        if phone_status == "invalid":
            add_issue(
                issues, "warning", "invalid_phone", "outlet", code,
                f"Outlet phone {row['Phone']!r} could not be normalised; raw value kept.",
            )

        onboarded_raw = row["Onboarded"]
        onboarded_date, onboarded_format, onboarded_status = parse_date_supported(
            onboarded_raw, allow_dd_mon_yy=True
        )
        if onboarded_status == "invalid":
            add_issue(
                issues, "error", "invalid_onboarded_date", "outlet", code,
                f"Onboarded date {onboarded_raw!r} is not in a supported format.",
            )

        credit = normalize_credit_terms(row["Credit Days"])
        if credit["status"] == "invalid":
            add_issue(
                issues, "warning", "invalid_credit_terms", "outlet", code,
                f"Credit terms {row['Credit Days']!r} could not be normalised; raw value kept.",
            )

        latitude, longitude, location_status = normalize_coordinates(
            row["Latitude"], row["Longitude"]
        )
        if location_status == "invalid":
            add_issue(
                issues, "warning", "invalid_coordinates", "outlet", code,
                f"Coordinates ({row['Latitude']!r}, {row['Longitude']!r}) are incomplete or invalid.",
            )

        status_raw = row["Status"]
        status, status_normalization = normalize_status(status_raw)
        if status_normalization == "unknown":
            add_issue(
                issues, "warning", "unknown_status", "outlet", code,
                f"Unrecognised outlet status {status_raw!r}; raw value kept and status left unknown.",
            )

        outlets[code] = {
            "outlet_code": code,
            "outlet_name_raw": name_raw,
            "name": name,
            "name_missing": name_missing,
            "outlet_type_raw": outlet_type_raw,
            "outlet_type": outlet_type,
            "outlet_type_status": outlet_type_status,
            "town_raw": town_raw,
            "town": town,
            "owner_name_raw": row["Owner Name"],
            "owner_name": collapse_ws(row["Owner Name"]),
            "phone_raw": row["Phone"],
            "phone_normalized": phone_norm,
            "phone_status": phone_status,
            "onboarded_raw": onboarded_raw,
            "onboarded_date": onboarded_date,
            "onboarded_format": onboarded_format,
            "onboarded_status": onboarded_status,
            "credit_terms_raw": row["Credit Days"],
            "credit_terms_normalized": credit["normalized"],
            "credit_days": credit["days"],
            "credit_kind": credit["kind"],
            "credit_status": credit["status"],
            "latitude_raw": row["Latitude"],
            "longitude_raw": row["Longitude"],
            "latitude": latitude,
            "longitude": longitude,
            "location_status": location_status,
            "status_raw": status_raw,
            "status": status,
            "status_normalization": status_normalization,
            "assigned_bdm_code": assigned_bdm,
            "territory_status": territory_status,
            "possible_duplicate_of": None,
            "duplicate_evidence": None,
        }

    duplicate_flags = _detect_suspected_duplicates(outlets)
    for duplicate_code, primary_code, evidence in duplicate_flags:
        outlets[duplicate_code]["possible_duplicate_of"] = primary_code
        outlets[duplicate_code]["duplicate_evidence"] = json.dumps(evidence)
        add_issue(
            issues,
            "info",
            "suspected_duplicate_outlet",
            "outlet",
            duplicate_code,
            f"Possible duplicate/branch of {primary_code}: {'; '.join(evidence)}. Not merged; confirm with business.",
        )
    return outlets, duplicate_flags


def _detect_suspected_duplicates(
    outlets: dict[str, dict[str, Any]],
) -> list[tuple[str, str, list[str]]]:
    """Find high-confidence possible duplicate outlet records.

    Evidence required: same canonical town and same base business name (with a
    trailing '- Branch' removed), plus at least one of:
      - same normalised phone number
      - exact same coordinates
      - same normalised owner name and same onboarding date
    Connected components become one suspected-duplicate family. The lowest
    outlet code is treated as the primary record. Nothing is merged.
    """
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for code, outlet in outlets.items():
        town = outlet["town"]
        base_key = base_outlet_name_key(outlet["name"])
        if town and base_key:
            groups[(town, base_key)].append(code)

    flags: list[tuple[str, str, list[str]]] = []
    for codes in groups.values():
        if len(codes) < 2:
            continue
        adjacency: dict[str, dict[str, set[str]]] = {code: {} for code in codes}
        for i, code_a in enumerate(codes):
            a = outlets[code_a]
            owner_a = normalize_key(a["owner_name"])
            for code_b in codes[i + 1 :]:
                b = outlets[code_b]
                evidence: list[str] = []
                if (
                    a["phone_normalized"]
                    and b["phone_normalized"]
                    and a["phone_normalized"] == b["phone_normalized"]
                ):
                    evidence.append("same normalised phone")
                if (
                    a["latitude"] is not None
                    and b["latitude"] is not None
                    and a["latitude"] == b["latitude"]
                    and a["longitude"] == b["longitude"]
                ):
                    evidence.append("same coordinates")
                if (
                    owner_a
                    and owner_a == normalize_key(b["owner_name"])
                    and a["onboarded_date"] is not None
                    and a["onboarded_date"] == b["onboarded_date"]
                ):
                    evidence.append("same owner and onboarding date")
                if evidence:
                    adjacency[code_a].setdefault(code_b, set()).update(evidence)
                    adjacency[code_b].setdefault(code_a, set()).update(evidence)

        visited: set[str] = set()
        for start in sorted(codes):
            if start in visited or not adjacency[start]:
                continue
            component: list[str] = []
            queue = deque([start])
            visited.add(start)
            while queue:
                node = queue.popleft()
                component.append(node)
                for neighbour in adjacency[node]:
                    if neighbour not in visited:
                        visited.add(neighbour)
                        queue.append(neighbour)
            if len(component) < 2:
                continue
            primary = min(component)
            for code in sorted(component):
                if code == primary:
                    continue
                evidence_set: set[str] = set()
                for other, labels in adjacency[code].items():
                    if other in component:
                        evidence_set.update(labels)
                # The primary may be connected via another member; include
                # shared evidence across the component for transparency.
                for other in component:
                    if other != code:
                        evidence_set.update(adjacency[code].get(other, set()))
                flags.append((code, primary, sorted(evidence_set)))
    flags.sort(key=lambda item: item[0])
    return flags


def _normalize_billing(
    rows: Iterable[tuple[int, dict[str, str]]],
    outlets: dict[str, dict[str, Any]],
    issues: list[dict[str, str]],
) -> dict[tuple[str, str], dict[str, Any]]:
    billing: dict[tuple[str, str], dict[str, Any]] = {}
    for line_no, row in rows:
        outlet_code = collapse_ws(row["Outlet Code"])
        if outlet_code not in outlets:
            add_issue(
                issues, "error", "orphan_billing_outlet", "billing-monthly.csv",
                f"line:{line_no}",
                f"Outlet Code {outlet_code!r} does not exist in outlets; row skipped.",
            )
            continue
        month_raw = row["Month"]
        month, month_status = parse_month(month_raw)
        if month is None:
            add_issue(
                issues, "error", "invalid_billing_month", "billing", f"line:{line_no}",
                f"Month {month_raw!r} is not YYYY-MM; row skipped.",
            )
            continue
        units, units_status = parse_non_negative_int(row["Units"])
        if units is None:
            add_issue(
                issues, "error", "invalid_billing_units", "billing", f"{outlet_code}@{month}",
                f"Units {row['Units']!r} is not a non-negative integer; row skipped.",
            )
            continue
        value, value_status = parse_non_negative_int(row["Value"])
        if value is None:
            add_issue(
                issues, "error", "invalid_billing_value", "billing", f"{outlet_code}@{month}",
                f"Value {row['Value']!r} is not a non-negative integer; row skipped.",
            )
            continue
        key = (outlet_code, month)
        if key in billing:
            existing = billing[key]
            if existing["units"] == units and existing["value"] == value:
                add_issue(
                    issues, "warning", "duplicate_billing_identical", "billing",
                    f"{outlet_code}@{month}",
                    f"Duplicate identical billing row at line {line_no}; extra row skipped.",
                )
            else:
                add_issue(
                    issues, "error", "conflicting_billing_duplicate", "billing",
                    f"{outlet_code}@{month}",
                    f"Conflicting duplicate billing row at line {line_no}; first occurrence kept.",
                )
            continue
        if (units == 0) != (value == 0):
            add_issue(
                issues, "warning", "billing_zero_mismatch", "billing",
                f"{outlet_code}@{month}",
                f"Units={units} and Value={value} disagree about whether this is an explicit zero; values kept as supplied.",
            )
        billing[key] = {
            "outlet_code": outlet_code,
            "month": month,
            "units": units,
            "value": value,
        }
    return billing


def _normalize_visits(
    rows: Iterable[tuple[int, dict[str, str]]],
    bdms: dict[str, dict[str, Any]],
    outlets: dict[str, dict[str, Any]],
    issues: list[dict[str, str]],
) -> dict[str, dict[str, Any]]:
    visits: dict[str, dict[str, Any]] = {}
    signatures: dict[str, tuple[str, ...]] = {}
    for line_no, row in rows:
        visit_id = collapse_ws(row["Visit ID"])
        if not visit_id:
            add_issue(
                issues, "error", "invalid_visit_id", "visit-log.csv", f"line:{line_no}",
                "Blank Visit ID; row skipped.",
            )
            continue
        signature = tuple(row[col] for col in EXPECTED_HEADERS["visit-log.csv"])
        if visit_id in signatures:
            if signature == signatures[visit_id]:
                add_issue(
                    issues, "warning", "duplicate_visit_identical", "visit", visit_id,
                    f"Duplicate identical visit row at line {line_no}; extra row skipped.",
                )
            else:
                add_issue(
                    issues, "error", "conflicting_visit_duplicate", "visit", visit_id,
                    f"Conflicting duplicate Visit ID at line {line_no}; first occurrence kept.",
                )
            continue
        signatures[visit_id] = signature

        bdm_code = collapse_ws(row["BDM Code"])
        outlet_code = collapse_ws(row["Outlet Code"])
        if bdm_code not in bdms:
            add_issue(
                issues, "error", "orphan_visit_bdm", "visit", visit_id,
                f"BDM Code {bdm_code!r} at line {line_no} does not exist; visit skipped.",
            )
            continue
        if outlet_code not in outlets:
            add_issue(
                issues, "error", "orphan_visit_outlet", "visit", visit_id,
                f"Outlet Code {outlet_code!r} at line {line_no} does not exist; visit skipped.",
            )
            continue

        visit_date_raw = row["Visit Date"]
        visit_date, date_format, date_status = parse_date_supported(
            visit_date_raw, allow_dd_mon_yy=False
        )
        if visit_date is None:
            add_issue(
                issues, "error", "invalid_visit_date", "visit", visit_id,
                f"Visit Date {visit_date_raw!r} at line {line_no} is missing or not in a supported format; visit skipped.",
            )
            continue

        check_in_minutes, check_in_status = parse_check_in(row["Check In"])
        if check_in_status == "invalid":
            add_issue(
                issues, "warning", "invalid_check_in", "visit", visit_id,
                f"Check In {row['Check In']!r} is not HH:MM; imported with no check-in time.",
            )
        duration_minutes, duration_status = parse_non_negative_int(row["Duration (mins)"])
        if duration_status == "invalid":
            add_issue(
                issues, "warning", "invalid_duration", "visit", visit_id,
                f"Duration {row['Duration (mins)']!r} is not a non-negative integer; imported without duration.",
            )
        purpose_normalized, purpose_status = normalize_purpose(row["Purpose"])
        if purpose_status == "unknown":
            add_issue(
                issues, "warning", "unknown_visit_purpose", "visit", visit_id,
                f"Unrecognised purpose {row['Purpose']!r}; raw value kept as normalised purpose.",
            )

        bdm_name_raw = row["BDM Name"]
        if bdm_name_raw.strip() and normalize_key(bdm_name_raw) != normalize_key(bdms[bdm_code]["name"]):
            add_issue(
                issues, "warning", "visit_bdm_name_mismatch", "visit", visit_id,
                f"BDM Name {bdm_name_raw!r} differs from master name; joined by BDM Code.",
            )
        outlet_name_raw = row["Outlet Name"]
        master_name = outlets[outlet_code]["name"]
        if (
            outlet_name_raw.strip()
            and master_name
            and normalize_key(outlet_name_raw) != normalize_key(master_name)
        ):
            add_issue(
                issues, "warning", "visit_outlet_name_mismatch", "visit", visit_id,
                f"Outlet Name {outlet_name_raw!r} differs from master name; joined by Outlet Code.",
            )
        onboarded = outlets[outlet_code]["onboarded_date"]
        if onboarded and visit_date < onboarded:
            add_issue(
                issues, "warning", "visit_before_outlet_onboarding", "visit", visit_id,
                f"Visit date {visit_date} is before outlet onboarding date {onboarded}.",
            )
        joined = bdms[bdm_code]["joined_date"]
        if joined and visit_date < joined:
            add_issue(
                issues, "warning", "visit_before_bdm_joining", "visit", visit_id,
                f"Visit date {visit_date} is before BDM joining date {joined}.",
            )

        visits[visit_id] = {
            "visit_id": visit_id,
            "bdm_code": bdm_code,
            "bdm_name_raw": bdm_name_raw,
            "outlet_code": outlet_code,
            "outlet_name_raw": outlet_name_raw,
            "visit_date_raw": visit_date_raw,
            "visit_date": visit_date,
            "visit_date_format": date_format,
            "check_in_raw": row["Check In"],
            "check_in_minutes": check_in_minutes,
            "duration_raw": row["Duration (mins)"],
            "duration_minutes": duration_minutes,
            "purpose_raw": row["Purpose"],
            "purpose_normalized": purpose_normalized,
            "remarks_raw": row["Remarks"],
            "remarks": collapse_ws(row["Remarks"]),
        }
    return visits


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def _month_end(month: str) -> str:
    year, mon = (int(part) for part in month.split("-"))
    last_day = calendar.monthrange(year, mon)[1]
    return date(year, mon, last_day).isoformat()


def _db_counts(conn: sqlite3.Connection) -> dict[str, int]:
    def scalar(sql: str) -> int:
        row = conn.execute(sql).fetchone()
        return int(row[0]) if row and row[0] is not None else 0

    return {
        "bdms": scalar("SELECT COUNT(*) FROM bdms"),
        "outlets": scalar("SELECT COUNT(*) FROM outlets"),
        "assigned_outlets": scalar(
            "SELECT COUNT(*) FROM outlets WHERE territory_status = 'assigned'"
        ),
        "unassigned_outlets": scalar(
            "SELECT COUNT(*) FROM outlets WHERE territory_status <> 'assigned'"
        ),
        "billing_rows": scalar("SELECT COUNT(*) FROM billing_monthly"),
        "billed_outlets": scalar(
            "SELECT COUNT(DISTINCT outlet_code) FROM billing_monthly"
        ),
        "historical_visits": scalar("SELECT COUNT(*) FROM historical_visits"),
        "suspected_duplicate_outlets": scalar(
            "SELECT COUNT(*) FROM outlets WHERE possible_duplicate_of IS NOT NULL"
        ),
        "app_visits": scalar("SELECT COUNT(*) FROM app_visits"),
        "commitments": scalar("SELECT COUNT(*) FROM commitments"),
    }


def _latest_run_issues_summary(conn: sqlite3.Connection) -> tuple[int, dict[str, int], dict[str, int]]:
    run = conn.execute("SELECT id FROM import_runs ORDER BY id DESC LIMIT 1").fetchone()
    if not run:
        return 0, {}, {}
    rows = conn.execute(
        "SELECT severity, category, COUNT(*) AS n FROM import_issues "
        "WHERE run_id = ? GROUP BY severity, category",
        (run["id"],),
    ).fetchall()
    by_category: Counter[str] = Counter()
    by_severity: Counter[str] = Counter()
    total = 0
    for row in rows:
        n = int(row["n"])
        by_category[row["category"]] += n
        by_severity[row["severity"]] += n
        total += n
    return total, dict(sorted(by_category.items())), dict(sorted(by_severity.items()))


def import_dataset(
    data_dir: Path | str | None = None,
    db_path: Path | str | None = None,
    *,
    force: bool = False,
) -> ImportSummary:
    data_path = Path(data_dir) if data_dir is not None else get_dataset_dir()
    database_path = Path(db_path) if db_path is not None else get_db_path()

    dataset_hash = compute_dataset_hash(data_path)
    init_db(database_path)

    conn = connect(database_path)
    try:
        existing_hash = get_meta(conn, "dataset_hash")
        existing_counts = _db_counts(conn)
        if (
            not force
            and existing_hash == dataset_hash
            and existing_counts["bdms"] > 0
            and existing_counts["outlets"] > 0
        ):
            issue_count, by_category, by_severity = _latest_run_issues_summary(conn)
            return ImportSummary(
                skipped=True,
                dataset_hash=dataset_hash,
                run_id=None,
                counts=existing_counts,
                issue_count=issue_count,
                issues_by_category=by_category,
                issues_by_severity=by_severity,
                message="Dataset unchanged; import skipped. Existing data preserved.",
            )
    finally:
        conn.close()

    issues: list[dict[str, str]] = []
    bdm_rows = read_table(data_path, "bdms.csv", issues)
    outlet_rows = read_table(data_path, "outlets.csv", issues)
    billing_rows = read_table(data_path, "billing-monthly.csv", issues)
    visit_rows = read_table(data_path, "visit-log.csv", issues)

    bdms = _normalize_bdms(bdm_rows, issues)
    territory_index = _territory_index(bdms, issues)
    outlets, _duplicates = _normalize_outlets(outlet_rows, territory_index, issues)
    billing = _normalize_billing(billing_rows, outlets, issues)
    visits = _normalize_visits(visit_rows, bdms, outlets, issues)

    started_at = utc_now()
    conn = connect(database_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run_cursor = conn.execute(
            "INSERT INTO import_runs(started_at, finished_at, dataset_hash, forced, status, summary_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (started_at, started_at, dataset_hash, 1 if force else 0, "running", "{}"),
        )
        run_id = int(run_cursor.lastrowid)

        for bdm in bdms.values():
            _upsert(conn, "bdms", bdm, "bdm_code")
        for outlet in outlets.values():
            _upsert(conn, "outlets", outlet, "outlet_code")

        # Source-owned child tables are replaced atomically. User-entered
        # app_visits and commitments are never deleted here.
        conn.execute("DELETE FROM billing_monthly")
        conn.executemany(
            "INSERT INTO billing_monthly(outlet_code, month, units, value) VALUES (?, ?, ?, ?)",
            [
                (item["outlet_code"], item["month"], item["units"], item["value"])
                for item in billing.values()
            ],
        )
        conn.execute("DELETE FROM historical_visits")
        conn.executemany(
            "INSERT INTO historical_visits("
            "visit_id, bdm_code, bdm_name_raw, outlet_code, outlet_name_raw, "
            "visit_date_raw, visit_date, visit_date_format, check_in_raw, check_in_minutes, "
            "duration_raw, duration_minutes, purpose_raw, purpose_normalized, remarks_raw, remarks"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    item["visit_id"], item["bdm_code"], item["bdm_name_raw"],
                    item["outlet_code"], item["outlet_name_raw"], item["visit_date_raw"],
                    item["visit_date"], item["visit_date_format"], item["check_in_raw"],
                    item["check_in_minutes"], item["duration_raw"],
                    item["duration_minutes"], item["purpose_raw"],
                    item["purpose_normalized"], item["remarks_raw"], item["remarks"],
                )
                for item in visits.values()
            ],
        )

        conn.executemany(
            "INSERT INTO import_issues(run_id, severity, category, entity, entity_id, detail) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    run_id, issue["severity"], issue["category"], issue["entity"],
                    issue["entity_id"], issue["detail"],
                )
                for issue in issues
            ],
        )

        latest_reporting_month = max((item["month"] for item in billing.values()), default="")
        latest_visit_date = max((item["visit_date"] for item in visits.values()), default="")
        as_of_candidates = [value for value in (latest_visit_date,) if value]
        if latest_reporting_month:
            as_of_candidates.append(_month_end(latest_reporting_month))
        data_as_of = max(as_of_candidates) if as_of_candidates else ""

        set_meta(conn, "dataset_hash", dataset_hash)
        set_meta(conn, "imported_at", started_at)
        set_meta(conn, "latest_reporting_month", latest_reporting_month)
        set_meta(conn, "latest_visit_date", latest_visit_date)
        set_meta(conn, "data_as_of", data_as_of)
        set_meta(conn, "source_counts_json", json.dumps(
            {
                "bdms": len(bdms),
                "outlets": len(outlets),
                "billing_monthly": len(billing),
                "historical_visits": len(visits),
                "issues": len(issues),
            },
            sort_keys=True,
        ))

        counts = _db_counts(conn)
        by_category = dict(sorted(Counter(i["category"] for i in issues).items()))
        by_severity = dict(sorted(Counter(i["severity"] for i in issues).items()))
        finished_at = utc_now()
        summary = ImportSummary(
            skipped=False,
            dataset_hash=dataset_hash,
            run_id=run_id,
            counts=counts,
            issue_count=len(issues),
            issues_by_category=by_category,
            issues_by_severity=by_severity,
            message="Import complete.",
        )
        conn.execute(
            "UPDATE import_runs SET finished_at = ?, status = ?, summary_json = ? WHERE id = ?",
            (finished_at, "completed", json.dumps(summary.to_dict(), sort_keys=True), run_id),
        )
        conn.commit()
        return summary
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_import_issues(
    db_path: Path | str | None = None, *, limit: int = 500
) -> list[dict[str, str]]:
    database_path = Path(db_path) if db_path is not None else get_db_path()
    conn = connect(database_path)
    try:
        latest = conn.execute("SELECT MAX(id) AS id FROM import_runs").fetchone()
        if not latest or latest["id"] is None:
            return []
        rows = conn.execute(
            "SELECT severity, category, entity, entity_id, detail FROM import_issues "
            "WHERE run_id = ? ORDER BY id LIMIT ?",
            (latest["id"], limit),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Import Visit Companion CSV datasets into SQLite.")
    parser.add_argument("--data-dir", default=None, help="Directory containing the four CSVs.")
    parser.add_argument("--db", default=None, help="Path to SQLite database file.")
    parser.add_argument(
        "--force", action="store_true",
        help="Re-import even when the dataset hash is unchanged (idempotent).",
    )
    parser.add_argument("--quiet", action="store_true", help="Only print the JSON summary.")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO, format="%(message)s")
    try:
        summary = import_dataset(args.data_dir, args.db, force=args.force)
    except (ImportFileError, OSError, sqlite3.Error, ValueError) as exc:
        logger.error("Import failed: %s", exc)
        return 1

    if not args.quiet:
        logger.info("[import] %s", summary.message)
        logger.info(
            "[import] bdms=%s outlets=%s (assigned=%s, unassigned=%s) billing_rows=%s "
            "billed_outlets=%s historical_visits=%s suspected_duplicates=%s issues=%s",
            summary.counts.get("bdms"),
            summary.counts.get("outlets"),
            summary.counts.get("assigned_outlets"),
            summary.counts.get("unassigned_outlets"),
            summary.counts.get("billing_rows"),
            summary.counts.get("billed_outlets"),
            summary.counts.get("historical_visits"),
            summary.counts.get("suspected_duplicate_outlets"),
            summary.issue_count,
        )
        if summary.issues_by_severity:
            logger.info("[import] issues by severity: %s", summary.issues_by_severity)
        if summary.issues_by_category:
            logger.info("[import] issues by category: %s", summary.issues_by_category)
    print(json.dumps(summary.to_dict(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
