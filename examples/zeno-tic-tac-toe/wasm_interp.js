// Executes a module produced by tablec.wasm_module without compiling it: the five instruction kinds the compiler
// emits (local.get/set, i64.load/store, i64.const, i64.and/or/xor). Used by the page as a fallback and by
// check_interp.mjs as a second execution of the same bytes.
function interpretModule(bytes) {
  let p = 8;
  const leb = () => { let r = 0, s = 0, b; do { b = bytes[p++]; r += (b & 0x7f) * 2 ** s; s += 7; } while (b & 0x80); return r; };
  const sleb = () => { let r = 0n, s = 0n, b; do { b = bytes[p++]; r |= BigInt(b & 0x7f) << s; s += 7n; } while (b & 0x80);
    if (b & 0x40) r -= 1n << s; return BigInt.asUintN(64, r); };
  let pages = 1, body = -1;
  while (p < bytes.length) {
    const id = bytes[p++], len = leb(), end = p + len;
    if (id === 5) { leb(); p++; pages = leb(); }
    if (id === 10) { leb(); leb(); body = p; }
    p = end;
  }
  if (body < 0) throw new Error("module has no code section");
  p = body;
  let nlocals = 2;
  for (let groups = leb(); groups > 0; groups--) { nlocals += leb(); p++; }
  const code = [];
  while (bytes[p] !== 0x0b) {
    const op = bytes[p++];
    if (op === 0x20 || op === 0x21) code.push([op, leb()]);
    else if (op === 0x29 || op === 0x37) { leb(); code.push([op, leb()]); }
    else if (op === 0x42) code.push([op, sleb()]);
    else if (op >= 0x83 && op <= 0x85) code.push([op, 0]);
    else throw new Error("unexpected opcode " + op);
  }
  const memory = { buffer: new ArrayBuffer(pages * 65536) };
  const words = new BigUint64Array(memory.buffer);
  const run = (x, s) => {
    const loc = new Array(nlocals).fill(0n), st = [];
    loc[0] = BigInt(x); loc[1] = BigInt(s);
    for (const [op, a] of code) {
      if (op === 0x20) st.push(loc[a]);
      else if (op === 0x21) loc[a] = st.pop();
      else if (op === 0x29) st.push(words[(Number(st.pop()) + a) / 8]);
      else if (op === 0x37) { const v = st.pop(); words[(Number(st.pop()) + a) / 8] = v; }
      else if (op === 0x42) st.push(a);
      else { const b = st.pop(), c = st.pop(); st.push(op === 0x83 ? c & b : op === 0x84 ? c | b : c ^ b); }
    }
  };
  return { run, memory };
}
