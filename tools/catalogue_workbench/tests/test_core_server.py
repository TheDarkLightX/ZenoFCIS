import http.client
import json
import threading
import time
import unittest
from unittest.mock import patch
import server
from core import engine

class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=server.WorkbenchServer(('127.0.0.1',0))
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.port=cls.server.server_address[1]
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def call(self,path,body=None,headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
        h={'Host':f'127.0.0.1:{self.port}'}
        if body is not None: h.update({'Content-Type':'application/json','X-Workbench-Token':self.server.token})
        if headers: h.update(headers)
        c.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),h)
        r=c.getresponse();data=r.read();status=r.status;c.close()
        return status,json.loads(data),dict(r.getheaders())
    def request(self):
        x=server.zal_adapter.examples()[1]
        return dict(example_id=x['id'],zal_source=x['zal_source'],max_candidates=12,candidate_id=None)
    def test_vertical_slice(self):
        status,boot,headers=self.call('/api/bootstrap')
        self.assertEqual(status,200);self.assertEqual(len(boot['catalogue']),24)
        self.assertIn("frame-ancestors 'none'",headers['Content-Security-Policy'])
        status,job,_=self.call('/api/jobs',self.request());self.assertEqual(status,202)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            _,snapshot,_=self.call('/api/jobs/'+job['job_id'])
            if snapshot['status']=='completed':break
            time.sleep(.01)
        self.assertEqual(snapshot['status'],'completed')
        status,receipt,_=self.call('/api/jobs/'+job['job_id']+'/export');self.assertEqual(status,200)
        status,replayed,_=self.call('/api/replay',dict(receipt=receipt));self.assertEqual(status,200)
        self.assertEqual(replayed['outcome'],'replayed')
    def test_boundaries(self):
        for headers in ({'Host':'attacker.example'},{'Origin':'https://attacker.example'},{'Origin':'null'}):
            self.assertEqual(self.call('/api/bootstrap',headers=headers)[0],400)
        self.assertEqual(self.call('/api/jobs',self.request(),{'X-Workbench-Token':'wrong'})[0],400)
        self.assertEqual(self.call('/api/jobs',self.request(),{'Content-Type':'text/plain'})[0],400)
        self.assertEqual(self.call('/../../server.py')[0],404)
        self.assertEqual(self.call('/api/jobs',dict(self.request(),path='/tmp/anything'))[0],400)
    def test_cancellation_fence(self):
        store=server.JobStore()
        entered=threading.Event();release=threading.Event()
        original=engine.run_request
        def slow(request,cancelled,progress):
            entered.set();release.wait(3)
            return original(request,cancelled,progress)
        with patch.object(engine,'run_request',side_effect=slow):
            job=store.submit(self.request());self.assertTrue(entered.wait(2))
            self.assertEqual(store.cancel(job['job_id'])['status'],'cancelled')
            release.set();store.pending.join()
        snapshot=store.snapshot(job['job_id'])
        self.assertEqual(snapshot['status'],'cancelled');self.assertIsNone(snapshot['result'])
        with self.assertRaises(server.Refusal):store.export(job['job_id'])

if __name__=='__main__': unittest.main()
