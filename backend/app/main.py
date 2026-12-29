"""FastAPI application for the Visit Companion foundation.

Demo authentication is an X-Demo-BDM header naming one of the 12 seeded BDMs.
It deliberately simulates identity only; it is not production access control.
"""
from __future__ import annotations

import logging
import sqlite3
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Literal, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from . import config
from .documentation import router as docs_router
from . import contracts as c
from . import conversation_service as cv
from . import evidence_service as ev
from .db import connect, get_meta, init_db
from .importer import import_dataset
from .service import (
    DEMO_AUTH_NOTICE,
    DomainValidationError,
    ScopeError,
    add_to_plan,
    create_app_visit,
    create_workflow_visit,
    dismiss_suggestion,
    get_bootstrap,
    get_data_quality,
    get_manager_summary,
    get_my_day,
    get_outlet_brief,
    get_queue,
    get_visit_detail,
    get_workflow_context,
    list_follow_ups,
    remove_from_plan,
    reorder_plan,
    require_bdm,
    restore_suggestion,
    update_follow_up,
    update_rule_settings,
    validate_qr_payload,
)

logger = logging.getLogger("visit_companion.api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    summary = import_dataset()
    logger.info(
        "Startup import: %s (hash=%s, outlets=%s, billing_rows=%s, historical_visits=%s, issues=%s)",
        summary.message,
        summary.dataset_hash[:12],
        summary.counts.get("outlets"),
        summary.counts.get("billing_rows"),
        summary.counts.get("historical_visits"),
        summary.issue_count,
    )
    conn = connect()
    try:
        purged = ev.purge_expired_evidence(conn)
        if purged:
            logger.info("Evidence retention purge removed %s expired file(s).", purged)
        purged_audio = cv.purge_expired_conversations(conn)
        if purged_audio:
            logger.info(
                "Conversation retention purge removed %s expired audio file(s).",
                purged_audio,
            )
    finally:
        conn.close()
    yield


app = FastAPI(
    title="Visit Companion API",
    description=(
        "Mobile-first BDM visit companion for an iPhone distributor in Tamil Nadu. "
        "Demo authentication uses the X-Demo-BDM header and is not production access control."
    ),
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
    lifespan=lifespan,
)


app.include_router(docs_router)


def get_db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


DbDep = Annotated[sqlite3.Connection, Depends(get_db)]


def require_demo_bdm(
    conn: DbDep,
    x_demo_bdm: Annotated[Optional[str], Header(alias="X-Demo-BDM")] = None,
) -> str:
    code = (x_demo_bdm or "").strip()
    if not code:
        raise HTTPException(
            status_code=401,
            detail=(
                "Missing demo identity. Select a demo BDM and send its code in the "
                "X-Demo-BDM header. " + DEMO_AUTH_NOTICE
            ),
        )
    try:
        require_bdm(conn, code)
    except ScopeError:
        raise HTTPException(
            status_code=401,
            detail="Unknown demo BDM identity. " + DEMO_AUTH_NOTICE,
        )
    return code


DemoBdmDep = Annotated[str, Depends(require_demo_bdm)]


@app.exception_handler(sqlite3.Error)
async def sqlite_error_handler(_, exc: sqlite3.Error):
    logger.exception("Database error", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "The local database could not complete the request."},
    )


@app.get("/api/health", response_model=c.HealthResponse)
def health(conn: DbDep) -> c.HealthResponse:
    try:
        conn.execute("SELECT 1").fetchone()
        meta = get_meta(conn, "dataset_hash")
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="Database is not ready.") from exc
    return c.HealthResponse(
        status="ok",
        database="ready",
        dataset_hash=meta,
        latest_reporting_month=get_meta(conn, "latest_reporting_month") or None,
    )


@app.get("/api/bootstrap", response_model=c.BootstrapResponse)
def bootstrap(conn: DbDep) -> c.BootstrapResponse:
    return get_bootstrap(conn)


@app.get("/api/outlets", response_model=c.QueueResponse)
def outlets(
    bdm_code: DemoBdmDep,
    conn: DbDep,
    scope: Literal["territory", "all"] = Query(
        "territory",
        description="territory = outlets assigned by normalized town; all adds outlets with your history or follow-ups.",
    ),
    q: Optional[str] = Query(None, max_length=100),
    filter_name: Literal["all", "follow_ups", "billing_signals", "visit_gap", "duplicates"] = Query(
        "all", alias="filter"
    ),
) -> c.QueueResponse:
    return get_queue(conn, bdm_code, scope=scope, query=q, filter_name=filter_name)


@app.get("/api/my-day", response_model=c.MyDayResponse)
def my_day(bdm_code: DemoBdmDep, conn: DbDep) -> c.MyDayResponse:
    return get_my_day(conn, bdm_code)


@app.put("/api/my-day/rules", response_model=c.MyDayResponse)
def my_day_rules(
    payload: c.RuleSettingsUpdate, bdm_code: DemoBdmDep, conn: DbDep
) -> c.MyDayResponse:
    try:
        return update_rule_settings(conn, bdm_code, payload)
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/my-day/plan", response_model=c.MyDayResponse)
def my_day_add_to_plan(
    payload: c.PlanAddRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.MyDayResponse:
    try:
        return add_to_plan(conn, bdm_code, payload.outlet_code)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.put("/api/my-day/plan/order", response_model=c.MyDayResponse)
def my_day_reorder_plan(
    payload: c.PlanOrderRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.MyDayResponse:
    try:
        return reorder_plan(conn, bdm_code, payload.outlet_codes)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.delete("/api/my-day/plan/{outlet_code}", response_model=c.MyDayResponse)
def my_day_remove_from_plan(
    outlet_code: str, bdm_code: DemoBdmDep, conn: DbDep
) -> c.MyDayResponse:
    try:
        return remove_from_plan(conn, bdm_code, outlet_code)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post(
    "/api/my-day/suggestions/{outlet_code}/dismiss",
    response_model=c.MyDayResponse,
)
def my_day_dismiss_suggestion(
    outlet_code: str,
    payload: c.DismissRequest,
    bdm_code: DemoBdmDep,
    conn: DbDep,
) -> c.MyDayResponse:
    try:
        return dismiss_suggestion(conn, bdm_code, outlet_code, payload)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.delete(
    "/api/my-day/suggestions/{outlet_code}/dismiss",
    response_model=c.MyDayResponse,
)
def my_day_restore_suggestion(
    outlet_code: str, bdm_code: DemoBdmDep, conn: DbDep
) -> c.MyDayResponse:
    try:
        return restore_suggestion(conn, bdm_code, outlet_code)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/outlets/{outlet_code}", response_model=c.OutletBriefResponse)
def outlet_brief(
    outlet_code: str, bdm_code: DemoBdmDep, conn: DbDep
) -> c.OutletBriefResponse:
    try:
        return get_outlet_brief(conn, bdm_code, outlet_code)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/outlets/{outlet_code}/workflow", response_model=c.WorkflowContext)
def outlet_workflow_context(
    outlet_code: str, bdm_code: DemoBdmDep, conn: DbDep
) -> c.WorkflowContext:
    try:
        return get_workflow_context(conn, bdm_code, outlet_code)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/workflow/validate-qr", response_model=c.QrValidateResponse)
def validate_outlet_qr(
    payload: c.QrValidateRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.QrValidateResponse:
    try:
        return validate_qr_payload(conn, bdm_code, payload)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/follow-ups", response_model=c.FollowUpsResponse)
def follow_ups(bdm_code: DemoBdmDep, conn: DbDep) -> c.FollowUpsResponse:
    return list_follow_ups(conn, bdm_code)


# ---------------------------------------------------------------------------
# Consent-gated conversation recording, transcription and AI review
# ---------------------------------------------------------------------------


def _raise_conversation_http(exc: Exception) -> None:
    if isinstance(exc, ScopeError):
        raise HTTPException(
            status_code=404, detail="Outlet not available in your demo scope."
        ) from exc
    if isinstance(exc, cv.DomainValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(exc, PermissionError):
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if isinstance(exc, LookupError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, RuntimeError):
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    raise exc


def _manager_demo(header: Optional[str]) -> bool:
    return (header or "").strip().lower() in {"1", "true", "manager", "demo"}


@app.post(
    "/api/conversations/consent",
    response_model=c.ConversationConsentResponse,
    status_code=201,
)
def create_conversation_consent(
    payload: c.ConversationConsentRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.ConversationConsentResponse:
    try:
        return cv.create_consent(conn, bdm_code, payload)
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover


@app.post(
    "/api/conversations/recordings",
    response_model=c.ConversationRecordingDetailResponse,
)
def upload_conversation_recording(
    bdm_code: DemoBdmDep,
    conn: DbDep,
    response: Response,
    file: UploadFile = File(...),
    consent_id: int = Form(...),
    client_recording_id: str = Form(...),
    duration_seconds: float = Form(...),
    captured_at: str = Form(...),
    language_hint: Optional[str] = Form(default=None),
) -> c.ConversationRecordingDetailResponse:
    limit = config.get_conversation_max_upload_bytes()
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Recording audio is too large. Maximum upload size is {limit} bytes.",
        )
    try:
        detail, replay = cv.upload_recording(
            conn,
            bdm_code,
            consent_id=consent_id,
            client_recording_id=client_recording_id,
            duration_seconds=duration_seconds,
            captured_at=captured_at,
            language_hint=language_hint,
            declared_content_type=file.content_type or "",
            data=data,
        )
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover
    response.status_code = 200 if replay else 201
    message = (
        f"Recording {detail.recording.recording_ref} was already uploaded for this visit draft."
        if replay
        else (
            f"Recording {detail.recording.recording_ref} uploaded privately after explicit consent. "
            "AI transcription is a separate, reviewable step."
        )
    )
    return detail.model_copy(update={"message": message, "idempotent_replay": replay})


@app.get(
    "/api/conversations/recordings/{recording_id}",
    response_model=c.ConversationRecordingDetailResponse,
)
def get_conversation_recording(
    recording_id: int,
    conn: DbDep,
    x_demo_bdm: Annotated[Optional[str], Header(alias="X-Demo-BDM")] = None,
    x_demo_manager: Annotated[Optional[str], Header(alias="X-Demo-Manager")] = None,
) -> c.ConversationRecordingDetailResponse:
    try:
        return cv.get_conversation_detail_authorized(
            conn,
            recording_id,
            bdm_code=(x_demo_bdm or "").strip() or None,
            manager_demo=_manager_demo(x_demo_manager),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/conversations/recordings/{recording_id}/audio")
def get_conversation_recording_audio(
    recording_id: int,
    conn: DbDep,
    x_demo_bdm: Annotated[Optional[str], Header(alias="X-Demo-BDM")] = None,
    x_demo_manager: Annotated[Optional[str], Header(alias="X-Demo-Manager")] = None,
) -> FileResponse:
    try:
        path, mime_type = cv.get_conversation_audio(
            conn,
            recording_id,
            bdm_code=(x_demo_bdm or "").strip() or None,
            manager_demo=_manager_demo(x_demo_manager),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type=mime_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.post(
    "/api/conversations/recordings/{recording_id}/transcribe",
    response_model=c.ConversationTranscribeResponse,
)
def transcribe_conversation_recording(
    recording_id: int,
    bdm_code: DemoBdmDep,
    conn: DbDep,
    force: bool = Query(default=False),
) -> c.ConversationTranscribeResponse:
    try:
        return cv.transcribe_recording(conn, bdm_code, recording_id, force=force)
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover


@app.patch(
    "/api/conversations/recordings/{recording_id}/transcript",
    response_model=c.ConversationTranscriptUpdateResponse,
)
def update_conversation_transcript(
    recording_id: int,
    payload: c.ConversationTranscriptUpdateRequest,
    bdm_code: DemoBdmDep,
    conn: DbDep,
) -> c.ConversationTranscriptUpdateResponse:
    try:
        return cv.update_transcript(conn, bdm_code, recording_id, payload)
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover


@app.post(
    "/api/conversations/recordings/{recording_id}/analyze",
    response_model=c.ConversationAnalyzeResponse,
)
def analyze_conversation_recording(
    recording_id: int, bdm_code: DemoBdmDep, conn: DbDep
) -> c.ConversationAnalyzeResponse:
    try:
        return cv.analyze_recording(conn, bdm_code, recording_id)
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover


@app.patch(
    "/api/conversations/suggestions/{suggestion_id}",
    response_model=c.ConversationFieldSuggestionItem,
)
def review_conversation_suggestion(
    suggestion_id: int,
    payload: c.ConversationSuggestionReviewRequest,
    bdm_code: DemoBdmDep,
    conn: DbDep,
) -> c.ConversationFieldSuggestionItem:
    try:
        return cv.review_field_suggestion(conn, bdm_code, suggestion_id, payload)
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover


@app.patch(
    "/api/conversations/follow-up-recommendations/{recommendation_id}",
    response_model=c.ConversationFollowUpRecommendationItem,
)
def review_conversation_follow_up_recommendation(
    recommendation_id: int,
    payload: c.ConversationFollowUpRecommendationReviewRequest,
    bdm_code: DemoBdmDep,
    conn: DbDep,
) -> c.ConversationFollowUpRecommendationItem:
    try:
        return cv.review_follow_up_recommendation(
            conn, bdm_code, recommendation_id, payload
        )
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover


@app.delete(
    "/api/conversations/recordings/{recording_id}",
    response_model=c.ConversationDeleteResponse,
)
def delete_conversation_recording(
    recording_id: int, bdm_code: DemoBdmDep, conn: DbDep
) -> c.ConversationDeleteResponse:
    try:
        return cv.delete_recording(conn, bdm_code, recording_id)
    except Exception as exc:
        _raise_conversation_http(exc)
        raise  # pragma: no cover


@app.post("/api/visits/workflow", response_model=c.WorkflowVisitResponse)
def create_visit_workflow(
    payload: c.WorkflowVisitCreateRequest,
    bdm_code: DemoBdmDep,
    conn: DbDep,
    response: Response,
) -> c.WorkflowVisitResponse:
    try:
        result = create_workflow_visit(conn, bdm_code, payload)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (DomainValidationError, cv.DomainValidationError, ev.DomainValidationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    response.status_code = 200 if result.idempotent_replay else 201
    return result


@app.post("/api/visits", response_model=c.VisitCreateResponse, status_code=201)
def create_visit(
    payload: c.VisitCreateRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.VisitCreateResponse:
    try:
        return create_app_visit(conn, bdm_code, payload)
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/visits/{visit_id}", response_model=c.WorkflowVisitResponse)
def visit_detail(
    visit_id: int, bdm_code: DemoBdmDep, conn: DbDep
) -> c.WorkflowVisitResponse:
    try:
        return get_visit_detail(conn, bdm_code, visit_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/api/follow-ups/{commitment_id}", response_model=c.CommitmentItem)
def update_commitment(
    commitment_id: int,
    payload: c.FollowUpUpdateRequest,
    bdm_code: DemoBdmDep,
    conn: DbDep,
) -> c.CommitmentItem:
    try:
        return update_follow_up(conn, bdm_code, commitment_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/data-quality", response_model=c.DataQualitySummary)
def data_quality(conn: DbDep) -> c.DataQualitySummary:
    return get_data_quality(conn)


# ---------------------------------------------------------------------------
# Visit verification: capture session, private camera evidence, owner OTP
# ---------------------------------------------------------------------------

@app.post("/api/capture-sessions", response_model=c.CaptureSessionResponse, status_code=201)
def create_capture_session(
    payload: c.CaptureSessionRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.CaptureSessionResponse:
    try:
        return ev.create_capture_session(conn, bdm_code, payload)
    except ev.DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ScopeError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/evidence/upload", response_model=c.EvidenceUploadResponse, status_code=201)
def upload_visit_evidence(
    bdm_code: DemoBdmDep,
    conn: DbDep,
    response: Response,
    file: UploadFile = File(...),
    capture_token: str = Form(...),
    client_capture_id: str = Form(...),
    category: str = Form(...),
    captured_at: str = Form(...),
    location_status: str = Form("not_requested"),
    latitude: Optional[float] = Form(default=None),
    longitude: Optional[float] = Form(default=None),
    accuracy_m: Optional[float] = Form(default=None),
    location_captured_at: Optional[str] = Form(default=None),
) -> c.EvidenceUploadResponse:
    limit = config.get_evidence_max_upload_bytes()
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Image is too large. Maximum upload size is {limit} bytes.",
        )
    try:
        result = ev.upload_evidence(
            conn,
            bdm_code,
            capture_token,
            client_capture_id=client_capture_id,
            category=category,
            captured_at=captured_at,
            location_status=location_status,
            latitude=latitude,
            longitude=longitude,
            accuracy_m=accuracy_m,
            location_captured_at=location_captured_at,
            declared_content_type=file.content_type or "",
            data=data,
        )
    except ev.DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    response.status_code = 200 if result.idempotent_replay else 201
    return result


@app.get("/api/evidence/{evidence_id}/image")
def evidence_image(
    evidence_id: int,
    conn: DbDep,
    x_demo_bdm: Annotated[Optional[str], Header(alias="X-Demo-BDM")] = None,
    x_demo_manager: Annotated[Optional[str], Header(alias="X-Demo-Manager")] = None,
) -> FileResponse:
    manager_demo = (x_demo_manager or "").strip() in {"1", "true", "manager", "demo"}
    try:
        path, mime_type = ev.get_evidence_image(
            conn,
            evidence_id,
            bdm_code=(x_demo_bdm or "").strip() or None,
            manager_demo=manager_demo,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type=mime_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.post("/api/visits/acknowledgement/otp", response_model=c.OtpActionResponse)
def prepare_visit_otp(
    payload: c.OtpPrepareRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.OtpActionResponse:
    try:
        return ev.prepare_otp(conn, bdm_code, payload)
    except ev.DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/visits/acknowledgement/verify", response_model=c.OtpActionResponse)
def verify_visit_otp(
    payload: c.OtpVerifyRequest, bdm_code: DemoBdmDep, conn: DbDep
) -> c.OtpActionResponse:
    try:
        return ev.verify_otp(conn, bdm_code, payload)
    except ev.DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail="Outlet not available in your demo scope.") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/simulated-shopkeeper/inbox", response_model=c.SimulatedInboxResponse)
def simulated_shopkeeper_inbox(conn: DbDep) -> c.SimulatedInboxResponse:
    """Clearly separated local simulator. Not a real SMS/WhatsApp inbox."""
    return ev.simulated_inbox(conn)


@app.get("/api/manager/summary", response_model=c.ManagerSummaryResponse)
def manager_summary(
    conn: DbDep,
    bdm_code: Optional[str] = Query(default=None, max_length=32),
    territory: Optional[str] = Query(default=None, max_length=100),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    outlet_code: Optional[str] = Query(default=None, max_length=32),
    outcome: Optional[c.WorkflowOutcome] = Query(default=None),
    acknowledgement_status: Optional[c.AcknowledgementStatus] = Query(default=None),
    review_status: Optional[c.ReviewStatus] = Query(default=None),
) -> c.ManagerSummaryResponse:
    try:
        return get_manager_summary(
            conn,
            bdm_code=bdm_code,
            territory=territory,
            date_from=date_from,
            date_to=date_to,
            outlet_code=outlet_code,
            outcome=outcome,
            acknowledgement_status=acknowledgement_status,
            review_status=review_status,
        )
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.patch("/api/manager/visits/{visit_id}/review", response_model=c.ManagerReviewResponse)
def manager_review_visit(
    visit_id: int, payload: c.ManagerReviewUpdateRequest, conn: DbDep
) -> c.ManagerReviewResponse:
    try:
        return ev.review_visit(conn, visit_id, payload)
    except ev.DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
