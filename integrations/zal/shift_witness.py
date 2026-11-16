"""Invocation-owned witness selection; only shift_check decides obligations.

The judge already enumerates all inputs/answers in every mode. Feedback work
is billed separately from the verification allowance: one input/obligation
slot per visited input, plus one final selection slot per possible obligation.
This fixed-shape charge neither changes a budgeted verdict nor leaks counts.
"""
import hashlib

from zal_notation.core import canonical, need

MODES = ('first', 'random', 'first-k', 'fibres')
# These are exactly the failure sites in shift_check.check, including maps.
FAILURE_OBLIGATIONS = ('encoder', 'decoder', 'C1', 'C2', 'nonvacuity')
# A byte has eight bits; SHA-256 defines the block width. Rejection removes
# modulo bias for any nonempty admitted input set (well below this range).
BITS_PER_BYTE = 8
PRNG_RANGE = 1 << (hashlib.sha256().digest_size * BITS_PER_BYTE)
PRNG = 'sha256-counter-be256-rejection/1'


def policy(mode, seed=None, witnesses=None):
    need(type(mode) is str and mode in MODES, 'unknown witness-mode')
    if mode == 'first-k':
        need(type(witnesses) is int and witnesses > 0, 'first-k witness-mode requires positive integer witnesses')
        need(seed is None, 'witness-seed requires witness-mode random')
        return {'mode': mode, 'witnesses': witnesses}
    need(witnesses is None, 'witnesses requires witness-mode first-k')
    if mode == 'random':
        need(type(seed) is int, 'random witness-mode requires integer witness-seed')
        return {'mode': mode, 'seed': seed, 'prng': PRNG}
    need(seed is None, 'witness-seed requires witness-mode random')
    return {'mode': mode}


def random_index(seed, obligation, size):
    """Uniform rank under the PRNG model, with a fully specified byte stream.

    Block c is SHA256(UTF8(canonical([seed, obligation])) || NUL || ASCII(c)),
    starting c=0, interpreted unsigned big-endian. Discard blocks at or above
    floor(2**256/size)*size; return block mod size. No global RNG is touched.
    """
    need(type(size) is int and 0 < size <= PRNG_RANGE, 'random rank needs a nonempty set within the PRNG range')
    prefix = canonical([seed, obligation]).encode('utf-8') + b'\0'
    ceiling = PRNG_RANGE - PRNG_RANGE % size
    counter = 0
    while True:
        block = int.from_bytes(hashlib.sha256(prefix + str(counter).encode('ascii')).digest(), 'big')
        if block < ceiling:
            return block % size
        counter += 1


class Feedback:
    """Exclusive scratch: one representative per input and failed obligation.

    No decision code lives here. record() receives only failures established
    by the judge. Distinct target answers at one input never weight that input
    more heavily. Enumeration order defines smallest for structured domains.
    """
    def __init__(self, configuration):
        self.configuration = configuration
        self.by_obligation = {}
        self.counts = {}
        self.last_input = {}
        self.work = 0

    def visit(self):
        self.work += len(FAILURE_OBLIGATIONS)

    def charge(self):
        """Decoder term visits for fibre reporting, outside verification work."""
        self.work += 1

    def record(self, obligation, ordinal, witness):
        if self.last_input.get(obligation) == ordinal:
            return
        self.last_input[obligation] = ordinal
        self.counts[obligation] = self.counts.get(obligation, 0) + 1
        items = self.by_obligation.setdefault(obligation, [])
        if self.configuration['mode'] == 'random' or len(items) < self.configuration.get('witnesses', 1):
            items.append(witness)

    def finish(self, completed):
        self.work += len(FAILURE_OBLIGATIONS)
        if self.configuration['mode'] in {'first-k', 'fibres'}:
            return [witness for items in self.by_obligation.values() for witness in items]
        # A prefix sample would be biased. A partial verification can refute,
        # but cannot release a purported uniform full-domain witness.
        if not completed:
            return []
        return [items[random_index(self.configuration['seed'], obligation, len(items))]
                for obligation, items in self.by_obligation.items()]
