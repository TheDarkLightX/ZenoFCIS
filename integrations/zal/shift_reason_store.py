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
        self._snapshot = b''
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
                    self._snapshot += line

    def _ingest(self, row):
        if row.get('schema') == HIT:
            keys(row, {'schema', 'reason_id', 'candidate_sha256'}, where='reason hit')
            need(any(loads(text)['id'] == row['reason_id'] for text in self._rows + self._stale), 'reason-hit-unknown-record')
            self._hits[row['reason_id']] = self._hits.get(row['reason_id'], 0) + 1
        elif row.get('kind') == 'soft':
            self._rows.append(canonical(soft(row)))
        else:
            # Old builds are retained as inert history. They are neither
            # returned as reasons nor exported as currently checked negatives.
            import shift_check
            keys(row, spec.RECORD_FIELDS, where='historical reason')
            need(row['kind'] in spec.HARD and row['schema'] == spec.PROFILE, 'reason-kind')
            need(digest(row['certificate']) == row['certificate_sha256'], 'reason-certificate-digest')
            need(digest({k: v for k, v in row.items() if k != 'id'}) == row['id'], 'reason-record-digest')
            if row['scope'].get('judge_build') != shift_check.identity(witness_mode='reasons'):
                self._stale.append(canonical(row))
            else:
                checked = self._check(row)
                self._rows.append(canonical(checked))

    def _append(self, rows):
        ordinary(self.path)
        encoded = ''.join(exchange_text(r) for r in rows).encode()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a+b') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.seek(0)
            need(stream.read() == self._snapshot, 'reason-store-changed: reopen before appending')
            stream.seek(0, 2)
            stream.write(encoded)
            stream.flush()
            self._snapshot += encoded

    def admit(self, row):
        return self.admit_many([row])[0]

    def admit_many(self, rows):
        # Validate every record and every framing before opening the store for
        # writing. A failed record cannot leave a partially appended batch.
        checked = []
        for row in rows:
            if row.get('kind') == 'soft':
                checked.append(soft(row))
            else:
                checked.append(self._check(row))
        for row in checked:
            exchange_text(row)
        self._append(checked)
        self._rows.extend(canonical(row) for row in checked)
        return deepcopy(checked)

    def view(self):
        rows = [loads(text) for text in self._rows]
        cores = [r for r in rows if r['kind'] == 'K2']
        retained, seen = [], set()
        for row in rows:
            if row['kind'] == 'K2':
                members = frozenset(canonical(m['input']) for m in row['certificate']['members'])
                scope_text = canonical(row['scope'])
                key = (scope_text, members)
                if key in seen or any(canonical(other['scope']) == scope_text
                                      and frozenset(canonical(m['input']) for m in other['certificate']['members']) < members
                                      for other in cores):
                    continue
                seen.add(key)
            retained.append(row)
        return {'records': retained, 'raw_cores': len(cores), 'hits': dict(self._hits),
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
                                'certificate': deepcopy(row['certificate'])})
        return {'reasons': reasons, 'out_of_scope': outside, 'work': meter.used}

    def prefilter(self, document, *, base, budget_work, enabled=False):
        if not enabled:
            return None
        meter = program.Work(budget_work)
        try:
            ctx, frozen = self._context(document, base, meter)
            current = spec.scope(document, frozen, ctx.target)
            eligible = [r for r in self.view()['records'] if r['kind'] in {'K2', 'K3'}]
            eligible.sort(key=lambda r: -self._hits.get(r['id'], 0))  # stable append order breaks ties
            for row in eligible:
                meter.charge()
                if spec.mismatch(current, row['scope']) is not None:
                    continue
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
                    self._append([event])
                    self._hits[row['id']] = earlier + 1
                    return {'status': 'Refuted', 'authority': 'none', 'reason_id': row['id'],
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
            result.append({'kind': spec.MEMORY_KIND[row['kind']],
                           'problem': str(row['scope']['card_id']) + '@' + row['scope']['card_sha256'],
                           'scope': deepcopy(row['scope']),
                           'candidate': row['candidate_sha256'],
                           'candidate_scope': ('this candidate' if row['kind'] in {'K1', 'K4'}
                                               else 'every candidate covered by this certificate'),
                           'semantics': row['scope']['source_semantics'],
                           'bounds': row['scope']['semantic_bound'],
                           'specification': deepcopy(row['candidate']['source']),
                           'verdict': {'tool': 'ZAL shift-check + independent shift-reason-check',
                                       'command': 'python3 -B integrations/zal/shift_reason_store.py add --record RECORD --budget-work B --store STORE',
                                       'quote': 'Refuted'},
                           'certificate': deepcopy(row['certificate']),
                           'witness': deepcopy(row['certificate']), 'reason_id': row['id']})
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
            if type(rows) is dict and set(rows) == {'records'}:
                rows = rows['records']
            need(type(rows) in {dict, list}, 'reason-record-or-records-required')
            result = session.admit_many(rows if type(rows) is list else [rows])
        elif options.action in {'retrieve', 'prefilter'}:
            need(options.card is not None, 'reason-card-path-required')
            document = read_json(options.card)
            if options.action == 'retrieve':
                result = session.retrieve(document, base=options.card.parent, budget_work=options.budget_work)
            else:
                result = session.prefilter(document, base=options.card.parent, budget_work=options.budget_work,
                                           enabled=options.enable_prefilter)
        else:
            result = session.view() if options.action == 'view' else session.export()
        print(exchange_text(result), end='')
        return 1 if type(result) is dict and result.get('status') == 'Refuted' else 0
    except (ValueError, OSError, program.BudgetStop) as error:
        print('refused: ' + str(error), file=sys.stderr)
        return 2


def cli(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    add_command(sub)
    import sys
    return main(parser.parse_args(['shift-reasons', *(sys.argv[1:] if argv is None else argv)]))


if __name__ == '__main__':
    raise SystemExit(cli())
