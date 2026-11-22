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

fn audit(
    name: &'static str,
    formula: &str,
    mutate: impl FnOnce(&mut Cone, &Loaded),
) -> Result<(), Box<dyn std::error::Error>> {
    let loaded = Loaded::read(PROJECT, POLICY)?;
    let observation = machine::observe_current(&loaded, None, super::super::DEFAULT_MAX_TUPLES)?
        .unwrap_or_else(|stop| panic!("{stop:?}"));
    let machine = &observation.machine;
    let (extended, id) = machine::with_law(
        PROJECT,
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
        mutate(&mut cone, &loaded);
        let (mutant, _) = observed_rows(machine, &cone, Truth::Refused, evaluate);
        let failed_assertion = std::panic::catch_unwind(|| assert_eq!(mutant, full, "{name}"));
        assert!(
            failed_assertion.is_err(),
            "{name}: planted omission escaped"
        );
        Ok(())
    })?;
    Ok(())
}

#[test]
fn retained_control_dependence() -> Result<(), Box<dyn std::error::Error>> {
    audit(
        "retained_control_dependence",
        "post.100.111 == post.100.111",
        |cone, _| {
            cone.outcome = false;
        },
    )
}

#[test]
fn retained_data_dependence_through_one_branch_write() -> Result<(), Box<dyn std::error::Error>> {
    audit(
        "retained_data_dependence_through_one_branch_write",
        "post.100.111 == 0",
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
        |cone, loaded| {
            cone.before
                .retain(|index| loaded.positions[*index].field != Some(121));
        },
    )
}
