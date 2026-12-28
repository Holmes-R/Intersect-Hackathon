// TypeScript mirrors of backend/app/contracts.py (Pydantic v2 response models).
export type PhoneStatus = "valid" | "missing" | "placeholder" | "invalid";
export type Severity = "error" | "warning" | "info";
export type OutcomeTag =
  | "order_placed"
  | "follow_up_needed"
  | "no_order"
  | "owner_unavailable"
  | "other";
export type WorkflowOutcome =
  | "conversation_completed"
  | "owner_unavailable"
  | "shop_closed"
  | "visit_not_completed";
export type LocationStatus = "captured" | "denied" | "unavailable" | "not_requested";
export type EvidenceCategory = "bdm_photo" | "shop_evidence";
export type ProximityStatus =
  | "within_threshold"
  | "outside_threshold"
  | "poor_accuracy"
  | "missing_outlet_coordinates"
  | "missing_location";
export type DuplicateStatus = "none" | "exact_duplicate" | "similar_image";
export type AcknowledgementStatus =
  | "not_requested"
  | "pending"
  | "simulated_acknowledged"
  | "owner_acknowledged"
  | "not_acknowledged"
  | "contact_unavailable"
  | "expired";
export type ReviewStatus = "unreviewed" | "needs_review" | "reviewed_ok" | "reviewed_concern";
export type QrSource = "camera_scan" | "demo_alternative" | "manual_entry";
export type WorkflowStep =
  | "confirm"
  | "consent"
  | "record"
  | "transcribe"
  | "insights"
  | "review"
  | "follow_up";
export type ConversationInsightCategory =
  | "customer_requirement"
  | "sales_opportunity"
  | "product_enquiry"
  | "stock_concern"
  | "pricing_objection"
  | "competitor_mention"
  | "payment_collection"
  | "order_interest"
  | "customer_feedback"
  | "commitment"
  | "follow_up";
export type FieldSuggestionStatus = "pending" | "accepted" | "rejected";
export type FieldSuggestionField =
  | "outcome"
  | "outcome_note"
  | "blocker"
  | "order_interest"
  | "collection_discussion"
  | "collection_note"
  | "agreed_action"
  | "responsible_person"
  | "follow_up_date";
export type FollowUpRecommendationKind =
  | "pricing"
  | "model_availability"
  | "payment_commitment"
  | "another_visit"
  | "distributor_escalation";
export type FollowUpRecommendationStatus = "pending" | "accepted" | "rejected";
export type DueState = "overdue" | "due_today" | "upcoming" | "completed";
export type BillingMonthState = "recorded" | "explicit_zero" | "no_recorded_billing";
export type TerritoryStatus =
  | "assigned"
  | "unmatched_town"
  | "no_bdm_for_town"
  | "ambiguous_territory";
export type VisitSource = "historical_import" | "demo_app";
export type Scope = "territory" | "all";
export type QueueFilter = "all" | "follow_ups" | "billing_signals" | "visit_gap" | "duplicates";

export interface BdmSummary {
  bdm_code: string;
  name: string;
  territory_raw: string;
  territory: string | null;
  phone: string | null;
  phone_status: PhoneStatus;
  joined_date: string | null;
}

export interface OutcomeTagOption {
  value: OutcomeTag;
  label: string;
}

export interface BootstrapCounts {
  bdms: number;
  outlets: number;
  assigned_outlets: number;
  unassigned_outlets: number;
  outlets_with_recorded_billing: number;
  outlets_without_recorded_billing: number;
  billing_rows: number;
  historical_visits: number;
  app_visits: number;
  suspected_duplicate_outlets: number;
}

export interface BootstrapResponse {
  demo_auth_notice: string;
  data_notice: string;
  latest_reporting_month: string | null;
  latest_visit_date: string | null;
  data_as_of: string | null;
  business_date: string;
  bdms: BdmSummary[];
  outcome_tags: OutcomeTagOption[];
  counts: BootstrapCounts;
}

export interface PriorityReason {
  code: string;
  label: string;
  detail: string;
  points: number;
}

export interface BillingSummary {
  has_recorded_billing: boolean;
  recorded_month_count: number;
  total_units: number | null;
  total_value: number | null;
  latest_recorded_month: string | null;
  latest_recorded_units: number | null;
  latest_recorded_value: number | null;
}

export interface OutletListItem {
  outlet_code: string;
  outlet_name: string;
  display_name: string;
  outlet_type: string;
  town: string | null;
  town_raw: string;
  owner_name: string;
  phone: string | null;
  phone_status: PhoneStatus;
  status: string | null;
  status_raw: string;
  status_normalization: string;
  credit_terms: string | null;
  territory_status: TerritoryStatus;
  scope_basis: "territory" | "previously_visited" | "commitment_or_demo_visit";
  possible_duplicate_of: string | null;
  duplicate_evidence: string[];
  recorded_billing: BillingSummary;
  last_recorded_visit_date: string | null;
  last_visit_source: VisitSource | null;
  last_historical_visit_date: string | null;
  last_app_visit_date: string | null;
  open_follow_ups: number;
  overdue_follow_ups: number;
  priority_score: number;
  priority_reasons: PriorityReason[];
}

export interface QueueResponse {
  bdm: BdmSummary;
  business_date: string;
  latest_reporting_month: string | null;
  scope: Scope;
  total_in_scope: number;
  returned_count: number;
  cross_territory_count: number;
  outlets: OutletListItem[];
}

export interface QualityFlag {
  code: string;
  label: string;
  detail: string;
}

export interface BillingMonthRow {
  month: string;
  state: BillingMonthState;
  units: number | null;
  value: number | null;
}

export interface BillingSeries {
  latest_reporting_month: string | null;
  months: BillingMonthRow[];
  recorded_month_count: number;
  months_without_record_count: number;
  explicit_zero_month_count: number;
  total_units: number | null;
  total_value: number | null;
  notice: string;
}

export interface HistoricalVisitItem {
  visit_id: string;
  visit_date: string;
  visit_date_raw: string;
  check_in: string | null;
  duration_minutes: number | null;
  purpose_raw: string;
  purpose_normalized: string | null;
  remarks: string;
  source: "historical_import";
  verified: false;
  record_note: string;
}

export interface AppVisitItem {
  id: number;
  visit_ref: string;
  visit_date: string;
  outcome_tag: OutcomeTag | null;
  outcome_note: string;
  created_at: string;
  source: "demo_app";
  workflow_outcome?: WorkflowOutcome | null;
  workflow_outcome_label?: string | null;
  blocker?: string | null;
  agreed_action?: string | null;
  responsible_person?: string | null;
  follow_up_date?: string | null;
}

export interface CommitmentItem {
  id: number;
  commitment_ref: string;
  outlet_code: string;
  outlet_name: string;
  outlet_display_name: string;
  bdm_code: string;
  bdm_name?: string | null;
  territory?: string | null;
  description: string;
  due_date: string;
  status: "open" | "done";
  due_state: DueState;
  days_until_due: number | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  completion_note: string | null;
  responsible_person?: string | null;
  previous_due_date?: string | null;
  reschedule_reason?: string | null;
  rescheduled_at?: string | null;
  source_visit_id: number | null;
  source_visit_ref: string | null;
}

export interface RelatedOutletItem {
  outlet_code: string;
  display_name: string;
  town: string | null;
  evidence: string[];
}

export interface OutletProfile {
  outlet_code: string;
  outlet_name: string;
  display_name: string;
  name_missing: boolean;
  outlet_type: string;
  outlet_type_raw: string;
  town: string | null;
  town_raw: string;
  owner_name: string;
  phone: string | null;
  phone_raw: string;
  phone_status: PhoneStatus;
  onboarded_date: string | null;
  onboarded_raw: string;
  onboarded_format: string | null;
  credit_terms: string | null;
  credit_terms_raw: string;
  credit_kind: string;
  status: string | null;
  status_raw: string;
  status_normalization: string;
  latitude: number | null;
  longitude: number | null;
  location_status: string;
  territory_status: TerritoryStatus;
  assigned_bdm_code: string | null;
  possible_duplicate_of: string | null;
  duplicate_evidence: string[];
}

export interface EvidenceItem {
  label: string;
  value: string;
}

export type RuleCode =
  | "follow_up_due"
  | "billing_lapsed"
  | "unit_decline"
  | "valuable_visit_gap"
  | "no_billing_history";
export type SuggestionCategory = "follow_up" | "reactivation";
export type UnitComparisonState =
  | "decline"
  | "increase"
  | "flat"
  | "not_comparable_missing_month"
  | "not_comparable_zero_baseline";

export interface SuggestionReason {
  rule_code: RuleCode;
  rule_label: string;
  category: SuggestionCategory;
  explanation: string;
  supporting_values: EvidenceItem[];
  points: number;
}

export interface RuleSettings {
  follow_up_window_days: number;
  recent_months: number;
  decline_threshold_pct: number;
  visit_gap_days: number;
  valuable_top_pct: number;
}

export interface RuleDefinition {
  code: RuleCode;
  label: string;
  category: SuggestionCategory;
  summary: string;
  effective_rule: string;
  points: string;
  data_note: string;
}

export interface RuleInfo {
  settings: RuleSettings;
  defaults: RuleSettings;
  recent_months_effective: number;
  recent_window_months: string[];
  prior_window_months: string[];
  definitions: RuleDefinition[];
  settings_note: string;
}

export interface OutletPickerItem {
  outlet_code: string;
  outlet_name: string;
  display_name: string;
  outlet_type: string;
  town: string | null;
  town_raw: string;
  owner_name: string;
  phone: string | null;
  phone_status: PhoneStatus;
  status: string | null;
  status_raw: string;
  status_normalization: string;
  credit_terms: string | null;
  territory_status: TerritoryStatus;
  scope_basis: "territory" | "previously_visited" | "commitment_or_demo_visit";
  possible_duplicate_of: string | null;
  recorded_billing: BillingSummary;
  last_recorded_visit_date: string | null;
  last_visit_source: VisitSource | null;
  open_follow_ups: number;
  overdue_follow_ups: number;
}

export interface OutletSuggestion {
  outlet: OutletPickerItem;
  priority_score: number;
  is_reactivation: boolean;
  has_follow_up: boolean;
  reasons: SuggestionReason[];
  dismissed_at: string | null;
  dismiss_note: string | null;
}

export interface PlanItem {
  position: number;
  plan_date: string;
  source: "suggested" | "manual";
  added_at: string;
  updated_at: string;
  outlet: OutletPickerItem;
  priority_score: number;
  is_reactivation: boolean;
  reasons: SuggestionReason[];
}

export interface MyDayCounts {
  territory_outlets: number;
  accessible_outlets: number;
  linked_outlets: number;
  planned_count: number;
  suggestion_count: number;
  reactivation_suggestion_count: number;
  follow_up_suggestion_count: number;
  dismissed_count: number;
  due_follow_up_count: number;
  overdue_follow_up_count: number;
}

export interface MyDayResponse {
  bdm: BdmSummary;
  business_date: string;
  business_date_notice: string;
  latest_reporting_month: string | null;
  reporting_months: string[];
  reporting_period_label: string;
  data_as_of: string | null;
  planning_notice: string;
  rule_info: RuleInfo;
  counts: MyDayCounts;
  plan: PlanItem[];
  suggestions: OutletSuggestion[];
  dismissed_suggestions: OutletSuggestion[];
  available_outlets: OutletPickerItem[];
  due_follow_ups: CommitmentItem[];
}

export interface UnitComparison {
  earlier_month: string | null;
  later_month: string | null;
  earlier_units: number | null;
  later_units: number | null;
  unit_change: number | null;
  change_pct: number | null;
  decline_pct: number | null;
  state: UnitComparisonState;
  headline: string;
  explanation: string;
}

export interface LatestRecordedVisit {
  record_type: "historical_import" | "demo_app";
  source_label: string;
  visit_ref: string;
  visit_date: string;
  self_reported: boolean;
  verified: boolean;
  check_in: string | null;
  duration_minutes: number | null;
  purpose: string | null;
  remarks: string;
  note: string;
}

export interface SuggestionContext {
  is_suggested: boolean;
  in_plan: boolean;
  dismissed: boolean;
  priority_score: number;
  is_reactivation: boolean;
  reasons: SuggestionReason[];
  summary: string;
}

export interface OutletBriefResponse {
  outlet: OutletProfile;
  bdm: BdmSummary;
  access_basis: "territory" | "previously_visited" | "commitment_or_demo_visit";
  business_date: string;
  latest_reporting_month: string | null;
  billing: BillingSeries;
  commitments: CommitmentItem[];
  historical_visits: HistoricalVisitItem[];
  app_visits: AppVisitItem[];
  possible_duplicates: RelatedOutletItem[];
  quality_flags: QualityFlag[];
  conversation_context: string[];
  reporting_months: string[];
  reporting_period_label: string;
  data_as_of: string | null;
  business_date_notice: string;
  unit_comparison: UnitComparison | null;
  latest_recorded_visit: LatestRecordedVisit | null;
  open_commitments_from_new_visits: CommitmentItem[];
  suggestion_context: SuggestionContext | null;
  workflow: WorkflowContext | null;
}

export interface WorkflowPrompt {
  id: string;
  kind:
    | "performance"
    | "blocker"
    | "outlet_type_check"
    | "interest_collection"
    | "next_step";
  label: string;
  text: string;
  basis: string;
}

export interface WorkflowOutcomeOption {
  value: WorkflowOutcome;
  label: string;
  description: string;
  requires_conversation: boolean;
}

export interface WorkflowLabeledOption {
  value: string;
  label: string;
  description: string;
}

export interface WorkflowContext {
  qr_payload: string;
  qr_payload_format: string;
  qr_label_title: string;
  qr_label_note: string;
  manual_confirmation_note: string;
  conversation_template_id: string;
  conversation_template_name: string;
  conversation_template_notice: string;
  prompts: WorkflowPrompt[];
  outcomes: WorkflowOutcomeOption[];
  order_interest_options: WorkflowLabeledOption[];
  collection_discussion_options: WorkflowLabeledOption[];
  evidence_limitations: string[];
  suggested_follow_up_date: string;
  recording_consent_text: string;
  recording_consent_version: string;
  recording_notice: string;
  recording_retention_days: number;
  transcription_provider: string;
  transcription_provider_label: string;
  intelligence_provider_label: string;
  conversation_limitations: string[];
}

export interface QrValidateRequest {
  outlet_code: string;
  qr_payload: string;
}

export interface QrValidateResponse {
  valid: true;
  outlet_code: string;
  qr_payload: string;
  message: string;
  limitation: string;
}

export interface LocationEvidence {
  latitude: number;
  longitude: number;
  accuracy_m: number;
  captured_at: string;
}

export interface OutletConfirmation {
  method: "qr" | "manual";
  qr_payload?: string;
  qr_source?: QrSource;
  manual_reason?: string;
}

export type OrderInterest = "interested" | "needs_follow_up" | "not_interested" | "not_discussed";
export type CollectionDiscussion =
  | "not_discussed"
  | "discussed_no_commitment"
  | "discussed_follow_up_needed";

export interface WorkflowVisitCreateRequest {
  outlet_code: string;
  client_request_id: string;
  outcome: WorkflowOutcome;
  confirmation: OutletConfirmation;
  location_status: LocationStatus;
  location?: LocationEvidence | null;
  outcome_note?: string | null;
  blocker?: string | null;
  order_interest?: OrderInterest | null;
  collection_discussion?: CollectionDiscussion | null;
  collection_note?: string | null;
  agreed_action?: string | null;
  responsible_person?: string | null;
  follow_up_date?: string | null;
  completed_commitment_ids: number[];
  evidence_ids: number[];
  otp_challenge_ref?: string | null;
  missing_photo_reason?: string | null;
  missing_location_reason?: string | null;
  conversation_recording_id?: number | null;
}

export interface ConversationConsentRequest {
  outlet_code: string;
  client_request_id: string;
  consent_given: boolean;
  consent_method: "verbal" | "written";
  consented_at_client: string;
  note?: string | null;
}

export interface ConversationConsentResponse {
  id: number;
  consent_ref: string;
  outlet_code: string;
  client_request_id: string;
  consent_given: true;
  consent_method: string;
  consent_text: string;
  consent_version: string;
  consented_at_client: string;
  received_at_server: string;
  note: string | null;
  message: string;
}

export interface ConversationRecordingItem {
  id: number;
  recording_ref: string;
  consent_id: number;
  consent_ref: string;
  visit_id: number | null;
  bdm_code: string;
  outlet_code: string;
  client_request_id: string;
  mime_type: string;
  size_bytes: number;
  duration_seconds: number;
  captured_at_client: string;
  received_at_server: string;
  status: string;
  audio_available: boolean;
  audio_endpoint: string;
  audio_purged_at: string | null;
  created_at: string;
  limitation: string;
}

export interface ConversationTranscriptItem {
  recording_id: number;
  transcript: string;
  transcript_original: string;
  translation: string;
  translation_original: string;
  language: string;
  language_label: string;
  provider: string;
  provider_label: string;
  is_mock: boolean;
  is_edited: boolean;
  translation_edited: boolean;
  pii_redacted: boolean;
  created_at: string;
  updated_at: string;
  notice: string;
}

export interface ConversationInsightItem {
  id: number;
  category: ConversationInsightCategory;
  category_label: string;
  text: string;
  excerpt: string;
  topic: string | null;
  order_index: number;
}

export interface ConversationFieldSuggestionItem {
  id: number;
  field_name: FieldSuggestionField;
  field_label: string;
  suggested_value: string;
  rationale: string;
  excerpt: string;
  status: FieldSuggestionStatus;
  final_value: string | null;
  reviewed_at: string | null;
}

export interface ConversationFollowUpRecommendationItem {
  id: number;
  kind: FollowUpRecommendationKind;
  kind_label: string;
  title: string;
  detail: string;
  rationale: string;
  excerpt: string;
  suggested_action: string;
  suggested_responsible: string;
  suggested_due_date: string;
  status: FollowUpRecommendationStatus;
  final_action: string | null;
  final_responsible: string | null;
  final_due_date: string | null;
  commitment_id: number | null;
  reviewed_at: string | null;
}

export interface ConversationAnalysisItem {
  id: number;
  recording_id: number;
  provider: string;
  provider_label: string;
  is_mock: boolean;
  summary: string;
  stale: boolean;
  insights: ConversationInsightItem[];
  suggestions: ConversationFieldSuggestionItem[];
  follow_up_recommendations: ConversationFollowUpRecommendationItem[];
  created_at: string;
  updated_at: string;
  limitation: string;
}

export interface ConversationRecordingDetailResponse {
  recording: ConversationRecordingItem;
  consent: ConversationConsentResponse;
  transcript: ConversationTranscriptItem | null;
  analysis: ConversationAnalysisItem | null;
  limitations: string[];
  message: string;
  idempotent_replay: boolean;
}

export interface ConversationTranscriptUpdateRequest {
  transcript?: string;
  translation?: string;
}

export interface ConversationTranscribeResponse {
  recording: ConversationRecordingItem;
  transcript: ConversationTranscriptItem;
  message: string;
}

export interface ConversationTranscriptUpdateResponse {
  recording: ConversationRecordingItem;
  transcript: ConversationTranscriptItem;
  message: string;
}

export interface ConversationAnalyzeResponse {
  recording: ConversationRecordingItem;
  transcript: ConversationTranscriptItem;
  analysis: ConversationAnalysisItem;
  message: string;
}

export interface ConversationSuggestionReviewRequest {
  status: "accepted" | "rejected";
  final_value?: string | null;
}

export interface ConversationFollowUpRecommendationReviewRequest {
  status: "accepted" | "rejected";
  final_action?: string | null;
  final_responsible?: string | null;
  final_due_date?: string | null;
}

export interface ConversationDeleteResponse {
  deleted: boolean;
  recording_id: number;
  message: string;
}

export interface CaptureSessionRequest {
  outlet_code: string;
  client_request_id: string;
}

export interface CaptureSessionResponse {
  session_id: number;
  session_token: string;
  outlet_code: string;
  client_request_id: string;
  expires_at: string;
  limitation: string;
}

export interface EvidenceDuplicateMatch {
  evidence_id: number;
  evidence_ref: string;
  relation: "exact" | "similar";
  similarity_hamming: number | null;
  same_visit: boolean;
  outlet_code: string;
  bdm_code: string;
  visit_ref: string | null;
}

export interface VisitEvidenceItem {
  id: number;
  evidence_ref: string;
  visit_id: number | null;
  client_request_id: string;
  category: EvidenceCategory;
  category_label: string;
  outlet_code: string;
  bdm_code: string;
  captured_at_client: string;
  received_at_server: string;
  mime_type: string;
  size_bytes: number;
  width: number | null;
  height: number | null;
  sha256: string;
  phash: string | null;
  duplicate_status: DuplicateStatus;
  duplicate_of_evidence_ref: string | null;
  duplicate_similarity_hamming: number | null;
  duplicate_matches: EvidenceDuplicateMatch[];
  location_status: LocationStatus;
  latitude: number | null;
  longitude: number | null;
  accuracy_m: number | null;
  location_captured_at: string | null;
  outlet_has_coordinates: boolean;
  distance_m: number | null;
  proximity_status: ProximityStatus;
  proximity_threshold_m: number;
  proximity_note: string;
  review_flag: boolean;
  image_endpoint: string;
  limitation: string;
}

export interface EvidenceUploadResponse {
  evidence: VisitEvidenceItem;
  idempotent_replay: boolean;
  message: string;
}

export interface AcknowledgementSummaryRequest {
  outlet_code: string;
  client_request_id: string;
  outcome: WorkflowOutcome;
  outcome_note?: string | null;
  blocker?: string | null;
  order_interest?: OrderInterest | null;
  collection_discussion?: CollectionDiscussion | null;
  collection_note?: string | null;
  agreed_action?: string | null;
  responsible_person?: string | null;
  follow_up_date?: string | null;
}

export interface OtpPrepareRequest extends AcknowledgementSummaryRequest {
  resend: boolean;
}

export interface OtpVerifyRequest extends AcknowledgementSummaryRequest {
  challenge_ref: string;
  otp: string;
}

export interface OtpActionResponse {
  challenge_ref: string | null;
  status: string;
  verified: boolean;
  label: string;
  message: string;
  summary_text: string;
  contact_phone_masked: string | null;
  contact_status: string;
  expires_at: string | null;
  resend_available_at: string | null;
  attempts_remaining: number | null;
  provider: string;
  simulated: boolean;
  provider_label: string;
}

export interface SimulatedDeliveryItem {
  id: number;
  challenge_ref: string;
  outlet_code: string;
  outlet_display_name: string;
  owner_name: string;
  contact_phone_masked: string | null;
  summary_text: string;
  otp_code: string;
  created_at: string;
  expires_at: string | null;
  challenge_status: string;
  provider_label: string;
}

export interface SimulatedInboxResponse {
  notice: string;
  deliveries: SimulatedDeliveryItem[];
}

export interface EvidenceSignal {
  signal:
    | "outlet_qr"
    | "manual_confirmation"
    | "browser_location"
    | "photo_evidence"
    | "browser_proximity"
    | "owner_acknowledgement"
    | "self_reported_record";
  label: string;
  value: string;
  status: string;
  limitation: string;
}

export interface WorkflowVisitSummary {
  visit_id: number;
  visit_ref: string;
  visit_date: string;
  outlet_code: string;
  outlet_name: string;
  outlet_display_name: string;
  outlet_type: string;
  town: string | null;
  owner_name: string;
  outcome: WorkflowOutcome;
  outcome_label: string;
  outcome_note: string;
  blocker: string | null;
  order_interest: string | null;
  order_interest_label: string | null;
  collection_discussion: string | null;
  collection_discussion_label: string | null;
  collection_note: string | null;
  agreed_action: string | null;
  responsible_person: string | null;
  follow_up_date: string | null;
  follow_up: CommitmentItem | null;
  created_follow_ups: CommitmentItem[];
  completed_follow_ups: CommitmentItem[];
  evidence: EvidenceSignal[];
  limitations: string[];
  saved_message: string;
  acknowledgement_status: AcknowledgementStatus;
  acknowledgement_label: string;
  acknowledgement_note: string | null;
  acknowledgement_ref: string | null;
  photos: VisitEvidenceItem[];
  review_status: ReviewStatus;
  review_status_label: string;
  review_note: string | null;
  missing_photo_reason: string | null;
  missing_location_reason: string | null;
  conversation: ConversationRecordingDetailResponse | null;
}

export interface WorkflowVisitResponse {
  visit: AppVisitItem;
  summary: WorkflowVisitSummary;
  created_follow_ups: CommitmentItem[];
  completed_follow_ups: CommitmentItem[];
  idempotent_replay: boolean;
  message: string;
}

export interface FollowUpsResponse {
  bdm: BdmSummary;
  business_date: string;
  open: CommitmentItem[];
  due_today: CommitmentItem[];
  overdue: CommitmentItem[];
  upcoming: CommitmentItem[];
  completed: CommitmentItem[];
}

export interface CommitmentCreate {
  description: string;
  due_date: string;
}

export interface VisitCreateRequest {
  outlet_code: string;
  outcome_tag: OutcomeTag | null;
  outcome_note: string;
  commitments: CommitmentCreate[];
  completed_commitment_ids: number[];
}

export interface VisitCreateResponse {
  visit: AppVisitItem;
  created_follow_ups: CommitmentItem[];
  completed_follow_ups: CommitmentItem[];
  message: string;
}

export interface FollowUpUpdateRequest {
  action: "complete" | "reschedule";
  due_date?: string;
  completion_note?: string;
  reschedule_reason?: string;
}

export interface ImportIssueItem {
  severity: Severity;
  category: string;
  entity: string;
  entity_id: string;
  detail: string;
}

export interface SuspectedDuplicateItem {
  outlet_code: string;
  display_name: string;
  town: string | null;
  possible_duplicate_of: string;
  evidence: string[];
  assigned_bdm_code: string | null;
}

export interface UnassignedOutletItem {
  outlet_code: string;
  display_name: string;
  town_raw: string;
  town: string | null;
  territory_status: TerritoryStatus;
}

export interface DataQualityCounts {
  total_outlets: number;
  assigned_outlets: number;
  unassigned_outlets: number;
  outlets_with_recorded_billing: number;
  outlets_without_recorded_billing: number;
  suspected_duplicate_outlets: number;
  historical_visits: number;
  app_visits: number;
  billing_rows: number;
}

export interface DataQualityMissing {
  missing_outlet_names: number;
  outlets_without_usable_phone: number;
  outlets_missing_coordinates: number;
  outlets_status_unknown: number;
  outlets_credit_terms_unknown: number;
  bdms_without_usable_phone: number;
  visits_without_check_in: number;
  visits_without_duration: number;
  visits_without_purpose: number;
  visits_without_remarks: number;
}

export interface DataQualitySummary {
  business_date: string;
  latest_reporting_month: string | null;
  latest_visit_date: string | null;
  data_as_of: string | null;
  counts: DataQualityCounts;
  missing: DataQualityMissing;
  import_issue_count: number;
  issue_counts_by_category: Record<string, number>;
  issue_counts_by_severity: Record<string, number>;
  issues: ImportIssueItem[];
  suspected_duplicates: SuspectedDuplicateItem[];
  unassigned_outlets: UnassignedOutletItem[];
  unassigned_town_note: string;
}

export interface TerritoryManagerRow {
  bdm_code: string;
  name: string;
  territory: string | null;
  territory_raw: string;
  territory_outlets: number;
  historical_visits_imported: number;
  app_visits_recorded: number;
  open_follow_ups: number;
  overdue_follow_ups: number;
}

export interface ManagerFilters {
  bdm_code?: string;
  territory?: string;
  outlet_code?: string;
  date_from?: string;
  date_to?: string;
  outcome?: WorkflowOutcome;
  acknowledgement_status?: AcknowledgementStatus;
  review_status?: ReviewStatus;
}

export interface ManagerAppliedFilters {
  bdm_code: string | null;
  territory: string | null;
  outlet_code: string | null;
  date_from: string | null;
  date_to: string | null;
  outcome: WorkflowOutcome | null;
  acknowledgement_status: AcknowledgementStatus | null;
  review_status: ReviewStatus | null;
}

export interface ManagerOutletOption {
  outlet_code: string;
  display_name: string;
  town: string | null;
}

export interface ManagerOutcomeCount {
  outcome: string;
  label: string;
  count: number;
  share_pct: number | null;
}

export interface ManagerVisitItem {
  visit_id: number;
  visit_ref: string;
  visit_date: string;
  created_at: string;
  bdm_code: string;
  bdm_name: string;
  territory: string | null;
  outlet_code: string;
  outlet_name: string;
  outlet_display_name: string;
  town: string | null;
  outcome: WorkflowOutcome | null;
  outcome_label: string;
  outcome_note: string;
  blocker: string | null;
  order_interest_label: string | null;
  collection_discussion_label: string | null;
  collection_note: string | null;
  agreed_action: string | null;
  responsible_person: string | null;
  follow_up_date: string | null;
  evidence: EvidenceSignal[];
  follow_ups: CommitmentItem[];
  photo_count: number;
  has_photo_evidence: boolean;
  has_location_evidence: boolean;
  acknowledgement_status: AcknowledgementStatus;
  acknowledgement_label: string;
  acknowledgement_note: string | null;
  duplicate_photo_warning: boolean;
  location_discrepancy: boolean;
  requires_review: boolean;
  review_status: ReviewStatus;
  review_status_label: string;
  review_note: string | null;
  reviewed_at: string | null;
  photos: VisitEvidenceItem[];
  missing_photo_reason: string | null;
  missing_location_reason: string | null;
  conversation: ConversationRecordingDetailResponse | null;
  source_label: string;
  record_type: "structured_demo_visit";
}

export interface ManagerReviewUpdateRequest {
  review_status: "reviewed_ok" | "reviewed_concern";
  review_note: string;
}

export interface ManagerReviewResponse {
  visit_id: number;
  visit_ref: string;
  review_status: ReviewStatus;
  review_status_label: string;
  review_note: string;
  reviewed_at: string;
  message: string;
}

export interface ManagerAttentionOutlet {
  outlet_code: string;
  outlet_name: string;
  outlet_display_name: string;
  town: string | null;
  bdm_code: string;
  bdm_name: string;
  territory: string | null;
  open_commitments: number;
  overdue_commitments: number;
  due_today_commitments: number;
  earliest_due_date: string;
}

export interface ManagerConversationSummary {
  conversations_recorded: number;
  visits_with_consent: number;
  transcripts_available: number;
  analyzed_conversations: number;
  total_insights: number;
  accepted_field_suggestions: number;
  pending_field_suggestions: number;
  rejected_field_suggestions: number;
  accepted_follow_up_recommendations: number;
  pending_follow_up_recommendations: number;
  rejected_follow_up_recommendations: number;
  conversation_open_follow_ups: number;
  conversation_completed_follow_ups: number;
  audio_purged_count: number;
  disclosure: string;
}

export interface ManagerInsightCategoryCount {
  category: string;
  label: string;
  count: number;
  outlets_count: number;
  bdms_count: number;
}

export interface ManagerProductDemand {
  product: string;
  mentions: number;
  outlets_count: number;
  bdms_count: number;
}

export interface ManagerRecurringIssue {
  issue_key: string;
  label: string;
  count: number;
  outlets_count: number;
  bdms_count: number;
  example_excerpts: string[];
}

export interface ManagerBdmConversationRow {
  bdm_code: string;
  bdm_name: string;
  territory: string | null;
  conversations: number;
  transcribed: number;
  analyzed: number;
  insights: number;
  accepted_field_suggestions: number;
  accepted_follow_up_recommendations: number;
  open_follow_ups: number;
  completed_follow_ups: number;
}

export interface ManagerOutletConversationRow {
  outlet_code: string;
  outlet_name: string;
  outlet_display_name: string;
  town: string | null;
  bdm_code: string;
  bdm_name: string;
  territory: string | null;
  conversations: number;
  insights: number;
  opportunities: number;
  pricing_objections: number;
  stock_concerns: number;
  product_enquiries: number;
  competitor_mentions: number;
  payment_discussions: number;
  accepted_follow_ups: number;
  open_follow_ups: number;
}

export interface ManagerConversationItem {
  visit_id: number;
  visit_ref: string;
  visit_date: string;
  bdm_code: string;
  bdm_name: string;
  territory: string | null;
  outlet_code: string;
  outlet_name: string;
  outlet_display_name: string;
  town: string | null;
  outcome_label: string;
  agreed_action: string | null;
  responsible_person: string | null;
  follow_up_date: string | null;
  follow_ups: CommitmentItem[];
  conversation: ConversationRecordingDetailResponse;
  record_note: string;
}

export interface ManagerSummaryResponse {
  business_date: string;
  latest_reporting_month: string | null;
  latest_visit_date: string | null;
  data_as_of: string | null;
  demo_auth_notice: string;
  territories: TerritoryManagerRow[];
  data_quality: DataQualitySummary;
  applied_filters: ManagerAppliedFilters;
  available_territories: string[];
  filter_note: string;
  structured_visit_note: string;
  attention_definition: string;
  structured_visits_recorded: number;
  structured_visits_returned: number;
  structured_visits_truncated: boolean;
  structured_visits_by_outcome: ManagerOutcomeCount[];
  structured_visits: ManagerVisitItem[];
  historical_visits_imported_in_scope: number;
  open_commitments: CommitmentItem[];
  overdue_commitments: CommitmentItem[];
  outlets_needing_attention: ManagerAttentionOutlet[];
  outlet_options: ManagerOutletOption[];
  structured_visits_with_photo: number;
  structured_visits_with_location: number;
  structured_visits_simulated_acknowledged: number;
  structured_visits_owner_acknowledged: number;
  structured_visits_pending_acknowledgement: number;
  structured_visits_duplicate_photo_warning: number;
  structured_visits_location_discrepancy: number;
  structured_visits_requiring_review: number;
  conversation_summary: ManagerConversationSummary;
  conversation_insight_categories: ManagerInsightCategoryCount[];
  conversation_product_demands: ManagerProductDemand[];
  recurring_distributor_issues: ManagerRecurringIssue[];
  conversation_by_bdm: ManagerBdmConversationRow[];
  conversation_by_outlet: ManagerOutletConversationRow[];
  conversations: ManagerConversationItem[];
  conversations_truncated: boolean;
  conversation_note: string;
}

export interface HealthResponse {
  status: "ok";
  database: "ready";
  dataset_hash: string | null;
  latest_reporting_month: string | null;
}
