//! The contract review's input domains and its evaluation of inputs through
//! the bound Authority. The review itself, its packet and its mutants stay in
//! the command line tool.

pub mod domain;
pub mod evaluate;

/// Judge-side sources used to build and enumerate native frames for slicing receipts.
/// Embed them in the owning crate so the CLI also builds from published crate archives.
#[doc(hidden)]
pub const SLICE_BUILD_SOURCES: &[(&str, &[u8])] = &[
    ("contract/domain.rs", include_bytes!("review/domain.rs")),
    (
        "contract/domain/leaf.rs",
        include_bytes!("review/domain/leaf.rs"),
    ),
    ("contract/evaluate.rs", include_bytes!("review/evaluate.rs")),
];
