"""Fresh V3 live-loopback admission, replay envelopes, and cancellation fences."""
import copy
from pathlib import Path
import shutil
import tempfile
import http.client
import json
import threading
import time
import unittest
from unittest.mock import patch
from core.strict import MAX_BODY,canonical
from server import WorkbenchServer
import zal_adapter

class HTTPReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=WorkbenchServer(('127.0.0.1',0))
        cls.port=cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
    def request(self,goal='first-original-index'):
        source=next(e['zal_source'] for e in zal_adapter.examples() if e['id']==goal)
        return dict(example_id=goal,zal_source=source,max_depth=5 if goal=='graph-reachability' else 4)
    def call(self,path,body=None,token=True,origin=None,raw=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=40)
        headers={'Content-Type':'application/json'}
        if token:headers['X-Workbench-Token']=self.server.token
        if origin is not None:headers['Origin']=origin
        data=raw if raw is not None else (None if body is None else json.dumps(body))
        conn.request('GET' if data is None else 'POST',path,data,headers)
        response=conn.getresponse()
        status,value=response.status,json.loads(response.read())
        conn.close()
        return status,value
    def wait_job(self,path):
        deadline=time.monotonic()+40
        while True:
            _,job=self.call(path)
            if job['status'] in ('completed','cancelled','failed'):return job
            self.assertLess(time.monotonic(),deadline)
            time.sleep(.01)
    def test_search_export_replays_with_same_body_cap(self):
        status,submitted=self.call('/api/search-comparisons',self.request())
        self.assertEqual(status,202,submitted)
        path='/api/jobs/'+submitted['job_id']
        job=self.wait_job(path)
        self.assertEqual(job['status'],'completed',job)
        status,receipt=self.call(path+'/export')
        self.assertEqual(status,200,receipt)
        self.assertLessEqual(len(canonical({'receipt':receipt})),MAX_BODY)
        status,replayed=self.call('/api/search-replay',{'receipt':receipt})
        self.assertEqual(status,200,replayed)
        self.assertTrue(replayed['valid_set_preserved'])
        damaged=copy.deepcopy(receipt)
        damaged['result']['valid_set_preserved']=False
        self.assertEqual(self.call('/api/search-replay',{'receipt':damaged})[0],400)
    def test_search_boundaries(self):
        req=self.request()
        for change in ({'max_depth':True},{'max_depth':1.0},{'max_depth':0},{'max_depth':8},{'max_depth':999},{'example_id':'unknown'},{'extra':'field'}):
            bad=dict(req,**change)
            self.assertEqual(self.call('/api/search-comparisons',bad)[0],400,bad)
        self.assertEqual(self.call('/api/search-comparisons',req,token=False)[0],400)
        self.assertEqual(self.call('/api/search-comparisons',req,origin='https://evil.invalid')[0],400)
        self.assertEqual(self.call('/api/search-comparisons',raw=b' '* (MAX_BODY+1))[0],400)
        self.assertEqual(self.call('/api/search-replay',{'receipt':{},'execute':'x'})[0],400)
        self.assertEqual(self.call('/api/search-comparisons?execute=x',req)[0],404)
    def test_cancelled_result_never_published_or_exported(self):
        entered,released=threading.Event(),threading.Event()
        def blocked(*args,**kwargs):
            entered.set()
            if not released.wait(10):raise RuntimeError('test release missing')
            return {'forged':'result after cancellation'}
        with patch('server.refinement_search.compare',blocked):
            status,submitted=self.call('/api/search-comparisons',self.request())
            self.assertEqual(status,202)
            path='/api/jobs/'+submitted['job_id']
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.call(path+'/cancel',{})[1]['status'],'cancelled')
            finally:
                released.set()
                self.server.jobs.pending.join()
            job=self.call(path)[1]
            self.assertEqual(job['status'],'cancelled')
            self.assertIsNone(job['result'])
            self.assertEqual(self.call(path+'/export')[0],400)
    def test_inherited_workload_summary_not_requalified_by_copy(self):
        status,body=self.call('/api/workload-report')
        self.assertEqual(status,200,body)
        self.assertEqual(body['schema'],'zenofcis-workbench/workload-report/1')
        # Legitimate refresh is accepted; a copied report bound to another source identity is not.
        # (The prototype used its historical V2 report here; the in-tree copy derives one with a changed binding.)
        inherited=json.loads((Path(__file__).resolve().parents[1]/'evaluation/workload_summary.json').read_text())
        inherited['source_identity']['core_files_sha256']['engine.py']='0'*64
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'evaluation').mkdir()
            (root/'evaluation/workload_summary.json').write_text(json.dumps(inherited,sort_keys=True))
            with patch('server.ROOT',root):
                status,body=self.call('/api/workload-report')
            self.assertEqual(status,400,body)
            self.assertIn('stale',body['error']['message'])

if __name__=='__main__':unittest.main()
