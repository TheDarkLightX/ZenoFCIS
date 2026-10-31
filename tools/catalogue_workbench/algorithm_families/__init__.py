"""Finitely checked algorithm families for the catalogue workbench.

Each family pairs one implementation (``sources/``) with an independently
written reference (``references/``). The reference module also defines
``cases()``, a deterministic enumerator of the family's finite domain.

``check(family_id)``:

1. accepts only an exact registered id; anything else gives ``refused``;
2. reads the implementation and reference files once and compares their
   SHA-256 digests with ``pins.PINS``; a mismatch, missing file or symlink
   gives ``source-changed`` before anything is compiled or executed;
3. compiles and executes exactly the verified bytes in fresh module objects
   whose imports are limited to a fixed standard-library whitelist (nothing is
   registered in ``sys.modules`` and ``sys.path`` is not changed);
4. enumerates the domain, requires its size to equal the declared
   ``case_count``, and compares the implementation's outcome with the
   reference's outcome on every case, with exact types (``True`` is not ``1``
   and a list is not a tuple); an exception is never an agreeing outcome;
5. runs every declared mutant over the same cases in the same order and
   records the first case on which it disagrees with the reference. A mutant
   that raises there is refuted too, since an exception never agrees, but it is
   also listed in ``mutants_refuted_by_exception``, so controls refuted by
   raising are reported apart from controls that return a wrong value.

``finite-checked`` means every case agreed and every mutant was refuted. That
is evidence over the stated finite domain only: it is not a proof for other
inputs or sizes and says nothing about speed. The import whitelist is a review
discipline, not a sandbox: pinned bytes are trusted because they were
reviewed, and the digests bind a result to those reviewed bytes. To change a
pinned file, review the change and then update its digest in ``pins.py``.
"""
import builtins
import hashlib
import itertools
from fractions import Fraction
from pathlib import Path
import types

from .pins import PINS
from .registry import FAMILIES

FAMILY_SCHEMA = 'zeno-fcis/algorithm-family/1'
CHECK_SCHEMA = 'zeno-fcis/algorithm-family-check/1'
ALLOWED_IMPORTS = frozenset(('collections', 'fractions', 'itertools'))

_ROOT = Path(__file__).resolve().parent
_SCALARS = (bool, int, str, type(None), Fraction)
_FINITE_SCOPE = ('Exhaustive agreement with the independent reference on every case of the '
                 'stated finite domain, with every listed mutant refuted on that domain. '
                 'Not a proof for inputs outside the domain and not evidence of speed.')


def families():
    """Return fresh JSON-safe descriptors; nothing is read or executed."""
    return [_descriptor(record) for record in FAMILIES]


def check(family_id):
    """Check one registered family; see the module docstring for the steps."""
    record = _record(family_id)
    if record is None:
        shown = family_id if type(family_id) is str and len(family_id) <= 128 else ''
        return _result(shown, 'refused', 0, scope='Unknown family id; nothing was read or executed.')
    identifier = record['id']
    declared = record['domain']['case_count']
    paths = (record['implementation'][0], record['reference'][0])
    observed, verified = {}, {}
    for path in paths:
        data, digest = _read(path)
        if digest is not None:
            observed[path] = digest
            if digest == PINS.get(path):
                verified[path] = data
    changed = [path for path in paths if path not in verified]
    if changed:
        return _result(identifier, 'source-changed', declared, sources=observed,
                       scope=('Pinned bytes do not match (changed, missing or symlinked): '
                              + ', '.join(changed) + '. Nothing was executed.'))
    try:
        implementation = _load(paths[0], verified[paths[0]])
        reference = _load(paths[1], verified[paths[1]])
        run = getattr(implementation, record['implementation'][1])
        oracle = getattr(reference, record['reference'][1])
        variants = [(mutant_id, getattr(implementation, mutant_function(mutant_id)))
                    for mutant_id, _description in record['mutants']]
        cases = tuple(itertools.islice(reference.cases(), declared + 1))
    except Exception as error:  # a defect in reviewed files; reported, never compared
        return _result(identifier, 'refused', declared, sources=observed,
                       scope=('The pinned files could not be loaded, resolved or enumerated ('
                              + type(error).__name__ + '); nothing was compared.'))
    if len(cases) != declared or not all(type(case) is tuple and _frozen(case) for case in cases):
        return _result(identifier, 'refused', declared, sources=observed,
                       scope=('The pinned domain enumerator did not produce exactly the declared '
                              'number of immutable argument tuples; nothing was compared.'))
    expected = [_outcome(oracle, case) for case in cases]
    counterexample = None
    for case, want in zip(cases, expected):
        got = _outcome(run, case)
        if counterexample is None and not _agree(want, got):
            counterexample = _example(case, want, got)
    mutants, witnesses, raised = {}, {}, []
    for mutant_id, mutant in variants:
        mutants[mutant_id] = 'survived'
        for index, (case, want) in enumerate(zip(cases, expected)):
            got = _outcome(mutant, case)
            if not _agree(want, got):
                mutants[mutant_id] = 'refuted'
                witnesses[mutant_id] = dict(case_index=index, **_example(case, want, got))
                if not got[0]:
                    raised.append(mutant_id)
                break
    survived = sorted(name for name, state in mutants.items() if state == 'survived')
    raised.sort()
    if counterexample is not None:
        status, scope = 'mismatch', ('The implementation disagreed with the reference on the stated '
                                     'domain; the first disagreeing case is reported.')
    elif survived:
        status, scope = 'weak-domain', ('Every case agreed, but these mutants were not refuted, so the '
                                        'domain is too weak for a finite check: ' + ', '.join(survived) + '.')
    else:
        status, scope = 'finite-checked', _FINITE_SCOPE
    if raised:
        scope += (' Refuted by raising an exception rather than by returning a wrong value: '
                  + ', '.join(raised) + '.')
    return _result(identifier, status, declared, cases_checked=len(cases), counterexample=counterexample,
                   mutants=mutants, witnesses=witnesses, raised=raised, sources=observed, scope=scope)


def check_all():
    """Check every registered family in registry order."""
    return [check(record['id']) for record in FAMILIES]


def mutant_function(mutant_id):
    """Mutant ``a-b`` is the function ``mutant_a_b`` of the implementation module."""
    return 'mutant_' + mutant_id.replace('-', '_')


def _record(family_id):
    if type(family_id) is not str:
        return None
    for record in FAMILIES:
        if record['id'] == family_id:
            return record
    return None


def _read(relative):
    path = _ROOT / relative
    try:
        # A symlink must not redirect a pinned file to bytes outside review.
        if path.is_symlink() or path.parent.is_symlink():
            return None, None
        data = path.read_bytes()
    except OSError:
        return None, None
    return data, hashlib.sha256(data).hexdigest()


def _load(relative, data):
    """Execute verified bytes in a fresh, unregistered module object."""
    module = types.ModuleType('algorithm_families.pinned.' + relative[:-3].replace('/', '.'))

    def restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level != 0 or name not in ALLOWED_IMPORTS:
            raise ImportError('import outside the pinned whitelist: ' + str(name))
        return builtins.__import__(name, globals, locals, fromlist, level)

    namespace = vars(module)
    namespace['__builtins__'] = dict(vars(builtins), __import__=restricted_import)
    namespace['__file__'] = relative
    exec(compile(data, relative, 'exec'), namespace)
    return module


def _frozen(value):
    if type(value) is tuple:
        return all(_frozen(item) for item in value)
    return type(value) in _SCALARS


def _outcome(function, case):
    try:
        return True, function(*case)
    except Exception as error:  # reported as an outcome; never agrees with anything
        return False, type(error).__name__


def _same(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is tuple:
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return type(left) in _SCALARS and left == right


def _agree(want, got):
    return want[0] and got[0] and _same(want[1], got[1])


def _json(value):
    if type(value) is tuple:
        return [_json(item) for item in value]
    if type(value) is int and not -2 ** 63 <= value < 2 ** 63:
        return {'integer': str(value)}
    if value is None or type(value) in (bool, int, str):
        return value
    if type(value) is Fraction:
        return {'fraction': [_json(value.numerator), _json(value.denominator)]}
    return {'unsupported': type(value).__name__}


def _outcome_json(outcome):
    returned, value = outcome
    return _json(value) if returned else {'raised': value}


def _example(case, want, got):
    return {'input': _json(case), 'expected': _outcome_json(want), 'actual': _outcome_json(got)}


def _plain(value):
    """Fresh JSON containers, so callers never hold registry aliases."""
    if type(value) in (tuple, list):
        return [_plain(item) for item in value]
    if type(value) is dict:
        return {key: _plain(item) for key, item in value.items()}
    return value


def _descriptor(record):
    implementation_path, implementation_function = record['implementation']
    reference_path, reference_function, independence = record['reference']
    return {
        'schema': FAMILY_SCHEMA, 'id': record['id'], 'title': record['title'],
        'summary': record['summary'], 'syllabus': _plain(record['syllabus']),
        'ontology_classes': _plain(record['ontology_classes']),
        'contract': _plain(record['contract']), 'domain': _plain(record['domain']),
        'implementation': {'path': implementation_path, 'function': implementation_function,
                           'sha256': PINS[implementation_path]},
        'reference': {'path': reference_path, 'function': reference_function,
                      'sha256': PINS[reference_path], 'independence': independence},
        'mutants': [{'id': mutant_id, 'description': text} for mutant_id, text in record['mutants']],
        'sources': [{'citation': citation} for citation in record['sources']],
        'authority': 'none'}


def _result(identifier, status, case_count, *, cases_checked=0, counterexample=None,
            mutants=None, witnesses=None, raised=None, sources=None, scope):
    return {'schema': CHECK_SCHEMA, 'id': identifier, 'status': status,
            'cases_checked': cases_checked, 'case_count': case_count,
            'counterexample': counterexample, 'mutants': dict(mutants or {}),
            'mutant_witnesses': dict(witnesses or {}),
            'mutants_refuted_by_exception': list(raised or ()),
            'sources_sha256': dict(sources or {}), 'scope': scope, 'authority': 'none'}
