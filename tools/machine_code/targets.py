"""Untrusted instruction proposals and deterministic native object emission.

The independent verifier decodes actual bytes without importing this module.
"""

from __future__ import annotations

from .profile_bounds import WORD_BITS, WORD_SHIFT_MAX

import struct

from .model import MAX_BODY_INSTRUCTIONS, TARGETS, integer, word
from .profile2 import TARGETS as TARGETS2
from .profile3 import TARGETS as TARGETS3

X86 = {"rax": 0, "rcx": 1, "rdx": 2, "rsi": 6, "rdi": 7,
       "r8": 8, "r9": 9, "r10": 10, "r11": 11}
RV = {"zero": 0, "t0": 5, "t1": 6, "a0": 10, "a1": 11}
RV2 = {"zero": 0, "t0": 5, "t1": 6, "t2": 7, **{f"a{i}": 10 + i for i in range(8)}}
CONDITIONS = {"o": 0, "no": 1, "b": 2, "ae": 3, "e": 4, "ne": 5, "be": 6, "a": 7,
              "s": 8, "ns": 9, "l": 12, "ge": 13, "le": 14, "g": 15}


TARGETS4 = ("x86_64-sysv/4", "rv64-sysv/4")


def is_x86(target: str) -> bool:
    return target in (TARGETS[0], TARGETS2[0], TARGETS3[0], TARGETS4[0])


def _encode_x86_memory(insn: list) -> bytes:
    """REX.W MOV with a [base], or [base + disp8] for a nonzero disp8, memory operand."""
    op, *args = insn
    if op not in ("load", "store") or len(args) != 3:
        return _encode_x86_profile2(insn)
    data, base, displacement = (args[0], args[1], args[2]) if op == "load" else (args[2], args[0], args[1])
    data, base = X86[data], X86[base]
    displacement = integer(displacement, -128, 127, "displacement")
    rex = 0x48 | ((data >> 3) << 2) | (base >> 3)
    mod = 0 if displacement == 0 else 1
    encoded = bytes([rex, 0x8B if op == "load" else 0x89, (mod << 6) | ((data & 7) << 3) | (base & 7)])
    return encoded + (displacement.to_bytes(1, "little", signed=True) if mod else b"")


IMMEDIATE_GROUP = {"add": 0, "or": 1, "adc": 2, "sbb": 3, "and": 4, "sub": 5, "xor": 6, "cmp": 7}
ACCUMULATOR = {"add": 0x05, "or": 0x0D, "adc": 0x15, "sbb": 0x1D, "and": 0x25, "sub": 0x2D, "xor": 0x35, "cmp": 0x3D}


def _encode_x86_immediate(op: str, register: str, value: int) -> bytes:
    """The canonical encoding: 83 /n ib when the value fits 8 signed bits, else the RAX short form or 81 /n id."""
    dst = X86[register]
    value = integer(value, -(1 << 31), (1 << 31) - 1, "sign-extended immediate")
    rex, modrm = 0x48 | (dst >> 3), 0xC0 | (IMMEDIATE_GROUP[op] << 3) | (dst & 7)
    if -128 <= value <= 127:
        return bytes([rex, 0x83, modrm]) + struct.pack("<b", value)
    if dst == 0:
        return bytes([0x48, ACCUMULATOR[op]]) + struct.pack("<i", value)
    return bytes([rex, 0x81, modrm]) + struct.pack("<i", value)


def _encode_x86_profile2(insn: list) -> bytes:
    op, *args = insn
    if op in IMMEDIATE_GROUP and len(args) == 2 and type(args[1]) is int:
        return _encode_x86_immediate(op, args[0], args[1])
    if op == "mov" and len(args) == 2 and type(args[1]) is int:
        dst = X86[args[0]]
        value = integer(args[1], -(1 << 31), (1 << 31) - 1, "sign-extended immediate")
        return bytes([0x48 | (dst >> 3), 0xC7, 0xC0 | (dst & 7)]) + struct.pack("<i", value)
    rm_reg = {"adc": 0x11, "sbb": 0x19, "cmp": 0x39, "test": 0x85}
    if op in rm_reg and len(args) == 2:
        rm, reg = (X86[a] for a in args)
        return bytes([0x48 | ((reg >> 3) << 2) | (rm >> 3), rm_reg[op], 0xC0 | ((reg & 7) << 3) | (rm & 7)])
    if (op == "movzx" or op[:4] == "cmov" and op[4:] in CONDITIONS) and len(args) == 2:
        dst, src = (X86[a] for a in args)
        second = 0xB6 if op == "movzx" else 0x40 + CONDITIONS[op[4:]]
        return bytes([0x48 | ((dst >> 3) << 2) | (src >> 3), 0x0F, second, 0xC0 | ((dst & 7) << 3) | (src & 7)])
    if op[:3] == "set" and op[3:] in CONDITIONS and len(args) == 1:
        dst = X86[args[0]]
        prefix = b"\x41" if dst >= 8 else b"\x40" if dst in (6, 7) else b""
        return prefix + bytes([0x0F, 0x90 + CONDITIONS[op[3:]], 0xC0 | (dst & 7)])
    if op == "neg" and len(args) == 1:
        dst = X86[args[0]]
        return bytes([0x48 | (dst >> 3), 0xF7, 0xD8 | (dst & 7)])
    if op == "sar" and len(args) == 2:
        dst = X86[args[0]]; shift = integer(args[1], 0, WORD_SHIFT_MAX, "shift")
        prefix = 0x48 | (dst >> 3)
        return bytes([prefix, 0xD1, 0xF8 | (dst & 7)]) if shift == 1 else bytes([prefix, 0xC1, 0xF8 | (dst & 7), shift])
    return encode_instruction(TARGETS[0], insn)


def _encode_rv_memory(insn: list) -> bytes:
    """RV64I LD rd, disp(base) and SD src, disp(base); other forms as profile 2."""
    op, *args = insn
    if op not in ("load", "store") or len(args) != 3:
        return _encode_rv_profile2(insn)
    displacement = integer(args[2] if op == "load" else args[1], -2048, 2047, "displacement") & 0xFFF
    if op == "load":
        dst, base = RV2[args[0]], RV2[args[1]]
        if dst == 0:
            raise ValueError("only the exact NOP may write zero")
        return struct.pack("<I", (displacement << 20) | (base << 15) | (3 << 12) | (dst << 7) | 0x03)
    base, source = RV2[args[0]], RV2[args[2]]
    return struct.pack("<I", ((displacement >> 5) << 25) | (source << 20) | (base << 15) | (3 << 12)
                       | ((displacement & 31) << 7) | 0x23)


def _encode_rv_profile2(insn: list) -> bytes:
    op, *args = insn
    register = {"add": (0, 0), "sub": (0x20, 0), "xor": (0, 4), "and": (0, 7), "or": (0, 6),
                "slt": (0, 2), "sltu": (0, 3), "sra": (0x20, 5)}
    immediate = {"addi": 0, "slti": 2, "sltiu": 3, "xori": 4, "ori": 6, "andi": 7}
    shift = {"slli": (0, 1), "srli": (0, 5), "srai": (0x10, 5)}
    if len(args) != 3 or op not in {**register, **immediate, **shift}:
        raise ValueError("instruction is outside the registered proposal grammar")
    dst, left = RV2[args[0]], RV2[args[1]]
    if dst == 0:
        raise ValueError("only the exact NOP may write zero")
    if op in register:
        funct7, funct3 = register[op]
        return struct.pack("<I", (funct7 << 25) | (RV2[args[2]] << 20) | (left << 15) | (funct3 << 12) | (dst << 7) | 0x33)
    if op in immediate:
        value, funct3 = integer(args[2], -2048, 2047, "immediate") & 0xFFF, immediate[op]
    else:
        high, funct3 = shift[op]
        value = (high << 6) | integer(args[2], 0, WORD_SHIFT_MAX, "shift")
    return struct.pack("<I", (value << 20) | (left << 15) | (funct3 << 12) | (dst << 7) | 0x13)


def encode_instruction(target: str, insn: list) -> bytes:
    if target in TARGETS4 and isinstance(insn, list) and insn:
        if insn == ["nop"]:
            return encode_instruction(TARGETS[TARGETS4.index(target)], insn)
        try:
            return (_encode_x86_v4 if target == TARGETS4[0] else _encode_rv_v4)(insn)
        except (KeyError, TypeError) as error:
            raise ValueError("instruction uses an unregistered register or operand") from error
    if target in TARGETS3 and isinstance(insn, list) and insn:
        if insn == ["nop"]:
            return encode_instruction(TARGETS[TARGETS3.index(target)], insn)
        try:
            return (_encode_x86_memory if target == TARGETS3[0] else _encode_rv_memory)(insn)
        except (KeyError, TypeError) as error:
            raise ValueError("instruction uses an unregistered register or operand") from error
    if target in TARGETS2 and isinstance(insn, list) and insn:
        if insn == ["nop"]:
            return encode_instruction(TARGETS[TARGETS2.index(target)], insn)
        try:
            return (_encode_x86_profile2 if target == TARGETS2[0] else _encode_rv_profile2)(insn)
        except (KeyError, TypeError) as error:
            raise ValueError("instruction uses an unregistered register or operand") from error
    if target not in TARGETS or not isinstance(insn, list) or not insn:
        raise ValueError("unsupported target or instruction")
    op, *args = insn
    if op == "nop" and not args:
        return b"\x90" if target == TARGETS[0] else bytes.fromhex("13000000")
    try:
        if target == TARGETS[0]:
            if op in ("mov", "add", "sub", "and", "or", "xor", "imul") and len(args) == 2:
                dst, src = (X86[a] for a in args)
                if op == "imul":
                    return bytes([0x48 | ((dst >> 3) << 2) | (src >> 3), 0x0F, 0xAF,
                                  0xC0 | ((dst & 7) << 3) | (src & 7)])
                opcode = {"mov": 0x89, "add": 0x01, "sub": 0x29,
                          "and": 0x21, "or": 0x09, "xor": 0x31}[op]
                return bytes([0x48 | ((src >> 3) << 2) | (dst >> 3), opcode,
                              0xC0 | ((src & 7) << 3) | (dst & 7)])
            if op == "imm" and len(args) == 2:
                dst = X86[args[0]]
                return bytes([0x48 | (dst >> 3), 0xB8 + (dst & 7)]) + struct.pack("<Q", word(args[1]))
            if op in ("shl", "shr") and len(args) == 2:
                dst = X86[args[0]]; shift = integer(args[1], 0, WORD_SHIFT_MAX, "shift")
                prefix = 0x48 | (dst >> 3)
                modrm = 0xC0 | ((4 if op == "shl" else 5) << 3) | (dst & 7)
                return bytes([prefix, 0xD1, modrm]) if shift == 1 else bytes([prefix, 0xC1, modrm, shift])
            if op == "lea" and len(args) == 4:
                dst, base, index = (X86[a] for a in args[:3])
                scale = args[3]
                if type(scale) is not int or scale not in (1, 2, 4, 8):
                    raise ValueError("LEA scale must be1,2,4 or8")
                rex = 0x48 | ((dst >> 3) << 2) | ((index >> 3) << 1) | (base >> 3)
                sib = ((scale.bit_length() - 1) << 6) | ((index & 7) << 3) | (base & 7)
                return bytes([rex, 0x8D, ((dst & 7) << 3) | 4, sib])
        else:
            if op in ("add", "sub", "xor", "and", "or", "sltu") and len(args) == 3:
                dst, left, right = (RV[a] for a in args)
                if dst == 0:
                    raise ValueError("only the exact NOP may write zero")
                funct3 = {"add": 0, "sub": 0, "xor": 4, "and": 7, "or": 6, "sltu": 3}[op]
                code = ((0x20 if op == "sub" else 0) << 25) | (right << 20) | (left << 15) | (funct3 << 12) | (dst << 7) | 0x33
                return struct.pack("<I", code)
            if op in ("addi", "slli", "srli") and len(args) == 3:
                dst, source = RV[args[0]], RV[args[1]]
                if dst == 0:
                    raise ValueError("only the exact NOP may write zero")
                immediate = integer(args[2], -2048, 2047, "ADDI immediate") if op == "addi" else integer(args[2], 0, WORD_SHIFT_MAX, "shift")
                funct3 = {"addi": 0, "slli": 1, "srli": 5}[op]
                code = ((immediate & 0xFFF) << 20) | (source << 15) | (funct3 << 12) | (dst << 7) | 0x13
                return struct.pack("<I", code)
    except (KeyError, TypeError) as error:
        raise ValueError("instruction uses an unregistered register or operand") from error
    raise ValueError("instruction is outside the registered proposal grammar")


def encode_program(target: str, instructions: list, limits) -> bytes:
    """`limits` is the problem profile's `model.limits(problem)`; profiles 1-3 keep their refusal text."""
    if not isinstance(instructions, list) or len(instructions) > limits.body_instructions:
        raise ValueError("program exceeds the profile's body-instruction bound" if limits.budget
                         else f"program exceeds{MAX_BODY_INSTRUCTIONS} body instructions")
    code = b"".join(encode_instruction(target, instruction) for instruction in instructions)
    return code + (b"\xc3" if is_x86(target) else bytes.fromhex("67800000"))


def assembly_source(code: bytes) -> bytes:
    text = ".text\n.globl zeno_kernel\n.type zeno_kernel,@function\nzeno_kernel:\n"
    text += ".byte " + ",".join(f"0x{value:02x}" for value in code) + "\n.size zeno_kernel,.-zeno_kernel\n"
    text += '.section .note.GNU-stack,"",@progbits\n'
    return text.encode("ascii")


def elf_object(target: str, code: bytes, limits) -> bytes:
    """ELF64 little-endian relocatable function; no relocations or dependencies. `limits` as for encode_program."""
    if (target not in TARGETS + TARGETS2 + TARGETS3 + TARGETS4 or not isinstance(code, bytes)
            or not 1 <= len(code) <= limits.code_bytes):
        raise ValueError("unsupported ELF target/code")
    names = b"\0.text\0.symtab\0.strtab\0.shstrtab\0.note.GNU-stack\0"
    strings = b"\0zeno_kernel\0"
    data = bytearray(64)
    text_offset = len(data); data.extend(code)
    while len(data) % 8:
        data.append(0)
    symbol_offset = len(data)
    data.extend(bytes(24))
    data.extend(struct.pack("<IBBHQQ", 1, 0x12, 0, 1, 0, len(code)))
    string_offset = len(data); data.extend(strings)
    name_offset = len(data); data.extend(names)
    while len(data) % 8:
        data.append(0)
    section_offset = len(data)
    sections = [(0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                (names.index(b".text"), 1, 6, 0, text_offset, len(code), 0, 0, 16 if is_x86(target) else 4, 0),
                (names.index(b".symtab"), 2, 0, 0, symbol_offset, 48, 3, 1, 8, 24),
                (names.index(b".strtab"), 3, 0, 0, string_offset, len(strings), 0, 0, 1, 0),
                (names.index(b".shstrtab"), 3, 0, 0, name_offset, len(names), 0, 0, 1, 0),
                (names.index(b".note.GNU-stack"), 1, 0, 0, 0, 0, 0, 0, 1, 0)]
    for row in sections:
        data.extend(struct.pack("<IIQQQQIIQQ", *row))
    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + bytes(8)
    data[:64] = struct.pack("<16sHHIQQQIHHHHHH", ident, 1, 62 if is_x86(target) else 243,
                            1, 0, 0, section_offset, 0, 64, 0, 0, 64, len(sections), 4)
    return bytes(data)


# --- profile 4 (proposal side; the independent decoder is verify4.py) --------------------------------------------
SHIFT_FIELD = {"rol": 0, "ror": 1, "shl": 4, "shr": 5, "sar": 7}
ALU32 = {"add32": 0x01, "sub32": 0x29, "and32": 0x21, "or32": 0x09, "xor32": 0x31, "mov32": 0x89, "adc32": 0x11,
         "sbb32": 0x19, "cmp32": 0x39, "test32": 0x85}
GROUP3 = {"not": 2, "neg": 3, "mul": 4, "div": 6, "idiv": 7}


def _rex(w, r=0, x=0, b=0, force=False) -> bytes:
    """A REX prefix, only when W, an extension bit or a byte register (force) needs one."""
    return bytes([0x40 | (w << 3) | (r << 2) | (x << 1) | b]) if (w or r or x or b or force) else b""


def _memory_operand(field: int, base: str, index, scale: int, displacement: int):
    """(ModRM [SIB] [disp] bytes, REX.X, REX.B) for [base + index*scale + disp], in the canonical shortest form."""
    b = X86[base]
    displacement = integer(displacement, -(1 << 31), (1 << 31) - 1, "displacement")
    mod = 0 if displacement == 0 else 1 if -128 <= displacement <= 127 else 2
    tail = b"" if mod == 0 else displacement.to_bytes(1 if mod == 1 else 4, "little", signed=True)
    if index is None:
        return bytes([(mod << 6) | ((field & 7) << 3) | (b & 7)]) + tail, 0, b >> 3
    i = X86[index]
    if type(scale) is not int or scale not in (1, 2, 4, 8):
        raise ValueError("scale must be 1, 2, 4 or 8")
    sib = ((scale.bit_length() - 1) << 6) | ((i & 7) << 3) | (b & 7)
    return bytes([(mod << 6) | ((field & 7) << 3) | 4, sib]) + tail, i >> 3, b >> 3


def _encode_x86_v4(insn: list) -> bytes:
    op, *args = insn
    reg = lambda name: X86[name]
    if op in ("load", "loadx", "load32", "load32x", "load16", "load16x", "load8", "load8x"):
        indexed = op.endswith("x")
        name = op[:-1] if indexed else op
        data, base = args[0], args[1]
        index, scale, displacement = (args[2], args[3], args[4]) if indexed else (None, 1, args[2])
        body, x, b = _memory_operand(reg(data), base, index, scale, displacement)
        opcode = {"load": b"\x8b", "load32": b"\x8b", "load16": b"\x0f\xb7", "load8": b"\x0f\xb6"}[name]
        return _rex(0 if name == "load32" else 1, reg(data) >> 3, x, b) + opcode + body
    if op in ("store", "store32", "store16", "store8"):
        base, displacement, source = args
        s = reg(source)
        body, x, b = _memory_operand(s, base, None, 1, displacement)
        if op == "store8":
            return _rex(0, s >> 3, x, b, force=s in (6, 7)) + b"\x88" + body
        prefix = b"\x66" if op == "store16" else b""
        return prefix + _rex(int(op == "store"), s >> 3, x, b) + b"\x89" + body
    base_op = op[:-2] if op.endswith("32") else op
    wide = 0 if op.endswith("32") else 1
    if base_op in SHIFT_FIELD and len(args) == 2 and (args[1] == "cl" or base_op in ("rol", "ror") or not wide):
        dst, count = reg(args[0]), args[1]
        modrm = bytes([0xC0 | (SHIFT_FIELD[base_op] << 3) | (dst & 7)])
        if count == "cl":
            return _rex(wide, b=dst >> 3) + b"\xd3" + modrm
        count = integer(count, 0, 255, "count")
        return _rex(wide, b=dst >> 3) + (b"\xd1" + modrm if count == 1 else b"\xc1" + modrm + bytes([count]))
    if op in ("shld", "shrd") and len(args) == 3:
        dst, src, count = reg(args[0]), reg(args[1]), args[2]
        second = {("shld", True): 0xA5, ("shld", False): 0xA4, ("shrd", True): 0xAD, ("shrd", False): 0xAC}[
            (op, count == "cl")]
        body = bytes([0x0F, second, 0xC0 | ((src & 7) << 3) | (dst & 7)])
        tail = b"" if count == "cl" else bytes([integer(count, 0, 255, "count")])
        return _rex(1, src >> 3, 0, dst >> 3) + body + tail
    if base_op == "bswap" and len(args) == 1:
        r = reg(args[0])
        return _rex(wide, b=r >> 3) + bytes([0x0F, 0xC8 + (r & 7)])
    if base_op in GROUP3 and len(args) == 1 and (base_op != "neg" or not wide):
        r = reg(args[0])
        return _rex(wide, b=r >> 3) + bytes([0xF7, 0xC0 | (GROUP3[base_op] << 3) | (r & 7)])
    if op == "mulx":
        high, low, src = (reg(a) for a in args)
        first = ((~(high >> 3) & 1) << 7) | (1 << 6) | ((~(src >> 3) & 1) << 5) | 0x02
        second = 0x80 | ((~low & 15) << 3) | 0x03
        return bytes([0xC4, first, second, 0xF6, 0xC0 | ((high & 7) << 3) | (src & 7)])
    if op in ("adcx", "adox", "popcnt", "lzcnt", "tzcnt", "movzx16") and len(args) == 2:
        d, s = reg(args[0]), reg(args[1])
        prefix = b"\x66" if op == "adcx" else b"" if op == "movzx16" else b"\xf3"
        tail = {"adcx": b"\x0f\x38\xf6", "adox": b"\x0f\x38\xf6", "popcnt": b"\x0f\xb8", "lzcnt": b"\x0f\xbd",
                "tzcnt": b"\x0f\xbc", "movzx16": b"\x0f\xb7"}[op]
        return prefix + _rex(1, d >> 3, 0, s >> 3) + tail + bytes([0xC0 | ((d & 7) << 3) | (s & 7)])
    if op in ("test", "test32") and len(args) == 2 and type(args[1]) is int:
        r, value = reg(args[0]), integer(args[1], -(1 << 31), (1 << 31) - 1, "immediate")
        if r == 0:
            return _rex(wide) + b"\xa9" + struct.pack("<i", value)
        return _rex(wide, b=r >> 3) + bytes([0xF7, 0xC0 | (r & 7)]) + struct.pack("<i", value)
    if op == "mov32" and len(args) == 2 and type(args[1]) is int:
        r = reg(args[0])
        value = integer(args[1], -(1 << 31), (1 << 31) - 1, "immediate")
        return _rex(0, b=r >> 3) + bytes([0xB8 + (r & 7)]) + struct.pack("<i", value)
    if op in ALU32 and len(args) == 2 and type(args[1]) is str:
        dst, src = reg(args[0]), reg(args[1])
        return _rex(0, src >> 3, 0, dst >> 3) + bytes([ALU32[op], 0xC0 | ((src & 7) << 3) | (dst & 7)])
    if op.endswith("32") and op[:-2] in IMMEDIATE_GROUP and len(args) == 2 and type(args[1]) is int:
        dst, value = reg(args[0]), integer(args[1], -(1 << 31), (1 << 31) - 1, "immediate")
        field = IMMEDIATE_GROUP[op[:-2]]
        if -128 <= value <= 127:
            return _rex(0, b=dst >> 3) + bytes([0x83, 0xC0 | (field << 3) | (dst & 7)]) + struct.pack("<b", value)
        if dst == 0:
            return bytes([ACCUMULATOR[op[:-2]]]) + struct.pack("<i", value)
        return _rex(0, b=dst >> 3) + bytes([0x81, 0xC0 | (field << 3) | (dst & 7)]) + struct.pack("<i", value)
    if op == "imul32" and len(args) == 2:
        d, s = reg(args[0]), reg(args[1])
        return _rex(0, d >> 3, 0, s >> 3) + bytes([0x0F, 0xAF, 0xC0 | ((d & 7) << 3) | (s & 7)])
    return _encode_x86_profile2(insn)


RV_R4 = {"sll": (0, 1), "srl": (0, 5), "mul": (1, 0), "mulh": (1, 1), "mulhsu": (1, 2), "mulhu": (1, 3),
         "div": (1, 4), "divu": (1, 5), "rem": (1, 6), "remu": (1, 7), "andn": (0x20, 7), "orn": (0x20, 6),
         "xnor": (0x20, 4), "min": (5, 4), "minu": (5, 5), "max": (5, 6), "maxu": (5, 7), "rol": (0x30, 1),
         "ror": (0x30, 5)}
RV_RW4 = {"addw": (0, 0), "subw": (0x20, 0), "sllw": (0, 1), "srlw": (0, 5), "sraw": (0x20, 5), "mulw": (1, 0),
          "divw": (1, 4), "divuw": (1, 5), "remw": (1, 6), "remuw": (1, 7), "rolw": (0x30, 1), "rorw": (0x30, 5)}
RV_UNARY4 = {"clz": 0x600, "ctz": 0x601, "cpop": 0x602, "sext.b": 0x604, "sext.h": 0x605}
RV_LOAD4 = {"load": 3, "load32": 6, "load16": 5, "load8": 4}
RV_STORE4 = {"store": 3, "store32": 2, "store16": 1, "store8": 0}


def _encode_rv_v4(insn: list) -> bytes:
    op, *args = insn
    pack = lambda value: struct.pack("<I", value)
    if op in RV_LOAD4:
        dst, base, offset = RV2[args[0]], RV2[args[1]], integer(args[2], -2048, 2047, "offset") & 0xFFF
        return pack((offset << 20) | (base << 15) | (RV_LOAD4[op] << 12) | (dst << 7) | 0x03)
    if op in RV_STORE4:
        base, offset, src = RV2[args[0]], integer(args[1], -2048, 2047, "offset") & 0xFFF, RV2[args[2]]
        return pack(((offset >> 5) << 25) | (src << 20) | (base << 15) | (RV_STORE4[op] << 12) | ((offset & 31) << 7)
                    | 0x23)
    if op in RV_R4 or op in RV_RW4:
        funct7, funct3 = (RV_R4 if op in RV_R4 else RV_RW4)[op]
        dst, left, right = (RV2[a] for a in args)
        return pack((funct7 << 25) | (right << 20) | (left << 15) | (funct3 << 12) | (dst << 7)
                    | (0x33 if op in RV_R4 else 0x3B))
    if op in RV_UNARY4 or op in ("rev8", "zext.h"):
        dst, src = RV2[args[0]], RV2[args[1]]
        if op == "zext.h":
            return pack((4 << 25) | (src << 15) | (4 << 12) | (dst << 7) | 0x3B)
        immediate, funct3 = (0x6B8, 5) if op == "rev8" else (RV_UNARY4[op], 1)
        return pack((immediate << 20) | (src << 15) | (funct3 << 12) | (dst << 7) | 0x13)
    if op in ("rori", "roriw", "slliw", "srliw", "sraiw"):
        dst, src = RV2[args[0]], RV2[args[1]]
        amount = integer(args[2], 0, WORD_SHIFT_MAX if op == "rori" else 31, "shift")
        top = {"rori": 0x18 << 6, "roriw": 0x30 << 5, "slliw": 0, "srliw": 0, "sraiw": 0x20 << 5}[op]
        funct3 = 1 if op == "slliw" else 5
        return pack(((top | amount) << 20) | (src << 15) | (funct3 << 12) | (dst << 7)
                    | (0x13 if op == "rori" else 0x1B))
    if op == "addiw":
        dst, src = RV2[args[0]], RV2[args[1]]
        return pack(((integer(args[2], -2048, 2047, "immediate") & 0xFFF) << 20) | (src << 15) | (dst << 7) | 0x1B)
    return _encode_rv_profile2(insn)
