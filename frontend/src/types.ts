// TypeScript mirrors of backend/app/contracts.py (Pydantic v2 response models).
export type PhoneStatus = "valid" | "missing" | "placeholder" | "invalid";
export type Severity = "error" | "warning" | "info";
export type OutcomeTag =
  | "order_placed"
  | "follow_up_needed"
  | "no_order"
  | "owner_unavailable"
  | "other";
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
}

export interface CommitmentItem {
  id: number;
  commitment_ref: string;
  outlet_code: string;
  outlet_name: string;
  outlet_display_name: string;
  bdm_code: string;
  description: string;
  due_date: string;
  status: "open" | "done";
  due_state: DueState;
  days_until_due: number | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  completion_note: string | null;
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
}

export interface FollowUpsResponse {
  bdm: BdmSummary;
  business_date: string;
  open: CommitmentItem[];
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

export interface ManagerSummaryResponse {
  business_date: string;
  latest_reporting_month: string | null;
  latest_visit_date: string | null;
  data_as_of: string | null;
  demo_auth_notice: string;
  territories: TerritoryManagerRow[];
  data_quality: DataQualitySummary;
}

export interface HealthResponse {
  status: "ok";
  database: "ready";
  dataset_hash: string | null;
  latest_reporting_month: string | null;
}
