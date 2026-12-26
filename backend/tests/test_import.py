"""Importer tests: idempotency, joins, territory assumptions, conflicts."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.importer import import_dataset
from tests.conftest import DATASET_DIR, write_mini_dataset


def _conn(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _issue_categories(db_path: Path) -> dict[str, int]:
    conn = _conn(db_path)
    try:
        run_id = conn.execute("SELECT MAX(id) FROM import_runs").fetchone()[0]
        rows = conn.execute(
            "SELECT category, COUNT(*) AS n FROM import_issues WHERE run_id = ? GROUP BY category",
            (run_id,),
        ).fetchall()
        return {row["category"]: int(row["n"]) for row in rows}
    finally:
        conn.close()


def test_real_dataset_import_counts_and_issues(tmp_path: Path) -> None:
    db_path = tmp_path / "real.db"
    summary = import_dataset(DATASET_DIR, db_path)
    assert summary.skipped is False
    assert summary.counts["bdms"] == 12
    assert summary.counts["outlets"] == 820
    assert summary.counts["assigned_outlets"] == 820
    assert summary.counts["unassigned_outlets"] == 0
    assert summary.counts["billing_rows"] == 2142
    assert summary.counts["billed_outlets"] == 492
    assert summary.counts["historical_visits"] == 5904
    assert summary.counts["suspected_duplicate_outlets"] == 23
    assert summary.counts["app_visits"] == 0
    assert summary.counts["commitments"] == 0
    # Only the 9 missing names and 23 suspected duplicates are flagged in this
    # clean dataset; nothing invalid slipped through silently.
    assert summary.issues_by_category == {
        "missing_outlet_name": 9,
        "suspected_duplicate_outlet": 23,
    }

    conn = _conn(db_path)
    try:
        meta = {row["key"]: row["value"] for row in conn.execute("SELECT * FROM meta")}
        assert meta["latest_reporting_month"] == "2026-07"
        assert meta["latest_visit_date"] == "2026-07-31"
        assert meta["data_as_of"] == "2026-07-31"
        # Town assumption: raw aliases map to canonical city and BDM owner.
        row = conn.execute(
            "SELECT town, town_raw, assigned_bdm_code FROM outlets WHERE outlet_code = 'OA0011'"
        ).fetchone()
        assert row["town"] == "Vellore"
        assert row["assigned_bdm_code"] == "BDM005"
        aliases = conn.execute(
            "SELECT COUNT(*) FROM outlets WHERE town_raw IN ('Madras', 'Cbe', 'Trichy', 'Tirupur', 'Nellai', 'Mdu', 'Tanjore')"
        ).fetchone()[0]
        assert aliases > 0
        assert conn.execute(
            "SELECT COUNT(*) FROM outlets WHERE town IS NULL"
        ).fetchone()[0] == 0
        # Raw and normalised values are both retained.
        row = conn.execute(
            "SELECT status, status_raw, credit_days, credit_terms_raw, phone_raw, phone_normalized, phone_status "
            "FROM outlets WHERE outlet_code = 'OA0011'"
        ).fetchone()
        assert row["status"] == "Inactive" and row["status_raw"] == "Inactive"
        assert row["credit_days"] is None and row["credit_terms_raw"] == ""
        assert row["phone_raw"] == "0" and row["phone_normalized"] is None
        assert row["phone_status"] == "placeholder"
        valid = conn.execute(
            "SELECT phone_raw, phone_normalized, phone_status, credit_days FROM outlets WHERE outlet_code = 'OA0012'"
        ).fetchone()
        assert valid["phone_raw"] == "6073507339"
        assert valid["phone_normalized"] == "+916073507339"
        assert valid["phone_status"] == "valid"
        assert isinstance(valid["phone_normalized"], str)
        assert valid["credit_days"] == 30
        # Identifier joins: every billing and visit row resolves to master codes.
        assert conn.execute(
            "SELECT COUNT(*) FROM billing_monthly b LEFT JOIN outlets o USING(outlet_code) WHERE o.outlet_code IS NULL"
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM historical_visits v "
            "LEFT JOIN bdms b ON b.bdm_code = v.bdm_code "
            "LEFT JOIN outlets o ON o.outlet_code = v.outlet_code "
            "WHERE b.bdm_code IS NULL OR o.outlet_code IS NULL"
        ).fetchone()[0] == 0
        # Missing billing rows are absent, never synthesised as zero.
        assert conn.execute(
            "SELECT COUNT(*) FROM billing_monthly WHERE outlet_code = 'OA0011'"
        ).fetchone()[0] == 6
        assert conn.execute(
            "SELECT COUNT(*) FROM billing_monthly WHERE outlet_code = 'OA0002'"
        ).fetchone()[0] == 0
        # Explicit zeros from the CSV remain distinct rows.
        assert conn.execute(
            "SELECT COUNT(*) FROM billing_monthly WHERE units = 0 AND value = 0"
        ).fetchone()[0] == 41
    finally:
        conn.close()


def test_reimport_is_skipped_and_force_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "idem.db"
    first = import_dataset(DATASET_DIR, db_path)
    second = import_dataset(DATASET_DIR, db_path)
    assert second.skipped is True
    assert second.counts == first.counts
    assert second.issue_count == first.issue_count
    assert len(second.issues_by_category) == len(first.issues_by_category)

    third = import_dataset(DATASET_DIR, db_path, force=True)
    assert third.skipped is False
    assert third.counts == first.counts
    assert third.issue_count == first.issue_count

    conn = _conn(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM import_runs").fetchone()[0] == 2
        # Latest run owns the current issue set; no duplicated issues.
        latest_run = conn.execute("SELECT MAX(id) FROM import_runs").fetchone()[0]
        assert conn.execute(
            "SELECT COUNT(*) FROM import_issues WHERE run_id = ?", (latest_run,)
        ).fetchone()[0] == first.issue_count
        assert conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0] == 820
        assert conn.execute("SELECT COUNT(*) FROM billing_monthly").fetchone()[0] == 2142
    finally:
        conn.close()


def test_force_reimport_preserves_user_entered_data(tmp_path: Path) -> None:
    db_path = tmp_path / "preserve.db"
    import_dataset(DATASET_DIR, db_path)
    conn = _conn(db_path)
    try:
        conn.execute(
            "INSERT INTO app_visits(visit_ref, bdm_code, outlet_code, visit_date, outcome_tag, outcome_note, created_at) "
            "VALUES ('APP-TEST', 'BDM008', 'OA0014', '2026-08-01', 'follow_up_needed', 'Demo note', '2026-08-01T10:00:00+00:00')"
        )
        visit_id = conn.execute("SELECT id FROM app_visits WHERE visit_ref = 'APP-TEST'").fetchone()[0]
        conn.execute(
            "INSERT INTO commitments(commitment_ref, bdm_code, outlet_code, source_visit_id, description, due_date, status, created_at, updated_at) "
            "VALUES ('FU-TEST', 'BDM008', 'OA0014', ?, 'Call back', '2026-08-05', 'open', '2026-08-01T10:00:00+00:00', '2026-08-01T10:00:00+00:00')",
            (visit_id,),
        )
        conn.commit()
    finally:
        conn.close()

    summary = import_dataset(DATASET_DIR, db_path, force=True)
    assert summary.skipped is False
    assert summary.counts["app_visits"] == 1
    assert summary.counts["commitments"] == 1
    conn = _conn(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM app_visits").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM commitments").fetchone()[0] == 1
        assert conn.execute("SELECT outcome_note FROM app_visits").fetchone()[0] == "Demo note"
        assert conn.execute("SELECT description FROM commitments").fetchone()[0] == "Call back"
        # Foreign keys intact after child-table replacement.
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_mini_dataset_flags_conflicts_orphans_and_invalids(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    db_path = tmp_path / "mini.db"
    write_mini_dataset(data_dir, include_conflicts=True)
    summary = import_dataset(data_dir, db_path)
    issues = _issue_categories(db_path)

    expected_present = [
        "conflicting_outlet_duplicate",
        "duplicate_outlet_identical",
        "invalid_onboarded_date",
        "invalid_credit_terms",
        "invalid_coordinates",
        "unknown_status",
        "unknown_outlet_type",
        "invalid_phone",
        "unmatched_town",
        "duplicate_bdm_identical",
        "conflicting_billing_duplicate",
        "orphan_billing_outlet",
        "invalid_billing_month",
        "conflicting_visit_duplicate",
        "duplicate_visit_identical",
        "orphan_visit_bdm",
        "orphan_visit_outlet",
        "invalid_visit_date",
        "invalid_check_in",
        "invalid_duration",
        "unknown_visit_purpose",
    ]
    for category in expected_present:
        assert issues.get(category, 0) >= 1, category

    conn = _conn(db_path)
    try:
        # Duplicate identifier: first occurrence wins, conflicting one is skipped.
        row = conn.execute(
            "SELECT name, owner_name FROM outlets WHERE outlet_code = 'OA0001'"
        ).fetchone()
        assert row["name"] == "Alpha Mobile"
        assert row["owner_name"] == "Owner A"
        # BDM rows: identical duplicate skipped; territory by alias.
        assert conn.execute("SELECT COUNT(*) FROM bdms").fetchone()[0] == 3
        assert conn.execute(
            "SELECT territory FROM bdms WHERE bdm_code = 'BDM003'"
        ).fetchone()[0] == "Chennai"
        # Ambiguous territory: BDM001 (Chennai) and BDM003 (Madras -> Chennai)
        # both claim the town, so Chennai outlets stay unassigned and visible.
        row = conn.execute(
            "SELECT town, assigned_bdm_code, territory_status FROM outlets WHERE outlet_code = 'OA0001'"
        ).fetchone()
        assert row["town"] == "Chennai"
        assert row["assigned_bdm_code"] is None
        assert row["territory_status"] == "ambiguous_territory"
        # Unmatched town -> explicit unassigned group, never silently assigned.
        row = conn.execute(
            "SELECT name, outlet_name_raw, town, town_raw, assigned_bdm_code, territory_status "
            "FROM outlets WHERE outlet_code = 'OA0002'"
        ).fetchone()
        assert row["town"] is None and row["town_raw"] == "Atlantis"
        assert row["assigned_bdm_code"] is None
        assert row["territory_status"] == "unmatched_town"
        assert row["name"] == "Beta Telecom"
        assert row["outlet_name_raw"] == "  Beta   Telecom  "
        # Whitespace, case and formats normalised while raw kept.
        row = conn.execute(
            "SELECT name, onboarded_date, onboarded_format, credit_terms_normalized, credit_kind, status, status_raw "
            "FROM outlets WHERE outlet_code = 'OA0002'"
        ).fetchone()
        assert row["name"] == "Beta Telecom"
        assert row["onboarded_date"] == "2021-07-22"
        assert row["onboarded_format"] == "DD-Mon-YY"
        assert row["credit_terms_normalized"] == "COD"
        assert row["status"] is None and row["status_raw"] == ""
        # Invalid row values preserved raw, normalized fields left NULL.
        row = conn.execute(
            "SELECT outlet_type, outlet_type_status, onboarded_date, onboarded_status, "
            "credit_terms_raw, credit_status, latitude, location_status, status, status_raw, status_normalization, "
            "phone_normalized, phone_status "
            "FROM outlets WHERE outlet_code = 'OA0003'"
        ).fetchone()
        assert row["outlet_type"] == "Unknown Type" and row["outlet_type_status"] == "unknown"
        assert row["onboarded_date"] is None and row["onboarded_status"] == "invalid"
        assert row["credit_terms_raw"] == "weekly" and row["credit_status"] == "invalid"
        assert row["latitude"] is None and row["location_status"] == "invalid"
        assert row["status_raw"] == "Paused" and row["status"] is None
        assert row["status_normalization"] == "unknown"
        assert row["phone_normalized"] is None and row["phone_status"] == "invalid"
        # Billing: conflict keeps first row; explicit zero kept; orphans/invalid months skipped.
        rows = conn.execute(
            "SELECT outlet_code, month, units, value FROM billing_monthly ORDER BY outlet_code, month"
        ).fetchall()
        assert [tuple(r) for r in rows] == [
            ("OA0001", "2026-02", 10, 620000),
            ("OA0002", "2026-02", 0, 0),
        ]
        assert conn.execute(
            "SELECT COUNT(*) FROM billing_monthly WHERE outlet_code = 'OA0999'"
        ).fetchone()[0] == 0
        # Visits: only the first valid V00001 survives (conflicting duplicate skipped).
        visits = conn.execute(
            "SELECT visit_id, visit_date, visit_date_format, check_in_minutes, duration_minutes, purpose_normalized "
            "FROM historical_visits ORDER BY visit_id"
        ).fetchall()
        assert [tuple(r) for r in visits] == [
            ("V00001", "2026-05-05", "DD/MM/YYYY", 600, 30, "Follow-up"),
            ("V00005", "2026-05-07", "YYYY-MM-DD", None, None, "Tea"),
        ]
        # Outlet name blank and code-only joins are preserved.
        row = conn.execute(
            "SELECT outlet_name_raw, bdm_name_raw, purpose_raw, remarks FROM historical_visits WHERE visit_id = 'V00005'"
        ).fetchone()
        assert row["outlet_name_raw"] == ""
        assert row["bdm_name_raw"] == "Bala M"
        assert row["purpose_raw"] == "Tea"
        assert summary.counts["historical_visits"] == 2
        assert summary.counts["billing_rows"] == 2
        assert summary.counts["unassigned_outlets"] == 3
    finally:
        conn.close()


def test_mini_dataset_clean_assignment_and_no_town_owner(tmp_path: Path) -> None:
    data_dir = tmp_path / "data_clean"
    db_path = tmp_path / "clean.db"
    write_mini_dataset(data_dir, include_conflicts=False)
    import_dataset(data_dir, db_path)
    conn = _conn(db_path)
    try:
        row = conn.execute(
            "SELECT town, assigned_bdm_code, territory_status FROM outlets WHERE outlet_code = 'OA0001'"
        ).fetchone()
        # Madras alias -> Chennai; BDM001 owns Chennai.
        assert row["town"] == "Chennai"
        assert row["assigned_bdm_code"] == "BDM001"
        assert row["territory_status"] == "assigned"
        # BDM002's territory "Atlantis" is unmatched, so OA0002 is unassigned.
        row = conn.execute(
            "SELECT town, assigned_bdm_code, territory_status FROM outlets WHERE outlet_code = 'OA0002'"
        ).fetchone()
        assert row["town"] is None
        assert row["assigned_bdm_code"] is None
        assert row["territory_status"] == "unmatched_town"
        assert conn.execute(
            "SELECT COUNT(*) FROM import_issues WHERE category = 'unmatched_town'"
        ).fetchone()[0] == 2
        # Visit stored with day-first date and explicit time.
        row = conn.execute(
            "SELECT visit_date, visit_date_format, check_in_minutes, duration_minutes FROM historical_visits"
        ).fetchone()
        assert tuple(row) == ("2026-05-05", "DD/MM/YYYY", 600, 30)
    finally:
        conn.close()


def test_import_issues_list_is_limited_to_latest_run(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    db_path = tmp_path / "latest.db"
    write_mini_dataset(data_dir, include_conflicts=True)
    import_dataset(data_dir, db_path)
    import_dataset(data_dir, db_path, force=True)
    conn = _conn(db_path)
    try:
        runs = conn.execute("SELECT id, status, summary_json FROM import_runs ORDER BY id").fetchall()
        assert len(runs) == 2
        assert all(run["status"] == "completed" for run in runs)
        assert json.loads(runs[0]["summary_json"])["counts"]["outlets"] == 3
    finally:
        conn.close()
