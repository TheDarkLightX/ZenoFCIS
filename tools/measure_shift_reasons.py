#!/usr/bin/env python3
"""Serial trace replay through production ZAL; no alternate reason decisions.

--population selected uses exactly the retained main-table ordinals. --population
all is for the lead's later per-card full population. New output paths must not
exist; explicit --resume continues only committed candidate boundaries.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager, ExitStack
from copy import deepcopy
import functools
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import traceback
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RUN_OUTPUT = None
ZAL = ROOT / 'integrations/zal'
sys.path.insert(0, str(ZAL))
import shift_check as judge
import shift_reason_check as checker
import shift_reason_spec as spec
import shift_reason_store as store
import shift_reasons
import shift_repair
from shift_witness_qa import check_machine
from zal_notation.core import digest


def file_sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, value):
    """Commit a complete candidate row atomically; preserve any prior row."""
    temporary = path.with_suffix('.pending')
    with temporary.open('w') as stream:
        json.dump(value, stream, sort_keys=True); stream.write('\n')
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)


class Stages:
    """Exclusive wall time in named production calls; nested time counted once."""
    def __init__(self):
        self.seconds = Counter()
        self.stack = []

    @contextmanager
    def stage(self, name):
        if any(frame[0].startswith('audit_') for frame in self.stack) and not name.startswith('audit_'):
            name = 'audit_' + name
        start = time.monotonic()
        frame = [name, 0.0]; self.stack.append(frame)
        try:
            yield
        finally:
            elapsed = time.monotonic() - start
            self.stack.pop()
            self.seconds[name] += elapsed - frame[1]
            if self.stack:
                self.stack[-1][1] += elapsed

    def wrap(self, function, name):
        @functools.wraps(function)
        def measured(*args, **kwargs):
            with self.stage(name):
                return function(*args, **kwargs)
        return measured

    @contextmanager
    def production(self):
        original_validator = checker.new_validator
        def validator(**kwargs):
            checked = original_validator(**kwargs)
            @functools.wraps(checked)
            def one(row):
                return many([row])[0]
            many = self.wrap(checked.many, 'admission')
            one.many = many
            # Diagnostic counters originate in the production checker.
            one.work = lambda: checked.work()
            return one
        with ExitStack() as stack:
            stack.enter_context(patch.object(checker, 'new_validator', validator))
            stack.enter_context(patch.object(shift_reasons, 'build', self.wrap(shift_reasons.build, 'reason_production')))
            for module in (shift_repair, store):
                stack.enter_context(patch.object(module, 'exchange_text', self.wrap(module.exchange_text, 'serialization')))
            yield


def packet(result, stages, *, audit=False):
    try:
        with stages.stage('audit_serialization' if audit else 'serialization'):
            result_bytes = len(shift_repair.exchange_text(result).encode())
            evidence_bytes = len(shift_repair.exchange_text(result['evidence_card']).encode())
        return dict(result_bytes=result_bytes, evidence_bytes=evidence_bytes, total_bytes=result_bytes+evidence_bytes)
    except ValueError as error:
        return {'refusal': str(error)}


def baseline_rows(baseline, traces):
    summaries = json.loads((baseline / 'selected-summary.json').read_text())
    pins = defaultdict(dict)
    for path in sorted(baseline.glob('final-*/summary.json')):
        for summary in json.loads(path.read_text()):
            for field in ('trace_sha256', 'source_sha256'):
                if field in summary:
                    prior = pins[summary['card']].get(field, summary[field])
                    if prior != summary[field]:
                        raise ValueError('conflicting-baseline-manifest: '+summary['card'])
                    pins[summary['card']][field] = summary[field]
    selected, rows, verification = {}, {}, []
    by_run = defaultdict(set)
    for summary in summaries:
        card = summary['card']; selected[card] = summary['ordinals']
        for filename, field in (('candidates.jsonl', 'trace_sha256'), ('source.json', 'source_sha256')):
            actual = file_sha(traces / card / filename)
            if actual != summary.get(field, pins[card].get(field)):
                raise ValueError('baseline-trace-digest-mismatch: ' + card + '/' + filename)
            verification.append(dict(card=card, file=filename, sha256=actual, matches=True))
        by_run[summary['run']].add(card)
    for run, cards in by_run.items():
        for line in (baseline / run / 'rows.jsonl').open():
            row = json.loads(line); key = (row['card'], row['ordinal'])
            if row['card'] in cards and row['ordinal'] in selected[row['card']]:
                if key in rows:
                    raise ValueError('duplicate baseline candidate')
                rows[key] = row
    if len(rows) != sum(map(len, selected.values())):
        raise ValueError('baseline-selected-rows-incomplete')
    return selected, rows, verification


def aggregate(work):
    rows = [json.loads(p.read_text()) for p in sorted((work / 'rounds').glob('*.json'))]
    seconds, work_counts, kinds, emitted, admitted, feedback, miss_feedback = (Counter() for _ in range(7))
    for row in rows:
        seconds.update(row['stage_seconds'])
        work_counts.update(row['work'])
        emitted.update(row['emitted']); admitted.update(row['admitted'])
        if row['hit']:
            kinds[row['hit']['kind']] += 1
        for mode, value in row['feedback'].items():
            if 'total_bytes' in value:
                feedback[mode] += value['total_bytes']
                if not row['hit']:
                    miss_feedback[mode] += value['total_bytes']
    return dict(card=work.name, selected_completed=len(rows), hits=dict(kinds),
                full_judge_refuted_hits=sum(bool(r['hit']) and r['full_judge_verdict']=='Refuted' for r in rows),
                misses=sum(not r['hit'] for r in rows), emitted=dict(emitted), admitted=dict(admitted),
                stage_seconds=dict(seconds), work=dict(work_counts), feedback_bytes=dict(feedback),
                miss_feedback_bytes=dict(miss_feedback), elapsed_seconds=sum(r['elapsed_seconds'] for r in rows),
                ordinals=[r['ordinal'] for r in rows])


def main(argv=None):
    global RUN_OUTPUT
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--out', type=Path); target.add_argument('--resume', type=Path)
    parser.add_argument('--traces', type=Path, required=True)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--population', choices=('selected', 'all'), required=True)
    parser.add_argument('--cards', nargs='+')
    parser.add_argument('--budget-work', type=int, required=True)
    parser.add_argument('--stop-after-candidates', type=int,
                        help='Caller-selected checkpoint allowance; no verdict or population claim beyond it')
    args = parser.parse_args(argv)
    if args.budget_work <= 0 or args.stop_after_candidates is not None and args.stop_after_candidates <= 0:
        parser.error('positive work and checkpoint allowances required')
    if args.population == 'selected' and args.baseline is None:
        parser.error('--baseline is required for selected ordinals')
    check_machine()
    out = args.out or args.resume
    if args.out:
        out.mkdir(parents=True, exist_ok=False)
    elif not (out / 'manifest.json').is_file():
        raise ValueError('resume-manifest-required')
    RUN_OUTPUT = out
    start = time.monotonic()
    build = judge.identity(witness_mode='reasons')
    selected, before, verified = baseline_rows(args.baseline, args.traces) if args.baseline else ({}, {}, [])
    available = sorted(p.name for p in args.traces.iterdir() if p.is_dir())
    cards = args.cards or available
    if not set(cards) <= set(available):
        raise ValueError('unknown-trace-card')
    trace_pins = {card: {filename:file_sha(args.traces/card/filename)
                        for filename in ('source.json','candidates.jsonl')} for card in cards}
    settings = dict(judge_build=build, population=args.population, cards=cards, budget_work=args.budget_work,
                    traces=str(args.traces.resolve()), baseline=str(args.baseline.resolve()) if args.baseline else None,
                    learning_policy='Only miss reports are learned; hits are audited and add no knowledge',
                    verification=verified, trace_pins=trace_pins, script_sha256=file_sha(Path(__file__)))
    if args.resume:
        old = json.loads((out / 'manifest.json').read_text())
        if old['settings'] != settings:
            raise ValueError('resume-source-or-population-mismatch')
    else:
        write_json(out / 'manifest.json', dict(settings=settings, command=sys.argv, cwd=os.getcwd(),
                                              affinity=sorted(os.sched_getaffinity(0)), pid=os.getpid()))
    setup_seconds = time.monotonic() - start
    progressed = 0
    summaries = []
    for card in cards:
        check_machine()
        work = out / card; work.mkdir(exist_ok=True)
        (work / 'rounds').mkdir(exist_ok=True)
        source = args.traces / card
        (work / 'source.json').write_bytes((source / 'source.json').read_bytes())
        traces = []
        for line in (source / 'candidates.jsonl').open():
            row = json.loads(line)
            if row['status'] == 'Refuted' and (args.population == 'all' or row['ordinal'] in selected[card]):
                traces.append(row)
        if any(file_sha(source/filename) != pin for filename,pin in trace_pins[card].items()):
            raise ValueError('trace-or-source-changed-during-replay: '+card)
        traces.sort(key=lambda r:r['ordinal'])
        committed = [json.loads(p.read_text()) for p in sorted((work / 'rounds').glob('*.json'))]
        if [r['ordinal'] for r in committed] != [r['ordinal'] for r in traces[:len(committed)]]:
            raise ValueError('resume-not-a-prefix')
        store_path = work / 'reasons.jsonl'
        # A process can stop after a store append but before committing its row.
        # Copy only the last committed prefix to a new file. Never truncate history.
        committed_bytes = committed[-1]['store_bytes'] if committed else 0
        if committed:
            store_path = Path(committed[-1]['store_path'])
        if store_path.exists() and store_path.stat().st_size != committed_bytes:
            new_path = work / ('recovery-' + str(len(list(work.glob('recovery-*.jsonl')))) + '.jsonl')
            with store_path.open('rb') as stream:
                prefix = stream.read(committed_bytes)
            with new_path.open('xb') as stream:
                stream.write(prefix); stream.flush(); os.fsync(stream.fileno())
            store_path = new_path
        stages = Stages()
        with stages.production(), stages.stage('store_open'):
            session = store.Session(store_path, budget_work=args.budget_work)
        opening = dict(stages.seconds); stages.seconds.clear()
        cache, seen = {}, set()
        for old_row in committed:
            seen.update(old_row['learned_facts'])
        # Warm only completed earlier endpoints via the production interpreter.
        if committed:
            with stages.stage('resume_preparation'):
                for trace in traces[:len(committed)]:
                    meter = __import__('finite_program').Work(args.budget_work)
                    (work / 'target.json').write_text(trace['target_text'])
                    doc = json.loads(trace['shift_text'])
                    verified_endpoints = judge.verify_endpoints(doc, work)
                    for side in ('source', 'target'):
                        judge.statement(doc[side], work, meter, verified_endpoints[side], cache)
        for trace in traces[len(committed):]:
            candidate_start = time.monotonic()
            ordinal = trace['ordinal']
            try:
                check_machine()
                (work / 'target.json').write_text(trace['target_text'])
                doc = json.loads(trace['shift_text'])
                if before and (card, ordinal) in before and before[(card, ordinal)]['candidate_sha256'] != digest(doc):
                    raise ValueError('baseline-candidate-digest-mismatch')
                prior = dict(cache)
                with stages.production():
                    admission_before = session._check.work()
                    with stages.stage('prefilter'):
                        hit = session.prefilter(doc, base=work, budget_work=args.budget_work, enabled=True)
                    prefilter_work = session.last_prefilter_work
                    twin = []
                    with stages.stage('audit_full_judge' if hit else 'full_judge'):
                        result = judge.check(doc, base=work, budget_work=args.budget_work, _cache=cache,
                                             witness_mode='first' if hit else 'reasons', _twin=twin)
                    first = result if hit else twin[0]
                    if hit and first['status'] != 'Refuted':
                        write_json(work / 'DISAGREEMENT.json', dict(ordinal=ordinal, hit=hit, full=first))
                        raise RuntimeError('PRE-FILTER/FULL-JUDGE DISAGREEMENT')
                    if first['status'] != trace['status']:
                        raise RuntimeError('TRACE VERDICT DISAGREEMENT')
                    detail = result['evidence_card']['evidence']
                    feedback_report = detail.get('reason_report', {}) if not hit else {}
                    emitted = spec.expand_report(feedback_report)
                    novel = []
                    learned = []
                    for reason in emitted:
                        key = digest([reason['kind'], reason['scope'], reason['certificate'],
                                      reason['candidate_sha256'] if reason['kind'] in {'K1','K4'} else None])
                        if key not in seen:
                            seen.add(key); learned.append(key); novel.append(reason)
                    with stages.stage('store_update'):
                        if novel:
                            session.admit_many(novel)
                    feedback = {'first': packet(first, stages, audit=True)}
                    if hit:
                        with stages.stage('serialization'):
                            feedback['reasons'] = {'total_bytes':len(shift_repair.exchange_text(hit).encode()), 'source':'stored-reason'}
                    else:
                        feedback['reasons'] = {**packet(result, stages), 'source':'reasons-mode'}
                    for mode in ('repair', 'fibres'):
                        with stages.stage('audit_' + mode):
                            alternative = judge.check(doc, base=work, budget_work=args.budget_work,
                                witness_mode=mode, _cache=dict(prior), **({'witnesses':1} if mode=='repair' else {}))
                            if alternative['status'] != first['status']:
                                raise RuntimeError('MODE VERDICT DISAGREEMENT')
                            if alternative['evidence_card']['evidence']['coverage']['work'] != first['evidence_card']['evidence']['coverage']['work']:
                                raise RuntimeError('MODE VERIFICATION WORK DISAGREEMENT')
                        feedback[mode] = packet(alternative, stages, audit=True)
                coverage = first['evidence_card']['evidence']['coverage']
                reason_work = detail['coverage'].get('witness_work', 0) if not hit else 0
                admission_work = session._check.work() - admission_before
                row = dict(card=card, ordinal=ordinal, candidate_sha256=digest(doc), full_judge_verdict=first['status'],
                    full_judge_evidence=first['evidence_card'] if hit else None, hit=hit,
                    work=dict(judge_baseline=coverage['work'], gross_bypassed=coverage['work'] if hit else 0,
                              prefilter=prefilter_work, reason_reporting=reason_work, store_admission=admission_work,
                              net_bypassed=(coverage['work'] if hit else 0)-prefilter_work-reason_work-admission_work),
                    emitted=dict(Counter(r['kind'] for r in emitted)), admitted=dict(Counter(r['kind'] for r in novel)),
                    learned_facts=learned, feedback=feedback, report_completed=feedback_report.get('completed'),
                    report_reason=feedback_report.get('reason'), stage_seconds=dict(stages.seconds),
                    store_path=str(store_path.resolve()), store_bytes=store_path.stat().st_size if store_path.exists() else 0,
                    elapsed_seconds=time.monotonic()-candidate_start)
                if not committed:
                    row['stage_seconds'].update(opening)
                filename = str(ordinal).zfill(len(str(traces[-1]['ordinal']))) + '.json'
                write_json(work / 'rounds' / filename, row)
                committed.append(row); progressed += 1
                stages.seconds.clear()
                print(json.dumps(dict(card=card, ordinal=ordinal, hit=hit['kind'] if hit else None,
                                      elapsed_seconds=row['elapsed_seconds'], stage_seconds=row['stage_seconds'])), flush=True)
                if args.stop_after_candidates is not None and progressed >= args.stop_after_candidates:
                    write_json(out / 'checkpoint.json', dict(card=card, ordinal=ordinal, completed_this_invocation=progressed,
                                                            command=sys.argv, elapsed_seconds=time.monotonic()-start))
                    return 0
            except BaseException:
                path = work / ('exception-' + str(ordinal) + '-' + str(time.time_ns()) + '.txt')
                path.write_text('command: '+repr(sys.argv)+'\ncwd: '+os.getcwd()+'\n'+traceback.format_exc())
                raise
        summary = aggregate(work)
        summary['selected_total'] = len(traces)
        summary['complete'] = len(committed) == len(traces)
        summary['active_records'] = len(session.view()['records'])
        summary['store_open_seconds'] = opening
        write_json(work / 'summary.json', summary); summaries.append(summary)
        print(json.dumps(dict(card=card, complete=True, rounds=len(committed))), flush=True)
    write_json(out / 'summary.json', dict(complete=True, cards=summaries, setup_seconds=setup_seconds,
                                         elapsed_seconds=time.monotonic()-start))
    return 0


if __name__ == '__main__':
    def interrupted(signum, frame):
        raise InterruptedError('signal '+str(signum))
    signal.signal(signal.SIGTERM, interrupted)
    try:
        raise SystemExit(main())
    except Exception:
        if RUN_OUTPUT is not None:
            (RUN_OUTPUT / ('exception-run-' + str(time.time_ns()) + '.txt')).write_text(
                'command: '+repr(sys.argv)+'\ncwd: '+os.getcwd()+'\n'+traceback.format_exc())
        traceback.print_exc()
        raise SystemExit(3)
