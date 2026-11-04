"""Hardware conformance of the profile-4 x86 forms; the executing CPU and GNU as are the oracles.

Profile-2 forms keep their own conformance test. Every form new in profile 4 is enumerated (64-bit rotates and shifts
by an immediate or cl, double shifts, byte swap, not, mul, div and idiv, mulx, adcx and adox, popcnt, lzcnt and tzcnt,
movzx from a 16-bit register, test with an immediate, the 32-bit operand forms, and every load and store form). For each:

1. The encoder must equal GNU as on the form's Intel text, and the decoder must return the form.
2. The real instruction runs from edge and pseudo-random register, flag and memory states (memory forms use an aligned
   buffer inside the state block); every admitted register, every buffer word and every flag the model defines are
   compared with the concrete model on every state and with the SMT model on the first state. Division runs only on
   states an independent integer computation shows cannot fault; a separate check runs faulting and non-faulting
   divisions in child processes and compares the fault with the model's DivideFault.
3. Planted model defects must be detected, so a vacuous comparison cannot pass.

Decoder acceptance enumeration: every row of the GNU encoding table is mutated in each bit of each byte, truncated
and extended; every mutant the decoder accepts must re-encode to the same bytes, and GNU as must assemble the decoded
forms' Intel text to exactly those bytes, so the decoder never accepts bytes GNU reads differently. The coverage test
requires every admitted form to have a table row, a decoder case and a conformance case (FORM_COVERAGE.json).
Agreement is evidence for the sampled states on this CPU only; it is not a proof of the ISA or of other processors.
"""

import itertools
import json
import os
from pathlib import Path
import platform
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from machine_code import profile4, verify2, verify4 as v
from machine_code.targets import encode_instruction

X = profile4.X86
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "test-data" / "machine-code" / "profile4"
REGS = ["rax", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11"]
R32 = {"rax": "eax", "rcx": "ecx", "rdx": "edx", "rsi": "esi", "rdi": "edi", "r8": "r8d", "r9": "r9d",
       "r10": "r10d", "r11": "r11d"}
R16 = {"rax": "ax", "rcx": "cx", "rdx": "dx", "rsi": "si", "rdi": "di", "r8": "r8w", "r9": "r9w", "r10": "r10w",
       "r11": "r11w"}
R8 = {"rax": "al", "rcx": "cl", "rdx": "dl", "rsi": "sil", "rdi": "dil", "r8": "r8b", "r9": "r9b", "r10": "r10b",
      "r11": "r11b"}
FLAG_BITS = {"cf": 0, "zf": 6, "sf": 7, "of": 11}
MASK = (1 << 64) - 1
EDGE = [0, 1, 2, MASK, 1 << 63, (1 << 63) - 1, MASK - 1, 0xFFFFFFFF, 1 << 31, 0x5555555555555555, 0xAAAAAAAAAAAAAAAA]
COUNTS = [0, 1, 2, 31, 32, 33, 63, 64, 65]
IMM = [-(1 << 31), -129, -128, -1, 0, 1, 127, 128, 255, (1 << 31) - 1]
STATES = int(os.environ.get("ZENO_MACHINE_CONFORMANCE_STATES", "12"))
BUFFER_WORDS = 16
POINTER_BIAS = 32  # the base register points this many bytes into the buffer, so negative displacements stay inside
MEMORY = set(v.X86_LOADS) | set(v.X86_STORES) | {op + "x" for op in v.X86_LOADS}


def address(base, index=None, scale=1, displacement=0):
    text = base + (f"+{index}*{scale}" if index else "")
    return f"[{text}{displacement:+d}]" if displacement else f"[{text}]"


def intel(form):
    """GNU Intel-syntax text of an admitted x86 form (profile-2 forms as in their own conformance test)."""
    op, *a = form
    size = {"load": "qword", "load32": "dword", "load16": "word", "load8": "byte"}
    if op in size or op[:-1] in size:
        name = op[:-1] if op.endswith("x") else op
        where = address(a[1], a[2], a[3], a[4]) if op.endswith("x") else address(a[1], displacement=a[2])
        if name == "load":
            return f"mov {a[0]}, qword ptr {where}"
        if name == "load32":
            return f"mov {R32[a[0]]}, dword ptr {where}"
        return f"movzx {a[0]}, {size[name]} ptr {where}"
    stores = {"store": ("qword", lambda r: r), "store32": ("dword", R32.get), "store16": ("word", R16.get),
              "store8": ("byte", R8.get)}
    if op in stores:
        width, name = stores[op]
        return f"mov {width} ptr {address(a[0], displacement=a[1])}, {name(a[2])}"
    if op == "lea":
        return f"lea {a[0]}, [{a[1]} + {a[2]}*{a[3]}]"
    if op == "imm":
        return f"movabs {a[0]}, {a[1]}"
    if op in verify2.SETCC:
        return f"{op} {R8[a[0]]}"
    if op == "movzx":
        return f"movzx {a[0]}, {R8[a[1]]}"
    if op == "movzx16":
        return f"movzx {a[0]}, {R16[a[1]]}"
    if op.endswith("32"):
        base = op[:-2]
        args = [R32[x] if isinstance(x, str) and x in R32 else x for x in a]
        return base + " " + ", ".join(map(str, args))
    return op + (" " + ", ".join(map(str, a)) if a else "")


def forms():
    """(form, kind) for every enumerated profile-4 x86 form; kind is reg, div, load or store."""
    out = []
    pairs = list(itertools.product(REGS, REGS))
    for op in ("rol", "ror"):
        out += [([op, r, k], "reg") for r in REGS for k in (1, 2, 31, 32, 63)]
    out += [([op, r, "cl"], "reg") for op in v.X86_SHIFTS for r in REGS]
    for op in v.X86_SHIFTS:
        out += [([op + "32", r, k], "reg") for r in REGS for k in (1, 2, 16, 31)]
        out += [([op + "32", r, "cl"], "reg") for r in REGS]
    for op in ("shld", "shrd"):
        out += [([op, d, s, k], "reg") for d, s in pairs for k in (1, 7, 63, "cl")]
    out += [([op, r], "reg") for op in ("bswap", "not", "mul", "bswap32", "not32", "neg32", "mul32", "imul32")
            for r in REGS if op != "imul32"]
    out += [(["imul32", d, s], "reg") for d, s in pairs]
    out += [([op, r], "div") for op in ("div", "idiv", "div32", "idiv32") for r in REGS if r not in ("rax", "rdx")]
    out += [(["mulx", hi, lo, s], "reg") for hi, lo, s in itertools.product(REGS, REGS, REGS) if hi != lo]
    out += [([op, d, s], "reg") for op in ("adcx", "adox", "popcnt", "lzcnt", "tzcnt", "movzx16") for d, s in pairs]
    out += [(["test", r, k], "reg") for r in REGS for k in IMM]
    out += [([op, d, s], "reg") for op in v.X86_ALU32 for d, s in pairs]
    out += [([op, r, k], "reg") for op in ("add32", "sub32", "and32", "or32", "xor32", "cmp32", "adc32", "sbb32")
            for r in REGS for k in IMM]
    out += [([op, r, k], "reg") for op in ("mov32", "test32") for r in REGS for k in IMM]
    for op in v.X86_LOADS:
        out += [([op, d, b, 8], "load") for d, b in pairs]
        out += [([op, "rax", "rsi", k], "load") for k in (-32, -8, 0, 16, 24)]
        out += [([op + "x", "rax", b, i, v.SIZE[op], 0], "load") for b, i in pairs if b != i]
        out += [([op + "x", d, "rsi", "rcx", s, k], "load") for d in ("rax", "rcx", "rsi") for s in (1, 2, 4, 8)
                for k in (-8, 0, 16)]
    for op in v.X86_STORES:
        out += [([op, b, 8, s], "store") for b, s in pairs]
        out += [([op, "rsi", k, "rax"], "store") for k in (-32, -8, 0, 24)]
    return out


def flags_word(flags, rng):
    word = 0x202 | (rng.getrandbits(1) << 2) | (rng.getrandbits(1) << 4)
    return word | sum(flags[name] << bit for name, bit in FLAG_BITS.items())


def division_state(form, rng):
    """Registers for a division that cannot fault, chosen by exact integer arithmetic (not by the model)."""
    op, divisor = form[0], form[1]
    width = 32 if op.endswith("32") else 64
    m = (1 << width) - 1
    signed = lambda value: value - (1 << width) if value >> (width - 1) else value
    while True:
        registers = {r: rng.choice(EDGE) if rng.random() < 0.3 else rng.getrandbits(64) for r in REGS}
        d = registers[divisor] & m
        if d == 0:
            continue
        if op.startswith("div"):
            registers["rdx"] = (registers["rdx"] & m) % d | (registers["rdx"] & ~m & MASK)
            return registers
        low = registers["rax"] & m
        high = (m if low >> (width - 1) else 0) if rng.random() < 0.7 else registers["rdx"] & m
        whole = (high << width) | low
        whole -= (1 << 2 * width) if whole >> (2 * width - 1) else 0
        q = abs(whole) // abs(signed(d))
        q = q if (whole < 0) == (signed(d) < 0) else -q
        if -(1 << (width - 1)) <= q < 1 << (width - 1):
            registers["rdx"] = high | (registers["rdx"] & ~m & MASK)
            return registers


def stub():
    return {"target": X, "regions": [{"name": "buf", "base": "rbx", "access": "read-write", "words": BUFFER_WORDS}],
            "tables": []}


def model_run(alg, form, kind, code, registers, flags, words, buffer_address):
    """Run one form through verify4's semantics from a whole state; memory forms address the buffer."""
    instructions = v.decode(X, code + b"\xc3", limits=v.V4)
    accesses = {}
    registers = dict(registers)
    if kind in ("load", "store"):
        op = form[0]
        base = form[2] if kind == "load" else form[1]
        registers[base] = buffer_address + POINTER_BIAS if not alg.smt else alg.k(buffer_address + POINTER_BIAS, 64)
        offset = POINTER_BIAS + form[2] if kind == "store" else None
        accesses[0] = v.Access("buf", offset, v.SIZE[op[:-1] if op.endswith("x") else op], kind == "store")
    final = v.run(alg, stub(), instructions, accesses, registers, flags, {"buf": list(words)},
                  {"buf": buffer_address if not alg.smt else alg.k(buffer_address, 64)})
    return final


@unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64",
                     "actual Linux x86-64 execution required")
class X86Profile4Conformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = {}
        for name in ("gcc", "as", "objcopy", "nm"):
            path = shutil.which(name, path="/usr/bin:/bin")
            if path is None:
                raise RuntimeError("required GNU conformance tool is missing: " + name)
            cls.tools[name] = path
        flags = open("/proc/cpuinfo").read()
        missing = [f for f in ("adx", "bmi1", "bmi2", "abm", "popcnt") if f" {f}" not in flags]
        if missing:
            raise unittest.SkipTest("this processor lacks " + ",".join(missing))
        cls.temporary = tempfile.TemporaryDirectory(prefix="zeno-machine-conformance4-")
        cls.root = Path(cls.temporary.name)
        cls.forms = forms()
        cls.code = [encode_instruction(X, form) for form, _ in cls.forms]
        rng = random.Random(20261102)
        cls.states = []
        for form, kind in cls.forms:
            per = []
            for k in range(STATES):
                if kind == "div":
                    registers = division_state(form, rng)
                elif k == 0:
                    registers = dict.fromkeys(REGS, 0)
                elif k == 1:
                    registers = dict.fromkeys(REGS, MASK)
                else:
                    registers = {r: rng.choice(EDGE) if rng.random() < 0.3 else rng.getrandbits(64) for r in REGS}
                if form[-1] == "cl" or (len(form) > 3 and form[-1] == "cl"):
                    registers["rcx"] = COUNTS[k % len(COUNTS)] if k < len(COUNTS) else registers["rcx"]
                if kind == "load" and form[0].endswith("x"):  # aligned offsets inside the buffer
                    size = v.SIZE[form[0][:-1]]
                    registers[form[3]] = rng.randrange(3) * max(1, size // form[4])
                flag_values = {name: rng.getrandbits(1) for name in FLAG_BITS}
                words = [rng.choice(EDGE) if rng.random() < 0.2 else rng.getrandbits(64) for _ in range(BUFFER_WORDS)]
                per.append((registers, flag_values, flags_word(flag_values, rng), words))
            cls.states.append(per)
        cls.hardware, cls.buffer = cls.execute()

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    @classmethod
    def run_tool(cls, arguments, check=True):
        result = subprocess.run(arguments, cwd=cls.root, capture_output=True, timeout=900, check=False,
                                env={"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"})
        if check and result.returncode:
            raise RuntimeError(result.stderr.decode(errors="replace")[:4096])
        return result

    @classmethod
    def execute(cls):
        # rbx (callee-saved, outside the profile) points at the state block of 38 words: registers 0-8, RFLAGS 9,
        # buffer 10-25 (memory forms address it in place), registers out 26-34, RFLAGS out 35, buffer address 36.
        asm = [".intel_syntax noprefix", ".text"]
        for i, ((form, kind), code) in enumerate(zip(cls.forms, cls.code)):
            asm += [f".globl k{i}", f"k{i}:", "push rbx", "mov rbx, rdi"]
            asm += [f"mov {r}, [rbx + {8 * j}]" for j, r in enumerate(REGS) if r != "rdi"]
            asm += [f"mov rdi, [rbx + {8 * REGS.index('rdi')}]"]
            if kind in ("load", "store"):
                base = form[2] if kind == "load" else form[1]
                asm.append(f"lea {base}, [rbx + {80 + POINTER_BIAS}]")
            asm += ["push qword ptr [rbx + 72]", "popfq", ".byte " + ",".join(map(str, code)), "pushfq",
                    "pop qword ptr [rbx + 280]"]
            asm += [f"mov [rbx + {208 + 8 * j}], {r}" for j, r in enumerate(REGS)] + ["pop rbx", "ret"]
        (cls.root / "kernels.S").write_text("\n".join(asm) + "\n")
        n = len(cls.code)
        driver = ["#include <stdint.h>", "#include <stdio.h>", "typedef void (*k_t)(uint64_t*);"]
        driver += [f"void k{i}(uint64_t*);" for i in range(n)]
        driver += ["static k_t ks[] = {" + ",".join(f"k{i}" for i in range(n)) + "};",
                   "int main(void){static uint64_t s[38] __attribute__((aligned(64)));unsigned long long per;",
                   "FILE*f=fopen(\"states.bin\",\"rb\");FILE*o=fopen(\"hardware.bin\",\"wb\");",
                   "if(!f||!o||fread(&per,8,1,f)!=1)return 2;",
                   "for(size_t i=0;i<sizeof ks/sizeof ks[0];i++)for(unsigned long long k=0;k<per;k++){",
                   "if(fread(s,8,26,f)!=26)return 3;ks[i](s);s[36]=(uint64_t)(uintptr_t)&s[10];fwrite(s,8,37,o);}",
                   "fclose(o);return 0;}"]
        (cls.root / "driver.c").write_text("\n".join(driver) + "\n")
        with open(cls.root / "states.bin", "wb") as handle:
            handle.write(struct.pack("<Q", STATES))
            for per in cls.states:
                for registers, _, word, words in per:
                    handle.write(struct.pack("<26Q", *[registers[r] for r in REGS], word, *words))
        cls.run_tool([cls.tools["gcc"], "-O1", "-std=c11", "-Wl,-z,noexecstack", "driver.c", "kernels.S", "-o", "conf"])
        cls.run_tool([str(cls.root / "conf")])
        data = (cls.root / "hardware.bin").read_bytes()
        rows, address = [], None
        for i in range(n):
            per = []
            for k in range(STATES):
                block = struct.unpack_from("<37Q", data, 8 * 37 * (i * STATES + k))
                address = block[36]
                per.append((dict(zip(REGS, block[26:35])), {f: (block[35] >> bit) & 1 for f, bit in FLAG_BITS.items()},
                            list(block[10:26])))
            rows.append(per)
        return rows, address

    def compare(self, alg_run):
        """Forms whose model result differs from the hardware on some state; a model may skip a state (None)."""
        found = []
        for i, (form, kind) in enumerate(self.forms):
            for (registers, flags, _, words), (hw_registers, hw_flags, hw_words) in zip(self.states[i], self.hardware[i]):
                registers = dict(registers)
                if kind in ("load", "store"):
                    registers[form[2] if kind == "load" else form[1]] = self.buffer + POINTER_BIAS
                result = alg_run(form, kind, self.code[i], registers, flags, words)
                if result is None:
                    continue
                after, after_flags, after_words = result
                defined = {f: value for f, value in after_flags.items() if value is not None}
                if after != hw_registers or after_words != hw_words or defined != {f: hw_flags[f] for f in defined}:
                    found.append((form, {r: hex(x) for r, x in registers.items()}))
        return found

    def concrete(self, form, kind, code, registers, flags, words):
        final = model_run(v.Concrete(), form, kind, code, registers, flags, words, self.buffer)
        return final.r, {f: (None if value is None else int(bool(value))) for f, value in final.f.items()}, final.m["buf"]

    def test_encoder_matches_gnu_assembler_and_decoder_round_trips(self):
        source = ".intel_syntax noprefix\n.text\n" + "".join(f"t{i}:\n{intel(f)}\n" for i, (f, _) in
                                                            enumerate(self.forms)) + "tend:\n"
        (self.root / "gnu.S").write_text(source)
        self.run_tool([self.tools["as"], "--64", "gnu.S", "-o", "gnu.o"])
        self.run_tool([self.tools["objcopy"], "-O", "binary", "--only-section=.text", "gnu.o", "gnu.bin"])
        gnu = (self.root / "gnu.bin").read_bytes()
        symbols = {name: int(at, 16) for at, _, name in
                   (line.split() for line in self.run_tool([self.tools["nm"], "gnu.o"]).stdout.decode().splitlines())}
        ends = [symbols[f"t{i + 1}"] for i in range(len(self.forms) - 1)] + [symbols["tend"]]
        differing = [f for i, (f, _) in enumerate(self.forms) if gnu[symbols[f"t{i}"]:ends[i]] != self.code[i]]
        self.assertEqual(differing[:5], [])
        for (form, _), code in zip(self.forms, self.code):
            self.assertEqual([i.form() for i in v.decode(X, code + b"\xc3", limits=v.V4)[:-1]], [form])

    def test_hardware_matches_the_concrete_model(self):
        self.assertEqual(self.compare(self.concrete)[:5], [])

    def test_hardware_matches_the_smt_model_on_one_state_per_form(self):
        import z3
        context = z3.Context()
        alg = v.Symbolic(z3, context)

        def symbolic(form, kind, code, registers, flags, words):
            index = symbolic.calls.setdefault(tuple(form), 0)
            symbolic.calls[tuple(form)] += 1
            if index:
                return None
            final = model_run(alg, form, kind, code, {r: alg.k(x, 64) for r, x in registers.items()},
                              {f: z3.BoolVal(bool(x), context) for f, x in flags.items()},
                              [alg.k(w, 64) for w in words], self.buffer)
            value = lambda term: z3.simplify(term).as_long()
            return ({r: value(t) for r, t in final.r.items()},
                    {f: (None if t is None else int(z3.is_true(z3.simplify(t)))) for f, t in final.f.items()},
                    [value(t) for t in final.m["buf"]])
        symbolic.calls = {}
        self.assertEqual(self.compare(symbolic)[:5], [])

    def test_planted_model_defects_are_detected(self):
        planted = {
            "rol rotates right": ("rotate_left", v.rotate_right),
            "narrow load keeps neighbouring bytes": ("narrow_load", lambda alg, word, offset, size:
                                                     alg.lshr(word, alg.shl(alg.band(offset, alg.k(7, 64), 64),
                                                                            alg.k(3, 64), 64), 64)),
            "narrow store keeps the whole source": ("narrow_store", lambda alg, word, offset, size, source: source),
        }
        original = {"rotate_left": v.rotate_left, "rotate_right": v.rotate_right, "narrow_load": v.narrow_load,
                    "narrow_store": v.narrow_store}
        for name, (attribute, replacement) in planted.items():
            setattr(v, attribute, replacement)
            try:
                self.assertTrue(self.compare(self.concrete), name)
            finally:
                setattr(v, attribute, original[attribute])
        self.assertEqual(self.compare(self.concrete)[:1], [])

    def test_division_faults_agree_with_the_model(self):
        cases = []
        for op, divisor, rdx, rax in (("div", 0, 0, 5), ("div", 7, 7, 0), ("div", 7, 6, MASK), ("div", 1, 0, MASK),
                                      ("div", MASK, MASK - 1, MASK), ("idiv", 0, 0, 1), ("idiv", MASK, MASK, 1 << 63),
                                      ("idiv", MASK, 0, 1 << 63), ("idiv", 2, 0, MASK), ("idiv", 2, MASK, 1),
                                      ("div32", 0, 0, 5), ("div32", 3, 3, 0), ("div32", 3, 2, 0xFFFFFFFF),
                                      ("idiv32", 0xFFFFFFFF, 0xFFFFFFFF, 0x80000000), ("idiv32", 5, 0, 0x7FFFFFFF)):
            cases.append((op, divisor, rdx, rax))
        for op, divisor, rdx, rax in cases:
            with self.subTest(op=op, divisor=divisor, rdx=rdx, rax=rax):
                form = [op, "rcx"]
                code = encode_instruction(X, form)
                source = (".intel_syntax noprefix\n.text\n.globl main\nmain:\n"
                          f"movabs rcx, {divisor}\nmovabs rdx, {rdx}\nmovabs rax, {rax}\n"
                          f".byte {','.join(map(str, code))}\nxor eax, eax\nret\n"
                          '.section .note.GNU-stack,"",@progbits\n')
                (self.root / "div.S").write_text(source)
                self.run_tool([self.tools["gcc"], "-O0", "div.S", "-o", "div"])
                faulted = self.run_tool([str(self.root / "div")], check=False).returncode != 0
                registers = dict.fromkeys(REGS, 0)
                registers.update(rcx=divisor, rdx=rdx, rax=rax)
                try:
                    model_run(v.Concrete(), form, "div", code, registers, dict.fromkeys(FLAG_BITS, 0), [0] * 16, 0)
                    modelled = False
                except v.Unsafe as unsafe:
                    modelled = unsafe.kind == "DivideFault"
                self.assertEqual(modelled, faulted)


class DecoderAcceptance(unittest.TestCase):
    """Every accepted mutant of every GNU table row re-encodes to its bytes and is what GNU as assembles."""

    def test_accepted_mutants_are_canonical_and_read_as_gnu_reads_them(self):
        if shutil.which("as", path="/usr/bin:/bin") is None:
            self.skipTest("GNU as required")
        rows = json.loads((DATA / "x86-gnu-as-encodings.json").read_text())["rows"]
        accepted, tried = {}, 0
        for _, _, text, _ in rows:
            original = bytes.fromhex(text)
            mutants = [original[:-1], original + b"\x00", original + b"\x90"]
            for position in range(len(original)):
                for bit in range(8):
                    mutants.append(original[:position] + bytes([original[position] ^ (1 << bit)]) + original[position + 1:])
            for mutant in mutants:
                tried += 1
                if not mutant or mutant in accepted:
                    continue
                try:
                    decoded = v.decode(X, mutant + b"\xc3", limits=v.V4)[:-1]
                except ValueError:
                    continue
                forms = [i.form() for i in decoded]
                self.assertEqual(b"".join(encode_instruction(X, f) for f in forms), mutant, forms)
                accepted[mutant] = forms
        self.assertGreater(len(accepted), 10_000)
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            items = list(accepted.items())
            lines = [".intel_syntax noprefix", ".text"]
            for k, (_, forms) in enumerate(items):
                lines += [f"m{k}:"] + [intel(f) for f in forms]
            lines.append("mend:")
            (work / "m.S").write_text("\n".join(lines) + "\n")
            env = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}
            subprocess.run(["as", "--64", "m.S", "-o", "m.o"], cwd=work, check=True, env=env, capture_output=True)
            subprocess.run(["objcopy", "-O", "binary", "--only-section=.text", "m.o", "m.bin"], cwd=work, check=True,
                           env=env)
            symbols = {}
            for line in subprocess.run(["nm", "m.o"], cwd=work, check=True, env=env, capture_output=True,
                                       text=True).stdout.splitlines():
                at, _, name = line.split()
                symbols[name] = int(at, 16)
            gnu = (work / "m.bin").read_bytes()
            ends = [symbols[f"m{k + 1}"] for k in range(len(items) - 1)] + [symbols["mend"]]
            differing = [(mutant.hex(), forms) for k, (mutant, forms) in enumerate(items)
                         if gnu[symbols[f"m{k}"]:ends[k]] != mutant]
        self.assertEqual(differing[:5], [])
        print(f"decoder acceptance: {tried} mutants, {len(accepted)} accepted, all canonical and GNU-equal",
              file=sys.stderr)


class Coverage(unittest.TestCase):
    def test_every_admitted_form_has_a_table_row_a_decoder_case_and_a_conformance_case(self):
        coverage = json.loads((DATA / "FORM_COVERAGE.json").read_text())
        tables = {X: "x86-gnu-as-encodings.json", profile4.RV64: "rv64-gnu-as-encodings.json"}
        for target, name in tables.items():
            rows = json.loads((DATA / name).read_text())["rows"]
            seen = {}
            for group, text, encoded, _ in rows:
                data = bytes.fromhex(encoded) if target == X else int(encoded, 16).to_bytes(4, "little")
                try:
                    for ins in v.decode(target, data + v.RETURN[target], limits=v.V4)[:-1]:
                        seen.setdefault(ins.op, group)
                except ValueError:
                    continue
            entry = coverage[target]
            for op in v.ADMITTED[target]:
                with self.subTest(target=target, op=op):
                    self.assertIn(op, seen, "no GNU table row decodes to this form")
                    self.assertIn(op, entry, "FORM_COVERAGE.json lists no conformance case")
                    self.assertTrue(entry[op]["decoder"] and entry[op]["conformance"])
        conformance = {f[0] for f, _ in forms()}
        listed = {op for op, row in coverage[X].items() if row["conformance"] == "test_machine_code_profile4_conformance"}
        self.assertEqual(listed - conformance, set())


if __name__ == "__main__":
    unittest.main()
