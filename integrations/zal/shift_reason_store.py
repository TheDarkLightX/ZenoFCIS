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


class Session:
    def __init__(self, path, *, budget_work):
        self.path = Path(path)
        self.budget_work = budget_work
        self._check = checker.new_validator(budget_work=budget_work)
        self._rows = []
        self._hits = {}
        self._stale = []
        self._semantic_cache = {}
        self._contexts = {}
        self._families = {}
        self._known_ids = set()
        self._stale_ids = set()
        self._pending = []
        import shift_check
        self._build = shift_check.identity(witness_mode='reasons')
        self._fingerprint = None
        ordinary(self.path)
        if self.path.exists():
            with self.path.open('rb') as stream:
                while True:
                    line = stream.readline(MAX_BYTES + 1)
                    if not line:
                        break
                    need(len(line) <= MAX_BYTES and line.endswith(b'\n'), 'reason-store-line-exceeds-exchange-bound-or-unframed')
                    row = loads(line.decode())
                    self._ingest(row)
            self._fingerprint = self._stat(self.path.stat())
        self._flush()
        need(shift_check.identity(witness_mode='reasons') == self._build, 'reason-store-build-changed-during-open')

    def _flush(self):
        if not self._pending:
            return
        checked = self._check.many(self._pending)
        self._pending = []
        for row in checked:
            self._remember(row)

    def _ingest(self, row):
        if row.get('schema') == CONTEXT:
            self._flush()
            keys(row, spec.CONTEXT_FIELDS | {'schema', 'id'}, where='reason context')
            need(row['id'] == digest({k: v for k, v in row.items() if k != 'id'}), 'reason-context-digest')
            common = {k: deepcopy(row[k]) for k in spec.CONTEXT_FIELDS}
            text = canonical(common)
            need(row['id'] not in self._contexts or self._contexts[row['id']] == text, 'reason-context-conflict')
            self._contexts[row['id']] = text
            return
        if row.get('schema') == ENTRY:
            keys(row, {'schema', 'context_id', 'record'}, where='reason entry')
            need(row['context_id'] in self._contexts, 'reason-context-missing')
            compact = row['record']
            need(type(compact) is dict and not (set(compact) & spec.CONTEXT_FIELDS), 'reason-entry-context-fields')
            self._ingest({**loads(self._contexts[row['context_id']]), **compact})
            return
        if row.get('schema') == HIT:
            self._flush()
            keys(row, {'schema', 'reason_id', 'candidate_sha256'}, where='reason hit')
            need(type(row['reason_id']) is str, 'reason-hit-id')
            need(row['reason_id'] in self._known_ids | self._stale_ids, 'reason-hit-unknown-record')
            self._hits[row['reason_id']] = self._hits.get(row['reason_id'], 0) + 1
        elif row.get('kind') == 'soft':
            self._flush()
            self._remember(soft(row))
        else:
            # Old builds are retained as inert history. They are neither
            # returned as reasons nor exported as currently checked negatives.
            keys(row, spec.RECORD_FIELDS, where='historical reason')
            need(row['kind'] in spec.HARD and row['schema'] == spec.PROFILE, 'reason-kind')
            need(digest(row['certificate']) == row['certificate_sha256'], 'reason-certificate-digest')
            need(digest({k: v for k, v in row.items() if k != 'id'}) == row['id'], 'reason-record-digest')
            need(type(row['scope']) is dict, 'reason-scope-object-required')
            if row['scope'].get('judge_build') != self._build:
                self._stale.append(canonical(row))
                self._stale_ids.add(row['id'])
            else:
                self._pending.append(row)

    @staticmethod
    def _stat(info):
        # These OS identity/change fields detect a concurrent append or edit.
        # Reopening then independently validates the new file snapshot.
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def _append(self, rows):
        # Every file-writing path enters here. Even the lowest helper validates
        # all hard certificates before creating/opening the store.
        need(type(rows) is list and all(type(row) is dict for row in rows), 'reason-record-list-required')
        proposed_hard = [r for r in rows if r.get('schema') != HIT and r.get('kind') != 'soft']
        rechecked_hard = self._check.many(proposed_hard)
        hard = iter(rechecked_hard)
        checked = []
        for row in rows:
            if row.get('schema') == HIT:
                keys(row, {'schema', 'reason_id', 'candidate_sha256'}, where='reason hit')
                need(type(row['reason_id']) is str, 'reason-hit-id')
                need(row['reason_id'] in self._known_ids, 'reason-hit-unknown-record')
                checked.append(deepcopy(row))
            elif row.get('kind') == 'soft':
                checked.append(soft(row))
            else:
                checked.append(next(hard))
        # Preflight the exact retained view too. No serialization refusal may
        # occur for the first time after the append has happened.
        for row in checked:
            canonical(row)
        wire, added_contexts = [], {}
        for row in checked:
            if row.get('kind') in spec.HARD:
                common, compact = spec.split_record(row)
                context_row = {'schema': CONTEXT, **common}
                context_id = digest(context_row)
                context_row['id'] = context_id
                if context_id not in self._contexts and context_id not in added_contexts:
                    wire.append(context_row)
                    added_contexts[context_id] = canonical(common)
                wire.append({'schema': ENTRY, 'context_id': context_id, 'record': compact})
            else:
                wire.append(row)
        encoded = ''.join(exchange_text(r) for r in wire).encode()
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
            self._fingerprint = self._stat(os.fstat(stream.fileno()))
        self._contexts.update(added_contexts)
        return checked

    def admit(self, row):
        return self.admit_many([row])[0]

    def admit_many(self, rows):
        need(type(rows) is list and all(type(r) is dict and r.get('schema') == spec.PROFILE
                                       for r in rows), 'reason-record-required')
        checked = self._append(rows)
        for row in checked:
            self._remember(row)
        return deepcopy(checked)

    def _append_hit(self, event):
        need(type(event) is dict and event.get('schema') == HIT, 'reason-hit-required')
        self._append([event])

    def _remember(self, row):
        row = soft(row) if row.get('kind') == 'soft' else self._check(row)
        self._rows.append(canonical(row))
        self._known_ids.add(row['id'])
        if row['kind'] not in {'K2', 'K3'}:
            return
        scope_key = canonical(row['scope'])
        group = self._families.setdefault(scope_key, [])
        if any(previous is None for previous, _ in group):
            return  # One K3 already excludes every encoder in this exact scope.
        core = (frozenset(canonical(m['input']) for m in row['certificate']['members'])
                if row['kind'] == 'K2' else None)
        if core is not None:
            if any(previous is not None and previous <= core for previous, _ in group):
                return
        else:
            group.clear()  # K3 dominates every K2 in its scope.
        # Scope is already the immutable group key. Lookup needs only the
        # checked identity, kind and certificate, rather than another copy of
        # the entire universe and frozen context for every reason.
        header = {k: deepcopy(row[k]) for k in ('id', 'kind', 'certificate')}
        group.append((core, canonical(header)))

    def view(self):
        # Minimality is maintained within each exact scope as records arrive.
        # The raw history remains present, including duplicate certificates.
        visible = {loads(text)['id'] for group in self._families.values() for core, text in group}
        retained, seen, raw_cores = [], set(), 0
        for text in self._rows:
            row = loads(text)
            if row['kind'] == 'K2':
                raw_cores += 1
            if row['kind'] in {'K2', 'K3'}:
                if row['id'] not in visible or row['id'] in seen:
                    continue
                seen.add(row['id'])
            elif row['id'] in seen:
                continue
            seen.add(row['id'])
            retained.append(row)
        return {'records': retained, 'raw_cores': raw_cores, 'hits': dict(self._hits),
                'out_of_scope': [{'id': loads(text)['id'], 'reason': 'out of scope: judge_build'}
                                 for text in self._stale]}

    def _context(self, document, base, meter):
        import shift_check
        frozen = spec.freeze(shift_check.verify_endpoints(document, base))
        return spec.context(document, frozen, meter, self._semantic_cache), frozen

    def retrieve(self, document, *, base, budget_work):
        meter = program.Work(budget_work)
        ctx, frozen = self._context(document, base, meter)
        current = spec.scope(document, frozen, ctx.target)
        reasons, outside = [], self.view()['out_of_scope']
        for row in self.view()['records']:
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
            return None
        meter = program.Work(budget_work)
        try:
            ctx, frozen = self._context(document, base, meter)
            current = spec.scope(document, frozen, ctx.target)
            eligible = []
            current_key = canonical(current)
            for scope_key, group in self._families.items():
                meter.charge()
                if scope_key != current_key:
                    continue
                eligible.extend({**loads(text), 'scope_key': scope_key} for _, text in group)
            eligible.sort(key=lambda r: -self._hits.get(r['id'], 0))  # stable append order breaks ties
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
                    self._hits[row['id']] = earlier + 1
                    return {'status': 'Refuted', 'authority': 'none', 'reason_id': row['id'],
                            'kind': row['kind'], 'scope': loads(row['scope_key']),
                            'earlier_refutations': earlier, 'certificate': deepcopy(cert),
                            'text': spec.render(row), 'work': meter.used}
        except program.BudgetStop:
            return None  # lack of work never prunes
        return None

    def export(self):
        result = []
        for row in self.view()['records']:
            if row['kind'] == 'soft':
                result.append(deepcopy(row))
                continue
            result.append(negative_memory(row, budget_work=self.budget_work))
        return result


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
    parser.add_argument('action', choices=('add', 'view', 'retrieve', 'export', 'prefilter'))
    parser.add_argument('--store', type=Path, required=True)
    parser.add_argument('--budget-work', type=int, required=True)
    parser.add_argument('--record', type=Path)
    parser.add_argument('--card', type=Path)
    parser.add_argument('--enable-prefilter', action='store_true')


def main(options):
    import sys
    from finite_evidence import read_json
    try:
        session = Session(options.store, budget_work=options.budget_work)
        if options.action == 'add':
            need(options.record is not None, 'reason-record-path-required')
            rows = read_json(options.record)
            if type(rows) is dict and 'context' in rows and 'records' in rows:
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
                    header['earlier_refutations'] = view['hits'].get(row['id'], 0)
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
