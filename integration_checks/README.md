# Flask and MySQL questionnaire integration

`python integration_checks/run.py` runs the actual Flask application through its
test client against a real, disposable MySQL service. Views, database queries,
answer mapping, session cookies, redirects and Jinja rendering are not mocked.
The fixture is in `schema.sql`, derived from the columns the application queries.
It is **not** a production schema/model compatibility or migration check.

The suite covers:

- Template-observer lifecycle: a completed real request must release the test's
  strongly referenced signal receiver and its captured template context.
- Start → Scan page → Questions → Results → Report, with repeated answers in
  every answer category, including two unanswered records, and remediation IDs.
- Two interleaved independent browser sessions using different standards.
- Save/resume after switching to a different standard, restored radio values,
  session clearing and actual persisted CSV, scores and completion state.
- Missing, invalid, completed and malformed saved records returning home without
  leaking a database connection or rendering another assessment's questions.
- Six warmup and 24 measured complete/save/resume cycles, with Python retained
  allocations under `tracemalloc` and actual MySQL server session counts after
  each cycle. Growth bounds are computed from the measured warmup variation and
  one measured transient allocation envelope, and all samples are recorded.

The memory check is a bounded regression check. It cannot prove zero leaks, does
not measure native MySQL connector allocations, and does not simulate long-lived
production workers. Database rows are deleted between measured cycles so the
test measures request lifecycle retention rather than intentional saved records.
MySQL's persistent observer connection is included in the reported baseline.
Evidence also records the installed package versions, MySQL server version,
GitHub commit and SHA-256 hashes of the executed Python source and fixture schema.
Memory evidence includes observer counts and the 12 largest retained allocation
increases, with source locations, to distinguish application and harness growth.

## Platform and scope

The Linux job imports `winreg` through a small fail-closed import shim because
the unchanged Windows-only scan blueprint imports it at module level. No device
scan endpoint is invoked. A request hook rejects any accidental attempt to invoke
`/firewallantivirus`, `/update` or `/access`. Windows registry, PowerShell, actual
hardware scans, browser JavaScript, and production database access are untested by
this job. Browser/static contracts are handled by the separate frontend job.

`prepare_requirements.py` decodes the application's UTF-16 or UTF-8 requirements
and copies its exact pinned versions into a Linux installation file. It excludes
only Windows-specific `WMI` / `pywin32` packages. It does not substitute different
versions if installation fails. `pip check` runs after installation. Therefore
this job verifies the declared questionnaire runtime subset, not the complete
Windows deployment environment.

## Running against an explicitly disposable service

Set the following environment variables. The test refuses other hosts, database
names or account names before importing the application; it replaces every
blueprint's database configuration before making any request.

```text
SAFEGUARD_TEST_DB_MODE=disposable-local-mysql-only
SAFEGUARD_TEST_DB_HOST=127.0.0.1
SAFEGUARD_TEST_DB_PORT=<published service port>
SAFEGUARD_TEST_DB_NAME=safeguard_integration
SAFEGUARD_TEST_DB_USER=safeguard_test
SAFEGUARD_TEST_DB_PASSWORD=<disposable service password>
INTEGRATION_REPORT=<path for evidence JSON>
```

The account requires permissions only on `safeguard_integration` and visibility
of its own sessions through `information_schema.PROCESSLIST`. The suite recreates
its tables and deletes its fixture saves. Never point it at a database with data
to keep. CI provisions its own MySQL 8.0 container and uses no repository secrets.
The workflow has read-only GitHub permissions, pinned action revisions and a
10-minute job limit. CI execution evidence, not the presence of these files,
determines pass/fail status.

The existing positional saved-answer format does not store rule identities or
version the standard. The application retains its existing query order. This
fresh fixture checks positional mapping and remediation identity; it cannot prove
the identity of historical production CSV entries after rule ordering changes.
