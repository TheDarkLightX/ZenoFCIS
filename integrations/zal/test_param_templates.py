"""Parameters are syntax; only explicitly bound finite instances are checked."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import behavior2 as B
import param_templates as T

SOURCE='''zal 2;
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

class TemplateTests(unittest.TestCase):
    def test_paired_syntax_and_concrete_readings(self):
        template=B.parse_template(SOURCE)
        self.assertEqual(template.parameters,(('C',1),))
        self.assertIn('Parameter C is an integer at least 1.',template.render(True))
        for english in (False,True):
            parsed=B.parse_template(template.render(english),'english' if english else 'symbolic')
            self.assertEqual(parsed,template);self.assertEqual(parsed.revision,template.revision)
        for c in (1,2,5,63):
            model=template.instantiate({'C':c})
            expected=B.parse(SOURCE.replace('param C in 1..;\n','').replace('C',str(c)))
            self.assertEqual(model,expected)
            self.assertEqual(B.check(model,'QA')['status'],'pass-with-scope')
        self.assertEqual(template.instantiate({'C':2}).variables[0].high,2)
        with self.assertRaises(FrozenInstanceError):template.parameters=()

    def test_comments_cannot_change_hidden_parameter_aliases_or_parse_back(self):
        template=B.parse_template(SOURCE)
        commented=B.parse_template('# template_constant_0 template_constant_0x\n'+SOURCE)
        self.assertEqual(commented,template)
        self.assertEqual(B.parse_template(commented.render(True),'english'),commented)

    def test_no_unbound_or_bad_binding_can_make_a_verdict(self):
        template=B.parse_template(SOURCE)
        for bindings in ({},{'C':False},{'C':0},{'C':1,'D':1},{'C':B.MAX_LITERAL+1}):
            with self.subTest(bindings=bindings),self.assertRaises(B.Refusal):template.instantiate(bindings)
        for parse in (B.parse,B.parse_any):
            with self.assertRaisesRegex(B.Refusal,'Unbound'):parse(SOURCE)
        self.assertEqual(template.profile,'zal/finite-fsm-template/2')

    def test_instance_range_obeys_the_caller_cap(self):
        template = B.parse_template(SOURCE)
        former_width = 64
        with B.domain_caps(range_values=former_width):
            self.assertEqual(template.instantiate({'C': former_width - 1}).variables[0].high,
                             former_width - 1)
            with self.assertRaisesRegex(B.Refusal, rf'inclusive range of 1\.\.{former_width} values'):
                template.instantiate({'C': former_width})

        larger = template.instantiate({'C': former_width})
        checked = B.check(larger, 'QA')
        self.assertEqual(checked['status'], 'pass-with-scope')
        self.assertEqual(checked['configurations'], former_width + 1)

    def test_parameter_namespace_ranges_inputs_updates_and_multiple_constants(self):
        source=SOURCE.replace('param C in 1..;','param C in 1..;\nparam K in 0..;').replace('var count','input amount in K..=C;\nvar count').replace('count += 1','count += amount').replace('count < C','count + amount <= C')
        template=B.parse_template(source);self.assertEqual(B.parse_template(template.render(True),'english'),template)
        model=template.instantiate({'C':5,'K':1});self.assertEqual(model.inputs[0].low,1)
        self.assertEqual(B.check(model,'QA')['status'],'pass-with-scope')
        for fragment in ('param C in 1..;\nparam C in 1..;','param c in 1..;','param C in 99999..;'):
            with self.assertRaises(B.Refusal):B.parse_template(SOURCE.replace('param C in 1..;',fragment))
        for before,after in (('count < C',"count < C'"),('count < C','count < D'),('count += 1','C += 1'),('0..=C','0..=D')):
            with self.subTest(after=after),self.assertRaises(B.Refusal):B.parse_template(SOURCE.replace(before,after))

    def test_C5_countercontrol_is_not_covered_by_smaller_instances(self):
        bad=SOURCE.replace('count < C','count < C & C != 5')
        good=B.parse_template(SOURCE);wrong=B.parse_template(bad)
        for c in (1,2,3,4):self.assertEqual(B.semantic_diff(good.instantiate({'C':c}),wrong.instantiate({'C':c}))['comparison'],'same-functional-observations-on-declared-domain')
        self.assertEqual(B.semantic_diff(good.instantiate({'C':5}),wrong.instantiate({'C':5}))['comparison'],'different')

    def test_cli_requires_new_output_and_never_claims_family_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'template.zal';source.write_text(SOURCE);out=root/'instance.zal'
            base=[sys.executable,'-B',str(Path(B.__file__).with_name('run.py')),'instantiate',str(source),'--out',str(out)]
            done=subprocess.run(base+['--param','C=5'],capture_output=True,text=True)
            self.assertEqual(done.returncode,0,done.stderr);packet=json.loads(done.stdout)
            self.assertEqual(packet['verification'],'not run');self.assertEqual(packet['bindings'],{'C':5})
            self.assertNotIn('param ',out.read_text());self.assertEqual(B.parse(out.read_text()).variables[0].high,5)
            self.assertEqual(subprocess.run(base+['--param','C=5'],capture_output=True).returncode,2)
            out.unlink()
            for binding in ('C=0','C=false','D=5'):
                self.assertEqual(subprocess.run(base+['--param',binding],capture_output=True).returncode,2);self.assertFalse(out.exists())
            linked=root/'linked';linked.symlink_to(root,target_is_directory=True)
            done=subprocess.run(base[:-1]+[str(linked/'no.zal'),'--param','C=5'],capture_output=True)
            self.assertEqual(done.returncode,2);self.assertFalse((root/'no.zal').exists())
