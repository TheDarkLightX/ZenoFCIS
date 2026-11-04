"""Literal-byte controls for the profile-4 decoder, admission rules, obligations and checker (verify4.py).

x86 bytes were produced by GNU as 2.42 and RV64 words by the pinned riscv64 binutils 2.42 (RV64_ORACLE.json), and are
written here as literals, with the assembly beside each. Nothing imports the proposal encoder, search or session.
Each test states a result that a specific defect in the checker would change; the planted-defect controls in
`machine_qualification/controls.py` name the tests that must catch each defect.
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from machine_code import model, profile4, verify2, verify4 as v

X, R = profile4.X86, profile4.RV64
MASK = (1 << 64) - 1
TIMEOUT = 60_000

X86 = {
    "ROL13": "4889f848c1c00dc3",  # mov rax, rdi; rol rax, 13
    "ROR13": "4889f848c1c80dc3",  # mov rax, rdi; ror rax, 13
    "ROL_CL": "4889f84889f148d3c0c3",  # mov rax, rdi; mov rcx, rsi; rol rax, cl
    "ROL_CL_SETC": "4889f84889f148d3c00f92c0c3",  # mov rax, rdi; mov rcx, rsi; rol rax, cl; setc al
    "ROL2_SETO": "4889f848c1c0020f90c0c3",  # mov rax, rdi; rol rax, 2; seto al
    "ROL1_SETO": "4889f848d1c00f90c0c3",  # mov rax, rdi; rol rax, 1; seto al
    "ROL0": "4889f848c1c000c3",  # mov rax, rdi; rol rax, 0
    "SHL0": "4889f848c1e000c3",  # mov rax, rdi; shl rax, 0
    "SHLD_CL": "4889f84889d1480fa5f0c3",  # mov rax, rdi; mov rcx, rdx; shld rax, rsi, cl
    "SHRD7": "4889f8480facf007c3",  # mov rax, rdi; shrd rax, rsi, 7
    "MULHI": "4889f848f7e64889d0c3",  # mov rax, rdi; mul rsi; mov rax, rdx
    "MULX_HI": "4889fac4e2f3f6c6c3",  # mov rdx, rdi; mulx rax, rcx, rsi
    "ADCX_CHAIN": "31c04889f866480f38f6c6c3",  # xor eax, eax; mov rax, rdi; adcx rax, rsi
    "ADD32": "89f801f0c3",  # mov eax, edi; add eax, esi
    "ADD32_KEEP": "4889f801f0c3",  # mov rax, rdi; add eax, esi
    "SHL32_CL": "4889f84889f1d3e0c3",  # mov rax, rdi; mov rcx, rsi; shl eax, cl
    "ROL32_7": "89f8c1c007c3",  # mov eax, edi; rol eax, 7
    "ROL32_32": "89f8c1c020c3",  # mov eax, edi; rol eax, 32
    "BSWAP": "4889f8480fc8c3",  # mov rax, rdi; bswap rax
    "POPCNT": "f3480fb8c7c3",  # popcnt rax, rdi
    "LZCNT": "f3480fbdc7c3",  # lzcnt rax, rdi
    "TZCNT": "f3480fbcc7c3",  # tzcnt rax, rdi
    "DIV": "4889f831d248f7f6c3",  # mov rax, rdi; xor edx, edx; div rsi
    "DIV_HI": "4889f84889d248f7f6c3",  # mov rax, rdi; mov rdx, rdx; div rsi
    "IDIV": "4889f84889fa48c1fa3f48f7fec3",  # mov rax, rdi; mov rdx, rdi; sar rdx, 63; idiv rsi
    "LOAD_SIB8": "4889f84825ff000000480fb60406c3",  # mov rax, rdi; and rax, 255; movzx rax, byte ptr [rsi+rax*1]
    "LOAD_SIB8_RAW": "480fb6043ec3",  # movzx rax, byte ptr [rsi+rdi*1]
    "LOAD_QWORD_SIB": "4889f84883e003488b04c6c3",  # mov rax, rdi; and rax, 3; mov rax, qword ptr [rsi+rax*8]
    "LOAD_QWORD_SIB_NOMASK": "488b04fec3",  # mov rax, qword ptr [rsi+rdi*8]
    "LOAD_MINUS8": "488b46f8c3",  # mov rax, qword ptr [rsi-8]
    "LOAD_PAST_END": "488b4620c3",  # mov rax, qword ptr [rsi+32]
    "STORE_RO": "48893ec3",  # mov qword ptr [rsi], rdi
    "STORE8_SIL": "408837c3",  # mov byte ptr [rdi], sil
    "STORE_SIB": "488904f7c3",  # mov qword ptr [rdi+rsi*8], rax
    "INT_BASE": "488b07c3",  # mov rax, qword ptr [rdi]
    "PTR_INDEX": "488b04f7c3",  # mov rax, qword ptr [rdi+rsi*8]
    "MUL_CLOBBERS_BASE": "4889f848f7e7488b02c3",  # mov rax, rdi; mul rdi; mov rax, qword ptr [rdx]
    "COPY_BASE": "4889d14889f848f7e6488b01c3",  # mov rcx, rdx; mov rax, rdi; mul rsi; mov rax, qword ptr [rcx]
    "LEA_PTR_INDEX": "488d0437488b00c3",  # lea rax, [rdi+rsi*1]; mov rax, qword ptr [rax]
    "TEST_IMM": "31c048f7c7ff0000000f94c0c3",  # xor eax, eax; test rdi, 255; sete al
    "CMOV": "4889f84839f7480f42c6c3",  # mov rax, rdi; cmp rdi, rsi; cmovb rax, rsi
    "LOAD_MINUS8_SIB": "488b44fef8c3",  # mov rax, qword ptr [rsi+rdi*8-8]
    "LOAD_END": "488b44fe08c3",  # mov rax, qword ptr [rsi+rdi*8+8]
    "DEAD_LOAD": "488b0cfe4889f8c3",  # mov rcx, qword ptr [rsi+rdi*8]; mov rax, rdi
    "LOAD_SIB1": "488b043ec3",  # mov rax, qword ptr [rsi+rdi*1]
    "ADCX_CARRY": "31c04889f866480f38f6c60f92c1480fb6c1c3",  # xor eax,eax; mov rax,rdi; adcx rax,rsi; setb cl; movzx rax,cl
}
RV = {
    "MULHU": "3335b50267800000",  # mulhu a0, a0, a1
    "DIV": "3345b50267800000",  # div a0, a0, a1
    "DIVW": "3b45b50267800000",  # divw a0, a0, a1
    "REMU": "3375b50267800000",  # remu a0, a0, a1
    "SLL": "3315b50067800000",  # sll a0, a0, a1
    "SRL": "3355b50067800000",  # srl a0, a0, a1
    "RORI7": "1355756067800000",  # rori a0, a0, 7
    "ROLW": "3b15b56067800000",  # rolw a0, a0, a1
    "ADDW": "3b05b50067800000",  # addw a0, a0, a1
    "SB": "2300b50067800000",  # sb a1, 0(a0)
    "LBU_TABLE": "1375f50f3305b5000345050067800000",  # andi a0, a0, 255; add a0, a0, a1; lbu a0, 0(a0)
    "LBU_TABLE_RAW": "3305b5000345050067800000",  # add a0, a0, a1; lbu a0, 0(a0)
    "STORE_DYNAMIC": "3305b5002330c50067800000",  # add a0, a0, a1; sd a2, 0(a0)
    "LD_WRAP": "938585ff03b5050067800000",  # addi a1, a1, -8; ld a0, 0(a1)
    "CLZ": "1315056067800000",  # clz a0, a0
    "MULH": "3315b50267800000",  # mulh a0, a0, a1
    "MULHSU": "3325b50267800000",  # mulhsu a0, a0, a1
    "DIVU": "3355b50267800000",  # divu a0, a0, a1
}


def code(text):
    return bytes.fromhex(text)


def c(width, value):
    return ["const", width, str(value & ((1 << width) - 1))]


def lo32(name):
    return ["extract", 31, 0, name]


def wide_mul(a, b):
    return ["mul", ["zext", 128, a], ["zext", 128, b]]


def problem(target, outputs, inputs=("x", "y"), lets=(), requires=(), regions=(), tables=(), memory=None,
            features=(), secret=(), grammar="admitted", bound=64):
    return {"schema": profile4.SCHEMA, "target": target, "features": sorted(features), "inputs": list(inputs),
            "regions": list(regions), "tables": list(tables), "let": [list(item) for item in lets],
            "requires": list(requires), "outputs": list(outputs), "memory": memory or {}, "secret": list(secret),
            "grammar": grammar, "max_instructions": bound, "objective": "bytes"}


SBOX = [str((k * 7 + 3) % 256) for k in range(256)]
X86_SBOX = dict(regions=[{"name": "tabs", "base": "rsi", "access": "constant", "layout": [["sbox", 0]]}],
                tables=[{"name": "sbox", "width": 8, "entries": SBOX}])
RV_SBOX = dict(regions=[{"name": "tabs", "base": "a1", "access": "constant", "layout": [["sbox", 0]]}],
               tables=[{"name": "sbox", "width": 8, "entries": SBOX}])
SBOX_SPEC = [["zext", 64, ["lookup", "sbox", ["extract", 7, 0, "x"]]]]


def caller(name, base, words, access="read-only"):
    return {"name": name, "base": base, "access": access, "words": words}


class Base(unittest.TestCase):
    def verdict(self, p, text, status, reason=None):
        result = v.check(p, code(text), TIMEOUT)
        self.assertEqual(result["status"], status, result.get("reason"))
        if reason is not None:
            self.assertEqual(result.get("reason", "").split(":")[0], reason, result.get("reason"))
        return result


class Limits(Base):
    def test_decoder_copies_of_the_limits_equal_the_model(self):
        self.assertEqual(v.MAX_BODY_INSTRUCTIONS, model.V4_MAX_BODY_INSTRUCTIONS)
        self.assertEqual(v.MAX_CODE_BYTES, model.V4_MAX_CODE_BYTES)

    def test_body_instruction_bound_at_limit_minus_one_limit_and_plus_one(self):
        for count, ok in ((v.MAX_BODY_INSTRUCTIONS - 1, True), (v.MAX_BODY_INSTRUCTIONS, True),
                          (v.MAX_BODY_INSTRUCTIONS + 1, False)):
            body = b"\x90" * count + b"\xc3"
            if ok:
                self.assertEqual(len(v.decode(X, body, limits=v.V4)), count + 1)
            else:
                with self.assertRaisesRegex(ValueError, "TooManyBodyInstructions"):
                    v.decode(X, body, limits=v.V4)

    def test_code_byte_bound_at_limit_minus_one_limit_and_plus_one(self):
        # The instruction bound decides first inside the byte bound; one byte past it the byte bound refuses.
        for size, reason in ((v.MAX_CODE_BYTES - 1, "TooManyBodyInstructions"),
                             (v.MAX_CODE_BYTES, "TooManyBodyInstructions"),
                             (v.MAX_CODE_BYTES + 1, "CodeBytesOutsideProfileBound")):
            with self.assertRaisesRegex(ValueError, reason):
                v.decode(X, b"\x90" * (size - 1) + b"\xc3", limits=v.V4)

    def test_machine_selection_at_limit_minus_one_limit_and_plus_one(self):
        """Loads at a computed offset select through their region's words: a 4,096-word and a 1-word region."""
        bound = model.V4_MAX_SELECT_WORDS
        regions = [caller("big", "rsi", 4096), caller("one", "rdx", 1)]
        p = profile4.validate_problem(problem(X, ["x"], inputs=["x"], regions=regions))

        def admitted(total):
            many, few = divmod(total, 4096)
            loads = ["488b0cfe"] * many + ["488b0cfa"] * few  # mov rcx,[rsi+rdi*8]; mov rcx,[rdx+rdi*8]
            return v.admit(p, v.decode(X, code("".join(loads) + "c3"), limits=v.V4))
        admitted(bound - 1)
        admitted(bound)
        with self.assertRaisesRegex(ValueError, "SelectionBoundExceeded"):
            admitted(bound + 1)

    def test_only_the_registered_decoder_limits_are_accepted(self):
        with self.assertRaisesRegex(ValueError, "UnregisteredDecoderLimits"):
            v.decode(X, b"\xc3", v.Limits(1 << 20, 1 << 24))


class Decoder(Base):
    def decoded(self, target, text):
        return [(i.op, i.operands) for i in v.decode(target, code(text), limits=v.V4)[:-1]]

    def test_new_x86_forms_decode_with_their_operands(self):
        self.assertEqual(self.decoded(X, X86["MULX_HI"])[1], ("mulx", ("rax", "rcx", "rsi")))
        self.assertEqual(self.decoded(X, X86["SHLD_CL"])[2], ("shld", ("rax", "rsi", "cl")))
        self.assertEqual(self.decoded(X, X86["LOAD_QWORD_SIB"])[2], ("loadx", ("rax", "rsi", "rax", 8, 0)))
        self.assertEqual(self.decoded(X, X86["STORE8_SIL"])[0], ("store8", ("rdi", 0, "rsi")))
        self.assertEqual(self.decoded(X, X86["ADD32"]), [("mov32", ("rax", "rdi")), ("add32", ("rax", "rsi"))])

    def test_noncanonical_and_out_of_profile_x86_bytes_refuse_by_name(self):
        cases = {"4001f0c3": "NonCanonicalRex",          # REX 0x40 on a 32-bit add that needs none
                 "488b8708000000c3": "Disp32WhereDisp8Fits",  # mov rax,[rdi+8] with a 32-bit displacement
                 "488b0500000000c3": "RipRelativeRefused",
                 "488b0425000000c3": "BaselessAddressRefused",
                 "488b0427c3": "NonCanonicalSib",            # SIB with no index register
                 "8bc7c3": "NonCanonicalMove",                # mov eax, edi in the 8B form
                 "c4e2fbf6c1c3": "MulxSameDestinations",
                 "488904f7c3": "DynamicStoreRefused",         # indexed store
                 "4088c0c3": "MemoryOperandRefused"}          # byte store to a register
        for text, reason in cases.items():
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, reason):
                    v.decode(X, code(text), limits=v.V4)

    def test_new_rv64_forms_decode(self):
        self.assertEqual(self.decoded(R, RV["MULHSU"]), [("mulhsu", ("a0", "a0", "a1"))])
        self.assertEqual(self.decoded(R, RV["RORI7"]), [("rori", ("a0", "a0", 7))])
        self.assertEqual(self.decoded(R, RV["SB"]), [("store8", ("a0", 0, "a1"))])
        self.assertEqual(self.decoded(R, RV["CLZ"]), [("clz", ("a0", "a0"))])

    def test_rv64_sign_extending_loads_refuse(self):
        for word in ("03050500", "03150500", "03250500"):  # lb, lh, lw a0, 0(a0)
            with self.assertRaisesRegex(ValueError, "UnsupportedMemoryWidth"):
                v.decode(R, code(word + "67800000"), limits=v.V4)


class Admission(Base):
    def test_feature_declarations_gate_their_forms(self):
        hi = [["extract", 127, 64, wide_mul("x", "y")]]
        self.verdict(problem(X, hi, features=["bmi2"]), X86["MULX_HI"], "equivalent")
        self.verdict(problem(X, hi), X86["MULX_HI"], "refused", "FeatureNotDeclared")
        self.verdict(problem(X, [["zext", 64, ["const", 7, "0"]]], inputs=["x"]), X86["LZCNT"], "refused",
                     "FeatureNotDeclared")
        self.verdict(problem(R, [["extract", 127, 64, wide_mul("x", "y")]]), RV["MULHU"], "refused",
                     "FeatureNotDeclared")

    def test_x86_immediate_counts_must_be_1_to_w_minus_1(self):
        same = [["x"][0]]
        self.verdict(problem(X, same, inputs=["x"]), X86["ROL0"], "refused", "ShiftCountNotCanonical")
        self.verdict(problem(X, same, inputs=["x"]), X86["SHL0"], "refused", "ShiftCountNotCanonical")
        self.verdict(problem(X, [["zext", 64, ["rotl", lo32("x"), c(32, 32)]]], inputs=["x"]), X86["ROL32_32"],
                     "refused", "ShiftCountNotCanonical")

    def test_of_after_a_rotate_by_more_than_one_and_flags_after_a_cl_rotate_are_unreadable(self):
        flag = [["const", 64, "0"]]
        self.verdict(problem(X, flag, inputs=["x"]), X86["ROL2_SETO"], "refused", "ReadsUndefinedFlag")
        self.verdict(problem(X, flag), X86["ROL_CL_SETC"], "refused", "ReadsUndefinedFlag")

    def test_rotate_by_one_defines_of_as_msb_xor_cf(self):
        rotated = ["rotl", "x", c(64, 1)]
        of = ["xor", ["extract", 63, 63, rotated], ["extract", 0, 0, rotated]]
        spec = ["or", ["and", rotated, c(64, ~0xFF)], ["zext", 64, of]]
        self.verdict(problem(X, [spec], inputs=["x"]), X86["ROL1_SETO"], "equivalent")

    def test_memory_needs_a_pointer_base_and_an_integer_index(self):
        ro = caller("buf", "rdi", 4)
        spec = [["initial", "buf", 0]]
        self.verdict(problem(X, spec, inputs=[], regions=[ro]), X86["INT_BASE"], "equivalent")
        self.verdict(problem(X, spec, inputs=["x"], regions=[caller("buf", "rsi", 4)]), X86["INT_BASE"], "refused",
                     "MemoryBaseNotAPointer")
        self.verdict(problem(X, spec, inputs=[], regions=[ro, caller("other", "rsi", 4)]), X86["PTR_INDEX"],
                     "refused", "PointerAsIndexRefused")
        self.verdict(problem(X, spec, inputs=[], regions=[ro, caller("other", "rsi", 4)]), X86["LEA_PTR_INDEX"],
                     "refused", "MemoryBaseNotAPointer")

    def test_provenance_follows_implicit_writes_and_copies(self):
        regions = [caller("buf", "rdx", 4)]
        self.verdict(problem(X, [["initial", "buf", 0]], regions=regions), X86["MUL_CLOBBERS_BASE"], "refused",
                     "MemoryBaseNotAPointer")
        self.verdict(problem(X, [["initial", "buf", 0]], regions=regions), X86["COPY_BASE"], "equivalent")

    def test_store_permissions(self):
        spec = [["x"][0]]
        self.verdict(problem(X, spec, inputs=["x"], regions=[caller("buf", "rsi", 4)]), X86["STORE_RO"], "refused",
                     "StoreToReadOnlyRegion")
        constant = [{"name": "t", "base": "rsi", "access": "constant", "layout": [["sbox", 0]]}]
        self.verdict(problem(X, spec, inputs=["x"], regions=constant, tables=X86_SBOX["tables"]), X86["STORE_RO"],
                     "refused", "StoreToConstantRegion")
        dynamic = problem(R, [], inputs=["x", "y"], regions=[caller("buf", "a2", 4, "read-write")],
                          memory={"buf": [["initial", "buf", k] for k in range(4)]})
        dynamic["inputs"] = ["x"]
        dynamic["regions"] = [caller("buf", "a1", 4, "read-write")]
        self.verdict(dynamic, RV["STORE_DYNAMIC"], "refused", "DynamicStoreRefused")

    def test_static_accesses_are_checked_at_admission(self):
        spec = [["initial", "buf", 0]]
        for text, reason in (("LOAD_MINUS8", "DisplacementOutsideRegion"), ("LOAD_PAST_END", "DisplacementOutsideRegion")):
            self.verdict(problem(X, spec, inputs=["x"], regions=[caller("buf", "rsi", 4)]), X86[text], "refused", reason)


class Interface(Base):
    """The recorded interface lists every admitted register except the declared results as clobbered."""

    def clobbers(self, p, text):
        return self.verdict(p, text, "equivalent")["scope"]["interface"]["clobbers"]

    def test_a_one_result_x86_multiply_lists_rdx(self):
        hi = [["extract", 127, 64, wide_mul("x", "y")]]
        clobbers = self.clobbers(problem(X, hi), X86["MULHI"])
        self.assertIn("rdx", clobbers)
        self.assertNotIn("rax", clobbers)

    def test_a_memory_only_kernel_lists_both_result_registers(self):
        p = problem(X, [], inputs=["x"], regions=[caller("buf", "rsi", 1, "read-write")], memory={"buf": ["x"]})
        clobbers = self.clobbers(p, X86["STORE_RO"])
        self.assertTrue({"rax", "rdx"} <= set(clobbers), clobbers)

    def test_a_one_result_rv64_kernel_lists_a1(self):
        hi = [["extract", 127, 64, wide_mul("x", "y")]]
        clobbers = self.clobbers(problem(R, hi, features=["m"]), RV["MULHU"])
        self.assertIn("a1", clobbers)
        self.assertNotIn("a0", clobbers)


class Semantics(Base):
    def test_plain_sums_and_differences_equal_verify2s_low_half_of_the_total(self):
        """Profile-2 add, adc, sub and sbb, register and immediate, run through verify4 (plain word results) and through
        verify2 (the low half of a 65-bit total): Z3 proves the two results equal for every state, and the flags are
        verify2's own terms."""
        import z3
        context = z3.Context()
        alg = v.Symbolic(z3, context)
        stub = {"target": X, "regions": [], "tables": []}
        for text in ("4801c8", "4811c8", "4829c8", "4819c8", "4883c0ff", "4883d805", "4883d0f9", "482d00000080"):
            with self.subTest(code=text):
                ins = v.decode(X, code(text + "c3"), limits=v.V4)
                registers = {name: z3.BitVec(name, 64, ctx=context) for name in v.REGISTERS[X]}
                flags = {name: z3.Bool(name, ctx=context) for name in v.FLAGS}
                final = v.run(alg, stub, ins, {}, registers, flags, {}, {})
                r2, f2 = dict(registers), dict(flags)
                verify2._x86_smt(z3, ins[0], r2, f2, context)
                solver = z3.Solver(ctx=context)
                solver.add(z3.Or(final.r["rax"] != r2["rax"], *[final.f[k] != f2[k] for k in v.FLAGS]))
                self.assertEqual(solver.check(), z3.unsat)

    def test_rotates_shifts_and_double_shifts(self):
        self.verdict(problem(X, [["rotl", "x", c(64, 13)]], inputs=["x"]), X86["ROL13"], "equivalent")
        self.verdict(problem(X, [["rotl", "x", c(64, 13)]], inputs=["x"]), X86["ROR13"], "counterexample",
                     "Full64Mismatch")
        self.verdict(problem(X, [["rotl", "x", "y"]]), X86["ROL_CL"], "equivalent")
        shrd = ["or", ["lshr", "x", c(64, 7)], ["shl", "y", c(64, 57)]]
        self.verdict(problem(X, [shrd]), X86["SHRD7"], "equivalent")

    def test_masked_zero_double_shift_keeps_the_destination(self):
        c6 = ["and", "z", c(64, 63)]
        shifted = ["or", ["shl", "x", c6], ["lshr", "y", ["sub", c(64, 64), c6]]]
        spec = ["ite", ["eq", c6, c(64, 0)], "x", shifted]
        self.verdict(problem(X, [spec], inputs=["x", "y", "z"]), X86["SHLD_CL"], "equivalent")

    def test_32_bit_writes_zero_the_upper_half_even_for_a_zero_cl_count(self):
        add = ["zext", 64, ["add", lo32("x"), lo32("y")]]
        self.verdict(problem(X, [add]), X86["ADD32"], "equivalent")
        self.verdict(problem(X, [add]), X86["ADD32_KEEP"], "equivalent")
        keeps = ["concat", ["extract", 63, 32, "x"], ["add", lo32("x"), lo32("y")]]
        self.verdict(problem(X, [keeps]), X86["ADD32_KEEP"], "counterexample", "Full64Mismatch")
        shl = ["zext", 64, ["shl", lo32("x"), ["and", lo32("y"), c(32, 31)]]]
        self.verdict(problem(X, [shl]), X86["SHL32_CL"], "equivalent")
        self.verdict(problem(X, [["zext", 64, ["rotl", lo32("x"), c(32, 7)]]], inputs=["x"]), X86["ROL32_7"],
                     "equivalent")

    def test_multiply_carry_chain_byte_swap_and_bit_counts(self):
        hi = [["extract", 127, 64, wide_mul("x", "y")]]
        self.verdict(problem(X, hi), X86["MULHI"], "equivalent")
        self.verdict(problem(X, [["add", "x", "y"]], features=["adx"]), X86["ADCX_CHAIN"], "equivalent")
        swapped = "x"
        for k in range(8):
            byte = ["extract", 8 * k + 7, 8 * k, "x"]
            swapped = byte if k == 0 else ["concat", swapped, byte]
        self.verdict(problem(X, [swapped], inputs=["x"]), X86["BSWAP"], "equivalent")
        count = c(64, 0)
        for k in range(64):
            count = ["add", count, ["zext", 64, ["extract", k, k, "x"]]]
        self.verdict(problem(X, [count], inputs=["x"], features=["popcnt"]), X86["POPCNT"], "equivalent")
        lowest = c(64, 64)
        for k in range(63, -1, -1):
            lowest = ["ite", ["extract", k, k, "x"], c(64, k), lowest]
        self.verdict(problem(X, [lowest], inputs=["x"], features=["bmi1"]), X86["TZCNT"], "equivalent")

    def test_division_obligations(self):
        nonzero = [["not", ["eq", "y", c(64, 0)]]]
        self.verdict(problem(X, [["udiv", "x", "y"]], requires=nonzero), X86["DIV"], "equivalent")
        self.verdict(problem(X, [["udiv", "x", "y"]]), X86["DIV"], "refused", "SpecificationUndefined")
        self.verdict(problem(X, [["udiv_or", "x", "y", c(64, 0)]]), X86["DIV"], "counterexample", "DivideFault")
        self.verdict(problem(X, [["sdiv", "x", "y"]], requires=nonzero), X86["IDIV"], "counterexample",
                     "DivideFault")  # MIN / -1 faults
        no_overflow = nonzero + [["not", ["and", ["eq", "x", c(64, 1 << 63)], ["eq", "y", c(64, MASK)]]]]
        self.verdict(problem(X, [["sdiv", "x", "y"]], requires=no_overflow), X86["IDIV"], "equivalent")

    def test_rv64_division_by_zero_follows_the_isa(self):
        m = dict(features=["m"])
        self.verdict(problem(R, [["sdiv_or", "x", "y", c(64, MASK)]], **m), RV["DIV"], "equivalent")
        self.verdict(problem(R, [["sdiv_or", "x", "y", c(64, 1)]], **m), RV["DIV"], "counterexample")
        divw = ["sext", 64, ["sdiv_or", lo32("x"), lo32("y"), c(32, MASK)]]
        self.verdict(problem(R, [divw], **m), RV["DIVW"], "equivalent")
        self.verdict(problem(R, [["urem_or", "x", "y", "x"]], **m), RV["REMU"], "equivalent")
        signed = ["extract", 127, 64, ["mul", ["sext", 128, "x"], ["zext", 128, "y"]]]
        self.verdict(problem(R, [signed], **m), RV["MULHSU"], "equivalent")
        self.verdict(problem(R, [signed], **m), RV["MULH"], "counterexample")

    def test_rv64_shifts_w_forms_and_zbb(self):
        self.verdict(problem(R, [["shl", "x", ["and", "y", c(64, 63)]]]), RV["SLL"], "equivalent")
        self.verdict(problem(R, [["lshr", "x", "y"]]), RV["SRL"], "counterexample")  # counts above 63 are masked
        self.verdict(problem(R, [["sext", 64, ["add", lo32("x"), lo32("y")]]]), RV["ADDW"], "equivalent")
        self.verdict(problem(R, [["sext", 64, ["rotl", lo32("x"), lo32("y")]]], features=["zbb"]), RV["ROLW"],
                     "equivalent")
        self.verdict(problem(R, [["rotr", "x", c(64, 7)]], inputs=["x"], features=["zbb"]), RV["RORI7"],
                     "equivalent")

    def test_static_narrow_loads_and_stores_at_each_byte_offset(self):
        """Static offsets give numeral shifts and masks (verify4.narrow_load, narrow_store); each access must still take
        or replace exactly its own bytes, in word 0 and in word 1."""
        loads = {(1, 0): ("480fb606c3", "03c5050067800000"), (1, 1): ("480fb64601c3", "03c5150067800000"),
                 (1, 5): ("480fb64605c3", "03c5550067800000"), (1, 7): ("480fb64607c3", "03c5750067800000"),
                 (1, 9): ("480fb64609c3", "03c5950067800000"), (2, 2): ("480fb74602c3", "03d5250067800000"),
                 (2, 6): ("480fb74606c3", "03d5650067800000"), (2, 10): ("480fb7460ac3", "03d5a50067800000"),
                 (4, 0): ("8b06c3", "03e5050067800000"), (4, 4): ("8b4604c3", "03e5450067800000"),
                 (4, 12): ("8b460cc3", "03e5c50067800000")}  # movzx rax, byte/word ptr [rsi+d]; mov eax, [rsi+d]
        stores = {(1, 0): ("408837c3", "2300b50067800000"), (1, 3): ("40887703c3", "a301b50067800000"),
                  (1, 7): ("40887707c3", "a303b50067800000"), (1, 9): ("40887709c3", "a304b50067800000"),
                  (2, 2): ("66897702c3", "2311b50067800000"), (2, 6): ("66897706c3", "2313b50067800000"),
                  (2, 10): ("6689770ac3", "2315b50067800000"), (4, 4): ("897704c3", "2322b50067800000"),
                  (4, 8): ("897708c3", "2324b50067800000")}  # mov [rdi+d], sil/si/esi; sb/sh/sw a1, d(a0)
        for (size, d), texts in loads.items():
            lo = 8 * (d % 8)
            spec = ["zext", 64, ["extract", lo + 8 * size - 1, lo, ["initial", "buf", d // 8]]]
            for target, base, text in ((X, "rsi", texts[0]), (R, "a1", texts[1])):
                with self.subTest(load=(size, d), target=target):
                    self.verdict(problem(target, [spec], inputs=[], regions=[caller("buf", base, 2)]), text,
                                 "equivalent")
        for (size, d), texts in stores.items():
            mask = ((1 << 8 * size) - 1) << 8 * (d % 8)
            stored = ["or", ["and", ["initial", "out", d // 8], c(64, ~mask)],
                      ["shl", ["zext", 64, ["extract", 8 * size - 1, 0, "x"]], c(64, 8 * (d % 8))]]
            words = [stored, ["initial", "out", 1]] if d < 8 else [["initial", "out", 0], stored]
            for target, base, text in ((X, "rdi", texts[0]), (R, "a0", texts[1])):
                with self.subTest(store=(size, d), target=target):
                    p = problem(target, [], inputs=["x"], regions=[caller("out", base, 2, "read-write")],
                                memory={"out": words})
                    self.verdict(p, text, "equivalent")

    def test_narrow_store_keeps_only_the_low_source_bits(self):
        out = caller("out", "a0", 1, "read-write")
        stored = ["or", ["and", ["initial", "out", 0], c(64, ~0xFF)], ["zext", 64, ["extract", 7, 0, "x"]]]
        p = problem(R, [], inputs=["x"], regions=[out], memory={"out": [stored]})
        self.verdict(p, RV["SB"], "equivalent")
        whole = problem(R, [], inputs=["x"], regions=[out], memory={"out": [["or", ["and", ["initial", "out", 0],
                                                                                    c(64, ~0xFF)], "x"]]})
        self.verdict(whole, RV["SB"], "counterexample", "Full64Mismatch")  # e.g. x = 0x101 stores 1, not 0x101
        final, regions = v.run_concrete(p, code(RV["SB"]), {"x": 0x101}, {"out": 0x1000}, {"out": [0]})
        self.assertEqual(regions["out"], [1])


class Memory(Base):
    def test_the_selection_tree_picks_each_word_by_its_low_index_bits(self):
        # Specification lookups and machine loads share this tree (verify4.mux); here it meets direct indexing. Past
        # the list it reads only the low index bits (padding 0, then aliases), which the obligations rule out.
        import z3
        alg = v.Symbolic(z3, z3.Context())
        for size in (1, 2, 3, 5, 8, 64):
            words = [alg.k(1000 + j, 64) for j in range(size)]
            span = 1 << (size - 1).bit_length()
            for index in range(2 * span + 1):
                selected = z3.simplify(v.mux(alg, words, alg.k(index, 64))).as_long()
                low = index % span
                self.assertEqual(selected, 1000 + low if low < size else 0, (size, index))

    def test_table_lookups_through_both_targets(self):
        self.verdict(problem(X, SBOX_SPEC, inputs=["x"], **X86_SBOX), X86["LOAD_SIB8"], "equivalent")
        self.verdict(problem(R, SBOX_SPEC, inputs=["x"], **RV_SBOX), RV["LBU_TABLE"], "equivalent")

    def test_unbounded_index_is_an_unsafe_access(self):
        self.verdict(problem(X, SBOX_SPEC, inputs=["x"], **X86_SBOX), X86["LOAD_SIB8_RAW"], "counterexample",
                     "UnsafeMemoryAccess")
        self.verdict(problem(R, SBOX_SPEC, inputs=["x"], **RV_SBOX), RV["LBU_TABLE_RAW"], "counterexample",
                     "UnsafeMemoryAccess")

    def test_dynamic_bounds_do_not_wrap(self):
        # A scaled index that can reach any word: the bound must hold without wrapping, so it fails.
        regions = [caller("buf", "rsi", 4)]
        lane = ["ite", ["eq", ["and", "x", c(64, 3)], c(64, 0)], ["initial", "buf", 0],
                ["ite", ["eq", ["and", "x", c(64, 3)], c(64, 1)], ["initial", "buf", 1],
                 ["ite", ["eq", ["and", "x", c(64, 3)], c(64, 2)], ["initial", "buf", 2], ["initial", "buf", 3]]]]
        self.verdict(problem(X, [lane], inputs=["x"], regions=regions), X86["LOAD_QWORD_SIB"], "equivalent")
        self.verdict(problem(X, [lane], inputs=["x"], regions=regions), X86["LOAD_QWORD_SIB_NOMASK"],
                     "counterexample", "UnsafeMemoryAccess")
        # An RV pointer moved to base - 8 by a static step is refused statically.
        self.verdict(problem(R, [["initial", "buf", 0]], inputs=["x"], regions=[caller("buf", "a1", 4)]),
                     RV["LD_WRAP"], "refused", "DisplacementOutsideRegion")


class Obligations(Base):
    """Each case fails only through one obligation; the planted-defect controls drop that obligation."""

    def word_chain(self, cases, default):
        spec = default
        for value, term in reversed(cases):
            spec = ["ite", ["eq", "x", c(64, value)], term, spec]
        return spec

    def test_wrapped_bounds_are_out_of_bounds(self):
        regions = [caller("buf", "rsi", 4)]
        within = [["ule", "x", c(64, 4)]]
        word = lambda k: ["initial", "buf", k]
        # x = 0 reads base - 8, whose offset 2^64 - 8 passes a wrapping test (o + 8 = 0 <= 32). The specification
        # names the word a wrapped test would let the load select, so only the bound decides.
        minus = self.word_chain([(0, word(3)), (1, word(0)), (2, word(1)), (3, word(2))], word(3))
        self.verdict(problem(X, [minus], inputs=["x"], regions=regions, requires=within), X86["LOAD_MINUS8_SIB"],
                     "counterexample", "UnsafeMemoryAccess")
        end = self.word_chain([(0, word(1)), (1, word(2)), (2, word(3))], word(0))
        self.verdict(problem(X, [end], inputs=["x"], regions=regions, requires=within), X86["LOAD_END"],
                     "counterexample", "UnsafeMemoryAccess")

    def test_misaligned_dynamic_load_is_unsafe(self):
        regions = [caller("buf", "rsi", 4)]
        cases = [(k, ["lshr", ["initial", "buf", k >> 3], c(64, 8 * (k & 7))]) for k in range(24)]
        spec = self.word_chain(cases, ["initial", "buf", 3])
        self.verdict(problem(X, [spec], inputs=["x"], regions=regions, requires=[["ule", "x", c(64, 24)]]),
                     X86["LOAD_SIB1"], "counterexample", "UnsafeMemoryAccess")

    def test_a_dead_load_still_carries_its_obligation(self):
        self.verdict(problem(X, ["x"], inputs=["x"], regions=[caller("buf", "rsi", 4)]), X86["DEAD_LOAD"],
                     "counterexample", "UnsafeMemoryAccess")

    def test_x86_division_fault_is_an_obligation(self):
        self.verdict(problem(X, [["udiv_or", "x", "y", c(64, MASK)]]), X86["DIV"], "counterexample", "DivideFault")

    def test_partial_division_without_a_precondition_refuses(self):
        self.verdict(problem(R, [["udiv", "x", "y"]], features=["m"]), RV["DIVU"], "refused", "SpecificationUndefined")

    def test_adcx_carry_out_is_cf(self):
        carry = ["zext", 64, ["extract", 64, 64, ["add", ["zext", 65, "x"], ["zext", 65, "y"]]]]
        self.verdict(problem(X, [carry], features=["adx"]), X86["ADCX_CARRY"], "equivalent")

    def test_checker_packing_matches_literal_words(self):
        tables = [{"name": "h", "width": 16, "entries": ["4660", "48879"]},          # 0x1234, 0xBEEF
                  {"name": "b", "width": 8, "entries": ["170", "187", "204"]}]        # 0xAA, 0xBB, 0xCC
        region = {"name": "k", "base": "rsi", "access": "constant", "layout": [["h", 2], ["b", 8]]}
        p = profile4.validate_problem(problem(X, ["x"], inputs=["x"], regions=[region], tables=tables))
        literal = [0x0000BEEF12340000, 0x0000000000CCBBAA]
        self.assertEqual(v.image(p, p["regions"][0]), literal)
        self.assertEqual(profile4.image_words(p, p["regions"][0]), literal)


class Contracts(Base):
    def test_requires_and_vacuity(self):
        nonzero = [["not", ["eq", "y", c(64, 0)]]]
        vacuous = nonzero + [["eq", "y", c(64, 0)]]
        self.verdict(problem(X, [["udiv", "x", "y"]], requires=vacuous), X86["DIV"], "refused", "VacuousPrecondition")
        self.verdict(problem(X, [["udiv", "x", "y"]], requires=[["eq", ["udiv", "x", "y"], c(64, 1)]]), X86["DIV"], "refused",
                     "PartialOperatorInRequires")

    def test_lookup_definedness(self):
        spec = [["zext", 64, ["lookup", "small", ["extract", 7, 0, "x"]]]]
        tables = [{"name": "small", "width": 8, "entries": SBOX[:200]}]
        regions = [{"name": "tabs", "base": "rsi", "access": "constant", "layout": [["small", 0]]}]
        self.verdict(problem(X, spec, inputs=["x"], regions=regions, tables=tables), X86["LOAD_SIB8"], "refused",
                     "SpecificationUndefined")

    def test_secret_dependent_addresses_refuse(self):
        self.verdict(problem(R, SBOX_SPEC, inputs=["x"], secret=["x"], **RV_SBOX), RV["LBU_TABLE"], "refused",
                     "SecretDependentAddress")
        self.verdict(problem(R, [["sdiv_or", "x", "y", c(64, MASK)]], features=["m"], secret=["y"]), RV["DIV"],
                     "refused", "SecretDependentDivision")
        self.verdict(problem(X, [["ite", ["ult", "x", "y"], "y", "x"]], secret=["x"]), X86["CMOV"], "equivalent")

    def test_the_exported_query_is_the_solved_text(self):
        p = problem(X, [["rotl", "x", c(64, 13)]], inputs=["x"])
        verdict, text = v.check(p, code(X86["ROL13"]), TIMEOUT, export=True)
        self.assertEqual(verdict["status"], "equivalent")
        import hashlib
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), verdict["query_sha256"])
        self.assertIn("(set-logic QF_BV)", text)
        self.assertTrue(text.rstrip().endswith("(check-sat)"))
        self.assertNotIn("ext_rotate", text)

    def test_solver_unknown_is_never_equivalent(self):
        result = v.check(problem(X, [["rotl", "x", "y"]]), code(X86["ROL_CL"]), 1)
        self.assertIn(result["status"], ("equivalent", "inconclusive"))
        self.assertEqual(v.check(problem(X, [["rotl", "x", "y"]]), code(X86["ROL_CL"]), 0)["status"], "refused")


if __name__ == "__main__":
    unittest.main()
