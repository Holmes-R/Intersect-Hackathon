# Visit Companion — BDM field app (hackathon prototype)

A mobile-first **Business Development Manager (BDM) visit companion** for an Apple iPhone distributor in Tamil Nadu. It turns the four supplied CSVs into a territory-scoped daily visit plan with **explainable rule-based suggestions**, a full pre-visit outlet brief, a guided field visit workflow (confirm outlet with live photo evidence → record conversation/outcome → action, follow-up and optional simulated shopkeeper OTP acknowledgement), a persistent follow-up loop, visit-detail review and a shared manager field-activity, evidence-review and data-quality view.

The visit-verification feature addresses a concrete field problem: self-reported visit logs and static QR labels make it easy to claim a visit happened, reuse an old shop photo, or record a visit from somewhere else. The prototype **reduces some fabrication opportunities** by requiring live browser-camera photo evidence, recording server timestamps and optional single-reading location metadata, flagging exact/perceptually similar duplicate photos and approximate location discrepancies for manager review, and supporting an optional shopkeeper OTP acknowledgement. It does **not** prove attendance or a conversation, eliminate collusion or image injection/replay, or detect every manipulated/reused image. Every signal stays independent; there is no combined trust score.

> **Demo prototype.** Authentication is simulated with a BDM selector and header-scoped manager access; it is not production access control. Billing values are recorded sales, not outstanding debt. Historical visits are imported, self-reported records, not verified attendance. Suggestions are deterministic rules, not machine learning or forecasts. The OTP provider is a local simulator: no real SMS/WhatsApp message is sent and no real owner phone number is contacted. Conversation transcription and AI intelligence use a clearly labelled deterministic local **mock provider** (not real speech recognition and not a production LLM) with no paid APIs; every AI insight, field suggestion and follow-up recommendation is reviewable and grounded in a cited transcript excerpt.

## Run it (one command)

**Prerequisite:** [Docker](https://docs.docker.com/get-docker/) with Docker Compose v2 (`docker compose version`). Nothing else needs to be installed — Python, Node and SQLite all run inside containers.

```bash
docker compose up --build
```

Then open **http://localhost:8080** and choose a demo BDM.

- The `api` container imports the CSVs from `Dataset/` (mounted **read-only**) into a SQLite database on the persistent `visit_data` volume. The `web` container serves the built React app and proxies `/api/*` to the API. The API is not published on the host.
- First start creates the database, imports the data and prints a summary in the logs. Later starts skip the import when the dataset is unchanged.
- Default demo business date is **2026-08-01** (the day after the data snapshot); latest reporting month **2026-07** is derived from the billing rows, not hard-coded.

### Everyday commands

| Task | Command |
| --- | --- |
| Start / rebuild | `docker compose up --build` (add `-d` to run in the background) |
| Stop containers (keep data) | `docker compose down` |
| Start again without resetting data | `docker compose up --build` (or `docker compose up`) |
| Reset demo DB and user-entered data | `docker compose down -v`, then `docker compose up --build` |
| Follow API logs | `docker compose logs -f api` |
| Force CSV re-import, preserving user data | `FORCE_REIMPORT=1 docker compose up -d` |
| Override demo business date | `DEMO_BUSINESS_DATE=2026-08-10 docker compose up -d` |
| Override conversation retention / max upload | `CONVERSATION_RETENTION_DAYS=90 CONVERSATION_AUDIO_MAX_UPLOAD_BYTES=10485760 docker compose up -d` |
| Configure transcription / AI providers | `TRANSCRIPTION_PROVIDER=mock CONVERSATION_INTELLIGENCE_PROVIDER=mock docker compose up -d` (defaults; pluggable provider interfaces in `backend/app/conversation_ai.py`) |
| Disable PII masking (not recommended) | `CONVERSATION_PII_REDACTION=0 docker compose up -d` (default masks phone numbers/emails as `[PHONE]`/`[EMAIL]`) |

**Persistence:** SQLite lives in the named volume `visit-companion_visit_data` at `/data/visit_companion.db`. Ordinary `docker compose restart`, `docker compose down` followed by `up`, image rebuilds and unchanged or forced CSV imports never clear the My Day plan/dismissals/rule settings, demo visits or follow-ups. Only removing the volume (for example `docker compose down -v`) resets them.

## What is in the app

| Screen | What it does |
| --- | --- |
| **BDM picker** (`/select`) | Clearly labelled **demo authentication**. Lists the 12 BDMs with normalized territory, phone usability and joining date. Choice is kept in `localStorage` (`visit-companion.demo-bdm.v1`) and sent as the `X-Demo-BDM` header. |
| **My Day** (`/today`) | Selected BDM and territory plus separate **demo business date** (planning clock) and **billing reporting period** (six supplied months, latest `2026-07`). **Follow-up actions due** section lists open commitments overdue or due today, with complete/reschedule controls. Persistent, reorderable day plan (move up/down, remove, open brief) and transparent rule-based suggestions with plain-language reasons, supporting values and point scores. Search and filters (all / reactivation / follow-up / in plan), reactivation-first ordering, dismissed-suggestions panel with restore, manual search over all accessible outlets, and collapsible configurable rule thresholds with full rule definitions. |
| **Outlet brief** (`/outlets/:code`) | Master profile (raw + normalized values), valid contact details, **Why this outlet is suggested** (current rule reasons, points, supporting values, plan/dismissal state), six-month recorded units & billing history, **month-over-month unit comparison** (OA0008: 51 → 33 units, −18 units / 35.3% decline; explicit “not comparable” for missing months or zero baseline), **latest recorded visit** clearly labelled historical/self-reported/not verified, **open commitments from new visits** shown separately, demo-app visits, imported historical visits, data quality flags, possible duplicates, and the **guided field visit workflow** with live camera capture, optional single location readings, duplicate/proximity review flags and optional simulated shopkeeper OTP acknowledgement. A static outlet QR label and these signals are supporting only, never proof of a conversation or physical presence. |
| **Printable labels** (`/labels`, or `/labels?outlet=OA0008`) | Local, outlet-specific demo QR labels generated in the browser with `qrcode` (no external QR service or CDN). Shows outlet identity, payload `VC1|OUTLET|<outlet_code>`, selected BDM and a “DEMO · not proof of visit” label; print CSS hides app chrome. |
| **Follow-ups** (`/follow-ups`) | Tabbed lists for **All open** (grouped overdue / due today / upcoming), **Due today**, **Overdue**, **Upcoming** and **Completed** (25 most recent), with counts and empty states. Each card opens the related outlet brief and originating structured visit, and can be marked complete with a required short self-reported outcome or rescheduled to a date on/after the demo business date with a required reason (previous due date, reason and timestamp are persisted). |
| **Visit details** (`/visits/:visitId`) | Read-only detail for a structured demo visit: outlet, BDM, outcome, blocker, order interest (not a fulfilled order), collection discussion (not verified payment), agreed action, responsible person, follow-up date, follow-ups created from the visit, authorised camera photo evidence with capture/receipt timestamps, location accuracy/distance/duplicate metadata, acknowledgement and manager review status, separate evidence signals with limitations, plus any attached conversation recording metadata/private playback, consent, labelled transcript/translation, AI summary/insights with cited excerpts, and BDM-accepted vs pending/rejected AI suggestions. AI context is labelled supporting only, not proof. Scoped to the demo BDM who owns the visit. |
| **Simulated shopkeeper** (`/simulated-shopkeeper`) | A clearly separated, intentionally simulated shopkeeper-device screen for the local hackathon demo. It shows simulated OTP deliveries with the visit summary and 4-digit demo code, labelled “SIMULATED” at every point. It is never embedded in the BDM workflow screen and sends no real messages. |
| **Manager** (`/manager`) | Shared demo screen with explicit `X-Demo-Manager: 1` image access. **Conversations** tab: filtered conversation intelligence review with aggregate tiles (recorded conversations, consent, transcripts, analyzed counts, grounded insights, accepted/pending/rejected suggestions and follow-up recommendations, open/completed conversation follow-ups, audio purged by retention), insights by category, product/model demand, recurring distributor issues with example excerpts, activity by BDM and by outlet, and a review queue with authorised private audio playback and full transcript/AI details; explicitly disclosed as supporting context only, never proof of attendance/sales/payment/authenticity. **Field activity** tab (default): filter by BDM, territory, outlet, date range (visit date and commitment due date), conversation outcome, acknowledgement status and review status; show evidence overview counts (visits with photo, location captured, simulated/real owner acknowledged, pending acknowledgement, duplicate photo warnings, location discrepancies, visits requiring review); show structured visits by outcome with counts and stated denominator; list structured visits with expandable agreed action, authorised camera photos, timestamps, accuracy/distance, duplicate results, OTP status, missing-evidence reasons, separate evidence signals and a manager review note/status form; list overdue and open commitments and outlets needing attention; keep imported historical visits counted separately and never mixed into structured totals. **Territories** tab: per-BDM outlet, imported visit and structured visit counts, open/overdue follow-ups. **Data quality** tab: dataset counts, missing/unusable values, unassigned outlets, 23 flagged possible duplicates with evidence, and latest import issue log. No leaderboards, combined trust scores, automatic BDM penalties, revenue attribution or visit-count performance ranking. |

### Demo access model (what it is and is not)

- Choosing a BDM simulates that BDM's session. The backend reads `X-Demo-BDM` and scopes queue, brief, follow-up and visit endpoints to that identity.
- A BDM can open briefs for outlets in their assigned territory and for outlets outside it where they already have a historical visit, demo visit or follow-up. Everything else returns `404`.
- A BDM can only complete, reschedule or resolve their own commitments, at the matching outlet.
- `GET /api/manager/summary`, `PATCH /api/manager/visits/{id}/review` and `GET /api/data-quality` are intentionally shared and not robustly scoped to one BDM; they are labelled as shared demo views. Manager photo retrieval accepts the demo header `X-Demo-Manager: 1`.
- There is **no password, token, session security or role enforcement**; only demo OTP resend/attempt limits and upload/size validation exist. Anyone can send any `X-Demo-BDM` or `X-Demo-Manager` value. Do not expose this demo to untrusted networks or put real personal data in it.

## My Day: explainable, configurable planning

My Day uses **deterministic rules, not machine learning**. Every suggestion lists its rule(s), plain-language explanation, supporting values and points; thresholds are saved per BDM and can be edited or restored to defaults on the screen.

| Rule | Category | Points | Trigger (defaults) |
| --- | --- | ---: | --- |
| Follow-up commitments due | Follow-up | 100 overdue · 80 due today · 60 due within window | Open follow-up due within 7 days of the demo business date (overdue included). |
| Previously billing, no recent record | Reactivation | 70 | Recorded billing in earlier months but no billing row in the recent 3 reporting months. |
| Significant unit decline between comparable months | Reactivation | 75 | Recorded units fell ≥25% between the latest two supplied reporting months, both with recorded rows and earlier units > 0. |
| Historically valuable, no recent recorded visit | Reactivation | 70 never visited · 65 gap | Total recorded value in the top 25% of the BDM's territory and no recorded visit for >30 days (or none on record). |
| No billing history to investigate | Reactivation | 50 | No billing rows in any supplied reporting month — absence of records, never confirmed zero. |

Configurable settings (with allowed ranges): follow-up window 7 days (0–60), recent months 3 (1–6), decline threshold 25% (1–100), visit gap 30 days (1–365), valuable top share 25% (1–100).

- **Ordering:** reactivation suggestions are listed before follow-up-only suggestions so active follow-ups do not crowd out reactivation opportunities; within each group, higher points first. Search and filters narrow the list without changing scores.
- **Plan and override:** add from suggestions or search all accessible outlets manually (labelled “Added manually by BDM”). Reorder with move up/down, remove any item, dismiss a suggestion (restorable in the Dismissed panel). Plan membership takes precedence over dismissal; removing a planned outlet returns it to suggestions if a rule still triggers.
- **Persistence:** plan order, dismissals and rule settings are stored in SQLite on the named volume and survive reloads, restarts, `docker compose down`/`up` and forced re-imports.
- **Data honesty:** a missing billing month is “no recorded billing”, never zero-filled; imported historical visits are self-reported records, never proof of attendance; no potential, recovery revenue or demand forecast is invented; credit terms never enter debt maths.
- **Outlet brief regression check:** for **OA0008** (BDM012), the brief shows June 2026 **51 units** → July 2026 **33 units** = **−18 units / 35.3% decline**, latest recorded visit `V03223` on `2026-07-29` labelled imported historical / self-reported / unverified, and the same rule reason with supporting values.

## Guided field visit workflow

The outlet brief opens a mobile-first demo workflow with the sequence **Confirm outlet → Obtain consent → Record conversation → Analyze Conversation → Review & edit → Confirm follow-up actions & save** (the consent/record/analysis steps are optional — a BDM can always skip recording and continue with manual visit notes). It is configurable from one place — `backend/app/workflow_config.py` — and is **proposed demo behaviour, not supplied business policy**.

1. **Confirm outlet.** Shows outlet code, name, town, owner and type before starting. Options:
   - **Outlet QR label:** scan with a camera where the browser supports `getUserMedia` + `BarcodeDetector`, or use the clearly labelled demo alternative (uses the selected outlet's stored payload) / paste a payload. Labels encode `VC1|OUTLET|<outlet_code>`; matching is validated server-side. Unknown, malformed or mismatched labels are rejected with explicit messages (a label for another outlet is never silently accepted).
   - **Manual confirmation** when the QR/camera is unavailable: a required short reason is stored and labelled self-reported, not independent verification.
   - **Live camera photo evidence (optional):** capture from the live browser camera (`getUserMedia`) in two categories: **BDM photo with visible outlet signage** or **Shop evidence**. The camera preview offers front/rear selection where the device supports it, catch/preview/retake/discard, and a single optional geolocation reading during frame capture. There is no gallery/file input in the standard workflow and no facial or biometric recognition. Each photo is uploaded against a short-lived server-issued capture session bound to BDM, outlet and visit draft; the server validates content type and image bytes, stores a server-generated filename outside public directories and records SHA-256 + perceptual dHash duplicate checks, client capture time, server receipt time, location metadata and approximate Haversine distance to stored outlet coordinates when available. Duplicate/similarity and outside-threshold results are **review flags, not proof of fraud**.
   - **Optional visit-level location fallback:** one reading (lat/lng/accuracy/timestamp) may be captured for visits without photos. If permission is denied or unavailable the visit continues with that status recorded; no coordinates are stored in those cases. There is no continuous tracking. Missing photo or location reasons can be recorded separately, and camera/geolocation failures never block recording a visit.
   - Each signal is labelled separately (QR matched / manual reason / camera photo available / location captured or missing / duplicate flag / self-reported record) with its limitation.
2. **Obtain consent, record conversation, transcribe and extract AI insights (optional).**
   - **Explicit consent first:** before the microphone can start, the BDM must confirm informed consent (verbal or written, optional note). Consent is stored server-side (`POST /api/conversations/consent`) and only then can a recording be uploaded; the API rejects recording creation without stored consent for the same demo BDM, outlet and visit draft. Consent text/version and notice are shown. Skipping recording keeps the manual notes fallback.
   - **Live device recording:** browser `MediaRecorder` from the live microphone with start/pause/resume/stop, timer, microphone status, live waveform and playback, plus delete. Permission denial, missing microphone, unsupported browser/context or interrupted tracks show clear errors and never block manual continuation. Audio stays on-device until stop, then uploads as multipart (`POST /api/conversations/recordings`, idempotent per draft, `201` new / `200` replay, max 25 MiB by default). The client auto-stops at 10 minutes; server max duration is configurable (`CONVERSATION_MAX_DURATION_SECONDS`, default 3600). Audio is stored privately under `CONVERSATION_AUDIO_DIR` (default `/data/conversations` on the persistent volume) and served only to the owning demo BDM or the demo manager header with `Cache-Control: private, no-store`.
   - **Analyze Conversation** prepares a transcript and extracts suggestions in one action. Open **View Transcript** to edit the text and refresh suggestions. Retries reuse saved transcripts.
   - **Editable transcription:** `POST /api/conversations/recordings/{id}/transcribe` uses the configured provider interface (`TRANSCRIPTION_PROVIDER`, default deterministic local **`mock`** scripted Tamil/English/Tanglish demo keyed off the audio SHA-256 — clearly labelled “not real speech recognition”, no paid API or external transmission). Transcript and English translation are editable (`PATCH .../transcript`); original provider output is kept for audit, Indian mobile numbers/emails are masked as `[PHONE]`/`[EMAIL]` where redaction is enabled, and editing a transcript marks existing analysis stale.
   - **Grounded AI insights and suggestions:** `POST .../analyze` uses the configured intelligence provider (`CONVERSATION_INTELLIGENCE_PROVIDER`, default local **`mock`** deterministic rule-based extractor — labelled “not a production LLM”). It extracts summary, customer requirements, opportunities, product/model enquiries, stock concerns, pricing objections, competitor mentions, payment/collection discussions, order interest, feedback, commitments and follow-ups, and every insight cites a transcript excerpt that must actually exist in the transcript; missing information is not invented. It also proposes workflow-field suggestions (outcome, notes, blocker, order interest, collection discussion, agreed action, responsible person, follow-up date) and follow-up recommendations (pricing, model availability, payment commitment, another visit, distributor escalation) with cited excerpts.
   - **BDM review and approval:** AI suggestions are shown separately from BDM-confirmed fields. Accept/edit/reject records the review action (`PATCH /api/conversations/suggestions/{id}`); accepting applies the BDM-edited value to the editable form fields, which the BDM still controls before saving. Accepting a follow-up recommendation (`PATCH /api/conversations/follow-up-recommendations/{id}`) creates or updates a persistent open follow-up commitment and fills the editable follow-up fields; when the visit is saved, the accepted follow-up attaches to that visit without duplicating the agreed action/follow-up. Rejections never create data. Recording/transcript/analysis can be deleted (`DELETE /api/conversations/recordings/{id}`), which removes audio/transcript/AI rows and clears the visit link while keeping BDM-confirmed visit fields and follow-ups.
   - **Retention:** audio bytes older than `CONVERSATION_RETENTION_DAYS` (default 180) are purged on API startup (`audio_purged_at`, `status = audio_purged`); metadata/transcript/analysis may remain labelled. This is a demo retention control, not a legal policy.
3. **Record conversation or outcome.** Choose one of four outcomes: **Conversation completed**, **Owner unavailable**, **Shop closed**, **Visit could not be completed**.
   - For a completed conversation the brief shows at most **five deterministic prompts** tailored to the normalized outlet type (General Trade, Mobile Specialist, Premium Reseller, Multi-Yard) and available billing context. It is labelled **“Proposed field-visit conversation template”** (`proposed-field-visit-v1`), not supplied policy; missing billing months are mentioned as “no recorded billing”, never zero.
   - Completed conversations require a note, main blocker, **order interest** (interest only, not a fulfilled order), **collection discussion** (discussion only, not verified payment or an outstanding balance), agreed action, responsible person and a follow-up date on/after the demo business date. Saving creates an open follow-up commitment in the same transaction and can optionally resolve existing open follow-ups at that outlet.
   - Unsuccessful outcomes need only the outcome (plus optional note and optional follow-up), and conversation-only fields are rejected by the API if sent.
4. **Action, acknowledgement and save.** Shows the agreed action/person/date, optional **simulated shopkeeper OTP acknowledgement** (completed conversations only), evidence preview and limitations. The saved visit stores `conversation_recording_id` for any consented conversation uploaded from that draft; visit summary/detail and manager conversation review return the conversation context labelled as AI/supporting only. Requesting an OTP sends a backend-generated random 4-digit code through the provider abstraction (currently the local simulator) to the separate `/simulated-shopkeeper` screen; the code is stored only as a keyed HMAC hash, expires after 5 minutes, is single-use, has attempt and resend limits, and is invalidated by resend or any change to the conversation summary. Unsuccessful outcomes save without an OTP. Saving is idempotent via a stable per-draft `client_request_id` (unique for `(bdm_code, client_request_id)`): double-taps, retries and browser resubmissions return the original visit with `idempotent_replay: true` instead of creating a duplicate. The post-save summary lists outlet, outcome, blocker, order interest, collection discussion, action, responsible person, follow-up date/ref, acknowledgement state, review status, attached photos and limitations.

### How the prototype reduces fabrication opportunities

- **Live capture instead of gallery upload:** standard workflow photos must be captured from the browser camera stream, with clear preview/retake and category labels. A browser camera cannot prevent every injection/replay attempt or prove who held the phone.
- **Server-side evidence handling:** short-lived capture sessions bind uploads to BDM/outlet/draft; the server validates MIME and image bytes, caps upload size/pixels, generates filenames, stores files under `/data/evidence` on the persistent volume and serves them only through authorised image retrieval.
- **Duplicate and reuse flags:** SHA-256 detects exact byte copies across all stored evidence (same visit, other outlet, other BDM, retries); 64-bit dHash flags similar images including resized/recompressed versions. Similarity is a review prompt, not proof, and edited/cropped/novel images may not be detected.
- **Single location reading with uncertainty:** stores lat/lng, accuracy, client capture time and server receipt time separately; uses Haversine against stored outlet coordinates only when they exist, accounts for reported accuracy against a configurable threshold, and never invents coordinates. GPS cannot distinguish adjacent outlets sharing a wall and is not continuous tracking.
- **Independent owner acknowledgement:** optional OTP bound to BDM/outlet/visit/conversation summary; simulated provider only in this demo. It is tracked separately from recording a visit and is labelled “Simulated owner acknowledgement”. It does not prove attendance or conversation, and a real provider is required for real independent acknowledgement.
- **Human review, not automatic guilt:** duplicate and location flags set `needs_review` for manager notes; there are no automatic BDM penalties, combined trust score, or fraud verdicts. Imported historical visits remain separate and unverified.

### OTP simulation steps (demo)

1. In a completed conversation, fill the conversation/action fields and click **Request shopkeeper OTP (simulated)**. The BDM screen shows only a masked registered contact (or “contact unavailable” when the outlet phone is missing/unusable) and a pending state — never the code.
2. Open **Open separate simulated shopkeeper screen** (or `/simulated-shopkeeper`) in another tab/window. It lists the simulated message with the reported visit summary and 4-digit demo code; it is marked SIMULATED and auto-refreshes.
3. Enter the 4-digit code in the BDM workflow and click **Verify OTP**. Success displays **Simulated owner acknowledgement** and still allows saving. Changing any summary field invalidates the prior acknowledgement and requires a fresh OTP.
4. Alternatively save without verification; pending, expired, unavailable or unacknowledged states are stored as separate statuses. No real SMS/WhatsApp is sent and no real phone contact occurs.

### Privacy, retention and security controls

- Evidence images are stored outside frontend/public directories under `EVIDENCE_DIR` (default `/data/evidence` inside the persisted volume) with server-generated UUID filenames; retrieval checks owning BDM scope or the demo manager header and returns private/no-store headers. There are no public image or owner-contact endpoints.
- Uploads are capped by `EVIDENCE_MAX_UPLOAD_BYTES` (default 5 MiB), accepted only as JPEG/PNG/WebP after declared-MIME and Pillow decode checks, limited to 40 MP, and stored with the smallest useful metadata. Logs avoid OTP/image contents; error responses avoid internal paths and PII.
- `EVIDENCE_RETENTION_DAYS` (default 365) purges expired evidence files/rows on API startup. OTPs use keyed HMAC-SHA256 (`OTP_HMAC_KEY`; override in production), default 5-minute TTL, 5 attempts, 30-second resend cooldown and 4 sends per visit. Only masked contact info is sent to the BDM; raw simulated deliveries live in the local simulated inbox table for the demo.
- **Demo-auth limitation:** `X-Demo-BDM` / `X-Demo-Manager` headers are not real authentication, can be spoofed by anyone who can reach the app, and manager endpoints are shared. This demo is not safe for public deployment or real personal data.

## Sales recommendations and offline visits

**What to discuss** on each outlet brief prioritizes the earliest open action, then uses the latest recorded units and month comparison to suggest questions about demand, pricing and replenishment. A missing month triggers an order-history check. Explicit zero units trigger a restart discussion. These are prompts for the BDM, never automatic commitments or assumed explanations.

1. Open the production build online on localhost or HTTPS. Select a BDM, add outlets to My Day and choose **Save plan offline**. Wait for the saved count. Previously opened briefs are cached too. The Vite development server does not install the offline shell.
2. Disconnect and reload My Day or an already saved outlet URL. Check the timestamp on the saved copy. Select manual confirmation, provide a reason, fill out the outcome and any follow-up, then choose **Queue visit offline**.
3. Reconnect with the same demo BDM selected. Pending visits retry on app startup, reconnect, every 30 seconds while open, or **Retry sync**. Review rejected entries from the sync banner. Check visit history for a single visit and its follow-up. The server assigns the demo business date at submission.
4. Run `cd frontend && npm test` for the sales, snapshot, retry and shell tests. Run `npm run build` for production assets including `sw.js`.

Only completed visit submissions are queued. QR validation, new photo/audio uploads, OTP, managing the plan and standalone edits to existing follow-ups need the API. Only use a trusted demo browser. Clearing site data deletes unsynced visits and saved copies.

**Printing labels:** open an outlet brief → **Open printable label**, or visit `/labels` for all accessible outlets. Labels say **DEMO** and “not proof of visit”; they only support confirming which outlet's label was used. Camera scanning requires a browser with camera access and QR `BarcodeDetector` support (for example Chrome on Android) over HTTPS or localhost. If unavailable, the workflow keeps the labelled demo alternative and manual confirmation visible. Location is optional; denying it never blocks a visit.

## Repository layout

```
.
├── Dataset/                    # Supplied CSVs — read-only input, never modified by the app
├── backend/
│   ├── app/
│   │   ├── config.py           # Env-driven paths / demo business date override
│   │   ├── db.py               # SQLite schema + connection helpers (WAL, foreign keys)
│   │   ├── normalize.py        # Explicit normalizers (town, phone, dates, status, etc.)
│   │   ├── importer.py         # Idempotent CSV → SQLite import + issue audit + CLI
│   │   ├── contracts.py        # Pydantic request/response contracts (typed API)
│   │   ├── workflow_config.py  # Central proposed workflow config: QR prefix, prompts, outcomes, evidence wording
│   │   ├── evidence_service.py # Private evidence storage/hashing/proximity, OTP provider/simulator, manager review
│   │   ├── conversation_ai.py  # Pluggable transcription/intelligence provider interfaces + deterministic local mock providers
│   │   ├── conversation_service.py # Consent gate, private audio storage/retention, transcription, PII masking, grounded analysis, review, manager aggregates
│   │   ├── service.py          # Scoped queries, My Day rule engine/brief, workflow save, mutations
│   │   └── main.py             # FastAPI app, demo-header dependency, routes
│   ├── tests/                  # 81 pytest tests (normalization, import, API, My Day, workflow, follow-ups, manager, verification, conversation recording/AI)
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── types.ts            # TS mirrors of backend contracts
│   │   ├── api.ts              # Fetch client (adds X-Demo-BDM, typed errors)
│   │   ├── utils.ts            # Formatting/label helpers
│   │   ├── components/         # Layout, VisitWorkflow (live camera/OTP), ConversationWorkflow (consent/mic/transcript/AI review), ConversationDetailCard, EvidencePhotos, follow-up/evidence cards, states
│   │   └── pages/              # Select, My Day, Outlet brief, Labels, Follow-ups, Visit detail, Manager, Simulated shopkeeper
│   ├── Dockerfile              # Node build → nginx runtime
│   └── nginx.conf              # Static SPA + /api reverse proxy
├── docs/
│   ├── DATA_HANDLING.md        # Normalization, import policy, My Day rules, assumptions
│   └── API.md                  # Endpoint reference
├── docker-compose.yml
└── README.md
```

## Data pipeline at a glance

The supplied files are **never edited**; the read-only mount enforces this in Compose.

| File | Rows | Handling |
| --- | ---: | --- |
| `bdms.csv` | 12 | Upserted by `BDM Code`. Territory resolved through the same town normalizer; joins elsewhere always use codes. |
| `outlets.csv` | 820 | Upserted by `Outlet Code`. Raw and normalized values retained; flagged values stored as issues, never guessed. |
| `billing-monthly.csv` | 2,142 | Replaced atomically on re-import, joined by `Outlet Code`. Unique `(outlet, month)`; conflicting duplicates keep the first row and are flagged; orphans/invalid rows skipped and flagged. |
| `visit-log.csv` | 5,904 | Replaced atomically on re-import, joined by `BDM Code` + `Outlet Code` (names are not used for joining). Orphans/invalid dates/flags recorded. |

- **Idempotent import:** A composite SHA-256 of the four files is stored in `meta`. On startup, an unchanged hash skips the import. `--force` re-imports into source-owned tables without touching `app_visits`, `commitments`, `my_day_plan_items`, `my_day_dismissals`, `my_day_rule_settings` or `import_runs` history. Re-importing the supplied data repeatedly yields identical source counts.
- **Raw + normalized:** original strings (including phones as text) are kept beside normalized fields. Dates are parsed only from explicitly supported formats: `YYYY-MM-DD`, day-first `DD/MM/YYYY` (also `D/M/YYYY`), and `DD-Mon-YY(YY)` only for Outlets `Onboarded`. Ambiguous/invalid values are flagged, not guessed.
- **Territory assumption:** outlets are assigned to a BDM by matching normalized outlet town to the BDM's normalized territory (40 raw spellings → 12 cities). There is no explicit outlet→BDM field in the source. Unmatched towns or towns claimed by multiple BDMs go to an explicit unassigned group and are excluded from BDM territory views. In the supplied data all 820 outlets map cleanly.
- **Billing semantics:** a month with no billing row is shown as **“No recorded billing”** with null values, never filled with zero. Explicit `0 units / ₹0` rows are shown as **“Explicit zero”**. Billing is recorded sales and is not combined with credit terms to compute outstanding debt. Outlet master status is kept separate from billing activity.
- **Latest reporting month** is derived from `MAX(month)` in billing rows (`2026-07`); **data as-of** is `2026-07-31`; demo business date defaults to the next day (`2026-08-01`) so “recent visit” rules stay meaningful.
- **Historical vs demo visits:** imported visits live in `historical_visits` and are always labelled imported/unverified. New entries go to `app_visits` and are clearly labelled as demo app entries. Completing a follow-up or logging a visit never edits the historical log.
- **Suspected duplicates:** 23 outlets (`OA0798`–`OA0820`) are flagged against earlier records when they share normalized town, base name (ignoring a trailing “- Branch”) and at least one of: normalized phone, exact coordinates, or owner + onboarding date. They are **not merged**; evidence is shown in the brief and manager view.

See [`docs/DATA_HANDLING.md`](docs/DATA_HANDLING.md) for the complete rules and assumptions, and [`docs/API.md`](docs/API.md) for endpoints.

## Priority score (explainable, rule-based)

Scores are transparent sums; there is no machine learning and no prediction. Every outlet card lists the reasons and points.

| Signal | Points |
| --- | ---: |
| Open follow-up overdue (earliest due before demo business date) | 100 |
| Follow-up due today | 80 |
| Follow-up due within 3 days | 55 |
| Any other open follow-up | 25 |
| Billing lapsed: prior recorded months exist but none in the last 3 supplied months | 45 |
| Recorded value down ≥25% in the last 3 months vs earlier months (≥2 recorded months in each window; missing months excluded, not zero-filled) | 35 |
| No recorded visit in >30 days (30 if >45 days) | 30 / 20 |
| Never any recorded visit for this BDM at this outlet | 30 |
| Only 1 of the last 3 months has a recorded billing row | 20 |
| Top-quartile recent recorded value within the BDM's scope **and** a visit gap >30 days / no recorded visit | 25 |
| No recorded billing at all (15 points, because absence may mean missing records rather than no sales) | 15 |

“Last recorded visit” uses the later of the selected BDM's historical visits and demo app visits. The score is a prioritisation aid only; reasons are always shown so the BDM can judge.

## Verification performed

| Check | Result |
| --- | --- |
| Backend test suite: `/tmp/opencode/venv/bin/python -m pytest -q backend/tests` (fresh venv with `requirements-dev.txt`/updated requirements) | **81 passed, 1 warning** (Starlette/httpx deprecation warning) — original 69 cover date/phone/status/credit normalization, joins by code, orphans/conflicts, idempotent re-import, user-data preservation, API scoping, billing “no recorded billing” semantics, visit/follow-up lifecycle, persistence, business-date override, manager/data-quality, My Day rules/plan/dismiss/restore/persistence, workflow prompts/QR/idempotency/unsuccessful outcomes, follow-up loop and manager filters; 8 verification tests cover capture-session scope and expiry, evidence upload content/type/size/path validation and image retrieval authorization, proximity edge cases (within/outside/poor accuracy/missing location/missing outlet coordinates), exact/perceptual duplicate flags across visits/BDMs, client evidence binding/rejection, OTP generation/masking/no-leak/verify/expiry/attempt lock/resend invalidation/summary change/scope/replay, unusable contact handling, unsuccessful saves without OTP, simulated inbox separation and manager evidence counts/filters/review notes; 4 conversation tests cover consent gate/scope/private audio authorization/idempotent upload/type+size validation, deterministic mock transcription/PII masking/editable transcript+stale analysis/grounded insights/review actions, visit save binding/accepted follow-up attach/manager conversation filters+aggregates/delete preservation, retention purge and custom provider interfaces. |
| Conversation workflow frontend type-check + production build: `cd frontend && npm run build` | Passed (`tsc --noEmit` + Vite build) after adding consent/record/analysis UI, conversation detail playback, manager Conversations tab and styles. |
| Frontend type-check + production build: `cd frontend && npm run build` | Passed (`tsc --noEmit` + Vite build). |
| Clean Docker start: `docker compose down -v` then `docker compose up --build -d` | Both services healthy; startup import produced 12 BDMs, 820 outlets, 2,142 billing rows, 5,904 historical visits, 23 suspected duplicates, 32 issues; `/api/health` OK through nginx on `:8080`. |
| Import idempotency | Second startup with unchanged data skips import (`Dataset unchanged; import skipped`); forced `FORCE_REIMPORT=1` re-import ran again (`run_id: 2`, 5904 visits / 2142 billing rows unchanged). |
| Persistence & non-reset | BDM012 plan (`OA0042`, `OA0008`, manual `OA0616` in order) survived `docker compose restart`, forced re-import, and `docker compose down` + `up`; source counts stayed 5,904 / 2,142. Demo visits + follow-ups also verified to persist across restart/forced re-import/down-up. |
| Docker API/UI verification — visit evidence, OTP and manager review (current build, clean DB) | Against `http://localhost:8080/api` with `X-Demo-BDM: BDM012`: created capture session for OA0008; uploaded a generated JPEG with single location reading at stored outlet coordinates → `within_threshold`, `duplicate_status=none`; identical retry returned `200 idempotent_replay=true`; second capture of same bytes flagged `exact_duplicate` of `EV-00001`; manager image retrieval `200 image/jpeg` with `cache-control: private, no-store` and `x-content-type-options: nosniff`, while no-auth, other-BDM and other-manager values returned `403`; files stored only under `/data/evidence` (2 files) and 0 images in nginx web root. Requested simulated OTP → pending, masked phone `+91 ****** 5474`, no `otp_code` in BDM response; separate simulated inbox showed code with SIMULATED notice; verified → `simulated_acknowledged`; saved visit with both evidence IDs → `201`, `needs_review` due duplicate flag, `acknowledgement_status=simulated_acknowledged`, 2 photos, OTP string absent from save response; idempotent replay → `200 idempotent_replay=true`; manager filter `needs_review`/outlet showed counts 1 visit, 1 with photo, 1 simulated acknowledgement, 1 duplicate warning, 1 requiring review; saved review note `reviewed_concern` → requiring review 0 under `reviewed_concern`; visit detail returned 2 photos and review status. |
| Persistence after verification extension | After `docker compose restart`, `/api/health` OK through nginx, demo visit `APP-00001` still had `simulated_acknowledged`, `reviewed_concern`, 2 photos, and authorised evidence image still returned `200`. |
| Dataset integrity | SHA-256 of all four files in `Dataset/` unchanged (`sha256sum` matches the list below). |
| Earlier browser flows — planning, original workflow, follow-up and manager tabs (Playwright before verification extension) | The three rows below record earlier browser checks on preceding commits; they were not rerun as new-camera/OTP browser tests in this extension. Current extension checks are the Docker API verification and backend verification tests above. |
| Browser flow — planning & brief (Playwright, 390×844 mobile + 1280×950 desktop) | Selected BDM012 Yuvaraj (Salem) → My Day shows demo date vs reporting period, 47 reactivation suggestions → search OA0008 confirms reasons + supporting values (Jun 51 → Jul 33, −18 units, 35.3%) → add to plan, add second outlet, reorder, reload → manual add `OA0616` labelled “Added manually by BDM” → dismiss `OA0207`, open Dismissed panel, restore → change decline threshold to 40% hides `OA0252`, restore defaults brings it back → reload keeps plan; OA0008 brief shows hero/contact/dates, “Why this outlet is suggested”, latest visit `V03223` labelled historical import/unverified, open-commitments-from-new-visits section, MoM comparison block and 6-month grid; OA0321 and OA0001 edge comparisons verified via API (`not_comparable_zero_baseline`, `not_comparable_missing_month`). |
| Browser flow — guided workflow (Playwright, clean DB, mobile 390×844 + desktop) | On OA0008: printable label page renders local QR + `VC1\|OUTLET\|OA0008`; mismatch `OA0001` and unknown `OA9999` rejected with clear messages; camera-unavailable message + labelled demo label alternative accepted; optional location captured; 5 prompts shown with proposed-template notice; conversation completed save first hit a simulated 500 → **Retry save** succeeded with draft retained and later cleared; summary shows outcome, blocker, order interest, collection discussion, agreed action, responsible person, follow-up ref/date, labelled evidence signals and limitations; refresh mid-workflow restored step/fields with notice. On OA0042: manual confirmation reason + **actual denied geolocation** allowed visit to continue; **Shop closed** required no conversation answers; double-tap on saving (second click fired synchronously in page) left the button disabled “Saving…” and created **exactly one** visit; summary showed self-reported/manual evidence, denied location and “Not applicable for this outcome”. Replay through API verified by backend tests. **0 unexpected console errors, 0 page errors** (only intentional 422/500 responses). |
| Browser flow — follow-up loop & manager field activity (Playwright, clean DB, mobile 390×844) | Seeded via public API: one QR+captured-location visit, one manual+denied-location visit due today, one closed-shop visit and one demo-QR visit for another BDM, plus two overdue commitments seeded via SQL. My Day **Follow-up actions due** showed 3 cards (2 overdue + due today); completed the due-today card with required outcome (empty outcome blocked) and it left the due list. Follow-ups tabs showed All open 3 (Overdue 2 / Due today 0 / Upcoming 1) + Completed 1; completed card displayed the stored outcome; rescheduled an overdue item to 04 Aug with required reason (empty reason blocked) and persistence showed previous due date + reason; originating visit link opened `/visits/:id` with separate QR / browser-location / self-reported evidence labels and limitations. Manager **Field activity**: unfiltered showed 4 structured visits recorded vs 5,904 imported historical (separate counts), outcome shares 50.0% / 25.0% / 25.0% over denominator 4, and expandable details showed QR/location/manual signals separately. BDM012 filter showed 3 structured visits, 66.7% conversation-completed, 1 overdue, 1 outlet needing attention, and excluded the completed commitment; territory filter kept only that territory’s structured visits; client/server date validation rejected reversed ranges and returned empty state with undefined (“—”) shares for 30–31 Jul. **0 console errors, 0 page errors.** |

### Dataset SHA-256 (must remain unchanged)

```
8b7abdd127aa2d72d851f95ee62ee89002ca95595f08a44213a45e5ff1e7478f  Dataset/outlets.csv
982156716c8f816d48f05332c5dcbdc9fd85c81bc311df280d9cf5e58e0f19ba  Dataset/billing-monthly.csv
cdbf62ce5ab4a9178c97d4ea4f03930282db3cc6866bd3ee48da0a1692d2c2f4  Dataset/visit-log.csv
1647e504bf58eba11f7dbb4af7a33f75702fedeb1a42c474b00a2a9e93e7339e  Dataset/bdms.csv
```

## Local development (optional)

Docker Compose is the supported startup. For active development:

```bash
# Terminal 1 — API on :8000
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
DATASET_DIR=../Dataset DATABASE_PATH=./data/visit_companion.db \
  uvicorn app.main:app --reload --port 8000

# Terminal 2 — Vite dev server on :5173 (proxies /api to :8000)
cd frontend
npm install
npm run dev
```

Run backend tests with `python -m pytest -q` from `backend/` (uses temporary databases and the read-only real dataset).

## Production requirements (not implemented in this prototype)

- Replace `X-Demo-BDM` / `X-Demo-Manager` with real authentication, role-based authorization, per-outlet/BDM object-level checks, CSRF protection, secure session/token handling and an immutable audit log.
- Integrate a real SMS/WhatsApp OTP provider via the `OtpProvider` abstraction, protect provider credentials, avoid plaintext simulated inboxes, add distributed rate limiting/lockouts and verified registered-contact management.
- Replace the mock transcription/intelligence providers with reviewed, consented, region-appropriate speech/LLM services only after explicit authorisation and data-processing agreements; encrypt audio/transcripts at rest and in transit, enforce per-user access/audit logging, add configurable deletion/legal hold, broader PII redaction and clear AI limitation notices. Never transmit recordings externally without authorisation.
- Harden conversation consent capture (purpose, retention notice, withdrawal/erasure workflow) and validate legal basis for recording conversations in each market.
- Move evidence files from local disk to encrypted private object storage with signed short-lived access, malware/content scanning, server-side metadata stripping, key management, backup and retention/legal-hold workflows. Use a production database with concurrency and transaction isolation, plus reverse-proxy request size/rate limits.
- Add HTTPS-only deployment (required for browser camera/geolocation), CSP/security headers, monitoring/alerting, privacy notice/consent, data minimisation, DSR/erasure workflow, and independent security/privacy review. Treat all duplicate/proximity/OTP signals as review prompts, never automated fraud determinations or penalties.
- Validate whether the organisation is permitted to process location, imagery and phone metadata under applicable law; avoid capturing people/facial images where not necessary.

## Known limitations and deliberate non-goals

- **Demo-only identity:** no real authentication, authorisation hardening, audit trail of who logged in, CSRF protection, or secrets management. Manager/data-quality endpoints are intentionally unscoped and public to the demo network.
- **Single-node SQLite:** correct for this prototype and Docker volume persistence, not for concurrent multi-instance production use. Only one API process is run.
- **Fixed snapshot & derived demo date:** the data ends 2026-07-31 while the calendar is later; the app uses the data-relative demo business date 2026-08-01 (labelled and overridable) rather than the wall clock. There is no live GPS, route optimisation, mapping or traffic data. My Day plan rows are keyed to the demo business date, so overriding `DEMO_BUSINESS_DATE` opens a separate plan for that date and leaves earlier plan rows stored.
- **Rule-based planning only:** My Day suggestions are transparent threshold rules (not machine learning, lead scoring, demand forecasts or potential/recovery revenue estimates). Plan order is manual; the app does not compute an optimal route or visit sequence. Plan items and dismissals are not surfaced in the shared Manager view. Manager field activity reports recorded visit outcomes and open/overdue commitments without BDM leaderboards, trust scores, visit-count ranking, revenue attribution or AI-generated advice.
- **Conversation AI is demo-only and reviewable:** the only configured transcription provider is a deterministic local mock returning scripted Tamil/English/Tanglish samples keyed by audio SHA-256 — it performs **no real speech recognition**. The default intelligence provider is a deterministic local rule-based extractor — **not a production LLM** — and only produces insights/suggestions whose cited excerpt exists in the transcript. AI output may be incomplete or wrong; BDM acceptance and BDM-confirmed visit fields are stored separately and AI context is never proof of attendance, a sale, a payment or authenticity. Audio/transcripts are stored locally and never sent to an external service by this demo; PII masking covers Indian mobile numbers and emails only. Consent acknowledgements, transcripts, audio and provider labels are self-reported/demo-local and headers are spoofable; there is no encryption at rest, key management or production privacy/consent compliance workflow.
- **No receivables / debt:** billing values are recorded sales and credit terms are plain terms; outstanding amounts, ageing and collections targets cannot be derived from the supplied files.
- **Historical visit quality:** imported visits are self-reported and may contain same-day duplicates, overlapping intervals or implausible sequences (for example, many visits recorded within minutes). They are imported as supplied and labelled unverified; they are not proof of attendance.
- **Manager metric limits:** Manager field activity is a shared demo view with no production access control. Structured demo visits are self-reported records (“visit recorded” is not “visit verified”) and are always counted separately from imported self-reported historical visits. Evidence counts are independent signals with no combined trust score; duplicate and location flags are review prompts, not fraud findings, and review notes do not automatically penalize a BDM. Shares use structured visits recorded in the selected filters as the denominator and are undefined when that denominator is 0. Outlets needing attention means outlets with at least one open commitment overdue or due today in scope, not a risk score. The UI lists up to 200 matching structured visits and states when truncated. Conversation outcome/acknowledgement/review filters apply to structured visits only and are stated in the UI; BDM/territory/outlet/date filters also scope commitments and imported history counts.
- **No automatic deduplication:** the 23 suspected duplicates stay as separate outlets; merging requires business confirmation. Master rows are upserted by code on re-import; codes removed from a future dataset would be retained to avoid breaking user-entered references (not applicable to the fixed supplied files).
- **Billing omission ambiguity:** 328 outlets have no recorded billing rows (327 of them have imported visits) and 41 rows are explicit zeros. The app cannot tell whether missing months mean no sales or missing records, so it does not zero-fill or impute them and says so in the UI.
- **Scope of writes:** guided workflow visits/evidence, OTP challenges and manager review notes can be created/updated; follow-ups can be completed with a required outcome or rescheduled with a required reason (only open ones), but there is no edit/delete for recorded visits, no multi-user sync, no notifications/reminders, no full offline mode, and no export. Completed follow-ups cannot be edited or rescheduled. Uploaded/attached evidence drafts are recovered by stored evidence IDs; raw preview blobs live only in the current page memory and are not persisted for offline retry. The legacy simple visit endpoint/form remains in the API for compatibility; the brief uses the guided workflow.
- **Visit evidence limits:** a static QR label only confirms which label payload was validated — it does not prove physical presence or a conversation. Camera QR scanning depends on browser `BarcodeDetector`; live photo capture depends on `getUserMedia` over HTTPS/localhost and camera permission, and works with front/rear selection only where the browser/device supports it. There is no gallery upload in the standard workflow, no facial/biometric recognition, and no guarantee against all image injection or replay (for example a photo of a screen, pre-recorded video, compromised device or determined collusion). Server hashing cannot detect all manipulation, cropping, generative edits or novel reused images; similar-image flags are prompts for manager review, not proof of fraud. Each photo's location is a single device-reported GPS reading (not continuous tracking, can be spoofed/disabled, and GPS cannot reliably distinguish adjacent outlets sharing a wall); outside-threshold flags are review prompts only. Missing outlet coordinates produce no distance and are never invented. Conversation answers and outcomes remain self-reported. Order interest is not a fulfilled order, collection discussion is not verified payment, and no outstanding balance is generated.
- **OTP/demo acknowledgement limits:** the only configured provider is a local simulator that stores demo OTPs in a separate simulated inbox; no real SMS/WhatsApp is sent and no real owner phone is contacted. A simulated acknowledgement is labelled as such and is not real independent owner verification. Even with a real provider, an OTP only indicates whoever held/received the registered contact shared a code for the shown summary; it does not prove physical attendance or that a conversation occurred, and phone numbers may be outdated/shared. Rate limits are in-process/database-backed for a single API instance, not a distributed production rate limiter. Demo auth headers are spoofable and manager endpoints are unscoped.
- **Device storage:** saved briefs and pending visits stay in this browser. Browser data is unencrypted and may be evicted. Demo profiles are a scoping convention, not access control.
- **Duplicate scope edge cases:** a BDM can access cross-territory outlets only if they already have a record there; browsing or searching outside that is not supported. Priority quartile thresholds are computed within the current scope (My territory vs Include linked).
- **No external services or CDNs:** the frontend bundles everything locally and uses system fonts, so the UI is fully self-contained.

## What we would do next

1. **Pilot the BDM workflow in the field (2–3 BDMs, one territory).** Time a real counter visit with the phone in hand, review whether the five type-specific prompts are the right five with sales leadership, and measure whether the brief and follow-up capture save the BDM time. Anything the BDM skips under pressure should be redesigned before it reaches the manager dashboard.
2. **Connect receivables and payment records from the ERP/ledger.** The supplied files contain no outstanding balances, so the app deliberately records only a collection *discussion*. With a real ledger feed, show verified outstanding amounts and payment postings next to the visit, with clear “as of” timestamps.
3. **Replace demo identity with real authentication and audit.** Per-BDM login, role permissions (BDM vs manager vs admin), immutable audit trail for edits/voids, and secure handling of any personal data. The `X-Demo-BDM` selector is not production access control.
4. **Extend offline coverage.** Add protected device storage, media uploads and background delivery while the app is closed.
5. **Improve outlet identification for shared-wall markets such as Madurai.** Combine verified outlet coordinates/trade licence details, an owner-confirmed check or one-time outlet setup, and a duplicate/shared-premises review workflow. Keep suspected duplicates separate until the business confirms; do not rely on a static QR label alone as proof of a visit.
6. **Add visit corrections and manager review.** A BDM should be able to request an edit/void for a mistaken entry with an audit reason, and a manager should be able to review flagged anomalies (for example repeated short visits or repeated manual confirmations) without turning the tool into surveillance.
7. **Beat planning and follow-up reminders.** Turn the ordered My Day plan into a weekly beat with route-aware grouping and reminders, while keeping the planning rules transparent and configurable. Track follow-up SLA and coverage of priority outlets, not just visit counts.
8. **Production data operations.** Add CSV validation preview before import, duplicate resolution for the 23 flagged outlets, monitoring/alerts for missing monthly billing rows, and a small analytics layer for territory trends with no invented potential or recovery revenue.

## Demo video outline (about five minutes)

The submission video can be recorded from a clean `docker compose up --build` start. Suggested flow:

1. **0:00–0:40 — Problem and approach.** BDM first; visit logs are self-reported; ~800 outlets, ~290 billing in a month. Show the one-command start and open `http://localhost:8080`.
2. **0:40–1:30 — Select BDM012 (Yuvaraj, Salem).** Point out the separate demo business date (`01 Aug 2026`) and billing reporting month (`Jul 2026`), then show My Day suggestions and plain-language reasons. Add **OA0008** to the plan.
3. **1:30–2:30 — Open OA0008, one supplied row.** Show the June 2026 **51 units** → July 2026 **33 units** decline (−18 units, **35.3%**), the six-month history, missing-vs-explicit-zero honesty, latest recorded visit `V03223` labelled imported/self-reported/unverified, and open commitments from new visits shown separately.
4. **2:30–3:50 — Guided workflow and evidence.** Confirm OA0008 with its printable QR label (or clearly labelled demo alternative if the camera is unavailable), capture a live BDM/shop photo with optional single location, record a conversation with the five proposed prompts, select order interest and collection discussion, and enter an action/responsible person/date. Request the simulated shopkeeper OTP, open the separate `/simulated-shopkeeper` screen, enter the demo code (or save without acknowledgement), and save. Show the summary with separate evidence signals, acknowledgement status and limitations.
5. **3:50–4:35 — Manager review and challenge the evidence.** Open Manager → Field activity, filter by outcome/review status, expand the visit to see authorised photos, client/server timestamps, accuracy/distance, duplicate flags, OTP status and add a review note. Explain that duplicate/location flags are review prompts, simulated OTP is not real owner verification, GPS cannot separate shared-wall outlets, and none of this is fraud-proof.
6. **4:35–5:00 — What we deliberately left out.** No receivable/outstanding balance or verified payment calculation, no real SMS/provider integration, no full offline sync or production access control. Mention production requirements and next steps in the README.

## API and data notes

- API reference: [`docs/API.md`](docs/API.md) — base URL `/api`, interactive docs at `/api/docs` (OpenAPI JSON at `/api/openapi.json`) when the API is running.
- Data rules and assumptions: [`docs/DATA_HANDLING.md`](docs/DATA_HANDLING.md).
- Typed contracts live in `backend/app/contracts.py` and are mirrored in `frontend/src/types.ts`.

## Help Center

Open **Help** on any BDM or manager screen. A drawer opens on the current topic. The question marks beside individual actions open more specific help. **Take a guided tour** steps through related topics and highlights matching controls when they are present. **Read full guide** opens a separate tab so the visit stays open.

The standalone [Help Center](http://localhost:8080/docs) works without selecting a BDM. Search with Ctrl/Cmd+K, switch between English and Tamil, or copy a section link with #. Each language is saved separately in browser Cache Storage after its first successful load. Offline reopening requires the production app shell on localhost or HTTPS. Feedback needs a connection. Developer Swagger remains at `/api/docs`.

Edit `backend/app/documentation/content.txt` to maintain the shared guide catalog. Each page starts with `# slug|English title|Tamil title`. Each topic uses `id|English title|Tamil title` and the next line contains `English description|Tamil description`. Keep slug and id stable for deep links. Update version metadata in the module and restart/rebuild the API. The next guide load refreshes the saved copy. See [API reference](docs/API.md).
