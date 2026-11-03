"""One inspectable index over every library the workbench can see, with its evidence re-established when listed.

Each source stays authoritative for its own entries. The index stores no verdict: whenever it lists entries it
re-establishes their evidence, and every evidence item names its basis:
- rechecked-now: the check ran during this call (recipe fixtures and finite checks, family finite checks, kernel
  decoded-machine checks with the planted wrong kernels, idiom checks and 64-bit vector tests, a bounded search for
  each built-in goal, and every goal's unpruned independent scan);
- bound-record: a recorded result whose source binding was verified during this call: the evaluation report of
  the plugin goals (bound to the current source identity and its own plan, results and script digests), and the
  check record `catalogue/check_record.json` for the slow checks (recipe finite checks, about 2 s; family finite
  checks, about 35 s; idiom solver and small-width checks, about 55 s; kernel calling-convention obligations and
  native runs), bound to the SHA-256 of every file each check read and, for idioms and kernels, the Z3 version. A
  native run is compared by `--verify` only on an x86-64 Linux host. The record is made in a fresh Python process
  that notes the bytes of every checker file it loads and refuses a file changed since, so it binds the checker
  bytes that actually ran. A listing uses a recorded result only for files the check itself would admit (no
  symlinked file or parent directory);
- recorded: an observation that rerunning would replace rather than confirm (palette effectiveness, paired timing),
  with its date and any drift since it was recorded (checker or recorder sources, and for palettes the library
  costs). A palette must pass the palette tool's own validation and a timing summary its own controls and
  intervals, or its file is refused; a palette measured against library costs that changed since is stale and
  shows no counts, though each drifted outcome must still pass the outcome check against the cost it records (a
  gone entry's target, shape and objective excepted), and a timing mode is shown classified only when both of its
  controls passed;
- declared: what an entry is, not evidence that it is correct (composition operators).
A recheck that does not pass turns its item into `refuted`, `not-established` or `stale`, with the reason. Only
items in a strong state with basis rechecked-now or bound-record count toward syllabus coverage, and only from
entries none of whose rechecked-now or bound-record items of the entry's own check (search or evaluation, finite,
fixture, decoded, solver-64) is refuted, not established or stale, and none of whose rechecked-now or bound-record
items of any check is refuted (a negative control's expected refutation excepted). A listing reads a kernel's
calling-convention obligations and native run from the check record; paired timing is a further check. `entry`
reruns one entry's checks live, including the plugin goals' bounded search (instead of their workload report) and
a kernel's calling-convention obligations, and `recheck` also runs a kernel natively. `cli.py record-checks
--verify` reruns every recorded check and compares it with the record; the acceptance scenario runs it, so a
committed record that a fresh run contradicts fails acceptance.

Every evidence item names the check that produced it, and an item whose check caught planted or known-wrong cases in
the same run carries them as `controls` (mutants, planted wrong kernels, negative-control idioms, refuted plans).
Each verified entry also carries a quality grade (`catalogue/quality.py`): a level from 0 (not established) to 4
(assured), read off its evidence with the criteria behind it and the next unmet one.

A source that cannot be read is reported in the source status, file by file where possible, and never hides the
other sources, except that a kernel file the palette tool cannot read refuses every palette, because that tool
validates each palette against the whole kernel library, and a planted-kernel file (`catalogue/planted_kernels.json`)
that cannot be read refuses the kernel source, because no kernel check could then be shown able to fail. An idiom
file the idiom tool cannot read also counts as a negative control that was not caught. Appearing here confers no
authority: the index never admits, publishes or ranks anything, and a missing fact stays unknown.

Sources:
- registered goals and composition operators: core.engine (closed finite grammar, whole-plan finite checks)
- recipe examples: known_recipe_examples (pinned sources, one fixed fixture each) and recipe_checks
- algorithm families: algorithm_families (exhaustive comparison with a separately written reference)
- machine kernels: test-data/machine-code/{kernels,memory-kernels,u256-kernels} (rechecked by the machine-code tool)
- idioms: test-data/machine-code/idioms (64-bit solver check and small-width exhaustive check)
- palettes: test-data/machine-code/palettes (search effectiveness recorded at a stated budget)
- paired timing: test-data/machine-code/performance/*/summary.json (timing campaigns with their calibration status, bound to kernel bytes)
- syllabus: catalogue/syllabus_adm2.json (the declared denominator for coverage)
"""
from __future__ import annotations

import copy
from fractions import Fraction
import hashlib
import importlib
import itertools
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from core import engine
import zal_adapter

from . import quality

HERE = Path(__file__).resolve().parent
WORKBENCH = HERE.parent
REPOSITORY = WORKBENCH.parents[1]
MACHINE = REPOSITORY / 'test-data' / 'machine-code'
TOOLS = REPOSITORY / 'tools'
SCHEMA = 'zeno-fcis/catalogue-entry/1'
KINDS = ('goal', 'operator', 'recipe', 'family', 'kernel', 'idiom', 'palette')
EVIDENCE_STATES = {
    'finite-checked': 'Exhaustive agreement with a reference over the stated finite domain only; the scope names '
                      'the reference.',
    'example-agreement': 'One fixed fixture agreed with the expected output stored with it; not exhaustive.',
    'solver-proved': 'An SMT solver found no counterexample at the stated width; solver-attested, not a proof '
                     'certificate.',
    'decoded-machine-checked': 'Exact bytes decoded and checked equivalent under the registered ISA model for all '
                               'inputs.',
    'abi-qualified': 'Calling-convention obligations A-01 to A-07 hold for the exact bytes.',
    'native-tested': 'Executed on this host for the stated vectors; host-scoped, not a proof.',
    'vector-tested': 'Both sides evaluated with exact integer arithmetic on the stated vectors; a test, not a proof.',
    'measured': 'An observation at a stated budget, host or date; rerunning gives a new observation, not a proof.',
    'refuted': 'A concrete counterexample exists: a negative control, or a recheck that found one.',
    'not-established': 'The check ran and did not establish the property (unknown, inconclusive or refused); see '
                       'the reason.',
    'stale': 'The evidence belongs to other bytes or another source revision; recheck before relying on it.',
    'component-only': 'Executable component; only whole-plan checks decide correctness.',
}
BASES = {
    'rechecked-now': 'The check ran during this call.',
    'bound-record': 'A recorded result whose binding to the current sources was verified during this call.',
    'recorded': 'An observation; rerunning would replace it, not confirm it.',
    'declared': 'What the entry is; not evidence that it is correct.',
}
CHECKS = {
    'search': 'bounded search of whole plans, each checked case by case against the registered reference',
    'evaluation': "a plugin goal's evaluation report: whole plans checked against the registered reference",
    'independent-scan': 'every typed plan on every domain case, unpruned, against separately written specifications',
    'larger-tests': "a plugin goal's frozen larger experiment against an independent reference",
    'component': 'a typed composition component; only whole plans are checked',
    'finite': 'exhaustive comparison with a reference over a stated finite domain',
    'fixture': 'one fixed fixture against the expected output stored with it',
    'decoded': 'the exact bytes decoded and checked under the registered ISA model',
    'calling-convention': 'calling-convention obligations A-01 to A-07',
    'native': 'native execution of the exact bytes against an integer reference',
    'timing': 'calibrated paired timing against GCC -O2',
    'solver-64': 'an SMT check at 64 bits',
    'small-width': 'concrete evaluation of both sides at a small width',
    'concrete-64': 'concrete evaluation of both sides at 64 bits on edge and pseudo-random vectors',
    'expected-counterexample': 'a negative control, which must be refuted',
    'effectiveness': 'palette search effectiveness on the library problems',
}
STRONG = {'finite-checked', 'solver-proved', 'decoded-machine-checked'}
ESTABLISHED = {'rechecked-now', 'bound-record'}
NOT_CHECKED_AGAINST = ['owner-local-91-entry-idiom-catalogue']
KERNEL_DIRECTORIES = ('kernels', 'memory-kernels', 'u256-kernels')
SOURCES = ('goals', 'operators', 'recipes', 'families', 'kernels', 'idioms', 'palettes', 'timing')
SIGNED_OPERATIONS = {'slt', 'sle', 'ashr'}
UNSIGNED_OPERATIONS = {'ult', 'ule', 'lshr'}
# Syllabus placements of the existing goals and recipe examples. Only clear placements are listed.
GOAL_SYLLABUS = {'membership': ['adm2-14.2'], 'first-original-index': ['adm2-14.2'],
                 'batch-lower-bounds': ['adm2-14.2'], 'graph-reachability': ['adm2-15.5']}
RECIPE_SYLLABUS = {
    'algo.lower-bound.v1': ['adm2-14.2'], 'algo.stable-merge-sort.v1': ['adm2-14.1'], 'algo.bfs.v1': ['adm2-15.4'],
    'algo.topological-sort.v1': ['adm2-15.2'], 'algo.dijkstra.v1': ['adm2-15.4'],
    'algo.kruskal-forest.v1': ['adm2-15.3'], 'algo.lcs-length.v1': ['adm2-18.8'],
    'algo.edit-distance.v1': ['adm2-18.4'], 'algo.zero-one-knapsack.v1': ['adm2-13.10'],
    'algo.interval-scheduling.v1': ['adm2-14.9'], 'algo.integer-power.v1': ['adm2-13.9'],
    'upper_bound_sorted_integer_tuple': ['adm2-14.2'], 'equal_range_count_membership_composition': ['adm2-14.2'],
    'monotone-batch-lower-bound': ['adm2-14.2'], 'thresholded-unit-levenshtein': ['adm2-18.4'],
    'zero-one-bfs': ['adm2-15.4'], 'strong-components-condensation': ['adm2-15.1'],
    'bellman-ford-negative-weights': ['adm2-15.4']}
KERNEL_SYLLABUS = {'add128-x86': ['adm2-13.9'], 'add128-rv64i': ['adm2-13.9'], 'sub128-x86': ['adm2-13.9'],
                   'u256-add-x86': ['adm2-13.9'], 'u256-sub-x86': ['adm2-13.9'],
                   'u256-ult-x86': ['adm2-13.9'], 'u256-slt-x86': ['adm2-13.9']}
OPERATOR_CLASSES = {'values': ['SequenceInput'], 'pairs': ['SequenceInput', 'PreservesOriginalIndex'],
                    'optional_pair': ['SequenceInput', 'PreservesOriginalIndex'], 'batch': ['SequenceInput'],
                    'indexed_queries': ['SequenceInput', 'PreservesOriginalIndex'],
                    'ordered_queries': ['NondecreasingQueries'], 'ranked_queries': ['SequenceInput'],
                    'graph_queries': ['GraphInput'], 'adjacency_queries': ['GraphInput'], 'dag_queries': ['GraphInput'],
                    'reachability_index': ['GraphInput'], 'labelled_answers': ['GraphInput']}
# Positive-RL axioms used for explainable filtering. They relate vocabulary only; they establish no behavior.
AXIOMS = (('SortedSequence', 'SequenceInput'), ('NondecreasingQueries', 'SequenceInput'),
          ('WeightedGraphInput', 'GraphInput'), ('TargetX86_64', 'MachineTarget'), ('TargetRV64I', 'MachineTarget'),
          ('UnsignedModular64', 'ModularArithmetic'), ('SignedModular64', 'ModularArithmetic'),
          ('MachineKernel', 'CheckedArtifact'), ('MachineIdiom', 'CheckedArtifact'),
          ('AlgorithmFamily', 'AlgorithmicKnowledge'), ('RecipeExample', 'AlgorithmicKnowledge'),
          ('RegisteredGoal', 'AlgorithmicKnowledge'))
NAME = re.compile(r'[a-z0-9][a-z0-9._-]{0,127}')


class CatalogueError(ValueError):
    """A source entry is malformed or a request is outside the index."""


class _Absent(Exception):
    """An optional source directory or package is not present in this checkout."""


def _entry(kind, name, title, summary, contract, evidence, classes, syllabus=(), sources=(), links=None,
           dedup=None, further=()):
    if kind not in KINDS or type(name) is not str or not NAME.fullmatch(name):
        raise CatalogueError(f'invalid catalogue name for {kind}: {name!r}')
    for item in evidence:
        if item['state'] not in EVIDENCE_STATES or item['basis'] not in BASES or item['check'] not in CHECKS:
            raise CatalogueError('unknown evidence check, state or basis ' + repr(
                (item['check'], item['state'], item['basis'])))
    return {'schema': SCHEMA, 'id': f'{kind}:{name}', 'kind': kind, 'title': title, 'summary': summary,
            'contract': contract, 'evidence': list(evidence), 'further_checks': list(further),
            'ontology_classes': sorted(set(classes)), 'syllabus': sorted(set(syllabus)), 'sources': list(sources),
            'links': links or {},
            'dedup': dedup or {'checked_against': [], 'not_checked_against': list(NOT_CHECKED_AGAINST)},
            'quality': None, 'authority': 'none'}


def _evidence(check, state, scope, recheck=None, basis='rechecked-now', reason=None, controls=None):
    """One evidence item. `controls` counts the planted or known-wrong cases the same check run caught:
    {'caught': n, 'of': m or None when there is no fixed number, 'what': description}."""
    item = {'check': check, 'state': state, 'meaning': EVIDENCE_STATES[state], 'scope': scope, 'basis': basis,
            'recheck': recheck}
    if reason:
        item['reason'] = str(reason)[:300]
    if controls is not None:
        item['controls'] = controls
    return item


def _further(name, command, scope):
    return {'name': name, 'command': command, 'scope': scope}


def _read_json(path):
    if path.is_symlink():
        raise CatalogueError('symlinked catalogue source refused: ' + path.name)
    return json.loads(path.read_text())


def _relative(path):
    resolved = path.resolve()
    if not resolved.is_relative_to(REPOSITORY.resolve()):
        raise CatalogueError('catalogue source outside the repository refused: ' + path.name)
    return str(resolved.relative_to(REPOSITORY.resolve()))


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def syllabus():
    value = _read_json(HERE / 'syllabus_adm2.json')
    if value.get('schema') != 'zeno-fcis/catalogue-syllabus/1' or len(value.get('problems', ())) != 75:
        raise CatalogueError('syllabus identity invalid')
    return value


def _machine_module(name):
    """A module of tools/machine_code or tools/machine_qualification, imported under its package name."""
    tools = str(TOOLS)
    if tools not in sys.path:
        sys.path.append(tools)  # appended, never ahead of the workbench's own modules
    return importlib.import_module(name)


# ------------------------------------------------------------------------------------------------- check record

RECORD = HERE / 'check_record.json'
RECORD_SCHEMA = 'zeno-fcis/catalogue-check-record/1'
RECORDED_SOURCES = ('recipes', 'families', 'idioms', 'kernels')


def _digests(files):
    """{label: SHA-256} of the named files. A file that is a symlink or sits in a symlinked directory (both pinned
    loaders refuse either) or cannot be read gets a marker that never matches."""
    found = {}
    for label, path in sorted(files.items()):
        try:
            found[label] = 'symlink' if path.is_symlink() or path.parent.is_symlink() else _sha256(path.read_bytes())
        except OSError:
            found[label] = 'unreadable'
    return found


def _recipe_inputs(identifier):
    import known_recipe_examples as adapter
    import recipe_checks
    name, _ = recipe_checks.CHECKS[identifier]
    paths = [adapter.PINS[dependency]['path'] for dependency in adapter._dependencies(name)]
    return _digests({'known_recipe_examples/' + path: adapter._ROOT / path for path in paths})


def _family_inputs(families, descriptor):
    """Digests of a family's implementation and reference, read by the family checker's own reader, so a file it
    refuses (a symlink, a symlinked directory, an unreadable file) never matches a recorded digest."""
    found = {}
    for side in ('implementation', 'reference'):
        relative = descriptor[side]['path']
        found['algorithm_families/' + relative] = families._read(relative)[1] or 'refused'
    return dict(sorted(found.items()))


def _idiom_inputs(path):
    return _digests({'entry': path})


def _kernel_inputs(path):
    return _digests({'entry': path})


def _kernel_files():
    """Every kernel entry file the index reads, as (record key, path); symlinks are left to the listing to refuse."""
    found = []
    for directory in KERNEL_DIRECTORIES:
        folder = MACHINE / directory
        if folder.is_dir():
            found += [(f'{directory}/{path.stem}', path) for path in sorted(folder.glob('*.json'))
                      if not path.is_symlink()]
    return found


def _kernel_result(value):
    """Calling-convention obligations and, on an x86-64 host, native execution of one kernel entry."""
    abi = _machine_module('machine_qualification.abi')
    native = _machine_module('machine_code.native')
    problem, code = value['problem'], bytes.fromhex(value['code_hex'])
    gate = abi.obligations(problem, code)
    result = {'abi': gate['status'],
              'abi_failed': sorted(name for name, item in gate.get('obligations', {}).items()
                                   if item.get('status') != 'passed')}
    if problem['target'] not in native.X86_TARGETS:
        return dict(result, native='not-run', native_reason='needs RV64I execution', vectors=0)
    unsupported = native.unsupported_host()
    if unsupported:
        return dict(result, native='not-run', native_reason=unsupported, vectors=0)
    with tempfile.TemporaryDirectory(prefix='zeno-record-native-') as work:
        run = native.execute(problem, code, Path(work) / 'run', value['name'])
    return dict(result, native=run['status'], native_reason=None, vectors=run.get('vectors', 0))


def _shared_files(source, modules=()):
    """{label: path} of the Python files every check of one source runs: its checker and adapter, for idioms the
    machine-code modules the idiom tool loaded, and for kernels every machine-code file and the calling-convention
    gate (more than one kernel check loads, so a change to any of them makes the kernel records stale)."""
    if source == 'recipes':
        import known_recipe_examples as adapter
        files = {'recipe_checks.py': WORKBENCH / 'recipe_checks.py'}
        files.update({f'known_recipe_examples/{n}': adapter._ROOT / n for n in adapter._ADAPTER_FILES})
        return files
    if source == 'families':
        root = Path(importlib.import_module('algorithm_families').__file__).resolve().parent
        return {f'algorithm_families/{n}': root / n for n in ('__init__.py', 'registry.py', 'pins.py')}
    if source == 'kernels':  # every checker, decoder and native-execution file, and the calling-convention gate
        files = {'machine_code/' + path.name: path for path in sorted((TOOLS / 'machine_code').glob('*.py'))}
        for name in ('__init__.py', 'abi.py'):  # the gate and its package file, which importing the gate runs
            files['machine_qualification/' + name] = TOOLS / 'machine_qualification' / name
        return files
    idioms = importlib.import_module('idioms')
    files = {'idioms.py': Path(idioms.__file__).resolve()}
    files.update({'machine_code/' + name: REPOSITORY / 'tools' / 'machine_code' / name for name in modules})
    return files


def _shared_inputs(source, modules=()):
    """Digests of the files every check of one source reads: its checker and adapter, and for idioms and kernels
    the Z3 version."""
    found = _digests(_shared_files(source, modules))
    if source in ('idioms', 'kernels'):
        import z3
        found['z3'] = z3.get_version_string()
    return found


def _idiom_modules(idioms):
    """The machine-code files the idiom tool has loaded under its private package name."""
    prefix = idioms._PACKAGE
    return sorted(Path(module.__file__).name for name, module in list(sys.modules.items())
                  if (name == prefix or name.startswith(prefix + '.')) and getattr(module, '__file__', None))


RECORD_SECONDS = 1800
# Run as `python -B -X pycache_prefix=EMPTY_DIR -c _RECORD_PROCESS WORKBENCH CATALOGUE_FILE RESULT_FILE`. The empty
# bytecode cache makes every module the source-file loader imports, the checkers among them, load from its source
# file rather than cached bytecode (frozen and extension modules aside), and the wrapped loader notes the SHA-256 of
# the source bytes it reads, before any checker is imported; a file read twice with different bytes is marked so.
_RECORD_PROCESS = r'''
import hashlib
import importlib.machinery
import json
from pathlib import Path
import sys

loaded = {}
_read = importlib.machinery.SourceFileLoader.get_data


def _noting(self, path):
    data = _read(self, path)
    if str(path).endswith('.py'):
        key, digest = str(Path(path).resolve()), hashlib.sha256(data).hexdigest()
        loaded[key] = digest if loaded.get(key, digest) == digest else 'read twice with different bytes'
    return data


importlib.machinery.SourceFileLoader.get_data = _noting
sys.path[:] = [sys.argv[1]] + [entry for entry in sys.path if entry not in ('', '.', sys.argv[1])]
import catalogue
if Path(catalogue.__file__).resolve() != Path(sys.argv[2]).resolve():
    raise SystemExit('the recording process imported another catalogue module: ' + str(catalogue.__file__))
try:
    result = {'record': catalogue._record_here(loaded)}
except catalogue.CatalogueError as error:
    result = {'refused': str(error)}
Path(sys.argv[3]).write_text(json.dumps(result))
'''


def record_checks():
    """Run every slow check now in a fresh Python process and return the record that binds each result to the exact
    bytes it read, the checker files included: that process loads every checker module from its source file and
    notes the bytes it loaded, and the record is refused when a checker file on disk differs from what ran (changed
    after that process loaded it)."""
    with tempfile.TemporaryDirectory(prefix='zeno-catalogue-record-') as work:
        cache, result = Path(work) / 'bytecode', Path(work) / 'result.json'
        cache.mkdir()
        command = [sys.executable, *['-O'] * sys.flags.optimize, '-B', '-X', f'pycache_prefix={cache}',
                   '-c', _RECORD_PROCESS, str(WORKBENCH), str(WORKBENCH / 'catalogue' / '__init__.py'), str(result)]
        done = subprocess.run(command, cwd=WORKBENCH, capture_output=True, text=True, timeout=RECORD_SECONDS)
        try:
            value = json.loads(result.read_text()) if done.returncode == 0 else None
        except (OSError, ValueError):
            value = None
    if not isinstance(value, dict) or set(value) not in ({'record'}, {'refused'}):
        raise RuntimeError(f'the recording process failed (exit {done.returncode}): {done.stderr.strip()[-600:]}')
    if 'refused' in value:
        raise CatalogueError(value['refused'])
    return value['record']


def _record_here(loaded):
    """The record of every slow check, run in this process. `loaded` maps the resolved path of every Python source
    the import system read in this process to the SHA-256 of those bytes; every checker file must be in it with the
    digest it has on disk now, so the checkers must first be imported after it started (see record_checks). For
    kernels, whose shared files include machine-code files no kernel check imports, a file that no module of this
    process was imported from did not run; its bytes are bound by its digest alone, which must be unchanged."""
    import known_recipe_examples  # noqa: F401 - the adapter must load before its files are hashed
    import recipe_checks
    families = importlib.import_module('algorithm_families')
    idioms = importlib.import_module('idioms')
    record = {'schema': RECORD_SCHEMA, 'authority': 'none', 'python': platform.python_version(),
              'scope': 'Each result was produced by a fresh run of the named check. It is current only while the '
                       'digests of the files that check read (its own inputs and its source\'s shared inputs), and '
                       'for idioms and kernels the Z3 version, still match.',
              'recipes': {}, 'families': {}, 'idioms': {}}
    def unchanged(before, after, what):
        changed = _changed(before, after)
        if changed:
            raise CatalogueError(f'{what} changed while its check was recorded ({", ".join(changed)}); record again')
    shared = {source: _shared_inputs(source, _idiom_modules(idioms)) for source in RECORDED_SOURCES}
    for identifier in recipe_checks.CHECKS:
        inputs = _recipe_inputs(identifier)
        result = recipe_checks.check(identifier)
        unchanged(inputs, _recipe_inputs(identifier), identifier)
        record['recipes'][identifier] = {'inputs_sha256': inputs, 'result': {
            key: result[key] for key in ('status', 'cases_checked', 'expected_count', 'invalid_checked',
                                         'additional_checked', 'mutant')}}
    for descriptor in families.families():
        inputs = _family_inputs(families, descriptor)
        result = families.check(descriptor['id'])
        unchanged(inputs, _family_inputs(families, descriptor), descriptor['id'])
        record['families'][descriptor['id']] = {'inputs_sha256': inputs, 'result': {
            key: result[key] for key in ('status', 'cases_checked', 'case_count', 'mutants')}}
    for path in sorted((MACHINE / 'idioms').glob('*.json')):
        inputs = _idiom_inputs(path)
        result = idioms.check(idioms.load(path))
        unchanged(inputs, _idiom_inputs(path), path.name)
        record['idioms'][path.stem] = {'inputs_sha256': inputs, 'result': {
            key: result[key] for key in ('z3_64', 'witness', 'exhaustive', 'verdict_matches_expected')}}
    record['kernels'], record['kernel_host'] = {}, {'cpu': _cpu(), 'x86_64': platform.machine() == 'x86_64'}
    for key, path in _kernel_files():
        inputs = _kernel_inputs(path)
        result = _kernel_result(json.loads(path.read_text()))
        unchanged(inputs, _kernel_inputs(path), key)
        record['kernels'][key] = {'inputs_sha256': inputs, 'result': result}
    modules = _idiom_modules(idioms)
    record['idiom_machine_code_modules'] = modules
    record['shared_inputs_sha256'] = {source: _shared_inputs(source, modules) for source in RECORDED_SOURCES}
    imported = {str(Path(module.__file__).resolve()) for module in list(sys.modules.values())
                if isinstance(getattr(module, '__file__', None), str)}
    for source in RECORDED_SOURCES:
        after = record['shared_inputs_sha256'][source]
        # Modules loaded during the checks join the idiom list; every file hashed before must still match.
        unchanged(shared[source], {label: after.get(label) for label in shared[source]}, f'the {source} checker')
        for label, path in _shared_files(source, modules).items():
            key = str(path.resolve())
            if (source == 'kernels' and key not in imported and key not in loaded
                    and after[label] not in ('symlink', 'unreadable')):
                continue  # no kernel check imported it, so it did not run; its digest above binds its bytes
            if loaded.get(key) != after[label]:
                raise CatalogueError(f'{label} on disk is not the file this process loaded and ran (changed after '
                                     'loading, loaded before recording began, or symlinked); record again')
    return record


def _cpu():
    try:
        for line in Path('/proc/cpuinfo').read_text().splitlines():
            if line.startswith('model name'):
                return line.split(':', 1)[1].strip()
    except OSError:
        pass
    import platform
    return platform.processor() or platform.machine()


def verify_record():
    """Rerun every recorded check now and compare it, input digests and results alike, with the committed record."""
    committed = _record()
    fresh = record_checks()
    if committed is None:
        return {'schema': 'zeno-fcis/catalogue-record-verification/1', 'status': 'absent', 'differences': [],
                'authority': 'none'}
    differences = []
    native_here = fresh['kernel_host']['x86_64'] and platform.system() == 'Linux'
    for source in RECORDED_SOURCES:
        if committed.get('shared_inputs_sha256', {}).get(source) != fresh['shared_inputs_sha256'][source]:
            differences.append({'source': source, 'id': '*', 'fields': ['shared_inputs_sha256']})
        for key in sorted(set(committed.get(source, {})) | set(fresh[source])):
            old, new = committed.get(source, {}).get(key), fresh[source].get(key)
            if source == 'kernels' and old and new and not native_here:  # native runs are compared only on x86-64
                old = dict(old, result={k: v for k, v in old['result'].items() if not k.startswith('native') and k != 'vectors'})
                new = dict(new, result={k: v for k, v in new['result'].items() if not k.startswith('native') and k != 'vectors'})
            if old != new:
                differences.append({'source': source, 'id': key,
                                    'fields': sorted(f for f in ('inputs_sha256', 'result')
                                                     if (old or {}).get(f) != (new or {}).get(f))})
    if committed.get('idiom_machine_code_modules') != fresh['idiom_machine_code_modules']:
        differences.append({'source': 'idioms', 'id': '*', 'fields': ['idiom_machine_code_modules']})
    return {'schema': 'zeno-fcis/catalogue-record-verification/1',
            'status': 'matches' if not differences else 'differs', 'differences': differences,
            'checked': {source: len(fresh[source]) for source in RECORDED_SOURCES}, 'authority': 'none',
            'scope': 'Every recorded check was rerun now on this checkout and host and compared with the record.'}


def _record():
    if not RECORD.is_file() or RECORD.is_symlink():
        return None
    value = json.loads(RECORD.read_text())
    if value.get('schema') != RECORD_SCHEMA:
        raise CatalogueError('unsupported check record schema')
    return value


def _changed(recorded, current):
    return sorted(label for label in set(recorded) | set(current) if recorded.get(label) != current.get(label))


def _bound(record, source, key, inputs, shared):
    """(recorded result, None) when the record holds a result for exactly these inputs, else (None, reason)."""
    if record is None:
        return None, 'no check record in this checkout; run the entry recheck'
    item = record.get(source, {}).get(key)
    if item is None:
        return None, 'no recorded check for this entry; run the entry recheck'
    changed = (_changed(record.get('shared_inputs_sha256', {}).get(source, {}), shared)
               + _changed(item['inputs_sha256'], inputs))
    if changed:
        return None, 'changed since the recorded check: ' + ', '.join(changed)
    return item['result'], None


# ---------------------------------------------------------------------------------------------------------- goals

def _report_evidence(record, domain, command):
    """Evidence for a plugin goal from its bound workload report: finite-checked only when the report itself says
    that at least one plan qualified on the registered host domain and every qualified plan was found equivalent.
    Its controls count the candidate plans the report refuted on an observation."""
    outcomes = record['finite_outcome_counts']
    qualified = len(record['qualified_candidate_ids'])
    plans = sum(outcomes.values())
    controls = {'caught': outcomes.get('refuted', 0), 'of': None, 'what': _REFUTED_PLANS}
    scope = (f'evaluation report bound to this source identity: {qualified} of {plans} candidate plans qualified '
             f'against the registered reference on all {record["finite_domain"]["case_count"]} cases of the host '
             f'domain; {record["case_count"]} larger workload cases recorded beside it')
    if record['finite_domain'] != domain:
        reason = 'the report\'s host domain differs from the registered domain'
    elif not qualified:
        reason = 'no plan qualified on the host domain'
    elif outcomes.get('equivalent', 0) != qualified:
        reason = f'{qualified} plans are listed as qualified but {outcomes.get("equivalent", 0)} were equivalent'
    else:
        return _evidence('evaluation', 'finite-checked', scope, command, basis='bound-record', controls=controls)
    return _evidence('evaluation', 'not-established', scope, command, basis='bound-record', reason=reason,
                     controls=controls)


def _goal_entries(verify, only=None, live=False):
    """Goal entries. A listing reads the plugin goals' bound workload report; `live` reruns their search instead."""
    examples = {item['id']: item for item in zal_adapter.examples()}
    domains = engine.domains()
    report, report_error = None, None
    if verify and not live and any(goal in engine.PLUGIN_MODULES for goal in engine.GOALS if only in (None, goal)):
        import server
        try:
            report = server.workload_report()
        except Exception as error:  # a stale or missing report makes the plugin goals' evidence stale, nothing more
            report_error = str(error)
    rows = []
    for goal in engine.GOALS:
        if only not in (None, goal):
            continue
        search = ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'search', '--goal', goal]
        here = ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'recheck', '--id', 'goal:' + goal]
        cases = domains[goal]['case_count']
        plugin = goal in engine.PLUGIN_MODULES
        qualified = None
        if not verify:
            evidence = [_evidence('evaluation' if plugin else 'search', 'finite-checked',
                                  f'{cases} cases of the registered finite domain', search, basis='declared')]
        elif plugin and not live:
            if report is None:
                evidence = [_evidence('evaluation', 'stale', 'evaluation report of the plugin goals', search,
                                      basis='bound-record', reason=report_error)]
            else:
                record = report['goals'][goal]
                evidence = [_report_evidence(record, domains[goal], search), _larger_tests(record, search)]
                if evidence[0]['state'] == 'finite-checked':
                    qualified = record['qualified_candidate_ids']
        else:
            result = engine.run_request({'example_id': goal, 'zal_source': examples[goal]['zal_source'],
                                         'max_candidates': 32, 'candidate_id': None})
            refuted = sum(1 for candidate in result['candidates'] if candidate['outcome'] == 'refuted')
            controls = {'caught': refuted, 'of': None, 'what': _REFUTED_PLANS}
            if result['outcome'] == 'equivalent':
                qualified = result['qualified_candidate_ids']
                evidence = [_evidence('search', 'finite-checked', f'a bounded search checked '
                                      f'{result["counts"]["checked"]} plans against the registered reference on all '
                                      f'{cases} cases; at least one agreed on every case', search, controls=controls)]
            else:
                evidence = [_evidence('search', 'not-established', f'bounded search on {cases} cases', search,
                                      reason='search outcome ' + result['outcome'], controls=controls)]
        if verify:
            evidence.append(_independent_scan(goal, qualified, here))
        rows.append(_entry(
            'goal', goal, examples[goal]['title'],
            'Registered host contract with an independent reference observation and an exhaustive finite domain; '
            'ZAL routes a request to it, and whole plans are checked case by case.',
            {'domain': domains[goal], 'routing': 'in-tree ZAL ontology classification (no behavioral authority)'},
            evidence,
            ['RegisteredGoal', 'ExactIntegerArithmetic', 'PureFunction', 'Deterministic']
            + (['GraphInput'] if goal == 'graph-reachability' else ['SequenceInput']),
            GOAL_SYLLABUS.get(goal, ()),
            links={'plans': ['>'.join(plan) for plan in engine.plans(goal)], 'plugin': plugin}))
    return rows, [], {}


_REFUTED_PLANS = 'candidate plans refuted on an observation by the same check (precondition refusals not counted)'
# Statuses of the larger experiment (evaluation/run_evaluation.py) that are counterexamples for an intended plan.
COUNTEREXAMPLE_RUNS = {'MISMATCH', 'INPUT_MUTATED'}


def _independent_scan(goal, qualified, command):
    """The second method for a goal: every typed plan on every case against separately written specifications,
    unpruned and without the engine's search, compared with the plans the first check qualified."""
    import independent_oracle
    scan = independent_oracle.full_check(goal)
    found = sorted(scan['qualified_candidate_ids'])
    scope = (f'all {scan["typed_plans"]} typed plans on all {scan["domain_cases"]} domain cases, unpruned, against '
             'observation specifications written apart from the engine and its plugins')
    if not qualified:
        return _evidence('independent-scan', 'not-established', scope, command,
                         reason='the first check established no qualified plan to compare with')
    extra = sorted(set(qualified) - set(found))
    if extra:  # a plan the first check qualified fails the independent specification
        return _evidence('independent-scan', 'refuted', scope, command,
                         reason='qualified by the first check but not by the scan: ' + ', '.join(extra))
    if found != sorted(qualified):
        return _evidence('independent-scan', 'not-established', scope, command,
                         reason='qualified only by the scan: ' + ', '.join(sorted(set(found) - set(qualified))))
    return _evidence('independent-scan', 'finite-checked', scope + f'; it qualifies the same {len(found)} plans',
                     command)


def _larger_tests(record, command):
    """The frozen larger experiment of a plugin goal's evaluation report (bound with the report)."""
    runs, controls = record['status_counts'], record['control_status_counts']
    matched, inapplicable = runs.get('match', 0), runs.get('inapplicable', 0)
    other = {status: count for status, count in runs.items() if status not in ('match', 'inapplicable')}
    scope = (f'the frozen larger experiment of the evaluation report: {record["case_count"]} workloads, {matched} '
             f'applicable runs of the intended plans, {inapplicable} correctly inapplicable')
    caught = {'caught': controls.get('control_refuted', 0), 'of': sum(controls.values()),
              'what': 'runs of negative-control plans refuted (a control may agree on some workloads)'}
    if set(other) & COUNTEREXAMPLE_RUNS:  # an intended plan disagreed with the reference or changed its input
        return _evidence('larger-tests', 'refuted', scope, command, basis='bound-record',
                         reason='run statuses ' + json.dumps(runs, sort_keys=True), controls=caught)
    if other or not matched:
        return _evidence('larger-tests', 'not-established', scope, command, basis='bound-record',
                         reason='run statuses ' + json.dumps(runs, sort_keys=True), controls=caught)
    return _evidence('larger-tests', 'finite-checked', scope + '; every applicable run matched the independent '
                     'reference', command, basis='bound-record', controls=caught)


def _operator_entries(verify, only=None, live=False):
    rows = []
    for operator in engine.executable_library():
        name = operator['id'].replace('_', '-')
        if only not in (None, name):
            continue
        classes = ['CompositionOperator', 'PureFunction', 'Deterministic', 'ExactIntegerArithmetic']
        classes += OPERATOR_CLASSES.get(operator['input_type'], [])
        if any('ascending' in item for item in operator['requires']):
            classes.append('SortedSequence')
        if operator['negative_control']:
            classes.append('NegativeControl')
        rows.append(_entry(
            'operator', name, operator['title'],
            'Typed composition primitive of the closed grammar' + (
                ' (a deliberate negative control)' if operator['negative_control'] else '') + '.',
            {'input_type': operator['input_type'], 'output_type': operator['output_type'],
             'requires': operator['requires'], 'ensures': operator['ensures']},
            [_evidence('component', 'component-only', 'used inside goals: ' + ', '.join(operator['example_ids']),
                       basis='declared')],
            classes, links={'goals': operator['example_ids'], 'operator_id': operator['id']}))
    return rows, [], {}


# -------------------------------------------------------------------------------------------------------- recipes

def _recipe_finite(checked, scope, command, basis):
    state = {'finite-checked': 'finite-checked', 'mismatch': 'refuted',
             'source-changed': 'stale'}.get(checked['status'], 'not-established')
    controls = ({'caught': int(checked['mutant'] == 'refuted'), 'of': 1, 'what': 'planted mutant refuted'}
                if checked.get('mutant') else None)
    if state == 'finite-checked':
        return _evidence('finite', state, scope + f'; {checked["cases_checked"]} cases, mutant {checked["mutant"]}',
                         command, basis=basis, controls=controls)
    detail = checked['status'] + (f': {checked["counterexample"]}' if checked.get('counterexample') else '')
    return _evidence('finite', state, scope, command, basis=basis, reason=detail, controls=controls)


def _recipe_entries(verify, only=None, live=False):
    import known_recipe_examples
    from known_recipe_examples._registry import RECIPES
    import recipe_checks
    rationale = {record[0]: record[6] for record in RECIPES}
    record = _record() if verify and not live else None
    shared = _shared_inputs('recipes') if record else None
    rows = []
    for row in known_recipe_examples.inventory():
        identifier = row['id']
        name = identifier.lower().replace('_', '-')
        if only not in (None, name):
            continue
        fixture = ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'recipe', '--id', identifier]
        finite = ['python3', '-B', 'tools/catalogue_workbench/recipe_checks.py', '--id', identifier]
        finite_scope = ("every case of the pinned module's own enumerator against the reference function shipped in "
                        'the same pinned module (written with the implementation, not independent), plus its '
                        'invalid inputs and a mutant that must disagree')
        evidence = []
        if not verify:
            if identifier in recipe_checks.CHECKS:
                evidence.append(_evidence('finite', 'finite-checked', finite_scope, finite, basis='declared'))
            evidence.append(_evidence('fixture', 'example-agreement', 'one fixed fixture', fixture, basis='declared'))
        else:
            if identifier in recipe_checks.CHECKS and live:
                evidence.append(_recipe_finite(recipe_checks.check(identifier), finite_scope, finite,
                                               'rechecked-now'))
            elif identifier in recipe_checks.CHECKS:
                result, reason = _bound(record, 'recipes', identifier, _recipe_inputs(identifier), shared)
                evidence.append(_recipe_finite(result, finite_scope + '; recorded check of these exact bytes', finite,
                                               'bound-record') if result else
                                _evidence('finite', 'stale', finite_scope, finite, basis='bound-record',
                                          reason=reason))
            ran = known_recipe_examples.run_example(identifier)
            state = {'example-agreement': 'example-agreement', 'source_changed': 'stale'}.get(ran['status'], 'refuted')
            evidence.append(_evidence('fixture', state, 'one fixed fixture, compared with the expected output stored '
                                      'with it', fixture,
                                      reason=None if state == 'example-agreement' else 'status ' + ran['status']))
        rows.append(_entry(
            'recipe', name, identifier, rationale.get(identifier, ''),
            {'fixture': 'fixed-1', 'scope': row['scope']},
            evidence,
            ['RecipeExample', 'PureFunction', 'Deterministic'],
            RECIPE_SYLLABUS.get(identifier, ()), links={'recipe_id': identifier}))
    return rows, [], {}


# ------------------------------------------------------------------------------------------------------- families

def _family_finite(checked, scope, command, basis):
    state = {'finite-checked': 'finite-checked', 'mismatch': 'refuted',
             'source-changed': 'stale'}.get(checked['status'], 'not-established')
    mutants = checked.get('mutants') or {}
    refuted = sum(1 for verdict in mutants.values() if verdict == 'refuted')
    controls = {'caught': refuted, 'of': len(mutants), 'what': 'planted mutants refuted'} if mutants else None
    if state == 'finite-checked':
        return _evidence('finite', state, f'{scope}; {checked["cases_checked"]} cases, {refuted} of {len(mutants)} '
                         'mutants refuted', command, basis=basis, controls=controls)
    return _evidence('finite', state, scope, command, basis=basis, reason=checked['status'], controls=controls)


def _family_entries(verify, only=None, live=False):
    try:
        families = importlib.import_module('algorithm_families')
    except ModuleNotFoundError as error:
        if error.name == 'algorithm_families':
            raise _Absent() from error
        raise
    record = _record() if verify and not live else None
    shared = _shared_inputs('families') if record else None
    rows = []
    for family in families.families():
        if only not in (None, family['id']):
            continue
        command = ['python3', '-B', 'tools/catalogue_workbench/algorithm_families/check.py', '--family', family['id']]
        scope = family['domain']['description'] + ' (reference: ' + family['reference']['independence'] + ')'
        if not verify:
            evidence = [_evidence('finite', 'finite-checked', scope, command, basis='declared')]
        elif live:
            evidence = [_family_finite(families.check(family['id']), scope, command, 'rechecked-now')]
        else:
            result, reason = _bound(record, 'families', family['id'], _family_inputs(families, family), shared)
            evidence = [_family_finite(result, scope + '; recorded check of these exact bytes', command,
                                       'bound-record') if result else
                        _evidence('finite', 'stale', scope, command, basis='bound-record', reason=reason)]
        rows.append(_entry(
            'family', family['id'], family['title'], family['summary'], family['contract'], evidence,
            family['ontology_classes'], family['syllabus'], family['sources'],
            links={'implementation': family['implementation'], 'reference': family['reference'],
                   'mutants': [m['id'] for m in family['mutants']], 'case_count': family['domain']['case_count']},
            dedup={'checked_against': ['frozen recipe examples (by family scope)'],
                   'not_checked_against': list(NOT_CHECKED_AGAINST)}))
    return rows, [], {}


# -------------------------------------------------------------------------------------------------------- kernels

def _target_class(target):
    return 'TargetX86_64' if target.startswith('x86_64') else 'TargetRV64I'


def _operations(node, found):
    if isinstance(node, list):
        if node and isinstance(node[0], str):
            found.add(node[0])
        for child in node:
            _operations(child, found)
    elif isinstance(node, dict):
        for child in node.values():
            _operations(child, found)
    return found


def _signedness(problem):
    """Signed when the specification compares or shifts as signed, unsigned when as unsigned; both when neither."""
    used = _operations(problem, set())
    signed, unsigned = bool(used & SIGNED_OPERATIONS), bool(used & UNSIGNED_OPERATIONS)
    if signed == unsigned:
        return ['SignedModular64', 'UnsignedModular64']
    return ['SignedModular64'] if signed else ['UnsignedModular64']


TIMING_SCHEMA = 'zeno-fcis/machine-performance-campaign/1'
CLASSIFIED = ('improved', 'practically_equivalent', 'regressed', 'inconclusive')
DATE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')


def _interval_contradiction(readout, margin):
    """Why a classified readout's classification contradicts its own interval, or None. The interval endpoints are
    rounded outward from the exact ones the classification used, so a class is refused only when no exact interval
    of that class rounds outward to the stated one."""
    classification, interval = readout['classification'], readout['interval']
    if interval is None:
        return None if classification == 'inconclusive' else f'{classification} without an interval'
    if type(interval) is not list or len(interval) != 2 or not all(type(x) is str for x in interval):
        return 'its interval is not a pair of decimals'
    low, high, point = Fraction(interval[0]), Fraction(interval[1]), Fraction(readout['point'])
    if not low <= point <= high:
        return 'its point lies outside its interval'
    lower, upper = 1 - margin, 1 + margin
    allowed = {'improved': high <= lower, 'practically_equivalent': low >= lower and high <= upper,
               'regressed': low >= upper,
               'inconclusive': high >= lower and low <= upper and (low < lower or high > upper)}[classification]
    return None if allowed else (f'{classification} contradicts its interval [{interval[0]}, {interval[1]}] under '
                                 f'the {margin} practical margin')


def _readout_contradiction(readout, may_classify, margin):
    """Why one readout contradicts what its mode allows, or None. Only a mode whose controls passed may classify;
    in any other mode a valid readout is withheld and keeps its ratio only under `uncalibrated_observation`."""
    if type(readout) is not dict:
        return 'missing readout'
    status, classification = readout.get('status'), readout.get('classification')
    if status == 'invalid':
        return None if classification == 'invalid' else f'an invalid readout is classified {classification}'
    if status != 'valid':
        return f'unknown readout status {status!r}'
    if not may_classify:
        if classification != 'withheld':
            return f"classified {classification} although this mode's controls did not pass"
        if 'point' in readout or 'interval' in readout:
            return "a ratio outside the uncalibrated-observation label although this mode's controls did not pass"
        return None
    if classification not in CLASSIFIED:
        return f'classification {classification!r} in a calibrated mode'
    if 'uncalibrated_observation' in readout:
        return 'an uncalibrated observation in a calibrated mode'
    return _interval_contradiction(readout, margin)


def _timing_shape(value):
    """Why a timing summary lacks the shape of a field the index reads outside its readouts, or None."""
    if type(value) is not dict:
        return 'a timing summary is a JSON object'
    if value.get('schema') != TIMING_SCHEMA:
        return 'unsupported timing campaign schema'
    environment, kernels = value.get('environment'), value.get('kernels')
    if type(environment) is not dict or not all(type(environment.get(key)) is str for key in ('cpu', 'compiler')):
        return 'environment must name its cpu and compiler'
    if type(kernels) is not list or not all(type(line) is dict and type(line.get('kernel')) is str
                                            and type(line.get('code_sha256')) is str for line in kernels):
        return 'kernels must be a list of objects, each naming its kernel and code_sha256'
    return None


def _timing_contradiction(value, recorder, margin):
    """The first place where a timing summary's stored decisions contradict its own controls and intervals, or None.
    A mode is calibrated exactly when both of its controls are valid and classified as the recorder expects."""
    modes = value['calibration']
    if type(modes) is not dict or not modes or any(mode not in recorder.MODES for mode in modes):
        return 'unknown or missing timing modes'
    valid = True
    for mode, item in modes.items():
        controls = item['controls']
        if type(controls) is not dict or set(controls) != set(recorder.CONTROLS):
            return f'{mode}: the controls differ from the recorder\'s'
        for name in recorder.CONTROLS:
            problem = _readout_contradiction(controls[name], True, margin)
            if problem:
                return f'{mode} control {name}: {problem}'
            valid = valid and controls[name]['status'] == 'valid'
        passed = all(controls[name]['status'] == 'valid'
                     and controls[name]['classification'] == recorder.EXPECTED_CONTROL[name]
                     for name in recorder.CONTROLS)
        if item['calibrated'] is not passed:
            return (f'{mode}: calibrated is {item["calibrated"]!r} but its controls '
                    + ('passed' if passed else 'did not pass'))
    for line in value['kernels']:
        extra = sorted(set(line) & set(recorder.MODES) - set(modes))
        if extra:
            return f'{line["kernel"]}: a readout for a mode without controls: {", ".join(extra)}'
        for mode, item in modes.items():
            problem = _readout_contradiction(line.get(mode), item['calibrated'], margin)
            if problem:
                return f'{line["kernel"]} {mode}: {problem}'
            valid = valid and line[mode]['status'] == 'valid'
    status = ('calibrated' if valid and all(item['calibrated'] for item in modes.values()) else
              'uncalibrated' if valid else 'invalid')
    if value['status'] != status:
        return f'status {value["status"]!r} where its readouts give {status!r}'
    return None


def _timing_provenance(value, current):
    """The date and recorder-source drift of a timing summary, or 'not recorded' for a summary older than both."""
    date, recorded = value.get('date'), value.get('sources_sha256')
    if date is not None and (type(date) is not str or not DATE.fullmatch(date)):
        raise CatalogueError('date must be YYYY-MM-DD')
    if recorded is not None and (type(recorded) is not dict
                                 or not all(type(k) is str and type(v) is str for k, v in recorded.items())):
        raise CatalogueError('sources_sha256 must map recorder file names to digests')
    if recorded is None:
        drift = 'recorder source digests not recorded'
    else:
        changed = sorted(name for name in set(recorded) | set(current) if recorded.get(name) != current.get(name))
        drift = ('recorder sources changed since: ' + ', '.join(changed) if changed else
                 'recorder sources unchanged since')
    return f'{"recorded " + date if date else "date not recorded"}; {drift}'


def _timing():
    """({code sha256: (readout line, campaign, path, provenance)}, refused files) for every committed timing
    campaign, calibrated or not. A summary that is malformed, or whose stored classification, calibration flag or
    status contradicts its own controls or intervals, is refused as a whole and alone: none of its lines is used."""
    folder = MACHINE / 'performance'
    if not folder.is_dir():
        return {}, []
    paths = sorted(folder.glob('*/summary.json'))
    try:
        recorder = _machine_module('machine_qualification.record')
        margin = _machine_module('machine_qualification.performance').MARGIN
        current = recorder._sources_sha256()
    except (ImportError, AttributeError, OSError) as error:
        return {}, [{'file': _relative(path), 'reason': f'the recorder could not be loaded to check this summary: '
                                                        f'{type(error).__name__}: {error}'[:300]} for path in paths]
    found, refused = {}, []
    for path in paths:
        try:
            value = _read_json(path)
            problem = _timing_shape(value)
            if problem:
                raise CatalogueError(problem)
            problem = _timing_contradiction(value, recorder, margin)
            if problem:
                raise CatalogueError('contradictory timing summary: ' + problem)
            provenance = _timing_provenance(value, current)
            lines = {line['code_sha256']: (line, value, _relative(path), provenance) for line in value['kernels']}
        except (CatalogueError, OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError,
                RecursionError) as error:
            # OSError: unreadable, or a directory in its place; ArithmeticError: an infinite JSON number as a point
            # (OverflowError) or a zero division; RecursionError: nesting too deep to parse
            refused.append({'file': _relative(path), 'reason': f'{type(error).__name__}: {error}'[:300]})
            continue
        found.update(lines)
    return found, refused


def _timing_evidence(name, code, timing, folder):
    record = timing.get(_sha256(code))
    if record is None:
        named = [line for line, _, _, _ in timing.values() if line['kernel'] == name]
        if named:  # a campaign timed other bytes under this name
            return [_evidence('timing', 'stale', 'paired timing against GCC -O2', None, basis='recorded',
                              reason='the recorded campaign timed other bytes for this kernel')]
        return []
    line, campaign, path, provenance = record
    environment, readouts = campaign['environment'], []
    for mode in campaign['calibration']:
        readout = line[mode]
        if readout['classification'] in CLASSIFIED and readout['interval']:
            readouts.append(f'{mode} {readout["classification"]} {readout["point"]} '
                            f'[{readout["interval"][0]}, {readout["interval"][1]}]')
        else:
            readouts.append(f'{mode} {readout["classification"]}')
    scope = (f'kernel time over GCC -O2 time for the same expression: ' + '; '.join(readouts) + '. A mode is '
             f'classified, with its median paired ratio and interval, only when both of its controls passed; '
             f'otherwise its ratio is withheld. {environment["cpu"]}, {environment["compiler"]}, campaign status '
             f'{campaign["status"]}, {provenance}, in {path}. The recording machine, its load and call ABI only.')
    command = ['python3', '-B', '-m', 'tools.machine_qualification.record', '--library', folder, '--kernel', name,
               '--out', 'NEW_DIR']
    return [_evidence('timing', 'measured', scope, command, basis='recorded')]


PLANTED = HERE / 'planted_kernels.json'
# Solver time for each planted wrong kernel's check: about 80 times the slowest refutation measured on 2026-11-03
# (63 ms of six targets, five runs each), so a loaded machine still finishes. A check that runs out of time is
# inconclusive and the control does not count as caught.
PLANTED_CHECK_MS = 5000


def _kernel_controls():
    """{target: {'label', 'verdict'}}: the planted wrong kernel of each checker profile, checked now.

    A kernel's decoded check counts as shown able to fail only when the planted kernel of its own target was
    refuted with a counterexample in the same call; a refusal or an unknown verdict does not count."""
    session = _machine_module('machine_code.session')
    value = _read_json(PLANTED)
    if value.get('schema') != 'zeno-fcis/catalogue-planted-kernels/1':
        raise CatalogueError('unsupported planted kernel schema')
    found = {}
    for item in value['kernels']:
        problem = item['problem']
        verdict = session._checker(problem).check(problem, bytes.fromhex(item['code_hex']), timeout_ms=PLANTED_CHECK_MS)
        found[problem['target']] = {'label': item['label'], 'verdict': verdict['status']}
    return found


def _planted(controls, target):
    planted = controls.get(target)
    if planted is None:
        return {'caught': 0, 'of': 0, 'what': 'planted wrong kernels: none for this checker profile'}
    return {'caught': int(planted['verdict'] == 'counterexample'), 'of': 1,
            'what': f'planted wrong kernel for this checker profile refuted in this call ({planted["label"]})'}


def _kernel_recorded(record, shared, key, inputs, command, x86, live):
    """Calling-convention and native evidence for one kernel from the check record. With `live` only the native run
    is taken from the record: `entry` then reruns the calling-convention obligations and `recheck` the native run."""
    result, reason = _bound(record, 'kernels', key, inputs, shared)
    items = []
    if result is None:
        if not live:
            items.append(_evidence('calling-convention', 'stale', 'calling-convention obligations A-01 to A-07',
                                   command, basis='bound-record', reason=reason))
        if x86:
            items.append(_evidence('native', 'stale', 'native execution', command, basis='bound-record',
                                   reason=reason))
        return items
    if not live:
        items.append(_evidence('calling-convention', 'abi-qualified', 'obligations A-01 to A-07; recorded check of '
                               'these exact bytes', command, basis='bound-record') if result['abi'] == 'qualified' else
                     _evidence('calling-convention', 'not-established', 'calling-convention obligations A-01 to A-07',
                               command, basis='bound-record',
                               reason=f'{result["abi"]}: ' + ', '.join(result['abi_failed'])))
    if result['native'] == 'agreed':
        items.append(_evidence('native', 'native-tested', f'{result["vectors"]} edge and pseudo-random vectors on '
                               f'the recording host ({record.get("kernel_host", {}).get("cpu", "unrecorded")}); '
                               'recorded run of these exact bytes', command, basis='bound-record'))
    elif result['native'] in ('mismatch', 'error'):
        items.append(_evidence('native', 'refuted' if result['native'] == 'mismatch' else 'not-established',
                               'native execution', command, basis='bound-record', reason=result['native']))
    elif x86:
        items.append(_evidence('native', 'not-established', 'native execution', command, basis='bound-record',
                               reason=result.get('native_reason') or result['native']))
    return items


def _speed(line, campaign, path, provenance):
    """The speed attribute of an x86 kernel, built only from a timing summary that `_timing` accepted, so its stored
    classifications agree with its own controls and intervals. A mode keeps its classification only when both of
    its own controls passed, and reads `withheld` otherwise."""
    modes = {mode: line[mode]['classification'] if item['calibrated'] else 'withheld'
             for mode, item in campaign['calibration'].items()}
    return {'status': campaign['status'], 'modes': modes, 'campaign': path, 'provenance': provenance,
            'scope': 'kernel time over GCC -O2 time on the recording machine, its load, compiler and call ABI only'}


def _kernel_entries(verify, only=None, live=False):
    """Kernel entries; with `verify`, every file is rechecked now by the machine-code tool's library check."""
    library = _machine_module('machine_code.library')
    timing, refused = _timing() if verify else ({}, [])
    record = _record() if verify else None
    shared = _shared_inputs('kernels') if record else None
    controls = _kernel_controls() if verify else {}
    native = _machine_module('machine_code.native').X86_TARGETS  # the targets the native runner executes
    rows = []
    for directory in KERNEL_DIRECTORIES:
        folder = MACHINE / directory
        if not folder.is_dir():
            continue
        relative = _relative(folder)
        whole = ['python3', '-B', '-m', 'tools.machine_code.run', 'library', 'check', '--dir', relative]
        paths = sorted(folder.glob('*.json'))
        if only is not None:
            paths = [path for path in paths if path.stem == only]
        for path in paths:
            if path.is_symlink():
                refused.append({'file': f'{relative}/{path.name}', 'reason': 'symlinked catalogue source refused'})
        paths = [path for path in paths if not path.is_symlink()]
        if not paths:
            continue
        with tempfile.TemporaryDirectory(prefix='zeno-catalogue-') as work:
            copy = Path(work) / directory
            copy.mkdir()
            for path in paths:  # the recheck reads exactly these bytes, copied once
                shutil.copyfile(path, copy / path.name)
            if verify:
                checked = library._recheck(copy, 1000)
            else:
                checked = []
                for path in sorted(copy.iterdir()):
                    try:
                        problem, code = library._validate(json.loads(path.read_text()), path.stem)
                        checked.append(({'file': path.name, 'status': 'declared'}, problem, code))
                    except (ValueError, TypeError, KeyError) as error:
                        checked.append(({'file': path.name, 'status': 'refused', 'reason': str(error)}, None, None))
            values, digests = {}, {}
            for path in sorted(copy.iterdir()):
                data = path.read_bytes()
                digests[path.name] = _sha256(data)  # the record is matched against the bytes that were checked
                try:
                    values[path.name] = json.loads(data)
                except ValueError:
                    values[path.name] = None
        for row, problem, code in checked:
            value = values.get(row['file'])
            if row['status'] == 'refused' or problem is None or not isinstance(value, dict):
                refused.append({'file': f'{relative}/{row["file"]}', 'reason': row.get('reason', 'refused')[:300]})
                continue
            name, target = value['name'], problem['target']
            scope = f'every input and admitted entry state, at the recorded cost {value["cost"]}'
            planted = _planted(controls, target) if verify else None
            if row['status'] == 'declared':
                evidence = [_evidence('decoded', 'decoded-machine-checked', scope, whole, basis='declared')]
            elif row['status'] == 'equivalent':
                evidence = [_evidence('decoded', 'decoded-machine-checked', scope, whole, controls=planted)]
            elif row['status'] == 'counterexample':
                evidence = [_evidence('decoded', 'refuted', 'decoded-machine check of the recorded bytes', whole,
                                      reason=row.get('reason') or 'the checker found a counterexample',
                                      controls=planted)]
            else:
                detail = (f'checked cost {row.get("checked_cost")} differs from the recorded cost'
                          if row['status'] == 'cost-differs' else f'{row["status"]}: {row.get("reason", "")}')
                evidence = [_evidence('decoded', 'not-established', 'decoded-machine check of the recorded bytes',
                                      whole, reason=detail, controls=planted)]
            here = ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'recheck', '--id', 'kernel:' + name]
            speed = None
            if verify and evidence[0]['state'] == 'decoded-machine-checked':
                evidence += _kernel_recorded(record, shared, f'{directory}/{Path(row["file"]).stem}',
                                             {'entry': digests[row['file']]}, here, target in native, live)
                evidence += _timing_evidence(name, code, timing, relative)
                timed = timing.get(_sha256(code))
                speed = _speed(*timed) if timed else None
            memory = 'memory' in target
            further = [_further('calling-convention obligations A-01 to A-07' + (
                                ' and native execution on this host' if target.startswith('x86_64') else ''),
                                here, 'this entry only; `show` adds the obligations, `recheck` also runs it natively')]
            if target in ('x86_64-sysv-register/1', 'x86_64-sysv-register/2'):
                further.append(_further('paired timing against GCC -O2 with calibration controls',
                                        ['python3', '-B', '-m', 'tools.machine_qualification.record', '--library',
                                         relative, '--kernel', name, '--out', 'NEW_DIR'],
                                        'the recording machine, its load, compiler and call ABI only; null and planted controls'))
            classes = ['MachineKernel', _target_class(target), 'Deterministic',
                       'MemoryEffects' if memory else 'PureFunction', *_signedness(problem)]
            rows.append(_entry(
                'kernel', name, name, value['summary'],
                {'target': target, 'inputs': problem.get('inputs'), 'outputs': problem.get('outputs') or (
                    [problem['expression']] if 'expression' in problem else None),
                 'objective': problem.get('objective'), 'cost': value['cost'],
                 'palette_size': len(problem.get('grammar', ()))},
                evidence, classes, KERNEL_SYLLABUS.get(name, ()),
                links={'file': f'{relative}/{row["file"]}', 'code_hex': value['code_hex'], 'route': value['route'],
                       'speed': speed},
                dedup={'checked_against': ['register-kernel library (exact contract, Z3) at admission'],
                       'not_checked_against': list(NOT_CHECKED_AGAINST)},
                further=further))
    return rows, refused, ({'planted_wrong_kernels': {item['label']: item['verdict'] for item in controls.values()}}
                           if verify else {})


def _kernel_obligations(row):
    """Calling-convention evidence for one kernel entry, rechecked now."""
    abi = _machine_module('machine_qualification.abi')
    value = _read_json(REPOSITORY / row['links']['file'])
    command = ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'recheck', '--id', row['id']]
    if value.get('code_hex') != row['links']['code_hex']:
        return _evidence('calling-convention', 'stale', 'calling-convention obligations A-01 to A-07', command,
                         reason='the entry file changed after its decoded-machine check')
    result = abi.obligations(value['problem'], bytes.fromhex(value['code_hex']))
    if result['status'] == 'qualified':
        return _evidence('calling-convention', 'abi-qualified', 'obligations A-01 to A-07 of the ' +
                         str(result.get('profile')) + ' profile', command)
    failed = sorted(name for name, item in result.get('obligations', {}).items() if item.get('status') != 'passed')
    return _evidence('calling-convention', 'not-established', 'calling-convention obligations A-01 to A-07',
                     command, reason=f'{result["status"]}: ' + ', '.join(failed))


def _kernel_native(row):
    """(native evidence, whether it replaces the recorded run), or (None, False) for a kernel with no native runner.

    The recorded run stays only when this host cannot run the kernel. Any other result replaces it: an agreed run,
    a mismatch, a run that was attempted and failed, or an entry file changed since its decoded-machine check."""
    native = _machine_module('machine_code.native')
    value = _read_json(REPOSITORY / row['links']['file'])
    problem, code = value['problem'], bytes.fromhex(value['code_hex'])
    command = ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'recheck', '--id', row['id']]
    if problem['target'] not in native.X86_TARGETS:
        return None, False
    if value['code_hex'] != row['links']['code_hex']:
        return _evidence('native', 'stale', 'native execution', command,
                         reason='the entry file changed after its decoded-machine check'), True
    unsupported = native.unsupported_host()
    if unsupported:
        return _evidence('native', 'not-established', 'native execution', command, reason=unsupported), False
    with tempfile.TemporaryDirectory(prefix='zeno-catalogue-native-') as work:
        result = native.execute(problem, code, Path(work) / 'run', row['id'])
    if result['status'] == 'agreed':
        return _evidence('native', 'native-tested', f'{result.get("vectors", 0)} edge and pseudo-random vectors on '
                         'this x86-64 host', command), True
    state = 'refuted' if result['status'] == 'mismatch' else 'not-established'
    return _evidence('native', state, 'native execution', command,
                     reason=json.dumps(result, sort_keys=True)[:300]), True


# --------------------------------------------------------------------------------------------------------- idioms

def _idiom_entries(verify, only=None, live=False):
    folder = MACHINE / 'idioms'
    if not folder.is_dir() or not any(folder.glob('*.json')):
        raise _Absent()
    idioms = importlib.import_module('idioms')
    relative = _relative(folder)
    record = _record() if verify and not live else None
    shared = _shared_inputs('idioms', record.get('idiom_machine_code_modules', [])) if record else None
    check = ['python3', '-B', 'tools/catalogue_workbench/idioms.py', 'check', '--dir', relative]
    controls = _idiom_controls(idioms, folder, record, shared, live) if verify else None
    rows, refused = [], []
    for path in sorted(folder.glob('*.json')):
        if only not in (None, path.stem):
            continue
        try:
            value = idioms.load(path)
        except (ValueError, OSError) as error:
            refused.append({'file': f'{relative}/{path.name}', 'reason': str(error)[:300]})
            continue
        negative = value['kind'] == 'negative-control'
        if not verify:
            evidence = ([_evidence('expected-counterexample', 'refuted', 'a 64-bit counterexample is expected', check,
                                   basis='declared')]
                        if negative else
                        [_evidence('solver-64', 'solver-proved', '64-bit words, under the stated precondition', check,
                                   basis='declared'),
                         _evidence('small-width', 'finite-checked', 'every input at a small width', check,
                                   basis='declared')])
        elif live:
            evidence = _idiom_evidence(idioms.check(value), value, check, 'rechecked-now', controls)
        else:
            result, reason = _bound(record, 'idioms', path.stem, _idiom_inputs(path), shared)
            evidence = (_idiom_evidence(result, value, check, 'bound-record', controls) if result else
                        [_evidence('expected-counterexample' if negative else 'solver-64', 'stale',
                                   'the recorded idiom check', check, basis='bound-record', reason=reason)])
        if verify and not negative:
            evidence.append(_idiom_vectors(idioms, value))
        rows.append(_entry(
            'idiom', value['name'], value['name'], value['summary'],
            {'inputs': value['inputs'], 'lhs': value['lhs'], 'rhs': value['rhs'],
             'precondition': value.get('precondition'), 'parameters': value.get('parameters'),
             'expected': value['expected'], 'family': value['family']},
            evidence, value.get('ontology_classes', ['MachineIdiom']), value.get('syllabus', ()),
            value.get('sources', ()), links={'file': f'{relative}/{path.name}'},
            dedup={'checked_against': ['idiom catalogue (semantic, Z3)'],
                   'not_checked_against': list(NOT_CHECKED_AGAINST)}))
    return rows, refused, ({'negative_controls': controls} if controls else {})


# The idioms' second method: both sides of every instance evaluated at 64 bits by the idiom tool's own concrete
# evaluator (exact integers, the machine checker's concrete semantics), written separately from the SMT encoding.
VECTOR_EDGES = (0, 1, 2, 3, 7, 8, 15, 16, 31, 32, 63, 64, 127, 128, 255, 256, 65535, (1 << 32) - 1, 1 << 32,
                (1 << 63) - 1, 1 << 63, (1 << 63) + 1, (1 << 64) - 2, (1 << 64) - 1)
VECTOR_RANDOM = 96          # pseudo-random vectors per instance, besides the edge vectors
VECTOR_MINIMUM = 16         # admitted vectors every instance needs before the test counts


def _splitmix64(seed, count):
    words, mask = [], (1 << 64) - 1
    for _ in range(count):
        seed = (seed + 0x9E3779B97F4A7C15) & mask
        z = ((seed ^ (seed >> 30)) * 0xBF58476D1CE4E5B9) & mask
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & mask
        words.append(z ^ (z >> 31))
    return words


def _vectors(arity):
    """Edge words (all pairs for two inputs, a smaller grid for three) and pseudo-random words, a third of them
    masked to 4, 8 or 16 bits so that a narrow precondition still admits some."""
    edges = VECTOR_EDGES if arity < 3 else VECTOR_EDGES[::3]
    grid = list(itertools.product(edges, repeat=arity)) if arity > 1 else [(word,) for word in edges]
    words = _splitmix64(arity, VECTOR_RANDOM * arity)
    masks = ((1 << 64) - 1, (1 << 4) - 1, (1 << 64) - 1, (1 << 8) - 1, (1 << 64) - 1, (1 << 16) - 1)
    return grid + [tuple(words[i + j] & masks[(i + j) % len(masks)] for j in range(arity))
                   for i in range(0, len(words), arity)]


def _admitted_inputs(idioms, case, names, count):
    """Up to `count` distinct inputs that satisfy a narrow precondition, found by the solver on its encoding of the
    precondition alone. They only propose inputs: the concrete evaluator decides again whether each is admitted,
    and the two sides are never compared by the solver here."""
    import z3
    context = z3.Context()
    variables = {name: z3.BitVec('v_' + name, 64, ctx=context) for name in names}
    solver = z3.Solver(ctx=context)
    solver.set(timeout=2000)
    solver.add(idioms.verify2._ast_smt(z3, case['precondition'], variables, context) != z3.BitVecVal(0, 64, ctx=context))
    found = []
    while len(found) < count and solver.check() == z3.sat:
        model = solver.model()
        vector = tuple(model.eval(variables[name], model_completion=True).as_long() for name in names)
        found.append(vector)
        solver.add(z3.Or(*[variables[name] != value for name, value in zip(names, vector)]))
    return found


def _idiom_vectors(idioms, value):
    """Evidence from evaluating both sides of every instance on fixed vectors at 64 bits, now."""
    names, fixed = value['inputs'], _vectors(len(value['inputs']))
    command = ['python3', '-B', 'tools/catalogue_workbench/cli.py', 'recheck', '--id', 'idiom:' + value['name']]
    admitted_total, fewest, proposed = 0, None, False
    for case in idioms.instances(value):
        pre = None if case['precondition'] is None else idioms.compile_expression(case['precondition'], names, 64)
        lhs, rhs = (idioms.compile_expression(case[side], names, 64) for side in ('lhs', 'rhs'))
        vectors = fixed
        if pre is not None and sum(1 for vector in fixed if pre(vector) != 0) < VECTOR_MINIMUM:
            vectors = fixed + _admitted_inputs(idioms, case, names, 2 * VECTOR_MINIMUM)
            proposed = True
        admitted = 0
        for vector in vectors:
            if pre is not None and pre(vector) == 0:
                continue
            admitted += 1
            if lhs(vector) != rhs(vector):
                where = '' if case['value'] is None else f' at {value["parameters"]["name"]}={case["value"]}'
                return _evidence('concrete-64', 'refuted', 'both sides at 64 bits on fixed vectors', command,
                                 reason=f'the sides differ on {dict(zip(names, map(str, vector)))}{where}')
        admitted_total += admitted
        fewest = admitted if fewest is None else min(fewest, admitted)
    instances = len(idioms.instances(value))
    if fewest is None or fewest < VECTOR_MINIMUM:
        return _evidence('concrete-64', 'not-established', 'both sides at 64 bits on fixed vectors', command,
                         reason=f'the precondition admits only {fewest or 0} vectors for some instance; too few for '
                                'a test')
    source = ('edge words, fixed pseudo-random words and, for a narrow precondition, inputs the solver proposed '
              'from the precondition alone' if proposed else 'edge words and fixed pseudo-random words')
    return _evidence('concrete-64', 'vector-tested',
                     f'both sides agreed at 64 bits on {admitted_total} admitted vectors across {instances} '
                     f'instance{"s" if instances != 1 else ""} ({source}), evaluated with exact integer arithmetic by '
                     'an evaluator written separately from the solver encoding of the claim; a test of the 64-bit '
                     'claim, not a proof', command)


def _idiom_controls(idioms, folder, record, shared, live):
    """How many negative-control idioms the idiom checker refuted: live, or from their bound records.

    An identity's solver check counts as shown able to fail only when every negative control was refuted. A file the
    idiom tool cannot read might be a negative control, so it counts as one that was not caught."""
    caught = total = unreadable = 0
    for path in sorted(folder.glob('*.json')):
        try:
            value = idioms.load(path)
        except (ValueError, OSError):
            total += 1  # also refused by the listing itself
            unreadable += 1
            continue
        if value['kind'] != 'negative-control':
            continue
        total += 1
        if live:
            result = idioms.check(value)
        else:
            result, _ = _bound(record, 'idioms', path.stem, _idiom_inputs(path), shared)
        if result and result.get('z3_64') == 'refuted' and result.get('verdict_matches_expected'):
            caught += 1
    return {'caught': caught, 'of': total,
            'what': 'negative-control idioms refuted by the same checker' + (
                ' in this call' if live else ', from recorded checks of their exact bytes') + (
                f'; {unreadable} unreadable idiom file{"s" if unreadable != 1 else ""} counted as not caught'
                if unreadable else '')}


def _idiom_evidence(result, value, command, basis, controls=None):
    """Solver and small-width evidence for one idiom from a live or recorded idiom-tool result."""
    solver, small = result.get('z3_64'), result.get('exhaustive') or {}
    suffix = '' if basis == 'rechecked-now' else '; recorded check of these exact bytes and Z3 version'
    if value['kind'] == 'negative-control':
        if solver == 'refuted' and result.get('verdict_matches_expected'):
            return [_evidence('expected-counterexample', 'refuted', 'a 64-bit counterexample was found and replayed '
                              'on the concrete semantics' + suffix, command, basis=basis)]
        return [_evidence('expected-counterexample', 'not-established', 'the expected 64-bit counterexample', command,
                          basis=basis, reason=f'z3_64 {solver}')]
    evidence = []
    if solver == 'holds':
        evidence.append(_evidence('solver-64', 'solver-proved', '64-bit words, under the stated precondition' + suffix,
                                  command, basis=basis, controls=controls))
    else:
        evidence.append(_evidence('solver-64', 'refuted' if solver == 'refuted' else 'not-established',
                                  '64-bit words, under the stated precondition', command, basis=basis,
                                  reason=f'z3_64 {solver}' + (f', witness {result.get("witness")}'
                                                               if result.get('witness') else ''),
                                  controls=controls))
    if small.get('status') == 'holds' and small.get('inputs_checked'):
        evidence.append(_evidence('small-width', 'finite-checked', f'every assignment at width {small.get("width")} '
                                  f'({small.get("inputs_checked")} assignments), comparing both sides: supporting '
                                  'evidence for a smaller related statement, not the 64-bit claim' + suffix, command,
                                  basis=basis))
    elif small.get('status') == 'holds':
        evidence.append(_evidence('small-width', 'not-established', 'every assignment at a small width', command,
                                  basis=basis, reason='no assignment at this width satisfies the precondition'))
    elif small:
        evidence.append(_evidence('small-width', 'not-established', 'every assignment at a small width', command,
                                  basis=basis, reason=json.dumps(small, sort_keys=True)[:300]))
    return evidence


# ------------------------------------------------------------------------------------------------------- palettes

LIBRARY_READ_ERRORS = (ValueError, KeyError, TypeError, AttributeError, OSError)  # PaletteRefused is a ValueError


def _library_file_failure(palettes, path):
    """Why the palette tool's library reader cannot read kernel file `path`, or None: the same reads that
    `palettes.library` makes of each file, used only to name the file it failed on."""
    try:
        value = palettes.read_json(path)
        problem = value['problem']
        {value['name']: (problem['target'], len(problem['inputs']),
                         len(problem['outputs']) if 'outputs' in problem else 1, value['cost'], problem['objective'])}
    except LIBRARY_READ_ERRORS as error:
        return f'{type(error).__name__}: {error}'
    return None


def _palette_library(palettes, kernels):
    """The kernel library as the palette tool reads it. Its validation of every palette reads the whole library,
    so when the tool cannot read it, raises CatalogueError naming the first kernel file it cannot read."""
    try:
        return palettes.library(kernels)
    except LIBRARY_READ_ERRORS as error:
        for path in sorted(kernels.glob('*.json')):
            failure = _library_file_failure(palettes, path)
            if failure:
                raise CatalogueError(f'palette validation reads the whole kernel library; '
                                     f'{_relative(kernels)}/{path.name}: {failure}') from None
        raise CatalogueError(f'palette validation reads the whole kernel library, which the palette tool cannot '
                             f'read: {type(error).__name__}: {error}') from None


def _drifted_outcome(palettes, value, outcome, known):
    """Refuse an outcome whose library entry has another cost now, or is gone, when its own record contradicts it:
    the palette tool's outcome check against the library cost the outcome records. A gone entry's target and shape
    are taken to be the palette's, and its objective is unknown, so a status that either cost order gives passes.
    `value` has passed the palette tool's validation without its drifted outcomes."""
    name = outcome['problem']
    if name in known:
        entries = [dict(known[name], cost=outcome['library_cost'])]
    else:
        entries = [{'target': value['target'], 'inputs': value['inputs'], 'outputs': value['outputs'],
                    'cost': outcome['library_cost'], 'objective': objective} for objective in ('bytes', 'instructions')]
    refusals = []
    for entry in entries:
        try:
            palettes._outcome(value, outcome, {name: entry}, value['measured']['budget'])
            return
        except palettes.PaletteRefused as error:
            refusals.append(error)
    raise refusals[0]


def _palette_record(palettes, path, kernels, known):
    """(palette record, library drift) when the file passes the palette tool's own reading and validation, read
    strictly as its loader reads each file, against `known`, the library as that tool reads it. Library drift names
    every outcome whose library entry has another cost now or is gone; the rest of such a record must validate as it
    is, and each drifted outcome against the library cost it records. Raises PaletteRefused or CatalogueError."""
    value = palettes.read_json(path)
    if path.read_bytes() != palettes.canonical(value) + b'\n':
        raise CatalogueError('not canonical JSON with one newline')
    if type(value) is not dict or value.get('name') != path.stem:
        raise CatalogueError('the file name differs from the palette name')
    outcomes = value['measured']['outcomes']
    library_drift = sorted(o['problem'] for o in outcomes if (known.get(o['problem']) or {}).get('cost')
                           != o['library_cost'])
    checked = copy.deepcopy(value)
    checked['measured']['outcomes'] = [o for o in outcomes if o['problem'] not in library_drift]
    palettes.validate(checked, kernels)  # schema, forms, and every remaining status against its found and library cost
    seen = set()
    for outcome in outcomes:
        if outcome['problem'] in seen:
            raise palettes.PaletteRefused(f'outcome for {outcome["problem"]} is repeated')
        seen.add(outcome['problem'])
        if outcome['problem'] in library_drift:
            _drifted_outcome(palettes, value, outcome, known)
    return value, library_drift


def _palette_entries(verify, only=None, live=False):
    folder = MACHINE / 'palettes'
    if not folder.is_dir() or not any(folder.glob('*.json')):
        raise _Absent()
    palettes = importlib.import_module('palettes')
    relative = _relative(folder)
    current = {path.name: _sha256(path.read_bytes())
               for path in sorted((REPOSITORY / 'tools' / 'machine_code').glob('*.py'))}
    rows, refused = [], []
    try:
        known, unreadable = _palette_library(palettes, MACHINE / 'kernels'), None
    except CatalogueError as error:  # refuses every palette, each naming the kernel file
        known, unreadable = None, str(error)
    for path in sorted(folder.glob('*.json')):
        if only not in (None, path.stem):
            continue
        try:
            if unreadable:
                raise CatalogueError(unreadable)
            value, library_drift = _palette_record(palettes, path, MACHINE / 'kernels', known)
            measured = value['measured']
            outcomes = measured['outcomes']
            recorded = measured['checker_sources_sha256']
            drift = sorted(name for name in set(recorded) | set(current) if recorded.get(name) != current.get(name))
            sources = ('Machine-code sources changed since: ' + ', '.join(drift) + '.' if drift else
                       'Machine-code sources unchanged since.')
            budget = f'{measured["budget"]["max_candidates"]:,} candidates per search, measured {measured["date"]}'
            command = ['python3', '-B', 'tools/catalogue_workbench/palettes.py', 'measure', '--palette',
                       f'{relative}/{path.name}', '--out', 'NEW_FILE']
            if library_drift:
                # The reached and below counts compare with library costs this library no longer has.
                counts = dict.fromkeys(('reached', 'below', 'exhausted', 'measured_problems'))
                evidence = _evidence('effectiveness', 'stale', f'{len(outcomes)} library problems at {budget}; its '
                                     'reached and below '
                                     'counts compare with the costs at that time and are not shown. ' + sources
                                     + ' Library costs changed since: ' + ', '.join(library_drift) + '.', command,
                                     basis='recorded', reason='library costs changed since it was measured; '
                                                              'measure it again')
            else:
                counts = {'reached': sum(1 for o in outcomes
                                         if o['status'] in ('reached-library-cost', 'below-library-cost')),
                          'below': sum(1 for o in outcomes if o['status'] == 'below-library-cost'),
                          'exhausted': sum(1 for o in outcomes if o['stop_reason'] == 'grammar-exhausted'
                                           and o['status'] == 'none-within-budget'),
                          'measured_problems': len(outcomes)}
                evidence = _evidence('effectiveness', 'measured', f'reached or beat the library cost on '
                                     f'{counts["reached"]} of '
                                     f'{len(outcomes)} library problems ({counts["below"]} below it; '
                                     f'{counts["exhausted"]} exhausted with none found) at {budget}; search '
                                     'effectiveness on this library only, not speed. ' + sources
                                     + ' Library costs unchanged since.', command, basis='recorded')
            rows.append(_entry(
                'palette', value['name'], value['name'], value['summary'],
                {'target': value['target'], 'family': value['family'], 'forms': len(value['forms']),
                 'inputs': value.get('inputs'), 'outputs': value.get('outputs')},
                [evidence], ['Palette', _target_class(value['target'])],
                links=dict(counts, file=f'{relative}/{path.name}', checker_drift=drift, library_drift=library_drift)))
        except (CatalogueError, ValueError, KeyError, TypeError) as error:  # PaletteRefused is a ValueError
            refused.append({'file': f'{relative}/{path.name}', 'reason': f'{type(error).__name__}: {error}'[:300]})
    return rows, refused, {}


# ---------------------------------------------------------------------------------------------------------- index

LOADERS = (('goal', 'goals', _goal_entries), ('operator', 'operators', _operator_entries),
           ('recipe', 'recipes', _recipe_entries), ('family', 'families', _family_entries),
           ('kernel', 'kernels', _kernel_entries), ('idiom', 'idioms', _idiom_entries),
           ('palette', 'palettes', _palette_entries))


def entries(kinds=None, verify=True, only=None, live=False):
    """(entries, source status) freshly derived from the sources; `verify` re-establishes every evidence item.

    A source that cannot be read becomes a `refused` source status with its reason; a malformed file inside a
    source is listed under that source's `refused_files`. Neither hides the other sources.
    """
    if kinds is not None and (not kinds or any(kind not in KINDS for kind in kinds)):
        raise CatalogueError('unknown kind')
    rows, status = [], {}
    for kind, source, loader in LOADERS:
        if kinds is not None and kind not in kinds:
            continue
        try:
            found, refused, controls = loader(verify, only, live)
            status[source] = {'status': 'loaded', 'refused_files': refused}
            if controls:
                status[source]['controls'] = controls
            rows += found
        except _Absent:
            status[source] = {'status': 'absent', 'refused_files': []}
        except Exception as error:  # reported, never allowed to hide the other sources
            status[source] = {'status': 'refused', 'reason': f'{type(error).__name__}: {error}'[:400],
                              'refused_files': []}
    seen = set()
    for row in rows:
        if row['id'] in seen:
            raise CatalogueError('duplicate catalogue id ' + row['id'])
        seen.add(row['id'])
    known = {problem['id'] for problem in syllabus()['problems']}
    for row in rows:
        unknown = set(row['syllabus']) - known
        if unknown:
            raise CatalogueError(f'{row["id"]} names unknown syllabus ids {sorted(unknown)}')
        if verify:
            row['quality'] = quality.grade(row)
    return rows, status


FAILING = {'refuted', 'not-established', 'stale'}
# The checks that establish an entry's own claim. A secondary check (calling-convention obligations, native runs,
# the independent scan, the larger experiment, vector and small-width tests) can be stale or not established while
# the entry's own check passed, for example on a host without a compiler; only its refutation removes the entry.
PRIMARY_CHECKS = {'search', 'evaluation', 'finite', 'fixture', 'decoded', 'solver-64', 'expected-counterexample'}


def _counts_toward_coverage(row):
    """False when an established item of the entry's own check failed (refuted, not established or stale), or when
    any established item, of any check, is refuted. A negative control's expected refutation is its passing result,
    not a failure."""
    expected_refutation = row['kind'] == 'idiom' and (row.get('contract') or {}).get('expected') == 'refuted'
    return not any(item['state'] in FAILING and item.get('basis') in ESTABLISHED
                   and (item['check'] in PRIMARY_CHECKS or item['state'] == 'refuted')
                   and not (expected_refutation and item['state'] == 'refuted') for item in row['evidence'])


def coverage(rows=None):
    """Syllabus coverage from established evidence only: checked, example-only or missing.

    An entry counts only when its own check did not fail and no check refuted it, so a passing item (a small-width
    check, a recorded finite check) never lets an entry whose own 64-bit check or fixture failed cover a problem,
    and a secondary check that is only stale or not established (a native run on a host without a compiler) never
    removes an entry whose own check passed.
    """
    rows = entries()[0] if rows is None else rows
    value = syllabus()
    result = []
    for problem in value['problems']:
        tagged = [row for row in rows if problem['id'] in row['syllabus'] and row['kind'] != 'operator']
        established = [item for row in tagged if _counts_toward_coverage(row)
                       for item in row['evidence'] if item.get('basis') in ESTABLISHED]
        states = {item['state'] for item in established}
        status = ('checked' if states & STRONG else
                  'example-only' if 'example-agreement' in states else 'missing')
        result.append(dict(problem, status=status, entries=sorted(row['id'] for row in tagged)))
    totals = {}
    for row in result:
        totals[row['status']] = totals.get(row['status'], 0) + 1
    by_category = {}
    for row in result:
        bucket = by_category.setdefault(row['category'], {'checked': 0, 'example-only': 0, 'missing': 0})
        bucket[row['status']] += 1
    return {'schema': 'zeno-fcis/catalogue-coverage/1', 'syllabus': value['syllabus'], 'citation': value['citation'],
            'denominator': len(result), 'totals': totals, 'by_category': by_category, 'problems': result,
            'scope': 'A syllabus status describes this index only. "checked" means at least one tagged entry has '
                     'finite, solver or machine evidence established during this call (rechecked now, or a record '
                     'whose binding was verified now) for its own stated scope, not that the whole problem is '
                     'solved. "example-only" means only a fixed example agreed. An entry counts for nothing when '
                     'an item of its own check (search or evaluation, finite, fixture, decoded, solver-64) '
                     'established during this call is refuted, not established or stale, or when any item '
                     'established during this call is refuted (a negative control\'s expected refutation '
                     'excepted).'}


def summary(rows=None, sources=None):
    if rows is None:
        rows, sources = entries()
    by_kind, by_state, by_basis, by_target = {}, {}, {}, {}
    for row in rows:
        by_kind[row['kind']] = by_kind.get(row['kind'], 0) + 1
        for item in row['evidence']:
            by_state[item['state']] = by_state.get(item['state'], 0) + 1
            by_basis[item['basis']] = by_basis.get(item['basis'], 0) + 1
        for name in ('TargetX86_64', 'TargetRV64I'):
            if name in row['ontology_classes']:
                key = f"{row['kind']}:{name}"
                by_target[key] = by_target.get(key, 0) + 1
    cover = coverage(rows)
    grades = quality.summarize(rows)
    return {'schema': 'zeno-fcis/catalogue-summary/1', 'authority': 'none', 'sources': sources,
            'entries': len(rows), 'by_kind': by_kind, 'by_evidence_state': by_state, 'by_basis': by_basis,
            'by_target': by_target, 'by_grade': grades['by_grade'], 'quality_gaps': grades['gaps'],
            'defects': _defect_summary(), 'coverage_totals': cover['totals'], 'denominator': cover['denominator'],
            'not_checked_against': list(NOT_CHECKED_AGAINST)}


def _defect_summary():
    """The defect log's status and headline metrics; an unreadable or invalid log is reported, never hidden."""
    from . import defects
    try:
        result = defects.report()
    except (defects.DefectLogError, OSError, ValueError) as error:
        return {'status': 'refused', 'reason': f'{type(error).__name__}: {error}'[:300]}
    if result['status'] != 'valid':
        return {'status': 'invalid', 'problems': len(result['problems'])}
    value = result['metrics']
    return {'status': 'valid', 'records': value['records'], 'by_status': value['by_status'],
            'open': value['open'], 'unguarded': value['unguarded'], 'escapes': len(value['escapes']),
            'guarded_only_conditionally': value['guarded_only_conditionally']}


def _ontology_source(batch, classes):
    lines = ['Ontology "zenofcis.catalogue.index" version 1.',
             'Description "Vocabulary relations for explainable catalogue filtering; no behavioral authority.".']
    lines += [f'Class "{name}".' for name in sorted(classes)]
    lines += [f'Individual "{row["id"]}".' for row in batch]
    lines += [f'Axiom "a{index}": every "{left}" is "{right}".' for index, (left, right) in enumerate(AXIOMS)]
    count = 0
    for row in batch:
        for name in row['ontology_classes']:
            lines.append(f'Fact "f{count}": "{row["id"]}" is "{name}".')
            count += 1
    return '\n'.join(lines) + '\n'


def query(required, kind=None):
    """Entries whose ZAL-derived classes include every required class, with an explanation per class.

    Classification needs only each entry's vocabulary, so this lists entries without rechecking their evidence
    and returns no evidence: only identities and explanations.
    """
    if type(required) is not list or not 1 <= len(required) <= 8 or any(type(x) is not str for x in required):
        raise CatalogueError('required must be a list of 1 to 8 class names')
    if kind is not None and kind not in KINDS:
        raise CatalogueError('unknown kind')
    identity = zal_adapter.identity()  # refuses when the adapter or ZAL sources changed since import
    rows = entries(None if kind is None else [kind], verify=False)[0]
    vocabulary = {name for row in rows for name in row['ontology_classes']} | {x for pair in AXIOMS for x in pair}
    unknown = sorted(set(required) - vocabulary)
    matches, unmatched = [], 0
    for start in range(0, len(rows), 100):
        batch = rows[start:start + 100]
        classes = {name for row in batch for name in row['ontology_classes']} | {x for pair in AXIOMS for x in pair}
        if len(classes) > 64:
            raise CatalogueError('ontology class limit exceeded for one batch')
        document = zal_adapter.parse_ontology_cnl(_ontology_source(batch, classes))
        classification = zal_adapter.classify_ontology(document)
        if classification['status'] != 'classified':
            raise CatalogueError('catalogue ontology did not classify: ' + classification['status'])
        for row in batch:
            derived = set(classification['types'].get(row['id'], ()))
            if set(required) <= derived:
                matches.append({'id': row['id'], 'kind': row['kind'], 'title': row['title'],
                                'explanation': {name: ('asserted' if name in row['ontology_classes'] else 'derived')
                                                for name in required}})
            else:
                unmatched += 1
    if zal_adapter.identity() != identity:
        raise CatalogueError('ZAL sources changed during the query')
    return {'schema': 'zeno-fcis/catalogue-query/1', 'required': required, 'kind': kind, 'matches': matches,
            'not_matched': unmatched, 'unknown_classes': unknown, 'authority': 'none',
            'scope': 'Classification by the in-tree ZAL positive-RL classifier over asserted vocabulary facts. An '
                     'entry that is not matched lacks a derivable fact (unknown), which is not evidence of the '
                     'opposite. Matching confers no behavioral authority and says nothing about evidence.'}


def _split(identifier):
    if type(identifier) is not str or ':' not in identifier:
        raise CatalogueError('unknown catalogue id')
    kind, name = identifier.split(':', 1)
    if kind not in KINDS or not NAME.fullmatch(name):
        raise CatalogueError('unknown catalogue id')
    return kind, name


def entry(identifier):
    """One entry with every check rerun live now; a kernel also gets its calling-convention obligations.

    A kernel's native run is the one exception: `entry` shows the recorded run bound to these exact bytes, and
    `recheck` runs it now."""
    kind, name = _split(identifier)
    rows, status = entries([kind], only=name, live=True)
    for row in rows:
        if row['id'] == identifier:
            if kind == 'kernel' and row['evidence'][0]['state'] == 'decoded-machine-checked':
                row['evidence'].insert(1, _kernel_obligations(row))
                row['quality'] = quality.grade(row)
            return row
    source = next(iter(status.values()))
    if source['status'] == 'refused' or source['refused_files']:
        raise CatalogueError(f'{identifier} could not be read: ' + json.dumps(source, sort_keys=True)[:400])
    raise CatalogueError('unknown catalogue id')


EXIT_FOR = {'refuted': 1, 'not-established': 2, 'stale': 65}


def recheck(identifier):
    """Re-establish one entry's evidence now, plus its further checks that can run here (native execution)."""
    row = entry(identifier)
    evidence = list(row['evidence'])
    if row['kind'] == 'kernel' and evidence[0]['state'] == 'decoded-machine-checked':
        native, replaces = _kernel_native(row)
        if replaces:  # it ran, or was attempted, or the bytes changed: the recorded run no longer stands
            evidence = [item for item in evidence if item['check'] != 'native'] + [native]
        elif native is not None:  # this host cannot run it: the recorded run stays, with the reason beside it
            evidence.append(native)
    established = [item for item in evidence if item['basis'] in ESTABLISHED]
    if not established and not any(item['state'] in EXIT_FOR for item in evidence):
        raise CatalogueError(f'{identifier} has no evidence to recheck; ' + evidence[0]['meaning'])
    expected_refutation = row['kind'] == 'idiom' and row['contract'].get('expected') == 'refuted'
    # A negative control must be refuted, and paired timing is an observation of speed that decides nothing. Every
    # other item decides, a recorded one included: a palette measured against library costs that changed is stale.
    states = {item['state'] for item in evidence if item['check'] != 'timing'
              and not (expected_refutation and item['state'] == 'refuted')}
    # A refutation is the most specific answer, then a changed source, then an open question.
    status = next((state for state in ('refuted', 'stale', 'not-established') if state in states), 'established')
    return {'schema': 'zeno-fcis/catalogue-recheck/1', 'id': identifier, 'evidence': evidence, 'status': status,
            'exit': EXIT_FOR.get(status, 0), 'quality': quality.grade(dict(row, evidence=evidence)),
            'authority': 'none', 'scope': 'Fresh checks on this checkout and host; the index stores no verdict.'}
