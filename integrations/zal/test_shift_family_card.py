"""Parameter substitution and ordinary-card compatibility, offline QA."""
from copy import deepcopy
import importlib
from pathlib import Path
import tempfile
import unittest

import behavior2 as B
from test_domain_caps import OLD_RANGE_VALUES
import shift_check
from finite_evidence import sha, read_json
from test_shift_check import expr, problem
from zal_notation.core import canonical

HERE = Path(__file__).resolve().parent
SAFE_TEMPLATE = '''zal 2;
param C in 1..;
machine counter;
states ready;
events bump;
context none;
var count in 0..=C initially 0;
initial ready;
step atomic; frame control_and_variables;
default reject full unchanged;
rule bump_count: ready + bump [count < C] -> accept ready, count += 1;
invariant bounded: count <= C;
'''
# One if, one equality with two constants, then one selected variable/constant.
PARAMETER_BRANCH_VISITS = 1 + 3 + 1
SEMANTIC_BOUND = {'steps': PARAMETER_BRANCH_VISITS, 'reason': 'QA: one conditional, a three-term equality, and one selected branch term'}


def family(root, *, target_template=True):
    root = Path(root)
    source = root/'source-template.zal'; source.write_text(SAFE_TEMPLATE)
    reference = {'kind': 'zal-template', 'path': source.name, 'sha256': sha(source.read_bytes()),
                 'accepting_output': {'program': expr(['const', True]),
                                      'semantic_bound': {'steps': 1, 'reason': 'QA: one Boolean constant accepts every defined decision'}}}
    target = deepcopy(reference)
    if not target_template:
        path = root/'fixed.json'; path.write_text(canonical(problem(['const', True])))
        target = {'kind': 'problem-card', 'path': path.name, 'sha256': sha(path.read_bytes())}
    return {'schema': 'zal/shift-family-card/1', 'id': 'counter-family', 'source': reference, 'target': target,
            'encoder': expr(['var', 'x']), 'decoder': {'interface': "g: Y' -> Y", 'program': expr(['var', 'z'])},
            'semantic_bound': SEMANTIC_BOUND, 'strength': 'exact', 'required': ['nonvacuity']}


class FamilyCardTests(unittest.TestCase):
    def tool(self):
        try: return importlib.import_module('shift_family_card')
        except ModuleNotFoundError: self.fail('the parameterised shift card tool must exist')

    def test_instances_equal_explicit_substitution_bytes_in_every_position(self):
        tool = self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); document = family(root)
            document['encoder'] = expr(['if', ['eq', ['param', 'C'], ['const', 2]], ['var', 'x'], ['var', 'x']])
            document['decoder']['program'] = expr(['if', ['eq', ['param', 'C'], ['const', 2]], ['var', 'z'], ['var', 'z']])
            saved = deepcopy(document)
            for c in (1, 2, 5):
                out = root/str(c)
                tool.instantiate(document, {'C': c}, base=root, out=out)
                expected_source = B.parse(SAFE_TEMPLATE.replace('param C in 1..;\n', '').replace('C', str(c))).render().encode('ascii')
                self.assertEqual((out/'source.zal').read_bytes(), expected_source)
                self.assertEqual((out/'target.zal').read_bytes(), expected_source)
                expected = deepcopy(document); expected['schema'] = shift_check.PROFILE
                for side in ('source', 'target'):
                    expected[side].update(kind='zal-model', form='finite-state-machine', path=side+'.zal', sha256=sha(expected_source), syntax='symbolic')
                for program in (expected['encoder'], expected['decoder']['program']):
                    program['expression'][1][1] = ['const', c]
                self.assertEqual((out/'card.json').read_bytes(), (canonical(expected)+'\n').encode())
            self.assertEqual(document, saved)

    def test_named_binding_refusals_leave_no_output(self):
        tool = self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); document=family(root)
            cases=({}, 'missing.*C'), ({'C': 2, 'D': 1}, 'extra.*D'), ({'C': True}, 'integer.*C'), ({'C': '2'}, 'integer.*C'), ({'C': 0}, 'range.*C'), ({'C': B.MAX_LITERAL+1}, 'range.*C'), ({'C': OLD_RANGE_VALUES}, 'C.*range')
            for i,(bindings, reason) in enumerate(cases):
                with self.subTest(bindings=bindings), B.domain_caps(range_values=OLD_RANGE_VALUES), self.assertRaisesRegex(ValueError, reason):
                    tool.instantiate(document, bindings, base=root, out=root/str(i))
                self.assertFalse((root/str(i)).exists())

    def test_fixed_target_bytes_and_literal_data_are_not_substituted(self):
        tool = self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); document=family(root, target_template=False)
            document['encoder']=expr(['const', ['param', 'C']])
            tool.instantiate(document, {'C': 2}, base=root, out=root/'instance')
            card=read_json(root/'instance/card.json')
            self.assertEqual(card['encoder'], document['encoder'])
            self.assertEqual((root/'instance/target.json').read_bytes(), (root/'fixed.json').read_bytes())
            self.assertEqual(card['target']['sha256'], document['target']['sha256'])

    def test_template_parameter_sets_pins_and_undeclared_expression_constants(self):
        tool = self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); original=family(root)
            wrong = root/'wrong.zal'; wrong.write_text(SAFE_TEMPLATE.replace('C', 'K'))
            changed=deepcopy(original); changed['target'].update(path=wrong.name,sha256=sha(wrong.read_bytes()))
            for document, reason in ((changed,'same parameters'), ({**original, 'source': {**original['source'], 'sha256': '0'*64}},'digest mismatch'), ({**original, 'encoder': expr(['param','D'])},'undeclared.*D')):
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                    tool.instantiate(document, {'C': 2}, base=root, out=root/'refused')

    def test_accepting_output_parameters_english_template_and_owned_results(self):
        tool=self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); document=family(root)
            english=root/'english.zal'
            english.write_text(B.parse_template(SAFE_TEMPLATE).render(True))
            document['target'].update(path=english.name, sha256=sha(english.read_bytes()), syntax='english')
            for side in ('source', 'target'):
                document[side]['accepting_output']['program']=expr(['eq',['param','C'],['const',2]])
                document[side]['accepting_output']['semantic_bound']={'steps':3,'reason':'QA: equality plus two constants'}
            saved=deepcopy(document)
            result=tool.instantiate(document,{'C':2},base=root,out=root/'instance')
            for side in ('source','target'):
                self.assertEqual(result[side]['accepting_output']['program'],expr(['eq',['const',2],['const',2]]))
            result['source']['accepting_output']['program']['expression'].append('caller-edit')
            self.assertEqual(document,saved)

    def test_named_malformed_document_and_output_symlink_refusals(self):
        tool=self.tool()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);document=family(root)
            for bad in ([], {**document,'target':[]}):
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError,'object'):
                    tool.instantiate(bad,{'C':2},base=root,out=root/'bad')
            destination=root/'original';destination.mkdir()
            linked=root/'linked';linked.symlink_to(destination,target_is_directory=True)
            with self.assertRaisesRegex(ValueError,'symbolic link'):
                tool.instantiate(document,{'C':2},base=root,out=linked/'escape')
            self.assertFalse((destination/'escape').exists())

    def test_existing_cards_are_never_accepted_as_families_or_changed(self):
        tool=self.tool(); path=HERE/'examples/shifts/identity.json'; raw=path.read_bytes()
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, 'family.*schema'):
            tool.instantiate(read_json(path), {'C': 2}, base=path.parent, out=Path(tmp)/'out')
        self.assertEqual(path.read_bytes(),raw)

if __name__ == '__main__': unittest.main()
