# Visit Companion

**A mobile-first field visit assistant for iPhone distributors in Tamil Nadu.**

Visit Companion helps Business Development Managers (BDMs) decide which outlets to visit, understand recorded billing, capture conversations and track commitments. Managers can review activity and supporting evidence.

[Demo video](#demo-video) · [Quick start](#quick-start) · [Demo walkthrough](#demo-walkthrough) · [Workflow](#workflow) · [Data and recommendations](#data-and-recommendations) · [Limitations](#limitations) · [Testing](#testing) · [Submission](#submission-checklist)

## Demo video

**[▶ Watch the five-minute application demo on Google Drive](https://drive.google.com/file/d/1852CpoZ3ne73zyWKQCiCN49B48OjSQlt/view?usp=sharing)**

Illustrated walkthrough with English neural narration and subtitles, covering the OA0008 billing insight, visit workflow, follow-ups and manager review. All newly entered conversation details are fictional demo data.

## Quick start

### Prerequisites

- Docker Engine or Docker Desktop running, with Docker Compose v2-compatible CLI (`docker compose version`).
- Local port **8080** available.
- Internet access for the first build (base images and locked dependencies).

No API key, payment, host Python or Node installation is required.

From the repository root:

```bash
docker compose up --build
```

Open **[http://localhost:8080](http://localhost:8080)** after the API becomes healthy and nginx starts.

> **Reviewer target:** 15 minutes. Cold-build timing has not been measured. The default port is bound to loopback; no public deployment is claimed.

## Demo walkthrough

The demo clock is **1 Aug 2026**, with billing reported through **Jul 2026**.

| Step | What to do |
| --- | --- |
| 1. Select BDM | Choose **BDM012 — Yuvaraj, Salem**. |
| 2. Plan a visit | Find **OA0008** in My Day and add it to the plan. |
| 3. Read the brief | Inspect the recommendation, monthly billing and last recorded visit. |
| 4. Record a visit | Confirm by demo QR or manual reason. Photo and GPS are optional. Record with consent or enter manual notes. |
| 5. Save an action | Review suggestions, confirm a commitment, responsible person and follow-up date. |
| 6. Review | Open Follow-ups, then Manager → Field activity or Conversations. |

Use the [five-minute demo script](DEMO-SCRIPT.md) for a ready-to-record walkthrough.

> **Demo data only:** All newly entered conversations, recordings, commitments and acknowledgements are fictional demo records, separate from the supplied historical CSVs. Do not enter real customer conversations or personal data.

**Need help?** Open [Help Center](http://localhost:8080/docs) (English/Tamil) from the header, or [interactive API documentation](http://localhost:8080/api/docs). If an older app is open, save and sync drafts before reloading or closing old tabs. Never clear site data while visits are queued.

## Workflow

| Area | Implemented functionality |
| --- | --- |
| My Day | Territory-scoped suggestions, configurable rules, manual search, persistent plan, reorder, dismiss and restore. |
| Outlet brief | Master record, six-month billing, comparison, self-reported historical visit, commitments and sales prompts. |
| Confirmation | Static QR validation, demo QR alternative, manual reason, optional live camera and one location reading, simulated OTP. |
| Conversation | Consent, microphone recording, pause/resume/stop, playback, scripted mock transcription, rule-based extraction, editable suggestions and manual notes. |
| Follow-ups | Structured outcome and commitment, completion or rescheduling with reasons. |
| Manager | Separate new visits and historical logs, evidence flags, review notes, conversation context and data quality. |

**Offline support:** The production shell and previously opened briefs can be cached. Manual completed visits can be queued and retried with their original request ID. Drafts are kept locally. Media uploads, QR validation, OTP, plan edits and standalone follow-up changes require connectivity. Browser storage is unencrypted and may be evicted.

### Architecture

| Layer | Technology |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Backend | FastAPI |
| Storage | SQLite and private demo media in the `visit_data` named volume |
| Runtime | Docker Compose, nginx reverse proxy |
| Source data | Four read-only CSVs in `Dataset/` |

All application assets build locally. The default configuration calls no external AI or SMS provider.

## Data and recommendations

### Source data

| CSV | Rows | Purpose |
| --- | ---: | --- |
| `bdms.csv` | 12 | BDM identities and territories |
| `outlets.csv` | 820 | Outlet master, contact, location and credit terms |
| `billing-monthly.csv` | 2,142 | Recorded units and value by outlet/month |
| `visit-log.csv` | 5,904 | Self-reported historical visits |

- Raw values are preserved alongside normalized values. Dates use explicit supported formats, phones remain strings and known town aliases are standardized.
- Missing or invalid values are flagged. **23 suspected duplicates remain separate**, and **9 missing outlet names** are flagged.
- Territory assignment assumes normalized town matches normalized BDM territory. All 820 supplied outlets are assigned. Unmatched or multiply assigned towns remain unassigned.
- An unchanged composite file hash skips re-import. Forced import refreshes source-owned data while preserving recorded visits, commitments and plans.

### OA0008 — example insight

Sri Krishna Communications, Salem. Source: `Dataset/billing-monthly.csv`.

| Month | Units | Recorded billing (INR) |
| --- | ---: | ---: |
| Feb 2026 | 31 | 3,999,000 |
| Mar 2026 | 56 | 7,224,000 |
| Apr 2026 | 35 | 4,515,000 |
| May 2026 | 60 | 4,080,000 |
| Jun 2026 | 51 | 3,162,000 |
| Jul 2026 | 33 | 2,607,000 |

**Insight:** June to July decreased by 18 units (35.3%, rounded).

**Suggested action:** Ask about stock availability, demand or pricing. The cause is unknown. The latest imported visit, V03223 on 29 Jul 2026, is self-reported. Billing does not establish receivables.

### Recommendation rules

My Day uses configurable, deterministic rules per BDM.

| Rule | Points |
| --- | ---: |
| Open follow-up overdue / due today / due within 7 days | 100 / 80 / 60 |
| Prior billing, no records in latest three months | 70 |
| Unit decline ≥25% between the latest two reporting months with recorded rows and positive earlier units | 75 |
| Top 25% of territory by recorded value, no visit / gap >30 days | 70 / 65 |
| No supplied billing history | 50 |

Points are summed. Reactivation opportunities come first, then higher scores within each group. BDMs can override or dismiss suggestions.

Outlet advice prioritizes the earliest open follow-up, checks order history when billing is missing, prompts a restart/refill discussion on explicit zero or decline, and suggests replenishment for recorded demand. These prompts neither forecast sales nor create automatic orders. The older `/api/outlets` queue uses separate legacy scoring.

See [data handling and scoring](docs/DATA_HANDLING.md) for the complete rules.

## Limitations

### Data and evidence

| Signal | What it supports | Limitation |
| --- | --- | --- |
| Billing | Recorded sales, Feb–Jul 2026 | Missing row is unknown, not zero. Billing and credit days cannot establish debt. |
| QR / manual | Label match or BDM's stated reason | Does not prove physical attendance. |
| Photo | Supporting visual context and duplicate hash/dHash review flags | Replay, injection, manipulation and collusion remain possible. |
| GPS | Optional approximate device location | May be spoofed or inaccurate near adjacent shops. Missing coordinates produce no distance; missing/denied location never invents coordinates. |
| Historical logs | Recorded past activity | Self-reported, unverified attendance. |
| OTP | Simulated owner acknowledgement | No real SMS or owner authentication. |
| Conversation | BDM-reviewed notes and supporting context | Mock transcript is scripted, not speech recognition. Extraction is rule-based, not a production LLM. New notes and order interest are self-reported. |

### Demo security and privacy

- Demo headers are spoofable. BDM territory and supported linked-outlet scopes are enforced, but Manager is shared. Production authentication and role enforcement are absent.
- Private media storage and retention exist for the demo. No production security certification. Use only fictional, consented role-play.
- Default API upload limits: audio **25 MiB**, photo **5 MiB**. nginx accepts **32 MiB** including multipart overhead. Raising the API limit beyond that requires nginx changes.
- No real orders, payments, SMS or external AI calls.

### Deliberately out of scope

Automatic duplicate merging, route optimization, demand forecasts, fraud verdicts, receivable calculations, offline media background sync, notifications and real ERP integration require verified data, field validation or production infrastructure.

### Next steps

Pilot with BDMs, validate rules and outlet master data, add real access control and audit, verified receivables and inventory, validated speech/AI providers with consent safeguards, and secure offline media sync. Retain human review of suggestions and evidence.

## Testing

### Running tests locally

Python 3.12 and Node 22 match the Docker build.

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q

cd ../frontend
npm ci
npm test
npm run build
```

Backend tests use temporary databases and source CSVs. The frontend build runs TypeScript checking and Vite bundling. No dedicated lint or Python static type-check configuration is supplied.

See the [reviewer verification record](docs/REVIEW-VERIFICATION.md) for executed checks, historical results and blocked checks. Docker startup and a full physical-device walkthrough still require rehearsal.

### Optional development mode

Backend (from `backend/`, with the environment activated):

```bash
DATASET_DIR=../Dataset DATABASE_PATH=./data/visit_companion.db uvicorn app.main:app --port 8000
```

Startup imports the dataset. In another terminal, from `frontend/`:

```bash
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). The production offline worker is not installed in Vite dev mode.

## Maintenance and safe reset

| Task | Command |
| --- | --- |
| Stop, retain data | `docker compose down` |
| Rebuild / restart in background | `docker compose up --build -d` |
| Force CSV import, retain visits | `FORCE_REIMPORT=1 docker compose up -d --force-recreate api` |
| View logs | `docker compose logs -f api web` |
| Health check | `curl http://localhost:8080/api/health` |

### Start a clean reviewer instance

```bash
WEB_PORT=8081 docker compose -p visit-reviewer up --build -d
```

Open [http://localhost:8081](http://localhost:8081). This project uses a separate volume and browser origin. If it already exists, choose an unused project name and port.

Stop while retaining records:

```bash
WEB_PORT=8081 docker compose -p visit-reviewer down
```

> **Destructive reset:** Only after confirming the isolated reviewer project contains no wanted records or unsynced drafts, run `WEB_PORT=8081 docker compose -p visit-reviewer down -v`, then start it again. Never use `down -v` on your existing project unless you intend to erase its visits and media. Source CSVs are unaffected.

## Documentation

| Document | Purpose |
| --- | --- |
| [Demo script](DEMO-SCRIPT.md) | Five-minute video walkthrough |
| [AI usage disclosure](AI-USAGE.md) | AI contributions, actual correction and human validation |
| [Reviewer verification](docs/REVIEW-VERIFICATION.md) | Tests executed, environment blockers and rehearsal |
| [Data handling](docs/DATA_HANDLING.md) | Import, normalization, evidence, scoring and scope |
| [API reference](docs/API.md) | Routes, authentication and request contracts |

## Submission checklist

- [ ] Review the working tree and rehearse the documented Docker startup.
- [x] Prepare the five-minute demo video using fictional conversation data.
- [ ] Verify the Google Drive video plays for a signed-out reviewer.
- [ ] Provide the final GitHub repository URL and live URL, where required.
- [ ] Confirm the earlier AI-tool history and outstanding hackathon requirements.

No public deployment or remote push is claimed.
