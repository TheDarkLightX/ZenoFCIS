"""End-to-end commands documented in SHIFT_REASONS; production judges only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
DRIVER = ROOT / 'tools/measure_shift_reasons.py'
ALLOWANCE = 10000000  # The brief's ME1 per-call registered work allowance.
# Driver subprocesses inherit ZAL_QA_CPU: a repository test must not override
# the caller's assigned CPU (which need not be the original driver lane's CPU).


class CorpusCommands(unittest.TestCase):
    def setUp(self):
        from test_shift_fibres import generated
        from zal_notation.core import canonical, digest
        from finite_evidence import sha

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.traces = root / 'traces'
        card = self.traces / 'h9'
        doc = generated(card)
        for side in ('source', 'target'):
            doc[side]['path'] = side + '.json'
        trace = card / 'candidates.jsonl'
        trace.write_text(''.join(json.dumps(dict(ordinal=ordinal, status='Refuted',
                                                 shift_text=canonical(doc),
                                                 target_text=(card / 'target.json').read_text())) + '\n'
                                 for ordinal in (1, 2)))
        self.baseline = root / 'baseline'
        run = self.baseline / 'run'
        run.mkdir(parents=True)
        (self.baseline / 'selected-summary.json').write_text(json.dumps([
            dict(card='h9', run=run.name, ordinals=[2], trace_sha256=sha(trace.read_bytes()),
                 source_sha256=sha((card / 'source.json').read_bytes()))]))
        (run / 'rows.jsonl').write_text(json.dumps(dict(card='h9', ordinal=2, candidate_sha256=digest(doc))) + '\n')

    def test_resume_refuses_changed_trace_or_source_bytes(self):
        from test_shift_fibres import generated
        from zal_notation.core import canonical
        from finite_evidence import sha
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); traces = root/'traces'; card = traces/'h9'; card.mkdir(parents=True)
            doc = generated(card)
            row = dict(ordinal=1,status='Refuted',shift_text=canonical(doc),target_text=(card/'target.json').read_text())
            trace = card/'candidates.jsonl'; trace.write_text(json.dumps(row)+'\n')
            out = root/'out'
            def invoke(option):
                return subprocess.run([sys.executable,'-B',str(DRIVER),option,str(out),'--population','all',
                    '--traces',str(traces),'--cards','h9','--budget-work',str(ALLOWANCE)],cwd=ROOT,
                    capture_output=True,text=True,env=os.environ.copy())
            good = invoke('--out')
            self.assertEqual(good.returncode,0,good.stdout+good.stderr)
            source_path = card/'source.json'; original_source = source_path.read_bytes()
            original_trace = trace.read_bytes()
            # Same ordinal prefix and paths, but changed frozen input bytes.
            source = json.loads(original_source); source['assumptions'].append('new version')
            source_path.write_text(canonical(source)); doc['source']['sha256'] = sha(source_path.read_bytes())
            row['shift_text'] = canonical(doc); trace.write_text(json.dumps(row)+'\n')
            bad = invoke('--resume')
            self.assertEqual(bad.returncode,3,bad.stdout+bad.stderr)
            self.assertIn('resume-source-or-population-mismatch',bad.stderr)
            source_path.write_bytes(original_source); trace.write_bytes(original_trace+b'\n')
            bad = invoke('--resume')
            self.assertEqual(bad.returncode,3,bad.stdout+bad.stderr)
            self.assertIn('resume-source-or-population-mismatch',bad.stderr)

    def test_repository_entrypoint_help(self):
        done = subprocess.run([sys.executable,'-B',str(DRIVER),'--help'], cwd=ROOT, capture_output=True,text=True)
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertIn('--population',done.stdout)

    def test_existing_output_refuses_without_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'existing'; out.mkdir()
            (out/'marker').write_text('keep')
            done = self.invoke('--out',str(out),'--population','selected','--stop-after-candidates','1')
            self.assertNotEqual(done.returncode,0)
            self.assertEqual(sorted(p.name for p in out.iterdir()),['marker'])

    def test_candidate_exception_has_a_complete_transcript(self):
        from test_shift_fibres import generated
        from zal_notation.core import canonical
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); traces = root/'traces'; card = traces/'h9'; card.mkdir(parents=True)
            doc = generated(card); doc['id'] = ''
            row = dict(ordinal=1,status='Refuted',shift_text=canonical(doc),target_text=(card/'target.json').read_text())
            (card/'candidates.jsonl').write_text(json.dumps(row)+'\n')
            out = root/'out'
            done = subprocess.run([sys.executable,'-B',str(DRIVER),'--out',str(out),'--population','all',
                '--traces',str(traces),'--cards','h9','--budget-work',str(ALLOWANCE)],cwd=ROOT,
                capture_output=True,text=True,env=os.environ.copy())
            self.assertEqual(done.returncode,3)
            transcripts = list((out/'h9').glob('exception-*.txt'))
            self.assertTrue(transcripts)
            text = transcripts[0].read_text()
            for expected in ('command:', 'cwd:', 'Traceback', 'shift identity'):
                self.assertIn(expected,text)

    def invoke(self, *args):
        return subprocess.run([sys.executable,'-B',str(DRIVER),*args,
            '--traces',str(self.traces),'--baseline',str(self.baseline),'--cards','h9',
            '--budget-work',str(ALLOWANCE)], cwd=ROOT, capture_output=True, text=True,
            env=os.environ.copy())

    def test_documented_selected_command_runs_h9_and_refuses_existing_output(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'selected'
            done = self.invoke('--out',str(out),'--population','selected')
            self.assertEqual(done.returncode,0,done.stdout+done.stderr)
            summary = json.loads((out/'summary.json').read_text())['cards'][0]
            self.assertEqual(summary['ordinals'], [2])
            self.assertEqual(summary['selected_completed'], 1)
            self.assertEqual(summary['full_judge_refuted_hits'],sum(summary['hits'].values()))
            refused = self.invoke('--out',str(out),'--population','selected')
            self.assertNotEqual(refused.returncode,0)
            self.assertIn('FileExistsError',refused.stderr)

    def test_documented_population_command_resumes_h9_at_candidate_boundaries(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'population'
            first = self.invoke('--out',str(out),'--population','all','--stop-after-candidates','1')
            self.assertEqual(first.returncode,0,first.stdout+first.stderr)
            self.assertTrue((out/'checkpoint.json').exists())
            before = list((out/'h9/rounds').glob('*.json'))
            self.assertEqual(len(before),1)
            prefix = before[0].read_bytes()
            resumed = self.invoke('--resume',str(out),'--population','all')
            self.assertEqual(resumed.returncode,0,resumed.stdout+resumed.stderr)
            self.assertEqual(before[0].read_bytes(),prefix)
            summary = json.loads((out/'summary.json').read_text())['cards'][0]
            self.assertEqual(summary['ordinals'], [1, 2])
            self.assertEqual(summary['selected_completed'], 2)
            self.assertTrue(summary['complete'])


class MachineAffinity(unittest.TestCase):
    def check(self, affinity, setting):
        from unittest.mock import patch
        from shift_witness_qa import ADDRESS_SPACE_BYTES, MIN_FREE_BYTES, NICE, check_machine

        env = {} if setting is None else {"ZAL_QA_CPU": setting}
        with (
            patch.dict(os.environ, env, clear=True),
            patch("os.sched_getaffinity", return_value=affinity),
            patch("os.nice", return_value=NICE),
            patch("resource.getrlimit", return_value=(ADDRESS_SPACE_BYTES, ADDRESS_SPACE_BYTES)),
            patch("os.statvfs", return_value=os.statvfs_result(
                (1, 1, 1, 1, MIN_FREE_BYTES, 1, 1, 1, 0, 1))),
        ):
            check_machine()

    def test_default_accepts_the_process_single_cpu_affinity(self):
        self.check({25}, None)

    def test_explicit_cpu_must_match_the_process_affinity(self):
        self.check({25}, "25")
        with self.assertRaisesRegex(RuntimeError, "wrong CPU affinity"):
            self.check({25}, "26")

    def test_missing_or_invalid_cpu_assignment_refuses(self):
        for affinity, setting in [(set(), None), ({25, 26}, None), ({25}, "bad"), ({25}, "-1")]:
            with self.subTest(affinity=affinity, setting=setting):
                with self.assertRaisesRegex(RuntimeError, "CPU affinity|ZAL_QA_CPU"):
                    self.check(affinity, setting)
