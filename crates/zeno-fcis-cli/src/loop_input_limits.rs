//! Caller-selected intake costs for loop doors. Core checkers receive copies
//! as explicit limits; this shell configuration grants no semantic authority.

use clap::Args;
use std::cell::Cell;
use std::num::{NonZeroU32, NonZeroU64, NonZeroUsize};

/// Preserve the old interactive intake defaults; none is a format width.
pub(crate) const DEFAULT_FILE_BYTES: u64 = 65_536;
/// Preserve the old door enumeration default; callers can choose a larger cost.
pub(crate) const DEFAULT_TUPLES: u64 = zeno_fcis_loop_doors::subject::DEFAULT_MAX_TUPLES;
/// Legacy preparation cost for advisory rows and explicit migration maps.
pub(crate) const DEFAULT_PREPARATION_ITEMS: u64 = 65_536;

#[derive(Args, Clone, Copy, Debug)]
pub(crate) struct InputLimits {
    /// Expressions, sketch and manifest bytes admitted by loop doors.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.door_document_bytes, value_parser = clap::value_parser!(u64).range(1..))]
    pub(crate) door_document_bytes: u64,
    /// Canonical program bytes read by loop doors; runtime profile admission still applies.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.door_program_bytes, value_parser = clap::value_parser!(u64).range(1..))]
    pub(crate) door_program_bytes: u64,
    /// Input tuples enumerated by loop doors; containment and check costs still apply.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.door_max_tuples, value_parser = clap::value_parser!(u64).range(1..))]
    pub(crate) door_max_tuples: u64,
    /// Inclusive constant-hole range width accepted by loop expression parsing.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.door_constant_range)]
    pub(crate) door_constant_range: NonZeroU64,
    /// Case ordinals included among advisory constant candidates.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.door_case_constants)]
    pub(crate) door_case_constants: NonZeroUsize,
    /// Advisory encoding guard rows; exhaustion refuses the guard.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.numeric_guard_samples)]
    pub(crate) numeric_guard_samples: NonZeroUsize,
    /// Values enumerated to check a complete migration map.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.migration_map_values)]
    pub(crate) migration_map_values: NonZeroU64,
    /// Concrete collection snapshots retained during profiling.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.collection_snapshots)]
    pub(crate) collection_snapshots: NonZeroUsize,
    /// Estimated bytes retained for concrete collection snapshots.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.collection_snapshot_bytes)]
    pub(crate) collection_snapshot_bytes: NonZeroUsize,
    /// Advisory knowledge, postcondition and provenance document bytes.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.auxiliary_file_bytes)]
    pub(crate) auxiliary_file_bytes: NonZeroUsize,
    /// Minimum text destination length enumerated by delivery review.
    #[arg(long, global = true, default_value_t = Self::DEFAULT.destination_bytes)]
    pub(crate) destination_bytes: NonZeroU32,
}

// These defaults are checked at compile time and shared by Clap and library callers.
const fn positive_default<T: Copy>(value: Option<T>) -> T {
    match value {
        Some(value) => value,
        None => panic!("positive input limit default"),
    }
}

impl InputLimits {
    const DEFAULT: Self = {
        use zeno_fcis_contract::collections::judges::{
            DEFAULT_MAX_SNAPSHOTS, DEFAULT_SNAPSHOT_BYTES,
        };
        use zeno_fcis_loop_doors::{expr::MAX_RANGE, sketch::DEFAULT_MAX_CASE_CONSTANTS};

        assert!(MAX_RANGE > 0 && MAX_RANGE <= u64::MAX as i128);
        assert!(DEFAULT_PREPARATION_ITEMS <= usize::MAX as u64);
        assert!(DEFAULT_FILE_BYTES <= usize::MAX as u64 && DEFAULT_FILE_BYTES <= u32::MAX as u64);
        Self {
            door_document_bytes: DEFAULT_FILE_BYTES,
            door_program_bytes: DEFAULT_FILE_BYTES,
            door_max_tuples: DEFAULT_TUPLES,
            door_constant_range: positive_default(NonZeroU64::new(MAX_RANGE as u64)),
            door_case_constants: positive_default(NonZeroUsize::new(DEFAULT_MAX_CASE_CONSTANTS)),
            numeric_guard_samples: positive_default(NonZeroUsize::new(
                DEFAULT_PREPARATION_ITEMS as usize,
            )),
            migration_map_values: positive_default(NonZeroU64::new(DEFAULT_PREPARATION_ITEMS)),
            collection_snapshots: positive_default(NonZeroUsize::new(DEFAULT_MAX_SNAPSHOTS)),
            collection_snapshot_bytes: positive_default(NonZeroUsize::new(DEFAULT_SNAPSHOT_BYTES)),
            auxiliary_file_bytes: positive_default(NonZeroUsize::new(DEFAULT_FILE_BYTES as usize)),
            destination_bytes: positive_default(NonZeroU32::new(DEFAULT_FILE_BYTES as u32)),
        }
    };
}

impl Default for InputLimits {
    fn default() -> Self {
        Self::DEFAULT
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

pub(crate) fn knowledge_limits() -> zeno_fcis_loop_doors::strategy_knowledge::Limits {
    zeno_fcis_loop_doors::strategy_knowledge::Limits {
        text_bytes: auxiliary_size(),
        ..Default::default()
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
            .unwrap_or_else(|error| panic!("parse valid fixture arguments: {error:?}"));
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
            let _scope = Scope::enter(larger)
                .unwrap_or_else(|error| panic!("install the selected test limits: {error:?}"));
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
