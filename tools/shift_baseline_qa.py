"""Explicit identity mappings for the frozen shift baselines; no decision fields are changed.

The named-bound core refactor retains its historical first-mode mapping.
The machine-row-allowance revision binds the actual shift checker source in
first mode too. For default-capacity comparisons, map only a frozen baseline's
first identity to the new identity, after checking its actual loaded closure.
Every relation, decision, witness, obligation, work count and other output byte
is still computed independently by that frozen baseline and compared exactly.
The untouched historical hash golden separately projects the new first identity
back to the recorded old identity only in JSON semantics_version fields.
"""
from unittest.mock import patch


def uses_admissible_models(function, arguments):
    """The declared semantic revision, never an exemption inferred from a diff.

    Frozen judges retain all problem-card and export comparisons. A zal-model
    call instead compares current first-mode judgment with current feedback
    modes: old all-declared-state judgment is intentionally different. Dedicated
    domain tests, old/new family controls and planted defects check that change.
    """
    from pathlib import Path
    from finite_evidence import read_json
    def contains(document, base):
        if type(document) is not dict:
            return False
        if any(type(document.get(side)) is dict and document[side].get('kind') == 'zal-model'
               for side in ('source', 'target')):
            return True
        candidates = document.get('candidates', [])
        if type(candidates) is not list:
            return False
        return any(type(entry) is dict and type(entry.get('path')) is str and
                   contains(read_json(base/entry['path']), (base/entry['path']).parent)
                   for entry in candidates)
    try:
        if function == 'check':
            return contains(arguments[0], Path('.'))
        path = Path(arguments[0])
        return contains(read_json(path), path.parent)
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        # Invalid non-model inputs still exercise the frozen admission path.
        return False


def map_first_core_identity(baseline):
    """Give `baseline` (a loaded frozen shift_check module) production's first-mode core mapping; returns it."""
    import shift_check as production
    import table_export
    from workflow import checker_identity
    from zal_notation.core import digest

    class MappedTableExport:
        """The real table_export module, except that identity() names the pre-refactor core bytes, as production does."""
        def __getattr__(self, name):
            return getattr(table_export, name)

        def identity(self):
            table_export.identity()  # always check the actual loaded closure, as production does
            return digest({'generator': {**table_export._LOADED, 'core.py': production.FIRST_JSON_CORE_SOURCE_SHA256},
                           'interpreter': checker_identity()})

    original = baseline.identity

    def identity(*args, **kwargs):
        if kwargs.get('witness_mode', 'first') != 'first':
            return original(*args, **kwargs)
        # Exercise the frozen baseline's original source checks first. Then
        # compare with the declared new first identity; only this version field
        # differs. The baseline still computes every decision and witness itself.
        if table_export._LOADED['core.py'] == production.NAMED_BOUND_CORE_SOURCE_SHA256:
            with patch.object(baseline, 'table_export', MappedTableExport()):
                original(*args, **kwargs)
        else:
            original(*args, **kwargs)
        return production.identity(witness_mode='first')

    baseline.identity = identity
    return baseline
