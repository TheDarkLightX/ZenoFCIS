// Run the Zeno step module on every case (64 per call); record the 40 output bits per case as a hex string.
// Usage: node check_step.mjs BUILD_DIR ; writes BUILD_DIR/step-results.json
import fs from "fs";

const dir = process.argv[2];
const cases = JSON.parse(fs.readFileSync(`${dir}/cases.json`)).cases;   // [x, o, h (-1 none), machineX]
const { instance } = await WebAssembly.instantiate(fs.readFileSync(`${dir}/zeno-step.wasm`));
const { run, memory } = instance.exports;
const words = new BigUint64Array(memory.buffer);
const X = 0, S = 1024, out = [];
for (let start = 0; start < cases.length; start += 64) {
  const batch = cases.slice(start, start + 64);
  const w = new Array(28).fill(0n);
  batch.forEach(([x, o, h, mx], lane) => {
    const bit = 1n << BigInt(lane);
    for (let c = 0; c < 9; c++) { if ((x >> c) & 1) w[c] |= bit; if ((o >> c) & 1) w[9 + c] |= bit; }
    if (h >= 0) w[18 + h] |= bit;
    if (mx) w[27] |= bit;
  });
  w.forEach((v, k) => { words[X / 8 + k] = v; });
  run(X, S);
  batch.forEach((_, lane) => {
    let v = 0n;
    for (let k = 0; k < 40; k++) v |= ((words[S / 8 + k] >> BigInt(lane)) & 1n) << BigInt(k);
    out.push(v.toString(16));
  });
}
const reps = 20000, t0 = process.hrtime.bigint();
for (let i = 0; i < reps; i++) run(X, S);
const ns = Number(process.hrtime.bigint() - t0) / reps;
fs.writeFileSync(`${dir}/step-results.json`, JSON.stringify({ node: process.version, ns_per_call_64_cases: Math.round(ns), out }));
console.log("cases", out.length, "ns per call (64 cases)", Math.round(ns));
