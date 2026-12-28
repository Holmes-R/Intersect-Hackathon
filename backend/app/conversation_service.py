"""Consent-gated conversation recording, private audio, transcript and AI review.

Security and honesty model:
- A recording can only be created against an explicit, stored consent record for
  the same demo BDM, outlet and visit draft (client_request_id).
- Audio bytes are stored in a private directory outside the frontend tree and
  served only to the owning demo BDM or the authorised manager demo review view.
- Every AI output is labelled as AI-generated/suggestion-only and cites a
  transcript excerpt that must actually exist in the transcript.
- BDM review/approval state is stored separately from BDM-confirmed visit fields.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import sqlite3
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from . import config
from . import contracts as c
from . import conversation_ai as ai
from . import workflow_config as wc

logger = logging.getLogger("visit_companion.conversations")

RECORDING_LIMITATION = (
    "Self-reported device recording uploaded by the BDM after explicit consent. It is "
    "supporting context only and is not proof of attendance, a conversation, a sale, a "
    "payment or authenticity. AI transcriptions and insights require BDM review."
)

CONVERSATION_DISCLOSURE = (
    "Conversation recordings, transcripts, AI insights and AI suggestions are supporting "
    "context only. They are not proof of attendance, a conversation, a sale, a payment or "
    "authenticity. AI outputs are labelled separately from BDM-confirmed visit fields."
)

ALLOWED_AUDIO_TYPES: dict[str, str] = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".mp4",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/aac": ".aac",
}

_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

SUGGESTION_FIELD_LABELS = ai.FIELD_LABELS
INSIGHT_CATEGORY_LABELS = ai.INSIGHT_LABELS
RECOMMENDATION_KIND_LABELS = ai.RECOMMENDATION_LABELS

_ISSUE_THEMES: list[tuple[str, str, tuple[str, ...]]] = [
    ("pricing_pressure", "Pricing / margin pressure", ("pricing_objection",)),
    ("stock_availability", "Stock / model availability concern", ("stock_concern",)),
    ("competitor_offers", "Competitor offers / pressure", ("competitor_mention",)),
    ("payment_collection", "Payment / collection follow-up", ("payment_collection",)),
]


class DomainValidationError(ValueError):
    """Invalid conversation workflow input."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _parse_iso(value: str) -> datetime:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError("Timestamp is required.")
    return datetime.fromisoformat(cleaned.replace("Z", "+00:00"))


def _require_bdm(conn: sqlite3.Connection, bdm_code: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM bdms WHERE bdm_code = ?", (bdm_code,)
    ).fetchone()
    if row is None:
        raise PermissionError("Unknown demo BDM identity.")
    return row


def _require_outlet(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> sqlite3.Row:
    from . import service as svc

    outlet, _ = svc._require_outlet_access(conn, bdm_code, outlet_code)
    return outlet


def _redact_pii(value: str) -> tuple[str, bool]:
    if not config.get_conversation_pii_redaction_enabled():
        return value, False
    changed = False
    redacted = _PHONE_RE.sub("[PHONE]", value)
    if redacted != value:
        changed = True
    redacted_email = _EMAIL_RE.sub("[EMAIL]", redacted)
    if redacted_email != redacted:
        changed = True
    return redacted_email, changed


# ---------------------------------------------------------------------------
# Row -> contract conversion
# ---------------------------------------------------------------------------


def _consent_response(row: sqlite3.Row, message: str = "") -> c.ConversationConsentResponse:
    return c.ConversationConsentResponse(
        id=int(row["id"]),
        consent_ref=row["consent_ref"],
        outlet_code=row["outlet_code"],
        client_request_id=row["client_request_id"],
        consent_given=True,
        consent_method=row["consent_method"],
        consent_text=row["consent_text"],
        consent_version=row["consent_version"],
        consented_at_client=row["consented_at_client"],
        received_at_server=row["received_at_server"],
        note=row["note"],
        message=message
        or "Explicit consent recorded. No recording can be uploaded without a stored consent.",
    )


def _audio_path(storage_name: str) -> Path:
    audio_dir = config.get_conversation_audio_dir().resolve()
    path = (audio_dir / storage_name).resolve()
    if path.parent != audio_dir:
        raise DomainValidationError("Invalid conversation audio storage path.")
    return path


def _recording_item(conn: sqlite3.Connection, row: sqlite3.Row) -> c.ConversationRecordingItem:
    consent = conn.execute(
        "SELECT consent_ref FROM conversation_consents WHERE id = ?",
        (int(row["consent_id"]),),
    ).fetchone()
    consent_ref = (
        consent["consent_ref"] if consent is not None else f"CS-{int(row['consent_id']):05d}"
    )
    available = False
    if row["audio_purged_at"] is None:
        try:
            available = _audio_path(row["storage_name"]).is_file()
        except DomainValidationError:
            available = False
    return c.ConversationRecordingItem(
        id=int(row["id"]),
        recording_ref=row["recording_ref"],
        consent_id=int(row["consent_id"]),
        consent_ref=consent_ref,
        visit_id=int(row["visit_id"]) if row["visit_id"] is not None else None,
        bdm_code=row["bdm_code"],
        outlet_code=row["outlet_code"],
        client_request_id=row["client_request_id"],
        mime_type=row["mime_type"],
        size_bytes=int(row["size_bytes"]),
        duration_seconds=float(row["duration_seconds"]),
        captured_at_client=row["captured_at_client"],
        received_at_server=row["received_at_server"],
        status=row["status"],
        audio_available=available,
        audio_endpoint=f"/api/conversations/recordings/{int(row['id'])}/audio",
        audio_purged_at=row["audio_purged_at"],
        created_at=row["created_at"],
        limitation=RECORDING_LIMITATION,
    )


def _transcript_item(row: sqlite3.Row) -> c.ConversationTranscriptItem:
    notice = (
        f"{row['provider_label']}. AI-generated transcription/translation; may be "
        "incomplete or wrong. Review and edit before relying on it."
    )
    if row["pii_redacted"]:
        notice += " Phone numbers and email addresses were masked as [PHONE]/[EMAIL]."
    if row["is_edited"] or row["translation_edited_flag"]:
        notice += " Edited by the BDM."
    return c.ConversationTranscriptItem(
        recording_id=int(row["recording_id"]),
        transcript=row["transcript_edited"],
        transcript_original=row["transcript_original"],
        translation=row["translation_edited"],
        translation_original=row["translation_original"],
        language=row["language"],
        language_label=row["language_label"],
        provider=row["provider"],
        provider_label=row["provider_label"],
        is_mock=bool(row["is_mock"]),
        is_edited=bool(row["is_edited"]),
        translation_edited=bool(row["translation_edited_flag"]),
        pii_redacted=bool(row["pii_redacted"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        notice=notice,
    )


def _insight_item(row: sqlite3.Row) -> c.ConversationInsightItem:
    category = row["category"]
    return c.ConversationInsightItem(
        id=int(row["id"]),
        category=category,
        category_label=row["category_label"]
        or INSIGHT_CATEGORY_LABELS.get(category, category),
        text=row["text"],
        excerpt=row["excerpt"],
        topic=row["topic"],
        order_index=int(row["order_index"]),
    )


def _suggestion_item(row: sqlite3.Row) -> c.ConversationFieldSuggestionItem:
    field_name = row["field_name"]
    return c.ConversationFieldSuggestionItem(
        id=int(row["id"]),
        field_name=field_name,
        field_label=row["field_label"]
        or SUGGESTION_FIELD_LABELS.get(field_name, field_name),
        suggested_value=row["suggested_value"],
        rationale=row["rationale"],
        excerpt=row["excerpt"],
        status=row["status"],
        final_value=row["final_value"],
        reviewed_at=row["reviewed_at"],
    )


def _recommendation_item(row: sqlite3.Row) -> c.ConversationFollowUpRecommendationItem:
    kind = row["kind"]
    return c.ConversationFollowUpRecommendationItem(
        id=int(row["id"]),
        kind=kind,
        kind_label=row["kind_label"] or RECOMMENDATION_KIND_LABELS.get(kind, kind),
        title=row["title"],
        detail=row["detail"],
        rationale=row["rationale"],
        excerpt=row["excerpt"],
        suggested_action=row["suggested_action"],
        suggested_responsible=row["suggested_responsible"],
        suggested_due_date=row["suggested_due_date"],
        status=row["status"],
        final_action=row["final_action"],
        final_responsible=row["final_responsible"],
        final_due_date=row["final_due_date"],
        commitment_id=int(row["commitment_id"]) if row["commitment_id"] is not None else None,
        reviewed_at=row["reviewed_at"],
    )


def _analysis_item(
    conn: sqlite3.Connection, row: Optional[sqlite3.Row]
) -> Optional[c.ConversationAnalysisItem]:
    if row is None:
        return None
    analysis_id = int(row["id"])
    insight_rows = conn.execute(
        "SELECT * FROM conversation_insights WHERE analysis_id = ? ORDER BY order_index ASC, id ASC",
        (analysis_id,),
    ).fetchall()
    suggestion_rows = conn.execute(
        "SELECT * FROM conversation_field_suggestions WHERE analysis_id = ? ORDER BY id ASC",
        (analysis_id,),
    ).fetchall()
    recommendation_rows = conn.execute(
        "SELECT * FROM conversation_follow_up_recommendations WHERE analysis_id = ? ORDER BY id ASC",
        (analysis_id,),
    ).fetchall()
    return c.ConversationAnalysisItem(
        id=analysis_id,
        recording_id=int(row["recording_id"]),
        provider=row["provider"],
        provider_label=row["provider_label"],
        is_mock=bool(row["is_mock"]),
        summary=row["summary"],
        stale=bool(row["stale"]),
        insights=[_insight_item(item) for item in insight_rows],
        suggestions=[_suggestion_item(item) for item in suggestion_rows],
        follow_up_recommendations=[
            _recommendation_item(item) for item in recommendation_rows
        ],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        limitation=row["provider_label"]
        + ". AI-generated from the transcript only; BDM review and confirmation required.",
    )


def get_conversation_detail(
    conn: sqlite3.Connection, recording_id: int
) -> c.ConversationRecordingDetailResponse:
    recording = conn.execute(
        "SELECT * FROM conversation_recordings WHERE id = ?", (recording_id,)
    ).fetchone()
    if recording is None:
        raise LookupError("Conversation recording not found.")
    consent = conn.execute(
        "SELECT * FROM conversation_consents WHERE id = ?", (int(recording["consent_id"]),)
    ).fetchone()
    if consent is None:
        raise LookupError("Conversation consent record not found.")
    transcript = conn.execute(
        "SELECT * FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
    ).fetchone()
    analysis = conn.execute(
        "SELECT * FROM conversation_analyses WHERE recording_id = ? ORDER BY id DESC LIMIT 1",
        (recording_id,),
    ).fetchone()
    return c.ConversationRecordingDetailResponse(
        recording=_recording_item(conn, recording),
        consent=_consent_response(consent),
        transcript=_transcript_item(transcript) if transcript is not None else None,
        analysis=_analysis_item(conn, analysis),
        limitations=[wc.RECORDING_NOTICE, *wc.AI_LIMITATIONS],
    )


def get_conversation_detail_for_visit(
    conn: sqlite3.Connection, visit_id: int
) -> Optional[c.ConversationRecordingDetailResponse]:
    row = conn.execute(
        "SELECT id FROM conversation_recordings WHERE visit_id = ? ORDER BY id DESC LIMIT 1",
        (visit_id,),
    ).fetchone()
    if row is None:
        return None
    return get_conversation_detail(conn, int(row["id"]))


# ---------------------------------------------------------------------------
# Consent and recording upload
# ---------------------------------------------------------------------------


def create_consent(
    conn: sqlite3.Connection, bdm_code: str, payload: c.ConversationConsentRequest
) -> c.ConversationConsentResponse:
    _require_bdm(conn, bdm_code)
    _require_outlet(conn, bdm_code, payload.outlet_code)
    existing = conn.execute(
        "SELECT * FROM conversation_consents WHERE bdm_code = ? AND client_request_id = ? "
        "ORDER BY id DESC LIMIT 1",
        (bdm_code, payload.client_request_id),
    ).fetchone()
    if existing is not None:
        if existing["outlet_code"] != payload.outlet_code:
            raise DomainValidationError(
                "client_request_id was already used for a different outlet."
            )
        return _consent_response(
            existing,
            message=(
                f"Consent {existing['consent_ref']} was already recorded for this visit draft."
            ),
        )
    now_iso = _iso(_now())
    cur = conn.execute(
        "INSERT INTO conversation_consents(consent_ref, bdm_code, outlet_code, client_request_id, "
        "consent_given, consent_method, consent_text, consent_version, consented_at_client, "
        "received_at_server, note) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)",
        (
            f"tmp-{uuid.uuid4().hex}",
            bdm_code,
            payload.outlet_code,
            payload.client_request_id,
            payload.consent_method,
            wc.RECORDING_CONSENT_TEXT,
            wc.RECORDING_CONSENT_VERSION,
            payload.consented_at_client,
            now_iso,
            payload.note,
        ),
    )
    consent_id = int(cur.lastrowid)
    ref = f"CS-{consent_id:05d}"
    conn.execute(
        "UPDATE conversation_consents SET consent_ref = ? WHERE id = ?", (ref, consent_id)
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM conversation_consents WHERE id = ?", (consent_id,)
    ).fetchone()
    return _consent_response(
        row,
        message=(
            f"Explicit consent {ref} recorded. Recording is now permitted for this visit draft; "
            "it remains optional."
        ),
    )


def upload_recording(
    conn: sqlite3.Connection,
    bdm_code: str,
    *,
    consent_id: int,
    client_recording_id: str,
    duration_seconds: float,
    captured_at: str,
    language_hint: Optional[str],
    declared_content_type: str,
    data: bytes,
) -> tuple[c.ConversationRecordingDetailResponse, bool]:
    _require_bdm(conn, bdm_code)
    recording_key = (client_recording_id or "").strip()
    if len(recording_key) < 8 or len(recording_key) > 100:
        raise DomainValidationError("client_recording_id must be 8–100 characters.")
    try:
        if not math.isfinite(float(duration_seconds)):
            raise ValueError
        duration = float(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise DomainValidationError("duration_seconds must be a valid number.") from exc
    if duration <= 0:
        raise DomainValidationError("duration_seconds must be greater than zero.")
    max_duration = config.get_conversation_max_duration_seconds()
    if duration > max_duration:
        raise DomainValidationError(
            f"Recording duration {duration:.0f}s exceeds the configured maximum of {max_duration}s."
        )
    try:
        _parse_iso(captured_at)
    except ValueError as exc:
        raise DomainValidationError("captured_at must be an ISO-8601 timestamp.") from exc
    hint = (language_hint or "").strip().lower() or None
    if hint is not None and (len(hint) > 30 or not re.fullmatch(r"[a-z0-9_-]+", hint)):
        raise DomainValidationError("language_hint is invalid.")
    if not data:
        raise DomainValidationError("Recording audio file is empty.")
    limit = config.get_conversation_max_upload_bytes()
    if len(data) > limit:
        raise DomainValidationError(
            f"Recording audio is too large. Maximum upload size is {limit} bytes."
        )

    consent = conn.execute(
        "SELECT * FROM conversation_consents WHERE id = ?", (consent_id,)
    ).fetchone()
    if consent is None:
        raise LookupError("Consent record not found. Obtain explicit consent before recording.")
    if consent["bdm_code"] != bdm_code:
        raise PermissionError("Consent record belongs to a different demo BDM.")
    if not consent["consent_given"]:
        raise DomainValidationError("Explicit consent is required before recording.")
    _require_outlet(conn, bdm_code, consent["outlet_code"])

    existing = conn.execute(
        "SELECT * FROM conversation_recordings WHERE bdm_code = ? AND client_request_id = ? "
        "AND client_recording_id = ?",
        (bdm_code, consent["client_request_id"], recording_key),
    ).fetchone()
    if existing is not None:
        return get_conversation_detail(conn, int(existing["id"])), True

    base_mime = (declared_content_type or "").split(";")[0].strip().lower()
    extension = ALLOWED_AUDIO_TYPES.get(base_mime)
    if extension is None:
        raise DomainValidationError(
            "Unsupported audio type. Use browser audio recording formats such as "
            "audio/webm, audio/ogg or audio/mp4."
        )
    if len(data) < 16:
        raise DomainValidationError("Recording audio file is too small to be valid.")

    audio_dir = config.get_conversation_audio_dir().resolve()
    audio_dir.mkdir(parents=True, exist_ok=True)
    storage_name = f"{uuid.uuid4().hex}{extension}"
    storage_path = _audio_path(storage_name)
    digest = hashlib.sha256(data).hexdigest()
    now_iso = _iso(_now())

    try:
        conn.execute("BEGIN IMMEDIATE")
        race = conn.execute(
            "SELECT * FROM conversation_recordings WHERE bdm_code = ? AND client_request_id = ? "
            "AND client_recording_id = ?",
            (bdm_code, consent["client_request_id"], recording_key),
        ).fetchone()
        if race is not None:
            conn.rollback()
            return get_conversation_detail(conn, int(race["id"])), True

        with storage_path.open("xb") as handle:
            handle.write(data)
        cur = conn.execute(
            "INSERT INTO conversation_recordings(recording_ref, consent_id, visit_id, bdm_code, "
            "outlet_code, client_request_id, client_recording_id, storage_name, mime_type, "
            "size_bytes, duration_seconds, sha256, captured_at_client, received_at_server, "
            "status, audio_purged_at, language_hint, created_at, updated_at) "
            "VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'uploaded', NULL, ?, ?, ?)",
            (
                f"tmp-{uuid.uuid4().hex}",
                consent_id,
                bdm_code,
                consent["outlet_code"],
                consent["client_request_id"],
                recording_key,
                storage_name,
                base_mime,
                len(data),
                duration,
                digest,
                captured_at,
                now_iso,
                hint,
                now_iso,
                now_iso,
            ),
        )
        recording_id = int(cur.lastrowid)
        conn.execute(
            "UPDATE conversation_recordings SET recording_ref = ? WHERE id = ?",
            (f"CR-{recording_id:05d}", recording_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        try:
            if storage_path.exists():
                storage_path.unlink()
        except OSError:
            pass
        raise
    return get_conversation_detail(conn, recording_id), False


# ---------------------------------------------------------------------------
# Authorization helpers for reading audio/detail
# ---------------------------------------------------------------------------


def _load_recording_authorized(
    conn: sqlite3.Connection,
    recording_id: int,
    *,
    bdm_code: Optional[str],
    manager_demo: bool,
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM conversation_recordings WHERE id = ?", (recording_id,)
    ).fetchone()
    if row is None:
        raise LookupError("Conversation recording not found.")
    if not manager_demo:
        if not bdm_code or row["bdm_code"] != bdm_code:
            raise PermissionError("Conversation is not available in this demo BDM scope.")
    return row


def get_conversation_detail_authorized(
    conn: sqlite3.Connection,
    recording_id: int,
    *,
    bdm_code: Optional[str],
    manager_demo: bool,
) -> c.ConversationRecordingDetailResponse:
    _load_recording_authorized(
        conn, recording_id, bdm_code=bdm_code, manager_demo=manager_demo
    )
    return get_conversation_detail(conn, recording_id)


def get_conversation_audio(
    conn: sqlite3.Connection,
    recording_id: int,
    *,
    bdm_code: Optional[str],
    manager_demo: bool,
) -> tuple[Path, str]:
    row = _load_recording_authorized(
        conn, recording_id, bdm_code=bdm_code, manager_demo=manager_demo
    )
    if row["audio_purged_at"] is not None:
        raise LookupError("Recording audio was purged by the retention policy.")
    path = _audio_path(row["storage_name"])
    if not path.is_file():
        raise LookupError("Recording audio file is not available.")
    return path, row["mime_type"]


# ---------------------------------------------------------------------------
# Transcription and transcript editing
# ---------------------------------------------------------------------------


def _owner_recording(
    conn: sqlite3.Connection, bdm_code: str, recording_id: int
) -> sqlite3.Row:
    _require_bdm(conn, bdm_code)
    row = conn.execute(
        "SELECT * FROM conversation_recordings WHERE id = ?", (recording_id,)
    ).fetchone()
    if row is None:
        raise LookupError("Conversation recording not found.")
    if row["bdm_code"] != bdm_code:
        raise PermissionError("Conversation is not available in this demo BDM scope.")
    return row


def _delete_analyses_for_recording(conn: sqlite3.Connection, recording_id: int) -> None:
    analysis_ids = [
        int(row["id"])
        for row in conn.execute(
            "SELECT id FROM conversation_analyses WHERE recording_id = ?", (recording_id,)
        ).fetchall()
    ]
    for analysis_id in analysis_ids:
        conn.execute(
            "DELETE FROM conversation_field_suggestions WHERE analysis_id = ?", (analysis_id,)
        )
        conn.execute(
            "DELETE FROM conversation_follow_up_recommendations WHERE analysis_id = ?",
            (analysis_id,),
        )
        conn.execute(
            "DELETE FROM conversation_insights WHERE analysis_id = ?", (analysis_id,)
        )
        conn.execute("DELETE FROM conversation_analyses WHERE id = ?", (analysis_id,))


def transcribe_recording(
    conn: sqlite3.Connection, bdm_code: str, recording_id: int, *, force: bool = False
) -> c.ConversationTranscribeResponse:
    recording = _owner_recording(conn, bdm_code, recording_id)
    existing = conn.execute(
        "SELECT * FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
    ).fetchone()
    if existing is not None and not force:
        return c.ConversationTranscribeResponse(
            recording=_recording_item(conn, recording),
            transcript=_transcript_item(existing),
            message="Existing transcript returned. Edit it if needed, then extract insights.",
        )
    if recording["audio_purged_at"] is not None:
        raise DomainValidationError(
            "Recording audio was purged by the retention policy and cannot be transcribed."
        )
    audio_path = _audio_path(recording["storage_name"])
    if not audio_path.is_file():
        raise LookupError("Recording audio file is not available for transcription.")
    data = audio_path.read_bytes()
    try:
        provider = ai.get_transcription_provider()
        result = provider.transcribe(
            audio_bytes=data,
            mime_type=recording["mime_type"],
            language_hint=recording["language_hint"],
            context={"outlet_code": recording["outlet_code"], "bdm_code": bdm_code},
        )
    except Exception as exc:
        logger.exception("Transcription provider failed")
        raise RuntimeError(f"Transcription provider failed: {exc}") from exc

    transcript_text, transcript_changed = _redact_pii(result.transcript)
    translation_text, translation_changed = _redact_pii(result.translation)
    redacted = transcript_changed or translation_changed
    now_iso = _iso(_now())
    try:
        conn.execute("BEGIN IMMEDIATE")
        if existing is not None:
            _delete_analyses_for_recording(conn, recording_id)
            conn.execute(
                "UPDATE conversation_transcripts SET transcript_original = ?, "
                "transcript_edited = ?, translation_original = ?, translation_edited = ?, "
                "language = ?, language_label = ?, provider = ?, provider_label = ?, "
                "is_mock = ?, is_edited = 0, translation_edited_flag = 0, pii_redacted = ?, "
                "updated_at = ? WHERE recording_id = ?",
                (
                    transcript_text,
                    transcript_text,
                    translation_text,
                    translation_text,
                    result.language,
                    result.language_label,
                    result.provider,
                    result.provider_label,
                    1 if result.is_mock else 0,
                    1 if redacted else 0,
                    now_iso,
                    recording_id,
                ),
            )
        else:
            conn.execute(
                "INSERT INTO conversation_transcripts(recording_id, transcript_original, "
                "transcript_edited, translation_original, translation_edited, language, "
                "language_label, provider, provider_label, is_mock, is_edited, "
                "translation_edited_flag, pii_redacted, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)",
                (
                    recording_id,
                    transcript_text,
                    transcript_text,
                    translation_text,
                    translation_text,
                    result.language,
                    result.language_label,
                    result.provider,
                    result.provider_label,
                    1 if result.is_mock else 0,
                    1 if redacted else 0,
                    now_iso,
                    now_iso,
                ),
            )
        conn.execute(
            "UPDATE conversation_recordings SET updated_at = ? WHERE id = ?",
            (now_iso, recording_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    refreshed = conn.execute(
        "SELECT * FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
    ).fetchone()
    refreshed_recording = conn.execute(
        "SELECT * FROM conversation_recordings WHERE id = ?", (recording_id,)
    ).fetchone()
    return c.ConversationTranscribeResponse(
        recording=_recording_item(conn, refreshed_recording),
        transcript=_transcript_item(refreshed),
        message=(
            "Transcript and English translation generated by the configured provider. "
            "AI output may be wrong — review and edit before extracting insights."
        ),
    )


def update_transcript(
    conn: sqlite3.Connection,
    bdm_code: str,
    recording_id: int,
    payload: c.ConversationTranscriptUpdateRequest,
) -> c.ConversationTranscriptUpdateResponse:
    _owner_recording(conn, bdm_code, recording_id)
    existing = conn.execute(
        "SELECT * FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
    ).fetchone()
    if existing is None:
        raise LookupError("Transcript has not been generated for this recording yet.")
    now_iso = _iso(_now())
    transcript_edited = existing["transcript_edited"]
    translation_edited = existing["translation_edited"]
    pii_redacted = bool(existing["pii_redacted"])
    transcript_changed = False
    if payload.transcript is not None:
        cleaned = payload.transcript.strip()
        if not cleaned:
            raise DomainValidationError("Transcript cannot be blank.")
        cleaned, was_redacted = _redact_pii(cleaned)
        if cleaned != transcript_edited:
            transcript_changed = True
        transcript_edited = cleaned
        if was_redacted:
            pii_redacted = True
    if payload.translation is not None:
        cleaned_tr = payload.translation.strip()
        cleaned_tr, was_redacted = _redact_pii(cleaned_tr)
        translation_edited = cleaned_tr
        if was_redacted:
            pii_redacted = True
    is_edited = transcript_edited.strip() != existing["transcript_original"].strip()
    translation_is_edited = (
        translation_edited.strip() != existing["translation_original"].strip()
    )
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE conversation_transcripts SET transcript_edited = ?, "
            "translation_edited = ?, is_edited = ?, translation_edited_flag = ?, "
            "pii_redacted = ?, updated_at = ? WHERE recording_id = ?",
            (
                transcript_edited,
                translation_edited,
                1 if is_edited else 0,
                1 if translation_is_edited else 0,
                1 if pii_redacted else 0,
                now_iso,
                recording_id,
            ),
        )
        if transcript_changed:
            conn.execute(
                "UPDATE conversation_analyses SET stale = 1, updated_at = ? "
                "WHERE recording_id = ?",
                (now_iso, recording_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    refreshed = conn.execute(
        "SELECT * FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
    ).fetchone()
    refreshed_recording = conn.execute(
        "SELECT * FROM conversation_recordings WHERE id = ?", (recording_id,)
    ).fetchone()
    message = "Transcript/translation updated."
    if transcript_changed:
        message += (
            " Because the transcript changed, existing AI analysis is marked stale — "
            "extract insights again after editing."
        )
    return c.ConversationTranscriptUpdateResponse(
        recording=_recording_item(conn, refreshed_recording),
        transcript=_transcript_item(refreshed),
        message=message,
    )


# ---------------------------------------------------------------------------
# Grounded AI extraction and review
# ---------------------------------------------------------------------------


def _ground_excerpt(excerpt: str, transcript: str) -> Optional[str]:
    cleaned = (excerpt or "").strip()
    if not cleaned:
        return None
    if cleaned in transcript:
        return cleaned
    # Tolerate whitespace differences but still require the exact words in order.
    normalized_transcript = " ".join(transcript.split())
    normalized = " ".join(cleaned.split())
    if normalized and normalized in normalized_transcript:
        return cleaned
    return None


def analyze_recording(
    conn: sqlite3.Connection, bdm_code: str, recording_id: int
) -> c.ConversationAnalyzeResponse:
    from . import service as svc

    recording = _owner_recording(conn, bdm_code, recording_id)
    transcript_row = conn.execute(
        "SELECT * FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
    ).fetchone()
    if transcript_row is None:
        raise DomainValidationError(
            "Transcribe (or enter) the transcript before extracting business insights."
        )
    transcript_text = transcript_row["transcript_edited"]
    translation_text = transcript_row["translation_edited"]
    business_day = svc.business_date(conn)
    try:
        provider = ai.get_intelligence_provider()
        result = provider.analyze(
            transcript=transcript_text,
            translation=translation_text,
            business_date=business_day,
            context={
                "outlet_code": recording["outlet_code"],
                "bdm_code": bdm_code,
                "visit_date": business_day.isoformat(),
            },
        )
    except Exception as exc:
        logger.exception("Conversation intelligence provider failed")
        raise RuntimeError(f"Conversation intelligence provider failed: {exc}") from exc

    # Keep only outputs that cite an excerpt actually present in the transcript.
    insights: list[ai.InsightDraft] = []
    seen_insights: set[tuple[str, str]] = set()
    for item in result.insights:
        if item.category not in INSIGHT_CATEGORY_LABELS:
            continue
        grounded = _ground_excerpt(item.excerpt, transcript_text)
        if grounded is None:
            continue
        key = (item.category, grounded)
        if key in seen_insights:
            continue
        seen_insights.add(key)
        insights.append(
            ai.InsightDraft(
                category=item.category,
                text=(item.text or "").strip()[:1000],
                excerpt=grounded,
                topic=(item.topic or "").strip() or None,
            )
        )

    suggestions: list[ai.FieldSuggestionDraft] = []
    seen_fields: set[str] = set()
    for item in result.suggestions:
        if item.field_name not in SUGGESTION_FIELD_LABELS:
            continue
        if item.field_name in seen_fields:
            continue
        grounded = _ground_excerpt(item.excerpt, transcript_text)
        if grounded is None:
            continue
        value = (item.suggested_value or "").strip()
        if not value:
            continue
        seen_fields.add(item.field_name)
        suggestions.append(
            ai.FieldSuggestionDraft(
                field_name=item.field_name,
                suggested_value=value[:1000],
                rationale=(item.rationale or "").strip()[:1000],
                excerpt=grounded,
            )
        )

    recommendations: list[ai.FollowUpRecommendationDraft] = []
    seen_kinds: set[str] = set()
    for item in result.recommendations:
        if item.kind not in RECOMMENDATION_KIND_LABELS:
            continue
        if item.kind in seen_kinds:
            continue
        grounded = _ground_excerpt(item.excerpt, transcript_text)
        if grounded is None:
            continue
        try:
            due = date.fromisoformat(item.suggested_due_date)
        except (TypeError, ValueError):
            continue
        if due < business_day:
            due = business_day + timedelta(days=2)
        if not (item.suggested_action or "").strip():
            continue
        seen_kinds.add(item.kind)
        recommendations.append(
            ai.FollowUpRecommendationDraft(
                kind=item.kind,
                title=(item.title or "").strip()[:200],
                detail=(item.detail or "").strip()[:1000],
                rationale=(item.rationale or "").strip()[:1000],
                excerpt=grounded,
                suggested_action=item.suggested_action.strip()[:300],
                suggested_responsible=(item.suggested_responsible or "BDM").strip()[:120],
                suggested_due_date=due.isoformat(),
            )
        )

    now_iso = _iso(_now())
    transcript_hash = hashlib.sha256(transcript_text.encode("utf-8")).hexdigest()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE conversation_analyses SET stale = 1, updated_at = ? WHERE recording_id = ?",
            (now_iso, recording_id),
        )
        cur = conn.execute(
            "INSERT INTO conversation_analyses(recording_id, visit_id, provider, "
            "provider_label, is_mock, summary, transcript_hash, stale, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (
                recording_id,
                recording["visit_id"],
                provider.name,
                provider.label,
                provider.is_mock,
                (result.summary or "").strip()[:2000]
                or "No clear business insights were detected in the transcript.",
                transcript_hash,
                now_iso,
                now_iso,
            ),
        )
        analysis_id = int(cur.lastrowid)
        for index, item in enumerate(insights):
            conn.execute(
                "INSERT INTO conversation_insights(analysis_id, category, category_label, "
                "text, excerpt, topic, order_index, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    analysis_id,
                    item.category,
                    INSIGHT_CATEGORY_LABELS[item.category],
                    item.text,
                    item.excerpt,
                    item.topic,
                    index,
                    now_iso,
                ),
            )
        for item in suggestions:
            conn.execute(
                "INSERT INTO conversation_field_suggestions(analysis_id, field_name, "
                "field_label, suggested_value, rationale, excerpt, status, final_value, "
                "reviewed_at, created_at) VALUES (?, ?, ?, ?, ?, ?, 'pending', NULL, NULL, ?)",
                (
                    analysis_id,
                    item.field_name,
                    SUGGESTION_FIELD_LABELS[item.field_name],
                    item.suggested_value,
                    item.rationale,
                    item.excerpt,
                    now_iso,
                ),
            )
        for item in recommendations:
            conn.execute(
                "INSERT INTO conversation_follow_up_recommendations(analysis_id, kind, "
                "kind_label, title, detail, rationale, excerpt, suggested_action, "
                "suggested_responsible, suggested_due_date, status, final_action, "
                "final_responsible, final_due_date, commitment_id, reviewed_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, NULL, NULL, NULL, NULL, ?)",
                (
                    analysis_id,
                    item.kind,
                    RECOMMENDATION_KIND_LABELS[item.kind],
                    item.title,
                    item.detail,
                    item.rationale,
                    item.excerpt,
                    item.suggested_action,
                    item.suggested_responsible,
                    item.suggested_due_date,
                    now_iso,
                ),
            )
        conn.execute(
            "UPDATE conversation_recordings SET updated_at = ? WHERE id = ?",
            (now_iso, recording_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    analysis_row = conn.execute(
        "SELECT * FROM conversation_analyses WHERE id = ?", (analysis_id,)
    ).fetchone()
    refreshed_transcript = conn.execute(
        "SELECT * FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
    ).fetchone()
    refreshed_recording = conn.execute(
        "SELECT * FROM conversation_recordings WHERE id = ?", (recording_id,)
    ).fetchone()
    return c.ConversationAnalyzeResponse(
        recording=_recording_item(conn, refreshed_recording),
        transcript=_transcript_item(refreshed_transcript),
        analysis=_analysis_item(conn, analysis_row),
        message=(
            "Insights, field suggestions and follow-up recommendations extracted from the "
            "transcript. Every item cites a transcript excerpt; review and approve before saving."
        ),
    )


def review_field_suggestion(
    conn: sqlite3.Connection,
    bdm_code: str,
    suggestion_id: int,
    payload: c.ConversationSuggestionReviewRequest,
) -> c.ConversationFieldSuggestionItem:
    _require_bdm(conn, bdm_code)
    row = conn.execute(
        "SELECT s.*, a.recording_id, r.bdm_code AS recording_bdm_code "
        "FROM conversation_field_suggestions s "
        "JOIN conversation_analyses a ON a.id = s.analysis_id "
        "JOIN conversation_recordings r ON r.id = a.recording_id WHERE s.id = ?",
        (suggestion_id,),
    ).fetchone()
    if row is None:
        raise LookupError("Field suggestion not found.")
    if row["recording_bdm_code"] != bdm_code:
        raise PermissionError("Field suggestion is not available in this demo BDM scope.")
    now_iso = _iso(_now())
    if payload.status == "accepted":
        final_value = payload.final_value or row["final_value"] or row["suggested_value"]
        final_value = final_value.strip()
        if not final_value:
            raise DomainValidationError("Accepted suggestion requires a non-empty value.")
        field_name = row["field_name"]
        if field_name == "outcome" and final_value not in wc.OUTCOME_LABELS:
            raise DomainValidationError("Accepted outcome value is not a valid workflow outcome.")
        if field_name == "order_interest" and final_value not in wc.ORDER_INTEREST_LABELS:
            raise DomainValidationError(
                "Accepted order_interest value is not a valid workflow option."
            )
        if (
            field_name == "collection_discussion"
            and final_value not in wc.COLLECTION_DISCUSSION_LABELS
        ):
            raise DomainValidationError(
                "Accepted collection_discussion value is not a valid workflow option."
            )
        if field_name == "follow_up_date":
            from . import service as svc

            try:
                parsed_date = date.fromisoformat(final_value)
            except ValueError as exc:
                raise DomainValidationError(
                    "Accepted follow_up_date must be an ISO date (YYYY-MM-DD)."
                ) from exc
            business_day = svc.business_date(conn)
            if parsed_date < business_day:
                raise DomainValidationError(
                    f"Accepted follow_up_date cannot be before the demo business date "
                    f"({business_day.isoformat()})."
                )
        conn.execute(
            "UPDATE conversation_field_suggestions SET status = 'accepted', final_value = ?, "
            "reviewed_at = ? WHERE id = ?",
            (final_value, now_iso, suggestion_id),
        )
    else:
        conn.execute(
            "UPDATE conversation_field_suggestions SET status = 'rejected', final_value = NULL, "
            "reviewed_at = ? WHERE id = ?",
            (now_iso, suggestion_id),
        )
    conn.commit()
    refreshed = conn.execute(
        "SELECT * FROM conversation_field_suggestions WHERE id = ?", (suggestion_id,)
    ).fetchone()
    return _suggestion_item(refreshed)


def review_follow_up_recommendation(
    conn: sqlite3.Connection,
    bdm_code: str,
    recommendation_id: int,
    payload: c.ConversationFollowUpRecommendationReviewRequest,
) -> c.ConversationFollowUpRecommendationItem:
    from . import service as svc

    _require_bdm(conn, bdm_code)
    row = conn.execute(
        "SELECT fr.*, a.recording_id, r.bdm_code AS recording_bdm_code, "
        "r.outlet_code AS recording_outlet_code, r.visit_id AS recording_visit_id "
        "FROM conversation_follow_up_recommendations fr "
        "JOIN conversation_analyses a ON a.id = fr.analysis_id "
        "JOIN conversation_recordings r ON r.id = a.recording_id WHERE fr.id = ?",
        (recommendation_id,),
    ).fetchone()
    if row is None:
        raise LookupError("Follow-up recommendation not found.")
    if row["recording_bdm_code"] != bdm_code:
        raise PermissionError(
            "Follow-up recommendation is not available in this demo BDM scope."
        )
    business_day = svc.business_date(conn)
    now_iso = _iso(_now())

    if payload.status == "accepted":
        final_action = (payload.final_action or "").strip()
        if not final_action:
            raise DomainValidationError("final_action is required when accepting.")
        if payload.final_due_date is None:
            raise DomainValidationError("final_due_date is required when accepting.")
        if payload.final_due_date < business_day:
            raise DomainValidationError(
                f"Follow-up date {payload.final_due_date.isoformat()} cannot be before "
                f"the demo business date ({business_day.isoformat()})."
            )
        final_due_date = payload.final_due_date.isoformat()
        final_responsible = (
            payload.final_responsible
            or row["final_responsible"]
            or row["suggested_responsible"]
            or "BDM"
        ).strip()
        try:
            conn.execute("BEGIN IMMEDIATE")
            fresh = conn.execute(
                "SELECT * FROM conversation_follow_up_recommendations WHERE id = ?",
                (recommendation_id,),
            ).fetchone()
            commitment_id = (
                int(fresh["commitment_id"]) if fresh["commitment_id"] is not None else None
            )
            if commitment_id is not None:
                commitment = conn.execute(
                    "SELECT * FROM commitments WHERE id = ?", (commitment_id,)
                ).fetchone()
            else:
                commitment = None
            if commitment is not None:
                already_same = (
                    fresh["status"] == "accepted"
                    and fresh["final_action"] == final_action
                    and fresh["final_due_date"] == final_due_date
                    and fresh["final_responsible"] == final_responsible
                )
                if commitment["status"] != "open":
                    if already_same:
                        conn.rollback()
                        refreshed = conn.execute(
                            "SELECT * FROM conversation_follow_up_recommendations WHERE id = ?",
                            (recommendation_id,),
                        ).fetchone()
                        return _recommendation_item(refreshed)
                    raise DomainValidationError(
                        "The linked follow-up is already completed and cannot be changed."
                    )
                conn.execute(
                    "UPDATE commitments SET description = ?, due_date = ?, "
                    "responsible_person = ?, updated_at = ? WHERE id = ?",
                    (final_action, final_due_date, final_responsible, now_iso, commitment_id),
                )
            else:
                ccur = conn.execute(
                    "INSERT INTO commitments(commitment_ref, bdm_code, outlet_code, "
                    "source_visit_id, description, due_date, status, created_at, updated_at, "
                    "responsible_person) VALUES (NULL, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
                    (
                        bdm_code,
                        row["recording_outlet_code"],
                        row["recording_visit_id"],
                        final_action,
                        final_due_date,
                        now_iso,
                        now_iso,
                        final_responsible,
                    ),
                )
                commitment_id = int(ccur.lastrowid)
                conn.execute(
                    "UPDATE commitments SET commitment_ref = ? WHERE id = ?",
                    (f"FU-{commitment_id:05d}", commitment_id),
                )
            conn.execute(
                "UPDATE conversation_follow_up_recommendations SET status = 'accepted', "
                "final_action = ?, final_responsible = ?, final_due_date = ?, "
                "commitment_id = ?, reviewed_at = ? WHERE id = ?",
                (
                    final_action,
                    final_responsible,
                    final_due_date,
                    commitment_id,
                    now_iso,
                    recommendation_id,
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    else:
        try:
            conn.execute("BEGIN IMMEDIATE")
            fresh = conn.execute(
                "SELECT * FROM conversation_follow_up_recommendations WHERE id = ?",
                (recommendation_id,),
            ).fetchone()
            if fresh["status"] != "rejected":
                commitment_id = (
                    int(fresh["commitment_id"]) if fresh["commitment_id"] is not None else None
                )
                if commitment_id is not None:
                    commitment = conn.execute(
                        "SELECT * FROM commitments WHERE id = ?", (commitment_id,)
                    ).fetchone()
                    if commitment is not None:
                        if commitment["status"] == "done":
                            raise DomainValidationError(
                                "Cannot reject this recommendation: its linked follow-up is "
                                "already marked completed."
                            )
                        conn.execute(
                            "UPDATE conversation_follow_up_recommendations "
                            "SET commitment_id = NULL WHERE id = ?",
                            (recommendation_id,),
                        )
                        conn.execute("DELETE FROM commitments WHERE id = ?", (commitment_id,))
                conn.execute(
                    "UPDATE conversation_follow_up_recommendations SET status = 'rejected', "
                    "final_action = NULL, final_responsible = NULL, final_due_date = NULL, "
                    "commitment_id = NULL, reviewed_at = ? WHERE id = ?",
                    (now_iso, recommendation_id),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    refreshed = conn.execute(
        "SELECT * FROM conversation_follow_up_recommendations WHERE id = ?",
        (recommendation_id,),
    ).fetchone()
    return _recommendation_item(refreshed)


# ---------------------------------------------------------------------------
# Deletion, retention purge and visit binding
# ---------------------------------------------------------------------------


def delete_recording(
    conn: sqlite3.Connection, bdm_code: str, recording_id: int
) -> c.ConversationDeleteResponse:
    recording = _owner_recording(conn, bdm_code, recording_id)
    storage_path: Optional[Path] = None
    try:
        storage_path = _audio_path(recording["storage_name"])
    except DomainValidationError:
        storage_path = None
    consent_id = int(recording["consent_id"])
    try:
        conn.execute("BEGIN IMMEDIATE")
        analysis_ids = [
            int(row["id"])
            for row in conn.execute(
                "SELECT id FROM conversation_analyses WHERE recording_id = ?",
                (recording_id,),
            ).fetchall()
        ]
        for analysis_id in analysis_ids:
            conn.execute(
                "DELETE FROM conversation_field_suggestions WHERE analysis_id = ?",
                (analysis_id,),
            )
            conn.execute(
                "DELETE FROM conversation_follow_up_recommendations WHERE analysis_id = ?",
                (analysis_id,),
            )
            conn.execute(
                "DELETE FROM conversation_insights WHERE analysis_id = ?", (analysis_id,)
            )
        conn.execute(
            "DELETE FROM conversation_analyses WHERE recording_id = ?", (recording_id,)
        )
        conn.execute(
            "DELETE FROM conversation_transcripts WHERE recording_id = ?", (recording_id,)
        )
        conn.execute(
            "UPDATE app_visits SET conversation_recording_id = NULL "
            "WHERE conversation_recording_id = ?",
            (recording_id,),
        )
        conn.execute("DELETE FROM conversation_recordings WHERE id = ?", (recording_id,))
        conn.execute(
            "DELETE FROM conversation_consents WHERE id = ? "
            "AND NOT EXISTS (SELECT 1 FROM conversation_recordings WHERE consent_id = ?)",
            (consent_id, consent_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if storage_path is not None:
        try:
            if storage_path.exists():
                storage_path.unlink()
        except OSError as exc:
            logger.warning("Could not remove conversation audio file: %s", exc)
    return c.ConversationDeleteResponse(
        deleted=True,
        recording_id=recording_id,
        message=(
            "Recording audio, transcript and AI analysis deleted. BDM-confirmed visit fields "
            "and follow-ups were kept."
        ),
    )


def purge_expired_conversations(conn: sqlite3.Connection) -> int:
    """Purge private audio bytes older than the configured retention window."""
    cutoff = _now() - timedelta(days=config.get_conversation_retention_days())
    rows = conn.execute(
        "SELECT id, storage_name FROM conversation_recordings "
        "WHERE audio_purged_at IS NULL AND received_at_server < ?",
        (_iso(cutoff),),
    ).fetchall()
    if not rows:
        return 0
    now_iso = _iso(_now())
    purged = 0
    for row in rows:
        try:
            path = _audio_path(row["storage_name"])
            if path.exists():
                path.unlink()
        except (DomainValidationError, OSError) as exc:
            logger.warning("Could not purge conversation audio %s: %s", row["id"], exc)
        conn.execute(
            "UPDATE conversation_recordings SET audio_purged_at = ?, status = 'audio_purged', "
            "updated_at = ? WHERE id = ?",
            (now_iso, now_iso, int(row["id"])),
        )
        purged += 1
    conn.commit()
    return purged


def validate_recording_for_visit(
    conn: sqlite3.Connection,
    *,
    bdm_code: str,
    outlet_code: str,
    client_request_id: str,
    recording_id: int,
) -> sqlite3.Row:
    rec = conn.execute(
        "SELECT r.*, cn.consent_given FROM conversation_recordings r "
        "JOIN conversation_consents cn ON cn.id = r.consent_id WHERE r.id = ?",
        (recording_id,),
    ).fetchone()
    if rec is None:
        raise DomainValidationError("Conversation recording not found.")
    if rec["bdm_code"] != bdm_code or rec["outlet_code"] != outlet_code:
        raise DomainValidationError(
            "Conversation recording belongs to a different demo BDM or outlet."
        )
    if rec["client_request_id"] != client_request_id:
        raise DomainValidationError(
            "Conversation recording is not bound to this visit draft."
        )
    if not rec["consent_given"]:
        raise DomainValidationError(
            "Conversation recording has no stored explicit consent."
        )
    if rec["visit_id"] is not None:
        raise DomainValidationError(
            "Conversation recording is already attached to another visit."
        )
    return rec


def link_recording_to_visit_in_tx(
    conn: sqlite3.Connection,
    *,
    recording_id: int,
    visit_id: int,
    bdm_code: str,
    now_iso: str,
) -> list[sqlite3.Row]:
    """Attach recording/analysis to the new visit and bind accepted follow-ups."""
    conn.execute(
        "UPDATE conversation_recordings SET visit_id = ?, updated_at = ? WHERE id = ?",
        (visit_id, now_iso, recording_id),
    )
    conn.execute(
        "UPDATE conversation_analyses SET visit_id = ?, updated_at = ? WHERE recording_id = ?",
        (visit_id, now_iso, recording_id),
    )
    rec_rows = conn.execute(
        "SELECT fr.commitment_id, c.description, c.due_date, c.responsible_person "
        "FROM conversation_follow_up_recommendations fr "
        "JOIN conversation_analyses a ON a.id = fr.analysis_id "
        "JOIN commitments c ON c.id = fr.commitment_id "
        "WHERE a.recording_id = ? AND fr.status = 'accepted' "
        "AND fr.commitment_id IS NOT NULL AND c.bdm_code = ?",
        (recording_id, bdm_code),
    ).fetchall()
    attached: list[sqlite3.Row] = []
    for item in rec_rows:
        conn.execute(
            "UPDATE commitments SET source_visit_id = ?, updated_at = ? "
            "WHERE id = ? AND bdm_code = ? AND (source_visit_id IS NULL OR source_visit_id = ?)",
            (visit_id, now_iso, int(item["commitment_id"]), bdm_code, visit_id),
        )
        attached.append(item)
    return attached


# ---------------------------------------------------------------------------
# Manager dashboard aggregates (read-only, filtered view)
# ---------------------------------------------------------------------------


def build_manager_conversation_data(
    conn: sqlite3.Connection,
    *,
    visit_where_sql: str,
    visit_params: list[Any],
    business_day: date,
    bdm_filter: Optional[str],
    territory_filter: Optional[str],
) -> dict[str, Any]:
    from . import service as svc

    rows = conn.execute(
        "SELECT av.id AS visit_id, av.visit_ref, av.visit_date, av.bdm_code, "
        "b.name AS bdm_name, b.territory AS bdm_territory, "
        "av.outlet_code, o.name AS outlet_name, o.town AS outlet_town, "
        "av.workflow_outcome, av.agreed_action, av.responsible_person, av.follow_up_date, "
        "r.id AS recording_id, r.audio_purged_at AS audio_purged_at "
        "FROM app_visits av "
        "JOIN bdms b ON b.bdm_code = av.bdm_code "
        "JOIN outlets o ON o.outlet_code = av.outlet_code "
        "JOIN conversation_recordings r ON r.visit_id = av.id "
        "WHERE " + visit_where_sql + " "
        "ORDER BY av.visit_date DESC, av.id DESC, r.id DESC",
        visit_params,
    ).fetchall()

    # One conversation per visit (schema currently binds a single recording per save).
    conversation_rows: list[sqlite3.Row] = []
    seen_visit_ids: set[int] = set()
    for row in rows:
        visit_id = int(row["visit_id"])
        if visit_id in seen_visit_ids:
            continue
        seen_visit_ids.add(visit_id)
        conversation_rows.append(row)

    details: dict[int, c.ConversationRecordingDetailResponse] = {}
    for row in conversation_rows:
        details[int(row["visit_id"])] = get_conversation_detail(
            conn, int(row["recording_id"])
        )

    visit_ids = [int(row["visit_id"]) for row in conversation_rows]
    followups_by_visit: dict[int, list[sqlite3.Row]] = defaultdict(list)
    if visit_ids:
        placeholders = ",".join("?" for _ in visit_ids)
        followup_rows = conn.execute(
            svc._COMMITMENT_SELECT
            + "WHERE c.source_visit_id IN (" + placeholders + ") ORDER BY c.id ASC",
            visit_ids,
        ).fetchall()
        for follow in followup_rows:
            followups_by_visit[int(follow["source_visit_id"])].append(follow)

    summary = {
        "conversations_recorded": len(conversation_rows),
        "visits_with_consent": len(conversation_rows),
        "transcripts_available": 0,
        "analyzed_conversations": 0,
        "total_insights": 0,
        "accepted_field_suggestions": 0,
        "pending_field_suggestions": 0,
        "rejected_field_suggestions": 0,
        "accepted_follow_up_recommendations": 0,
        "pending_follow_up_recommendations": 0,
        "rejected_follow_up_recommendations": 0,
        "conversation_open_follow_ups": 0,
        "conversation_completed_follow_ups": 0,
        "audio_purged_count": 0,
    }

    category_acc: dict[str, dict[str, Any]] = {}
    product_acc: dict[str, dict[str, Any]] = {}
    issue_acc: dict[str, dict[str, Any]] = {}
    bdm_acc: dict[str, dict[str, Any]] = {}
    outlet_acc: dict[str, dict[str, Any]] = {}
    all_commitment_ids: set[int] = set()

    bdm_meta_rows = conn.execute(
        "SELECT bdm_code, name, territory FROM bdms ORDER BY bdm_code"
    ).fetchall()
    for bdm_row in bdm_meta_rows:
        if bdm_filter is not None and bdm_row["bdm_code"] != bdm_filter:
            continue
        if territory_filter is not None and bdm_row["territory"] != territory_filter:
            continue
        bdm_acc[bdm_row["bdm_code"]] = {
            "bdm_code": bdm_row["bdm_code"],
            "bdm_name": bdm_row["name"],
            "territory": bdm_row["territory"],
            "conversations": 0,
            "transcribed": 0,
            "analyzed": 0,
            "insights": 0,
            "accepted_field_suggestions": 0,
            "accepted_follow_up_recommendations": 0,
            "open_follow_ups": 0,
            "completed_follow_ups": 0,
        }

    for row in conversation_rows:
        visit_id = int(row["visit_id"])
        detail = details[visit_id]
        transcript = detail.transcript
        analysis = detail.analysis
        if detail.recording.audio_purged_at is not None:
            summary["audio_purged_count"] += 1
        if transcript is not None:
            summary["transcripts_available"] += 1

        bdm_code = row["bdm_code"]
        outlet_code = row["outlet_code"]
        bdm_entry = bdm_acc.setdefault(
            bdm_code,
            {
                "bdm_code": bdm_code,
                "bdm_name": row["bdm_name"],
                "territory": row["bdm_territory"],
                "conversations": 0,
                "transcribed": 0,
                "analyzed": 0,
                "insights": 0,
                "accepted_field_suggestions": 0,
                "accepted_follow_up_recommendations": 0,
                "open_follow_ups": 0,
                "completed_follow_ups": 0,
            },
        )
        outlet_entry = outlet_acc.setdefault(
            outlet_code,
            {
                "outlet_code": outlet_code,
                "outlet_name": row["outlet_name"],
                "outlet_display_name": svc._display_name(
                    row["outlet_name"] or "", outlet_code
                ),
                "town": row["outlet_town"],
                "bdm_code": bdm_code,
                "bdm_name": row["bdm_name"],
                "territory": row["bdm_territory"],
                "conversations": 0,
                "insights": 0,
                "opportunities": 0,
                "pricing_objections": 0,
                "stock_concerns": 0,
                "product_enquiries": 0,
                "competitor_mentions": 0,
                "payment_discussions": 0,
                "accepted_follow_ups": 0,
                "open_follow_ups": 0,
            },
        )

        bdm_entry["conversations"] += 1
        outlet_entry["conversations"] += 1
        if transcript is not None:
            bdm_entry["transcribed"] += 1

        visit_commit_ids = {
            int(item["id"]) for item in followups_by_visit.get(visit_id, [])
        }
        accepted_recs_on_visit: list[int] = []
        if analysis is not None:
            summary["analyzed_conversations"] += 1
            bdm_entry["analyzed"] += 1
            summary["total_insights"] += len(analysis.insights)
            bdm_entry["insights"] += len(analysis.insights)
            outlet_entry["insights"] += len(analysis.insights)

            for insight in analysis.insights:
                category = insight.category
                cat = category_acc.setdefault(
                    category,
                    {
                        "label": insight.category_label,
                        "count": 0,
                        "outlets": set(),
                        "bdms": set(),
                    },
                )
                cat["count"] += 1
                cat["outlets"].add(outlet_code)
                cat["bdms"].add(bdm_code)
                if category == "pricing_objection":
                    outlet_entry["pricing_objections"] += 1
                elif category == "stock_concern":
                    outlet_entry["stock_concerns"] += 1
                elif category == "product_enquiry":
                    outlet_entry["product_enquiries"] += 1
                elif category == "competitor_mention":
                    outlet_entry["competitor_mentions"] += 1
                elif category == "payment_collection":
                    outlet_entry["payment_discussions"] += 1
                elif category == "sales_opportunity":
                    outlet_entry["opportunities"] += 1
                if (
                    category in {"product_enquiry", "stock_concern", "sales_opportunity"}
                    and insight.topic
                ):
                    prod = product_acc.setdefault(
                        insight.topic,
                        {"mentions": 0, "outlets": set(), "bdms": set()},
                    )
                    prod["mentions"] += 1
                    prod["outlets"].add(outlet_code)
                    prod["bdms"].add(bdm_code)
                for issue_key, label, categories in _ISSUE_THEMES:
                    if category in categories:
                        issue = issue_acc.setdefault(
                            issue_key,
                            {
                                "label": label,
                                "count": 0,
                                "outlets": set(),
                                "bdms": set(),
                                "examples": [],
                            },
                        )
                        issue["count"] += 1
                        issue["outlets"].add(outlet_code)
                        issue["bdms"].add(bdm_code)
                        if (
                            insight.excerpt not in issue["examples"]
                            and len(issue["examples"]) < 2
                        ):
                            issue["examples"].append(insight.excerpt)

            for suggestion in analysis.suggestions:
                key = f"{suggestion.status}_field_suggestions"
                summary[key] += 1
                if suggestion.status == "accepted":
                    bdm_entry["accepted_field_suggestions"] += 1
            for rec in analysis.follow_up_recommendations:
                key = f"{rec.status}_follow_up_recommendations"
                summary[key] += 1
                if rec.status == "accepted":
                    bdm_entry["accepted_follow_up_recommendations"] += 1
                    outlet_entry["accepted_follow_ups"] += 1
                    if rec.commitment_id is not None:
                        visit_commit_ids.add(rec.commitment_id)
                        accepted_recs_on_visit.append(rec.commitment_id)

        for cid in visit_commit_ids:
            all_commitment_ids.add(cid)
        for cid in visit_commit_ids:
            status_row = conn.execute(
                "SELECT status FROM commitments WHERE id = ?", (cid,)
            ).fetchone()
            if status_row is None:
                continue
            status = status_row["status"]
            if status == "open":
                bdm_entry["open_follow_ups"] += 1
                outlet_entry["open_follow_ups"] += 1
                summary["conversation_open_follow_ups"] += 1
            elif status == "done":
                bdm_entry["completed_follow_ups"] += 1
                summary["conversation_completed_follow_ups"] += 1

    insight_categories = [
        c.ManagerInsightCategoryCount(
            category=category,
            label=value["label"],
            count=int(value["count"]),
            outlets_count=len(value["outlets"]),
            bdms_count=len(value["bdms"]),
        )
        for category, value in sorted(
            category_acc.items(), key=lambda item: (-int(item[1]["count"]), item[0])
        )
    ]
    product_demands = [
        c.ManagerProductDemand(
            product=product,
            mentions=int(value["mentions"]),
            outlets_count=len(value["outlets"]),
            bdms_count=len(value["bdms"]),
        )
        for product, value in sorted(
            product_acc.items(), key=lambda item: (-int(item[1]["mentions"]), item[0])
        )
    ]
    recurring_issues = [
        c.ManagerRecurringIssue(
            issue_key=issue_key,
            label=value["label"],
            count=int(value["count"]),
            outlets_count=len(value["outlets"]),
            bdms_count=len(value["bdms"]),
            example_excerpts=list(value["examples"]),
        )
        for issue_key, value in sorted(
            issue_acc.items(), key=lambda item: (-int(item[1]["count"]), item[0])
        )
    ]
    by_bdm = sorted(
        (c.ManagerBdmConversationRow(**value) for value in bdm_acc.values()),
        key=lambda item: (-item.conversations, item.bdm_code),
    )
    by_outlet = sorted(
        (c.ManagerOutletConversationRow(**value) for value in outlet_acc.values()),
        key=lambda item: (-item.conversations, item.outlet_code),
    )

    conversations_limit = 100
    conversations: list[c.ManagerConversationItem] = []
    for row in conversation_rows[:conversations_limit]:
        visit_id = int(row["visit_id"])
        outcome = row["workflow_outcome"]
        outcome_label = (
            wc.OUTCOME_LABELS.get(outcome, outcome) if outcome else "Visit outcome"
        )
        follow_ups = [
            svc._commitment_item(follow_row, business_day)
            for follow_row in followups_by_visit.get(visit_id, [])
        ]
        conversations.append(
            c.ManagerConversationItem(
                visit_id=visit_id,
                visit_ref=row["visit_ref"] or f"APP-{visit_id:05d}",
                visit_date=row["visit_date"],
                bdm_code=row["bdm_code"],
                bdm_name=row["bdm_name"],
                territory=row["bdm_territory"],
                outlet_code=row["outlet_code"],
                outlet_name=row["outlet_name"] or "",
                outlet_display_name=svc._display_name(
                    row["outlet_name"] or "", row["outlet_code"]
                ),
                town=row["outlet_town"],
                outcome_label=outcome_label,
                agreed_action=row["agreed_action"],
                responsible_person=row["responsible_person"],
                follow_up_date=row["follow_up_date"],
                follow_ups=follow_ups,
                conversation=details[visit_id],
            )
        )

    return {
        "conversation_summary": c.ManagerConversationSummary(
            **summary, disclosure=CONVERSATION_DISCLOSURE
        ),
        "conversation_insight_categories": insight_categories,
        "conversation_product_demands": product_demands,
        "recurring_distributor_issues": recurring_issues,
        "conversation_by_bdm": by_bdm,
        "conversation_by_outlet": by_outlet,
        "conversations": conversations,
        "conversations_truncated": len(conversation_rows) > conversations_limit,
        "conversation_note": (
            "Conversation insights are AI-generated suggestions from consented recordings and "
            "are shown separately from BDM-confirmed visit fields. Counts are limited to the "
            "current visit filters (BDM, territory, outlet, date range, outcome, acknowledgement "
            "or review status). A recording or transcript is never proof of attendance, a sale, "
            "a payment or authenticity."
        ),
    }
