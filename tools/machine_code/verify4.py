"""Independent profile-4 checker: decoder, admission, concrete and SMT machine models, obligations and one query.

Documented in docs/MACHINE_CODE_SYNTHESIS_27.md, Profile 4. Every profile-4 form is decoded here; the profile-2
register forms are decoded by `verify2` on exact one-instruction slices and use its step functions, as `verify3` does.
`verify2` and `verify3` are not changed by profile 4. No encoder or search code is imported.

A kernel is admitted only if every form is admitted for the target and its declared features, x86 immediate shift,
rotate and double-shift counts are 1..w-1, no undefined flag is read, every memory access goes through a register
whose provenance is a pointer into a declared region (static accesses are checked here; dynamic ones are loads and get
obligations), and, when `secret` is declared, no load or store address and no division operand depends on a secret.

The check asks one query, P AND (NOT D OR NOT S OR NOT E): P the conjoined precondition, D specification definedness,
S safe execution (every dynamic access in bounds and aligned, every x86 division free of faults) and E equality of
every result and every final read-write word. Unsat means equivalent. The query is rendered once as SMT-LIB (QF_BV, only
standard operators); Z3 solves that text parsed back, and `second_solver` hands the same bytes to cvc5. A sat model is
replayed concretely before it is reported. This is not a proof of the hardware ISA, of the region assumptions, of
native conformance or of timing.
"""
from __future__ import annotations

from .profile_bounds import MAX_INSTRUCTION_BYTES

from .profile_bounds import WORD_BITS, WORD_SHIFT_MAX

from .costs import VALUES as COSTS

from dataclasses import dataclass
import hashlib

from . import profile4, verify2
from .model import V4_MAX_SELECT_WORDS
from .verify import Instruction, _reg, _require

MASK = (1 << 64) - 1
X86, RV64 = profile4.TARGETS
# Decoder limits, kept here independently of model.py (a test checks the copies are equal): body instructions, the
# return not counted, and code bytes, the return included.
from .profile_bounds import (V4_MAX_BODY_INSTRUCTIONS as MAX_BODY_INSTRUCTIONS,
                             V4_MAX_CODE_BYTES as MAX_CODE_BYTES)
_XREG = verify2._XREG
_RREG = verify2._RREG
REGISTERS = {X86: tuple(_XREG.values()), RV64: tuple(n for n in _RREG.values() if n != "zero")}
FLAGS = verify2.FLAGS
RETURN = {X86: b"\xc3", RV64: bytes.fromhex("67800000")}
CONDITIONS = verify2.CONDITIONS

# --- forms -----------------------------------------------------------------------------------------------------
# Profile-2 forms reused through verify2 (64-bit x86; RV64I).
P2_X86 = (set(verify2._ALU.values()) | set(verify2.IMMEDIATE_OPS) | {"imm", "imul", "movzx", "neg", "lea", "nop"}
          | set(verify2.SETCC) | set(verify2.CMOVCC) | set(verify2._SHIFT.values()))
P2_RV = set(verify2._RV_REGISTER.values()) | set(verify2._RV_IMMEDIATE.values()) | {"slli", "srli", "srai", "nop"}
# New x86 forms, 64-bit and 32-bit; 32-bit forms end in "32".
X86_SHIFTS = ("rol", "ror", "shl", "shr", "sar")
X86_ALU32 = ("add32", "sub32", "and32", "or32", "xor32", "mov32", "adc32", "sbb32", "cmp32", "test32")
X86_LOADS = ("load", "load32", "load16", "load8")
X86_STORES = ("store", "store32", "store16", "store8")
SIZE = {"load": 8, "load32": 4, "load16": 2, "load8": 1, "store": 8, "store32": 4, "store16": 2, "store8": 1}
# RV64 forms beyond profile 2, by encoding.
RV_R = {(0, 1): "sll", (0, 5): "srl",
        (1, 0): "mul", (1, 1): "mulh", (1, 2): "mulhsu", (1, 3): "mulhu", (1, 4): "div", (1, 5): "divu",
        (1, 6): "rem", (1, 7): "remu",
        (0x20, 7): "andn", (0x20, 6): "orn", (0x20, 4): "xnor", (5, 4): "min", (5, 5): "minu", (5, 6): "max",
        (5, 7): "maxu", (0x30, 1): "rol", (0x30, 5): "ror"}
RV_RW = {(0, 0): "addw", (0x20, 0): "subw", (0, 1): "sllw", (0, 5): "srlw", (0x20, 5): "sraw", (1, 0): "mulw",
         (1, 4): "divw", (1, 5): "divuw", (1, 6): "remw", (1, 7): "remuw", (0x30, 1): "rolw", (0x30, 5): "rorw"}
RV_UNARY = {0x600: "clz", 0x601: "ctz", 0x602: "cpop", 0x604: "sext.b", 0x605: "sext.h"}
RV_LOAD = {3: "load", 6: "load32", 5: "load16", 4: "load8"}
RV_STORE = {3: "store", 2: "store32", 1: "store16", 0: "store8"}
# Feature each gated form needs.
FEATURE = {**{op: "bmi2" for op in ("mulx",)}, "adcx": "adx", "adox": "adx", "popcnt": "popcnt", "lzcnt": "lzcnt",
           "tzcnt": "bmi1"}
RV_M = {"mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu", "mulw", "divw", "divuw", "remw", "remuw"}
RV_ZBB = {"andn", "orn", "xnor", "min", "minu", "max", "maxu", "rol", "ror", "rori", "rolw", "rorw", "roriw", "clz",
          "ctz", "cpop", "rev8", "sext.b", "sext.h", "zext.h"}


# Every form the decoder admits, by target: the coverage test requires a GNU as or pinned-binutils table row, a decoder
# case and a conformance case for each (FORM_COVERAGE.json).
ADMITTED = {
    X86: tuple(sorted(P2_X86 | {"rol", "ror", "shld", "shrd", "bswap", "not", "mul", "div", "idiv", "mulx", "adcx",
                                "adox", "popcnt", "lzcnt", "tzcnt", "movzx16", "loadx", "load32x", "load16x", "load8x",
                                "imul32", "neg32", "not32", "bswap32", "mul32", "div32", "idiv32"}
                      | set(X86_LOADS) | set(X86_STORES) | set(X86_ALU32) | {s + "32" for s in X86_SHIFTS})),
    RV64: tuple(sorted(P2_RV | set(RV_R.values()) | set(RV_RW.values()) | set(RV_UNARY.values())
                       | {"rev8", "rori", "roriw", "zext.h", "addiw", "slliw", "srliw", "sraiw"}
                       | set(RV_LOAD.values()) | set(RV_STORE.values()))),
}


@dataclass(frozen=True)
class Limits:
    body_instructions: int
    code_bytes: int


V4 = Limits(MAX_BODY_INSTRUCTIONS, MAX_CODE_BYTES)


class Unsafe(ValueError):
    """A concrete run reached an access or division that S excludes; `kind` and `index` name it."""

    def __init__(self, kind, index):
        super().__init__(f"{kind}:{index}")
        self.kind, self.index = kind, index


# --- x86 decoding ------------------------------------------------------------------------------------------------
class _Bytes:
    def __init__(self, code, at):
        self.code, self.at = code, at

    def byte(self):
        _require(self.at < len(self.code), "TruncatedInstruction")
        self.at += 1
        return self.code[self.at - 1]

    def take(self, count):
        _require(self.at + count <= len(self.code), "TruncatedInstruction")
        self.at += count
        return self.code[self.at - count:self.at]

    def imm(self, count):
        return int.from_bytes(self.take(count), "little", signed=True)


def _memory(rd, mod, rm, x, b):
    """(base, index or None, scale, displacement) of a ModRM memory operand; refuses forms outside the profile."""
    if rm == 4:
        sib = rd.byte()
        scale, index, base = 1 << (sib >> 6), (sib >> 3) & 7, sib & 7
        _require(not (base == 5 and mod == 0), "BaselessAddressRefused")
        _require(index != 4 or x, "NonCanonicalSib")
        base_name, index_name = _reg(_XREG, base + 8 * b), _reg(_XREG, index + 8 * x)
    else:
        _require(not (mod == 0 and rm == 5), "RipRelativeRefused")
        _require(not x, "UnusedRexBits")
        base_name, index_name, scale = _reg(_XREG, rm + 8 * b), None, 1
    if mod == 1:
        displacement = rd.imm(1)
        _require(displacement != 0, "NonCanonicalDisplacement")
    elif mod == 2:
        displacement = rd.imm(4)
        _require(not -128 <= displacement <= 127, "Disp32WhereDisp8Fits")
    else:
        displacement = 0
    return base_name, index_name, scale, displacement


def _modrm(rd):
    m = rd.byte()
    return m >> 6, (m >> 3) & 7, m & 7


def _load_form(op, dst, address):
    base, index, scale, displacement = address
    if index is None:
        return op, (dst, base, displacement)
    return op + "x", (dst, base, index, scale, displacement)


def _store_form(op, address, src):
    base, index, _, displacement = address
    _require(index is None, "DynamicStoreRefused")
    return op, (base, displacement, src)


def _x86_new(code, at):
    """Decode one profile-4 x86 form at `at`, or return None when the bytes are a profile-2 pattern (or nothing)."""
    rd = _Bytes(code, at)
    legacy = None
    if code[at] in (0x66, 0xF3):
        legacy = rd.byte()
    if legacy is None and code[at] == 0xC4:
        return _x86_vex(rd, at)
    rex = 0
    if rd.at < len(code) and WORD_BITS <= code[rd.at] <= 0x4F:
        rex = rd.byte()
    has_rex = rex != 0
    w, r_, x_, b_ = (rex >> 3) & 1, (rex >> 2) & 1, (rex >> 1) & 1, rex & 1
    opcode = rd.byte()
    done = lambda op, operands: Instruction(op, tuple(operands), at, rd.at - at)

    def used(r=False, x=False, b=False, byte_register=False):
        """REX canonicality: every set extension bit is used, and a REX without W is present only when needed."""
        _require((not r_ or r) and (not x_ or x) and (not b_ or b), "UnusedRexBits")
        if has_rex and not w:
            _require(rex & 7 or byte_register, "NonCanonicalRex")

    if legacy == 0x66:
        if w and opcode == 0x0F:
            _require(rd.byte() == 0x38 and rd.byte() == 0xF6, "UnsupportedPrefixOrOpcode")
            mod, reg, rm = _modrm(rd)
            _require(mod == 3, "MemoryOperandRefused")
            used(r=True, b=True)
            return done("adcx", (_reg(_XREG, reg + 8 * r_), _reg(_XREG, rm + 8 * b_)))
        _require(not w and opcode == 0x89, "UnsupportedPrefixOrOpcode")
        mod, reg, rm = _modrm(rd)
        _require(mod != 3, "UnsupportedPrefixOrOpcode")
        address = _memory(rd, mod, rm, x_, b_)
        used(r=True, x=x_, b=True)
        return done(*_store_form("store16", address, _reg(_XREG, reg + 8 * r_)))
    if legacy == 0xF3:
        _require(w and opcode == 0x0F, "UnsupportedPrefixOrOpcode")
        second = rd.byte()
        if second == 0x38:
            _require(rd.byte() == 0xF6, "UnsupportedPrefixOrOpcode")
            op = "adox"
        else:
            _require(second in (0xB8, 0xBC, 0xBD), "UnsupportedPrefixOrOpcode")
            op = {0xB8: "popcnt", 0xBC: "tzcnt", 0xBD: "lzcnt"}[second]
        mod, reg, rm = _modrm(rd)
        _require(mod == 3, "MemoryOperandRefused")
        used(r=True, b=True)
        return done(op, (_reg(_XREG, reg + 8 * r_), _reg(_XREG, rm + 8 * b_)))
    if w:
        if opcode in (0x8B, 0x89):
            mod, reg, rm = _modrm(rd)
            if mod == 3:
                return None
            address = _memory(rd, mod, rm, x_, b_)
            used(r=True, x=x_, b=True)
            data = _reg(_XREG, reg + 8 * r_)
            return done(*(_load_form("load", data, address) if opcode == 0x8B else _store_form("store", address, data)))
        if opcode == 0x0F:
            second = rd.byte()
            if second in (0xB6, 0xB7):
                mod, reg, rm = _modrm(rd)
                if mod == 3:
                    if second == 0xB6:
                        return None
                    used(r=True, b=True)
                    return done("movzx16", (_reg(_XREG, reg + 8 * r_), _reg(_XREG, rm + 8 * b_)))
                address = _memory(rd, mod, rm, x_, b_)
                used(r=True, x=x_, b=True)
                return done(*_load_form("load8" if second == 0xB6 else "load16", _reg(_XREG, reg + 8 * r_), address))
            if 0xC8 <= second <= 0xCF:
                used(b=True)
                return done("bswap", (_reg(_XREG, second - 0xC8 + 8 * b_),))
            if second in (0xA4, 0xA5, 0xAC, 0xAD):
                mod, reg, rm = _modrm(rd)
                _require(mod == 3, "MemoryOperandRefused")
                used(r=True, b=True)
                count = rd.byte() if second in (0xA4, 0xAC) else "cl"
                op = "shld" if second in (0xA4, 0xA5) else "shrd"
                return done(op, (_reg(_XREG, rm + 8 * b_), _reg(_XREG, reg + 8 * r_), count))
            return None
        if opcode in (0xC1, 0xD1, 0xD3):
            mod, field, rm = _modrm(rd)
            if opcode != 0xD3 and field not in (0, 1):
                return None
            _require(mod == 3, "MemoryOperandRefused")
            _require(field in (0, 1, 4, 5, 7), "UnsupportedShift")
            used(b=True)
            dst = _reg(_XREG, rm + 8 * b_)
            count = "cl" if opcode == 0xD3 else 1 if opcode == 0xD1 else rd.byte()
            _require(opcode != 0xC1 or count != 1, "OneBitShiftRequiresD1")
            return done({0: "rol", 1: "ror", 4: "shl", 5: "shr", 7: "sar"}[field], (dst, count))
        if opcode == 0xF7:
            mod, field, rm = _modrm(rd)
            if field == 3:
                return None
            _require(mod == 3, "MemoryOperandRefused")
            _require(field in (0, 2, 4, 6, 7), "UnsupportedGroup3")
            used(b=True)
            dst = _reg(_XREG, rm + 8 * b_)
            if field == 0:
                value = rd.imm(4)
                _require(dst != "rax", "AccumulatorFormRequired")
                return done("test", (dst, value))
            return done({2: "not", 4: "mul", 6: "div", 7: "idiv"}[field], (dst,))
        if opcode == 0xA9:
            used()
            return done("test", ("rax", rd.imm(4)))
        return None
    # No REX.W: 32-bit operand forms, narrow memory forms and byte stores.
    alu = {0x01: "add32", 0x29: "sub32", 0x21: "and32", 0x09: "or32", 0x31: "xor32", 0x89: "mov32", 0x11: "adc32",
           0x19: "sbb32", 0x39: "cmp32", 0x85: "test32"}
    if opcode in alu or opcode == 0x8B:
        mod, reg, rm = _modrm(rd)
        if mod == 3:
            _require(opcode != 0x8B, "NonCanonicalMove")
            used(r=True, b=True)
            return done(alu[opcode], (_reg(_XREG, rm + 8 * b_), _reg(_XREG, reg + 8 * r_)))
        _require(opcode in (0x8B, 0x89), "MemoryOperandRefused")
        address = _memory(rd, mod, rm, x_, b_)
        used(r=True, x=x_, b=True)
        data = _reg(_XREG, reg + 8 * r_)
        return done(*(_load_form("load32", data, address) if opcode == 0x8B else _store_form("store32", address, data)))
    if opcode == 0x88:
        mod, reg, rm = _modrm(rd)
        _require(mod != 3, "MemoryOperandRefused")
        address = _memory(rd, mod, rm, x_, b_)
        source = reg + 8 * r_
        _require(source in (0, 1, 2) or (has_rex and source in (6, 7)) or source >= 8, "ByteRegisterOutsideProfile")
        used(r=True, x=x_, b=True, byte_register=source in (6, 7))
        return done(*_store_form("store8", address, _reg(_XREG, source)))
    if opcode in (0x83, 0x81):
        mod, field, rm = _modrm(rd)
        _require(mod == 3, "MemoryOperandRefused")
        used(b=True)
        dst = _reg(_XREG, rm + 8 * b_)
        if opcode == 0x83:
            value = rd.imm(1)
        else:
            value = rd.imm(4)
            _require(not -128 <= value <= 127, "Imm32WhereImm8Fits")
            _require(dst != "rax", "AccumulatorFormRequired")
        return done(verify2._IMMEDIATE_GROUP[field] + "32", (dst, value))
    if opcode in verify2._ACCUMULATOR:
        _require(not has_rex, "UnusedRexBits")
        value = rd.imm(4)
        _require(not -128 <= value <= 127, "Imm32WhereImm8Fits")
        return done(verify2._ACCUMULATOR[opcode] + "32", ("rax", value))
    if 0xB8 <= opcode <= 0xBF:
        used(b=True)
        return done("mov32", (_reg(_XREG, opcode - 0xB8 + 8 * b_), rd.imm(4)))
    if opcode == 0xA9:
        _require(not has_rex, "UnusedRexBits")
        return done("test32", ("rax", rd.imm(4)))
    if opcode == 0xF7:
        mod, field, rm = _modrm(rd)
        _require(mod == 3, "MemoryOperandRefused")
        _require(field in (0, 2, 3, 4, 6, 7), "UnsupportedGroup3")
        used(b=True)
        dst = _reg(_XREG, rm + 8 * b_)
        if field == 0:
            _require(dst != "rax", "AccumulatorFormRequired")
            return done("test32", (dst, rd.imm(4)))
        return done({2: "not32", 3: "neg32", 4: "mul32", 6: "div32", 7: "idiv32"}[field], (dst,))
    if opcode in (0xC1, 0xD1, 0xD3):
        mod, field, rm = _modrm(rd)
        _require(mod == 3, "MemoryOperandRefused")
        _require(field in (0, 1, 4, 5, 7), "UnsupportedShift")
        used(b=True)
        count = "cl" if opcode == 0xD3 else 1 if opcode == 0xD1 else rd.byte()
        _require(opcode != 0xC1 or count != 1, "OneBitShiftRequiresD1")
        return done({0: "rol", 1: "ror", 4: "shl", 5: "shr", 7: "sar"}[field] + "32", (_reg(_XREG, rm + 8 * b_), count))
    if opcode == 0x0F:
        second = rd.byte()
        if second == 0xAF:
            mod, reg, rm = _modrm(rd)
            _require(mod == 3, "MemoryOperandRefused")
            used(r=True, b=True)
            return done("imul32", (_reg(_XREG, reg + 8 * r_), _reg(_XREG, rm + 8 * b_)))
        if 0xC8 <= second <= 0xCF:
            used(b=True)
            return done("bswap32", (_reg(_XREG, second - 0xC8 + 8 * b_),))
        return None
    return None


def _x86_vex(rd, at):
    """MULX r64a, r64b, r/m64: C4 RXB.00010 W.vvvv.L.11 F6 /r with W=1, L=0, register operands only."""
    rd.byte()
    first, second = rd.byte(), rd.byte()
    _require(first & 0x1F == 2 and second >> 7 == 1 and (second >> 2) & 1 == 0 and second & 3 == 3,
             "UnsupportedVexForm")
    _require(rd.byte() == 0xF6, "UnsupportedVexForm")
    r_, x_, b_ = 1 - (first >> 7 & 1), 1 - (first >> 6 & 1), 1 - (first >> 5 & 1)
    _require(not x_, "UnusedRexBits")
    mod, reg, rm = _modrm(rd)
    _require(mod == 3, "MemoryOperandRefused")
    high, low = _reg(_XREG, reg + 8 * r_), _reg(_XREG, (~second >> 3) & 15)
    _require(high != low, "MulxSameDestinations")
    return Instruction("mulx", (high, low, _reg(_XREG, rm + 8 * b_)), at, rd.at - at)


def _profile2_slice(target, code, at):
    """One profile-2 instruction at `at`: the shortest slice that verify2 decodes as exactly it and a return."""
    for size in range(1, min(MAX_INSTRUCTION_BYTES, len(code) - at) + 1) if target == X86 else (4,):
        try:
            decoded = verify2.decode(verify2.X86 if target == X86 else verify2.RV64, code[at:at + size] + RETURN[target], limits=verify2.BUDGET)
        except ValueError:
            continue
        if len(decoded) == 2 and decoded[0].size == size:
            return Instruction(decoded[0].op, decoded[0].operands, at, size)
    verify2.decode(verify2.X86 if target == X86 else verify2.RV64, code[at:], limits=verify2.BUDGET)  # the profile-2 reason
    raise ValueError("UnsupportedOpcode")


# --- RV64 decoding -----------------------------------------------------------------------------------------------
def _rv_new(word, at):
    """Decode one profile-4 RV64 form, or None for a profile-2 pattern."""
    opcode, rd, funct3, rs1 = word & 0x7F, (word >> 7) & 31, (word >> 12) & 7, (word >> 15) & 31
    rs2, funct7 = (word >> 20) & 31, word >> 25
    done = lambda op, operands: Instruction(op, tuple(operands), at, 4)
    reg = lambda index: _reg(_RREG, index)
    if opcode == 0x03:
        _require(funct3 in RV_LOAD, "UnsupportedMemoryWidth")
        _require(rd != 0, "ZeroWriteHintRefused")
        offset = word >> 20
        return done(RV_LOAD[funct3], (reg(rd), reg(rs1), offset - 0x1000 if offset & 0x800 else offset))
    if opcode == 0x23:
        _require(funct3 in RV_STORE, "UnsupportedMemoryWidth")
        offset = (funct7 << 5) | rd
        return done(RV_STORE[funct3], (reg(rs1), offset - 0x1000 if offset & 0x800 else offset, reg(rs2)))
    if opcode == 0x33 and (funct7, funct3) in RV_R:
        _require(rd != 0, "ZeroWriteHintRefused")
        return done(RV_R[(funct7, funct3)], (reg(rd), reg(rs1), reg(rs2)))
    if opcode == 0x3B:
        _require(rd != 0, "ZeroWriteHintRefused")
        if (funct7, funct3) == (4, 4):
            _require(rs2 == 0, "UnsupportedRegisterInstruction")
            return done("zext.h", (reg(rd), reg(rs1)))
        _require((funct7, funct3) in RV_RW, "UnsupportedRegisterInstruction")
        return done(RV_RW[(funct7, funct3)], (reg(rd), reg(rs1), reg(rs2)))
    if opcode == 0x1B:
        _require(rd != 0, "ZeroWriteHintRefused")
        if funct3 == 0:
            offset = word >> 20
            return done("addiw", (reg(rd), reg(rs1), offset - 0x1000 if offset & 0x800 else offset))
        shapes = {(1, 0): "slliw", (5, 0): "srliw", (5, 0x20): "sraiw", (5, 0x30): "roriw"}
        _require((funct3, funct7) in shapes, "UnsupportedShiftEncoding")
        return done(shapes[(funct3, funct7)], (reg(rd), reg(rs1), rs2))
    if opcode == 0x13 and funct3 in (1, 5):
        immediate = word >> 20
        if funct3 == 1 and immediate in RV_UNARY:
            _require(rd != 0, "ZeroWriteHintRefused")
            return done(RV_UNARY[immediate], (reg(rd), reg(rs1)))
        if funct3 == 5 and immediate == 0x6B8:
            _require(rd != 0, "ZeroWriteHintRefused")
            return done("rev8", (reg(rd), reg(rs1)))
        if funct3 == 5 and immediate >> 6 == 0x18:
            _require(rd != 0, "ZeroWriteHintRefused")
            return done("rori", (reg(rd), reg(rs1), immediate & WORD_SHIFT_MAX))
    return None


def decode(target, code, limits):
    """Consume an entire admitted profile-4 function, including its unique exact return."""
    _require(type(target) is str and target in REGISTERS, "UnsupportedTarget")
    _require(limits is V4, "UnregisteredDecoderLimits")
    _require(type(code) is bytes and 0 < len(code) <= limits.code_bytes, "CodeBytesOutsideProfileBound")
    _require(target == X86 or len(code) % 4 == 0, "UnalignedOrCompressedCode")
    result, at = [], 0
    while at < len(code):
        if code[at:at + len(RETURN[target])] == RETURN[target]:
            _require(at + len(RETURN[target]) == len(code), "ReturnMustBeTerminal")
            result.append(Instruction("ret", (), at, len(RETURN[target])))
            return result
        if target == X86:
            ins = _x86_new(code, at) if code[at] != 0x90 else None
        else:
            ins = _rv_new(int.from_bytes(code[at:at + 4], "little"), at)
        ins = ins or _profile2_slice(target, code, at)
        result.append(ins)
        at += ins.size
        _require(len(result) <= limits.body_instructions, "TooManyBodyInstructions")
    raise ValueError("MissingTerminalReturn")


def form(ins):
    """The palette form of a decoded instruction."""
    return ins.form()


def profile2_form(ins):
    """Whether a decoded x86 instruction is a profile-2 form, whose decoding and semantics are verify2's."""
    return ins.op in P2_X86 and not (ins.op in ("shl", "shr", "sar") and ins.operands[1] == "cl")


# --- effects: reads, writes and flags ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Effects:
    reads: tuple
    writes: tuple
    flag_reads: tuple
    flags_defined: tuple
    flags_undefined: tuple
    keeps_old: bool  # a write that keeps old destination bits (setcc, cmov)


def _x86_effects(ins):
    op, a = ins.op, ins.operands
    E = lambda reads=(), writes=(), fr=(), fd=(), fu=(), keep=False: Effects(tuple(reads), tuple(writes), tuple(fr),
                                                                            tuple(fd), tuple(fu), keep)
    all4 = FLAGS
    if op in ("nop", "ret"):
        return E()
    if profile2_form(ins):
        reads, defined, undefined = verify2.flag_effects(ins)
        if op == "imm" or (op == "mov" and type(a[1]) is int):
            return E(writes=(a[0],))
        if op == "mov":
            return E(reads=(a[1],), writes=(a[0],))
        if op == "lea":
            return E(reads=(a[1], a[2]), writes=(a[0],))
        if op == "movzx":
            return E(reads=(a[1],), writes=(a[0],))
        if op in verify2.SETCC:
            return E(reads=(a[0],), writes=(a[0],), fr=reads, keep=True)
        if op in verify2.CMOVCC:
            return E(reads=(a[0], a[1]), writes=(a[0],), fr=reads, keep=True)
        if op in ("cmp", "test"):
            return E(reads=(a[0],) + ((a[1],) if type(a[1]) is str else ()), fr=reads, fd=defined, fu=undefined)
        sources = (a[0],) + ((a[1],) if len(a) > 1 and type(a[1]) is str else ())
        return E(reads=sources, writes=(a[0],), fr=reads, fd=defined, fu=undefined)
    width32 = op.endswith("32")
    base = op[:-2] if width32 else op
    if base in X86_SHIFTS:
        dst, count = a
        reads = (dst, "rcx") if count == "cl" else (dst,)
        if count == "cl":
            return E(reads=reads, writes=(dst,), fu=("cf", "of") if base in ("rol", "ror") else all4)
        if base in ("rol", "ror"):
            return E(reads=reads, writes=(dst,), fd=("cf", "of") if count == 1 else ("cf",),
                     fu=() if count == 1 else ("of",))
        return E(reads=reads, writes=(dst,), fd=all4 if count == 1 else ("cf", "zf", "sf"),
                 fu=() if count == 1 else ("of",))
    if op in ("shld", "shrd"):
        dst, src, count = a
        if count == "cl":
            return E(reads=(dst, src, "rcx"), writes=(dst,), fu=all4)
        return E(reads=(dst, src), writes=(dst,), fd=all4 if count == 1 else ("cf", "zf", "sf"),
                 fu=() if count == 1 else ("of",))
    if base in ("bswap", "not"):
        return E(reads=(a[0],), writes=(a[0],))
    if base == "neg":
        return E(reads=(a[0],), writes=(a[0],), fd=all4)
    if base == "mul":
        return E(reads=("rax", a[0]), writes=("rax", "rdx"), fd=("cf", "of"), fu=("zf", "sf"))
    if base in ("div", "idiv"):
        return E(reads=("rax", "rdx", a[0]), writes=("rax", "rdx"), fu=all4)
    if op == "mulx":
        return E(reads=("rdx", a[2]), writes=(a[0], a[1]))
    if op in ("adcx", "adox"):
        flag = "cf" if op == "adcx" else "of"
        return E(reads=(a[0], a[1]), writes=(a[0],), fr=(flag,), fd=(flag,))
    if op in ("popcnt", "lzcnt", "tzcnt"):
        return E(reads=(a[1],), writes=(a[0],), fd=all4 if op == "popcnt" else ("cf", "zf"),
                 fu=() if op == "popcnt" else ("of", "sf"))
    if op == "movzx16":
        return E(reads=(a[1],), writes=(a[0],))
    if op == "imul32":
        return E(reads=(a[0], a[1]), writes=(a[0],), fd=("cf", "of"), fu=("zf", "sf"))
    if base in ("add", "sub", "and", "or", "xor", "adc", "sbb", "cmp", "test", "mov") and (width32 or op == "test"):
        source = (a[1],) if type(a[1]) is str else ()
        if base == "mov":
            return E(reads=source, writes=(a[0],))
        reads = ("cf",) if base in ("adc", "sbb") else ()
        writes = () if base in ("cmp", "test") else (a[0],)
        return E(reads=(a[0],) + source, writes=writes, fr=reads, fd=all4)
    if op in X86_LOADS or op[:-1] in X86_LOADS:
        indexed = op.endswith("x")
        return E(reads=(a[1], a[2]) if indexed else (a[1],), writes=(a[0],))
    if op in X86_STORES:
        return E(reads=(a[0], a[2]))
    raise ValueError("InternalForm:" + op)


def _rv_effects(ins):
    op, a = ins.op, ins.operands
    if op in ("nop", "ret"):
        return Effects((), (), (), (), (), False)
    if op in X86_LOADS:
        return Effects((a[1],), (a[0],), (), (), (), False)
    if op in X86_STORES:
        return Effects((a[0], a[2]), (), (), (), (), False)
    sources = tuple(x for x in a[1:] if type(x) is str)
    return Effects(sources, (a[0],), (), (), (), False)


def effects(target, ins):
    return _x86_effects(ins) if target == X86 else _rv_effects(ins)


# --- admission ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Access:
    """How one memory instruction reaches its region: a static byte offset, or a dynamic one (offset None)."""
    region: str
    offset: int | None
    size: int
    store: bool


def _palette(problem):
    grammar = problem["grammar"]
    return None if grammar == "admitted" else {tuple(item) for item in grammar}


def _feature(target, op):
    if target == X86:
        return FEATURE.get(op)
    return "m" if op in RV_M else "zbb" if op in RV_ZBB else None


def _image_spans(problem, region):
    """[(offset, end)] of the tables a constant region places."""
    tables = {t["name"]: t for t in problem["tables"]}
    return [(offset, offset + tables[name]["width"] // 8 * len(tables[name]["entries"])) for name, offset in region["layout"]]


def _static_in(problem, region, offset, size):
    if region["access"] == "constant":
        return any(start <= offset and offset + size <= end for start, end in _image_spans(problem, region))
    return 0 <= offset and offset + size <= 8 * region["words"]


def admit(problem, instructions):
    """Static admission in program order. Returns one Access per memory instruction, by instruction index."""
    target = problem["target"]
    palette = _palette(problem)
    features = set(problem["features"])
    regions = {r["name"]: r for r in problem["regions"]}
    pointer = {r["base"]: (r["name"], 0) for r in problem["regions"]}  # register -> (region, static offset or None)
    defined = set(FLAGS)
    accesses = {}
    selected = 0  # words the dynamic loads select through (model.V4_MAX_SELECT_WORDS)
    for k, ins in enumerate(instructions[:-1]):
        op, a = ins.op, ins.operands
        if palette is not None:
            _require(tuple(ins.form()) in palette, "InstructionOutsideGrammar")
        need = _feature(target, op)
        _require(need is None or need in features, "FeatureNotDeclared")
        if target == X86:
            base = op[:-2] if op.endswith("32") else op
            width = 32 if op.endswith("32") else WORD_BITS
            if base in X86_SHIFTS and type(a[1]) is int:
                _require(1 <= a[1] < width, "ShiftCountNotCanonical")
            if op in ("shld", "shrd") and type(a[2]) is int:
                _require(1 <= a[2] < WORD_BITS, "ShiftCountNotCanonical")
            eff = _x86_effects(ins)
            _require(set(eff.flag_reads) <= defined, "ReadsUndefinedFlag")
            defined = (defined | set(eff.flags_defined)) - set(eff.flags_undefined)
        else:
            eff = _rv_effects(ins)
        # memory access through a pointer register
        if op in X86_LOADS or op in X86_STORES or op.endswith("x") and op[:-1] in X86_LOADS:
            store = op in X86_STORES
            base_register = a[0] if store else a[1]
            _require(base_register in pointer, "MemoryBaseNotAPointer")
            region_name, static = pointer[base_register]
            region = regions[region_name]
            size = SIZE[op[:-1] if op.endswith("x") else op]
            displacement = a[1] if store else a[-1]
            indexed = op.endswith("x")
            if indexed:
                _require(a[2] not in pointer, "PointerAsIndexRefused")
            if store:
                _require(region["access"] != "constant", "StoreToConstantRegion")
                _require(region["access"] == "read-write", "StoreToReadOnlyRegion")
                _require(static is not None and not indexed, "DynamicStoreRefused")
            if static is not None and not indexed:
                offset = static + displacement
                _require(offset % size == 0, "MisalignedAccess")
                _require(_static_in(problem, region, offset, size), "DisplacementOutsideRegion")
                accesses[k] = Access(region_name, offset, size, store)
            else:
                accesses[k] = Access(region_name, None, size, store)
                selected += (profile4.image_bytes(problem, region) // 8 if region["access"] == "constant"
                             else region["words"])
                _require(selected <= V4_MAX_SELECT_WORDS, "SelectionBoundExceeded")
        # provenance of every written register
        new = {}
        if target == X86 and op == "mov" and type(a[1]) is str:
            new[a[0]] = pointer.get(a[1])
        elif target == X86 and op == "lea":
            new[a[0]] = (pointer[a[1]][0], None) if a[1] in pointer and a[2] not in pointer else None
        elif target == X86 and op in ("add", "sub") and a[0] in pointer:
            region_name, static = pointer[a[0]]
            if type(a[1]) is int:
                new[a[0]] = (region_name, None if static is None else static + (a[1] if op == "add" else -a[1]))
            else:
                new[a[0]] = (region_name, None) if op == "add" and a[1] not in pointer else None
        elif target == RV64 and op == "add":
            left, right = pointer.get(a[1]), pointer.get(a[2])
            new[a[0]] = ((left or right)[0], None) if (left is None) != (right is None) else None
        elif target == RV64 and op == "addi" and a[1] in pointer:
            region_name, static = pointer[a[1]]
            new[a[0]] = (region_name, None if static is None else static + a[2])
        for register in eff.writes:
            if register not in new:
                new[register] = None
        for register, value in new.items():
            if value is None:
                pointer.pop(register, None)
            else:
                pointer[register] = value
    return accesses


def secret_addresses(problem, instructions, accesses):
    """The taint pass for `secret`: None when no address or division operand depends on a secret, else the reason."""
    secret = set(problem["secret"])
    if not secret:
        return None
    target = problem["target"]
    inputs, bases = profile4.registers(problem)
    tainted = {register for name, register in inputs.items() if name in secret}
    flags = set()
    words = {r["name"]: [r["name"] in secret] * r["words"] for r in problem["regions"] if r["access"] != "constant"}
    words.update({r["name"]: [False] * (profile4.image_bytes(problem, r) // 8)
                  for r in problem["regions"] if r["access"] == "constant"})
    divisions = {"div", "idiv", "div32", "idiv32"} if target == X86 else \
        {"div", "divu", "rem", "remu", "divw", "divuw", "remw", "remuw"}
    for k, ins in enumerate(instructions[:-1]):
        op, a = ins.op, ins.operands
        eff = effects(target, ins)
        if k in accesses:
            access = accesses[k]
            store = access.store
            address_registers = [a[0]] if store else [a[1]] + ([a[2]] if op.endswith("x") else [])
            if any(r in tainted for r in address_registers):
                return f"SecretDependentAddress:{k}"
            if store:
                value = a[2] in tainted
                index = access.offset // 8
                old = words[access.region][index] if access.size < 8 else False
                words[access.region][index] = value or old
                continue
            value = (words[access.region][access.offset // 8] if access.offset is not None
                     else any(words[access.region]))
            tainted.discard(a[0])
            if value:
                tainted.add(a[0])
            continue
        if op in divisions and any(r in tainted for r in eff.reads):
            return f"SecretDependentDivision:{k}"
        source = any(r in tainted for r in eff.reads) or any(f in flags for f in eff.flag_reads)
        zero = (op in ("xor", "sub", "xor32", "sub32") and len(a) == 2 and a[0] == a[1]) or \
               (target == RV64 and op in ("xor", "sub") and a[1] == a[2])
        if zero:
            source = False
        for register in eff.writes:
            keep = eff.keeps_old and register in tainted
            tainted.discard(register)
            if source or keep:
                tainted.add(register)
        for flag in tuple(eff.flags_defined) + tuple(eff.flags_undefined):
            flags.discard(flag)
            if source:
                flags.add(flag)
    return None


# --- semantics: one implementation over two algebras ----------------------------------------------------------
def _mask(width):
    return (1 << width) - 1


def _signed(value, width):
    return value - (1 << width) if value >> (width - 1) & 1 else value


class Concrete:
    """Python integers of explicit widths; Python booleans for flags and conditions."""

    smt = False

    def k(self, value, width): return value & _mask(width)
    def numeral(self, a): return a
    def add(self, a, b, w): return (a + b) & _mask(w)
    def sub(self, a, b, w): return (a - b) & _mask(w)
    def mul(self, a, b, w): return (a * b) & _mask(w)
    def band(self, a, b, w): return a & b
    def bor(self, a, b, w): return a | b
    def bxor(self, a, b, w): return a ^ b
    def bnot(self, a, w): return ~a & _mask(w)
    def shl(self, a, n, w): return (a << n) & _mask(w) if n < w else 0
    def lshr(self, a, n, w): return a >> n if n < w else 0
    def ashr(self, a, n, w): return (_signed(a, w) >> min(n, w)) & _mask(w)
    def extract(self, a, hi, lo): return (a >> lo) & _mask(hi - lo + 1)
    def zext(self, a, w_from, w_to): return a
    def sext(self, a, w_from, w_to): return _signed(a, w_from) & _mask(w_to)
    def concat(self, hi, lo, w_lo): return (hi << w_lo) | lo
    def ite(self, c, a, b): return a if c else b
    def eq(self, a, b): return a == b
    def ult(self, a, b): return a < b
    def ule(self, a, b): return a <= b
    def slt(self, a, b, w): return _signed(a, w) < _signed(b, w)
    def bit(self, a, k): return bool(a >> k & 1)
    def word(self, c, w): return 1 if c else 0
    def true(self): return True
    def false(self): return False
    def not_(self, c): return not c
    def and_(self, *c): return all(c)
    def or_(self, *c): return any(c)
    def xor_(self, a, b): return bool(a) != bool(b)

    def udiv(self, a, b, w): return _mask(w) if b == 0 else a // b
    def urem(self, a, b, w): return a if b == 0 else a % b

    def sdiv(self, a, b, w):
        """SMT-LIB bvsdiv, including its value at a zero divisor."""
        sa, sb = _signed(a, w), _signed(b, w)
        q = self.udiv(abs(sa) & _mask(w), abs(sb) & _mask(w), w)
        return q if (sa < 0) == (sb < 0) else -q & _mask(w)

    def srem(self, a, b, w):
        """SMT-LIB bvsrem: the remainder takes the dividend's sign."""
        sa, sb = _signed(a, w), _signed(b, w)
        r = self.urem(abs(sa) & _mask(w), abs(sb) & _mask(w), w)
        return r if sa >= 0 else -r & _mask(w)


class Symbolic:
    """Z3 bit-vector terms in one context; Z3 Booleans for flags and conditions."""

    smt = True

    def __init__(self, z, context):
        self.z, self.c = z, context

    def k(self, value, width): return self.z.BitVecVal(value & _mask(width), width, ctx=self.c)
    def numeral(self, a): return a.as_long() if self.z.is_bv_value(a) else None
    def add(self, a, b, w): return a + b
    def sub(self, a, b, w): return a - b
    def mul(self, a, b, w): return a * b
    def band(self, a, b, w): return a & b
    def bor(self, a, b, w): return a | b
    def bxor(self, a, b, w): return a ^ b
    def bnot(self, a, w): return ~a
    def shl(self, a, n, w): return a << n
    def lshr(self, a, n, w): return self.z.LShR(a, n)
    def ashr(self, a, n, w): return a >> n
    def extract(self, a, hi, lo): return self.z.Extract(hi, lo, a)
    def zext(self, a, w_from, w_to): return a if w_to == w_from else self.z.ZeroExt(w_to - w_from, a)
    def sext(self, a, w_from, w_to): return a if w_to == w_from else self.z.SignExt(w_to - w_from, a)
    def concat(self, hi, lo, w_lo): return self.z.Concat(hi, lo)
    def ite(self, c, a, b): return self.z.If(c, a, b)

    def select(self, c, a, b):
        """If(c, a, b) for bit-vectors through the C API (z3.If's coercions cost about four times as much); Z3 itself
        refuses operands of different sorts."""
        return self.z.BitVecRef(self.z.Z3_mk_ite(self.c.ref(), c.as_ast(), a.as_ast(), b.as_ast()), self.c)

    def eq(self, a, b): return a == b
    def ult(self, a, b): return self.z.ULT(a, b)
    def ule(self, a, b): return self.z.ULE(a, b)
    def slt(self, a, b, w): return a < b
    def bit(self, a, k): return self.z.Extract(k, k, a) == self.z.BitVecVal(1, 1, ctx=self.c)
    def word(self, c, w): return self.z.If(c, self.k(1, w), self.k(0, w))
    def true(self): return self.z.BoolVal(True, ctx=self.c)
    def false(self): return self.z.BoolVal(False, ctx=self.c)
    def not_(self, c): return self.z.Not(c)
    def and_(self, *c): return self.z.And(*c) if c else self.true()
    def or_(self, *c): return self.z.Or(*c) if c else self.false()
    def xor_(self, a, b): return self.z.Xor(a, b)
    def udiv(self, a, b, w): return self.z.UDiv(a, b)
    def urem(self, a, b, w): return self.z.URem(a, b)
    def sdiv(self, a, b, w): return a / b
    def srem(self, a, b, w): return self.z.SRem(a, b)


def _complement(alg, c, w):
    """w - c, as a numeral when c is one (an immediate count), so that the term is the one the specification's rotate
    builds for a constant amount: Z3 then shares the two, and the second solver needs no constant folding."""
    n = alg.numeral(c)
    return alg.k(w - n, w) if n is not None else alg.sub(alg.k(w, w), c, w)


def rotate_left(alg, a, c, w):
    """a rotated left by c, 0 <= c < w, from ordinary shifts: (a << c) | lshr(a, w - c); a shift by w gives 0."""
    return alg.bor(alg.shl(a, c, w), alg.lshr(a, _complement(alg, c, w), w), w)


def rotate_right(alg, a, c, w):
    return alg.bor(alg.lshr(a, c, w), alg.shl(a, _complement(alg, c, w), w), w)


def mux(alg, words, index, width=WORD_BITS):
    """The word at `index` (a 64-bit value) of a list: a balanced ite tree on the low ceil(log2(len)) index bits, so an
    index past the list selects a padding 0 below the next power of two and aliases above it; every caller pairs the
    selection with an obligation that rules such indices out."""
    if not alg.smt:
        return words[index] if index < len(words) else 0
    layer, bit = list(words), 0
    while len(layer) > 1:
        if len(layer) % 2:
            layer.append(alg.k(0, width))
        select = alg.bit(index, bit)
        layer = [alg.select(select, layer[j + 1], layer[j]) for j in range(0, len(layer), 2)]
        bit += 1
    return layer[0]


@dataclass
class State:
    r: dict
    f: dict
    m: dict
    bases: dict  # region -> base pointer value
    safe: list  # (instruction index, kind, condition): S
    concrete: bool


def narrow_load(alg, word, offset, size):
    """zero_extend_64(extract(8*size-1, 0, lshr(word, 8*(offset & 7)))); for a numeral offset the shift is a numeral,
    and none at all for a whole word, so a static whole-word load is the word's own term."""
    n = alg.numeral(offset)
    if n is not None:
        shifted = word if n & 7 == 0 else alg.lshr(word, alg.k(8 * (n & 7), WORD_BITS), WORD_BITS)
    else:
        shifted = alg.lshr(word, alg.shl(alg.band(offset, alg.k(7, WORD_BITS), WORD_BITS), alg.k(3, WORD_BITS), WORD_BITS), WORD_BITS)
    return shifted if size == 8 else alg.zext(alg.extract(shifted, 8 * size - 1, 0), 8 * size, WORD_BITS)


def narrow_store(alg, word, offset, size, source):
    """v = zext64(low 8*size bits of source); mask = ((1 << 8*size) - 1) << shift; (word & ~mask) | (v << shift). The
    offset is static, so ~mask and the shift are numerals (and a zero shift is left out)."""
    if size == 8:
        return source
    shift = 8 * (offset & 7)
    value = alg.zext(alg.extract(source, 8 * size - 1, 0), 8 * size, WORD_BITS)
    keep = alg.k(~(_mask(8 * size) << shift), WORD_BITS)
    return alg.bor(alg.band(word, keep, WORD_BITS), value if shift == 0 else alg.shl(value, alg.k(shift, WORD_BITS), WORD_BITS), WORD_BITS)


def _in_bounds(alg, problem, region, offset, size):
    """S for one dynamic access: inside its region (inside one table span for a constant region), without wrap."""
    if region["access"] == "constant":
        spans = [(start, end) for start, end in _image_spans(problem, region) if end - start >= size]
        inside = alg.or_(*[alg.and_(alg.ule(alg.k(start, WORD_BITS), offset),
                                    alg.ule(alg.sub(offset, alg.k(start, WORD_BITS), WORD_BITS), alg.k(end - start - size, WORD_BITS)))
                           for start, end in spans])
    else:
        inside = alg.ule(offset, alg.k(8 * region["words"] - size, WORD_BITS))
    return alg.and_(inside, alg.eq(alg.band(offset, alg.k(size - 1, WORD_BITS), WORD_BITS), alg.k(0, WORD_BITS)))


def _memory_step(alg, problem, k, ins, st, access):
    a = ins.operands
    region = {r["name"]: r for r in problem["regions"]}[access.region]
    words = st.m[access.region]
    if access.store:
        index = access.offset // 8
        words[index] = narrow_store(alg, words[index], access.offset, access.size, st.r[a[2]])
        return
    if access.offset is not None:
        st.r[a[0]] = narrow_load(alg, words[access.offset // 8], alg.k(access.offset, WORD_BITS), access.size)
        return
    offset = alg.add(alg.sub(st.r[a[1]], st.bases[access.region], WORD_BITS), alg.k(a[-1], WORD_BITS), WORD_BITS)
    if ins.op.endswith("x"):
        offset = alg.add(offset, alg.mul(st.r[a[2]], alg.k(a[3], WORD_BITS), WORD_BITS), WORD_BITS)
    safe = _in_bounds(alg, problem, region, offset, access.size)
    if st.concrete:
        if not safe:
            raise Unsafe("UnsafeMemoryAccess", k)
    else:
        st.safe.append((k, "UnsafeMemoryAccess", safe))
    word = mux(alg, words, alg.lshr(offset, alg.k(3, WORD_BITS), WORD_BITS))
    st.r[a[0]] = narrow_load(alg, word, offset, access.size)


def word_result(alg, base, left, right, carry, w):
    """The w-bit result of add, adc, sub or sbb as a plain sum or difference (carry is a flag value or None).

    It equals the low w bits of the (w + 1)-bit total, but matches the specification's bvadd and bvsub term for term:
    Z3 normalizes either form to one term, cvc5 does not."""
    value = alg.add(left, right, w) if base in ("add", "adc") else alg.sub(left, right, w)
    if carry is None:
        return value
    return (alg.add if base in ("add", "adc") else alg.sub)(value, alg.word(carry, w), w)


def _x86_alu(alg, base, left, right, carry, w):
    """(result, cf, of) of add/adc/sub/sbb/cmp at width w; carry is a flag value or None."""
    one = alg.word(carry, w + 1) if carry is not None else alg.k(0, w + 1)
    result = word_result(alg, base, left, right, carry, w)
    if base in ("add", "adc"):
        total = alg.add(alg.add(alg.zext(left, w, w + 1), alg.zext(right, w, w + 1), w + 1), one, w + 1)
        of = alg.bit(alg.band(alg.bxor(left, result, w), alg.bxor(right, result, w), w), w - 1)
        return result, alg.bit(total, w), of
    cf = alg.ult(alg.zext(left, w, w + 1), alg.add(alg.zext(right, w, w + 1), one, w + 1))
    of = alg.bit(alg.band(alg.bxor(left, right, w), alg.bxor(left, result, w), w), w - 1)
    return result, cf, of


def _set_zs(alg, f, result, w):
    f["zf"] = alg.eq(result, alg.k(0, w))
    f["sf"] = alg.bit(result, w - 1)


def _x86_step(alg, problem, k, ins, st, access):
    """One profile-4 x86 instruction; profile-2 64-bit forms go to verify2's step functions."""
    op, a = ins.op, ins.operands
    r, f = st.r, st.f
    if op == "nop":
        return
    if access is not None:
        return _memory_step(alg, problem, k, ins, st, access)
    if profile2_form(ins):
        if alg.smt:
            # verify2 forms the result of add, adc, sub and sbb as the low half of a 65-bit total; the same value is
            # put back as a plain sum or difference (word_result), and verify2's flags are kept.
            plain = None
            if op in ("add", "adc", "sub", "sbb") and (op in ("add", "sub") or f["cf"] is not None):
                right = r[a[1]] if type(a[1]) is str else alg.k(a[1], WORD_BITS)
                plain = word_result(alg, op, r[a[0]], right, f["cf"] if op in ("adc", "sbb") else None, WORD_BITS)
            verify2._x86_smt(alg.z, ins, r, f, alg.c)
            if plain is not None:
                r[a[0]] = plain
        else:
            verify2._x86_concrete(ins, r, f)
        return
    w = 32 if op.endswith("32") else WORD_BITS
    base = op[:-2] if w == 32 else op
    low = (lambda v: alg.extract(v, 31, 0)) if w == 32 else (lambda v: v)
    put = (lambda name, v: r.__setitem__(name, alg.zext(v, 32, WORD_BITS))) if w == 32 else r.__setitem__
    if base in X86_SHIFTS:
        dst, count = a
        value = low(r[dst])
        if count == "cl":
            c = alg.band(low(r["rcx"]) if w == 32 else r["rcx"], alg.k(w - 1, w), w)
        else:
            c = alg.k(count, w)
        if base == "rol":
            result = rotate_left(alg, value, c, w)
        elif base == "ror":
            result = rotate_right(alg, value, c, w)
        elif base == "shl":
            result = alg.shl(value, c, w)
        elif base == "shr":
            result = alg.lshr(value, c, w)
        else:
            result = alg.ashr(value, c, w)
        put(dst, result)  # a masked count of 0 leaves the value; a 32-bit form still zeroes the upper half
        if count == "cl":
            for flag in (("cf", "of") if base in ("rol", "ror") else FLAGS):
                f[flag] = None
            return
        if base == "rol":
            f["cf"] = alg.bit(result, 0)
            f["of"] = alg.xor_(alg.bit(result, w - 1), f["cf"]) if count == 1 else None
        elif base == "ror":
            f["cf"] = alg.bit(result, w - 1)
            f["of"] = alg.xor_(alg.bit(result, w - 1), alg.bit(result, w - 2)) if count == 1 else None
        else:
            f["cf"] = alg.bit(value, w - count) if base == "shl" else alg.bit(value, count - 1)
            if count == 1:
                f["of"] = (alg.xor_(alg.bit(result, w - 1), f["cf"]) if base == "shl"
                           else alg.bit(value, w - 1) if base == "shr" else alg.false())
            else:
                f["of"] = None
            _set_zs(alg, f, result, w)
        return
    if op in ("shld", "shrd"):
        dst, src, count = a
        d, s = r[dst], r[src]
        c = alg.band(r["rcx"], alg.k(WORD_SHIFT_MAX, WORD_BITS), WORD_BITS) if count == "cl" else alg.k(count, WORD_BITS)
        back = alg.sub(alg.k(WORD_BITS, WORD_BITS), c, WORD_BITS)
        if op == "shld":
            result = alg.bor(alg.shl(d, c, WORD_BITS), alg.lshr(s, back, WORD_BITS), WORD_BITS)
        else:
            result = alg.bor(alg.lshr(d, c, WORD_BITS), alg.shl(s, back, WORD_BITS), WORD_BITS)
        r[dst] = alg.ite(alg.eq(c, alg.k(0, WORD_BITS)), d, result)
        if count == "cl":
            for flag in FLAGS:
                f[flag] = None
            return
        f["cf"] = alg.bit(d, WORD_BITS - count) if op == "shld" else alg.bit(d, count - 1)
        f["of"] = alg.xor_(alg.bit(result, WORD_SHIFT_MAX), alg.bit(d, WORD_SHIFT_MAX)) if count == 1 else None
        _set_zs(alg, f, result, WORD_BITS)
        return
    if base == "bswap":
        value = low(r[a[0]])
        nbytes = w // 8
        result = alg.extract(value, 7, 0)
        for j in range(1, nbytes):
            result = alg.concat(result, alg.extract(value, 8 * j + 7, 8 * j), 8)
        put(a[0], result)
        return
    if base == "not":
        put(a[0], alg.bnot(low(r[a[0]]), w))
        return
    if base == "neg":
        value = low(r[a[0]])
        result = alg.sub(alg.k(0, w), value, w)
        f["cf"] = alg.not_(alg.eq(value, alg.k(0, w)))
        f["of"] = alg.eq(value, alg.k(1 << (w - 1), w))
        _set_zs(alg, f, result, w)
        put(a[0], result)
        return
    if base == "mul":
        product = alg.mul(alg.zext(low(r["rax"]), w, 2 * w), alg.zext(low(r[a[0]]), w, 2 * w), 2 * w)
        high = alg.extract(product, 2 * w - 1, w)
        put("rax", alg.extract(product, w - 1, 0))
        put("rdx", high)
        f["cf"] = f["of"] = alg.not_(alg.eq(high, alg.k(0, w)))
        f["zf"] = f["sf"] = None
        return
    if base in ("div", "idiv"):
        divisor, high, low_half = low(r[a[0]]), low(r["rdx"]), low(r["rax"])
        dividend = alg.concat(high, low_half, w)
        if base == "div":
            safe = alg.ult(high, divisor)
            wide = alg.zext(divisor, w, 2 * w)
            quotient, remainder = alg.udiv(dividend, wide, 2 * w), alg.urem(dividend, wide, 2 * w)
            # On every state without a fault (divisor nonzero), a zero high half makes the quotient and remainder the
            # w-bit ones; stating that case lets the solver avoid a 2w-bit divider when rdx was zeroed.
            narrow = alg.eq(high, alg.k(0, w))
            short_q, short_r = alg.udiv(low_half, divisor, w), alg.urem(low_half, divisor, w)
        else:
            wide = alg.sext(divisor, w, 2 * w)
            quotient, remainder = alg.sdiv(dividend, wide, 2 * w), alg.srem(dividend, wide, 2 * w)
            fits = alg.eq(alg.sext(alg.extract(quotient, w - 1, 0), w, 2 * w), quotient)
            safe = alg.and_(alg.not_(alg.eq(divisor, alg.k(0, w))), fits)
            # Without a fault, a high half that is the sign extension of the low half gives the w-bit signed results
            # (MIN / -1 faults, so its wrapped w-bit value never matters).
            narrow = alg.eq(high, alg.ashr(low_half, alg.k(w - 1, w), w))
            short_q, short_r = alg.sdiv(low_half, divisor, w), alg.srem(low_half, divisor, w)
        if st.concrete:
            if not safe:
                raise Unsafe("DivideFault", k)
        else:
            st.safe.append((k, "DivideFault", safe))
        put("rax", alg.ite(narrow, short_q, alg.extract(quotient, w - 1, 0)))
        put("rdx", alg.ite(narrow, short_r, alg.extract(remainder, w - 1, 0)))
        for flag in FLAGS:
            f[flag] = None
        return
    if op == "mulx":
        product = alg.mul(alg.zext(r["rdx"], WORD_BITS, 128), alg.zext(r[a[2]], WORD_BITS, 128), 128)
        r[a[1]] = alg.extract(product, WORD_SHIFT_MAX, 0)
        r[a[0]] = alg.extract(product, 127, WORD_BITS)
        return
    if op in ("adcx", "adox"):
        flag = "cf" if op == "adcx" else "of"
        _require(f[flag] is not None, "ReadsUndefinedFlag")
        total = alg.add(alg.add(alg.zext(r[a[0]], WORD_BITS, 65), alg.zext(r[a[1]], WORD_BITS, 65), 65), alg.word(f[flag], 65), 65)
        r[a[0]] = alg.extract(total, WORD_SHIFT_MAX, 0)
        f[flag] = alg.bit(total, WORD_BITS)
        return
    if op in ("popcnt", "lzcnt", "tzcnt"):
        src = r[a[1]]
        zero = alg.eq(src, alg.k(0, WORD_BITS))
        if op == "popcnt":
            result = alg.k(0, WORD_BITS)
            for j in range(WORD_BITS):
                result = alg.add(result, alg.zext(alg.extract(src, j, j), 1, WORD_BITS), WORD_BITS)
            f.update(cf=alg.false(), of=alg.false(), sf=alg.false(), zf=zero)
        else:
            result = alg.k(WORD_BITS, WORD_BITS)
            bits = range(WORD_BITS) if op == "lzcnt" else range(WORD_SHIFT_MAX, -1, -1)
            for j in bits:  # the last assignment wins: the highest set bit for lzcnt, the lowest for tzcnt
                position = WORD_SHIFT_MAX - j if op == "lzcnt" else j
                result = alg.ite(alg.bit(src, j), alg.k(position, WORD_BITS), result)
            f.update(cf=zero, zf=alg.eq(result, alg.k(0, WORD_BITS)), of=None, sf=None)
        r[a[0]] = result
        return
    if op == "movzx16":
        r[a[0]] = alg.zext(alg.extract(r[a[1]], 15, 0), 16, WORD_BITS)
        return
    if op == "imul32":
        product = alg.mul(alg.sext(low(r[a[0]]), 32, WORD_BITS), alg.sext(low(r[a[1]]), 32, WORD_BITS), WORD_BITS)
        result = alg.extract(product, 31, 0)
        overflow = alg.not_(alg.eq(alg.sext(result, 32, WORD_BITS), product))
        f.update(cf=overflow, of=overflow, zf=None, sf=None)
        put(a[0], result)
        return
    if base in ("add", "sub", "and", "or", "xor", "adc", "sbb", "cmp", "test", "mov"):
        dst, src = a
        left = low(r[dst])
        right = low(r[src]) if type(src) is str else alg.k(src, w)
        if base == "mov":
            put(dst, right)
            return
        if base in ("add", "adc", "sub", "sbb", "cmp"):
            carry = f["cf"] if base in ("adc", "sbb") else None
            if base in ("adc", "sbb"):
                _require(carry is not None, "ReadsUndefinedFlag")
            result, cf, of = _x86_alu(alg, "add" if base in ("add", "adc") else "sub", left, right, carry, w)
        else:
            result = (alg.band if base in ("and", "test") else alg.bor if base == "or" else alg.bxor)(left, right, w)
            cf, of = alg.false(), alg.false()
        f.update(cf=cf, of=of)
        _set_zs(alg, f, result, w)
        if base not in ("cmp", "test"):
            put(dst, result)
        return
    raise ValueError("InternalForm:" + op)


def _rv_step(alg, problem, k, ins, st, access):
    op, a = ins.op, ins.operands
    r = st.r
    if op == "nop":
        return
    if access is not None:
        return _memory_step(alg, problem, k, ins, st, access)
    if op in P2_RV:
        if alg.smt:
            verify2._rv_smt(alg.z, ins, r, alg.c)
        else:
            verify2._rv_concrete(ins, r)
        return
    w = WORD_BITS
    sext32 = lambda v: alg.sext(v, 32, WORD_BITS)
    lo = lambda v: alg.extract(v, 31, 0)
    x = r[a[1]]
    y = r[a[2]] if len(a) > 2 and type(a[2]) is str else None
    if op in ("sll", "srl"):
        c = alg.band(y, alg.k(WORD_SHIFT_MAX, WORD_BITS), WORD_BITS)
        value = alg.shl(x, c, w) if op == "sll" else alg.lshr(x, c, w)
    elif op in ("addw", "subw"):
        value = sext32((alg.add if op == "addw" else alg.sub)(lo(x), lo(y), 32))
    elif op in ("sllw", "srlw", "sraw"):
        c = alg.band(lo(y), alg.k(31, 32), 32)
        value = sext32({"sllw": alg.shl, "srlw": alg.lshr, "sraw": alg.ashr}[op](lo(x), c, 32))
    elif op == "addiw":
        value = sext32(alg.add(lo(x), alg.k(a[2], 32), 32))
    elif op in ("slliw", "srliw", "sraiw"):
        value = sext32({"slliw": alg.shl, "srliw": alg.lshr, "sraiw": alg.ashr}[op](lo(x), alg.k(a[2], 32), 32))
    elif op == "mul":
        value = alg.mul(x, y, w)
    elif op in ("mulh", "mulhu", "mulhsu"):
        ex = alg.sext if op in ("mulh", "mulhsu") else alg.zext
        ey = alg.sext if op == "mulh" else alg.zext
        value = alg.extract(alg.mul(ex(x, WORD_BITS, 128), ey(y, WORD_BITS, 128), 128), 127, WORD_BITS)
    elif op in ("div", "divu", "rem", "remu"):
        zero = alg.eq(y, alg.k(0, w))
        if op == "div":
            value = alg.ite(zero, alg.k(MASK, w), alg.sdiv(x, y, w))
        elif op == "divu":
            value = alg.udiv(x, y, w)
        elif op == "rem":
            value = alg.srem(x, y, w)
        else:
            value = alg.urem(x, y, w)
    elif op == "mulw":
        value = sext32(alg.mul(lo(x), lo(y), 32))
    elif op in ("divw", "divuw", "remw", "remuw"):
        p, q = lo(x), lo(y)
        if op == "divw":
            value = sext32(alg.ite(alg.eq(q, alg.k(0, 32)), alg.k(_mask(32), 32), alg.sdiv(p, q, 32)))
        else:
            value = sext32({"divuw": alg.udiv, "remw": alg.srem, "remuw": alg.urem}[op](p, q, 32))
    elif op in ("andn", "orn", "xnor"):
        value = {"andn": lambda: alg.band(x, alg.bnot(y, w), w), "orn": lambda: alg.bor(x, alg.bnot(y, w), w),
                 "xnor": lambda: alg.bnot(alg.bxor(x, y, w), w)}[op]()
    elif op in ("min", "max"):
        less = alg.slt(x, y, w)
        value = alg.ite(less, x, y) if op == "min" else alg.ite(less, y, x)
    elif op in ("minu", "maxu"):
        less = alg.ult(x, y)
        value = alg.ite(less, x, y) if op == "minu" else alg.ite(less, y, x)
    elif op in ("rol", "ror"):
        c = alg.band(y, alg.k(WORD_SHIFT_MAX, WORD_BITS), WORD_BITS)
        value = (rotate_left if op == "rol" else rotate_right)(alg, x, c, w)
    elif op == "rori":
        value = rotate_right(alg, x, alg.k(a[2], WORD_BITS), w)
    elif op in ("rolw", "rorw"):
        c = alg.band(lo(y), alg.k(31, 32), 32)
        value = sext32((rotate_left if op == "rolw" else rotate_right)(alg, lo(x), c, 32))
    elif op == "roriw":
        value = sext32(rotate_right(alg, lo(x), alg.k(a[2], 32), 32))
    elif op in ("clz", "ctz"):
        value = alg.k(WORD_BITS, WORD_BITS)
        for j in (range(WORD_BITS) if op == "clz" else range(WORD_SHIFT_MAX, -1, -1)):
            value = alg.ite(alg.bit(x, j), alg.k(WORD_SHIFT_MAX - j if op == "clz" else j, WORD_BITS), value)
    elif op == "cpop":
        value = alg.k(0, WORD_BITS)
        for j in range(WORD_BITS):
            value = alg.add(value, alg.zext(alg.extract(x, j, j), 1, WORD_BITS), WORD_BITS)
    elif op == "rev8":
        value = alg.extract(x, 7, 0)
        for j in range(1, 8):
            value = alg.concat(value, alg.extract(x, 8 * j + 7, 8 * j), 8)
    elif op in ("sext.b", "sext.h"):
        bits = 8 if op == "sext.b" else 16
        value = alg.sext(alg.extract(x, bits - 1, 0), bits, WORD_BITS)
    elif op == "zext.h":
        value = alg.zext(alg.extract(x, 15, 0), 16, WORD_BITS)
    else:
        raise ValueError("InternalForm:" + op)
    r[a[0]] = value


def run(alg, problem, instructions, accesses, registers, flags, memory, bases):
    """Execute admitted instructions from a whole entry state; returns the final State. Concrete runs raise Unsafe at
    the first access or division that S excludes; symbolic runs collect S."""
    target = problem["target"]
    st = State(dict(registers), dict(flags or {}), {name: list(words) for name, words in memory.items()}, dict(bases),
               [], not alg.smt)
    if target == RV64:
        st.r["zero"] = alg.k(0, WORD_BITS)
    step = _x86_step if target == X86 else _rv_step
    for k, ins in enumerate(instructions[:-1]):
        step(alg, problem, k, ins, st, accesses.get(k))
    st.r.pop("zero", None)
    return st


# --- tables: the checker's own packing --------------------------------------------------------------------------
def image(problem, region):
    """The checker's packing of a constant region: little-endian 64-bit words from the layout (gaps are zero)."""
    tables = {t["name"]: t for t in problem["tables"]}
    size = profile4.image_bytes(problem, region)
    words = [0] * (size // 8)
    for name, offset in region["layout"]:
        nbytes = tables[name]["width"] // 8
        for j, entry in enumerate(tables[name]["entries"]):
            at = offset + j * nbytes
            words[at // 8] |= int(entry) << (8 * (at % 8))
    return words


def _table_home(problem):
    """table -> (image words, byte offset of the table in that image): its constant region, or its own image."""
    home = {}
    for region in problem["regions"]:
        if region["access"] == "constant":
            words = image(problem, region)
            for name, offset in region["layout"]:
                home[name] = (words, offset)
    for table in problem["tables"]:
        if table["name"] not in home:
            home[table["name"]] = (image(problem, {"layout": [[table["name"], 0]]}), 0)
    return home


# --- the specification in SMT -----------------------------------------------------------------------------------
def specification(z, context, dag, env, problem):
    """Z3 terms of every canonical node, and D: the list of (op, defined) for every partial node."""
    alg = Symbolic(z, context)
    home = _table_home(problem)
    constants = {}  # table -> its home image as Z3 words, built once
    terms, defined = [], []
    for at, (op, params, children) in enumerate(dag.nodes):
        w = dag.widths[at]
        args = [terms[c] for c in children]
        cw = [dag.widths[c] for c in children]
        if op == "input":
            term = env[params[0]]
        elif op == "initial":
            term = env[("initial", params[0], params[1])]
        elif op == "const":
            term = alg.k(params[1], w)
        elif op == "not":
            term = ~args[0]
        elif op == "zext":
            term = alg.zext(args[0], cw[0], w)
        elif op == "sext":
            term = alg.sext(args[0], cw[0], w)
        elif op == "extract":
            term = z.Extract(params[0], params[1], args[0])
        elif op == "concat":
            term = z.Concat(args[0], args[1])
        elif op == "ite":
            term = z.If(args[0] == alg.k(1, 1), args[1], args[2])
        elif op in profile4.COMPARE:
            a, b = args
            predicate = {"ult": lambda: z.ULT(a, b), "ule": lambda: z.ULE(a, b), "slt": lambda: a < b,
                         "sle": lambda: a <= b, "eq": lambda: a == b}[op]()
            term = z.If(predicate, alg.k(1, 1), alg.k(0, 1))
        elif op == "lookup":
            table = dag.tables[params[0]]
            index, iw = args[0], cw[0]
            length = len(table["entries"])
            compare = max(iw, length.bit_length())
            defined.append(("lookup", z.ULT(alg.zext(index, iw, compare), alg.k(length, compare))))
            words, offset = home[params[0]]
            index64 = alg.zext(index, iw, WORD_BITS) if iw < WORD_BITS else z.Extract(WORD_SHIFT_MAX, 0, index)
            position = alg.k(offset, WORD_BITS) + index64 * alg.k(table["width"] // 8, WORD_BITS)
            if params[0] not in constants:
                constants[params[0]] = [alg.k(v, WORD_BITS) for v in words]
            word = mux(alg, constants[params[0]], z.LShR(position, alg.k(3, WORD_BITS)))
            shifted = z.LShR(word, (position & alg.k(7, WORD_BITS)) << alg.k(3, WORD_BITS))
            term = z.Extract(table["width"] - 1, 0, shifted)
        elif op in profile4.TOTAL_DIVISION:
            a, b, zero = args
            inner = {"udiv_or": z.UDiv, "urem_or": z.URem, "sdiv_or": lambda p, q: p / q, "srem_or": z.SRem}[op](a, b)
            term = z.If(b == alg.k(0, w), zero, inner)
        else:
            a, b = args
            if op in ("udiv", "urem", "sdiv", "srem"):
                defined.append((op, b != alg.k(0, w)))
            if op in ("rotl", "rotr"):
                # Its own rotate, independent of the machine models' rotate_left/rotate_right, so that a defect in
                # either one shows as a mismatch: c = b mod w, then (a << c) | lshr(a, w - c), or the converse. A
                # constant amount gives numerals for c and w - c.
                if z.is_bv_value(b):
                    c, back = alg.k(b.as_long() % w, w), alg.k(w - b.as_long() % w, w)
                else:
                    c = z.URem(b, alg.k(w, w))
                    back = alg.k(w, w) - c
                term = (a << c) | z.LShR(a, back) if op == "rotl" else z.LShR(a, c) | (a << back)
            else:
                term = {"add": lambda: a + b, "sub": lambda: a - b, "mul": lambda: a * b, "and": lambda: a & b,
                        "or": lambda: a | b, "xor": lambda: a ^ b, "udiv": lambda: z.UDiv(a, b),
                        "urem": lambda: z.URem(a, b), "sdiv": lambda: a / b, "srem": lambda: z.SRem(a, b),
                        "shl": lambda: a << b, "lshr": lambda: z.LShR(a, b), "ashr": lambda: a >> b}[op]()
        terms.append(term)
    return terms, defined


# --- the check ---------------------------------------------------------------------------------------------------
def _layout(problem):
    inputs, bases = profile4.registers(problem)
    arguments = set(inputs.values()) | set(bases.values())
    return inputs, bases, [name for name in REGISTERS[problem["target"]] if name not in arguments]


def _scope(problem, dag, instructions):
    inputs, bases, scratch = _layout(problem)
    target = problem["target"]
    tables = {t["name"]: hashlib.sha256(json_bytes(t)).hexdigest() for t in problem["tables"]}
    return {"profile": problem["schema"], "target": target, "features": list(problem["features"]),
            "word_bits": WORD_BITS, "inputs": ",".join(f"{n}={r}" for n, r in inputs.items()) or "none",
            "regions": ";".join(f"{r['name']}: base {r['base']}, " + (f"{r['words']} words, {r['access']}"
                                if r["access"] != "constant" else "constant image " +
                                ",".join(f"{t}@{o}" for t, o in r["layout"])) for r in problem["regions"]) or "none",
            "results": ",".join(profile4.RESULTS[target][:len(problem["outputs"])]) or "none",
            "tables_sha256": tables, "requires_sha256": hashlib.sha256(json_bytes(problem["requires"])).hexdigest(),
            "requires_count": len(problem["requires"]), "dag_sha256": dag.sha256(), "dag_nodes": len(dag.nodes),
            "obligations": ["equivalence of every result and read-write word", "specification definedness",
                            "every dynamic access in bounds and aligned", "no x86 divide fault"],
            "quantified": "every state satisfying requires: every input, base pointer value, caller-region word, "
                          "other admitted register (" + ",".join(scratch) + ")" +
                          (" and CF,ZF,SF,OF" if target == X86 else ""),
            "assumptions": "regions are pairwise disjoint, disjoint from the stack, 8-byte aligned at their bases and "
                           "do not wrap the address space; read-only and constant regions are not written by anything "
                           "else during the call; constant regions hold their declared image; the declared CPU features "
                           "are present",
            "interface": {"requires": len(problem["requires"]), "dag_sha256": dag.sha256(),
                          "footprint": {r["name"]: r["access"] for r in problem["regions"]},
                          # Every admitted register except the declared results may be written (a conservative
                          # may-write set): a one-result x86 kernel can change rdx, a memory-only one rax and rdx.
                          "clobbers": [n for n in REGISTERS[target]
                                       if n not in profile4.RESULTS[target][:len(problem["outputs"])]] +
                                      (list(FLAGS) if target == X86 else []),
                          "features": list(problem["features"]), "authority": "record only; not a composition rule"},
            "nonclaims": "Not full ISA, aliasing, faults beyond division, other flags, native conformance, timing, "
                         "caches or global optimality."}


def json_bytes(value):
    from .model import canonical
    return canonical(value)


def _decimal_map(values):
    return {k: str(v) for k, v in values.items()}


def check(problem, code, timeout_ms=COSTS["SOLVER_MS"], export=False):
    """Refute P AND (NOT D OR NOT S OR NOT E) over every admitted entry state. With `export`, return
    (verdict, query text) so that `second_solver` can give the exact same bytes to cvc5."""
    holder = []
    verdict = _check(problem, code, timeout_ms, holder.append)
    return (verdict, holder[0] if holder else None) if export else verdict


def _check(problem, code, timeout_ms, keep):
    try:
        p = profile4.validate_problem(problem)
        _require(type(timeout_ms) is int and timeout_ms >= 1, "TimeoutMustBePositive")
        instructions = decode(p["target"], code, limits=V4)
        _require(len(instructions) - 1 <= p["max_instructions"], "ProblemInstructionBound")
        accesses = admit(p, instructions)
        secret = secret_addresses(p, instructions, accesses)
        _require(secret is None, secret or "")
        dag = profile4.compile_problem(p)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError) as error:
        return {"status": "refused", "reason": str(error) or type(error).__name__}
    target = p["target"]
    cost = {"bytes": len(code), "instructions": len(instructions) - 1}
    details = {"cost": cost, "decoded": [i.text() for i in instructions], "scope": _scope(p, dag, instructions),
               "queries": (["vacuity"] if p["requires"] else []) + ["failure"]}
    if p["secret"]:
        details["scope"]["secret_addresses"] = ("no load or store address and no division operand depends on "
                                                "secret inputs (syntactic dependency over the stated taint model)")
    try:
        import z3 as z
    except ImportError:
        return {"status": "inconclusive", "reason": "Z3Unavailable", **details}
    try:
        details["z3_version"] = z.get_version_string()
        context = z.Context()
        alg = Symbolic(z, context)
        word = lambda name: z.BitVec(name, WORD_BITS, ctx=context)
        inputs, bases, scratch = _layout(p)
        variables = {n: word("mc_input_" + n) for n in inputs}
        base_values = {n: word("mc_base_" + n) for n in bases}
        initial = {n: word("mc_initial_" + n) for n in scratch}
        flags = {n: z.Bool("mc_flag_" + n, ctx=context) for n in FLAGS} if target == X86 else {}
        regions = {r["name"]: r for r in p["regions"]}
        memory = {}
        for r in p["regions"]:
            if r["access"] == "constant":
                memory[r["name"]] = [alg.k(v, WORD_BITS) for v in image(p, r)]
            else:
                memory[r["name"]] = [word(f"mc_region_{r['name']}_{j}") for j in range(r["words"])]
        registers = {**initial, **{inputs[n]: v for n, v in variables.items()},
                     **{bases[n]: v for n, v in base_values.items()}}
        env = dict(variables)
        env.update({("initial", n, j): v for n, words in memory.items() if regions[n]["access"] != "constant"
                    for j, v in enumerate(words)})
        terms, defined = specification(z, context, dag, env, p)
        precondition = z.And([terms[i] == alg.k(1, 1) for i in dag.requires]) if dag.requires else z.BoolVal(True, ctx=context)
        st = run(alg, p, instructions, accesses, registers, flags, memory, base_values)
        results = profile4.RESULTS[target][:len(p["outputs"])]
        equal = [st.r[name] == terms[o] for name, o in zip(results, dag.outputs)]
        equal += [st.m[name][j] == terms[i] for name, words in dag.memory for j, i in enumerate(words)]
        equal += [a == b for name, words in memory.items() if regions[name]["access"] == "read-only"
                  for a, b in zip(st.m[name], words)]
        failure = z.Or([z.Not(d) for _, d in defined] + [z.Not(s) for _, _, s in st.safe] +
                       [z.Not(e) for e in equal])
        if p["requires"]:
            vacuity = z.SolverFor("QF_BV", ctx=context)
            vacuity.set(timeout=timeout_ms)
            vacuity.add(precondition)
            answer = vacuity.check()
            if answer == z.unsat:
                return {"status": "refused", "reason": "VacuousPrecondition", **details}
            if answer != z.sat:
                return {"status": "inconclusive", "reason": "VacuitySolverUnknown:" + vacuity.reason_unknown(),
                        **details}
            witness = _state(z, vacuity.model(), p, variables, base_values, initial, flags, memory)
            env_c = profile4.environment(p, witness["inputs"], witness["regions"])
            if not dag.satisfies(env_c):
                return {"status": "inconclusive", "reason": "VacuityWitnessReplayMismatch", **details}
        # Rendered by Z3's benchmark printer, which shares subterms with let and needs no solver: asserting a large
        # formula into Z3's default incremental solver preprocesses it eagerly (measured: 10 s for a 4,080-instruction
        # kernel), while the QF_BV tactic solver below only stores it.
        formula = z.And(precondition, failure)
        text = z.Z3_benchmark_to_smtlib_string(context.ref(), "", "QF_BV", "unknown", "", 0, (z.Ast * 0)(),
                                               formula.as_ast())
        details["query_sha256"] = hashlib.sha256(text.encode()).hexdigest()
        keep(text)
        solved = z.Context()
        solver = z.SolverFor("QF_BV", ctx=solved)
        solver.set(timeout=timeout_ms)
        solver.add(z.parse_smt2_string(text, ctx=solved))
        answer = solver.check()
        if answer == z.unsat:
            return {"status": "equivalent", **details}
        if answer != z.sat:
            return {"status": "inconclusive", "reason": "SolverUnknown:" + solver.reason_unknown(), **details}
        model = solver.model()
        values = {d.name(): model[d] for d in model.decls()}
        return _classify(z, values, p, dag, instructions, accesses, inputs, bases, scratch, details)
    except Exception as error:  # noqa: BLE001 - every other failure is inconclusive, never a pass
        return {"status": "inconclusive", "reason": "SolverOrReplayError:" + str(error)[:COSTS["STDOUT_CHARS"]], **details}


def _state(z, model, p, variables, base_values, initial, flags, memory):
    value = lambda term: model.eval(term, model_completion=True)
    regions = {r["name"]: r for r in p["regions"]}
    return {"inputs": {n: value(v).as_long() for n, v in variables.items()},
            "bases": {n: value(v).as_long() for n, v in base_values.items()},
            "registers": {n: value(v).as_long() for n, v in initial.items()},
            "flags": {n: int(z.is_true(value(v))) for n, v in flags.items()},
            "regions": {n: [value(v).as_long() for v in words] for n, words in memory.items()
                        if regions[n]["access"] != "constant"}}


def _classify(z, values, p, dag, instructions, accesses, inputs, bases, scratch, details):
    """Replay a sat model of the parsed query: by declared name, with absent variables read as zero."""
    target = p["target"]
    number = lambda name: values[name].as_long() if name in values else 0
    regions = {r["name"]: r for r in p["regions"]}
    state = {"inputs": {n: number("mc_input_" + n) for n in inputs},
             "bases": {n: number("mc_base_" + n) for n in bases},
             "registers": {n: number("mc_initial_" + n) for n in scratch},
             "flags": ({n: int(z.is_true(values["mc_flag_" + n])) if "mc_flag_" + n in values else 0 for n in FLAGS}
                       if target == X86 else {}),
             "regions": {n: [number(f"mc_region_{n}_{j}") for j in range(r["words"])]
                         for n, r in regions.items() if r["access"] != "constant"}}
    env = profile4.environment(p, state["inputs"], state["regions"])
    witness = {"inputs": _decimal_map(state["inputs"]), "bases": _decimal_map(state["bases"]),
               "initial_registers": _decimal_map(state["registers"]),
               "initial_flags": state["flags"] if target == X86 else None,
               "initial_regions": {n: [str(v) for v in words] for n, words in state["regions"].items()}}
    if not dag.satisfies(env):
        return {"status": "inconclusive", "reason": "CounterexampleReplayMismatch", **details}
    try:
        want, want_memory = dag.expected(env)
    except profile4.Undefined as undefined:
        return {"status": "refused", "reason": str(undefined), **witness, **details}
    try:
        final = execute(p, instructions, accesses, state)
    except Unsafe as unsafe:
        return {"status": "counterexample", "reason": str(unsafe), **witness, **details}
    results = profile4.RESULTS[target][:len(p["outputs"])]
    actual = [final.r[name] for name in results]
    writable = [r["name"] for r in p["regions"] if r["access"] == "read-write"]
    read_only_kept = all(final.m[n] == state["regions"][n] for n in state["regions"] if n not in writable)
    if actual == want and all(final.m[n] == want_memory[n] for n in writable) and read_only_kept:
        return {"status": "inconclusive", "reason": "CounterexampleReplayMismatch", **details}
    return {"status": "counterexample", "reason": "Full64Mismatch", **witness,
            "expected": [str(v) for v in want], "actual": [str(v) for v in actual],
            "expected_regions": {n: [str(v) for v in want_memory[n]] for n in writable},
            "actual_regions": {n: [str(v) for v in final.m[n]] for n in final.m
                               if regions[n]["access"] != "constant"}, **details}


def execute(problem, instructions, accesses, state):
    """Concrete run from a state dict (inputs, bases, registers, flags, regions); raises Unsafe."""
    target = problem["target"]
    inputs, bases, scratch = _layout(problem)
    registers = {name: state["registers"].get(name, 0) for name in scratch}
    registers.update({inputs[n]: v for n, v in state["inputs"].items()})
    registers.update({bases[n]: v for n, v in state["bases"].items()})
    memory = {}
    for r in problem["regions"]:
        memory[r["name"]] = image(problem, r) if r["access"] == "constant" else list(state["regions"][r["name"]])
    flags = {n: state["flags"].get(n, 0) for n in FLAGS} if target == X86 else None
    return run(Concrete(), problem, instructions, accesses, registers, flags, memory, state["bases"])


def run_concrete(problem, code, inputs, bases, regions, initial=None, flags=None):
    """(results, final caller regions) for one sample after full admission; omitted scratch and flags are zero."""
    p = profile4.validate_problem(problem)
    instructions = decode(p["target"], code, limits=V4)
    accesses = admit(p, instructions)
    final = execute(p, instructions, accesses, {"inputs": inputs, "bases": bases, "registers": initial or {},
                                                 "flags": flags or {}, "regions": regions})
    results = profile4.RESULTS[p["target"]][:len(p["outputs"])]
    return [final.r[n] for n in results], {n: final.m[n] for n in regions}
