"""Typed API contracts (Pydantic v2).

All endpoints declare a response_model built from these models. The frontend
mirrors them in frontend/src/types.ts.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

PhoneStatus = Literal["valid", "missing", "placeholder", "invalid"]
Severity = Literal["error", "warning", "info"]
OutcomeTag = Literal[
    "order_placed", "follow_up_needed", "no_order", "owner_unavailable", "other"
]
WorkflowOutcome = Literal[
    "conversation_completed",
    "owner_unavailable",
    "shop_closed",
    "visit_not_completed",
]
LocationStatus = Literal["captured", "denied", "unavailable", "not_requested"]
QrSource = Literal["camera_scan", "demo_alternative", "manual_entry"]
DueState = Literal["overdue", "due_today", "upcoming", "completed"]
BillingMonthState = Literal["recorded", "explicit_zero", "no_recorded_billing"]
TerritoryStatus = Literal[
    "assigned", "unmatched_town", "no_bdm_for_town", "ambiguous_territory"
]
VisitSource = Literal["historical_import", "demo_app"]
EvidenceCategory = Literal["bdm_photo", "shop_evidence"]
ProximityStatus = Literal[
    "within_threshold",
    "outside_threshold",
    "poor_accuracy",
    "missing_outlet_coordinates",
    "missing_location",
]
DuplicateStatus = Literal["none", "exact_duplicate", "similar_image"]
AcknowledgementStatus = Literal[
    "not_requested",
    "pending",
    "simulated_acknowledged",
    "owner_acknowledged",
    "not_acknowledged",
    "contact_unavailable",
    "expired",
]
ReviewStatus = Literal["unreviewed", "needs_review", "reviewed_ok", "reviewed_concern"]
ConversationInsightCategory = Literal[
    "customer_requirement",
    "sales_opportunity",
    "product_enquiry",
    "stock_concern",
    "pricing_objection",
    "competitor_mention",
    "payment_collection",
    "order_interest",
    "customer_feedback",
    "commitment",
    "follow_up",
]
FieldSuggestionStatus = Literal["pending", "accepted", "rejected"]
FieldSuggestionField = Literal[
    "outcome",
    "outcome_note",
    "blocker",
    "order_interest",
    "collection_discussion",
    "collection_note",
    "agreed_action",
    "responsible_person",
    "follow_up_date",
]
FollowUpRecommendationKind = Literal[
    "pricing",
    "model_availability",
    "payment_commitment",
    "another_visit",
    "distributor_escalation",
]
FollowUpRecommendationStatus = Literal["pending", "accepted", "rejected"]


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
    workflow_outcome: Optional[WorkflowOutcome] = None
    workflow_outcome_label: Optional[str] = None
    blocker: Optional[str] = None
    agreed_action: Optional[str] = None
    responsible_person: Optional[str] = None
    follow_up_date: Optional[str] = None


class CommitmentItem(BaseModel):
    id: int
    commitment_ref: str
    outlet_code: str
    outlet_name: str
    outlet_display_name: str
    bdm_code: str
    bdm_name: Optional[str] = None
    territory: Optional[str] = None
    description: str
    due_date: str
    status: Literal["open", "done"]
    due_state: DueState
    days_until_due: Optional[int]
    created_at: str
    updated_at: str
    completed_at: Optional[str]
    completion_note: Optional[str]
    responsible_person: Optional[str] = None
    previous_due_date: Optional[str] = None
    reschedule_reason: Optional[str] = None
    rescheduled_at: Optional[str] = None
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
    due_follow_up_count: int = 0
    overdue_follow_up_count: int = 0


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
    due_follow_ups: list[CommitmentItem] = Field(default_factory=list)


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
    workflow: Optional["WorkflowContext"] = None


class FollowUpsResponse(BaseModel):
    bdm: BdmSummary
    business_date: str
    open: list[CommitmentItem]
    due_today: list[CommitmentItem] = Field(default_factory=list)
    overdue: list[CommitmentItem] = Field(default_factory=list)
    upcoming: list[CommitmentItem] = Field(default_factory=list)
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
    reschedule_reason: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _validate_action_fields(self) -> "FollowUpUpdateRequest":
        if self.completion_note is not None:
            self.completion_note = " ".join(self.completion_note.split()) or None
        if self.reschedule_reason is not None:
            self.reschedule_reason = " ".join(self.reschedule_reason.split()) or None
        if self.action == "reschedule":
            if self.due_date is None:
                raise ValueError("due_date is required when rescheduling")
            if not self.reschedule_reason:
                raise ValueError("reschedule_reason is required when rescheduling")
            if self.completion_note is not None:
                raise ValueError("completion_note is only used when completing a follow-up")
        else:
            if not self.completion_note:
                raise ValueError(
                    "completion_note is required when completing a follow-up; record a short outcome"
                )
            if self.due_date is not None:
                raise ValueError("due_date is only used when rescheduling")
            if self.reschedule_reason is not None:
                raise ValueError("reschedule_reason is only used when rescheduling")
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


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    database: Literal["ready"] = "ready"
    dataset_hash: Optional[str]
    latest_reporting_month: Optional[str]


# ---------------------------------------------------------------------------
# Central field visit workflow: confirmation, conversation, evidence, summary
# ---------------------------------------------------------------------------


class WorkflowPrompt(BaseModel):
    id: str
    kind: Literal[
        "performance", "blocker", "outlet_type_check", "interest_collection", "next_step"
    ]
    label: str
    text: str
    basis: str


class WorkflowOutcomeOption(BaseModel):
    value: WorkflowOutcome
    label: str
    description: str
    requires_conversation: bool


class WorkflowLabeledOption(BaseModel):
    value: str
    label: str
    description: str


class WorkflowContext(BaseModel):
    qr_payload: str
    qr_payload_format: str
    qr_label_title: str
    qr_label_note: str
    manual_confirmation_note: str
    conversation_template_id: str
    conversation_template_name: str
    conversation_template_notice: str
    prompts: list[WorkflowPrompt]
    outcomes: list[WorkflowOutcomeOption]
    order_interest_options: list[WorkflowLabeledOption]
    collection_discussion_options: list[WorkflowLabeledOption]
    evidence_limitations: list[str]
    suggested_follow_up_date: str
    recording_consent_text: str = ""
    recording_consent_version: str = ""
    recording_notice: str = ""
    recording_retention_days: int = 0
    transcription_provider: str = "mock"
    transcription_provider_label: str = ""
    intelligence_provider_label: str = ""
    conversation_limitations: list[str] = Field(default_factory=list)


class QrValidateRequest(BaseModel):
    outlet_code: str = Field(min_length=1, max_length=32)
    qr_payload: str = Field(min_length=1, max_length=200)

    @field_validator("outlet_code", "qr_payload")
    @classmethod
    def _strip_value(cls, value: str) -> str:
        return value.strip()


class QrValidateResponse(BaseModel):
    valid: Literal[True] = True
    outlet_code: str
    qr_payload: str
    message: str
    limitation: str


class LocationEvidence(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, le=100000)
    captured_at: str = Field(min_length=10, max_length=64)

    @field_validator("captured_at")
    @classmethod
    def _valid_timestamp(cls, value: str) -> str:
        cleaned = value.strip()
        try:
            datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("captured_at must be an ISO-8601 timestamp") from exc
        return cleaned


class OutletConfirmation(BaseModel):
    method: Literal["qr", "manual"]
    qr_payload: Optional[str] = Field(default=None, max_length=200)
    qr_source: Optional[QrSource] = None
    manual_reason: Optional[str] = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _validate_method_fields(self) -> "OutletConfirmation":
        if self.qr_payload is not None:
            self.qr_payload = self.qr_payload.strip() or None
        if self.manual_reason is not None:
            self.manual_reason = " ".join(self.manual_reason.split()) or None
        if self.method == "qr":
            if not self.qr_payload:
                raise ValueError("qr_payload is required when confirming with a QR label")
            if self.manual_reason is not None:
                raise ValueError("manual_reason is only used with manual confirmation")
        else:
            if not self.manual_reason:
                raise ValueError("manual_reason is required when confirming manually")
            if self.qr_payload is not None:
                raise ValueError("qr_payload is only used with QR confirmation")
            if self.qr_source is not None:
                raise ValueError("qr_source is only used with QR confirmation")
        return self


class WorkflowVisitCreateRequest(BaseModel):
    outlet_code: str = Field(min_length=1, max_length=32)
    client_request_id: str = Field(min_length=8, max_length=100)
    outcome: WorkflowOutcome
    confirmation: OutletConfirmation
    location_status: LocationStatus = "not_requested"
    location: Optional[LocationEvidence] = None
    outcome_note: Optional[str] = Field(default=None, max_length=1000)
    blocker: Optional[str] = Field(default=None, max_length=300)
    order_interest: Optional[
        Literal["interested", "needs_follow_up", "not_interested", "not_discussed"]
    ] = None
    collection_discussion: Optional[
        Literal["not_discussed", "discussed_no_commitment", "discussed_follow_up_needed"]
    ] = None
    collection_note: Optional[str] = Field(default=None, max_length=500)
    agreed_action: Optional[str] = Field(default=None, max_length=300)
    responsible_person: Optional[str] = Field(default=None, max_length=120)
    follow_up_date: Optional[date] = None
    completed_commitment_ids: list[int] = Field(default_factory=list, max_length=50)
    evidence_ids: list[int] = Field(default_factory=list, max_length=10)
    otp_challenge_ref: Optional[str] = Field(default=None, max_length=80)
    missing_photo_reason: Optional[str] = Field(default=None, max_length=300)
    missing_location_reason: Optional[str] = Field(default=None, max_length=300)
    conversation_recording_id: Optional[int] = None

    @field_validator(
        "outlet_code", "client_request_id", "outcome_note", "blocker",
        "collection_note", "agreed_action", "responsible_person",
        "otp_challenge_ref", "missing_photo_reason", "missing_location_reason",
    )
    @classmethod
    def _clean_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @model_validator(mode="after")
    def _validate_workflow_fields(self) -> "WorkflowVisitCreateRequest":
        if self.location_status == "captured":
            if self.location is None:
                raise ValueError("location is required when location_status is captured")
        elif self.location is not None:
            raise ValueError("location must be omitted unless location_status is captured")

        has_any_follow_up = any(
            value is not None
            for value in (self.agreed_action, self.responsible_person, self.follow_up_date)
        )
        if has_any_follow_up and not all(
            value is not None
            for value in (self.agreed_action, self.responsible_person, self.follow_up_date)
        ):
            raise ValueError(
                "agreed_action, responsible_person and follow_up_date must be provided together"
            )

        if self.outcome == "conversation_completed":
            missing: list[str] = []
            if not self.outcome_note:
                missing.append("outcome_note")
            if not self.blocker:
                missing.append("blocker")
            if self.order_interest is None:
                missing.append("order_interest")
            if self.collection_discussion is None:
                missing.append("collection_discussion")
            if self.agreed_action is None:
                missing.append("agreed_action")
            if self.responsible_person is None:
                missing.append("responsible_person")
            if self.follow_up_date is None:
                missing.append("follow_up_date")
            if missing:
                raise ValueError(
                    "conversation_completed requires: " + ", ".join(missing)
                )
        else:
            if self.order_interest is not None:
                raise ValueError(
                    "order_interest is only recorded when a conversation was completed"
                )
            if self.collection_discussion is not None:
                raise ValueError(
                    "collection_discussion is only recorded when a conversation was completed"
                )
            if self.collection_note is not None:
                raise ValueError(
                    "collection_note is only recorded when a conversation was completed"
                )
        return self


class CaptureSessionRequest(BaseModel):
    outlet_code: str = Field(min_length=1, max_length=32)
    client_request_id: str = Field(min_length=8, max_length=100)

    @field_validator("outlet_code", "client_request_id")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class CaptureSessionResponse(BaseModel):
    session_id: int
    session_token: str
    outlet_code: str
    client_request_id: str
    expires_at: str
    limitation: str


class EvidenceDuplicateMatch(BaseModel):
    evidence_id: int
    evidence_ref: str
    relation: Literal["exact", "similar"]
    similarity_hamming: Optional[int] = None
    same_visit: bool
    outlet_code: str
    bdm_code: str
    visit_ref: Optional[str] = None


class VisitEvidenceItem(BaseModel):
    id: int
    evidence_ref: str
    visit_id: Optional[int] = None
    client_request_id: str
    category: EvidenceCategory
    category_label: str
    outlet_code: str
    bdm_code: str
    captured_at_client: str
    received_at_server: str
    mime_type: str
    size_bytes: int
    width: Optional[int] = None
    height: Optional[int] = None
    sha256: str
    phash: Optional[str] = None
    duplicate_status: DuplicateStatus
    duplicate_of_evidence_ref: Optional[str] = None
    duplicate_similarity_hamming: Optional[int] = None
    duplicate_matches: list[EvidenceDuplicateMatch] = Field(default_factory=list)
    location_status: LocationStatus
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None
    location_captured_at: Optional[str] = None
    outlet_has_coordinates: bool
    distance_m: Optional[float] = None
    proximity_status: ProximityStatus
    proximity_threshold_m: int
    proximity_note: str
    review_flag: bool
    image_endpoint: str
    limitation: str


class EvidenceUploadResponse(BaseModel):
    evidence: VisitEvidenceItem
    idempotent_replay: bool
    message: str


class AcknowledgementSummaryRequest(BaseModel):
    outlet_code: str = Field(min_length=1, max_length=32)
    client_request_id: str = Field(min_length=8, max_length=100)
    outcome: WorkflowOutcome
    outcome_note: Optional[str] = Field(default=None, max_length=1000)
    blocker: Optional[str] = Field(default=None, max_length=300)
    order_interest: Optional[
        Literal["interested", "needs_follow_up", "not_interested", "not_discussed"]
    ] = None
    collection_discussion: Optional[
        Literal["not_discussed", "discussed_no_commitment", "discussed_follow_up_needed"]
    ] = None
    collection_note: Optional[str] = Field(default=None, max_length=500)
    agreed_action: Optional[str] = Field(default=None, max_length=300)
    responsible_person: Optional[str] = Field(default=None, max_length=120)
    follow_up_date: Optional[date] = None

    @field_validator(
        "outlet_code", "client_request_id", "outcome_note", "blocker",
        "collection_note", "agreed_action", "responsible_person",
    )
    @classmethod
    def _clean_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @model_validator(mode="after")
    def _validate_summary(self) -> "AcknowledgementSummaryRequest":
        if self.outcome != "conversation_completed":
            raise ValueError(
                "Owner OTP acknowledgement is only prepared for a completed conversation; "
                "unsuccessful visits can be saved without OTP."
            )
        missing: list[str] = []
        for field_name in (
            "outcome_note", "blocker", "order_interest", "collection_discussion",
            "agreed_action", "responsible_person", "follow_up_date",
        ):
            if getattr(self, field_name) is None:
                missing.append(field_name)
        if missing:
            raise ValueError(
                "conversation_completed summary requires: " + ", ".join(missing)
            )
        return self


class OtpPrepareRequest(AcknowledgementSummaryRequest):
    resend: bool = False


class OtpVerifyRequest(AcknowledgementSummaryRequest):
    challenge_ref: str = Field(min_length=4, max_length=80)
    otp: str = Field(pattern=r"^\d{4}$")


class OtpActionResponse(BaseModel):
    challenge_ref: Optional[str] = None
    status: str
    verified: bool = False
    label: str
    message: str
    summary_text: str
    contact_phone_masked: Optional[str] = None
    contact_status: str
    expires_at: Optional[str] = None
    resend_available_at: Optional[str] = None
    attempts_remaining: Optional[int] = None
    provider: str = "simulated"
    simulated: bool = True
    provider_label: str = (
        "Local simulated OTP provider — no real SMS/WhatsApp was sent"
    )


class SimulatedDeliveryItem(BaseModel):
    id: int
    challenge_ref: str
    outlet_code: str
    outlet_display_name: str
    owner_name: str
    contact_phone_masked: Optional[str] = None
    summary_text: str
    otp_code: str
    created_at: str
    expires_at: Optional[str] = None
    challenge_status: str
    provider_label: str = (
        "SIMULATED shopkeeper device — local demo only; no real message was sent"
    )


class SimulatedInboxResponse(BaseModel):
    notice: str
    deliveries: list[SimulatedDeliveryItem]


# ---------------------------------------------------------------------------
# Conversation consent, private recording, transcript, AI insights and review
# ---------------------------------------------------------------------------


class ConversationConsentRequest(BaseModel):
    outlet_code: str = Field(min_length=1, max_length=32)
    client_request_id: str = Field(min_length=8, max_length=100)
    consent_given: bool
    consent_method: Literal["verbal", "written"] = "verbal"
    consented_at_client: str = Field(min_length=10, max_length=64)
    note: Optional[str] = Field(default=None, max_length=300)

    @field_validator("outlet_code", "client_request_id")
    @classmethod
    def _strip_consent_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("note")
    @classmethod
    def _clean_consent_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @field_validator("consented_at_client")
    @classmethod
    def _valid_consented_at(cls, value: str) -> str:
        cleaned = value.strip()
        try:
            datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("consented_at_client must be an ISO-8601 timestamp") from exc
        return cleaned

    @model_validator(mode="after")
    def _require_explicit_consent(self) -> "ConversationConsentRequest":
        if not self.consent_given:
            raise ValueError(
                "Explicit consent is required before any conversation recording can be created."
            )
        return self


class ConversationConsentResponse(BaseModel):
    id: int
    consent_ref: str
    outlet_code: str
    client_request_id: str
    consent_given: Literal[True] = True
    consent_method: str
    consent_text: str
    consent_version: str
    consented_at_client: str
    received_at_server: str
    note: Optional[str] = None
    message: str


class ConversationRecordingItem(BaseModel):
    id: int
    recording_ref: str
    consent_id: int
    consent_ref: str
    visit_id: Optional[int] = None
    bdm_code: str
    outlet_code: str
    client_request_id: str
    mime_type: str
    size_bytes: int
    duration_seconds: float
    captured_at_client: str
    received_at_server: str
    status: str
    audio_available: bool
    audio_endpoint: str
    audio_purged_at: Optional[str] = None
    created_at: str
    limitation: str


class ConversationTranscriptItem(BaseModel):
    recording_id: int
    transcript: str
    transcript_original: str
    translation: str
    translation_original: str
    language: str
    language_label: str
    provider: str
    provider_label: str
    is_mock: bool
    is_edited: bool
    translation_edited: bool
    pii_redacted: bool
    created_at: str
    updated_at: str
    notice: str


class ConversationInsightItem(BaseModel):
    id: int
    category: ConversationInsightCategory
    category_label: str
    text: str
    excerpt: str
    topic: Optional[str] = None
    order_index: int = 0


class ConversationFieldSuggestionItem(BaseModel):
    id: int
    field_name: FieldSuggestionField
    field_label: str
    suggested_value: str
    rationale: str
    excerpt: str
    status: FieldSuggestionStatus = "pending"
    final_value: Optional[str] = None
    reviewed_at: Optional[str] = None


class ConversationFollowUpRecommendationItem(BaseModel):
    id: int
    kind: FollowUpRecommendationKind
    kind_label: str
    title: str
    detail: str
    rationale: str
    excerpt: str
    suggested_action: str
    suggested_responsible: str
    suggested_due_date: str
    status: FollowUpRecommendationStatus = "pending"
    final_action: Optional[str] = None
    final_responsible: Optional[str] = None
    final_due_date: Optional[str] = None
    commitment_id: Optional[int] = None
    reviewed_at: Optional[str] = None


class ConversationAnalysisItem(BaseModel):
    id: int
    recording_id: int
    provider: str
    provider_label: str
    is_mock: bool
    summary: str
    stale: bool
    insights: list[ConversationInsightItem] = Field(default_factory=list)
    suggestions: list[ConversationFieldSuggestionItem] = Field(default_factory=list)
    follow_up_recommendations: list[ConversationFollowUpRecommendationItem] = Field(
        default_factory=list
    )
    created_at: str
    updated_at: str
    limitation: str


class ConversationRecordingDetailResponse(BaseModel):
    recording: ConversationRecordingItem
    consent: ConversationConsentResponse
    transcript: Optional[ConversationTranscriptItem] = None
    analysis: Optional[ConversationAnalysisItem] = None
    limitations: list[str] = Field(default_factory=list)
    message: str = ""
    idempotent_replay: bool = False


class ConversationTranscriptUpdateRequest(BaseModel):
    transcript: Optional[str] = Field(default=None, max_length=20000)
    translation: Optional[str] = Field(default=None, max_length=20000)

    @model_validator(mode="after")
    def _require_one_field(self) -> "ConversationTranscriptUpdateRequest":
        if self.transcript is None and self.translation is None:
            raise ValueError("Provide transcript and/or translation to update.")
        if self.transcript is not None and not self.transcript.strip():
            raise ValueError("Transcript cannot be blank.")
        return self


class ConversationTranscribeResponse(BaseModel):
    recording: ConversationRecordingItem
    transcript: ConversationTranscriptItem
    message: str


class ConversationTranscriptUpdateResponse(BaseModel):
    recording: ConversationRecordingItem
    transcript: ConversationTranscriptItem
    message: str


class ConversationAnalyzeResponse(BaseModel):
    recording: ConversationRecordingItem
    transcript: ConversationTranscriptItem
    analysis: ConversationAnalysisItem
    message: str


class ConversationSuggestionReviewRequest(BaseModel):
    status: Literal["accepted", "rejected"]
    final_value: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("final_value")
    @classmethod
    def _clean_final_value(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @model_validator(mode="after")
    def _validate_review(self) -> "ConversationSuggestionReviewRequest":
        if self.status == "rejected" and self.final_value is not None:
            raise ValueError("final_value is only used when accepting a suggestion")
        return self


class ConversationFollowUpRecommendationReviewRequest(BaseModel):
    status: Literal["accepted", "rejected"]
    final_action: Optional[str] = Field(default=None, max_length=300)
    final_responsible: Optional[str] = Field(default=None, max_length=120)
    final_due_date: Optional[date] = None

    @field_validator("final_action", "final_responsible")
    @classmethod
    def _clean_recommendation_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @model_validator(mode="after")
    def _validate_decision(self) -> "ConversationFollowUpRecommendationReviewRequest":
        if self.status == "accepted":
            if not self.final_action:
                raise ValueError("final_action is required when accepting a follow-up recommendation")
            if self.final_due_date is None:
                raise ValueError("final_due_date is required when accepting a follow-up recommendation")
        else:
            if self.final_action is not None or self.final_responsible is not None or self.final_due_date is not None:
                raise ValueError(
                    "final_action, final_responsible and final_due_date are only used when accepting"
                )
        return self


class ConversationDeleteResponse(BaseModel):
    deleted: bool
    recording_id: int
    message: str


class EvidenceSignal(BaseModel):
    signal: Literal[
        "outlet_qr",
        "manual_confirmation",
        "browser_location",
        "photo_evidence",
        "browser_proximity",
        "owner_acknowledgement",
        "self_reported_record",
    ]
    label: str
    value: str
    status: str
    limitation: str


class WorkflowVisitSummary(BaseModel):
    visit_id: int
    visit_ref: str
    visit_date: str
    outlet_code: str
    outlet_name: str
    outlet_display_name: str
    outlet_type: str
    town: Optional[str]
    owner_name: str
    outcome: WorkflowOutcome
    outcome_label: str
    outcome_note: str
    blocker: Optional[str]
    order_interest: Optional[str]
    order_interest_label: Optional[str]
    collection_discussion: Optional[str]
    collection_discussion_label: Optional[str]
    collection_note: Optional[str]
    agreed_action: Optional[str]
    responsible_person: Optional[str]
    follow_up_date: Optional[str]
    follow_up: Optional[CommitmentItem]
    created_follow_ups: list[CommitmentItem]
    completed_follow_ups: list[CommitmentItem]
    evidence: list[EvidenceSignal]
    limitations: list[str]
    saved_message: str
    acknowledgement_status: AcknowledgementStatus = "not_requested"
    acknowledgement_label: str = "Not requested"
    acknowledgement_note: Optional[str] = None
    acknowledgement_ref: Optional[str] = None
    photos: list[VisitEvidenceItem] = Field(default_factory=list)
    review_status: ReviewStatus = "unreviewed"
    review_status_label: str = "Not reviewed"
    review_note: Optional[str] = None
    missing_photo_reason: Optional[str] = None
    missing_location_reason: Optional[str] = None
    conversation: Optional[ConversationRecordingDetailResponse] = None


class WorkflowVisitResponse(BaseModel):
    visit: AppVisitItem
    summary: WorkflowVisitSummary
    created_follow_ups: list[CommitmentItem]
    completed_follow_ups: list[CommitmentItem]
    idempotent_replay: bool
    message: str

# ---------------------------------------------------------------------------
# Manager field-activity view (read-only, shared demo screen)
# ---------------------------------------------------------------------------


class ManagerAppliedFilters(BaseModel):
    bdm_code: Optional[str] = None
    territory: Optional[str] = None
    outlet_code: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    outcome: Optional[WorkflowOutcome] = None
    acknowledgement_status: Optional[AcknowledgementStatus] = None
    review_status: Optional[ReviewStatus] = None


class ManagerOutletOption(BaseModel):
    outlet_code: str
    display_name: str
    town: Optional[str] = None


class ManagerOutcomeCount(BaseModel):
    outcome: str
    label: str
    count: int
    share_pct: Optional[float] = None


class ManagerVisitItem(BaseModel):
    visit_id: int
    visit_ref: str
    visit_date: str
    created_at: str
    bdm_code: str
    bdm_name: str
    territory: Optional[str]
    outlet_code: str
    outlet_name: str
    outlet_display_name: str
    town: Optional[str]
    outcome: Optional[WorkflowOutcome] = None
    outcome_label: str
    outcome_note: str
    blocker: Optional[str] = None
    order_interest_label: Optional[str] = None
    collection_discussion_label: Optional[str] = None
    collection_note: Optional[str] = None
    agreed_action: Optional[str] = None
    responsible_person: Optional[str] = None
    follow_up_date: Optional[str] = None
    evidence: list[EvidenceSignal]
    follow_ups: list[CommitmentItem] = Field(default_factory=list)
    photo_count: int = 0
    has_photo_evidence: bool = False
    has_location_evidence: bool = False
    acknowledgement_status: AcknowledgementStatus = "not_requested"
    acknowledgement_label: str = "Not requested"
    acknowledgement_note: Optional[str] = None
    duplicate_photo_warning: bool = False
    location_discrepancy: bool = False
    requires_review: bool = False
    review_status: ReviewStatus = "unreviewed"
    review_status_label: str = "Not reviewed"
    review_note: Optional[str] = None
    reviewed_at: Optional[str] = None
    photos: list[VisitEvidenceItem] = Field(default_factory=list)
    missing_photo_reason: Optional[str] = None
    missing_location_reason: Optional[str] = None
    conversation: Optional[ConversationRecordingDetailResponse] = None
    source_label: str = (
        "Structured visit recorded in this demo app; self-reported and not verified attendance"
    )
    record_type: Literal["structured_demo_visit"] = "structured_demo_visit"


class ManagerReviewUpdateRequest(BaseModel):
    review_status: Literal["reviewed_ok", "reviewed_concern"]
    review_note: str = Field(min_length=3, max_length=1000)

    @field_validator("review_note")
    @classmethod
    def _clean_note(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 3:
            raise ValueError("review_note must contain at least 3 characters")
        return cleaned


class ManagerReviewResponse(BaseModel):
    visit_id: int
    visit_ref: str
    review_status: ReviewStatus
    review_status_label: str
    review_note: str
    reviewed_at: str
    message: str


class ManagerAttentionOutlet(BaseModel):
    outlet_code: str
    outlet_name: str
    outlet_display_name: str
    town: Optional[str]
    bdm_code: str
    bdm_name: str
    territory: Optional[str]
    open_commitments: int
    overdue_commitments: int
    due_today_commitments: int
    earliest_due_date: str


class ManagerConversationSummary(BaseModel):
    conversations_recorded: int = 0
    visits_with_consent: int = 0
    transcripts_available: int = 0
    analyzed_conversations: int = 0
    total_insights: int = 0
    accepted_field_suggestions: int = 0
    pending_field_suggestions: int = 0
    rejected_field_suggestions: int = 0
    accepted_follow_up_recommendations: int = 0
    pending_follow_up_recommendations: int = 0
    rejected_follow_up_recommendations: int = 0
    conversation_open_follow_ups: int = 0
    conversation_completed_follow_ups: int = 0
    audio_purged_count: int = 0
    disclosure: str = (
        "Conversation recordings, transcripts, AI insights and AI suggestions are supporting "
        "context only. They are not proof of attendance, a conversation, a sale, a payment or "
        "authenticity. AI suggestions are labelled separately from BDM-confirmed visit fields."
    )


class ManagerInsightCategoryCount(BaseModel):
    category: str
    label: str
    count: int
    outlets_count: int
    bdms_count: int


class ManagerProductDemand(BaseModel):
    product: str
    mentions: int
    outlets_count: int
    bdms_count: int


class ManagerRecurringIssue(BaseModel):
    issue_key: str
    label: str
    count: int
    outlets_count: int
    bdms_count: int
    example_excerpts: list[str] = Field(default_factory=list)


class ManagerBdmConversationRow(BaseModel):
    bdm_code: str
    bdm_name: str
    territory: Optional[str] = None
    conversations: int = 0
    transcribed: int = 0
    analyzed: int = 0
    insights: int = 0
    accepted_field_suggestions: int = 0
    accepted_follow_up_recommendations: int = 0
    open_follow_ups: int = 0
    completed_follow_ups: int = 0


class ManagerOutletConversationRow(BaseModel):
    outlet_code: str
    outlet_name: str
    outlet_display_name: str
    town: Optional[str] = None
    bdm_code: str
    bdm_name: str
    territory: Optional[str] = None
    conversations: int = 0
    insights: int = 0
    opportunities: int = 0
    pricing_objections: int = 0
    stock_concerns: int = 0
    product_enquiries: int = 0
    competitor_mentions: int = 0
    payment_discussions: int = 0
    accepted_follow_ups: int = 0
    open_follow_ups: int = 0


class ManagerConversationItem(BaseModel):
    visit_id: int
    visit_ref: str
    visit_date: str
    bdm_code: str
    bdm_name: str
    territory: Optional[str] = None
    outlet_code: str
    outlet_name: str
    outlet_display_name: str
    town: Optional[str] = None
    outcome_label: str
    agreed_action: Optional[str] = None
    responsible_person: Optional[str] = None
    follow_up_date: Optional[str] = None
    follow_ups: list[CommitmentItem] = Field(default_factory=list)
    conversation: ConversationRecordingDetailResponse
    record_note: str = (
        "AI outputs are suggestions only and are labelled separately from BDM-confirmed visit fields. "
        "A recording/transcript is not proof of attendance, a conversation, a sale or a payment."
    )


class ManagerSummaryResponse(BaseModel):
    business_date: str
    latest_reporting_month: Optional[str]
    latest_visit_date: Optional[str]
    data_as_of: Optional[str]
    demo_auth_notice: str
    territories: list[TerritoryManagerRow]
    data_quality: DataQualitySummary
    applied_filters: ManagerAppliedFilters = Field(default_factory=ManagerAppliedFilters)
    available_territories: list[str] = Field(default_factory=list)
    filter_note: str = ""
    structured_visit_note: str = ""
    attention_definition: str = ""
    structured_visits_recorded: int = 0
    structured_visits_returned: int = 0
    structured_visits_truncated: bool = False
    structured_visits_by_outcome: list[ManagerOutcomeCount] = Field(default_factory=list)
    structured_visits: list[ManagerVisitItem] = Field(default_factory=list)
    historical_visits_imported_in_scope: int = 0
    open_commitments: list[CommitmentItem] = Field(default_factory=list)
    overdue_commitments: list[CommitmentItem] = Field(default_factory=list)
    outlets_needing_attention: list[ManagerAttentionOutlet] = Field(default_factory=list)
    outlet_options: list[ManagerOutletOption] = Field(default_factory=list)
    structured_visits_with_photo: int = 0
    structured_visits_with_location: int = 0
    structured_visits_simulated_acknowledged: int = 0
    structured_visits_owner_acknowledged: int = 0
    structured_visits_pending_acknowledgement: int = 0
    structured_visits_duplicate_photo_warning: int = 0
    structured_visits_location_discrepancy: int = 0
    structured_visits_requiring_review: int = 0
    conversation_summary: ManagerConversationSummary = Field(
        default_factory=ManagerConversationSummary
    )
    conversation_insight_categories: list[ManagerInsightCategoryCount] = Field(default_factory=list)
    conversation_product_demands: list[ManagerProductDemand] = Field(default_factory=list)
    recurring_distributor_issues: list[ManagerRecurringIssue] = Field(default_factory=list)
    conversation_by_bdm: list[ManagerBdmConversationRow] = Field(default_factory=list)
    conversation_by_outlet: list[ManagerOutletConversationRow] = Field(default_factory=list)
    conversations: list[ManagerConversationItem] = Field(default_factory=list)
    conversations_truncated: bool = False
    conversation_note: str = ""
