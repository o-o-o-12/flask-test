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
