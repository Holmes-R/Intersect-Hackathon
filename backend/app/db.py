"""SQLite connection helpers and schema.

Source-imported tables (bdms, outlets, billing_monthly, historical_visits) are
kept separate from demo user-entered tables (app_visits, commitments). The
importer owns the former and never touches the latter.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .config import get_db_path

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bdms (
    bdm_code TEXT PRIMARY KEY,
    name_raw TEXT NOT NULL,
    name TEXT NOT NULL,
    territory_raw TEXT NOT NULL,
    territory TEXT,
    phone_raw TEXT NOT NULL,
    phone_normalized TEXT,
    phone_status TEXT NOT NULL,
    joined_raw TEXT NOT NULL,
    joined_date TEXT,
    joined_format TEXT,
    joined_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outlets (
    outlet_code TEXT PRIMARY KEY,
    outlet_name_raw TEXT NOT NULL,
    name TEXT NOT NULL,
    name_missing INTEGER NOT NULL DEFAULT 0,
    outlet_type_raw TEXT NOT NULL,
    outlet_type TEXT NOT NULL,
    outlet_type_status TEXT NOT NULL,
    town_raw TEXT NOT NULL,
    town TEXT,
    owner_name_raw TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    phone_raw TEXT NOT NULL,
    phone_normalized TEXT,
    phone_status TEXT NOT NULL,
    onboarded_raw TEXT NOT NULL,
    onboarded_date TEXT,
    onboarded_format TEXT,
    onboarded_status TEXT NOT NULL,
    credit_terms_raw TEXT NOT NULL,
    credit_terms_normalized TEXT,
    credit_days INTEGER,
    credit_kind TEXT NOT NULL,
    credit_status TEXT NOT NULL,
    latitude_raw TEXT NOT NULL,
    longitude_raw TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    location_status TEXT NOT NULL,
    status_raw TEXT NOT NULL,
    status TEXT,
    status_normalization TEXT NOT NULL,
    assigned_bdm_code TEXT REFERENCES bdms(bdm_code),
    territory_status TEXT NOT NULL,
    possible_duplicate_of TEXT,
    duplicate_evidence TEXT
);

CREATE INDEX IF NOT EXISTS idx_outlets_assigned_bdm
    ON outlets(assigned_bdm_code);
CREATE INDEX IF NOT EXISTS idx_outlets_town
    ON outlets(town);

CREATE TABLE IF NOT EXISTS billing_monthly (
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    month TEXT NOT NULL,
    units INTEGER NOT NULL CHECK (units >= 0),
    value INTEGER NOT NULL CHECK (value >= 0),
    PRIMARY KEY (outlet_code, month)
);

CREATE INDEX IF NOT EXISTS idx_billing_month
    ON billing_monthly(month);

CREATE TABLE IF NOT EXISTS historical_visits (
    visit_id TEXT PRIMARY KEY,
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    bdm_name_raw TEXT NOT NULL,
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    outlet_name_raw TEXT NOT NULL,
    visit_date_raw TEXT NOT NULL,
    visit_date TEXT NOT NULL,
    visit_date_format TEXT NOT NULL,
    check_in_raw TEXT NOT NULL,
    check_in_minutes INTEGER,
    duration_raw TEXT NOT NULL,
    duration_minutes INTEGER,
    purpose_raw TEXT NOT NULL,
    purpose_normalized TEXT,
    remarks_raw TEXT NOT NULL,
    remarks TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_hist_bdm_date
    ON historical_visits(bdm_code, visit_date);
CREATE INDEX IF NOT EXISTS idx_hist_outlet_date
    ON historical_visits(outlet_code, visit_date);

CREATE TABLE IF NOT EXISTS app_visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_ref TEXT UNIQUE,
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    visit_date TEXT NOT NULL,
    outcome_tag TEXT,
    outcome_note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    client_request_id TEXT,
    workflow_outcome TEXT,
    blocker TEXT,
    order_interest TEXT,
    collection_discussion TEXT,
    collection_note TEXT,
    agreed_action TEXT,
    responsible_person TEXT,
    follow_up_date TEXT,
    confirmation_method TEXT,
    qr_source TEXT,
    confirmation_qr_payload TEXT,
    manual_reason TEXT,
    location_status TEXT,
    location_latitude REAL,
    location_longitude REAL,
    location_accuracy_m REAL,
    location_captured_at TEXT,
    missing_photo_reason TEXT,
    missing_location_reason TEXT,
    acknowledgement_status TEXT NOT NULL DEFAULT 'not_requested',
    acknowledgement_ref TEXT,
    acknowledgement_note TEXT,
    review_status TEXT NOT NULL DEFAULT 'unreviewed',
    review_note TEXT,
    reviewed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_app_visits_bdm
    ON app_visits(bdm_code, visit_date);
CREATE INDEX IF NOT EXISTS idx_app_visits_outlet
    ON app_visits(outlet_code, visit_date);

CREATE TABLE IF NOT EXISTS commitments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    commitment_ref TEXT UNIQUE,
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    source_visit_id INTEGER REFERENCES app_visits(id),
    description TEXT NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    completed_visit_id INTEGER REFERENCES app_visits(id),
    completion_note TEXT,
    responsible_person TEXT,
    previous_due_date TEXT,
    reschedule_reason TEXT,
    rescheduled_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_commitments_bdm_status
    ON commitments(bdm_code, status, due_date);
CREATE INDEX IF NOT EXISTS idx_commitments_outlet
    ON commitments(outlet_code, status);

CREATE TABLE IF NOT EXISTS import_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    dataset_hash TEXT NOT NULL,
    forced INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    summary_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS import_issues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES import_runs(id),
    severity TEXT NOT NULL CHECK (severity IN ('error', 'warning', 'info')),
    category TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    detail TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_import_issues_category
    ON import_issues(category);

-- User-owned My Day planning tables. The importer never deletes these.
CREATE TABLE IF NOT EXISTS my_day_plan_items (
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    plan_date TEXT NOT NULL,
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    position INTEGER NOT NULL CHECK (position >= 0),
    source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('suggested', 'manual')),
    added_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (bdm_code, plan_date, outlet_code)
);

CREATE INDEX IF NOT EXISTS idx_my_day_plan_order
    ON my_day_plan_items(bdm_code, plan_date, position);

CREATE TABLE IF NOT EXISTS my_day_dismissals (
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    note TEXT,
    dismissed_at TEXT NOT NULL,
    PRIMARY KEY (bdm_code, outlet_code)
);

CREATE INDEX IF NOT EXISTS idx_my_day_dismissals_bdm
    ON my_day_dismissals(bdm_code, dismissed_at);

CREATE TABLE IF NOT EXISTS my_day_rule_settings (
    bdm_code TEXT PRIMARY KEY REFERENCES bdms(bdm_code),
    settings_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Short-lived capture sessions and private visit evidence.
CREATE TABLE IF NOT EXISTS capture_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    client_request_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_used_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_capture_sessions_bdm_client
    ON capture_sessions(bdm_code, client_request_id);

CREATE TABLE IF NOT EXISTS visit_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_ref TEXT UNIQUE,
    visit_id INTEGER REFERENCES app_visits(id),
    client_request_id TEXT NOT NULL,
    client_capture_id TEXT NOT NULL,
    capture_session_id INTEGER NOT NULL REFERENCES capture_sessions(id),
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    category TEXT NOT NULL CHECK (category IN ('bdm_photo', 'shop_evidence')),
    storage_name TEXT NOT NULL UNIQUE,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    sha256 TEXT NOT NULL,
    phash TEXT,
    width INTEGER,
    height INTEGER,
    captured_at_client TEXT NOT NULL,
    received_at_server TEXT NOT NULL,
    location_status TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    accuracy_m REAL,
    location_captured_at TEXT,
    distance_m REAL,
    proximity_status TEXT NOT NULL,
    duplicate_status TEXT NOT NULL DEFAULT 'none',
    duplicate_of_evidence_id INTEGER REFERENCES visit_evidence(id),
    similarity_hamming INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE (bdm_code, client_request_id, client_capture_id)
);

CREATE INDEX IF NOT EXISTS idx_visit_evidence_visit
    ON visit_evidence(visit_id, id);
CREATE INDEX IF NOT EXISTS idx_visit_evidence_sha
    ON visit_evidence(sha256);
CREATE INDEX IF NOT EXISTS idx_visit_evidence_bdm_client
    ON visit_evidence(bdm_code, client_request_id);

-- Shopkeeper OTP acknowledgement challenges (local simulated provider).
CREATE TABLE IF NOT EXISTS otp_challenges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    challenge_ref TEXT NOT NULL UNIQUE,
    bdm_code TEXT NOT NULL REFERENCES bdms(bdm_code),
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    client_request_id TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'simulated',
    summary_text TEXT NOT NULL,
    summary_hash TEXT NOT NULL,
    contact_phone_masked TEXT,
    contact_status TEXT NOT NULL,
    otp_hash TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL,
    sends INTEGER NOT NULL DEFAULT 0,
    last_sent_at TEXT,
    expires_at TEXT,
    verified_at TEXT,
    invalidated_at TEXT,
    used_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_otp_challenges_bdm_client
    ON otp_challenges(bdm_code, client_request_id, id);

CREATE TABLE IF NOT EXISTS simulated_otp_deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    challenge_ref TEXT NOT NULL REFERENCES otp_challenges(challenge_ref),
    outlet_code TEXT NOT NULL REFERENCES outlets(outlet_code),
    contact_phone_masked TEXT,
    summary_text TEXT NOT NULL,
    otp_code TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sim_deliveries_challenge
    ON simulated_otp_deliveries(challenge_ref, id);
"""


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "app_visits": [
        ("client_request_id", "TEXT"),
        ("workflow_outcome", "TEXT"),
        ("blocker", "TEXT"),
        ("order_interest", "TEXT"),
        ("collection_discussion", "TEXT"),
        ("collection_note", "TEXT"),
        ("agreed_action", "TEXT"),
        ("responsible_person", "TEXT"),
        ("follow_up_date", "TEXT"),
        ("confirmation_method", "TEXT"),
        ("qr_source", "TEXT"),
        ("confirmation_qr_payload", "TEXT"),
        ("manual_reason", "TEXT"),
        ("location_status", "TEXT"),
        ("location_latitude", "REAL"),
        ("location_longitude", "REAL"),
        ("location_accuracy_m", "REAL"),
        ("location_captured_at", "TEXT"),
        ("missing_photo_reason", "TEXT"),
        ("missing_location_reason", "TEXT"),
        ("acknowledgement_status", "TEXT NOT NULL DEFAULT 'not_requested'"),
        ("acknowledgement_ref", "TEXT"),
        ("acknowledgement_note", "TEXT"),
        ("review_status", "TEXT NOT NULL DEFAULT 'unreviewed'"),
        ("review_note", "TEXT"),
        ("reviewed_at", "TEXT"),
    ],
    "commitments": [
        ("responsible_person", "TEXT"),
        ("previous_due_date", "TEXT"),
        ("reschedule_reason", "TEXT"),
        ("rescheduled_at", "TEXT"),
    ],
}


def _migrate(conn: sqlite3.Connection) -> None:
    """Additive migrations for databases created before the workflow columns."""
    for table, columns in _MIGRATIONS.items():
        existing = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for name, column_type in columns:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {column_type}")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_app_visits_idempotency "
        "ON app_visits(bdm_code, client_request_id) "
        "WHERE client_request_id IS NOT NULL"
    )


def init_db(db_path: Path | str | None = None) -> None:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.commit()
    finally:
        conn.close()


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def get_all_meta(conn: sqlite3.Connection) -> dict[str, str]:
    return {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM meta")}


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
