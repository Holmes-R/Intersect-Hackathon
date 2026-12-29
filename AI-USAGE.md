# AI usage disclosure

[Back to README](README.md) · [Verification record](docs/REVIEW-VERIFICATION.md)

## Tools used

| Tool | Contribution | Disclosure status |
| --- | --- | --- |
| ChatGPT / Codex coding agent | 29 Dec 2026 reviewer preparation: repository inspection, fixes, regression tests, verification and documentation. Also reorganized the project documentation for readability in this cleanup. | Used in the documented work. |
| OpenCode with DeepSeek V4.1 Flash | Earlier implementation, tests and documentation, according to the pre-existing disclosure. | Needs participant confirmation. Not invoked or independently verified in the reviewer pass. |

No external AI service, deployment service or remote publication was invoked in these passes.

## Tasks assigned to AI

- Inspect the central workflow, normalization, recommendations, persistence and failure handling without adding product features.
- Fix stale offline shell behavior and nginx upload limits, label demo conversations and enable a separate review instance.
- Verify source data, fresh/repeat imports, persistence, OA0008, territory scope, missing values, confirmation, retries and duplicate prevention.
- Run available tests/builds, report environmental blockers, and prepare startup instructions and a demo script.
- Reorganize the existing Markdown documentation for easier scanning without changing product behavior.

## Human decisions and validation

**Participant decisions:**

- Target a reviewer setup within fifteen minutes.
- Specify verification requirements and label new conversation details as demo data.
- Avoid new product features and prohibit external publishing/pushing without authorization.
- Improve documentation readability and provide a commit message instead of pushing.

**Validation:** AI executed the checks documented in the [verification record](docs/REVIEW-VERIFICATION.md). The supplied CSVs were not modified by AI in these passes. Product thresholds, prompts and simulated verification remain proposed demo configuration for business review. Participant validation of browser flow and Docker startup, video and submission details is still needed. No claim of participant approval is made.

## Actual AI mistake and correction

| Stage | What happened |
| --- | --- |
| Mistake | The AI-created offline shell served cached HTML first, including when online. |
| Detection | The participant reported that `/docs` showed “Page not found.” The assistant confirmed that the docs API was reachable and that the same server at a fresh browser origin (127.0.0.1) rendered Help Center. |
| Regression | A test expected the current online release but received the cached release (expected “current”, actual undefined). |
| Correction | The worker now prefers online navigation, keeps its own precached HTML/assets for offline fallback and activates after successful installation. |
| Evidence | The regression passed, all seven frontend tests passed, and the production build passed in that reviewer pass. Live redeployment and browser retesting were blocked by Docker access. |

## AI inside the application

- The default mock transcriber selects scripted examples based on audio metadata/hash. It does not recognize spoken words.
- The local rule-based extractor creates suggestions grounded in mock or edited transcript excerpts. BDMs may review, edit, accept or reject them.
- No external AI, SMS or payment calls are required by default.

> **Demo data:** Role-play and newly recorded conversations are fictional and separate from imported historical logs. They do not validate sales, payments, attendance or owner acknowledgement.

## Verification and submission gaps

The reviewer-preparation pass recorded 85 backend tests (temporary test-only sandbox event-loop workaround and deterministic OTP cooldown test), seven frontend tests, TypeScript/production build, direct import/repeat import and Compose configuration validation passing. Docker startup was blocked by daemon permissions. Refer to the [historical verification record](docs/REVIEW-VERIFICATION.md) for details and the warning.

Participant input needed:

- [ ] Confirm earlier AI tool/model history.
- [ ] Rehearse Docker and browser workflow on the review machine.
- [ ] Record the demo video.
- [ ] Supply the final GitHub URL and live URL if required.

No invented links, external publication or remote push.
