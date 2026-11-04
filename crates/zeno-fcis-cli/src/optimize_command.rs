//! `zeno-fcis optimize`: the command over the pure `optimize` module. This
//! module only reads and writes files and renders JSON; no result grants
//! application authority, and no candidate is reported as accepted unless the
//! transform checker accepted it.

use crate::neural_loop::profiles::Profile;
use crate::optimize::strategy::{DEFAULT_PORTFOLIO_JSON, Plan, Strategy};
use crate::optimize::{self, Outcome, Refused};
use crate::transform;
use clap::Args;
use serde_json::{Value, json};
use std::fs::OpenOptions;
use std::io::Read;
use std::path::{Path, PathBuf};

/// The library importer refuses canonical programs above 64 KiB. A larger
/// file is refused here before it is hashed or decoded.
const PROGRAM_LIMIT: u64 = 64 * 1024;
/// Most programs `--with-candidate` may supply.
const MAX_SUPPLIED: usize = 8;

#[derive(Args)]
pub(super) struct Arguments {
    /// Canonical original program (program.zcve encoding).
    #[arg(long)]
    program: PathBuf,
    /// Strategy document (JSON, schema zeno-fcis/optimize-strategy/1). The
    /// fixed default portfolio of three strategies runs when absent.
    #[arg(long)]
    strategy: Option<PathBuf>,
    /// Create a new file holding the best accepted candidate's canonical bytes.
    #[arg(long)]
    candidate_out: Option<PathBuf>,
    /// Create a new file holding the best accepted candidate's equivalence receipt.
    #[arg(long)]
    receipt: Option<PathBuf>,
    /// Largest input domain the checker may enumerate; a larger domain is
    /// inconclusive before any search.
    #[arg(long, default_value_t = transform::DEFAULT_MAX_INPUT_TUPLES)]
    max_input_tuples: u64,
    /// Exact proposer table tuples; larger requests still consume table work and memory.
    #[arg(long, default_value_t = std::num::NonZeroU64::new(crate::optimize::signature::TABLE_TUPLES).unwrap())]
    signature_tuples: std::num::NonZeroU64,
    /// Artifact profile every candidate must stay within; instructions
    /// outside it are never proposed or extracted. A strategy naming another
    /// profile is refused.
    #[arg(long, value_parser = ["functional-bool-v1", "checked-i128-v1"])]
    profile: Option<String>,
    /// A canonical program claimed equivalent to the original, to fuse into
    /// the search (repeatable, at most 8). Each is checked against the
    /// original first; only an accepted one is used.
    #[arg(long)]
    with_candidate: Vec<PathBuf>,
    /// Try indexed branch proposals after the ordinary search; the exact checker accepts.
    #[arg(long)]
    indexed_branches: bool,
}

pub(super) fn run(arguments: Arguments) -> u8 {
    let (exit, report) = optimize_files(&arguments);
    crate::print_json(&report);
    if report["status"] == "unsupported-original" {
        // Diagnostics must not turn a broken stderr pipe into a panic.
        use std::io::Write;
        let _ = writeln!(
            std::io::stderr(),
            "optimize refused: original node {} ({}) is outside the e-graph instruction set; next: {}",
            report["detail"]["unsupported_node"]["index"],
            report["detail"]["unsupported_node"]["opcode"]
                .as_str()
                .unwrap_or("unknown"),
            report["detail"]["next_step"]
                .as_str()
                .unwrap_or("Inspect guide show program-search.")
        );
    }
    exit
}

fn optimize_files(arguments: &Arguments) -> (u8, Value) {
    let program = &arguments.program;
    let strategy = arguments.strategy.as_deref();
    let candidate_out = arguments.candidate_out.as_deref();
    let receipt = arguments.receipt.as_deref();
    let max_input_tuples = arguments.max_input_tuples;
    let profile = arguments.profile.as_deref().and_then(Profile::parse);
    let with_candidate = &arguments.with_candidate;
    let indexed_branches = arguments.indexed_branches;
    // Unlike `exists`, `symlink_metadata` also sees a dangling link, which
    // exclusive creation would refuse after the whole search.
    for path in [candidate_out, receipt].into_iter().flatten() {
        if path.symlink_metadata().is_ok() {
            return result(
                crate::INVALID,
                "output-exists",
                json!({"path": path.display().to_string()}),
            );
        }
    }
    let original = match read_bounded(program, PROGRAM_LIMIT) {
        Ok(bytes) if over(&bytes, PROGRAM_LIMIT) => {
            return result(
                crate::INVALID,
                "refused",
                json!({
                    "reason": "original-not-admitted",
                    "code": "program-too-large",
                    "max_bytes": PROGRAM_LIMIT
                }),
            );
        }
        Ok(bytes) => bytes,
        Err(error) => return io_failure(&error),
    };
    if with_candidate.len() > MAX_SUPPLIED {
        return result(
            crate::INVALID,
            "refused",
            json!({"reason": "too-many-candidates", "max": MAX_SUPPLIED}),
        );
    }
    let mut supplied = Vec::with_capacity(with_candidate.len());
    for path in with_candidate {
        match read_bounded(path, PROGRAM_LIMIT) {
            Ok(bytes) if over(&bytes, PROGRAM_LIMIT) => {
                return result(
                    crate::INVALID,
                    "refused",
                    json!({
                        "reason": "candidate-not-admitted",
                        "code": "program-too-large",
                        "path": path.display().to_string(),
                        "max_bytes": PROGRAM_LIMIT
                    }),
                );
            }
            Ok(bytes) => supplied.push(bytes),
            Err(error) => return io_failure(&error),
        }
    }
    let strategy_bytes = match strategy {
        Some(path) => match read_bounded(path, crate::loop_input_limits::auxiliary_bytes()) {
            Ok(bytes) if over(&bytes, crate::loop_input_limits::auxiliary_bytes()) => {
                return result(
                    crate::INVALID,
                    "invalid-strategy",
                    json!({"message": "strategy exceeds the selected auxiliary file allowance"}),
                );
            }
            Ok(bytes) => bytes,
            Err(error) => return io_failure(&error),
        },
        None => Vec::from(DEFAULT_PORTFOLIO_JSON.as_bytes()),
    };
    let plan = match strategy {
        Some(_) => Strategy::parse(&strategy_bytes).map(Plan::single),
        None => Plan::default_portfolio(),
    };
    let mut plan = match plan {
        Ok(plan) => plan,
        Err(error) => {
            return result(
                crate::INVALID,
                "invalid-strategy",
                json!({"message": error.message}),
            );
        }
    };
    if let Some(profile) = profile
        && let Err(error) = plan.restrict(profile)
    {
        return result(
            crate::INVALID,
            "invalid-strategy",
            json!({"message": error.message}),
        );
    }
    let (exit, mut report) = match optimize::optimize_plan_with_table_limit(
        &original,
        &plan,
        &supplied,
        max_input_tuples,
        arguments.signature_tuples,
    ) {
        Outcome::Refused(Refused::NotAdmitted { code }) => result(
            crate::INVALID,
            "refused",
            json!({"reason": "original-not-admitted", "code": code}),
        ),
        Outcome::Refused(Refused::EmptyInputDomain) => result(
            crate::INVALID,
            "refused",
            json!({"reason": "empty-input-domain"}),
        ),
        Outcome::Refused(Refused::OutsideProfile(refusal)) => result(
            crate::INVALID,
            "refused",
            json!({"reason": "original-outside-profile", "profile": refusal.json()}),
        ),
        Outcome::Inconclusive(stop) => result(
            crate::BLOCKED,
            "inconclusive",
            json!({
                "cause": "domain-too-large",
                "domain_size": stop.size.map(|size| size.to_string()),
                "max_input_tuples": stop.limit
            }),
        ),
        Outcome::Searched(mut search) => {
            let indexed =
                indexed_branches.then(|| optimize::indexed_branches(&mut search, &original));
            let mut detail = search.json();
            if let Some(indexed) = indexed {
                detail["indexed_branches"] = indexed;
            }
            let (status, exit) = search.status_and_exit();
            // Preserve observed work even if publishing a file fails.
            crate::telemetry::observe(&detail);
            if let Some(best) = &search.best {
                let receipt_bytes = best.equivalence.receipt();
                if let Some(path) = candidate_out
                    && let Err(error) = crate::atomic_create(path, &best.bytes)
                {
                    return publication_failure(
                        &error,
                        Some((path, "write-failed")),
                        receipt.map(|path| (path, "not-attempted")),
                    );
                }
                if let Some(path) = receipt
                    && let Err(error) = crate::atomic_create(path, &receipt_bytes)
                {
                    return publication_failure(
                        &error,
                        candidate_out.map(|path| (path, "published")),
                        Some((path, "write-failed")),
                    );
                }
                detail["candidate_path"] =
                    json!(candidate_out.map(|path| path.display().to_string()));
                detail["receipt_path"] = json!(receipt.map(|path| path.display().to_string()));
            }
            result(exit, status, detail)
        }
    };
    report["original_sha256"] = json!(transform::sha256_hex(&original));
    report["strategy_sha256"] = json!(transform::sha256_hex(&strategy_bytes));
    report["limits"] = json!({
        "steps": transform::DEFAULT_STEP_LIMIT,
        "input_tuples": max_input_tuples
    });
    (exit, report)
}

/// Reads at most `limit + 1` bytes from a regular file. A FIFO cannot block
/// the open.
fn read_bounded(path: &Path, limit: u64) -> std::io::Result<Vec<u8>> {
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(nix::libc::O_NONBLOCK);
    }
    let file = options.open(path)?;
    if !file.metadata()?.is_file() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            format!("{} is not a regular file", path.display()),
        ));
    }
    let mut bytes = Vec::new();
    file.take(limit.saturating_add(1)).read_to_end(&mut bytes)?;
    Ok(bytes)
}

fn over(bytes: &[u8], limit: u64) -> bool {
    u64::try_from(bytes.len()).unwrap_or(u64::MAX) > limit
}

fn result(exit: u8, status: &str, detail: Value) -> (u8, Value) {
    (
        exit,
        json!({
            "schema": optimize::RESULT_SCHEMA,
            "status": status,
            "authority": "none",
            "detail": detail
        }),
    )
}

fn io_failure(error: &std::io::Error) -> (u8, Value) {
    result(
        crate::FAILURE,
        "io-error",
        json!({"message": error.to_string()}),
    )
}

fn publication_failure(
    error: &std::io::Error,
    candidate: Option<(&Path, &str)>,
    receipt: Option<(&Path, &str)>,
) -> (u8, Value) {
    let artifact = |output: Option<(&Path, &str)>| {
        output.map(|(path, status)| json!({"path": path.display().to_string(), "status": status}))
    };
    result(
        crate::FAILURE,
        "io-error",
        json!({
            "message": error.to_string(),
            "publication": {"candidate": artifact(candidate), "receipt": artifact(receipt)},
            "next_step": "Keep published artifacts. Inspect the write-failed path for an incomplete file, correct the write error, and retry with unused output paths."
        }),
    )
}
