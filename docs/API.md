# API reference

Base URL in Docker Compose: `http://localhost:8080/api` (nginx proxies `/api/*` to the private `api:8000` service). In local dev: `http://localhost:8000/api`.

- Typed response/request models: `backend/app/contracts.py` (mirrored in `frontend/src/types.ts`).
- Interactive OpenAPI docs: `/api/docs` · OpenAPI JSON: `/api/openapi.json`.
- All request and response bodies are JSON. Errors use `{"detail": ...}`; FastAPI validation errors use a `detail` array.

## Demo authentication header

Scoped endpoints require:

```
X-Demo-BDM: BDM008
```

It must be one of the 12 imported BDM codes. Missing or unknown identity → `401` with a message explaining that this is demo authentication only. **This is not production access control.** `GET /api/bootstrap`, `/api/health`, `/api/manager/summary` and `/api/data-quality` are shared and unscoped.

## Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/health` | none | Liveness/readiness: database ready, dataset hash, latest reporting month. |
| `GET` | `/api/bootstrap` | none | App bootstrap: demo/data notices, derived dates, 12 BDM summaries, outcome tag options, dataset counts. |
| `GET` | `/api/outlets` | `X-Demo-BDM` | Territory-scoped (or linked-inclusive) outlet queue with priority reasons. |
| `GET` | `/api/outlets/{outlet_code}` | `X-Demo-BDM` | Outlet brief if the outlet is in the selected BDM's scope, including central workflow context. |
| `GET` | `/api/outlets/{outlet_code}/workflow` | `X-Demo-BDM` | Central field-workflow configuration/context for an accessible outlet (QR payload, outcomes, prompts, options). |
| `POST` | `/api/workflow/validate-qr` | `X-Demo-BDM` | Validate a scanned/entered outlet QR payload against the selected outlet. |
| `POST` | `/api/visits/workflow` | `X-Demo-BDM` | Save a guided workflow visit + optional follow-up transactionally, idempotently by `client_request_id`. |
| `GET` | `/api/visits/{visit_id}` | `X-Demo-BDM` | Read-only detail for a structured demo visit owned by the selected BDM, with the same summary/evidence shape. |
| `GET` | `/api/my-day` | `X-Demo-BDM` | My Day workspace: period context, rule info, saved plan, active suggestions, dismissed suggestions and accessible outlet picker. |
| `PUT` | `/api/my-day/rules` | `X-Demo-BDM` | Save the selected BDM's rule thresholds and return the recalculated My Day response. |
| `POST` | `/api/my-day/plan` | `X-Demo-BDM` | Add one accessible outlet to today's plan (idempotent). |
| `PUT` | `/api/my-day/plan/order` | `X-Demo-BDM` | Persist a new order for all currently planned outlets. |
| `DELETE` | `/api/my-day/plan/{outlet_code}` | `X-Demo-BDM` | Remove an outlet from today's plan and renumber positions. |
| `POST` | `/api/my-day/suggestions/{outlet_code}/dismiss` | `X-Demo-BDM` | Dismiss an active suggestion (BDM override) with an optional note. |
| `DELETE` | `/api/my-day/suggestions/{outlet_code}/dismiss` | `X-Demo-BDM` | Restore a previously dismissed suggestion. |
| `GET` | `/api/follow-ups` | `X-Demo-BDM` | Grouped overdue, due-today, upcoming, open and 25 most recently completed follow-ups for the selected BDM. |
| `POST` | `/api/visits` | `X-Demo-BDM` | Legacy simple demo visit endpoint, optionally creating and/or resolving follow-ups in one transaction (the UI uses the guided workflow endpoint). |
| `PATCH` | `/api/follow-ups/{id}` | `X-Demo-BDM` | Complete (required short outcome) or reschedule (required new date + reason) one of the selected BDM's open follow-ups. |
| `GET` | `/api/data-quality` | none | Shared data-quality summary: counts, missing fields, unassigned outlets, suspected duplicates, latest import issues. |
| `GET` | `/api/manager/summary` | none | Shared read-only manager view: filterable field activity (structured visits/outcomes/evidence, open/overdue commitments, attention outlets), per-territory totals and the full data-quality summary. Optional query params `bdm_code`, `territory`, `date_from`, `date_to`. |

### `GET /api/outlets`

Query parameters:

| Param | Values | Default | Notes |
| --- | --- | --- | --- |
| `scope` | `territory` \| `all` | `territory` | `all` adds outlets outside the territory where this BDM has imported visits, demo visits or follow-ups. |
| `filter` | `all` \| `follow_ups` \| `billing_signals` \| `visit_gap` \| `duplicates` | `all` | Matches priority reason codes / duplicate flag. Filtering does not change scores or thresholds. |
| `q` | string ≤ 100 chars | — | Case-insensitive substring search over code, name, town, raw town, owner, type. |

Response (`QueueResponse`): `bdm`, `business_date`, `latest_reporting_month`, `scope`, `total_in_scope`, `returned_count`, `cross_territory_count`, and `outlets[]` with:

- identity/display fields and raw + normalized master values (`town`, `town_raw`, `status`, `status_raw`, `phone`, `phone_status`, `territory_status`, `scope_basis`),
- `possible_duplicate_of` + `duplicate_evidence[]`,
- `recorded_billing` summary (`has_recorded_billing`, month count, totals, latest month/units/value; totals are `null` when no rows exist),
- `last_recorded_visit_date`, `last_visit_source` (`historical_import` | `demo_app`), per-source last dates,
- `open_follow_ups`, `overdue_follow_ups`,
- `priority_score` and `priority_reasons[]` (`code`, `label`, `detail`, `points`).

Errors: `401` missing/unknown demo BDM, `422` invalid query value.

### `GET /api/outlets/{outlet_code}`

Response (`OutletBriefResponse`):

- `outlet`: full master profile (raw and normalized values, flags, coordinates, territory status), `bdm` and `access_basis` (`territory` | `previously_visited` | `commitment_or_demo_visit`), `business_date`, `latest_reporting_month`.
- `reporting_months[]`, `reporting_period_label`, `data_as_of`, `business_date_notice`: separate the dataset billing reporting period (latest six supplied months, e.g. `2026-02` … `2026-07`) from the demo business date / planning clock (`2026-08-01`).
- `billing`: `latest_reporting_month`, `months[]` covering every supplied month with `state` = `recorded` | `explicit_zero` | `no_recorded_billing` (units/value `null` when no row), counts, totals, notice.
- `unit_comparison`: month-over-month recorded units for the latest two supplied reporting months: `earlier_month`, `later_month`, `earlier_units`, `later_units`, `unit_change`, `change_pct`, `decline_pct`, `state` (`decline` | `increase` | `flat` | `not_comparable_missing_month` | `not_comparable_zero_baseline`), `headline`, `explanation`. For example OA0008 reports June 2026 51 units → July 2026 33 units, `decline_pct = 35.3`, state `decline`. Percentages are `null` when either row is missing or the earlier units are zero.
- `latest_recorded_visit`: latest by recorded visit date across imported and demo records — `record_type` (`historical_import` | `demo_app`), `source_label`, `visit_ref`, `visit_date`, `self_reported: true`, `verified: false`, optional `check_in`, `duration_minutes`, `purpose`, `remarks`, and a note. Null when no visit is recorded.
- `open_commitments_from_new_visits[]`: open follow-up commitments created from new demo app visits, shown separately from imported historical visits. Uses `CommitmentItem`.
- `suggestion_context`: current My Day rule evaluation for this outlet — `is_suggested`, `in_plan`, `dismissed`, `priority_score`, `is_reactivation`, `reasons[]` (`SuggestionReason`), and a plain-language `summary`. `is_suggested` reflects whether any rule currently triggers, independent of plan/dismissal state; `in_plan` and `dismissed` explain how My Day currently treats it.
- `commitments[]`: follow-ups for this BDM at this outlet (open first, then completed).
- `historical_visits[]`: imported visits (`source = historical_import`, `verified = false`, `record_note`), newest first.
- `app_visits[]`: demo app visits (`source = demo_app`), newest first.
- `possible_duplicates[]`: related flagged outlets with evidence.
- `quality_flags[]`: per-outlet data-quality warnings.
- `conversation_context[]`: deterministic, data-grounded prompt lines.
- `workflow`: central workflow context (`WorkflowContext`, same shape as `GET /api/outlets/{outlet_code}/workflow`), populated for every accessible brief. Includes `qr_payload` (`VC1|OUTLET|<outlet_code>`), `qr_payload_format`, `qr_label_title`, `qr_label_note`, `manual_confirmation_note`, `conversation_template_id` (`proposed-field-visit-v1`), `conversation_template_name`, `conversation_template_notice`, `prompts[]` (at most five: `id`, `kind`, `label`, `text`, `basis`, tailored by normalized outlet type and available billing facts), `outcomes[]` (`value`, `label`, `description`, `requires_conversation`), `order_interest_options[]`, `collection_discussion_options[]`, `evidence_limitations[]`, `suggested_follow_up_date` (business date + 2 days).
- `app_visits[]` items saved via the workflow also include optional `workflow_outcome`, `workflow_outcome_label`, `blocker`, `agreed_action`, `responsible_person`, `follow_up_date`; `CommitmentItem` includes optional `responsible_person`.

Errors: `401` missing/unknown demo BDM; `404` outlet missing or outside the selected BDM's scope (the two cases are not distinguished in the status code; the message distinguishes them).

### `GET /api/outlets/{outlet_code}/workflow`

Returns the central field-workflow context (`WorkflowContext`) for the selected outlet without loading the rest of the brief. All values come from `backend/app/workflow_config.py` plus stored outlet/billing facts; the template is **proposed demo configuration, not supplied business policy**. Prompts are deterministic, ≤5, tailored by normalized outlet type (`General Trade`, `Mobile Specialist`, `Premium Reseller`, `Multi-Yard`, with a fallback) and mention only available billing facts (missing months described as “no recorded billing”, never zero).

Errors: `401` missing/unknown demo BDM; `404` unknown outlet or outside the selected BDM's scope.

### `POST /api/workflow/validate-qr`

Request body (`QrValidateRequest`):

```json
{
  "outlet_code": "OA0008",
  "qr_payload": "VC1|OUTLET|OA0008"
}
```

Validates that the payload matches the format `VC1|OUTLET|<outlet_code>`, names an existing outlet in the dataset, and matches the selected outlet. Whitespace around the payload/code is stripped. Returns `200` (`QrValidateResponse`):

```json
{
  "valid": true,
  "outlet_code": "OA0008",
  "qr_payload": "VC1|OUTLET|OA0008",
  "message": "Outlet label matched OA0008. Static QR/label matching only confirms the label used; it is not proof of a conversation or physical presence.",
  "limitation": "Static outlet QR/label matching is a supporting signal only. It is not proof that a conversation occurred or that the BDM was physically present."
}
```

Errors: `401`; `404` unknown outlet/outside scope; `422` domain validation with `detail`:
- `Unrecognized QR payload. Expected a Visit Companion outlet label in the form VC1|OUTLET|<outlet_code>.`
- `Unknown outlet QR label: outlet <code> does not exist in the dataset.`
- `QR mismatch: this label belongs to outlet <other_code> (<name>), but the selected outlet is <outlet_code>. ...`

Validation only confirms the label used; static QR/no-camera payloads are not evidence of presence or a conversation.

### `POST /api/visits/workflow`

Saves a guided visit and optionally creates one follow-up and/or resolves existing open follow-ups in one SQLite transaction.

Request body (`WorkflowVisitCreateRequest`):

```json
{
  "outlet_code": "OA0008",
  "client_request_id": "wf-0b6f1c0e-6d38-4f4b-9f7e-9e6a3f2c8f10",
  "outcome": "conversation_completed",
  "confirmation": {
    "method": "qr",
    "qr_payload": "VC1|OUTLET|OA0008",
    "qr_source": "camera_scan"
  },
  "location_status": "captured",
  "location": {
    "latitude": 11.0168,
    "longitude": 76.9558,
    "accuracy_m": 18.5,
    "captured_at": "2026-08-01T09:15:00.000Z"
  },
  "outcome_note": "Owner reviewed June–July units and asked for a demo unit.",
  "blocker": "Display stock is low before festival week.",
  "order_interest": "interested",
  "collection_discussion": "discussed_follow_up_needed",
  "collection_note": "Owner will review terms; not verified payment.",
  "agreed_action": "Share demo unit and price list on WhatsApp",
  "responsible_person": "BDM012",
  "follow_up_date": "2026-08-05",
  "completed_commitment_ids": []
}
```

Fields and rules:

- `outlet_code`: accessible outlet for this BDM.
- `client_request_id`: 8–100 chars, stable across retries of the same draft. Unique per `(bdm_code, client_request_id)`.
- `outcome`: `conversation_completed` | `owner_unavailable` | `shop_closed` | `visit_not_completed`.
- `confirmation` (`OutletConfirmation`):
  - `method = "qr"`: `qr_payload` required (validated against the outlet as above); optional `qr_source` = `camera_scan` | `demo_alternative` | `manual_entry`; `manual_reason` must be omitted/null.
  - `method = "manual"`: non-blank `manual_reason` required (whitespace collapsed, ≤300 chars); `qr_payload` and `qr_source` must be omitted/null.
- `location_status`: `not_requested` (default) | `captured` | `denied` | `unavailable`. `location` (lat/lng ranges, non-negative `accuracy_m`, ISO-8601 `captured_at`) is required **only** when `captured` and rejected otherwise. Denied/unavailable never blocks saving; no coordinates are stored in those cases.
- `conversation_completed` requires non-blank `outcome_note` (≤1000), `blocker` (≤300), `order_interest`, `collection_discussion`, `agreed_action` (≤300), `responsible_person` (≤120) and `follow_up_date`. `order_interest` = `interested` | `needs_follow_up` | `not_interested` | `not_discussed`; `collection_discussion` = `not_discussed` | `discussed_no_commitment` | `discussed_follow_up_needed`; optional `collection_note` ≤500.
- Unsuccessful outcomes accept only optional `outcome_note` (and an optional complete follow-up triplet); sending `order_interest`, `collection_discussion` or `collection_note` is rejected (`422`). Conversation answers are never required for unsuccessful visits.
- Follow-up fields `agreed_action`, `responsible_person` and `follow_up_date` must be supplied together; `follow_up_date` must be on/after the demo business date.
- `completed_commitment_ids` (≤50): each must exist, belong to the same BDM and outlet, and still be open.

Behavior:

- New save returns `201` (`WorkflowVisitResponse`): `visit` (`AppVisitItem`, `visit_date` = demo business date), `summary` (`WorkflowVisitSummary`), `created_follow_ups[]`, `completed_follow_ups[]`, `idempotent_replay: false`, `message`.
- `summary` includes `visit_ref`, outlet identity/type/town/owner, `outcome`/`outcome_label`, `outcome_note`, `blocker`, `order_interest(_label)`, `collection_discussion(_label)`, `collection_note`, `agreed_action`, `responsible_person`, `follow_up_date`, `follow_up`, `created_follow_ups`, `completed_follow_ups`, `evidence[]` (separate signals `outlet_qr` or `manual_confirmation`, `browser_location`, `self_reported_record`, each with `label`, `value`, `status`, `limitation`) and `limitations[]`.
- Orders interest and collection discussion are self-reported: no fulfilled order, verified payment, outstanding balance or receivables amount is created.
- **Idempotent replay:** a later request with the same BDM + `client_request_id` and same outlet returns the original visit+summary with `200`, `idempotent_replay: true`, and does not create another visit/follow-up. Reusing the id for a different outlet returns `422`. This guards double-taps/retries and responses lost after commit. The frontend also blocks concurrent in-flight clicks and keeps the same id on retry.

Errors: `401`; `404` unknown/outside-scope outlet; `422` invalid QR/mismatch, follow-up date before business date, incomplete conversation fields, conversation fields sent for unsuccessful outcome, partial follow-up triplet, invalid location pairing, invalid/missing commitment, `client_request_id` reused for another outlet, or schema validation failure.

### `GET /api/my-day`

Returns the My Day planning workspace for the selected BDM. No query parameters.

Response (`MyDayResponse`):

- `bdm`, `business_date`, `business_date_notice`, `latest_reporting_month`, `reporting_months[]`, `reporting_period_label`, `data_as_of`: who/where and the separate demo planning clock vs dataset reporting period.
- `planning_notice`: explicit statement that suggestions are deterministic rules (not machine learning) and that absence of billing rows is not zero.
- `rule_info`: `settings` (current thresholds), `defaults`, `recent_months_effective`, `recent_window_months[]`, `prior_window_months[]`, `definitions[]` (`code`, `label`, `category`, `summary`, `effective_rule`, `points`, `data_note`) and `settings_note` (“not machine learning”).
- `counts`: `territory_outlets`, `accessible_outlets`, `linked_outlets`, `planned_count`, `suggestion_count`, `reactivation_suggestion_count`, `follow_up_suggestion_count`, `dismissed_count`, `due_follow_up_count` (open overdue + due today), `overdue_follow_up_count` (subset overdue).
- `due_follow_ups[]` (`CommitmentItem`): open commitments due on or before the demo business date (overdue first, then due today), for the My Day "Follow-up actions due" section.
- `plan[]` (`PlanItem`): ordered by `position`; each has `position`, `plan_date`, `source` (`suggested` | `manual`), `added_at`, `updated_at`, `outlet` (`OutletPickerItem`), `priority_score`, `is_reactivation`, and current `reasons[]` recalculated under current settings.
- `suggestions[]` (`OutletSuggestion`): active suggestions not already in the plan or dismissed. Sorted reactivation first, then descending `priority_score`, then outlet code. Each has `outlet`, `priority_score`, `is_reactivation`, `has_follow_up`, `reasons[]` (`rule_code`, `rule_label`, `category` = `follow_up` | `reactivation`, `explanation`, `supporting_values[]` of `label`/`value`, `points`).
- `dismissed_suggestions[]`: suggestions currently dismissed by this BDM (most recently dismissed first) with `dismissed_at` and optional `dismiss_note`.
- `available_outlets[]` (`OutletPickerItem`): all outlets in the BDM's accessible scope, for manual plan adds. Items include outlet identity, normalized/raw town and status, phone, master status, `scope_basis`, recorded billing summary, last recorded visit and open follow-up counts.

Rule settings defaults and limits: `follow_up_window_days` 7 (0–60), `recent_months` 3 (1–6), `decline_threshold_pct` 25 (1–100), `visit_gap_days` 30 (1–365), `valuable_top_pct` 25 (1–100). Settings, plan items and dismissals are persisted per BDM in SQLite and survive restarts and forced CSV re-imports.

Errors: `401` missing/unknown demo BDM.

### `PUT /api/my-day/rules`

Request body (`RuleSettingsUpdate`): all five settings are required integers within the ranges above:

```json
{
  "follow_up_window_days": 7,
  "recent_months": 3,
  "decline_threshold_pct": 25,
  "visit_gap_days": 30,
  "valuable_top_pct": 25
}
```

Saves settings for the selected BDM, recalculates suggestions and returns the full `MyDayResponse`. Existing plan items and dismissals are unchanged.

Errors: `401`; `422` missing/out-of-range value.

### `POST /api/my-day/plan`

Request body: `{"outlet_code": "OA0008"}`.

Adds an accessible outlet to the plan for the current demo business date at the end of the plan. `source` is `suggested` if the outlet has an active rule reason at add time, otherwise `manual`. Adding an outlet already in the plan is idempotent. Returns the full `MyDayResponse`.

Errors: `401`; `404` outlet not found or outside the selected BDM's accessible scope; `422` blank/missing outlet code.

### `PUT /api/my-day/plan/order`

Request body: `{"outlet_codes": ["OA0042", "OA0008"]}` (≤200 items).

The list must contain every currently planned outlet exactly once (any order). Persists new positions (0-based) and returns the full `MyDayResponse`.

Errors: `401`; `422` duplicate, missing or unknown outlet in the list.

### `DELETE /api/my-day/plan/{outlet_code}`

Removes the outlet from today's plan if present (no-op success when not planned) and renumbers remaining positions. Returns the full `MyDayResponse`. Removing a plan item does not dismiss the outlet; if it still has an active rule it reappears under `suggestions` (unless dismissed).

Errors: `401`; `404` outlet outside the selected BDM's accessible scope.

### `POST /api/my-day/suggestions/{outlet_code}/dismiss`

Request body: `{"note": "Not today"}` — `note` is optional (≤300 chars, whitespace collapsed; `null`/blank treated as no note).

Records a BDM override dismissal for this BDM + outlet. The outlet must currently trigger at least one active rule; it then moves from `suggestions` (or `dismissed_suggestions` if already dismissed, updating note/time) and is hidden from active suggestions. Returns the full `MyDayResponse`. `dismissed_at` is a system-clock audit timestamp.

Errors: `401`; `404` outlet outside scope; `422` outlet has no active suggestion under current rules or note too long.

### `DELETE /api/my-day/suggestions/{outlet_code}/dismiss`

Removes the BDM's dismissal for the outlet (no-op success when not dismissed). If the outlet still triggers a rule and is not in the plan it reappears in `suggestions`. Returns the full `MyDayResponse`.

Errors: `401`; `404` outlet outside the selected BDM's accessible scope.

### `GET /api/follow-ups`

Response (`FollowUpsResponse`): `bdm`, `business_date`, grouped lists `overdue[]` (open due before business date), `due_today[]` (open due on business date), `upcoming[]` (open due after business date), `open[]` (all open sorted by due date then id), and `completed[]` up to the 25 most recently completed. Each `CommitmentItem` has `id`, `commitment_ref` (`FU-00001`), outlet code/name/display name, optional `bdm_name`/`territory`, `description`, `due_date`, `status` (`open` | `done`), `due_state` (`overdue` | `due_today` | `upcoming` | `completed`), `days_until_due`, timestamps, optional `responsible_person`, completion fields (`completion_note`, `completed_at`), reschedule audit fields (`previous_due_date`, `reschedule_reason`, `rescheduled_at`) and optional originating structured visit `source_visit_id`/`source_visit_ref`.

Errors: `401`.

### `POST /api/visits`

Request body (`VisitCreateRequest`):

```json
{
  "outlet_code": "OA0014",
  "outcome_tag": "follow_up_needed",
  "outcome_note": "Owner asked for a price list next week.",
  "commitments": [
    { "description": "Share price list on WhatsApp", "due_date": "2026-08-05" }
  ],
  "completed_commitment_ids": [1]
}
```

- `outcome_tag` is optional: `order_placed` | `follow_up_needed` | `no_order` | `owner_unavailable` | `other`.
- `outcome_note` required, non-blank after whitespace collapse, ≤ 1000 chars.
- `commitments` optional (≤ 10); each description non-blank ≤ 300 chars and `due_date` ≥ demo business date.
- `completed_commitment_ids` optional (≤ 50); every id must exist, belong to the selected BDM and the same outlet, and still be open.
- The visit is saved with `visit_date = business_date` and a generated `visit_ref` (`APP-00001`). Creation, new commitments and resolutions run in one transaction.

Response `201` (`VisitCreateResponse`): `visit`, `created_follow_ups[]`, `completed_follow_ups[]`, `message`.

Errors: `401`; `404` outlet not found / outside demo scope; `422` blank note, past due date, commitment belonging to another BDM/outlet, already completed commitment, or Pydantic validation failure.

### `PATCH /api/follow-ups/{id}`

Complete:

```json
{ "action": "complete", "completion_note": "Price list shared" }
```

- `completion_note` is **required** (non-blank after trimming, ≤ 500 chars) and stored as the self-reported outcome of the action.
- Sets `status = done`, `completed_at`, `updated_at`. Completing an already completed follow-up returns it unchanged (idempotent); the original outcome is kept.
- Reschedule fields sent with `complete` are rejected (`422`).

Reschedule:

```json
{
  "action": "reschedule",
  "due_date": "2026-08-10",
  "reschedule_reason": "Owner asked to move the visit to Monday"
}
```

- `due_date` is required, must be ≥ demo business date and must differ from the current due date; only open follow-ups can be rescheduled.
- `reschedule_reason` is required (non-blank, ≤ 500 chars). The previous due date is stored in `previous_due_date`, the reason in `reschedule_reason`, and the system-clock audit timestamp in `rescheduled_at`.
- Completion fields sent with `reschedule` are rejected (`422`).

Response `200` (`CommitmentItem`).

Errors: `401`; `404` not found for this BDM; `422` missing/blank completion outcome or reschedule reason, missing or unchanged date, date before business date, cross-action fields, rescheduling a completed follow-up, or validation failure.

### `GET /api/manager/summary` and `GET /api/data-quality`

No authentication; shared unscoped read-only demo views with explicit notices (not production access control).

`GET /api/manager/summary` optional query parameters: `bdm_code` (must match an imported BDM code), `territory` (case-insensitive match against a normalized BDM territory), `date_from` and `date_to` (ISO dates, `date_from <= date_to`). Unknown BDM/territory or a reversed date range returns `422` with a clear message. The date range applies to structured and imported visit dates and to follow-up due dates; with no dates filter all dates are included.

- Manager response: `business_date`, `latest_reporting_month`, `latest_visit_date`, `data_as_of`, `demo_auth_notice`, `territories[]` (`bdm_code`, `name`, `territory`, `territory_raw`, `territory_outlets`, `historical_visits_imported`, `app_visits_recorded`, `open_follow_ups`, `overdue_follow_ups`), `data_quality`, `applied_filters` (`bdm_code`, `territory`, `date_from`, `date_to`), `available_territories[]`, and definition strings `filter_note`, `structured_visit_note`, `attention_definition`.
- Field activity fields: `structured_visits_recorded` (count in filter), `structured_visits_returned`, `structured_visits_truncated` (lists are capped at 200 most recent; total is not truncated), `structured_visits_by_outcome[]` (`outcome`, `label`, `count`, `share_pct` over `structured_visits_recorded`; `null` when denominator is 0), `structured_visits[]` (`ManagerVisitItem`: visit/outlet/BDM/territory identity, outcome + label, note, blocker, order interest label, collection discussion label/note, agreed action, responsible person, follow-up date, `evidence[]` with separate signals/limitations, `follow_ups[]`, `source_label`, `record_type = "structured_demo_visit"`), `historical_visits_imported_in_scope` (imported self-reported rows counted separately, never added to structured totals), `open_commitments[]` (all open commitments with due date in filter, including overdue), `overdue_commitments[]` (subset due before business date), and `outlets_needing_attention[]` (`outlet_code`, names, town, BDM/territory, `open_commitments`, `overdue_commitments`, `due_today_commitments`, `earliest_due_date`; outlets with ≥1 open commitment overdue or due today in filter).
- Structured visits are only records saved through this demo app's guided workflow. They are self-reported ("visit recorded" ≠ "visit verified"). Earlier legacy demo visits with no workflow outcome are reported separately as `legacy_no_workflow_outcome` rather than dropped or forced into a workflow outcome. No leaderboard, trust score, fraud accusation, revenue attribution or AI advice is computed.
- Data-quality response: derived dates, `counts`, `missing` counts, `import_issue_count`, counts by category/severity, latest import run's `issues[]` (max 200 returned), all `suspected_duplicates[]`, `unassigned_outlets[]` and `unassigned_town_note`.

### `GET /api/visits/{visit_id}`

Returns a structured demo visit record for the selected `X-Demo-BDM`, using the same `WorkflowVisitResponse` summary/evidence shape as the workflow save response (with `summary` including outcome, blocker, order interest, collection discussion, agreed action, responsible person, follow-up date, separately labelled evidence signals and limitations, and `created_follow_ups`). Only the BDM who owns the visit can read it; visits owned by another BDM or unknown ids return `404`. Missing/unknown `X-Demo-BDM` returns `401`.

## Notable status codes

| Code | Meaning in this API |
| --- | --- |
| `200` / `201` | Success / created visit (workflow replay returns `200` with `idempotent_replay: true`; new workflow save returns `201`) |
| `401` | Missing or unknown `X-Demo-BDM` header on a scoped endpoint (demo auth notice in `detail`) |
| `404` | Outlet outside the selected BDM's demo scope, follow-up/visit not owned by the selected BDM, or unknown code/id |
| `422` | Domain rule violation (past/unchanged due date, missing/blank completion outcome or reschedule reason, cross-action fields, wrong outlet/BDM for a commitment, already-completed commitment, blank text, invalid plan order, dismissing an outlet with no active suggestion, out-of-range rule settings, invalid/mismatched/unknown QR label, incomplete workflow conversation fields, conversation fields on an unsuccessful outcome, partial follow-up triplet, location-field pairing, id reused for another outlet, unknown manager filter or reversed date range) or request schema validation |
| `500` | Unexpected local database error (logged server-side; generic message returned) |
