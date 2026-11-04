#[no_mangle]
pub extern "C" fn zeno_baseline(x: u64) -> u64 { x.count_ones() as u64 }
