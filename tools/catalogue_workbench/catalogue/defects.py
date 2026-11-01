"""The catalogue defect log: what went wrong, why earlier checks missed it, and what now guards against it.

`catalogue/defect_log.json` records defects and process gaps of the workbench and its libraries. Each record names
the cause of the defect (`root_cause`), the reason earlier checks did not catch it (`escape_cause`), the containment,
the process change, and the tests that guard it. `check` validates the log:

- every field is present and every closed field takes one of its listed values;
- identifiers are unique and in ascending order;
- a fixed defect names at least one guarding test, because a fix without a guard can regress silently;
- every named test exists: a Python test as path::Class::method (or path::function), found in the file's syntax
  tree, and a JavaScript test as path::name, found as a test("name", ...) call.

`metrics` summarises the log the way a quality review reads it: counts by status, kind, severity, category and the
stage that found each record; escapes (defects found after development, by review, acceptance, measurement or
grading); and the residual risks (records that are not fixed, and contained defects without a guard).

The log is kept in the repository, reviewed, and grants no authority. Quality grades show each entry's current
evidence; this log shows how the process failed and changed.
"""
from __future__ import annotations

import ast
from datetime import date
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


def _skipped(node):
    """Whether a class or function is skipped unconditionally by a decorator (a conditional skip is not)."""
    for decorator in getattr(node, 'decorator_list', ()):
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Attribute) and target.attr == 'skip' or isinstance(target, ast.Name) and target.id == 'skip':
            return True
    return False


def _python_test(path, names):
    """None when path::names is a test that runs, else why not: a module-level test_ function, or a test_
    method of a class that derives from another class, neither skipped unconditionally."""
    tree = ast.parse(path.read_text(), filename=str(path))
    kinds = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    if len(names) == 1:
        found = next((node for node in tree.body if isinstance(node, kinds[1:]) and node.name == names[0]), None)
        owner = None
    else:
        owner = next((node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == names[0]), None)
        found = owner and next((node for node in owner.body if isinstance(node, kinds[1:]) and node.name == names[1]),
                               None)
    if found is None:
        return 'no such test in the file'
    if not found.name.startswith('test'):
        return 'not a test: a test function or method name starts with test'
    if owner is not None and not owner.bases:
        return 'not a test: its class derives from no test case class'
    if _skipped(found) or (owner is not None and _skipped(owner)):
        return 'the test is skipped unconditionally'
    return None


_JS_TEST = re.compile(r'^[ \t]*test\([ \t]*(["\'`])(.*?)\1[ \t]*,', re.M)


def _javascript_test(path, name):
    """None when a test("name", ...) call starts a line of the file (so a comment or a string does not count)."""
    names = [match[2] for match in _JS_TEST.finditer(path.read_text())]
    return None if name in names else 'no such test in the file'


def _test_file(path):
    return (path.suffix == '.py' and (path.name.startswith('test_') or path.name.endswith('_test.py'))
            or path.name.endswith('.test.js'))


def resolve(reference, root=REPOSITORY):
    """None when the named test exists and runs, else the reason it does not resolve."""
    if type(reference) is not str:
        return 'not a test reference'
    parts = reference.split('::')
    if len(parts) < 2 or not all(parts):
        return 'not of the form path::test'
    path = root / parts[0]
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        return 'no such test file'
    if not _test_file(path):
        return 'not a test file'
    if path.suffix == '.py':
        return _python_test(path, parts[1:]) if len(parts) in (2, 3) else 'not of the form path::Class::test'
    return _javascript_test(path, parts[1]) if len(parts) == 2 else 'not of the form path::test name'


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


def metrics(value):
    records = value['records']
    defects = [record for record in records if record['kind'] == 'defect']
    return {
        'records': len(records), 'by_status': _count(records, 'status'), 'by_kind': _count(records, 'kind'),
        'by_severity': _count(records, 'severity'), 'by_category': _count(records, 'category'),
        'by_found_in': _count(records, 'found_in'),
        'escapes': sorted(record['id'] for record in defects if record['found_in'] != 'development'),
        'open': sorted(record['id'] for record in records if record['status'] == 'open'),
        'unguarded': sorted(record['id'] for record in records
                            if record['status'] != 'fixed' and not record['guarded_by']),
    }


def report(path=LOG, root=REPOSITORY):
    """The validated log with its metrics; `status` is valid or invalid."""
    value = load(path)
    problems = check(value, root)
    return {'schema': 'zeno-fcis/catalogue-defects/1', 'status': 'invalid' if problems else 'valid',
            'problems': problems, 'metrics': None if problems else metrics(value), 'records': value['records'],
            'scope': value.get('scope'), 'authority': 'none'}
