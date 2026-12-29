# AI usage disclosure

## AI tools actually used

- **ChatGPT / Codex coding agent (this reviewer preparation pass, 29 Dec 2026):** inspected the repository, identified and corrected review-blocking issues, wrote regression coverage, executed commands and tests, and revised README, verification notes and demo script.
- **Earlier development:** the pre-existing AI-USAGE.md recorded OpenCode with DeepSeek V4.1 Flash for earlier implementation, tests and documentation. This pass did not invoke OpenCode or that model and has not independently verified the earlier tool/model history. Participant input is needed to confirm or amend that disclosure before submission.

No external AI service, deployment service or remote publication was invoked in this pass.

## Tasks assigned to AI

- Inspect the existing workflow, import/normalization, recommendation rules, persistence and failure handling; avoid adding new product features.
- Correct the stale offline shell behavior and nginx upload-limit mismatch, clearly label newly entered conversation data, and allow a separate local review instance without deleting the existing volume.
- Verify the supplied source data, exercise fresh database import and repeat startup, persistence, OA0008 comparison, scoping, missing values, QR/manual confirmation, retry and duplicate prevention; run the available test/build commands and distinguish environment-blocked checks.
- Prepare concise reviewer startup instructions and a five-minute demo script using explicitly fictional conversation details.

## Human decisions and validation

- The participant requested the review within fifteen minutes, specified the checks, instructed that new conversation details be identified as demo data, prohibited new product features and prohibited external publishing/pushing without authorization.
- The supplied source CSVs and hackathon problem form the basis of the project; AI did not modify the CSVs in this pass.
- Existing product thresholds, conversation prompts and simulated verification behavior are proposed demo configuration; they should be reviewed by the participant and business stakeholders.
- The assistant ran the tests and checks documented in [docs/REVIEW-VERIFICATION.md](docs/REVIEW-VERIFICATION.md). Participant validation of the final browser flow, Docker startup on their own machine, recorded video and submission details is still needed. No claim that the participant already reviewed or approved the code.

## An actual AI mistake and correction

The AI-created offline shell previously served cached HTML first, including when online. After the Help Center was implemented, the participant reported that `/docs` showed “Page not found.” The assistant checked the live page in the prior interaction and confirmed the documentation API was reachable, while the same server at a fresh browser origin (127.0.0.1) rendered the Help Center. That exposed the stale frontend-cache behavior. In this pass, a new regression test demonstrated the specific bug: the test expected the online current release, but received the cached release instead (assertion expected “current”, actual undefined).

The worker was corrected to prefer online navigation, retain its own precached HTML/assets as an offline fallback and activate the new worker after successful installation. The regression test passed, along with all seven frontend tests and the production build. This is automated regression evidence; the final rebuilt app was not re-deployed or re-tested in the live browser in this pass because Docker access was unavailable.

## AI inside the application

The default runtime has no real LLM or speech service. The mock transcriber generates scripted example transcripts from uploaded audio metadata/hash, not from recognition of the spoken words. The local rule-based extractor produces suggestions grounded in those mock or edited transcript excerpts. A BDM may review, edit, accept or reject them. Role-play conversation details and new records are demo data, separate from imported historical logs; they are not validated sales, payment, attendance or owner acknowledgement. No external AI, SMS or payment calls are required by the default configuration.

## Verification and submission gaps

85 backend tests (with a temporary test-only sandbox event-loop workaround and deterministic OTP cooldown test), seven frontend tests, TypeScript/production build, direct CLI import/repeat import and Compose config validation passed. Actual Docker startup was blocked by daemon permissions. See the full verification record for limitations and the warning.

Participant input needed: confirm any earlier AI tools/models, rehearse on Docker and the reviewer browser, record the demo video, supply the final GitHub repository URL and live URL if required. No invented links, external publication or remote push in this pass.
