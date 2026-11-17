"""Invocation-owned witness selection; only shift_check decides obligations.

The judge already enumerates all inputs/answers in every mode. Feedback work
is billed separately from the verification allowance: one input/obligation
slot per visited input, plus one final selection slot per possible obligation.
This fixed-shape charge neither changes a budgeted verdict nor leaks counts.
"""
import hashlib
import json

from zal_notation.core import canonical, loads, need

MODES = ('first', 'random', 'first-k', 'repair', 'first-k-last', 'fibres', 'reasons', 'cases')
# Modes that take K. The two that list the K smallest failing inputs per obligation:
LISTING = frozenset({'first-k', 'first-k-last'})
# Modes that promise the caller first mode's verdict whenever first mode's result can be exchanged: if their
# richer result cannot be exchanged, first mode's own result of the same run is returned instead.
FALLBACK = frozenset({'repair', 'first-k-last', 'reasons'})
# The judge's default mode, a behaviour change of the 2.8 line. Owner, 2026-11-17, after the held-out live test
# H1e: "Repair mode shouldbe the default. It seems to work well." First mode stays available by name and keeps its
# byte golden; fibre mode and first-k-last stay opt-in (SHIFT_WITNESSES.md, "Default mode").
DEFAULT_MODE = 'repair'
# K for repair mode when none is given: K = 4 is the K registered and measured in the live test H1d and the held-out
# test H1e (~/zf-builds/lead-28-live-feedback-results/RESULTS.md, ~/zf-builds/lead-28-heldout-feedback-results/RESULTS.md).
DEFAULT_REPAIR_WITNESSES = 4
# These are exactly the failure sites in shift_check.check, including maps.
FAILURE_OBLIGATIONS = ('encoder', 'decoder', 'C1', 'C2', 'nonvacuity')
# A byte has eight bits; SHA-256 defines the block width. Rejection removes
# modulo bias for any nonempty admitted input set (well below this range).
BITS_PER_BYTE = 8
PRNG_RANGE = 1 << (hashlib.sha256().digest_size * BITS_PER_BYTE)
PRNG = 'sha256-counter-be256-rejection/1'


def resolve(mode, witnesses):
    """The one place where an option that was not given (None) takes its default.

    No mode means DEFAULT_MODE. Repair mode with no K means DEFAULT_REPAIR_WITNESSES; a given K wins. Every other K
    stays as given: first-k and first-k-last still require one, and policy() still refuses one for the other modes.
    """
    if mode is None:
        mode = DEFAULT_MODE
    if mode == 'repair' and witnesses is None:
        witnesses = DEFAULT_REPAIR_WITNESSES
    return mode, witnesses


def policy(mode, seed=None, witnesses=None, case_split=None):
    need(type(mode) is str and mode in MODES, 'unknown witness-mode')
    if mode == 'cases':
        # The case split is part of the policy, so that a replay recomputes the same per-case report.
        need(type(case_split) is dict, 'cases witness-mode requires a case split')
        need(witnesses is None, 'witnesses requires witness-mode first-k, first-k-last or repair')
        need(seed is None, 'witness-seed requires witness-mode random')
        return {'mode': mode, 'case_split': loads(canonical(case_split))}
    need(case_split is None, 'case split requires witness-mode cases')
    if mode in LISTING | {'repair'}:
        need(type(witnesses) is int and witnesses > 0, mode + ' witness-mode requires positive integer witnesses')
        need(seed is None, 'witness-seed requires witness-mode random')
        return {'mode': mode, 'witnesses': witnesses}
    need(witnesses is None, 'witnesses requires witness-mode first-k, first-k-last or repair')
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
        self.last = {}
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
        self.last[obligation] = witness            # the representative of the latest failing input so far
        items = self.by_obligation.setdefault(obligation, [])
        if self.configuration['mode'] == 'random' or len(items) < self.configuration.get('witnesses', 1):
            items.append(witness)

    def finish(self, completed):
        self.work += len(FAILURE_OBLIGATIONS)
        if self.configuration['mode'] == 'first-k-last':
            self.work += len(FAILURE_OBLIGATIONS)  # one more final slot per possible obligation: the last witness
        if self.configuration['mode'] in LISTING | {'fibres'}:
            return [witness for items in self.by_obligation.values() for witness in items]
        # A prefix sample would be biased. A partial verification can refute,
        # but cannot release a purported uniform full-domain witness.
        if not completed:
            return []
        return [items[random_index(self.configuration['seed'], obligation, len(items))]
                for obligation, items in self.by_obligation.items()]


    def last_witnesses(self, completed):
        """The last failing input of each failed obligation, in the order the obligations first failed.

        No input after it in source order fails that obligation. The last failure of a prefix is not the last
        failure of the domain, so an incomplete verification names nothing.
        """
        return list(self.last.values()) if completed else None


def serialized_bytes(value):
    """Canonical serialized size without the exchange refusal, so that an oversized list can still be measured."""
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8'))
