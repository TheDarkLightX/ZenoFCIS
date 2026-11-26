//! Invocation-local projection of native law frames. The original layouts,
//! law programs, scope, metering and authority decisions remain in use.

use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::LazyLock;

use serde::Serialize;
use serde_json::{Value, json};
use zeno_fcis_contract::internals::review::SLICE_BUILD_SOURCES;
use zeno_fcis_synthesis::finite::v2_authority::EVALUATOR;
use zeno_fcis_synthesis::finite::v2_laws::{Kind, Law, Observation, Op, Scope};

use super::super::declarations::Source;
use super::super::rules::Class;
use super::domain::Position;
use super::evaluate::{digest, hex};
use super::machine::{Loaded, Machine, Observed};
use super::parallel;

const SCHEMA: &str = "zeno-fcis/contract-judge-slicing/2";
const REPLAY_MISMATCH: &str = "witness-replay-mismatch";
const PROPOSAL_CHECK: &str = "proposal check";
const PROJECTION_COLLISION: &str = "projection-collision";
const IDENTITY_PROJECTION: &str = "identity-projection";
const PROBE_SAVES_NO_CALL: &str = "probe-saves-no-call";

// Bind the reviewed projection, frame construction, enumeration and lift sources.
// The native evaluator is bound separately by its generated tag.
static SLICE_BUILD_SHA256: LazyLock<String> = LazyLock::new(|| {
    let sources: &[(&str, &[u8])] = &[
        ("slicing.rs", include_bytes!("slicing.rs")),
        ("machine.rs", include_bytes!("machine.rs")),
        ("decision_space.rs", include_bytes!("decision_space.rs")),
        ("gaps.rs", include_bytes!("gaps.rs")),
        ("probe.rs", include_bytes!("probe.rs")),
        ("lemma.rs", include_bytes!("lemma.rs")),
    ];
    let manifest: serde_json::Map<_, _> = sources
        .iter()
        .chain(SLICE_BUILD_SOURCES)
        .map(|(name, source)| ((*name).to_owned(), json!(hex(&digest(source)))))
        .collect();
    hex(&digest(
        crate::transform::canonical_json(&json!(manifest)).as_bytes(),
    ))
});

#[derive(Serialize)]
struct SliceBinding {
    observed_authority_sha256: String,
    predicate_authority_sha256: String,
    evaluator_sha256: String,
    slice_build_sha256: &'static str,
    projection: Value,
}

#[derive(Serialize)]
#[serde(tag = "mode", rename_all = "snake_case")]
enum Execution {
    Full {
        reason: &'static str,
    },
    Sliced {
        slice_sha256: String,
        #[serde(flatten)]
        binding: SliceBinding,
        #[serde(skip_serializing_if = "Option::is_none")]
        reason: Option<&'static str>,
    },
}

#[derive(Serialize)]
struct Check {
    criterion: String,
    #[serde(flatten)]
    execution: Execution,
    engine: &'static str,
    unit: &'static str,
    full_calls: usize,
    calls: usize,
    replay_calls: usize,
}

#[derive(Clone, Copy)]
enum Engine {
    NativeLaws,
    ScalarInterpreter,
    Uncounted,
}

impl Engine {
    fn counter(self) -> (&'static str, &'static str) {
        match self {
            Self::NativeLaws => ("native-law-evaluator", "law-frame-call"),
            Self::ScalarInterpreter => ("scalar-observation-interpreter", "condition-attempt"),
            Self::Uncounted => ("none", "none"),
        }
    }
}

/// All checks and any discarded work belong to one judge invocation.
pub(crate) struct Run {
    enabled: bool,
    checks: Vec<Check>,
    replay_failed: bool,
    discarded: Option<Vec<Check>>,
    verdict_criterion: Option<&'static str>,
}

impl Run {
    pub(crate) fn new(enabled: bool) -> Self {
        Self {
            enabled,
            checks: Vec::new(),
            replay_failed: false,
            discarded: None,
            verdict_criterion: None,
        }
    }

    pub(crate) fn for_cli(enabled: bool, disabled: bool) -> Self {
        let opted_in =
            enabled || std::env::var_os("ZENO_FCIS_SLICING").as_deref() == Some("1".as_ref());
        Self::new(opted_in && !disabled && std::env::var_os("ZENO_FCIS_NO_SLICING").is_none())
    }

    pub(super) fn unsigned_scan(&mut self, criterion: &str, reason: &'static str) {
        self.record_full(criterion, reason, Engine::Uncounted, 0, 0);
    }

    pub(crate) fn full(&mut self, criterion: &str, reason: &'static str, calls: usize) {
        let reason = if self.discarded.is_some() {
            REPLAY_MISMATCH
        } else if self.enabled {
            reason
        } else {
            "disabled"
        };
        let engine = if calls == 0 {
            Engine::Uncounted
        } else {
            Engine::NativeLaws
        };
        self.record_full(criterion, reason, engine, calls, 0);
    }

    pub(super) fn scalar_condition(&mut self, criterion: &str, calls: usize) {
        let engine = Engine::ScalarInterpreter;
        self.record_full(criterion, engine.counter().0, engine, calls, 0);
    }

    pub(super) fn proposal_check(&mut self, calls: usize, false_alarm: bool) {
        self.record_full(
            PROPOSAL_CHECK,
            "full-proposal-check",
            Engine::NativeLaws,
            calls,
            0,
        );
        if false_alarm {
            self.verdict_criterion = Some(PROPOSAL_CHECK);
        }
    }

    pub(super) fn full_after_prefilter(&mut self, criterion: &str, calls: usize, prefilter: usize) {
        self.record_full(
            criterion,
            "prefilter-excluded-no-candidates",
            Engine::NativeLaws,
            calls,
            prefilter,
        );
    }

    /// The run-time probe refuted the projection, so every tuple was
    /// evaluated. `probe` counts the sliced calls made before the refutation.
    pub(super) fn full_after_collision(&mut self, criterion: &str, calls: usize, probe: usize) {
        self.record_full(
            criterion,
            PROJECTION_COLLISION,
            Engine::NativeLaws,
            calls,
            probe,
        );
    }

    fn record_full(
        &mut self,
        criterion: &str,
        reason: &'static str,
        engine: Engine,
        full_calls: usize,
        prefilter_calls: usize,
    ) {
        let (engine, unit) = engine.counter();
        self.checks.push(Check {
            criterion: criterion.to_owned(),
            execution: Execution::Full { reason },
            engine,
            unit,
            full_calls,
            calls: full_calls + prefilter_calls,
            replay_calls: 0,
        });
    }

    pub(super) fn eligibility(&self, loaded: &Loaded) -> Result<(), &'static str> {
        if !self.enabled {
            return Err("disabled");
        }
        if !loaded.declarations.channels.is_empty()
            || !loaded.rules.delivery_laws.is_empty()
            || loaded
                .rules
                .cases
                .iter()
                .any(|case| !case.outbox.is_empty())
        {
            return Err("delivery-contract");
        }
        Ok(())
    }

    pub(super) fn sliced(
        &mut self,
        criterion: &str,
        machine: &Machine,
        predicate_authority: &[u8],
        projection: Value,
        full_calls: usize,
        calls: usize,
    ) {
        let binding = SliceBinding {
            observed_authority_sha256: hex(&machine.authority_sha256),
            predicate_authority_sha256: hex(&digest(predicate_authority)),
            evaluator_sha256: hex(&EVALUATOR),
            slice_build_sha256: &SLICE_BUILD_SHA256,
            projection,
        };
        let identity = json!({"schema": SCHEMA, "criterion": criterion, "binding": &binding});
        let slice_sha256 = hex(&digest(
            crate::transform::canonical_json(&identity).as_bytes(),
        ));
        let (engine, unit) = Engine::NativeLaws.counter();
        self.checks.push(Check {
            criterion: criterion.to_owned(),
            execution: Execution::Sliced {
                slice_sha256,
                binding,
                reason: None,
            },
            engine,
            unit,
            full_calls,
            calls,
            replay_calls: 0,
        });
    }

    pub(super) fn replay(&mut self, criterion: &str, calls: usize, agrees: bool) {
        let Some(check) = self.checks.iter_mut().rev().find(|check| {
            check.criterion == criterion && matches!(check.execution, Execution::Sliced { .. })
        }) else {
            self.replay_failed = true;
            return;
        };
        check.calls += calls;
        check.replay_calls += calls;
        if !agrees {
            if let Execution::Sliced { reason, .. } = &mut check.execution {
                *reason = Some(REPLAY_MISMATCH);
            }
            self.replay_failed = true;
        }
    }

    /// A replay mismatch invalidates every check in the first pass. Retry once,
    /// because disabling slicing leaves no projected witness to replay.
    pub(crate) fn with_full_retry<T>(&mut self, mut judge: impl FnMut(&mut Self) -> T) -> T {
        let result = judge(self);
        if !self.replay_failed {
            return result;
        }
        drop(result);
        self.enabled = false;
        self.discarded = Some(core::mem::take(&mut self.checks));
        self.replay_failed = false;
        self.verdict_criterion = None;
        judge(self)
    }

    pub(crate) fn receipt(mut self, reason: &'static str) -> Value {
        if self.checks.is_empty() {
            self.full("judge", reason, 0);
        }
        let sliced = self
            .checks
            .iter()
            .any(|check| matches!(check.execution, Execution::Sliced { .. }));
        let mut receipt = json!({
            "schema": SCHEMA, "mode": if sliced { "sliced" } else { "full" },
            "requested_mode": if self.enabled || self.discarded.is_some() { "sliced" } else { "full" },
            "checks": self.checks,
        });
        if let Some(discarded) = self.discarded {
            receipt["retry_reason"] = json!(REPLAY_MISMATCH);
            receipt["discarded_checks"] = json!(discarded);
        }
        if let Some(criterion) = self.verdict_criterion {
            receipt["verdict_criterion"] = json!(criterion);
        }
        receipt
    }
}

#[derive(Clone, Copy)]
pub(super) enum Stage {
    Genesis,
    Transition,
}

/// Backward dependencies of all eager observations of the selected laws.
/// An unused node can still refuse or charge the shared meter. ObserveWhen
/// retains its observation and the earlier nodes that determine its guard.
#[derive(Clone)]
pub(super) struct Cone {
    before: BTreeSet<usize>,
    after: BTreeSet<usize>,
    outcome: bool,
}

impl Cone {
    pub(super) fn empty() -> Self {
        Self {
            before: BTreeSet::new(),
            after: BTreeSet::new(),
            outcome: true,
        }
    }

    pub(super) fn include(&mut self, other: &Self) {
        self.before.extend(&other.before);
        self.after.extend(&other.after);
    }

    pub(super) fn for_laws(
        laws: &[Law<'_>],
        ids: &[u32],
        positions: &[Position],
        stage: Stage,
    ) -> Result<Self, &'static str> {
        let mut cone = Self::empty();
        for id in ids {
            let law = laws.iter().find(|law| law.id == *id).ok_or("unknown-law")?;
            Self::validate_kind(law)?;
            for op in law.program.nodes {
                match op {
                    Op::Observe(observation) | Op::ObserveWhen(_, observation, _) => {
                        cone.add(*observation, positions, stage)?;
                    }
                    Op::Literal(_)
                    | Op::Add(..)
                    | Op::Sub(..)
                    | Op::Mul(..)
                    | Op::Div(..)
                    | Op::ToI128(_)
                    | Op::ToU128(_)
                    | Op::MulDivFloor(..)
                    | Op::MulDivCeil(..)
                    | Op::SignedMulDivFloor(..)
                    | Op::ProductsGe(..)
                    | Op::Eq(..)
                    | Op::Lt(..)
                    | Op::And(..)
                    | Op::Not(_)
                    | Op::Select(..) => {}
                    _ => return Err("unsupported-law-operation"),
                }
            }
        }
        Ok(cone)
    }

    fn validate_kind(law: &Law<'_>) -> Result<(), &'static str> {
        if !matches!(
            law.kind,
            Kind::StateInvariant
                | Kind::AssetConservation
                | Kind::MintBurnAuthorization
                | Kind::DebitCreditEffectEquality
                | Kind::FeeAndRounding
                | Kind::AuthoritySubjectRecipient
                | Kind::RejectNoAuthority
                | Kind::CommittedFailureEffects
                | Kind::DecisionConformance
                | Kind::InitialCondition
        ) {
            return Err("unsupported-law-kind");
        }
        if !matches!(
            law.scope,
            Scope::Always
                | Scope::Accept
                | Scope::Reject
                | Scope::CommittedFailure
                | Scope::Committing
                | Scope::RejectReason(_)
        ) {
            return Err("unsupported-law-scope");
        }
        Ok(())
    }

    fn add(
        &mut self,
        observation: Observation,
        positions: &[Position],
        stage: Stage,
    ) -> Result<(), &'static str> {
        use Observation as O;
        let add = |columns: &mut BTreeSet<usize>, source, field: Option<u16>| {
            columns.extend(positions.iter().enumerate().filter_map(|(index, pos)| {
                (pos.source == source && (field.is_none() || pos.field == field)).then_some(index)
            }));
        };
        match (stage, observation) {
            (Stage::Genesis, O::InitialRoot | O::PostRoot) => {
                add(&mut self.before, Source::State, None);
            }
            (Stage::Genesis, O::Initial(id) | O::Post(id)) => {
                add(&mut self.before, Source::State, Some(id));
            }
            (_, O::PreRoot) => add(&mut self.before, Source::State, None),
            (_, O::Pre(id)) => add(&mut self.before, Source::State, Some(id)),
            (_, O::CommandRoot) => add(&mut self.before, Source::Command, None),
            (_, O::Command(id)) => add(&mut self.before, Source::Command, Some(id)),
            (_, O::ContextRoot) => add(&mut self.before, Source::Context, None),
            (_, O::Context(id)) => add(&mut self.before, Source::Context, Some(id)),
            (Stage::Transition, O::PostRoot) => add(&mut self.after, Source::State, None),
            (Stage::Transition, O::Post(id)) => add(&mut self.after, Source::State, Some(id)),
            (
                Stage::Transition,
                O::PatchLength | O::PatchField(_) | O::PatchBefore(_) | O::PatchAfter(_),
            ) => {
                add(&mut self.before, Source::State, None);
                add(&mut self.after, Source::State, None);
            }
            // Layout and committing status fix PostLength. Genesis has no
            // patch, and the admitted projection covers empty delivery frames.
            (
                _,
                O::Class
                | O::HasReason
                | O::Reason
                | O::PostLength
                | O::EffectLength
                | O::OutboxLength
                | O::PatchLength
                | O::PatchField(_)
                | O::PatchBefore(_)
                | O::PatchAfter(_)
                | O::Initial(_)
                | O::InitialRoot,
            ) => {}
            _ => return Err("unsupported-law-observation"),
        }
        Ok(())
    }

    pub(super) fn selected(
        run: &Run,
        loaded: &Loaded,
        laws: &[Law<'_>],
        ids: &[u32],
        stage: Stage,
    ) -> Result<Self, &'static str> {
        run.eligibility(loaded)?;
        Self::for_laws(laws, ids, &loaded.positions, stage)
    }

    pub(super) fn before(&self, sizes: &[usize]) -> Axis {
        Axis::new(sizes, &self.before)
    }

    pub(super) fn after(&self, sizes: &[usize]) -> Axis {
        Axis::new(sizes, &self.after)
    }

    pub(super) fn identity(&self, ids: &[u32], sizes: &[usize]) -> Value {
        json!({"laws": ids, "axis_sizes": sizes, "before": self.before, "after": self.after,
            "keep_outcome": self.outcome})
    }
}

/// Mixed radix projection keeps the original order and has an original
/// completion (all omitted digits zero) by construction.
pub(super) struct Axis {
    digits: Vec<(usize, usize)>,
    pub(super) count: usize,
}

impl Axis {
    fn new(sizes: &[usize], kept: &BTreeSet<usize>) -> Self {
        let mut stride = 1;
        let mut count = 1;
        let mut digits = Vec::new();
        for (index, &radix) in sizes.iter().enumerate().rev() {
            if kept.contains(&index) && radix > 1 {
                digits.push((stride, radix));
                count *= radix;
            }
            stride *= radix;
        }
        Self { digits, count }
    }

    pub(super) fn key(&self, ordinal: usize) -> usize {
        self.digits.iter().rev().fold(0, |key, &(stride, radix)| {
            key * radix + ordinal / stride % radix
        })
    }

    pub(super) fn representative(&self, mut key: usize) -> usize {
        let mut ordinal = 0;
        for &(stride, radix) in &self.digits {
            ordinal += (key % radix) * stride;
            key /= radix;
        }
        ordinal
    }
}

/// Actual transitions are never projected before executing the Authority.
/// Group already observed decisions by their native law-frame dependencies.
/// This is the unprobed lift. Production uses [`probed_rows`]; the tests keep
/// this one as the reference that a wrong projection must corrupt.
#[cfg(test)]
pub(super) fn observed_rows<T: Copy + Send + Sync>(
    machine: &Machine,
    cone: &Cone,
    refused: T,
    evaluate: impl Fn(usize) -> T + Sync,
) -> (Vec<T>, usize) {
    let before = cone.before(&machine.space.sizes());
    if cone.outcome && before.count == machine.space.tuples() {
        let calls = machine
            .observed
            .iter()
            .filter(|o| matches!(o, Observed::Decided { .. }))
            .count();
        return (parallel(machine.space.tuples(), evaluate), calls);
    }
    let classes = Classes::new(machine, cone);
    let calls = classes.first.len();
    let values = parallel(calls, |index| evaluate(classes.first[index]));
    (classes.lift(refused, &values), calls)
}

/// The coordinates a projection omits on one axis, as (stride, radix): the
/// columns outside `kept` that have more than one value.
fn omitted(sizes: &[usize], kept: &BTreeSet<usize>) -> Vec<(usize, usize)> {
    let mut stride = 1;
    let mut digits = Vec::new();
    for (index, &radix) in sizes.iter().enumerate().rev() {
        if !kept.contains(&index) && radix > 1 {
            digits.push((stride, radix));
        }
        stride *= radix;
    }
    digits
}

/// The classes of the decided tuples under a projection: the first ordinal of
/// each class, the class of every tuple, and the members the run-time probe
/// evaluates besides the first.
struct Classes {
    first: Vec<usize>,
    of: Vec<Option<usize>>,
    /// (class, ordinal): the first member seen with each value of each omitted
    /// coordinate (a before column, an after column, or the outcome when the
    /// cone drops it), and the last member. The number of probes of a class is
    /// at most the sum of the radices of the omitted coordinates plus one.
    probes: Vec<(usize, usize)>,
}

impl Classes {
    fn new(machine: &Machine, cone: &Cone) -> Self {
        let before = cone.before(&machine.space.sizes());
        let after = cone.after(&machine.space.state_sizes());
        let before_omitted = omitted(&machine.space.sizes(), &cone.before);
        let after_omitted = omitted(&machine.space.state_sizes(), &cone.after);
        let outcome_coordinate = before_omitted.len() + after_omitted.len();
        let mut outcomes = HashMap::new();
        let mut covered = HashSet::new();
        let mut probes = Vec::new();
        // The latest probed ordinal of each class; ordinals only grow.
        let mut latest = Vec::new();
        let mut seen = HashMap::new();
        let mut first = Vec::new();
        let mut last = Vec::new();
        let mut of = Vec::with_capacity(machine.space.tuples());
        for (ordinal, observed) in machine.observed.iter().enumerate() {
            let Observed::Decided {
                class,
                reason,
                next,
            } = *observed
            else {
                of.push(None);
                continue;
            };
            let outcome = cone.outcome.then_some((class.code(), reason));
            let post = if class == Class::Reject {
                0
            } else {
                after.key(next)
            };
            let key = (before.key(ordinal), outcome, post);
            let index = *seen.entry(key).or_insert_with(|| {
                first.push(ordinal);
                last.push(ordinal);
                latest.push(ordinal);
                first.len() - 1
            });
            last[index] = ordinal;
            of.push(Some(index));
            let mut fresh = false;
            for (coordinate, &(stride, radix)) in before_omitted.iter().enumerate() {
                fresh |= covered.insert((index, coordinate, ordinal / stride % radix));
            }
            if class != Class::Reject {
                for (coordinate, &(stride, radix)) in after_omitted.iter().enumerate() {
                    let value = next / stride % radix;
                    fresh |= covered.insert((index, before_omitted.len() + coordinate, value));
                }
            }
            if !cone.outcome {
                let fresh_id = outcomes.len();
                let id = *outcomes.entry((class.code(), reason)).or_insert(fresh_id);
                fresh |= covered.insert((index, outcome_coordinate, id));
            }
            if fresh && ordinal != first[index] {
                probes.push((index, ordinal));
                latest[index] = ordinal;
            }
        }
        for (index, &ordinal) in last.iter().enumerate() {
            if ordinal != latest[index] {
                probes.push((index, ordinal));
            }
        }
        Self { first, of, probes }
    }

    fn lift<T: Copy>(&self, refused: T, values: &[T]) -> Vec<T> {
        self.of
            .iter()
            .map(|index| index.map_or(refused, |i| values[i]))
            .collect()
    }
}

/// A same-key, different-value pair of decided tuples. It refutes a projection
/// (meta-kernel rulebook, `MetaKernel.Summary.collision_blocks`).
#[derive(Debug)]
pub(super) struct Collision {
    /// The class's first member and the probed member that disagrees with it.
    /// The slicing tests read them; the receipt records the reason and `calls`.
    #[cfg_attr(not(test), allow(dead_code))]
    pub(super) first: usize,
    #[cfg_attr(not(test), allow(dead_code))]
    pub(super) other: usize,
    pub(super) calls: usize,
}

/// What [`probed_rows`] returns when no probed member disagrees.
pub(super) enum Rows<T> {
    /// One evaluation per class, lifted to every tuple, plus the probes.
    Sliced { values: Vec<T>, calls: usize },
    /// Every tuple was evaluated, and why: every class has one member, or
    /// probing the classes would take as many calls as there are tuples.
    Full {
        values: Vec<T>,
        reason: &'static str,
    },
}

impl<T> Rows<T> {
    #[cfg(test)]
    pub(super) fn into_values(self) -> Vec<T> {
        match self {
            Self::Sliced { values, .. } | Self::Full { values, .. } => values,
        }
    }
}

/// [`observed_rows`] with a run-time probe of the projection. Besides the first
/// member of every class it evaluates the last member and one member for each
/// value of each coordinate the projection omits. A probed member whose value
/// differs from the first refutes the projection, and the caller evaluates
/// every tuple.
///
/// What agreement shows: a class whose values depend on one omitted coordinate
/// only has one value (`MetaKernel.Summary.value_cover_refutes_one_coordinate`).
/// What it does not show: a class that depends on two omitted coordinates
/// jointly can agree on every probed member
/// (`MetaKernel.Summary.value_cover_misses_joint_dependence`). The probe is a
/// refuter, not a certificate. When probing saves no call, every tuple is
/// evaluated instead.
pub(super) fn probed_rows<T: Copy + Send + Sync + PartialEq>(
    machine: &Machine,
    cone: &Cone,
    refused: T,
    evaluate: impl Fn(usize) -> T + Sync,
) -> Result<Rows<T>, Collision> {
    let decided = machine
        .observed
        .iter()
        .filter(|o| matches!(o, Observed::Decided { .. }))
        .count();
    let classes = Classes::new(machine, cone);
    let calls = classes.first.len() + classes.probes.len();
    if calls >= decided {
        let reason = if classes.first.len() >= decided {
            IDENTITY_PROJECTION
        } else {
            PROBE_SAVES_NO_CALL
        };
        return Ok(Rows::Full {
            values: parallel(machine.space.tuples(), &evaluate),
            reason,
        });
    }
    let values = parallel(classes.first.len(), |index| evaluate(classes.first[index]));
    let agrees = parallel(classes.probes.len(), |probe| {
        let (index, ordinal) = classes.probes[probe];
        evaluate(ordinal) == values[index]
    });
    if let Some(probe) = agrees.iter().position(|same| !same) {
        let (index, ordinal) = classes.probes[probe];
        return Err(Collision {
            first: classes.first[index],
            other: ordinal,
            calls,
        });
    }
    Ok(Rows::Sliced {
        values: classes.lift(refused, &values),
        calls,
    })
}

#[cfg(test)]
#[path = "slicing_tests.rs"]
mod tests;
