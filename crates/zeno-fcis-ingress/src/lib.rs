//! Authenticated HTTP acquisition around the existing pure core and effect programs.
//! TLS terminates at a trusted proxy; bind this cleartext listener to loopback.
//! Configuration owns its credential, and no credential or command is traceable.
#![forbid(unsafe_code)]

mod assets;
mod durable;
mod http;
mod trace;

pub use assets::Asset;
pub use durable::{Admit, Durable};
pub use http::{Config, MAX_BODY, MAX_HEADER, MAX_PARTIES, Server, runtime};
pub use trace::{Event, Trace, TraceSink};

use zeno_fcis_codec::{CommitmentHasher, Hash32, RustCryptoSha256};

/// Legacy generated-application configuration intake cost; not a frame width.
pub const DEFAULT_CONFIGURATION_BYTES: u64 = 65_536;

fn configuration_cost(text: Option<&str>) -> std::io::Result<core::num::NonZeroU64> {
    text.map_or(Ok(DEFAULT_CONFIGURATION_BYTES), |text| {
        text.parse::<u64>()
            .map_err(|_| std::io::Error::other("configuration byte allowance must be positive"))
    })
    .and_then(|value| {
        core::num::NonZeroU64::new(value)
            .ok_or_else(|| std::io::Error::other("configuration byte allowance must be positive"))
    })
}

/// Caller-selected configuration-file cost for generated application shells.
pub fn configuration_file_limit() -> std::io::Result<core::num::NonZeroU64> {
    let text = match std::env::var("ZENO_FCIS_CONFIG_BYTES") {
        Ok(text) => Some(text),
        Err(std::env::VarError::NotPresent) => None,
        Err(_) => {
            return Err(std::io::Error::other(
                "configuration byte allowance must be UTF-8",
            ));
        }
    };
    configuration_cost(text.as_deref())
}

/// Bounded file intake, without interpreting its contents or granting authority.
pub fn read_configuration(
    path: &std::path::Path,
    max_bytes: core::num::NonZeroU64,
) -> std::io::Result<Vec<u8>> {
    use std::io::Read;
    let mut bytes = Vec::new();
    std::fs::File::open(path)?
        .take(max_bytes.get().saturating_add(1))
        .read_to_end(&mut bytes)?;
    if bytes.len() as u64 > max_bytes.get() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            "configuration exceeds selected byte allowance",
        ));
    }
    Ok(bytes)
}

#[cfg(test)]
mod caps_sweep {
    use super::*;
    #[test]
    fn configuration_costs_are_positive_and_reach_larger_file_intake() {
        for text in ["0", "-1", "false", "1.5"] {
            assert!(configuration_cost(Some(text)).is_err());
        }
        let count = DEFAULT_CONFIGURATION_BYTES + 1;
        let path = std::env::temp_dir().join(format!("config-cost-{}", std::process::id()));
        std::fs::write(&path, vec![b' '; count as usize])
            .unwrap_or_else(|error| panic!("write the test fixture: {error:?}"));
        assert!(
            read_configuration(
                &path,
                configuration_cost(None)
                    .unwrap_or_else(|error| panic!("admit the configuration cost: {error:?}"))
            )
            .is_err()
        );
        assert_eq!(
            read_configuration(
                &path,
                configuration_cost(Some(&count.to_string()))
                    .unwrap_or_else(|error| panic!("admit the configuration cost: {error:?}"))
            )
            .unwrap_or_else(|error| panic!("read the test configuration: {error:?}"))
            .len() as u64,
            count
        );
    }
    #[test]
    #[ignore = "configuration file intake cost only; no credential or command admission"]
    fn measure_configuration_bytes() {
        let count: u64 = std::env::var("CAPS_SWEEP_COUNT")
            .unwrap_or_else(|error| panic!("set CAPS_SWEEP_COUNT: {error:?}"))
            .parse()
            .unwrap_or_else(|error| panic!("parse CAPS_SWEEP_COUNT: {error:?}"));
        let path = std::env::temp_dir().join(format!(
            "configuration-scale-{}-{count}",
            std::process::id()
        ));
        std::fs::write(&path, vec![b' '; count as usize])
            .unwrap_or_else(|error| panic!("write the test fixture: {error:?}"));
        let began = std::time::Instant::now();
        assert_eq!(
            read_configuration(
                &path,
                configuration_cost(Some(&count.to_string()))
                    .unwrap_or_else(|error| panic!("admit the configuration cost: {error:?}"))
            )
            .unwrap_or_else(|error| panic!("read the test configuration: {error:?}"))
            .len() as u64,
            count
        );
        println!(
            "CAPS_MEASURE {{\"case\":\"configuration-file-intake-only\",\"bytes\":{count},\"seconds\":{}}}",
            began.elapsed().as_secs_f64()
        );
    }
}

/// An owned authenticated request. Only HTTP credential validation constructs it.
pub struct Command {
    principal: Hash32,
    contract: Hash32,
    key: Hash32,
    expected: u64,
    bytes: Vec<u8>,
}
impl Command {
    /// Validated credential's configured principal.
    pub const fn principal(&self) -> Hash32 {
        self.principal
    }
    /// SHA-256 of the complete Authority identity.
    pub const fn contract(&self) -> Hash32 {
        self.contract
    }
    /// Caller-retained retry key, scoped to this principal and contract.
    pub const fn key(&self) -> Hash32 {
        self.key
    }
    /// Original expected store revision.
    pub const fn expected(&self) -> u64 {
        self.expected
    }
    /// Exact application command envelope; never an authentication source.
    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }
    /// Durable replay key, scoped to the authenticated principal and contract.
    pub fn replay_key(&self) -> Hash32 {
        let mut bytes = b"zeno-fcis/ingress-key/1".to_vec();
        bytes.extend_from_slice(self.principal.as_bytes());
        bytes.extend_from_slice(self.contract.as_bytes());
        bytes.extend_from_slice(self.key.as_bytes());
        digest(&bytes)
    }
    /// Request identifier binds every authenticated field and exact command byte.
    pub fn id(&self) -> Hash32 {
        let mut bytes = b"zeno-fcis/ingress-request/1".to_vec();
        bytes.extend_from_slice(self.replay_key().as_bytes());
        bytes.extend_from_slice(&self.expected.to_be_bytes());
        bytes.extend_from_slice(&self.bytes);
        digest(&bytes)
    }
}

/// A fixed refusal vocabulary; diagnostics contain no user-supplied text.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Refusal {
    /// Invalid configuration, wire form, headers, method or route.
    Malformed,
    /// Credential missing or invalid.
    Credential,
    /// Browser origin differs from the configured origin.
    Origin,
    /// Request exceeds a byte limit.
    Size,
    /// Request names a different contract or principal binding.
    Binding,
    /// Retry key already names different bytes, context or revision.
    Replay,
    /// Core refused the command.
    Decision,
    /// Expected revision or another storage guard refused.
    Conflict,
    /// Store or transport is unavailable, uncertain, or crashed. Retain the key.
    Unavailable,
    /// The server clock lies outside the contract's declared range. Refused,
    /// never wrapped or clamped into range.
    Clock,
}

/// Shell endpoint. It may acquire and commit; decisions remain with Authority.
pub trait Endpoint {
    /// Authenticated read-only page, bound to the request's expected revision.
    fn page(&mut self, _request: &Command) -> Result<Vec<u8>, Refusal> {
        Err(Refusal::Malformed)
    }
    /// Authenticated application view. This supplies reporting data, never authority.
    fn snapshot(&mut self, _principal: Hash32) -> Result<Vec<u8>, Refusal> {
        Err(Refusal::Malformed)
    }
    /// Authenticated preview and canonical command preparation. It cannot commit.
    fn preview(&mut self, _command: &Command) -> Result<Vec<u8>, Refusal> {
        Err(Refusal::Malformed)
    }

    /// Executes one immutable request and emits redacted structured observations.
    fn execute(&mut self, command: &Command, trace: &mut dyn TraceSink)
    -> Result<Vec<u8>, Refusal>;
}

/// Encode the versioned HTTP body. No actor field is accepted by the protocol.
pub fn encode_command(contract: Hash32, key: Hash32, expected: u64, command: &[u8]) -> Vec<u8> {
    let mut out = vec![1];
    out.extend_from_slice(contract.as_bytes());
    out.extend_from_slice(key.as_bytes());
    out.extend_from_slice(&expected.to_be_bytes());
    out.extend_from_slice(command);
    out
}

pub(crate) fn digest(bytes: &[u8]) -> Hash32 {
    RustCryptoSha256::hash(bytes)
}
