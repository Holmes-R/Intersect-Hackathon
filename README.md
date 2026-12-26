# Visit Companion — BDM field app (hackathon prototype)

A mobile-first **Business Development Manager (BDM) visit companion** for an Apple iPhone distributor in Tamil Nadu. It turns the four supplied CSVs into a territory-scoped daily visit queue with **explainable reasons**, outlet briefs, demo visit logging, follow-up commitments and a shared manager/data-quality view.

> **Demo prototype.** Authentication is simulated with a BDM selector; it is not production access control. Billing values are recorded sales, not outstanding debt. Historical visits are imported, self-reported records, not verified attendance.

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

**Persistence:** SQLite lives in the named volume `visit-companion_visit_data` at `/data/visit_companion.db`. Ordinary `docker compose restart`, `docker compose down` followed by `up`, image rebuilds and unchanged startup imports never clear demo visits or follow-ups. Only removing the volume (for example `docker compose down -v`) resets them.

## What is in the app

| Screen | What it does |
| --- | --- |
| **BDM picker** (`/select`) | Clearly labelled **demo authentication**. Lists the 12 BDMs with normalized territory, phone usability and joining date. Choice is kept in `localStorage` (`visit-companion.demo-bdm.v1`) and sent as the `X-Demo-BDM` header. |
| **Today** (`/today`) | Territory-scoped queue for the selected BDM, sorted by explainable priority score. Toggle **My territory** vs **Include linked** (cross-territory outlets with your imported visits/follow-ups). Filters: Follow-ups, Billing signals, Visit gap, Suspected duplicates. Search by name, code, town, owner or type. Each card shows its score reasons with point values, recorded billing summary, last recorded visit and its source. |
| **Outlet brief** (`/outlets/:code`) | Master profile (raw + normalized values), deterministic conversation context, recorded billing by month, follow-ups, demo-app visits, imported historical visits (clearly separated and marked unverified), data quality flags, possible duplicates, and a **Log visit outcome** form. The form records an outcome tag, note, new follow-up commitments and optionally resolves existing follow-ups in one transaction. |
| **Follow-ups** (`/follow-ups`) | Open commitments (overdue / due today / upcoming) and 25 most recent completed ones for the selected BDM. Complete with an optional note, or reschedule to a date on/after the demo business date. |
| **Manager** (`/manager`) | Shared, **unscoped** demo screen: territory table (outlets, imported vs demo visits, open/overdue follow-ups), dataset counts, missing/unusable value counts, visible unassigned-outlet group, 23 flagged possible duplicates with evidence, and latest import issue log. |

### Demo access model (what it is and is not)

- Choosing a BDM simulates that BDM's session. The backend reads `X-Demo-BDM` and scopes queue, brief, follow-up and visit endpoints to that identity.
- A BDM can open briefs for outlets in their assigned territory and for outlets outside it where they already have a historical visit, demo visit or follow-up. Everything else returns `404`.
- A BDM can only complete, reschedule or resolve their own commitments, at the matching outlet.
- `GET /api/manager/summary` and `GET /api/data-quality` are intentionally shared and not scoped to one BDM; they are labelled as a shared demo view.
- There is **no password, token, session security, rate limiting or role enforcement**. Anyone can send any `X-Demo-BDM` value. Do not expose this demo to untrusted networks or put real personal data in it.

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
│   │   ├── service.py          # Scoped queries, explainable priority rules, mutations
│   │   └── main.py             # FastAPI app, demo-header dependency, routes
│   ├── tests/                  # 55 pytest tests (normalization, import, API)
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── types.ts            # TS mirrors of backend contracts
│   │   ├── api.ts              # Fetch client (adds X-Demo-BDM, typed errors)
│   │   ├── utils.ts            # Formatting/label helpers
│   │   ├── components/         # Layout, outlet card, follow-up card, icons, states
│   │   └── pages/              # Select, Today, Outlet brief, Follow-ups, Manager
│   ├── Dockerfile              # Node build → nginx runtime
│   └── nginx.conf              # Static SPA + /api reverse proxy
├── docs/
│   ├── DATA_HANDLING.md        # Normalization, import policy, scoring, assumptions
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

- **Idempotent import:** A composite SHA-256 of the four files is stored in `meta`. On startup, an unchanged hash skips the import. `--force` re-imports into source-owned tables without touching `app_visits`, `commitments` or `import_runs` history. Re-importing the supplied data repeatedly yields identical source counts.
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
| Backend test suite: `cd backend && python -m pytest -q` (after installing `requirements-dev.txt`) | **55 passed** — covers date parsing, town/phone/status/credit normalization, joins by code, orphans/conflicts, idempotent re-import, user-data preservation on forced re-import, API scoping, billing “no recorded billing” semantics, visit + follow-up lifecycle, persistence across restart, business-date override, manager/data-quality output. |
| Frontend type-check + production build: `cd frontend && npm run build` | Passed (`tsc --noEmit` + Vite build). |
| Clean Docker start: `docker compose down -v` then `docker compose up --build -d` | Both services healthy; startup import produced 12 BDMs, 820 outlets, 2,142 billing rows, 5,904 historical visits, 23 suspected duplicates, 32 issues; `/api/health` OK through nginx on `:8080`. |
| Import idempotency | Second startup with unchanged data skips import (`Dataset unchanged; import skipped`); repeated forced import leaves identical source counts. |
| Persistence & non-reset | Created a demo visit + follow-up through the nginx proxy, ran `docker compose restart`, forced re-import inside the container, and ran `docker compose down` + `up`: demo visit and follow-up remained; source counts stayed at 5,904 / 2,142. |
| Dataset integrity | SHA-256 of all four files in `Dataset/` unchanged before and after implementation (hashes below). |
| Browser flow (Playwright, 390×844 mobile + 1280×900 desktop spot-check) | `/` → select BDM008 → Today with Visit gap filter + search `OA0014` → brief → log demo visit with 2 follow-ups → Follow-ups complete + reschedule → Manager territories and data quality (23 duplicates, 32 issues) → deep-link reload kept the session and data → switched to BDM001 and confirmed `OA0014` shows the out-of-scope message. No page errors; the single console error was the expected `404` for the out-of-scope brief request. |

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
- **Fixed snapshot & derived demo date:** the data ends 2026-07-31 while the calendar is later; the app uses the data-relative demo business date 2026-08-01 (labelled and overridable) rather than the wall clock. There is no live GPS, route optimisation, mapping or traffic data.
- **No receivables / debt:** billing values are recorded sales and credit terms are plain terms; outstanding amounts, ageing and collections targets cannot be derived from the supplied files.
- **Historical visit quality:** imported visits are self-reported and may contain same-day duplicates, overlapping intervals or implausible sequences (for example, many visits recorded within minutes). They are imported as supplied and labelled unverified; they are not proof of attendance.
- **No automatic deduplication:** the 23 suspected duplicates stay as separate outlets; merging requires business confirmation. Master rows are upserted by code on re-import; codes removed from a future dataset would be retained to avoid breaking user-entered references (not applicable to the fixed supplied files).
- **Billing omission ambiguity:** 328 outlets have no recorded billing rows (327 of them have imported visits) and 41 rows are explicit zeros. The app cannot tell whether missing months mean no sales or missing records, so it does not zero-fill or impute them and says so in the UI.
- **Scope of writes:** visits and follow-ups can be created/updated, but there is no edit/delete for recorded visits, no multi-user sync, no notifications/reminders, no offline mode, and no export. Only one demo visit type is modelled (a short outcome note + optional tag, commitments and follow-up resolutions).
- **Duplicate scope edge cases:** a BDM can access cross-territory outlets only if they already have a record there; browsing or searching outside that is not supported. Priority quartile thresholds are computed within the current scope (My territory vs Include linked).
- **No external services or CDNs:** the frontend bundles everything locally and uses system fonts, so the UI is fully self-contained.

## API and data notes

- API reference: [`docs/API.md`](docs/API.md) — base URL `/api`, interactive docs at `/api/docs` (OpenAPI JSON at `/api/openapi.json`) when the API is running.
- Data rules and assumptions: [`docs/DATA_HANDLING.md`](docs/DATA_HANDLING.md).
- Typed contracts live in `backend/app/contracts.py` and are mirrored in `frontend/src/types.ts`.
