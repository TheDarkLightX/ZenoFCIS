//! Caller-selected preparation costs do not alter the declared domain.
use std::collections::{BTreeMap, BTreeSet};
use zeno_fcis_loop_doors::{
    expr::{self, Allow, Kind, Vocabulary},
    sketch,
    subject::{self, Subject},
    version_space::{Budget, Limits},
};
use zeno_fcis_synthesis::finite::{Domain, Op, Program};

fn subject(count: u64) -> Subject {
    let domain = Domain::Int {
        min: 0,
        max: i128::from(count - 1),
    };
    let program =
        Program::try_new(vec![domain], vec![domain], vec![Op::Input(0)], vec![0]).unwrap();
    let vocabulary = Vocabulary::new(
        vec!["x".into()],
        vec![domain],
        vec![domain],
        &BTreeMap::new(),
    )
    .unwrap();
    Subject::new(
        program,
        vocabulary,
        BTreeMap::new(),
        Some(i128::from(count)),
        count,
    )
    .unwrap()
}

#[test]
fn explicit_input_and_constant_costs_cross_old_ceilings_and_refuse_zero() {
    let count = subject::DEFAULT_MAX_TUPLES + 1;
    assert!(
        subject::columns(
            &[Domain::Int {
                min: 0,
                max: i128::from(count - 1)
            }],
            0
        )
        .is_err()
    );
    let subject = subject(count);
    assert_eq!(subject.targets[0].len(), count as usize);
    assert!(
        Budget::new(Limits {
            domain: 0,
            ..Limits::default()
        })
        .is_err()
    );
    assert!(
        Budget::new(Limits {
            domain: count,
            ..Limits::default()
        })
        .is_ok()
    );
    let source = format!("?c[0..{count}]");
    assert!(expr::parse(&source, 0, Allow::ALL).is_err());
    assert!(expr::parse_with_range_limit(&source, 0, Allow::ALL, i128::from(count)).is_ok());
    assert!(expr::parse_with_range_limit(&source, 0, Allow::ALL, 0).is_err());
    assert!(
        sketch::default_candidates_with_limit(&subject, Kind::Int, &BTreeSet::new(), 0).is_err()
    );
    assert!(
        !sketch::default_candidates_with_limit(
            &subject,
            Kind::Int,
            &BTreeSet::new(),
            count as usize
        )
        .unwrap()
        .is_empty()
    );
}

#[test]
fn default_case_candidates_match_the_explicit_default_allowance() {
    let subject = subject(4);
    let constants = BTreeSet::from([7]);
    for kind in [Kind::Bool, Kind::Int] {
        assert_eq!(
            sketch::default_candidates(&subject, kind, &constants),
            sketch::default_candidates_with_limit(
                &subject,
                kind,
                &constants,
                sketch::DEFAULT_MAX_CASE_CONSTANTS,
            )
            .unwrap()
        );
    }
}

#[test]
#[ignore = "scale measurement; run through the shared heavy lock"]
fn measure_door_input_preparation() {
    let count: u64 = std::env::var("CAPS_SWEEP_COUNT").unwrap().parse().unwrap();
    let began = std::time::Instant::now();
    let subject = subject(count);
    let subject_seconds = began.elapsed().as_secs_f64();
    let began = std::time::Instant::now();
    let source = format!("?c[0..{count}]");
    expr::parse_with_range_limit(&source, 0, Allow::ALL, i128::from(count)).unwrap();
    let constants = sketch::default_candidates_with_limit(
        &subject,
        Kind::Int,
        &BTreeSet::new(),
        count as usize,
    )
    .unwrap();
    assert!(!constants.is_empty());
    println!(
        "CAPS_MEASURE {{\"case\":\"door-inputs\",\"inputs\":{count},\"subject_seconds\":{subject_seconds},\"case_preparation_seconds\":{}}}",
        began.elapsed().as_secs_f64()
    );
}
