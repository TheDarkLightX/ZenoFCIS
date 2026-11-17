"""Independent row accounting across interpreted model and export endpoints."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import behavior2
from factory import lower,write_new
from finite_evidence import sha
from test_shift_review import REPROS
from test_shift_check import expr
import shift_check as S
import table_export

# This fixture has two declared configurations, one reachable vertex and one
# reachable edge, with no invariants. The new model preparation adds those four
# charges. Export preparation stays at its historical twelve charges. A reused
# relation needs two endpoint lookups plus two input/encoder pairs (six).
EXPORT_WORK = 12
MODEL_WORK = EXPORT_WORK + 2 + 1 + 1
CACHED_WORK = 6

class EndpointWorkTests(unittest.TestCase):
    def prepare(self,root,export=False):
        source=root/'model.zal';source.write_bytes((REPROS/'always_accept.zal').read_bytes())
        reference={'kind':'zal-model','path':str(source),'sha256':sha(source.read_bytes())}
        if export:
            directory=root/'export';write_new(lower(behavior2.parse_any(source.read_text())),directory)
            generated=table_export.generate(directory,model_source=source)
            reference={'kind':'zal-export','path':str(directory),'model_source':str(source),
                       'sha256':generated['origin']['source_sha256']}
        reference['accepting_output']={'program':expr(['const',True]),'semantic_bound':{'steps':1,'reason':'one constant visit'}}
        return {'schema':S.PROFILE,'source':deepcopy(reference),'target':deepcopy(reference),
                'encoder':expr(['var','x']),'strength':'sound-for-no','required':['C2'],
                'semantic_bound':{'steps':1,'reason':'one identity visit'}}

    def test_model_and_export_rows_are_in_the_same_invocation_meter(self):
        for exported in (False,True):
            with tempfile.TemporaryDirectory() as tmp:
                document=self.prepare(Path(tmp),exported)
                # Preparation plus a complete two-input shift, no decoder.
                allowance=EXPORT_WORK if exported else MODEL_WORK
                full=S.check(document,budget_work=allowance,witness_mode='first')
                self.assertEqual(full['status'],'Found')
                self.assertEqual(full['evidence_card']['evidence']['coverage']['work'],allowance)
                for budget in range(allowance):
                    result=S.check(document,budget_work=budget,witness_mode='first')
                    coverage=result['evidence_card']['evidence']['coverage']
                    self.assertEqual(result['status'],'Unknown',(exported,budget))
                    self.assertFalse(coverage['completed']);self.assertEqual(coverage['work'],budget)

    def test_two_cached_candidates_keep_exact_work_and_unreached_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);document=self.prepare(root)
            (root/'card.json').write_text(json.dumps(document));manifest=root/'list.json'
            manifest.write_text(json.dumps({'schema':'zal/shift-candidates/1','candidates':[
                {'id':str(i),'path':'card.json','budget_work':MODEL_WORK} for i in range(3)]}))
            result=S.candidates(manifest,budget_work=MODEL_WORK+CACHED_WORK,witness_mode='first')
            self.assertEqual([r['result']['status'] for r in result['candidates']],['Found','Found','NotEvaluated'])
            self.assertEqual([r['result']['evidence_card']['evidence']['coverage']['work'] for r in result['candidates']],[MODEL_WORK,CACHED_WORK,0])
            evidence=result['evidence_card']['evidence'];self.assertEqual(evidence['coverage']['work'],MODEL_WORK+CACHED_WORK)
            self.assertFalse(evidence['coverage']['completed']);self.assertEqual(evidence['exclusions'],[])
            self.assertEqual(evidence['witnesses'],[]);self.assertEqual(result['selected_candidate'],'0')
            self.assertEqual(evidence['membership']['found'],['0','1'])
