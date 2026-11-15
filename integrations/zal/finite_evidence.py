"""Shared finite evidence cards and bounded inert JSON transport; no acceptance."""
from copy import deepcopy
import hashlib
from pathlib import Path

from zal_notation.core import MAX_BYTES, canonical, digest, loads, need


def read_bytes(path, maximum=MAX_BYTES):
    path = Path(path)
    need(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)),
         'ordinary source file required: ' + str(path))
    with path.open('rb') as stream:
        data = stream.read(maximum + 1)
    need(len(data) <= maximum, 'source exceeds exchange byte allowance: ' + str(path))
    return data


def read_json(path):
    return loads(read_bytes(path).decode('utf-8'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    # Exclusive creation preserves existing evidence and source statements.
    data = canonical(value) + '\n'
    with Path(path).open('x', encoding='utf-8') as stream:
        stream.write(data)


def card(*, problem, candidate, semantics=None, obligations=None, cost=None,
         evidence=None, answer='Found', unresolved=(), optimality='not-claimed'):
    """Own every returned field; finite checks never claim global optimality."""
    need(answer in {'Found', 'Refuted', 'Unknown'}, 'unsupported finite evidence answer')
    return deepcopy({
        'schema': 'zal/evidence-card/1', 'problem': problem,
        'candidate_scope': {'language': 'declared finite data', 'encoding': 'canonical JSON',
                            'size_bounds': {}, 'admission': 'exact declared candidate only',
                            'scope_sha256': digest(candidate)},
        'execution_semantics': semantics or {'semantic_bound': None, 'timeout_means': 'unknown',
                                             'fault_means': 'explicit fault value',
                                             'undefined_means': 'refused'},
        'shift_obligations': obligations or {'required': [], 'total_transfer': 'not-claimed'},
        'cost': cost or {'kind': 'none', 'metric': None, 'units': None, 'workload': None,
                        'solver_or_oracle': None},
        'evidence': {'membership': {}, 'exclusions': [], 'coverage': {}, 'measurement': {},
                     'witnesses': [], **(evidence or {})},
        'result': {'answer': answer, 'validity': {'Found': 'valid', 'Refuted': 'invalid',
                   'Unknown': 'unknown'}[answer], 'optimality': optimality,
                   'emptiness': 'not-claimed', 'unresolved_obligations': list(unresolved),
                   'authority': 'none'}})
