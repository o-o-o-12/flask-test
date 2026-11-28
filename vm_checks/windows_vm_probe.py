"""Run unchanged application source against native Windows and disposable MySQL."""

import ctypes
import hashlib
import importlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request

import mysql.connector
from werkzeug.serving import make_server


ROOT = Path.cwd()
TARGET = (ROOT / os.environ["VM_APP_DIR"]).resolve()
OUT = Path(os.environ["VM_EVIDENCE_DIR"])
OUT.mkdir(parents=True, exist_ok=True)
EXPECTED = "c2aa29600c65020fd2b278b06b399d8b3037d316"
REPORT = {
    "source_commit": EXPECTED,
    "app_directory": os.environ["VM_APP_DIR"],
    "platform": platform.platform(),
    "python": platform.python_version(),
    "database_fixture": "Synthetic test data; not a production database or migration validation.",
    "changes_to_application": "Only runtime database configuration points at the disposable loopback database; no application source, function, scan, subprocess or browser response is replaced.",
    "native_endpoints": {},
    "passed": False,
}


def record_command(name, command, timeout=30):
    completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    record = {"returncode": completed.returncode, "stdout": completed.stdout.strip(), "stderr": completed.stderr.strip()}
    REPORT[name] = record
    return record


def source_hashes():
    return {
        str(path.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(TARGET.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def native_request(path):
    started = time.monotonic()
    try:
        with urllib.request.urlopen("http://127.0.0.1:5123" + path, timeout=35) as response:
            status = response.status
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        status, body = error.code, error.read().decode("utf-8", errors="replace")
    except Exception as error:
        return {"status": None, "error": type(error).__name__, "elapsed_seconds": round(time.monotonic() - started, 3)}
    return {"status": status, "body": body, "elapsed_seconds": round(time.monotonic() - started, 3)}


def main():
    if os.name != "nt" or not os.environ.get("RUNNER_TEMP") or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("This probe requires the explicitly disposable Windows GitHub runner.")
    actual_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if actual_commit != EXPECTED:
        raise RuntimeError("Source commit mismatch.")
    REPORT["source_hashes_before"] = source_hashes()
    REPORT["packages"] = {name: importlib.metadata.version(name) for name in ("Flask", "Werkzeug", "mysql-connector-python", "WMI")}
    powershell = shutil.which("powershell.exe")
    if not powershell:
        raise RuntimeError("Native Windows PowerShell is not installed.")
    record_command("guest", [powershell, "-NoProfile", "-Command", "Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber | ConvertTo-Json"])
    record_command("machine", [powershell, "-NoProfile", "-Command", "Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model | ConvertTo-Json"])
    record_command("native_antivirus_provider", [powershell, "-NoProfile", "-Command", "$ErrorActionPreference='Stop'; Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | Select-Object displayName,productState | ConvertTo-Json"])
    REPORT["native_admin"] = bool(ctypes.windll.shell32.IsUserAnAdmin())
    installed = shutil.which("mysqld.exe")
    if not installed:
        candidates = sorted(Path("C:/Program Files/MySQL").glob("*/bin/mysqld.exe"))
        if len(candidates) != 1:
            raise RuntimeError("Expected one installed MySQL server; found " + str(len(candidates)))
        installed = str(candidates[0])
    server_binary = Path(installed).resolve()
    basedir = server_binary.parent.parent
    REPORT["mysql_binary_version"] = subprocess.check_output([str(server_binary), "--version"], text=True, timeout=15).strip()
    data = Path(tempfile.mkdtemp(prefix="safeguard-vm-mysql-", dir=os.environ["RUNNER_TEMP"]))
    initialized = subprocess.run([str(server_binary), "--no-defaults", "--initialize-insecure", f"--basedir={basedir}", f"--datadir={data}", "--console"], capture_output=True, text=True, timeout=90)
    (OUT / "mysql-initialize.log").write_text(initialized.stdout + initialized.stderr, encoding="utf-8")
    initialized.check_returncode()
    mysql_log = (OUT / "mysql.log").open("w", encoding="utf-8")
    database = subprocess.Popen([str(server_binary), "--no-defaults", f"--basedir={basedir}", f"--datadir={data}", "--port=3307", "--bind-address=127.0.0.1", "--mysqlx=0", "--console"], stdout=mysql_log, stderr=subprocess.STDOUT)
    http_server = None
    owner = None
    try:
        deadline = time.monotonic() + 45
        while True:
            if database.poll() is not None:
                raise RuntimeError("The disposable MySQL process exited before readiness.")
            try:
                owner = mysql.connector.connect(host="127.0.0.1", port=3307, user="root", password="", connection_timeout=2)
                break
            except mysql.connector.Error:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
        owner.autocommit = True
        cursor = owner.cursor()
        cursor.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s", (secrets.token_urlsafe(24),))
        cursor.execute("SELECT VERSION()")
        REPORT["mysql_server_version"] = cursor.fetchone()[0]
        password = secrets.token_urlsafe(24)
        cursor.execute("CREATE DATABASE safeguard_vm")
        cursor.execute("CREATE USER 'safeguard_test'@'127.0.0.1' IDENTIFIED BY %s", (password,))
        cursor.execute("GRANT ALL PRIVILEGES ON safeguard_vm.* TO 'safeguard_test'@'127.0.0.1'")
        cursor.execute("USE safeguard_vm")
        for statement in (ROOT / "integration_checks/schema.sql").read_text(encoding="utf-8").split(";"):
            if statement.strip():
                cursor.execute(statement)
        cursor.execute("SHOW COLUMNS FROM Save")
        REPORT["committed_fixture_save_columns"] = [row[0] for row in cursor.fetchall()]
        if os.environ["VM_APP_DIR"].startswith("flask-test-main/"):
            cursor.execute("ALTER TABLE Save ADD COLUMN Password VARCHAR(255)")
            REPORT["fixture_extension"] = "Added Save.Password VARCHAR(255) only to this temporary synthetic fixture because the nested application requires it; production model not validated."
        cursor.execute("INSERT INTO Standards (Standard_ID,Name) VALUES (1,'VM fixture standard')")
        for rule_id in range(101, 105):
            cursor.execute("INSERT INTO Rules (Rule_ID,Description,Importance) VALUES (%s,%s,%s)", (rule_id, f"VM question {rule_id}", f"VM importance {rule_id}"))
            cursor.execute("INSERT INTO Standard_Rules (Standard_ID,Rule_ID) VALUES (1,%s)", (rule_id,))
            cursor.execute("INSERT INTO Remediations (Rule_ID,Corrections) VALUES (%s,%s)", (rule_id, f"VM correction {rule_id}"))
        cursor.close()
        config = {"host": "127.0.0.1", "port": 3307, "database": "safeguard_vm", "user": "safeguard_test", "password": password, "connection_timeout": 5}
        sys.path.insert(0, str(TARGET))
        app_module = importlib.import_module("app")
        REPORT["imported_application"] = str(Path(app_module.__file__).resolve())
        if Path(app_module.__file__).resolve() != TARGET / "app.py":
            raise RuntimeError("Imported the wrong application root.")
        for number in range(1, 6):
            importlib.import_module(f"routes.step{number}").db_config = dict(config)
        logging.getLogger("werkzeug").addHandler(logging.FileHandler(OUT / "application.log", encoding="utf-8"))
        app_module.app.logger.addHandler(logging.FileHandler(OUT / "application.log", encoding="utf-8"))
        http_server = make_server("127.0.0.1", 5123, app_module.app, threaded=True)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        REPORT["home"] = native_request("/")
        for route in ("/firewallantivirus", "/update", "/access"):
            REPORT["native_endpoints"][route] = native_request(route)
        browser = subprocess.run(["node", os.environ["VM_BROWSER_SCRIPT"]], cwd=ROOT, timeout=360)
        REPORT["browser_exit_code"] = browser.returncode
        browser_report = OUT / "browser-results.json"
        if browser_report.exists():
            REPORT["browser_results"] = json.loads(browser_report.read_text(encoding="utf-8"))
        cursor = owner.cursor(dictionary=True)
        cursor.execute("SELECT Save_ID,Standard_ID,Answer,Results,Complete FROM Save ORDER BY Save_ID")
        REPORT["persisted_assessments"] = cursor.fetchall()
        cursor.execute("SELECT COUNT(*) AS count FROM Save WHERE Answer='-2,0,1,2' AND Results=1 AND Complete=1")
        REPORT["complete_assessment_persisted"] = cursor.fetchone()["count"] > 0
        cursor.execute("SELECT COUNT(*) AS count FROM Save WHERE Complete=0")
        REPORT["incomplete_assessment_persisted"] = cursor.fetchone()["count"] > 0
        cursor.close()
        REPORT["source_hashes_after"] = source_hashes()
        REPORT["application_source_unchanged"] = REPORT["source_hashes_before"] == REPORT["source_hashes_after"]
        REPORT["passed"] = browser.returncode == 0 and REPORT["home"].get("status") == 200 and REPORT["complete_assessment_persisted"] and REPORT["application_source_unchanged"] and all(value.get("status") == 200 for value in REPORT["native_endpoints"].values())
    finally:
        if http_server:
            http_server.shutdown()
            http_server.server_close()
        if owner:
            owner.close()
        if database.poll() is None:
            database.terminate()
            try:
                database.wait(timeout=15)
            except subprocess.TimeoutExpired:
                database.kill()
                database.wait(timeout=5)
        mysql_log.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        REPORT["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
        traceback.print_exc()
    finally:
        (OUT / "vm-results.json").write_text(json.dumps(REPORT, indent=2) + "\n", encoding="utf-8")
        summary = {key: value for key, value in REPORT.items() if key not in {"source_hashes_before", "source_hashes_after", "home", "browser_results"}}
        print(json.dumps(summary, indent=2), flush=True)
    sys.exit(0 if REPORT["passed"] else 1)
