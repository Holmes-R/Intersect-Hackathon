"""Typed API contracts (Pydantic v2).

All endpoints declare a response_model built from these models. The frontend
mirrors them in frontend/src/types.ts.
"""
from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

PhoneStatus = Literal["valid", "missing", "placeholder", "invalid"]
Severity = Literal["error", "warning", "info"]
OutcomeTag = Literal[
    "order_placed", "follow_up_needed", "no_order", "owner_unavailable", "other"
]
DueState = Literal["overdue", "due_today", "upcoming", "completed"]
BillingMonthState = Literal["recorded", "explicit_zero", "no_recorded_billing"]
TerritoryStatus = Literal[
    "assigned", "unmatched_town", "no_bdm_for_town", "ambiguous_territory"
]
VisitSource = Literal["historical_import", "demo_app"]


class BdmSummary(BaseModel):
    bdm_code: str
    name: str
    territory_raw: str
    territory: Optional[str]
    phone: Optional[str]
    phone_status: PhoneStatus
    joined_date: Optional[str]


class OutcomeTagOption(BaseModel):
    value: OutcomeTag
    label: str


class BootstrapCounts(BaseModel):
    bdms: int
    outlets: int
    assigned_outlets: int
    unassigned_outlets: int
    outlets_with_recorded_billing: int
    outlets_without_recorded_billing: int
    billing_rows: int
    historical_visits: int
    app_visits: int
    suspected_duplicate_outlets: int


class BootstrapResponse(BaseModel):
    demo_auth_notice: str
    data_notice: str
    latest_reporting_month: Optional[str]
    latest_visit_date: Optional[str]
    data_as_of: Optional[str]
    business_date: str
    bdms: list[BdmSummary]
    outcome_tags: list[OutcomeTagOption]
    counts: BootstrapCounts


class PriorityReason(BaseModel):
    code: str
    label: str
    detail: str
    points: int


class BillingSummary(BaseModel):
    has_recorded_billing: bool
    recorded_month_count: int
    total_units: Optional[int]
    total_value: Optional[int]
    latest_recorded_month: Optional[str]
    latest_recorded_units: Optional[int]
    latest_recorded_value: Optional[int]


class OutletListItem(BaseModel):
    outlet_code: str
    outlet_name: str
    display_name: str
    outlet_type: str
    town: Optional[str]
    town_raw: str
    owner_name: str
    phone: Optional[str]
    phone_status: PhoneStatus
    status: Optional[str]
    status_raw: str
    status_normalization: str
    credit_terms: Optional[str]
    territory_status: TerritoryStatus
    scope_basis: Literal["territory", "previously_visited", "commitment_or_demo_visit"]
    possible_duplicate_of: Optional[str]
    duplicate_evidence: list[str]
    recorded_billing: BillingSummary
    last_recorded_visit_date: Optional[str]
    last_visit_source: Optional[VisitSource]
    last_historical_visit_date: Optional[str]
    last_app_visit_date: Optional[str]
    open_follow_ups: int
    overdue_follow_ups: int
    priority_score: int
    priority_reasons: list[PriorityReason]


class QueueResponse(BaseModel):
    bdm: BdmSummary
    business_date: str
    latest_reporting_month: Optional[str]
    scope: Literal["territory", "all"]
    total_in_scope: int
    returned_count: int
    cross_territory_count: int
    outlets: list[OutletListItem]


class QualityFlag(BaseModel):
    code: str
    label: str
    detail: str


class BillingMonthRow(BaseModel):
    month: str
    state: BillingMonthState
    units: Optional[int]
    value: Optional[int]


class BillingSeries(BaseModel):
    latest_reporting_month: Optional[str]
    months: list[BillingMonthRow]
    recorded_month_count: int
    months_without_record_count: int
    explicit_zero_month_count: int
    total_units: Optional[int]
    total_value: Optional[int]
    notice: str


class HistoricalVisitItem(BaseModel):
    visit_id: str
    visit_date: str
    visit_date_raw: str
    check_in: Optional[str]
    duration_minutes: Optional[int]
    purpose_raw: str
    purpose_normalized: Optional[str]
    remarks: str
    source: Literal["historical_import"] = "historical_import"
    verified: Literal[False] = False
    record_note: str = (
        "Imported historical log entry. Self-reported record; not verified attendance."
    )


class AppVisitItem(BaseModel):
    id: int
    visit_ref: str
    visit_date: str
    outcome_tag: Optional[OutcomeTag]
    outcome_note: str
    created_at: str
    source: Literal["demo_app"] = "demo_app"


class CommitmentItem(BaseModel):
    id: int
    commitment_ref: str
    outlet_code: str
    outlet_name: str
    outlet_display_name: str
    bdm_code: str
    description: str
    due_date: str
    status: Literal["open", "done"]
    due_state: DueState
    days_until_due: Optional[int]
    created_at: str
    updated_at: str
    completed_at: Optional[str]
    completion_note: Optional[str]
    source_visit_id: Optional[int]
    source_visit_ref: Optional[str]


class RelatedOutletItem(BaseModel):
    outlet_code: str
    display_name: str
    town: Optional[str]
    evidence: list[str]


class OutletProfile(BaseModel):
    outlet_code: str
    outlet_name: str
    display_name: str
    name_missing: bool
    outlet_type: str
    outlet_type_raw: str
    town: Optional[str]
    town_raw: str
    owner_name: str
    phone: Optional[str]
    phone_raw: str
    phone_status: PhoneStatus
    onboarded_date: Optional[str]
    onboarded_raw: str
    onboarded_format: Optional[str]
    credit_terms: Optional[str]
    credit_terms_raw: str
    credit_kind: str
    status: Optional[str]
    status_raw: str
    status_normalization: str
    latitude: Optional[float]
    longitude: Optional[float]
    location_status: str
    territory_status: TerritoryStatus
    assigned_bdm_code: Optional[str]
    possible_duplicate_of: Optional[str]
    duplicate_evidence: list[str]


# ---------------------------------------------------------------------------
# My Day planning, rule explanations and briefing context
# ---------------------------------------------------------------------------

RuleCode = Literal[
    "follow_up_due",
    "billing_lapsed",
    "unit_decline",
    "valuable_visit_gap",
    "no_billing_history",
]
SuggestionCategory = Literal["follow_up", "reactivation"]
UnitComparisonState = Literal[
    "decline",
    "increase",
    "flat",
    "not_comparable_missing_month",
    "not_comparable_zero_baseline",
]


class EvidenceItem(BaseModel):
    label: str
    value: str


class SuggestionReason(BaseModel):
    rule_code: RuleCode
    rule_label: str
    category: SuggestionCategory
    explanation: str
    supporting_values: list[EvidenceItem]
    points: int


class RuleSettings(BaseModel):
    follow_up_window_days: int = Field(default=7, ge=0, le=60)
    recent_months: int = Field(default=3, ge=1, le=6)
    decline_threshold_pct: int = Field(default=25, ge=1, le=100)
    visit_gap_days: int = Field(default=30, ge=1, le=365)
    valuable_top_pct: int = Field(default=25, ge=1, le=100)


class RuleSettingsUpdate(BaseModel):
    follow_up_window_days: int = Field(ge=0, le=60)
    recent_months: int = Field(ge=1, le=6)
    decline_threshold_pct: int = Field(ge=1, le=100)
    visit_gap_days: int = Field(ge=1, le=365)
    valuable_top_pct: int = Field(ge=1, le=100)


class RuleDefinition(BaseModel):
    code: RuleCode
    label: str
    category: SuggestionCategory
    summary: str
    effective_rule: str
    points: str
    data_note: str


class RuleInfo(BaseModel):
    settings: RuleSettings
    defaults: RuleSettings
    recent_months_effective: int
    recent_window_months: list[str]
    prior_window_months: list[str]
    definitions: list[RuleDefinition]
    settings_note: str


class OutletPickerItem(BaseModel):
    outlet_code: str
    outlet_name: str
    display_name: str
    outlet_type: str
    town: Optional[str]
    town_raw: str
    owner_name: str
    phone: Optional[str]
    phone_status: PhoneStatus
    status: Optional[str]
    status_raw: str
    status_normalization: str
    credit_terms: Optional[str]
    territory_status: TerritoryStatus
    scope_basis: Literal["territory", "previously_visited", "commitment_or_demo_visit"]
    possible_duplicate_of: Optional[str]
    recorded_billing: BillingSummary
    last_recorded_visit_date: Optional[str]
    last_visit_source: Optional[VisitSource]
    open_follow_ups: int
    overdue_follow_ups: int


class OutletSuggestion(BaseModel):
    outlet: OutletPickerItem
    priority_score: int
    is_reactivation: bool
    has_follow_up: bool
    reasons: list[SuggestionReason]
    dismissed_at: Optional[str] = None
    dismiss_note: Optional[str] = None


class PlanItem(BaseModel):
    position: int
    plan_date: str
    source: Literal["suggested", "manual"]
    added_at: str
    updated_at: str
    outlet: OutletPickerItem
    priority_score: int
    is_reactivation: bool
    reasons: list[SuggestionReason]


class MyDayCounts(BaseModel):
    territory_outlets: int
    accessible_outlets: int
    linked_outlets: int
    planned_count: int
    suggestion_count: int
    reactivation_suggestion_count: int
    follow_up_suggestion_count: int
    dismissed_count: int


class MyDayResponse(BaseModel):
    bdm: BdmSummary
    business_date: str
    business_date_notice: str
    latest_reporting_month: Optional[str]
    reporting_months: list[str]
    reporting_period_label: str
    data_as_of: Optional[str]
    planning_notice: str
    rule_info: RuleInfo
    counts: MyDayCounts
    plan: list[PlanItem]
    suggestions: list[OutletSuggestion]
    dismissed_suggestions: list[OutletSuggestion]
    available_outlets: list[OutletPickerItem]


class PlanAddRequest(BaseModel):
    outlet_code: str = Field(min_length=1, max_length=32)

    @field_validator("outlet_code")
    @classmethod
    def _strip_outlet_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Outlet code cannot be blank")
        return cleaned


class PlanOrderRequest(BaseModel):
    outlet_codes: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("outlet_codes")
    @classmethod
    def _strip_order_codes(cls, values: list[str]) -> list[str]:
        return [value.strip() for value in values]


class DismissRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=300)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class UnitComparison(BaseModel):
    earlier_month: Optional[str]
    later_month: Optional[str]
    earlier_units: Optional[int]
    later_units: Optional[int]
    unit_change: Optional[int]
    change_pct: Optional[float]
    decline_pct: Optional[float]
    state: UnitComparisonState
    headline: str
    explanation: str


class LatestRecordedVisit(BaseModel):
    record_type: Literal["historical_import", "demo_app"]
    source_label: str
    visit_ref: str
    visit_date: str
    self_reported: bool = True
    verified: bool = False
    check_in: Optional[str] = None
    duration_minutes: Optional[int] = None
    purpose: Optional[str] = None
    remarks: str = ""
    note: str


class SuggestionContext(BaseModel):
    is_suggested: bool
    in_plan: bool
    dismissed: bool
    priority_score: int
    is_reactivation: bool
    reasons: list[SuggestionReason]
    summary: str


class OutletBriefResponse(BaseModel):
    outlet: OutletProfile
    bdm: BdmSummary
    access_basis: Literal["territory", "previously_visited", "commitment_or_demo_visit"]
    business_date: str
    latest_reporting_month: Optional[str]
    billing: BillingSeries
    commitments: list[CommitmentItem]
    historical_visits: list[HistoricalVisitItem]
    app_visits: list[AppVisitItem]
    possible_duplicates: list[RelatedOutletItem]
    quality_flags: list[QualityFlag]
    conversation_context: list[str]
    reporting_months: list[str] = Field(default_factory=list)
    reporting_period_label: str = ""
    data_as_of: Optional[str] = None
    business_date_notice: str = ""
    unit_comparison: Optional[UnitComparison] = None
    latest_recorded_visit: Optional[LatestRecordedVisit] = None
    open_commitments_from_new_visits: list[CommitmentItem] = Field(default_factory=list)
    suggestion_context: Optional[SuggestionContext] = None


class FollowUpsResponse(BaseModel):
    bdm: BdmSummary
    business_date: str
    open: list[CommitmentItem]
    completed: list[CommitmentItem]


class CommitmentCreate(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    due_date: date

    @field_validator("description")
    @classmethod
    def _description_not_blank(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Commitment description cannot be blank")
        return cleaned


class VisitCreateRequest(BaseModel):
    outlet_code: str = Field(min_length=1, max_length=32)
    outcome_tag: Optional[OutcomeTag] = None
    outcome_note: str = Field(min_length=1, max_length=1000)
    commitments: list[CommitmentCreate] = Field(default_factory=list, max_length=10)
    completed_commitment_ids: list[int] = Field(default_factory=list, max_length=50)

    @field_validator("outlet_code")
    @classmethod
    def _strip_code(cls, value: str) -> str:
        return value.strip()

    @field_validator("outcome_note")
    @classmethod
    def _note_not_blank(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Outcome note cannot be blank")
        return cleaned


class VisitCreateResponse(BaseModel):
    visit: AppVisitItem
    created_follow_ups: list[CommitmentItem]
    completed_follow_ups: list[CommitmentItem]
    message: str


class FollowUpUpdateRequest(BaseModel):
    action: Literal["complete", "reschedule"]
    due_date: Optional[date] = None
    completion_note: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _validate_action_fields(self) -> "FollowUpUpdateRequest":
        if self.action == "reschedule" and self.due_date is None:
            raise ValueError("due_date is required when rescheduling")
        if self.completion_note is not None:
            self.completion_note = " ".join(self.completion_note.split()) or None
        return self


class ImportIssueItem(BaseModel):
    severity: Severity
    category: str
    entity: str
    entity_id: str
    detail: str


class SuspectedDuplicateItem(BaseModel):
    outlet_code: str
    display_name: str
    town: Optional[str]
    possible_duplicate_of: str
    evidence: list[str]
    assigned_bdm_code: Optional[str]


class UnassignedOutletItem(BaseModel):
    outlet_code: str
    display_name: str
    town_raw: str
    town: Optional[str]
    territory_status: TerritoryStatus


class DataQualityCounts(BaseModel):
    total_outlets: int
    assigned_outlets: int
    unassigned_outlets: int
    outlets_with_recorded_billing: int
    outlets_without_recorded_billing: int
    suspected_duplicate_outlets: int
    historical_visits: int
    app_visits: int
    billing_rows: int


class DataQualityMissing(BaseModel):
    missing_outlet_names: int
    outlets_without_usable_phone: int
    outlets_missing_coordinates: int
    outlets_status_unknown: int
    outlets_credit_terms_unknown: int
    bdms_without_usable_phone: int
    visits_without_check_in: int
    visits_without_duration: int
    visits_without_purpose: int
    visits_without_remarks: int


class DataQualitySummary(BaseModel):
    business_date: str
    latest_reporting_month: Optional[str]
    latest_visit_date: Optional[str]
    data_as_of: Optional[str]
    counts: DataQualityCounts
    missing: DataQualityMissing
    import_issue_count: int
    issue_counts_by_category: dict[str, int]
    issue_counts_by_severity: dict[str, int]
    issues: list[ImportIssueItem]
    suspected_duplicates: list[SuspectedDuplicateItem]
    unassigned_outlets: list[UnassignedOutletItem]
    unassigned_town_note: str


class TerritoryManagerRow(BaseModel):
    bdm_code: str
    name: str
    territory: Optional[str]
    territory_raw: str
    territory_outlets: int
    historical_visits_imported: int
    app_visits_recorded: int
    open_follow_ups: int
    overdue_follow_ups: int


class ManagerSummaryResponse(BaseModel):
    business_date: str
    latest_reporting_month: Optional[str]
    latest_visit_date: Optional[str]
    data_as_of: Optional[str]
    demo_auth_notice: str
    territories: list[TerritoryManagerRow]
    data_quality: DataQualitySummary


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    database: Literal["ready"] = "ready"
    dataset_hash: Optional[str]
    latest_reporting_month: Optional[str]
