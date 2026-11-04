"""Layered-table compiler: frozen network (+ vote readout, + optional tic-tac-toe guard) -> bit-sliced straight-line
code for x86-64 (profile 4) and WebAssembly.

One SSA list is the single source. Every value is a 64-bit word whose bit l belongs to example l (bit-slicing), so a
pass evaluates 64 examples on x86; the Python evaluator runs the same list on big integers, one bit per example, so
it evaluates every example at once. Operations: and, or, xor, not, constants 0 and all-ones. Building the list folds
constants, drops pass-through tables, shares identical operations, and keeps only values that reach an output.

Readout: each class's group of last-layer tables is counted with full and half adders into a binary counter; a scan
keeps the first class with the strictly highest count (the lowest class wins ties), as one-hot words.
"""

from .profile_bounds import WORD_BITS

from .costs import VALUES as COSTS
import json
import math
import struct

ALL_ONES = "all"
# WebAssembly locals act as registers; 64 keeps spills rare at a few thousand live words without slowing
# engine compilation, and memory pages must hold the input words, the outputs and every spill slot.
WASM_LOCALS = COSTS["WASM_LOCALS"]
WASM_PAGES = COSTS["WASM_PAGES"]
# WebAssembly memory32 has 32-bit byte addresses and 64-KiB pages.
WASM32_MAX_PAGES = (1 << 32) // (1 << 16)
# WebAssembly local indices are u32, including the two address parameters.
WASM_MAX_LOCALS = (1 << 32) - 2


class SSA:
    def __init__(self, n_inputs):
        self.ops = []                  # (op, a, b) with a, b value ids; ("in", k, None); ("const", 0|ALL_ONES, None)
        self.memo = {}
        self.inputs = [self._add(("in", k, None)) for k in range(n_inputs)]
        self.zero, self.ones = self._add(("const", 0, None)), self._add(("const", ALL_ONES, None))

    def _add(self, key):
        if key not in self.memo:
            self.memo[key] = len(self.ops)
            self.ops.append(key)
        return self.memo[key]

    def NOT(self, a):
        op = self.ops[a]
        if op[0] == "not":
            return op[1]
        if a == self.zero:
            return self.ones
        if a == self.ones:
            return self.zero
        return self._add(("not", a, None))

    def bin(self, op, a, b):
        if a > b:
            a, b = b, a
        z, o = self.zero, self.ones
        if op == "and":
            if z in (a, b):
                return z
            if a == o:
                return b
            if b == o or a == b:
                return a
        elif op == "or":
            if o in (a, b):
                return o
            if a == z:
                return b
            if b == z or a == b:
                return a
        elif op == "xor":
            if a == b:
                return z
            if a == z:
                return b
            if b == z:
                return a
            if a == o:
                return self.NOT(b)
            if b == o:
                return self.NOT(a)
        return self._add((op, a, b))

    AND = lambda self, a, b: self.bin("and", a, b)
    OR = lambda self, a, b: self.bin("or", a, b)
    XOR = lambda self, a, b: self.bin("xor", a, b)

    def table(self, t, a, b):
        """Table t (Table 1 numbering: entries f(0,0) f(0,1) f(1,0) f(1,1) are the bits of t, highest first)."""
        A, B, N = self.AND, self.OR, self.NOT
        return [lambda: self.zero, lambda: A(a, b), lambda: A(a, N(b)), lambda: a, lambda: A(N(a), b),
                lambda: b, lambda: self.XOR(a, b), lambda: B(a, b), lambda: N(B(a, b)),
                lambda: N(self.XOR(a, b)), lambda: N(b), lambda: B(a, N(b)), lambda: N(a),
                lambda: B(N(a), b), lambda: N(A(a, b)), lambda: self.ones][t]()

    def any(self, items):
        acc = self.zero
        for v in items:
            acc = self.OR(acc, v)
        return acc

    def all(self, items):
        acc = self.ones
        for v in items:
            acc = self.AND(acc, v)
        return acc


def load_model(path):
    """Layers as {tables, wires} (training output), as columns {a, b, table}, or as {inputs, entries} with the four
    entries indexed by a + 2b."""
    with open(path) as f:
        m = json.load(f)
    layers = []
    for layer in m["layers"]:
        if "wires" in layer:
            layers.append(list(zip(layer["tables"], (tuple(w) for w in layer["wires"]))))
        elif "table" in layer:
            layers.append(list(zip(layer["table"], zip(layer["a"], layer["b"]))))
        else:   # entries indexed by a + 2b -> Table 1 number, bits f(0,0) f(0,1) f(1,0) f(1,1)
            layers.append([(e[0] << 3 | e[2] << 2 | e[1] << 1 | e[3], tuple(i))
                           for i, e in zip(layer["inputs"], layer["entries"])])
    n_in = m.get("inputs") or m.get("input_bits") or 27
    classes = m.get("classes") or m.get("groups") or 9
    return m, n_in, classes, layers


def network(g, layers, inputs):
    values = inputs
    for layer in layers:
        values = [g.table(t, values[u], values[v]) for t, (u, v) in layer]
    return values


def popcount(g, bits):
    """Bit-sliced count of the given words: returns counter words, least significant first."""
    columns, out = [list(bits)], []
    while columns:
        col = columns.pop(0)
        nxt = []
        while len(col) >= 3:
            a, b, c = col.pop(), col.pop(), col.pop()
            t = g.XOR(a, b)
            col.insert(0, g.XOR(t, c))
            nxt.append(g.OR(g.AND(a, b), g.AND(t, c)))
        if len(col) == 2:
            a, b = col
            col = [g.XOR(a, b)]
            nxt.append(g.AND(a, b))
        out.append(col[0] if col else g.zero)
        if nxt:
            columns.insert(0, nxt) if not columns else columns[0].extend(nxt)
    return out


def greater(g, x, y):
    """x > y for bit-sliced counters (least significant first, equal widths)."""
    gt, eq = g.zero, g.ones
    for xa, yb in zip(reversed(x), reversed(y)):
        gt = g.OR(gt, g.AND(eq, g.AND(xa, g.NOT(yb))))
        eq = g.AND(eq, g.NOT(g.XOR(xa, yb)))
    return gt


def argmax_onehot(g, counters):
    width = max(len(c) for c in counters)
    counters = [c + [g.zero] * (width - len(c)) for c in counters]
    best, onehot = counters[0], [g.ones]
    for c in counters[1:]:
        take = greater(g, c, best)
        best = [g.XOR(b, g.AND(g.XOR(b, n), take)) for b, n in zip(best, c)]
        onehot = [g.AND(h, g.NOT(take)) for h in onehot] + [take]
    return onehot


def readout(g, last, classes):
    size = len(last) // classes
    return argmax_onehot(g, [popcount(g, last[k * size:(k + 1) * size]) for k in range(classes)])


LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def ttt_guard(g, mine, theirs, proposal):
    """The paper's guard, bit-sliced: keep a one-hot proposal on an empty cell that misses no win or needed block;
    otherwise the first winning cell, else the first blocking cell, else the first empty cell."""
    empty = [g.NOT(g.OR(mine[c], theirs[c])) for c in range(9)]

    def completes(side, c):
        return g.AND(empty[c], g.any(g.AND(side[p], side[q]) for line in LINES if c in line
                                     for p, q in [tuple(x for x in line if x != c)]))
    win = [completes(mine, c) for c in range(9)]
    block = [completes(theirs, c) for c in range(9)]
    any_win, any_block = g.any(win), g.any(block)
    seen, twice = g.zero, g.zero
    for p in proposal:
        twice = g.OR(twice, g.AND(seen, p))
        seen = g.OR(seen, p)
    onehot = g.AND(seen, g.NOT(twice))
    fits = g.any(g.all([proposal[c], empty[c], g.OR(g.NOT(any_win), win[c]),
                        g.OR(any_win, g.OR(g.NOT(any_block), block[c]))]) for c in range(9))
    keep = g.AND(onehot, fits)

    def first(cells):
        before, out = g.zero, []
        for v in cells:
            out.append(g.AND(v, g.NOT(before)))
            before = g.OR(before, v)
        return out
    fw, fb, fe = first(win), first(block), first(empty)
    fallback = [g.OR(g.AND(any_win, fw[c]), g.AND(g.NOT(any_win), g.OR(g.AND(any_block, fb[c]),
                                                                       g.AND(g.NOT(any_block), fe[c]))))
                for c in range(9)]
    return [g.OR(g.AND(keep, proposal[c]), g.AND(g.NOT(keep), fallback[c])) for c in range(9)]


def build(model_path, guard=False):
    m, n_in, classes, layers = load_model(model_path)
    g = SSA(n_in)
    last = network(g, layers, g.inputs)
    proposal = readout(g, last, classes)
    outputs = list(proposal)
    if guard:
        outputs = ttt_guard(g, g.inputs[0:9], g.inputs[9:18], proposal) + outputs
    return g, outputs, m


def live_ops(g, outputs):
    need = set(outputs)
    for v in range(len(g.ops) - 1, -1, -1):
        if v in need:
            op, a, b = g.ops[v]
            if op in ("and", "or", "xor"):
                need.update((a, b))
            elif op == "not":
                need.add(a)
    return [v for v in range(len(g.ops)) if v in need]


def evaluate(g, outputs, input_words, lanes):
    """Big-integer bit-sliced evaluation: input_words[k] has bit l = input k of example l."""
    mask, val = (1 << lanes) - 1, {}
    for v in live_ops(g, outputs):
        op, a, b = g.ops[v]
        val[v] = (input_words[a] if op == "in" else (mask if a == ALL_ONES else 0) if op == "const" else
                  ~val[a] & mask if op == "not" else val[a] & val[b] if op == "and" else
                  val[a] | val[b] if op == "or" else val[a] ^ val[b])
    return [val[o] for o in outputs]


# ---------- register allocation over the live SSA list (straight line, furthest next use spills) ----------
def allocate(g, outputs, registers, first_slot):
    """Returns (program, slots): program items are ("load_in", reg, k), ("load_s", reg, slot), ("store_s", slot, reg),
    ("const", reg, 0|ALL_ONES), ("mov", dst, src), ("not", reg), (op, dst, src); slots maps slot -> value id."""
    order = live_ops(g, outputs)
    uses = {}
    for i, v in enumerate(order):
        op, a, b = g.ops[v]
        for x in ((a, b) if op in ("and", "or", "xor") else (a,) if op == "not" else ()):
            uses.setdefault(x, []).append(i)
    end = len(order)
    for k, o in enumerate(outputs):
        uses.setdefault(o, []).append(end + k)
    for x in uses:
        uses[x].reverse()          # pop() gives the next use

    def next_use(x):
        return uses[x][-1] if uses.get(x) else math.inf
    prog, reg_of, holder, slot_of, slots = [], {}, {r: None for r in registers}, {}, {}
    free_slot = [first_slot]

    def resident(x):           # values that can be reloaded without a spill
        return g.ops[x][0] in ("in", "const") or x in slot_of

    def evict(protect):
        cands = [r for r in registers if holder[r] is not None and r not in protect]
        r = max(cands, key=lambda r: next_use(holder[r]))
        x = holder[r]
        if not resident(x) and next_use(x) < math.inf:
            slot_of[x] = free_slot[0]
            slots[free_slot[0]] = x
            free_slot[0] += 1
            prog.append(("store_s", slot_of[x], r))
        del reg_of[x]
        holder[r] = None
        return r

    def take(protect):
        for r in registers:
            if holder[r] is None:
                return r
        return evict(protect)

    def materialize(x, protect):
        if x in reg_of:
            return reg_of[x]
        r = take(protect)
        op, a, _ = g.ops[x]
        prog.append(("load_in", r, a) if op == "in" else ("const", r, a) if op == "const" else
                    ("load_s", r, slot_of[x]))
        reg_of[x], holder[r] = r, x
        return r

    def release_dead(x):
        if x in reg_of and not uses.get(x):
            holder[reg_of.pop(x)] = None

    for i, v in enumerate(order):
        op, a, b = g.ops[v]
        if op in ("in", "const"):
            continue
        if op == "not":
            ra = materialize(a, set())
            uses[a].pop()
            if not uses[a]:
                del reg_of[a]
                dst = ra
            else:
                dst = take({ra})
                prog.append(("mov", dst, ra))
            prog.append(("not", dst))
        else:
            ra = materialize(a, set())
            rb = materialize(b, {ra})
            uses[a].pop()
            uses[b].pop()
            if not uses[a] and a != b:
                del reg_of[a]
                dst, src = ra, rb
            elif not uses[b] and a != b:
                del reg_of[b]
                dst, src = rb, ra
            else:
                dst = take({ra, rb})
                prog.append(("mov", dst, ra))
                src = rb
            prog.append((op, dst, src))
            release_dead(b)
            release_dead(a)
        holder[dst] = v
        reg_of[v] = dst
    for k, o in enumerate(outputs):
        r = materialize(o, set())
        prog.append(("store_s", k, r))
        slots[k] = o
        uses[o].pop()
        release_dead(o)
    return prog, slots


# ---------- x86-64 (profile 4) ----------
# Profile 4 registers every caller-saved general register; rdi and rsi hold the two region bases.
X86_REGS = ["rax", "rcx", "rdx", "r8", "r9", "r10", "r11"]


def x86_program(g, outputs):
    prog, slots = allocate(g, outputs, X86_REGS, len(outputs))
    out = []
    for item in prog:
        kind = item[0]
        if kind == "load_in":
            out.append(["load", item[1], "rdi", 8 * item[2]])
        elif kind == "load_s":
            out.append(["load", item[1], "rsi", 8 * item[2]])
        elif kind == "store_s":
            out.append(["store", "rsi", 8 * item[1], item[2]])
        elif kind == "const":
            out.append(["xor", item[1], item[1]] if item[2] == 0 else ["mov", item[1], -1])
        elif kind == "mov":
            out.append(["mov", item[1], item[2]])
        elif kind == "not":
            out.append(["not", item[1]])
        else:
            out.append([kind, item[1], item[2]])
    out.append(["load", "rax", "rsi", 0])
    return out, slots


def spec_terms(g, outputs, slots, lets, c64):
    """Mirrored let-DAG: one let per live value; memory of region s and the rax output."""
    name = {}
    for v in live_ops(g, outputs):
        op, a, b = g.ops[v]
        if op == "in":
            name[v] = ["initial", "x", a]
        elif op == "const":
            name[v] = c64(0 if a == 0 else (1 << WORD_BITS) - 1)
        elif op == "not":
            name[v] = lets(["xor", name[a], c64((1 << WORD_BITS) - 1)])
        else:
            name[v] = lets([op, name[a], name[b]])
    words = [name[slots[k]] for k in range(len(slots))]
    return words, name[outputs[0]]


# ---------- WebAssembly ----------
def uleb(n):
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def sleb(n):
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        done = (n == 0 and not byte & WORD_BITS) or (n == -1 and byte & WORD_BITS)
        out.append(byte | (0 if done else 0x80))
        if done:
            return bytes(out)


def wasm_module(g, outputs, locals_count=WASM_LOCALS, pages=WASM_PAGES):
    """Module exporting memory and run(x_address, s_address); locals 2.. act as registers."""
    from .costs import positive
    positive(locals_count, "WebAssembly locals")
    positive(pages, "WebAssembly pages")
    if locals_count > WASM_MAX_LOCALS:
        raise ValueError("WebAssembly local indices exceed their unsigned-32 width")
    if pages > WASM32_MAX_PAGES:
        raise ValueError("WebAssembly memory32 page count exceeds its 32-bit address space")
    regs = list(range(2, 2 + locals_count))
    prog, slots = allocate(g, outputs, regs, len(outputs))
    body = bytearray()
    get, set_ = lambda r: b"\x20" + uleb(r), lambda r: b"\x21" + uleb(r)
    load = lambda base, off: get(base) + b"\x29\x03" + uleb(off)            # i64.load align=8
    for item in prog:
        kind = item[0]
        if kind == "load_in":
            body += load(0, 8 * item[2]) + set_(item[1])
        elif kind == "load_s":
            body += load(1, 8 * item[2]) + set_(item[1])
        elif kind == "store_s":
            body += get(1) + get(item[2]) + b"\x37\x03" + uleb(8 * item[1])  # i64.store align=8
        elif kind == "const":
            body += b"\x42" + sleb(0 if item[2] == 0 else -1) + set_(item[1])
        elif kind == "mov":
            body += get(item[2]) + set_(item[1])
        elif kind == "not":
            body += get(item[1]) + b"\x42\x7f\x85" + set_(item[1])           # xor with -1
        else:
            body += get(item[1]) + get(item[2]) + {"and": b"\x83", "or": b"\x84", "xor": b"\x85"}[kind] + set_(item[1])
    func = uleb(1) + uleb(locals_count) + b"\x7e" + bytes(body) + b"\x0b"
    section = lambda sid, payload: bytes([sid]) + uleb(len(payload)) + payload
    name = lambda s: uleb(len(s)) + s.encode()
    module = b"\0asm" + struct.pack("<I", 1)
    module += section(1, uleb(1) + b"\x60\x02\x7f\x7f\x00")
    module += section(3, uleb(1) + uleb(0))
    module += section(5, uleb(1) + b"\x00" + uleb(pages))
    module += section(7, uleb(2) + name("run") + b"\x00" + uleb(0) + name("memory") + b"\x02" + uleb(0))
    module += section(10, uleb(1) + uleb(len(func)) + func)
    return module, len(prog), max(slots) + 1
