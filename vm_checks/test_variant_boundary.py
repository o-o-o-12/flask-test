"""Legacy app must not read another variant's protected synthetic assessments.

SQLite executes the real SELECT statements against isolated test-only records.
The adapter changes only MySQL placeholders and dictionary cursor formatting.
This is a local contract test, not native MySQL or browser integration evidence.
"""

import importlib.util
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

from flask import Flask

APP_ROOT = Path(__file__).resolve().parents[1] / "flask-test"


class Cursor:
    def __init__(self, connection, dictionary):
        self.cursor = connection.cursor()
        self.dictionary = dictionary
    def execute(self, statement, parameters=()):
        self.cursor.execute(statement.replace("%s", "?"), parameters)
    def convert(self, row):
        if row is None:
            return None
        return dict(row) if self.dictionary else tuple(row)
    def fetchone(self):
        return self.convert(self.cursor.fetchone())
    def fetchall(self):
        return [self.convert(row) for row in self.cursor.fetchall()]
    def close(self):
        self.cursor.close()


class Database:
    def __init__(self, password_column):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript("""
            CREATE TABLE Standards (Standard_ID INTEGER, Name TEXT);
            CREATE TABLE Rules (Rule_ID INTEGER, Description TEXT, Importance TEXT);
            CREATE TABLE Standard_Rules (Standard_ID INTEGER, Rule_ID INTEGER);
            CREATE TABLE Remediations (Rule_ID INTEGER, Corrections TEXT);
            CREATE TABLE Save (Save_ID INTEGER, Standard_ID INTEGER, Answer TEXT,
                               Results INTEGER, Complete INTEGER);
            INSERT INTO Standards VALUES (1, 'Synthetic standard');
            INSERT INTO Rules VALUES (101, 'Synthetic finding', 'Synthetic importance');
            INSERT INTO Standard_Rules VALUES (1, 101);
            INSERT INTO Remediations VALUES (101, 'Synthetic correction');
            INSERT INTO Save VALUES (1, 1, '2', 2, 0);
            INSERT INTO Save VALUES (2, 1, '2', 2, 1);
        """)
        if password_column:
            self.connection.execute("ALTER TABLE Save ADD COLUMN Password TEXT")
            self.connection.executemany(
                "INSERT INTO Save VALUES (?, 1, '2', 2, ?, 'synthetic-protection-hash')",
                [(3, 0), (4, 1)],
            )
    def cursor(self, dictionary=False):
        return Cursor(self.connection, dictionary)
    def close(self):
        # Application context managers close their borrowed handle. The test
        # owns the in-memory database lifetime and disposes it in cleanup.
        pass


def load_route(number):
    path = APP_ROOT / "routes" / f"step{number}.py"
    spec = importlib.util.spec_from_file_location(f"legacy_step{number}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VariantBoundaryContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(APP_ROOT))
        cls.step1, cls.step3, cls.step4, cls.step5 = [load_route(n) for n in (1, 3, 4, 5)]
        cls.app = Flask("legacy_boundary", template_folder=str(APP_ROOT / "templates"))
        cls.app.config.update(SECRET_KEY="synthetic-boundary-session", TESTING=True)
        for number in (1, 3, 4, 5):
            module = getattr(cls, f"step{number}")
            cls.app.register_blueprint(getattr(module, f"step{number}"))
        cls.app.add_url_rule("/scan", "second", lambda: "synthetic scan destination")

    def database(self, password_column=True):
        database = Database(password_column)
        self.addCleanup(database.connection.close)
        connection = patch.object(self.step1.mysql.connector, "connect", return_value=database)
        connection.start()
        self.addCleanup(connection.stop)
        return database

    def client_with_result(self, save_id):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["latest_result"] = dict(s_id=save_id, score=2, max_score=2, tier="High")
        return client

    def test_protected_rows_are_not_offered_by_original_app(self):
        self.database()
        ids = {row["Save_ID"] for row in self.step1.fetch_save_ids()}
        self.assertTrue({1, 2}.issubset(ids))
        self.assertTrue(ids.isdisjoint({3, 4}), ids)

    def test_original_app_cannot_initialize_protected_resume(self):
        self.database()
        with self.app.test_request_context():
            from flask import session
            session["latest_save"] = {"save": "3"}
            self.assertEqual(self.step3.initialize_assessment(), ("step1.selector", {}))

    def test_original_resume_owner_rejects_protected_row(self):
        database = self.database()
        cursor = database.cursor(dictionary=True)
        try:
            self.assertEqual(self.step3.selected_assessment(cursor, "save", "3"), (None, None))
        finally:
            cursor.close()

    def test_original_resume_route_rejects_protected_selection(self):
        self.database()
        response = self.app.test_client().post("/submit", data={"action": "resume", "category_id": "3"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers.get("Location"), "/")

    def test_original_results_and_report_reject_protected_row(self):
        self.database()
        for path in ("/results", "/notmet", "/partly", "/report"):
            with self.subTest(path=path):
                response = self.client_with_result(4).get(path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers.get("Location"), "/")

    def test_original_result_data_owners_reject_protected_row(self):
        self.database()
        for module in (self.step4, self.step5):
            with self.subTest(module=module.__name__), self.app.test_request_context():
                from flask import session
                session["latest_result"] = {"s_id": 4}
                self.assertIsNone(module.database())

    def test_legacy_schema_without_password_keeps_original_workflow(self):
        database = self.database(password_column=False)
        self.assertEqual({row["Save_ID"] for row in self.step1.fetch_save_ids()}, {1, 2})
        cursor = database.cursor(dictionary=True)
        try:
            standard, saved = self.step3.selected_assessment(cursor, "save", "1")
            self.assertEqual(standard, 1)
            self.assertEqual(saved["Answer"], "2")
        finally:
            cursor.close()
        for path in ("/results", "/report"):
            with self.subTest(path=path):
                response = self.client_with_result(2).get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("Traceback", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
