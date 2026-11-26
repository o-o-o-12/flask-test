# Offline frontend verification

This packet compiles all application Python sources without importing them, renders the real Jinja templates, and exercises the candidate frontend in Chromium. It never starts Flask, opens a database, invokes Windows commands, or contacts a live scan endpoint.

The browser consumes rendered local fixtures at `http://safeguard-offline.invalid`. Every page request is either fulfilled from those fixtures, fulfilled by a deterministic scan-response fixture, or aborted. No route calls `continue()`. The fixture transport proves request construction, response handling, and the browser consumer; it does not prove the external backend or operating-system scan works.

## Versions

| Component | CI pin | Evidence |
| --- | --- | --- |
| Python | 3.13.5 | Observed local template runtime |
| Jinja2 | 3.1.6 | Observed local template runtime |
| Node | 24.22.3 | Observed local JavaScript runtime |
| Playwright | 1.62.1 | Observed installed package; matching browser is installed by its official CLI |
| axe-core | 4.14.1 | Pinned accessibility audit dependency; not shipped with the application |
| MarkupSafe | 3.0.4 | Aligned with the application requirements by the integration owner; local static pass used 2.1.5, so CI supplies the matching-environment validation |

The packet has its own `package.json`; it does not add a runtime Node dependency to the Flask application. Playwright and its `playwright-core` dependency use exact versions. Installation does not run npm lifecycle scripts. The workflow uses official GitHub Actions pinned to commits that the integration owner verified against the official v4/v5 refs on 2026-11-25.

## Run locally or in CI

From the repository root, after installing Python and Node versions above:

```sh
python -m pip install -r frontend_checks/requirements.txt
npm --prefix frontend_checks install --ignore-scripts --no-package-lock --no-audit --no-fund
npm --prefix frontend_checks exec -- playwright install --with-deps chromium
python frontend_checks/compile_python.py
python frontend_checks/model_inventory.py --out /tmp/safeguard-frontend-checks/results
python frontend_checks/render_fixtures.py
python frontend_checks/static_contracts.py
node --check flask-test/static/js/script.js
node frontend_checks/browser_checks.cjs
node frontend_checks/accessibility_checks.cjs
node frontend_checks/metrics.cjs
node frontend_checks/mutate.cjs
```

Each Python/browser script accepts explicit paths; see `--app`, `--rendered`, `--out`, `--source`, and `--browser` in the commands used by the workflow. Default output paths are beneath the operating system's temporary directory. CI explicitly uses `$RUNNER_TEMP`. Nothing writes sample data into production directories. The optional model inventory reads `.mwb` ZIP/XML files and emits only model filenames, table names, and column names. An absent/unrecognized model is informational, not a frontend gate.

Use an existing owned browser binary without installing another one:

```sh
node frontend_checks/browser_checks.cjs --browser /absolute/path/to/chrome
```

The GitHub workflow installs Chromium normally through the official Playwright CLI. Installation failure fails the job; it is not treated as a passed or skipped browser check. The separately owned optional application proxy has its own [policy verification](../security/README.md#verification).

## Checks and meaning

| Stage | Coverage |
| --- | --- |
| Python compile | Every `.py` source under `flask-test/`, with the original six files required; `compile()` only, no imports, execution, `.pyc` writes, or source excerpts in artifacts |
| Template compile | All nine real templates with StrictUndefined and route-shaped representative, empty, saved-answer, and escaping fixtures |
| Static contracts | Native required controls, exact submitted field names/scoring, saved radio selection, Save/Back validation bypass, scan URLs, shared script, landmarks and IDs |
| Browser behavior | Selection, no-JavaScript native select validation, radio Save/Back/Next/Submit, preview zero-fetch, explicit scans, plain text, HTML/traceback/empty/HTTP errors, timeout/retry/skip, unsafe URL rejection, theme storage denial and print |
| Browser layout | Five main stage screenshots at 1440px and 320px, with horizontal-overflow assertions; screenshots are sample data and need visual review |
| Accessibility | axe WCAG A/AA rules, Chromium accessibility tree and computed styles, named controls, 24px targets, native keyboard reachability and visible focus, both themes, forced colors and reduced motion; negative calibrations must detect real defects |
| Report 3 export | Seven exact manual questions from the supplied report, sample answers yielding 2/2/3/0, distinct record IDs and recommendations, a tagged PDF with outline and an explicit sample-data disclosure |
| Resource retention | Precise coverage disabled; five warm-up then 30 measured scan/skip/theme cycles, each consuming one fixture and displaying its exact response; zero remaining scan timers, exactly one click handler on each target before/after, forced-GC retained heap growth at most 2 MiB, and at most 20 added DOM nodes |
| Coverage/complexity | Actual V8 precise coverage ranges and a Babel AST complexity counter; per-function CRAP must be below 30 |
| Targeted mutation | Four covered critical-path mutations, each in a fresh scratch tree cut from the exact clean committed candidate |

The resource check is a focused leak regression smoke test. Its modest absolute heap/node allowances account for browser bookkeeping. It is not a long-running production memory profile or a broad performance benchmark. Listener counts and timer cleanup have exact assertions.

The accessibility audit records native focus scrolling before and after a bounded settling period without moving focus or scrolling for the application. A deliberate fixed overlay must still fail. Theme transitions also settle before the full-page audit, with button contrast recorded on both sides. Forced-color contrast uses browser-used foreground/background values because [axe issue 3978](https://github.com/dequelabs/axe-core/issues/3978) documents mixed forced/authored colors; raw axe findings remain in the artifact, every other rule stays enforced, and an unreadable forced-color opt-out must be detected. These checks are bounded evidence, not full WCAG or PDF/UA certification.

`report3_fixture.json` is verification-only data. It does not seed a production database or change the assessment framework. `report3-demonstration.pdf` is generated from the actual report template in Chromium; this is distinct from a successful native print-dialog download in the live preview.

The resource session is permanently separate from coverage collection. In the initial green run, precise coverage was active during the forced-GC snapshots, so the recorded heap increase could include coverage-induced retention. V8 documents that precise coverage can keep objects alive artificially; the [Profiler protocol](https://chromedevtools.github.io/devtools-protocol/tot/Profiler/) also describes releasing execution-count records when coverage stops. The application heap gate now runs with coverage off and retains the original 2 MiB budget and all timer/listener/DOM checks. Behavior tests supply coverage independently.

The optional `--diagnose-memory` flag runs one additional fresh-page copy of the same five-plus-30-cycle workload with precise coverage on, then stops coverage and takes another forced-GC snapshot. The workflow currently requests this bounded paired diagnostic. Its measurements are written to `memory-coverage-off.json`, `memory-coverage-on.json`, and `memory-diagnostic.json`, with the diagnostic ranges in a separate file excluded from behavior coverage metrics. The coverage-on run is explanatory evidence; the unchanged heap gate belongs to the independent coverage-off run. Raw measurements are persisted before threshold assertions, and partial progress/failure snapshots survive an early failure. This does not establish the source of any remaining retained objects without additional evidence. The primary description of coverage-induced retention is in [V8's coverage implementation notes](https://v8.dev/blog/javascript-code-coverage).

Coverage is the union of actual V8 character ranges, with the most specific range taking precedence within each snapshot. Percentages count non-whitespace UTF-16 units and exclude nested function bodies from parent-function metrics. They are **not branch or line coverage**. Complexity is one plus each branch, loop, conditional expression, catch, logical expression, and non-default switch case. Raw V8 data and the calculation are retained for review.

Mutation testing requires a green browser result, green metrics, an unchanged source hash, the same commit, and a clean checkout. It prints a measured conservative ETA before execution. The four targets are the preview guard, same-origin guard, HTML-result rejection, and timeout cleanup. Only covered targets may be mutated. There is a four-minute campaign cap and a 90-second per-process cap; tool errors, process timeouts, missing results, changed anchors, and budget stops are **inconclusive**, never killed mutants. Any survivor or inconclusive result fails the stage. This small explicit campaign is not described as a full Stryker run.

## Evidence and failure handling

The workflow runs for pushes to `main` and `frontend/safeguard-five-step-ui`, pull requests to `main`, and manual dispatch. Immediately after source compilation it also runs the separately owned `workflow_checks/run.py` sealed unit and consumer integration suite. Evidence uploads run with `always()` and contain summaries, frontend-only coverage, screenshots, the sample report PDF, browser logs, resource snapshots, and mutation results. They do not upload backend source, `.mwb` contents, database values, credentials, or scratch checkouts.

A browser launch error writes an infrastructure error and exits nonzero. Failed assertions exit nonzero. The workflow has a 15-minute outer timeout. Subsequent gates do not run after failure. No new suite is considered passed until the actual GitHub Actions run is inspected.

These checks establish frontend and source-compilation evidence. Backend unit/integration tests, database behavior, Windows scan behavior, an independent design review, and release approval remain separately owned. A static pass or screenshot cannot stand in for those gates.

## Provenance

The original verification files remain sealed outside the repository. This portable copy makes the following explicit changes: repository-relative source paths; temporary-directory output defaults; standard npm module resolution; optional browser selection; deterministic failure cleanup; an extra malformed-URL fixture; focused resource retention checks; actual V8/AST metrics; and the bounded mutation runner. Original assertions were retained.

Original SHA-256 values:

| Original file | SHA-256 |
| --- | --- |
| render_fixtures.py | fbaa91a9a663faa2d19fd57f5b903d87a51d1b9213373a33f3ecd64c61558b3d |
| static_contracts.py | 10e636382e37a82ab96ae8d66d576ae6d6a687ec545b0da64bb5f5711e06c530 |
| frontend_checks.cjs | c3d2f6f5316eba3bea80acfa8f07920b75602b657100ffdaffa0bceeb514b29b |
| measure_complexity.cjs | 2512f4b3ff4ae37ddb3c2954bb9891c90c8d024f425b5878f9e0495d0957213d |

The first local pass established template/static/syntax results only. Its browser attempt was blocked by an absent Chromium binary. No browser coverage or mutation result is inherited from that attempt.

Primary references: [Playwright CI](https://playwright.dev/docs/ci), [Playwright browsers](https://playwright.dev/docs/browsers), [GitHub's official Node starter workflow](https://github.com/actions/starter-workflows/blob/main/ci/node.js.yml), and [GitHub Python testing guidance](https://docs.github.com/en/actions/tutorials/build-and-test-code/python).
