// Second execution of the Zeno step module: interpret its bytes (wasm_interp.js, the code the page inlines) on every
// case and compare with the V8 results. Usage: node check_interp.mjs BUILD_DIR
import fs from "fs";
const dir = process.argv[2];
const interpretModule = new Function(fs.readFileSync(new URL("./wasm_interp.js", import.meta.url), "utf8") + "\nreturn interpretModule;")();
const cases = JSON.parse(fs.readFileSync(`${dir}/cases.json`)).cases;
const v8 = JSON.parse(fs.readFileSync(`${dir}/step-results.json`)).out;
const { run, memory } = interpretModule(new Uint8Array(fs.readFileSync(`${dir}/zeno-step.wasm`)));
const words = new BigUint64Array(memory.buffer);
let mismatches = 0;
for (let start = 0; start < cases.length; start += 64) {
  const batch = cases.slice(start, start + 64), w = new Array(28).fill(0n);
  batch.forEach(([x, o, h, mx], lane) => { const bit = 1n << BigInt(lane);
    for (let c = 0; c < 9; c++) { if ((x >> c) & 1) w[c] |= bit; if ((o >> c) & 1) w[9 + c] |= bit; }
    if (h >= 0) w[18 + h] |= bit; if (mx) w[27] |= bit; });
  w.forEach((v, k) => { words[k] = v; });
  run(0, 1024);
  batch.forEach((_, lane) => { let v = 0n;
    for (let k = 0; k < 40; k++) v |= ((words[128 + k] >> BigInt(lane)) & 1n) << BigInt(k);
    if (v.toString(16) !== v8[start + lane]) mismatches++; });
}
console.log(JSON.stringify({ cases: cases.length, interpreter_vs_v8_mismatches: mismatches }));
