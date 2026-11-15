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
import json_numbers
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
               'loop_doors.py', 'loop_versions.py', 'loop_learn.py', 'json_numbers.py', 'zal_notation/core.py')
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
                                     'output_domains': subject.get('output_domains', []),
                                     'original_sha256':subject.get('original_sha256'),
                                     'native_profile':'checked-i128-v1'}},
            'candidate_scope': {'language': state['profile'], 'scope_sha256': digest(subject)}}


def applicability(record, current):
    """NM1 metadata only. Even a matching hard record requires NM2 replay."""
    reason = None
    if record.get('_origin_issue'): reason = record['_origin_issue']
    elif canonical(record['problem']) != canonical(current['problem']): reason = 'problem-version'
    elif canonical(record['candidate_scope']) != canonical(current['candidate_scope']): reason = 'candidate-scope'
    elif canonical(record['semantics']) != canonical(current['semantics']): reason = 'semantics-or-bound'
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
    if set(detail) in ({'negative_precheck'},{'negative_import'}): return None  # audit metadata is not a judge verdict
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
            def unique(items):
                result = {}
                for key,value in items:
                    need(key not in result, 'duplicate journal key: ' + key)
                    result[key] = value
                return result
            try: row = json.loads(line, object_pairs_hook=unique, **json_numbers.hooks(json_numbers.raising(Refusal, 'negative-memory: ')))
            except ValueError as error: raise Refusal('negative-memory: invalid journal JSON: ' + str(error)) from error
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
            for field in ('after_sequence', 'trigger', 'retry', 'failure_reason'):
                if field in row: records[row['id']][field] = deepcopy(row[field])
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
    entries.extend(lifecycle_entries(rows + entries, state))
    store.prepare(entries)  # all bounds checked before the workspace is replaced
    return entries


def records(workspace, state, *, kind=None, active=False, _include_imports=True):
    need(kind is None or kind in KINDS, 'unknown kind')
    pending = additions(workspace, state)
    # A read can recover the view after a workspace commit whose append was
    # interrupted, without changing either file or inventing a checker result.
    rows = journal(workspace).read() + pending
    current = context(state)
    result = []
    available = view(rows)
    if _include_imports: available.extend(imported_records(workspace, state))
    for record in available:
        applied = applicability(record, current)
        if applied['reason'] == 'problem-version' and record['kind'] in {'counterexample', 'impossibility'}: record['status'] = 'superseded'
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


def facilities():
    from mcp import TOOLS
    from zal_notation.lenses import SPECS
    from symmetry2 import DECLARATION_KINDS
    from extended_review import REVIEW_KINDS
    return sorted({'tool:' + t['name'] for t in TOOLS} | {'lens:' + name for name in SPECS}
                  | {'symmetry:' + name for name in DECLARATION_KINDS}
                  | {'review-kind:' + name for name in REVIEW_KINDS})


def _status(record, to, reason, **extra):
    return {'schema': 'zal/negative-status/1', 'type': 'status', 'id': record['id'],
            'to': to, 'reason': reason, **extra}


def trigger_event(state, kind, detail, *, origin, source_event=None, before=None):
    need(kind in TRIGGERS and type(detail) is dict, 'typed event and object detail required')
    canonical(detail)
    return {'schema': 'zal/negative-event/1', 'type': 'event', 'kind': kind,
            'problem': deepcopy(state['subject'] and context(state)['problem']),
            'problem_before': deepcopy(before), 'detail': deepcopy(detail), 'origin': origin,
            'after_sequence': len(state['events']), 'source_event': source_event}


def reopen_entries(rows, event):
    entries = []
    for record in view(rows):
        if record['kind'] != 'soft' or record['status'] != 'active': continue
        if event.get('source_event') and record['evidence']['reply']['seq'] >= event['after_sequence']: continue
        # The store belongs to one workspace. A new revision of the same object
        # may recall an old idea, but an event on a different subject may not.
        if record['problem'] != event['problem'] and not (
                event['kind'] == 'model-edited' and record['problem'] == event.get('problem_before')):
            continue
        for trigger in record['revisit_when']:
            if trigger['kind'] == event['kind'] and all(event['detail'].get(k) == v for k, v in trigger['match'].items()):
                entries.append(_status(record, 'reopened', 'trigger: ' + event['kind'],
                                       trigger=deepcopy(event), after_sequence=event['after_sequence']))
                break
    return entries


def _retry_verdict(event):
    act, detail = event['act'], event.get('detail') or {}
    if _nested_budget_stop(detail) or _nested_budget_stop(act.get('text', '')): return 'Unknown'
    if act['kind'] in {'accepted', 'exact', 'holds'}: return 'Found'
    door = detail.get('door')
    if type(door) is dict and door.get('status') == 'completed' and door.get('selection') == 'duplicate':
        check = door.get('check') or {}
        if check.get('verdict') == 'equivalent' and check.get('replay') == 'matched': return 'Found'
    if act['kind'] in {'refuted', 'unrealizable', 'exception'}: return 'Refuted'
    if act['kind'] == 'same' and act.get('verdict') in {'refuted', 'false', 'wrong', 'unrealizable'}: return 'Refuted'
    if type(detail.get('lemma')) is dict:
        if detail['lemma'].get('verdict') == 'inductive': return 'Found'
        if detail['lemma'].get('verdict') in {'false', 'not-inductive', 'non-inductive'}: return 'Refuted'
    if 'false_alarm' in detail or 'already refuted' in act.get('text', ''): return 'Refuted'
    return None


def retry_entries(rows, event):
    if event['author'] != 'judge': return []
    verdict = _retry_verdict(event)
    if verdict is None: return []
    entries = []
    for record in view(rows):
        if record['kind'] != 'soft' or record['status'] != 'reopened': continue
        if record['subject']['candidate_id'] != event['act']['id'] or event['seq'] <= record.get('after_sequence', 0): continue
        binding = event.get('negative_context', {})
        expected = record.get('trigger', {}).get('problem', record['problem'])
        if expected != binding.get('problem'): continue
        to = 'resolved' if verdict == 'Found' else 'active' if verdict == 'Refuted' else 'reopened'
        entries.append(_status(record, to, 'retry: ' + verdict, reply_event=event['hash'],
                               retry={'verdict': verdict, 'event': event['hash'], 'text': event['symbolic']},
                               failure_reason=event['symbolic'] if verdict != 'Found' else record['failure_reason']))
    return entries


def environment_entries(rows, state):
    current = {'context': context(state), 'facilities': facilities()}
    snapshots = [r for r in rows if r['type'] == 'event' and r.get('kind') == 'environment']
    previous = snapshots[-1]['detail'] if snapshots else None
    if previous == current: return []
    entries = []
    if previous:
        old, new = previous['context'], current['context']
        changes = []
        if old['problem'] != new['problem']:
            changes.append(('model-edited', {'old': old['problem'], 'new': new['problem']}, old['problem']))
        if old['semantics'] != new['semantics']:
            changes.append(('profile-extended', {'old': old['semantics'], 'new': new['semantics']}, None))
        for added in sorted(set(current['facilities']) - set(previous['facilities'])):
            changes.append(('facility-added', {'facility': added}, None))
        for kind, detail, before in changes:
            event = trigger_event(state, kind, detail, origin='environment-change', before=before)
            entries.append(event)
            entries.extend(reopen_entries(rows + entries, event))
    entries.append({'schema': 'zal/negative-event/1', 'type': 'event', 'kind': 'environment', 'detail': current})
    return entries


def lifecycle_entries(rows, state):
    entries = []
    done = {r.get('source_event') for r in rows if r['type'] == 'event'}
    retried = {r.get('reply_event') for r in rows if r['type'] == 'status'}
    for source in state['events']:
        marker = (source.get('detail') or {}).get('negative_trigger')
        if source['author'] == 'judge' and marker and source['hash'] not in done:
            event = trigger_event(state, marker['kind'], marker['detail'], origin='workspace', source_event=source['hash'])
            event['after_sequence'] = source['seq']
            entries.append(event)
            # A record proposed after an event cannot be reopened by that past event.
            entries.extend(reopen_entries(rows + entries, event))
        if source['hash'] not in retried:
            entries.extend(retry_entries(rows + entries, source))
    entries.extend(environment_entries(rows + entries, state))
    return entries


def reopen(workspace, kind, detail, *, origin='owner-notification'):
    """Recall only. A manual event is a notification, never law acceptance."""
    with workspace.locked():
        state = workspace.load()
        store = journal(workspace)
        pending = additions(workspace, state)
        rows = store.read() + pending
        event = trigger_event(state, kind, detail, origin=origin)
        if origin == 'checked-tool' and any(r['type'] == 'event' and all(r.get(k) == event[k] for k in ('kind', 'problem', 'detail', 'origin')) for r in rows):
            return {'reopened': [], 'authority': 'none'}
        changes = reopen_entries(rows, event)
        store.append(pending + [event] + changes)
        return {'reopened': [c['id'] for c in changes], 'authority': 'none'}


def notify_tool(kind, detail):
    """An explicit environment binding connects a checked tool to one loop."""
    path = os.environ.get('ZAL_LOOP_WORKSPACE')
    if path:
        from loop_workspace import LoopWorkspace
        reopen(LoopWorkspace(path), kind, detail, origin='checked-tool')


def pending_packet(workspace, state):
    pending = [r for r in records(workspace, state)['records'] if r['kind'] == 'soft' and r['status'] == 'reopened']
    if not pending: return ''
    lines = ['# pending retries from reopened soft negatives (no acceptance or pruning)']
    for record in pending:
        lines.append('# retry ' + record['subject']['candidate_id'] + ': ' + canonical({
            'record': record['id'], 'attempted': record['attempted'], 'failure_reason': record['failure_reason'],
            'assumptions': record['assumptions'], 'alternative_representation': record['alternative_representation']}))
    return '\n'.join(lines) + '\n'


def request_acts(state,record):
    if '_imported_request_acts' in record:return deepcopy(record['_imported_request_acts'])
    reply=record['evidence']['reply']
    requests=[e for e in state['events'] if e['seq']==reply.get('reply_to')]
    if not requests:return []
    request=requests[0];acts=[request['act']]
    if request['act']['kind'] in {'program','family'}:
        for event in reversed([e for e in state['events'] if e['seq']<request['seq']]):
            if event['author']!=request['author'] or event['act']['id']!=request['act']['id'] or event['act']['kind']!=request['act']['kind']:break
            acts.insert(0,event['act'])
    return acts


def candidate_body(acts):
    # IDs label proposals, not their executable expressions. Every other field
    # remains exact, including holes, output slots and literal encodings.
    return canonical([{k:v for k,v in act.items() if k!='id'} for act in acts])


def native_replay(workspace,state,path,sketch):
    """Full native replay in a fresh session; no Python expression judge.

    The release has no independent ZAL witness/certificate replay door. Replaying
    its original finite check is conservative, and makes no efficiency claim.
    The fresh native attempt and all command results are retained in the audit.
    """
    import tempfile
    import loop_doors as doors
    original=workspace.data/state.get('original_program','original.zcve')
    actual=hashlib.sha256(original.read_bytes()).hexdigest()
    need(actual==state['subject'].get('original_sha256'),'original program digest changed before negative replay')
    with tempfile.TemporaryDirectory(prefix='negative-replay-',dir=workspace.data) as tmp:
        session=Path(tmp)/'session';cli=workspace.cli(state)
        opened=doors.open_session(cli,original,session)
        need(opened.get('detail',{}).get('request',{}).get('original',{}).get('sha256')==actual,
             'replay session original digest mismatch')
        code,report=(doors.sketch if sketch else doors.candidate)(cli,session,path)
        return code,report,{'tool':'zeno-fcis','original_sha256':actual,
                            'candidate_document_sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest(),
                            'fresh_session':True,'native_attempts':1,
                            'commands':[['loop','open','--profile','checked-i128-v1'],
                                        ['loop','sketch' if sketch else 'candidate']],
                            'exit':code,'report':deepcopy(report)}


def replay_matches(record,code,report,sketch):
    if code!=1:return False
    if _nested_budget_stop((report.get('detail') or {}).get('outcome')):return False
    detail=report.get('detail') or {};door=detail.get('door') or {}
    if type(door) is not dict or not door:return False
    if type(detail.get('accounting')) is dict and detail['accounting'].get('complete') is not True:return False
    if sketch:
        if record['kind']!='impossibility' or door.get('status')!='unrealizable':return False
        expected=record['evidence'].get('certificate')
        return type(expected) is dict and canonical(door)==canonical(expected)
    outcome=(detail.get('outcome') or {})
    witness=outcome.get('witness')
    if record['kind']!='counterexample' or outcome.get('outcome')!='different' or type(witness) is not dict:return False
    observations=witness.get('observations')
    return (type(observations) is dict and set(observations)=={'original','candidate'}
            and canonical(observations['original'])!=canonical(observations['candidate'])
            and canonical(witness)==canonical(record['evidence'].get('witness')))


def precheck(workspace,state,acts,path,sketch):
    """Only a same-scope, exact candidate/family with fresh native evidence prunes.

    One counterexample never excludes a sketch. Neither meaning hashes nor the
    legacy refuted dictionary are authority. A replay failure falls through.
    """
    current=context(state);body=candidate_body([act.data() for act in acts])
    audit={'pruned_by_hard':[],'not_applied':[],'replays':[],'budget_stops_never_prune':True,
           'scope':'finite checked on the declared domain; exact submitted candidate or sketch only'}
    records_=records(workspace,state)['records'];chosen=None
    for record in records_:
        applied=applicability(record,current);reason=applied['reason']
        if chosen is not None:reason='earlier-hard-replay-suffices'
        elif record['status']!='active' and reason=='hard-record-requires-replay':reason='record-not-active'
        elif reason=='hard-record-requires-replay':
            if sketch and record['kind']!='impossibility':reason='counterexample-is-not-a-family-certificate'
            elif not sketch and record['kind']!='counterexample':reason='certificate-is-not-for-this-candidate-kind'
            elif candidate_body(request_acts(state,record))!=body:reason='different-exact-candidate'
            else:
                try:
                    code,report,replay=native_replay(workspace,state,path,sketch)
                    audit['replays'].append({'record':record['id'],**replay})
                    if replay_matches(record,code,report,sketch):
                        chosen=(code,report)
                        audit['pruned_by_hard'].append({'record':record['id'],'scope_match':True,
                                                       'candidate_scope':deepcopy(record['candidate_scope']),
                                                       'exact_candidate_sha256':digest([a.data() for a in acts]),
                                                       'replay_sha256':digest(replay),'kind':record['kind']})
                        continue
                    reason='replay-inconclusive-or-different'
                except (Refusal,OSError,ValueError,KeyError,TypeError) as error:
                    reason='replay-refused: '+str(error)
        audit['not_applied'].append({'record':record['id'],'reason':reason,'prune':False})
    return audit,chosen


def export_kb(workspace,state):
    """ZAL hard artifacts in the native KB Layer/2 transport, pending adapter replay.

    The 2.7.0 native certifier supports program-equivalence facts, not these ZAL
    records. Never invent CertifiedFact run budgets or promote by serialization.
    The release adapter is outside the Python lane; all outputs remain pending.
    """
    outputs={};not_exported=[]
    for record in records(workspace,state,_include_imports=False)['records']:
        if record['kind'] not in {'counterexample','impossibility'} or record['evidence']['budget_stop']:
            not_exported.append({'record':record['id'],'reason':'not-a-hard-negative'});continue
        key=digest(record)
        outputs[key]={'schema':'zal/kb-negative-artifact/1','status':'pending','source_kind':record['kind'],
                      'record':{k:deepcopy(v) for k,v in record.items() if k not in {'application'}},
                      'shared_fields':export_nm(record),'source_workspace':{'path':str(workspace.path),
                          'sha256':hashlib.sha256(workspace.path.read_bytes()).hexdigest()},
                      'replay_required':True,'prune':False,
                      'reason':'native KB adapter replay required; export grants no authority'}
    # These exact fields are knowledge_store::Layer (zeno-fcis/kb-state/2).
    layer={'schema':'zeno-fcis/kb-state/2','generation':0,'curation_work':0,'candidates':[],
           'assessments':{},'outputs':outputs,'isa':[],'history':[],'legacy':None,'episodes':{},'facts':{}}
    return {'schema':'zal/kb-negative-export/1','layer':layer,'not_exported':not_exported,
            'exported':len(outputs),'budget_stops_never_prune':True,'authority':'none'}


def write_kb(exported, destination):
    """Create an ordinary, new directory with a native KB descriptor and state."""
    destination=Path(destination).absolute()
    need(not any(p.is_symlink() for p in (destination,*destination.parents)), 'KB export path contains symbolic link')
    need(not destination.exists(), 'KB export destination already exists')
    data=canonical(exported['layer']).encode('ascii')
    maximum,_=limits();need(len(data)<=maximum,'KB export exceeds workspace byte profile')
    destination.mkdir(mode=0o700)
    state=destination/'state.json';state.write_bytes(data)
    descriptor={'schema':'zeno-fcis/kb-layer/2','state':{'path':'state.json','sha256':hashlib.sha256(data).hexdigest()}}
    path=destination/'layer.json';path.write_text(canonical(descriptor),encoding='ascii')
    return {'descriptor':str(path),'state':str(state),'state_sha256':descriptor['state']['sha256'],'authority':'none'}


def source_workspace(path):
    """Read-only import preparation, preserving the workspace/journal profiles."""
    from loop_workspace import LoopWorkspace
    path=Path(path).absolute();maximum,_=limits()
    need(path.is_file() and not any(p.is_symlink() for p in (path,*path.parents)),'ordinary import workspace required')
    need(path.stat().st_size<=maximum,'import exceeds workspace byte profile')
    raw=path.read_bytes();need(len(raw)<=maximum,'import exceeds workspace byte profile')
    workspace=LoopWorkspace(path);state=workspace.load()
    need(path.read_bytes()==raw,'import workspace changed while reading')
    return workspace,state,hashlib.sha256(raw).hexdigest()


def imported_records(workspace,state):
    result=[]
    for entry in state.get('imported_negatives',[]):
        record=deepcopy(entry['record'])
        try:
            origin,original,version=source_workspace(entry['origin']['path'])
            need(version==entry['origin']['sha256'],'import-source-version-changed')
            current=next((r for r in records(origin,original,_include_imports=False)['records'] if r['id']==record['id']),None)
            need(current is not None,'import-record-missing')
            clean={k:v for k,v in current.items() if k!='application'}
            need(canonical(clean)==canonical(record),'import-record-differs-from-source')
            need(canonical(request_acts(original,current))==canonical(entry['request_acts']),'import-request-differs-from-source')
        except (Refusal,OSError,ValueError,KeyError,TypeError) as error:
            record['_origin_issue']='import-provenance: '+str(error)
        record['_imported_request_acts']=deepcopy(entry['request_acts'])
        result.append(record)
    return result


def import_from_workspace(workspace,state,path):
    origin,original,version=source_workspace(path)
    need(origin.path!=workspace.path,'cannot import a workspace into itself')
    current=context(state);entries=state.setdefault('imported_negatives',[])
    known={e['record']['id'] for e in entries};_,maximum=limits()
    report={'imported':[],'not_applied':[],'pruned_by_hard':[],'budget_stops_never_prune':True,
            'authority':'none','scope':'retrieval only; every reuse requires fresh native replay'}
    for record in records(origin,original,_include_imports=False)['records']:
        if record['kind'] not in {'counterexample','impossibility'} or record['evidence']['budget_stop']:
            report['not_applied'].append({'record':record['id'],'reason':'not-a-hard-negative'});continue
        if record['id'] in known:
            report['not_applied'].append({'record':record['id'],'reason':'already-imported'});continue
        need(len(entries)<maximum,'imports exceed workspace event profile')
        clean={k:deepcopy(v) for k,v in record.items() if k!='application'}
        entries.append({'record':clean,'request_acts':request_acts(original,record),
                        'origin':{'path':str(origin.path),'sha256':version}})
        known.add(record['id']);report['imported'].append(record['id'])
        applied=applicability(record,current)
        if applied['reason']!='hard-record-requires-replay':
            report['not_applied'].append({'record':record['id'],'reason':applied['reason']})
    return report
