//! Caller-selected intake costs for loop doors. Core checkers receive copies
//! as explicit limits; this shell configuration grants no semantic authority.

use clap::Args;
use std::cell::Cell;

/// Preserve the old interactive intake defaults; none is a format width.
pub(crate) const DEFAULT_FILE_BYTES: u64 = 65_536;
/// Preserve the old door enumeration default; callers can choose a larger cost.
pub(crate) const DEFAULT_TUPLES: u64 = zeno_fcis_loop_doors::subject::DEFAULT_MAX_TUPLES;
/// Legacy preparation cost for advisory rows and explicit migration maps.
pub(crate) const DEFAULT_PREPARATION_ITEMS: u64 = 65_536;
/// Original whole executable snapshot allowance; debug builds can exceed it.
pub(crate) const DEFAULT_CHECKER_EXECUTABLE_BYTES: u64 = 128 << 20;

#[derive(Args, Clone, Copy, Debug)]
pub(crate) struct InputLimits {
    /// Expressions, sketch and manifest bytes admitted by loop doors.
    #[arg(long, global = true, default_value_t = DEFAULT_FILE_BYTES, value_parser = clap::value_parser!(u64).range(1..))]
    pub(crate) door_document_bytes: u64,
    /// Canonical program bytes read by loop doors; runtime profile admission still applies.
    #[arg(long, global = true, default_value_t = DEFAULT_FILE_BYTES, value_parser = clap::value_parser!(u64).range(1..))]
    pub(crate) door_program_bytes: u64,
    /// Input tuples enumerated by loop doors; containment and check costs still apply.
    #[arg(long, global = true, default_value_t = DEFAULT_TUPLES, value_parser = clap::value_parser!(u64).range(1..))]
    pub(crate) door_max_tuples: u64,
    /// Inclusive constant-hole range width accepted by loop expression parsing.
    #[arg(long, global = true, default_value_t = std::num::NonZeroU64::new(zeno_fcis_loop_doors::expr::MAX_RANGE as u64).unwrap())]
    pub(crate) door_constant_range: std::num::NonZeroU64,
    /// Case ordinals included among advisory constant candidates.
    #[arg(long, global = true, default_value_t = std::num::NonZeroUsize::new(zeno_fcis_loop_doors::sketch::DEFAULT_MAX_CASE_CONSTANTS).unwrap())]
    pub(crate) door_case_constants: std::num::NonZeroUsize,
    /// Advisory encoding guard rows; exhaustion refuses the guard.
    #[arg(long, global = true, default_value_t = std::num::NonZeroUsize::new(DEFAULT_PREPARATION_ITEMS as usize).unwrap())]
    pub(crate) numeric_guard_samples: std::num::NonZeroUsize,
    /// Values enumerated to check a complete migration map.
    #[arg(long, global = true, default_value_t = std::num::NonZeroU64::new(DEFAULT_PREPARATION_ITEMS).unwrap())]
    pub(crate) migration_map_values: std::num::NonZeroU64,
    /// Concrete collection snapshots retained during profiling.
    #[arg(long, global = true, default_value_t = std::num::NonZeroUsize::new(zeno_fcis_contract::collections::judges::DEFAULT_MAX_SNAPSHOTS).unwrap())]
    pub(crate) collection_snapshots: std::num::NonZeroUsize,
    /// Estimated bytes retained for concrete collection snapshots.
    #[arg(long, global = true, default_value_t = std::num::NonZeroUsize::new(zeno_fcis_contract::collections::judges::DEFAULT_SNAPSHOT_BYTES).unwrap())]
    pub(crate) collection_snapshot_bytes: std::num::NonZeroUsize,
    /// Advisory knowledge, postcondition and provenance document bytes.
    #[arg(long, global = true, default_value_t = std::num::NonZeroUsize::new(DEFAULT_FILE_BYTES as usize).unwrap())]
    pub(crate) auxiliary_file_bytes: std::num::NonZeroUsize,
    /// Minimum text destination length enumerated by delivery review.
    #[arg(long, global = true, default_value_t = std::num::NonZeroU32::new(DEFAULT_FILE_BYTES as u32).unwrap())]
    pub(crate) destination_bytes: std::num::NonZeroU32,
    /// Bytes read to bind the current checker executable; larger debug builds may need more.
    #[arg(long, global = true, default_value_t = std::num::NonZeroU64::new(DEFAULT_CHECKER_EXECUTABLE_BYTES).unwrap())]
    pub(crate) checker_executable_bytes: std::num::NonZeroU64,
}

impl Default for InputLimits {
    fn default() -> Self {
        Self {
            door_document_bytes: DEFAULT_FILE_BYTES,
            door_program_bytes: DEFAULT_FILE_BYTES,
            door_max_tuples: DEFAULT_TUPLES,
            door_constant_range: std::num::NonZeroU64::new(
                zeno_fcis_loop_doors::expr::MAX_RANGE as u64,
            )
            .unwrap(),
            door_case_constants: std::num::NonZeroUsize::new(
                zeno_fcis_loop_doors::sketch::DEFAULT_MAX_CASE_CONSTANTS,
            )
            .unwrap(),
            numeric_guard_samples: std::num::NonZeroUsize::new(DEFAULT_PREPARATION_ITEMS as usize)
                .unwrap(),
            migration_map_values: std::num::NonZeroU64::new(DEFAULT_PREPARATION_ITEMS).unwrap(),
            collection_snapshots: std::num::NonZeroUsize::new(
                zeno_fcis_contract::collections::judges::DEFAULT_MAX_SNAPSHOTS,
            )
            .unwrap(),
            collection_snapshot_bytes: std::num::NonZeroUsize::new(
                zeno_fcis_contract::collections::judges::DEFAULT_SNAPSHOT_BYTES,
            )
            .unwrap(),
            auxiliary_file_bytes: std::num::NonZeroUsize::new(DEFAULT_FILE_BYTES as usize).unwrap(),
            destination_bytes: std::num::NonZeroU32::new(DEFAULT_FILE_BYTES as u32).unwrap(),
            checker_executable_bytes: std::num::NonZeroU64::new(DEFAULT_CHECKER_EXECUTABLE_BYTES)
                .unwrap(),
        }
    }
}

thread_local! {
    static ACTIVE: Cell<InputLimits> = Cell::new(InputLimits::default());
}

pub(crate) fn current() -> InputLimits {
    ACTIVE.get()
}

pub(crate) fn auxiliary_bytes() -> u64 {
    current().auxiliary_file_bytes.get() as u64
}
pub(crate) fn auxiliary_size() -> usize {
    current().auxiliary_file_bytes.get()
}

/// An exclusively owned shell scope restores the preceding invocation on drop.
/// Nothing from it escapes into the pure evaluator or canonical receipts.
pub(crate) struct Scope(InputLimits);
impl Scope {
    pub(crate) fn enter(limits: InputLimits) -> Result<Self, &'static str> {
        if limits.door_document_bytes == 0
            || limits.door_program_bytes == 0
            || limits.door_max_tuples == 0
        {
            return Err("door limits must be positive");
        }
        Ok(Self(ACTIVE.replace(limits)))
    }
}
impl Drop for Scope {
    fn drop(&mut self) {
        ACTIVE.set(self.0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use clap::Parser;
    #[test]
    fn cli_accepts_positive_costs_above_the_defaults_and_refuses_zero() {
        for count in [DEFAULT_TUPLES * 2, DEFAULT_TUPLES * 8] {
            let cli = crate::Cli::try_parse_from([
                "zeno-fcis",
                "loop",
                "evaluate",
                "--original",
                "original.zcve",
                "--expressions",
                "expressions.json",
                "--input",
                "0",
                "--door-max-tuples",
                &count.to_string(),
            ])
            .unwrap();
            assert_eq!(cli.door_limits.door_max_tuples, count);
        }
        for option in [
            "--door-max-tuples",
            "--door-document-bytes",
            "--door-program-bytes",
            "--door-constant-range",
            "--door-case-constants",
            "--numeric-guard-samples",
            "--migration-map-values",
            "--collection-snapshots",
            "--collection-snapshot-bytes",
            "--auxiliary-file-bytes",
            "--destination-bytes",
            "--checker-executable-bytes",
        ] {
            assert!(
                crate::Cli::try_parse_from([
                    "zeno-fcis",
                    "loop",
                    "evaluate",
                    "--original",
                    "original.zcve",
                    "--expressions",
                    "expressions.json",
                    "--input",
                    "0",
                    option,
                    "0"
                ])
                .is_err()
            );
        }
    }
    #[test]
    fn caller_cost_is_positive_and_invocation_scoped() {
        let prior = current();
        let larger = InputLimits {
            door_max_tuples: DEFAULT_TUPLES * 2,
            ..prior
        };
        {
            let _scope = Scope::enter(larger).unwrap();
            assert_eq!(current().door_max_tuples, larger.door_max_tuples);
        }
        assert_eq!(current().door_max_tuples, prior.door_max_tuples);
        assert!(
            Scope::enter(InputLimits {
                door_document_bytes: 0,
                ..prior
            })
            .is_err()
        );
        assert!(
            Scope::enter(InputLimits {
                door_program_bytes: 0,
                ..prior
            })
            .is_err()
        );
        assert!(
            Scope::enter(InputLimits {
                door_max_tuples: 0,
                ..prior
            })
            .is_err()
        );
    }
}

pub(crate) fn knowledge_limits() -> zeno_fcis_loop_doors::strategy_knowledge::Limits {
    zeno_fcis_loop_doors::strategy_knowledge::Limits {
        text_bytes: auxiliary_size(),
        ..Default::default()
    }
}
