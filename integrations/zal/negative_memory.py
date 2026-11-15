"""Scoped append-only negative bookkeeping. Retrieval never judges or prunes.

The loop transcript is the source for judge-derived records. The side journal
is recoverable after an interrupted append by synchronizing that transcript.
The same user's advisory workspace lock serializes writers; this is not an
authentication boundary against that user replacing both files.
"""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re

from behavior import Refusal

KINDS = frozenset({'soft', 'failure', 'counterexample', 'impossibility'})
STATES = frozenset({'active', 'superseded', 'reopened', 'resolved'})
TRIGGERS = frozenset({'law-accepted', 'symmetry-accepted', 'lens-checked',
                      'profile-extended', 'facility-added', 'model-edited'})
FIELDS = frozenset({'attempted', 'failure_reason', 'scope', 'assumptions', 'reported_witness',
                    'proposed_generalization', 'alternative_representation', 'revisit_when'})


def need(condition, message):
    if not condition: raise Refusal('negative-memory: ' + message)


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('ascii')).hexdigest()


def limits():
    # The existing workspace transport/event caps bound this companion journal.
    from loop_workspace import MAX_BYTES, MAX_EVENTS
    return MAX_BYTES, MAX_EVENTS


def soft_payload(value):
    need(type(value) is dict and set(value) == FIELDS, 'soft record needs the eight shared fields')
    for field in ('attempted', 'failure_reason', 'proposed_generalization', 'alternative_representation'):
        need(type(value[field]) is str, 'soft text required: ' + field)
    need(bool(value['attempted'].strip()) and bool(value['failure_reason'].strip()), 'attempt and failure reason required')
    need(type(value['scope']) in (str, dict), 'scope must be text or an object')
    need(type(value['assumptions']) is list and all(type(x) is str for x in value['assumptions']), 'assumptions must be text array')
    need(type(value['revisit_when']) is list and value['revisit_when'], 'typed revisit triggers required')
    for trigger in value['revisit_when']:
        need(type(trigger) is dict and set(trigger) == {'kind', 'match'} and
             trigger['kind'] in TRIGGERS and type(trigger['match']) is dict, 'unknown or malformed trigger')
    canonical(value)
    return deepcopy(value)


def parse_act(line, english):
    import loop_language as Z
    prefix, suffix = ('Soft negative ', '.') if english else ('soft ', ';')
    need(line.startswith(prefix) and line.endswith(suffix), 'soft statement surface')
    match = re.fullmatch(rf'{re.escape(prefix)}({Z.ID}): (.*){re.escape(suffix)}', line)
    need(match is not None, 'soft statement shape')
    try:
        from zal_notation.core import loads
        payload = soft_payload(loads(match[2]))
    except (ValueError, TypeError) as error:
        raise Refusal('negative-memory: invalid soft payload: ' + str(error)) from error
    # Canonical text keeps Act's retained payload immutable.
    return Z.act('soft', match[1], payload=canonical(payload))


def render_act(act, english):
    payload = canonical(soft_payload(json.loads(act.get('payload'))))
    return f'Soft negative {act.id}: {payload}.' if english else f'soft {act.id}: {payload};'


def _python_identity():
    here = Path(__file__).resolve().parent
    sources = ('negative_memory.py', 'loop_workspace.py', 'loop_language.py', 'loop_judges.py',
               'loop_doors.py', 'loop_versions.py', 'loop_learn.py')
    return digest({name: hashlib.sha256((here / name).read_bytes()).hexdigest() for name in sources})


_PROCESS_IDENTITY = _python_identity()


@lru_cache(maxsize=None)
def _binary_digest(path, signature):
    # Cache only exact stat identities; the shell invokes the named binary afresh.
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def context(state):
    need(_python_identity() == _PROCESS_IDENTITY, 'checker source changed; restart before recording')
    cli = Path(state.get('cli', ''))
    binary = None
    if cli.is_file():
        stat = cli.stat()
        binary = _binary_digest(str(cli), (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
    subject = state['subject']
    return {'problem': {'kind': 'loop-subject', 'id': subject['tag'], 'version_sha256': subject['revision']},
            'semantics': {'checker_identity': {'python_sha256': _PROCESS_IDENTITY, 'native_sha256': binary},
                          'profile': state['profile'],
                          'bounds': {'input_ranges': subject.get('ranges', []),
                                     'output_domains': subject.get('output_domains', [])}},
            'candidate_scope': {'language': state['profile'], 'scope_sha256': digest(subject)}}


def applicability(record, current):
    """NM1 metadata only. Even a matching hard record requires NM2 replay."""
    reason = None
    if record['problem'] != current['problem']: reason = 'problem-version'
    elif record['candidate_scope'] != current['candidate_scope']: reason = 'candidate-scope'
    elif record['semantics'] != current['semantics']: reason = 'semantics-or-bound'
    elif record['evidence']['budget_stop']: reason = 'budget-stop'
    elif record['kind'] == 'soft': reason = 'soft-never-prunes'
    elif record['kind'] == 'failure': reason = 'failure-never-prunes'
    else: reason = 'hard-record-requires-replay'
    return {'status': 'not-applied', 'reason': reason, 'prune': False}


def _nested_budget_stop(value):
    if type(value) is dict:
        if value.get('budget_stop') is True: return True
        return any(_nested_budget_stop(v) for v in value.values())
    if type(value) is list: return any(_nested_budget_stop(v) for v in value)
    return type(value) is str and any(word in value.lower() for word in
        ('inconclusive', 'unknown', 'budget', 'timeout', 'timed-out', 'work-limit', 'not-found', 'not judged', 'time limit'))


def from_event(state, event):
    """Only typed judge replies create hard negatives; proposal text stays soft."""
    act = event['act']
    binding = event.get('negative_context')
    if binding is None: return None  # old transcripts are never retrospectively certified
    payload = None
    kind, witness, certificate = None, None, None
    detail = event.get('detail') or {}
    budget_stop = _nested_budget_stop(detail) or _nested_budget_stop(act.get('text', ''))
    if act['kind'] == 'soft' and event['author'] in {'model', 'owner'}:
        payload = soft_payload(json.loads(act['payload']))
        kind = 'soft'
        budget_stop = False
    elif event['author'] == 'judge':
        door = detail.get('door') if type(detail.get('door')) is dict else {}
        if budget_stop:
            kind = 'failure'
        elif act['kind'] == 'refuted' and type(detail.get('witness')) is dict:
            kind, witness = 'counterexample', detail['witness']
        elif act['kind'] == 'unrealizable' and door.get('status') == 'unrealizable':
            # An unrealizable sketch needs its complete-space explanation, not
            # a generalization of one failed completion.
            kind, certificate = 'impossibility', door
        elif door.get('status') == 'unrealizable' and door.get('reason') == 'complete-space-exhausted':
            kind, certificate = 'impossibility', door
        elif act['kind'] == 'exception' and type(detail.get('group')) is dict:
            kind, witness = 'counterexample', detail['group']
        elif type(detail.get('false_alarm')) is dict:
            kind, witness = 'counterexample', detail['false_alarm']
        elif type(detail.get('lemma')) is dict:
            inv = detail['lemma']
            witness = inv.get('counterexample_to_induction') or inv.get('counterexample') or inv.get('genesis')
            if inv.get('verdict') in {'false', 'non-inductive', 'not-inductive'} and witness is not None: kind = 'counterexample'
    if kind is None: return None
    if kind in {'counterexample', 'impossibility'} and binding['semantics']['checker_identity']['native_sha256'] is None:
        # Test doubles or absent native binaries do not carry a native identity.
        kind = 'failure'
    request = next((e for e in state['events'] if e['seq'] == event.get('reply_to')), event)
    request_acts = [request['act']]
    if request['act']['kind'] in {'program', 'family'}:
        preceding = [e for e in state['events'] if e['seq'] < request['seq']]
        for earlier in reversed(preceding):
            if earlier['author'] != request['author'] or earlier['act']['id'] != request['act']['id'] or earlier['act']['kind'] != request['act']['kind']: break
            request_acts.insert(0, earlier['act'])
    subject = {'candidate_sha256': digest(request_acts), 'candidate_id': act['id']}
    record = {'schema': 'zal/negative/1', 'type': 'record', 'id': 'n-' + event['hash'], 'kind': kind,
              **deepcopy(binding), 'subject': subject,
              'evidence': {'tool': 'zal-loop-workspace', 'command': ['zal_loop_submit'],
                           'verdict': act['kind'], 'witness': witness, 'certificate': certificate,
                           'certificate_sha256': digest(certificate) if certificate is not None else None,
                           'budget_stop': budget_stop, 'reply': deepcopy(event)},
              'attempted': payload['attempted'] if payload else request['symbolic'],
              'failure_reason': payload['failure_reason'] if payload else event['symbolic'],
              'scope': {'problem': binding['problem'], 'semantics': binding['semantics'],
                        'candidate_scope': binding['candidate_scope'], 'exact_candidate': subject['candidate_sha256'],
                        'declaration': payload['scope'] if payload else 'exact submitted candidate only'},
              'assumptions': payload['assumptions'] if payload else [],
              'reported_witness': payload['reported_witness'] if payload else witness,
              'proposed_generalization': payload['proposed_generalization'] if payload else '',
              'alternative_representation': payload['alternative_representation'] if payload else '',
              'revisit_when': payload['revisit_when'] if payload else [],
              'source_event': event['hash']}
    return record


class Store:
    def __init__(self, path): self.path = Path(path)

    def read(self):
        maximum, count = limits()
        need(not any(p.is_symlink() for p in (self.path, *self.path.parents)), 'ordinary journal path required')
        if not self.path.exists(): return []
        need(self.path.is_file() and self.path.stat().st_size <= maximum, 'journal exceeds byte allowance')
        data = self.path.read_bytes()
        need(len(data) <= maximum and (not data or data.endswith(b'\n')), 'incomplete journal append')
        lines = data.splitlines()
        need(len(lines) <= count, 'journal exceeds event allowance')
        rows, previous = [], None
        for n, line in enumerate(lines, 1):
            try: row = json.loads(line)
            except ValueError as error: raise Refusal('negative-memory: invalid journal JSON') from error
            need(type(row) is dict, 'journal row must be an object')
            body = {k: v for k, v in row.items() if k != 'hash'}
            need(type(row.get('seq')) is int and row.get('seq') == n and row.get('prev') == previous and row.get('hash') == digest(body), 'broken journal chain')
            need(row.get('type') in {'record', 'status', 'event'}, 'unknown journal row type')
            if row['type'] == 'record':
                need(row.get('schema') == 'zal/negative/1' and row.get('kind') in KINDS and FIELDS <= set(row), 'invalid negative record')
                need(not (row['kind'] in {'counterexample', 'impossibility'} and row['evidence']['budget_stop']), 'budget stop cannot be hard')
            elif row['type'] == 'status':
                need(row.get('schema') == 'zal/negative-status/1' and row.get('to') in STATES, 'invalid status')
            else:
                need(row.get('schema') == 'zal/negative-event/1', 'invalid event')
            previous = row['hash']
            rows.append(row)
        view(rows)  # reject duplicate records or statuses without a record
        return rows

    def prepare(self, entries):
        old = self.read()
        rows, previous = [], old[-1]['hash'] if old else None
        for entry in entries:
            row = {**deepcopy(entry), 'seq': len(old) + len(rows) + 1, 'prev': previous}
            row['hash'] = digest(row)
            rows.append(row)
            previous = row['hash']
        maximum, count = limits()
        data = ''.join(canonical(r) + '\n' for r in rows).encode('ascii')
        old_size = self.path.stat().st_size if self.path.exists() else 0
        need(len(old) + len(rows) <= count and old_size + len(data) <= maximum, 'journal allowance exhausted')
        view(old + rows)
        return old, rows, data

    def append(self, entries):
        old, rows, data = self.prepare(entries)
        if data:
            # Caller holds the workspace lock; O_NOFOLLOW also protects the last
            # path component. fsync makes completed appends durable.
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, 'ab') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        return rows


def view(rows):
    records = {}
    for row in rows:
        if row['type'] == 'record':
            need(row['id'] not in records, 'duplicate record')
            records[row['id']] = {**deepcopy(row), 'status': 'active'}
        elif row['type'] == 'status':
            need(row['id'] in records and row['to'] in STATES, 'status without a record')
            records[row['id']].update(status=row['to'], status_reason=row['reason'])
    return list(records.values())


def journal(workspace): return Store(workspace.path.with_name(workspace.path.name + '.negatives.jsonl'))


def additions(workspace, state):
    store = journal(workspace)
    rows = store.read()
    events = {e['hash']: e for e in state['events']}
    known = set()
    for row in rows:
        if row['type'] != 'record': continue
        need(row['source_event'] in events, 'record has no matching committed workspace event')
        expected = from_event(state, events[row['source_event']])
        actual = {k: v for k, v in row.items() if k not in {'seq', 'prev', 'hash'}}
        need(actual == expected, 'record differs from its judge reply or soft proposal')
        known.add(row['source_event'])
    entries = []
    for event in state['events']:
        if event['hash'] not in known:
            record = from_event(state, event)
            if record is not None: entries.append(record)
    current_problem = context(state)['problem']
    for record in view(rows + entries):
        if record['kind'] in {'counterexample', 'impossibility'} and record['problem'] != current_problem and record['status'] != 'superseded':
            entries.append({'schema': 'zal/negative-status/1', 'type': 'status', 'id': record['id'],
                            'to': 'superseded', 'reason': 'problem-version changed'})
    store.prepare(entries)  # all bounds checked before the workspace is replaced
    return entries


def records(workspace, state, *, kind=None, active=False):
    need(kind is None or kind in KINDS, 'unknown kind')
    pending = additions(workspace, state)
    # A read can recover the view after a workspace commit whose append was
    # interrupted, without changing either file or inventing a checker result.
    rows = journal(workspace).read() + pending
    current = context(state)
    result = []
    for record in view(rows):
        applied = applicability(record, current)
        if applied['reason'] == 'problem-version': record['status'] = 'superseded'
        record['application'] = applied
        if (kind is None or record['kind'] == kind) and (not active or record['status'] in {'active', 'reopened'}):
            result.append(record)
    return {'records': result, 'pruned_by_hard': [], 'budget_stops_never_prune': True, 'authority': 'none'}


def export_nm(record):
    """Copy to the shared helper's current fields. Never certify on export."""
    out = {key: deepcopy(record[key]) for key in FIELDS}
    out.update(kind=record['kind'], problem=record['problem']['id'] + '@' + record['problem']['version_sha256'],
               candidate=record['subject']['candidate_sha256'],
               verdict={'tool': record['evidence']['tool'], 'command': record['evidence']['command'],
                        'quote': record['evidence']['verdict']},
               witness=record['evidence']['witness'], certificate=record['evidence']['certificate'],
               idea=record['attempted'], representation=record['alternative_representation'] or str(record['scope']['declaration']),
               blocking=record['failure_reason'], revisit_triggers=record['revisit_when'],
               budget_stop=record['evidence']['budget_stop'])
    return out
