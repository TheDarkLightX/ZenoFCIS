// Generated from the frozen legacy integer-Boolean contract: only integer 1 is true.
#[no_mangle]
pub extern "C" fn zeno_baseline(args: &[u64; 4], out: &mut [u64; 3]) {
    let a = (args[0] as u128) | ((args[1] as u128) << 64);
    let b = (args[2] as u128) | ((args[3] as u128) << 64);
    out[0] = ((a == 1) && (b == 1)) as u64;
    out[1] = 0;
    out[2] = 0;
}
