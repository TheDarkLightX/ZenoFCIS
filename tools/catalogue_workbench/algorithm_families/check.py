"""Run finite family checks and print canonical JSON.

Usage: python3 -B tools/catalogue_workbench/algorithm_families/check.py [--family ID ...]

Prints a JSON array of check results (all families when no --family is given)
and exits 0 only if every checked family is finite-checked, 1 otherwise.
"""
import argparse
import json
from pathlib import Path
import sys


def main(argv=None):
    import algorithm_families
    parser = argparse.ArgumentParser(description='Finite checks of algorithm families.')
    parser.add_argument('--family', action='append', metavar='ID',
                        help='family id to check (repeatable); default: every family')
    arguments = parser.parse_args(argv)
    if arguments.family:
        results = [algorithm_families.check(identifier) for identifier in arguments.family]
    else:
        results = algorithm_families.check_all()
    print(json.dumps(results, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                     allow_nan=False))
    return 0 if all(result['status'] == 'finite-checked' for result in results) else 1


if __name__ == '__main__':
    # Run as a script, the package directory itself is sys.path[0]; use the
    # workbench directory instead so the package imports under its own name.
    sys.path[0] = str(Path(__file__).resolve().parents[1])
    sys.exit(main())
