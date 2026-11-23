"""The meta-move admission gate. It decides kinds; it never judges evidence.

A meta move uses earlier evidence to give a verdict, prune, reuse or transport. Before a site does
that, it states what it is doing in the nine fields below and calls `gate`. The gate answers
`admitted` or names the first rule that refuses. Each rule is a table of the Lean rulebook
(`proofs/meta-kernel`), and `test_meta_gate.py` compares this file with the Lean-computed tables
for every one of the 32,256 well-formed moves.

The fields and their words (the shared vocabulary of SPEC-META-FEATURES-20261123):
  question     what the caller reads from the answer
  certificate  what the evidence shows about the dropped candidates
  shape        whether the retained list is the original list filtered by a test on candidates
  evidence     the label of the earlier evidence
  claim        the label claimed for the result
  bridge       whether a separate proof carries a non-exact label across (true or false)
  scope        how the evidence's scope relates to the scope it is used in
  polarity     what a transport carries back: a witness (positive) or an absence (negative)
  transport    whether the move changes representation, and what proof it has

What the gate does not do: it does not check that a declared certificate, bridge or scope relation
is true. The site's own checker does that, and the declaration must come from that checker.
"""

QUESTIONS = ('one-optimum', 'all-ties', 'ordered-minimizers', 'count', 'witness-identity',
             'existence', 'bound')
CERTIFICATES = ('weak', 'strict', 'exact-replay', 'full-enumeration')
SHAPES = ('set-level', 'literal-filter')
LABELS = ('exact', 'bounded', 'estimated', 'unchecked')
BRIDGES = (False, True)
SCOPES = ('same', 'revalidated', 'changed')
POLARITIES = ('positive', 'negative')
TRANSPORTS = ('none', 'one-way', 'two-way')
FIELDS = {'question': QUESTIONS, 'certificate': CERTIFICATES, 'shape': SHAPES, 'evidence': LABELS,
          'claim': LABELS, 'bridge': BRIDGES, 'scope': SCOPES, 'polarity': POLARITIES,
          'transport': TRANSPORTS}

ADMITTED = 'admitted'
MALFORMED = 'malformed-move'  # not a Lean verdict: Lean's types cannot state a malformed move


def certificate_serves(question, certificate, shape):
    """Lean `MetaKernel.admits`; exact by `admits_iff_sound`."""
    if question in ('one-optimum', 'existence', 'bound'):
        return True
    if certificate == 'weak':
        return False
    if question == 'all-ties' or certificate == 'exact-replay':
        return True
    return shape == 'literal-filter'


def label_carries(evidence, claim, bridge):
    """Lean `Gate.labelAdmits`; exact by `labelAdmits_iff`."""
    return evidence == claim and (evidence == 'exact' or bridge)


def scope_carries(scope):
    """Lean `Gate.reuseAdmits`; exact by `reuseAdmits_iff`."""
    return scope != 'changed'


def transport_carries(question, polarity, transport):
    """Lean `Gate.transportAdmits`; exact for existence by `existenceTransportAdmits_iff`.
    Every other question over a transport is refused: no theorem licenses it."""
    if transport == 'none':
        return True
    return question == 'existence' and not (polarity == 'negative' and transport == 'one-way')


def gate(move):
    """Return 'admitted' or the name of the first rule that refuses (Lean `Gate.gate`)."""
    if type(move) is not dict or set(move) != set(FIELDS):
        return MALFORMED
    for field, words in FIELDS.items():
        # `type(...) is` keeps True from passing as 1 and 1 from passing as True.
        if not any(type(move[field]) is type(word) and move[field] == word for word in words):
            return MALFORMED
    if move['evidence'] == 'unchecked':
        return 'unchecked-evidence'
    if not label_carries(move['evidence'], move['claim'], move['bridge']):
        return 'label-refused'
    if not scope_carries(move['scope']):
        return 'scope-changed'
    if not transport_carries(move['question'], move['polarity'], move['transport']):
        return 'transport-refused'
    if not (move['claim'] == 'exact' or move['question'] == 'bound'):
        return 'claim-is-not-an-answer'
    if not certificate_serves(move['question'], move['certificate'], move['shape']):
        return 'certificate-does-not-serve-question'
    return ADMITTED


class MetaMoveRefused(ValueError):
    """A proposed meta move that the gate refused; `rule` names the refusing rule."""

    def __init__(self, rule, move):
        super().__init__('meta-move-refused: ' + rule)
        self.rule = rule
        self.move = move


def require(move):
    """Return the move when the gate admits it; raise `MetaMoveRefused` otherwise."""
    verdict = gate(move)
    if verdict != ADMITTED:
        raise MetaMoveRefused(verdict, move)
    return move
