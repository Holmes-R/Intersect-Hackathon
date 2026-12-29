# Visit Companion

A mobile-first hackathon prototype for a Business Development Manager (BDM) at an iPhone distributor in Tamil Nadu. BDMs need to decide which outlets to visit, understand recent recorded sales, capture a conversation and turn it into a follow-up. Managers need to see those commitments and review the supporting evidence. The supplied historical visit log is self-reported and cannot establish attendance.

## Reviewer quick start (15-minute target)

**Prerequisites:** Docker Engine or Docker Desktop running, Docker Compose v2-compatible CLI (check `docker compose version`), free local port 8080, and internet access on first build to pull base images and install locked dependencies. No payment, API key, Python or Node installation is needed for Docker. Allow time for initial image downloads; the 15-minute target is not a measured cold-build guarantee.

From the repository root, where `docker-compose.yml` and `Dataset/` are located:

```bash
docker compose up --build
```

Wait for API health and nginx startup, then open [http://localhost:8080](http://localhost:8080). For background mode add `-d`. The browser should be on the same computer; the demo defaults to a loopback-only port. No external deployment is claimed.

Quick demo:

1. Select **BDM012 — Yuvaraj, Salem**. The demo clock defaults to 1 Aug 2026 and the latest billing month to Jul 2026.
2. In My Day, find OA0008, add it to the plan, open its brief and inspect the reason and billing comparison.
3. Record visit. Use the matching demo QR or manual confirmation with a reason. Photo and location are optional. Record only a consenting role-play participant or enter manual notes. Use the example **DEMO DATA** in [DEMO-SCRIPT.md](DEMO-SCRIPT.md).
4. Review/edit the conversation and confirm an agreed action, responsible person and follow-up date. Save and open Follow-ups, then Manager → Field activity or Conversations.
5. Help is available from the app header and [Help Center](http://localhost:8080/docs) in English and Tamil. API reference: [Swagger](http://localhost:8080/api/docs). If an older app is already open, save/sync any drafts, reload after the rebuild and close/reopen old tabs if necessary. Do not clear site data while visits are queued.

All new conversation notes, recordings, commitments and acknowledgements in this prototype are **demo data**. The supplied CSV entries remain separate. Do not enter real customer conversations or personal data.

## Implemented workflow

- Demo BDM selection; territory-scoped My Day suggestions, manual search, configurable rules, persistent plan, reorder and dismiss/restore.
- Outlet brief with master record, six-month billing, comparison, previous visit (historical/unverified), follow-ups and practical sales prompts.
- Outlet confirmation via validated static QR, labelled demo QR alternative, or manual reason. Optional live camera photo and a single browser location reading; optional simulated shopkeeper OTP.
- Consent-gated microphone recording with pause/resume/stop and playback; Analyze Conversation uses a local **scripted mock transcript** and rule-based extraction, then BDM review/edit. Manual notes always remain available. Accepting suggestions is voluntary. Mock transcription is not speech recognition.
- Save structured outcome and commitment; follow-ups can be completed or rescheduled with reasons. Manager displays structured visits and imported history separately, evidence flags, review notes, conversation context and data quality.
- Offline production app shell and previously saved briefs, local draft and visit outbox. Manual completed visits can be queued and retried with the original request ID. Media uploads, QR validation, OTP, plan edits and standalone follow-up edits require connectivity. Browser storage is unencrypted and can be evicted.

## Data import and normalization

FastAPI / SQLite backend, React / TypeScript / Vite frontend, nginx reverse proxy. Compose mounts the four CSVs read-only, stores SQLite and evidence under the named `visit_data` volume, and builds all application assets locally. No external AI or SMS provider is called by the default configuration.

| Source file | Rows | Handling |
| --- | ---: | --- |
| bdms.csv | 12 | BDM code, normalized territory |
| outlets.csv | 820 | Outlet code, normalized type/town/status/contact/date/credit terms, coordinate validation |
| billing-monthly.csv | 2,142 | Unique outlet + month; recorded units/value |
| visit-log.csv | 5,904 | Join by BDM and outlet codes; historical logs only |

Raw values are preserved alongside normalized values. Supported date formats are explicit, phone numbers are strings, known town aliases map to canonical names, and invalid/missing values are flagged. 23 suspected duplicates remain separate; 9 missing outlet names are flagged. Territory assignment assumes normalized town matches normalized BDM territory (all 820 assigned in supplied files). Unmatched or multiply assigned towns are unassigned. An unchanged composite file hash skips repeat imports; forced imports refresh source-owned rows and preserve recorded visits, commitments and plans.

### OA0008 source comparison

`Dataset/billing-monthly.csv`, Sri Krishna Communications, Salem:

| Month | Units | Recorded billing (INR) |
| --- | ---: | ---: |
| Feb 2026 | 31 | 3,999,000 |
| Mar 2026 | 56 | 7,224,000 |
| Apr 2026 | 35 | 4,515,000 |
| May 2026 | 60 | 4,080,000 |
| Jun 2026 | 51 | 3,162,000 |
| Jul 2026 | 33 | 2,607,000 |

June to July = −18 units, or 18 ÷ 51 × 100 = **35.3% decline** (rounded). Ask about stock gaps, demand or pricing. The decline alone does not establish a cause. Latest imported visit V03223, 29 Jul 2026, is self-reported. Billing is recorded sales, not receivables.

## Recommendation rules

Default My Day thresholds (configurable per BDM):

| Rule | Points |
| --- | --- |
| Open follow-up overdue / due today / within 7 days | 100 / 80 / 60 |
| Prior billing but no records in latest 3 months | 70 |
| Latest two comparable months decline ≥25% with positive earlier units | 75 |
| Top 25% territory recorded value and no visit / gap >30 days | 70 / 65 |
| No supplied billing history | 50 |

Points are summed. Reactivation suggestions precede follow-up-only suggestions; higher score first within groups. The BDM can override or dismiss recommendations. Outlet-level sales advice prioritizes the earliest open follow-up, then prompts an order-history check when billing is missing, a restart/refill discussion for explicit zero or decline, and replenishment for recorded demand. These are questions, not predicted sales or automatic orders. The older `/api/outlets` queue uses separate legacy scoring; My Day uses the rules above.

## Assumptions, limitations and evidence

- Six reported months (Feb–Jul 2026); demo business date derives from the data snapshot. No billing row means unknown, not zero. Explicit zeros remain distinct. No outstanding balance or payment is calculated from billing or credit days.
- Demo identity uses spoofable BDM headers. Territory views are scoped by assigned territory, with previously linked outlets accessible where supported. Manager is a shared demo view. No production authentication or role enforcement.
- Static QR checks match the label payload to the outlet. Manual confirmation records the user's reason. Neither proves presence.
- Photo capture and duplicate hash/dHash flags may aid review, but do not prevent replay, injection, manipulation or collusion. GPS is device-reported, optional, potentially spoofable and imprecise near adjacent outlets. Missing outlet coordinates yield no distance. Missing/denied location never fabricates coordinates.
- Imported visits, new conversation notes and order interest are self-reported. Simulated OTP is not real owner authentication. No real SMS, orders, payments or external AI calls. Mock transcript and analysis are demo suggestions, not a factual transcript of the recorded speech.
- Private server storage and retention are implemented for demo media. No production security certification; use only fictional, consented role-play. The API default audio limit is 25 MiB, photo 5 MiB; nginx accepts up to 32 MiB including multipart overhead. Increasing the API limit beyond that also requires changing nginx.
- No automatic duplicate merging, route optimization, demand prediction, fraud verdict, receivables calculation, background offline media sync, notifications or real ERP integration. These require reliable business data, validation or production infrastructure beyond the scope.

## Next steps

Pilot with a few BDMs to validate the workflow and rules; add real access control and audit, verified receivables and inventory data, validated speech/AI providers with consent safeguards, verified outlet master data and secure offline media/sync. Keep human review of suggestions and evidence.

## Commands and safe reset

| Task | Command |
| --- | --- |
| Stop while retaining visits and imports | `docker compose down` |
| Restart retaining data | `docker compose up --build -d` |
| Force import without deleting visits | `FORCE_REIMPORT=1 docker compose up -d --force-recreate api` |
| Logs | `docker compose logs -f api web` |
| Health | `curl http://localhost:8080/api/health` |
| Separate fresh reviewer database and port | `WEB_PORT=8081 docker compose -p visit-reviewer up --build -d` |

The separate project uses its own volume and browser origin. Open [http://localhost:8081](http://localhost:8081). If that project already exists, choose a new project name and unused port. To stop it and preserve its data, run `WEB_PORT=8081 docker compose -p visit-reviewer down`. To reset only that expendable review project, first confirm it contains no wanted records or pending browser drafts, then run `WEB_PORT=8081 docker compose -p visit-reviewer down -v` and start it again. **Never use `down -v` on your existing project unless you intend to erase its visits and media.** CSVs are not modified. Keep browser drafts until synced.

## Tests and optional local development

With Python 3.12 and Node 22 (matching Docker):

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

The backend tests use temporary databases and source CSVs. The build runs TypeScript checking and Vite bundling. No separate lint script/config or Python static type-check configuration is supplied. For manual development, from backend run `DATASET_DIR=../Dataset DATABASE_PATH=./data/visit_companion.db uvicorn app.main:app --port 8000` (startup imports the dataset). From frontend run `npm run dev` and open http://localhost:5173. The production offline worker is not installed in Vite dev mode.

See [review verification](docs/REVIEW-VERIFICATION.md) for the current pass, checks run and environment limitations. [Data handling](docs/DATA_HANDLING.md) and [API reference](docs/API.md) provide engineering detail. [AI usage](AI-USAGE.md) and [five-minute demo script](DEMO-SCRIPT.md) support submission.

## Submission checklist

- Review this working tree and verify the one-command Docker startup on a Docker-capable machine.
- Record the approximately five-minute video using the demo script; use fictional conversation content.
- Provide the final GitHub repository URL and live URL if required by the hackathon. No public deployment or remote push performed in this pass.
- Confirm any outstanding hackathon submission requirements and the AI-tool history noted in AI-USAGE.md.
