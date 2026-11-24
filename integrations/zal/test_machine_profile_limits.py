"""Raw machine tools use their tuple profile, independent of exchange-table size."""
from pathlib import Path
import tempfile
import unittest

import behavior2 as B
import finite_machine as M
import machine_lenses as ML
import simulation as S
import table_export as T
from finite_program import Work
from test_domain_caps import OLD_RANGE_VALUES
from test_shift_check import BUDGET,expr
from test_simulation import bounds,letter


def wide_source(events):
    # Two 64-value ranges reach the former 4,096-configuration ceiling.
    # Four letters then fill its 16,384 raw step-tuple profile.
    return '''zal 2;
machine wide;
states ready;
events '''+', '.join(events)+''';
context none;
var aa in 0..=63 initially 0;
var bb in 0..=63 initially 0;
initial ready;
step atomic; frame control_and_variables;
default reject closed unchanged;
'''


class MachineProfileTests(unittest.TestCase):
    def test_complete_raw_profile_is_not_limited_by_exchange_table_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'wide.zal';path.write_text(wide_source(('one','two','three','four')))
            source=M.read_source(path);work=Work(BUDGET)
            try:table=M.table(source,work)
            except ValueError as error:self.fail('valid raw tuple profile refused: '+str(error))
            configurations = OLD_RANGE_VALUES ** 2  # Two full declared integer ranges.
            tuples = configurations * 4  # Four declared events.
            self.assertEqual(len(table.configurations), configurations)
            self.assertEqual(sum(map(len,table.rows)), tuples)
            # Preserve the original one-unit-per-raw-row counter at b21d455f.
            self.assertEqual(work.used, tuples)
            for index,row in enumerate(table.rows):
                self.assertTrue(all(step.successor==index and not step.accepted for step in row))
            with self.assertRaisesRegex(ValueError,'finite relation domain allowance'):T.generate(path)

    def test_simulation_and_execution_lens_accept_above_exchange_case_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'wide.zal';path.write_text(wide_source(('one','two')))
            document={'schema':S.PROFILE,'state_map':{'program':expr(['var','c']),
                      'semantic_bound':{'steps':1,'reason':'one identity lookup'}},
                      'letters':[{'concrete':letter(e),'image':letter(e)} for e in ('one','two')],
                      'macros':[],'observe':['class','reason'],'required':['C1'],'semantic_bounds':bounds()}
            try:result=S.check(path,path,document,budget_work=BUDGET)
            except ValueError as error:self.fail('valid simulation source refused: '+str(error))
            self.assertEqual(result['status'],'Found');self.assertEqual(len(result['reached']),1)
            self.assertEqual(result['claims']['C1']['cases'],2)
            source=ML.make_source(path)
            try:
                application=ML.apply(source,'execution-tree',{'depth':0},budget_work=BUDGET)
                checked=ML.check(source,application,budget_work=BUDGET)
            except ValueError as error:self.fail('valid execution source refused: '+str(error))
            self.assertEqual(checked['status'],'checked');self.assertEqual(len(checked['restored_table']),2)

    def test_raw_row_allowances_fail_closed_and_old_profile_overflow_is_admitted(self):
        model=B.parse(wide_source(('one','two')))
        for limit in (False,0,-1):
            with self.subTest(limit=limit),self.assertRaisesRegex(ValueError,'raw decision row allowance'):
                list(T.decision_rows(model,maximum=limit))
        larger = B.parse(wide_source(('one','two','three','four','five')))
        self.assertEqual(len(list(T.decision_rows(larger, maximum=None))), OLD_RANGE_VALUES**2 * 5)
