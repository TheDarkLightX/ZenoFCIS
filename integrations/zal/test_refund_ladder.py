"""Registered recovery readings and checked-policy examples, without synthesis."""
import copy
import unittest
import ladder
import refund_recovery as recovery
import results
from test_refund_recovery import inputs


class RefundLadderTests(unittest.TestCase):
    def setUp(self):
        source, binding = inputs()
        q = recovery.question(receiver="D")
        self.adapter = recovery.produce(source, binding, q)
        self.validation = recovery.validate(source, binding, q, self.adapter)
        self.context = ladder.refund_context(self.adapter)

    def test_rungs_and_symbols(self):
        ctx = self.context
        n = ladder.parse(recovery.FORMULA, "typed", ctx)
        for rung in ladder.RUNGS:
            text = ladder.render(n, rung, ctx)
            self.assertEqual(ladder.normal(ladder.parse(text, rung, ctx), ctx), ladder.normal(n, ctx))
            self.assertEqual(text, ladder.render(n, rung, ctx))
        display = ladder.refund_display(ctx)
        self.assertEqual(set(display["rungs"]), set(ladder.RUNGS) - {"typed"})
        self.assertNotIn("legend", display["rungs"])
        self.assertEqual(display["legend"]["placement"], "beside formula")
        self.assertEqual(display["rungs"]["formula"], "∃σ ∈ S : ∀i ∈ I : ∀e ∈ E : Safe ∧ Complete")
        self.assertEqual(display["rungs"]["formal"], "There exists a sigma in S such that for every i in I, for every e in E, Safe and Complete.")
        self.assertEqual(ladder.REGISTRY["theories"][recovery.THEORY]["symbols"]["=>"][0], "implies")

    def test_meaning_fields_invalidate_review(self):
        reviewed = ladder.scope_identity(self.context)
        self.assertTrue(ladder.refund_review_current(reviewed, self.context))
        changes = {"definitions": lambda d: d[0].update(body="Safe(sigma, i, e)"),
                   "theory": lambda d: "steps-over-integers", "domains": lambda d: d["I"].update(values=[]),
                   "bound": lambda d: d + 1, "observer": lambda d: "perfect",
                   "allowed_actions": lambda d: ["stop"], "assumptions": lambda d: d.update(receiver="applies again")}
        for field, change in changes.items():
            data = ladder.plain_data(self.context.data)
            value = change(data[field])
            if value is not None:
                data[field] = value
            ctx = ladder.Context.from_data(data)
            self.assertEqual(data["formula"], recovery.FORMULA)
            self.assertFalse(ladder.refund_review_current(reviewed, ctx), field)

    def test_checked_examples_use_actual_traces(self):
        examples = [recovery.check_policy(self.adapter, self.validation, policy) for policy in ("retry", "stop")]
        self.assertEqual([example.wire()["result"] for example in examples], ["holds", "refuted"])
        for example in examples:
            self.assertEqual(len(example.wire()["traces"]), 6)
        counter = examples[1].wire()["counterexample"]
        self.assertFalse(counter["Complete"])
        self.assertTrue(counter["Safe"])
        self.assertEqual(counter["counts"][-1], 0)
        display = ladder.refund_display(self.context, examples)
        self.assertEqual([e["result"] for e in display["examples"]], ["holds", "refuted"])
        with self.assertRaisesRegex(ladder.Refusal, "ladder.examples"):
            ladder.evaluate(ladder.parse(recovery.FORMULA, "typed", self.context), self.context, {})

    def test_old_registry_is_unchanged(self):
        data = ladder.plain_data(ladder.REGISTRY)
        del data["theories"][recovery.THEORY]
        del data["refund_readings"]
        # e72a063b... until 2026-11-18; the controlled-English repair added the precise zero_state and
        # zero_prime_state templates ("{noun} before the step", "{noun} after the step") and nothing else.
        self.assertEqual(results.digest(data), "020f5044740c894591c09601d40038ecb93f1ba7df6253717c80bd79ab807848")


if __name__ == "__main__":
    unittest.main()
