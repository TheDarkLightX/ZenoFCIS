//! Compare each lifted row with the native evaluator. Each wrong slice is
//! required to fail the same named assertion used by the unmutated slice.

use super::*;
use crate::contract::review::{evaluate::LawSet, machine, probe::Truth};
use crate::contract::rules::LawKind;

const PROJECT: &str = r"
zeno 1;
project 1 slicing_control;
namespace 2 core;
type 100 state State;
type 101 command Command;
type 102 context Context;
type 103 int Bit in 0..=1;
type 104 bool Flag;
field 110 100 hidden 103;
field 111 100 out 103;
field 112 100 idle 103;
field 130 101 unused 103;
field 120 102 alarm 104;
field 121 102 guard 104;
reason 200 closed precedence 0;
component 400 control {
  owns 100;
  reads pre.100;
  writes post.100;
  contexts context.102;
  budget steps 64;
}
merge [400];
law 500 bounded on commit, genesis = true;
";

const POLICY: &str = r#"{
  "schema":"zeno-fcis/template-declarative-policy/2",
  "template":"slicing-control",
  "roots":{"state":100,"command":101,"context":102},
  "leaf_bindings":{"104":["Bool"]},
  "variables":{"hidden":"pre.100.110","alarm":"context.102.120"},
  "cases":[
    {"when":"!alarm","class":"Reject","reason":200,"post":{},"outbox":[]},
    {"when":"true","class":"Accept","reason":null,"post":{"111":"hidden"},"outbox":[]}
  ],
  "genesis":{"110":1,"111":0,"112":0},
  "law_kinds":{"500":"StateInvariant"}
}"#;

/// What the run-time probe does with a planted omission. The probe is a
/// refuter, not a certificate. In each class it evaluates one member for every
/// value of every omitted coordinate, so it refutes every omission whose class
/// depends on one omitted coordinate (meta-kernel rulebook,
/// `MetaKernel.Summary.value_cover_refutes_one_coordinate`). A class that depends
/// on two omitted coordinates jointly can still pass.
#[derive(Clone, Copy)]
enum Probe {
    Refutes,
    /// A recorded blind spot: the probed rows are still wrong.
    Misses,
}

fn audit(
    name: &'static str,
    formula: &str,
    probe: Probe,
    mutate: impl FnOnce(&mut Cone, &Loaded),
) -> Result<(), Box<dyn std::error::Error>> {
    audit_in(PROJECT, POLICY, name, formula, probe, mutate)
}

/// The control project with every `Bit` field widened to three values, so
/// that a field has a value that is neither its least nor its greatest.
fn three_valued() -> String {
    let project = PROJECT.replace("type 103 int Bit in 0..=1;", "type 103 int Bit in 0..=2;");
    assert_ne!(project, PROJECT);
    project
}

fn audit_in(
    project: &str,
    policy: &str,
    name: &'static str,
    formula: &str,
    probe: Probe,
    mutate: impl FnOnce(&mut Cone, &Loaded),
) -> Result<(), Box<dyn std::error::Error>> {
    let loaded = Loaded::read(project, policy)?;
    let observation = machine::observe_current(&loaded, None, super::super::DEFAULT_MAX_TUPLES)?
        .unwrap_or_else(|stop| panic!("{stop:?}"));
    let machine = &observation.machine;
    let (extended, id) = machine::with_law(
        project,
        &loaded.rules,
        name,
        "any",
        formula,
        LawKind::AuthoritySubjectRecipient,
    )?;
    extended.bind(&extended.rules, |authority, framer| {
        let descriptor = authority.descriptor();
        let laws = LawSet::new(descriptor, &[id]);
        let mut cone = Cone::for_laws(descriptor.laws, &[id], &loaded.positions, Stage::Transition)
            .unwrap_or_else(|error| panic!("{name}: {error}"));
        let evaluate = |row| super::super::probe::condition_at(&laws, framer, machine, row);
        let full = super::super::parallel(machine.space.tuples(), evaluate);
        let (sliced, calls) = observed_rows(machine, &cone, Truth::Refused, evaluate);
        assert!(
            calls < full.len(),
            "{name}: fixture must exercise a projection"
        );
        assert_eq!(sliced, full, "{name}");
        // The probed route returns the same rows and finds no same-key,
        // different-value pair in the unmutated projection.
        let probed = probed_rows(machine, &cone, Truth::Refused, evaluate)
            .unwrap_or_else(|pair| panic!("{name}: sound projection reported {pair:?}"));
        assert_eq!(probed.into_values(), full, "{name}: probed rows");
        mutate(&mut cone, &loaded);
        let (mutant, _) = observed_rows(machine, &cone, Truth::Refused, evaluate);
        let failed_assertion = std::panic::catch_unwind(|| assert_eq!(mutant, full, "{name}"));
        assert!(
            failed_assertion.is_err(),
            "{name}: planted omission escaped"
        );
        match (probe, probed_rows(machine, &cone, Truth::Refused, evaluate)) {
            // The probe refutes the wrong projection with a real pair: two
            // decided tuples of one class whose native values differ.
            (Probe::Refutes, Err(collision)) => assert_ne!(
                full[collision.first], full[collision.other],
                "{name}: reported pair is not a collision"
            ),
            (Probe::Refutes, Ok(_)) => {
                panic!("{name}: planted omission passed the run-time probe")
            }
            (Probe::Misses, Ok(rows)) => {
                assert_ne!(
                    rows.into_values(),
                    full,
                    "{name}: recorded blind spot no longer holds"
                )
            }
            (Probe::Misses, Err(collision)) => {
                panic!("{name}: recorded blind spot is now refuted: {collision:?}")
            }
        }
        Ok(())
    })?;
    Ok(())
}

#[test]
fn retained_control_dependence() -> Result<(), Box<dyn std::error::Error>> {
    audit(
        "retained_control_dependence",
        "post.100.111 == post.100.111",
        Probe::Refutes,
        |cone, _| {
            cone.outcome = false;
        },
    )
}

/// The adoption review's planted omission (`(_, O::Pre(id)) => {}`), at the
/// level of the cone: the condition holds only at the middle value of the
/// omitted field, so the first and the last tuple of each class agree.
#[test]
fn omitted_pre_state_field_with_a_middle_value() -> Result<(), Box<dyn std::error::Error>> {
    audit_in(
        &three_valued(),
        POLICY,
        "omitted_pre_state_field_with_a_middle_value",
        "pre.100.110 == 1",
        Probe::Refutes,
        |cone, loaded| {
            cone.before
                .retain(|index| loaded.positions[*index].field != Some(110));
        },
    )
}

fn joint_case_policy(cases: Value) -> String {
    let mut policy: Value = serde_json::from_str(POLICY)
        .unwrap_or_else(|error| panic!("valid control policy: {error:?}"));
    policy["variables"]["unused"] = json!("command.101.130");
    policy["variables"]["guard"] = json!("context.102.121");
    policy["cases"] = cases;
    policy.to_string()
}

// Before-coordinate probes see one new value at a time. The rare case needs
// both unused == 1 and guard, and the last tuple has unused == 2.
#[test]
fn omitted_after_state_field_with_a_middle_value() -> Result<(), Box<dyn std::error::Error>> {
    let policy = joint_case_policy(json!([
        {"when":"!alarm","class":"Reject","reason":200,"post":{},"outbox":[]},
        {"when":"unused == 1 && guard","class":"Accept","reason":null,
         "post":{"111":"1"},"outbox":[]},
        {"when":"true","class":"Accept","reason":null,"post":{"111":"0"},"outbox":[]}
    ]));
    audit_in(
        &three_valued(),
        &policy,
        "omitted_after_state_field_with_a_middle_value",
        "post.100.111 == 1",
        Probe::Refutes,
        |cone, _| cone.after.clear(),
    )
}

#[test]
fn omitted_outcome_coordinate() -> Result<(), Box<dyn std::error::Error>> {
    let policy = joint_case_policy(json!([
        {"when":"unused == 1 && guard","class":"Reject","reason":200,"post":{},"outbox":[]},
        {"when":"true","class":"Accept","reason":null,"post":{"111":"0"},"outbox":[]}
    ]));
    audit_in(
        &three_valued(),
        &policy,
        "omitted_outcome_coordinate",
        "post.100.111 == post.100.111",
        Probe::Refutes,
        |cone, _| cone.outcome = false,
    )
}

/// The blind spot that remains: the condition needs the middle value of two
/// omitted fields at once. No probed member has both.
#[test]
fn joint_dependence_on_two_omitted_fields() -> Result<(), Box<dyn std::error::Error>> {
    audit_in(
        &three_valued(),
        POLICY,
        "joint_dependence_on_two_omitted_fields",
        "pre.100.110 == 1 && pre.100.112 == 1",
        Probe::Misses,
        |cone, loaded| {
            cone.before
                .retain(|index| !matches!(loaded.positions[*index].field, Some(110 | 112)));
        },
    )
}

#[test]
fn retained_data_dependence_through_one_branch_write() -> Result<(), Box<dyn std::error::Error>> {
    audit(
        "retained_data_dependence_through_one_branch_write",
        "post.100.111 == 0",
        Probe::Refutes,
        |cone, _| {
            cone.after.clear();
        },
    )
}

#[test]
fn retained_guard_field() -> Result<(), Box<dyn std::error::Error>> {
    audit(
        "retained_guard_field",
        "context.102.121 == 1 -> post.100.111 == 0",
        Probe::Refutes,
        |cone, loaded| {
            cone.before
                .retain(|index| loaded.positions[*index].field != Some(121));
        },
    )
}

// These selectors are native law operations. The signed CLI compiler cannot
// supply scalar state roots, and does not select generated guarded, patch or
// initial-field laws for slicing. Exercise their actual frames at that boundary.
fn audit_native_edge(
    stage: Stage,
    observation: Op<'static>,
    expected: zeno_fcis_synthesis::finite::v2_laws::Atom<'static>,
    state_field: Option<u16>,
) {
    use zeno_fcis_synthesis::finite::v2_laws::{
        self as laws, Atom, Candidate, Failure, Field, Frame, Patch, Program, RootView,
    };
    use zeno_fcis_synthesis::finite::{V2Resource, v2_zero_limits};

    let genesis = matches!(stage, Stage::Genesis);
    let trivial = [Op::Literal(Atom::Bool(true))];
    let selected = [trivial[0], observation, Op::Literal(expected), Op::Eq(1, 2)];
    fn law<'a>(id: u32, kind: Kind, scope: Scope, genesis: bool, nodes: &'a [Op<'a>]) -> Law<'a> {
        Law {
            id,
            kind,
            scope,
            genesis,
            program: Program {
                nodes,
                root: nodes.len() - 1,
            },
        }
    }
    let laws = [
        law(1, Kind::StateInvariant, Scope::Committing, true, &trivial),
        law(2, Kind::RejectNoAuthority, Scope::Reject, false, &trivial),
        law(
            3,
            Kind::CommittedFailureEffects,
            Scope::CommittedFailure,
            false,
            &trivial,
        ),
        law(4, Kind::DecisionConformance, Scope::Always, false, &trivial),
        law(5, Kind::InitialCondition, Scope::Always, true, &trivial),
        law(
            6,
            Kind::AuthoritySubjectRecipient,
            Scope::Always,
            genesis,
            &selected,
        ),
    ];
    let position = |source, field| Position {
        source,
        field,
        name: String::new(),
        type_id: 0,
        domain: super::super::domain::LeafDomain::Bool,
    };
    let positions = [
        position(Source::State, state_field),
        position(Source::Context, None),
    ];
    let before_sizes = if genesis { &[2][..] } else { &[2, 2][..] };
    let after_sizes = if genesis { &[][..] } else { &[2][..] };
    let cone = Cone::for_laws(&laws, &[6], &positions, stage)
        .unwrap_or_else(|error| panic!("native law cone: {error}"));
    let before = cone.before(before_sizes);
    let after = cone.after(after_sizes);
    // Only the selected law makes an observation, once per frame.
    const READS_PER_FRAME: u64 = 1;
    let steps = laws.iter().map(|law| law.program.nodes.len() as u64).sum();
    let limits = v2_zero_limits()
        .with_limit(V2Resource::Step, steps)
        .with_limit(V2Resource::Read, READS_PER_FRAME);
    let evaluate = |input, output| {
        let before = if genesis { input != 0 } else { input / 2 != 0 };
        let after = output != 0;
        let before_fields = [Field {
            id: state_field.unwrap_or_default(),
            value: Atom::Bool(before),
        }];
        let after_fields = [Field {
            id: state_field.unwrap_or_default(),
            value: Atom::Bool(after),
        }];
        let pre = state_field.map_or(RootView::Leaf(Atom::Bool(before)), |_| {
            RootView::Record(&before_fields)
        });
        let post = state_field.map_or(RootView::Leaf(Atom::Bool(after)), |_| {
            RootView::Record(&after_fields)
        });
        let patch = [Patch {
            field: before_fields[0].id,
            before: Atom::Bool(before),
            after: Atom::Bool(after),
        }];
        let initial = Frame::Genesis { initial: pre };
        let usage = laws::evaluate(&[], &[], &initial, v2_zero_limits())
            .into_parts()
            .1;
        let candidate = Candidate {
            class: laws::Class::Accept,
            reason: None,
            post,
            patch: if state_field.is_some() && before != after {
                &patch
            } else {
                &[]
            },
            effects: &[],
            outbox: &[],
            reads: &[],
            attempts: &[],
            usage,
        };
        let transition = Frame::Transition {
            pre,
            command: RootView::Leaf(Atom::Bool(false)),
            context: RootView::Leaf(Atom::Bool(input % 2 != 0)),
            candidate: &candidate,
        };
        let frame = if genesis { &initial } else { &transition };
        laws::evaluate(&laws, &[1, 2, 3, 4, 5, 6], frame, limits)
            .into_parts()
            .0
    };

    let mut held = false;
    let mut refused = false;
    for input in 0..before_sizes.iter().product() {
        for output in 0..after_sizes.iter().product() {
            let full = evaluate(input, output);
            held |= full == Ok(());
            refused |= full == Err(Failure::Violated);
            let representative = evaluate(
                before.representative(before.key(input)),
                after.representative(after.key(output)),
            );
            assert_eq!(representative, full, "{observation:?} on {input}/{output}");
        }
    }
    assert!(
        held && refused,
        "{observation:?}: both native verdicts must occur"
    );
}

#[test]
fn retained_native_scalar_state_roots() {
    use zeno_fcis_synthesis::finite::v2_laws::Atom;

    for (stage, observation) in [
        (Stage::Transition, Observation::PreRoot),
        (Stage::Transition, Observation::PostRoot),
        (Stage::Genesis, Observation::PostRoot),
        (Stage::Genesis, Observation::InitialRoot),
    ] {
        audit_native_edge(stage, Op::Observe(observation), Atom::Bool(true), None);
    }
}

#[test]
fn retained_native_initial_field() {
    use zeno_fcis_synthesis::finite::v2_laws::Atom;

    audit_native_edge(
        Stage::Genesis,
        Op::Observe(Observation::Initial(110)),
        Atom::Bool(true),
        Some(110),
    );
}

#[test]
fn retained_native_patch_state_axes() {
    use zeno_fcis_synthesis::finite::v2_laws::Atom;

    // On the two-state record a patch contains one field exactly when it changes.
    audit_native_edge(
        Stage::Transition,
        Op::Observe(Observation::PatchLength),
        Atom::U128(1),
        Some(110),
    );
}

#[test]
fn retained_native_guarded_observation() {
    use zeno_fcis_synthesis::finite::v2_laws::Atom;

    audit_native_edge(
        Stage::Transition,
        Op::ObserveWhen(0, Observation::ContextRoot, Atom::Bool(false)),
        Atom::Bool(true),
        None,
    );
}
