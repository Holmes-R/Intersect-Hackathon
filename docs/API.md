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
| `GET` | `/api/outlets/{outlet_code}` | `X-Demo-BDM` | Outlet brief if the outlet is in the selected BDM's scope. |
| `GET` | `/api/follow-ups` | `X-Demo-BDM` | Open and recently completed follow-ups for the selected BDM. |
| `POST` | `/api/visits` | `X-Demo-BDM` | Record a demo visit, optionally creating and/or resolving follow-ups in one transaction. |
| `PATCH` | `/api/follow-ups/{id}` | `X-Demo-BDM` | Complete or reschedule one of the selected BDM's follow-ups. |
| `GET` | `/api/data-quality` | none | Shared data-quality summary: counts, missing fields, unassigned outlets, suspected duplicates, latest import issues. |
| `GET` | `/api/manager/summary` | none | Shared manager view: per-territory totals plus the full data-quality summary. |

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
- `billing`: `latest_reporting_month`, `months[]` covering every supplied month with `state` = `recorded` | `explicit_zero` | `no_recorded_billing` (units/value `null` when no row), counts, totals, notice.
- `commitments[]`: follow-ups for this BDM at this outlet (open first, then completed).
- `historical_visits[]`: imported visits (`source = historical_import`, `verified = false`, `record_note`), newest first.
- `app_visits[]`: demo app visits (`source = demo_app`), newest first.
- `possible_duplicates[]`: related flagged outlets with evidence.
- `quality_flags[]`: per-outlet data-quality warnings.
- `conversation_context[]`: deterministic, data-grounded prompt lines.

Errors: `401` missing/unknown demo BDM; `404` outlet missing or outside the selected BDM's scope (the two cases are not distinguished in the status code; the message distinguishes them).

### `GET /api/follow-ups`

Response (`FollowUpsResponse`): `bdm`, `business_date`, `open[]` sorted by due date then id, `completed[]` up to the 25 most recently completed. Each `CommitmentItem` has `id`, `commitment_ref` (`FU-00001`), outlet code/name/display name, `description`, `due_date`, `status` (`open` | `done`), `due_state` (`overdue` | `due_today` | `upcoming` | `completed`), `days_until_due`, timestamps, optional completion fields and optional source visit ref.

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

- Optional `completion_note` ≤ 500 chars.
- Sets `status = done`, `completed_at`, `updated_at`. Completing an already completed follow-up returns it unchanged (idempotent).

Reschedule:

```json
{ "action": "reschedule", "due_date": "2026-08-10" }
```

- `due_date` is required and must be ≥ demo business date; only open follow-ups can be rescheduled.

Response `200` (`CommitmentItem`).

Errors: `401`; `404` not found for this BDM; `422` missing date, date before business date, rescheduling a completed follow-up, or validation failure.

### `GET /api/manager/summary` and `GET /api/data-quality`

No authentication; shared unscoped demo views with explicit notices.

- Manager response: `business_date`, `latest_reporting_month`, `latest_visit_date`, `data_as_of`, `demo_auth_notice`, `territories[]` (`bdm_code`, `name`, `territory`, `territory_raw`, `territory_outlets`, `historical_visits_imported`, `app_visits_recorded`, `open_follow_ups`, `overdue_follow_ups`) and `data_quality`.
- Data-quality response: derived dates, `counts`, `missing` counts, `import_issue_count`, counts by category/severity, latest import run's `issues[]` (max 200 returned), all `suspected_duplicates[]`, `unassigned_outlets[]` and `unassigned_town_note`.

## Notable status codes

| Code | Meaning in this API |
| --- | --- |
| `200` / `201` | Success / created visit |
| `401` | Missing or unknown `X-Demo-BDM` header on a scoped endpoint (demo auth notice in `detail`) |
| `404` | Outlet outside the selected BDM's demo scope, or follow-up not owned by the selected BDM, or unknown code |
| `422` | Domain rule violation (past due date, wrong outlet/BDM for a commitment, already-completed commitment, blank text) or request schema validation |
| `500` | Unexpected local database error (logged server-side; generic message returned) |
