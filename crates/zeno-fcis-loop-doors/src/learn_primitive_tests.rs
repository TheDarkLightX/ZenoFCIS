//! Generated regressions for the v2 construction and its authority boundary.
use super::*;

fn specification() -> Specification {
    Specification {
        names: vec!["x".into(), "y".into()],
        inputs: vec![Domain::Int { min: 0, max: 2 }; 2],
        outputs: vec![Domain::Int {
            min: -100,
            max: 100,
        }],
        constants: vec![],
        operations: vec![],
        max_size: 3,
        examples: vec![],
    }
}
fn integers(name: &str, parameters: &[&str], body: &str) -> Primitive {
    Primitive::new(
        name.into(),
        parameters
            .iter()
            .map(|p| ((*p).into(), Kind::Int))
            .collect(),
        Kind::Int,
        body,
    )
    .unwrap()
}

#[test]
fn primitive_expansion_preserves_asymmetric_parameter_order() {
    let mut spec = specification();
    spec.examples = (0..=2)
        .flat_map(|x| {
            (0..=2).map(move |y| Example {
                input: vec![x, y],
                output: vec![2 * x - y],
            })
        })
        .collect();
    let primitive = integers("double_subtract", &["a", "b"], "(a + a) - b");
    assert_eq!(primitive.description_len(), 5);
    let mut budget = Budget::new(Limits::default());
    let result = analyze_with_primitives(&spec, &[primitive], &mut budget).unwrap();
    assert_eq!(result.status, Status::Determined);
    assert_eq!(result.representatives[0].size, 3);
    assert_eq!(expr::size(&result.representatives[0].expression), 5);
    let candidate = result.candidate.unwrap();
    for x in 0..=2 {
        for y in 0..=2 {
            assert_eq!(candidate.evaluate(&[x, y]), Ok(vec![2 * x - y]));
        }
    }
    assert_eq!(
        check_examples(&spec, &candidate, &mut budget),
        Ok(ExampleCheck::Reproduced { checked: 9 })
    );
}

#[test]
fn primitive_nesting_repeats_parameters_and_returns_owned_fixed_ir() {
    let mut spec = specification();
    spec.names.truncate(1);
    spec.inputs.truncate(1);
    spec.examples = (0..=2)
        .map(|x| Example {
            input: vec![x],
            output: vec![9 * x],
        })
        .collect();
    let primitives = vec![integers("triple", &["a"], "(a + a) + a")];
    let result =
        analyze_with_primitives(&spec, &primitives, &mut Budget::new(Limits::default())).unwrap();
    drop(primitives);
    assert_eq!(result.status, Status::Determined);
    assert_eq!(result.representatives[0].size, 3);
    assert_eq!(expr::size(&result.representatives[0].expression), 17);
    assert_eq!(result.candidate.unwrap().evaluate(&[2]), Ok(vec![18]));
}

#[test]
fn primitive_boolean_arguments_agree_with_the_library_probe() {
    let mut spec = specification();
    spec.inputs = vec![Domain::Bool; 2];
    spec.outputs = vec![Domain::Bool];
    spec.examples = (0..=1)
        .flat_map(|x| {
            (0..=1).map(move |y| Example {
                input: vec![x, y],
                output: vec![x & (1 - y)],
            })
        })
        .collect();
    let primitive = Primitive::new(
        "gate".into(),
        vec![("a".into(), Kind::Bool), ("b".into(), Kind::Bool)],
        Kind::Bool,
        "a && !b",
    )
    .unwrap();
    let result = analyze_with_primitives(
        &spec,
        core::slice::from_ref(&primitive),
        &mut Budget::new(Limits::default()),
    )
    .unwrap();
    let candidate = result.candidate.unwrap();
    for x in 0..=1 {
        for y in 0..=1 {
            assert_eq!(
                candidate.evaluate(&[x, y]),
                primitive.probe.evaluate(&[x, y])
            );
        }
    }
}

#[test]
fn primitive_intermediate_fault_does_not_join_equal_success() {
    let mut spec = specification();
    spec.names.truncate(1);
    spec.inputs = vec![Domain::Int {
        min: i128::MAX - 1,
        max: i128::MAX,
    }];
    spec.outputs = vec![full_domain(Kind::Int)];
    spec.examples = vec![Example {
        input: vec![i128::MAX - 1],
        output: vec![i128::MAX - 1],
    }];
    let primitive = integers("guarded", &["a"], "(a + 1) - 1");
    let result =
        analyze_with_primitives(&spec, &[primitive], &mut Budget::new(Limits::default())).unwrap();
    let question = result.question.unwrap();
    assert_eq!(question.input, vec![i128::MAX]);
    assert!(
        question.buckets[0]
            .iter()
            .any(|b| b.observation == Observation::Arithmetic)
    );
    assert!(
        question.buckets[0]
            .iter()
            .any(|b| b.observation == Observation::Value(i128::MAX))
    );
}

#[test]
fn primitive_reaches_beyond_twelve_fixed_addition_nodes_without_raising_caps() {
    let mut spec = specification();
    spec.names.truncate(1);
    spec.inputs.truncate(1);
    spec.max_size = 12;
    spec.examples = (0..=2)
        .map(|x| Example {
            input: vec![x],
            output: vec![7 * x],
        })
        .collect();
    spec.operations = vec![Operation::Add];
    assert_eq!(
        analyze(&spec, &mut Budget::new(Limits::default()))
            .unwrap()
            .status,
        Status::OutsideVocabulary
    );
    spec.operations.clear();
    let primitive = integers("sevenfold", &["a"], "a + a + a + a + a + a + a");
    assert_eq!(primitive.description_len(), 13);
    let result =
        analyze_with_primitives(&spec, &[primitive], &mut Budget::new(Limits::default())).unwrap();
    assert_eq!(result.status, Status::Determined);
    assert_eq!(result.representatives[0].size, 2);
    assert_eq!(expr::size(&result.representatives[0].expression), 13);
    assert_eq!(result.candidate.unwrap().evaluate(&[2]), Ok(vec![14]));
}

#[test]
fn primitive_five_seven_and_eight_argument_partitions_stream_correctly() {
    for arity in [5, 7, 8] {
        let mut spec = specification();
        spec.names.truncate(1);
        spec.inputs.truncate(1);
        spec.max_size = arity + 1;
        spec.examples = (0..=2)
            .map(|x| Example {
                input: vec![x],
                output: vec![x * arity as i128],
            })
            .collect();
        let parameters = (0..arity).map(|k| format!("p{k}")).collect::<Vec<_>>();
        let body = parameters.join(" + ");
        let primitive = Primitive::new(
            "sum".into(),
            parameters.into_iter().map(|p| (p, Kind::Int)).collect(),
            Kind::Int,
            &body,
        )
        .unwrap();
        let result =
            analyze_with_primitives(&spec, &[primitive], &mut Budget::new(Limits::default()))
                .unwrap();
        assert_eq!(result.representatives[0].size, arity + 1);
        assert_eq!(
            result.candidate.unwrap().evaluate(&[1]),
            Ok(vec![arity as i128])
        );
    }
}

fn balanced_add(leaves: usize) -> String {
    if leaves == 1 {
        "a".into()
    } else {
        format!(
            "({} + {})",
            balanced_add(leaves / 2),
            balanced_add(leaves - leaves / 2)
        )
    }
}

#[test]
fn primitive_ill_typed_recursive_unused_and_oversized_bodies_are_named_refusals() {
    let specimens = [
        ("bad_type", "a && a".to_string()),
        ("recursive", "recursive(a)".to_string()),
        ("oversized", balanced_add(129)),
    ];
    for (name, body) in specimens {
        let error = Primitive::new(name.into(), vec![("a".into(), Kind::Int)], Kind::Int, &body)
            .unwrap_err();
        assert!(
            matches!(error,Stop::Refused(ref reason) if reason.starts_with(&format!("learn-primitive:{name}:"))),
            "{error:?}"
        );
    }
    let error = Primitive::new(
        "unused".into(),
        vec![("a".into(), Kind::Int), ("b".into(), Kind::Int)],
        Kind::Int,
        "a",
    )
    .unwrap_err();
    assert!(matches!(error,Stop::Refused(ref s) if s=="learn-primitive:unused:unused-parameter"));
}

#[test]
fn primitive_section_ceiling_and_duplicate_names_refuse_before_tables() {
    let spec = specification();
    let primitives = (0..=LEARN_MAX_OPERATIONS)
        .map(|k| integers(&format!("f{k}"), &["a"], "a+1"))
        .collect::<Vec<_>>();
    let mut budget = Budget::new(Limits::default());
    let error = analyze_with_primitives(&spec, &primitives, &mut budget).unwrap_err();
    assert_eq!(
        error,
        Stop::Refused("learn-primitive:f20:operation-ceiling".into())
    );
    assert_eq!(budget.usage().cells, 0);
    let p = integers("same", &["a"], "a+1");
    assert_eq!(
        analyze_with_primitives(&spec, &[p.clone(), p], &mut Budget::new(Limits::default()))
            .unwrap_err(),
        Stop::Refused("learn-primitive:same:duplicate-name".into())
    );
}

#[test]
fn primitive_expansion_checks_size_before_substitution_allocation() {
    let primitive = integers("triple", &["a"], "a+a+a");
    let argument = expr::parse(&balanced_add(129), 0, expr::Allow::PLAIN).unwrap();
    let mut budget = Budget::new(Limits::default());
    assert_eq!(
        primitive.expand(&[argument], &mut budget).unwrap_err(),
        Stop::Inconclusive("learn-primitive:triple:expanded-expression-budget".into())
    );
    assert_eq!(budget.usage().work, 0);
}

#[test]
fn primitive_empty_extension_preserves_v1_usage_and_golden_proposals() {
    let mut spec = specification();
    spec.constants = vec![1];
    spec.operations = vec![Operation::Add, Operation::Sub];
    let mut old_budget = Budget::new(Limits::default());
    let mut new_budget = Budget::new(Limits::default());
    let old = analyze(&spec, &mut old_budget).unwrap();
    let new = analyze_with_primitives(&spec, &[], &mut new_budget).unwrap();
    assert_eq!(old_budget.usage(), new_budget.usage());
    assert_eq!(old.by_size, vec![[3, 0], [0, 0], [13, 0]]);
    assert_eq!(old.by_size, new.by_size);
    assert_eq!(old.counts, new.counts);
    assert_eq!(old.question, new.question);
    assert_eq!(
        old.candidate.unwrap().nodes(),
        new.candidate.unwrap().nodes()
    );
}
