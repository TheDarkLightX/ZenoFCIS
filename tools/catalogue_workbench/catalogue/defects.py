"""The catalogue defect log: what went wrong, why earlier checks missed it, and what now guards against it.

`catalogue/defect_log.json` records defects and process gaps of the workbench and its libraries. Each record names
the cause of the defect (`root_cause`), the reason earlier checks did not catch it (`escape_cause`), the containment,
the process change, and the tests that guard it. `check` validates the log:

- every field is present and every closed field takes one of its listed values;
- identifiers are unique and in ascending order;
- a fixed defect names at least one guarding test, because a fix without a guard can regress silently;
- every named test exists and is collected by its runner, and none is skipped unconditionally: a Python test as
  path::Class::method, found in the file's syntax tree as a test method of a class that derives, through classes
  of the same file, from unittest's TestCase (unittest collects no module-level function); a JavaScript test as
  path::name, found as a test("name", ...) call that starts a line.

This is a reading of the source, not a run: a test skipped under a condition (skipIf or skipUnless on the test or
a class it inherits from in the file, or a SkipTest raised or skipTest called while its class is set up) is
collected, but may not run on a given host. `conditional` says which guards those are.

`metrics` summarises the log the way a quality review reads it: counts by status, kind, severity, category and the
stage that found each record; escapes (defects found after development, by review, acceptance, measurement or
grading); and the residual risks (records that are not fixed, contained defects without a guard, and records whose
every guard is conditional, so a host where the conditions fail runs none of them).

The log is kept in the repository, reviewed, and grants no authority. Quality grades show each entry's current
evidence; this log shows how the process failed and changed.
"""
from __future__ import annotations

import ast
from datetime import date
import functools
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[2]
LOG = HERE / 'defect_log.json'
SCHEMA = 'zeno-fcis/catalogue-defect-log/1'
FIELDS = ('id', 'kind', 'title', 'severity', 'category', 'found', 'found_by', 'found_in', 'introduced_in',
          'affects', 'symptom', 'root_cause', 'escape_cause', 'containment', 'process_fix', 'guarded_by', 'status',
          'fixed_in')
OPTIONAL = ('commit',)
CLOSED = {
    'kind': ('defect', 'gap'),
    'severity': ('high', 'medium', 'low'),
    'category': ('evidence-integrity', 'identity-binding', 'error-contract', 'scope', 'resource-limit', 'labelling',
                 'behaviour-change', 'performance', 'tooling', 'measurement-system', 'privacy', 'meaning',
                 'concurrency'),
    'found_in': ('development', 'review', 'acceptance', 'measurement', 'grading'),
    'status': ('open', 'contained', 'fixed'),
}
IDENTIFIER = re.compile(r'D-[0-9]{3}')
DATE = re.compile(r'20[0-9]{2}-[01][0-9]-[0-3][0-9]')
COMMIT = re.compile(r'[0-9a-f]{7,40}')


class DefectLogError(ValueError):
    """The defect log cannot be read."""


def load(path=LOG):
    if path.is_symlink() or not path.is_file():
        raise DefectLogError('defect log missing or symlinked')
    value = json.loads(path.read_text())
    if type(value) is not dict or value.get('schema') != SCHEMA or type(value.get('records')) is not list:
        raise DefectLogError('unsupported defect log')
    return value


TEST_CASES = ('TestCase', 'IsolatedAsyncioTestCase')  # unittest's test case classes
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
SET_UP = ('setUp', 'setUpClass', 'asyncSetUp')


def _name(node):
    """The last name of a Name or dotted Attribute expression, else None."""
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None


def _skip(node):
    """'always' when a decorator skips a class or function unconditionally, 'conditional' when skipIf or
    skipUnless does, else None."""
    found = None
    for decorator in getattr(node, 'decorator_list', ()):
        name = _name(decorator.func if isinstance(decorator, ast.Call) else decorator)
        if name == 'skip':
            return 'always'
        if name in ('skipIf', 'skipUnless'):
            found = 'conditional'
    return found


def _skips_while_set_up(body, names=SET_UP):
    """Whether a set-up function in `body` (a class's methods, or a module's setUpModule) raises SkipTest or calls
    skipTest, which skips tests at run time."""
    for method in body:
        if isinstance(method, FUNCTIONS) and method.name in names:
            for node in ast.walk(method):
                if isinstance(node, ast.Raise) and node.exc is not None and _name(
                        node.exc.func if isinstance(node.exc, ast.Call) else node.exc) == 'SkipTest':
                    return True
                if isinstance(node, ast.Call) and _name(node.func) == 'skipTest':
                    return True
    return False


def _lineage(owner, classes):
    """(the class and every class of the same file it inherits from, whether it derives from a unittest test case
    class). A base imported from another module is not followed, so such a class is not shown to be a test case."""
    chain, pending, case = [], [owner], False
    while pending:
        node = pending.pop()
        if any(node is seen for seen in chain):
            continue
        chain.append(node)
        for base in node.bases:
            name = _name(base)
            if name in classes and classes[name] is not node:
                pending.append(classes[name])
            elif name in TEST_CASES:
                case = True
    return chain, case


@functools.lru_cache(maxsize=32)
def _parse(text):
    """The syntax tree of a test file's text, kept while the text is unchanged (a log names one file many times)."""
    return ast.parse(text)


def _python_test(path, names):
    """(None, conditional) when path::Class::method is a test that unittest collects and does not skip
    unconditionally, with whether a condition may skip it; else (why not, False)."""
    tree = _parse(path.read_text())
    if len(names) == 1:
        return 'not a test unittest collects: name a test method as path::Class::method', False
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    owner = classes.get(names[0])
    found = owner and next((node for node in owner.body if isinstance(node, FUNCTIONS) and node.name == names[1]),
                           None)
    if found is None:
        return 'no such test in the file', False
    if not found.name.startswith('test'):
        return 'not a test: a test method name starts with test', False
    chain, case = _lineage(owner, classes)
    if not case:
        return 'not a test: its class does not derive from unittest.TestCase through classes of this file', False
    skips = [_skip(found)] + [_skip(node) for node in chain]
    if 'always' in skips:
        return 'the test is skipped unconditionally', False
    return None, ('conditional' in skips or _skips_while_set_up(tree.body, ('setUpModule',))
                  or any(_skips_while_set_up(node.body) for node in chain))


_JS_TEST = re.compile(r'^[ \t]*test\([ \t]*(["\'`])(.*?)\1[ \t]*,', re.M)


def _javascript_test(path, name):
    """None when a test("name", ...) call starts a line of the file (so a comment or a string does not count)."""
    names = [match[2] for match in _JS_TEST.finditer(path.read_text())]
    return None if name in names else 'no such test in the file'


def _test_file(path):
    return (path.suffix == '.py' and (path.name.startswith('test_') or path.name.endswith('_test.py'))
            or path.name.endswith('.test.js'))


def _inspect(reference, root):
    """(None, conditional) when the named test exists, is collected and is not skipped unconditionally, with
    whether a condition may skip it; else (the reason it does not resolve, False)."""
    if type(reference) is not str:
        return 'not a test reference', False
    parts = reference.split('::')
    if len(parts) < 2 or not all(parts):
        return 'not of the form path::test', False
    path = root / parts[0]
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return 'no such test file', False
    if not _test_file(path):
        return 'not a test file', False
    if path.suffix == '.py':
        return _python_test(path, parts[1:]) if len(parts) in (2, 3) else ('not of the form path::Class::test', False)
    return (_javascript_test(path, parts[1]) if len(parts) == 2 else 'not of the form path::test name'), False


def resolve(reference, root=REPOSITORY):
    """None when the named test exists, is collected by its runner and is not skipped unconditionally, else the
    reason it does not resolve. A test skipped under a condition resolves; `conditional` says so."""
    return _inspect(reference, root)[0]


def conditional(reference, root=REPOSITORY):
    """Whether a resolving test is skipped under a condition (skipIf or skipUnless, or a SkipTest at set-up), so it
    may not run on a given host. A reference that does not resolve is not conditional: `resolve` reports it."""
    reason, skippable = _inspect(reference, root)
    return reason is None and skippable


def _date(text):
    try:
        return type(text) is str and DATE.fullmatch(text) is not None and date.fromisoformat(text) is not None
    except ValueError:
        return False


def check(value, root=REPOSITORY):
    """Every problem with the log, as {'id', 'problem'}; an empty list means the log is valid. Malformed records
    are reported, never raised."""
    problems, previous = [], ''
    for index, record in enumerate(value['records']):
        name = record.get('id') if type(record) is dict and type(record.get('id')) is str else f'record {index}'

        def problem(text):
            problems.append({'id': name, 'problem': text})
        if type(record) is not dict:
            problem('not an object')
            continue
        missing = [field for field in FIELDS if field not in record]
        extra = sorted(set(record) - set(FIELDS) - set(OPTIONAL))
        if missing or extra:
            problem('fields: missing ' + ', '.join(missing) + ('; unknown ' + ', '.join(extra) if extra else ''))
            continue
        if type(record['id']) is not str or not IDENTIFIER.fullmatch(record['id']) or record['id'] <= previous:
            problem('identifiers must be D-NNN, unique and ascending')
        else:
            previous = record['id']
        for field, allowed in CLOSED.items():
            if type(record[field]) is not str or record[field] not in allowed:
                problem(f'{field} must be one of ' + ', '.join(allowed))
        if not _date(record['found']):
            problem('found must be a calendar date YYYY-MM-DD')
        texts = ('title', 'found_by', 'introduced_in', 'symptom', 'root_cause', 'escape_cause', 'containment',
                 'process_fix')
        for field in texts:
            if type(record[field]) is not str or not record[field].strip():
                problem(field + ' must be a non-empty string')
        if type(record['affects']) is not list or not record['affects'] or any(
                type(item) is not str or not item for item in record['affects']):
            problem('affects must list at least one path or area')
        if type(record['guarded_by']) is not list or any(type(item) is not str for item in record['guarded_by']):
            problem('guarded_by must be a list of test references')
            continue
        for reference in record['guarded_by']:
            reason = resolve(reference, root)
            if reason:
                problem(f'guard {reference}: {reason}')
        if record['status'] == 'fixed':
            if not record['guarded_by']:
                problem('a fixed defect needs at least one guarding test')
            if type(record['fixed_in']) is not str or not record['fixed_in'].strip():
                problem('a fixed defect names the release line it was fixed in')
        elif record['fixed_in'] is not None:
            problem('fixed_in is set only when the status is fixed')
        if 'commit' in record and (type(record['commit']) is not str or not COMMIT.fullmatch(record['commit'])):
            problem('commit must be a hexadecimal commit id')
    return problems


def _count(records, field):
    counts = {}
    for record in records:
        counts[record[field]] = counts.get(record[field], 0) + 1
    return counts


def metrics(value, root=REPOSITORY):
    """The summary of a valid log; guards are read again to say which are conditional."""
    records = value['records']
    defects = [record for record in records if record['kind'] == 'defect']
    skippable = {reference: conditional(reference, root) for record in records for reference in record['guarded_by']}
    return {
        'records': len(records), 'by_status': _count(records, 'status'), 'by_kind': _count(records, 'kind'),
        'by_severity': _count(records, 'severity'), 'by_category': _count(records, 'category'),
        'by_found_in': _count(records, 'found_in'),
        'escapes': sorted(record['id'] for record in defects if record['found_in'] != 'development'),
        'open': sorted(record['id'] for record in records if record['status'] == 'open'),
        'unguarded': sorted(record['id'] for record in records
                            if record['status'] != 'fixed' and not record['guarded_by']),
        'conditional_guards': sorted(reference for reference, flag in skippable.items() if flag),
        'guarded_only_conditionally': sorted(record['id'] for record in records if record['guarded_by']
                                             and all(skippable[reference] for reference in record['guarded_by'])),
    }


def report(path=LOG, root=REPOSITORY):
    """The validated log with its metrics; `status` is valid or invalid."""
    value = load(path)
    problems = check(value, root)
    return {'schema': 'zeno-fcis/catalogue-defects/1', 'status': 'invalid' if problems else 'valid',
            'problems': problems, 'metrics': None if problems else metrics(value, root), 'records': value['records'],
            'scope': value.get('scope'), 'authority': 'none'}
