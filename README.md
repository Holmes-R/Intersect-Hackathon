# Visit Companion — BDM field app (hackathon prototype)

A mobile-first **Business Development Manager (BDM) visit companion** for an Apple iPhone distributor in Tamil Nadu. It turns the four supplied CSVs into a territory-scoped daily visit plan with **explainable rule-based suggestions**, a full pre-visit outlet brief, a guided field visit workflow (confirm outlet → record conversation/outcome → save outcome & follow-up), a persistent follow-up loop (complete with an outcome or reschedule with a reason), visit-detail review and a shared manager field-activity/data-quality view.

> **Demo prototype.** Authentication is simulated with a BDM selector; it is not production access control. Billing values are recorded sales, not outstanding debt. Historical visits are imported, self-reported records, not verified attendance. Suggestions are deterministic rules, not machine learning or forecasts.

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

**Persistence:** SQLite lives in the named volume `visit-companion_visit_data` at `/data/visit_companion.db`. Ordinary `docker compose restart`, `docker compose down` followed by `up`, image rebuilds and unchanged or forced CSV imports never clear the My Day plan/dismissals/rule settings, demo visits or follow-ups. Only removing the volume (for example `docker compose down -v`) resets them.

## What is in the app

| Screen | What it does |
| --- | --- |
| **BDM picker** (`/select`) | Clearly labelled **demo authentication**. Lists the 12 BDMs with normalized territory, phone usability and joining date. Choice is kept in `localStorage` (`visit-companion.demo-bdm.v1`) and sent as the `X-Demo-BDM` header. |
| **My Day** (`/today`) | Selected BDM and territory plus separate **demo business date** (planning clock) and **billing reporting period** (six supplied months, latest `2026-07`). **Follow-up actions due** section lists open commitments overdue or due today, with complete/reschedule controls. Persistent, reorderable day plan (move up/down, remove, open brief) and transparent rule-based suggestions with plain-language reasons, supporting values and point scores. Search and filters (all / reactivation / follow-up / in plan), reactivation-first ordering, dismissed-suggestions panel with restore, manual search over all accessible outlets, and collapsible configurable rule thresholds with full rule definitions. |
| **Outlet brief** (`/outlets/:code`) | Master profile (raw + normalized values), valid contact details, **Why this outlet is suggested** (current rule reasons, points, supporting values, plan/dismissal state), six-month recorded units & billing history, **month-over-month unit comparison** (OA0008: 51 → 33 units, −18 units / 35.3% decline; explicit “not comparable” for missing months or zero baseline), **latest recorded visit** clearly labelled historical/self-reported/not verified, **open commitments from new visits** shown separately, demo-app visits, imported historical visits, data quality flags, possible duplicates, and the **guided field visit workflow**. Optional browser location and a static outlet QR label are recorded as separate supporting signals, never as proof of a conversation or physical presence. |
| **Printable labels** (`/labels`, or `/labels?outlet=OA0008`) | Local, outlet-specific demo QR labels generated in the browser with `qrcode` (no external QR service or CDN). Shows outlet identity, payload `VC1|OUTLET|<outlet_code>`, selected BDM and a “DEMO · not proof of visit” label; print CSS hides app chrome. |
| **Follow-ups** (`/follow-ups`) | Tabbed lists for **All open** (grouped overdue / due today / upcoming), **Due today**, **Overdue**, **Upcoming** and **Completed** (25 most recent), with counts and empty states. Each card opens the related outlet brief and originating structured visit, and can be marked complete with a required short self-reported outcome or rescheduled to a date on/after the demo business date with a required reason (previous due date, reason and timestamp are persisted). |
| **Visit details** (`/visits/:visitId`) | Read-only detail for a structured demo visit: outlet, BDM, outcome, blocker, order interest (not a fulfilled order), collection discussion (not verified payment), agreed action, responsible person, follow-up date, follow-ups created from the visit and separate evidence signals with limitations. Scoped to the demo BDM who owns the visit. |
| **Manager** (`/manager`) | Shared, **unscoped** read-only demo screen. **Field activity** tab (default): filter by BDM, territory and date (visit date and commitment due date); show newly recorded structured visits by outcome with counts and share of structured visits recorded (denominator stated); list structured visits with expandable agreed action and separate evidence signals; list overdue and open commitments; list outlets needing attention (≥1 open commitment overdue or due today); keep imported historical visits counted separately and never mixed into structured totals. **Territories** tab: per-BDM outlet, imported visit and structured visit counts, open/overdue follow-ups. **Data quality** tab: dataset counts, missing/unusable values, unassigned outlets, 23 flagged possible duplicates with evidence, and latest import issue log. No leaderboards, trust scores, revenue attribution or visit-count performance ranking. |

### Demo access model (what it is and is not)

- Choosing a BDM simulates that BDM's session. The backend reads `X-Demo-BDM` and scopes queue, brief, follow-up and visit endpoints to that identity.
- A BDM can open briefs for outlets in their assigned territory and for outlets outside it where they already have a historical visit, demo visit or follow-up. Everything else returns `404`.
- A BDM can only complete, reschedule or resolve their own commitments, at the matching outlet.
- `GET /api/manager/summary` and `GET /api/data-quality` are intentionally shared and not scoped to one BDM; they are labelled as a shared demo view.
- There is **no password, token, session security, rate limiting or role enforcement**. Anyone can send any `X-Demo-BDM` value. Do not expose this demo to untrusted networks or put real personal data in it.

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

The outlet brief opens a mobile-first, three-step demo workflow. It is configurable from one place — `backend/app/workflow_config.py` — and is **proposed demo behaviour, not supplied business policy**.

1. **Confirm outlet.** Shows outlet code, name, town, owner and type before starting. Options:
   - **Outlet QR label:** scan with a camera where the browser supports `getUserMedia` + `BarcodeDetector`, or use the clearly labelled demo alternative (uses the selected outlet's stored payload) / paste a payload. Labels encode `VC1|OUTLET|<outlet_code>`; matching is validated server-side. Unknown, malformed or mismatched labels are rejected with explicit messages (a label for another outlet is never silently accepted).
   - **Manual confirmation** when the QR/camera is unavailable: a required short reason is stored and labelled self-reported, not independent verification.
   - **Optional browser location:** a single reading (lat/lng/accuracy/timestamp) may be captured. If permission is denied or unavailable the visit continues with that status recorded; no coordinates are stored in those cases. There is no continuous tracking and no matching against outlet coordinates.
   - Each signal is labelled separately (QR matched / manual reason / location captured, denied, unavailable or not requested / self-reported record) with its limitation.
2. **Record conversation or outcome.** Choose one of four outcomes: **Conversation completed**, **Owner unavailable**, **Shop closed**, **Visit could not be completed**.
   - For a completed conversation the brief shows at most **five deterministic prompts** tailored to the normalized outlet type (General Trade, Mobile Specialist, Premium Reseller, Multi-Yard) and available billing context. It is labelled **“Proposed field-visit conversation template”** (`proposed-field-visit-v1`), not supplied policy; missing billing months are mentioned as “no recorded billing”, never zero.
   - Completed conversations require a note, main blocker, **order interest** (interest only, not a fulfilled order), **collection discussion** (discussion only, not verified payment or an outstanding balance), agreed action, responsible person and a follow-up date on/after the demo business date. Saving creates an open follow-up commitment in the same transaction and can optionally resolve existing open follow-ups at that outlet.
   - Unsuccessful outcomes need only the outcome (plus optional note and optional follow-up), and conversation-only fields are rejected by the API if sent.
3. **Review, save and summary.** Shows the agreed action/person/date, evidence signals and limitations. Saving is idempotent via a stable per-draft `client_request_id` (unique for `(bdm_code, client_request_id)`): double-taps, retries and browser resubmissions return the original visit with `idempotent_replay: true` instead of creating a duplicate. The post-save summary lists outlet, outcome, blocker, order interest, collection discussion, action, responsible person, follow-up date/ref, captured evidence and limitations.

**Draft recovery vs offline:** the in-progress draft (step, fields, stable request id) is stored in this browser's `localStorage`, keyed by demo BDM + outlet, and restored after an accidental refresh with a notice and Discard option. It is cleared only after the API confirms the save. If saving fails, the draft and a visible **Retry save** action remain; the same request id prevents duplicate visits on retry. This is refresh recovery only — there is **no full offline mode or background sync**, and saving requires the local API.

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
│   │   ├── service.py          # Scoped queries, My Day rule engine/brief, workflow save, mutations
│   │   └── main.py             # FastAPI app, demo-header dependency, routes
│   ├── tests/                  # 69 pytest tests (normalization, import, API, My Day rules, workflow, follow-ups, manager)
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── types.ts            # TS mirrors of backend contracts
│   │   ├── api.ts              # Fetch client (adds X-Demo-BDM, typed errors)
│   │   ├── utils.ts            # Formatting/label helpers
│   │   ├── components/         # Layout, VisitWorkflow (guided confirm → conversation → follow-up), follow-up/evidence cards, states
│   │   └── pages/              # Select, My Day (Today), Outlet brief, Labels, Follow-ups, Visit detail, Manager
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
| Backend test suite: `cd backend && python -m pytest -q` (after installing `requirements-dev.txt`) | **69 passed, 1 warning** (Starlette/httpx deprecation warning) — original 55 cover date parsing, town/phone/status/credit normalization, joins by code, orphans/conflicts, idempotent re-import, user-data preservation on forced re-import, API scoping, billing “no recorded billing” semantics, visit + follow-up lifecycle, persistence across restart, business-date override, manager/data-quality output; 6 My Day tests cover rule triggering/reasons, OA0008 brief regression 51→33 / 35.3%, missing-month and zero-baseline comparisons, plan add/reorder/remove, dismiss/restore, rule settings validation/save/reset, plan persistence on forced re-import, and scoping errors; 6 workflow tests cover ≤5 type-tailored billing-aware prompts and template notice, QR match/mismatch/unknown/malformed, idempotent visit + follow-up save + replay, closed-shop/unsuccessful outcomes and denied location, validation of conversation/follow-up fields, and persistence across restart + forced re-import; 2 new follow-ups/manager tests cover grouped follow-up lists, My Day due/overdue actions, required completion outcome and reschedule reason with previous-date/reason/timestamp persistence, visit-detail evidence separation and BDM scoping, manager BDM/territory/date filters with invalid-filter 422s, structured outcomes/share denominator, imported-vs-structured separation, open/overdue commitments, attention-outlet definition and separate evidence labels. |
| Frontend type-check + production build: `cd frontend && npm run build` | Passed (`tsc --noEmit` + Vite build). |
| Clean Docker start: `docker compose down -v` then `docker compose up --build -d` | Both services healthy; startup import produced 12 BDMs, 820 outlets, 2,142 billing rows, 5,904 historical visits, 23 suspected duplicates, 32 issues; `/api/health` OK through nginx on `:8080`. |
| Import idempotency | Second startup with unchanged data skips import (`Dataset unchanged; import skipped`); forced `FORCE_REIMPORT=1` re-import ran again (`run_id: 2`, 5904 visits / 2142 billing rows unchanged). |
| Persistence & non-reset | BDM012 plan (`OA0042`, `OA0008`, manual `OA0616` in order) survived `docker compose restart`, forced re-import, and `docker compose down` + `up`; source counts stayed 5,904 / 2,142. Demo visits + follow-ups also verified to persist across restart/forced re-import/down-up. |
| Dataset integrity | SHA-256 of all four files in `Dataset/` unchanged (`sha256sum` matches the list below). |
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

## Known limitations and deliberate non-goals

- **Demo-only identity:** no real authentication, authorisation hardening, audit trail of who logged in, CSRF protection, or secrets management. Manager/data-quality endpoints are intentionally unscoped and public to the demo network.
- **Single-node SQLite:** correct for this prototype and Docker volume persistence, not for concurrent multi-instance production use. Only one API process is run.
- **Fixed snapshot & derived demo date:** the data ends 2026-07-31 while the calendar is later; the app uses the data-relative demo business date 2026-08-01 (labelled and overridable) rather than the wall clock. There is no live GPS, route optimisation, mapping or traffic data. My Day plan rows are keyed to the demo business date, so overriding `DEMO_BUSINESS_DATE` opens a separate plan for that date and leaves earlier plan rows stored.
- **Rule-based planning only:** My Day suggestions are transparent threshold rules (not machine learning, lead scoring, demand forecasts or potential/recovery revenue estimates). Plan order is manual; the app does not compute an optimal route or visit sequence. Plan items and dismissals are not surfaced in the shared Manager view. Manager field activity reports recorded visit outcomes and open/overdue commitments without BDM leaderboards, trust scores, visit-count ranking, revenue attribution or AI-generated advice.
- **No receivables / debt:** billing values are recorded sales and credit terms are plain terms; outstanding amounts, ageing and collections targets cannot be derived from the supplied files.
- **Historical visit quality:** imported visits are self-reported and may contain same-day duplicates, overlapping intervals or implausible sequences (for example, many visits recorded within minutes). They are imported as supplied and labelled unverified; they are not proof of attendance.
- **Manager metric limits:** Manager field activity is a shared read-only demo view with no production access control. Structured demo visits are self-reported records (“visit recorded” is not “visit verified”) and are always counted separately from imported self-reported historical visits. Shares use structured visits recorded in the selected filters as the denominator and are undefined when that denominator is 0. Outlets needing attention means outlets with at least one open commitment overdue or due today in scope, not a risk score. The UI lists up to 200 matching structured visits and states when truncated.
- **No automatic deduplication:** the 23 suspected duplicates stay as separate outlets; merging requires business confirmation. Master rows are upserted by code on re-import; codes removed from a future dataset would be retained to avoid breaking user-entered references (not applicable to the fixed supplied files).
- **Billing omission ambiguity:** 328 outlets have no recorded billing rows (327 of them have imported visits) and 41 rows are explicit zeros. The app cannot tell whether missing months mean no sales or missing records, so it does not zero-fill or impute them and says so in the UI.
- **Scope of writes:** guided workflow visits and follow-ups can be created/updated; follow-ups can be completed with a required outcome or rescheduled with a required reason (only open ones), but there is no edit/delete for recorded visits, no multi-user sync, no notifications/reminders, no full offline mode, and no export. Completed follow-ups cannot be edited or rescheduled. The legacy simple visit endpoint/form remains in the API for compatibility; the brief uses the guided workflow.
- **Workflow evidence limits:** a static QR label only confirms which label payload was validated — it does not prove physical presence or a conversation. Camera QR scanning depends on browser `BarcodeDetector` + camera permission and is unavailable in some browsers; the labelled demo alternative and manual reason exist for that case. The single optional browser location reading is not matched to outlet coordinates, is not proof of a visit, is not continuously tracked, and can be denied without blocking the visit. Conversation answers and outcomes are self-reported records. Order interest is not a fulfilled order, collection discussion is not verified payment, and no outstanding balance is generated.
- **Workflow drafts are browser-local:** `localStorage` holds only the in-progress draft for refresh recovery, keyed by demo BDM + outlet, and is removed after a confirmed save. Clearing browser storage, using another browser/device or a failed save before retry is not synced; this is not offline support.
- **Duplicate scope edge cases:** a BDM can access cross-territory outlets only if they already have a record there; browsing or searching outside that is not supported. Priority quartile thresholds are computed within the current scope (My territory vs Include linked).
- **No external services or CDNs:** the frontend bundles everything locally and uses system fonts, so the UI is fully self-contained.

## What we would do next

1. **Pilot the BDM workflow in the field (2–3 BDMs, one territory).** Time a real counter visit with the phone in hand, review whether the five type-specific prompts are the right five with sales leadership, and measure whether the brief and follow-up capture save the BDM time. Anything the BDM skips under pressure should be redesigned before it reaches the manager dashboard.
2. **Connect receivables and payment records from the ERP/ledger.** The supplied files contain no outstanding balances, so the app deliberately records only a collection *discussion*. With a real ledger feed, show verified outstanding amounts and payment postings next to the visit, with clear “as of” timestamps.
3. **Replace demo identity with real authentication and audit.** Per-BDM login, role permissions (BDM vs manager vs admin), immutable audit trail for edits/voids, and secure handling of any personal data. The `X-Demo-BDM` selector is not production access control.
4. **Make it offline-first for dead zones.** The current browser draft only recovers in-progress visits after a refresh and saving requires the API. Next would be an encrypted local queue, background sync, idempotent server ids (already in place), conflict handling and a clear sync status on every visit.
5. **Improve outlet identification for shared-wall markets such as Madurai.** Combine verified outlet coordinates/trade licence details, an owner-confirmed check or one-time outlet setup, and a duplicate/shared-premises review workflow. Keep suspected duplicates separate until the business confirms; do not rely on a static QR label alone as proof of a visit.
6. **Add visit corrections and manager review.** A BDM should be able to request an edit/void for a mistaken entry with an audit reason, and a manager should be able to review flagged anomalies (for example repeated short visits or repeated manual confirmations) without turning the tool into surveillance.
7. **Beat planning and follow-up reminders.** Turn the ordered My Day plan into a weekly beat with route-aware grouping and reminders, while keeping the planning rules transparent and configurable. Track follow-up SLA and coverage of priority outlets, not just visit counts.
8. **Production data operations.** Add CSV validation preview before import, duplicate resolution for the 23 flagged outlets, monitoring/alerts for missing monthly billing rows, and a small analytics layer for territory trends with no invented potential or recovery revenue.

## Demo video outline (about five minutes)

The submission video can be recorded from a clean `docker compose up --build` start. Suggested flow:

1. **0:00–0:40 — Problem and approach.** BDM first; visit logs are self-reported; ~800 outlets, ~290 billing in a month. Show the one-command start and open `http://localhost:8080`.
2. **0:40–1:30 — Select BDM012 (Yuvaraj, Salem).** Point out the separate demo business date (`01 Aug 2026`) and billing reporting month (`Jul 2026`), then show My Day suggestions and plain-language reasons. Add **OA0008** to the plan.
3. **1:30–2:30 — Open OA0008, one supplied row.** Show the June 2026 **51 units** → July 2026 **33 units** decline (−18 units, **35.3%**), the six-month history, missing-vs-explicit-zero honesty, latest recorded visit `V03223` labelled imported/self-reported/unverified, and open commitments from new visits shown separately.
4. **2:30–3:40 — Guided workflow.** Confirm OA0008 with its printable QR label (or clearly labelled demo alternative if the camera is unavailable), record a conversation with the five proposed prompts (mention they are proposed, not supplied policy), select order interest and collection discussion, agree an action/responsible person/date, and save. Show the summary with separate evidence signals and limitations.
5. **3:40–4:30 — Challenge the evidence.** Re-open the brief or My Day; show the saved visit/follow-up. Explain that static QR and optional location are supporting signals, not proof of a conversation — the Madurai shared-wall problem cannot be solved by a label alone.
6. **4:30–5:00 — What we deliberately left out.** No receivable/outstanding balance or verified payment calculation, because the supplied CSVs contain no receivables records and credit terms are not debt. Also mention no full offline sync and next steps in the README.

## API and data notes

- API reference: [`docs/API.md`](docs/API.md) — base URL `/api`, interactive docs at `/api/docs` (OpenAPI JSON at `/api/openapi.json`) when the API is running.
- Data rules and assumptions: [`docs/DATA_HANDLING.md`](docs/DATA_HANDLING.md).
- Typed contracts live in `backend/app/contracts.py` and are mirrored in `frontend/src/types.ts`.
