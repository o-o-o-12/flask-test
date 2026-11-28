"""Exercise the real portable app over HTTP on a disposable GitHub Linux VM.

The MySQL service and database must be fresh. No Windows shim, route replacement,
or browser response interception is used. The sealed browser journey is reused.
"""

import hashlib
import importlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request

import mysql.connector
from werkzeug.serving import make_server


ROOT = Path(__file__).resolve().parents[1]
ALLOWED_APPS = {"flask-test", "flask-test-main/flask-test"}
BROWSER_SHA256 = "b5548715c5f20711fc66dab583809883d69fba2a16a39279ad3b44287a8013f1"
STARTED = time.monotonic()
REPORT = {
    "platform": platform.platform(),
    "python": platform.python_version(),
    "app_directory": os.environ.get("VM_APP_DIR"),
    "database_fixture": "Fresh loopback MySQL service with synthetic assessment data; production data not accessed.",
    "changes_to_application": "Environment configuration only; no application source, function, OS API or browser response is replaced.",
    "native_endpoints": {},
    "passed": False,
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_hashes(target):
    return {path.relative_to(ROOT).as_posix(): sha256(path)
            for path in sorted(target.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts}


def guarded_configuration():
    if platform.system() != "Linux" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("This probe requires a disposable GitHub Linux runner.")
    if os.environ.get("SAFEGUARD_DISPOSABLE_VM") != "1":
        raise RuntimeError("The explicit disposable VM marker is required.")
    if os.environ.get("VM_APP_DIR") not in ALLOWED_APPS:
        raise RuntimeError("The application directory is outside the two approved variants.")
    expected = {"SAFEGUARD_DB_HOST": "127.0.0.1", "SAFEGUARD_DB_PORT": "3306",
                "SAFEGUARD_DB_NAME": "safeguard_vm"}
    if any(os.environ.get(key) != value for key, value in expected.items()):
        raise RuntimeError("Only the fixed loopback disposable database is allowed.")
    user = os.environ.get("SAFEGUARD_DB_USER", "")
    password = os.environ.get("SAFEGUARD_DB_PASSWORD", "")
    if not user or user == "root" or not password:
        raise RuntimeError("A separate synthetic service account and password are required.")
    os.environ.setdefault("SAFEGUARD_SECRET_KEY", secrets.token_urlsafe(48))
    os.environ["VM_BASE_URL"] = "http://127.0.0.1:5123"
    return {"host": "127.0.0.1", "port": 3306, "database": "safeguard_vm",
            "user": user, "password": password, "connection_timeout": 5}


def execute_file(cursor, path):
    # Both committed inputs contain simple statements; no stored procedures or
    # delimiter changes. Strip whole-line comments before splitting statements.
    sql = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                    if not line.lstrip().startswith("--"))
    for statement in sql.split(";"):
        if statement.strip():
            cursor.execute(statement)
            if cursor.with_rows:
                cursor.fetchall()


def verify_password_migration(cursor):
    """Prove the additive migration preserves a known legacy row and reruns."""
    migration = ROOT / "database/add_save_password.sql"
    REPORT["password_migration_sha256"] = sha256(migration)
    fixture_id = 1
    cursor.execute(
        "INSERT INTO Save (Save_ID,Standard_ID,Answer,Results,Complete) VALUES (%s,1,%s,-2,0)",
        (fixture_id, "-2,null,null,null"),
    )
    cursor.execute("SELECT * FROM Save WHERE Save_ID = %s", (fixture_id,))
    before = dict(zip(cursor.column_names, cursor.fetchone()))
    cursor.execute("SELECT COUNT(*) FROM Save")
    before_count = cursor.fetchone()[0]
    checks = []
    for attempt in (1, 2):
        execute_file(cursor, migration)
        cursor.execute("SELECT * FROM Save WHERE Save_ID = %s", (fixture_id,))
        after = dict(zip(cursor.column_names, cursor.fetchone()))
        cursor.execute("SELECT COUNT(*) FROM Save")
        count = cursor.fetchone()[0]
        preserved = {key: after.get(key) for key in before} == before and count == before_count
        nullable = "Password" in after and after["Password"] is None
        checks.append({"run": attempt, "legacy_fields_preserved": preserved,
                       "row_count": count, "password_is_null": nullable})
        if not preserved or not nullable:
            raise RuntimeError("The password migration changed the synthetic legacy assessment.")
    cursor.execute("DELETE FROM Save WHERE Save_ID = %s AND Answer = %s AND Complete = 0",
                   (fixture_id, "-2,null,null,null"))
    if cursor.rowcount != 1:
        raise RuntimeError("The known migration fixture was not removed exactly once.")
    REPORT["password_migration"] = {"legacy_row_before": before, "checks": checks,
                                    "known_fixture_removed": True}
    REPORT["password_migration_executed"] = True


def seed_database(connection, nested):
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT DATABASE(), VERSION()")
        name, version = cursor.fetchone()
        if name != "safeguard_vm":
            raise RuntimeError("Connected to an unexpected database.")
        REPORT["mysql_server_version"] = version
        cursor.execute("SHOW TABLES")
        if cursor.fetchall():
            raise RuntimeError("Refusing to reset a nonempty database; provision a fresh VM service.")
        REPORT["database_was_empty"] = True
        fixture = ROOT / "integration_checks/schema.sql"
        REPORT["schema_fixture_sha256"] = sha256(fixture)
        execute_file(cursor, fixture)
        cursor.execute("INSERT INTO Standards (Standard_ID,Name) VALUES (1,'VM fixture standard')")
        if nested:
            verify_password_migration(cursor)
        cursor.execute("SHOW COLUMNS FROM Save")
        REPORT["fixture_save_columns"] = [row[0] for row in cursor.fetchall()]
        for rule_id in range(101, 105):
            cursor.execute("INSERT INTO Rules (Rule_ID,Description,Importance) VALUES (%s,%s,%s)",
                           (rule_id, f"VM question {rule_id}", f"VM importance {rule_id}"))
            cursor.execute("INSERT INTO Standard_Rules (Standard_ID,Rule_ID) VALUES (1,%s)", (rule_id,))
            cursor.execute("INSERT INTO Remediations (Rule_ID,Corrections) VALUES (%s,%s)",
                           (rule_id, f"VM correction {rule_id}"))
        connection.commit()
    finally:
        cursor.close()


def native_request(path):
    started = time.monotonic()
    try:
        with urllib.request.urlopen("http://127.0.0.1:5123" + path, timeout=15) as response:
            status, body = response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        status, body = error.code, error.read().decode("utf-8", errors="replace")
    return {"status": status, "body": body,
            "elapsed_seconds": round(time.monotonic() - started, 3)}


def persistence_evidence(connection):
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SELECT Save_ID,Standard_ID,Answer,Results,Complete FROM Save ORDER BY Save_ID")
        rows = cursor.fetchall()
        REPORT["persisted_assessments"] = rows
        REPORT["complete_assessment_persisted"] = any(
            row["Answer"] == "-2,0,1,2" and row["Results"] == 1 and row["Complete"] == 1 for row in rows)
        REPORT["incomplete_assessment_persisted"] = any(
            row["Answer"] == "-2,null,null,null" and row["Results"] == -2 and row["Complete"] == 0 for row in rows)
    finally:
        cursor.close()


def main(out):
    configuration = guarded_configuration()
    target = (ROOT / os.environ["VM_APP_DIR"]).resolve()
    actual_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=10).strip()
    expected = os.environ.get("VM_SOURCE_SHA") or os.environ.get("GITHUB_SHA")
    if not expected or actual_commit != expected:
        raise RuntimeError("The tested checkout does not match the declared source revision.")
    REPORT["source_commit"] = actual_commit
    REPORT["source_hashes_before"] = source_hashes(target)
    REPORT["packages"] = {name: importlib.metadata.version(name)
                          for name in ("Flask", "Werkzeug", "mysql-connector-python")}
    virtual = subprocess.run(["systemd-detect-virt", "--vm"], capture_output=True, text=True, timeout=10)
    REPORT["virtual_machine"] = {"returncode": virtual.returncode,
                                  "stdout": virtual.stdout.strip(), "stderr": virtual.stderr.strip()}
    if virtual.returncode != 0 or virtual.stdout.strip() in ("", "none"):
        raise RuntimeError("The Linux runner has not established virtual-machine identity.")
    browser_script = ROOT / "vm_checks/browser.cjs"
    REPORT["browser_driver_sha256"] = sha256(browser_script)
    if REPORT["browser_driver_sha256"] != BROWSER_SHA256:
        raise RuntimeError("The sealed browser journey has changed.")
    browser_wrapper = ROOT / "vm_checks/run_browser_checks.cjs"
    REPORT["browser_wrapper_sha256"] = sha256(browser_wrapper)
    connection = mysql.connector.connect(**configuration)
    connection.autocommit = True
    server = None
    try:
        seed_database(connection, os.environ["VM_APP_DIR"].startswith("flask-test-main/"))
        sys.path.insert(0, str(target))
        app_module = importlib.import_module("app")
        REPORT["imported_application"] = str(Path(app_module.__file__).resolve())
        if Path(app_module.__file__).resolve() != target / "app.py":
            raise RuntimeError("Imported the wrong application root.")
        log = logging.FileHandler(out / "application.log", encoding="utf-8")
        logging.getLogger("werkzeug").addHandler(log)
        app_module.app.logger.addHandler(log)
        server = make_server("127.0.0.1", 5123, app_module.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        REPORT["home"] = native_request("/")
        for route in ("/firewallantivirus", "/update", "/access"):
            REPORT["native_endpoints"][route] = native_request(route)
        REPORT["linux_windows_checks_explicitly_unavailable"] = all(
            result["status"] == 200 and "not checked" in result["body"].lower()
            and "windows" in result["body"].lower() for result in REPORT["native_endpoints"].values())
        browser = subprocess.run(["node", str(browser_wrapper)], cwd=ROOT,
                                 capture_output=True, text=True, timeout=360)
        (out / "browser.log").write_text(browser.stdout + browser.stderr, encoding="utf-8")
        print(browser.stdout, end="", flush=True)
        print(browser.stderr, end="", file=sys.stderr, flush=True)
        REPORT["browser_exit_code"] = browser.returncode
        browser_result = out / "browser-results.json"
        if browser_result.exists():
            REPORT["browser_results"] = json.loads(browser_result.read_text(encoding="utf-8"))
        persistence_evidence(connection)
        REPORT["source_hashes_after"] = source_hashes(target)
        REPORT["application_source_unchanged"] = REPORT["source_hashes_before"] == REPORT["source_hashes_after"]
        REPORT["passed"] = all((REPORT["home"]["status"] == 200,
                                REPORT["linux_windows_checks_explicitly_unavailable"],
                                browser.returncode == 0, REPORT.get("browser_results", {}).get("passed") is True,
                                REPORT["complete_assessment_persisted"], REPORT["incomplete_assessment_persisted"],
                                REPORT["application_source_unchanged"]))
    finally:
        if server:
            server.shutdown()
            server.server_close()
        connection.close()


if __name__ == "__main__":
    destination = Path(os.environ["VM_EVIDENCE_DIR"]).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    try:
        main(destination)
    except Exception as error:
        REPORT["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        traceback.print_exc()
    finally:
        REPORT["elapsed_seconds"] = round(time.monotonic() - STARTED, 3)
        (destination / "vm-results.json").write_text(json.dumps(REPORT, indent=2) + "\n", encoding="utf-8")
        summary = {key: value for key, value in REPORT.items()
                   if key not in {"source_hashes_before", "source_hashes_after", "home", "browser_results"}}
        print(json.dumps(summary, indent=2), flush=True)
    sys.exit(0 if REPORT["passed"] else 1)
