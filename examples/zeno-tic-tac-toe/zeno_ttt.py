"""Zeno Tic Tac Toe: the whole game step as one bit-sliced straight-line function, built from a two-sided table
network, the rule guard and the game rules; checked exhaustively.

Step inputs (words of region x; bit l of every word belongs to case l):
  0-8 X stones, 9-17 O stones, 18-26 the human's move (one-hot; all zero = no move this call), 27 machine plays X.
Step outputs (words of region s):
  0-8 X stones after, 9-17 O stones after, 18-26 the machine's move (one-hot, zero if it did not move),
  27-35 the network's proposal (zero if the machine did not move), 36 human move rejected,
  37 X has a line, 38 O has a line, 39 draw.
Rules: a human move is accepted when it is exactly one empty cell, the game is not over and it is the human's turn;
a rejected move changes nothing. After an accepted move, or with no move, the machine moves if the game is not over
and it is the machine's turn. X moves when both sides have the same number of stones.

Usage: python3 zeno_ttt.py MODEL_JSON OUT_DIR
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from machine_code import tables as tablec  # noqa: E402
import ttt  # noqa: E402

N_IN, N_OUT = 28, 40
# 8 pages (512 KiB) hold the 28 input words at byte 0 and the outputs and spill slots from byte 1024.
STEP_PAGES = 8


def build_step(model_path):
    m, n_in, classes, layers = tablec.load_model(model_path)
    assert n_in == 27 and classes == 9
    g = tablec.SSA(N_IN)
    I = g.inputs
    X, O, H, mX = I[0:9], I[9:18], I[18:27], I[27]
    N = g.NOT

    def lines(side):
        return g.any(g.all([side[a], side[b], side[c]]) for a, b, c in tablec.LINES)

    def parity(words):
        acc = g.zero
        for w in words:
            acc = g.XOR(acc, w)
        return acc

    def over(xs, os):
        return g.any([lines(xs), lines(os), g.all([g.OR(a, b) for a, b in zip(xs, os)])])

    x_turn = N(parity(X + O))
    human_turn = g.XOR(x_turn, mX)                       # human plays X exactly when the machine does not
    seen, twice = g.zero, g.zero
    for h in H:
        twice = g.OR(twice, g.AND(seen, h))
        seen = g.OR(seen, h)
    has_move = seen
    on_empty = g.any(g.AND(H[c], N(g.OR(X[c], O[c]))) for c in range(9))
    accepted = g.all([has_move, N(twice), on_empty, N(over(X, O)), human_turn])
    rejected = g.AND(has_move, N(accepted))
    put_x, put_o = g.AND(accepted, N(mX)), g.AND(accepted, mX)
    X1 = [g.OR(X[c], g.AND(H[c], put_x)) for c in range(9)]
    O1 = [g.OR(O[c], g.AND(H[c], put_o)) for c in range(9)]
    machine_turn = g.all([N(rejected), N(over(X1, O1)), N(g.XOR(N(parity(X1 + O1)), mX))])
    sel = lambda a, b: g.OR(g.AND(mX, a), g.AND(N(mX), b))
    mine = [sel(X1[c], O1[c]) for c in range(9)]
    theirs = [sel(O1[c], X1[c]) for c in range(9)]
    empty = [N(g.OR(X1[c], O1[c])) for c in range(9)]
    last = tablec.network(g, layers, mine + theirs + empty)
    proposal = tablec.readout(g, last, 9)
    move = tablec.ttt_guard(g, mine, theirs, proposal)
    move = [g.AND(machine_turn, v) for v in move]
    proposal = [g.AND(machine_turn, v) for v in proposal]
    X2 = [g.OR(X1[c], g.AND(move[c], mX)) for c in range(9)]
    O2 = [g.OR(O1[c], g.AND(move[c], N(mX))) for c in range(9)]
    wx, wo = lines(X2), lines(O2)
    draw = g.all([N(wx), N(wo)] + [g.OR(a, b) for a, b in zip(X2, O2)])
    return g, X2 + O2 + move + proposal + [rejected, wx, wo, draw], m


# ---------- independent reference: per-case evaluation of the same rules and the frozen network ----------
def net_proposal(m, mine, theirs):
    values = [(mine >> c) & 1 for c in range(9)] + [(theirs >> c) & 1 for c in range(9)] + \
             [1 - (((mine | theirs) >> c) & 1) for c in range(9)]
    for layer in m["layers"]:
        values = [(t >> (3 - (2 * values[u] + values[v]))) & 1 for t, (u, v) in zip(layer["tables"], layer["wires"])]
    size = len(values) // 9
    counts = [sum(values[k * size:(k + 1) * size]) for k in range(9)]
    return counts.index(max(counts))


def reference_step(m, x, o, h, machine_x):
    """h: cell or None. Returns the 40 output bits as a tuple."""
    count = bin(x).count("1") + bin(o).count("1")
    human_turn = (count % 2 == 0) != machine_x
    over = lambda a, b: ttt.won(a) or ttt.won(b) or (a | b) == ttt.FULL
    rejected = False
    if h is not None:
        if (x | o) >> h & 1 or over(x, o) or not human_turn:
            rejected = True
        elif machine_x:
            o |= 1 << h
        else:
            x |= 1 << h
    move = proposal = None
    count = bin(x).count("1") + bin(o).count("1")
    if not rejected and not over(x, o) and (count % 2 == 0) == machine_x:
        mine, theirs = (x, o) if machine_x else (o, x)
        proposal = net_proposal(m, mine, theirs)
        move = ttt.guard(mine, theirs, 1 << proposal)
        if machine_x:
            x |= 1 << move
        else:
            o |= 1 << move
    bits = [(x >> c) & 1 for c in range(9)] + [(o >> c) & 1 for c in range(9)]
    bits += [int(move == c) for c in range(9)] + [int(proposal == c) for c in range(9)]
    wx, wo = ttt.won(x), ttt.won(o)
    return tuple(bits + [int(rejected), int(wx), int(wo), int(not wx and not wo and (x | o) == ttt.FULL)])


def legal_boards():
    """Every board reachable in play, terminal ones included: set of (x, o)."""
    seen, stack = set(), [(0, 0)]
    while stack:
        x, o = stack.pop()
        if (x, o) in seen:
            continue
        seen.add((x, o))
        if ttt.won(x) or ttt.won(o) or (x | o) == ttt.FULL:
            continue
        x_turn = bin(x).count("1") == bin(o).count("1")
        for c in ttt.empties(x, o):
            stack.append((x | 1 << c, o) if x_turn else (x, o | 1 << c))
    return seen


def cases():
    return [(x, o, h, mx) for (x, o) in sorted(legal_boards()) for mx in (False, True) for h in [None] + list(range(9))]


def case_words(batch):
    words = [0] * N_IN
    for l, (x, o, h, mx) in enumerate(batch):
        for c in range(9):
            words[c] |= ((x >> c) & 1) << l
            words[9 + c] |= ((o >> c) & 1) << l
        if h is not None:
            words[18 + h] |= 1 << l
        if mx:
            words[27] |= 1 << l
    return words


if __name__ == "__main__":
    model_path, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    g, outputs, m = build_step(model_path)
    all_cases = cases()
    vals = tablec.evaluate(g, outputs, case_words(all_cases), len(all_cases))
    mism = 0
    for l, case in enumerate(all_cases):
        got = tuple((vals[k] >> l) & 1 for k in range(N_OUT))
        if got != reference_step(m, *case):
            mism += 1
            if mism <= 3:
                print("mismatch", case, got, reference_step(m, *case))
    wasm, n_ops, words = tablec.wasm_module(g, outputs, pages=STEP_PAGES)
    (out / "zeno-step.wasm").write_bytes(wasm)
    json.dump({"cases": [[x, o, -1 if h is None else h, int(mx)] for x, o, h, mx in all_cases]},
              open(out / "cases.json", "w"))
    print(json.dumps({"model": model_path, "tables": sum(m["widths"]), "cases": len(all_cases),
                      "ssa_vs_reference_mismatches": mism, "live_ssa_ops": len(tablec.live_ops(g, outputs)),
                      "wasm_bytes": len(wasm), "wasm_scratch_words": words}))
