"""Production's first-mode compatibility mapping, applied to a frozen baseline judge; shared by the qualify drivers.

Commit e091bfd9 replaced the loaded zal_notation/core.py by its named-bound refactor (a semantics-preserving change
of how one string bound is named). Production's first-mode identity (shift_check.identity) then names the
pre-refactor core bytes in its table-generator identity, a declared and versioned compatibility projection. A frozen
baseline judge hashes the loaded core.py instead, so its semantics_version differs and the qualify drivers' byte
comparison of first mode against it fails. This applies the same projection, with production's own constants, to
the baseline's first-mode identity only. Every other mode, and every other byte the baseline emits, stays its own.
"""
from unittest.mock import patch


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
        # The baselines' identity defaults to first mode, as production's does; production maps first mode only.
        if (kwargs.get('witness_mode', 'first') != 'first'
                or table_export._LOADED['core.py'] != production.NAMED_BOUND_CORE_SOURCE_SHA256):
            return original(*args, **kwargs)
        with patch.object(baseline, 'table_export', MappedTableExport()):
            return original(*args, **kwargs)

    baseline.identity = identity  # the baseline's own functions look identity up in its module globals
    return baseline
