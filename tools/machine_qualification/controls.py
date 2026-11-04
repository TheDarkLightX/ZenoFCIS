"""Registered planted-defect controls for the independent machine-code checkers.

Each defect is one named source edit to `tools/machine_code/verify.py`, `verify2.py`, `verify3.py`, `realize.py`
or `realize_rules.py` (whose unsat verdicts carry checker-like weight), or to `model.py` for the search limit.
The edit is applied to an isolated specimen: a fresh copy of the checker package, the test modules that hold the
controls, and the kernel library. Its checker identity is computed from the specimen's own sources, so it is consistent with the edit. The
defect names the control that should expose it, and optionally a second control that must also expose it; only
those controls are judged. Each run of a control records one outcome:

- `detected`: the intended control failed on a test assertion, raised in the test module or `unittest` itself;
- `survived`: the intended control passed on the defective specimen;
- `inconclusive`: the control crashed, was skipped, timed out, or failed on an identity or stale-hash refusal;
- `invalid-specimen`: the edit does not apply exactly once, the specimen does not compile or import, or the control
  did not run against the specimen's own package.

Crashes, timeouts and identity refusals are never detections. Before any defect is judged, the positive controls
(the verifier suites, every checked-library kernel, and every intended control) must pass on an unmodified
specimen. Every control runs under `python3 -B` and `python3 -O -B`.

    python3 -B -m tools.machine_qualification.controls run [--defect NAME]... [--out REPORT.json]

Exit 0: every positive control passed and every defect was detected in both modes. Exit 1: a positive control
failed or a defect survived. Exit 2: otherwise, some outcome was inconclusive or a specimen invalid. The scope is
the registered ISA models and these controls; a detected defect shows that one control distinguishes one edit, not
that the checker is complete.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "zeno-fcis/machine-checker-controls/1"
MODES = (("-B",), ("-O", "-B"))
TIMEOUT = 900
TEST_MODULES = ("test_machine_code_verifier.py", "test_machine_code_profile2_verifier.py",
                "test_machine_code_library.py", "test_machine_code_conformance.py",
                "test_machine_code_profile2_conformance.py", "test_machine_code_profile3_verifier.py",
                "test_machine_code_realize.py", "test_machine_code_realize_rules.py", "test_machine_code_budget.py",
                "test_machine_code_profile4.py", "test_machine_code_profile4_verifier.py")
# A failure that mentions any of these is a refusal of the specimen's identity, not of the defect. The session
# refuses a changed checker with "session problem/checker/solver binding drifted".
IDENTITY_MARKERS = ("identity", "stale", "hash refus", "binding drifted")

V1 = "test_machine_code_verifier.VerifierTests."
V2 = "test_machine_code_profile2_verifier.Profile2VerifierTests."
V3 = "test_machine_code_profile3_verifier.Profile3VerifierTests."
REALIZE = "test_machine_code_realize.RealizeCrossCheck."
REALIZE_REPLAY = "test_machine_code_realize.RealizeReplay."
REALIZE_BUDGET = "test_machine_code_realize.RealizeBudget."
RULES = "test_machine_code_realize_rules.RulesEqualTheJudge."
CONFORMANCE1 = "test_machine_code_conformance.X86ModelConformance."
CONFORMANCE2 = "test_machine_code_profile2_conformance."
BUDGET = "test_machine_code_budget."
V4A = "test_machine_code_profile4_verifier.Admission."
V4S = "test_machine_code_profile4_verifier.Semantics."
V4M = "test_machine_code_profile4_verifier.Memory."
V4O = "test_machine_code_profile4_verifier.Obligations."
V4C = "test_machine_code_profile4_verifier.Contracts."
V4I = "test_machine_code_profile4_verifier.Interface."
P4S = "test_machine_code_profile4.Schema."
P4B = "test_machine_code_profile4.Bounds."
P4R = "test_machine_code_profile4.Reference."
POSITIVE = (
    ("profile-1 verifier, including operand aliases, high-bit inputs and quantified scratch",
     "test_machine_code_verifier"),
    ("profile-2 verifier, including flags, aliases, high-bit inputs and quantified scratch and flags",
     "test_machine_code_profile2_verifier"),
    ("every kernel in test-data/machine-code/kernels at its recorded cost", "test_machine_code_library"),
    ("profile-3 verifier, including region, base, scratch and flag quantification and every memory kernel",
     "test_machine_code_profile3_verifier"),
    ("profile-4 verifier: decoder, admission, semantics, obligations, contracts", "test_machine_code_profile4_verifier"),
)


@dataclass(frozen=True)
class Defect:
    """One planted edit: `anchor` must occur exactly once in `file` and becomes `replacement`.

    `control` is the intended control. `second`, when given, is a further registered control that must also detect
    the edit; it is run and reported separately, and a survival or inconclusive run there counts like one of the
    intended control.
    """

    name: str
    file: str
    kind: str
    anchor: str
    replacement: str
    control: str
    why: str
    second: str | None = None


DEFECTS = (
    Defect("v1-x86-immediate-low-32-bits", "verify.py", "operand width",
           'value = int.from_bytes(take(8), "little")',
           'value = int.from_bytes(take(8), "little") & 0xFFFFFFFF',
           V1 + "test_x86_ret_byte_inside_immediate_is_not_a_return",
           "MOVABS keeps only the low 32 immediate bits, so the all-ones constant is not the declared form."),
    Defect("v1-rv-addi-not-sign-extended", "verify.py", "immediate sign extension",
           '            if immediate & 0x800:\n                immediate -= 0x1000\n'
           '            op, operands = "addi", (dst, a, immediate)',
           '            op, operands = "addi", (dst, a, immediate)',
           V1 + "test_rv_addi_sign_extension_and_modular_overflow",
           "ADDI -1 decodes as +4095."),
    Defect("v1-scratch-fixed-to-zero", "verify.py", "scratch quantification",
           'scratch = {n: z.BitVec("mc_initial_" + n, WORD_BITS, ctx=context) for n in _SCRATCH[p["target"]]}',
           'scratch = {n: z.BitVecVal(0, WORD_BITS, ctx=context) for n in _SCRATCH[p["target"]]}',
           V1 + "test_x86_other_scratch_is_universally_quantified",
           "A body that reads an unwritten scratch register is accepted because scratch is assumed zero."),
    Defect("v1-symbolic-run-drops-last-instruction", "verify.py", "dropped instruction",
           '    for ins in instructions[:-1]:\n        op, a = ins.op, ins.operands\n        if op == "nop": continue',
           '    for ins in instructions[:-2]:\n        op, a = ins.op, ins.operands\n        if op == "nop": continue',
           V1 + "test_x86_add_sub_bitwise_and_full_width_imul",
           "The SMT model omits the last body instruction; correct kernels stop being equivalent."),
    Defect("v1-x86-shift-count-five-bits", "verify.py", "shift count",
           'amount = 1 if opcode == 0xD1 else take(1)[0]',
           'amount = 1 if opcode == 0xD1 else take(1)[0] & 31',
           V1 + "test_x86_shifts_are_64_bit_logical_and_counts_zero_one_63",
           "A 64-bit shift count is masked to five bits, as for 32-bit operands."),
    Defect("v1-x86-shr-arithmetic-in-smt", "verify.py", "high-bit inputs",
           'elif op == "shr": value = z.LShR(r[dst], a[1])',
           'elif op == "shr": value = r[dst] >> a[1]',
           V1 + "test_x86_shifts_are_64_bit_logical_and_counts_zero_one_63",
           "The symbolic SHR copies the sign bit, which differs only for inputs with bit 63 set."),
    Defect("v1-x86-lea-scale-as-shift-in-concrete", "verify.py", "operand scale",
           '            elif op == "lea":\n                value = r[a[1]] + r[a[2]] * a[3]',
           '            elif op == "lea":\n                value = r[a[1]] + (r[a[2]] << a[3])',
           CONFORMANCE1 + "test_hardware_matches_concrete_model_and_leaves_other_registers",
           "The concrete LEA shifts the index by its scale instead of multiplying by it."),
    Defect("v1-rv-zero-register-writable", "verify.py", "zero register",
           '        _require(rd != 0, "ZeroWriteHintRefused")\n', '',
           V1 + "test_rv_unsafe_and_other_extensions_refuse",
           "A write to x0 decodes, so the zero register is treated as writable."),
    Defect("v1-rv-zero-register-declarable", "verify.py", "zero register",
           'writable = registers - ({"zero"} if target == RV64 else set())', 'writable = registers',
           V1 + "test_unused_malformed_or_unsafe_declared_forms_refuse",
           "A grammar may declare x0 as a destination."),
    Defect("v1-solver-unknown-read-as-equivalent", "verify.py", "solver result",
           'if answer == z.unsat:', 'if answer != z.sat:',
           V1 + "test_solver_unknown_and_exception_are_never_equivalent",
           "An unknown solver answer is reported as equivalence."),
    Defect("v1-counterexample-without-replay", "verify.py", "counterexample replay",
           'if e != _ast_concrete(p["expression"], values) or a != replayed or e == a:',
           'if False:',
           V1 + "test_intended_decoder_and_semantic_mutants_are_distinguished",
           "A solver model is reported as a counterexample without its concrete replay."),
    Defect("v2-x86-immediate-low-32-bits", "verify2.py", "operand width",
           'op, operands = "imm", (dst, int.from_bytes(take(8), "little"))',
           'op, operands = "imm", (dst, int.from_bytes(take(8), "little") & 0xFFFFFFFF)',
           V2 + "test_x86_saturating_add_absolute_value_and_signed_saturation",
           "MOVABS of INT64_MAX keeps only its low 32 bits."),
    Defect("v2-rv-immediates-not-sign-extended", "verify2.py", "immediate sign extension",
           '            if immediate & 0x800:\n                immediate -= 0x1000\n', '',
           V2 + "test_rv_comparisons_immediates_and_arithmetic_shifts",
           "SLTI, SLTIU, XORI and ORI read a negative immediate as a large positive one."),
    Defect("v2-scratch-fixed-to-zero", "verify2.py", "scratch quantification",
           'initial = {n: z.BitVec("mc_initial_" + n, WORD_BITS, ctx=context) for n in scratch}',
           'initial = {n: z.BitVecVal(0, WORD_BITS, ctx=context) for n in scratch}',
           V2 + "test_x86_setcc_writes_only_the_low_byte",
           "SETcc into an unwritten register is accepted because its upper bytes are assumed zero."),
    Defect("v2-entry-flags-fixed-false", "verify2.py", "flag quantification",
           'flags = {n: z.Bool("mc_flag_" + n, ctx=context) for n in FLAGS} if target == X86 else {}',
           'flags = {n: z.BoolVal(False, ctx=context) for n in FLAGS} if target == X86 else {}',
           V2 + "test_x86_entry_flags_are_universally_quantified",
           "ADC that reads the entry carry is accepted as ADD because entry flags are assumed clear."),
    Defect("v2-symbolic-run-drops-last-instruction", "verify2.py", "dropped instruction",
           '    for ins in instructions[:-1]:\n        if target == X86:\n            _x86_smt(z, ins, r, f, context)',
           '    for ins in instructions[:-2]:\n        if target == X86:\n            _x86_smt(z, ins, r, f, context)',
           V2 + "test_x86_128_bit_add_and_sub_carry_through_adc_and_sbb",
           "The SMT model omits the last body instruction."),
    Defect("v2-x86-shift-count-five-bits", "verify2.py", "shift count",
           'amount = 1 if opcode == 0xD1 else take(1)[0]',
           'amount = 1 if opcode == 0xD1 else take(1)[0] & 31',
           V2 + "test_x86_saturating_add_absolute_value_and_signed_saturation",
           "SAR by 63, the sign-mask idiom, becomes SAR by 31."),
    Defect("v2-rv-sra-count-five-bits", "verify2.py", "shift count",
           'elif op == "sra": value = _signed(left) >> (right & WORD_SHIFT_MAX)',
           'elif op == "sra": value = _signed(left) >> (right & 31)',
           V2 + "test_rv_sra_uses_six_count_bits_on_negative_values",
           "The concrete SRA masks its register count to five bits; the SMT model does not.",
           CONFORMANCE2 + "HostIndependentModelChecks.test_rv64i_concrete_and_smt_models_agree_on_sampled_states"),
    Defect("v2-rv-sra-count-five-bits-in-smt", "verify2.py", "shift count",
           'elif op == "sra": value = left >> (right & word(WORD_SHIFT_MAX))',
           'elif op == "sra": value = left >> (right & word(31))',
           V2 + "test_rv_sra_uses_six_count_bits_on_negative_values",
           "The symbolic SRA masks its register count to five bits; the concrete model does not.",
           CONFORMANCE2 + "HostIndependentModelChecks.test_rv64i_concrete_and_smt_models_agree_on_sampled_states"),
    Defect("v2-x86-shl-carry-off-by-one", "verify2.py", "flag rule CF",
           'result, carry = (value << count) & MASK, (value >> (WORD_BITS - count)) & 1',
           'result, carry = (value << count) & MASK, (value >> (WORD_SHIFT_MAX - count)) & 1',
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_concrete_registers_and_flags",
           "The concrete SHL carry is the bit after the last bit shifted out."),
    Defect("v2-x86-add-overflow-uses-sub-rule", "verify2.py", "flag rule OF",
           'f.update(cf=bit(total, WORD_BITS), of=bit((left ^ result) & (right ^ result), WORD_SHIFT_MAX))',
           'f.update(cf=bit(total, WORD_BITS), of=bit((left ^ right) & (left ^ result), WORD_SHIFT_MAX))',
           V2 + "test_x86_saturating_add_absolute_value_and_signed_saturation",
           "The symbolic ADD overflow flag uses the subtraction rule."),
    Defect("v2-x86-sub-overflow-wrong-operand-in-concrete", "verify2.py", "flag rule OF",
           'f.update(cf=int(left < right + borrow), of=((left ^ right) & (left ^ result)) >> WORD_SHIFT_MAX)',
           'f.update(cf=int(left < right + borrow), of=((left ^ right) & (right ^ result)) >> WORD_SHIFT_MAX)',
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_concrete_registers_and_flags",
           "The concrete SUB, SBB and CMP overflow flag tests the wrong operand's sign."),
    Defect("v2-x86-zero-flag-inverted-in-smt", "verify2.py", "flag rule ZF",
           'f.update(zf=result == word(0), sf=bit(result, WORD_SHIFT_MAX))',
           'f.update(zf=result != word(0), sf=bit(result, WORD_SHIFT_MAX))',
           V2 + "test_x86_setcc_writes_only_the_low_byte",
           "The symbolic ZF is set on a nonzero result."),
    Defect("v2-x86-sign-flag-bit-62", "verify2.py", "flag rule SF",
           'f.update(zf=int(result == 0), sf=result >> WORD_SHIFT_MAX)',
           'f.update(zf=int(result == 0), sf=(result >> 62) & 1)',
           V2 + "test_x86_sign_flag_is_bit_63_of_the_result",
           "The concrete SF reads bit 62.",
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_concrete_registers_and_flags"),
    Defect("v2-x86-sign-flag-bit-62-in-smt", "verify2.py", "flag rule SF",
           'f.update(zf=result == word(0), sf=bit(result, WORD_SHIFT_MAX))',
           'f.update(zf=result == word(0), sf=bit(result, 62))',
           V2 + "test_x86_sign_flag_is_bit_63_of_the_result",
           "The symbolic SF reads bit 62.",
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_smt_registers_and_flags"),
    Defect("v2-x86-le-ignores-zero-flag-in-smt", "verify2.py", "condition rule",
           '"le": lambda: z.Or(zf, sf != of)', '"le": lambda: sf != of',
           V2 + "test_x86_le_holds_on_equal_values_through_the_zero_flag",
           "The symbolic CMOVLE and SETLE ignore ZF.",
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_smt_registers_and_flags"),
    Defect("v2-x86-le-ignores-zero-flag-in-concrete", "verify2.py", "condition rule",
           '"le": zf or sf != of', '"le": sf != of',
           V2 + "test_x86_le_holds_on_equal_values_through_the_zero_flag",
           "The concrete CMOVLE and SETLE ignore ZF.",
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_concrete_registers_and_flags"),
    Defect("v2-rv-zero-register-writable", "verify2.py", "zero register",
           '        _require(rd != 0, "ZeroWriteHintRefused")\n', '',
           V2 + "test_rv_unadmitted_shift_and_word_forms_refuse",
           "A write to x0 decodes, so the zero register is treated as writable."),
    Defect("v2-undefined-flag-read-admitted", "verify2.py", "flag definedness",
           '_require(set(reads) <= defined, "ReadsUndefinedFlag")', 'pass',
           V2 + "test_x86_reading_a_flag_left_undefined_refuses",
           "Reading ZF after IMUL is admitted by the definedness pass."),
    Defect("v2-imul-claims-zero-and-sign-flags", "verify2.py", "flag definedness",
           'return (), ("cf", "of"), ("zf", "sf")', 'return (), FLAGS, ()',
           V2 + "test_x86_reading_a_flag_left_undefined_refuses",
           "IMUL is listed as defining ZF and SF, which it leaves undefined."),
    Defect("v2-solver-unknown-read-as-equivalent", "verify2.py", "solver result",
           'if answer == z.unsat:', 'if answer != z.sat:',
           V2 + "test_solver_absent_unknown_and_replay_mismatch_are_never_equivalent",
           "An unknown solver answer is reported as equivalence."),
    Defect("v2-counterexample-without-replay", "verify2.py", "counterexample replay",
           'if e != [_ast_concrete(output, values) for output in p["outputs"]] or a != replayed or e == a:',
           'if False:',
           V2 + "test_solver_absent_unknown_and_replay_mismatch_are_never_equivalent",
           "A solver model is reported as a counterexample without its concrete replay."),
    Defect("v2-x86-imm8-zero-extended", "verify2.py", "immediate sign extension",
           'value = int.from_bytes(take(1), "little", signed=True)',
           'value = int.from_bytes(take(1), "little")',
           V2 + "test_x86_immediate_alu_forms_sign_extend_both_widths",
           "ADD RAX, -5 decodes as ADD RAX, 251.",
           CONFORMANCE2 + "X86FlagModelConformance.test_decoder_round_trips_every_admitted_form"),
    Defect("v2-x86-imm32-zero-extended", "verify2.py", "immediate sign extension",
           '                    value = int.from_bytes(take(4), "little", signed=True)\n'
           '                    _require(not -128 <= value <= 127, "Imm32WhereImm8Fits")',
           '                    value = int.from_bytes(take(4), "little")\n'
           '                    _require(not -128 <= value <= 127, "Imm32WhereImm8Fits")',
           V2 + "test_x86_immediate_alu_forms_sign_extend_both_widths",
           "SUB R11, -2^31 decodes as an out-of-profile positive 2^31.",
           CONFORMANCE2 + "X86FlagModelConformance.test_decoder_round_trips_every_admitted_form"),
    Defect("v2-x86-accumulator-imm32-zero-extended", "verify2.py", "immediate sign extension",
           '                value = int.from_bytes(take(4), "little", signed=True)\n'
           '                _require(not -128 <= value <= 127, "Imm32WhereImm8Fits")\n'
           '                op, operands = _ACCUMULATOR[opcode], ("rax", value)',
           '                value = int.from_bytes(take(4), "little")\n'
           '                _require(not -128 <= value <= 127, "Imm32WhereImm8Fits")\n'
           '                op, operands = _ACCUMULATOR[opcode], ("rax", value)',
           V2 + "test_x86_immediate_alu_forms_sign_extend_both_widths",
           "AND RAX, -256 in the RAX short form decodes as AND RAX, 2^32-256."),
    Defect("v2-x86-immediate-zero-extended-in-smt", "verify2.py", "immediate sign extension",
           'left, right = r[dst], (r[a[1]] if type(a[1]) is str else word(a[1] & MASK))',
           'left, right = r[dst], (r[a[1]] if type(a[1]) is str else word(a[1] & 0xFFFFFFFF))',
           V2 + "test_x86_immediate_alu_forms_sign_extend_both_widths",
           "The symbolic model reads a negative immediate as a zero-extended 32-bit word."),
    Defect("v2-x86-immediate-cmp-carry-unmasked", "verify2.py", "flag rule CF",
           'left, right = r[dst], (r[a[1]] if type(a[1]) is str else a[1] & MASK)',
           'left, right = r[dst], (r[a[1]] if type(a[1]) is str else a[1])',
           V2 + "test_x86_immediate_compare_flags",
           "The concrete CMP with a negative immediate computes CF against the unwrapped value: 5 < -1 is false.",
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_concrete_registers_and_flags"),
    Defect("v2-x86-imm32-where-imm8-fits-accepted", "verify2.py", "canonical encoding",
           '                    _require(not -128 <= value <= 127, "Imm32WhereImm8Fits")\n', '',
           V2 + "test_x86_immediate_non_canonical_and_unadmitted_encodings_refuse",
           "81 /n id with an 8-bit value decodes, so one form has two encodings.",
           CONFORMANCE2 + "HostIndependentModelChecks.test_every_accepted_short_x86_body_is_an_enumerated_canonical_form"),
    Defect("v2-x86-accumulator-form-not-required", "verify2.py", "canonical encoding",
           '                    _require(dst != "rax", "AccumulatorFormRequired")\n', '',
           V2 + "test_x86_immediate_non_canonical_and_unadmitted_encodings_refuse",
           "81 /n id on RAX decodes, though the RAX short form is the canonical encoding.",
           CONFORMANCE2 + "HostIndependentModelChecks.test_every_accepted_short_x86_body_is_an_enumerated_canonical_form"),
    Defect("v2-x86-adc-immediate-decodes-as-add", "verify2.py", "immediate opcode group",
           '1: "or", 2: "adc"', '1: "or", 2: "add"',
           V2 + "test_x86_adc_and_sbb_immediates_carry_through_and_read_entry_carry",
           "83 /2 and 81 /2 (ADC) decode as ADD, dropping the carry in.",
           CONFORMANCE2 + "X86FlagModelConformance.test_decoder_round_trips_every_admitted_form"),
    Defect("v2-x86-sbb-accumulator-decodes-as-sub", "verify2.py", "immediate opcode group",
           '0x1D: "sbb"', '0x1D: "sub"',
           V2 + "test_x86_adc_and_sbb_immediates_carry_through_and_read_entry_carry",
           "The RAX short form 1D id (SBB) decodes as SUB, dropping the borrow in.",
           CONFORMANCE2 + "X86FlagModelConformance.test_decoder_round_trips_every_admitted_form"),
    Defect("v2-x86-mov-imm32-zero-extended", "verify2.py", "immediate sign extension",
           'op, operands = "mov", (_reg(_XREG, low + 8 * rex_b), int.from_bytes(take(4), "little", signed=True))',
           'op, operands = "mov", (_reg(_XREG, low + 8 * rex_b), int.from_bytes(take(4), "little"))',
           V2 + "test_x86_mov_imm32_sign_extends_and_refuses_other_encodings",
           "MOV RAX, -1 (C7 /0 id) decodes as MOV RAX, 0xFFFFFFFF.",
           CONFORMANCE2 + "X86FlagModelConformance.test_decoder_round_trips_every_admitted_form"),
    Defect("v2-x86-mov-imm32-zero-extended-in-smt", "verify2.py", "immediate sign extension",
           'r[dst] = r[a[1]] if type(a[1]) is str else word(a[1] & MASK)',
           'r[dst] = r[a[1]] if type(a[1]) is str else word(a[1] & 0xFFFFFFFF)',
           V2 + "test_x86_mov_imm32_sign_extends_and_refuses_other_encodings",
           "The SMT model zero-extends a MOV immediate while the concrete model sign-extends it.",
           CONFORMANCE2 + "X86FlagModelConformance.test_hardware_matches_smt_registers_and_flags"),
    Defect("v2-x86-mov-c7-reg-field-ignored", "verify2.py", "canonical encoding",
           '_require(field == 0, "UnsupportedMovImmediate")', '_require(field < 8, "UnsupportedMovImmediate")',
           V2 + "test_x86_mov_imm32_sign_extends_and_refuses_other_encodings",
           "C7 with a nonzero ModRM reg field decodes as MOV r64, imm32.",
           CONFORMANCE2 + "HostIndependentModelChecks.test_every_accepted_short_x86_body_is_an_enumerated_canonical_form"),
    Defect("v3-displacement-not-scaled", "verify3.py", "memory displacement scale",
           "    return displacement // WORD", "    return displacement",
           V3 + "test_swap_and_copy_kernels_are_equivalent",
           "A byte displacement is used as a word index, so [base+8] addresses word 8 instead of word 1."),
    Defect("v3-store-to-read-only-admitted", "verify3.py", "memory permission",
           '    _require(op == "load" or region["access"] == "read-write", "StoreToReadOnlyRegion")\n', "",
           V3 + "test_store_to_read_only_region_refuses",
           "A store to a read-only region is admitted."),
    Defect("v3-region-word-unquantified", "verify3.py", "region quantification",
           'memory = {r["name"]: [word(f"mc_region_{r[\'name\']}_{i}") for i in range(r["words"])] for r in p["regions"]}',
           'memory = {r["name"]: [word(f"mc_region_{r[\'name\']}_{i}") if i else z.BitVecVal(0, 64, ctx=context)'
           ' for i in range(r["words"])] for r in p["regions"]}',
           V3 + "test_initial_region_words_are_quantified",
           "The first word of every region is assumed 0 at entry instead of quantified."),
    Defect("v3-misaligned-access-admitted", "verify3.py", "memory alignment",
           '    _require(type(displacement) is int and displacement % WORD == 0, "MisalignedAccess")\n', "",
           V3 + "test_misaligned_access_refuses",
           "A displacement that is not a multiple of 8 is admitted."),
    Defect("v3-store-dropped-in-smt", "verify3.py", "dropped store",
           "        m[regions[base]][_index(displacement)] = r[src]\n    elif target == X86:\n        verify2._x86_smt(",
           "        pass\n    elif target == X86:\n        verify2._x86_smt(",
           V3 + "test_swap_and_copy_kernels_are_equivalent",
           "The symbolic run drops every store, so correct kernels stop being equivalent."),
    Defect("v3-redefined-base-admitted", "verify3.py", "base redefinition",
           '            _require(base not in written, "RedefinedRegionBase")\n', "",
           V3 + "test_a_redefined_base_refuses",
           "An access through a base register that an earlier instruction overwrote is admitted."),
    Defect("v3-out-of-region-admitted", "verify3.py", "region bounds",
           '    _require(0 <= displacement < WORD * region["words"], "DisplacementOutsideRegion")\n', "",
           V3 + "test_out_of_region_displacements_refuse",
           "A displacement past the region's last word, or negative, is admitted."),
    Defect("v3-base-pointer-fixed", "verify3.py", "base quantification",
           'bases = {n: word("mc_base_" + n) for n in base_registers}',
           'bases = {n: z.BitVecVal(0, 64, ctx=context) for n in base_registers}',
           V3 + "test_base_pointer_values_are_quantified",
           "Every region base pointer is assumed 0 instead of quantified."),
    Defect("v3-scratch-fixed-to-zero", "verify3.py", "scratch quantification",
           'initial = {n: word("mc_initial_" + n) for n in scratch}',
           'initial = {n: z.BitVecVal(0, 64, ctx=context) for n in scratch}',
           V3 + "test_scratch_and_flags_are_quantified",
           "Scratch registers are assumed 0 at entry instead of quantified."),
    Defect("v3-solver-unknown-read-as-equivalent", "verify3.py", "solver result",
           "if answer == z.unsat:", "if answer != z.sat:",
           V3 + "test_solver_absent_unknown_and_replay_mismatch_are_never_equivalent",
           "An unknown solver answer is reported as equivalence."),
    Defect("v3-counterexample-without-replay", "verify3.py", "counterexample replay",
           "if e != concrete_expected or a != concrete_actual or (e == a and read_only_kept):", "if False:",
           V3 + "test_solver_absent_unknown_and_replay_mismatch_are_never_equivalent",
           "A solver model is reported as a counterexample without its concrete replay."),
    Defect("v3-rv-store-offset-low-five-bits", "verify3.py", "operand width",
           "        immediate = ((word >> 25) << 5) | ((word >> 7) & 31)", "        immediate = (word >> 7) & 31",
           V3 + "test_rv_store_offsets_use_all_twelve_bits",
           "An RV64I SD offset keeps only imm[4:0], so 40(a0) addresses byte 8."),
    Defect("v3-rv-partial-width-admitted", "verify3.py", "memory permission",
           '    _require(funct3 == 3, "UnsupportedMemoryWidth")\n', "",
           V3 + "test_rv_refusals",
           "An RV64I LW or SW decodes as a 64-bit access."),
    Defect("v3-rv-load-to-zero-admitted", "verify3.py", "zero register",
           '        _require((word >> 7) & 31 != 0, "ZeroWriteHintRefused")\n', "",
           V3 + "test_rv_refusals",
           "An LD into x0 decodes, so the zero register is treated as writable."),
    Defect("realize-slot-range-drops-last-form", "realize.py", "palette coverage",
           "            solver.add(z.ULT(z.ZeroExt(1, selector), palette))\n",
           "            solver.add(z.ULT(z.ZeroExt(1, selector), palette - 1))\n",
           REALIZE + "test_a_missing_palette_form_is_caught_by_the_cross_check",
           "The query never selects the palette's last form, so a length whose programs all need it is reported "
           "unrealizable.",
           REALIZE + "test_every_small_problem_agrees_with_exhaustive_enumeration"),
    Defect("realize-cost-bound-ignored", "realize.py", "cost bound",
           "                solver.add(z.ULT(total, bound))\n",
           "                pass\n",
           REALIZE + "test_every_small_problem_agrees_with_exhaustive_enumeration",
           "Programs at the bound are admitted, so a length below the least cost is reported realizable."),
    Defect("realize-partition-omits-one-group", "realize.py", "partition coverage",
           "    return [(bounds[g], bounds[g + 1]) for g in range(count)]",
           "    return [(bounds[g], bounds[g + 1]) for g in range(count - 1)]",
           REALIZE + "test_every_small_problem_agrees_in_partitioned_mode",
           "The last palette group is never a subspace, so lengths whose programs need its forms are reported "
           "unrealizable.",
           REALIZE_REPLAY + "test_partitioned_record_replays_and_a_missing_subspace_fails"),
    Defect("realize-partition-undecided-read-as-unsat", "realize.py", "partition verdict",
           '    elif not undecided and _covers(entry, len(problem["grammar"])):',
           '    elif _covers(entry, len(problem["grammar"])):',
           REALIZE + "test_an_undecided_subspace_makes_the_length_inconclusive",
           "A subspace that ran out of budget is counted as unsat, so an undecided length is reported unrealizable."),
    Defect("realize-region-base-rule-dropped", "realize.py", "memory admission",
           "                    solver.add(z.Implies(selector == index, intact[read]))\n",
           "                    pass\n",
           REALIZE + "test_admission_encoding_equals_the_checkers_admission",
           "The query admits an access through a region base an earlier form wrote, which the checker refuses."),
    Defect("realize-undefined-flag-reads-admitted", "realize.py", "flag admission",
           "                    solver.add(z.Implies(selector == index, z.And([defined[name] for name in reads])))\n",
           "                    pass\n",
           REALIZE + "test_admission_encoding_equals_the_checkers_admission",
           "The query admits a read of a flag an earlier form left undefined, which the checker refuses."),
    Defect("realize-rules-order-symmetric", "realize_rules.py", "rule constraints",
           "                if pruner.order[a][b]:\n",
           "                if pruner.order[a][b] or pruner.order[b][a]:\n",
           RULES + "test_constraints_keep_exactly_the_judged_candidates",
           "Both orders of an independent pair are excluded, so a length whose programs need that pair is "
           "reported unsat under the rules.",
           "test_machine_code_realize_rules.RulesCrossCheck.test_every_small_problem_agrees_with_exhaustive_enumeration"),
    Defect("realize-rules-extra-dominated-form", "realize_rules.py", "rule constraints",
           "        for d in pruner.dominated:\n",
           "        for d in pruner.dominated | {0}:\n",
           RULES + "test_constraints_keep_exactly_the_judged_candidates",
           "The palette's first form is excluded as if dominated, so a length whose programs need it is reported "
           "unsat under the rules.",
           "test_machine_code_realize_rules.RulesCrossCheck.test_every_small_problem_agrees_with_exhaustive_enumeration"),
    Defect("realize-rules-dead-ignores-results", "realize_rules.py", "rule constraints",
           "            if L in pruner.observed:\n",
           "            if False:\n",
           RULES + "test_constraints_keep_exactly_the_judged_candidates",
           "A write that is only observed at the end counts as dead, so every program is excluded."),
    Defect("realize-rules-recheck-applies-lost-input", "realize_rules.py", "rule recheck",
           "            and not (choice and pruner.dead(choice, True)))",
           "            and not (choice and pruner.dead(choice, True))\n"
           "            and not any(pruner.lost(choice[:n]) for n in range(1, len(choice) + 1)))",
           "test_machine_code_realize_rules.RulesCrossCheck.test_a_candidate_that_loses_an_input_is_refined_not_refused",
           "The recheck applies the lost-input rule, which the constraints do not encode, so a candidate that fits "
           "the examples but erases a required input stops the run instead of yielding a counterexample.",
           "test_machine_code_realize_rules.RulesCrossCheck.test_the_recheck_equals_the_judge_without_the_lost_input_rule"),
    Defect("realize-replay-skips-length-coverage", "realize.py", "record replay",
           '    if _derived_status(statuses) != "realizable" and len(entries) != len(asked):',
           "    if False:",
           REALIZE_REPLAY + "test_replay_refuses_a_changed_bound",
           "Replay accepts a negative record that omits an eligible length, as after its bound is raised."),
    Defect("realize-replay-ignores-failed-coverage", "realize.py", "record replay",
           '            failures.append(f"length {length}: subspaces do not cover the palette space exactly once")\n',
           "            pass\n",
           REALIZE_REPLAY + "test_replay_refuses_a_length_with_no_subspaces",
           "Replay accepts an unrealizable length whose subspace list is empty, since no query is replayed for it."),
    Defect("realize-partition-decides-after-deadline", "realize.py", "partition deadline",
           "        while not found and not expired():\n",
           "        while not found:\n",
           REALIZE_BUDGET + "test_partitioned_search_stops_at_its_deadline",
           "Sequential partitioned synthesis keeps visiting every remaining subspace after its deadline."),
    Defect("realize-partition-submits-every-job", "realize.py", "partition deadline",
           "                while len(running) < COSTS[\"PENDING_PER_WORKER\"] * workers and not expired():\n",
           "                while True:\n",
           REALIZE_BUDGET + "test_partitioned_search_stops_at_its_deadline",
           "Partitioned synthesis with workers submits every subspace, unbounded and after its deadline."),
    Defect("budget-profiles-get-bounded-decoder-limits", "verify.py", "budget profile limits",
           "    return BUDGET if schema in BUDGET_SCHEMAS else BOUNDED", "    return BOUNDED",
           BUDGET + "SeventeenInstructions."
           "test_a_17_instruction_kernel_is_refused_under_profiles_1_to_3_and_checked_under_their_budget_versions",
           "A budget-profile problem is decoded under the profiles 1-3 limits, so a correct 17-instruction kernel "
           "is refused."),
    Defect("bounded-profiles-get-budget-decoder-limits", "verify.py", "profiles 1-3 limits",
           "    return BUDGET if schema in BUDGET_SCHEMAS else BOUNDED", "    return BUDGET",
           BUDGET + "SeventeenInstructions.test_a_profiles_1_to_3_check_keeps_its_exact_result",
           "Profiles 1-3 are decoded under the budget limits, so their refusals and receipts change."),
    Defect("budget-hard-bound-off-by-one", "verify.py", "hard bound",
           'BUDGET = Limits(BUDGET_MAX_BODY_INSTRUCTIONS, BUDGET_MAX_CODE_BYTES, "CodeBytesOutsideProfileBound")',
           'BUDGET = Limits(BUDGET_MAX_BODY_INSTRUCTIONS + 1, BUDGET_MAX_CODE_BYTES, "CodeBytesOutsideProfileBound")',
           BUDGET + "HardBounds.test_a_kernel_above_the_hard_bound_is_refused_and_one_at_it_is_checked",
           "The budget decoders admit one instruction past the hard bound."),
    Defect("budget-overrun-read-as-equivalent", "verify2.py", "solver budget",
           "if answer == z.unsat:", "if answer != z.sat:",
           BUDGET + "SolverBudget.test_a_solver_budget_overrun_is_inconclusive_never_a_pass",
           "A check that ran out of its solver budget is reported as equivalence."),
    Defect("zero-solver-time-admitted", "verify2.py", "solver time",
           '_require(type(timeout_ms) is int and timeout_ms >= 1, "TimeoutMustBePositive")',
           '_require(type(timeout_ms) is int, "TimeoutMustBePositive")',
           BUDGET + "SolverBudget.test_any_positive_solver_time_is_accepted_and_zero_is_refused",
           "The profile-2 checker admits a zero solver time, so the check runs instead of refusing it."),
    # Profile 4 (docs/MACHINE_CODE_SYNTHESIS_27.md, Profile 4). Each control states the normal
    # result in its test; the mutated result is given in `why`.
    Defect("v4-interface-omits-result-clobbers", "verify4.py", "interface",
           'if n not in profile4.RESULTS[target][:len(problem["outputs"])]] +',
           'if n not in profile4.RESULTS[target]] +',
           V4I + "test_a_one_result_x86_multiply_lists_rdx",
           "The interface leaves out both result registers, so a one-result kernel's write to rdx is not listed."),
    Defect("v4-bounds-wrap", "verify4.py", "memory bounds",
           '        inside = alg.ule(offset, alg.k(8 * region["words"] - size, WORD_BITS))',
           '        inside = alg.ule(alg.add(offset, alg.k(size, WORD_BITS), WORD_BITS), alg.k(8 * region["words"], WORD_BITS))',
           V4O + "test_wrapped_bounds_are_out_of_bounds",
           "The bound is written o + size <= bytes, which wraps: a load at base - 8 passes and is reported equivalent."),
    Defect("v4-narrow-load-untruncated", "verify4.py", "load width",
           '    return shifted if size == 8 else alg.zext(alg.extract(shifted, 8 * size - 1, 0), 8 * size, WORD_BITS)',
           '    return shifted',
           V4M + "test_table_lookups_through_both_targets",
           "A byte load keeps the neighbouring bytes of its word: the S-box kernels become counterexamples."),
    Defect("v4-cl-flags-left-defined", "verify4.py", "flag definedness",
           '            return E(reads=reads, writes=(dst,), fu=("cf", "of") if base in ("rol", "ror") else all4)',
           "            return E(reads=reads, writes=(dst,))",
           V4A + "test_of_after_a_rotate_by_more_than_one_and_flags_after_a_cl_rotate_are_unreadable",
           "Flags after a rotate by cl are admitted as readable; the setc kernel is no longer refused."),
    Defect("v4-count-zero-immediate-admitted", "verify4.py", "canonical count",
           '                _require(1 <= a[1] < width, "ShiftCountNotCanonical")',
           '                _require(0 <= a[1] < width, "ShiftCountNotCanonical")',
           V4A + "test_x86_immediate_counts_must_be_1_to_w_minus_1",
           "rol r, 0 is admitted, with CF taken from the rotate where hardware keeps it; the kernel checks equivalent."),
    Defect("v4-reused-profile2-shift-zero-admitted", "verify4.py", "canonical count",
           "            if base in X86_SHIFTS and type(a[1]) is int:",
           '            if base in ("rol", "ror") and type(a[1]) is int:',
           V4A + "test_x86_immediate_counts_must_be_1_to_w_minus_1",
           "shl r, 0 reused from profile 2 is admitted although profile 4 refuses immediate count 0."),
    Defect("v4-of-defined-after-rotate-by-two", "verify4.py", "flag definedness",
           '            return E(reads=reads, writes=(dst,), fd=("cf", "of") if count == 1 else ("cf",),\n'
           '                     fu=() if count == 1 else ("of",))',
           '            return E(reads=reads, writes=(dst,), fd=("cf", "of"),\n                     fu=())',
           V4A + "test_of_after_a_rotate_by_more_than_one_and_flags_after_a_cl_rotate_are_unreadable",
           "OF after rol r, 2 is admitted as defined; seto after it is no longer refused."),
    Defect("v4-rol-rotates-right", "verify4.py", "rotate direction",
           "    return alg.bor(alg.shl(a, c, w), alg.lshr(a, _complement(alg, c, w), w), w)",
           "    return alg.bor(alg.lshr(a, c, w), alg.shl(a, _complement(alg, c, w), w), w)",
           V4S + "test_rotates_shifts_and_double_shifts",
           "The machine ROL rotates right; the specification's own rotate does not, so rol by 13 is a counterexample."),
    Defect("v4-let-forward-reference-admitted", "profile4.py", "let order",
           '            raise ValueError(("LetUsedBeforeDefinition:" if expr in ctx["lets"] else "UnknownName:") + expr[:COSTS["NAME_ERROR_CHARS"]])',
           '            return graph.node("input", (expr,), (), WORD)',
           P4S + "test_names_cycles_and_unused_lets",
           "A name used before its definition becomes a free input, so a let cycle is admitted."),
    Defect("v4-table-image-entry-changed", "verify4.py", "table image",
           "            words[at // 8] |= int(entry) << (8 * (at % 8))",
           "            words[at // 8] |= (int(entry) ^ 1) << (8 * (at % 8))",
           V4O + "test_checker_packing_matches_literal_words",
           "The checker's packing flips each entry's low bit. Both solver sides read that image, so only the literal "
           "packing test sees it; native runs use the reference packing and also miss it."),
    Defect("v4-requires-dropped-from-failure-query", "verify4.py", "precondition",
           "        formula = z.And(precondition, failure)", "        formula = failure",
           V4S + "test_division_obligations",
           "The failure query ignores requires: the precondition division gets a model with y = 0, which replay shows "
           "violates requires, so the check is inconclusive instead of equivalent."),
    Defect("v4-requires-dropped-from-vacuity", "verify4.py", "vacuity",
           "            vacuity.add(precondition)", "            vacuity.add(z.BoolVal(True, ctx=context))",
           V4C + "test_requires_and_vacuity",
           "The vacuity query ignores requires; its witness then fails replay, inconclusive instead of "
           "VacuousPrecondition."),
    Defect("v4-division-definedness-dropped", "verify4.py", "definedness",
           "                defined.append((op, b != alg.k(0, w)))", "                pass",
           V4O + "test_partial_division_without_a_precondition_refuses",
           "A partial division with no precondition is no longer refused: RV64 DIVU and SMT bvudiv agree at zero, so "
           "it checks equivalent."),
    Defect("v4-dynamic-load-safety-dropped", "verify4.py", "memory safety",
           '        st.safe.append((k, "UnsafeMemoryAccess", safe))', "        pass",
           V4O + "test_a_dead_load_still_carries_its_obligation",
           "Dynamic loads lose their safety obligation: an unbounded dead load checks equivalent."),
    Defect("v4-partial-operator-in-requires-admitted", "profile4.py", "precondition totality",
           '        _require(not any(self.nodes[i][0] in PARTIAL for i in reach), "PartialOperatorInRequires")',
           "        pass",
           P4S + "test_requires_is_total",
           "A division or lookup inside requires is admitted."),
    Defect("v4-feature-gate-removed", "verify4.py", "feature gating",
           '        _require(need is None or need in features, "FeatureNotDeclared")', "        pass",
           V4A + "test_feature_declarations_gate_their_forms",
           "mulx and lzcnt are admitted without their declared features."),
    Defect("v4-integer-base-admitted", "verify4.py", "pointer provenance",
           '            _require(base_register in pointer, "MemoryBaseNotAPointer")\n'
           "            region_name, static = pointer[base_register]",
           '            region_name, static = pointer.get(base_register, (problem["regions"][0]["name"], None))',
           V4A + "test_memory_needs_a_pointer_base_and_an_integer_index",
           "An integer register is admitted as a base; the kernel is checked instead of refused."),
    Defect("v4-alignment-obligation-dropped", "verify4.py", "memory alignment",
           '    return alg.and_(inside, alg.eq(alg.band(offset, alg.k(size - 1, WORD_BITS), WORD_BITS), alg.k(0, WORD_BITS)))',
           '    return inside',
           V4O + "test_misaligned_dynamic_load_is_unsafe",
           "Misaligned dynamic loads are safe in the model: a load straddling two words checks equivalent."),
    Defect("v4-secret-address-ignored", "verify4.py", "secret addresses",
           '                return f"SecretDependentAddress:{k}"', "                pass",
           V4C + "test_secret_dependent_addresses_refuse",
           "A secret table index is admitted."),
    Defect("v4-rotate-exported-as-ext-rotate", "verify4.py", "solver portability",
           '                term = (a << c) | z.LShR(a, back) if op == "rotl" else z.LShR(a, c) | (a << back)',
           '                term = z.RotateLeft(a, c) if op == "rotl" else z.RotateRight(a, c)',
           V4C + "test_the_exported_query_is_the_solved_text",
           "The specification's rotates use Z3's ext_rotate_left, which cvc5 1.3.3 cannot parse."),
    Defect("v4-export-omits-equality", "verify4.py", "query export",
           "        failure = z.Or([z.Not(d) for _, d in defined] + [z.Not(s) for _, _, s in st.safe] +\n"
           "                       [z.Not(e) for e in equal])",
           "        failure = z.Or([z.Not(d) for _, d in defined] + [z.Not(s) for _, _, s in st.safe] +\n"
           "                       [z.BoolVal(False, ctx=context)])",
           V4S + "test_rotates_shifts_and_double_shifts",
           "The exported query drops E, so the ror-for-rol kernel checks equivalent."),
    Defect("v4-x86-divide-fault-dropped", "verify4.py", "division fault",
           '            st.safe.append((k, "DivideFault", safe))', "            pass",
           V4O + "test_x86_division_fault_is_an_obligation",
           "x86 DIV loses its no-fault obligation: a division that faults at y = 0 checks equivalent."),
    Defect("v4-rv-div-by-zero-as-bvsdiv", "verify4.py", "RV64 division",
           "            value = alg.ite(zero, alg.k(MASK, w), alg.sdiv(x, y, w))", "            value = alg.sdiv(x, y, w)",
           V4S + "test_rv64_division_by_zero_follows_the_isa",
           "RV64 DIV by zero gives bvsdiv's 1 for a negative dividend instead of -1: a counterexample."),
    Defect("v4-32-bit-write-keeps-upper-half", "verify4.py", "32-bit operand width",
           '    put = (lambda name, v: r.__setitem__(name, alg.zext(v, 32, WORD_BITS))) if w == 32 else r.__setitem__',
           '    put = (lambda name, v: r.__setitem__(name, alg.concat(alg.extract(r[name], WORD_SHIFT_MAX, 32), v, 32))) if w == 32 else r.__setitem__',
           V4S + "test_32_bit_writes_zero_the_upper_half_even_for_a_zero_cl_count",
           "A 32-bit write keeps the upper half: the zero-extending add is a counterexample."),
    Defect("v4-provenance-misses-implicit-writes", "verify4.py", "pointer provenance",
           "            if register not in new:\n                new[register] = None",
           "            pass",
           V4A + "test_provenance_follows_implicit_writes_and_copies",
           "MUL's write to rdx keeps rdx's pointer tag, so a load through the clobbered base is admitted."),
    Defect("v4-narrow-store-full-source", "verify4.py", "store width",
           '    value = alg.zext(alg.extract(source, 8 * size - 1, 0), 8 * size, WORD_BITS)', '    value = source',
           V4S + "test_narrow_store_keeps_only_the_low_source_bits",
           "sb stores the whole source register: 0x101 stores 0x101, a counterexample."),
    Defect("v4-negative-layout-offset-admitted", "profile4.py", "layout bounds",
           '_require(type(offset) is int and offset >= 0 and offset % size == 0, "LayoutOffsetInvalid")',
           '_require(type(offset) is int and offset % size == 0, "LayoutOffsetInvalid")',
           P4B + "test_constant_layouts_are_bounded_before_allocation",
           "A negative layout offset is admitted."),
    Defect("v4-image-cap-raised", "model.py", "layout bounds",
           "V4_MAX_IMAGE_BYTES = 8 * V4_MAX_SELECT_WORDS", "V4_MAX_IMAGE_BYTES = 1 << 62",
           P4B + "test_constant_layouts_are_bounded_before_allocation",
           "A table at offset 2^40 passes the layout check: placed and never looked up it is admitted, so a 1 TiB "
           "image would be built at check time; looked up, it is refused later under another name."),
    Defect("v4-shld-count-masked-to-7-bits", "verify4.py", "double-shift count",
           '        c = alg.band(r["rcx"], alg.k(WORD_SHIFT_MAX, WORD_BITS), WORD_BITS) if count == "cl" else alg.k(count, WORD_BITS)',
           '        c = alg.band(r["rcx"], alg.k(127, WORD_BITS), WORD_BITS) if count == "cl" else alg.k(count, WORD_BITS)',
           V4S + "test_masked_zero_double_shift_keeps_the_destination",
           "cl = 64 is a full shift instead of a masked zero: the shld kernel is a counterexample."),
    Defect("v4-cl-count-masked-to-5-bits", "verify4.py", "shift count",
           '            c = alg.band(low(r["rcx"]) if w == 32 else r["rcx"], alg.k(w - 1, w), w)',
           '            c = alg.band(low(r["rcx"]) if w == 32 else r["rcx"], alg.k(31, w), w)',
           V4S + "test_rotates_shifts_and_double_shifts",
           "A 64-bit rotate by cl masks its count to 5 bits: rol by cl is a counterexample at cl = 32."),
    Defect("v4-mulx-halves-swapped", "verify4.py", "implicit operands",
           '        r[a[1]] = alg.extract(product, WORD_SHIFT_MAX, 0)\n        r[a[0]] = alg.extract(product, 127, WORD_BITS)',
           '        r[a[0]] = alg.extract(product, WORD_SHIFT_MAX, 0)\n        r[a[1]] = alg.extract(product, 127, WORD_BITS)',
           V4A + "test_feature_declarations_gate_their_forms",
           "MULX writes the low half to its first destination: the high-product kernel is a counterexample."),
    Defect("v4-adcx-writes-of", "verify4.py", "carry flag",
           '        f[flag] = alg.bit(total, WORD_BITS)', '        f["of"] = alg.bit(total, WORD_BITS)',
           V4O + "test_adcx_carry_out_is_cf",
           "ADCX writes its carry to OF and leaves CF: the carry-out kernel is a counterexample."),
    Defect("v4-mulhsu-unsigned", "verify4.py", "signedness",
           '        ex = alg.sext if op in ("mulh", "mulhsu") else alg.zext',
           '        ex = alg.sext if op == "mulh" else alg.zext',
           V4S + "test_rv64_division_by_zero_follows_the_isa",
           "MULHSU treats rs1 as unsigned: the signed-by-unsigned high product is a counterexample."),
    Defect("v4-sib-scale-ignored", "verify4.py", "address scale",
           '        offset = alg.add(offset, alg.mul(st.r[a[2]], alg.k(a[3], WORD_BITS), WORD_BITS), WORD_BITS)',
           '        offset = alg.add(offset, st.r[a[2]], WORD_BITS)',
           V4M + "test_dynamic_bounds_do_not_wrap",
           "A scaled index is added unscaled: the lane-select kernel reads misaligned and is a counterexample."),
    Defect("v4-constant-region-writable", "verify4.py", "memory permission",
           '                _require(region["access"] != "constant", "StoreToConstantRegion")', "                pass",
           V4A + "test_store_permissions",
           "A store into a constant region is not refused as such (it falls through to the read-only refusal)."),
    Defect("v4-word-result-drops-carry", "verify4.py", "carry chain",
           '    return (alg.add if base in ("add", "adc") else alg.sub)(value, alg.word(carry, w), w)',
           "    return value",
           V4S + "test_plain_sums_and_differences_equal_verify2s_low_half_of_the_total",
           "adc and sbb lose their carry in the plain result: it differs from verify2's total when CF is set."),
    Defect("v4-static-load-shift-dropped", "verify4.py", "constant folding",
           '        shifted = word if n & 7 == 0 else alg.lshr(word, alg.k(8 * (n & 7), WORD_BITS), WORD_BITS)',
           '        shifted = word',
           V4S + "test_static_narrow_loads_and_stores_at_each_byte_offset",
           "A static narrow load at a nonzero byte offset reads the word's low bytes: a counterexample."),
    Defect("v4-static-store-mask-unshifted", "verify4.py", "constant folding",
           '    keep = alg.k(~(_mask(8 * size) << shift), WORD_BITS)', '    keep = alg.k(~_mask(8 * size), WORD_BITS)',
           V4S + "test_static_narrow_loads_and_stores_at_each_byte_offset",
           "A static narrow store at a nonzero byte offset clears the low bytes instead of its own: a counterexample."),
    Defect("v4-rotate-complement-misfolded", "verify4.py", "constant folding",
           "    return alg.k(w - n, w) if n is not None else alg.sub(alg.k(w, w), c, w)",
           "    return alg.k(n, w) if n is not None else alg.sub(alg.k(w, w), c, w)",
           V4S + "test_rotates_shifts_and_double_shifts",
           "An immediate rotate shifts back by c instead of w - c: rol by 13 is a counterexample."),
    Defect("v4-specification-rotate-misfolded", "verify4.py", "constant folding",
           "                    c, back = alg.k(b.as_long() % w, w), alg.k(w - b.as_long() % w, w)",
           "                    c, back = alg.k(b.as_long() % w, w), alg.k(b.as_long() % w, w)",
           V4S + "test_rotates_shifts_and_double_shifts",
           "The specification's constant rotate shifts back by c instead of w - c: rol by 13 is a counterexample."),
    Defect("v4-selection-leaves-swapped", "verify4.py", "table selection",
           "        layer = [alg.select(select, layer[j + 1], layer[j]) for j in range(0, len(layer), 2)]",
           "        layer = [alg.select(select, layer[j], layer[j + 1]) for j in range(0, len(layer), 2)]",
           V4M + "test_the_selection_tree_picks_each_word_by_its_low_index_bits",
           "The tree takes the even word on a set index bit: both sides select alike, so only direct indexing and "
           "the lane-select kernel (an ite chain on the specification side) see it.",
           second=V4M + "test_dynamic_bounds_do_not_wrap"),
    Defect("v4-machine-selection-unbounded", "verify4.py", "front-end bound",
           '                _require(selected <= V4_MAX_SELECT_WORDS, "SelectionBoundExceeded")',
           "                pass",
           "test_machine_code_profile4_verifier.Limits.test_machine_selection_at_limit_minus_one_limit_and_plus_one",
           "A kernel whose loads at computed offsets select through more words than the bound is admitted."),
    Defect("v4-specification-selection-unbounded", "profile4.py", "front-end bound",
           '    _require(selection_words(problem, dag) <= V4_MAX_SELECT_WORDS, "SelectionBoundExceeded")',
           "    pass",
           P4B + "test_specification_selection_at_limit_minus_one_limit_and_plus_one",
           "A specification whose lookups select through more words than the bound is admitted."),
    Defect("v4-structural-sharing-dropped", "profile4.py", "canonical form",
           "        if key not in self.ids:", "        if True:",
           P4R + "test_canonical_digest_ignores_let_names_placement_and_sharing",
           "Equal subterms are no longer merged, so a node counts once per use and inlining changes the digest."),
)

# Runs one control inside a specimen and prints one JSON line. A failure counts only when its AssertionError was
# raised in the test module or unittest itself, never in the checker package under test.
HARNESS = r'''
import json, sys, traceback, unittest
from pathlib import Path
specimen, name = Path(sys.argv[1]).resolve(), sys.argv[2]
outcome = {"failures": [], "errors": [], "skipped": [], "run": 0}
class Result(unittest.TestResult):
    def addFailure(self, test, err):
        frames = traceback.extract_tb(err[2])
        inner = frames[-1].filename if frames else ""
        bucket = "errors" if str(specimen / "machine_code") in str(Path(inner).resolve()) else "failures"
        outcome[bucket].append({"test": test.id(), "message": str(err[1])[:600]})
    def addError(self, test, err):
        outcome["errors"].append({"test": test.id() if hasattr(test, "id") else str(test),
                                  "message": (err[0].__name__ + ": " + str(err[1]))[:600]})
    def addSubTest(self, test, subtest, err):
        if err is not None:
            (self.addFailure if issubclass(err[0], test.failureException) else self.addError)(subtest, err)
    def addSkip(self, test, reason):
        outcome["skipped"].append({"test": test.id(), "message": reason[:600]})
loader = unittest.TestLoader()
try:
    suite = loader.loadTestsFromName(name)
except Exception as error:
    outcome["load_error"] = type(error).__name__ + ": " + str(error)[:600]
if loader.errors:
    outcome["load_error"] = str(loader.errors[0])[-600:]
if "load_error" not in outcome:
    result = Result()
    suite.run(result)
    outcome["run"] = result.testsRun
import machine_code, machine_code.session as session
outcome["package"] = str(Path(machine_code.__file__).resolve().parent)
try:
    outcome["identity_sources"] = session.identity()["sources"]
except Exception as error:
    outcome["identity_error"] = type(error).__name__ + ": " + str(error)[:600]
print("ZENO_CONTROL_RESULT " + json.dumps(outcome, sort_keys=True))
'''


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_specimen(directory: Path, defect: Defect | None) -> dict:
    """Copy the checker package, control modules and kernels; apply `defect`. Returns the edit binding."""
    tools = directory / "tools"
    shutil.copytree(ROOT / "tools/machine_code", tools / "machine_code",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for module in TEST_MODULES:
        shutil.copy2(ROOT / "tools" / module, tools / module)
    shutil.copytree(ROOT / "test-data/machine-code", directory / "test-data/machine-code")
    if defect is None:
        return {"edited": None}
    target = tools / "machine_code" / defect.file
    source = target.read_text(encoding="utf-8")
    count = source.count(defect.anchor)
    if count != 1:
        return {"invalid": f"anchor occurs {count} times in {defect.file}"}
    edited = source.replace(defect.anchor, defect.replacement)
    target.write_text(edited, encoding="utf-8")
    try:
        py_compile.compile(str(target), cfile=str(directory / "compile-check.pyc"), doraise=True)
    except py_compile.PyCompileError as error:
        return {"invalid": "edited source does not compile: " + str(error)[:300]}
    return {"edited": defect.file, "edited_sha256": digest(edited.encode()),
            "original_sha256": digest(source.encode())}


def run_control(directory: Path, control: str, mode: tuple[str, ...], timeout: int = TIMEOUT) -> dict:
    """Run one control in a specimen under one interpreter mode; never reuses the caller's modules."""
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("PYTHONPATH", "PYTHONSAFEPATH", "PYTHONOPTIMIZE", "PYTHONDONTWRITEBYTECODE")}
    started = time.monotonic()
    try:
        completed = subprocess.run([sys.executable, *mode, "-c", HARNESS, str(directory / "tools"), control],
                                   cwd=directory / "tools", env=environment, capture_output=True, text=True,
                                   timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"timeout": True, "seconds": round(time.monotonic() - started, 1)}
    lines = [line for line in completed.stdout.splitlines() if line.startswith("ZENO_CONTROL_RESULT ")]
    outcome = json.loads(lines[-1].split(" ", 1)[1]) if lines else {"harness_error": completed.stderr[-600:]}
    outcome["seconds"] = round(time.monotonic() - started, 1)
    return outcome


def classify(outcome: dict, directory: Path, binding: dict) -> tuple[str, str]:
    """The outcome of one control run against one specimen, with its evidence."""
    if "invalid" in binding:
        return "invalid-specimen", binding["invalid"]
    if outcome.get("timeout"):
        return "inconclusive", f"timeout after {outcome['seconds']} s"
    if "harness_error" in outcome or "load_error" in outcome:
        return "invalid-specimen", (outcome.get("load_error") or outcome["harness_error"]).strip()[-300:]
    if Path(outcome.get("package", "")) != (directory / "tools/machine_code").resolve():
        return "invalid-specimen", "the control imported another checker package: " + outcome.get("package", "")
    if "identity_error" in outcome:
        return "invalid-specimen", outcome["identity_error"]
    if binding.get("edited") and outcome["identity_sources"].get(binding["edited"]) != binding["edited_sha256"]:
        return "invalid-specimen", "the specimen identity does not bind the edited source"
    if outcome["run"] == 0:
        return "invalid-specimen", "the control ran no test"
    if outcome["errors"]:
        return "inconclusive", "crash: " + outcome["errors"][0]["message"]
    if outcome["skipped"]:
        return "inconclusive", "skipped: " + outcome["skipped"][0]["message"]
    if outcome["failures"]:
        message = outcome["failures"][0]["message"]
        if any(marker in message.lower() for marker in IDENTITY_MARKERS):
            return "inconclusive", "identity refusal: " + message
        return "detected", message.splitlines()[0][:300] if message else "assertion failed"
    return "survived", f"{outcome['run']} test(s) passed"


def mode_name(mode: tuple[str, ...]) -> str:
    return " ".join(mode)


def campaign(defects: tuple[Defect, ...], modes=MODES, timeout: int = TIMEOUT, positive=POSITIVE) -> dict:
    """Positive controls on an unmodified specimen, then each defect's intended control on its own specimen."""
    report = {"schema": SCHEMA, "authority": "none", "python": sys.version.split()[0],
              "sources": {name: digest((ROOT / "tools/machine_code" / name).read_bytes())
                          for name in ("verify.py", "verify2.py", "verify4.py", "profile4.py")},
              "positive": [], "defects": []}
    with tempfile.TemporaryDirectory(prefix="zeno-machine-controls-") as temporary:
        base = Path(temporary) / "base"
        build_specimen(base, None)
        controls = [(label, name) for label, name in positive]
        controls += [(f"control of {d.name} on the unmodified checker", name)
                     for d in defects for name in (d.control, d.second) if name is not None
                     and name not in {module for _, module in positive}
                     and not any(name.startswith(module + ".") for _, module in positive)]
        seen = set()
        for label, name in controls:
            if name in seen:
                continue
            seen.add(name)
            for mode in modes:
                outcome, evidence = classify(run_control(base, name, mode, timeout), base, {"edited": None})
                passed = outcome == "survived"
                report["positive"].append({"control": name, "label": label, "mode": mode_name(mode),
                                           "status": "pass" if passed else "fail", "evidence": evidence})
        for index, defect in enumerate(defects):
            specimen = Path(temporary) / f"defect-{index:02d}"
            binding = build_specimen(specimen, defect)
            row = {"defect": defect.name, "file": defect.file, "kind": defect.kind, "control": defect.control,
                   "second": defect.second, "why": defect.why, "binding": binding, "outcomes": {},
                   "second_outcomes": {}}
            for key, control in (("outcomes", defect.control), ("second_outcomes", defect.second)):
                for mode in modes if control is not None else ():
                    outcome = {} if "invalid" in binding else run_control(specimen, control, mode, timeout)
                    status, evidence = classify(outcome, specimen, binding)
                    row[key][mode_name(mode)] = {"outcome": status, "evidence": evidence,
                                                 "seconds": outcome.get("seconds")}
            report["defects"].append(row)
            shutil.rmtree(specimen)
    outcomes = [o["outcome"] for row in report["defects"]
                for o in (*row["outcomes"].values(), *row["second_outcomes"].values())]
    if any(p["status"] != "pass" for p in report["positive"]) or "survived" in outcomes:
        report["status"] = "failed"
    elif any(o != "detected" for o in outcomes):
        report["status"] = "inconclusive"
    else:
        report["status"] = "all-detected"
    return report


def table(report: dict) -> str:
    modes = list(report["defects"][0]["outcomes"]) if report["defects"] else []
    lines = ["defect | kind | intended control | " + " | ".join(modes) + " | second control | "
             + " | ".join(modes)]
    for row in report["defects"]:
        second = row["second_outcomes"]
        lines.append(" | ".join([row["defect"], row["kind"], row["control"].rsplit(".", 1)[-1],
                                 *(row["outcomes"][m]["outcome"] for m in modes),
                                 row["second"].rsplit(".", 1)[-1] if row["second"] else "-",
                                 *(second[m]["outcome"] if m in second else "-" for m in modes)]))
    failed = [p for p in report["positive"] if p["status"] != "pass"]
    lines.append(f"positive controls: {len(report['positive']) - len(failed)} of {len(report['positive'])} passed"
                 + "".join(f"\n  FAIL {p['control']} ({p['mode']}): {p['evidence']}" for p in failed))
    lines.append("status: " + report["status"])
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--defect", action="append", choices=[d.name for d in DEFECTS])
    run.add_argument("--out", type=Path)
    commands.add_parser("list")
    args = parser.parse_args(argv)
    if args.command == "list":
        for d in DEFECTS:
            print(f"{d.name}\t{d.file}\t{d.kind}\t{d.control}" + (f"\t{d.second}" if d.second else ""))
        return 0
    selected = tuple(d for d in DEFECTS if not args.defect or d.name in args.defect)
    report = campaign(selected)
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(table(report))
    return {"all-detected": 0, "failed": 1}.get(report["status"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
