#![allow(clippy::unwrap_used)]
use super::*;
use zeno_fcis_synthesis::finite::{Domain, Op, Program};
use zeno_fcis_synthesis::system::{SystemCheck, SystemLimits, check_system_property};

const COUNTER: &[u8] = include_bytes!("../../templates/durable-counter/synthesis.json");

mod caps_sweep {
    use super::*;
    fn coverage(count: u64) -> (Contract, Vec<Case>, Vec<u8>) {
        let domain = Domain::Int {
            min: 0,
            max: i128::from(count - 1),
        };
        let relation = Program::try_new(
            vec![domain, Domain::Bool],
            vec![Domain::Bool],
            vec![Op::Bool(true)],
            vec![0],
        )
        .unwrap();
        let contract = Contract::try_new(vec![domain], vec![Domain::Bool], relation).unwrap();
        let cases = (0..count)
            .map(|n| Case {
                input: vec![i128::from(n)],
                output: vec![0],
            })
            .collect();
        (contract, cases, "0\n".repeat(count as usize).into_bytes())
    }
    #[test]
    fn caller_input_count_reaches_independent_conformance_coverage() {
        use clap::Parser;
        assert!(
            crate::Cli::try_parse_from([
                "zeno-fcis",
                "synth",
                "run",
                "--out",
                "out",
                "--max-inputs",
                "0"
            ])
            .is_err()
        );
        assert!(
            crate::Cli::try_parse_from([
                "zeno-fcis",
                "synth",
                "run",
                "--out",
                "out",
                "--max-inputs",
                "1048576"
            ])
            .is_ok()
        );
        let (contract, cases, wire) = coverage(zeno_fcis_synthesis::finite::MAX_INPUTS + 1);
        runner::validate(&contract, &cases, &wire)
            .unwrap_or_else(|e| panic!("{}: {}", e.code, e.message));
        assert!(
            runner::validate(
                &contract,
                &cases[..cases.len() - 1],
                &wire[..wire.len() - 2]
            )
            .is_err()
        );
    }
    #[test]
    #[ignore = "scale measurement; no compiler execution or runtime authority"]
    fn measure_conformance_coverage() {
        let count: u64 = std::env::var("CAPS_SWEEP_COUNT").unwrap().parse().unwrap();
        let (contract, cases, wire) = coverage(count);
        let began = std::time::Instant::now();
        runner::validate(&contract, &cases, &wire)
            .unwrap_or_else(|e| panic!("{}: {}", e.code, e.message));
        println!(
            "CAPS_MEASURE {{\"case\":\"conformance-coverage\",\"inputs\":{count},\"seconds\":{}}}",
            began.elapsed().as_secs_f64()
        );
    }
}
fn selected() -> (problem::Problem, Vec<Case>) {
    let problem = problem::parse(COUNTER.to_vec()).unwrap();
    let Outcome::Selected { cases, .. } =
        synthesize(&problem.contract, &problem.sketch, Budget::default()).unwrap()
    else {
        panic!("counter must be expressible")
    };
    (problem, cases)
}
#[test]
fn counter_satisfies_independent_full_decision_table_and_mutations() {
    let (problem, cases) = selected();
    assert_eq!(cases.len(), 64);
    for case in cases {
        let [count, failures, command, allowed]: [i128; 4] = case.input.clone().try_into().unwrap();
        let selected = if command == 0 { count } else { failures };
        let expected = if allowed == 0 {
            vec![0, count, failures, 0, 0, 0]
        } else if selected == 3 {
            vec![1, count, failures, 0, 0, 0]
        } else if command == 0 {
            vec![2, count + 1, failures, 1, count + 1, failures]
        } else {
            vec![3, count, failures + 1, 1, count, failures + 1]
        };
        assert_eq!(case.output, expected);
        for index in 0..expected.len() {
            let mut mutant = expected.clone();
            mutant[index] = if mutant[index] == 0 { 1 } else { 0 };
            assert!(!problem.contract.holds(&case.input, &mutant).unwrap());
        }
    }
}
#[test]
fn source_admission_rejects_duplicates_unknown_fields_and_noninteger_atoms() {
    let original = String::from_utf8(COUNTER.to_vec()).unwrap();
    for malformed in [
        original.replacen("{", "{\"extra\":0,", 1),
        original.replacen("{", "{\"schema\":\"duplicate\",", 1),
    ] {
        assert!(problem::parse(malformed.into_bytes()).is_err());
    }
    let mut source: Value = serde_json::from_slice(COUNTER).unwrap();
    source["sketch"]["nodes"][0] = json!(["input", true]);
    assert!(problem::parse(serde_json::to_vec(&source).unwrap()).is_err());
    source["sketch"]["nodes"][0] = json!(["read_file", "secret"]);
    assert!(problem::parse(serde_json::to_vec(&source).unwrap()).is_err());
    source["profile"] = json!("temporal/1");
    assert!(problem::parse(serde_json::to_vec(&source).unwrap()).is_err());
}
#[test]
fn an_unsupported_header_names_its_field_and_the_accepted_value() {
    let refusal = |field: &str, value: &str| {
        let mut source: Value = serde_json::from_slice(COUNTER).unwrap();
        source[field] = json!(value);
        problem::parse(serde_json::to_vec(&source).unwrap()).err()
    };
    assert_eq!(
        refusal("profile", "zeno-fcis/finite-i64/1").as_deref(),
        Some(
            "unsupported-profile-or-schema: profile `zeno-fcis/finite-i64/1` is not `zeno-fcis/finite-i128/1`"
        )
    );
    assert_eq!(
        refusal("schema", "zeno-fcis/synthesis-problem/0").as_deref(),
        Some(
            "unsupported-profile-or-schema: schema `zeno-fcis/synthesis-problem/0` is not `zeno-fcis/synthesis-problem/1`"
        )
    );
}
#[test]
fn runner_verdicts_require_exact_outputs_and_complete_coverage() {
    let (problem, cases) = selected();
    let wire = cases
        .iter()
        .map(|c| {
            format!(
                "{}\n",
                c.output
                    .iter()
                    .map(i128::to_string)
                    .collect::<Vec<_>>()
                    .join(" ")
            )
        })
        .collect::<String>();
    assert!(runner::validate(&problem.contract, &cases, wire.as_bytes()).is_ok());
    assert!(runner::validate(&problem.contract, &cases, b"passed\n").is_err());
    assert!(
        runner::validate(
            &problem.contract,
            &cases[..63],
            wire.lines()
                .take(63)
                .map(|line| format!("{line}\n"))
                .collect::<String>()
                .as_bytes()
        )
        .is_err()
    );
    let mut changed = cases.clone();
    changed[0].output[0] = 2;
    let bad = changed
        .iter()
        .map(|c| {
            format!(
                "{}\n",
                c.output
                    .iter()
                    .map(i128::to_string)
                    .collect::<Vec<_>>()
                    .join(" ")
            )
        })
        .collect::<String>();
    assert!(runner::validate(&problem.contract, &changed, bad.as_bytes()).is_err());
}
#[test]
fn discovery_has_distinct_language_adapters_and_missing_tools_stay_unknown() {
    assert_eq!(target("rust").unwrap().emitter.target().language, "rust");
    let python = target("python").unwrap();
    assert_eq!(python.emitter.target().language, "python");
    let javascript = target("javascript").unwrap();
    assert_eq!(javascript.emitter.target().extension, "mjs");
    let haskell = target("haskell").unwrap();
    assert_eq!(haskell.emitter.target().extension, "hs");
    assert!(haskell.emitter.abi().contains("Either Refusal [Integer]"));
    assert!(haskell.runner.tool_requirement().contains("GHC"));
    assert!(haskell.runner.invocation().contains("-package base"));
    // Discovery must state the exact call and harness, never a bare language.
    assert!(javascript.emitter.abi().contains("primitive string"));
    assert!(javascript.runner.tool_requirement().contains("Node.js 22"));
    assert!(javascript.runner.invocation().contains("node fixture.mjs"));
    assert!(target("unsupported").is_none());
    assert!(target("js").is_none());
    // A registered adapter that kept the uninformative default ABI, or whose
    // published invocation disagreed with its own artifact, would force an
    // agent to guess the harness from the language name.
    for registered in targets() {
        let id = registered.emitter.target();
        let harness = format!("fixture.{}", id.extension);
        let stated = !registered.emitter.abi().starts_with("unspecified")
            && registered.runner.invocation().contains(&harness);
        assert!(stated, "{} publishes no usable harness", id.language);
    }
    for adapter in [python, javascript, haskell] {
        let language = adapter.emitter.target().language;
        let Err(failure) =
            adapter
                .runner
                .run("", &[], Some(Path::new("/zeno-fcis-missing-interpreter")))
        else {
            panic!("{language} admitted a missing tool")
        };
        assert_eq!(failure.code, "tool-missing");
    }
}
#[cfg(any(
    target_os = "macos",
    all(target_os = "linux", not(target_env = "uclibc"))
))]
#[test]
fn a_different_artifact_file_set_names_the_missing_and_unexpected_files() {
    let temp = runner::Temp::new().unwrap_or_else(|error| panic!("{}", error.message));
    // Python artifacts checked as Rust ones: only the source file differs.
    for name in ["manifest.json", "transition.py"] {
        fs::write(temp.path().join(name), b"").unwrap();
    }
    let expected: BTreeMap<String, Vec<u8>> = ["manifest.json", "transition.rs"]
        .into_iter()
        .map(|name| (name.to_owned(), Vec::new()))
        .collect();
    let Err(failure) = check_files(temp.path(), &expected) else {
        panic!("a different file set was accepted")
    };
    assert_eq!(failure.exit, crate::INVALID);
    assert_eq!(failure.report["status"], "artifact-drift");
    assert_eq!(
        failure.report["detail"],
        json!({"message":"artifact file set differs","missing":["transition.rs"],"unexpected":["transition.py"]})
    );
}
#[cfg(any(
    target_os = "macos",
    all(target_os = "linux", not(target_env = "uclibc"))
))]
#[test]
fn javascript_runner_refuses_an_unqualified_runtime_version() {
    use std::os::unix::fs::PermissionsExt;
    let temp = runner::Temp::new().unwrap_or_else(|error| panic!("{}", error.message));
    let stand_in = temp.path().join("node");
    fs::write(&stand_in, "#!/bin/sh\necho v18.20.8\n").unwrap();
    fs::set_permissions(&stand_in, fs::Permissions::from_mode(0o700)).unwrap();
    // An interpreter that exits successfully while reporting an unqualified
    // version cannot produce evidence, and never reaches the emitted source.
    let Err(failure) = target("javascript")
        .unwrap()
        .runner
        .run("", &[], Some(&stand_in))
    else {
        panic!("unqualified runtime was admitted")
    };
    assert_eq!(failure.code, "tool-version", "{}", failure.message);
}

#[cfg(all(target_os = "linux", not(target_env = "uclibc")))]
#[test]
fn runner_retries_a_briefly_busy_executable_then_fails_closed() {
    use std::os::unix::fs::PermissionsExt;
    let temp = runner::Temp::new().unwrap_or_else(|error| panic!("{}", error.message));
    let stand_in = temp.path().join("node");
    fs::write(&stand_in, "#!/bin/sh\necho v18.20.8\n").unwrap();
    fs::set_permissions(&stand_in, fs::Permissions::from_mode(0o700)).unwrap();
    let hold = || fs::OpenOptions::new().write(true).open(&stand_in).unwrap();
    let run = || {
        target("javascript")
            .unwrap()
            .runner
            .run("", &[], Some(&stand_in))
    };

    // Released soon, as an inherited descriptor is at its child's exec: the
    // stand-in starts and its unqualified version is refused as usual.
    let writer = hold();
    let release = std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(5));
        drop(writer);
    });
    let Err(failure) = run() else {
        panic!("unqualified runtime was admitted")
    };
    release.join().unwrap();
    assert_eq!(failure.code, "tool-version", "{}", failure.message);

    // Held throughout: the start fails closed.
    let writer = hold();
    let Err(failure) = run() else {
        panic!("busy runtime was admitted")
    };
    drop(writer);
    assert_eq!(failure.code, "tool-start", "{}", failure.message);

    // Held past a short budget: no attempt starts after it ends.
    let writer = hold();
    let started = std::time::Instant::now();
    let failure = runner::spawn_unless_busy(
        &mut std::process::Command::new(&stand_in),
        started,
        std::time::Duration::from_millis(1),
    )
    .map(|_| ())
    .unwrap_err();
    drop(writer);
    assert_eq!(failure.kind(), std::io::ErrorKind::TimedOut);
    assert!(started.elapsed() < std::time::Duration::from_millis(100));

    // An exhausted budget starts nothing, even for an executable that is not
    // busy.
    let failure = runner::spawn_unless_busy(
        &mut std::process::Command::new(&stand_in),
        std::time::Instant::now(),
        std::time::Duration::ZERO,
    )
    .map(|_| ())
    .unwrap_err();
    assert_eq!(failure.kind(), std::io::ErrorKind::TimedOut);
}

const COUNTER_PROGRAM: &[u8] =
    include_bytes!("../../tests/fixtures/i128-programs/durable-counter-synthesized.zcve");

/// A property over the counter's four inputs followed by its six outputs.
fn counter_property(problem: &problem::Problem, nodes: Vec<Op>) -> Contract {
    let inputs = problem.contract.inputs().to_vec();
    let outputs = problem.contract.outputs().to_vec();
    let root = u16::try_from(nodes.len() - 1).unwrap();
    let relation = Program::try_new(
        [inputs.clone(), outputs.clone()].concat(),
        vec![Domain::Bool],
        nodes,
        vec![root],
    )
    .unwrap();
    Contract::try_new(inputs, outputs, relation).unwrap()
}

#[test]
fn counter_system_properties_are_checked_against_the_exact_program() {
    // Inputs: 0 pre.count, 1 pre.failures, 2 command.record_failure,
    // 3 context.allowed. Outputs: 4 decision, 5 post.count, 6 post.failures,
    // 7 outbox.notify, 8 outbox.count, 9 outbox.failures.
    let problem = problem::parse(COUNTER.to_vec()).unwrap();
    let Outcome::Selected { program, .. } =
        synthesize(&problem.contract, &problem.sketch, Budget::default()).unwrap()
    else {
        panic!("counter must be expressible")
    };
    // The obligations bind to the exact shipped program bytes.
    assert_eq!(
        program
            .value()
            .unwrap_or_else(|error| panic!("program value: {error}"))
            .canonical_bytes()
            .unwrap(),
        COUNTER_PROGRAM
    );
    let limits = SystemLimits::default();
    let check = |property: &Contract| check_system_property(&program, property, limits).unwrap();
    let checked = |property: &Contract| check(property);

    // Refinement: the program satisfies the reviewed relation, and the relation
    // is not implied by the output domains alone.
    assert_eq!(
        check(&problem.contract),
        SystemCheck::SystemProperty { inputs: 64 }
    );

    // Positive controls: transition-dependent properties.
    let failures_monotone = counter_property(
        &problem,
        vec![Op::Input(6), Op::Input(1), Op::Lt(0, 1), Op::Not(2)],
    );
    let reject_keeps_state = counter_property(
        &problem,
        vec![
            Op::Input(4),
            Op::Int(2),
            Op::Lt(0, 1),
            Op::Input(5),
            Op::Input(0),
            Op::Eq(3, 4),
            Op::Input(6),
            Op::Input(1),
            Op::Eq(6, 7),
            Op::And(5, 8),
            Op::Not(9),
            Op::And(2, 10),
            Op::Not(11),
        ],
    );
    let notification_matches_state = counter_property(
        &problem,
        vec![
            Op::Input(7),
            Op::Input(8),
            Op::Input(5),
            Op::Eq(1, 2),
            Op::Input(9),
            Op::Input(6),
            Op::Eq(4, 5),
            Op::And(3, 6),
            Op::Not(7),
            Op::And(0, 8),
            Op::Not(9),
        ],
    );
    for property in [
        &failures_monotone,
        &reject_keeps_state,
        &notification_matches_state,
    ] {
        assert_eq!(
            checked(property),
            SystemCheck::SystemProperty { inputs: 64 }
        );
    }

    // Domain-only control: `post.count <= 3` is implied by the output domain,
    // so it cannot satisfy the positive control.
    let count_bounded = counter_property(
        &problem,
        vec![Op::Int(3), Op::Input(5), Op::Lt(0, 1), Op::Not(2)],
    );
    assert_eq!(
        checked(&count_bounded),
        SystemCheck::DomainImplied {
            inputs: 64,
            pairs: 64 * 2048
        }
    );

    // Negative control: raise the capacity guard's bound from 3 to 4. The
    // first admitted input that now leaves the output domain is a failure
    // recorded at pre.failures = 3.
    let nodes = program.nodes();
    let guard = (0..nodes.len())
        .find(|&index| {
            nodes[index] == Op::Int(3)
                && nodes[index + 1..]
                    .iter()
                    .any(|op| matches!(op, Op::Lt(_, bound) if usize::from(*bound) == index))
        })
        .unwrap();
    let mut mutated = nodes.to_vec();
    mutated[guard] = Op::Int(4);
    let buggy = Program::try_new(
        program.inputs().to_vec(),
        program.outputs().to_vec(),
        mutated,
        program.roots().to_vec(),
    )
    .unwrap();
    let first = vec![0, 3, 1, 1];
    assert_eq!(
        check_system_property(&buggy, &failures_monotone, limits).unwrap(),
        SystemCheck::NotTotal {
            input: first.clone()
        }
    );
    assert!(buggy.evaluate(&first).is_err());
    assert!(program.evaluate(&first).is_ok());
}

#[test]
#[ignore = "requires the workflow-pinned CVC5 executable"]
fn pinned_counter_system_smt_agrees_with_exhaustive_check() {
    use std::io::Write as _;
    use std::process::Stdio;
    use zeno_fcis_formal_tools::{parse_system_answer, system_verdict};

    let cvc5 = std::path::PathBuf::from(std::env::var_os("ZENO_FCIS_CVC5").unwrap());
    let problem = problem::parse(COUNTER.to_vec()).unwrap();
    let Outcome::Selected { program, .. } =
        synthesize(&problem.contract, &problem.sketch, Budget::default()).unwrap()
    else {
        panic!("counter must be expressible")
    };
    assert_eq!(
        program
            .value()
            .unwrap_or_else(|error| panic!("program value: {error}"))
            .canonical_bytes()
            .unwrap(),
        COUNTER_PROGRAM
    );
    let solve = |kind, script: &[u8]| {
        let mut child = std::process::Command::new(&cvc5)
            .args(["--lang", "smt2"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        child.stdin.take().unwrap().write_all(script).unwrap();
        parse_system_answer(kind, &child.wait_with_output().unwrap().stdout, 4, 6)
    };
    let properties = [
        vec![Op::Input(6), Op::Input(1), Op::Lt(0, 1), Op::Not(2)],
        vec![
            Op::Input(4),
            Op::Int(2),
            Op::Lt(0, 1),
            Op::Input(5),
            Op::Input(0),
            Op::Eq(3, 4),
            Op::Input(6),
            Op::Input(1),
            Op::Eq(6, 7),
            Op::And(5, 8),
            Op::Not(9),
            Op::And(2, 10),
            Op::Not(11),
        ],
        vec![Op::Int(3), Op::Input(5), Op::Lt(0, 1), Op::Not(2)],
    ];
    for nodes in properties {
        let property = counter_property(&problem, nodes);
        let exhaustive =
            check_system_property(&program, &property, SystemLimits::default()).unwrap();
        let verdict = system_verdict(&program, &property, solve).unwrap();
        assert_eq!(verdict.code(), exhaustive.code());
    }
}

#[test]
fn wide_synthesis_failure_and_witness_reports_keep_values_and_absence() {
    for value in [
        i128::MIN,
        i128::MAX,
        -(1i128 << 100),
        1i128 << 100,
        1i128 << 64,
        5,
    ] {
        let failure = semantic(Error::ContractTrap {
            input: vec![value],
            output: vec![value],
        });
        assert_eq!(failure.report["schema"], "zeno-fcis/synthesis-result/2");
        assert_eq!(
            crate::report_numbers::read(&failure.report["detail"]["input"][0]),
            Some(value)
        );
        assert_eq!(
            crate::report_numbers::read(&failure.report["detail"]["output"][0]),
            Some(value)
        );
        for output in [None, Some(vec![value])] {
            let encoded = witness_json(Some(Witness {
                input: vec![value],
                output: output.clone(),
            }));
            assert_eq!(
                crate::report_numbers::read(&encoded["input"][0]),
                Some(value)
            );
            assert_eq!(encoded["output"].is_null(), output.is_none());
            if output.is_some() {
                assert_eq!(
                    crate::report_numbers::read(&encoded["output"][0]),
                    Some(value)
                );
            }
        }
    }
}
