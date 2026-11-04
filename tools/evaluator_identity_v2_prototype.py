#!/usr/bin/env python3
"""Measure a release-independent evaluator identity on any git revision.

Prototype for docs/EVALUATOR_IDENTITY_V2_28.md. For each revision it reads the
evaluator source closure named by verification/verus/authority_v2_sources.json
with `git show REV:PATH`, so no checkout is needed, and computes two digests:

- version 1, the framing tools/evaluator_identity.py uses for the compiled
  `EVALUATOR` constant, over the committed bytes;
- version 2, the same framing with version word 2, over a normalized closure
  in which each internal release-version string is replaced by `@release`:
  the `[workspace.package]` version in `Cargo.toml`, the `=VERSION`
  requirement of each internal path dependency in the closure's crate
  manifests, and the version of each path package in `Cargo.lock` that
  records the workspace version. Every other byte is hashed as committed.

Version 2 is refused unless the normalization is exact and its premise holds:
every normalized file parses, its parsed form equals the original's with only
those fields replaced, the placeholder occurs nowhere before normalization,
each closure crate inherits the workspace version, and no closure source can
observe the version: `CARGO_PKG_*`; `option_env!`, `env!` or an include,
written with any delimiter and spacing, unless it is an include of a `.rs`
literal or `env!("CARGO_MANIFEST_DIR")` inside a `cfg(test)` module; a path
or rename that could call one of those macros under another name;
`macro_rules!`; `TypeId`, `type_name`, `core::any`/`std::any`; or a build
script in any crate directory that holds a closure path.

This measures a design. No build, gate, store or receipt reads it, and it
writes nothing. Exit status: 0 measured, 1 refused, 2 usage.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'verification/verus/authority_v2_sources.json'
SCHEMA = 'zeno-fcis/authority-source-closure/1'
GENERATED = 'crates/zeno-fcis-synthesis/src/finite/execution_v2/authority/evaluator.rs'
TOOLCHAIN = 'verification/verus/toolchain.json'
PIN_NAMES = ['@pin/core-profile', '@pin/runtime-toolchain', '@pin/verifier-toolchain']
MAGIC = b'ZENO-FCIS-EVALUATOR\0'
PLACEHOLDER = '@release'
# Bound one working-tree source read to 64 MiB; the approved closure is much smaller.
MAX_SOURCE_BYTES = 64 * 1024 * 1024
WORKSPACE = 'Cargo.toml'
LOCKFILE = 'Cargo.lock'
# Semantic version without build metadata; it cannot contain the placeholder.
RELEASE_VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
                             r'(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?')
HEADER = re.compile(r'[ \t]*\[\[?[ \t]*([^\[\]\n]+?)[ \t]*\]\]?[ \t]*(#[^\n]*)?\r?\n?')
DEPENDENCY_TABLE = re.compile(r'(target\..+\.)?(dev-|build-)?dependencies')
DEPENDENCY_KEYS = ('dependencies', 'dev-dependencies', 'build-dependencies')
OBSERVERS = re.compile(
    r'\bCARGO_PKG_\w*|\bTypeId\b|\btype_name(?:_of_val)?\b|\b(?:core|std)::any\b'
    # A path or rename that could call a reading macro under another name, or a
    # macro that could call one through a `$name!` fragment.
    r'|\b(?:core|std)::(?:option_env|include(?:_str|_bytes)?)\b(?!\s*!)'
    r'|\b(?:core|std)::env\b(?!\s*(?:!|::))'
    r'|\b(?:option_env|env|include(?:_str|_bytes)?)\s+as\b|\bmacro_rules\s*!')
# Every call of a macro that reads the environment or a file, whatever the delimiter and spacing.
READERS = re.compile(r'\b(option_env|env|include(?:_str|_bytes)?)\s*!\s*([(\[{])')
CLOSERS = {'(': ')', '[': ']', '{': '}'}
# The reviewed arguments: an include of a `.rs` literal, and the manifest directory in test code.
SOURCE_LITERAL = re.compile(r'\s*"[^"\n]*\.rs"\s*')
MANIFEST_DIR = re.compile(r'\s*"CARGO_MANIFEST_DIR"\s*')
# An inline module compiled only under `cfg(test)`; rustfmt indents its body.
TEST_MODULE = re.compile(r'^#\[cfg\((?:test|all\(test,[^\n]*\))\)\]\n(?:#\[[^\n]*\]\n)*mod \w+ \{\n', re.M)
TOP_LEVEL_LINE = re.compile(r'^\S[^\n]*', re.M)
CRATE_DIRECTORY = re.compile(r'(crates/[^/]+)/')
COMPILED = re.compile(r'pub const EVALUATOR: \[u8; 32\] = \[([^\]]*)\];')


class Refused(ValueError):
    """The revision's closure cannot be measured as stated."""


def git(root: Path, *arguments: str) -> bytes:
    result = subprocess.run(['git', *arguments], cwd=root, capture_output=True)
    if result.returncode:
        raise Refused(f'git {arguments[0]} failed: {result.stderr.decode(errors="replace").strip()}')
    return result.stdout


def resolve(root: Path, revision: str) -> str:
    if not revision or revision.startswith('-'):
        raise Refused(f'unsafe revision {revision!r}')
    try:
        return git(root, 'rev-parse', '--verify', '--quiet', f'{revision}^{{commit}}').decode().strip()
    except Refused:
        raise Refused(f'unknown revision {revision!r}') from None


def exists(root: Path, commit: str | None, path: str) -> bool:
    if commit is None:
        return (root / path).exists()
    return subprocess.run(['git', 'cat-file', '-e', f'{commit}:{path}'], cwd=root,
                          capture_output=True).returncode == 0


def read_files(root: Path, commit: str | None, paths: list[str]) -> dict[str, bytes]:
    """Committed bytes of regular files only; a symlink or submodule is refused."""
    if commit is None:
        files, remaining = {}, MAX_SOURCE_BYTES
        for name in paths:
            path = root / name
            if not safe_name(name) or any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
                raise Refused(f'missing, nonregular or symlink working-tree source: {name}')
            with path.open('rb') as stream:
                data = stream.read(remaining + 1)
            remaining -= len(data)
            if remaining < 0:
                raise Refused('SourceLimit: working-tree closure exceeds 64 MiB')
            files[name] = data
        return files
    listed = {}
    for entry in filter(None, git(root, 'ls-tree', '-z', commit, '--', *paths).split(b'\0')):
        meta, name = entry.split(b'\t', 1)
        mode, kind, _ = meta.split(b' ')
        listed[name.decode()] = (mode, kind)
    files = {}
    for path in paths:
        if listed.get(path) not in ((b'100644', b'blob'), (b'100755', b'blob')):
            raise Refused(f'missing, nonregular or symlink source at {commit[:12]}: {path}')
        files[path] = git(root, 'show', f'{commit}:{path}')
    return files


def safe_name(name: object, pin: bool = False) -> bool:
    pattern = r'@pin/[A-Za-z0-9_./-]+' if pin else r'[A-Za-z0-9_./-]+'
    return (isinstance(name, str) and re.fullmatch(pattern, name) is not None
            and all(part not in ('', '.', '..') for part in name.split('/')))


def closure_manifest(payload: bytes) -> dict:
    """The checks tools/evaluator_identity.py applies to the manifest itself."""
    try:
        raw = json.loads(payload)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise Refused(f'unreadable evaluator manifest: {error}') from error
    if not isinstance(raw, dict) or set(raw) != {'schema', 'paths', 'pins'} or raw['schema'] != SCHEMA:
        raise Refused('invalid evaluator manifest schema')
    paths, pins = raw['paths'], raw['pins']
    if (not isinstance(paths, list) or not paths or not all(safe_name(p) for p in paths)
            or paths != sorted(set(paths)) or GENERATED in paths):
        raise Refused('unsafe, duplicate, unsorted or self-including evaluator paths')
    if (not isinstance(pins, list) or not all(
            isinstance(p, dict) and set(p) == {'path', 'bytes'} and safe_name(p['path'], True)
            and isinstance(p['bytes'], str)
            and all(32 <= ord(c) <= 126 or c in '\n\r\t' for c in p['bytes']) for p in pins)
            or [p['path'] for p in pins] != PIN_NAMES):
        raise Refused('missing, extra, duplicate or unsafe evaluator pin')
    return raw


def encode(version: int, rows: list[tuple[str, bytes]]) -> bytes:
    """MAGIC, u32-BE version, u64-BE row count, then sorted (u64-BE length, path, SHA-256)."""
    names = [name for name, _ in rows]
    if len(set(names)) != len(names) or not all(safe_name(n, n.startswith('@pin/')) for n in names):
        raise Refused('duplicate or unsafe evaluator row')
    out = bytearray(MAGIC + version.to_bytes(4, 'big') + len(rows).to_bytes(8, 'big'))
    for name, payload in sorted(rows):
        path = name.encode('ascii')
        out += len(path).to_bytes(8, 'big') + path + hashlib.sha256(payload).digest()
    return bytes(out)


def parse(path: str, text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise Refused(f'{path}: not valid TOML: {error}') from error


def decode(path: str, payload: bytes) -> str:
    try:
        return payload.decode('utf-8')
    except UnicodeError as error:
        raise Refused(f'{path}: not UTF-8') from error


def tables(text: str):
    """Each line with the name of the table it belongs to (spaces around dots removed)."""
    table = ''
    for index, line in enumerate(text.splitlines(keepends=True)):
        header = HEADER.fullmatch(line)
        if header:
            table = re.sub(r'\s*\.\s*', '.', header.group(1))
        yield index, table, line


def checked(path: str, text: str, lines: list[str], expected: dict) -> str:
    """The rewritten text, only if it parses to exactly the expected structure."""
    result = ''.join(lines)
    if parse(path, result) != expected:
        raise Refused(f'{path}: unsupported or malformed manifest form; the normalization '
                      'would change more or less than the release-version fields')
    return result


def release_version(text: str) -> str:
    version = parse(WORKSPACE, text).get('workspace', {}).get('package', {}).get('version')
    if not isinstance(version, str) or not RELEASE_VERSION.fullmatch(version):
        raise Refused(f'{WORKSPACE}: [workspace.package] version is missing or not a release version')
    return version


def normalize_workspace(text: str, release: str) -> tuple[str, int]:
    expected = parse(WORKSPACE, text)
    expected['workspace']['package']['version'] = PLACEHOLDER
    lines, replaced = text.splitlines(keepends=True), 0
    pattern = re.compile(r'([ \t]*version[ \t]*=[ \t]*")' + re.escape(release) + r'("[ \t]*(#[^\n]*)?\r?\n?)')
    for index, table, line in tables(text):
        match = pattern.fullmatch(line) if table == 'workspace.package' else None
        if match:
            lines[index], replaced = match.group(1) + PLACEHOLDER + match.group(2), replaced + 1
    return checked(WORKSPACE, text, lines, expected), replaced


def dependency_tables(data: dict):
    for key in DEPENDENCY_KEYS:
        if isinstance(data.get(key), dict):
            yield data[key]
    for target in (data.get('target') or {}).values():
        for key in DEPENDENCY_KEYS:
            if isinstance(target, dict) and isinstance(target.get(key), dict):
                yield target[key]


def normalize_crate(path: str, text: str, release: str) -> tuple[str, str, int]:
    """The crate's package name, its normalized manifest and the replacement count."""
    data = parse(path, text)
    package = data.get('package')
    if not isinstance(package, dict) or not isinstance(package.get('name'), str):
        raise Refused(f'{path}: no [package] name')
    if package.get('version') != {'workspace': True}:
        raise Refused(f'{path}: the package does not inherit the workspace version')
    if 'build' in package or 'links' in package:
        raise Refused(f'{path}: a build script or native link can observe the version')
    expected = copy.deepcopy(data)
    for table in dependency_tables(expected):
        for name, spec in table.items():
            if not isinstance(spec, dict):
                continue
            if spec.get('workspace') is True:
                raise Refused(f'{path}: dependency {name} inherits from the workspace, which is not supported')
            if 'path' in spec and 'version' in spec:
                if spec['version'] != '=' + release:
                    raise Refused(f'{path}: internal dependency {name} requires {spec["version"]!r}, '
                                  f'not ={release}')
                spec['version'] = '=' + PLACEHOLDER
    lines, replaced = text.splitlines(keepends=True), 0
    pattern = re.compile(r'(\bversion[ \t]*=[ \t]*"=)' + re.escape(release) + '"')
    for index, table, line in tables(text):
        rewritable = DEPENDENCY_TABLE.fullmatch(table) and 'path' in line and not line.lstrip().startswith('#')
        found = list(pattern.finditer(line)) if rewritable else []
        if len(found) == 1:
            start, end = found[0].span()
            lines[index] = line[:start] + found[0].group(1) + PLACEHOLDER + '"' + line[end:]
            replaced += 1
    return package['name'], checked(path, text, lines, expected), replaced


def normalize_lock(text: str, release: str, crates: set[str]) -> tuple[str, int]:
    data = parse(LOCKFILE, text)
    if set(data) - {'version', 'package'} or data.get('version') not in (3, 4) \
            or not isinstance(data.get('package'), list):
        raise Refused(f'{LOCKFILE}: not a version 3 or 4 lockfile of packages only')
    expected, recorded = copy.deepcopy(data), {}
    for package in expected['package']:
        if not (isinstance(package, dict) and isinstance(package.get('name'), str)
                and isinstance(package.get('version'), str)):
            raise Refused(f'{LOCKFILE}: a package without a name or version')
        if 'source' not in package:
            recorded.setdefault(package['name'], []).append(package['version'])
            if package['version'] == release:
                package['version'] = PLACEHOLDER
    for crate in sorted(crates):
        if recorded.get(crate) != [release]:
            raise Refused(f'{LOCKFILE}: records {crate} at {recorded.get(crate)}, not the workspace '
                          f'version {release}')
    lines, replaced, block = text.splitlines(keepends=True), 0, None
    field = re.compile(r'(name|version|source) = "([^"\n]*)"\r?\n?')

    def close(block):
        nonlocal replaced
        if block is None or 'source' in block or block.get('version', (0, ''))[1] != release:
            return
        index = block['version'][0]
        lines[index] = lines[index].replace(f'"{release}"', f'"{PLACEHOLDER}"', 1)
        replaced += 1
    for index, line in enumerate(text.splitlines(keepends=True)):
        if line.rstrip('\r\n') == '[[package]]':
            close(block)
            block = {}
        elif block is not None and (match := field.fullmatch(line)):
            if match.group(1) in block:
                raise Refused(f'{LOCKFILE}: duplicate {match.group(1)} in one package')
            block[match.group(1)] = (index, match.group(2))
    close(block)
    return checked(LOCKFILE, text, lines, expected), replaced


def cfg_test_modules(text: str) -> list[tuple[int, int]]:
    """Spans of `cfg(test)` inline modules: from the `mod NAME {` line at column 0
    to the next line at column 0, which must be `}`; any other layout is not one."""
    spans = []
    for header in TEST_MODULE.finditer(text):
        end = TOP_LEVEL_LINE.search(text, header.end())
        if end and end.group(0) == '}':
            spans.append((header.end(), end.start()))
    return spans


def reviewed_reader(text: str, call: re.Match, tests: list[tuple[int, int]]) -> bool:
    name, closer = call.group(1), CLOSERS[call.group(2)]
    argument = SOURCE_LITERAL if name.startswith('include') else MANIFEST_DIR if name == 'env' else None
    match = argument.match(text, call.end()) if argument else None
    if match is None or not text.startswith(closer, match.end()):
        return False
    # The manifest directory is a build path, which can contain the release version.
    return name != 'env' or any(start <= call.start() < end for start, end in tests)


def version_observers(root: Path, commit: str, files: dict[str, bytes]) -> list[str]:
    found = []
    for path, payload in sorted(files.items()):
        if path.endswith('.rs'):
            text = decode(path, payload)
            tests = cfg_test_modules(text)
            matches = [*OBSERVERS.finditer(text),
                       *(call for call in READERS.finditer(text) if not reviewed_reader(text, call, tests))]
            for match in sorted(matches, key=lambda match: match.start()):
                line = text.count('\n', 0, match.start()) + 1
                found.append(f'{path}:{line}: {match.group(0).strip()}')
    # Closure sources compile in the crate whose directory holds them, even when
    # that crate's manifest is outside the closure.
    for directory in sorted({match.group(1) for path in files if (match := CRATE_DIRECTORY.match(path))}):
        script, manifest = directory + '/build.rs', directory + '/Cargo.toml'
        if exists(root, commit, script):
            found.append(f'{script}: build script')
        if manifest not in files and exists(root, commit, manifest):
            text = decode(manifest, read_files(root, commit, [manifest])[manifest])
            package = parse(manifest, text).get('package')
            if isinstance(package, dict) and ('build' in package or 'links' in package):
                found.append(f'{manifest}: build script or native link')
    return found


def normalize(root: Path, commit: str, files: dict[str, bytes]) -> tuple[str, dict[str, bytes], dict[str, int]]:
    """The release version, the closure with every internal release-version string replaced, and counts."""
    for path in (WORKSPACE, LOCKFILE):
        if path not in files:
            raise Refused(f'the closure does not contain {path}')
    crates = [p for p in files if p.endswith('/Cargo.toml')]
    edited = [WORKSPACE, LOCKFILE, *crates]
    texts = {path: decode(path, files[path]) for path in edited}
    for path, text in texts.items():
        if PLACEHOLDER in text:
            raise Refused(f'{path}: already contains the placeholder {PLACEHOLDER}')
    release = release_version(texts[WORKSPACE])
    observers = version_observers(root, commit, files)
    if observers:
        raise Refused('closure code can observe the release version: ' + '; '.join(observers))
    normalized, counts, names = dict(files), {}, set()
    text, counts[WORKSPACE] = normalize_workspace(texts[WORKSPACE], release)
    normalized[WORKSPACE] = text.encode()
    for path in crates:
        name, text, counts[path] = normalize_crate(path, texts[path], release)
        normalized[path] = text.encode()
        names.add(name)
    text, counts[LOCKFILE] = normalize_lock(texts[LOCKFILE], release, names)
    normalized[LOCKFILE] = text.encode()
    return release, normalized, counts


def compiled_constant(root: Path, commit: str) -> str | None:
    if not exists(root, commit, GENERATED):
        return None
    match = COMPILED.search(decode(GENERATED, read_files(root, commit, [GENERATED])[GENERATED]))
    values = re.findall(r'0x([0-9a-f]{2})', match.group(1)) if match else []
    return ''.join(values) if len(values) == 32 else None


def measure(root: Path, revision: str) -> dict:
    commit = None if revision == 'WORKTREE' else resolve(root, revision)
    raw = closure_manifest(read_files(root, commit, [MANIFEST])[MANIFEST])
    files = read_files(root, commit, raw['paths'])
    if raw['pins'][2]['bytes'].encode() != read_files(root, commit, [TOOLCHAIN])[TOOLCHAIN]:
        raise Refused('verifier pin differs from pinned toolchain')
    pins = [(pin['path'], pin['bytes'].encode()) for pin in raw['pins']]
    release, normalized, counts = normalize(root, commit, files)
    v1 = hashlib.sha256(encode(1, [*files.items(), *pins])).hexdigest()
    compiled = compiled_constant(root, commit)
    return {
        'revision': revision, 'commit': resolve(root, 'HEAD') if commit is None else commit,
        'working_tree': commit is None, 'release_version': release,
        'v1': v1, 'v1_equals_compiled': None if compiled is None else compiled == v1,
        'v2': hashlib.sha256(encode(2, [*normalized.items(), *pins])).hexdigest(),
        'rows': len(files) + len(pins), 'normalized_fields': counts,
        '_files': files, '_normalized': normalized, '_pins': dict(pins),
    }


def public(report: dict) -> dict:
    return {key: value for key, value in report.items() if not key.startswith('_')}


def changed_rows(a: dict, b: dict, key: str) -> list[str]:
    left, right = {**a[key], **a['_pins']}, {**b[key], **b['_pins']}
    return sorted(name for name in left.keys() | right.keys() if left.get(name) != right.get(name))


def text_difference(before: bytes | None, after: bytes | None, limit: int = 60) -> list[str]:
    lines = list(difflib.unified_diff((before or b'').decode('utf-8', 'replace').splitlines(),
                                      (after or b'').decode('utf-8', 'replace').splitlines(),
                                      lineterm='', n=0))
    lines = [line for line in lines[2:] if not line.startswith('@@')]
    return lines[:limit] + ([f'... {len(lines) - limit} more lines'] if len(lines) > limit else [])


def compare(root: Path, first: str, second: str) -> dict:
    a, b = measure(root, first), measure(root, second)
    remaining = changed_rows(a, b, '_normalized')
    both = lambda name, key: ({**a[key], **a['_pins']}.get(name), {**b[key], **b['_pins']}.get(name))
    return {
        'first': public(a), 'second': public(b),
        'v1_equal': a['v1'] == b['v1'], 'v2_equal': a['v2'] == b['v2'],
        'v1_rows_differ': changed_rows(a, b, '_files'), 'v2_rows_differ': remaining,
        'v2_differences': {name: text_difference(*both(name, '_normalized')) for name in remaining},
    }


def relation(root: Path, current: str, earlier: list[str]) -> dict:
    """The predecessor relation the design records: earlier v1 digests of the same v2 evaluator."""
    now = measure(root, current)
    predecessors, others = [], []
    for revision in earlier:
        then = measure(root, revision)
        row = {key: then[key] for key in ('revision', 'commit', 'release_version', 'v1')}
        if then['v2'] == now['v2']:
            predecessors.append(row)
        else:
            others.append({**row, 'v2': then['v2'], 'v2_rows_differ': changed_rows(then, now, '_normalized')})
    return {'schema': 'zeno-fcis/evaluator-predecessors/1 (proposed)', 'current': public(now),
            'predecessors': predecessors, 'not_predecessors': others}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, default=ROOT, help='git repository to read (default: this one)')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('digest', help='both digests of each revision').add_argument('revisions', nargs='+')
    pair = commands.add_parser('compare', help='both digests of two revisions and the rows that differ')
    pair.add_argument('first')
    pair.add_argument('second')
    chain = commands.add_parser('relation', help='which earlier revisions name the same v2 evaluator')
    chain.add_argument('current')
    chain.add_argument('earlier', nargs='+')
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == 'digest':
            result = [public(measure(arguments.root, revision)) for revision in arguments.revisions]
        elif arguments.command == 'compare':
            result = compare(arguments.root, arguments.first, arguments.second)
        else:
            result = relation(arguments.root, arguments.current, arguments.earlier)
    except Refused as error:
        print(f'evaluator-identity-v2: REFUSED: {error}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
