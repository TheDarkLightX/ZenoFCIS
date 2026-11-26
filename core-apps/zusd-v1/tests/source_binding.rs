//! Keep the source inventory and the compiled native identity together.
#![cfg(feature = "std")]

use std::{path::Path, process::Command};
use zeno_fcis_codec::{CommitmentHasher, RustCryptoSha256};

#[test]
fn source_inventory_and_compiled_identity_match_current_files() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .and_then(Path::parent)
        .expect("application has a repository root");
    let checked = Command::new("python3")
        .args(["-B", "core-apps/zusd-v1/tools/source_profile.py", "--check"])
        .current_dir(root)
        .output()
        .expect("run the source inventory producer in check mode");
    assert!(
        checked.status.success(),
        "source_inventory_matches_producer: {}",
        String::from_utf8_lossy(&checked.stderr)
    );

    // Reconstruct the documented commitment from current filesystem bytes,
    // independently of encoding::core and its include_bytes! observations.
    let mut bytes = b"zusd.step4.core/1\0".to_vec();
    for row in include_str!("../src/application/source_closure.rs").lines() {
        let Some(row) = row.strip_prefix("    (\"") else {
            continue;
        };
        let (path, _) = row
            .split_once("\", include_bytes!(")
            .expect("generated source inventory row");
        let source = std::fs::read(root.join(path)).expect("read an inventoried source");
        for value in [path.as_bytes(), source.as_slice()] {
            bytes.extend_from_slice(
                &u64::try_from(value.len())
                    .expect("source length fits the commitment grammar")
                    .to_be_bytes(),
            );
            bytes.extend_from_slice(value);
        }
    }
    assert_eq!(
        *RustCryptoSha256::hash(&bytes).as_bytes(),
        zenofcis_zusd_v1::application::evaluator_identity(),
        "compiled_native_identity_matches_current_source_bytes"
    );
}
