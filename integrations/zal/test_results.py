"""Compatibility controls for the shared result core; no solver invocation."""
import unittest
import results as r


class ResultsTests(unittest.TestCase):
    def setUp(self):
        self.bindings = r.bind({key: {"fixture": key} for key in r.BINDINGS})
        self.kw = dict(route=r.REFUND_ROUTE, bindings=self.bindings, scope={"receiver": "D"})

    def test_reason_mapping(self):
        for status in r.ATTEMPTS:
            out = r.unknown(status, "test", bindings=self.bindings, scope={}, detail="open",
                            **({"budget": r.budget_record(limit_name="max_work", allowance=0, observed=1,
                                unit="compiler charges", coverage="first charge stops compilation",
                                measurement="compatibility fixture, not a measured game run")} if status == "budget" else {})).wire()
            self.assertEqual(out["attempt_status"], status)
            self.assertEqual(out["reason"], "certificate rejected" if status == "candidate-rejected" else
                             "budget" if status == "budget" else "search incomplete")

    def test_no_premature_promotion_and_no_receipt_changes(self):
        for status in ("CHECKED", "UNREALIZABLE"):
            raw = (' { "packet": {}, "status": "' + status + '" }\n').encode()
            before = r.digest(raw)
            out = r.normalize_legacy(raw, replayed=True, premise_closed=False, **self.kw).wire()
            self.assertEqual((out["result"], out["attempt_status"]), ("unknown", "unresolved dependency"))
            self.assertEqual(out["obligations"][0]["name"], "results.premise_closure")
            self.assertEqual(r.digest(raw), before)
            completed = r.normalize_legacy(raw, replayed=True, premise_closed=True, **self.kw).wire()
            self.assertEqual(completed["result"], "holds" if status == "CHECKED" else "refuted")
            self.assertEqual(completed["legacy_receipts"][0]["sha256"], before)

    def test_unknown_budget_and_immutable_aliases(self):
        raw = b'{"status":"UNKNOWN","stop":"observation compilation work bound"}'
        budget = r.budget_record(limit_name="max_work", allowance=0, observed=1, unit="charges",
                                coverage="compilation incomplete", measurement="synthetic compatibility record")
        out = r.normalize_legacy(raw, replayed=False, premise_closed=False, budget=budget, **self.kw)
        self.bindings["claim"]["sha256"] = "changed"
        alias = out.wire(); alias["result"] = "holds"
        self.assertEqual(out.wire()["result"], "unknown")
        self.assertEqual(out.wire()["budget"]["observed"], 1)
        self.assertNotEqual(out.wire()["bindings"]["claim"]["sha256"], "changed")

    def test_bad_reason_and_routes_refuse(self):
        with self.assertRaisesRegex(r.Refusal, "results.reason"):
            r.make("unknown", bindings=self.bindings, scope={}, attempt="budget", reason="certificate rejected")
        with self.assertRaisesRegex(r.Refusal, "results.route"):
            r.normalize_legacy(b'{"status":"UNREALIZABLE"}', route="fixed-policy", replayed=True,
                               premise_closed=True, bindings=self.bindings, scope={})


if __name__ == "__main__":
    unittest.main()
