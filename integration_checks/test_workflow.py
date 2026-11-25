"""Real Flask requests, Jinja templates, sessions and a disposable MySQL service.

No database, query, view, transformation, or rendering implementation is mocked.
The sole platform shim makes the unused Windows winreg import possible on Linux.
"""

from contextlib import closing, contextmanager
import gc
import importlib
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
import tracemalloc
import types
import unittest
from urllib.parse import urlsplit

# Import Flask before the winreg shim so standard-library Windows discovery
# (for example mimetypes) is not affected by the shim.
from flask import template_rendered
import mysql.connector


ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "flask-test"
METRICS = {}
STANDARD_NAMES = {1: "Fixture standard Alpha", 2: "Fixture standard Beta"}
RULE_IDS = {1: list(range(101, 111)), 2: list(range(201, 211))}
MIXED = ["-2", "-2", "0", "0", "1", "1", "2", "2", None, None]
COMPLETE = ["-2", "-2", "0", "0", "1", "1", "2", "2", "2", "2"]


def isolated_config():
    """Fail before importing the app unless the disposable target is explicit."""
    if os.environ.get("SAFEGUARD_TEST_DB_MODE") != "disposable-local-mysql-only":
        raise RuntimeError("Set SAFEGUARD_TEST_DB_MODE=disposable-local-mysql-only for the disposable fixture.")
    host = os.environ.get("SAFEGUARD_TEST_DB_HOST", "")
    name = os.environ.get("SAFEGUARD_TEST_DB_NAME", "")
    user = os.environ.get("SAFEGUARD_TEST_DB_USER", "")
    password = os.environ.get("SAFEGUARD_TEST_DB_PASSWORD", "")
    if host != "127.0.0.1" or name != "safeguard_integration" or user != "safeguard_test" or not password:
        raise RuntimeError("Only the loopback safeguard_integration database and safeguard_test account are allowed.")
    return {
        "host": host,
        "port": int(os.environ.get("SAFEGUARD_TEST_DB_PORT", "3306")),
        "database": name,
        "user": user,
        "password": password,
        "connection_timeout": 5,
    }


@contextmanager
def rendered(app):
    templates = []

    def receive(sender, template, context, **extra):
        templates.append((template.name, context.copy()))

    template_rendered.connect(receive, app, weak=False)
    try:
        yield templates
    finally:
        # This closure is private to this capture. In Blinker 1.9, specifying a
        # sender disconnects routing but retains a weak=False receiver; remove
        # this receiver entirely so captured request/template contexts are freed.
        template_rendered.disconnect(receive)


class WorkflowIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = isolated_config()
        if os.name != "nt":
            shim = types.ModuleType("winreg")

            def unavailable(*args, **kwargs):
                raise AssertionError("Windows scan APIs must not execute in questionnaire integration.")

            shim.OpenKey = unavailable
            shim.QueryValueEx = unavailable
            shim.HKEY_LOCAL_MACHINE = object()
            sys.modules["winreg"] = shim

        sys.path.insert(0, str(APP_DIR))
        cls.app = importlib.import_module("app").app
        for number in range(1, 6):
            module = importlib.import_module(f"routes.step{number}")
            module.db_config = dict(cls.config)
        cls.app.config.update(TESTING=True, SECRET_KEY="disposable-integration-session-key")

        # These hardware endpoints are deliberately outside this fixture's scope.
        @cls.app.before_request
        def refuse_device_scans():
            from flask import request
            if request.path in {"/firewallantivirus", "/update", "/access"}:
                raise AssertionError("Device scans are not authorized by this questionnaire fixture.")

        cls.monitor = mysql.connector.connect(**cls.config)
        cls.monitor.autocommit = True
        cls.addClassCleanup(cls.monitor.close)
        with closing(cls.monitor.cursor()) as cursor:
            cursor.execute("SELECT VERSION()")
            METRICS["mysql_version"] = cursor.fetchone()[0]
            if not METRICS["mysql_version"].startswith("8.0."):
                raise AssertionError("This fixture requires a disposable MySQL 8.0 service.")
            schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
            for statement in schema.split(";"):
                if statement.strip():
                    cursor.execute(statement)
            cursor.executemany("INSERT INTO Standards (Standard_ID, Name) VALUES (%s, %s)", list(STANDARD_NAMES.items()))
            all_rules = [rule_id for ids in RULE_IDS.values() for rule_id in ids]
            cursor.executemany(
                "INSERT INTO Rules (Rule_ID, Description, Importance) VALUES (%s, %s, %s)",
                [(rule_id, f"Fixture question {rule_id}", f"Fixture importance {rule_id}") for rule_id in all_rules],
            )
            cursor.executemany(
                "INSERT INTO Standard_Rules (Standard_ID, Rule_ID) VALUES (%s, %s)",
                [(standard, rule_id) for standard, ids in RULE_IDS.items() for rule_id in ids],
            )
            cursor.executemany(
                "INSERT INTO Remediations (Rule_ID, Corrections) VALUES (%s, %s)",
                [(rule_id, f"Fixture correction {rule_id}") for rule_id in reversed(all_rules)],
            )
        cls.initial_connections = cls.connection_count()
        if cls.initial_connections != 1:
            raise AssertionError("The disposable account must have only the suite's observer connection before testing.")

    @classmethod
    def connection_count(cls):
        # MySQL reports real server sessions for this isolated account, including
        # this persistent observer. No connect/close call is replaced or counted.
        with closing(cls.monitor.cursor()) as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE USER = %s AND DB = %s",
                (cls.config["user"], cls.config["database"]),
            )
            return int(cursor.fetchone()[0])

    def assert_connections_closed(self):
        observed = self.connection_count()
        # A closed TCP socket may briefly remain visible until server cleanup.
        for _ in range(4):
            if observed == self.initial_connections:
                break
            time.sleep(0.05)
            observed = self.connection_count()
        self.assertEqual(observed, self.initial_connections, "An application MySQL session remained open.")
        return observed

    def setUp(self):
        with closing(self.monitor.cursor()) as cursor:
            cursor.execute("DELETE FROM Save")
        self.client = self.app.test_client()

    def tearDown(self):
        self.assert_connections_closed()

    def request(self, client, method, path, *, data=None, template=None, follow=True):
        with rendered(self.app) as seen:
            response = getattr(client, method)(path, data=data, follow_redirects=follow)
        self.assertLess(response.status_code, 400)
        context = {}
        if template:
            self.assertEqual(response.status_code, 200)
            self.assertTrue(seen, f"No template rendered at {path}")
            self.assertEqual(seen[-1][0], template)
            context = seen[-1][1]
        return response, context

    def begin(self, client, standard):
        self.request(client, "get", "/", template="step1.html")
        self.request(client, "post", "/submit", data={"action": "start", "category_id": STANDARD_NAMES[standard]}, template="step2.html")
        _, context = self.request(client, "get", "/start", template="step3.html")
        self.assertEqual(context["rule"]["Rule_ID"], RULE_IDS[standard][0])
        self.assertEqual(context["total_steps"], len(RULE_IDS[standard]))

    def answer(self, client, standard, step, value, action="next", template=None):
        data = {"action": action}
        if value is not None:
            data[str(RULE_IDS[standard][step])] = value
        return self.request(client, "post", f"/section/{step}", data=data, template=template)

    def finish(self, client, standard, answers=COMPLETE, start_at=0):
        last_context = {}
        for step in range(start_at, len(RULE_IDS[standard])):
            action = "submit" if step == len(RULE_IDS[standard]) - 1 else "next"
            template = "step4.html" if action == "submit" else "step3.html"
            _, last_context = self.answer(client, standard, step, answers[step], action, template)
        return last_context

    def last_save(self):
        with closing(self.monitor.cursor(dictionary=True)) as cursor:
            cursor.execute("SELECT Save_ID, Standard_ID, Answer, Results, Complete FROM Save ORDER BY Save_ID DESC LIMIT 1")
            return cursor.fetchone()

    def insert_save(self, answers, *, complete=0):
        with closing(self.monitor.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO Save (Standard_ID, Answer, Results, Complete) VALUES (%s, %s, %s, %s)",
                (1, answers, 0, complete),
            )
            return cursor.lastrowid

    def assert_report(self, client, standard, answers):
        response, context = self.request(client, "get", "/report", template="step5.html")
        self.assertEqual(context["standard"], STANDARD_NAMES[standard])
        groups = {"nmdesc": {"-2"}, "pdesc": {"0", "1"}, "mdesc": {"2"}, "udesc": {None}}
        for group, values in groups.items():
            expected_ids = [rule for rule, answer in zip(RULE_IDS[standard], answers) if answer in values]
            findings = context[group]
            if group in {"nmdesc", "pdesc"}:
                actual_ids = [rule["Rule_ID"] for rule, correction in findings]
                for rule, correction in findings:
                    self.assertEqual(correction, f"Fixture correction {rule['Rule_ID']}")
            else:
                actual_ids = [rule["Rule_ID"] for rule in findings]
            self.assertEqual(actual_ids, expected_ids)
        html = response.get_data(as_text=True)
        for rule_id in RULE_IDS[standard]:
            self.assertIn(f"Fixture question {rule_id}", html)
        other = 2 if standard == 1 else 1
        for rule_id in RULE_IDS[other]:
            self.assertNotIn(f"Fixture question {rule_id}", html)
        return context

    def test_00_template_observer_releases_its_strong_receiver(self):
        before = set(template_rendered.receivers)
        self.request(self.client, "get", "/", template="step1.html")
        gc.collect()
        self.assertEqual(set(template_rendered.receivers), before)

    def test_01_full_journey_repeated_categories_and_unanswered(self):
        self.begin(self.client, 1)
        summary = self.finish(self.client, 1, MIXED)
        self.assertEqual([summary[key] for key in ("not_met", "partly", "met", "unchecked", "total")], [2, 4, 2, 2, 10])
        saved = self.last_save()
        self.assertEqual(saved["Standard_ID"], 1)
        self.assertEqual(saved["Answer"], "-2,-2,0,0,1,1,2,2,null,null")
        self.assertEqual(saved["Results"], 2)
        self.assertEqual(saved["Complete"], 0)
        _, not_met = self.request(self.client, "get", "/notmet", template="notmet.html")
        self.assertEqual([row[0]["Rule_ID"] for row in not_met["nmdesc"]], [101, 102])
        _, partly = self.request(self.client, "get", "/partly", template="partly.html")
        self.assertEqual([row[0]["Rule_ID"] for row in partly["pdesc"]], [103, 104, 105, 106])
        self.assert_report(self.client, 1, MIXED)

    def test_02_two_interleaved_clients_keep_standards_and_answers_separate(self):
        other = self.app.test_client()
        self.begin(self.client, 1)
        self.begin(other, 2)
        for step in range(10):
            action = "submit" if step == 9 else "next"
            template = "step4.html" if step == 9 else "step3.html"
            _, first = self.answer(self.client, 1, step, COMPLETE[step], action, template)
            _, second = self.answer(other, 2, step, "2", action, template)
            if step < 9:
                self.assertEqual(first["rule"]["Rule_ID"], RULE_IDS[1][step + 1])
                self.assertEqual(second["rule"]["Rule_ID"], RULE_IDS[2][step + 1])
        self.assert_report(self.client, 1, COMPLETE)
        self.assert_report(other, 2, ["2"] * 10)
        with self.client.session_transaction() as first, other.session_transaction() as second:
            self.assertNotEqual(first["latest_result"]["s_id"], second["latest_result"]["s_id"])

    def save_resume_cycle(self):
        client = self.app.test_client()
        self.begin(client, 1)
        self.finish(client, 1)
        self.assert_report(client, 1, COMPLETE)
        self.begin(client, 2)
        self.answer(client, 2, 0, "-2", template="step3.html")
        self.answer(client, 2, 1, "0", "save", "exit.html")
        saved = self.last_save()
        self.assertEqual(saved["Complete"], 0)
        self.assertEqual(saved["Standard_ID"], 2)
        self.assertEqual(saved["Answer"], "-2,0,null,null,null,null,null,null,null,null")
        self.begin(client, 1)
        self.answer(client, 1, 0, "2", template="step3.html")
        self.request(client, "post", "/submit", data={"action": "resume", "category_id": str(saved["Save_ID"])}, template="step2.html")
        _, restored = self.request(client, "get", "/start", template="step3.html")
        self.assertEqual(restored["rule"]["Rule_ID"], 201)
        self.assertEqual(restored["saved_answers"], {"201": "-2", "202": "0"})
        with client.session_transaction() as state:
            self.assertNotIn("latest_selection", state)
            self.assertNotIn("latest_result", state)
        answers = ["-2", "0"] + ["2"] * 8
        self.finish(client, 2, answers, start_at=2)
        self.assert_report(client, 2, answers)
        self.assertEqual(self.last_save()["Complete"], 1)

    def test_03_save_resume_restores_after_selecting_other_standard(self):
        self.save_resume_cycle()

    def assert_home_redirect(self, client, path):
        response = client.get(path, follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlsplit(response.headers["Location"]).path, "/")
        self.assertNotIn("Fixture question", response.get_data(as_text=True))
        self.assert_connections_closed()

    def test_04_missing_invalid_and_completed_save_boundaries(self):
        for path in ("/start", "/section/0", "/results", "/notmet", "/partly", "/report"):
            with self.subTest(path=path, state="missing"):
                self.assert_home_redirect(self.app.test_client(), path)
        completed_id = self.insert_save(",".join(COMPLETE), complete=1)
        for value in ("", "not-a-number", "9999999", str(completed_id)):
            client = self.app.test_client()
            response = client.post("/submit", data={"action": "resume", "category_id": value})
            self.assertEqual(response.status_code, 302)
            self.assertEqual(urlsplit(response.headers["Location"]).path, "/")
            with client.session_transaction() as state:
                self.assertNotIn("latest_save", state)
            self.assert_connections_closed()
        for value in ("9999999", "not-a-number", str(completed_id)):
            client = self.app.test_client()
            with client.session_transaction() as state:
                state["latest_save"] = {"save": value}
            self.assert_home_redirect(client, "/start")
        for value in ("9999999", "not-a-number"):
            client = self.app.test_client()
            with client.session_transaction() as state:
                state["latest_result"] = {"s_id": value, "score": 0, "max_score": 20, "tier": "Low"}
            for path in ("/results", "/notmet", "/partly", "/report"):
                self.assert_home_redirect(client, path)

    def test_05_malformed_saved_answers_redirect_and_release_connections(self):
        for csv in ("-2,-2", "-2,-2,0,0,1,1,2,2,bad,null", "-2,-2,0,0,1,1,2,2,null,null,2"):
            save_id = self.insert_save(csv)
            client = self.app.test_client()
            with client.session_transaction() as state:
                state["latest_save"] = {"save": str(save_id)}
                state["latest_result"] = {"s_id": save_id, "score": 0, "max_score": 20, "tier": "Low"}
            for path in ("/start", "/results", "/notmet", "/partly", "/report"):
                with self.subTest(csv=csv, path=path):
                    self.assert_home_redirect(client, path)

    def test_90_bounded_memory_and_mysql_session_stress(self):
        # Warm caches before calibrating retained Python allocations. The bound
        # comes from measured warmup variation plus one transient cycle envelope;
        # it is a finite regression check, not a claim of zero memory leaks.
        warmup_cycles, measured_cycles = 6, 24
        snapshot_directory = tempfile.TemporaryDirectory(prefix="safeguard-memory-")
        self.addCleanup(snapshot_directory.cleanup)
        baseline_snapshot_path = str(Path(snapshot_directory.name) / "warmup.snapshot")
        observer_baseline = len(template_rendered.receivers)
        tracemalloc.start(10)
        self.addCleanup(tracemalloc.stop)
        warm_current, warm_peak, samples, connections = [], [], [], []
        observer_counts = []
        for index in range(warmup_cycles + measured_cycles):
            tracemalloc.reset_peak()
            self.save_resume_cycle()
            # Keep database row count constant so this check measures request
            # lifecycle retention, not intentionally accumulated audit records.
            with closing(self.monitor.cursor()) as cursor:
                cursor.execute("DELETE FROM Save")
            gc.collect()
            current, peak = tracemalloc.get_traced_memory()
            connections.append(self.assert_connections_closed())
            observer_counts.append(len(template_rendered.receivers))
            if index < warmup_cycles:
                warm_current.append(current)
                warm_peak.append(peak)
            else:
                samples.append(current)
            if index == warmup_cycles - 1:
                # Dump and release instead of retaining the baseline Snapshot in
                # the measured heap. Diagnostics are assembled after sampling.
                tracemalloc.take_snapshot().dump(baseline_snapshot_path)
        final_snapshot = tracemalloc.take_snapshot()
        allocation_growth = final_snapshot.compare_to(
            tracemalloc.Snapshot.load(baseline_snapshot_path), "lineno"
        )
        top_allocations = [
            {
                "location": f"{item.traceback[0].filename}:{item.traceback[0].lineno}",
                "retained_growth_bytes": item.size_diff,
                "retained_allocation_count_growth": item.count_diff,
            }
            for item in allocation_growth if item.size_diff > 0
        ][:12]
        calibration = warm_current[-3:]
        warmup_variation = max(calibration) - min(calibration)
        transient_envelope = max(peak - current for peak, current in zip(warm_peak[-3:], calibration))
        allowed_retained_growth = transient_envelope + 3 * warmup_variation
        baseline = calibration[-1]
        final_growth = samples[-1] - baseline
        block_growth = statistics.median(samples[-8:]) - statistics.median(samples[:8])
        METRICS["memory"] = {
            "warmup_cycles": warmup_cycles,
            "measured_cycles": measured_cycles,
            "journeys_per_cycle": "complete one assessment, save and resume another after changing standard",
            "warmup_retained_bytes": warm_current,
            "retained_samples_bytes": samples,
            "warmup_variation_bytes": warmup_variation,
            "transient_envelope_bytes": transient_envelope,
            "allowed_retained_growth_bytes": allowed_retained_growth,
            "final_retained_growth_bytes": final_growth,
            "late_minus_early_median_bytes": block_growth,
            "mysql_observer_baseline": self.initial_connections,
            "mysql_sessions_after_each_cycle": connections,
            "template_observer_baseline": observer_baseline,
            "template_observers_after_each_cycle": observer_counts,
            "largest_retained_allocation_growth": top_allocations,
            "scope": "Python allocations tracked by tracemalloc; native MySQL allocator memory and Windows scans are not measured.",
        }
        self.assertEqual(set(observer_counts), {observer_baseline})
        self.assertLessEqual(final_growth, allowed_retained_growth)
        self.assertLessEqual(block_growth, allowed_retained_growth)
        self.assertEqual(set(connections), {self.initial_connections})
