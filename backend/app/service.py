"""Domain/service layer: scoped queries, explainable priority rules, mutations."""
from __future__ import annotations

import json
import logging
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from . import config
from . import contracts as c
from . import conversation_service as cv
from . import evidence_service as ev
from . import workflow_config as wc
from .config import get_business_date_override
from .db import get_meta
from .normalize import collapse_ws, minutes_to_hhmm

logger = logging.getLogger("visit_companion.service")

DEMO_AUTH_NOTICE = (
    "Demo authentication only: select a BDM to simulate that BDM's session. "
    "There is no password, and this is not production-grade access control."
)
DATA_NOTICE = (
    "Billing values are recorded billing, not outstanding debt. Historical visits are "
    "self-reported imported records, not verified attendance. A missing billing month "
    "means 'no recorded billing', not zero."
)

OUTCOME_TAGS: list[tuple[str, str]] = [
    ("order_placed", "Order placed"),
    ("follow_up_needed", "Follow-up needed"),
    ("no_order", "No order / not interested"),
    ("owner_unavailable", "Owner unavailable"),
    ("other", "Other"),
]
OUTCOME_TAG_VALUES = {value for value, _ in OUTCOME_TAGS}

BILLING_NOTICE = (
    "Recorded billing only. 'No recorded billing' is not zero, and these values do "
    "not represent outstanding dues."
)

BILLING_REASON_CODES = {
    "billing_lapsed",
    "billing_recorded_decline",
    "billing_thin_recent_record",
    "billing_never_recorded",
}
VISIT_GAP_REASON_CODES = {"visit_gap", "visit_never_recorded", "high_value_visit_gap"}
FOLLOW_UP_REASON_CODES = {
    "follow_up_overdue",
    "follow_up_due_today",
    "follow_up_due_soon",
    "follow_up_open",
}


class DomainValidationError(ValueError):
    """A request was syntactically valid but violated a domain rule."""


class ScopeError(PermissionError):
    """The requested outlet is outside the selected demo identity's scope."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _display_name(name: str, code: str) -> str:
    cleaned = collapse_ws(name)
    return cleaned if cleaned else f"Unnamed outlet ({code})"


def _inr(value: int) -> str:
    return f"₹{value:,}"


def _parse_evidence(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except (ValueError, TypeError):
        pass
    return [str(raw)]


def _month_key(value: str) -> tuple[int, int]:
    year, month = value.split("-")
    return int(year), int(month)


def _month_range(start: str, end: str) -> list[str]:
    year, month = _month_key(start)
    end_year, end_month = _month_key(end)
    months: list[str] = []
    while (year, month) <= (end_year, end_month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            month = 1
            year += 1
    return months


def reporting_months(conn: sqlite3.Connection) -> tuple[list[str], Optional[str]]:
    """Consecutive months covered by actual billing rows, and the latest month."""
    rows = conn.execute(
        "SELECT MIN(month) AS first_month, MAX(month) AS last_month FROM billing_monthly"
    ).fetchone()
    if not rows or rows["first_month"] is None or rows["last_month"] is None:
        return [], None
    months = _month_range(rows["first_month"], rows["last_month"])
    return months, rows["last_month"]


def business_date(conn: sqlite3.Connection) -> date:
    override = get_business_date_override()
    if override:
        try:
            return date.fromisoformat(override)
        except ValueError:
            logger.warning("Ignoring invalid DEMO_BUSINESS_DATE=%r", override)
    data_as_of = get_meta(conn, "data_as_of")
    if data_as_of:
        try:
            return date.fromisoformat(data_as_of) + timedelta(days=1)
        except ValueError:
            pass
    return date.today()


def _bm_summary(row: sqlite3.Row) -> c.BdmSummary:
    return c.BdmSummary(
        bdm_code=row["bdm_code"],
        name=row["name"],
        territory_raw=row["territory_raw"],
        territory=row["territory"],
        phone=row["phone_normalized"],
        phone_status=row["phone_status"],
        joined_date=row["joined_date"],
    )


def fetch_bdm(conn: sqlite3.Connection, bdm_code: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM bdms WHERE bdm_code = ?", (bdm_code,)).fetchone()


def list_bdms(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    rows = conn.execute("SELECT * FROM bdms ORDER BY bdm_code").fetchall()
    return list(rows)


def require_bdm(conn: sqlite3.Connection, bdm_code: str) -> sqlite3.Row:
    row = fetch_bdm(conn, bdm_code)
    if row is None:
        raise ScopeError("Select a valid demo BDM identity.")
    return row


# ---------------------------------------------------------------------------
# Billing summaries
# ---------------------------------------------------------------------------


def _summarize_billing(rows: list[sqlite3.Row]) -> c.BillingSummary:
    if not rows:
        return c.BillingSummary(
            has_recorded_billing=False,
            recorded_month_count=0,
            total_units=None,
            total_value=None,
            latest_recorded_month=None,
            latest_recorded_units=None,
            latest_recorded_value=None,
        )
    latest = max(rows, key=lambda row: row["month"])
    return c.BillingSummary(
        has_recorded_billing=True,
        recorded_month_count=len(rows),
        total_units=sum(int(row["units"]) for row in rows),
        total_value=sum(int(row["value"]) for row in rows),
        latest_recorded_month=latest["month"],
        latest_recorded_units=int(latest["units"]),
        latest_recorded_value=int(latest["value"]),
    )


# ---------------------------------------------------------------------------
# Queue / territory-scoped outlet views
# ---------------------------------------------------------------------------


def _priority_reasons(
    *,
    outlet_row: sqlite3.Row,
    billing_rows: list[sqlite3.Row],
    months: list[str],
    last_historical: Optional[str],
    last_app: Optional[str],
    open_due_dates: list[str],
    business_day: date,
    high_value_threshold: Optional[int],
) -> tuple[list[c.PriorityReason], int]:
    reasons: list[c.PriorityReason] = []
    recent_months = months[-3:] if months else []
    prior_months = months[:-3] if len(months) > 3 else []

    # 1. Follow-ups
    if open_due_dates:
        dues = sorted(open_due_dates)
        overdue = [d for d in dues if date.fromisoformat(d) < business_day]
        earliest = dues[0]
        if overdue:
            reasons.append(
                c.PriorityReason(
                    code="follow_up_overdue",
                    label="Follow-up overdue",
                    detail=(
                        f"{len(overdue)} of {len(open_due_dates)} open follow-up(s) overdue; "
                        f"earliest due {earliest}."
                    ),
                    points=100,
                )
            )
        elif date.fromisoformat(earliest) == business_day:
            reasons.append(
                c.PriorityReason(
                    code="follow_up_due_today",
                    label="Follow-up due today",
                    detail=f"{len(open_due_dates)} open follow-up(s); earliest due {earliest}.",
                    points=80,
                )
            )
        elif date.fromisoformat(earliest) <= business_day + timedelta(days=3):
            reasons.append(
                c.PriorityReason(
                    code="follow_up_due_soon",
                    label="Follow-up due soon",
                    detail=f"Earliest open follow-up is due {earliest}.",
                    points=55,
                )
            )
        else:
            reasons.append(
                c.PriorityReason(
                    code="follow_up_open",
                    label="Open follow-up",
                    detail=f"{len(open_due_dates)} open follow-up(s); earliest due {earliest}.",
                    points=25,
                )
            )

    # 2. Recorded billing signals (never zero-fill absent months)
    summary = _summarize_billing(billing_rows)
    recent_rows = [row for row in billing_rows if row["month"] in recent_months]
    prior_rows = [row for row in billing_rows if row["month"] in prior_months]
    recent_value = sum(int(row["value"]) for row in recent_rows)
    prior_value = sum(int(row["value"]) for row in prior_rows)

    if summary.has_recorded_billing:
        if prior_rows and not recent_rows and recent_months:
            reasons.append(
                c.PriorityReason(
                    code="billing_lapsed",
                    label="No recent recorded billing",
                    detail=(
                        f"No recorded billing in {recent_months[0]} to {recent_months[-1]}; "
                        f"last recorded month is {summary.latest_recorded_month}."
                    ),
                    points=45,
                )
            )
        if (
            len(prior_rows) >= 2
            and len(recent_rows) >= 2
            and prior_value > 0
            and recent_value <= prior_value * 0.75
        ):
            pct = round((prior_value - recent_value) * 100 / prior_value)
            reasons.append(
                c.PriorityReason(
                    code="billing_recorded_decline",
                    label=f"Recorded billing down {pct}%",
                    detail=(
                        f"Recorded value {_inr(recent_value)} across {len(recent_rows)} of "
                        f"{len(recent_months)} months in {recent_months[0]} to {recent_months[-1]} "
                        f"vs {_inr(prior_value)} in the prior window. Missing months are excluded, not zero-filled."
                    ),
                    points=35,
                )
            )
        elif len(recent_months) == 3 and len(recent_rows) == 1:
            reasons.append(
                c.PriorityReason(
                    code="billing_thin_recent_record",
                    label="Only 1 of last 3 months recorded",
                    detail=(
                        f"Only {recent_rows[0]['month']} has a recorded billing row in "
                        f"{recent_months[0]} to {recent_months[-1]}."
                    ),
                    points=20,
                )
            )
    else:
        window = f"{months[0]} to {months[-1]}" if months else "the supplied window"
        reasons.append(
            c.PriorityReason(
                code="billing_never_recorded",
                label="No recorded billing",
                detail=(
                    f"No billing rows in {window}. This may mean no sales or missing records; "
                    "it is not read as zero or as debt."
                ),
                points=15,
            )
        )

    # 3. Visit gap, measured against the demo business date
    last_dates = [value for value in (last_historical, last_app) if value]
    last_date = max(last_dates) if last_dates else None
    gap_days: Optional[int] = None
    if last_date is None:
        reasons.append(
            c.PriorityReason(
                code="visit_never_recorded",
                label="No recorded visit",
                detail="No historical or demo visit is recorded for this outlet and BDM.",
                points=30,
            )
        )
    else:
        gap_days = max(0, (business_day - date.fromisoformat(last_date)).days)
        if gap_days > 30:
            reasons.append(
                c.PriorityReason(
                    code="visit_gap",
                    label=f"No recorded visit in {gap_days} days",
                    detail=f"Last recorded visit date: {last_date}.",
                    points=30 if gap_days > 45 else 20,
                )
            )

    # 4. High recorded value + a visit gap
    if (
        high_value_threshold is not None
        and recent_value > 0
        and recent_value >= high_value_threshold
        and (gap_days is None or gap_days > 30)
    ):
        gap_text = "no recorded visit" if gap_days is None else f"no recorded visit in {gap_days} days"
        reasons.append(
            c.PriorityReason(
                code="high_value_visit_gap",
                label="High recorded billing, visit gap",
                detail=(
                    f"{_inr(recent_value)} recorded in {recent_months[0]} to {recent_months[-1]} "
                    f"(top quartile for this BDM's scope), with {gap_text}."
                ),
                points=25,
            )
        )

    return reasons, recent_value


def _cross_territory_codes(conn: sqlite3.Connection, bdm_code: str) -> set[str]:
    codes: set[str] = set()
    for table in ("historical_visits", "app_visits", "commitments"):
        rows = conn.execute(
            f"SELECT DISTINCT outlet_code FROM {table} WHERE bdm_code = ?", (bdm_code,)
        ).fetchall()
        codes.update(row["outlet_code"] for row in rows)
    return codes


def get_queue(
    conn: sqlite3.Connection,
    bdm_code: str,
    *,
    scope: str = "territory",
    query: Optional[str] = None,
    filter_name: str = "all",
) -> c.QueueResponse:
    bdm_row = require_bdm(conn, bdm_code)
    bdm = _bm_summary(bdm_row)
    business_day = business_date(conn)
    months, latest_month = reporting_months(conn)

    all_outlets = {
        row["outlet_code"]: row
        for row in conn.execute("SELECT * FROM outlets").fetchall()
    }
    territory_codes = {
        code
        for code, row in all_outlets.items()
        if row["assigned_bdm_code"] == bdm_code
    }
    cross_codes = _cross_territory_codes(conn, bdm_code) - territory_codes

    hist_codes = {
        row["outlet_code"]
        for row in conn.execute(
            "SELECT DISTINCT outlet_code FROM historical_visits WHERE bdm_code = ?",
            (bdm_code,),
        )
    }
    app_codes = {
        row["outlet_code"]
        for row in conn.execute(
            "SELECT DISTINCT outlet_code FROM app_visits WHERE bdm_code = ?",
            (bdm_code,),
        )
    }
    commitment_codes = {
        row["outlet_code"]
        for row in conn.execute(
            "SELECT DISTINCT outlet_code FROM commitments WHERE bdm_code = ?",
            (bdm_code,),
        )
    }

    if scope == "all":
        scoped_codes = territory_codes | cross_codes
    else:
        scoped_codes = set(territory_codes)

    billing_by_outlet: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in conn.execute(
        "SELECT outlet_code, month, units, value FROM billing_monthly ORDER BY month"
    ):
        billing_by_outlet[row["outlet_code"]].append(row)

    last_hist: dict[str, str] = {}
    for row in conn.execute(
        "SELECT outlet_code, MAX(visit_date) AS last_date FROM historical_visits "
        "WHERE bdm_code = ? GROUP BY outlet_code",
        (bdm_code,),
    ):
        last_hist[row["outlet_code"]] = row["last_date"]

    last_app: dict[str, str] = {}
    for row in conn.execute(
        "SELECT outlet_code, MAX(visit_date) AS last_date FROM app_visits "
        "WHERE bdm_code = ? GROUP BY outlet_code",
        (bdm_code,),
    ):
        last_app[row["outlet_code"]] = row["last_date"]

    open_dues: dict[str, list[str]] = defaultdict(list)
    for row in conn.execute(
        "SELECT outlet_code, due_date FROM commitments WHERE bdm_code = ? AND status = 'open'",
        (bdm_code,),
    ):
        open_dues[row["outlet_code"]].append(row["due_date"])

    # The high-value threshold is computed once per BDM scope (not per filter).
    recent_months = months[-3:] if months else []
    recent_values: list[int] = []
    for code in scoped_codes:
        value = sum(
            int(row["value"])
            for row in billing_by_outlet.get(code, [])
            if row["month"] in recent_months
        )
        if value > 0:
            recent_values.append(value)
    high_value_threshold: Optional[int] = None
    if recent_values:
        ordered = sorted(recent_values)
        high_value_threshold = ordered[min(len(ordered) - 1, int(0.75 * (len(ordered) - 1)))]

    scored: list[dict[str, Any]] = []
    for code in scoped_codes:
        outlet = all_outlets[code]
        brows = billing_by_outlet.get(code, [])
        dues = open_dues.get(code, [])
        overdue_count = sum(
            1 for due in dues if date.fromisoformat(due) < business_day
        )
        reasons, recent_value = _priority_reasons(
            outlet_row=outlet,
            billing_rows=brows,
            months=months,
            last_historical=last_hist.get(code),
            last_app=last_app.get(code),
            open_due_dates=dues,
            business_day=business_day,
            high_value_threshold=high_value_threshold,
        )
        last_hist_date = last_hist.get(code)
        last_app_date = last_app.get(code)
        candidates = [d for d in (last_hist_date, last_app_date) if d]
        last_visit = max(candidates) if candidates else None
        if last_visit is None:
            last_visit_source = None
        elif last_app_date and (not last_hist_date or last_app_date >= last_hist_date):
            last_visit_source = "demo_app"
        else:
            last_visit_source = "historical_import"

        if code in territory_codes:
            scope_basis = "territory"
        elif code in hist_codes:
            scope_basis = "previously_visited"
        else:
            scope_basis = "commitment_or_demo_visit"

        reasons_sorted = sorted(reasons, key=lambda item: (-item.points, item.code))
        scored.append(
            {
                "row": outlet,
                "brows": brows,
                "reasons": reasons_sorted,
                "score": sum(item.points for item in reasons_sorted),
                "recent_value": recent_value,
                "last_visit": last_visit,
                "last_visit_source": last_visit_source,
                "last_hist_date": last_hist_date,
                "last_app_date": last_app_date,
                "open_count": len(dues),
                "overdue_count": overdue_count,
                "scope_basis": scope_basis,
            }
        )

    total_in_scope = len(scored)

    # Search + filter
    needle = collapse_ws(query).casefold() if query else ""
    if needle:
        scored = [
            item
            for item in scored
            if needle
            in " ".join(
                [
                    item["row"]["outlet_code"],
                    item["row"]["name"],
                    item["row"]["town"] or "",
                    item["row"]["town_raw"],
                    item["row"]["owner_name"],
                    item["row"]["outlet_type"],
                ]
            ).casefold()
        ]

    def matches_filter(item: dict[str, Any]) -> bool:
        codes = {reason.code for reason in item["reasons"]}
        if filter_name == "follow_ups":
            return bool(codes & FOLLOW_UP_REASON_CODES)
        if filter_name == "billing_signals":
            return bool(codes & BILLING_REASON_CODES)
        if filter_name == "visit_gap":
            return bool(codes & VISIT_GAP_REASON_CODES)
        if filter_name == "duplicates":
            return bool(item["row"]["possible_duplicate_of"])
        return True

    scored = [item for item in scored if matches_filter(item)]
    scored.sort(key=lambda item: (-item["score"], -item["recent_value"], item["row"]["outlet_code"]))

    items: list[c.OutletListItem] = []
    for item in scored:
        row = item["row"]
        items.append(
            c.OutletListItem(
                outlet_code=row["outlet_code"],
                outlet_name=row["name"],
                display_name=_display_name(row["name"], row["outlet_code"]),
                outlet_type=row["outlet_type"],
                town=row["town"],
                town_raw=row["town_raw"],
                owner_name=row["owner_name"],
                phone=row["phone_normalized"],
                phone_status=row["phone_status"],
                status=row["status"],
                status_raw=row["status_raw"],
                status_normalization=row["status_normalization"],
                credit_terms=row["credit_terms_normalized"],
                territory_status=row["territory_status"],
                scope_basis=item["scope_basis"],
                possible_duplicate_of=row["possible_duplicate_of"],
                duplicate_evidence=_parse_evidence(row["duplicate_evidence"]),
                recorded_billing=_summarize_billing(item["brows"]),
                last_recorded_visit_date=item["last_visit"],
                last_visit_source=item["last_visit_source"],
                last_historical_visit_date=item["last_hist_date"],
                last_app_visit_date=item["last_app_date"],
                open_follow_ups=item["open_count"],
                overdue_follow_ups=item["overdue_count"],
                priority_score=item["score"],
                priority_reasons=item["reasons"],
            )
        )

    return c.QueueResponse(
        bdm=bdm,
        business_date=business_day.isoformat(),
        latest_reporting_month=latest_month,
        scope="all" if scope == "all" else "territory",
        total_in_scope=total_in_scope,
        returned_count=len(items),
        cross_territory_count=len(cross_codes),
        outlets=items,
    )


# ---------------------------------------------------------------------------
# Commitments / follow-ups
# ---------------------------------------------------------------------------


def _commitment_item(row: sqlite3.Row, business_day: date) -> c.CommitmentItem:
    outlet_code = row["outlet_code"]
    outlet_name = row["outlet_name"] or ""
    due = date.fromisoformat(row["due_date"])
    if row["status"] == "done":
        due_state = "completed"
        days_until_due = None
    else:
        delta = (due - business_day).days
        days_until_due = delta
        if delta < 0:
            due_state = "overdue"
        elif delta == 0:
            due_state = "due_today"
        else:
            due_state = "upcoming"
    return c.CommitmentItem(
        id=row["id"],
        commitment_ref=row["commitment_ref"] or f"FU-{row['id']:05d}",
        outlet_code=outlet_code,
        outlet_name=outlet_name,
        outlet_display_name=_display_name(outlet_name, outlet_code),
        bdm_code=row["bdm_code"],
        description=row["description"],
        due_date=row["due_date"],
        status=row["status"],
        due_state=due_state,
        days_until_due=days_until_due,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
        completion_note=row["completion_note"],
        responsible_person=row["responsible_person"] if "responsible_person" in row.keys() else None,
        previous_due_date=row["previous_due_date"] if "previous_due_date" in row.keys() else None,
        reschedule_reason=row["reschedule_reason"] if "reschedule_reason" in row.keys() else None,
        rescheduled_at=row["rescheduled_at"] if "rescheduled_at" in row.keys() else None,
        source_visit_id=row["source_visit_id"],
        source_visit_ref=row["source_visit_ref"],
        bdm_name=row["bdm_name"] if "bdm_name" in row.keys() else None,
        territory=row["bdm_territory"] if "bdm_territory" in row.keys() else None,
    )


_COMMITMENT_SELECT = (
    "SELECT c.*, o.name AS outlet_name, av.visit_ref AS source_visit_ref, "
    "b.name AS bdm_name, b.territory AS bdm_territory "
    "FROM commitments c "
    "JOIN outlets o ON o.outlet_code = c.outlet_code "
    "LEFT JOIN app_visits av ON av.id = c.source_visit_id "
    "JOIN bdms b ON b.bdm_code = c.bdm_code "
)


def list_follow_ups(conn: sqlite3.Connection, bdm_code: str) -> c.FollowUpsResponse:
    bdm_row = require_bdm(conn, bdm_code)
    business_day = business_date(conn)
    open_rows = conn.execute(
        _COMMITMENT_SELECT
        + "WHERE c.bdm_code = ? AND c.status = 'open' ORDER BY c.due_date ASC, c.id ASC",
        (bdm_code,),
    ).fetchall()
    done_rows = conn.execute(
        _COMMITMENT_SELECT
        + "WHERE c.bdm_code = ? AND c.status = 'done' "
        "ORDER BY c.completed_at DESC, c.id DESC LIMIT 25",
        (bdm_code,),
    ).fetchall()
    open_items = [_commitment_item(row, business_day) for row in open_rows]
    return c.FollowUpsResponse(
        bdm=_bm_summary(bdm_row),
        business_date=business_day.isoformat(),
        open=open_items,
        due_today=[item for item in open_items if item.due_state == "due_today"],
        overdue=[item for item in open_items if item.due_state == "overdue"],
        upcoming=[item for item in open_items if item.due_state == "upcoming"],
        completed=[_commitment_item(row, business_day) for row in done_rows],
    )


def update_follow_up(
    conn: sqlite3.Connection,
    bdm_code: str,
    commitment_id: int,
    payload: c.FollowUpUpdateRequest,
) -> c.CommitmentItem:
    require_bdm(conn, bdm_code)
    business_day = business_date(conn)
    row = conn.execute(
        _COMMITMENT_SELECT + "WHERE c.id = ? AND c.bdm_code = ?",
        (commitment_id, bdm_code),
    ).fetchone()
    if row is None:
        raise LookupError("Follow-up not found for this demo BDM.")

    now = utc_now_iso()
    if payload.action == "reschedule":
        if row["status"] != "open":
            raise DomainValidationError("Completed follow-ups cannot be rescheduled.")
        assert payload.due_date is not None
        assert payload.reschedule_reason is not None
        if payload.due_date < business_day:
            raise DomainValidationError(
                f"Due date cannot be before the demo business date ({business_day.isoformat()})."
            )
        if payload.due_date == date.fromisoformat(row["due_date"]):
            raise DomainValidationError("Choose a new due date that differs from the current due date.")
        conn.execute(
            "UPDATE commitments SET previous_due_date = due_date, due_date = ?, "
            "reschedule_reason = ?, rescheduled_at = ?, updated_at = ? "
            "WHERE id = ? AND bdm_code = ?",
            (
                payload.due_date.isoformat(),
                payload.reschedule_reason,
                now,
                now,
                commitment_id,
                bdm_code,
            ),
        )
        conn.commit()
    else:
        if row["status"] != "done":
            conn.execute(
                "UPDATE commitments SET status = 'done', completed_at = ?, updated_at = ?, "
                "completion_note = ? WHERE id = ? AND bdm_code = ?",
                (now, now, payload.completion_note, commitment_id, bdm_code),
            )
            conn.commit()
    updated = conn.execute(
        _COMMITMENT_SELECT + "WHERE c.id = ? AND c.bdm_code = ?",
        (commitment_id, bdm_code),
    ).fetchone()
    assert updated is not None
    return _commitment_item(updated, business_day)


# ---------------------------------------------------------------------------
# Outlet brief
# ---------------------------------------------------------------------------


def _quality_flags(row: sqlite3.Row) -> list[c.QualityFlag]:
    flags: list[c.QualityFlag] = []
    if row["name_missing"]:
        flags.append(
            c.QualityFlag(
                code="missing_outlet_name",
                label="Outlet name missing",
                detail="The source name is blank; the outlet code is used for display.",
            )
        )
    if row["phone_status"] != "valid":
        label_map = {
            "missing": "Phone missing",
            "placeholder": "Phone is a placeholder",
            "invalid": "Phone could not be normalised",
        }
        flags.append(
            c.QualityFlag(
                code=f"phone_{row['phone_status']}",
                label=label_map.get(row["phone_status"], "Phone unavailable"),
                detail=(
                    f"Raw source value: {row['phone_raw']!r}. Stored as text; no usable phone."
                    if row["phone_status"] != "invalid"
                    else f"Raw source value: {row['phone_raw']!r} was not recognised as a valid Indian mobile number."
                ),
            )
        )
    if row["location_status"] != "present":
        flags.append(
            c.QualityFlag(
                code=f"location_{row['location_status']}",
                label="Coordinates missing" if row["location_status"] == "missing" else "Coordinates invalid",
                detail=(
                    "No latitude/longitude supplied. Coordinates are city-level context only "
                    "and are never treated as visit verification."
                ),
            )
        )
    if row["status_normalization"] != "valid":
        flags.append(
            c.QualityFlag(
                code=f"status_{row['status_normalization']}",
                label="Master status unknown",
                detail="Outlet master status is blank or unrecognised; raw value is preserved.",
            )
        )
    if row["credit_status"] != "valid":
        flags.append(
            c.QualityFlag(
                code=f"credit_terms_{row['credit_status']}",
                label="Credit terms not recorded",
                detail="Credit terms are unknown or unrecognised. No outstanding amount is derived from credit terms.",
            )
        )
    if row["onboarded_status"] != "valid":
        flags.append(
            c.QualityFlag(
                code="onboarded_date_invalid",
                label="Onboarding date could not be parsed",
                detail=f"Raw source value: {row['onboarded_raw']!r}.",
            )
        )
    if row["territory_status"] != "assigned":
        flags.append(
            c.QualityFlag(
                code=f"territory_{row['territory_status']}",
                label="Outlet is unassigned",
                detail=(
                    f"Town raw value {row['town_raw']!r} normalized to {row['town']!r}; "
                    "territory assignment is by normalized town only."
                ),
            )
        )
    if row["possible_duplicate_of"]:
        evidence = "; ".join(_parse_evidence(row["duplicate_evidence"]))
        flags.append(
            c.QualityFlag(
                code="suspected_duplicate",
                label=f"Possible duplicate of {row['possible_duplicate_of']}",
                detail=f"Flagged, not merged. Evidence: {evidence or 'see data quality report'}.",
            )
        )
    return flags


def _related_duplicates(
    conn: sqlite3.Connection, row: sqlite3.Row
) -> list[c.RelatedOutletItem]:
    code = row["outlet_code"]
    primary = row["possible_duplicate_of"]
    related: list[c.RelatedOutletItem] = []
    if primary:
        family = conn.execute(
            "SELECT * FROM outlets WHERE possible_duplicate_of = ? ORDER BY outlet_code",
            (primary,),
        ).fetchall()
        primary_row = conn.execute(
            "SELECT * FROM outlets WHERE outlet_code = ?", (primary,)
        ).fetchone()
        evidence_union: set[str] = set()
        for member in family:
            evidence_union.update(_parse_evidence(member["duplicate_evidence"]))
        if primary_row is not None:
            related.append(
                c.RelatedOutletItem(
                    outlet_code=primary_row["outlet_code"],
                    display_name=_display_name(
                        primary_row["name"], primary_row["outlet_code"]
                    ),
                    town=primary_row["town"],
                    evidence=sorted(evidence_union),
                )
            )
        for member in family:
            if member["outlet_code"] == code:
                continue
            related.append(
                c.RelatedOutletItem(
                    outlet_code=member["outlet_code"],
                    display_name=_display_name(member["name"], member["outlet_code"]),
                    town=member["town"],
                    evidence=_parse_evidence(member["duplicate_evidence"]),
                )
            )
    else:
        family = conn.execute(
            "SELECT * FROM outlets WHERE possible_duplicate_of = ? ORDER BY outlet_code",
            (code,),
        ).fetchall()
        for member in family:
            related.append(
                c.RelatedOutletItem(
                    outlet_code=member["outlet_code"],
                    display_name=_display_name(member["name"], member["outlet_code"]),
                    town=member["town"],
                    evidence=_parse_evidence(member["duplicate_evidence"]),
                )
            )
    return related


# ---------------------------------------------------------------------------
# My Day: explainable suggestions, daily plan, rule settings and dismissals
# ---------------------------------------------------------------------------

PLANNING_NOTICE = (
    "My Day suggestions are transparent, configurable rules — not machine learning, "
    "lead scoring or predicted potential. Billing rows are recorded sales, not receivables. "
    "A missing billing row means no recorded billing, never confirmed zero. Historical visits "
    "are imported, self-reported records, not proof of attendance. Plan changes, dismissals "
    "and rule settings are saved in the demo database volume."
)

RULE_ORDER = {
    "follow_up_due": 0,
    "unit_decline": 1,
    "billing_lapsed": 2,
    "valuable_visit_gap": 3,
    "no_billing_history": 4,
}

MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def _month_display(month: Optional[str]) -> str:
    if not month:
        return "not available"
    try:
        year, month_number = month.split("-")
        return f"{MONTH_NAMES[int(month_number) - 1]} {year}"
    except (ValueError, IndexError):
        return month


def _date_display(day: date) -> str:
    return f"{day.day:02d} {MONTH_NAMES[day.month - 1][:3]} {day.year}"


def _reporting_period_label(months: list[str]) -> str:
    if not months:
        return "No reporting period available"
    if len(months) == 1:
        return f"{_month_display(months[0])} (1 reporting month)"
    return f"{_month_display(months[0])} – {_month_display(months[-1])} ({len(months)} reporting months)"


def _business_date_notice(
    conn: sqlite3.Connection, business_day: date, months: list[str]
) -> str:
    latest = months[-1] if months else None
    data_as_of = get_meta(conn, "data_as_of") or "not recorded"
    return (
        f"Demo business date (clock): {business_day.isoformat()}. "
        f"Billing insights use the supplied reporting period {_reporting_period_label(months)}; "
        f"latest reporting month: {latest or 'not available'}; data as of: {data_as_of}. "
        "New visits and follow-up due dates use the demo business date, not the wall clock."
    )


def _top_share_threshold(values: list[int], top_pct: int) -> Optional[int]:
    positives = sorted(value for value in values if value > 0)
    if not positives:
        return None
    if top_pct >= 100:
        return positives[0]
    index = int((1 - top_pct / 100.0) * (len(positives) - 1))
    index = max(0, min(len(positives) - 1, index))
    return positives[index]


def _source_label(source: Optional[str]) -> str:
    if source == "demo_app":
        return "demo app entry"
    if source == "historical_import":
        return "historical import (self-reported)"
    return "none recorded"


def _unit_comparison(
    billing_by_month: dict[str, sqlite3.Row], months: list[str]
) -> c.UnitComparison:
    if len(months) < 2:
        return c.UnitComparison(
            earlier_month=months[-1] if months else None,
            later_month=None,
            earlier_units=None,
            later_units=None,
            unit_change=None,
            change_pct=None,
            decline_pct=None,
            state="not_comparable_missing_month",
            headline="Not enough reporting months",
            explanation=(
                "At least two consecutive reporting months are needed for a month-over-month comparison."
            ),
        )

    earlier_month, later_month = months[-2], months[-1]
    earlier = billing_by_month.get(earlier_month)
    later = billing_by_month.get(later_month)
    if earlier is None or later is None:
        missing = [month for month in (earlier_month, later_month) if month not in billing_by_month]
        missing_labels = " and ".join(_month_display(month) for month in missing)
        explanation = (
            f"Not comparable: no billing row is recorded for {missing_labels}. A missing row means "
            "no recorded billing, not zero, so no month-over-month percentage is calculated."
        )
        return c.UnitComparison(
            earlier_month=earlier_month,
            later_month=later_month,
            earlier_units=int(earlier["units"]) if earlier is not None else None,
            later_units=int(later["units"]) if later is not None else None,
            unit_change=None,
            change_pct=None,
            decline_pct=None,
            state="not_comparable_missing_month",
            headline="Month-over-month comparison not available",
            explanation=explanation,
        )

    earlier_units = int(earlier["units"])
    later_units = int(later["units"])
    earlier_label = _month_display(earlier_month)
    later_label = _month_display(later_month)
    if earlier_units == 0:
        raw_change = later_units - earlier_units
        change_text = (
            f"The raw change is +{raw_change} units, but a percentage change is undefined."
            if raw_change > 0
            else "A percentage change is undefined."
        )
        return c.UnitComparison(
            earlier_month=earlier_month,
            later_month=later_month,
            earlier_units=earlier_units,
            later_units=later_units,
            unit_change=raw_change,
            change_pct=None,
            decline_pct=None,
            state="not_comparable_zero_baseline",
            headline="Zero baseline — percentage change undefined",
            explanation=(
                f"Not comparable as a percentage: {earlier_label} recorded 0 units (zero denominator) "
                f"and {later_label} recorded {later_units} units. {change_text}"
            ),
        )

    change = later_units - earlier_units
    change_pct = round(change * 100.0 / earlier_units, 1)
    if later_units < earlier_units:
        decline_pct = round((earlier_units - later_units) * 100.0 / earlier_units, 1)
        return c.UnitComparison(
            earlier_month=earlier_month,
            later_month=later_month,
            earlier_units=earlier_units,
            later_units=later_units,
            unit_change=change,
            change_pct=change_pct,
            decline_pct=decline_pct,
            state="decline",
            headline=f"Units down {decline_pct:.1f}% month over month",
            explanation=(
                f"Recorded units fell from {earlier_units} in {earlier_label} to {later_units} in "
                f"{later_label} — down {earlier_units - later_units} units ({decline_pct:.1f}%)."
            ),
        )
    if later_units > earlier_units:
        return c.UnitComparison(
            earlier_month=earlier_month,
            later_month=later_month,
            earlier_units=earlier_units,
            later_units=later_units,
            unit_change=change,
            change_pct=change_pct,
            decline_pct=0.0,
            state="increase",
            headline=f"Units up {abs(change_pct):.1f}% month over month",
            explanation=(
                f"Recorded units rose from {earlier_units} in {earlier_label} to {later_units} in "
                f"{later_label} — up {later_units - earlier_units} units ({abs(change_pct):.1f}%)."
            ),
        )
    return c.UnitComparison(
        earlier_month=earlier_month,
        later_month=later_month,
        earlier_units=earlier_units,
        later_units=later_units,
        unit_change=0,
        change_pct=0.0,
        decline_pct=0.0,
        state="flat",
        headline="Units unchanged month over month",
        explanation=(
            f"Recorded units were unchanged at {earlier_units} in {earlier_label} and {later_label}."
        ),
    )


def get_rule_settings(conn: sqlite3.Connection, bdm_code: str) -> c.RuleSettings:
    row = conn.execute(
        "SELECT settings_json FROM my_day_rule_settings WHERE bdm_code = ?", (bdm_code,)
    ).fetchone()
    if row is None:
        return c.RuleSettings()
    try:
        return c.RuleSettings.model_validate_json(row["settings_json"])
    except (ValueError, TypeError):
        logger.warning("Ignoring unreadable My Day rule settings for %s", bdm_code)
        return c.RuleSettings()


def _build_planning_context(
    conn: sqlite3.Connection, bdm_code: str, settings: c.RuleSettings
) -> dict[str, Any]:
    bdm_row = require_bdm(conn, bdm_code)
    business_day = business_date(conn)
    months, latest_month = reporting_months(conn)
    months_set = set(months)

    territory_codes = {
        row["outlet_code"]
        for row in conn.execute(
            "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = ?", (bdm_code,)
        )
    }
    cross_codes = _cross_territory_codes(conn, bdm_code) - territory_codes
    accessible_codes = territory_codes | cross_codes

    all_outlets = {
        row["outlet_code"]: row for row in conn.execute("SELECT * FROM outlets").fetchall()
    }
    billing_by_outlet: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in conn.execute(
        "SELECT outlet_code, month, units, value FROM billing_monthly ORDER BY month"
    ):
        if row["outlet_code"] in accessible_codes and row["month"] in months_set:
            billing_by_outlet[row["outlet_code"]].append(row)

    hist_stats: dict[str, dict[str, Any]] = {}
    for row in conn.execute(
        "SELECT outlet_code, COUNT(*) AS n, MAX(visit_date) AS last_date "
        "FROM historical_visits WHERE bdm_code = ? GROUP BY outlet_code",
        (bdm_code,),
    ):
        hist_stats[row["outlet_code"]] = {
            "count": int(row["n"]),
            "last": row["last_date"],
        }
    app_stats: dict[str, dict[str, Any]] = {}
    for row in conn.execute(
        "SELECT outlet_code, COUNT(*) AS n, MAX(visit_date) AS last_date "
        "FROM app_visits WHERE bdm_code = ? GROUP BY outlet_code",
        (bdm_code,),
    ):
        app_stats[row["outlet_code"]] = {
            "count": int(row["n"]),
            "last": row["last_date"],
        }

    open_by_outlet: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in conn.execute(
        "SELECT id, outlet_code, due_date, description, commitment_ref FROM commitments "
        "WHERE bdm_code = ? AND status = 'open' ORDER BY due_date ASC, id ASC",
        (bdm_code,),
    ):
        open_by_outlet[row["outlet_code"]].append(
            {
                "due_date": row["due_date"],
                "description": row["description"],
                "ref": row["commitment_ref"] or f"FU-{row['id']:05d}",
            }
        )

    if months:
        recent_count = max(1, min(settings.recent_months, len(months)))
        recent_window = months[-recent_count:]
        prior_window = months[:-recent_count]
    else:
        recent_window = []
        prior_window = []

    recorded_values = {
        code: sum(int(row["value"]) for row in billing_by_outlet.get(code, []))
        for code in accessible_codes
    }
    territory_values = [recorded_values.get(code, 0) for code in territory_codes]
    valuable_threshold = _top_share_threshold(territory_values, settings.valuable_top_pct)
    if valuable_threshold is None:
        valuable_threshold = _top_share_threshold(
            [recorded_values.get(code, 0) for code in accessible_codes],
            settings.valuable_top_pct,
        )

    snapshots: dict[str, dict[str, Any]] = {}
    for code in sorted(accessible_codes):
        outlet_row = all_outlets.get(code)
        if outlet_row is None:
            continue
        billing_rows = sorted(
            billing_by_outlet.get(code, []), key=lambda row: row["month"]
        )
        by_month = {row["month"]: row for row in billing_rows}
        summary = _summarize_billing(billing_rows)
        hist_info = hist_stats.get(code, {"count": 0, "last": None})
        app_info = app_stats.get(code, {"count": 0, "last": None})
        hist_last = hist_info["last"]
        app_last = app_info["last"]
        candidates = [value for value in (hist_last, app_last) if value]
        last_visit = max(candidates) if candidates else None
        if last_visit is None:
            last_visit_source = None
        elif app_last and (not hist_last or app_last >= hist_last):
            last_visit_source = "demo_app"
        else:
            last_visit_source = "historical_import"

        if code in territory_codes:
            scope_basis = "territory"
        elif hist_info["count"] > 0:
            scope_basis = "previously_visited"
        else:
            scope_basis = "commitment_or_demo_visit"

        dues = open_by_outlet.get(code, [])
        overdue_count = sum(
            1
            for item in dues
            if date.fromisoformat(item["due_date"]) < business_day
        )
        snapshots[code] = {
            "outlet_code": code,
            "row": outlet_row,
            "billing_rows": billing_rows,
            "by_month": by_month,
            "summary": summary,
            "recorded_value": int(summary.total_value) if summary.total_value is not None else 0,
            "unit_comparison": _unit_comparison(by_month, months),
            "last_hist": hist_last,
            "last_app": app_last,
            "hist_count": hist_info["count"],
            "app_count": app_info["count"],
            "last_visit": last_visit,
            "last_visit_source": last_visit_source,
            "scope_basis": scope_basis,
            "open_commitments": dues,
            "overdue_count": overdue_count,
        }

    return {
        "bdm_row": bdm_row,
        "bdm": _bm_summary(bdm_row),
        "business_day": business_day,
        "months": months,
        "latest_month": latest_month,
        "recent_months": recent_window,
        "prior_months": prior_window,
        "territory_codes": territory_codes,
        "cross_codes": cross_codes,
        "accessible_codes": accessible_codes,
        "snapshots": snapshots,
        "valuable_threshold": valuable_threshold,
        "settings": settings,
    }


def _picker_item(snapshot: dict[str, Any]) -> c.OutletPickerItem:
    row = snapshot["row"]
    return c.OutletPickerItem(
        outlet_code=row["outlet_code"],
        outlet_name=row["name"],
        display_name=_display_name(row["name"], row["outlet_code"]),
        outlet_type=row["outlet_type"],
        town=row["town"],
        town_raw=row["town_raw"],
        owner_name=row["owner_name"],
        phone=row["phone_normalized"],
        phone_status=row["phone_status"],
        status=row["status"],
        status_raw=row["status_raw"],
        status_normalization=row["status_normalization"],
        credit_terms=row["credit_terms_normalized"],
        territory_status=row["territory_status"],
        scope_basis=snapshot["scope_basis"],
        possible_duplicate_of=row["possible_duplicate_of"],
        recorded_billing=snapshot["summary"],
        last_recorded_visit_date=snapshot["last_visit"],
        last_visit_source=snapshot["last_visit_source"],
        open_follow_ups=len(snapshot["open_commitments"]),
        overdue_follow_ups=snapshot["overdue_count"],
    )


def _outlet_reasons(
    snapshot: dict[str, Any],
    ctx: dict[str, Any],
    settings: c.RuleSettings,
) -> list[c.SuggestionReason]:
    reasons: list[c.SuggestionReason] = []
    row = snapshot["row"]
    business_day: date = ctx["business_day"]
    months: list[str] = ctx["months"]
    recent_months: list[str] = ctx["recent_months"]
    prior_months: list[str] = ctx["prior_months"]

    # 1. Follow-up commitments due in the configured demo-calendar window.
    dues = snapshot["open_commitments"]
    if dues:
        due_entries = [
            (date.fromisoformat(item["due_date"]), item) for item in dues
        ]
        window_end = business_day + timedelta(days=settings.follow_up_window_days)
        in_window = [(due, item) for due, item in due_entries if due <= window_end]
        if in_window:
            overdue = [(due, item) for due, item in in_window if due < business_day]
            earliest_date, earliest_item = in_window[0]
            description = earliest_item["description"]
            if overdue:
                points = 100
                explanation = (
                    f"{len(in_window)} open follow-up commitment(s) fall due by "
                    f"{_date_display(window_end)}; {len(overdue)} already overdue. Earliest: "
                    f"“{description}” was due {_date_display(earliest_date)}."
                )
            elif earliest_date == business_day:
                points = 80
                explanation = (
                    f"Open follow-up commitment “{description}” is due today "
                    f"({_date_display(earliest_date)}); {len(in_window)} due within the "
                    f"{settings.follow_up_window_days}-day window."
                )
            else:
                points = 60
                explanation = (
                    f"{len(in_window)} open follow-up commitment(s) are due by "
                    f"{_date_display(window_end)}; earliest “{description}” is due "
                    f"{_date_display(earliest_date)}."
                )
            reasons.append(
                c.SuggestionReason(
                    rule_code="follow_up_due",
                    rule_label="Follow-up commitments due",
                    category="follow_up",
                    explanation=explanation,
                    supporting_values=[
                        c.EvidenceItem(
                            label="Open follow-ups due/overdue in window",
                            value=f"{len(in_window)} of {len(dues)} open",
                        ),
                        c.EvidenceItem(label="Overdue now", value=str(len(overdue))),
                        c.EvidenceItem(
                            label="Earliest due date", value=_date_display(earliest_date)
                        ),
                        c.EvidenceItem(
                            label="Earliest commitment", value=description
                        ),
                        c.EvidenceItem(
                            label="Window",
                            value=(
                                f"{settings.follow_up_window_days} days after demo business date "
                                f"{_date_display(business_day)} (to {_date_display(window_end)})"
                            ),
                        ),
                    ],
                    points=points,
                )
            )

    # 2. Previously billing, but no billing rows in the recent window.
    if recent_months and prior_months:
        by_month = snapshot["by_month"]
        recent_present = [month for month in recent_months if month in by_month]
        prior_present = [month for month in prior_months if month in by_month]
        if prior_present and not recent_present:
            last_month = max(prior_present)
            last_row = by_month[last_month]
            last_units = int(last_row["units"])
            last_value = int(last_row["value"])
            reasons.append(
                c.SuggestionReason(
                    rule_code="billing_lapsed",
                    rule_label="Previously billing, no recent record",
                    category="reactivation",
                    explanation=(
                        f"No billing row is recorded in {_month_display(recent_months[0])} to "
                        f"{_month_display(recent_months[-1])} ({len(recent_months)} reporting months), "
                        f"although earlier months have recorded billing. Last recorded month: "
                        f"{_month_display(last_month)} ({last_units} units, {_inr(last_value)}). "
                        "A missing row means no recorded billing, not confirmed zero."
                    ),
                    supporting_values=[
                        c.EvidenceItem(
                            label="Recent window",
                            value=(
                                f"{_month_display(recent_months[0])} – "
                                f"{_month_display(recent_months[-1])} ({len(recent_months)} months)"
                            ),
                        ),
                        c.EvidenceItem(
                            label="Months recorded in window",
                            value=f"0 of {len(recent_months)}",
                        ),
                        c.EvidenceItem(
                            label="Prior months with recorded billing",
                            value=f"{len(prior_present)} of {len(prior_months)}",
                        ),
                        c.EvidenceItem(
                            label="Last recorded month", value=_month_display(last_month)
                        ),
                        c.EvidenceItem(
                            label="Last recorded units", value=f"{last_units} units"
                        ),
                        c.EvidenceItem(
                            label="Last recorded value", value=_inr(last_value)
                        ),
                        c.EvidenceItem(
                            label="Interpretation",
                            value="No row supplied — not confirmed zero sales.",
                        ),
                    ],
                    points=70,
                )
            )

    # 3. Significant unit decline between comparable adjacent reporting months.
    comparison = snapshot["unit_comparison"]
    if (
        comparison.state == "decline"
        and comparison.decline_pct is not None
        and comparison.decline_pct >= settings.decline_threshold_pct
    ):
        earlier_units = comparison.earlier_units or 0
        later_units = comparison.later_units or 0
        reasons.append(
            c.SuggestionReason(
                rule_code="unit_decline",
                rule_label="Significant unit decline between comparable months",
                category="reactivation",
                explanation=(
                    f"{comparison.explanation} This meets the configured "
                    f"{settings.decline_threshold_pct}% decline threshold."
                ),
                supporting_values=[
                    c.EvidenceItem(
                        label="Earlier month",
                        value=(
                            f"{_month_display(comparison.earlier_month)}: "
                            f"{earlier_units} units recorded"
                        ),
                    ),
                    c.EvidenceItem(
                        label="Latest month",
                        value=(
                            f"{_month_display(comparison.later_month)}: "
                            f"{later_units} units recorded"
                        ),
                    ),
                    c.EvidenceItem(
                        label="Unit change",
                        value=f"-{earlier_units - later_units} units",
                    ),
                    c.EvidenceItem(
                        label="Unit decline", value=f"{comparison.decline_pct:.1f}%"
                    ),
                    c.EvidenceItem(
                        label="Decline threshold",
                        value=f">= {settings.decline_threshold_pct}%",
                    ),
                    c.EvidenceItem(
                        label="Comparison basis",
                        value="Adjacent reporting months with a recorded row in both; earlier units > 0",
                    ),
                ],
                points=75,
            )
        )

    # 4. Historically valuable by recorded billing, with no recent recorded visit.
    threshold = ctx["valuable_threshold"]
    total_value = snapshot["recorded_value"]
    last_visit = snapshot["last_visit"]
    last_source = snapshot["last_visit_source"]
    days_since: Optional[int] = None
    if last_visit:
        days_since = max(0, (business_day - date.fromisoformat(last_visit)).days)
    gap_days = settings.visit_gap_days
    if (
        threshold is not None
        and total_value > 0
        and total_value >= threshold
        and (last_visit is None or (days_since is not None and days_since > gap_days))
    ):
        if last_visit is None:
            visit_sentence = "No recorded visit is on file for you at this outlet."
            last_visit_text = "None recorded"
            days_text = "No recorded visit on file"
            points = 70
        else:
            visit_sentence = (
                f"Last recorded visit was {_date_display(date.fromisoformat(last_visit))} "
                f"({_source_label(last_source)}), {days_since} days before the demo business date."
            )
            last_visit_text = (
                f"{_date_display(date.fromisoformat(last_visit))} · "
                f"{_source_label(last_source)}"
            )
            days_text = str(days_since)
            points = 65
        reasons.append(
            c.SuggestionReason(
                rule_code="valuable_visit_gap",
                rule_label="Historically valuable, no recent recorded visit",
                category="reactivation",
                explanation=(
                    f"Historically valuable by recorded billing: {_inr(total_value)} across "
                    f"{snapshot['summary'].recorded_month_count} recorded month(s), in the top "
                    f"{settings.valuable_top_pct}% of your territory (threshold "
                    f"{_inr(threshold)}). {visit_sentence} No recorded visit falls within the last "
                    f"{gap_days} days. Historical visits are self-reported records, not verified "
                    "attendance."
                ),
                supporting_values=[
                    c.EvidenceItem(
                        label="Total recorded value (supplied months)",
                        value=_inr(total_value),
                    ),
                    c.EvidenceItem(
                        label="Recorded billing months",
                        value=f"{snapshot['summary'].recorded_month_count} of {len(months)}",
                    ),
                    c.EvidenceItem(
                        label="Valuable threshold",
                        value=(
                            f"Top {settings.valuable_top_pct}% of territory "
                            f"(>= {_inr(threshold)})"
                        ),
                    ),
                    c.EvidenceItem(
                        label="Last recorded visit", value=last_visit_text
                    ),
                    c.EvidenceItem(
                        label="Days since last recorded visit", value=days_text
                    ),
                    c.EvidenceItem(
                        label="Visit-gap threshold",
                        value=(
                            f"> {gap_days} days before demo business date "
                            f"{_date_display(business_day)}"
                        ),
                    ),
                    c.EvidenceItem(
                        label="Record caveat",
                        value="Imported historical visits are self-reported records, not verified attendance.",
                    ),
                ],
                points=points,
            )
        )

    # 5. No billing history to investigate (absence of rows, not confirmed zero).
    if not snapshot["billing_rows"] and months:
        last_visit_text = (
            f"{_date_display(date.fromisoformat(snapshot['last_visit']))} · "
            f"{_source_label(snapshot['last_visit_source'])}"
            if snapshot["last_visit"]
            else "None recorded"
        )
        reasons.append(
            c.SuggestionReason(
                rule_code="no_billing_history",
                rule_label="No billing history to investigate",
                category="reactivation",
                explanation=(
                    f"No billing rows are recorded in {_month_display(months[0])} to "
                    f"{_month_display(months[-1])} (0 of {len(months)} reporting months). This is "
                    "absence of recorded billing, not confirmed zero sales; investigate whether "
                    "records are missing or the outlet is inactive."
                ),
                supporting_values=[
                    c.EvidenceItem(
                        label="Recorded billing rows",
                        value=f"0 of {len(months)} months",
                    ),
                    c.EvidenceItem(
                        label="Reporting period", value=_reporting_period_label(months)
                    ),
                    c.EvidenceItem(
                        label="Recorded visits on file",
                        value=(
                            f"{snapshot['hist_count']} historical import(s), "
                            f"{snapshot['app_count']} demo app entry/entries"
                        ),
                    ),
                    c.EvidenceItem(
                        label="Latest recorded visit", value=last_visit_text
                    ),
                    c.EvidenceItem(
                        label="Master status",
                        value=(
                            f"{row['status'] or 'Unknown'} (separate from billing activity)"
                        ),
                    ),
                    c.EvidenceItem(
                        label="Interpretation",
                        value="No row supplied — absence of records, not confirmed zero sales.",
                    ),
                ],
                points=50,
            )
        )

    reasons.sort(key=lambda reason: (-reason.points, RULE_ORDER.get(reason.rule_code, 99)))
    return reasons


def _rule_info(ctx: dict[str, Any], settings: c.RuleSettings) -> c.RuleInfo:
    months: list[str] = ctx["months"]
    recent_months: list[str] = ctx["recent_months"]
    prior_months: list[str] = ctx["prior_months"]
    business_day: date = ctx["business_day"]
    window_end = business_day + timedelta(days=settings.follow_up_window_days)
    threshold = ctx["valuable_threshold"]

    if recent_months:
        recent_text = (
            f"Last {len(recent_months)} reporting month(s): "
            f"{_month_display(recent_months[0])} – {_month_display(recent_months[-1])}"
        )
    else:
        recent_text = "No reporting months are available."
    if prior_months:
        prior_text = (
            f"Earlier months in the reporting period: {_month_display(prior_months[0])} – "
            f"{_month_display(prior_months[-1])} ({len(prior_months)} month(s))."
        )
    else:
        prior_text = "There is no earlier reporting month, so the lapsed-billing rule cannot trigger."
    if len(months) >= 2:
        earlier = _month_display(months[-2])
        later = _month_display(months[-1])
        decline_text = (
            f"Compares {earlier} with {later}; both must have a recorded billing row, earlier "
            f"units must be greater than 0, and the unit decline must be at least "
            f"{settings.decline_threshold_pct}%. Missing months and zero baselines are not "
            "comparable and are skipped."
        )
    else:
        decline_text = (
            "Needs two consecutive reporting months with recorded rows; there are not enough "
            "months in this dataset to compare."
        )
    if threshold is not None:
        valuable_text = (
            f"Total recorded value across all supplied months in the top {settings.valuable_top_pct}% "
            f"of your territory (threshold {_inr(threshold)}), with no recorded visit in more than "
            f"{settings.visit_gap_days} days before the demo business date {_date_display(business_day)}."
        )
    else:
        valuable_text = (
            f"Needs recorded billing value in your territory to calculate the top "
            f"{settings.valuable_top_pct}% threshold; none is available."
        )
    if months:
        no_billing_text = (
            f"No billing row in any of the {len(months)} reporting month(s) "
            f"({_month_display(months[0])} – {_month_display(months[-1])}); treated as no recorded "
            "billing to investigate, never as confirmed zero."
        )
    else:
        no_billing_text = "No reporting months are available."

    definitions = [
        c.RuleDefinition(
            code="follow_up_due",
            label="Follow-up commitments due",
            category="follow_up",
            summary=(
                "Open follow-up commitments dated in the due window on the demo business calendar."
            ),
            effective_rule=(
                f"Open follow-ups due on or before {_date_display(window_end)} "
                f"({settings.follow_up_window_days} days after demo business date "
                f"{_date_display(business_day)}). Overdue commitments stay included."
            ),
            points="100 overdue · 80 due today · 60 due within window",
            data_note="Follow-up due dates are demo-calendar commitments, not historical visit records.",
        ),
        c.RuleDefinition(
            code="billing_lapsed",
            label="Previously billing, no recent record",
            category="reactivation",
            summary=(
                "At least one recorded billing row in earlier months, but no billing row in the recent window."
            ),
            effective_rule=f"{recent_text}. {prior_text}",
            points="70",
            data_note="No row supplied is no recorded billing, not confirmed zero sales or debt.",
        ),
        c.RuleDefinition(
            code="unit_decline",
            label="Significant unit decline between comparable months",
            category="reactivation",
            summary=(
                "Recorded units fell by at least the threshold between the latest two reporting months."
            ),
            effective_rule=decline_text,
            points="75",
            data_note="Uses recorded units only, not value or estimated potential.",
        ),
        c.RuleDefinition(
            code="valuable_visit_gap",
            label="Historically valuable, no recent recorded visit",
            category="reactivation",
            summary=(
                "High recorded billing history relative to the territory, with no recorded visit for more than the gap threshold."
            ),
            effective_rule=valuable_text,
            points="70 never visited · 65 gap",
            data_note=(
                "Historical visits are imported, self-reported records; they are not proof of attendance. "
                "No future potential or recovery revenue is estimated."
            ),
        ),
        c.RuleDefinition(
            code="no_billing_history",
            label="No billing history to investigate",
            category="reactivation",
            summary="No recorded billing rows in the reporting period; investigate whether records are missing.",
            effective_rule=no_billing_text,
            points="50",
            data_note="Absence of a billing row may mean no sales or missing records; it is not filled as zero.",
        ),
    ]
    return c.RuleInfo(
        settings=settings,
        defaults=c.RuleSettings(),
        recent_months_effective=len(recent_months),
        recent_window_months=recent_months,
        prior_window_months=prior_months,
        definitions=definitions,
        settings_note=(
            "Thresholds are saved per demo BDM in the demo database. These are deterministic, "
            "explainable rules — not machine learning, lead scoring or generated outlet "
            "potential. Outlets with no recorded billing are never filled as zero. Reactivation "
            "suggestions are listed before follow-up-only suggestions so active outlets do not "
            "crowd them out."
        ),
    )


def _suggestion_from_snapshot(
    snapshot: dict[str, Any],
    ctx: dict[str, Any],
    settings: c.RuleSettings,
    *,
    reasons: Optional[list[c.SuggestionReason]] = None,
    dismiss_row: Optional[sqlite3.Row] = None,
) -> c.OutletSuggestion:
    if reasons is None:
        reasons = _outlet_reasons(snapshot, ctx, settings)
    return c.OutletSuggestion(
        outlet=_picker_item(snapshot),
        priority_score=sum(reason.points for reason in reasons),
        is_reactivation=any(reason.category == "reactivation" for reason in reasons),
        has_follow_up=any(reason.category == "follow_up" for reason in reasons),
        reasons=reasons,
        dismissed_at=dismiss_row["dismissed_at"] if dismiss_row is not None else None,
        dismiss_note=dismiss_row["note"] if dismiss_row is not None else None,
    )


def get_my_day(conn: sqlite3.Connection, bdm_code: str) -> c.MyDayResponse:
    bdm_row = require_bdm(conn, bdm_code)
    settings = get_rule_settings(conn, bdm_code)
    ctx = _build_planning_context(conn, bdm_code, settings)
    business_day: date = ctx["business_day"]
    plan_date = business_day.isoformat()
    snapshots: dict[str, dict[str, Any]] = ctx["snapshots"]

    evaluated: dict[str, list[c.SuggestionReason]] = {}
    for code, snapshot in snapshots.items():
        reasons = _outlet_reasons(snapshot, ctx, settings)
        if reasons:
            evaluated[code] = reasons

    plan_rows = conn.execute(
        "SELECT * FROM my_day_plan_items WHERE bdm_code = ? AND plan_date = ? "
        "ORDER BY position ASC, added_at ASC, outlet_code ASC",
        (bdm_code, plan_date),
    ).fetchall()
    plan_codes = {row["outlet_code"] for row in plan_rows}
    dismiss_rows = {
        row["outlet_code"]: row
        for row in conn.execute(
            "SELECT outlet_code, note, dismissed_at FROM my_day_dismissals WHERE bdm_code = ?",
            (bdm_code,),
        )
    }

    plan_items: list[c.PlanItem] = []
    for row in plan_rows:
        snapshot = snapshots.get(row["outlet_code"])
        if snapshot is None:
            continue
        reasons = evaluated.get(row["outlet_code"], [])
        plan_items.append(
            c.PlanItem(
                position=int(row["position"]),
                plan_date=row["plan_date"],
                source=row["source"],
                added_at=row["added_at"],
                updated_at=row["updated_at"],
                outlet=_picker_item(snapshot),
                priority_score=sum(reason.points for reason in reasons),
                is_reactivation=any(reason.category == "reactivation" for reason in reasons),
                reasons=reasons,
            )
        )

    suggestions: list[c.OutletSuggestion] = []
    dismissed_suggestions: list[c.OutletSuggestion] = []
    for code in sorted(evaluated):
        if code in plan_codes:
            continue
        reasons = evaluated[code]
        snapshot = snapshots[code]
        if code in dismiss_rows:
            dismissed_suggestions.append(
                _suggestion_from_snapshot(
                    snapshot,
                    ctx,
                    settings,
                    reasons=reasons,
                    dismiss_row=dismiss_rows[code],
                )
            )
        else:
            suggestions.append(
                _suggestion_from_snapshot(
                    snapshot, ctx, settings, reasons=reasons
                )
            )

    # Reactivation opportunities come first so active follow-ups do not dominate the list.
    suggestions.sort(
        key=lambda item: (
            0 if item.is_reactivation else 1,
            -item.priority_score,
            item.outlet.outlet_code,
        )
    )
    dismissed_suggestions.sort(
        key=lambda item: (item.dismissed_at or "", item.outlet.outlet_code),
        reverse=True,
    )

    available_outlets = [
        _picker_item(snapshots[code])
        for code in sorted(
            snapshots,
            key=lambda code: (
                (snapshots[code]["row"]["name"] or "").casefold(),
                code,
            ),
        )
    ]
    due_rows = conn.execute(
        _COMMITMENT_SELECT
        + "WHERE c.bdm_code = ? AND c.status = 'open' AND c.due_date <= ? "
        "ORDER BY c.due_date ASC, c.id ASC",
        (bdm_code, business_day.isoformat()),
    ).fetchall()
    due_follow_ups = [_commitment_item(row, business_day) for row in due_rows]

    territory_in_scope = len(ctx["territory_codes"] & set(snapshots))
    counts = c.MyDayCounts(
        territory_outlets=territory_in_scope,
        accessible_outlets=len(snapshots),
        linked_outlets=len(snapshots) - territory_in_scope,
        planned_count=len(plan_items),
        suggestion_count=len(suggestions),
        reactivation_suggestion_count=sum(
            1 for item in suggestions if item.is_reactivation
        ),
        follow_up_suggestion_count=sum(
            1 for item in suggestions if item.has_follow_up
        ),
        dismissed_count=len(dismissed_suggestions),
        due_follow_up_count=len(due_follow_ups),
        overdue_follow_up_count=sum(
            1 for item in due_follow_ups if item.due_state == "overdue"
        ),
    )

    return c.MyDayResponse(
        bdm=_bm_summary(bdm_row),
        business_date=plan_date,
        business_date_notice=_business_date_notice(conn, business_day, ctx["months"]),
        latest_reporting_month=ctx["latest_month"],
        reporting_months=ctx["months"],
        reporting_period_label=_reporting_period_label(ctx["months"]),
        data_as_of=get_meta(conn, "data_as_of") or None,
        planning_notice=PLANNING_NOTICE,
        rule_info=_rule_info(ctx, settings),
        counts=counts,
        plan=plan_items,
        suggestions=suggestions,
        dismissed_suggestions=dismissed_suggestions,
        available_outlets=available_outlets,
        due_follow_ups=due_follow_ups,
    )


def _normalize_plan_positions(
    conn: sqlite3.Connection, bdm_code: str, plan_date: str
) -> None:
    rows = conn.execute(
        "SELECT outlet_code FROM my_day_plan_items WHERE bdm_code = ? AND plan_date = ? "
        "ORDER BY position ASC, added_at ASC, outlet_code ASC",
        (bdm_code, plan_date),
    ).fetchall()
    for index, row in enumerate(rows):
        conn.execute(
            "UPDATE my_day_plan_items SET position = ? "
            "WHERE bdm_code = ? AND plan_date = ? AND outlet_code = ?",
            (index, bdm_code, plan_date, row["outlet_code"]),
        )


def add_to_plan(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> c.MyDayResponse:
    require_bdm(conn, bdm_code)
    settings = get_rule_settings(conn, bdm_code)
    ctx = _build_planning_context(conn, bdm_code, settings)
    code = outlet_code.strip()
    snapshot = ctx["snapshots"].get(code)
    if snapshot is None:
        raise ScopeError("Outlet is outside the selected demo BDM's accessible scope.")
    plan_date = ctx["business_day"].isoformat()
    existing = conn.execute(
        "SELECT 1 FROM my_day_plan_items WHERE bdm_code = ? AND plan_date = ? AND outlet_code = ?",
        (bdm_code, plan_date, code),
    ).fetchone()
    if existing is None:
        reasons = _outlet_reasons(snapshot, ctx, settings)
        source = "suggested" if reasons else "manual"
        next_position = int(
            conn.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 AS next_position "
                "FROM my_day_plan_items WHERE bdm_code = ? AND plan_date = ?",
                (bdm_code, plan_date),
            ).fetchone()["next_position"]
        )
        now = utc_now_iso()
        conn.execute(
            "INSERT INTO my_day_plan_items(bdm_code, plan_date, outlet_code, position, "
            "source, added_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (bdm_code, plan_date, code, next_position, source, now, now),
        )
        conn.commit()
    return get_my_day(conn, bdm_code)


def remove_from_plan(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> c.MyDayResponse:
    require_bdm(conn, bdm_code)
    settings = get_rule_settings(conn, bdm_code)
    ctx = _build_planning_context(conn, bdm_code, settings)
    code = outlet_code.strip()
    if code not in ctx["snapshots"]:
        raise ScopeError("Outlet is outside the selected demo BDM's accessible scope.")
    plan_date = ctx["business_day"].isoformat()
    conn.execute(
        "DELETE FROM my_day_plan_items WHERE bdm_code = ? AND plan_date = ? AND outlet_code = ?",
        (bdm_code, plan_date, code),
    )
    _normalize_plan_positions(conn, bdm_code, plan_date)
    conn.commit()
    return get_my_day(conn, bdm_code)


def reorder_plan(
    conn: sqlite3.Connection, bdm_code: str, outlet_codes: list[str]
) -> c.MyDayResponse:
    require_bdm(conn, bdm_code)
    plan_date = business_date(conn).isoformat()
    existing_rows = conn.execute(
        "SELECT outlet_code FROM my_day_plan_items WHERE bdm_code = ? AND plan_date = ? "
        "ORDER BY position ASC, added_at ASC, outlet_code ASC",
        (bdm_code, plan_date),
    ).fetchall()
    existing = [row["outlet_code"] for row in existing_rows]
    if len(set(outlet_codes)) != len(outlet_codes) or set(outlet_codes) != set(existing):
        raise DomainValidationError(
            "Plan order must list each currently planned outlet exactly once."
        )
    now = utc_now_iso()
    for index, code in enumerate(outlet_codes):
        conn.execute(
            "UPDATE my_day_plan_items SET position = ?, updated_at = ? "
            "WHERE bdm_code = ? AND plan_date = ? AND outlet_code = ?",
            (index, now, bdm_code, plan_date, code),
        )
    conn.commit()
    return get_my_day(conn, bdm_code)


def dismiss_suggestion(
    conn: sqlite3.Connection,
    bdm_code: str,
    outlet_code: str,
    payload: c.DismissRequest,
) -> c.MyDayResponse:
    require_bdm(conn, bdm_code)
    settings = get_rule_settings(conn, bdm_code)
    ctx = _build_planning_context(conn, bdm_code, settings)
    code = outlet_code.strip()
    snapshot = ctx["snapshots"].get(code)
    if snapshot is None:
        raise ScopeError("Outlet is outside the selected demo BDM's accessible scope.")
    reasons = _outlet_reasons(snapshot, ctx, settings)
    if not reasons:
        raise DomainValidationError(
            "Outlet has no active suggestion to dismiss under the current rules."
        )
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO my_day_dismissals(bdm_code, outlet_code, note, dismissed_at) "
        "VALUES (?, ?, ?, ?) "
        "ON CONFLICT(bdm_code, outlet_code) DO UPDATE SET "
        "note = excluded.note, dismissed_at = excluded.dismissed_at",
        (bdm_code, code, payload.note, now),
    )
    conn.commit()
    return get_my_day(conn, bdm_code)


def restore_suggestion(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> c.MyDayResponse:
    require_bdm(conn, bdm_code)
    settings = get_rule_settings(conn, bdm_code)
    ctx = _build_planning_context(conn, bdm_code, settings)
    code = outlet_code.strip()
    if code not in ctx["snapshots"]:
        raise ScopeError("Outlet is outside the selected demo BDM's accessible scope.")
    conn.execute(
        "DELETE FROM my_day_dismissals WHERE bdm_code = ? AND outlet_code = ?",
        (bdm_code, code),
    )
    conn.commit()
    return get_my_day(conn, bdm_code)


def update_rule_settings(
    conn: sqlite3.Connection,
    bdm_code: str,
    payload: c.RuleSettingsUpdate,
) -> c.MyDayResponse:
    require_bdm(conn, bdm_code)
    settings = c.RuleSettings(**payload.model_dump())
    now = utc_now_iso()
    conn.execute(
        "INSERT INTO my_day_rule_settings(bdm_code, settings_json, updated_at) "
        "VALUES (?, ?, ?) "
        "ON CONFLICT(bdm_code) DO UPDATE SET "
        "settings_json = excluded.settings_json, updated_at = excluded.updated_at",
        (bdm_code, settings.model_dump_json(), now),
    )
    conn.commit()
    return get_my_day(conn, bdm_code)


def _outlet_profile(row: sqlite3.Row) -> c.OutletProfile:
    return c.OutletProfile(
        outlet_code=row["outlet_code"],
        outlet_name=row["name"],
        display_name=_display_name(row["name"], row["outlet_code"]),
        name_missing=bool(row["name_missing"]),
        outlet_type=row["outlet_type"],
        outlet_type_raw=row["outlet_type_raw"],
        town=row["town"],
        town_raw=row["town_raw"],
        owner_name=row["owner_name"],
        phone=row["phone_normalized"],
        phone_raw=row["phone_raw"],
        phone_status=row["phone_status"],
        onboarded_date=row["onboarded_date"],
        onboarded_raw=row["onboarded_raw"],
        onboarded_format=row["onboarded_format"],
        credit_terms=row["credit_terms_normalized"],
        credit_terms_raw=row["credit_terms_raw"],
        credit_kind=row["credit_kind"],
        status=row["status"],
        status_raw=row["status_raw"],
        status_normalization=row["status_normalization"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        location_status=row["location_status"],
        territory_status=row["territory_status"],
        assigned_bdm_code=row["assigned_bdm_code"],
        possible_duplicate_of=row["possible_duplicate_of"],
        duplicate_evidence=_parse_evidence(row["duplicate_evidence"]),
    )


def _require_outlet_access(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> tuple[sqlite3.Row, str]:
    outlet = conn.execute(
        "SELECT * FROM outlets WHERE outlet_code = ?", (outlet_code,)
    ).fetchone()
    if outlet is None:
        raise LookupError("Outlet not found.")
    if outlet["assigned_bdm_code"] == bdm_code:
        return outlet, "territory"
    hist = conn.execute(
        "SELECT 1 FROM historical_visits WHERE bdm_code = ? AND outlet_code = ? LIMIT 1",
        (bdm_code, outlet_code),
    ).fetchone()
    if hist:
        return outlet, "previously_visited"
    other = conn.execute(
        "SELECT 1 FROM commitments WHERE bdm_code = ? AND outlet_code = ? "
        "UNION ALL SELECT 1 FROM app_visits WHERE bdm_code = ? AND outlet_code = ? LIMIT 1",
        (bdm_code, outlet_code, bdm_code, outlet_code),
    ).fetchone()
    if other:
        return outlet, "commitment_or_demo_visit"
    raise ScopeError("Outlet is outside the selected demo BDM's territory scope.")


def _app_visit_item(row: sqlite3.Row) -> c.AppVisitItem:
    workflow_outcome = row["workflow_outcome"] if "workflow_outcome" in row.keys() else None
    return c.AppVisitItem(
        id=row["id"],
        visit_ref=row["visit_ref"] or f"APP-{row['id']:05d}",
        visit_date=row["visit_date"],
        outcome_tag=row["outcome_tag"],
        outcome_note=row["outcome_note"],
        created_at=row["created_at"],
        workflow_outcome=workflow_outcome,
        workflow_outcome_label=(
            wc.OUTCOME_LABELS.get(workflow_outcome) if workflow_outcome else None
        ),
        blocker=row["blocker"] if "blocker" in row.keys() else None,
        agreed_action=row["agreed_action"] if "agreed_action" in row.keys() else None,
        responsible_person=(
            row["responsible_person"] if "responsible_person" in row.keys() else None
        ),
        follow_up_date=row["follow_up_date"] if "follow_up_date" in row.keys() else None,
    )


def _latest_recorded_visit(
    hist_row: Optional[sqlite3.Row],
    app_row: Optional[sqlite3.Row],
) -> Optional[c.LatestRecordedVisit]:
    candidates: list[tuple[str, int, str]] = []
    if hist_row is not None:
        candidates.append((hist_row["visit_date"], 0, "historical_import"))
    if app_row is not None:
        candidates.append((app_row["visit_date"], 1, "demo_app"))
    if not candidates:
        return None
    _, _, record_type = max(candidates)
    if record_type == "demo_app":
        assert app_row is not None
        outcome_labels = dict(OUTCOME_TAGS)
        return c.LatestRecordedVisit(
            record_type="demo_app",
            source_label="Demo app entry — self-reported, not verified attendance",
            visit_ref=app_row["visit_ref"] or f"APP-{app_row['id']:05d}",
            visit_date=app_row["visit_date"],
            check_in=None,
            duration_minutes=None,
            purpose=(
                outcome_labels.get(app_row["outcome_tag"])
                if app_row["outcome_tag"]
                else (
                    wc.OUTCOME_LABELS.get(app_row["workflow_outcome"])
                    if "workflow_outcome" in app_row.keys() and app_row["workflow_outcome"]
                    else None
                )
            ),
            remarks=app_row["outcome_note"],
            note=(
                "Recorded in this demo app on the demo business date. Self-reported; "
                "no GPS or attendance verification."
            ),
        )
    assert hist_row is not None
    return c.LatestRecordedVisit(
        record_type="historical_import",
        source_label="Historical imported visit — self-reported, unverified",
        visit_ref=hist_row["visit_id"],
        visit_date=hist_row["visit_date"],
        check_in=minutes_to_hhmm(hist_row["check_in_minutes"]),
        duration_minutes=hist_row["duration_minutes"],
        purpose=(
            hist_row["purpose_normalized"] or hist_row["purpose_raw"] or None
        ),
        remarks=hist_row["remarks"],
        note="Imported historical log entry. Self-reported record; not verified attendance.",
    )


def get_outlet_brief(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> c.OutletBriefResponse:
    bdm_row = require_bdm(conn, bdm_code)
    bdm = _bm_summary(bdm_row)
    outlet, access_basis = _require_outlet_access(conn, bdm_code, outlet_code)
    business_day = business_date(conn)
    months, latest_month = reporting_months(conn)

    billing_rows = conn.execute(
        "SELECT month, units, value FROM billing_monthly WHERE outlet_code = ? ORDER BY month",
        (outlet_code,),
    ).fetchall()
    billing_by_month = {row["month"]: row for row in billing_rows}
    month_items: list[c.BillingMonthRow] = []
    for month in months:
        if month not in billing_by_month:
            month_items.append(
                c.BillingMonthRow(
                    month=month, state="no_recorded_billing", units=None, value=None
                )
            )
        else:
            row = billing_by_month[month]
            month_items.append(
                c.BillingMonthRow(
                    month=month,
                    state="explicit_zero" if int(row["units"]) == 0 else "recorded",
                    units=int(row["units"]),
                    value=int(row["value"]),
                )
            )
    recorded_rows = [row for row in billing_rows]
    summary = _summarize_billing(recorded_rows)
    billing_series = c.BillingSeries(
        latest_reporting_month=latest_month,
        months=month_items,
        recorded_month_count=len(recorded_rows),
        months_without_record_count=sum(
            1 for item in month_items if item.state == "no_recorded_billing"
        ),
        explicit_zero_month_count=sum(
            1 for item in month_items if item.state == "explicit_zero"
        ),
        total_units=summary.total_units,
        total_value=summary.total_value,
        notice=BILLING_NOTICE,
    )

    commitment_rows = conn.execute(
        _COMMITMENT_SELECT
        + "WHERE c.bdm_code = ? AND c.outlet_code = ? "
        "ORDER BY CASE c.status WHEN 'open' THEN 0 ELSE 1 END, c.due_date ASC, c.id DESC",
        (bdm_code, outlet_code),
    ).fetchall()
    commitments = [_commitment_item(row, business_day) for row in commitment_rows]

    hist_rows = conn.execute(
        "SELECT * FROM historical_visits WHERE bdm_code = ? AND outlet_code = ? "
        "ORDER BY visit_date DESC, visit_id DESC",
        (bdm_code, outlet_code),
    ).fetchall()
    historical_visits = [
        c.HistoricalVisitItem(
            visit_id=row["visit_id"],
            visit_date=row["visit_date"],
            visit_date_raw=row["visit_date_raw"],
            check_in=minutes_to_hhmm(row["check_in_minutes"]),
            duration_minutes=row["duration_minutes"],
            purpose_raw=row["purpose_raw"],
            purpose_normalized=row["purpose_normalized"],
            remarks=row["remarks"],
        )
        for row in hist_rows
    ]

    app_rows = conn.execute(
        "SELECT * FROM app_visits WHERE bdm_code = ? AND outlet_code = ? "
        "ORDER BY created_at DESC, id DESC",
        (bdm_code, outlet_code),
    ).fetchall()
    app_visits = [_app_visit_item(row) for row in app_rows]

    quality_flags = _quality_flags(outlet)
    possible_duplicates = _related_duplicates(conn, outlet)

    unit_comparison = _unit_comparison(billing_by_month, months)
    latest_recorded_visit = _latest_recorded_visit(
        hist_rows[0] if hist_rows else None,
        app_rows[0] if app_rows else None,
    )
    open_commitments_from_new_visits = [
        item
        for item in commitments
        if item.status == "open" and item.source_visit_id is not None
    ]
    planning_settings = get_rule_settings(conn, bdm_code)
    planning_ctx = _build_planning_context(conn, bdm_code, planning_settings)
    planning_snapshot = planning_ctx["snapshots"].get(outlet_code)
    rule_reasons = (
        _outlet_reasons(planning_snapshot, planning_ctx, planning_settings)
        if planning_snapshot is not None
        else []
    )
    in_plan = (
        conn.execute(
            "SELECT 1 FROM my_day_plan_items WHERE bdm_code = ? AND plan_date = ? "
            "AND outlet_code = ?",
            (bdm_code, business_day.isoformat(), outlet_code),
        ).fetchone()
        is not None
    )
    is_dismissed = (
        conn.execute(
            "SELECT 1 FROM my_day_dismissals WHERE bdm_code = ? AND outlet_code = ?",
            (bdm_code, outlet_code),
        ).fetchone()
        is not None
    )
    if rule_reasons:
        suggestion_summary = (
            f"{len(rule_reasons)} My Day rule(s) flag this outlet under the current rule settings."
        )
    else:
        suggestion_summary = (
            "No active My Day rule flags this outlet under the current rule settings."
        )
    suggestion_context = c.SuggestionContext(
        is_suggested=bool(rule_reasons),
        in_plan=in_plan,
        dismissed=is_dismissed,
        priority_score=sum(reason.points for reason in rule_reasons),
        is_reactivation=any(
            reason.category == "reactivation" for reason in rule_reasons
        ),
        reasons=rule_reasons,
        summary=suggestion_summary,
    )

    # Deterministic conversation context; every line is grounded in fields above.
    context: list[str] = [
        (
            f"Reporting period for billing insights: {_reporting_period_label(months)}; "
            f"demo business date: {business_day.isoformat()}. New visits and follow-up due dates "
            "use the demo business date, not the wall clock."
        )
    ]
    if outlet["status_normalization"] == "valid":
        context.append(
            f"Outlet master status: {outlet['status']} (master field, kept separate from billing activity)."
        )
    else:
        context.append(
            "Outlet master status is blank or unrecognised (master field, separate from billing activity)."
        )
    if summary.has_recorded_billing:
        extra_zero = (
            f" Includes {billing_series.explicit_zero_month_count} explicitly recorded zero month(s)."
            if billing_series.explicit_zero_month_count
            else ""
        )
        context.append(
            f"Recorded billing: {summary.total_units} units / {_inr(summary.total_value or 0)} "
            f"across {summary.recorded_month_count} of {len(months)} supplied months; "
            f"latest record {summary.latest_recorded_month}.{extra_zero}"
        )
    else:
        window = f"{months[0]} to {months[-1]}" if months else "the supplied window"
        context.append(
            f"No recorded billing in {window}. This may mean no sales or missing records; it is not treated as zero or as debt."
        )
    open_commitments = [item for item in commitments if item.status == "open"]
    overdue = [item for item in open_commitments if item.due_state == "overdue"]
    if open_commitments:
        context.append(
            f"{len(open_commitments)} open follow-up(s) for you here, {len(overdue)} overdue; earliest due {open_commitments[0].due_date}."
        )
    else:
        context.append("No open follow-ups for you at this outlet.")
    candidates = []
    if hist_rows:
        candidates.append((hist_rows[0]["visit_date"], "imported historical record, unverified"))
    if app_rows:
        candidates.append((app_rows[0]["visit_date"], "demo app entry"))
    if candidates:
        last_date, last_kind = max(candidates)
        context.append(f"Last recorded visit: {last_date} ({last_kind}).")
    else:
        context.append("No recorded visit for you at this outlet.")
    if outlet["credit_terms_normalized"]:
        context.append(
            f"Credit terms: {outlet['credit_terms_normalized']} (terms only; no receivables data supplied, so no outstanding amount is computed)."
        )
    else:
        context.append(
            "Credit terms not recorded (terms only; no receivables data supplied, so no outstanding amount is computed)."
        )
    if outlet["possible_duplicate_of"]:
        context.append(
            f"Possible duplicate of {outlet['possible_duplicate_of']} flagged from master data. "
            "Records are kept separate until the business confirms."
        )

    workflow = _build_workflow_context(
        outlet=outlet,
        summary=summary,
        billing_series=billing_series,
        unit_comparison=unit_comparison,
        months=months,
        business_day=business_day,
        open_follow_ups=len(open_commitments),
    )

    return c.OutletBriefResponse(
        outlet=_outlet_profile(outlet),
        bdm=bdm,
        access_basis=access_basis,
        business_date=business_day.isoformat(),
        latest_reporting_month=latest_month,
        billing=billing_series,
        commitments=commitments,
        historical_visits=historical_visits,
        app_visits=app_visits,
        possible_duplicates=possible_duplicates,
        quality_flags=quality_flags,
        conversation_context=context,
        reporting_months=months,
        reporting_period_label=_reporting_period_label(months),
        data_as_of=get_meta(conn, "data_as_of") or None,
        business_date_notice=_business_date_notice(conn, business_day, months),
        unit_comparison=unit_comparison,
        latest_recorded_visit=latest_recorded_visit,
        open_commitments_from_new_visits=open_commitments_from_new_visits,
        suggestion_context=suggestion_context,
        workflow=workflow,
    )


# ---------------------------------------------------------------------------
# Recording demo visits and commitments
# ---------------------------------------------------------------------------


def create_app_visit(
    conn: sqlite3.Connection, bdm_code: str, payload: c.VisitCreateRequest
) -> c.VisitCreateResponse:
    require_bdm(conn, bdm_code)
    business_day = business_date(conn)
    outlet_code = payload.outlet_code
    _require_outlet_access(conn, bdm_code, outlet_code)

    for commitment in payload.commitments:
        if commitment.due_date < business_day:
            raise DomainValidationError(
                f"Commitment due date {commitment.due_date.isoformat()} cannot be before "
                f"the demo business date ({business_day.isoformat()})."
            )

    completed_ids: list[int] = []
    seen_ids: set[int] = set()
    for cid in payload.completed_commitment_ids:
        if cid not in seen_ids:
            seen_ids.add(cid)
            completed_ids.append(cid)
    for cid in completed_ids:
        row = conn.execute(
            "SELECT id, status, bdm_code, outlet_code FROM commitments WHERE id = ?",
            (cid,),
        ).fetchone()
        if row is None:
            raise DomainValidationError(f"Follow-up {cid} does not exist.")
        if row["bdm_code"] != bdm_code:
            raise DomainValidationError(
                f"Follow-up {cid} belongs to a different demo BDM."
            )
        if row["outlet_code"] != outlet_code:
            raise DomainValidationError(
                f"Follow-up {cid} belongs to a different outlet."
            )
        if row["status"] != "open":
            raise DomainValidationError(f"Follow-up {cid} is already completed.")

    now = utc_now_iso()
    created_commitment_ids: list[int] = []
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "INSERT INTO app_visits(visit_ref, bdm_code, outlet_code, visit_date, "
            "outcome_tag, outcome_note, created_at) VALUES (NULL, ?, ?, ?, ?, ?, ?)",
            (
                bdm_code,
                outlet_code,
                business_day.isoformat(),
                payload.outcome_tag,
                payload.outcome_note,
                now,
            ),
        )
        visit_id = int(cursor.lastrowid)
        visit_ref = f"APP-{visit_id:05d}"
        conn.execute(
            "UPDATE app_visits SET visit_ref = ? WHERE id = ?", (visit_ref, visit_id)
        )
        for commitment in payload.commitments:
            ccur = conn.execute(
                "INSERT INTO commitments(commitment_ref, bdm_code, outlet_code, "
                "source_visit_id, description, due_date, status, created_at, updated_at) "
                "VALUES (NULL, ?, ?, ?, ?, ?, 'open', ?, ?)",
                (
                    bdm_code,
                    outlet_code,
                    visit_id,
                    commitment.description,
                    commitment.due_date.isoformat(),
                    now,
                    now,
                ),
            )
            cid = int(ccur.lastrowid)
            created_commitment_ids.append(cid)
            conn.execute(
                "UPDATE commitments SET commitment_ref = ? WHERE id = ?",
                (f"FU-{cid:05d}", cid),
            )
        for cid in completed_ids:
            conn.execute(
                "UPDATE commitments SET status = 'done', completed_at = ?, updated_at = ?, "
                "completed_visit_id = ?, completion_note = ? WHERE id = ? AND bdm_code = ?",
                (
                    now,
                    now,
                    visit_id,
                    f"Resolved during demo visit {visit_ref}",
                    cid,
                    bdm_code,
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    visit_row = conn.execute(
        "SELECT * FROM app_visits WHERE id = ?", (visit_id,)
    ).fetchone()
    assert visit_row is not None
    visit_item = c.AppVisitItem(
        id=visit_row["id"],
        visit_ref=visit_row["visit_ref"],
        visit_date=visit_row["visit_date"],
        outcome_tag=visit_row["outcome_tag"],
        outcome_note=visit_row["outcome_note"],
        created_at=visit_row["created_at"],
    )

    def fetch_items(ids: list[int]) -> list[c.CommitmentItem]:
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        rows = conn.execute(
            _COMMITMENT_SELECT + f"WHERE c.id IN ({placeholders}) ORDER BY c.id",
            tuple(ids),
        ).fetchall()
        return [_commitment_item(row, business_day) for row in rows]

    return c.VisitCreateResponse(
        visit=visit_item,
        created_follow_ups=fetch_items(created_commitment_ids),
        completed_follow_ups=fetch_items(completed_ids),
        message="Outcome recorded in the demo database.",
    )


# ---------------------------------------------------------------------------
# Central field visit workflow: confirmation, conversation, idempotent save
# ---------------------------------------------------------------------------


def _build_workflow_context(
    *,
    outlet: sqlite3.Row,
    summary: c.BillingSummary,
    billing_series: c.BillingSeries,
    unit_comparison: Optional[c.UnitComparison],
    months: list[str],
    business_day: date,
    open_follow_ups: int,
) -> c.WorkflowContext:
    prompts_raw = wc.build_conversation_prompts(
        outlet_type=outlet["outlet_type"],
        town=outlet["town"],
        has_recorded_billing=summary.has_recorded_billing,
        latest_month=summary.latest_recorded_month,
        latest_units=summary.latest_recorded_units,
        latest_value=summary.latest_recorded_value,
        recorded_month_count=summary.recorded_month_count,
        supplied_month_count=len(months),
        comparison_state=unit_comparison.state if unit_comparison else None,
        comparison_text=unit_comparison.headline if unit_comparison else None,
        open_follow_ups=open_follow_ups,
    )
    assert len(prompts_raw) <= 5
    display = _display_name(outlet["name"], outlet["outlet_code"])
    transcription_provider = config.get_transcription_provider_name()
    intelligence_provider = config.get_intelligence_provider_name()
    return c.WorkflowContext(
        qr_payload=wc.qr_payload_for(outlet["outlet_code"]),
        qr_payload_format=wc.QR_PREFIX + "<outlet_code>",
        qr_label_title=f"Visit Companion demo outlet label — {display} ({outlet['outlet_code']})",
        qr_label_note=wc.QR_LABEL_NOTE,
        manual_confirmation_note=wc.MANUAL_CONFIRMATION_NOTE,
        conversation_template_id=wc.CONVERSATION_TEMPLATE_ID,
        conversation_template_name=wc.CONVERSATION_TEMPLATE_NAME,
        conversation_template_notice=wc.CONVERSATION_TEMPLATE_NOTICE,
        prompts=[c.WorkflowPrompt(**prompt) for prompt in prompts_raw],
        outcomes=[c.WorkflowOutcomeOption(**item) for item in wc.WORKFLOW_OUTCOMES],
        order_interest_options=[
            c.WorkflowLabeledOption(**item) for item in wc.ORDER_INTEREST_OPTIONS
        ],
        collection_discussion_options=[
            c.WorkflowLabeledOption(**item) for item in wc.COLLECTION_DISCUSSION_OPTIONS
        ],
        evidence_limitations=wc.evidence_limitations(),
        suggested_follow_up_date=(business_day + timedelta(days=2)).isoformat(),
        recording_consent_text=wc.RECORDING_CONSENT_TEXT,
        recording_consent_version=wc.RECORDING_CONSENT_VERSION,
        recording_notice=wc.RECORDING_NOTICE,
        recording_retention_days=config.get_conversation_retention_days(),
        transcription_provider=transcription_provider,
        transcription_provider_label=(
            wc.TRANSCRIPTION_PROVIDER_LABEL
            if transcription_provider == "mock"
            else transcription_provider
        ),
        intelligence_provider_label=(
            wc.INTELLIGENCE_PROVIDER_LABEL
            if intelligence_provider == "mock"
            else intelligence_provider
        ),
        conversation_limitations=wc.AI_LIMITATIONS,
    )


def get_workflow_context(
    conn: sqlite3.Connection, bdm_code: str, outlet_code: str
) -> c.WorkflowContext:
    require_bdm(conn, bdm_code)
    _require_outlet_access(conn, bdm_code, outlet_code)
    brief = get_outlet_brief(conn, bdm_code, outlet_code)
    assert brief.workflow is not None
    return brief.workflow


def _validate_qr_payload_for_outlet(
    conn: sqlite3.Connection, selected_outlet_code: str, qr_payload: str
) -> str:
    code = wc.parse_qr_payload(qr_payload)
    if code is None:
        raise DomainValidationError(
            "Unrecognized QR payload. Expected a Visit Companion outlet label "
            f"in the form {wc.QR_PREFIX}<outlet_code>."
        )
    known = conn.execute(
        "SELECT outlet_code, name FROM outlets WHERE outlet_code = ?", (code,)
    ).fetchone()
    if known is None:
        raise DomainValidationError(
            f"Unknown outlet QR label: outlet {code} does not exist in the dataset."
        )
    if code != selected_outlet_code:
        raise DomainValidationError(
            f"QR mismatch: this label belongs to outlet {code} "
            f"({_display_name(known['name'], code)}), but the selected outlet is "
            f"{selected_outlet_code}. Open the matching outlet or use manual confirmation."
        )
    return code


def validate_qr_payload(
    conn: sqlite3.Connection, bdm_code: str, payload: c.QrValidateRequest
) -> c.QrValidateResponse:
    require_bdm(conn, bdm_code)
    _require_outlet_access(conn, bdm_code, payload.outlet_code)
    _validate_qr_payload_for_outlet(conn, payload.outlet_code, payload.qr_payload)
    return c.QrValidateResponse(
        valid=True,
        outlet_code=payload.outlet_code,
        qr_payload=payload.qr_payload,
        message=(
            f"Outlet label matched {payload.outlet_code}. Static QR/label matching only "
            "confirms the label used; it is not proof of a conversation or physical presence."
        ),
        limitation=(
            "Static outlet QR/label matching is a supporting signal only. It is not "
            "proof that a conversation occurred or that the BDM was physically present."
        ),
    )


def _visit_outcome_label(row: sqlite3.Row) -> tuple[Optional[str], str]:
    workflow_outcome = row["workflow_outcome"] if "workflow_outcome" in row.keys() else None
    if workflow_outcome:
        return workflow_outcome, wc.OUTCOME_LABELS.get(workflow_outcome, workflow_outcome)
    outcome_tag = row["outcome_tag"] if "outcome_tag" in row.keys() else None
    tag_labels = dict(OUTCOME_TAGS)
    return None, tag_labels.get(outcome_tag, "Visit outcome")


def _visit_evidence(conn: sqlite3.Connection, row: sqlite3.Row) -> list[c.EvidenceSignal]:
    _, outcome_label = _visit_outcome_label(row)
    qr_source = row["qr_source"] if "qr_source" in row.keys() else None

    evidence: list[c.EvidenceSignal] = []
    if row["confirmation_method"] == "qr":
        source_labels = {
            "camera_scan": "Camera QR scan matched outlet label",
            "demo_alternative": "Demo QR label payload matched outlet (not a camera scan)",
            "manual_entry": "Entered QR label payload matched outlet",
        }
        label = source_labels.get(qr_source, "Outlet QR label payload matched outlet")
        value = f"Matched label {row['confirmation_qr_payload']}"
        if qr_source == "demo_alternative":
            value += " (clearly labelled demo alternative; no camera image captured)"
        evidence.append(
            c.EvidenceSignal(
                signal="outlet_qr",
                label=label,
                value=value,
                status="matched",
                limitation=(
                    "Static outlet label only confirms which label was used; it is not proof "
                    "of a conversation or physical presence."
                ),
            )
        )
    elif row["confirmation_method"] == "manual":
        evidence.append(
            c.EvidenceSignal(
                signal="manual_confirmation",
                label="Outlet confirmed manually by BDM",
                value=row["manual_reason"] or "No reason recorded",
                status="self_reported",
                limitation=(
                    "Manually confirmed by the BDM with a recorded reason; not independent "
                    "verification."
                ),
            )
        )

    location_status = row["location_status"] or "not_requested"
    if location_status == "captured":
        lat = row["location_latitude"]
        lng = row["location_longitude"]
        acc = row["location_accuracy_m"]
        value = (
            f"{lat:.5f}, {lng:.5f} (±{acc:.0f} m) at {row['location_captured_at']}"
            if lat is not None and lng is not None and acc is not None
            else "Captured location details unavailable"
        )
        evidence.append(
            c.EvidenceSignal(
                signal="browser_location",
                label="Browser location captured (single reading)",
                value=value,
                status="captured",
                limitation=(
                    "Device-provided single reading, optional and not matched against outlet "
                    "coordinates; not proof of a visit or conversation. No continuous tracking."
                ),
            )
        )
    elif location_status == "denied":
        evidence.append(
            c.EvidenceSignal(
                signal="browser_location",
                label="Browser location not captured — permission denied",
                value="Location permission denied; visit continued without location",
                status="denied",
                limitation="No location evidence stored; location is not required to save a visit. No continuous tracking.",
            )
        )
    elif location_status == "unavailable":
        evidence.append(
            c.EvidenceSignal(
                signal="browser_location",
                label="Browser location not captured — unavailable or timed out",
                value="Location unavailable; visit continued without location",
                status="unavailable",
                limitation="No location evidence stored; location is not required to save a visit. No continuous tracking.",
            )
        )
    else:
        evidence.append(
            c.EvidenceSignal(
                signal="browser_location",
                label="Browser location not requested",
                value="No location captured",
                status="not_requested",
                limitation="No location evidence stored; location is optional. No continuous tracking.",
            )
        )
    visit_id = int(row["id"]) if "id" in row.keys() and row["id"] is not None else None
    photos = ev.list_evidence_for_visit(conn, visit_id) if visit_id is not None else []
    missing_photo_reason = (
        row["missing_photo_reason"] if "missing_photo_reason" in row.keys() else None
    )
    if photos:
        flagged = [p for p in photos if p.duplicate_status != "none"]
        label = "Photo evidence available" if not flagged else "Photo evidence available — duplicate flag for manager review"
        refs = ", ".join(p.evidence_ref for p in photos)
        evidence.append(
            c.EvidenceSignal(
                signal="photo_evidence",
                label=label,
                value=f"{len(photos)} camera photo(s) attached: {refs}. Duplicate status: "
                + (
                    "; ".join(
                        f"{p.evidence_ref} {p.duplicate_status.replace('_', ' ')}"
                        for p in flagged
                    )
                    if flagged
                    else "no duplicate match found among stored evidence"
                ),
                status="review_flag" if flagged else "available",
                limitation=(
                    "Live camera capture plus server hashing are supporting signals only. Browser cameras "
                    "cannot prevent every image injection or replay attack; duplicate flags are not proof of fraud."
                ),
            )
        )
    elif missing_photo_reason:
        evidence.append(
            c.EvidenceSignal(
                signal="photo_evidence",
                label="No photo evidence captured — reason recorded",
                value=missing_photo_reason,
                status="missing",
                limitation=(
                    "A visit can be recorded without photo evidence; the absence is recorded and is not "
                    "treated as proof that no visit happened."
                ),
            )
        )

    located_photos = [p for p in photos if p.location_status == "captured"]
    if located_photos:
        first = located_photos[0]
        distance_text = (
            f"approximate distance {first.distance_m:.1f} m to stored outlet coordinates"
            if first.distance_m is not None
            else "distance not calculable (stored outlet coordinates missing)"
        )
        evidence.append(
            c.EvidenceSignal(
                signal="browser_proximity",
                label="Photo location and approximate outlet proximity",
                value=(
                    f"{first.latitude:.5f}, {first.longitude:.5f} (±{first.accuracy_m:.0f} m) at "
                    f"{first.location_captured_at}; {distance_text}; threshold "
                    f"{first.proximity_threshold_m} m; status: {first.proximity_status}."
                ),
                status=first.proximity_status,
                limitation=(
                    "Device-reported single reading compared with stored outlet coordinates using Haversine. "
                    "Approximate only, affected by GPS accuracy, and cannot distinguish neighbouring outlets "
                    "sharing a wall; being outside the threshold is a review flag, not proof of fraud."
                ),
            )
        )

    ack_status = (
        row["acknowledgement_status"]
        if "acknowledgement_status" in row.keys() and row["acknowledgement_status"]
        else "not_requested"
    )
    if ack_status != "not_requested":
        ack_note = row["acknowledgement_note"] if "acknowledgement_note" in row.keys() else None
        if ack_status == "simulated_acknowledged":
            ack_value = (
                "OTP matched through the local simulated OTP provider. This is recorded separately "
                "from real independent owner acknowledgement."
            )
        elif ack_status == "owner_acknowledged":
            ack_value = "Owner acknowledged through a real OTP provider."
        elif ack_status == "pending":
            ack_value = ack_note or "OTP was requested but not verified."
        elif ack_status == "contact_unavailable":
            ack_value = ack_note or "Registered outlet contact is missing or unusable; OTP was not sent."
        else:
            ack_value = ack_note or ev.ack_label(ack_status)
        evidence.append(
            c.EvidenceSignal(
                signal="owner_acknowledgement",
                label=ev.ack_label(ack_status),
                value=ack_value,
                status=ack_status,
                limitation=(
                    "An OTP acknowledgement indicates the person holding the registered outlet contact "
                    "shared a code for the displayed visit summary. It does not prove physical attendance "
                    "or that a conversation occurred. The local demo provider is simulated, not a real "
                    "independent owner acknowledgement."
                ),
            )
        )

    note_text = row["outcome_note"] or "No conversation note recorded"
    evidence.append(
        c.EvidenceSignal(
            signal="self_reported_record",
            label="Self-reported visit outcome",
            value=f"{outcome_label}: {note_text}",
            status="self_reported",
            limitation=(
                "Recorded by the BDM in this demo app; self-reported and not independently "
                "verified as attendance, an order or a payment."
            ),
        )
    )

    return evidence


def _workflow_visit_response(
    conn: sqlite3.Connection,
    bdm_code: str,
    visit_id: int,
    business_day: date,
    *,
    idempotent_replay: bool,
    detail_view: bool = False,
) -> c.WorkflowVisitResponse:
    row = conn.execute(
        "SELECT av.*, o.name AS outlet_name, o.town AS outlet_town, "
        "o.owner_name AS outlet_owner, o.outlet_type AS outlet_type "
        "FROM app_visits av JOIN outlets o ON o.outlet_code = av.outlet_code "
        "WHERE av.id = ? AND av.bdm_code = ?",
        (visit_id, bdm_code),
    ).fetchone()
    if row is None:
        raise LookupError("Visit not found for this demo BDM.")

    created_rows = conn.execute(
        _COMMITMENT_SELECT
        + "WHERE c.source_visit_id = ? AND c.bdm_code = ? ORDER BY c.id ASC",
        (visit_id, bdm_code),
    ).fetchall()
    created = [_commitment_item(item, business_day) for item in created_rows]
    completed_rows = conn.execute(
        _COMMITMENT_SELECT
        + "WHERE c.completed_visit_id = ? AND c.bdm_code = ? ORDER BY c.id ASC",
        (visit_id, bdm_code),
    ).fetchall()
    completed = [_commitment_item(item, business_day) for item in completed_rows]

    outcome, outcome_label = _visit_outcome_label(row)
    order_interest = row["order_interest"]
    collection_discussion = row["collection_discussion"]
    evidence = _visit_evidence(conn, row)
    photos = ev.list_evidence_for_visit(conn, int(row["id"]))
    ack_status = row["acknowledgement_status"] if "acknowledgement_status" in row.keys() and row["acknowledgement_status"] else "not_requested"
    review_status = row["review_status"] if "review_status" in row.keys() and row["review_status"] else "unreviewed"

    if detail_view:
        saved_message = f"Visit {row['visit_ref']} recorded in the persistent demo database (structured demo visit)."
    elif idempotent_replay:
        saved_message = (
            f"Already saved as {row['visit_ref']}; returned the existing visit without creating a duplicate."
        )
    else:
        saved_message = f"Visit {row['visit_ref']} saved in the persistent demo database."
    conversation = cv.get_conversation_detail_for_visit(conn, int(row["id"]))
    summary = c.WorkflowVisitSummary(
        visit_id=row["id"],
        visit_ref=row["visit_ref"] or f"APP-{row['id']:05d}",
        visit_date=row["visit_date"],
        outlet_code=row["outlet_code"],
        outlet_name=row["outlet_name"],
        outlet_display_name=_display_name(row["outlet_name"], row["outlet_code"]),
        outlet_type=row["outlet_type"],
        town=row["outlet_town"],
        owner_name=row["outlet_owner"],
        outcome=outcome,
        outcome_label=outcome_label,
        outcome_note=row["outcome_note"] or "",
        blocker=row["blocker"],
        order_interest=order_interest,
        order_interest_label=(
            wc.ORDER_INTEREST_LABELS.get(order_interest) if order_interest else None
        ),
        collection_discussion=collection_discussion,
        collection_discussion_label=(
            wc.COLLECTION_DISCUSSION_LABELS.get(collection_discussion)
            if collection_discussion
            else None
        ),
        collection_note=row["collection_note"],
        agreed_action=row["agreed_action"],
        responsible_person=row["responsible_person"],
        follow_up_date=row["follow_up_date"],
        follow_up=created[0] if created else None,
        created_follow_ups=created,
        completed_follow_ups=completed,
        evidence=evidence,
        limitations=wc.evidence_limitations(),
        saved_message=saved_message,
        acknowledgement_status=ack_status,
        acknowledgement_label=ev.ack_label(ack_status),
        acknowledgement_note=(
            row["acknowledgement_note"] if "acknowledgement_note" in row.keys() else None
        ),
        acknowledgement_ref=(
            row["acknowledgement_ref"] if "acknowledgement_ref" in row.keys() else None
        ),
        photos=photos,
        review_status=review_status,
        review_status_label=ev.review_label(review_status),
        review_note=row["review_note"] if "review_note" in row.keys() else None,
        missing_photo_reason=(
            row["missing_photo_reason"] if "missing_photo_reason" in row.keys() else None
        ),
        missing_location_reason=(
            row["missing_location_reason"] if "missing_location_reason" in row.keys() else None
        ),
        conversation=conversation,
    )
    return c.WorkflowVisitResponse(
        visit=_app_visit_item(row),
        summary=summary,
        created_follow_ups=created,
        completed_follow_ups=completed,
        idempotent_replay=idempotent_replay,
        message=saved_message,
    )


def get_visit_detail(
    conn: sqlite3.Connection, bdm_code: str, visit_id: int
) -> c.WorkflowVisitResponse:
    require_bdm(conn, bdm_code)
    row = conn.execute(
        "SELECT id FROM app_visits WHERE id = ? AND bdm_code = ?",
        (visit_id, bdm_code),
    ).fetchone()
    if row is None:
        raise LookupError("Visit not found for this demo BDM.")
    return _workflow_visit_response(
        conn,
        bdm_code,
        visit_id,
        business_date(conn),
        idempotent_replay=False,
        detail_view=True,
    )


def create_workflow_visit(
    conn: sqlite3.Connection, bdm_code: str, payload: c.WorkflowVisitCreateRequest
) -> c.WorkflowVisitResponse:
    require_bdm(conn, bdm_code)
    business_day = business_date(conn)
    outlet_code = payload.outlet_code
    outlet, _ = _require_outlet_access(conn, bdm_code, outlet_code)

    # Idempotent replay: same BDM + client_request_id returns the original visit.
    existing = conn.execute(
        "SELECT id, outlet_code FROM app_visits WHERE bdm_code = ? AND client_request_id = ?",
        (bdm_code, payload.client_request_id),
    ).fetchone()
    if existing is not None:
        if existing["outlet_code"] != outlet_code:
            raise DomainValidationError(
                "client_request_id was already used for a different outlet."
            )
        return _workflow_visit_response(
            conn, bdm_code, int(existing["id"]), business_day, idempotent_replay=True
        )

    if payload.confirmation.method == "qr":
        assert payload.confirmation.qr_payload is not None
        _validate_qr_payload_for_outlet(
            conn, outlet_code, payload.confirmation.qr_payload
        )

    if payload.follow_up_date is not None and payload.follow_up_date < business_day:
        raise DomainValidationError(
            f"Follow-up date {payload.follow_up_date.isoformat()} cannot be before "
            f"the demo business date ({business_day.isoformat()})."
        )

    if payload.conversation_recording_id is not None:
        cv.validate_recording_for_visit(
            conn,
            bdm_code=bdm_code,
            outlet_code=outlet_code,
            client_request_id=payload.client_request_id,
            recording_id=payload.conversation_recording_id,
        )

    completed_ids: list[int] = []
    seen_ids: set[int] = set()
    for cid in payload.completed_commitment_ids:
        if cid not in seen_ids:
            seen_ids.add(cid)
            completed_ids.append(cid)
    for cid in completed_ids:
        crow = conn.execute(
            "SELECT id, status, bdm_code, outlet_code FROM commitments WHERE id = ?",
            (cid,),
        ).fetchone()
        if crow is None:
            raise DomainValidationError(f"Follow-up {cid} does not exist.")
        if crow["bdm_code"] != bdm_code:
            raise DomainValidationError(
                f"Follow-up {cid} belongs to a different demo BDM."
            )
        if crow["outlet_code"] != outlet_code:
            raise DomainValidationError(
                f"Follow-up {cid} belongs to a different outlet."
            )
        if crow["status"] != "open":
            raise DomainValidationError(f"Follow-up {cid} is already completed.")

    evidence_ids: list[int] = []
    seen_evidence: set[int] = set()
    for eid in payload.evidence_ids:
        if eid not in seen_evidence:
            seen_evidence.add(eid)
            evidence_ids.append(eid)

    now = utc_now_iso()
    confirmation = payload.confirmation
    try:
        conn.execute("BEGIN IMMEDIATE")
        # Re-check inside the write transaction to close concurrent retries.
        race = conn.execute(
            "SELECT id, outlet_code FROM app_visits WHERE bdm_code = ? AND client_request_id = ?",
            (bdm_code, payload.client_request_id),
        ).fetchone()
        if race is not None:
            conn.rollback()
            if race["outlet_code"] != outlet_code:
                raise DomainValidationError(
                    "client_request_id was already used for a different outlet."
                )
            return _workflow_visit_response(
                conn, bdm_code, int(race["id"]), business_day, idempotent_replay=True
            )

        evidence_rows: list[sqlite3.Row] = []
        for eid in evidence_ids:
            erow = conn.execute(
                "SELECT * FROM visit_evidence WHERE id = ?", (eid,)
            ).fetchone()
            if erow is None:
                raise DomainValidationError(f"Evidence {eid} does not exist.")
            if (
                erow["bdm_code"] != bdm_code
                or erow["outlet_code"] != outlet_code
                or erow["client_request_id"] != payload.client_request_id
            ):
                raise DomainValidationError(
                    f"Evidence {eid} is not bound to this demo BDM, outlet and visit draft."
                )
            if erow["visit_id"] is not None:
                raise DomainValidationError(f"Evidence {eid} is already attached to another visit.")
            evidence_rows.append(erow)

        loc = payload.location
        visit_location_status = payload.location_status
        if visit_location_status != "captured":
            photo_loc = next(
                (e for e in evidence_rows if e["location_status"] == "captured" and e["latitude"] is not None),
                None,
            )
            if photo_loc is not None:
                # One reading only: copy the photo-capture location into the visit evidence fields.
                visit_location_status = "captured"
                loc = c.LocationEvidence(
                    latitude=float(photo_loc["latitude"]),
                    longitude=float(photo_loc["longitude"]),
                    accuracy_m=float(photo_loc["accuracy_m"]),
                    captured_at=photo_loc["location_captured_at"],
                )

        if payload.conversation_recording_id is not None:
            cv.validate_recording_for_visit(
                conn,
                bdm_code=bdm_code,
                outlet_code=outlet_code,
                client_request_id=payload.client_request_id,
                recording_id=payload.conversation_recording_id,
            )

        flagged = any(
            erow["duplicate_status"] != "none" or erow["proximity_status"] == "outside_threshold"
            for erow in evidence_rows
        )
        review_status = "needs_review" if flagged else "unreviewed"

        ack_status, ack_ref, ack_note = ev.resolve_acknowledgement_for_save(
            conn, bdm_code, outlet, payload, now
        )

        cursor = conn.execute(
            "INSERT INTO app_visits("
            "visit_ref, bdm_code, outlet_code, visit_date, outcome_tag, outcome_note, created_at, "
            "client_request_id, workflow_outcome, blocker, order_interest, collection_discussion, "
            "collection_note, agreed_action, responsible_person, follow_up_date, "
            "confirmation_method, qr_source, confirmation_qr_payload, manual_reason, "
            "location_status, location_latitude, location_longitude, location_accuracy_m, "
            "location_captured_at, missing_photo_reason, missing_location_reason, "
            "acknowledgement_status, acknowledgement_ref, acknowledgement_note, review_status, "
            "conversation_recording_id"
            ") VALUES (NULL, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                bdm_code,
                outlet_code,
                business_day.isoformat(),
                payload.outcome_note or "",
                now,
                payload.client_request_id,
                payload.outcome,
                payload.blocker,
                payload.order_interest,
                payload.collection_discussion,
                payload.collection_note,
                payload.agreed_action,
                payload.responsible_person,
                payload.follow_up_date.isoformat() if payload.follow_up_date else None,
                confirmation.method,
                confirmation.qr_source,
                confirmation.qr_payload,
                confirmation.manual_reason,
                visit_location_status,
                loc.latitude if loc else None,
                loc.longitude if loc else None,
                loc.accuracy_m if loc else None,
                loc.captured_at if loc else None,
                payload.missing_photo_reason,
                payload.missing_location_reason,
                ack_status,
                ack_ref,
                ack_note,
                review_status,
                payload.conversation_recording_id,
            ),
        )
        visit_id = int(cursor.lastrowid)
        visit_ref = f"APP-{visit_id:05d}"
        conn.execute(
            "UPDATE app_visits SET visit_ref = ? WHERE id = ?", (visit_ref, visit_id)
        )
        for eid in evidence_ids:
            updated = conn.execute(
                "UPDATE visit_evidence SET visit_id = ? WHERE id = ? AND visit_id IS NULL",
                (visit_id, eid),
            )
            if updated.rowcount != 1:
                raise DomainValidationError(f"Evidence {eid} could not be attached transactionally.")
        attached_recommendations: list[sqlite3.Row] = []
        if payload.conversation_recording_id is not None:
            attached_recommendations = cv.link_recording_to_visit_in_tx(
                conn,
                recording_id=payload.conversation_recording_id,
                visit_id=visit_id,
                bdm_code=bdm_code,
                now_iso=now,
            )
        create_action_follow_up = bool(payload.agreed_action and payload.follow_up_date)
        if create_action_follow_up and attached_recommendations:
            target_due = payload.follow_up_date.isoformat()
            if any(
                item["description"] == payload.agreed_action and item["due_date"] == target_due
                for item in attached_recommendations
            ):
                create_action_follow_up = False
        if create_action_follow_up:
            ccur = conn.execute(
                "INSERT INTO commitments(commitment_ref, bdm_code, outlet_code, "
                "source_visit_id, description, due_date, status, created_at, updated_at, "
                "responsible_person) VALUES (NULL, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
                (
                    bdm_code,
                    outlet_code,
                    visit_id,
                    payload.agreed_action,
                    payload.follow_up_date.isoformat(),
                    now,
                    now,
                    payload.responsible_person,
                ),
            )
            cid = int(ccur.lastrowid)
            conn.execute(
                "UPDATE commitments SET commitment_ref = ? WHERE id = ?",
                (f"FU-{cid:05d}", cid),
            )
        for cid in completed_ids:
            conn.execute(
                "UPDATE commitments SET status = 'done', completed_at = ?, updated_at = ?, "
                "completed_visit_id = ?, completion_note = ? WHERE id = ? AND bdm_code = ?",
                (
                    now,
                    now,
                    visit_id,
                    f"Resolved during demo visit {visit_ref}",
                    cid,
                    bdm_code,
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return _workflow_visit_response(
        conn, bdm_code, visit_id, business_day, idempotent_replay=False
    )


# ---------------------------------------------------------------------------
# Data quality, bootstrap and manager summary
# ---------------------------------------------------------------------------


def get_data_quality(conn: sqlite3.Connection) -> c.DataQualitySummary:
    business_day = business_date(conn)
    _, latest_reporting_month = reporting_months(conn)
    latest_visit_date = get_meta(conn, "latest_visit_date") or None
    data_as_of = get_meta(conn, "data_as_of") or None

    def scalar(sql: str, params: tuple[Any, ...] = ()) -> int:
        row = conn.execute(sql, params).fetchone()
        return int(row[0]) if row and row[0] is not None else 0

    total_outlets = scalar("SELECT COUNT(*) FROM outlets")
    assigned_outlets = scalar(
        "SELECT COUNT(*) FROM outlets WHERE territory_status = 'assigned'"
    )
    unassigned_outlets_count = scalar(
        "SELECT COUNT(*) FROM outlets WHERE territory_status <> 'assigned'"
    )
    billed_outlets = scalar("SELECT COUNT(DISTINCT outlet_code) FROM billing_monthly")
    counts = c.DataQualityCounts(
        total_outlets=total_outlets,
        assigned_outlets=assigned_outlets,
        unassigned_outlets=unassigned_outlets_count,
        outlets_with_recorded_billing=billed_outlets,
        outlets_without_recorded_billing=total_outlets - billed_outlets,
        suspected_duplicate_outlets=scalar(
            "SELECT COUNT(*) FROM outlets WHERE possible_duplicate_of IS NOT NULL"
        ),
        historical_visits=scalar("SELECT COUNT(*) FROM historical_visits"),
        app_visits=scalar("SELECT COUNT(*) FROM app_visits"),
        billing_rows=scalar("SELECT COUNT(*) FROM billing_monthly"),
    )
    missing = c.DataQualityMissing(
        missing_outlet_names=scalar(
            "SELECT COUNT(*) FROM outlets WHERE name_missing = 1"
        ),
        outlets_without_usable_phone=scalar(
            "SELECT COUNT(*) FROM outlets WHERE phone_status <> 'valid'"
        ),
        outlets_missing_coordinates=scalar(
            "SELECT COUNT(*) FROM outlets WHERE location_status <> 'present'"
        ),
        outlets_status_unknown=scalar(
            "SELECT COUNT(*) FROM outlets WHERE status_normalization <> 'valid'"
        ),
        outlets_credit_terms_unknown=scalar(
            "SELECT COUNT(*) FROM outlets WHERE credit_status <> 'valid'"
        ),
        bdms_without_usable_phone=scalar(
            "SELECT COUNT(*) FROM bdms WHERE phone_status <> 'valid'"
        ),
        visits_without_check_in=scalar(
            "SELECT COUNT(*) FROM historical_visits WHERE check_in_minutes IS NULL"
        ),
        visits_without_duration=scalar(
            "SELECT COUNT(*) FROM historical_visits WHERE duration_minutes IS NULL"
        ),
        visits_without_purpose=scalar(
            "SELECT COUNT(*) FROM historical_visits WHERE purpose_normalized IS NULL"
        ),
        visits_without_remarks=scalar(
            "SELECT COUNT(*) FROM historical_visits WHERE TRIM(remarks) = ''"
        ),
    )

    latest_run = conn.execute(
        "SELECT id FROM import_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    issue_rows: list[sqlite3.Row] = []
    issue_counts_by_category: dict[str, int] = {}
    issue_counts_by_severity: dict[str, int] = {}
    import_issue_count = 0
    if latest_run:
        run_id = latest_run["id"]
        issue_counts_by_category = {
            row["category"]: int(row["n"])
            for row in conn.execute(
                "SELECT category, COUNT(*) AS n FROM import_issues WHERE run_id = ? "
                "GROUP BY category ORDER BY category",
                (run_id,),
            )
        }
        issue_counts_by_severity = {
            row["severity"]: int(row["n"])
            for row in conn.execute(
                "SELECT severity, COUNT(*) AS n FROM import_issues WHERE run_id = ? "
                "GROUP BY severity ORDER BY severity",
                (run_id,),
            )
        }
        import_issue_count = sum(issue_counts_by_category.values())
        issue_rows = conn.execute(
            "SELECT severity, category, entity, entity_id, detail FROM import_issues "
            "WHERE run_id = ? ORDER BY id LIMIT 200",
            (run_id,),
        ).fetchall()

    dup_rows = conn.execute(
        "SELECT outlet_code, name, town, possible_duplicate_of, duplicate_evidence, "
        "assigned_bdm_code FROM outlets WHERE possible_duplicate_of IS NOT NULL "
        "ORDER BY outlet_code"
    ).fetchall()
    unassigned_rows = conn.execute(
        "SELECT outlet_code, name, town_raw, town, territory_status FROM outlets "
        "WHERE territory_status <> 'assigned' ORDER BY outlet_code"
    ).fetchall()
    if unassigned_rows:
        note = (
            f"{len(unassigned_rows)} outlet(s) are in the visible unassigned group because "
            "their town is unmatched or has no single BDM territory owner. They are excluded "
            "from BDM territory views."
        )
    else:
        note = (
            "No unassigned outlets in the current dataset. Any future unmatched town or town "
            "without one BDM territory owner will appear here and be excluded from BDM territory views."
        )

    return c.DataQualitySummary(
        business_date=business_day.isoformat(),
        latest_reporting_month=latest_reporting_month,
        latest_visit_date=latest_visit_date,
        data_as_of=data_as_of,
        counts=counts,
        missing=missing,
        import_issue_count=import_issue_count,
        issue_counts_by_category=issue_counts_by_category,
        issue_counts_by_severity=issue_counts_by_severity,
        issues=[
            c.ImportIssueItem(
                severity=row["severity"],
                category=row["category"],
                entity=row["entity"],
                entity_id=row["entity_id"],
                detail=row["detail"],
            )
            for row in issue_rows
        ],
        suspected_duplicates=[
            c.SuspectedDuplicateItem(
                outlet_code=row["outlet_code"],
                display_name=_display_name(row["name"], row["outlet_code"]),
                town=row["town"],
                possible_duplicate_of=row["possible_duplicate_of"],
                evidence=_parse_evidence(row["duplicate_evidence"]),
                assigned_bdm_code=row["assigned_bdm_code"],
            )
            for row in dup_rows
        ],
        unassigned_outlets=[
            c.UnassignedOutletItem(
                outlet_code=row["outlet_code"],
                display_name=_display_name(row["name"], row["outlet_code"]),
                town_raw=row["town_raw"],
                town=row["town"],
                territory_status=row["territory_status"],
            )
            for row in unassigned_rows
        ],
        unassigned_town_note=note,
    )


def get_bootstrap(conn: sqlite3.Connection) -> c.BootstrapResponse:
    business_day = business_date(conn)
    months, latest_month = reporting_months(conn)
    total_outlets = int(conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0])
    billed_outlets = int(
        conn.execute("SELECT COUNT(DISTINCT outlet_code) FROM billing_monthly").fetchone()[0]
    )
    counts = c.BootstrapCounts(
        bdms=int(conn.execute("SELECT COUNT(*) FROM bdms").fetchone()[0]),
        outlets=total_outlets,
        assigned_outlets=int(
            conn.execute(
                "SELECT COUNT(*) FROM outlets WHERE territory_status = 'assigned'"
            ).fetchone()[0]
        ),
        unassigned_outlets=int(
            conn.execute(
                "SELECT COUNT(*) FROM outlets WHERE territory_status <> 'assigned'"
            ).fetchone()[0]
        ),
        outlets_with_recorded_billing=billed_outlets,
        outlets_without_recorded_billing=total_outlets - billed_outlets,
        billing_rows=int(
            conn.execute("SELECT COUNT(*) FROM billing_monthly").fetchone()[0]
        ),
        historical_visits=int(
            conn.execute("SELECT COUNT(*) FROM historical_visits").fetchone()[0]
        ),
        app_visits=int(conn.execute("SELECT COUNT(*) FROM app_visits").fetchone()[0]),
        suspected_duplicate_outlets=int(
            conn.execute(
                "SELECT COUNT(*) FROM outlets WHERE possible_duplicate_of IS NOT NULL"
            ).fetchone()[0]
        ),
    )
    return c.BootstrapResponse(
        demo_auth_notice=DEMO_AUTH_NOTICE,
        data_notice=DATA_NOTICE,
        latest_reporting_month=latest_month,
        latest_visit_date=get_meta(conn, "latest_visit_date") or None,
        data_as_of=get_meta(conn, "data_as_of") or None,
        business_date=business_day.isoformat(),
        bdms=[_bm_summary(row) for row in list_bdms(conn)],
        outcome_tags=[c.OutcomeTagOption(value=value, label=label) for value, label in OUTCOME_TAGS],
        counts=counts,
    )


def get_manager_summary(
    conn: sqlite3.Connection,
    bdm_code: Optional[str] = None,
    territory: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    outlet_code: Optional[str] = None,
    outcome: Optional[str] = None,
    acknowledgement_status: Optional[str] = None,
    review_status: Optional[str] = None,
) -> c.ManagerSummaryResponse:
    business_day = business_date(conn)
    _, latest_month = reporting_months(conn)
    data_quality = get_data_quality(conn)
    bdm_rows = list_bdms(conn)

    bdm_filter = bdm_code.strip() if bdm_code and bdm_code.strip() else None
    if bdm_filter is not None:
        matched_code = next(
            (row["bdm_code"] for row in bdm_rows if row["bdm_code"] == bdm_filter),
            None,
        )
        if matched_code is None:
            raise DomainValidationError(f"Unknown BDM code filter: {bdm_filter}")
        bdm_filter = matched_code

    available_territories = sorted(
        {row["territory"] for row in bdm_rows if row["territory"]},
        key=str.casefold,
    )
    territory_filter = territory.strip() if territory and territory.strip() else None
    if territory_filter is not None:
        matched_territory = next(
            (
                value
                for value in available_territories
                if value.casefold() == territory_filter.casefold()
            ),
            None,
        )
        if matched_territory is None:
            raise DomainValidationError(
                "Unknown territory filter: "
                f"{territory_filter}. Available territories: "
                + (", ".join(available_territories) or "none")
            )
        territory_filter = matched_territory

    if date_from is not None and date_to is not None and date_from > date_to:
        raise DomainValidationError("date_from must be on or before date_to.")

    outlet_filter = outlet_code.strip() if outlet_code and outlet_code.strip() else None
    outlet_rows = conn.execute(
        "SELECT outlet_code, name, town FROM outlets ORDER BY outlet_code"
    ).fetchall()
    if outlet_filter is not None:
        matched_outlet = next(
            (row for row in outlet_rows if row["outlet_code"].casefold() == outlet_filter.casefold()),
            None,
        )
        if matched_outlet is None:
            raise DomainValidationError(f"Unknown outlet code filter: {outlet_filter}")
        outlet_filter = matched_outlet["outlet_code"]
    outlet_options = [
        c.ManagerOutletOption(
            outlet_code=row["outlet_code"],
            display_name=_display_name(row["name"], row["outlet_code"]),
            town=row["town"],
        )
        for row in outlet_rows
    ]

    territories: list[c.TerritoryManagerRow] = []
    for bdm in bdm_rows:
        code = bdm["bdm_code"]
        territories.append(
            c.TerritoryManagerRow(
                bdm_code=code,
                name=bdm["name"],
                territory=bdm["territory"],
                territory_raw=bdm["territory_raw"],
                territory_outlets=int(
                    conn.execute(
                        "SELECT COUNT(*) FROM outlets WHERE assigned_bdm_code = ?", (code,)
                    ).fetchone()[0]
                ),
                historical_visits_imported=int(
                    conn.execute(
                        "SELECT COUNT(*) FROM historical_visits WHERE bdm_code = ?", (code,)
                    ).fetchone()[0]
                ),
                app_visits_recorded=int(
                    conn.execute(
                        "SELECT COUNT(*) FROM app_visits WHERE bdm_code = ?", (code,)
                    ).fetchone()[0]
                ),
                open_follow_ups=int(
                    conn.execute(
                        "SELECT COUNT(*) FROM commitments WHERE bdm_code = ? AND status = 'open'",
                        (code,),
                    ).fetchone()[0]
                ),
                overdue_follow_ups=int(
                    conn.execute(
                        "SELECT COUNT(*) FROM commitments WHERE bdm_code = ? AND status = 'open' "
                        "AND due_date < ?",
                        (code, business_day.isoformat()),
                    ).fetchone()[0]
                ),
            )
        )

    # ---- Filtered structured visits (new demo app records only) ----
    visit_where = ["1 = 1"]
    visit_params: list[Any] = []
    if bdm_filter is not None:
        visit_where.append("av.bdm_code = ?")
        visit_params.append(bdm_filter)
    if territory_filter is not None:
        visit_where.append("b.territory = ?")
        visit_params.append(territory_filter)
    if outlet_filter is not None:
        visit_where.append("av.outlet_code = ?")
        visit_params.append(outlet_filter)
    if date_from is not None:
        visit_where.append("av.visit_date >= ?")
        visit_params.append(date_from.isoformat())
    if date_to is not None:
        visit_where.append("av.visit_date <= ?")
        visit_params.append(date_to.isoformat())
    if outcome is not None:
        visit_where.append("av.workflow_outcome = ?")
        visit_params.append(outcome)
    if acknowledgement_status is not None:
        visit_where.append("COALESCE(av.acknowledgement_status, 'not_requested') = ?")
        visit_params.append(acknowledgement_status)
    if review_status is not None:
        visit_where.append("COALESCE(av.review_status, 'unreviewed') = ?")
        visit_params.append(review_status)
    visit_where_sql = " AND ".join(visit_where)

    structured_total = int(
        conn.execute(
            "SELECT COUNT(*) FROM app_visits av "
            "JOIN bdms b ON b.bdm_code = av.bdm_code WHERE " + visit_where_sql,
            visit_params,
        ).fetchone()[0]
    )

    count_rows = conn.execute(
        "SELECT COALESCE(NULLIF(av.workflow_outcome, ''), 'legacy_no_workflow_outcome') AS outcome, "
        "COUNT(*) AS count FROM app_visits av "
        "JOIN bdms b ON b.bdm_code = av.bdm_code WHERE "
        + visit_where_sql
        + " GROUP BY COALESCE(NULLIF(av.workflow_outcome, ''), 'legacy_no_workflow_outcome')",
        visit_params,
    ).fetchall()
    outcome_counts = {row["outcome"]: int(row["count"]) for row in count_rows}

    def _share(count: int) -> Optional[float]:
        if structured_total == 0:
            return None
        return round((count / structured_total) * 100.0, 1)

    outcome_summary: list[c.ManagerOutcomeCount] = []
    for outcome_config in wc.WORKFLOW_OUTCOMES:
        value = outcome_config["value"]
        count = outcome_counts.pop(value, 0)
        outcome_summary.append(
            c.ManagerOutcomeCount(
                outcome=value,
                label=outcome_config["label"],
                count=count,
                share_pct=_share(count),
            )
        )
    legacy_count = outcome_counts.pop("legacy_no_workflow_outcome", 0)
    if legacy_count:
        outcome_summary.append(
            c.ManagerOutcomeCount(
                outcome="legacy_no_workflow_outcome",
                label="Earlier demo visit form (no workflow outcome recorded)",
                count=legacy_count,
                share_pct=_share(legacy_count),
            )
        )
    for unknown_outcome, count in outcome_counts.items():
        outcome_summary.append(
            c.ManagerOutcomeCount(
                outcome=unknown_outcome,
                label=unknown_outcome,
                count=count,
                share_pct=_share(count),
            )
        )

    visit_limit = 200
    visit_rows = conn.execute(
        "SELECT av.*, o.name AS outlet_name, o.town AS outlet_town, "
        "o.owner_name AS outlet_owner, o.outlet_type AS outlet_type, "
        "b.name AS bdm_name, b.territory AS bdm_territory "
        "FROM app_visits av "
        "JOIN outlets o ON o.outlet_code = av.outlet_code "
        "JOIN bdms b ON b.bdm_code = av.bdm_code "
        "WHERE "
        + visit_where_sql
        + " ORDER BY av.visit_date DESC, av.id DESC LIMIT ?",
        visit_params + [visit_limit],
    ).fetchall()

    visit_ids = [int(row["id"]) for row in visit_rows]
    followups_by_visit: dict[int, list[c.CommitmentItem]] = defaultdict(list)
    if visit_ids:
        placeholders = ",".join("?" for _ in visit_ids)
        followup_rows = conn.execute(
            _COMMITMENT_SELECT
            + f"WHERE c.source_visit_id IN ({placeholders}) ORDER BY c.id ASC",
            visit_ids,
        ).fetchall()
        for followup_row in followup_rows:
            source_id = followup_row["source_visit_id"]
            if source_id is not None:
                followups_by_visit[int(source_id)].append(
                    _commitment_item(followup_row, business_day)
                )

    structured_visits: list[c.ManagerVisitItem] = []
    for row in visit_rows:
        visit_outcome, outcome_label = _visit_outcome_label(row)
        order_interest = row["order_interest"]
        collection_discussion = row["collection_discussion"]
        photos = ev.list_evidence_for_visit(conn, int(row["id"]))
        ack_status = row["acknowledgement_status"] if "acknowledgement_status" in row.keys() and row["acknowledgement_status"] else "not_requested"
        review_state = row["review_status"] if "review_status" in row.keys() and row["review_status"] else "unreviewed"
        duplicate_warning = any(p.duplicate_status != "none" for p in photos)
        location_discrepancy = any(p.proximity_status == "outside_threshold" for p in photos)
        has_location = (row["location_status"] == "captured") or any(
            p.location_status == "captured" for p in photos
        )
        structured_visits.append(
            c.ManagerVisitItem(
                visit_id=int(row["id"]),
                visit_ref=row["visit_ref"] or f"APP-{row['id']:05d}",
                visit_date=row["visit_date"],
                created_at=row["created_at"],
                bdm_code=row["bdm_code"],
                bdm_name=row["bdm_name"],
                territory=row["bdm_territory"],
                outlet_code=row["outlet_code"],
                outlet_name=row["outlet_name"] or "",
                outlet_display_name=_display_name(row["outlet_name"] or "", row["outlet_code"]),
                town=row["outlet_town"],
                outcome=visit_outcome,
                outcome_label=outcome_label,
                outcome_note=row["outcome_note"] or "",
                blocker=row["blocker"],
                order_interest_label=(
                    wc.ORDER_INTEREST_LABELS.get(order_interest) if order_interest else None
                ),
                collection_discussion_label=(
                    wc.COLLECTION_DISCUSSION_LABELS.get(collection_discussion)
                    if collection_discussion
                    else None
                ),
                collection_note=row["collection_note"],
                agreed_action=row["agreed_action"],
                responsible_person=row["responsible_person"],
                follow_up_date=row["follow_up_date"],
                evidence=_visit_evidence(conn, row),
                follow_ups=followups_by_visit.get(int(row["id"]), []),
                photo_count=len(photos),
                has_photo_evidence=bool(photos),
                has_location_evidence=has_location,
                acknowledgement_status=ack_status,
                acknowledgement_label=ev.ack_label(ack_status),
                acknowledgement_note=row["acknowledgement_note"] if "acknowledgement_note" in row.keys() else None,
                duplicate_photo_warning=duplicate_warning,
                location_discrepancy=location_discrepancy,
                requires_review=review_state == "needs_review",
                review_status=review_state,
                review_status_label=ev.review_label(review_state),
                review_note=row["review_note"] if "review_note" in row.keys() else None,
                reviewed_at=row["reviewed_at"] if "reviewed_at" in row.keys() else None,
                photos=photos,
                missing_photo_reason=row["missing_photo_reason"] if "missing_photo_reason" in row.keys() else None,
                missing_location_reason=row["missing_location_reason"] if "missing_location_reason" in row.keys() else None,
            )
        )

    structured_visits_with_photo = sum(1 for v in structured_visits if v.has_photo_evidence)
    structured_visits_with_location = sum(1 for v in structured_visits if v.has_location_evidence)
    simulated_ack_count = sum(
        1 for v in structured_visits if v.acknowledgement_status == "simulated_acknowledged"
    )
    owner_ack_count = sum(
        1 for v in structured_visits if v.acknowledgement_status == "owner_acknowledged"
    )
    pending_ack_count = sum(
        1 for v in structured_visits if v.acknowledgement_status == "pending"
    )
    duplicate_warning_count = sum(
        1 for v in structured_visits if v.duplicate_photo_warning
    )
    location_discrepancy_count = sum(
        1 for v in structured_visits if v.location_discrepancy
    )
    requiring_review_count = sum(1 for v in structured_visits if v.requires_review)

    # ---- Imported historical visits in the same scope (kept separate) ----
    hist_where = ["1 = 1"]
    hist_params: list[Any] = []
    if bdm_filter is not None:
        hist_where.append("hv.bdm_code = ?")
        hist_params.append(bdm_filter)
    if territory_filter is not None:
        hist_where.append("b.territory = ?")
        hist_params.append(territory_filter)
    if outlet_filter is not None:
        hist_where.append("hv.outlet_code = ?")
        hist_params.append(outlet_filter)
    if date_from is not None:
        hist_where.append("hv.visit_date >= ?")
        hist_params.append(date_from.isoformat())
    if date_to is not None:
        hist_where.append("hv.visit_date <= ?")
        hist_params.append(date_to.isoformat())
    historical_in_scope = int(
        conn.execute(
            "SELECT COUNT(*) FROM historical_visits hv "
            "JOIN bdms b ON b.bdm_code = hv.bdm_code WHERE " + " AND ".join(hist_where),
            hist_params,
        ).fetchone()[0]
    )

    # ---- Open / overdue commitments in filter (due date range) ----
    commit_where = ["c.status = 'open'"]
    commit_params: list[Any] = []
    if bdm_filter is not None:
        commit_where.append("c.bdm_code = ?")
        commit_params.append(bdm_filter)
    if territory_filter is not None:
        commit_where.append("b.territory = ?")
        commit_params.append(territory_filter)
    if outlet_filter is not None:
        commit_where.append("c.outlet_code = ?")
        commit_params.append(outlet_filter)
    if date_from is not None:
        commit_where.append("c.due_date >= ?")
        commit_params.append(date_from.isoformat())
    if date_to is not None:
        commit_where.append("c.due_date <= ?")
        commit_params.append(date_to.isoformat())
    commit_rows = conn.execute(
        _COMMITMENT_SELECT
        + "WHERE "
        + " AND ".join(commit_where)
        + " ORDER BY c.due_date ASC, c.id ASC",
        commit_params,
    ).fetchall()
    all_open_commitments = [_commitment_item(row, business_day) for row in commit_rows]
    overdue_commitments = [
        item for item in all_open_commitments if item.due_state == "overdue"
    ]

    open_counts_by_outlet: dict[str, int] = defaultdict(int)
    attention_acc: dict[str, dict[str, Any]] = {}
    for item in all_open_commitments:
        open_counts_by_outlet[item.outlet_code] += 1
        if item.due_state not in ("overdue", "due_today"):
            continue
        acc = attention_acc.setdefault(
            item.outlet_code,
            {
                "first": item,
                "overdue": 0,
                "due_today": 0,
                "due_dates": [],
            },
        )
        if item.due_state == "overdue":
            acc["overdue"] += 1
        else:
            acc["due_today"] += 1
        acc["due_dates"].append(item.due_date)

    outlets_needing_attention: list[c.ManagerAttentionOutlet] = []
    for outlet_code, acc in attention_acc.items():
        first = acc["first"]
        town_row = conn.execute(
            "SELECT town FROM outlets WHERE outlet_code = ?", (outlet_code,)
        ).fetchone()
        outlets_needing_attention.append(
            c.ManagerAttentionOutlet(
                outlet_code=outlet_code,
                outlet_name=first.outlet_name,
                outlet_display_name=first.outlet_display_name,
                town=town_row["town"] if town_row is not None else None,
                bdm_code=first.bdm_code,
                bdm_name=first.bdm_name or first.bdm_code,
                territory=first.territory,
                open_commitments=open_counts_by_outlet[outlet_code],
                overdue_commitments=int(acc["overdue"]),
                due_today_commitments=int(acc["due_today"]),
                earliest_due_date=min(acc["due_dates"]),
            )
        )
    outlets_needing_attention.sort(
        key=lambda item: (
            -item.overdue_commitments,
            -item.due_today_commitments,
            item.earliest_due_date,
            item.outlet_code,
        )
    )

    conversation_data = cv.build_manager_conversation_data(
        conn,
        visit_where_sql=visit_where_sql,
        visit_params=visit_params,
        business_day=business_day,
        bdm_filter=bdm_filter,
        territory_filter=territory_filter,
    )

    return c.ManagerSummaryResponse(
        business_date=business_day.isoformat(),
        latest_reporting_month=latest_month,
        latest_visit_date=get_meta(conn, "latest_visit_date") or None,
        data_as_of=get_meta(conn, "data_as_of") or None,
        demo_auth_notice=(
            "Manager view is a shared demo screen with no production access control or login."
        ),
        territories=territories,
        data_quality=data_quality,
        applied_filters=c.ManagerAppliedFilters(
            bdm_code=bdm_filter,
            territory=territory_filter,
            outlet_code=outlet_filter,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
            outcome=outcome,
            acknowledgement_status=acknowledgement_status,
            review_status=review_status,
        ),
        available_territories=available_territories,
        filter_note=(
            "BDM, territory, outlet and date range apply to structured and imported visit dates and "
            "to follow-up due dates. Conversation outcome, acknowledgement status and review status "
            "filters apply to structured visits only; commitments and imported historical totals keep "
            "the BDM/territory/outlet/date scope. Default (no date filter) shows all dates."
        ),
        structured_visit_note=(
            "Structured visits are records entered through the guided workflow in this demo app. "
            "They are self-reported demo records and are not verified attendance; 'visit recorded' "
            "does not mean 'visit verified'. Imported historical visits are counted separately and "
            "never mixed into these structured visit totals."
        ),
        attention_definition=(
            "Outlets needing attention: outlets with at least one open follow-up commitment due on "
            "or before the demo business date (overdue or due today) in the selected BDM, territory "
            "and date filters. Outlet open-commitment counts include all filtered open commitments "
            "for that outlet."
        ),
        structured_visits_recorded=structured_total,
        structured_visits_returned=len(structured_visits),
        structured_visits_truncated=structured_total > len(structured_visits),
        structured_visits_by_outcome=outcome_summary,
        structured_visits=structured_visits,
        historical_visits_imported_in_scope=historical_in_scope,
        open_commitments=all_open_commitments,
        overdue_commitments=overdue_commitments,
        outlets_needing_attention=outlets_needing_attention,
        outlet_options=outlet_options,
        structured_visits_with_photo=structured_visits_with_photo,
        structured_visits_with_location=structured_visits_with_location,
        structured_visits_simulated_acknowledged=simulated_ack_count,
        structured_visits_owner_acknowledged=owner_ack_count,
        structured_visits_pending_acknowledgement=pending_ack_count,
        structured_visits_duplicate_photo_warning=duplicate_warning_count,
        structured_visits_location_discrepancy=location_discrepancy_count,
        structured_visits_requiring_review=requiring_review_count,
        **conversation_data,
    )
