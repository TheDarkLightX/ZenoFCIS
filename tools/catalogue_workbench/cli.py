"""Command line for the 2.8 catalogue workbench.

From the repository root: python3 -B tools/catalogue_workbench/cli.py COMMAND ...

Exit codes follow the shared contract in docs/CLI_REFERENCE.md: 0 positive verdict or completed query,
1 negative verdict (refuted, mismatch, replay mismatch), 2 unknown (incomplete search, missing evidence),
3 tool or filesystem failure, 64 invalid usage, 65 refused input. No command grants authority.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # direct invocation already puts this directory first
    sys.path.insert(0, str(HERE))

import catalogue  # noqa: E402
from core import engine, refinement_search  # noqa: E402
from core.strict import Refusal, canonical  # noqa: E402
import zal_adapter  # noqa: E402


def _print(value):
    sys.stdout.write(json.dumps(value, sort_keys=True, indent=1) + '\n')


def _goal_request(goal, max_candidates):
    examples = {item['id']: item for item in zal_adapter.examples()}
    if goal not in examples:
        raise Refusal('unknown goal; choose one of ' + ', '.join(examples))
    return {'example_id': goal, 'zal_source': examples[goal]['zal_source'], 'max_candidates': max_candidates,
            'candidate_id': None}


def _write_new(path, value):
    target = Path(path)
    with target.open('x') as handle:  # never replaces an existing file
        handle.write(canonical(value).decode() + '\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    listing = commands.add_parser('catalogue', help='list index entries, or a summary with --summary')
    listing.add_argument('--kind', choices=catalogue.KINDS)
    listing.add_argument('--summary', action='store_true')
    commands.add_parser('show', help='one index entry').add_argument('--id', required=True)
    commands.add_parser('coverage', help='coverage of the declared syllabus')
    query = commands.add_parser('query', help='entries whose ZAL-derived classes include every --class')
    query.add_argument('--class', dest='classes', action='append', required=True)
    query.add_argument('--kind', choices=catalogue.KINDS)
    commands.add_parser('recheck', help="run an entry's recheck command now").add_argument('--id', required=True)
    commands.add_parser('goals', help='registered goals with their ZAL sources')
    search = commands.add_parser('search', help='bounded finite search for one registered goal')
    search.add_argument('--goal', required=True)
    search.add_argument('--max-candidates', type=int, default=32)
    search.add_argument('--receipt-out', help='write a source-bound receipt to this new file')
    compare = commands.add_parser('compare', help='three-arm search comparison for one goal')
    compare.add_argument('--goal', required=True)
    compare.add_argument('--max-depth', type=int)
    compare.add_argument('--receipt-out')
    replay = commands.add_parser('replay', help='semantically replay a finite or comparison receipt')
    replay.add_argument('--receipt', required=True)
    commands.add_parser('recipe', help='run one fixed recipe example').add_argument('--id', required=True)
    commands.add_parser('defects', help='validate the defect log and summarise it; exit 1 when it is invalid')
    record = commands.add_parser('record-checks', help='rerun the slow checks; write a new record or verify it')
    choice = record.add_mutually_exclusive_group(required=True)
    choice.add_argument('--out', help='write a fresh check record to this new file')
    choice.add_argument('--verify', action='store_true', help='compare a fresh run with the committed record')
    serve = commands.add_parser('serve', help='local loopback web workbench')
    serve.add_argument('--port', type=int, default=8765)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return 64 if exit_.code not in (0, None) else 0
    try:
        if args.command == 'catalogue':
            if args.summary:
                _print(catalogue.summary())
            else:
                _print(catalogue.entries(None if args.kind is None else [args.kind])[0])
            return 0
        if args.command == 'show':
            _print(catalogue.entry(args.id))
            return 0
        if args.command == 'coverage':
            _print(catalogue.coverage())
            return 0
        if args.command == 'query':
            _print(catalogue.query(args.classes, args.kind))
            return 0
        if args.command == 'recheck':
            result = catalogue.recheck(args.id)
            _print(result)
            return result['exit']  # 0 established, 1 refuted, 2 not established, 65 stale
        if args.command == 'goals':
            _print([{'id': item['id'], 'title': item['title'], 'zal_source': item['zal_source'],
                     'domain': engine.domains()[item['id']]} for item in zal_adapter.examples()])
            return 0
        if args.command == 'search':
            request = _goal_request(args.goal, args.max_candidates)
            result = engine.run_request(request)
            if args.receipt_out:
                _write_new(args.receipt_out, engine.receipt(request, result))
            _print(result)
            if result['outcome'] == 'equivalent':
                return 0
            return 2 if result['outcome'] == 'unknown' else 1
        if args.command == 'compare':
            if args.goal not in engine.GOALS:
                raise Refusal('unknown goal; choose one of ' + ', '.join(engine.GOALS))
            depth = args.max_depth if args.max_depth is not None else refinement_search.default_depths()[args.goal]
            request = {'example_id': args.goal, 'zal_source': _goal_request(args.goal, 32)['zal_source'],
                       'max_depth': depth}
            result = refinement_search.compare(request)
            if args.receipt_out:
                _write_new(args.receipt_out, refinement_search.receipt(request, result))
            _print(result)
            return 0
        if args.command == 'replay':
            document = json.loads(Path(args.receipt).read_text())
            schema = document.get('schema') if isinstance(document, dict) else None
            replayer = engine.replay if schema == 'zenofcis-workbench/finite-evidence/1' else refinement_search.replay
            _print(replayer(document))
            return 0
        if args.command == 'defects':
            from catalogue import defects
            result = defects.report()
            _print(result)
            return 0 if result['status'] == 'valid' else 1
        if args.command == 'recipe':
            import known_recipe_examples
            result = known_recipe_examples.run_example(args.id)
            _print(result)
            if result['status'] == 'example-agreement':
                return 0
            return 65 if result['status'] in ('source_changed', 'source-changed') else 1
        if args.command == 'record-checks':
            if args.verify:
                result = catalogue.verify_record()
                _print(result)
                return {'matches': 0, 'differs': 1}.get(result['status'], 2)
            value = catalogue.record_checks()
            with Path(args.out).open('x') as handle:  # never replaces an existing file; indented for review
                handle.write(json.dumps(value, sort_keys=True, indent=1) + '\n')
            _print({'status': 'written', 'path': args.out, 'authority': 'none'})
            return 0
        if args.command == 'serve':
            import server
            sys.argv = ['server.py', '--port', str(args.port)]
            server.main()
            return 0
    except (Refusal, zal_adapter.AdapterError, catalogue.CatalogueError) as error:
        _print({'status': 'refused', 'reason': str(error), 'authority': 'none'})
        return 65 if args.command != 'replay' else 1  # a receipt that does not replay is a negative verdict
    except subprocess.TimeoutExpired as error:
        _print({'status': 'unknown', 'reason': f'time limit reached: {error}', 'authority': 'none'})
        return 2
    except OSError as error:
        _print({'status': 'failed', 'reason': f'{type(error).__name__}: {error}', 'authority': 'none'})
        return 3
    except (ValueError, KeyError, TypeError) as error:  # malformed or unknown input, including invalid JSON
        _print({'status': 'refused', 'reason': f'{type(error).__name__}: {error}', 'authority': 'none'})
        return 65
    except Exception as error:  # a tool failure is never reported as a verdict
        traceback.print_exc(file=sys.stderr)
        _print({'status': 'failed', 'reason': f'internal error, {type(error).__name__}: {error}',
                'authority': 'none'})
        return 3
    return 64


if __name__ == '__main__':
    raise SystemExit(main())
