# Data handling, normalization and scoring rules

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

## 7. Visits: imported vs demo-recorded

- `historical_visits` is populated solely from `visit-log.csv` and replaced atomically on re-import. Every API/UI representation carries `source = "historical_import"`, `verified = false`, and a note that it is a self-reported record. No attendance/GPS verification is claimed.
- Observations in the supplied log (not corrected, only treated cautiously): repeated same BDM+outlet+date rows, many short-duration and overlapping intervals, some visits before onboarding or joining dates. These are imported as supplied and flagged where detectable.
- `app_visits` stores new visits recorded in the app: `visit_ref` (`APP-00001`, …), selected BDM, outlet, demo business date, optional outcome tag, required outcome note and timestamp. These rows are never deleted or modified by the importer.
- `commitments` stores follow-up actions with `commitment_ref` (`FU-00001`, …), description, due date, status (`open`/`done`), optional source visit and completion details. Creating a visit with new commitments and/or resolving existing commitments happens in a single SQLite transaction.

## 8. Business date and “as of” data

- `data_as_of` is computed from actual data: the later of the latest imported visit date and the month-end of the latest billing month (`2026-07-31`).
- `business_date` defaults to `data_as_of + 1 day` → **2026-08-01**. This keeps “no visit in >30 days”, overdue follow-ups and due-today rules meaningful relative to the snapshot instead of the later wall-clock date. It is labelled “Demo business date” everywhere and can be overridden with `DEMO_BUSINESS_DATE=YYYY-MM-DD`.
- New demo visits are dated with the current demo business date. Follow-up due dates / new commitments cannot be before it (API returns 422). No wall-clock time is used for business-date comparisons. Row `created_at` / `completed_at` values are actual system-clock audit timestamps and are labelled “system clock” in the UI so they are not confused with the demo business date.

## 9. Persistence and import lifecycle

1. `docker compose up --build` starts `api`. Its command runs `python -m app.importer` then Uvicorn; FastAPI lifespan calls the importer again, which is a no-op when unchanged.
2. `import_dataset` computes a SHA-256 over the four filenames and bytes. If `meta.dataset_hash` matches and master tables are populated and `--force` is not set, the import is skipped, preserving everything.
3. A real import parses and normalizes all files in memory first, then inside one `BEGIN IMMEDIATE` transaction upserts `bdms` and `outlets`, replaces `billing_monthly` and `historical_visits`, inserts the new run + issues, and updates metadata (`dataset_hash`, timestamps, latest reporting month, latest visit date, data as-of).
4. `app_visits` and `commitments` are never touched by import or startup. Demo identity selection lives in browser `localStorage` and is not security-sensitive.
5. SQLite runs in WAL mode with foreign keys enabled, `busy_timeout`, and the DB file on the named volume `visit-companion_visit_data` at `/data/visit_companion.db`.

## 10. Priority scoring details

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

## 11. Access scope enforcement (demo)

- Every scoped request requires the `X-Demo-BDM` header naming an existing BDM (`bdms` table). Missing/unknown values return `401` with the demo-auth notice.
- `GET /api/outlets` only returns outlets in the selected scope for that BDM.
- `GET /api/outlets/{code}` succeeds for an outlet assigned to the BDM (`access_basis = territory`), or where the BDM has a historical visit (`previously_visited`), demo visit or follow-up (`commitment_or_demo_visit`); otherwise `404`.
- `POST /api/visits` checks outlet access and that every `completed_commitment_ids` item exists, belongs to the same BDM and same outlet, and is still open.
- `PATCH /api/follow-ups/{id}` only finds commitments for the selected BDM; reschedule requires an open commitment and a due date ≥ business date; completing an already completed commitment is idempotent.
- `GET /api/manager/summary` and `GET /api/data-quality` are shared, unscoped demo screens and say so. This is not production access control.

## 12. Deliberate limitations

- No authentication beyond the selector, no encryption at rest, no per-user audit log, no multi-tenant isolation.
- No edit/delete endpoints for visits or commitments (only complete/reschedule follow-ups).
- No receivables/outstanding calculation, no demand forecasting, no route optimisation, no maps/GPS, no external APIs or CDN assets.
- No merging of suspected duplicates; no fuzzy record linkage beyond the documented high-confidence rule.
- No live sync with the source CSVs; a changed dataset hash triggers an automatic re-import on the next startup, and `FORCE_REIMPORT=1` re-imports even when the hash is unchanged. User-entered demo data is preserved either way.
- SQLite is adequate for a single-node prototype; not intended for concurrent production traffic.
- Demo visit features intentionally small: one outcome tag + note per visit and up to 10 commitments per visit. Completed follow-ups list is capped at the 25 most recent.
