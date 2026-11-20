"""Command and Python entry points for finite shift value checks."""

import json
from pathlib import Path
import sys

from shift_verdict import value_candidates as candidates, value_document as check, value_path as check_path
from shift_value_cost import (
    PROFILE,
    MIN_REPEATS_FOR_SAMPLE_VARIANCE,
    admit,
    compiled_job,
    composition,
    execute,
    identity,
    measure_job,
    measurement,
    program_spec,
    ratio,
    rational,
    result_card,
    statistics,
    weighted,
    whole_cost,
    workload,
)
from zal_notation.core import canonical, need


def add_command(sub):
    p = sub.add_parser('shift-value', help='Check whole-composition value under an explicit finite workload')
    p.add_argument('card', type=Path, nargs='?')
    p.add_argument('--candidates', type=Path)
    p.add_argument('--budget-work', type=int, required=True)
    p.add_argument('--out', type=Path, required=True)


def main(options):
    try:
        need((options.card is None) != (options.candidates is None), 'give a value card or --candidates')
        out = Path(options.out)
        need(
            not out.exists() and not any(p.is_symlink() for p in (out, *out.parents)),
            'output directory must be new',
        )
        result = (check_path if options.card else candidates)(
            options.card or options.candidates, budget_work=options.budget_work, out=out
        )
        print(canonical(result))
        return {'Found': 0, 'Refuted': 1, 'Unknown': 2}[result['status']]
    except (ValueError, OSError, TypeError, KeyError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2
