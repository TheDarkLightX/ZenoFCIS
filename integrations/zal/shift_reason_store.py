"""Append-only checker-admitted reasons, retrieval and opt-in rejection only.

JSONL is an untrusted transport, never an authority flag. Every hard record
is independently rechecked on admission and whenever a store is opened.
A Session owns only validated canonical strings and interpreter-created,
immutable semantic tables. It never accepts a caller-supplied validated view.
"""
from copy import deepcopy
import fcntl
from pathlib import Path

import finite_program as program
import shift_reason_check as checker
import shift_reason_spec as spec
from shift_repair import exchange_text
from zal_notation.core import MAX_BYTES, canonical, digest, keys, loads, need

HIT = 'zal/shift-reason-hit/1'
CONTEXT = 'zal/shift-reason-context/1'
ENTRY = 'zal/shift-reason-entry/1'
SOFT_FIELDS = {'schema', 'kind', 'status', 'problem', 'idea', 'representation', 'blocking', 'revisit_triggers'}


def soft(row):
    need(type(row) is dict and row.get('kind') == 'soft', 'reason-kind')
    need(row.get('status') == 'proposed', 'soft-must-be-proposed')
    keys(row, SOFT_FIELDS, {'id'}, where='soft reason')
    need(row['schema'] == spec.PROFILE, 'soft-schema')
    need(all(type(row[field]) is str and bool(row[field]) for field in
             ('problem', 'idea', 'representation', 'blocking')), 'soft-fields')
    need(type(row['revisit_triggers']) is list and bool(row['revisit_triggers'])
         and all(type(t) is str and bool(t) for t in row['revisit_triggers']), 'soft-revisit-triggers')
    body = {k: deepcopy(v) for k, v in row.items() if k != 'id'}
    need('id' not in row or row['id'] == digest(body), 'soft-record-digest')
    return {**body, 'id': digest(body)}


def ordinary(path):
    need(not any(p.is_symlink() for p in (path, *path.parents)), 'ordinary reason-store file required')


def read_history(path):
    """Read untrusted lines; legacy context/entry encoding is read-only support."""
    contexts = {}
    with path.open('rb') as stream:
        while True:
            line = stream.readline(MAX_BYTES + 1)
            if not line:
                return
            need(len(line) <= MAX_BYTES, 'reason-store-line-exceeds-exchange-bound')
            need(line.endswith(b'\n'), 'reason-store-torn-last-line')
            row = loads(line.decode())
            if row.get('schema') == CONTEXT:
                keys(row, spec.CONTEXT_FIELDS | {'schema', 'id'}, where='reason context')
                need(row['id'] == digest({k: v for k, v in row.items() if k != 'id'}), 'reason-context-digest')
                common = {k: deepcopy(row[k]) for k in spec.CONTEXT_FIELDS}
                text = canonical(common)
                need(row['id'] not in contexts or contexts[row['id']] == text, 'reason-context-conflict')
                contexts[row['id']] = text
            elif row.get('schema') == ENTRY:
                keys(row, {'schema', 'context_id', 'record'}, where='reason entry')
                need(type(row['context_id']) is str and row['context_id'] in contexts, 'reason-context-missing')
                compact = row['record']
                need(type(compact) is dict and not (set(compact) & spec.CONTEXT_FIELDS), 'reason-entry-context-fields')
                yield {**loads(contexts[row['context_id']]), **compact}
            else:
                yield row


def active_records(texts):
    """Pure semantic dominance, not admission. No state is retained here."""
    rows = [loads(text) for text in texts]
    obstructions = {}
    for row in rows:
        if row['kind'] == 'K3':
            obstructions.setdefault(canonical(row['scope']), row['id'])
    retained, seen = [], set()
    for row, text in zip(rows, texts):
        kind = row['kind']
        if kind in {'K2', 'K3'}:
            scope = canonical(row['scope'])
            if scope in obstructions and (kind == 'K2' or row['id'] != obstructions[scope]):
                continue
            # Admitted cores are inclusion-minimal. A proper subset core
            # contradicts a deletion check, so equality is the only subsumption.
            fact = (kind, scope, canonical(sorted(canonical(m['input']) for m in row['certificate']['members']))
                    if kind == 'K2' else None)
        else:
            fact = (kind, row['id'])
        if fact not in seen:
            retained.append(text); seen.add(fact)
    return tuple(retained)


class Session:
    def __init__(self, path, *, budget_work):
        self.path = Path(path)
        self.budget_work = budget_work
        self._check = checker.new_validator(budget_work=budget_work)
        self._rows = ()  # Canonical immutable strings, never caller dictionaries.
        self._hits = {}  # Unverified ordering weights, never refutation evidence.
        self._stale = ()
        self._semantic_cache = {}
        self._known_ids = frozenset()
        self._stale_ids = frozenset()
        self._raw_cores = 0
        self.last_prefilter_work = 0
        import shift_check
        self._build = shift_check.identity(witness_mode='reasons')
        self._fingerprint = None
        ordinary(self.path)
        if self.path.exists():
            for row in read_history(self.path):
                self._ingest(row)
            self._fingerprint = self._stat(self.path.stat())
        need(shift_check.identity(witness_mode='reasons') == self._build, 'reason-store-build-changed-during-open')

    def _ingest(self, row):
        need(type(row) is dict, 'reason-record-required')
        if row.get('schema') == HIT:
            self._check_hit(row, historical=True)
            self._hits[row['reason_id']] = self._hits.get(row['reason_id'], 0) + 1
        elif row.get('kind') == 'soft':
            self._remember(row)
        else:
            keys(row, spec.RECORD_FIELDS, where='historical reason')
            need(row['kind'] in spec.HARD and row['schema'] == spec.PROFILE, 'reason-kind')
            need(digest(row['certificate']) == row['certificate_sha256'], 'reason-certificate-digest')
            need(digest({k: v for k, v in row.items() if k != 'id'}) == row['id'], 'reason-record-digest')
            need(type(row['scope']) is dict, 'reason-scope-object-required')
            if row['scope'].get('judge_build') != self._build:
                self._stale += (canonical(row),)
                self._stale_ids |= {row['id']}
            else:
                self._remember(row)

    @staticmethod
    def _stat(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def _check_hit(self, row, *, historical=False):
        keys(row, {'schema', 'reason_id', 'candidate_sha256'}, where='reason hit')
        need(row['schema'] == HIT, 'reason-hit-required')
        need(type(row['reason_id']) is str, 'reason-hit-id')
        need(type(row['candidate_sha256']) is str, 'reason-hit-candidate')
        allowed = self._known_ids | self._stale_ids if historical else self._known_ids
        need(row['reason_id'] in allowed, 'reason-hit-unknown-record')

    def _append(self, rows):
        # Even the lowest callable writer checks every hard record, and
        # preflights the complete next authoritative state before writing.
        need(type(rows) is list and all(type(row) is dict for row in rows), 'reason-record-list-required')
        proposed_hard = [r for r in rows if r.get('schema') != HIT and r.get('kind') != 'soft']
        rechecked_hard = self._check.many(proposed_hard)
        hard = iter(rechecked_hard)
        checked = []
        for row in rows:
            if row.get('schema') == HIT:
                self._check_hit(row)
                checked.append(deepcopy(row))
            elif row.get('kind') == 'soft':
                checked.append(soft(row))
            else:
                checked.append(next(hard))
        reasons = [row for row in checked if row.get('schema') != HIT]
        texts = tuple(canonical(row) for row in reasons)
        next_rows = active_records(self._rows + texts) if texts else self._rows
        encoded = ''.join(exchange_text(r) for r in checked).encode()
        ordinary(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a+b') as stream:
            import os
            fcntl.flock(stream, fcntl.LOCK_EX)
            actual = self._stat(os.fstat(stream.fileno()))
            need(actual == self._fingerprint if self._fingerprint is not None else actual[2] == 0,
                 'reason-store-changed: reopen before appending')
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
            self._fingerprint = self._stat(os.fstat(stream.fileno()))
        self._rows = next_rows
        self._known_ids |= {row['id'] for row in reasons}
        self._raw_cores += sum(row['kind'] == 'K2' for row in reasons)
        return checked

    def admit(self, row):
        return self.admit_many([row])[0]

    def admit_many(self, rows):
        need(type(rows) is list and all(type(r) is dict and r.get('schema') == spec.PROFILE
                                       for r in rows), 'reason-record-required')
        return self._check.transaction(lambda: deepcopy(self._append(rows)))

    def _append_hit(self, event):
        need(type(event) is dict and event.get('schema') == HIT, 'reason-hit-required')
        self._append([event])
        self._hits[event['reason_id']] = self._hits.get(event['reason_id'], 0) + 1

    def _remember(self, row):
        row = soft(row) if row.get('kind') == 'soft' else self._check(row)
        self._rows = active_records(self._rows + (canonical(row),))
        self._known_ids |= {row['id']}
        self._raw_cores += int(row['kind'] == 'K2')

    def view(self):
        return {'records': [loads(text) for text in self._rows], 'raw_cores': self._raw_cores,
                'ordering_weights': dict(self._hits),
                'out_of_scope': [{'id': loads(text)['id'], 'reason': 'out of scope: judge_build'} for text in self._stale]}

    def _context(self, document, base, meter):
        import shift_check
        frozen = spec.freeze(shift_check.verify_endpoints(document, base))
        return spec.context(document, frozen, meter, self._semantic_cache), frozen

    def retrieve(self, document, *, base, budget_work):
        meter = program.Work(budget_work)
        ctx, frozen = self._context(document, base, meter)
        current = spec.scope(document, frozen, ctx.target)
        reasons, outside = [], self.view()['out_of_scope']
        for text in self._rows:
            row = loads(text)
            if row['kind'] == 'soft':
                continue
            field = spec.mismatch(current, row['scope'])
            if field is None and row['kind'] in {'K1', 'K4'} and row['candidate_sha256'] != digest(document):
                field = 'candidate_sha256'
            if field:
                outside.append({'id': row['id'], 'reason': 'out of scope: ' + field})
            else:
                reasons.append({'id': row['id'], 'kind': row['kind'], 'text': spec.render(row),
                                'scope': deepcopy(row['scope']), 'certificate': deepcopy(row['certificate'])})
        return {'reasons': reasons, 'out_of_scope': outside, 'work': meter.used}

    def prefilter(self, document, *, base, budget_work, enabled=False):
        if not enabled:
            self.last_prefilter_work = 0
            return None
        meter = program.Work(budget_work)
        try:
            ctx, frozen = self._context(document, base, meter)
            current = spec.scope(document, frozen, ctx.target)
            eligible = []
            for text in self._rows:
                row = loads(text)
                if row['kind'] not in {'K2', 'K3'}:
                    continue
                meter.charge()
                if spec.mismatch(current, row['scope']) is not None:
                    continue
                eligible.append(row)
            eligible.sort(key=lambda r: -self._hits.get(r['id'], 0))
            for row in eligible:
                meter.charge()
                cert = row['certificate']
                covered = row['kind'] == 'K3'
                if row['kind'] == 'K2':
                    encodings = []
                    for member in cert['members']:
                        try:
                            y, _ = program.evaluate(ctx.encoder, {'x': member['input']}, ctx.steps, meter)
                        except program.Fault:
                            break
                        if canonical(y) not in ctx.target.inputs:
                            break
                        encodings.append(canonical(y))
                    covered = len(encodings) == len(cert['members']) and len(set(encodings)) == 1
                if covered:
                    earlier = self._hits.get(row['id'], 0)
                    event = {'schema': HIT, 'reason_id': row['id'], 'candidate_sha256': digest(document)}
                    self._append_hit(event)
                    return {'status': 'Refuted', 'authority': 'none', 'reason_id': row['id'],
                            'kind': row['kind'], 'scope': deepcopy(row['scope']),
                            'ordering_weight': earlier, 'certificate': deepcopy(cert),
                            'text': spec.render(row), 'work': meter.used}
        except program.BudgetStop:
            return None
        finally:
            self.last_prefilter_work = meter.used
        return None

    def export(self):
        return [deepcopy(row) if row['kind'] == 'soft' else negative_memory(row, budget_work=self.budget_work)
                for row in self.view()['records']]

    def readmit(self):
        """Append new current-build records; never relabel or edit historical lines."""
        proposed = []
        for text in self._stale:
            old = loads(text)
            ctx = spec.context(old['candidate'], old['frozen'], program.Work(self.budget_work))
            scope = spec.scope(old['candidate'], old['frozen'], ctx.target)
            proposed.append(spec.record(old['kind'], old['certificate'], old['candidate'], old['frozen'], scope))
        receipt = {'admitted': [row['id'] for row in proposed]}
        exchange_text(receipt)
        self.admit_many(proposed)
        return receipt


def negative_memory(row, *, budget_work):
    """Deterministic complete envelope of an independently checked record."""
    return {'kind': spec.MEMORY_KIND[row['kind']],
                           'problem': str(row['scope']['card_id']) + '@' + row['scope']['card_sha256'],
                           'scope': deepcopy(row['scope']),
                           'candidate': row['candidate_sha256'],
                           'candidate_scope': ('this candidate' if row['kind'] in {'K1', 'K4'}
                                               else 'every candidate covered by this certificate'),
                           'semantics': row['scope']['source_semantics'],
                           'bounds': row['scope']['semantic_bound'],
                           'specification': deepcopy(row['candidate']['source']),
                           'verdict': {'tool': 'ZAL shift-check + independent shift-reason-check',
                                       'command': 'python3 -B integrations/zal/shift_reason_check.py --negative-memory --record - --budget-work ' + str(budget_work),
                                       'certificate_status': 'finite-checked'},
                           'certificate': deepcopy(row['certificate']),
                           'witness': deepcopy(row['certificate']), 'reason_id': row['id'],
                           'zal_record': deepcopy(row)}


def recover_prefix(path, output, *, budget_work):
    """Copy the independently checked complete-line prefix; never edit history."""
    import os
    import tempfile
    path, output = Path(path), Path(output)
    ordinary(path); ordinary(output)
    need(not output.exists(), 'reason-recovery-output-exists')
    before = Session._stat(path.stat())
    prefix = []
    torn = False
    with path.open('rb') as stream:
        while True:
            line = stream.readline(MAX_BYTES + 1)
            if not line:
                break
            need(len(line) <= MAX_BYTES, 'reason-store-line-exceeds-exchange-bound')
            if not line.endswith(b'\n'):
                torn = True
                break
            prefix.append(line)
    need(torn, 'reason-recovery-torn-last-line-required')
    data = b''.join(prefix)
    with tempfile.TemporaryDirectory(prefix='zal-checked-prefix-') as directory:
        temporary = Path(directory) / 'prefix.jsonl'
        temporary.write_bytes(data)
        Session(temporary, budget_work=budget_work)
    need(Session._stat(path.stat()) == before, 'reason-store-changed-during-recovery')
    result = {'status': 'checked-prefix-copied', 'complete_lines': len(prefix), 'bytes': len(data), 'output': str(output)}
    exchange_text(result)
    with output.open('xb') as stream:
        stream.write(data); stream.flush(); os.fsync(stream.fileno())
    return result


def admit(path, row, *, budget_work):
    return Session(path, budget_work=budget_work).admit(row)


def view(path, *, budget_work):
    return Session(path, budget_work=budget_work).view()


def export(path, *, budget_work):
    return Session(path, budget_work=budget_work).export()


def retrieve(path, document, *, base='.', budget_work):
    return Session(path, budget_work=budget_work).retrieve(document, base=base, budget_work=budget_work)


def prefilter(path, document, *, base='.', budget_work, enabled=False):
    if not enabled:
        return None
    return Session(path, budget_work=budget_work).prefilter(document, base=base, budget_work=budget_work, enabled=True)


def add_command(sub):
    parser = sub.add_parser('shift-reasons', help='Checker-admit, retrieve or export append-only shift reasons')
    parser.add_argument('action', choices=('add', 'view', 'retrieve', 'export', 'prefilter', 'readmit', 'recover', 'session'))
    parser.add_argument('--store', type=Path, required=True)
    parser.add_argument('--budget-work', type=int, required=True)
    parser.add_argument('--record', type=Path)
    parser.add_argument('--card', type=Path)
    parser.add_argument('--enable-prefilter', action='store_true')
    parser.add_argument('--output', type=Path, help='Fresh recovered prefix store')
    parser.add_argument('--base', type=Path, default=Path('.'), help='Relative endpoint base for session input')


def main(options):
    import sys
    from finite_evidence import read_json
    try:
        if options.action == 'recover':
            need(options.output is not None, 'reason-recovery-output-required')
            result = recover_prefix(options.store, options.output, budget_work=options.budget_work)
            print(exchange_text(result), end='')
            return 0
        session = Session(options.store, budget_work=options.budget_work)
        if options.action == 'readmit':
            print(exchange_text(session.readmit()), end='')
            return 0
        if options.action == 'session':
            while True:
                raw = sys.stdin.buffer.readline(MAX_BYTES + 1)
                if not raw:
                    return 0
                need(len(raw) <= MAX_BYTES and raw.endswith(b'\n'), 'reason-session-input-bound-or-unframed')
                try:
                    document = loads(raw.decode())
                    hit = session.prefilter(document, base=options.base, budget_work=options.budget_work,
                                            enabled=options.enable_prefilter)
                    reply = {'status': 'Refuted' if hit else 'NoHit', 'hit': hit,
                             'work': session.last_prefilter_work}
                except ValueError as error:
                    reply = {'status': 'Refused', 'reason': str(error)}
                print(exchange_text(reply), end='', flush=True)
        if options.action == 'add':
            need(options.record is not None, 'reason-record-path-required')
            rows = read_json(options.record)
            if type(rows) is dict and 'records' in rows and ('context' in rows or 'completed' in rows):
                rows = spec.expand_report(rows)
            elif type(rows) is dict and set(rows) == {'records'}:
                rows = rows['records']
            need(type(rows) in {dict, list}, 'reason-record-or-records-required')
            proposed = rows if type(rows) is list else [rows]
            need(all(type(row) is dict for row in proposed), 'reason-record-required')
            need(all(row.get('kind') == 'soft' or 'id' in row for row in proposed), 'reason-record-id-required')
            receipt = {'admitted': [soft(row)['id'] if row.get('kind') == 'soft' else row['id'] for row in proposed]}
            receipt_text = exchange_text(receipt)  # no output refusal after the append
            session.admit_many(proposed)
            print(receipt_text, end='')
            return 0
        elif options.action in {'retrieve', 'prefilter'}:
            need(options.card is not None, 'reason-card-path-required')
            document = read_json(options.card)
            if options.action == 'retrieve':
                result = session.retrieve(document, base=options.card.parent, budget_work=options.budget_work)
            else:
                result = session.prefilter(document, base=options.card.parent, budget_work=options.budget_work,
                                           enabled=options.enable_prefilter)
        else:
            if options.action == 'view':
                view = session.view()
                for row in view['records']:
                    header = {k: v for k, v in row.items() if k not in {'candidate', 'frozen'}}
                    header['ordering_weight'] = view['ordering_weights'].get(row['id'], 0)
                    print(exchange_text(header), end='')
                for status in view['out_of_scope']:
                    print(exchange_text(status), end='')
                print(exchange_text({'type': 'reason-store-summary', 'raw_cores': view['raw_cores'],
                                     'visible_records': len(view['records'])}), end='')
                return 0
            # Negative-memory's helper accepts a JSON array. Bound each entry,
            # rather than imposing one finite packet on an append-only history.
            print('[', end='')
            for i, row in enumerate(session.export()):
                if i:
                    print(',', end='')
                print(exchange_text(row), end='')
            print(']')
            return 0
        if options.action == 'retrieve':
            for row in result['reasons']:
                print(exchange_text(row), end='')
            for status in result['out_of_scope']:
                print(exchange_text(status), end='')
            print(exchange_text({'type': 'reason-retrieval-summary', 'reasons': len(result['reasons']),
                                 'out_of_scope': len(result['out_of_scope']), 'work': result['work']}), end='')
            return 0
        print(exchange_text(result), end='')
        return 1 if type(result) is dict and result.get('status') == 'Refuted' else 0
    except (ValueError, OSError, program.BudgetStop) as error:
        print('refused: ' + str(error), file=sys.stderr)
        return 2
    except Exception as error:
        print('internal-error: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        return 3


def cli(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    add_command(sub)
    import sys
    return main(parser.parse_args(['shift-reasons', *(sys.argv[1:] if argv is None else argv)]))


if __name__ == '__main__':
    raise SystemExit(cli())
