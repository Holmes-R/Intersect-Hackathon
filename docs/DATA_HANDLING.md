# Data handling, normalization and scoring rules

[Back to README](../README.md) · [API reference](API.md)

## Contents

| Topic | Sections |
| --- | --- |
| Source data | [Identifiers](#1-sources-and-identifiers), [normalization](#2-normalization-rules), [territory](#3-territory-assignment-assumption), [duplicates](#4-suspected-duplicate-outlets), [import issues](#5-import-conflicts-orphans-and-issues) |
| Billing and visits | [Billing](#6-billing-semantics), [historical vs demo visits](#7-visits-imported-vs-demo-recorded), [guided workflow](#7a-guided-field-visit-workflow-configuration-and-evidence) |
| Evidence and review | [Camera, location and OTP](#7a-i-visit-verification-camera-evidence-duplicate-hashes-location-and-simulated-otp), [conversation and AI](#7a-ii-conversation-recording-transcription-ai-insights-and-privacy), [manager metrics](#7b-manager-field-activity-definitions-and-denominators) |
| Planning and persistence | [Business date](#8-business-date-and-as-of-data), [persistence](#9-persistence-and-import-lifecycle), [My Day rules](#10-my-day-planning-rules-plan-dismissals-and-override), [legacy scoring](#11-priority-scoring-details) |
| Boundaries | [Access scope](#12-access-scope-enforcement-demo), [limitations](#13-deliberate-limitations) |

> Imported CSVs remain unchanged. New visits and conversations are demo records; missing data remains unknown.

This document records exactly how the four supplied CSVs are interpreted, what is stored, and which assumptions the prototype makes. The source files in `Dataset/` are input only and are never modified.

## 1. Sources and identifiers

| File | Grain | Join key | Storage table |
| --- | --- | --- | --- |
| `bdms.csv` | one row per BDM | `BDM Code` | `bdms` |
| `outlets.csv` | one row per outlet | `Outlet Code` | `outlets` |
| `billing-monthly.csv` | one row per outlet-month | `Outlet Code` + `Month` | `billing_monthly` |
| `visit-log.csv` | one row per visit | `Visit ID`, with `BDM Code` + `Outlet Code` foreign keys | `historical_visits` |

- Rows are **always joined by code**, never by name. BDM and outlet names in the visit log are retained as raw source columns for audit and mismatch warnings only.
- The importer validates the exact expected CSV header and column count first. Missing files, unexpected headers or wrong column counts abort the import with a clear error rather than loading garbage.
- Source strings are preserved in `*_raw` columns alongside normalized values. Phone numbers are stored as `TEXT` (normalized as `+91XXXXXXXXXX` strings, never numeric).

## 2. Normalization rules

All normalizers are explicit and deterministic in `backend/app/normalize.py`.

| Field | Rule | Normalized output | Invalid / missing handling |
| --- | --- | --- | --- |
| General text / names | Trim, collapse internal whitespace | Cleaned text | Blank name flagged; display falls back to `Unnamed outlet (CODE)` |
| Town | Trim, collapse whitespace, case-fold, map through an explicit alias table (below) | One of 12 canonical city names | Unknown or blank → `NULL`, `territory_status = unmatched_town`, issue logged |
| Outlet type | Trim/collapse, case-fold, map through explicit alias table (General Trade, Mobile Specialist, Premium Reseller, Multi-Yard) | Canonical type, or cleaned raw value if unknown | Unknown status flagged; raw value kept |
| Master status | Trim/collapse, case-fold, map `active`/`dormant`/`hold`/`inactive` | `Active`, `Dormant`, `Hold`, `Inactive` | Blank → `NULL` (`missing`); unknown → `NULL` (`unknown`) with raw kept. Never inferred from billing |
| Phone | Trim; `"0"` is a placeholder; strip non-digits; accept 10 digits starting 6–9, `91` + 10 digits, `0` + 10 digits | `+91XXXXXXXXXX` | Blank → `missing`; `"0"` → `placeholder`; letters/wrong length/other bad format → `invalid`; all flagged or visible as status, raw kept |
| Dates (`Joined`) | Only ISO `YYYY-MM-DD` and day-first `DD/MM/YYYY` (`D/M/YYYY` accepted) | ISO date + format label | Missing/invalid → `NULL` with status; invalid logged as error |
| Dates (`Onboarded`) | ISO, day-first `DD/MM/YYYY`, and `DD-Mon-YY` / `DD-Mon-YYYY` (English three-letter month, 2-digit year 00–68 → 2000s, 69–99 → 1900s) | ISO date + format label | Same as above |
| Dates (`Visit Date`) | ISO and day-first `DD/MM/YYYY` only | ISO date + format label | Unparseable visit rows are skipped and logged as error |
| Check In | `H:MM` / `HH:MM`, 00–23 hours, 00–59 minutes, stored as minutes from midnight | Displayed as `HH:MM` | Blank/invalid → `NULL`, flagged in data quality (row still imported) |
| Duration | Non-negative integer minutes | Integer | Blank/invalid → `NULL`, flagged |
| Visit purpose | Trim/collapse, case-fold, explicit aliases (`followup`, `follow up`, `follow-up` → `Follow-up`, etc.) | Canonical purpose or cleaned raw | Blank → `NULL`; unknown keeps raw text and logs a warning |
| Credit terms (`Credit Days`) | `COD`, or integer with optional `days` suffix | `COD` or `"N days"` + integer days | Blank → `missing`; anything else → `invalid`, raw kept. Never used to calculate debt/outstanding |
| Coordinates | Both `Latitude` and `Longitude` must be valid numbers in range | Floats | Missing/invalid → `NULL`, flagged in data quality. City-level context only |
| Billing month | `YYYY-MM` regular expression | Text month | Invalid skipped + logged |
| Units / Value | Non-negative integers | Integers | Invalid skipped + logged |

Numeric dates are **always day-first**. The visit log contains both ISO and `DD/MM/YYYY`; `visit_date_raw` and `visit_date_format` are kept so the interpretation is auditable. No locale-dependent or fuzzy date parser is used.

### Town alias table (40 raw spellings → 12 cities)

| Canonical city | Recognised raw variants | Outlets |
| --- | --- | ---: |
| Chennai | `Chennai`, `CHENNAI`, `chennai`, `Madras` | 61 |
| Coimbatore | `Coimbatore`, `COIMBATORE`, `coimbatore`, `Cbe`, `CBE` | 85 |
| Dindigul | `Dindigul`, `DINDIGUL`, `dindigul` | 64 |
| Erode | `Erode`, `ERODE`, `erode` | 70 |
| Karur | `Karur`, `KARUR` | 81 |
| Madurai | `Madurai`, `MADURAI`, `madurai`, `Mdu` | 67 |
| Salem | `Salem`, `SALEM`, `salem` | 67 |
| Thanjavur | `Thanjavur`, `THANJAVUR`, `Tanjore` | 51 |
| Tiruchirappalli | `Tiruchirappalli`, `TRICHY`, `Trichy`, `trichy` | 73 |
| Tirunelveli | `Tirunelveli`, `TIRUNELVELI`, `Nellai` | 66 |
| Tiruppur | `Tiruppur`, `Tirupur`, `TIRUPUR`, `tirupur` | 55 |
| Vellore | `Vellore`, `VELLORE` | 80 |

BDM territories use the same table (for example BDM004 `Tirupur` → `Tiruppur`, BDM009 `Trichy` → `Tiruchirappalli`).

## 3. Territory assignment assumption

The source data has **no explicit outlet-to-BDM field**. The app assumes:

> An outlet belongs to the BDM whose normalized territory matches the outlet's normalized town.

Rules:

1. If the outlet town is unmatched → `territory_status = unmatched_town`, `assigned_bdm_code = NULL`.
2. If no BDM owns the normalized town → `no_bdm_for_town`, `assigned_bdm_code = NULL`.
3. If multiple BDMs claim the same normalized town → `ambiguous_territory`, `assigned_bdm_code = NULL`, and an error issue is logged.
4. Otherwise `assigned_bdm_code` is set and `territory_status = assigned`.

Unassigned outlets are never silently attached to a BDM. They appear in the Manager → Data quality view under **Unassigned outlets** and are excluded from BDM territory views. In the supplied data all 40 spellings map cleanly to cities owned by exactly one BDM, so all 820 outlets are assigned.

## 4. Suspected duplicate outlets

High-confidence possible duplicates are **flagged, never merged**. Two or more outlets are grouped when they share:

- normalized town, **and**
- normalized base business name (case-folded, whitespace collapsed, trailing `- Branch` removed), **and**
- at least one of:
  - same normalized phone,
  - same coordinates (exact match on stored floats),
  - same normalized owner name **and** same onboarding date.

Within a group (connected component), the lowest outlet code is the primary record; every other member gets `possible_duplicate_of` and JSON evidence. Each duplicate is logged as an `info` issue. In the supplied data this flags 23 outlets (`OA0798`–`OA0820`) against earlier records; the primary record also lists its related flagged outlets. Records remain separate in every view and are labelled **Possible duplicate**.

## 5. Import conflicts, orphans and issues

Every import run writes a row to `import_runs` and its issues to `import_issues` (linked to the run). Only the latest run's issues are reported in the app. Issue categories emitted by the importer include:

- **Duplicate identifiers within a file:** identical duplicate rows are skipped with a warning; conflicting duplicates under the same key keep the first occurrence and log an `error` (`conflicting_bdm_duplicate`, `conflicting_outlet_duplicate`, `conflicting_billing_duplicate`, `conflicting_visit_duplicate`). Identical duplicates log `duplicate_*_identical`.
- **Orphans:** billing rows whose outlet code is absent, visits whose BDM code or outlet code is absent → skipped and logged (`orphan_billing_outlet`, `orphan_visit_bdm`, `orphan_visit_outlet`).
- **Invalid values:** blank/invalid codes, unparseable dates, invalid billing month/units/value, invalid check-in/duration, unknown purpose, unknown outlet type/status, invalid credit terms, invalid/incomplete coordinates, invalid phone, unmatched town.
- **Warnings about cross-field oddities:** billing units/value zero mismatch, visit before outlet onboarding date, visit before BDM joining date, visit BDM/outlet name differing from master (joined by code regardless).
- **Info:** suspected duplicate outlets.

In the supplied dataset the latest run logs 32 issues, all expected: 9 missing outlet names and 23 suspected duplicates. Nothing else is skipped or invalid.

## 6. Billing semantics

- Rows are keyed by `(outlet_code, month)` with non-negative `units` and `value`.
- An absent month row means **“No recorded billing”**. It is stored as an absent row and rendered as `state = no_recorded_billing` with `units = null`, `value = null`. It is never filled with zero.
- A row with `units = 0` and/or `value = 0` is stored as supplied and rendered as **“Explicit zero”**. The supplied data has 41 such explicit zero rows across 38 outlets. If exactly one of units/value is zero, a warning is logged but values are kept as supplied.
- **Latest reporting month** = `MAX(month)` among imported billing rows (`2026-07` in this dataset). The monthly series displayed covers every calendar month from `MIN(month)` to `MAX(month)` (`2026-02` … `2026-07`).
- Billing totals sum only recorded rows. Outlets with no rows have `total_units = null`, `total_value = null`.
- **No debt calculation:** credit terms (“30 days”, “COD”, etc.) are displayed as terms only. No receivables/outstanding data exists, so nothing is combined with billing to compute amounts due.
- **Master status is separate:** outlet master status (`Active`, `Dormant`, `Hold`, `Inactive`) is shown as master data and never derived from billing activity; billing activity is never derived from master status.
- In this dataset 492 outlets have recorded billing rows and 328 have none (327 of those 328 have imported visits). The app explicitly tells the user that absence may mean no sales or missing records.
- **Month-over-month units comparison:** compares the latest two supplied reporting months that form the end of the reporting period (in this dataset `2026-06` → `2026-07`). Both months must have a recorded billing row and the earlier month must have units > 0; otherwise the comparison returns `not_comparable_missing_month` or `not_comparable_zero_baseline` with a null percentage and an explicit explanation. Missing rows are never treated as zero and zero denominators never produce a percentage. For **OA0008**, June 2026 **51 units** → July 2026 **33 units** is a decline of **18 units = 35.3%** (`decline_pct = 35.3`, state `decline`). Unit change is recorded units only; it is not value change, demand forecasting or estimated lost revenue.

## 7. Visits: imported vs demo-recorded

- `historical_visits` is populated solely from `visit-log.csv` and replaced atomically on re-import. Every API/UI representation carries `source = "historical_import"`, `verified = false`, and a note that it is a self-reported record. No attendance/GPS verification is claimed.
- Observations in the supplied log (not corrected, only treated cautiously): repeated same BDM+outlet+date rows, many short-duration and overlapping intervals, some visits before onboarding or joining dates. These are imported as supplied and flagged where detectable.
- `app_visits` stores new visits recorded in the app: `visit_ref` (`APP-00001`, …), selected BDM, outlet, demo business date, note and timestamp, plus workflow fields when saved through the guided workflow (outcome, confirmation method/source/payload/manual reason, location status/single reading, blocker, order interest, collection discussion/note, agreed action, responsible person, follow-up date and `client_request_id`). These rows are never deleted or modified by the importer. The legacy simple endpoint stores only `outcome_tag` + `outcome_note`; both are labelled as demo app entries.
- `commitments` stores follow-up actions with `commitment_ref` (`FU-00001`, …), description, due date, status (`open`/`done`), optional `responsible_person`, optional source visit, completion fields (`completion_note`, `completed_at`) and reschedule audit fields (`previous_due_date`, `reschedule_reason`, `rescheduled_at`). Creating a visit with new commitments and/or resolving existing commitments happens in a single SQLite transaction.
- **Follow-up loop:** the Follow-ups page groups the selected BDM's commitments into open groups (overdue, due today, upcoming) and the 25 most recent completed ones. Only open commitments can be changed. Completing requires a short self-reported outcome (`completion_note`, stored on the commitment; completing again is idempotent and does not overwrite the original outcome). Rescheduling requires a new due date on/after the demo business date, different from the current date, plus a short reason; the previous due date, reason and system-clock timestamp are stored. My Day surfaces open commitments overdue or due today (`due_follow_ups`) and refreshes after an update. Every card links to the responsible outlet brief and, when the commitment was created from a structured demo visit, to `/visits/:visitId` for the originating visit.
- **Brief separation:** the outlet brief shows `latest_recorded_visit` (the latest by recorded visit date across imports and demo entries) with an explicit `record_type`, `self_reported = true`, `verified = false`, source label and date. Open commitments created from new demo visits (`open_commitments_from_new_visits`, linked to `app_visits`) are shown in their own section, distinct from imported historical visits and from other/completed commitments. Imported historical rows are never rewritten or presented as verified attendance.

## 7a. Guided field visit workflow: configuration and evidence

The central field workflow (confirm outlet → record conversation/outcome → save outcome & follow-up) is configured in `backend/app/workflow_config.py`. Everything there is **proposed demo configuration, not supplied business policy**:

- **Outlet QR labels:** payload format `VC1|OUTLET|<outlet_code>`. Printable labels are generated locally in the browser with `qrcode` (no external QR/CDN); labels are marked `DEMO · not proof of visit` and show outlet code/name/town/owner/BDM. The API validates format, known outlet and exact match with the selected outlet; malformed, unknown and mismatched payloads return `422` with explicit messages. Camera scanning uses browser `getUserMedia` + `BarcodeDetector` when available; otherwise the UI keeps a clearly labelled **demo alternative** (the selected outlet's stored payload) and **manual confirmation** visible. A `qr_source` distinguishes `camera_scan`, `demo_alternative` and `manual_entry`.
- **Manual confirmation:** requires a short reason, stored as self-reported/manual rather than independent verification.
- **Conversation template:** `proposed-field-visit-v1` (“Proposed field-visit conversation template”) produces exactly five deterministic prompts, tailored by normalized outlet type (General Trade / Mobile Specialist / Premium Reseller / Multi-Yard, fallback otherwise) and grounded in stored billing facts. Missing billing months are described as **no recorded billing**, never zero; no prompt invents demand, potential revenue or debt.
- **Outcomes:** `conversation_completed`, `owner_unavailable`, `shop_closed`, `visit_not_completed`. Only a completed conversation requires conversation answers (`outcome_note`, `blocker`, `order_interest`, `collection_discussion`, agreed action, responsible person, follow-up date). Unsuccessful outcomes do not require conversation answers, and sending conversation-only fields (`order_interest`, `collection_discussion`, `collection_note`) is rejected. A follow-up (all three follow-up fields) is optional for unsuccessful outcomes and required for completed conversations.
- **Order interest vs orders / collection discussion vs payment:** `order_interest` is interest only (not a fulfilled order/sale). `collection_discussion` records whether collection was discussed (not verified payment). No outstanding balance is computed because the source data has no receivables records; credit terms remain terms only.
- **Evidence signals, separately labelled:** `outlet_qr` (matched static/source-labelled payload) or `manual_confirmation` (reason, self-reported), `photo_evidence` (live-camera photos with category, client capture/server receipt timestamps, SHA-256/dHash and duplicate status), `browser_proximity` (approximate Haversine distance for each photo using stored outlet coordinates when both exist), `browser_location` (optional visit-level single reading, or `denied`/`unavailable`/`not_requested` with no coordinates), `owner_acknowledgement` (present when an OTP challenge/status was requested or recorded), and `self_reported_record` (outcome/conversation note). Every signal carries its own limitation text, plus a global limitations list. None proves a conversation or physical presence. Location readings are optional single readings only, never continuously tracked; permission denial or missing coordinates never blocks saving. Each photo takes one geolocation reading during frame capture; visit-level location is a fallback for visits without photos.
- **Atomic save and idempotency:** `POST /api/visits/workflow` validates the outlet scope/QR/follow-up ownership, then inside one `BEGIN IMMEDIATE` transaction inserts the visit, optionally one follow-up (`source_visit_id`), and resolves any requested open follow-ups. `(bdm_code, client_request_id)` is unique via a partial unique index `idx_app_visits_idempotency`; replay with the same id and outlet returns the existing visit/summary (`idempotent_replay: true`, HTTP 200) without creating duplicates. Reusing the id for a different outlet is rejected. Double-tap protection also exists client-side (`savingRef` + disabled button), while idempotency covers retries/resubmissions and lost responses.
- **Visit detail:** `GET /api/visits/{visit_id}` returns the structured demo visit to its owning BDM only (`404` otherwise), reusing the same summary and separately labelled evidence/limitations as the save response. Imported historical visits are not served individually through this demo-visit route; they remain visible in the outlet brief and manager scope counts.

## 7a-i. Visit verification: camera evidence, duplicate hashes, location and simulated OTP

### Live camera photos

the standard workflow captures frames from `navigator.mediaDevices.getUserMedia` into `bdm_photo` (“BDM photo with visible outlet signage”) or `shop_evidence` (“Shop evidence”). No gallery/file input is offered, and no face/facial/biometric recognition is performed. The browser may use front/rear selection where supported. Capture only produces a preview; the photo is stored only after the BDM attaches it via an authenticated upload. Raw preview blobs are not put in the draft/localStorage; draft recovery stores attached evidence metadata/IDs. Leaving the workflow or unmounting stops camera tracks.

### Capture session and private storage

`POST /api/capture-sessions` issues an opaque random token bound to BDM, outlet and draft `client_request_id`, expiring after `CAPTURE_SESSION_TTL_SECONDS` (default 600). Only its SHA-256 hash is stored. Uploads validate the token/scope, declared MIME (`image/jpeg`, `image/png`, `image/webp`), Pillow decode, max bytes (`EVIDENCE_MAX_UPLOAD_BYTES`, default 5 MiB) and max 40 MP. Files are written under `EVIDENCE_DIR` (Docker: `/data/evidence`) with server-generated UUID names and original MIME extension; path containment is verified. No public static route serves them; `GET /api/evidence/{id}/image` requires the owning demo BDM (`X-Demo-BDM`) or demo manager header (`X-Demo-Manager`), returns `private, no-store` and `nosniff`.

### Timestamps

client `captured_at` is stored separately from server `received_at_server`; location reading timestamp is stored separately. Business/planning dates and follow-up due dates use the demo business date, while evidence capture/receipt and OTP expiry/use timestamps use the actual server/client clocks. The UI labels both clocks.

### Duplicate detection

SHA-256 over exact uploaded bytes detects exact duplicates across all stored evidence (same visit/outlet/other BDM); exact bytes only. A 64-bit dHash (9×8 grayscale LANCZOS downsample, adjacent-pixel comparison) detects similar images, including resized/recompressed copies within the configured Hamming threshold (`PHASH_SIMILARITY_THRESHOLD`, default 6). Matches are stored as `exact_duplicate` or `similar_image` with match references and counted in the evidence response; both are **review flags, not proof of fraud**. Crops, edits, screenshots of other screens or novel-looking reuses may not be detected. Per BDM/draft/`client_capture_id`, uploads are idempotent on retry and return the existing record.

### Location and proximity

if the BDM permits it, one `getCurrentPosition` reading is taken during photo capture (high accuracy, no continuous watch). Stored fields: lat/lng, accuracy metres, reading timestamp. Missing/denied/unavailable location is recorded without inventing coordinates. When stored outlet latitude/longitude exist, Haversine distance is computed; accuracy > `MAX_USABLE_ACCURACY_M` (default 100 m) → `poor_accuracy`; if `distance - accuracy <= PROXIMITY_THRESHOLD_M` (default 150 m) → `within_threshold`, otherwise `outside_threshold` (a review flag). Missing outlet coordinates → `missing_outlet_coordinates`, never invented. GPS is approximate and cannot distinguish adjacent outlets sharing a wall; being outside the threshold is not proof of fraud.

### Shopkeeper OTP acknowledgement (simulated provider)

backend generates a random 4-digit code using `secrets`, stores only `HMAC-SHA256(OTP_HMAC_KEY, challenge_ref:otp)`, and binds the challenge to BDM, outlet, draft `client_request_id` and the SHA-256 of the canonical conversation summary displayed to the shopkeeper. Defaults: 5-minute expiry, 5 attempts, 30-second resend cooldown, 4 sends per visit; resend/summary change invalidates prior pending/verified-unused challenges; a verified code is single-use and marked `used_at` on save. A verified code can only be consumed by the matching BDM/outlet/draft/summary; cross-visit/outlet/BDM reuse is rejected. Missing/unusable registered outlet phone produces `contact_unavailable` and no OTP. The OTP is never returned to the BDM interface, logs or visit response; only a masked phone is shown.

### Simulated vs real

the only provider implemented is `SimulatedOtpProvider`, which writes simulated messages to `simulated_otp_deliveries` for the separate `/simulated-shopkeeper` screen (`GET /api/simulated-shopkeeper/inbox`). This is clearly labelled as a local simulation; no SMS/WhatsApp is sent and no real owner is contacted. A successful match is recorded as `simulated_acknowledged` / “Simulated owner acknowledgement”, distinct from a hypothetical real-provider `owner_acknowledged`. Even a real OTP would only show that someone with the registered contact shared a code for the shown summary; it does not prove attendance or a conversation. OTP is offered only for `conversation_completed`; unsuccessful visits save without it and reject `otp_challenge_ref`.

### Save-time resolution

inside the visit-save transaction the server ignores any client-supplied status and derives `acknowledgement_status` (`not_requested`, `pending`, `simulated_acknowledged`, `owner_acknowledged`, `not_acknowledged`, `contact_unavailable`, `expired`) from the bound challenge and current summary hash. Pending/expired/unavailable/unverified never blocks saving.

### Manager review

duplicate (`duplicate_status != none`) or `outside_threshold` proximity evidence sets the visit to `needs_review`; manager PATCH review saves `reviewed_ok` or `reviewed_concern` plus required note/timestamp. No automatic penalty, combined score or fraud determination is produced.

### Retention/privacy

`EVIDENCE_RETENTION_DAYS` (default 365) removes old evidence rows/files on API startup. Retention is a local demo control, not a production legal policy. Evidence contains imagery and location metadata; avoid capturing bystanders/faces unnecessarily. Logs do not include OTP codes or image bytes. Demo headers are spoofable; no production auth or encryption at rest exists.


## 7a-ii. Conversation recording, transcription, AI insights and privacy

The guided workflow adds an optional, consent-gated conversation intelligence sequence before outcome/follow-up review: **Confirm outlet → Obtain consent → Record conversation → Transcribe → Extract business insights → Review & edit → Confirm follow-up action & save**. Manual notes remain the fallback at every step.

### Consent gate

explicit consent (verbal or written, optional note, consent text/version, client timestamp/server receipt) is stored via `POST /api/conversations/consent` bound to the selected BDM, outlet and visit draft `client_request_id`. No recording can be uploaded without a stored consent for the same BDM/outlet/draft (`422` otherwise). Consent must be confirmed in the UI before `getUserMedia` starts. Recording is optional; skip continues to manual fields.

### Recording controls & failures

the browser uses `MediaRecorder` on the live microphone with start/pause/resume/stop, elapsed timer and live waveform, local playback after stop, and delete. Permission denial, missing microphone, unsupported browser/context, recorder errors and interrupted tracks (ended audio track) show explicit messages and keep manual continuation available; an interrupted capture keeps the partial audio for review or deletion. Draft metadata is stored in browser `localStorage` as part of the existing refresh-recovery draft; raw audio blobs stay in page memory until upload succeeds and are not stored in localStorage.

### Private storage & authorization

uploaded audio is validated (allowed audio MIME types, non-empty, ≤ `CONVERSATION_AUDIO_MAX_UPLOAD_BYTES` default 25 MiB, finite positive duration ≤ `CONVERSATION_MAX_DURATION_SECONDS` default 3600 s, client timestamp) and stored outside frontend/public paths under `CONVERSATION_AUDIO_DIR` (default `/data/conversations` in Docker, with generated filenames and path containment checks). `GET /api/conversations/recordings/{id}` and `/audio` require the owning demo BDM (`X-Demo-BDM`) or the demo manager header (`X-Demo-Manager: 1`); audio is returned with `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`. Logs avoid audio content and sensitive PII. Recordings are never sent to external services by this demo.

### Idempotency & draft binding

upload is idempotent per `(bdm_code, client_request_id, client_recording_id)`; replay returns the existing record without duplicating bytes/rows. The recording stays bound to the draft and is attached to the saved visit via `WorkflowVisitCreateRequest.conversation_recording_id`; saving validates consent, BDM, outlet, draft and that it is not already attached to another visit.

### Transcription provider

pluggable interface in `backend/app/conversation_ai.py` (`TRANSCRIPTION_PROVIDER`, default `mock`). The mock provider selects one of scripted Tamil/English/Tanglish conversations deterministically from `sha256(audio_bytes)`, stores the original output separately, masks Indian mobile numbers as `[PHONE]` and email addresses as `[EMAIL]` when `CONVERSATION_PII_REDACTION` is enabled (default on), and labels itself **“not real speech recognition”**. It performs no actual speech-to-text. BDM edits are stored via `PATCH /transcript` (`is_edited`/`translation_edited`), and a transcript text change marks existing AI analysis `stale` until re-extracted.

### AI intelligence provider

pluggable interface (`CONVERSATION_INTELLIGENCE_PROVIDER`, default `mock` deterministic local rule-based extractor — labelled **not a production LLM**). It extracts summary, customer requirements, sales opportunities, product/model enquiries, stock concerns, pricing objections, competitor mentions, payment/collection discussions, order interest, customer feedback, commitments and follow-ups, plus workflow field suggestions and follow-up recommendations. Every insight/suggestion/recommendation must cite an excerpt that actually occurs in the reviewed transcript; when the transcript lacks a fact, nothing is invented. Outputs carry provider label/limitation and are stored separately from BDM-confirmed visit fields.

### Review & approval

field suggestions are `pending` until the BDM accepts (optionally editing `final_value`, validated against allowed outcome/order-interest/collection options and business date rules) or rejects; accepted values populate editable visit form fields, but only the values saved with the visit are BDM-confirmed. Follow-up recommendations can be accepted (edited action/responsible/due date ≥ demo business date) or rejected; acceptance creates/updates one persistent open `commitments` row, which attaches to the saved visit and avoids duplicating a visit follow-up when action + due date match. Rejected/pending suggestions create no confirmed data.

### Deletion & retention

`DELETE /api/conversations/recordings/{id}` removes audio bytes, transcript, analysis, insights, suggestions and recommendations, clears any visit link, and keeps BDM-confirmed visit fields and follow-ups (and consent rows only if unreferenced). Startup retention (`CONVERSATION_RETENTION_DAYS`, default 180) deletes audio bytes older than the window and marks `audio_purged_at` / `status = audio_purged`; transcript/analysis metadata may remain, labelled. This is a demo-local retention control, not a legal policy.

### Honesty & scope

recordings/transcripts/AI outputs are supporting context only, not proof of attendance, a conversation, a sale, a payment or authenticity. AI suggestions are always labelled separately from BDM-confirmed data. Manager conversation review and aggregates (categories, product demands, recurring issues, by-BDM/by-outlet counts, open/completed conversation follow-ups) are filtered to recordings attached to visits in scope using the latest analysis per recording/visit. Like the rest of this demo, `X-Demo-BDM`/`X-Demo-Manager` are spoofable headers with no production access control or encryption at rest; production requires real auth/authorization, encryption/key management, provider authorisation, broader privacy controls and legal review for recording consent.


## 7b. Manager field activity: definitions and denominators

The Manager screen is a shared demo view (`GET /api/manager/summary`, unscoped, no production access control) with explicit demo manager image access and review note writes. Its **Field activity** tab filters by `bdm_code`, normalized `territory`, `outlet_code`, conversation `outcome`, `acknowledgement_status`, `review_status`, and inclusive `date_from`/`date_to`; unknown filter values or a reversed range return `422`. BDM/territory/outlet/date filters apply to structured visit `visit_date`, imported historical `visit_date`, and commitment `due_date`; outcome/acknowledgement/review filters apply to structured visits only. With no filters selected, all dates are included.

### Structured visits recorded

count of rows in `app_visits` in filter (new guided-workflow demo records only). Imported historical visits are never mixed into this total; they are counted separately as `historical_visits_imported_in_scope` and labelled self-reported/unverified. Earlier demo visits without a workflow outcome appear under a separate `legacy_no_workflow_outcome` category.

### "Visit recorded" is not "visit verified"

structured rows are self-reported demo records; no attendance, conversation, QR, location or payment verification is claimed.

### Outcome breakdown

counts of structured visits by workflow outcome plus any legacy/unknown outcome bucket. Shares use `structured_visits_recorded` in the filtered scope as the denominator (rounded to one decimal place, so they may not total exactly 100%); when the denominator is 0 shares are `null`/shown as `—`.

### Open commitments

open follow-up commitments whose due date is in the filter, including overdue ones; completed commitments are excluded. **Overdue commitments** are the subset with `due_date < demo business date`.

### Outlets needing attention

outlets with at least one open commitment due on or before the demo business date (overdue or due today) within the selected filters. This is a follow-up visibility flag, not a risk score or accusation. Outlet cards also show the count of all open commitments in filter.

### Structured visit list limit

up to the 200 most recent matching structured visits are returned; `structured_visits_recorded` remains the full count and `structured_visits_truncated` is shown when the list is truncated.

### Evidence detail

expanding a structured visit shows the agreed action, responsible person, follow-up date, created follow-ups and the same separately labelled evidence signals as the visit detail page (outlet QR or manual confirmation, browser location, self-reported record), each with its limitation.

### Evidence overview and review

filtered counts report visits with photo, location captured, simulated/real owner acknowledgement, pending acknowledgement, duplicate photo warning, location discrepancy and visits requiring review. Expanded visits show authorised photo images, client/server timestamps, accuracy/distance/proximity/duplicate details, OTP acknowledgement status, missing-evidence reasons, independent evidence signals, and a manager review form. Review flags are prompts for human review, not fraud convictions, and no automatic BDM penalty is applied.

### No performance scoring

the view does not compute leaderboards from raw visit counts, automatic penalties, combined trust scores, fraud accusations, revenue attribution from visits, route optimisation or AI-generated sales advice.

### Offline visits

localStorage holds the draft per BDM/outlet and pending payload per BDM/request ID. Replays use the original BDM and request ID. The server deduplicates by that pair. Transient failures remain queued, permanent failures require review, and successful sync removes the matching draft and queue entry.


## 8. Business date and “as of” data

- `data_as_of` is computed from actual data: the later of the latest imported visit date and the month-end of the latest billing month (`2026-07-31`).
- `business_date` defaults to `data_as_of + 1 day` → **2026-08-01**. This keeps “no visit in >30 days”, overdue follow-ups and due-today rules meaningful relative to the snapshot instead of the later wall-clock date. It is labelled “Demo business date” everywhere and can be overridden with `DEMO_BUSINESS_DATE=YYYY-MM-DD`.
- New demo visits are dated with the current demo business date. Follow-up due dates / new commitments cannot be before it (API returns 422), and rescheduling must move to a different date on/after it. No wall-clock time is used for business-date comparisons. Row `created_at` / `completed_at` / `rescheduled_at` / My Day `added_at` / `dismissed_at` values are actual system-clock audit timestamps and are labelled “system clock” in the UI so they are not confused with the demo business date.
- **Historical vs demo business date in the outlet brief:** the brief labels the demo business date (planning clock, default `2026-08-01`) separately from the latest dataset reporting month (`2026-07`) and the six-month billing reporting period (`2026-02` – `2026-07`). Billing insights and the month-over-month comparison use only the dataset reporting period; they never shift with the demo business date. New visits and follow-up due dates use the demo business date.
- **My Day plan date:** plan items are keyed by `(bdm_code, plan_date, outlet_code)` where `plan_date` is the demo business date. With the default fixed demo date the plan persists across restarts, reloads and forced re-imports. Overriding `DEMO_BUSINESS_DATE` opens a separate plan for that planning date while leaving earlier plan rows untouched.

## 9. Persistence and import lifecycle

1. `docker compose up --build` starts `api`. Its command runs `python -m app.importer` then Uvicorn; FastAPI lifespan calls the importer again, which is a no-op when unchanged.
2. `import_dataset` computes a SHA-256 over the four filenames and bytes. If `meta.dataset_hash` matches and master tables are populated and `--force` is not set, the import is skipped, preserving everything.
3. A real import parses and normalizes all files in memory first, then inside one `BEGIN IMMEDIATE` transaction upserts `bdms` and `outlets`, replaces `billing_monthly` and `historical_visits`, inserts the new run + issues, and updates metadata (`dataset_hash`, timestamps, latest reporting month, latest visit date, data as-of).
4. `app_visits`, `commitments`, the My Day tables (`my_day_plan_items`, `my_day_dismissals`, `my_day_rule_settings`) and the conversation tables (`conversation_consents`, `conversation_recordings`, `conversation_transcripts`, `conversation_analyses`, `conversation_insights`, `conversation_field_suggestions`, `conversation_follow_up_recommendations`) are never touched by CSV import or startup (except startup audio-retention purge). The importer replaces only source-owned tables, so plans, dismissals, rule thresholds, workflow visits and follow-ups persist through ordinary restarts, `docker compose down`/`up`, image rebuilds and forced re-imports. Demo identity selection and workflow drafts live in browser `localStorage` and are not security-sensitive; drafts are not server-persisted or synced. Existing SQLite volumes are migrated additively at startup (new columns on `app_visits`/`commitments`, including acknowledgement/review/missing-evidence fields, `conversation_recording_id`, `previous_due_date`, `reschedule_reason` and `rescheduled_at`; new `capture_sessions`, `visit_evidence`, `otp_challenges`, `simulated_otp_deliveries` and conversation consent/recording/transcript/analysis/insight/suggestion/recommendation tables; and the idempotency index). `visit_evidence` files live under `/data/evidence` and conversation audio under `/data/conversations` on the same persisted volume; both survive restarts/rebuilds unless purged by retention, deleted, or the volume is removed.
5. SQLite runs in WAL mode with foreign keys enabled, `busy_timeout`, and the DB file on the named volume `visit-companion_visit_data` at `/data/visit_companion.db`.

## 10. My Day planning: rules, plan, dismissals and override

My Day is deterministic and rule-based; it uses no machine learning, predictions, lead scoring or generated revenue. Every suggestion carries machine-readable `reasons` with `rule_code`, `rule_label`, `category`, a plain-language `explanation`, `supporting_values[]` and the `points` contributed. The UI shows these reasons and supporting values, and the same rule output is reused for the “Why this outlet is suggested” block in the outlet brief.

### Default thresholds and configurable settings

Rule settings are saved per demo BDM in `my_day_rule_settings` (persisted in SQLite) and can be updated or restored to defaults from the My Day screen. Validation ranges are enforced by the API.

| Setting | Default | Allowed range | Effect |
| --- | ---: | ---: | --- |
| `follow_up_window_days` | 7 | 0–60 | Open follow-ups due up to N days after the demo business date count as due; overdue items always count. |
| `recent_months` | 3 | 1–6 | Number of latest supplied reporting months treated as the “recent” window. |
| `decline_threshold_pct` | 25 | 1–100 | Minimum unit decline between the latest two comparable months to trigger `unit_decline`. |
| `visit_gap_days` | 30 | 1–365 | Days before the demo business date beyond which a recorded visit counts as stale for `valuable_visit_gap`. |
| `valuable_top_pct` | 25 | 1–100 | Top share of the BDM's territory by total recorded value used to define “historically valuable”. |

The recent/prior windows are recalculated from the supplied reporting months: with `recent_months = 3` in this dataset, recent = `2026-05` … `2026-07` and prior = `2026-02` … `2026-04`. Windows are never zero-filled.

### Scoped suggestion rules

Candidates are the selected BDM's accessible outlets (territory outlets plus cross-territory outlets with a recorded visit, demo visit or follow-up for that BDM). The rules are:

| Rule code | Category | Points | Triggers when |
| --- | --- | --- | --- |
| `follow_up_due` | Follow-up | 100 overdue · 80 due today · 60 due within window | An open follow-up commitment has a due date on or before the demo business date + `follow_up_window_days`. |
| `billing_lapsed` | Reactivation | 70 | At least one recorded billing row exists in prior months, but none in the recent window. |
| `unit_decline` | Reactivation | 75 | Latest two supplied reporting months both have a recorded row, earlier units > 0, and units fell by at least `decline_threshold_pct`. |
| `valuable_visit_gap` | Reactivation | 70 never visited · 65 gap | Total recorded value is in the top `valuable_top_pct` of the territory, and there is no recorded visit within `visit_gap_days` (or no recorded visit at all). |
| `no_billing_history` | Reactivation | 50 | No billing rows in any supplied reporting month. |

- Points are summed into `priority_score`; every reason's explanation and supporting values state the actual values and thresholds used.
- Missing billing rows are described as **no recorded billing** / absence of records, never as confirmed zero sales. `no_billing_history` is an investigation prompt, not a claim of zero demand.
- Imported historical visits are self-reported records, never proof of attendance. `valuable_visit_gap` uses the later of the BDM's historical and demo visits only as “last recorded visit”.
- No rule invents potential, recovery revenue, forecast units or debt. Credit terms are not used in any suggestion calculation.

### Ordering, plan, override and persistence

- **Plan:** `my_day_plan_items` stores `(bdm_code, plan_date, outlet_code, position, source, added_at, updated_at)` with `source = suggested` when added from a suggestion (outlet had at least one active reason at add time) or `manual` when added from the accessible-outlet picker. Plan cards preserve their order; `PUT /api/my-day/plan/order` must list each currently planned outlet exactly once (otherwise 422). Removing an outlet renormalises positions. Outlet code must be in the BDM's accessible scope (otherwise 404).
- **Plan membership wins over dismissal:** an outlet in today's plan is returned in `plan`, not in `suggestions` or `dismissed_suggestions`, even if it was dismissed earlier. Suggestions exclude outlets already planned.
- **Dismissals:** `my_day_dismissals` stores one row per `(bdm_code, outlet_code)` with an optional note and `dismissed_at` (system clock, labelled as such). A suggestion can be dismissed only while it has at least one active reason under current settings (otherwise 422). Dismissed suggestions remain visible in a separate restorable list; restoring deletes the row. Dismissals apply across dates for that BDM (the key is BDM + outlet, not plan date) and are labelled as a BDM override, not a data deletion.
- **Ordering:** active suggestions are sorted reactivation opportunities first (`is_reactivation = true`), then by descending `priority_score`, then outlet code. Follow-up-only suggestions come after reactivation suggestions so active outlets with follow-ups do not crowd out reactivation opportunities. Within a card, reasons are sorted by points then fixed rule order.
- **Manual add:** `available_outlets` contains every accessible outlet with search metadata so the BDM can override the rules and add a non-suggested outlet manually. The plan card labels it “Added manually by BDM”.
- **Persistence:** plan items, dismissals and rule settings live in the SQLite database on the named volume. They survive page reloads, `docker compose restart`, `docker compose down` + `up` and forced CSV re-imports. Only removing the volume resets them. Changing thresholds recalculates suggestions from the same stored source data without modifying plans or dismissals.
- **Reporting period vs demo clock:** My Day and the brief show the selected BDM's territory, the demo business date (planning clock, default `2026-08-01`) and the six-month billing reporting period (`2026-02` … `2026-07`, latest `2026-07`) separately. Billing insights and comparisons use the dataset reporting period only.

## 11. Priority scoring details

For the selected BDM, the queue scope is either:

- **territory** (default): outlets with `assigned_bdm_code = selected BDM`; or
- **all**: territory outlets plus outlets outside the territory where the BDM has any historical visit, demo visit or follow-up.

Reasons (points summed; every reason carries a human-readable detail string):

| Code | Condition | Points |
| --- | --- | ---: |
| `follow_up_overdue` | Any open follow-up for this BDM+outlet with due date before business date | 100 |
| `follow_up_due_today` | No overdue, earliest open due equals business date | 80 |
| `follow_up_due_soon` | No overdue/due-today, earliest open due within 3 days | 55 |
| `follow_up_open` | Other open follow-up | 25 |
| `billing_lapsed` | Outlet has recorded billing in the prior window but no recorded rows in the last 3 supplied months | 45 |
| `billing_recorded_decline` | ≥2 recorded months in prior window and ≥2 in recent window; recent recorded value ≤ 75% of prior value | 35 |
| `billing_thin_recent_record` | Not already a decline; exactly 1 of the last 3 supplied months has a recorded row (and 3 months exist) | 20 |
| `billing_never_recorded` | No billing rows at all for the outlet | 15 |
| `visit_gap` | Last recorded visit (max of BDM's historical + demo visits) more than 30 days ago | 20 (30 if > 45 days) |
| `visit_never_recorded` | No historical or demo visit by this BDM at this outlet | 30 |
| `high_value_visit_gap` | Recent-3-month recorded value ≥ high-value threshold AND (no recorded visit or gap > 30 days) | 25 |

Details:

- Recent window = last 3 supplied months (`2026-05` … `2026-07`); prior window = earlier supplied months (`2026-02` … `2026-04`).
- Values are summed over **recorded rows only**; missing months are excluded (not zero-filled) from both windows.
- The high-value threshold is computed once per request over the positive recent recorded values in the selected scope (index `floor(0.75 × (n − 1))` in ascending order), then filter changes do not re-compute it. Switching between territory and all scope recomputes it for that scope.
- Ties break by higher recent recorded value, then outlet code. Outlets with no reasons keep score 0 and sort last.
- Filter `follow_ups` matches the four follow-up codes; `billing_signals` matches the four billing codes; `visit_gap` matches `visit_gap`, `visit_never_recorded`, `high_value_visit_gap`; `duplicates` matches outlets with `possible_duplicate_of`; search matches code, name, normalized town, raw town, owner and type.
- Scores are a transparent prioritisation aid, not a forecast, recommendation or performance measure.

## 12. Access scope enforcement (demo)

- Every scoped request requires the `X-Demo-BDM` header naming an existing BDM (`bdms` table). Missing/unknown values return `401` with the demo-auth notice.
- `GET /api/outlets` only returns outlets in the selected scope for that BDM.
- `GET /api/outlets/{code}` succeeds for an outlet assigned to the BDM (`access_basis = territory`), or where the BDM has a historical visit (`previously_visited`), demo visit or follow-up (`commitment_or_demo_visit`); otherwise `404`.
- `POST /api/visits` checks outlet access and that every `completed_commitment_ids` item exists, belongs to the same BDM and same outlet, and is still open.
- `PATCH /api/follow-ups/{id}` only finds commitments for the selected BDM. Complete requires a non-blank outcome and rejects reschedule fields; reschedule requires a different due date ≥ business date plus a non-blank reason and rejects completion fields. Rescheduling a completed commitment returns `422`; completing an already completed commitment is idempotent and preserves its stored outcome.
- `GET /api/visits/{id}` returns a structured demo visit only to its owning BDM; other BDMs and unknown ids get `404`.
- `GET /api/manager/summary` and `GET /api/data-quality` are shared, unscoped, read-only demo screens and say so; manager filters are validated but do not grant any write access. This is not production access control.

## 13. Deliberate limitations

- No robust authentication beyond the demo selector/headers, no production authorization, no encryption at rest, no immutable audit log, no multi-tenant isolation. `X-Demo-BDM` and `X-Demo-Manager` are spoofable and shared manager endpoints are intentionally unscoped for the demo.
- **Offline reads:** Cache Storage holds the public bootstrap and BDM-scoped My Day, follow-up lists and opened or downloaded briefs, including contact and visit details. Only network/transient failures use these snapshots. API access denials are never replaced with cached success. The worker stores static assets only. No audio or photo files are queued. Local demo storage is unencrypted and persists until cleared or evicted. Use a trusted device and sync before clearing browser data.
- No foolproof capture/location/acknowledgement verification: static QR label matching, live browser-camera photos, optional single location readings and simulated OTP acknowledgements are supporting signals only. Browser camera capture cannot prevent every image injection/replay attempt (e.g. photographing another screen or device compromise), hashing cannot detect every edited/reused image, GPS is approximate and cannot distinguish adjacent outlets sharing a wall, and the local simulated OTP provider is not real independent owner verification. No continuous tracking is performed; missing location/outlet coordinates never blocks saving or invents coordinates. Camera/QR/GPS depend on browser/device permissions and secure context (HTTPS or localhost).
- OTP codes are stored keyed-hashed but the demo default `OTP_HMAC_KEY` is local-only and must be overridden in production; the simulated delivery table intentionally contains demo codes for the separate local simulator. Rate limits/attempt tracking are database-backed for a single API instance, not distributed production protection.
- Workflow prompts, outcomes, options and evidence wording are proposed demo configuration in `workflow_config.py`, not supplied business policy. The legacy `POST /api/visits` endpoint remains for compatibility.
- No edit/delete endpoints for visits or commitments (only complete with a required outcome or reschedule an open follow-up with a required reason; completed follow-ups cannot be changed; plan items can be removed/reordered and dismissed suggestions restored).
- My Day suggestions are a transparent prioritisation aid only: no machine learning, forecasting, potential/recovery revenue estimation, route optimisation or automatic scheduling. Path/sequence optimisation of the ordered plan is not attempted.
- My Day plan items and dismissed suggestions are not shown in the shared Manager view. The Manager **Field activity** tab shows filtered structured visits, outcome counts/shares and open/overdue commitments with denominator definitions, deliberately without BDM leaderboards, trust/fraud scores, revenue attribution or AI advice; imported historical visits are counted separately from structured demo visits.
- No receivables/outstanding calculation, no demand forecasting, no route optimisation, no map/route services, no real SMS/WhatsApp/provider integration, no external APIs or CDN assets. Conversation transcription/AI review uses deterministic local mock providers only (no real speech recognition, no LLM) and outputs remain labelled suggestions, never proof or confirmed data.
- No merging of suspected duplicates; no fuzzy record linkage beyond the documented high-confidence rule.
- No live sync with the source CSVs; a changed dataset hash triggers an automatic re-import on the next startup, and `FORCE_REIMPORT=1` re-imports even when the hash is unchanged. User-entered demo data is preserved either way.
- SQLite is adequate for a single-node prototype; not intended for concurrent production traffic.
- Demo visit features intentionally small: one outcome tag + note per visit and up to 10 commitments per visit. Completed follow-ups list is capped at the 25 most recent.
