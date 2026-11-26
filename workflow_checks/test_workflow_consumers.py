"""Additional consumer checks for the scoped quality extraction; isolated fixtures only."""
from types import SimpleNamespace
import unittest

from test_workflow_incidents import DatabaseFixture, RULES, Session, extracted_module


class WorkflowConsumerTests(unittest.TestCase):
    def assert_closed(self, fixture):
        self.assertTrue(all(connection.closed for connection in fixture.connections))
        self.assertTrue(all(cursor.closed for connection in fixture.connections for cursor in connection.cursors))

    def test_resume_edit_and_save_writes_the_restored_rule_values(self):
        state = Session(latest_save={'save': '7'})
        namespace, fixture = extracted_module('routes/step3.py', state=state)
        namespace['start']()
        namespace['request'] = SimpleNamespace(method='POST', form={'20': '1', 'action': 'save'})
        self.assertEqual(namespace['survey_section'](1)['redirect'], ('step3.save', {}))
        self.assertEqual(namespace['save']()['template'], 'exit.html')
        writes = [(q, p) for q, p in fixture.queries if q.lower().startswith('insert')]
        self.assertEqual(writes[0][1], (2, '2,1,-2', 1, 1))
        self.assertEqual(sum(connection.committed for connection in fixture.connections), 1)
        self.assert_closed(fixture)

    def test_submit_preserves_existing_score_contract_and_clears_active_answers(self):
        state = Session(latest_selection={'selection': 'Current standard'}, answers={'10': '2', '30': '-2'})
        namespace, fixture = extracted_module('routes/step3.py', state=state)
        self.assertEqual(namespace['submit_assess']()['redirect'], ('step4.show_results', {}))
        self.assertEqual(state['latest_result'], {'s_id': 8, 'score': 0, 'max_score': 4, 'tier': 'Low'})
        self.assertNotIn('answers', state)
        writes = [p for q, p in fixture.queries if q.lower().startswith('insert')]
        self.assertEqual(writes, [(1, '2,null,-2', 0, 0)])
        self.assert_closed(fixture)

    def test_question_actions_save_the_current_response_before_navigation(self):
        for action, endpoint, parameters in [('back', 'step3.survey_section', {'step': 0}), ('next', 'step3.survey_section', {'step': 2}), ('submit', 'step3.submit_assess', {})]:
            with self.subTest(action=action):
                state = Session(answers={'10': '2'})
                request = SimpleNamespace(method='POST', form={'20': '0', 'action': action})
                namespace, _ = extracted_module('routes/step3.py', state=state, request=request, database=lambda: (RULES[:3], 1))
                self.assertEqual(namespace['survey_section'](1)['redirect'], (endpoint, parameters))
                self.assertEqual(state['answers'], {'10': '2', '20': '0'})
                self.assertTrue(state.modified)

    def test_question_without_a_submitted_choice_preserves_answers(self):
        state = Session(answers={'10': '2'})
        namespace, _ = extracted_module('routes/step3.py', state=state, request=SimpleNamespace(method='POST', form={}), database=lambda: (RULES[:3], 1))
        self.assertEqual(namespace['survey_section'](1)['saved_answers'], {'10': '2'})

    def test_out_of_range_question_redirects_to_first_question(self):
        namespace, _ = extracted_module('routes/step3.py', database=lambda: (RULES[:3], 1))
        for position in (-1, 3):
            self.assertEqual(namespace['survey_section'](position)['redirect'], ('step3.survey_section', {'step': 0}))

    def test_unselected_assessment_does_not_open_database_or_insert_rows(self):
        for function, arguments in [('start', ()), ('survey_section', (0,)), ('save', ()), ('submit_assess', ())]:
            with self.subTest(function=function):
                namespace, fixture = extracted_module('routes/step3.py')
                result = namespace[function](*arguments)
                self.assertIn('redirect', result)
                self.assertEqual(fixture.connections, [])

    def test_start_initializes_new_assessment_and_preserves_in_progress_answers(self):
        for state in [Session(latest_selection={'selection': 'Current standard'}), Session(latest_save={'save': '7'}, answers={'10': '1'})]:
            with self.subTest(state=dict(state)):
                expected = state.get('answers', {})
                namespace, fixture = extracted_module('routes/step3.py', state=state)
                self.assertEqual(namespace['start']()['redirect'], ('step3.survey_section', {'step': 0}))
                self.assertEqual(state['answers'], expected)
                self.assert_closed(fixture)

    def test_missing_completed_and_incompatible_saved_assessments_return_to_selector(self):
        for saved in [None, {'Standard_ID': 2, 'Answer': '2,null,-2', 'Complete': 1}, {'Standard_ID': 2, 'Answer': '2', 'Complete': 0}, {'Standard_ID': 2, 'Answer': '2,broken,-2', 'Complete': 0}]:
            with self.subTest(saved=saved):
                fixture = DatabaseFixture()
                fixture.save_row = saved
                state = Session(latest_save={'save': '7'})
                namespace, _ = extracted_module('routes/step3.py', state=state, fixture=fixture)
                self.assertEqual(namespace['start']()['redirect'], ('step1.selector', {}))
                self.assertNotIn('answers', state)
                self.assert_closed(fixture)

    def test_results_use_saved_standard_and_read_resources_are_closed(self):
        for filename, function in [('routes/step4.py', 'show_results'), ('routes/step4.py', 'notmet_results'), ('routes/step4.py', 'partly_results'), ('routes/step5.py', 'report')]:
            with self.subTest(function=function):
                state = Session(latest_selection={'selection': 'Stale standard'}, latest_result={'s_id': 7, 'score': 0, 'max_score': 6})
                namespace, fixture = extracted_module(filename, state=state)
                result = namespace[function]()
                self.assertIn('template', result)
                rules_queries = [(q, p) for q, p in fixture.queries if 'from rules' in q.lower()]
                self.assertEqual(rules_queries[0][1], (2,))
                self.assertEqual(len(fixture.connections), 1)
                self.assert_closed(fixture)

    def test_absent_or_deleted_results_redirect_without_rendering(self):
        for filename, function in [('routes/step4.py', 'show_results'), ('routes/step4.py', 'notmet_results'), ('routes/step4.py', 'partly_results'), ('routes/step5.py', 'report')]:
            for state in [Session(), Session(latest_result={'s_id': 7, 'score': 0, 'max_score': 6})]:
                with self.subTest(function=function, state=dict(state)):
                    fixture = DatabaseFixture()
                    fixture.save_row = None
                    namespace, _ = extracted_module(filename, state=state, fixture=fixture)
                    self.assertEqual(namespace[function]()['redirect'], ('step1.selector', {}))
                    self.assert_closed(fixture)

    def test_summary_has_empty_findings_when_all_rules_are_met(self):
        fixture = DatabaseFixture()
        fixture.save_row['Answer'] = '2,2,2'
        namespace, _ = extracted_module('routes/step4.py', fixture=fixture, state=Session(latest_result={'s_id': 7, 'score': 6, 'max_score': 6}))
        result = namespace['show_results']()
        self.assertEqual((result['nmdesc'], result['pdesc'], result['udesc']), ([], [], []))
        self.assertEqual(result['met'], 3)

    def test_selector_reads_choices_and_incomplete_saves(self):
        namespace, fixture = extracted_module('routes/step1.py')
        result = namespace['selector']()
        self.assertEqual(result['options'], [{'name': 'Current standard'}])
        self.assertEqual(result['saves'], [7])
        self.assert_closed(fixture)
        fixture.save_row = None
        self.assertEqual(namespace['selector']()['saves'], [])

    def test_existing_score_tiers_and_missing_value_serialization(self):
        namespace, _ = extracted_module('routes/step3.py')
        for score, maximum, tier in [(0, 0, 'N/A'), (8, 10, 'High'), (5, 10, 'Medium'), (-2, 10, 'Low')]:
            self.assertEqual(namespace['get_result_tier'](score, maximum), tier)
        self.assertEqual(namespace['serialize_answers'](RULES[:3], {'10': '2', '20': ''}), ('2,null,null', 2, 0))
