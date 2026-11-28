"""Isolated route-function regressions; no Flask, MySQL, or device integration claims."""
import ast
from contextlib import closing
import os
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest

SOURCE = Path(os.environ.get('WORKFLOW_SOURCE', '/workspace/scratch/ffc89041cf1a/safeguard-frontend/flask-test'))
RULES = [{'Rule_ID': n, 'Description': f'Rule {n}', 'Importance': f'Reason {n}'} for n in range(10, 110, 10)]
REMEDIATIONS = [{'Rule_ID': r['Rule_ID'], 'Corrections': f"Fix {r['Rule_ID']}"} for r in reversed(RULES)]


class Session(dict):
    modified = False


class DatabaseFixture:
    """Deterministic transport leaf; records resource lifetime and SQL intent."""
    def __init__(self, *, fail=False):
        self.fail = fail
        self.connections = []
        self.queries = []
        self.rules = RULES[:3]
        self.save_row = {'Save_ID': 7, 'Standard_ID': 2, 'Answer': '2,null,-2', 'Results': 0, 'Complete': 0}

    def connect(self, **config):
        connection = ConnectionFixture(self)
        self.connections.append(connection)
        return connection


class ConnectionFixture:
    def __init__(self, fixture):
        self.fixture = fixture
        self.closed = False
        self.cursors = []
        self.committed = False

    def cursor(self, **options):
        cursor = CursorFixture(self.fixture)
        self.cursors.append(cursor)
        return cursor

    def close(self):
        self.closed = True

    def commit(self):
        self.committed = True


class CursorFixture:
    lastrowid = 8

    def __init__(self, fixture):
        self.fixture = fixture
        self.closed = False
        self.rows = []

    def execute(self, query, params=None):
        self.fixture.queries.append((query, params))
        if self.fixture.fail:
            raise RuntimeError('isolated database failure')
        query = ' '.join(query.lower().split())
        if 'from standards' in query:
            if 'where name' in query:
                self.rows = [{'Standard_ID': 1}]
            elif 'where standard_id' in query:
                self.rows = [{'Name': 'Saved standard', 'Standard_ID': 2}]
            else:
                self.rows = [{'Name': 'Current standard'}]
        elif 'from rules' in query:
            self.rows = self.fixture.rules
        elif 'from remediations' in query:
            self.rows = REMEDIATIONS
        elif 'from save' in query:
            self.rows = [self.fixture.save_row] if self.fixture.save_row else []
        elif 'count(*)' in query:
            self.rows = [{'COUNT(*)': len(self.fixture.rules)}]
        elif query.startswith('insert '):
            self.rows = []
        else:
            raise AssertionError(f'Unrecognized isolated SQL: {query}')

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


def extracted_module(filename, *, state=None, fixture=None, **overrides):
    fixture = fixture or DatabaseFixture()
    namespace = {
        'session': state if state is not None else Session(),
        'request': SimpleNamespace(method='GET', form={}),
        'render_template': lambda template, **context: {'template': template, **context},
        'url_for': lambda endpoint, **values: (endpoint, values),
        'redirect': lambda location: {'redirect': location},
        'flash': lambda *args, **kwargs: None,
        'mysql': SimpleNamespace(connector=SimpleNamespace(connect=fixture.connect)),
        'db_config': {},
        'closing': closing,
    }
    allowed_constants = {'ALLOWED_ACTIONS', 'SCORING', 'SCORING_LOOKUP', 'ANSWER_VALUES'}
    paths = [SOURCE / 'routes' / 'answer_mapping.py', SOURCE / filename]
    for path in paths:
        if not path.exists():
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        selected = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if hasattr(node, 'decorator_list'):
                    node.decorator_list = []
                selected.append(node)
            elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in allowed_constants for t in node.targets):
                selected.append(node)
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), namespace)
    namespace.update(overrides)
    return namespace, fixture


class AnswerMappingTests(unittest.TestCase):
    def setUp(self):
        self.values = '-2,-2,0,0,1,1,2,2,null,null'
        self.data = (RULES, {'Answer': self.values}, REMEDIATIONS, 'Standard')
        self.state = Session(latest_result={'s_id': 7, 'score': 0, 'max_score': 20})

    def result(self, filename, function, data=None):
        namespace, fixture = extracted_module(filename, state=self.state, database=lambda: data or self.data)
        return namespace[function](), fixture

    def test_repeated_not_met_answers_keep_each_rule_and_remediation(self):
        result, _ = self.result('routes/step4.py', 'notmet_results')
        self.assertEqual([row[0]['Rule_ID'] for row in result['nmdesc']], [10, 20])
        self.assertEqual([row[1] for row in result['nmdesc']], ['Fix 10', 'Fix 20'])

    def test_repeated_partial_answers_keep_each_rule_and_remediation(self):
        result, _ = self.result('routes/step4.py', 'partly_results')
        self.assertEqual([row[0]['Rule_ID'] for row in result['pdesc']], [30, 40, 50, 60])
        self.assertEqual([row[1] for row in result['pdesc']], ['Fix 30', 'Fix 40', 'Fix 50', 'Fix 60'])

    def test_report_preserves_every_rule_in_all_five_answer_values(self):
        result, _ = self.result('routes/step5.py', 'report')
        self.assertEqual([row[0]['Rule_ID'] for row in result['nmdesc']], [10, 20])
        self.assertEqual([row[0]['Rule_ID'] for row in result['pdesc']], [30, 40, 50, 60])
        self.assertEqual([row['Rule_ID'] for row in result['mdesc']], [70, 80])
        self.assertEqual([row['Rule_ID'] for row in result['udesc']], [90, 100])
        self.assertEqual([row[1] for row in result['nmdesc']], ['Fix 10', 'Fix 20'])
        self.assertEqual((result['not_met'], result['partly'], result['met'], result['unchecked']), (2, 4, 2, 2))

    def test_summary_uses_rule_identity_for_remediation(self):
        result, _ = self.result('routes/step4.py', 'show_results')
        self.assertEqual(result['nmdesc'][1], 'Fix 10')
        self.assertEqual(result['pdesc'][1], 'Fix 30')
        self.assertEqual(result['udesc'][1], 'Fix 90')

    def test_rendering_does_not_open_unused_database_connections(self):
        for filename, function in [('routes/step4.py', 'show_results'), ('routes/step4.py', 'notmet_results'), ('routes/step4.py', 'partly_results'), ('routes/step5.py', 'report')]:
            with self.subTest(function=function):
                _, fixture = self.result(filename, function)
                self.assertEqual(fixture.connections, [])

    def test_mismatched_answer_counts_are_rejected_before_rendering(self):
        for filename, function in [('routes/step4.py', 'show_results'), ('routes/step4.py', 'notmet_results'), ('routes/step4.py', 'partly_results'), ('routes/step5.py', 'report')]:
            with self.subTest(function=function):
                data = (RULES, {'Answer': '-2'}, REMEDIATIONS, 'Standard')
                result, _ = self.result(filename, function, data)
                self.assertEqual(result.get('redirect'), ('step1.selector', {}))


class SessionBoundaryTests(unittest.TestCase):
    def selection(self, action, category, state):
        request = SimpleNamespace(method='POST', form={'action': action, 'category_id': category})
        namespace, _ = extracted_module('routes/step1.py', state=state, request=request,
            fetch_standard_names=lambda: ['Current standard'],
            fetch_save_ids=lambda: [{'Save_ID': 7, 'Complete': 0}, {'Save_ID': 8, 'Complete': 1}])
        return namespace['submit']()

    def test_resume_clears_conflicting_selection_and_previous_assessment_state(self):
        state = Session(latest_selection={'selection': 'Current standard'}, answers={'10': '1'}, latest_result={'s_id': 5}, preference='keep')
        result = self.selection('resume', '7', state)
        self.assertEqual(state, {'latest_save': {'save': '7'}, 'preference': 'keep'})
        self.assertEqual(result['redirect'], ('second', {}))

    def test_new_assessment_clears_previous_save_and_answers(self):
        state = Session(latest_save={'save': '7'}, answers={'10': '1'}, latest_result={'s_id': 5}, preference='keep')
        self.selection('start', 'Current standard', state)
        self.assertEqual(state, {'latest_selection': {'selection': 'Current standard'}, 'preference': 'keep'})

    def test_invalid_or_completed_resume_does_not_modify_state(self):
        for category in ('999', '8', ''):
            with self.subTest(category=category):
                state = Session(preference='keep')
                result = self.selection('resume', category, state)
                self.assertEqual(state, {'preference': 'keep'})
                self.assertEqual(result['redirect'], ('step1.selector', {}))

    def test_unknown_action_is_rejected(self):
        result = self.selection('delete', '7', Session())
        self.assertEqual(result['redirect'], ('step1.selector', {}))

    def test_resume_restores_answers_and_uses_saved_standard_despite_stale_selection(self):
        state = Session(latest_save={'save': '7'}, latest_selection={'selection': 'Current standard'})
        namespace, fixture = extracted_module('routes/step3.py', state=state)
        result = namespace['start']()
        self.assertEqual(state.get('answers'), {'10': '2', '30': '-2'})
        rules_queries = [(q, p) for q, p in fixture.queries if 'from rules' in q.lower()]
        self.assertEqual(rules_queries[0][1], (2,))
        self.assertEqual(result['redirect'], ('step3.survey_section', {'step': 0}))
        self.assertFalse(any('from saves ' in q.lower() for q, _ in fixture.queries))

    def test_concurrent_sessions_cannot_replace_each_others_rules(self):
        entered = threading.Event()
        release = threading.Event()
        outcomes = {}

        class PausingRules(list):
            def __len__(self):
                entered.set()
                if not release.wait(3):
                    raise AssertionError('Other isolated request did not finish')
                return super().__len__()

        rules_a = PausingRules([{'Rule_ID': 10, 'Description': 'Session A', 'Importance': 'A'}])
        rules_b = [{'Rule_ID': 20, 'Description': 'Session B', 'Importance': 'B'}]
        def database():
            return (rules_a, 1) if threading.current_thread().name == 'isolated-session-a' else (rules_b, 2)
        namespace, _ = extracted_module('routes/step3.py', database=database)
        def request_a():
            try:
                outcomes['a'] = namespace['survey_section'](0)
            except Exception as error:
                outcomes['error'] = error
        thread = threading.Thread(target=request_a, name='isolated-session-a')
        thread.start()
        try:
            self.assertTrue(entered.wait(3))
            outcomes['b'] = namespace['survey_section'](0)
        finally:
            release.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertNotIn('error', outcomes)
        self.assertEqual(outcomes['a']['rule']['Description'], 'Session A')
        self.assertEqual(outcomes['b']['rule']['Description'], 'Session B')

    def test_no_process_global_rules_assignments(self):
        tree = ast.parse((SOURCE / 'routes/step3.py').read_text())
        self.assertEqual([n.lineno for n in ast.walk(tree) if isinstance(n, ast.Global) and 'RULES' in n.names], [])


class ResourceLifetimeTests(unittest.TestCase):
    def test_query_failures_close_the_cursor_and_connection(self):
        cases = [('routes/step1.py', 'fetch_standard_names'), ('routes/step1.py', 'fetch_save_ids'), ('routes/step3.py', 'database'), ('routes/step4.py', 'database'), ('routes/step5.py', 'database'), ('routes/step3.py', 'save'), ('routes/step3.py', 'submit_assess')]
        for filename, function in cases:
            with self.subTest(filename=filename, function=function):
                state = Session(latest_selection={'selection': 'Current standard'}, latest_result={'s_id': 7}, answers={'10': '2'})
                fixture = DatabaseFixture(fail=True)
                overrides = {'database': lambda: (RULES[:1], 1)} if function in {'save', 'submit_assess'} else {}
                namespace, _ = extracted_module(filename, state=state, fixture=fixture, **overrides)
                with self.assertRaisesRegex(RuntimeError, 'isolated database failure'):
                    namespace[function]()
                self.assertTrue(fixture.connections)
                self.assertTrue(all(c.closed for c in fixture.connections), 'Connection leaked on query failure')
                self.assertTrue(all(cur.closed for c in fixture.connections for cur in c.cursors), 'Cursor leaked on query failure')


if __name__ == '__main__':
    unittest.main(verbosity=2)
