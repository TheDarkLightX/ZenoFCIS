"""Numeric admission and inert rejection retention, without solver calls."""
import json
import unittest

import refund_recovery as recovery
import results as r


class NumericRepairsTests(unittest.TestCase):
    def test_large_integer_retention_uses_lossless_text(self):
        for value in (10**5000,-(10**5000)):
            retained=r.rejected_numbers(dict(value=value))
            self.assertEqual(retained['value'],dict(schema='zal/rejected-number/1',value=hex(value)))
            r.Record.of(retained)

    def test_nonfinite_retention_is_inert_and_owned(self):
        for literal, name in (('1e309','+infinity'),('-1e309','-infinity')):
            value=dict(nested=[dict(solver_seconds=json.loads(literal))],legacy_receipt=literal)
            retained=r.rejected_numbers(value)
            self.assertEqual(r.encode(value), r.encode(retained))
            self.assertEqual(retained['nested'][0]['solver_seconds'],dict(schema='zal/rejected-number/1',value=name))
            self.assertFalse(r.number(retained['nested'][0]['solver_seconds']))
            self.assertEqual(retained['legacy_receipt'],literal)
            r.encode(retained)
            retained['nested'].clear()
            self.assertEqual(len(value['nested']),1)

    def test_work_aggregate_at_limit_and_one_above(self):
        maximum=int(r.MAX_FINITE_REAL)
        cost=dict(search_work=dict(compiler=maximum-1,solver=1),
                  observed=dict(max_states=0,max_edges=0,solver_seconds=0))
        recovery.invocation_metadata(dict(accounting=cost))
        cost['search_work']['compiler']=maximum
        with self.assertRaisesRegex(r.Refusal,'results.binding: aggregate child work'):
            recovery.invocation_metadata(dict(accounting=cost))

    def test_number_boundaries_without_integer_coercion(self):
        maximum=int(r.MAX_FINITE_REAL)
        self.assertTrue(r.number(maximum,integer=True))
        self.assertTrue(r.number(maximum+1,integer=True))
        self.assertFalse(r.number(maximum+1,integer=True,maximum=maximum))
        self.assertFalse(r.number(maximum+1))
        for literal in ('1e309','-1e309'):
            self.assertFalse(r.number(json.loads(literal)))
        for value in (True,False,'0',{},[],None):
            self.assertFalse(r.number(value))
        for value in (0,0.5,recovery.SOLVER_SECONDS):
            self.assertTrue(r.number(value,maximum=recovery.SOLVER_SECONDS))

    def test_scope_provenance_keeps_nonfinite_rejections_serializable(self):
        for literal in ('1e309','-1e309'):
            plan='{"id":'+literal+'}'
            adapter=r.Record.of(dict(question=dict(shell={},observer='partial'),
                provenance={'zal-effect-plan.json':plan}))
            scope=recovery.scope(adapter)
            r.Record.of(scope)
            self.assertEqual(scope['original_effect_plan_provenance']['id']['schema'],'zal/rejected-number/1')
            self.assertEqual(adapter.wire()['provenance']['zal-effect-plan.json'],plan)

    def test_rejected_json_provenance_remains_owned_data(self):
        plan='{"id":'
        adapter=r.Record.of(dict(question=dict(shell={},observer='partial'),provenance={'zal-effect-plan.json':plan}))
        scope=recovery.scope(adapter)
        self.assertEqual(scope['original_effect_plan_provenance'],dict(schema='zal/rejected-json/1',value=plan))
        r.Record.of(scope)


if __name__=='__main__':unittest.main()
