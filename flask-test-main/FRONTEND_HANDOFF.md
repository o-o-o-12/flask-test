# Safeguard Audit implementation handoff

## Front end

The five stages use the existing Flask template names and routes: Start, Scan,
Questions, Results, and Report. The shared layout supplies responsive progress
navigation, keyboard focus, dark/light themes, and print styling. No build step,
external font, or frontend framework is required to serve these assets.

Start and Resume both submit `category_id` and their existing `action` values.
Questions render the supplied rule, preserve its identifier and scoring values,
and use native form validation. The backend remains the source of questions,
recommendations, assessment records, and results.

Scan requests occur only after a Run click. A returned text response is labeled
“Response received”; it is not classified as a compliance pass. Skipped,
unavailable, failed, and timed-out checks remain “Not checked.” Responses are
inserted as text. Each request has a timeout and restores its controls after
completion. Skip changes the current screen only; it is not a persisted finding.

Results and Report distinguish self-reported answers and unanswered items.
The existing backend groups “Partly” and “Not sure”; the labels preserve that
meaning. Assessment record IDs are not relabeled as NIST control numbers.
The report can be printed or saved as PDF through the browser print dialog.

The visual system uses a dark navy background and blue actions. Red marks not-met
answers, yellow marks partial or uncertain answers, green marks self-reported met
answers, and orange marks a running scan. Text labels carry the same meaning when
color is unavailable. The report has its own print layout and retains evidence
limits in the exported document.

## Workflow repairs

Separate changes repair saved-assessment selection and restoration, pair repeated
answers with the correct rule, and associate recommendations by rule identity.
Questionnaire rules are request-local rather than process-global. Database
cursors and connections close on both success and exceptions; unused connections
in result rendering are removed.

Existing saved answers remain positional CSV. The patch preserves the existing
query order and storage format. It does not migrate historical records or prove
their identity when a standard's rule membership/order has changed. That requires
a verified schema and a deliberate data migration.

## Verification boundaries

`frontend_checks/` owns template/form contracts, real browser checks against
offline fixtures, screenshots, resource measurements, coverage, and four bounded
mutations. `workflow_checks/` contains sealed unit regressions with the recorded
failing baseline. `integration_checks/` exercises the actual Flask routes and
templates against a disposable MySQL fixture.

The workflows record actual outcomes and upload evidence even on failure.
Compilation is separate from application startup and integration. Linux
questionnaire integration does not exercise Windows device-check APIs. It uses
a fixture schema and cannot establish compatibility with an existing database.

Automated scan evidence is not stored in the current report context. The actual
NIST question set, revision/control mapping, Windows read-only scan verification,
and historical saved-data compatibility remain backend/data acceptance items.
The interface and report identify the assessment as preliminary.

The Report 3 verification fixture reproduces its seven manual questions with
sample answers; it does not install those questions in the team's database.
Screenshots and exported sample PDFs must be labeled as demonstration evidence.

## Optional browser security proxy

`security/nginx/local.conf` and [the setup handoff](security/README.md) provide an
opt-in local reverse proxy for the backend owner. It enforces a fixed browser
origin, protects session and scan request routes, denies framing and outside
scripts/forms through CSP, and supplies response headers and cookie flags.
Nothing in the frontend starts or deploys it.

`proxy_checks/` verifies actual NGINX against disposable local HTTP fixtures and
checks the real rendered frontend in Chromium under that policy. It does not run
Flask, MySQL or Windows scans. Direct access to the Flask listener bypasses this
proxy unless the backend owner isolates it or enforces equivalent controls.
Authentication, assessment ownership, CSRF tokens, secrets, debug-off deployment,
server validation and production HTTPS remain backend acceptance requirements.
