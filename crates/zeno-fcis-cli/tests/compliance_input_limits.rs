//! Complete template rule-base enumeration under a caller-selected cost.
/// The template rule evaluator compiled with its public interface.
#[path = "../templates/compliance-gateway/src/rules.rs"]
pub mod rules;

fn source(count: u64) -> String {
    format!(
        "feature x 0..{}\nrule all priority 0 when always then allow\n",
        count - 1
    )
}
#[test]
fn caller_input_allowance_crosses_template_default_and_refuses_zero() {
    let count = rules::MAX_INPUTS + 1;
    let source = source(count);
    assert!(rules::RuleBase::parse(&source).is_err());
    let base = rules::RuleBase::parse_with_input_limit(&source, count)
        .unwrap_or_else(|error| panic!("admit the rules under the selected limit: {error:?}"));
    base.check()
        .unwrap_or_else(|error| panic!("check every rule input: {error:?}"));
    assert_eq!(base.inputs().len(), count as usize);
    assert!(rules::RuleBase::parse_with_input_limit(&source, 0).is_err());
}
#[test]
#[ignore = "scale measurement; run through the shared heavy lock"]
fn measure_compliance_inputs() {
    let count: u64 = std::env::var("CAPS_SWEEP_COUNT")
        .unwrap_or_else(|error| panic!("set CAPS_SWEEP_COUNT: {error:?}"))
        .parse()
        .unwrap_or_else(|error| panic!("parse CAPS_SWEEP_COUNT: {error:?}"));
    let source = source(count);
    let began = std::time::Instant::now();
    let base = rules::RuleBase::parse_with_input_limit(&source, count)
        .unwrap_or_else(|error| panic!("admit the rules under the selected limit: {error:?}"));
    base.check()
        .unwrap_or_else(|error| panic!("check every rule input: {error:?}"));
    assert_eq!(base.inputs().len(), count as usize);
    println!(
        "CAPS_MEASURE {{\"case\":\"compliance\",\"inputs\":{count},\"seconds\":{}}}",
        began.elapsed().as_secs_f64()
    );
}
