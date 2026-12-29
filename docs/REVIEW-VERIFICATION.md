# Reviewer verification — 29 Dec 2026

[Back to README](../README.md) · [Demo script](../DEMO-SCRIPT.md)

Testing used isolated temporary SQLite databases. The existing Docker volume and browser drafts were left alone. No remote push or publication. Source CSV SHA-256 values matched the previous documented values.

## Results at a glance

| Area | Historical result |
| --- | --- |
| Backend | 85 passed, 1 warning (test-only sandbox workaround) |
| Frontend | 7 passed |
| TypeScript and Vite build | Passed |
| Isolated database import and persistence | Passed |
| Compose configuration | Passed |
| Live Docker startup and browser walkthrough | Blocked by environment |

These are results of the documented reviewer-preparation pass, not a new test run for the documentation cleanup.

## Executed checks

| Check | Result and evidence |
| --- | --- |
| Compose configuration | PASS — `docker compose config --quiet`, also with a distinct project and host port. |
| Fresh import | PASS — ran `python -m app.importer` using temporary DATABASE_PATH, DATASET_DIR, conversation/evidence paths. Imported 12 BDMs, 820 outlets, 2,142 billing rows, 5,904 historical visits, zero new visits/commitments, 32 issues (23 duplicate candidates, 9 missing names). |
| Repeat import | PASS — repeated importer process reported “Dataset unchanged; import skipped. Existing data preserved.” Same counts/hash. |
| API application lifespan and persistence | PASS in backend tests using temporary SQLite; repeat startup, forced re-import, visits/follow-ups and request replay survive. New test `test_reviewer.py` checks one import run, one recorded visit and one commitment after restarting the TestClient lifespan. |
| Billing OA0008 | PASS — read all six raw CSV rows and compared units **and values** with API months. June 51, July 33, net −18, 35.3% decline. |
| Territory filtering | PASS — API tests verify isolated territory sets, linked-scope behavior, denied unrelated outlets and My Day scope. |
| Missing billing / coordinates | PASS — API tests distinguish null/missing from explicit zero. Evidence tests check null distance and missing-outlet-coordinates status; denied location does not prevent save. |
| QR mismatch / manual confirmation | PASS — API tests cover mismatch, unknown/malformed codes, valid match and manual confirmation with reason; manual record is self-reported. |
| Failed submission / duplicate prevention | PASS — new smoke test sends invalid due date (422, no new visit), corrects and retries under the same request ID (201), replays after startup (200, same visit/follow-up IDs). Frontend tests simulate 503, concurrent retry, correctable 422, draft restoration and BDM isolation. |
| Conversation and manager | PASS — API tests cover consent, private uploads, labelled mock transcript, editing, AI suggestions, save binding, manager review, retention, and follow-ups. Reviewer test text explicitly says DEMO DATA. |
| Offline worker | PASS — regression test initially failed on the old worker; corrected online navigation uses the network, offline navigation falls back to the cached release. Successful installation activates the updated worker. |
| Backend test suite | **85 passed, 1 warning**. See execution notes below. |
| Frontend tests | **7 passed** — Node 24.23.0, `npm test`. |
| Frontend type check and build | PASS — `npm run build` runs `tsc --noEmit && vite build`. |
| Formatting | PASS — `git diff --check`. |

### Backend execution notes

**85 passed, 1 warning** (Starlette/httpx deprecation). Python 3.14.10, dependencies from an existing local venv.

Plain pytest stalled entering TestClient because the event loop did not wake from its thread notification in this sandbox. Re-ran using a temporary test-only asyncio selector policy that caps selector waits at 1 ms; no project/runtime code was altered for that workaround.

The first fast run finished in 14.86 s. Two slower runs exposed a timing-dependent OTP cooldown assertion (a one-second cooldown could expire between HTTP requests). The test now advances the service clock explicitly, without changing application behavior. The final full suite passed in 12.62 s.

## Blocked or not part of the supplied test tooling

- `docker compose up --build` was attempted. Docker Compose is installed, but the daemon socket denied access. A fresh Compose image build, nginx proxy/runtime inspection, restart of containers and measured cold startup could not be verified. The fresh import and persistence tests above are independent checks, not Docker tests.
- A direct Uvicorn process started successfully (application startup complete) on a fresh database. A subsequent independent HTTP smoke attempt could not reach loopback health in this environment (curl reported “failed to open socket: Operation not permitted”); full live HTTP and browser walkthrough were not verified in this pass. The API tests exercise ASGI directly. Physical microphone, camera, GPS and actual disconnected browser behavior still need a brief reviewer rehearsal.
- No dedicated lint command/config, Python static type checker, or current browser E2E runner is configured in the repository. TypeScript checks did run. No claim of lint, physical-sensor, Docker or full browser E2E success.
- The nginx request-size fix and loopback/port configuration changes were inspected. Compose config expansion passed; actual nginx multipart acceptance requires a Docker-capable check.

## Source file fingerprints

```
1647e504bf58eba11f7dbb4af7a33f75702fedeb1a42c474b00a2a9e93e7339e  Dataset/bdms.csv
982156716c8f816d48f05332c5dcbdc9fd85c81bc311df280d9cf5e58e0f19ba  Dataset/billing-monthly.csv
8b7abdd127aa2d72d851f95ee62ee89002ca95595f08a44213a45e5ff1e7478f  Dataset/outlets.csv
cdbf62ce5ab4a9178c97d4ea4f03930282db3cc6866bd3ee48da0a1692d2c2f4  Dataset/visit-log.csv
```

## Reviewer rehearsal still required

On a Docker-capable machine, from a clean checkout with an unused project name/port:

```bash
WEB_PORT=8081 docker compose -p visit-reviewer up --build -d
docker compose -p visit-reviewer ps
curl http://localhost:8081/api/health
```

Open http://localhost:8081, perform DEMO-SCRIPT.md, restart with `docker compose -p visit-reviewer restart`, and verify the saved demo visit and follow-up. Check mock analysis and a permitted role-play recording on the reviewer browser; skip media if unavailable. Stop with `docker compose -p visit-reviewer down` (keeps the reviewer volume). Use a fresh project name if that project already has data.
