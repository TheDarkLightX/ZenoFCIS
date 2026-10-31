"""Four-goal cancellation cannot publish late success or export stale evidence."""
import threading
import unittest
from unittest.mock import patch
from core import engine
from core.strict import Refusal
from server import JobStore
import zal_adapter

class FreshJobReview(unittest.TestCase):
    def test_four_goal_cancellation_running_and_queued(self):
        entered,release = threading.Event(),threading.Event()
        def paused(request,cancelled,progress):
            entered.set()
            if not release.wait(3): raise RuntimeError('test release timed out')
            # Deliberately simulate a misbehaving late worker that ignores cancellation.
            return {'outcome':'equivalent','selected_candidate_id':'forged-late-result'}
        with patch('server.engine.run_request', paused):
            store = JobStore()
            ids = []
            try:
                for fixture in zal_adapter.examples():
                    req = dict(example_id=fixture['id'],zal_source=fixture['zal_source'],candidate_id=None,max_candidates=32)
                    ids.append(store.submit(req)['job_id'])
                self.assertTrue(entered.wait(2))
                self.assertEqual(len(ids),4)
                for jid in ids:
                    self.assertEqual(store.cancel(jid)['status'],'cancelled')
                    with self.assertRaises(Refusal):store.export(jid)
            finally:
                release.set()
                store.pending.join()
            for jid in ids:
                job = store.snapshot(jid)
                self.assertEqual(job['status'],'cancelled')
                self.assertIsNone(job['result'])
                with self.assertRaises(Refusal):store.export(jid)

if __name__ == '__main__':unittest.main()
