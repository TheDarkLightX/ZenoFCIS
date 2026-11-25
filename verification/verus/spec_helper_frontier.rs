//! Verifies the helper-frontier walk shared by `Lowerer::parts` and the
//! resource preflight, on the same source file the runtime crate compiles.
#![forbid(unsafe_code)]
#![allow(dead_code)]
#![cfg_attr(verus_keep_ghost, feature(proc_macro_hygiene))]
extern crate alloc;

#[path = "../../crates/zeno-fcis-spec/src/syntax_certificate.rs"]
mod syntax_certificate;
#[path = "../../crates/zeno-fcis-spec/src/helper_frontier.rs"]
mod helper_frontier;

#[cfg(test)]
#[path = "spec_helper_frontier_tests.rs"]
mod tests;
