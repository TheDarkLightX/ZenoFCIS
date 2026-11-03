"""Layered-table compiler: folding, big-integer evaluation against a direct evaluation, native x86-64 and WebAssembly
runs against the big-integer evaluation, and the Zeno Tic Tac Toe step against its per-case reference."""

import ctypes
import json
import mmap
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from machine_code import tables
from machine_code.targets import encode_instruction
from machine_code.profile4 import X86

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "zeno-tic-tac-toe"
LANES = 64


def random_model(seed, n_in=12, widths=(24, 24, 18), classes=6):
    rng = random.Random(seed)
    layers, prev = [], n_in
    for w in widths:
        layers.append({"tables": [rng.randrange(16) for _ in range(w)],
                       "wires": [[rng.randrange(prev), rng.randrange(prev)] for _ in range(w)]})
        prev = w
    return {"inputs": n_in, "classes": classes, "widths": list(widths), "layers": layers}


def direct_class(model, bits):
    values = bits
    for layer in model["layers"]:
        values = [(t >> (3 - (2 * values[u] + values[v]))) & 1 for t, (u, v) in zip(layer["tables"], layer["wires"])]
    size = len(values) // model["classes"]
    counts = [sum(values[k * size:(k + 1) * size]) for k in range(model["classes"])]
    return counts.index(max(counts))


def compiled(model, directory):
    path = Path(directory) / "model.json"
    path.write_text(json.dumps(model))
    g, outputs, _ = tables.build(str(path))
    return g, outputs


def words_of(rows, n_in):
    return [sum(row[k] << l for l, row in enumerate(rows)) for k in range(n_in)]


class TablesTest(unittest.TestCase):
    def test_folding_and_sharing(self):
        g = tables.SSA(2)
        a, b = g.inputs
        self.assertEqual(g.AND(a, g.zero), g.zero)
        self.assertEqual(g.OR(a, g.ones), g.ones)
        self.assertEqual(g.XOR(a, a), g.zero)
        self.assertEqual(g.NOT(g.NOT(a)), a)
        self.assertEqual(g.AND(a, b), g.AND(b, a))
        self.assertEqual(g.table(3, a, b), a)
        self.assertEqual(g.table(10, a, b), g.NOT(b))

    def test_big_integer_evaluation_matches_direct_evaluation(self):
        for seed in range(3):
            model = random_model(seed)
            with tempfile.TemporaryDirectory() as d:
                g, outputs = compiled(model, d)
            rng = random.Random(100 + seed)
            rows = [[rng.randrange(2) for _ in range(model["inputs"])] for _ in range(300)]
            got = tables.evaluate(g, outputs, words_of(rows, model["inputs"]), len(rows))
            for l, row in enumerate(rows):
                onehot = [(w >> l) & 1 for w in got]
                self.assertEqual(sum(onehot), 1)
                self.assertEqual(onehot.index(1), direct_class(model, row), f"seed {seed} example {l}")

    @unittest.skipUnless(platform.system() == "Linux" and platform.machine() in ("x86_64", "AMD64"), "needs x86-64 Linux")
    def test_native_x86_matches_big_integer_evaluation(self):
        model = random_model(7)
        with tempfile.TemporaryDirectory() as d:
            g, outputs = compiled(model, d)
        program, slots = tables.x86_program(g, outputs)
        code = b"".join(encode_instruction(X86, i) for i in program) + b"\xc3"
        buf = mmap.mmap(-1, len(code), prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
        buf.write(code)
        run = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.addressof(ctypes.c_char.from_buffer(buf)))
        rng = random.Random(8)
        rows = [[rng.randrange(2) for _ in range(model["inputs"])] for _ in range(LANES)]
        words = words_of(rows, model["inputs"])
        x = (ctypes.c_uint64 * len(words))(*words)
        s = (ctypes.c_uint64 * len(slots))()
        run(ctypes.addressof(x), ctypes.addressof(s))
        self.assertEqual([s[k] for k in range(len(outputs))], tables.evaluate(g, outputs, words, LANES))
        del run, x, s
        buf.close()

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_webassembly_matches_big_integer_evaluation(self):
        model = random_model(9)
        with tempfile.TemporaryDirectory() as d:
            g, outputs = compiled(model, d)
            module, _, _ = tables.wasm_module(g, outputs)
            rng = random.Random(10)
            rows = [[rng.randrange(2) for _ in range(model["inputs"])] for _ in range(LANES)]
            words = words_of(rows, model["inputs"])
            (Path(d) / "m.wasm").write_bytes(module)
            script = ("const fs=require('fs');const [m,w,n]=process.argv.slice(1);"
                      "WebAssembly.instantiate(fs.readFileSync(m)).then(({instance})=>{"
                      "const mem=new BigUint64Array(instance.exports.memory.buffer);"
                      "JSON.parse(w).forEach((v,k)=>{mem[k]=BigInt(v);});instance.exports.run(0,1024);"
                      "const out=[];for(let k=0;k<Number(n);k++)out.push(mem[128+k].toString());"
                      "console.log(JSON.stringify(out));});")
            result = subprocess.run(["node", "-e", script, str(Path(d) / "m.wasm"), json.dumps([str(v) for v in words]),
                                     str(len(outputs))], check=True, capture_output=True, text=True)
        self.assertEqual([int(v) for v in json.loads(result.stdout)], tables.evaluate(g, outputs, words, LANES))

    def test_zeno_step_matches_reference_on_a_sample(self):
        sys.path.insert(0, str(EXAMPLE))
        import zeno_ttt
        g, outputs, model = zeno_ttt.build_step(str(EXAMPLE / "model.json"))
        sample = random.Random(11).sample(zeno_ttt.cases(), 400)
        got = tables.evaluate(g, outputs, zeno_ttt.case_words(sample), len(sample))
        for l, case in enumerate(sample):
            self.assertEqual(tuple((got[k] >> l) & 1 for k in range(zeno_ttt.N_OUT)),
                             zeno_ttt.reference_step(model, *case), str(case))


if __name__ == "__main__":
    unittest.main()
