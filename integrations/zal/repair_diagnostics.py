"""Diagnostics over one completed repair report, each defined once: predicate, population and merging condition.

Analysis only. No verdict, output or meter of the shift judge reads this module. It reads the fields the judge
emits for a refuted candidate in `--witness-mode repair` (`evidence.repair` and `evidence.coverage.source_inputs`)
and decides nothing about a shift. Every label and summary of these diagnostics takes its words from here.

Terms, once:
- population: the completed repair reports (`repair.completed` is true) of the candidates counted, every source
  input placed or not. A withheld report (a named notice) is in no diagnostic; whoever counts reports those apart.
- placed input: a source input that the encoder sends into the target domain. `inputs.unencodable` counts the
  others, which belong to no fibre.
- merging: some fibre holds two or more placed inputs, that is `fibres.total < source_inputs - inputs.unencodable`.
  Unplaced inputs never count towards merging.
- one-fibre figure: `inputs.single_fibre_exceptions`, the fewest failing inputs if every placed input shared one
  fibre. It counts every unplaced input as an exception, as `inputs.exceptions` does, so both sides of B and C
  count the same unplaced inputs.
- fully placed: `inputs.unencodable == 0`. A holds only for fully placed reports, because every unplaced input is
  an exception; B and C do not need it, and their restrictions to fully placed reports are named apart.
"""
from collections import namedtuple

Diagnostic = namedtuple('Diagnostic', 'label predicate holds')

FULLY_PLACED_WORDS = 'with every source input placed'
FULLY_PLACED_PREDICATE = 'inputs.unencodable == 0'


def placed(report, source_inputs):
    """How many source inputs the encoder places in the target domain."""
    return source_inputs - report['inputs']['unencodable']


def merges(report, source_inputs):
    """Some fibre holds two or more placed inputs."""
    return report['fibres']['total'] < placed(report, source_inputs)


def fully_placed(report):
    return report['inputs']['unencodable'] == 0


def _a(report, source_inputs):
    return report['inputs']['exceptions'] == 0 and merges(report, source_inputs)


def _b(report, source_inputs):
    return 0 < report['inputs']['exceptions'] < report['inputs']['single_fibre_exceptions']


def _c(report, source_inputs):
    return report['inputs']['exceptions'] < report['inputs']['single_fibre_exceptions']


_B_LABEL = 'a positive exception count below the one-fibre figure'
_C_LABEL = 'an exception count below the one-fibre figure, zero included'
_B_PREDICATE = '0 < inputs.exceptions < inputs.single_fibre_exceptions'
_C_PREDICATE = 'inputs.exceptions < inputs.single_fibre_exceptions'

DIAGNOSTICS = {
    'A': Diagnostic('zero exceptions, with merging among placed inputs',
                    'inputs.exceptions == 0 and fibres.total < source_inputs - inputs.unencodable', _a),
    'B': Diagnostic(_B_LABEL, _B_PREDICATE, _b),
    'C': Diagnostic(_C_LABEL, _C_PREDICATE, _c),
    'B-fully-placed': Diagnostic(_B_LABEL + ', ' + FULLY_PLACED_WORDS, _B_PREDICATE + ' and ' + FULLY_PLACED_PREDICATE,
                                 lambda report, source_inputs: _b(report, source_inputs) and fully_placed(report)),
    'C-fully-placed': Diagnostic(_C_LABEL + ', ' + FULLY_PLACED_WORDS, _C_PREDICATE + ' and ' + FULLY_PLACED_PREDICATE,
                                 lambda report, source_inputs: _c(report, source_inputs) and fully_placed(report)),
}
