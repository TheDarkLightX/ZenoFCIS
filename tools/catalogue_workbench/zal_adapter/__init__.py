"""In-tree ZAL ontology frontend; finite algorithm semantics belong to the host.

The workbench executes the repository's own `integrations/zal/zal_notation` package, the frontend that the ZAL
CLI and MCP tools import, instead of a vendored copy. It binds the SHA-256 of every module file of that package
loaded at import, plus the git blob identities of the four frontend files, and refuses if any of those files
changes on disk after import. Hashes bind bytes, not origin, and are not loaded-bytecode attestation.

The bytes bound are the ones present at import: the package is part of this repository's reviewed tree, and unlike
the vendored copy the adapter does not compare them with a separately reviewed pin list. A `zal_notation` package
imported from anywhere else before this adapter is refused. Only a copy of the adapter placed outside a checkout
(as one test does) loads the package from the import path, and its identity then says so.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
ZAL_ROOT = ROOT.parents[2] / 'integrations' / 'zal'
FRONTEND_FILES = ('core.py', 'ontology.py', 'ontology_cnl.py', 'LICENSE')
GOALS = {'membership': 'MembershipGoal', 'first-original-index': 'FirstOriginalIndexGoal',
         'batch-lower-bounds': 'BatchLowerBoundsGoal', 'graph-reachability': 'GraphReachabilityGoal'}
TITLES = {'membership': 'Sequence membership', 'first-original-index': 'First original index',
          'batch-lower-bounds': 'Batch lower bounds · reorder, search, restore',
          'graph-reachability': 'Graph reachability · quotient and index'}
SHAPES = {'membership': 'FiniteSequenceQuery', 'first-original-index': 'FiniteSequenceQuery',
          'batch-lower-bounds': 'FiniteSequenceBatch', 'graph-reachability': 'FiniteGraphQueryBatch'}


class AdapterError(ValueError):
    """Unsupported request or invalid/incomplete ZAL classification."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _git_blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


IN_TREE_PACKAGE = (ZAL_ROOT / 'zal_notation').resolve()


def _package_root(module):
    return Path(module.__file__).resolve().parent


def _load_frontend():
    """Load exactly the in-tree zal_notation package, without adding integrations/zal to sys.path.

    That directory also holds generic module names (server, run, mcp) that would shadow the workbench's own
    modules. A package already imported is reused only if it is the in-tree one. When this adapter is not inside a
    checkout (a test copies it elsewhere), the package comes from the import path and the identity says so.
    """
    initializer = ZAL_ROOT / 'zal_notation' / '__init__.py'
    if 'zal_notation' in sys.modules:
        module = sys.modules['zal_notation']
        if initializer.is_file() and _package_root(module) != IN_TREE_PACKAGE:
            raise ImportError('a zal_notation package from outside this repository is already imported')
        return module
    if not initializer.is_file():
        return importlib.import_module('zal_notation')
    spec = importlib.util.spec_from_file_location('zal_notation', initializer,
                                                  submodule_search_locations=[str(initializer.parent)])
    module = importlib.util.module_from_spec(spec)
    sys.modules['zal_notation'] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop('zal_notation', None)
        raise
    return module


try:
    zal_notation = _load_frontend()
    from zal_notation.core import NotationError  # noqa: F401  (re-exported for callers)
    from zal_notation.ontology import classify_ontology, replay_ontology
    from zal_notation.ontology_cnl import parse_ontology_cnl
except ImportError as error:
    raise AdapterError('the in-tree ZAL frontend (integrations/zal/zal_notation) is not importable: '
                       + str(error)) from error

PACKAGE_ROOT = _package_root(zal_notation)
IN_TREE = PACKAGE_ROOT == IN_TREE_PACKAGE
# Exactly the package modules loaded now. Parsing, classification and replay load no further modules.
LOADED_MODULES = tuple(sorted(name for name, module in sys.modules.items()
                              if (name == 'zal_notation' or name.startswith('zal_notation.'))
                              and getattr(module, '__file__', None)))


def _module_path(name):
    return Path(sys.modules[name].__file__).resolve()


def _files():
    files = {'adapter': {str(p.relative_to(ROOT)): _sha(p.read_bytes()) for p in sorted(ROOT.rglob('*.py'))},
             'zal_modules': {}, 'frontend_git_blobs': {}}
    for name in LOADED_MODULES:
        path = _module_path(name)
        if not path.is_relative_to(PACKAGE_ROOT):
            raise AdapterError('a loaded ZAL module lies outside its package: ' + name)
        files['zal_modules'][name] = _sha(path.read_bytes())
    for filename in FRONTEND_FILES:
        files['frontend_git_blobs'][filename] = _git_blob((PACKAGE_ROOT / filename).read_bytes())
    return files


_INITIAL_FILES = _files()


def identity():
    current = _files()
    if current != _INITIAL_FILES:
        raise AdapterError('Adapter or ZAL files changed since import; restart and review before use')
    return {'schema': 'zenofcis.zal-adapter-identity/2',
            'integration': ('executed-in-tree-zal-notation-package' if IN_TREE
                            else 'executed-zal-notation-package-from-import-path'),
            'package': 'integrations/zal/zal_notation' if IN_TREE else 'import path (adapter outside a checkout)',
            'zal_package_version': getattr(zal_notation, '__version__', None),
            'frontend_git_blobs': dict(current['frontend_git_blobs']),
            'loaded_module_sha256': dict(current['zal_modules']),
            'runtime_source_sha256': dict(current['adapter']),
            'attestation': 'file hashes, not loaded-bytecode attestation'}


def _source(example_id):
    goal = GOALS[example_id]
    shape = SHAPES[example_id]
    source = f'''Ontology "zenofcis.catalogue.{example_id}" version 1.
Description "Routing hints only; finite algorithm semantics and input checks are independent.".
Class "FiniteSequenceQuery".
Class "FiniteSequenceBatch".
Class "FiniteGraphQueryBatch".
Class "BatchLowerBoundsGoal".
Class "GraphReachabilityGoal".
Class "NeedsQueryOrderPreservation".
Class "NeedsVertexMapping".
Class "ExactIntegers".
Class "MembershipGoal".
Class "FirstOriginalIndexGoal".
Class "NeedsSearch".
Class "RequiresSorted".
Class "PreservesOriginalIndex".
Class "NeedsOriginalIndex".
Individual "request".
Individual "binary-search".
Individual "indexed-sort".
Axiom "search-routing": every "FiniteSequenceQuery" is "NeedsSearch".
Axiom "batch-search-routing": every "FiniteSequenceBatch" is "NeedsSearch".
Axiom "graph-search-routing": every "FiniteGraphQueryBatch" is "NeedsSearch".
Axiom "batch-order-routing": every "BatchLowerBoundsGoal" is "NeedsQueryOrderPreservation".
Axiom "graph-mapping-routing": every "GraphReachabilityGoal" is "NeedsVertexMapping".
Axiom "index-routing": every "FirstOriginalIndexGoal" is "NeedsOriginalIndex".
Fact "request-shape": "request" is "{shape}".
Fact "integer-domain": "request" is "ExactIntegers".
Fact "request-goal": "request" is "{goal}".
Fact "search-precondition": "binary-search" is "RequiresSorted".
Fact "index-preservation": "indexed-sort" is "PreservesOriginalIndex".
'''
    return source


def examples():
    return [{'id': key, 'title': TITLES[key],
             'zal_source': _source(key), 'description': 'Actual ZAL controlled-English ontology; separate exhaustive finite host checker.',
             'source_format': 'ZAL controlled English / zal.ontology/positive-rl/1'} for key in GOALS]


def parse_contract(source, example_id):
    before = identity()
    if type(example_id) is not str or example_id not in GOALS:
        raise AdapterError('Unsupported finite host example')
    if type(source) is not str:
        raise AdapterError('ZAL source must be text')
    try:
        document = parse_ontology_cnl(source)
        classification = classify_ontology(document)
        replay = replay_ontology(document, classification)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise AdapterError(str(error)) from error
    if document['id'] != 'zenofcis.catalogue.' + example_id or document['version'] != 1:
        raise AdapterError('ZAL document identity/version does not match selected host example')
    if classification['status'] != 'classified' or not replay['matches_replay']:
        raise AdapterError('ZAL classification incomplete, inconsistent, unsupported, or not replayable')
    types = set(classification['types'].get('request', []))
    required = {SHAPES[example_id], 'ExactIntegers', GOALS[example_id], 'NeedsSearch'}
    if example_id == 'first-original-index':
        required.add('NeedsOriginalIndex')
    if example_id == 'batch-lower-bounds':
        required.add('NeedsQueryOrderPreservation')
    if example_id == 'graph-reachability':
        required.add('NeedsVertexMapping')
    if not required <= types:
        raise AdapterError('Required routing classes not derived (absence means unknown)')
    if (set(GOALS.values()) - {GOALS[example_id]}) & types:
        raise AdapterError('Ambiguous host goal selection')
    if identity() != before:
        raise AdapterError('Adapter identity changed during request')
    source_hash = _sha(source.encode('utf-8'))
    return {'schema': 'zenofcis.zal-routing-contract/1', 'source_sha256': source_hash,
            'adapter_identity': before, 'example_id': example_id, 'requirements': sorted(types),
            'ontology': document, 'ontology_digest': classification['ontology_digest'],
            'classification': classification,
            'ontology_receipt': {'source_sha256': source_hash, 'adapter_identity': before, 'replay': replay},
            'behavioral_authority': 'none',
            'scope': ['Real in-tree ZAL parser, positive-RL classifier and fresh replay executed.',
                      'Classification guides candidate routing; declared properties are not trusted behavioral preconditions.',
                      'Finite host examples define their own domain and reference semantics; this is not general ZAL algorithm lowering.',
                      'Missing facts remain unknown; no native-code execution or speed/novelty claim.']}
