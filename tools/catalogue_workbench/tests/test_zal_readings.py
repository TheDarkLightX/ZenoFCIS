"""Readings of the goal routing ontologies: questions, Precise English and the plain reading all state the same
source, a composed source routes only through the bound check, and the HTTP routes refuse malformed requests."""
import http.client
import json
from pathlib import Path
import threading
import unittest

import zal_adapter
import zal_readings
from server import WorkbenchServer
from zal_notation import ontology_readings
from zal_notation.ontology_cnl import parse_ontology_cnl

EXPECTED = {'membership': {'shape': 'sequence-query', 'answer': 'membership', 'integers': 'yes'},
            'first-original-index': {'shape': 'sequence-query', 'answer': 'first-index', 'integers': 'yes'},
            'batch-lower-bounds': {'shape': 'sequence-batch', 'answer': 'lower-bounds', 'integers': 'yes'},
            'graph-reachability': {'shape': 'graph-batch', 'answer': 'reachability', 'integers': 'yes'}}


def registered(goal):
    return next(item['zal_source'] for item in zal_adapter.examples() if item['id'] == goal)


class Readings(unittest.TestCase):
    def test_every_registered_request_reads_answers_and_routes(self):
        for goal, answers in EXPECTED.items():
            with self.subTest(goal=goal):
                value = zal_readings.readings(goal, registered(goal))
                self.assertEqual(value['questions']['answers'], answers)
                self.assertEqual(value['route']['status'], 'routed')
                self.assertEqual(value['notation'], registered(goal))
                self.assertIn('The request', value['plain']['text'])

    def test_precise_english_restates_the_registered_source_exactly(self):
        for goal in EXPECTED:
            with self.subTest(goal=goal):
                precise = zal_readings.readings(goal, registered(goal))['precise']['text']
                self.assertEqual(zal_readings.from_precise(goal, precise)['zal_source'], registered(goal))

    def test_answers_compose_a_source_with_the_registered_meaning(self):
        for goal, answers in EXPECTED.items():
            with self.subTest(goal=goal):
                value = zal_readings.compose(goal, answers)
                self.assertTrue(ontology_readings.same_meaning(parse_ontology_cnl(value['zal_source']),
                                                               parse_ontology_cnl(registered(goal))))
                self.assertEqual(value['routes_to'], [goal])
                self.assertEqual(value['readings']['route']['status'], 'routed')

    def test_answers_for_another_goal_are_routed_only_where_they_fit(self):
        value = zal_readings.compose('membership', EXPECTED['batch-lower-bounds'])
        self.assertEqual(value['readings']['route']['status'], 'refused')
        self.assertEqual(value['routes_to'], ['batch-lower-bounds'])

    def test_not_sure_leaves_the_route_unknown_rather_than_guessed(self):
        value = zal_readings.compose('membership', dict(EXPECTED['membership'], integers='not-sure'))
        self.assertEqual(value['routes_to'], [])
        self.assertIn('absence means unknown', value['readings']['route']['reason'])
        self.assertEqual(value['readings']['questions']['answers']['integers'], 'not-sure')

    def test_a_source_the_questions_cannot_express_still_reads(self):
        source = registered('membership') + 'Fact "extra": "binary-search" is "NeedsSearch".\n'
        value = zal_readings.readings('membership', source)
        self.assertIsNone(value['questions']['answers'])
        self.assertIn('cannot express', value['questions']['unanswerable'])
        self.assertIn('Binary search requires sorted input and needs a search.', value['plain']['text'])

    def test_refusals(self):
        for call in (lambda: zal_readings.compose('membership', {'shape': 'tree'}),
                     lambda: zal_readings.compose('sorting', EXPECTED['membership']),
                     lambda: zal_readings.readings('membership', 'Ontology "x" version 1.\nnonsense\n'),
                     lambda: zal_readings.from_precise('membership', 'Ontology "zenofcis.catalogue.membership" '
                                                                     'version 1.\nr: The request is happy.\n')):
            with self.assertRaises(zal_readings.ReadingError):
                call()

    def test_the_readings_module_is_not_part_of_the_bound_frontend(self):
        self.assertNotIn('zal_notation.ontology_readings', zal_adapter.LOADED_MODULES)
        zal_adapter.identity()  # still current after the readings module was imported


class ReadingRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = WorkbenchServer(('127.0.0.1', 0))
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, body, token=True):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=120)
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['X-Workbench-Token'] = self.server.token
        connection.request('POST', path, json.dumps(body), headers)
        response = connection.getresponse()
        value = (response.status, json.loads(response.read()))
        connection.close()
        return value

    def test_reading_compose_and_precise_routes(self):
        status, value = self.call('/api/zal-reading', {'example_id': 'membership', 'zal_source': registered('membership')})
        self.assertEqual(status, 200, value)
        self.assertEqual(value['route']['status'], 'routed')
        status, value = self.call('/api/zal-compose', {'example_id': 'membership', 'answers': EXPECTED['membership']})
        self.assertEqual((status, value['routes_to']), (200, ['membership']))
        precise = value['readings']['precise']['text']
        status, value = self.call('/api/zal-precise', {'example_id': 'membership', 'text': precise})
        self.assertEqual((status, value['readings']['route']['status']), (200, 'routed'))

    def test_missing_reading_data_is_an_internal_failure_not_a_refusal(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp, patch.object(zal_readings, 'HERE', Path(temp)):
            status, value = self.call('/api/zal-reading', {'example_id': 'membership',
                                                           'zal_source': registered('membership')})
        self.assertEqual((status, value['error']['code']), (500, 'internal'))

    def test_question_data_that_forms_no_valid_template_is_an_internal_failure(self):
        """Well-formed JSON whose questions the template validator refuses (here a duplicate option id) is the
        readings' own fault: every route answers 500, and no reading shows it as an unanswerable request."""
        import shutil
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            for name in ('goal_vocabulary.json', 'goal_questions.json'):
                shutil.copyfile(zal_readings.HERE / name, Path(temp) / name)
            spec = json.loads((Path(temp) / 'goal_questions.json').read_text())
            options = spec['questions'][0]['options']
            options[1]['id'] = options[0]['id']
            (Path(temp) / 'goal_questions.json').write_text(json.dumps(spec))
            with patch.object(zal_readings, 'HERE', Path(temp)):
                with self.assertRaises(zal_readings.ReadingUnavailable):
                    zal_readings.readings('membership', registered('membership'))
                for path, body in (('/api/zal-reading', {'example_id': 'membership',
                                                         'zal_source': registered('membership')}),
                                   ('/api/zal-compose', {'example_id': 'membership', 'answers': EXPECTED['membership']})):
                    with self.subTest(path=path):
                        status, value = self.call(path, body)
                        self.assertEqual((status, value['error']['code']), (500, 'internal'))

    def test_malformed_requests_are_refused(self):
        cases = [('/api/zal-reading', {'example_id': 'membership'}, True),
                 ('/api/zal-reading', {'example_id': 'membership', 'zal_source': 'x' * 20000}, True),
                 ('/api/zal-compose', {'example_id': 'membership', 'answers': ['shape']}, True),
                 ('/api/zal-compose', {'example_id': 'membership', 'answers': {'shape': 'tree'}}, True),
                 ('/api/zal-precise', {'example_id': 7, 'text': ''}, True),
                 ('/api/zal-reading', {'example_id': 'membership', 'zal_source': registered('membership')}, False)]
        for path, body, token in cases:
            with self.subTest(path=path, body=str(body)[:60]):
                status, value = self.call(path, body, token)
                self.assertEqual(status, 400, value)


if __name__ == '__main__':
    unittest.main()
