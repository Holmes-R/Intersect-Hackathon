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

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.responses import JSONResponse

from . import contracts as c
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
    except DomainValidationError as exc:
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


@app.get("/api/manager/summary", response_model=c.ManagerSummaryResponse)
def manager_summary(
    conn: DbDep,
    bdm_code: Optional[str] = Query(default=None, max_length=32),
    territory: Optional[str] = Query(default=None, max_length=100),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
) -> c.ManagerSummaryResponse:
    try:
        return get_manager_summary(
            conn,
            bdm_code=bdm_code,
            territory=territory,
            date_from=date_from,
            date_to=date_to,
        )
    except DomainValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
