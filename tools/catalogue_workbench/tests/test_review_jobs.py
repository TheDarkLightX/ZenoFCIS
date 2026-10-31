"""Deterministic job-store cancellation tests using controlled trusted worker stubs."""
import threading,time,unittest
from unittest.mock import patch
import zal_adapter
from server import JobStore
from core.strict import Refusal
class JobReview(unittest.TestCase):
 def request(self):
  e=zal_adapter.examples()[0];return dict(example_id=e['id'],zal_source=e['zal_source'],candidate_id=None,max_candidates=32)
 def test_cancelled_running_and_queued_never_export_or_publish_late_success(self):
  entered=threading.Event();release=threading.Event()
  def slow(*a,**kw):entered.set();release.wait(2);return {'outcome':'equivalent'}
  with patch('server.engine.run_request',slow):
   store=JobStore();first=store.submit(self.request())['job_id'];self.assertTrue(entered.wait(1))
   second=store.submit(self.request())['job_id']
   for jid in [first,second]:
    self.assertEqual(store.cancel(jid)['status'],'cancelled')
    with self.assertRaises(Refusal):store.export(jid)
   release.set();store.pending.join()
   for jid in [first,second]:
    job=store.snapshot(jid);self.assertEqual(job['status'],'cancelled');self.assertIsNone(job['result'])
 def test_running_capacity_bounded(self):
  entered=threading.Event();release=threading.Event()
  def slow(*a,**kw):entered.set();release.wait(2);return {'outcome':'equivalent'}
  with patch('server.engine.run_request',slow):
   store=JobStore();ids=[store.submit(self.request())['job_id']];self.assertTrue(entered.wait(1))
   ids.extend(store.submit(self.request())['job_id'] for _ in range(15))
   with self.assertRaises(Refusal):store.submit(self.request())
   for jid in ids:store.cancel(jid)
   release.set();store.pending.join();self.assertEqual(len(store.jobs),16)
if __name__=='__main__':unittest.main()
