# Run Safeguard Audit on a VM

The questionnaire, saving and reports work on Windows and Linux. Automatic device
checks inspect the computer running the application and currently support Windows.
On Linux they say **Not checked**; they do not inspect the visitor's computer.
Use a Windows VM when you need those Windows checks.

## Choose the application folder

- `flask-test/` is the original version, without passwords on its own saved work.
- `flask-test-main/flask-test/` includes password-protected Save, Resume and View.

Choose one folder as your running application. The original version rejects
password-protected records if both copies are pointed at the same database.

## Configure the existing MySQL database

Supply these environment variables to the process that starts Flask:

| Variable | Value |
| --- | --- |
| `SAFEGUARD_DB_HOST` | MySQL host; default `localhost` |
| `SAFEGUARD_DB_PORT` | MySQL port; default `3306` |
| `SAFEGUARD_DB_NAME` | Existing assessment database; default `auditing` |
| `SAFEGUARD_DB_USER` | Application database account |
| `SAFEGUARD_DB_PASSWORD` | That account's password |
| `SAFEGUARD_SECRET_KEY` | A private random value, kept stable across restarts |

Use an account limited to this database. Keep credentials out of source files.
Generate a session secret with `python -c "import secrets; print(secrets.token_hex(32))"`.
Without a configured secret, a random one is generated for the current process;
active sessions then expire when that process restarts. Use the same configured
secret for every worker of a single deployment.

For the password version, back up the existing database and run
`database/add_save_password.sql` with that database selected. This migration only
adds the missing column and can be run again. It preserves existing rows.
Older rows without a password hash remain in the database, but cannot be opened
through the password version; no shared password is assigned automatically.

The repository's `integration_checks/schema.sql` is a disposable test fixture that
drops tables. **Do not use it to initialize or upgrade an existing database.**
The existing database must contain your standards, questions and recommendations.
The four-question VM fixture is test data, not a production standards catalog.

## Start the chosen copy

Install that folder's `requirements.txt` into a Python 3.12 virtual environment.
Then run `python app.py` from the chosen folder and open `http://127.0.0.1:5000`.
The server starts with debugging off and listens locally. For a shared deployment,
retain the project's documented web server/proxy setup in `security/`.

## Read scan results correctly

Each check is optional and read only. Missing tools, unsupported providers and
timeouts produce **Not checked** text. A response received is not a compliance
pass. Microsoft Defender fields report its own status; another antivirus product's
registration alone does not prove that protection is active or current.

Reports retain the existing questionnaire scoring. Automated device responses are
separate observations and are not silently included in that score.

## Repeat the verification

The **Native VM end-to-end verification** workflow runs the two application copies
on Windows Server 2022 and Ubuntu 24.04. It uses fresh MySQL fixtures and real
Chromium interactions, retains report PDFs/screenshots/logs, and checks source
identity. Its results distinguish returned device evidence from checks that were
unavailable. Windows desktop versions need their own compatibility run.
