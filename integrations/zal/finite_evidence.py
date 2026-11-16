"""Shared finite evidence cards and bounded inert JSON transport; no acceptance."""
from copy import deepcopy
import hashlib
from pathlib import Path

from zal_notation.core import MAX_BYTES, canonical, digest, loads, need


# The framing of every JSON file these tools emit: the canonical body, then one newline, so that the file is a text
# file whose last line is terminated (POSIX). The exchange allowance MAX_BYTES bounds the whole emitted file, this
# framing included, because the bounded reader below bounds whole files (and `loads` the whole text it is given).
FRAMING = '\n'


def exchange_text(value):
    """The text of the file that exchanges `value`: its canonical body and FRAMING, or a named refusal.

    One size contract for output and input: the emitted file is at most MAX_BYTES bytes, which is exactly what
    `read_bytes` and `read_json` accept. A canonical body of MAX_BYTES bytes is refused here, since its file
    would be one byte over.
    """
    data = canonical(value) + FRAMING
    need(len(data.encode('utf-8')) <= MAX_BYTES, 'framed JSON exceeds exchange byte allowance')
    return data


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
    data = canonical(value) + FRAMING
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


def list_card(problem, manifest, replies, work, budget_work, obligations):
    """Owned evidence for a finite list, with no ranking or emptiness authority.

    Used by machine simulation/lens lists. Work is supplied only by their owned
    invocation meter; summaries cannot consume or alter that meter.
    """
    found=[r for r in replies if r['result']['status']=='Found']
    unresolved=[r['id'] for r in replies if r['result']['status'] in {'Unknown','NotEvaluated'}]
    status='Found' if found else 'Unknown' if unresolved else 'Refuted'
    witnesses=[];exclusions=[]
    for reply in replies:
        result=reply['result']
        tagged=[{'candidate':reply['id'],'candidate_sha256':result['candidate_sha256'],**w}
                for w in result.get('failures',[])]
        witnesses.extend(tagged)
        if result['status']=='Refuted':
            exclusions.append({'candidate':reply['id'],'candidate_sha256':result['candidate_sha256'],
                               'problem_version_sha256':result['evidence_card']['problem']['version_sha256'],
                               'witnesses':tagged})
    evidence=card(problem=problem,candidate=manifest,answer=status,
                  unresolved=['candidate:'+n for n in unresolved],optimality='unresolved' if unresolved else 'not-claimed',
                  obligations=obligations,
                  evidence={'membership':{'found':[r['id'] for r in found]},'exclusions':exclusions,'witnesses':witnesses,
                            'coverage':{'completed':all(r['result']['evidence_card']['evidence']['coverage']['completed'] for r in replies),
                                        'candidates':len(replies),'work':work,'budget_work':budget_work}})
    evidence['candidate_scope']['admission']='listed candidates only; no cost ranking'
    return evidence,found[0]['id'] if found else None
