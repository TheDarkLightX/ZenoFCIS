#!/usr/bin/env python3
"""Seeded differential fuzzer for the machine-code decoders in tools/machine_code/verify*.py.

Three oracles, each over every target of the three profiles:

1. Round trip. A program drawn from the proposal grammar is encoded by
   `targets.encode_program`, decoded by the profile's verifier, and the decoded
   forms are encoded again. The decoder must accept the bytes, the re-encoding
   must be byte-identical, and decoding it again must give the same
   instructions. The encoder is the independent oracle: the verifier never
   imports it.
2. Mutation. Random edits of valid code (bit flips, byte replacement, insertion,
   deletion, truncation, swaps and fully random bytes) must either be refused
   with a `ValueError` naming a reason, or decode to instructions whose
   re-encoding is exactly the mutated bytes. Any other exception is a crash;
   a decode above the wall budget is a hang.
3. Cross-profile. Bytes the profile-1 verifier accepts must decode to the same
   instructions in the profile-2 and profile-3 verifiers of the same
   architecture, and profile-2 bytes in the profile-3 verifier, because each
   profile admits every form of the one below it.
4. Budget bound. Under the budget profiles' decoder limits, programs longer
   than the profiles 1-3 body limit, up to and at the hard bound, round-trip
   as in oracle 1 and survive the mutation oracle, while the profiles 1-3
   limits still refuse them; one instruction past the hard bound, and one byte
   past the code-byte bound, must be refused with the bound's reason.

Exit 0 when no finding was recorded, 1 otherwise. The seed reproduces a run
exactly; `--json` writes the summary with every finding and the refusal
histogram. This is a bounded search, not a proof: it covers the drawn programs
and edits only.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from machine_code import model as profile_model
from machine_code import targets, verify, verify2, verify3  # noqa: E402
from machine_code import model, profile2, profile3  # noqa: E402

DECODERS = {
    model.TARGETS[0]: verify, model.TARGETS[1]: verify,
    profile2.TARGETS[0]: verify2, profile2.TARGETS[1]: verify2,
    profile3.TARGETS[0]: verify3, profile3.TARGETS[1]: verify3,
}
# Each architecture's profiles, lowest first; a higher profile admits every lower form.
LADDERS = (
    (model.TARGETS[0], profile2.TARGETS[0], profile3.TARGETS[0]),
    (model.TARGETS[1], profile2.TARGETS[1], profile3.TARGETS[1]),
)
X86_REGS = tuple(targets.X86)
RV1_REGS = tuple(targets.RV)
RV2_REGS = tuple(targets.RV2)
CONDITIONS = tuple(targets.CONDITIONS)
MAX_BODY = model.MAX_BODY_INSTRUCTIONS  # programs are drawn through the proposal encoder
WALL_BUDGET_S = 0.5
BUDGET_BODY = model.BUDGET_MAX_BODY_INSTRUCTIONS
# Decoding a budget-profile program takes time in proportion to its length. At the hard bound the slowest decoder
# (profile-3 x86) took 0.014 s on the 2.8 measurement host; this leaves about seventy times that for a loaded host.
BUDGET_WALL_BUDGET_S = 1.0
# Budget-oracle programs per target: one per this many iterations, at least one. Long programs cost more to draw,
# encode and decode, and every one still covers the profiles 1-3 refusal.
BUDGET_SHARE = 20


class Draw:
    """Random instruction forms inside each target's proposal grammar."""

    def __init__(self, rng: random.Random):
        self.rng = rng

    def x86_profile1(self):
        r = self.rng
        kind = r.randrange(5)
        if kind == 0:
            return [r.choice(("mov", "add", "sub", "and", "or", "xor", "imul")), r.choice(X86_REGS), r.choice(X86_REGS)]
        if kind == 1:
            value = r.choice((0, 1, 127, 128, 255, 256, (1 << 31) - 1, 1 << 31, (1 << 63) - 1, 1 << 63, (1 << 64) - 1, r.getrandbits(64)))
            return ["imm", r.choice(X86_REGS), str(value)]
        if kind == 2:
            return [r.choice(("shl", "shr")), r.choice(X86_REGS), r.choice((0, 1, 2, 31, 32, 63, r.randrange(64)))]
        if kind == 3:
            return ["lea", r.choice(X86_REGS), r.choice(X86_REGS), r.choice(X86_REGS), r.choice((1, 2, 4, 8))]
        return ["nop"]

    def x86_profile2(self):
        r = self.rng
        kind = r.randrange(8)
        if kind == 0:
            return self.x86_profile1()
        if kind == 1:
            value = r.choice((0, 1, -1, 127, -128, 128, -129, 255, (1 << 31) - 1, -(1 << 31), r.randrange(-(1 << 31), 1 << 31)))
            return [r.choice(tuple(targets.IMMEDIATE_GROUP)), r.choice(X86_REGS), value]
        if kind == 2:
            return [r.choice(("adc", "sbb", "cmp", "test")), r.choice(X86_REGS), r.choice(X86_REGS)]
        if kind == 3:
            return [r.choice(("movzx", "cmov" + r.choice(CONDITIONS))), r.choice(X86_REGS), r.choice(X86_REGS)]
        if kind == 4:
            return ["set" + r.choice(CONDITIONS), r.choice(X86_REGS)]
        if kind == 5:
            return ["neg", r.choice(X86_REGS)]
        if kind == 6:
            return ["sar", r.choice(X86_REGS), r.choice((0, 1, 2, 63, r.randrange(64)))]
        return ["nop"]

    def x86_profile3(self):
        r = self.rng
        kind = r.randrange(4)
        if kind == 0:
            disp = r.choice((0, 8, -8, 16, 120, -128, 127, r.randrange(-128, 128)))
            return ["load", r.choice(X86_REGS), r.choice(X86_REGS), disp]
        if kind == 1:
            disp = r.choice((0, 8, -8, 16, 120, -128, 127, r.randrange(-128, 128)))
            return ["store", r.choice(X86_REGS), disp, r.choice(X86_REGS)]
        return self.x86_profile2()

    def rv_profile1(self):
        r = self.rng
        dst = r.choice([name for name in RV1_REGS if name != "zero"])
        kind = r.randrange(4)
        if kind == 0:
            return [r.choice(("add", "sub", "xor", "and", "or", "sltu")), dst, r.choice(RV1_REGS), r.choice(RV1_REGS)]
        if kind == 1:
            return ["addi", dst, r.choice(RV1_REGS), r.choice((0, 1, -1, 2047, -2048, r.randrange(-2048, 2048)))]
        if kind == 2:
            return [r.choice(("slli", "srli")), dst, r.choice(RV1_REGS), r.choice((0, 1, 63, r.randrange(64)))]
        return ["nop"]

    def rv_profile2(self):
        r = self.rng
        dst = r.choice([name for name in RV2_REGS if name != "zero"])
        kind = r.randrange(5)
        if kind == 0:
            return self.rv_profile1()
        if kind == 1:
            return [r.choice(("add", "sub", "xor", "and", "or", "slt", "sltu", "sra")), dst, r.choice(RV2_REGS), r.choice(RV2_REGS)]
        if kind == 2:
            return [r.choice(("addi", "slti", "sltiu", "xori", "ori", "andi")), dst, r.choice(RV2_REGS),
                    r.choice((0, 1, -1, 2047, -2048, r.randrange(-2048, 2048)))]
        if kind == 3:
            return [r.choice(("slli", "srli", "srai")), dst, r.choice(RV2_REGS), r.choice((0, 1, 63, r.randrange(64)))]
        return ["nop"]

    def rv_profile3(self):
        r = self.rng
        kind = r.randrange(4)
        disp = r.choice((0, 8, -8, 2040, -2048, 2047, r.randrange(-2048, 2048)))
        if kind == 0:
            return ["load", r.choice([n for n in RV2_REGS if n != "zero"]), r.choice(RV2_REGS), disp]
        if kind == 1:
            return ["store", r.choice(RV2_REGS), disp, r.choice(RV2_REGS)]
        return self.rv_profile2()

    def program(self, target, length=None):
        draw = {
            model.TARGETS[0]: self.x86_profile1, profile2.TARGETS[0]: self.x86_profile2, profile3.TARGETS[0]: self.x86_profile3,
            model.TARGETS[1]: self.rv_profile1, profile2.TARGETS[1]: self.rv_profile2, profile3.TARGETS[1]: self.rv_profile3,
        }[target]
        count = self.rng.randrange(0, MAX_BODY + 1) if length is None else length
        return [draw() for _ in range(count)]

    def budget_length(self):
        """Past the profiles 1-3 body limit: just past it, anywhere up to the hard bound, or at the hard bound."""
        return self.rng.choice((MAX_BODY + 1, self.rng.randrange(MAX_BODY + 1, BUDGET_BODY + 1), BUDGET_BODY))

    def mutate(self, code: bytes, aligned: bool) -> bytes:
        r = self.rng
        data = bytearray(code)
        kind = r.randrange(8)
        if kind == 0 and data:
            data[r.randrange(len(data))] ^= 1 << r.randrange(8)
        elif kind == 1 and data:
            data[r.randrange(len(data))] = r.randrange(256)
        elif kind == 2:
            at = r.randrange(len(data) + 1)
            data[at:at] = bytes(r.randrange(256) for _ in range(4 if aligned else r.randrange(1, 5)))
        elif kind == 3 and len(data) > (4 if aligned else 1):
            at = r.randrange(len(data) - (3 if aligned else 0))
            del data[at:at + (4 if aligned else 1)]
        elif kind == 4 and data:
            keep = r.randrange(len(data))
            del data[keep - keep % 4 if aligned else keep:]
        elif kind == 5 and len(data) > 1:
            i, j = r.randrange(len(data)), r.randrange(len(data))
            data[i], data[j] = data[j], data[i]
        elif kind == 6:
            data = bytearray(r.randrange(256) for _ in range(r.randrange(0, 41)))
        else:
            # Several edits at once.
            for _ in range(r.randrange(2, 5)):
                data = bytearray(self.mutate(bytes(data), aligned))
        return bytes(data)


def forms(instructions):
    return [ins.form() for ins in instructions if ins.op != "ret"]


def shape(instructions):
    return [(ins.op, tuple(ins.operands)) for ins in instructions]


def decode_timed(target, code, findings, origin, limits):
    """Decode; return (instructions, reason). Crashes and hangs are findings."""
    start = time.monotonic()
    try:
        decoded = DECODERS[target].decode(target, code, limits)
        reason = None
    except ValueError as error:
        decoded, reason = None, str(error) or "ValueError"
    except Exception as error:  # noqa: BLE001 - any other exception is the finding
        findings.append({"oracle": "crash", "origin": origin, "target": target, "code": code.hex(),
                         "exception": type(error).__name__, "message": str(error),
                         "trace": traceback.format_exc().splitlines()[-3:]})
        return None, "crash"
    elapsed = time.monotonic() - start
    if elapsed > (BUDGET_WALL_BUDGET_S if limits is verify.BUDGET else WALL_BUDGET_S):
        findings.append({"oracle": "hang", "origin": origin, "target": target, "code": code.hex(), "seconds": round(elapsed, 3)})
    return decoded, reason


def budget_oracle(target, draw, iterations, findings, counts):
    """Oracle 4: long programs round-trip and survive mutation under the budget limits; the bounds still refuse."""
    aligned = not targets.is_x86(target)
    for _ in range(iterations):
        program = draw.program(target, draw.budget_length())
        code = targets.encode_program(target, program, model.BUDGET_LIMITS)
        decoded, reason = decode_timed(target, code, findings, "budget-round-trip", verify.BUDGET)
        if decoded is None:
            if reason != "crash":
                findings.append({"oracle": "budget", "target": target, "length": len(program), "code": code.hex(),
                                 "problem": "encoder output refused under the budget limits", "reason": reason})
            continue
        again = targets.encode_program(target, forms(decoded), model.BUDGET_LIMITS)
        if again != code:
            findings.append({"oracle": "budget", "target": target, "code": code.hex(), "again": again.hex(),
                             "problem": "re-encoding differs under the budget limits"})
            continue
        _, bounded = decode_timed(target, code, findings, "budget-bounded", verify.BOUNDED)
        if bounded not in ("TooManyBodyInstructions", verify.BOUNDED.code_bytes_reason):
            findings.append({"oracle": "budget", "target": target, "length": len(program), "code": code.hex(),
                             "problem": "the profiles 1-3 limits accept a program past them", "reason": bounded})
            continue
        counts["budget_round_trip"] += 1
        mutated = draw.mutate(code, aligned)
        decoded, reason = decode_timed(target, mutated, findings, "budget-mutation", verify.BUDGET)
        if decoded is None:
            if reason != "crash":
                counts["budget_mutation_refused"] += 1
            continue
        counts["budget_mutation_accepted"] += 1
        try:
            again = targets.encode_program(target, forms(decoded), model.BUDGET_LIMITS)
        except ValueError as error:
            findings.append({"oracle": "budget", "target": target, "code": mutated.hex(),
                             "problem": "accepted bytes whose forms do not encode", "reason": str(error)})
            continue
        if again != mutated:
            findings.append({"oracle": "budget", "target": target, "code": mutated.hex(),
                             "problem": "accepted a non-canonical encoding under the budget limits"})
    # The bounds themselves: the hard bound decodes, one more instruction or one more byte is refused by name. A no-op
    # and a drawn instruction reach different decoder sites; a long drawn instruction may meet the byte bound first.
    nop = bytes.fromhex("13000000") if aligned else b"\x90"
    ret = targets.encode_program(target, [], limits=profile_model.BOUNDED_LIMITS)
    edges = [(nop * (verify.BUDGET.code_bytes // len(nop)) + ret, verify.BUDGET.code_bytes_reason)]
    for unit in (nop, targets.encode_instruction(target, draw.program(target, 1)[0])):
        for count in (BUDGET_BODY, BUDGET_BODY + 1):
            code = unit * count + ret
            edges.append((code, verify.BUDGET.code_bytes_reason if len(code) > verify.BUDGET.code_bytes
                          else None if count == BUDGET_BODY else "TooManyBodyInstructions"))
    for code, expected in edges:
        decoded, reason = decode_timed(target, code, findings, "budget-bound", verify.BUDGET)
        if expected is None and decoded is not None and len(decoded) == BUDGET_BODY + 1:
            continue
        if expected is not None and reason == expected:
            counts["budget_bound_refused"] += 1
            continue
        if reason != "crash":
            findings.append({"oracle": "budget", "target": target, "bytes": len(code),
                             "problem": "the budget bound is not enforced as declared", "expected": expected,
                             "reason": reason})


def run(seed: int, iterations: int, selected: tuple[str, ...]):
    rng = random.Random(seed)
    draw = Draw(rng)
    findings: list[dict] = []
    refusals: dict[str, dict[str, int]] = {target: {} for target in selected}
    counts = {"round_trip": 0, "mutation_refused": 0, "mutation_accepted": 0, "cross_profile": 0,
              "unencodable_draws": 0, "budget_round_trip": 0, "budget_mutation_refused": 0, "budget_mutation_accepted": 0,
              "budget_bound_refused": 0}
    for target in selected:
        aligned = not targets.is_x86(target)
        for _ in range(iterations):
            program = draw.program(target)
            try:
                code = targets.encode_program(target, program, limits=profile_model.BOUNDED_LIMITS)
            except ValueError:
                counts["unencodable_draws"] += 1
                continue
            decoded, reason = decode_timed(target, code, findings, "round-trip", verify.BOUNDED)
            if decoded is None:
                if reason != "crash":
                    findings.append({"oracle": "round-trip", "target": target, "program": program, "code": code.hex(),
                                     "problem": "encoder output refused", "reason": reason})
                continue
            try:
                again = targets.encode_program(target, forms(decoded), limits=profile_model.BOUNDED_LIMITS)
            except ValueError as error:
                findings.append({"oracle": "round-trip", "target": target, "program": program, "code": code.hex(),
                                 "problem": "decoded forms do not encode", "reason": str(error)})
                continue
            if again != code:
                findings.append({"oracle": "round-trip", "target": target, "program": program, "code": code.hex(),
                                 "problem": "re-encoding differs", "again": again.hex(), "decoded": forms(decoded)})
                continue
            decoded_again, _ = decode_timed(target, again, findings, "round-trip-again", verify.BOUNDED)
            if decoded_again is None or shape(decoded_again) != shape(decoded):
                findings.append({"oracle": "round-trip", "target": target, "code": code.hex(), "problem": "second decode differs"})
                continue
            counts["round_trip"] += 1

            mutated = draw.mutate(code, aligned)
            decoded, reason = decode_timed(target, mutated, findings, "mutation", verify.BOUNDED)
            if decoded is None:
                if reason != "crash":
                    counts["mutation_refused"] += 1
                    refusals[target][reason] = refusals[target].get(reason, 0) + 1
                continue
            counts["mutation_accepted"] += 1
            try:
                again = targets.encode_program(target, forms(decoded), limits=profile_model.BOUNDED_LIMITS)
            except ValueError as error:
                findings.append({"oracle": "mutation", "target": target, "code": mutated.hex(),
                                 "problem": "accepted bytes whose forms do not encode", "reason": str(error), "decoded": forms(decoded)})
                continue
            if again != mutated:
                findings.append({"oracle": "mutation", "target": target, "code": mutated.hex(), "again": again.hex(),
                                 "problem": "accepted a non-canonical encoding", "decoded": forms(decoded)})

    for ladder in LADDERS:
        for low_index, low in enumerate(ladder[:-1]):
            if low not in selected:
                continue
            for _ in range(iterations):
                program = draw.program(low)
                try:
                    code = targets.encode_program(low, program, limits=profile_model.BOUNDED_LIMITS)
                except ValueError:
                    continue
                base, reason = decode_timed(low, code, findings, "cross-profile", verify.BOUNDED)
                if base is None:
                    continue
                for high in ladder[low_index + 1:]:
                    other, reason = decode_timed(high, code, findings, "cross-profile", verify.BOUNDED)
                    if other is None:
                        if reason != "crash":
                            findings.append({"oracle": "cross-profile", "low": low, "high": high, "code": code.hex(),
                                             "problem": "higher profile refuses lower-profile bytes", "reason": reason})
                        continue
                    if shape(other) != shape(base):
                        findings.append({"oracle": "cross-profile", "low": low, "high": high, "code": code.hex(),
                                         "problem": "profiles decode the same bytes differently",
                                         "low_forms": forms(base), "high_forms": forms(other)})
                        continue
                    counts["cross_profile"] += 1
    for target in selected:
        budget_oracle(target, draw, max(1, iterations // BUDGET_SHARE), findings, counts)
    return {"schema": "zeno-fcis/machine-code-decoder-fuzz/1", "seed": seed, "iterations": iterations,
            "targets": list(selected), "counts": counts, "refusals": refusals, "findings": findings,
            "authority": "none", "scope": "drawn programs and edits only; not a proof of the decoders"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=20261030)
    parser.add_argument("--iterations", type=int, default=2000, help="programs per target and per oracle")
    parser.add_argument("--target", action="append", choices=sorted(DECODERS), help="repeatable; default all six")
    parser.add_argument("--json", type=Path, help="write the summary with every finding here")
    args = parser.parse_args(argv)
    if args.iterations < 1:
        parser.error("--iterations must be at least 1")
    selected = tuple(args.target or list(DECODERS))
    summary = run(args.seed, args.iterations, selected)
    if args.json:
        args.json.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({key: summary[key] for key in ("seed", "iterations", "counts")}))
    for finding in summary["findings"][:20]:
        print(json.dumps(finding))
    print(f"machine-code decoder fuzz: {'PASS' if not summary['findings'] else 'FINDINGS ' + str(len(summary['findings']))}")
    return 0 if not summary["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
