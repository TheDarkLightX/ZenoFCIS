"""Assemble the Zeno Tic Tac Toe page from the template, the checked step module and the check results; refuses to
build unless every check passed. Usage: python3 build_zeno_page.py MODEL_JSON BUILD_DIR OUT_HTML"""
import base64
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from machine_code import tables as tablec  # noqa: E402
import ttt  # noqa: E402
import zeno_ttt  # noqa: E402

model_path, build, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
analysis = json.load(open(build / "step-analysis.json"))
assert analysis["wasm_vs_reference_mismatches"] == 0 and analysis["non_optimal_machine_moves"] == 0
assert analysis["worst_case_machine_X"] == 0 and analysis["worst_case_machine_O"] == 0
interp = json.loads(subprocess.run(["node", str(HERE / "check_interp.mjs"), str(build)], check=True,
                                   capture_output=True, text=True).stdout)
assert interp["interpreter_vs_v8_mismatches"] == 0 and interp["cases"] == analysis["cases"]

g, outputs, m = zeno_ttt.build_step(model_path)
ops = sum(1 for v in tablec.live_ops(g, outputs) if g.ops[v][0] not in ("in", "const"))
wasm = (build / "zeno-step.wasm").read_bytes()
cases = json.load(open(build / "cases.json"))["cases"]
outs = json.load(open(build / "step-results.json"))["out"]
guard = 0
for (x, o, h, mx), hexv in zip(cases, outs):
    if h < 0 and not ttt.terminal(x, o) and (bin(x).count("1") == bin(o).count("1")) == bool(mx):
        v = int(hexv, 16)
        guard += any(((v >> (18 + c)) & 1) != ((v >> (27 + c)) & 1) for c in range(9))
fmt = lambda n: f"{n:,}"
page = (HERE / "page.template.html").read_text()
for key, value in {"POSITIONS": fmt(analysis["machine_positions"]), "CASES": fmt(analysis["cases"]),
                   "TABLES": fmt(sum(m["widths"])), "OPS": fmt(ops), "GUARD": fmt(guard),
                   "KB": fmt(round(len(wasm) / 1024)), "WASM": base64.b64encode(wasm).decode(),
                   "INTERPRETER": (HERE / "wasm_interp.js").read_text()}.items():
    page = page.replace(f"/*{key}*/", value)
assert "/*" not in page.replace("/* Layout", "")
out.write_text(page)
print(json.dumps({"page": str(out), "bytes": len(page), "logic_ops": ops, "guard_replacements": guard}))
