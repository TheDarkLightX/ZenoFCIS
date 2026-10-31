"""Fresh V2 live-loopback tests for fixed recipes and all-goal receipts."""
import copy
import http.client
import json
import threading
import time
import unittest
from server import WorkbenchServer

class FreshHTTPReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = WorkbenchServer(('127.0.0.1',0))
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
    def call(self,path,body=None,token=True):
        c = http.client.HTTPConnection('127.0.0.1',self.port,timeout=20)
        headers = {'Content-Type':'application/json'}
        if token: headers['X-Workbench-Token'] = self.server.token
        c.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers)
        response = c.getresponse()
        raw = response.read()
        status = response.status
        c.close()
        return status,json.loads(raw)
    def test_all_24_fixed_recipes_actual_execution_and_no_admission(self):
        status, boot = self.call('/api/bootstrap')
        self.assertEqual(status,200)
        self.assertEqual(len(boot['recipe_examples']),24)
        for row in boot['recipe_examples']:
            status,result = self.call('/api/recipe-example',{'id':row['id']})
            self.assertEqual(status,200,row['id'])
            self.assertTrue(result['executed'])
            self.assertEqual(result['status'],'example-agreement')
            self.assertEqual(result['output'],result['reference'])
            self.assertEqual(result['authority'],'none')
            self.assertIn('not proof',result['scope'])
    def test_frozen_workload_report_is_bound_and_not_a_speed_result(self):
        status,report = self.call('/api/workload-report')
        self.assertEqual(status,200,report)
        self.assertEqual(report['schema'],'zenofcis-workbench/workload-report/1')
        self.assertEqual(set(report['goals']),{'batch-lower-bounds','graph-reachability'})
        self.assertEqual(report['goals']['batch-lower-bounds']['case_count'],24)
        self.assertEqual(report['goals']['graph-reachability']['case_count'],48)
        self.assertTrue(any('No runtime measurements' in line for line in report['scope']))
        for goal in report['goals'].values():
            self.assertIsNone(goal['selected_candidate_id'])
            self.assertEqual(goal['selection_scope'],'unranked-qualified-candidates')
            self.assertEqual(len(goal['qualified_candidate_ids']),4)
            for case in goal['cases']:
                for run in case['runs']:
                    if 'cost_vector' in run:
                        self.assertEqual(len(run['cost_vector']),len(goal['cost_fields']))
                        self.assertTrue(all(type(x) is int and x >= 0 for x in run['cost_vector']))

    def test_recipe_inputs_have_no_path_code_or_argument_channel(self):
        for body in ({'id':'../../server.py'},{'id':'__import__("os")'}, {'id':'algo.bfs.v1','args':[]}, {'id':'algo.bfs.v1','path':'x'}, {'id':True},{'id':'x'*129},{}):
            self.assertEqual(self.call('/api/recipe-example',body)[0],400)
        self.assertEqual(self.call('/api/recipe-example',{'id':'algo.bfs.v1'},token=False)[0],400)
        self.assertEqual(self.call('/api/recipe-example?path=server.py',{'id':'algo.bfs.v1'})[0],404)
    def test_all_goal_complete_receipts_survive_http_export_and_replay(self):
        _,boot = self.call('/api/bootstrap')
        self.assertEqual(boot['limits']['default_max_candidates'],32)
        for example in boot['examples']:
            req = dict(example_id=example['id'],zal_source=example['zal_source'],candidate_id=None,max_candidates=32)
            status,submission = self.call('/api/jobs',req)
            self.assertEqual(status,202)
            path = '/api/jobs/'+submission['job_id']
            deadline = time.monotonic()+30
            while True:
                status,job = self.call(path)
                if job['status'] in ('failed','completed','cancelled'):break
                self.assertLess(time.monotonic(),deadline,'bounded finite job stalled')
                time.sleep(.02)
            self.assertEqual(job['status'],'completed',job)
            self.assertTrue(job['result']['counts']['search_complete'])
            status,doc = self.call(path+'/export')
            self.assertEqual(status,200)
            status,result = self.call('/api/replay',{'receipt':doc})
            self.assertEqual(status,200,result)
            self.assertEqual(result['outcome'],'replayed')
            self.assertEqual(result['authority'],'none')

if __name__ == '__main__':unittest.main()
