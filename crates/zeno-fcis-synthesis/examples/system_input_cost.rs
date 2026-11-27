//! Generated measurement harness for caller-selected system enumeration costs.
//! Invoke under the shared heavy lock and an external memory limit.
use std::time::Instant;
use zeno_fcis_synthesis::finite::{
    Budget, Contract, Domain, Op, Outcome, Program, Sketch, Slot, synthesize_with_input_limit,
};
use zeno_fcis_synthesis::system::{SystemCheck, SystemLimits, check_system_property};

fn main() {
    let count: u64 = std::env::args()
        .nth(1)
        .unwrap_or_else(|| panic!("input count"))
        .parse()
        .unwrap_or_else(|error| panic!("positive u64: {error:?}"));
    assert!(count > 0);
    let domain = Domain::Int {
        min: 0,
        max: i128::from(count - 1),
    };
    let transition = Program::try_new(
        vec![domain],
        vec![Domain::Bool],
        vec![Op::Bool(false)],
        vec![0],
    )
    .unwrap_or_else(|error| panic!("transition: {error:?}"));
    let relation = Program::try_new(
        vec![domain, Domain::Bool],
        vec![Domain::Bool],
        vec![Op::Bool(true)],
        vec![0],
    )
    .unwrap_or_else(|error| panic!("relation: {error:?}"));
    let property = Contract::try_new(vec![domain], vec![Domain::Bool], relation)
        .unwrap_or_else(|error| panic!("property: {error:?}"));
    let pairs = count.checked_mul(2).unwrap_or_else(|| panic!("pair count"));
    let began = Instant::now();
    let result = check_system_property(
        &transition,
        &property,
        SystemLimits {
            max_inputs: count,
            max_pairs: pairs,
        },
    );
    assert_eq!(
        result,
        Ok(SystemCheck::DomainImplied {
            inputs: count,
            pairs
        })
    );
    println!(
        "CAPS_MEASURE {{\"case\":\"system\",\"inputs\":{count},\"pairs\":{pairs},\"seconds\":{},\"status\":\"domain-implied\"}}",
        began.elapsed().as_secs_f64()
    );
    let sketch = Sketch::try_new(
        vec![domain],
        vec![Domain::Bool],
        vec![Slot::Choice {
            id: 1,
            alternatives: vec![Op::Bool(false), Op::Bool(true)],
        }],
        vec![0],
    )
    .unwrap_or_else(|error| panic!("sketch: {error:?}"));
    let began = Instant::now();
    let selected = synthesize_with_input_limit(&property, &sketch, Budget::default(), count)
        .unwrap_or_else(|error| panic!("complete synthesis: {error:?}"));
    let Outcome::Selected { cases, .. } = selected else {
        panic!("expected a selected program")
    };
    assert_eq!(cases.len() as u64, count);
    assert_eq!(
        cases.last().unwrap_or_else(|| panic!("last tuple")).input,
        [i128::from(count - 1)]
    );
    println!(
        "CAPS_MEASURE {{\"case\":\"finite-synthesis\",\"inputs\":{count},\"seconds\":{}}}",
        began.elapsed().as_secs_f64()
    );
}
