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


# ---------------------------------------------------------------------------
# Visit verification configuration (demo defaults, override with env vars)
# ---------------------------------------------------------------------------


def _int_env(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


def get_evidence_dir() -> Path:
    """Private evidence storage directory; never inside the frontend public tree."""
    raw = os.getenv("EVIDENCE_DIR", "").strip()
    if raw:
        return Path(raw).resolve()
    return (get_db_path().parent / "evidence").resolve()


def get_evidence_max_upload_bytes() -> int:
    return _int_env("EVIDENCE_MAX_UPLOAD_BYTES", 5 * 1024 * 1024, minimum=1024)


def get_evidence_retention_days() -> int:
    return _int_env("EVIDENCE_RETENTION_DAYS", 365, minimum=1)


def get_proximity_threshold_m() -> int:
    return _int_env("PROXIMITY_THRESHOLD_M", 150, minimum=1)


def get_max_usable_accuracy_m() -> int:
    return _int_env("MAX_USABLE_ACCURACY_M", 100, minimum=1)


def get_phash_similarity_threshold() -> int:
    # Hamming distance out of 64 bits; lower is stricter.
    return _int_env("PHASH_SIMILARITY_THRESHOLD", 6, minimum=0)


def get_capture_session_ttl_seconds() -> int:
    return _int_env("CAPTURE_SESSION_TTL_SECONDS", 600, minimum=30)


def get_otp_ttl_seconds() -> int:
    return _int_env("OTP_TTL_SECONDS", 300, minimum=30)


def get_otp_max_attempts() -> int:
    return _int_env("OTP_MAX_ATTEMPTS", 5, minimum=1)


def get_otp_resend_cooldown_seconds() -> int:
    return _int_env("OTP_RESEND_COOLDOWN_SECONDS", 30, minimum=1)


def get_otp_max_sends() -> int:
    return _int_env("OTP_MAX_SENDS", 4, minimum=1)


def get_otp_hmac_key() -> bytes:
    # Local hackathon default. Production must inject a secret from a secret store.
    raw = os.getenv("OTP_HMAC_KEY", "").strip() or "visit-companion-demo-otp-key-not-for-production"
    return raw.encode("utf-8")


# ---------------------------------------------------------------------------
# Conversation recording, transcription and AI analysis configuration
# ---------------------------------------------------------------------------


def get_conversation_audio_dir() -> Path:
    """Private conversation-audio storage; never inside the frontend public tree."""
    raw = os.getenv("CONVERSATION_AUDIO_DIR", "").strip()
    if raw:
        return Path(raw).resolve()
    return (get_db_path().parent / "conversations").resolve()


def get_conversation_max_upload_bytes() -> int:
    return _int_env("CONVERSATION_AUDIO_MAX_UPLOAD_BYTES", 25 * 1024 * 1024, minimum=1024)


def get_conversation_retention_days() -> int:
    return _int_env("CONVERSATION_RETENTION_DAYS", 180, minimum=1)


def get_conversation_max_duration_seconds() -> int:
    return _int_env("CONVERSATION_MAX_DURATION_SECONDS", 3600, minimum=10)


def get_transcription_provider_name() -> str:
    return (os.getenv("TRANSCRIPTION_PROVIDER", "").strip() or "mock").lower()


def get_intelligence_provider_name() -> str:
    return (os.getenv("CONVERSATION_INTELLIGENCE_PROVIDER", "").strip() or "mock").lower()


def get_conversation_pii_redaction_enabled() -> bool:
    raw = os.getenv("CONVERSATION_PII_REDACTION", "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    return True
