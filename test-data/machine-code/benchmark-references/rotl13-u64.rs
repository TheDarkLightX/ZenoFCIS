#[no_mangle]
pub extern "C" fn zeno_baseline(x: u64) -> u64 { x.rotate_left(13) }
