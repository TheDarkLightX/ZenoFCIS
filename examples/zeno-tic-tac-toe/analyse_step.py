"""Check the deployed Zeno step module (its Node outputs) against the reference on every case, then analyse the
games it plays: worst case over every human strategy for each machine side, and whether every machine move keeps
the minimax value. Usage: python3 analyse_step.py MODEL_JSON BUILD_DIR"""
import json
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ttt  # noqa: E402
import zeno_ttt  # noqa: E402

m = json.load(open(sys.argv[1]))
build = Path(sys.argv[2])
cases = [(x, o, None if h < 0 else h, bool(mx)) for x, o, h, mx in json.load(open(build / "cases.json"))["cases"]]
res = json.load(open(build / "step-results.json"))
table = {}
mism = 0
for case, hexv in zip(cases, res["out"]):
    v = int(hexv, 16)
    bits = tuple((v >> k) & 1 for k in range(40))
    table[case] = bits
    mism += bits != zeno_ttt.reference_step(m, *case)


def step(x, o, h, mx):
    b = table[(x, o, h, mx)]
    x2 = sum(b[c] << c for c in range(9))
    o2 = sum(b[9 + c] << c for c in range(9))
    move = next((c for c in range(9) if b[18 + c]), None)
    return x2, o2, move, b[36], b[37], b[38], b[39]


@lru_cache(maxsize=None)
def worst(x, o, mx):
    """Worst result for the machine from a board where it is the human's turn: 1 win, 0 draw, -1 loss."""
    results = []
    for h in ttt.empties(x, o):
        x2, o2, move, rej, wx, wo, draw = step(x, o, h, mx)
        assert not rej
        if wx or wo:
            results.append(1 if (wx and mx) or (wo and not mx) else -1)
        elif draw:
            results.append(0)
        else:
            results.append(worst(x2, o2, mx))
    return min(results)


x0, o0, first, *_ = step(0, 0, None, True)
report = {"cases": len(cases), "wasm_vs_reference_mismatches": mism, "node": res["node"],
          "ns_per_call_64_cases": res["ns_per_call_64_cases"],
          "worst_case_machine_X": worst(x0, o0, True), "worst_case_machine_O": worst(0, 0, False)}
nonoptimal = 0
for (mine, theirs), side in ttt.positions().items():
    x, o = (mine, theirs) if side == "X" else (theirs, mine)
    _, _, move, *_ = step(x, o, None, side == "X")
    nonoptimal += move not in ttt.optimal_moves(mine, theirs)
report["machine_positions"] = len(ttt.positions())
report["non_optimal_machine_moves"] = nonoptimal
print(json.dumps(report))
json.dump(report, open(build / "step-analysis.json", "w"), indent=1)
