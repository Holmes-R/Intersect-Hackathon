"""Visit evidence, shopkeeper OTP acknowledgement and manager review helpers.

This module deliberately keeps OTP generation, keyed hashing, evidence hashing,
image validation and private file access on the server. It is a hackathon
prototype: the OTP provider is a local simulator and demo identity headers are
not production authentication.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import math
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from PIL import Image, UnidentifiedImageError

from . import config
from . import contracts as c
from . import workflow_config as wc

ALLOWED_IMAGE_FORMATS = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}
ALLOWED_DECLARED_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}

ACK_LABELS: dict[str, str] = {
    "not_requested": "Acknowledgement not requested",
    "pending": "Acknowledgement pending",
    "simulated_acknowledged": "Simulated owner acknowledgement",
    "owner_acknowledged": "Owner acknowledged",
    "not_acknowledged": "Not acknowledged",
    "contact_unavailable": "Owner contact unavailable — OTP not sent",
    "expired": "OTP expired — acknowledgement not completed",
}

REVIEW_LABELS: dict[str, str] = {
    "unreviewed": "Not flagged for review",
    "needs_review": "Needs manager review",
    "reviewed_ok": "Reviewed — no follow-up noted",
    "reviewed_concern": "Reviewed — follow-up noted",
}

CATEGORY_LABELS = {
    "bdm_photo": "BDM photo with visible outlet signage",
    "shop_evidence": "Shop evidence (shelves, displays or storefront signage)",
}

PROXIMITY_LABELS = {
    "within_threshold": "Approximate outlet proximity within configured threshold (accounting for accuracy)",
    "outside_threshold": "Approximate outlet proximity outside configured threshold (location discrepancy flag)",
    "poor_accuracy": "GPS accuracy too poor to interpret proximity reliably",
    "missing_outlet_coordinates": "Outlet coordinates missing — proximity not calculable",
    "missing_location": "No location captured for this photo",
}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _parse_iso(value: str) -> datetime:
    cleaned = (value or "").strip()
    parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _display_name(name: Optional[str], code: str) -> str:
    cleaned = " ".join((name or "").split())
    return cleaned if cleaned else f"Unnamed outlet ({code})"


def _business_day(conn: sqlite3.Connection) -> "datetime.date":
    override = config.get_business_date_override()
    if override:
        try:
            return datetime.fromisoformat(override).date()
        except ValueError:
            pass
    row = conn.execute("SELECT value FROM meta WHERE key = 'data_as_of'").fetchone()
    if row and row["value"]:
        try:
            return (datetime.fromisoformat(row["value"]).date() + timedelta(days=1))
        except ValueError:
            pass
    return _now().date()


def _require_bdm(conn: sqlite3.Connection, bdm_code: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM bdms WHERE bdm_code = ?", (bdm_code,)).fetchone()
    if row is None:
        raise PermissionError("Select a valid demo BDM identity.")
    return row


def _require_outlet_access(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> sqlite3.Row:
    outlet = conn.execute(
        "SELECT * FROM outlets WHERE outlet_code = ?", (outlet_code,)
    ).fetchone()
    if outlet is None:
        raise LookupError("Outlet not found.")
    if outlet["assigned_bdm_code"] == bdm_code:
        return outlet
    if conn.execute(
        "SELECT 1 FROM historical_visits WHERE bdm_code = ? AND outlet_code = ? LIMIT 1",
        (bdm_code, outlet_code),
    ).fetchone():
        return outlet
    if conn.execute(
        "SELECT 1 FROM commitments WHERE bdm_code = ? AND outlet_code = ? "
        "UNION ALL SELECT 1 FROM app_visits WHERE bdm_code = ? AND outlet_code = ? LIMIT 1",
        (bdm_code, outlet_code, bdm_code, outlet_code),
    ).fetchone():
        return outlet
    raise PermissionError("Outlet is outside the selected demo BDM's territory scope.")


def ack_label(status: Optional[str]) -> str:
    return ACK_LABELS.get(status or "not_requested", status or "Acknowledgement not requested")


def review_label(status: Optional[str]) -> str:
    return REVIEW_LABELS.get(status or "unreviewed", status or "Not reviewed")


def _mask_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    if not digits:
        return "Unavailable"
    return f"+91 ****** {digits[-4:]}"


# ---------------------------------------------------------------------------
# Capture sessions and private photo evidence
# ---------------------------------------------------------------------------


def create_capture_session(
    conn: sqlite3.Connection, bdm_code: str, payload: c.CaptureSessionRequest
) -> c.CaptureSessionResponse:
    _require_bdm(conn, bdm_code)
    _require_outlet_access(conn, bdm_code, payload.outlet_code)
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now()
    expires = now + timedelta(seconds=config.get_capture_session_ttl_seconds())
    cur = conn.execute(
        "INSERT INTO capture_sessions(token_hash, bdm_code, outlet_code, client_request_id, "
        "expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (token_hash, bdm_code, payload.outlet_code, payload.client_request_id, _iso(expires), _iso(now)),
    )
    conn.commit()
    return c.CaptureSessionResponse(
        session_id=int(cur.lastrowid),
        session_token=token,
        outlet_code=payload.outlet_code,
        client_request_id=payload.client_request_id,
        expires_at=_iso(expires),
        limitation=(
            "Short-lived capture session bound to this demo BDM, outlet and visit draft. "
            "It authorises evidence upload only and is not proof of physical presence."
        ),
    )


def _validate_capture_session(
    conn: sqlite3.Connection, bdm_code: str, session_token: str
) -> sqlite3.Row:
    if not session_token or len(session_token) < 20:
        raise DomainValidationError("Missing or invalid capture session token.")
    token_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
    session = conn.execute(
        "SELECT * FROM capture_sessions WHERE token_hash = ?", (token_hash,)
    ).fetchone()
    if session is None or session["bdm_code"] != bdm_code:
        raise DomainValidationError("Capture session is invalid for the selected demo BDM.")
    if _parse_iso(session["expires_at"]) <= _now():
        raise DomainValidationError("Capture session expired. Reopen the camera to request a new session.")
    return session


def _decode_image(data: bytes, declared_content_type: str) -> tuple[str, str, str, int, int, str]:
    max_bytes = config.get_evidence_max_upload_bytes()
    if not data:
        raise DomainValidationError("Image file is empty.")
    if len(data) > max_bytes:
        raise DomainValidationError(
            f"Image is too large ({len(data)} bytes). Maximum upload size is {max_bytes} bytes."
        )
    content_type = (declared_content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_DECLARED_TYPES:
        raise DomainValidationError(
            "Unsupported image content type. Only JPEG, PNG and WebP camera captures are accepted."
        )
    try:
        with Image.open(io.BytesIO(data)) as probe:
            image_format = (probe.format or "").upper()
            width, height = probe.size
            probe.verify()
        if image_format not in ALLOWED_IMAGE_FORMATS:
            raise DomainValidationError(
                "Unsupported or unrecognised image content. Only JPEG, PNG and WebP camera captures are accepted."
            )
        if width <= 0 or height <= 0 or width * height > 40_000_000:
            raise DomainValidationError("Image dimensions are invalid or too large.")
        # Reopen after verify() to fully decode pixels and compute a perceptual hash.
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            gray = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            pixels = list(gray.getdata())
            bits = 0
            for row in range(8):
                for col in range(8):
                    left = pixels[row * 9 + col]
                    right = pixels[row * 9 + col + 1]
                    bits = (bits << 1) | (1 if left > right else 0)
        phash = f"{bits:016x}"
    except DomainValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise DomainValidationError(
            "Uploaded bytes are not a valid JPEG, PNG or WebP image."
        ) from exc
    mime_type, extension = ALLOWED_IMAGE_FORMATS[image_format]
    if content_type == "image/jpg":
        content_type = "image/jpeg"
    if content_type != mime_type:
        raise DomainValidationError(
            f"Declared image type {content_type or 'unknown'} does not match detected {mime_type} content."
        )
    return mime_type, extension, phash, int(width), int(height), image_format


def _hamming_hex(a: Optional[str], b: Optional[str]) -> Optional[int]:
    if not a or not b:
        return None
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except ValueError:
        return None


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def _proximity(
    *,
    outlet: sqlite3.Row,
    location_status: str,
    latitude: Optional[float],
    longitude: Optional[float],
    accuracy_m: Optional[float],
) -> tuple[Optional[float], str]:
    if location_status != "captured" or latitude is None or longitude is None or accuracy_m is None:
        return None, "missing_location"
    if outlet["latitude"] is None or outlet["longitude"] is None:
        return None, "missing_outlet_coordinates"
    distance = round(
        haversine_m(latitude, longitude, float(outlet["latitude"]), float(outlet["longitude"])), 1
    )
    if accuracy_m > config.get_max_usable_accuracy_m():
        return distance, "poor_accuracy"
    threshold = config.get_proximity_threshold_m()
    # Account for reported accuracy conservatively before calling it outside.
    if distance - accuracy_m <= threshold:
        return distance, "within_threshold"
    return distance, "outside_threshold"


def _evidence_limitation(row: sqlite3.Row) -> str:
    status = row["proximity_status"]
    base = (
        "Camera capture plus device-reported metadata are supporting evidence only. "
        "A browser camera cannot prevent every image injection or replay attempt, and hashing "
        "does not detect all manipulated or reused images."
    )
    if status == "within_threshold":
        return base + " Proximity is approximate and cannot distinguish neighbouring outlets sharing a wall."
    if status == "outside_threshold":
        return base + " Approximate distance is outside the configured threshold; this is a review flag, not proof of fraud."
    if status == "poor_accuracy":
        return base + " Reported GPS accuracy is too poor to interpret outlet proximity reliably."
    if status == "missing_outlet_coordinates":
        return base + " Outlet coordinates are missing, so proximity is not calculated and no coordinates are invented."
    return base + " No location was captured for this photo; the visit can still be recorded."


def _duplicate_matches(
    conn: sqlite3.Connection, row: sqlite3.Row
) -> list[c.EvidenceDuplicateMatch]:
    candidates = conn.execute(
        "SELECT ve.*, av.visit_ref AS existing_visit_ref "
        "FROM visit_evidence ve LEFT JOIN app_visits av ON av.id = ve.visit_id "
        "WHERE ve.id <> ? ORDER BY ve.id ASC",
        (int(row["id"]),),
    ).fetchall()
    threshold = config.get_phash_similarity_threshold()
    matches: list[c.EvidenceDuplicateMatch] = []
    for other in candidates:
        exact = other["sha256"] == row["sha256"]
        hamming = _hamming_hex(row["phash"], other["phash"])
        similar = hamming is not None and hamming <= threshold
        if not exact and not similar:
            continue
        matches.append(
            c.EvidenceDuplicateMatch(
                evidence_id=int(other["id"]),
                evidence_ref=other["evidence_ref"] or f"EV-{int(other['id']):05d}",
                relation="exact" if exact else "similar",
                similarity_hamming=None if exact else hamming,
                same_visit=(
                    other["bdm_code"] == row["bdm_code"]
                    and other["client_request_id"] == row["client_request_id"]
                ),
                outlet_code=other["outlet_code"],
                bdm_code=other["bdm_code"],
                visit_ref=other["existing_visit_ref"],
            )
        )
    matches.sort(key=lambda item: (0 if item.relation == "exact" else 1, item.evidence_id))
    return matches


def _row_to_evidence(conn: sqlite3.Connection, row: sqlite3.Row) -> c.VisitEvidenceItem:
    outlet = conn.execute(
        "SELECT latitude, longitude FROM outlets WHERE outlet_code = ?",
        (row["outlet_code"],),
    ).fetchone()
    has_coords = bool(outlet and outlet["latitude"] is not None and outlet["longitude"] is not None)
    duplicate_status = row["duplicate_status"] or "none"
    proximity_status = row["proximity_status"] or "missing_location"
    duplicate_matches = _duplicate_matches(conn, row) if duplicate_status != "none" else []
    return c.VisitEvidenceItem(
        id=int(row["id"]),
        evidence_ref=row["evidence_ref"] or f"EV-{int(row['id']):05d}",
        visit_id=int(row["visit_id"]) if row["visit_id"] is not None else None,
        client_request_id=row["client_request_id"],
        category=row["category"],
        category_label=CATEGORY_LABELS.get(row["category"], row["category"]),
        outlet_code=row["outlet_code"],
        bdm_code=row["bdm_code"],
        captured_at_client=row["captured_at_client"],
        received_at_server=row["received_at_server"],
        mime_type=row["mime_type"],
        size_bytes=int(row["size_bytes"]),
        width=int(row["width"]) if row["width"] is not None else None,
        height=int(row["height"]) if row["height"] is not None else None,
        sha256=row["sha256"],
        phash=row["phash"],
        duplicate_status=duplicate_status,
        duplicate_of_evidence_ref=(
            next((m.evidence_ref for m in duplicate_matches if m.relation == "exact"), None)
            or (
                next((m.evidence_ref for m in duplicate_matches), None)
            )
        ),
        duplicate_similarity_hamming=row["similarity_hamming"],
        duplicate_matches=duplicate_matches,
        location_status=row["location_status"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        accuracy_m=row["accuracy_m"],
        location_captured_at=row["location_captured_at"],
        outlet_has_coordinates=has_coords,
        distance_m=row["distance_m"],
        proximity_status=proximity_status,
        proximity_threshold_m=config.get_proximity_threshold_m(),
        proximity_note=PROXIMITY_LABELS.get(proximity_status, proximity_status),
        review_flag=bool(duplicate_status != "none" or proximity_status == "outside_threshold"),
        image_endpoint=f"/api/evidence/{int(row['id'])}/image",
        limitation=_evidence_limitation(row),
    )


def list_evidence_for_visit(conn: sqlite3.Connection, visit_id: int) -> list[c.VisitEvidenceItem]:
    rows = conn.execute(
        "SELECT * FROM visit_evidence WHERE visit_id = ? ORDER BY id ASC", (visit_id,)
    ).fetchall()
    return [_row_to_evidence(conn, row) for row in rows]


def upload_evidence(
    conn: sqlite3.Connection,
    bdm_code: str,
    session_token: str,
    *,
    client_capture_id: str,
    category: str,
    captured_at: str,
    location_status: str,
    latitude: Optional[float],
    longitude: Optional[float],
    accuracy_m: Optional[float],
    location_captured_at: Optional[str],
    declared_content_type: str,
    data: bytes,
) -> c.EvidenceUploadResponse:
    _require_bdm(conn, bdm_code)
    session = _validate_capture_session(conn, bdm_code, session_token)
    client_capture_id = (client_capture_id or "").strip()
    if len(client_capture_id) < 8 or len(client_capture_id) > 100:
        raise DomainValidationError("client_capture_id must be 8–100 characters.")
    if category not in CATEGORY_LABELS:
        raise DomainValidationError("category must be bdm_photo or shop_evidence.")
    try:
        _parse_iso(captured_at)
    except ValueError as exc:
        raise DomainValidationError("captured_at must be an ISO-8601 timestamp.") from exc
    if location_status not in {"captured", "denied", "unavailable", "not_requested"}:
        raise DomainValidationError("Invalid evidence location_status.")
    if location_status == "captured":
        if latitude is None or longitude is None or accuracy_m is None or not location_captured_at:
            raise DomainValidationError(
                "Latitude, longitude, accuracy_m and location_captured_at are required when location_status is captured."
            )
        if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
            raise DomainValidationError("Location coordinates are out of range.")
        if accuracy_m < 0 or accuracy_m > 100000:
            raise DomainValidationError("Location accuracy is out of range.")
        try:
            _parse_iso(location_captured_at)
        except ValueError as exc:
            raise DomainValidationError(
                "location_captured_at must be an ISO-8601 timestamp."
            ) from exc
    else:
        latitude = longitude = accuracy_m = None
        location_captured_at = None

    existing = conn.execute(
        "SELECT * FROM visit_evidence WHERE bdm_code = ? AND client_request_id = ? "
        "AND client_capture_id = ?",
        (bdm_code, session["client_request_id"], client_capture_id),
    ).fetchone()
    if existing is not None:
        return c.EvidenceUploadResponse(
            evidence=_row_to_evidence(conn, existing),
            idempotent_replay=True,
            message=f"Evidence {existing['evidence_ref']} was already attached to this capture attempt.",
        )

    mime_type, extension, phash, width, height, _fmt = _decode_image(data, declared_content_type)
    digest = hashlib.sha256(data).hexdigest()
    outlet = conn.execute(
        "SELECT * FROM outlets WHERE outlet_code = ?", (session["outlet_code"],)
    ).fetchone()
    if outlet is None:
        raise LookupError("Outlet not found.")
    distance_m, proximity_status = _proximity(
        outlet=outlet,
        location_status=location_status,
        latitude=latitude,
        longitude=longitude,
        accuracy_m=accuracy_m,
    )

    evidence_dir = config.get_evidence_dir()
    evidence_dir.mkdir(parents=True, exist_ok=True)
    storage_name = f"{uuid.uuid4().hex}.{extension}"
    storage_path = (evidence_dir / storage_name).resolve()
    if storage_path.parent != evidence_dir.resolve():
        raise DomainValidationError("Invalid evidence storage path.")
    now_iso = _iso(_now())
    received_dt = _now()

    try:
        conn.execute("BEGIN IMMEDIATE")
        race = conn.execute(
            "SELECT * FROM visit_evidence WHERE bdm_code = ? AND client_request_id = ? "
            "AND client_capture_id = ?",
            (bdm_code, session["client_request_id"], client_capture_id),
        ).fetchone()
        if race is not None:
            conn.rollback()
            return c.EvidenceUploadResponse(
                evidence=_row_to_evidence(conn, race),
                idempotent_replay=True,
                message=f"Evidence {race['evidence_ref']} was already attached to this capture attempt.",
            )

        duplicate_status = "none"
        duplicate_of_id: Optional[int] = None
        similarity: Optional[int] = None
        exact = conn.execute(
            "SELECT id FROM visit_evidence WHERE sha256 = ? ORDER BY id ASC LIMIT 1",
            (digest,),
        ).fetchone()
        if exact is not None:
            duplicate_status = "exact_duplicate"
            duplicate_of_id = int(exact["id"])
        else:
            threshold = config.get_phash_similarity_threshold()
            candidates = conn.execute(
                "SELECT id, phash FROM visit_evidence WHERE phash IS NOT NULL ORDER BY id ASC"
            ).fetchall()
            best: Optional[tuple[int, int]] = None
            for candidate in candidates:
                hamming = _hamming_hex(phash, candidate["phash"])
                if hamming is not None and hamming <= threshold:
                    if best is None or (hamming, int(candidate["id"])) < best:
                        best = (hamming, int(candidate["id"]))
            if best is not None:
                similarity, duplicate_of_id = best
                duplicate_status = "similar_image"

        with storage_path.open("xb") as handle:
            handle.write(data)
        cur = conn.execute(
            "INSERT INTO visit_evidence(evidence_ref, visit_id, client_request_id, client_capture_id, "
            "capture_session_id, bdm_code, outlet_code, category, storage_name, mime_type, size_bytes, "
            "sha256, phash, width, height, captured_at_client, received_at_server, location_status, "
            "latitude, longitude, accuracy_m, location_captured_at, distance_m, proximity_status, "
            "duplicate_status, duplicate_of_evidence_id, similarity_hamming, created_at) "
            "VALUES (NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session["client_request_id"],
                client_capture_id,
                int(session["id"]),
                bdm_code,
                session["outlet_code"],
                category,
                storage_name,
                mime_type,
                len(data),
                digest,
                phash,
                width,
                height,
                captured_at,
                now_iso,
                location_status,
                latitude,
                longitude,
                accuracy_m,
                location_captured_at,
                distance_m,
                proximity_status,
                duplicate_status,
                duplicate_of_id,
                similarity,
                now_iso,
            ),
        )
        evidence_id = int(cur.lastrowid)
        evidence_ref = f"EV-{evidence_id:05d}"
        conn.execute(
            "UPDATE visit_evidence SET evidence_ref = ? WHERE id = ?",
            (evidence_ref, evidence_id),
        )
        conn.execute(
            "UPDATE capture_sessions SET last_used_at = ? WHERE id = ?",
            (now_iso, int(session["id"])),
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

    row = conn.execute("SELECT * FROM visit_evidence WHERE id = ?", (evidence_id,)).fetchone()
    message = f"Evidence {evidence_ref} attached."
    if duplicate_status != "none":
        message += " Duplicate/similar photo flag is for manager review, not a fraud finding."
    return c.EvidenceUploadResponse(
        evidence=_row_to_evidence(conn, row),
        idempotent_replay=False,
        message=message,
    )


def get_evidence_image(
    conn: sqlite3.Connection,
    evidence_id: int,
    *,
    bdm_code: Optional[str] = None,
    manager_demo: bool = False,
) -> tuple[Path, str]:
    row = conn.execute(
        "SELECT * FROM visit_evidence WHERE id = ?", (evidence_id,)
    ).fetchone()
    if row is None:
        raise LookupError("Evidence not found.")
    if not manager_demo:
        if not bdm_code or row["bdm_code"] != bdm_code:
            raise PermissionError("Evidence is not available in this demo BDM scope.")
    evidence_dir = config.get_evidence_dir().resolve()
    path = (evidence_dir / row["storage_name"]).resolve()
    if path.parent != evidence_dir or not path.is_file():
        raise LookupError("Evidence file is not available.")
    return path, row["mime_type"]


def purge_expired_evidence(conn: sqlite3.Connection) -> int:
    """Delete evidence older than the configured retention window, including files."""
    cutoff = _now() - timedelta(days=config.get_evidence_retention_days())
    rows = conn.execute(
        "SELECT id, storage_name FROM visit_evidence WHERE received_at_server < ?",
        (_iso(cutoff),),
    ).fetchall()
    if not rows:
        return 0
    evidence_dir = config.get_evidence_dir().resolve()
    removed = 0
    for row in rows:
        path = (evidence_dir / row["storage_name"]).resolve()
        if path.parent == evidence_dir and path.exists():
            try:
                path.unlink()
            except OSError:
                pass
        conn.execute("DELETE FROM visit_evidence WHERE id = ?", (int(row["id"]),))
        removed += 1
    conn.commit()
    return removed


# ---------------------------------------------------------------------------
# Shopkeeper OTP acknowledgement (provider abstraction + local simulator)
# ---------------------------------------------------------------------------


class OtpProvider:
    """Delivery abstraction. A production SMS/WhatsApp provider would implement
    this without ever storing plaintext OTPs in the application database."""

    name = "base"

    def deliver(
        self,
        conn: sqlite3.Connection,
        *,
        challenge_ref: str,
        outlet_code: str,
        contact_phone_masked: Optional[str],
        summary_text: str,
        otp_code: str,
        created_at: str,
    ) -> None:
        raise NotImplementedError


class SimulatedOtpProvider(OtpProvider):
    """Local hackathon simulator. Stores simulated messages in a separate table
    exposed only through the clearly labelled simulated-shopkeeper endpoint."""

    name = "simulated"

    def deliver(
        self,
        conn: sqlite3.Connection,
        *,
        challenge_ref: str,
        outlet_code: str,
        contact_phone_masked: Optional[str],
        summary_text: str,
        otp_code: str,
        created_at: str,
    ) -> None:
        conn.execute(
            "INSERT INTO simulated_otp_deliveries(challenge_ref, outlet_code, "
            "contact_phone_masked, summary_text, otp_code, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                challenge_ref,
                outlet_code,
                contact_phone_masked,
                summary_text,
                otp_code,
                created_at,
            ),
        )


_OTP_PROVIDER: OtpProvider = SimulatedOtpProvider()


def _build_summary_text(
    conn: sqlite3.Connection,
    outlet: sqlite3.Row,
    bdm: sqlite3.Row,
    payload: Any,
) -> tuple[str, str]:
    order_label = wc.ORDER_INTEREST_LABELS.get(payload.order_interest or "", "Not recorded")
    collection_label = wc.COLLECTION_DISCUSSION_LABELS.get(
        payload.collection_discussion or "", "Not recorded"
    )
    follow_up = payload.follow_up_date.isoformat() if payload.follow_up_date else "Not recorded"
    lines = [
        f"Visit summary — {_display_name(outlet['name'], outlet['outlet_code'])} ({outlet['outlet_code']})",
        f"Town: {outlet['town'] or 'Not recorded'} · Owner: {outlet['owner_name'] or 'Not recorded'}",
        f"BDM: {bdm['name']} ({bdm['bdm_code']})",
        f"Outcome: {wc.OUTCOME_LABELS.get(payload.outcome, payload.outcome)}",
        f"Conversation note: {payload.outcome_note or 'Not recorded'}",
        f"Main blocker: {payload.blocker or 'Not recorded'}",
        f"Order interest (not a fulfilled order): {order_label}",
        f"Collection discussion (not verified payment): {collection_label}",
    ]
    if payload.collection_note:
        lines.append(f"Collection note: {payload.collection_note}")
    lines.extend(
        [
            f"Agreed action: {payload.agreed_action or 'Not recorded'}",
            f"Responsible person: {payload.responsible_person or 'Not recorded'}",
            f"Follow-up date: {follow_up}",
            "Please share this OTP only if you acknowledge the reported visit summary above.",
        ]
    )
    summary_text = "\n".join(lines)
    canonical = {
        "outlet_code": outlet["outlet_code"],
        "outlet_name": outlet["name"],
        "owner_name": outlet["owner_name"],
        "bdm_code": bdm["bdm_code"],
        "outcome": payload.outcome,
        "outcome_note": payload.outcome_note,
        "blocker": payload.blocker,
        "order_interest": payload.order_interest,
        "collection_discussion": payload.collection_discussion,
        "collection_note": payload.collection_note,
        "agreed_action": payload.agreed_action,
        "responsible_person": payload.responsible_person,
        "follow_up_date": payload.follow_up_date.isoformat() if payload.follow_up_date else None,
    }
    summary_hash = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return summary_text, summary_hash


def _otp_hash(challenge_ref: str, otp: str) -> str:
    message = f"{challenge_ref}:{otp}".encode("utf-8")
    return hmac.new(config.get_otp_hmac_key(), message, hashlib.sha256).hexdigest()


def _generate_otp() -> str:
    return f"{secrets.randbelow(10000):04d}"


def _load_challenge_by_ref(conn: sqlite3.Connection, challenge_ref: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM otp_challenges WHERE challenge_ref = ?", (challenge_ref,)
    ).fetchone()


def _latest_challenge(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str, client_request_id: str
) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM otp_challenges WHERE bdm_code = ? AND outlet_code = ? "
        "AND client_request_id = ? ORDER BY id DESC LIMIT 1",
        (bdm_code, outlet_code, client_request_id),
    ).fetchone()


def _total_sends(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str, client_request_id: str
) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(sends), 0) FROM otp_challenges WHERE bdm_code = ? "
        "AND outlet_code = ? AND client_request_id = ?",
        (bdm_code, outlet_code, client_request_id),
    ).fetchone()
    return int(row[0]) if row else 0


def _latest_sent_at(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str, client_request_id: str
) -> Optional[datetime]:
    row = conn.execute(
        "SELECT MAX(last_sent_at) AS latest FROM otp_challenges WHERE bdm_code = ? "
        "AND outlet_code = ? AND client_request_id = ? AND last_sent_at IS NOT NULL",
        (bdm_code, outlet_code, client_request_id),
    ).fetchone()
    if not row or not row["latest"]:
        return None
    return _parse_iso(row["latest"])


def _resend_available_at(last_sent: Optional[datetime]) -> Optional[str]:
    if last_sent is None:
        return None
    return _iso(last_sent + timedelta(seconds=config.get_otp_resend_cooldown_seconds()))


def _otp_response(
    *,
    challenge_ref: Optional[str],
    status: str,
    verified: bool,
    message: str,
    summary_text: str,
    contact_phone_masked: Optional[str],
    contact_status: str,
    expires_at: Optional[str] = None,
    resend_available_at: Optional[str] = None,
    attempts_remaining: Optional[int] = None,
    label: Optional[str] = None,
) -> c.OtpActionResponse:
    return c.OtpActionResponse(
        challenge_ref=challenge_ref,
        status=status,
        verified=verified,
        label=label or ack_label(status),
        message=message,
        summary_text=summary_text,
        contact_phone_masked=contact_phone_masked,
        contact_status=contact_status,
        expires_at=expires_at,
        resend_available_at=resend_available_at,
        attempts_remaining=attempts_remaining,
    )


def _validate_summary_date(conn: sqlite3.Connection, payload: Any) -> None:
    if payload.follow_up_date is not None and payload.follow_up_date < _business_day(conn):
        raise DomainValidationError(
            f"Follow-up date {payload.follow_up_date.isoformat()} cannot be before "
            f"the demo business date ({_business_day(conn).isoformat()})."
        )


def prepare_otp(
    conn: sqlite3.Connection, bdm_code: str, payload: c.OtpPrepareRequest
) -> c.OtpActionResponse:
    bdm = _require_bdm(conn, bdm_code)
    outlet = _require_outlet_access(conn, bdm_code, payload.outlet_code)
    _validate_summary_date(conn, payload)
    summary_text, summary_hash = _build_summary_text(conn, outlet, bdm, payload)
    now = _now()
    now_iso = _iso(now)
    client_request_id = payload.client_request_id
    latest = _latest_challenge(conn, bdm_code, outlet["outlet_code"], client_request_id)

    contact_status = outlet["phone_status"]
    usable_phone = contact_status == "valid" and bool(outlet["phone_normalized"])
    masked = _mask_phone(outlet["phone_normalized"]) if usable_phone else None

    # Already verified for this exact summary: no new OTP, no OTP disclosure.
    if (
        latest is not None
        and latest["status"] == "verified"
        and latest["used_at"] is None
        and latest["summary_hash"] == summary_hash
    ):
        return _otp_response(
            challenge_ref=latest["challenge_ref"],
            status=latest["status"],
            verified=True,
            message="Owner OTP already verified for this exact conversation summary.",
            summary_text=latest["summary_text"],
            contact_phone_masked=latest["contact_phone_masked"],
            contact_status=latest["contact_status"],
            expires_at=latest["expires_at"],
            attempts_remaining=max(0, int(latest["max_attempts"]) - int(latest["attempts"])),
        )

    # Contact unavailable: record the state bound to this visit/summary, never send.
    if not usable_phone:
        if (
            latest is not None
            and latest["status"] == "contact_unavailable"
            and latest["summary_hash"] == summary_hash
        ):
            return _otp_response(
                challenge_ref=latest["challenge_ref"],
                status="contact_unavailable",
                verified=False,
                message=(
                    "Registered outlet contact information is missing or unusable, so no owner OTP "
                    "can be sent. You can still save the visit; acknowledgement will be recorded as unavailable."
                ),
                summary_text=latest["summary_text"],
                contact_phone_masked=None,
                contact_status=latest["contact_status"],
                label=ack_label("contact_unavailable"),
            )
        if latest is not None and latest["status"] == "pending":
            conn.execute(
                "UPDATE otp_challenges SET status = 'invalidated', invalidated_at = ?, updated_at = ? "
                "WHERE id = ?",
                (now_iso, now_iso, int(latest["id"])),
            )
        challenge_ref = f"OTP-{uuid.uuid4().hex[:16]}"
        conn.execute(
            "INSERT INTO otp_challenges(challenge_ref, bdm_code, outlet_code, client_request_id, "
            "provider, summary_text, summary_hash, contact_phone_masked, contact_status, otp_hash, "
            "status, attempts, max_attempts, sends, last_sent_at, expires_at, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, NULL, 'contact_unavailable', 0, ?, 0, NULL, NULL, ?, ?)",
            (
                challenge_ref,
                bdm_code,
                outlet["outlet_code"],
                client_request_id,
                _OTP_PROVIDER.name,
                summary_text,
                summary_hash,
                contact_status,
                config.get_otp_max_attempts(),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        return _otp_response(
            challenge_ref=challenge_ref,
            status="contact_unavailable",
            verified=False,
            message=(
                "Registered outlet contact information is missing or unusable, so no owner OTP "
                "can be sent. You can still save the visit; acknowledgement will be recorded as unavailable."
            ),
            summary_text=summary_text,
            contact_phone_masked=None,
            contact_status=contact_status,
            label=ack_label("contact_unavailable"),
        )

    # Existing pending challenge for the same summary.
    if (
        latest is not None
        and latest["status"] == "pending"
        and latest["summary_hash"] == summary_hash
    ):
        expires = _parse_iso(latest["expires_at"])
        if expires > now and not payload.resend:
            last_sent = _parse_iso(latest["last_sent_at"]) if latest["last_sent_at"] else now
            return _otp_response(
                challenge_ref=latest["challenge_ref"],
                status="pending",
                verified=False,
                message=(
                    f"OTP acknowledgement is pending for the registered owner contact "
                    f"({latest['contact_phone_masked']}). OTP expires at {latest['expires_at']}."
                ),
                summary_text=latest["summary_text"],
                contact_phone_masked=latest["contact_phone_masked"],
                contact_status=latest["contact_status"],
                expires_at=latest["expires_at"],
                resend_available_at=_resend_available_at(last_sent),
                attempts_remaining=max(0, int(latest["max_attempts"]) - int(latest["attempts"])),
            )
        if expires <= now:
            conn.execute(
                "UPDATE otp_challenges SET status = 'expired', updated_at = ? WHERE id = ?",
                (now_iso, int(latest["id"])),
            )
            conn.commit()

    # Any new OTP send (resend, changed summary or after expiry) is rate limited.
    last_sent = _latest_sent_at(conn, bdm_code, outlet["outlet_code"], client_request_id)
    if last_sent is not None:
        available_at = last_sent + timedelta(seconds=config.get_otp_resend_cooldown_seconds())
        if now < available_at:
            wait = max(1, int((available_at - now).total_seconds()))
            raise DomainValidationError(
                f"OTP resend cooldown is active. Wait {wait} second(s) before requesting another OTP."
            )
    if _total_sends(conn, bdm_code, outlet["outlet_code"], client_request_id) >= config.get_otp_max_sends():
        raise DomainValidationError(
            "OTP send limit reached for this visit. Save the visit without owner acknowledgement or record the reason."
        )

    # Invalidate any older pending/verified unused challenge for this visit.
    conn.execute(
        "UPDATE otp_challenges SET status = 'invalidated', invalidated_at = ?, updated_at = ? "
        "WHERE bdm_code = ? AND outlet_code = ? AND client_request_id = ? "
        "AND status IN ('pending', 'verified') AND used_at IS NULL",
        (now_iso, now_iso, bdm_code, outlet["outlet_code"], client_request_id),
    )
    challenge_ref = f"OTP-{uuid.uuid4().hex[:16]}"
    otp = _generate_otp()
    otp_hash = _otp_hash(challenge_ref, otp)
    expires = now + timedelta(seconds=config.get_otp_ttl_seconds())
    expires_iso = _iso(expires)
    previous_sends = _total_sends(conn, bdm_code, outlet["outlet_code"], client_request_id)
    conn.execute(
        "INSERT INTO otp_challenges(challenge_ref, bdm_code, outlet_code, client_request_id, "
        "provider, summary_text, summary_hash, contact_phone_masked, contact_status, otp_hash, "
        "status, attempts, max_attempts, sends, last_sent_at, expires_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?, 1, ?, ?, ?, ?)",
        (
            challenge_ref,
            bdm_code,
            outlet["outlet_code"],
            client_request_id,
            _OTP_PROVIDER.name,
            summary_text,
            summary_hash,
            masked,
            contact_status,
            otp_hash,
            config.get_otp_max_attempts(),
            now_iso,
            expires_iso,
            now_iso,
            now_iso,
        ),
    )
    _OTP_PROVIDER.deliver(
        conn,
        challenge_ref=challenge_ref,
        outlet_code=outlet["outlet_code"],
        contact_phone_masked=masked,
        summary_text=summary_text,
        otp_code=otp,
        created_at=now_iso,
    )
    conn.commit()
    return _otp_response(
        challenge_ref=challenge_ref,
        status="pending",
        verified=False,
        message=(
            f"Simulated OTP delivered to registered owner contact {masked}. "
            "Previous OTPs for this visit are no longer valid. Ask the shopkeeper to read the "
            "4-digit code shown in the separate simulated shopkeeper interface."
        ),
        summary_text=summary_text,
        contact_phone_masked=masked,
        contact_status=contact_status,
        expires_at=expires_iso,
        resend_available_at=_resend_available_at(now),
        attempts_remaining=config.get_otp_max_attempts(),
    )


def verify_otp(
    conn: sqlite3.Connection, bdm_code: str, payload: c.OtpVerifyRequest
) -> c.OtpActionResponse:
    bdm = _require_bdm(conn, bdm_code)
    outlet = _require_outlet_access(conn, bdm_code, payload.outlet_code)
    _validate_summary_date(conn, payload)
    summary_text, summary_hash = _build_summary_text(conn, outlet, bdm, payload)
    challenge = _load_challenge_by_ref(conn, payload.challenge_ref.strip())
    if (
        challenge is None
        or challenge["bdm_code"] != bdm_code
        or challenge["outlet_code"] != outlet["outlet_code"]
        or challenge["client_request_id"] != payload.client_request_id
    ):
        raise DomainValidationError(
            "OTP request was not found for this demo BDM, outlet and visit draft."
        )
    now = _now()
    now_iso = _iso(now)
    status = challenge["status"]
    base = dict(
        challenge_ref=challenge["challenge_ref"],
        summary_text=challenge["summary_text"],
        contact_phone_masked=challenge["contact_phone_masked"],
        contact_status=challenge["contact_status"],
        expires_at=challenge["expires_at"],
    )
    resend_at = _resend_available_at(
        _parse_iso(challenge["last_sent_at"]) if challenge["last_sent_at"] else None
    )

    if challenge["summary_hash"] != summary_hash:
        if status in {"pending", "verified"} and challenge["used_at"] is None:
            conn.execute(
                "UPDATE otp_challenges SET status = 'invalidated', invalidated_at = ?, updated_at = ? "
                "WHERE id = ?",
                (now_iso, now_iso, int(challenge["id"])),
            )
            conn.commit()
        return _otp_response(
            **base,
            status="invalidated",
            verified=False,
            message=(
                "The conversation summary changed after this OTP was prepared. "
                "The previous acknowledgement is invalid; request a new OTP for the updated summary."
            ),
            resend_available_at=resend_at,
            label="Summary changed — request a new OTP",
        )
    if status == "verified":
        return _otp_response(
            **base,
            status="already_used",
            verified=False,
            message="This OTP was already verified and cannot be replayed.",
            resend_available_at=resend_at,
            attempts_remaining=0,
            label=ack_label("simulated_acknowledged"),
        )
    if status in {"invalidated", "expired", "contact_unavailable", "locked"}:
        return _otp_response(
            **base,
            status=status,
            verified=False,
            message={
                "invalidated": "This OTP was invalidated by a newer request. Request a new OTP.",
                "expired": "This OTP expired after five minutes. Request a new OTP.",
                "contact_unavailable": "No usable registered owner contact; OTP was not sent.",
                "locked": "Too many incorrect attempts. This OTP is locked; request a new one after cooldown.",
            }[status],
            resend_available_at=resend_at,
            attempts_remaining=0,
        )
    if _parse_iso(challenge["expires_at"]) <= now:
        conn.execute(
            "UPDATE otp_challenges SET status = 'expired', updated_at = ? WHERE id = ?",
            (now_iso, int(challenge["id"])),
        )
        conn.commit()
        return _otp_response(
            **base,
            status="expired",
            verified=False,
            message="This OTP expired after five minutes. Request a new OTP.",
            resend_available_at=resend_at,
            attempts_remaining=0,
        )

    # Concurrency-safe attempt/verification update inside a write transaction.
    try:
        conn.execute("BEGIN IMMEDIATE")
        fresh = conn.execute(
            "SELECT * FROM otp_challenges WHERE id = ?", (int(challenge["id"]),)
        ).fetchone()
        if fresh["status"] != "pending":
            conn.rollback()
            return _otp_response(
                **base,
                status=fresh["status"],
                verified=False,
                message="This OTP is no longer pending. Request a new OTP if needed.",
                resend_available_at=resend_at,
                attempts_remaining=max(0, int(fresh["max_attempts"]) - int(fresh["attempts"])),
            )
        candidate_hash = _otp_hash(fresh["challenge_ref"], payload.otp)
        if hmac.compare_digest(candidate_hash, fresh["otp_hash"] or ""):
            conn.execute(
                "UPDATE otp_challenges SET status = 'verified', verified_at = ?, updated_at = ?, "
                "attempts = attempts + 1 WHERE id = ? AND status = 'pending'",
                (now_iso, now_iso, int(fresh["id"])),
            )
            conn.commit()
            return _otp_response(
                **base,
                status="simulated_acknowledged",
                verified=True,
                message=(
                    "OTP matched. Recorded as simulated owner acknowledgement via the local demo "
                    "provider — not a real independent owner acknowledgement."
                ),
                resend_available_at=resend_at,
                attempts_remaining=max(0, int(fresh["max_attempts"]) - int(fresh["attempts"]) - 1),
                label=ack_label("simulated_acknowledged"),
            )
        attempts = int(fresh["attempts"]) + 1
        max_attempts = int(fresh["max_attempts"])
        if attempts >= max_attempts:
            conn.execute(
                "UPDATE otp_challenges SET attempts = ?, status = 'locked', updated_at = ? WHERE id = ?",
                (attempts, now_iso, int(fresh["id"])),
            )
            conn.commit()
            return _otp_response(
                **base,
                status="locked",
                verified=False,
                message="Incorrect OTP. Attempt limit reached; request a new OTP after cooldown.",
                resend_available_at=resend_at,
                attempts_remaining=0,
            )
        conn.execute(
            "UPDATE otp_challenges SET attempts = ?, updated_at = ? WHERE id = ?",
            (attempts, now_iso, int(fresh["id"])),
        )
        conn.commit()
        return _otp_response(
            **base,
            status="pending",
            verified=False,
            message=f"Incorrect OTP. {max_attempts - attempts} attempt(s) remaining.",
            resend_available_at=resend_at,
            attempts_remaining=max_attempts - attempts,
        )
    except Exception:
        conn.rollback()
        raise


def resolve_acknowledgement_for_save(
    conn: sqlite3.Connection,
    bdm_code: str,
    outlet: sqlite3.Row,
    payload: c.WorkflowVisitCreateRequest,
    now_iso: str,
) -> tuple[str, Optional[str], Optional[str]]:
    """Resolve acknowledgement state inside the visit-save transaction.

    Returns (status, challenge_ref, note). Never trusts a client-supplied status.
    """
    if payload.outcome != "conversation_completed":
        if payload.otp_challenge_ref:
            raise DomainValidationError(
                "Owner OTP acknowledgement applies only to a completed conversation. "
                "Save unsuccessful visits without an OTP challenge."
            )
        return "not_requested", None, None
    bdm = _require_bdm(conn, bdm_code)
    current_summary_text, current_summary_hash = _build_summary_text(conn, outlet, bdm, payload)
    del current_summary_text
    target: Optional[sqlite3.Row] = None
    if payload.otp_challenge_ref:
        target = _load_challenge_by_ref(conn, payload.otp_challenge_ref.strip())
        if (
            target is None
            or target["bdm_code"] != bdm_code
            or target["outlet_code"] != outlet["outlet_code"]
            or target["client_request_id"] != payload.client_request_id
        ):
            raise DomainValidationError(
                "otp_challenge_ref does not belong to this demo BDM, outlet and visit."
            )
    else:
        target = _latest_challenge(
            conn, bdm_code, outlet["outlet_code"], payload.client_request_id
        )
    if target is None:
        return "not_requested", None, None
    ref = target["challenge_ref"]
    if target["summary_hash"] != current_summary_hash:
        if target["status"] in {"pending", "verified"} and target["used_at"] is None:
            conn.execute(
                "UPDATE otp_challenges SET status = 'invalidated', invalidated_at = ?, updated_at = ? "
                "WHERE id = ?",
                (now_iso, now_iso, int(target["id"])),
            )
        return (
            "not_acknowledged",
            None,
            "Conversation summary changed after OTP preparation; the previous acknowledgement was invalidated.",
        )
    status = target["status"]
    if status == "verified":
        if target["used_at"] is not None:
            return "not_acknowledged", None, "This OTP acknowledgement was already used for another visit."
        conn.execute(
            "UPDATE otp_challenges SET used_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, now_iso, int(target["id"])),
        )
        return (
            "simulated_acknowledged",
            ref,
            "OTP matched via the local simulated provider. This is not a real independent owner acknowledgement.",
        )
    if status == "pending":
        conn.execute(
            "UPDATE otp_challenges SET status = 'invalidated', invalidated_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, now_iso, int(target["id"])),
        )
        return "pending", ref, "OTP was requested but not verified before the visit was saved."
    if status == "contact_unavailable":
        return "contact_unavailable", ref, "Registered outlet contact unavailable; OTP was not sent."
    if status == "expired":
        return "expired", ref, "OTP expired before acknowledgement was completed."
    if status == "locked":
        return "not_acknowledged", ref, "OTP locked after too many incorrect attempts."
    return "not_acknowledged", ref, "OTP request was invalidated or superseded before save."


def simulated_inbox(conn: sqlite3.Connection) -> c.SimulatedInboxResponse:
    rows = conn.execute(
        "SELECT d.*, o.name AS outlet_name, o.owner_name AS owner_name, "
        "ch.status AS challenge_status, ch.expires_at AS expires_at "
        "FROM simulated_otp_deliveries d "
        "JOIN outlets o ON o.outlet_code = d.outlet_code "
        "JOIN otp_challenges ch ON ch.challenge_ref = d.challenge_ref "
        "ORDER BY d.id DESC LIMIT 50"
    ).fetchall()
    return c.SimulatedInboxResponse(
        notice=(
            "SIMULATED shopkeeper interface — local hackathon demo only. No real SMS or WhatsApp "
            "message was sent and no real phone number was contacted. OTPs here are simulated "
            "deliveries and are never shown in the BDM's normal visit interface."
        ),
        deliveries=[
            c.SimulatedDeliveryItem(
                id=int(row["id"]),
                challenge_ref=row["challenge_ref"],
                outlet_code=row["outlet_code"],
                outlet_display_name=_display_name(row["outlet_name"], row["outlet_code"]),
                owner_name=row["owner_name"] or "Not recorded",
                contact_phone_masked=row["contact_phone_masked"],
                summary_text=row["summary_text"],
                otp_code=row["otp_code"],
                created_at=row["created_at"],
                expires_at=row["expires_at"],
                challenge_status=row["challenge_status"],
            )
            for row in rows
        ],
    )


class DomainValidationError(ValueError):
    """Domain rule violation for evidence/OTP actions."""


def review_visit(
    conn: sqlite3.Connection, visit_id: int, payload: c.ManagerReviewUpdateRequest
) -> c.ManagerReviewResponse:
    row = conn.execute(
        "SELECT id, visit_ref FROM app_visits WHERE id = ?", (visit_id,)
    ).fetchone()
    if row is None:
        raise LookupError("Visit not found.")
    now_iso = _iso(_now())
    conn.execute(
        "UPDATE app_visits SET review_status = ?, review_note = ?, reviewed_at = ? WHERE id = ?",
        (payload.review_status, payload.review_note, now_iso, visit_id),
    )
    conn.commit()
    return c.ManagerReviewResponse(
        visit_id=visit_id,
        visit_ref=row["visit_ref"] or f"APP-{visit_id:05d}",
        review_status=payload.review_status,
        review_status_label=review_label(payload.review_status),
        review_note=payload.review_note,
        reviewed_at=now_iso,
        message="Manager review note saved in the shared demo database.",
    )
