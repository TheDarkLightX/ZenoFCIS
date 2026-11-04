"""RV64 conformance of every profile-4 RV64 form under the pinned user-mode QEMU; emulator evidence, not hardware.

The oracle is QEMU 8.2.2 (qemu-user-static 1:8.2.2+ds-0ubuntu1.18) with `-cpu rv64,zbb=true`, and the harness is
assembled and linked by the pinned binutils 2.42 (binutils-riscv64-linux-gnu 2.42-4ubuntu2.10). The Ubuntu .deb SHA-256s
are 5bb397f66063efa349f6fd5cb3b68cd96f29edd0994e4ba5115cf0859a716bf0 (QEMU) and
91a73e7b44662a072605a1973d2b43d608d12e16d599c1422f39b949d3214930 (binutils); unpack both with dpkg-deb -x and set
ZENO_FCIS_RV64_ORACLE to the root (its usr/bin holds qemu-riscv64-static and riscv64-linux-gnu-as/ld). Without it the test skips and claims nothing;
with ZENO_MACHINE_REQUIRE_RV64=1 a missing oracle fails instead.

Every admitted RV64 form (profile-2 forms included) is enumerated over destination and source registers, edge
immediates, every shift amount on one register pair, and every load and store width with edge displacements. For each,
the encoder must equal the pinned GNU as, the decoder must return the form, and the instruction runs under QEMU from
edge and pseudo-random states of every admitted register and a 16-word buffer; every register and buffer word is
compared with the concrete model on every state and the SMT model on the first. Planted model defects must be detected.
"""

import os
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from machine_code import profile4, verify4 as v
from machine_code.targets import encode_instruction

R = profile4.RV64
REGS = list(v.REGISTERS[R])
SOURCES = ["zero"] + REGS
MASK = (1 << 64) - 1
EDGE = [0, 1, 2, MASK, 1 << 63, (1 << 63) - 1, MASK - 1, 63, 64, 0xFFFFFFFF, 1 << 31, 0x5555555555555555]
STATES = int(os.environ.get("ZENO_MACHINE_RV64_STATES", "8"))
BUFFER_WORDS = 16
POINTER_BIAS = 32
ORACLE = os.environ.get("ZENO_FCIS_RV64_ORACLE")
REQUIRED = os.environ.get("ZENO_MACHINE_REQUIRE_RV64") == "1"


def tool(name):
    return Path(ORACLE) / "usr" / "bin" / name


def oracle_missing():
    if not ORACLE:
        return "ZENO_FCIS_RV64_ORACLE is not set"
    for name in ("qemu-riscv64-static", "riscv64-linux-gnu-as", "riscv64-linux-gnu-ld"):
        if not tool(name).is_file():
            return "pinned oracle tool missing: " + name
    return None


def oracle_env():
    return {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C",
            "LD_LIBRARY_PATH": str(Path(ORACLE) / "usr" / "lib" / "x86_64-linux-gnu")}


def forms():
    """(form, kind) for every admitted RV64 form; kind is reg, load or store."""
    out = []
    binary = [op for op in v.ADMITTED[R] if op in v.RV_R.values() or op in v.RV_RW.values()
              or op in ("add", "sub", "xor", "and", "or", "slt", "sltu", "sra")]
    for op in binary:
        out += [([op, d, "a1", "a2"], "reg") for d in REGS]
        out += [([op, "t0", s, "a2"], "reg") for s in SOURCES]
        out += [([op, "t0", "a1", s], "reg") for s in SOURCES]
    for op in ("addi", "slti", "sltiu", "xori", "ori", "andi", "addiw"):
        out += [([op, d, s, k], "reg") for d, s in (("t0", "a1"), ("a7", "zero"), ("a0", "a0"))
                for k in (-2048, -1, 0, 1, 7, 2047)]
    for op, top in (("slli", 64), ("srli", 64), ("srai", 64), ("rori", 64), ("slliw", 32), ("srliw", 32),
                    ("sraiw", 32), ("roriw", 32)):
        out += [([op, "t0", "a1", k], "reg") for k in range(top)]
        out += [([op, d, "a1", 7], "reg") for d in REGS]
    for op in ("clz", "ctz", "cpop", "rev8", "sext.b", "sext.h", "zext.h"):
        out += [([op, d, s], "reg") for d, s in [("t0", "a1"), ("a7", "zero")] + [(d, "a0") for d in REGS]]
    for op in v.RV_LOAD.values():
        size = v.SIZE[op]
        out += [([op, d, "a1", 8], "load") for d in REGS]
        out += [([op, "t0", b, 8], "load") for b in REGS]
        out += [([op, "t0", "a1", k], "load") for k in range(-32, 32 - size + 1, size)]
    for op in v.RV_STORE.values():
        size = v.SIZE[op]
        out += [([op, "a1", 8, s], "store") for s in SOURCES]
        out += [([op, b, 8, "t0"], "store") for b in REGS]
        out += [([op, "a1", k, "t0"], "store") for k in range(-32, 32 - size + 1, size)]
    return out + [(["nop"], "reg")]


def stub():
    return {"target": R, "regions": [{"name": "buf", "base": "s0", "access": "read-write", "words": BUFFER_WORDS}],
            "tables": []}


def model_run(alg, form, kind, code, registers, words, address):
    instructions = v.decode(R, code + v.RETURN[R], limits=v.V4)
    registers = dict(registers)
    accesses = {}
    if kind in ("load", "store"):
        base = form[2] if kind == "load" else form[1]
        registers[base] = address + POINTER_BIAS if not alg.smt else alg.k(address + POINTER_BIAS, 64)
        offset = POINTER_BIAS + form[2] if kind == "store" else None
        accesses[0] = v.Access("buf", offset, v.SIZE[form[0]], kind == "store")
    return v.run(alg, stub(), instructions, accesses, registers, None, {"buf": list(words)},
                 {"buf": address if not alg.smt else alg.k(address, 64)})


@unittest.skipIf(oracle_missing() and not REQUIRED, "pinned RV64 oracle unavailable: " + str(oracle_missing()))
class RV64Profile4Conformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing = oracle_missing()
        if missing:
            raise RuntimeError("ZENO_MACHINE_REQUIRE_RV64=1 but " + missing)
        cls.temporary = tempfile.TemporaryDirectory(prefix="zeno-machine-rv64-p4-")
        cls.root = Path(cls.temporary.name)
        cls.forms = forms()
        cls.code = [encode_instruction(R, form) for form, _ in cls.forms]
        rng = random.Random(20261102)
        cls.states = []
        for _ in cls.forms:
            per = []
            for k in range(STATES):
                registers = (dict.fromkeys(REGS, 0) if k == 0 else dict.fromkeys(REGS, MASK) if k == 1 else
                             {r: rng.choice(EDGE) if rng.random() < 0.3 else rng.getrandbits(64) for r in REGS})
                words = [rng.choice(EDGE) if rng.random() < 0.2 else rng.getrandbits(64) for _ in range(BUFFER_WORDS)]
                per.append((registers, words))
            cls.states.append(per)
        cls.emulated, cls.address = cls.execute()

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    @classmethod
    def run_tool(cls, arguments, stdin=None):
        result = subprocess.run(arguments, cwd=cls.root, capture_output=True, timeout=900, check=False,
                                env=oracle_env(), input=stdin)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors="replace")[:4096])
        return result.stdout

    @classmethod
    def execute(cls):
        # One block per (form, state): 11 registers then 16 buffer words. s0 walks the input blocks (the buffer is used
        # in place), s1 the output blocks; s0-s3 are outside the profile, so no form can disturb them.
        block = 8 * (len(REGS) + BUFFER_WORDS)
        lines = [".option norvc", ".text", ".globl _start", "_start:", "la s0, states", "la s1, results"]
        for i, ((form, kind), code) in enumerate(zip(cls.forms, cls.code)):
            lines += [f"li s3, {STATES}", f"f{i}:"]
            lines += [f"ld {r}, {8 * j}(s0)" for j, r in enumerate(REGS)]
            if kind in ("load", "store"):
                base = form[2] if kind == "load" else form[1]
                lines.append(f"addi {base}, s0, {8 * len(REGS) + POINTER_BIAS}")
            lines.append(".word " + hex(int.from_bytes(code, "little")))
            lines += [f"sd {r}, {8 * j}(s1)" for j, r in enumerate(REGS)]
            for w in range(BUFFER_WORDS):
                lines += [f"ld t0, {8 * (len(REGS) + w)}(s0)", f"sd t0, {8 * (len(REGS) + w)}(s1)"]
            lines += [f"addi s0, s0, {block}", f"addi s1, s1, {block}", "addi s3, s3, -1", f"bnez s3, f{i}"]
        lines += ["la a1, results", "li a2, %d" % (block * STATES * len(cls.forms)),
                  "1:", "li a0, 1", "li a7, 64", "ecall", "blez a0, 2f", "add a1, a1, a0", "sub a2, a2, a0",
                  "bnez a2, 1b", "la a1, states", "li a0, 1", "li a2, 8", "la t0, base_out", "la a1, base_out",
                  "la t1, states", "sd t1, 0(t0)", "li a7, 64", "ecall", "li a0, 0", "li a7, 93", "ecall",
                  "2:", "li a0, 3", "li a7, 93", "ecall", ".data", ".balign 64", "base_out: .quad 0", ".balign 64",
                  "states:"]
        for per in cls.states:
            for registers, words in per:
                lines.append(".quad " + ",".join(str(x) for x in [registers[r] for r in REGS] + words))
        lines += [".bss", ".balign 64", "results:", f".skip {block * STATES * len(cls.forms)}"]
        (cls.root / "harness.s").write_text("\n".join(lines) + "\n")
        cls.run_tool([str(tool("riscv64-linux-gnu-as")), "-march=rv64im_zbb", "harness.s", "-o", "harness.o"])
        cls.run_tool([str(tool("riscv64-linux-gnu-ld")), "-static", "--no-relax", "harness.o", "-o", "harness"])
        out = cls.run_tool([str(tool("qemu-riscv64-static")), "-cpu", "rv64,zbb=true", "./harness"])
        width = len(REGS) + BUFFER_WORDS
        expected = 8 * width * STATES * len(cls.forms)
        if len(out) != expected + 8:
            raise RuntimeError(f"harness wrote {len(out)} bytes, expected {expected + 8}")
        states_address = struct.unpack_from("<Q", out, expected)[0]
        rows = []
        for i in range(len(cls.forms)):
            per = []
            for k in range(STATES):
                values = struct.unpack_from(f"<{width}Q", out, 8 * width * (i * STATES + k))
                per.append((dict(zip(REGS, values[:len(REGS)])), list(values[len(REGS):])))
            rows.append(per)
        return rows, states_address

    def buffer_address(self, i, k):
        """Address of the buffer inside input block (i, k), which memory forms address in place."""
        block = 8 * (len(REGS) + BUFFER_WORDS)
        return self.address + block * (i * STATES + k) + 8 * len(REGS)

    def compare(self, run):
        found = []
        for i, (form, kind) in enumerate(self.forms):
            for k, ((registers, words), (emulated, emulated_words)) in enumerate(zip(self.states[i], self.emulated[i])):
                address = self.buffer_address(i, k)
                registers = dict(registers)
                if kind in ("load", "store"):
                    registers[form[2] if kind == "load" else form[1]] = address + POINTER_BIAS
                result = run(form, kind, self.code[i], registers, words, address)
                if result is not None and result != (emulated, emulated_words):
                    found.append((form, k))
        return found

    def concrete(self, form, kind, code, registers, words, address):
        final = model_run(v.Concrete(), form, kind, code, registers, words, address)
        return final.r, final.m["buf"]

    def test_encoder_matches_the_pinned_assembler_and_decoder_round_trips(self):
        lines = [".option norvc", ".text"]
        for form, _ in self.forms:
            op, *a = form
            if op in v.RV_LOAD.values():
                text = {"load": "ld", "load32": "lwu", "load16": "lhu", "load8": "lbu"}[op] + f" {a[0]}, {a[2]}({a[1]})"
            elif op in v.RV_STORE.values():
                text = {"store": "sd", "store32": "sw", "store16": "sh", "store8": "sb"}[op] + f" {a[2]}, {a[1]}({a[0]})"
            else:
                text = op + (" " + ", ".join(map(str, a)) if a else "")
            lines.append(text)
        (self.root / "gnu.s").write_text("\n".join(lines) + "\n")
        self.run_tool([str(tool("riscv64-linux-gnu-as")), "-march=rv64im_zbb", "gnu.s", "-o", "gnu.o"])
        self.run_tool([str(tool("riscv64-linux-gnu-objcopy")), "-O", "binary", "--only-section=.text", "gnu.o", "gnu.bin"])
        gnu = (self.root / "gnu.bin").read_bytes()
        self.assertEqual(len(gnu), 4 * len(self.forms))
        differing = [f for k, (f, _) in enumerate(self.forms) if gnu[4 * k:4 * k + 4] != self.code[k]]
        self.assertEqual(differing[:5], [])
        for (form, _), code in zip(self.forms, self.code):
            self.assertEqual([i.form() for i in v.decode(R, code + v.RETURN[R], limits=v.V4)[:-1]], [form] if form != ["nop"] else [["nop"]])

    def test_emulator_matches_the_concrete_model(self):
        self.assertEqual(self.compare(self.concrete)[:5], [])

    def test_emulator_matches_the_smt_model_on_the_first_state(self):
        import z3
        context = z3.Context()
        alg = v.Symbolic(z3, context)

        def symbolic(form, kind, code, registers, words, address):
            if symbolic.done.get(tuple(map(str, form))):
                return None
            symbolic.done[tuple(map(str, form))] = True
            final = model_run(alg, form, kind, code, {r: alg.k(x, 64) for r, x in registers.items()},
                              [alg.k(w, 64) for w in words], address)
            value = lambda term: z3.simplify(term).as_long()
            return {r: value(t) for r, t in final.r.items()}, [value(t) for t in final.m["buf"]]
        symbolic.done = {}
        self.assertEqual(self.compare(symbolic)[:5], [])

    def test_planted_model_defects_are_detected(self):
        original_step = v._rv_step

        def div_as_bvsdiv(alg, problem, k, ins, st, access):
            if ins.op in ("div", "divw"):
                x, y = st.r[ins.operands[1]], st.r[ins.operands[2]]
                if ins.op == "div":
                    st.r[ins.operands[0]] = alg.sdiv(x, y, 64)
                else:
                    st.r[ins.operands[0]] = alg.sext(alg.sdiv(alg.extract(x, 31, 0), alg.extract(y, 31, 0), 32), 32, 64)
                return
            return original_step(alg, problem, k, ins, st, access)
        planted = {"rotate right as left": ("rotate_right", v.rotate_left),
                   "narrow store keeps the whole source": ("narrow_store", lambda alg, word, offset, size, source: source),
                   "narrow load keeps neighbouring bytes": ("narrow_load", lambda alg, word, offset, size: alg.lshr(
                       word, alg.shl(alg.band(offset, alg.k(7, 64), 64), alg.k(3, 64), 64), 64)),
                   "division by zero read as bvsdiv": ("_rv_step", div_as_bvsdiv)}
        original = {name: getattr(v, name) for name, _ in planted.values()}
        for label, (name, replacement) in planted.items():
            setattr(v, name, replacement)
            try:
                self.assertTrue(self.compare(self.concrete), label)
            finally:
                setattr(v, name, original[name])
        self.assertEqual(self.compare(self.concrete)[:1], [])


if __name__ == "__main__":
    unittest.main()
