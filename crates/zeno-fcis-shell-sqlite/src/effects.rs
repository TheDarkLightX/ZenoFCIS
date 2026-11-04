//! Trusted adapter between shell-effects port data and the V2 Authority.
//!
//! A shell program carries
//! [`PublicationData`](zeno_fcis_shell::effects::port::PublicationData): the original inputs, the
//! Authority identity and the publication subject. That data grants nothing.
//! Before a commit, the trusted driver rebuilds the genuine publication from
//! the inputs through Authority and refuses data that names another
//! Authority or another subject, so replay and simulation can never mint a
//! publication. The V2 shell's own APIs are unchanged;
//! [`production`](crate::effects::production)
//! mounts them behind the ports.

/// Bounded worker wire requests over supervisor-held opaque intent handles.
pub mod channel;
/// Durable reservation byte storage; restoration remains a pure shell function.
pub mod durable;
/// Linux x86-64 native leaf supervision and dedicated dispatch IPC.
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub mod native_worker;
/// Compatibility module for the trusted dispatcher API.
pub mod owner;
/// Trusted dispatch over retained intents, current grants and durable policies.
pub use owner as dispatcher;
/// The production SQLite handler behind the shell-effects ports.
pub mod production;

/// Shared publication admission; retained here for source compatibility.
pub use zeno_fcis_authority::shell_backend::{
    Unbound, audited_publication, bind_publication, publication_data, store_identity,
};
