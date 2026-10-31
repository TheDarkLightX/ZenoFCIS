"""Real, source-pinned execution of 24 fixed reviewed recipe examples.

This is a bounded demonstration adapter, NOT a code execution service or a
proof checker. Only an exact registered ID crosses the public input boundary.
Every invocation loads the verified bytes it actually executes; no original
research-tree paths, sys.path edits, source caches, or result-file replay occur.
"""
import builtins
import dataclasses
import hashlib
from pathlib import Path
import types

from ._pins import PINS
from ._registry import RECIPES

_ROOT = Path(__file__).resolve().parent
_SCOPE = 'one fixed bounded example; not proof or synthesis admission'
_COMMON_USERS = frozenset(('sequences', 'graphs', 'dynamic', 'greedy'))
_ALLOWED_IMPORTS = frozenset(('itertools', 'heapq', 'collections', 'dataclasses'))
_ADAPTER_FILES = ('__init__.py', '_registry.py', '_pins.py')
# Bound to the imported implementation, not to whichever bytes are on disk later.
_ADAPTER_SNAPSHOT = tuple((name, hashlib.sha256((_ROOT / name).read_bytes()).hexdigest())
                          for name in _ADAPTER_FILES)


def _adapter_unchanged():
    try:
        return all(not (_ROOT / name).is_symlink()
                   and not _ROOT.is_symlink()
                   and hashlib.sha256((_ROOT / name).read_bytes()).hexdigest() == digest
                   for name, digest in _ADAPTER_SNAPSHOT)
    except OSError:
        return False


def _adapter_identity():
    return [{'path': name, 'sha256': digest} for name, digest in _ADAPTER_SNAPSHOT]


def _adapter_refusal(identifier, *, executed=False):
    return {'id': identifier, 'fixture_id': 'fixed-1', 'scope': _SCOPE,
            'authority': 'none', 'status': 'source_changed', 'equal': False,
            'executed': executed, 'output': None, 'reference': None, 'fixture': None,
            'reason': 'imported adapter identity no longer matches disk',
            'source': {'files': [], 'adapter_files': _adapter_identity()}}


def _recipe(identifier):
    if type(identifier) is not str:
        raise ValueError('recipe id must be an exact string')
    for record in RECIPES:
        if record[0] == identifier:
            return record
    raise ValueError('unknown recipe id')


def _dependencies(module):
    return ('common', module) if module in _COMMON_USERS else (module,)


def _verified_bytes(module):
    """Read once, hash those bytes, and execute only those same bytes later."""
    expected = PINS[module]
    path = _ROOT / expected['path']
    # Symlinks are not allowed to redirect a supposedly private source closure.
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('source_changed')
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ValueError('source_changed') from exc
    if hashlib.sha256(data).hexdigest() != expected['sha256']:
        raise ValueError('source_changed')
    return data


def _load(verified):
    """Load fixed trusted modules with a local common-import binding.

    No global sys.modules registration or import-path alteration is needed.
    Imported stdlib modules are the host trust base, not vendored proof objects.
    Full unchanged source files preserve original review identities. Their
    enumerators, oracles, and mutants are never selected by this adapter.
    """
    modules = {}
    for name, data in verified:
        module = types.ModuleType('known_recipe_examples.reviewed.' + name)
        def local_import(import_name, globals=None, locals=None, fromlist=(), level=0):
            if level != 0:
                raise ImportError('relative imports are not in this closure')
            if import_name == 'common':
                return modules['common']
            if import_name not in _ALLOWED_IMPORTS:
                raise ImportError('import is not in the reviewed closure')
            return builtins.__import__(import_name, globals, locals, fromlist, level)
        namespace = vars(module)
        namespace['__builtins__'] = dict(vars(builtins), __import__=local_import)
        namespace['__file__'] = PINS[name]['path']
        exec(compile(data, PINS[name]['path'], 'exec'), namespace)
        modules[name] = module
    return modules


def _json(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {field.name: _json(getattr(value, field.name))
                for field in dataclasses.fields(value)}
    if type(value) in (tuple, list):
        return [_json(item) for item in value]
    if type(value) is dict:
        return {key: _json(item) for key, item in value.items()}
    if value is None or type(value) in (int, str, bool):
        return value
    raise TypeError('unsupported example output type')


def _same(left, right):
    """Semantic equality preserves exact types (not True == 1)."""
    if type(left) is not type(right):
        return False
    if type(left) is tuple:
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return left == right


def inventory():
    """Return fresh metadata only; this does not execute algorithms."""
    unchanged = _adapter_unchanged()
    result = []
    for identifier, module, function, args, expected, projection, rationale in RECIPES:
        status = 'executable' if unchanged else 'source_changed'
        try:
            for dependency in _dependencies(module):
                _verified_bytes(dependency)
        except ValueError:
            status = 'source_changed'
        result.append({'id': identifier, 'title': identifier,
                       'status': status, 'executable': status == 'executable',
                       'fixture_id': 'fixed-1', 'scope': _SCOPE})
    if not _adapter_unchanged():
        for row in result:
            row.update(status='source_changed', executable=False)
    return result


def run_example(identifier):
    """Execute one fixed fixture, compare independent expected semantics.

    Source mismatch refuses BEFORE loading any dependency. Unknown IDs and
    non-string IDs raise ValueError. No args, paths, functions, or code can be
    supplied by callers. Metadata/output containers are fresh, JSON-safe copies.
    """
    if type(identifier) is not str:
        raise ValueError('recipe id must be an exact string')
    if not _adapter_unchanged():
        return _adapter_refusal(identifier)
    identifier, name, function, args, expected, projection, rationale = _recipe(identifier)
    dependencies = _dependencies(name)
    source = {'files': [dict(PINS[dependency]) for dependency in dependencies],
              'adapter_files': _adapter_identity(),
              'stdlib_trust_base': sorted(_ALLOWED_IMPORTS)}
    result = {'id': identifier, 'fixture_id': 'fixed-1', 'scope': _SCOPE,
              'authority': 'none', 'source': source, 'projection': projection,
              'fixture': {'arguments': _json(args), 'expected_reason': rationale},
              'reference': _json(expected), 'reference_kind': 'independent hand-calculated fixed fixture',
              'equal': False, 'status': 'source_changed', 'output': None,
              'executed': False}
    try:
        verified = tuple((dependency, _verified_bytes(dependency)) for dependency in dependencies)
    except ValueError:
        return result
    if not _adapter_unchanged():
        return _adapter_refusal(identifier)
    modules = _load(verified)
    if not _adapter_unchanged():
        return _adapter_refusal(identifier)
    module = modules[name]
    raw = getattr(module, function)(*args)
    output = raw
    if projection == 'batch':
        output = (raw.status, raw.positions)
    elif projection == 'distances':
        output = (raw.status, raw.distances, raw.reason)
    elif projection == 'scc':
        output = (raw.status, raw.components, raw.vertex_component, raw.edges)
    elif projection == 'persistent':
        original = raw
        updated = module.assign(original, 1, 5)
        output = ('ok', module.query(original, 0, 4), module.query(updated, 0, 4),
                  module.query(original, 1, 3), module.query(updated, 1, 3),
                  module.query(original, 0, 4))
        raw = {'old_version': original, 'updated_version': updated,
               'semantic_observations': output}
        result['fixture']['operations'] = [['assign', 1, 5], ['query-old',0,4],
                ['query-new',0,4], ['query-old',1,3], ['query-new',1,3], ['query-old',0,4]]
    if not _adapter_unchanged():
        return _adapter_refusal(identifier, executed=True)
    equal = _same(output, expected)
    result.update(executed=True, output=_json(output), raw_output=_json(raw),
                  equal=equal,
                  status='example-agreement' if equal else 'example-mismatch')
    return result
