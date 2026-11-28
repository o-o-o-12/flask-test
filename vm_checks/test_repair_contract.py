"""Defensive regression contracts using synthetic data and OS leaves only.

These unit checks are not native device, MySQL, or browser evidence. The separate
GitHub VM workflow supplies that evidence. No real saved assessments are accessed.
Run: python -m unittest discover -s vm_checks -p test_repair_contract.py -v
"""

from contextlib import ExitStack, contextmanager
from html.parser import HTMLParser
import importlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from flask import Flask
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
APP_ROOTS = [ROOT / "flask-test", ROOT / "flask-test-main/flask-test"]


@contextmanager
def windows_scan(app_root):
    """Only OS boundaries are simulated; Flask and route code execute normally."""
    key = SimpleNamespace(__enter__=lambda self: self, __exit__=lambda *args: None)
    class RegistryKey:
        def __enter__(self):
            return key
        def __exit__(self, *args):
            return False
    registry = SimpleNamespace(HKEY_LOCAL_MACHINE=1, OpenKey=lambda *a: RegistryKey(),
                               QueryValueEx=lambda *a: (1, 4))
    with ExitStack() as stack:
        stack.enter_context(patch.dict(sys.modules, {"winreg": registry}))
        stack.enter_context(patch("platform.system", return_value="Windows"))
        stack.enter_context(patch.object(sys, "platform", "win32"))
        spec = importlib.util.spec_from_file_location("subject_scan", app_root / "routes/step2.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        app = Flask("scan_contract")
        app.config["TESTING"] = False
        app.logger.disabled = True
        app.register_blueprint(module.step2)
        yield module, app.test_client()


class PlatformContract(unittest.TestCase):
    def test_session_secret_uses_configuration_and_has_no_shared_default(self):
        # The import shim only isolates configuration; the preceding Linux
        # startup contract deliberately has no shim.
        script = ("import sys,types,json,os; sys.modules['winreg']=types.ModuleType('winreg'); "
                  "import app; print(json.dumps({'configured': app.app.secret_key == "
                  "os.environ.get('SAFEGUARD_SECRET_KEY'), 'placeholder': "
                  "app.app.secret_key == 'replace_with_a_secure_key'}))")
        for root in APP_ROOTS:
            for configured in (False, True):
                with self.subTest(application=str(root.relative_to(ROOT)), configured=configured):
                    env = dict(os.environ)
                    env.pop("SAFEGUARD_SECRET_KEY", None)
                    if configured:
                        env["SAFEGUARD_SECRET_KEY"] = "synthetic-only-secret-for-contract-check"
                    result = subprocess.run([sys.executable, "-c", script], cwd=root, env=env,
                                            text=True, capture_output=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    facts = json.loads(result.stdout)
                    self.assertFalse(facts["placeholder"])
                    if configured:
                        self.assertTrue(facts["configured"])

    @unittest.skipIf(sys.platform == "win32", "Linux startup contract runs on Linux")
    def test_linux_imports_real_application_without_windows_shim(self):
        for root in APP_ROOTS:
            with self.subTest(application=str(root.relative_to(ROOT))):
                result = subprocess.run([sys.executable, "-c", "import app; print('APPLICATION_READY')"],
                                        cwd=root, text=True, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("APPLICATION_READY", result.stdout)

    def test_unavailable_windows_queries_are_readable_not_server_errors(self):
        failures = [FileNotFoundError("synthetic missing PowerShell"),
                    subprocess.TimeoutExpired("synthetic query", 5),
                    subprocess.CompletedProcess([], 1, "", "synthetic provider unavailable"),
                    subprocess.CompletedProcess([], 0, "not valid JSON", "")]
        for root in APP_ROOTS:
            for failure in failures:
                with self.subTest(application=str(root.relative_to(ROOT)), failure=repr(failure)):
                    with windows_scan(root) as (module, client):
                        kwargs = {"side_effect": failure} if isinstance(failure, Exception) else {"return_value": failure}
                        with patch.object(module.subprocess, "run", **kwargs):
                            response = client.get("/firewallantivirus")
                        self.assertEqual(response.status_code, 200)
                        self.assertIn("not checked", response.get_data(as_text=True).lower())

    def test_missing_antivirus_provider_preserves_firewall_result(self):
        profiles = [{"Name": name, "Enabled": 1} for name in ("Domain", "Private", "Public")]
        def run(command, **kwargs):
            if "Get-NetFirewallProfile" in " ".join(command):
                return subprocess.CompletedProcess(command, 0, json.dumps(profiles), "")
            return subprocess.CompletedProcess(command, 1, "", "synthetic missing provider")
        for root in APP_ROOTS:
            with self.subTest(application=str(root.relative_to(ROOT))):
                with windows_scan(root) as (module, client), patch.object(subprocess, "run", side_effect=run):
                    response = client.get("/firewallantivirus")
                self.assertEqual(response.status_code, 200)
                body = response.get_data(as_text=True).lower()
                self.assertIn("firewall", body)
                self.assertIn("not checked", body)
                self.assertNotIn("traceback", body)

    def test_admin_zero_and_one_produce_distinct_truthful_results(self):
        for root in APP_ROOTS:
            for admin in (0, 1):
                with self.subTest(application=str(root.relative_to(ROOT)), admin=admin):
                    with windows_scan(root) as (module, client):
                        windll = SimpleNamespace(shell32=SimpleNamespace(IsUserAnAdmin=lambda: admin))
                        with patch.object(module.ctypes, "windll", windll, create=True):
                            response = client.get("/access")
                        self.assertEqual(response.status_code, 200)
                        body = response.get_data(as_text=True).lower()
                        self.assertIn("not an admin" if admin == 0 else "running as an admin", body)


class Inputs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = {}
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.elements[attrs["id"]] = attrs


class SyntheticDatabase:
    """Read-only facade for route selection; explicitly not a MySQL integration."""
    def __init__(self):
        password = generate_password_hash("fixture-only-password", method="pbkdf2:sha256:1000")
        self.records = {
            7: dict(Save_ID=7, Standard_ID=1, Answer="2,null", Results=2, Complete=0, Password=password),
            8: dict(Save_ID=8, Standard_ID=1, Answer="2,2", Results=4, Complete=1, Password=password),
            9: dict(Save_ID=9, Standard_ID=1, Answer="2,null", Results=2, Complete=1, Password=password),
        }
    def cursor(self, dictionary=False):
        return SyntheticCursor(self, dictionary)
    def close(self):
        pass


class SyntheticCursor:
    def __init__(self, database, dictionary):
        self.database, self.dictionary, self.rows = database, dictionary, []
    def execute(self, sql, params=()):
        normalized = " ".join(sql.split())
        lower = normalized.lower()
        if "from save" in lower:
            rows = list(self.database.records.values())
            if "where" in lower:
                rows = [row for row in rows if str(row["Save_ID"]) == str(params[0])]
                if "complete = 1" in lower or "complete=1" in lower:
                    rows = [row for row in rows if row["Complete"] == 1]
        elif "from standards" in lower:
            rows = [{"Standard_ID": 1, "Name": "Fixture Alpha"}]
        elif "from rules" in lower:
            rows = [dict(Rule_ID=i, Description="Synthetic question", Importance="Fixture") for i in (101, 102)]
        else:
            raise AssertionError("Unexpected synthetic query: " + normalized)
        columns = normalized[7:lower.index(" from ")].split(",")
        columns = [column.strip().split(".")[-1] for column in columns]
        self.rows = [{column: row[column] for column in columns} if self.dictionary
                     else tuple(row[column] for column in columns) for row in rows]
    def fetchone(self):
        return self.rows[0] if self.rows else None
    def fetchall(self):
        return self.rows
    def close(self):
        pass


class SavedAssessmentContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = APP_ROOTS[1]
        sys.path.insert(0, str(cls.root))
        cls.step1 = importlib.import_module("routes.step1")
        cls.step3 = importlib.import_module("routes.step3")
        cls.app = Flask("saved_contract", template_folder=str(cls.root / "templates"))
        cls.app.config.update(SECRET_KEY="synthetic-test-session", TESTING=False)
        cls.app.logger.disabled = True
        cls.app.register_blueprint(cls.step1.step1)
        cls.app.register_blueprint(cls.step3.step3)
        cls.app.add_url_rule("/scan", "second", lambda: "scan destination")
        cls.app.add_url_rule("/results", "step4.show_results", lambda: "results destination")

    def setUp(self):
        self.database = SyntheticDatabase()
        self.connection = patch.object(self.step1.mysql.connector, "connect", return_value=self.database)
        self.connection.start()
        self.addCleanup(self.connection.stop)
        self.client = self.app.test_client()

    def post(self, action, save, password="fixture-only-password"):
        field = "category_id2" if action == "resume" else "category_id3"
        return self.client.post("/submit", data={"action": action, field: str(save), "password": password})

    def test_resume_actual_form_field_restores_selected_id(self):
        response = self.post("resume", 7)
        self.assertEqual(response.headers.get("Location"), "/scan")
        with self.client.session_transaction() as session:
            self.assertEqual(session.get("latest_save"), {"save": "7"})

    def test_view_rejects_missing_and_wrong_password(self):
        for password in ("", "wrong-fixture-password"):
            with self.subTest(password_supplied=bool(password)):
                response = self.post("view", 8, password)
                self.assertEqual(response.headers.get("Location"), "/")
                with self.client.session_transaction() as session:
                    self.assertNotIn("view", session)
                    self.assertNotIn("latest_result", session)

    def test_view_rejects_incomplete_and_unknown_records(self):
        for save in (7, 999):
            with self.subTest(save=save):
                response = self.post("view", save)
                self.assertEqual(response.headers.get("Location"), "/")

    def test_completed_selector_enabled_without_incomplete_records(self):
        self.database.records = {8: self.database.records[8]}
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        parser = Inputs()
        parser.feed(response.get_data(as_text=True))
        self.assertNotIn("disabled", parser.elements["category_select3"])
        self.assertNotIn("disabled", parser.elements["view-btn"])

    def test_valid_completed_view_uses_saved_results(self):
        response = self.post("view", 8)
        self.assertEqual(response.headers.get("Location"), "/submit")
        result = self.client.get("/submit")
        self.assertEqual(result.headers.get("Location"), "/results")
        with self.client.session_transaction() as session:
            self.assertEqual(session["latest_result"]["s_id"], 8)
            self.assertEqual(session["latest_result"]["score"], 4)
            self.assertNotIn("view", session)

    def test_deleted_or_malformed_completed_record_returns_home(self):
        for save in (8, 9):
            with self.subTest(save=save):
                self.post("view", save)
                if save == 8:
                    self.database.records.pop(8)
                response = self.client.get("/submit")
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers.get("Location"), "/")
                with self.client.session_transaction() as session:
                    self.assertNotIn("view", session)

    def test_new_start_clears_previous_workflow_state(self):
        with self.client.session_transaction() as session:
            session.update(view="8", latest_save={"save": "7"}, answers={"101": "2"},
                           latest_result={"s_id": 8}, password_hash="stale-fixture-hash")
        response = self.client.post("/submit", data={"action": "start", "category_id": "Fixture Alpha"})
        self.assertEqual(response.headers.get("Location"), "/scan")
        with self.client.session_transaction() as session:
            self.assertEqual(session.get("latest_selection"), {"selection": "Fixture Alpha"})
            for key in ("view", "latest_save", "answers", "latest_result", "password_hash"):
                self.assertNotIn(key, session)


if __name__ == "__main__":
    unittest.main(verbosity=2)
