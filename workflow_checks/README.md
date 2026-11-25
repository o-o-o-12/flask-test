# Workflow incident unit checks

Run from any directory with Python 3.10 or newer:

```sh
python3 /path/to/checkout/workflow_checks/run.py
```

`run.py` supplies the checkout's `flask-test` source directory. Set `WORKFLOW_SOURCE` explicitly to test another checkout. The sealed original test file is intentionally byte-identical to the first failing run; use the runner for a portable default source path.

These tests execute AST-extracted functions from the actual route files. Flask request/session/render boundaries and the MySQL transport are isolated fixtures. They do not import the app, run a MySQL server, perform device scans, or establish browser/Flask/MySQL integration. The separate `integration_checks` suite owns real local Flask and disposable MySQL integration.

The original upstream snapshot `f0ad92fa755adcf1df1183276588a5140a413708` produced 28 failing assertions across 14 test methods before source changes. `red-seal.json` pins the original test bytes. `red-output.txt` records that run; no source credentials are included.

The contracts cover repeated answers in every category, remediations supplied in a different order, mismatched answer counts, selection/resume state boundaries, a deterministic two-request rule-state collision, and cursor/connection cleanup on query failures.

The runner also discovers 13 supplemental consumer tests in
`test_workflow_consumers.py`, for 27 test methods in total. These cover question
navigation, start/resume/save/submit consumers, empty findings, and missing
records. They supplement the original sealed regression tests; they do not
replace the recorded failing baseline.

`quality-evidence.json` records the measured workflow candidate and its source
hashes: 277 of 280 changed executable lines observed under these isolated
fixtures, 34 of 34 changed functions observed, and eight targeted mutants killed
by assertions. This is scoped line tracing and a bounded mutation sample, not
whole-application branch coverage or an exhaustive mutation campaign. Runtime
Flask/MySQL and memory results are recorded separately by GitHub Actions.

## Remaining data limitation

Existing saved answers are positional CSV without stored rule identities. The patch preserves the existing rule query order and does not introduce `ORDER BY`, change the database schema, or migrate stored answers. The original schema and historical row ordering have not been verified. Changes to a standard's rule membership/order can still make historic answer identities ambiguous even when answer counts match. Resolving that requires a verified schema and a deliberate versioned save-data migration. The tests do not certify historical data compatibility beyond preserving the existing contract.
