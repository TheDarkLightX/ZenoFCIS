use super::*;
use zeno_fcis_codec::CanonicalEncode;
use zeno_fcis_synthesis::finite::{Op, Program};

fn encode(p: &Program) -> Vec<u8> {
    p.value()
        .unwrap_or_else(|error| panic!("convert the program to a value: {error:?}"))
        .canonical_bytes()
        .unwrap_or_else(|error| panic!("convert the program to a value: {error:?}"))
}
fn primitive(p: &Program) -> Package {
    Package {
        profile: PROFILE.into(),
        inputs: p.inputs().to_vec(),
        outputs: p.outputs().to_vec(),
        entries: vec![],
        surface: p
            .nodes()
            .iter()
            .map(|op| {
                Instruction::Primitive(
                    Term::from_op(op)
                        .unwrap_or_else(|error| panic!("convert the fixture operation: {error:?}"))
                        .map(|i| Ok(Port(*i, 0)))
                        .unwrap_or_else(|error| panic!("convert the fixture operation: {error:?}")),
                )
            })
            .collect(),
        roots: p.roots().iter().map(|i| Port(*i, 0)).collect(),
        node_bound: MAX_NODES,
        byte_bound: MAX_BYTES,
    }
}
fn wire(p: &Package, original: &[u8]) -> Vec<u8> {
    canonical_json(&package_json(p, original)).into_bytes()
}
fn native(inputs: Vec<Domain>, nodes: Vec<Op>, roots: Vec<u16>, outputs: Vec<Domain>) -> Program {
    Program::try_new(inputs, outputs, nodes, roots)
        .unwrap_or_else(|error| panic!("admit the test fixture: {error:?}"))
}
fn sum_entry() -> Entry {
    Entry {
        name: "ordered-sum-difference".into(),
        parameters: vec![INT, INT],
        results: vec![INT, INT],
        body: vec![Term::Add(0, 1), Term::Sub(0, 1)],
        roots: vec![0, 1],
        frame: Frame::default(),
        steps: 2,
        template_locals: 2,
        witnesses: vec![vec![0, 0]],
        spans: vec![],
    }
}
fn example() -> (Vec<u8>, Package) {
    let p = native(
        vec![INT, INT],
        vec![Op::Input(0), Op::Input(1), Op::Add(0, 1), Op::Sub(0, 1)],
        vec![2, 3],
        vec![INT, INT],
    );
    let mut s = primitive(&p);
    s.entries.push(sum_entry());
    s.surface.truncate(2);
    s.surface.push(Instruction::Call {
        entry: 0,
        arguments: vec![Port(0, 0), Port(1, 0)],
    });
    s.roots = vec![Port(2, 0), Port(2, 1)];
    (encode(&p), s)
}
fn refused(original: &[u8], p: &Package, reason: Refusal) {
    assert_eq!(
        check(original, &wire(p, original), None).err(),
        Some(reason)
    );
}

#[test]
fn macro_ten_mandatory_controls() {
    let mut controls = 0;
    // Both MIN counterexamples: a+b succeeds, but negating either MIN first fails.
    for swapped in [false, true] {
        let a = if swapped { 1 } else { i128::MIN };
        let b = if swapped { i128::MIN } else { 1 };
        let input = vec![
            Domain::Int { min: a, max: a },
            Domain::Int { min: b, max: b },
        ];
        let original = native(
            input.clone(),
            vec![Op::Input(0), Op::Input(1), Op::Add(0, 1)],
            vec![2],
            vec![INT],
        );
        let bad_nodes = if swapped {
            vec![
                Op::Input(0),
                Op::Input(1),
                Op::Int(0),
                Op::Sub(2, 1),
                Op::Sub(0, 3),
            ]
        } else {
            vec![
                Op::Input(0),
                Op::Input(1),
                Op::Int(0),
                Op::Sub(2, 0),
                Op::Sub(3, 1),
                Op::Sub(2, 4),
            ]
        };
        let last = (bad_nodes.len() - 1) as u16;
        let bad = native(input, bad_nodes, vec![last], vec![INT]);
        assert_eq!(
            original
                .evaluate(&[a, b])
                .unwrap_or_else(|error| panic!("evaluate the test program: {error:?}")),
            vec![i128::MIN + 1]
        );
        assert!(bad.evaluate(&[a, b]).is_err());
        refused(
            &encode(&original),
            &primitive(&bad),
            Refusal::IdentityMismatch,
        );
        controls += 1;
    }
    // An unused Select arm still overflows under eager execution.
    let eager = native(
        vec![],
        vec![
            Op::Bool(true),
            Op::Int(0),
            Op::Int(i128::MAX),
            Op::Int(1),
            Op::Add(2, 3),
            Op::Select(0, 1, 4),
        ],
        vec![5],
        vec![INT],
    );
    let lazy = native(vec![], vec![Op::Int(0)], vec![0], vec![INT]);
    assert!(eager.evaluate(&[]).is_err());
    assert!(lazy.evaluate(&[]).is_ok());
    refused(
        &encode(&eager),
        &primitive(&lazy),
        Refusal::IdentityMismatch,
    );
    controls += 1;
    let (original, p) = example();
    // A claimed local without restoration is unrepresentable: no private locals.
    let mut bad = p.clone();
    bad.entries[0]
        .frame
        .private_locals
        .push("not-restored".into());
    refused(&original, &bad, Refusal::Frame);
    controls += 1;
    // A scratch-zero premise cannot be inferred from unrestricted caller inputs.
    let mut bad = p.clone();
    bad.entries[0].parameters[0] = Domain::Int { min: 0, max: 0 };
    refused(&original, &bad, Refusal::PreconditionUnproved);
    controls += 1;
    let charged = native(vec![], vec![Op::Int(0), Op::Int(1)], vec![1], vec![INT]);
    let deleted = native(vec![], vec![Op::Int(1)], vec![0], vec![INT]);
    let limit = v2_zero_limits().with_limit(V2Resource::Step, 1);
    assert!(charged.execute_v2(&[], limit).into_parts().0.is_err());
    assert!(deleted.execute_v2(&[], limit).into_parts().0.is_ok());
    refused(
        &encode(&charged),
        &primitive(&deleted),
        Refusal::IdentityMismatch,
    );
    controls += 1;
    let add = native(
        vec![],
        vec![Op::Int(i128::MIN), Op::Int(1), Op::Add(0, 0)],
        vec![2],
        vec![INT],
    );
    let sub = native(
        vec![],
        vec![Op::Int(i128::MIN), Op::Int(1), Op::Sub(0, 1)],
        vec![2],
        vec![INT],
    );
    assert!(add.evaluate(&[]).is_err());
    assert!(sub.evaluate(&[]).is_err());
    let limit = v2_zero_limits().with_limit(V2Resource::Step, MAX_NODES as u64);
    assert_eq!(
        add.execute_v2(&[], limit).into_parts(),
        sub.execute_v2(&[], limit).into_parts()
    );
    refused(&encode(&add), &primitive(&sub), Refusal::IdentityMismatch);
    controls += 1;
    let mut bad = p.clone();
    bad.inputs[0] = Domain::Int { min: 0, max: 0 };
    refused(&original, &bad, Refusal::IdentityMismatch);
    controls += 1;
    let mut bad = p.clone();
    bad.profile = "zeno-fcis/finite-i64/1".into();
    refused(&original, &bad, Refusal::UnsupportedProfile);
    controls += 1;
    let mut bad = p.clone();
    bad.entries[0].frame.writes.push("caller-register".into());
    refused(&original, &bad, Refusal::Frame);
    controls += 1;
    assert_eq!(controls, 10);
    println!("N controls={controls} accepted_invalid=0");
}
#[test]
fn macro_receipt_replay_and_tampering() {
    let (original, p) = example();
    let bytes = wire(&p, &original);
    for entry in [None, Some(0)] {
        let checked = check(&original, &bytes, entry)
            .unwrap_or_else(|error| panic!("check the macro on its full domain: {error:?}"));
        assert!(replay(&original, &bytes, checked.receipt(), entry).is_ok());
        let value: Value = serde_json::from_slice(checked.receipt())
            .unwrap_or_else(|error| panic!("decode the result packet: {error:?}"));
        // Every scalar leaf, including all identities, body/domain/budget fields.
        fn mutate(v: &Value) -> Vec<Value> {
            match v {
                Value::Object(m) => m
                    .iter()
                    .flat_map(|(k, x)| {
                        mutate(x).into_iter().map(move |x| {
                            let mut v = v.clone();
                            v[k] = x;
                            v
                        })
                    })
                    .collect(),
                Value::Array(a) => a
                    .iter()
                    .enumerate()
                    .flat_map(|(i, x)| {
                        mutate(x).into_iter().map(move |x| {
                            let mut v = v.clone();
                            v[i] = x;
                            v
                        })
                    })
                    .collect(),
                _ => vec![json!("tampered")],
            }
        }
        let tampered = mutate(&value);
        for v in &tampered {
            assert!(replay(&original, &bytes, canonical_json(v).as_bytes(), entry).is_err());
        }
        println!(
            "receipt {entry:?}: {} leaf mutations refused",
            tampered.len()
        );
    }
    let mut changed = bytes.clone();
    changed.push(b' ');
    let c = check(&original, &bytes, None)
        .unwrap_or_else(|error| panic!("check the macro on its full domain: {error:?}"));
    assert!(replay(&original, &changed, c.receipt(), None).is_err());
}
#[test]
fn macro_json_and_obligations() {
    let (original, p) = example();
    let value = package_json(&p, &original);
    let mut cases = vec![];
    let mut v = value.clone();
    v["extra"] = json!(true);
    cases.push(canonical_json(&v));
    let mut v = value.clone();
    v["surface"][0] = json!(["Input", 0.0]);
    cases.push(
        serde_json::to_string(&v)
            .unwrap_or_else(|error| panic!("serialize the fixture: {error:?}")),
    );
    let mut v = value.clone();
    v["entries"][0]["witnesses"][0][0] = json!("-0");
    cases.push(canonical_json(&v));
    let mut v = value.clone();
    v["entries"][0]["body"][0] = json!({"call":0,"arguments":[]});
    cases.push(canonical_json(&v));
    cases.push(canonical_json(&value).replacen('{', "{\"schema\":\"duplicate\",", 1));
    cases.push(canonical_json(&value).replacen('{', "{\"sch\\u0065ma\":\"duplicate\",", 1));
    cases.push("[".repeat(PARSER_DEPTH + 1) + &"]".repeat(PARSER_DEPTH + 1));
    for bytes in cases {
        assert!(check(&original, bytes.as_bytes(), None).is_err());
    }
    let mut bad = p.clone();
    bad.entries[0].body[0] = Term::Add(0, 9);
    refused(&original, &bad, Refusal::Reference);
    let mut bad = p.clone();
    bad.entries[0].steps = 1;
    refused(&original, &bad, Refusal::ExpansionLimit);
    let mut bad = p.clone();
    bad.entries[0].results[0] = Domain::Int { min: 0, max: 1 };
    refused(&original, &bad, Refusal::Type);
    let c = check(&original, &wire(&p, &original), None)
        .unwrap_or_else(|error| panic!("check the macro on its full domain: {error:?}"));
    let failure = observe(&c.expansion, &[i128::MIN, 1], 4);
    assert_eq!(failure["failure"]["expanded_index"], 3);
    assert_eq!(failure["failure"]["body"], 1);
    assert_eq!(
        observe(&c.expansion, &[0, 0], 2)["failure"]["expanded_index"],
        2
    );
    assert_eq!(observe(&c.expansion, &[], 4)["stage"], "input");
    assert!(kernel::check(b"malformed zcve", &p).is_err());
}

fn development() -> Vec<(String, Vec<u8>)> {
    let root =
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/i128-door-programs");
    let mut paths = std::fs::read_dir(root)
        .unwrap_or_else(|error| panic!("list fixture directories: {error:?}"))
        .map(|p| {
            p.unwrap_or_else(|error| panic!("admit the test fixture: {error:?}"))
                .path()
        })
        .filter(|p| p.extension().is_some_and(|x| x == "zcve"))
        .collect::<Vec<_>>();
    paths.sort();
    assert_eq!(paths.len(), 16);
    paths
        .into_iter()
        .map(|p| {
            (
                p.file_name()
                    .unwrap_or_else(|| panic!("the fixture file has a UTF-8 name"))
                    .to_str()
                    .unwrap_or_else(|| panic!("the fixture name is UTF-8"))
                    .to_owned(),
                std::fs::read(p).unwrap_or_else(|error| panic!("read the test fixture: {error:?}")),
            )
        })
        .collect()
}

#[test]
fn macro_discovery_and_preservation() {
    use std::io::Write;
    use zeno_fcis_program_search::macros::{DEFAULT_MAX_WORK, discover};
    let started = std::time::Instant::now();
    let inputs = development();
    let sources = inputs
        .iter()
        .map(|(_, b)| (b.as_slice(), sha256_hex(b)))
        .collect::<Vec<_>>();
    let discovery = discover(&sources, DEFAULT_MAX_WORK)
        .unwrap_or_else(|error| panic!("discover macros in the test programs: {error:?}"));
    let discovery_time = started.elapsed();
    assert!(discovery_time < std::time::Duration::from_secs(60));
    let again = discover(&sources, DEFAULT_MAX_WORK)
        .unwrap_or_else(|error| panic!("discover macros in the test programs: {error:?}"));
    assert_eq!(discovery.packages, again.packages);
    assert_eq!(discovery.work, again.work);
    assert!(discover(&sources, 1).is_err());
    assert_eq!(discovery.entries.len(), 3);
    assert!(discovery.programs.iter().all(|p| *p >= 2));
    assert_eq!(discovery.uses, vec![17, 5, 8]);
    let surface: usize = discovery.packages.iter().map(|p| p.surface.len()).sum();
    let definitions: usize = discovery.entries.iter().map(|e| e.body.len()).sum();
    assert_eq!((surface, definitions), (435, 9));
    let mut expanded = 0;
    let mut shrunk = 0;
    let mut tuples = 0;
    let mut comparisons = 0;
    let mut transcript = std::env::var_os("ZENO_MACRO_TRANSCRIPT").map(|p| {
        std::io::BufWriter::new(
            std::fs::File::create(p)
                .unwrap_or_else(|error| panic!("admit the test fixture: {error:?}")),
        )
    });
    for ((name, bytes), p) in inputs.iter().zip(&discovery.packages) {
        let original = zeno_fcis_synthesis::finite_runtime::import_program(bytes)
            .unwrap_or_else(|error| panic!("import the test program: {error:?}"));
        let package = wire(p, bytes);
        let checked = check(bytes, &package, None)
            .unwrap_or_else(|error| panic!("check the discovered macro: {error:?}"));
        assert!(replay(bytes, &package, checked.receipt(), None).is_ok());
        let n = original.nodes().len();
        expanded += n;
        shrunk += usize::from(p.surface.len() < n);
        assert_eq!(checked.expansion.bytes(), bytes);
        let mut input = crate::transform::first_tuple(original.inputs());
        loop {
            for budget in 0..=n {
                let limits = v2_zero_limits().with_limit(V2Resource::Step, budget as u64);
                let a = original.execute_v2(&input, limits).into_parts();
                let b = checked
                    .expansion
                    .program()
                    .execute_v2(&input, limits)
                    .into_parts();
                assert_eq!(a, b, "{name} {input:?} budget={budget}");
                if budget == n {
                    assert!(a.0.is_ok());
                }
                if let Some(file) = &mut transcript {
                    writeln!(
                        file,
                        "{}",
                        serde_json::to_string(
                            &json!({"program":name,"input":values_json(&input),"budget":budget,
                        "original":format!("{a:?}"),"expanded":format!("{b:?}")})
                        )
                        .unwrap_or_else(|error| panic!("serialize the fixture: {error:?}"))
                    )
                    .unwrap_or_else(|error| panic!("write the measurement row: {error:?}"));
                }
                comparisons += 1;
            }
            tuples += 1;
            if !crate::transform::advance(original.inputs(), &mut input) {
                break;
            }
        }
    }
    for i in 0..3 {
        let b = &inputs[0].1;
        let p = wire(&discovery.packages[0], b);
        let c = check(b, &p, Some(i))
            .unwrap_or_else(|error| panic!("check the discovered macro: {error:?}"));
        assert!(replay(b, &p, c.receipt(), Some(i)).is_ok());
    }
    if let Some(mut t) = transcript {
        t.flush()
            .unwrap_or_else(|error| panic!("flush the measurement output: {error:?}"));
    }
    assert_eq!(
        (expanded, shrunk, tuples, comparisons),
        (504, 12, 2128, 108420)
    );
    assert!(started.elapsed() < std::time::Duration::from_secs(240));
    println!("discovery elapsed={discovery_time:?}");
    println!(
        "D=3 entries reuse={:?} uses={:?} work={} C={surface}+{definitions} expanded={expanded} shrunk={shrunk} R=3/3+16/16 W={tuples} tuples {comparisons} budgets elapsed={:?}",
        discovery.programs,
        discovery.uses,
        discovery.work,
        started.elapsed()
    );
}

#[test]
fn macro_generated_packages_totality() {
    const CASES: usize = 100_000; // Registered seed-zero totality run.
    // SplitMix64 constants define the reproducible generator, not admission limits.
    fn next(state: &mut u64) -> u64 {
        *state = state.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = *state;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }
    let started = std::time::Instant::now();
    let mut seed = 0;
    let mut accepted = 0;
    let mut rejected = 0;
    let mut boundaries = [false; 3];
    for case in 0..CASES {
        let random = next(&mut seed);
        let (original, mut p) = if case % 16 == 0 {
            let count = [MAX_NODES - 1, MAX_NODES, MAX_NODES + 1][(case / 16) % 3];
            boundaries[(case / 16) % 3] = true;
            let original = native(
                vec![],
                vec![Op::Int(random as i128); count.min(MAX_NODES)],
                vec![0],
                vec![INT],
            );
            let mut p = primitive(&original);
            // Keep the surface within 256 while the expansion reaches 257.
            p.surface.truncate(count - 2);
            p.entries.push(Entry {
                name: "two-constants".into(),
                parameters: vec![],
                results: vec![INT, INT],
                body: vec![Term::Int(random as i128), Term::Int(random as i128)],
                roots: vec![0, 1],
                frame: Frame::default(),
                steps: 2,
                template_locals: 2,
                witnesses: vec![vec![]],
                spans: vec![],
            });
            p.surface.push(Instruction::Call {
                entry: 0,
                arguments: vec![],
            });
            (encode(&original), p)
        } else if case % 2 == 0 {
            // A typed graph includes every profile-1 operation, unused nodes and eager arms.
            let x = (random as i64) as i128;
            let y = (next(&mut seed) as i64) as i128;
            let nodes = vec![
                Op::Int(x),
                Op::Int(y),
                Op::Add(0, 1),
                Op::Sub(0, 1),
                Op::Eq(0, 1),
                Op::Lt(0, 1),
                Op::Bool(random & 1 != 0),
                Op::Not(6),
                Op::And(4, 7),
                Op::Select(8, 2, 3),
            ];
            let original = native(vec![], nodes, vec![9], vec![INT]);
            (encode(&original), primitive(&original))
        } else {
            example()
        };
        let invalid = case % 16 == 0 && (case / 16) % 3 == 2;
        // Positive cases remain byte-identical; each selected fault must refuse.
        let mutation = (random % 16) as usize;
        let mut expected_invalid = invalid;
        if mutation >= 8 {
            expected_invalid = true;
            match mutation {
                8 => p.node_bound = 0,
                9 => p.byte_bound = original.len() - 1,
                10 => p.profile = "unknown-profile".into(),
                11 => p.roots[0] = Port(u16::MAX, 0),
                12 => p.surface[0] = Instruction::Primitive(Term::Not(Port(0, 0))),
                13 => {
                    p.surface[0] = Instruction::Call {
                        entry: u16::MAX,
                        arguments: vec![],
                    }
                }
                14 => p.outputs.clear(),
                _ => p.inputs = vec![Domain::Int { min: 1, max: 0 }],
            }
        }
        let bytes = wire(&p, &original);
        let result = std::panic::catch_unwind(|| admit(&original, &bytes));
        assert!(result.is_ok(), "panic case={case} seed=0");
        match result.unwrap_or_else(|error| panic!("admit the test fixture: {error:?}")) {
            Ok((parsed, c)) => {
                assert!(!expected_invalid, "accepted fault at {case}");
                accepted += 1;
                assert_eq!(c.bytes(), original);
                assert!(c.program().nodes().len() <= parsed.package.node_bound);
                assert!(c.bytes().len() <= parsed.package.byte_bound);
                assert_eq!(c.mapping().len(), c.program().nodes().len());
            }
            Err(_) => {
                assert!(expected_invalid, "valid package refused at {case}");
                rejected += 1;
            }
        }
    }
    // Explicit byte, depth and token boundaries exercise admission before tree allocation.
    let (original, p) = example();
    let mut bytes = wire(&p, &original);
    bytes.resize(MAX_BYTES, b' ');
    assert!(admit(&original, &bytes).is_ok());
    bytes.push(b' ');
    assert!(admit(&original, &bytes).is_err());
    assert!(preflight(("[".repeat(PARSER_DEPTH) + &"]".repeat(PARSER_DEPTH)).as_bytes()).is_ok());
    assert!(
        preflight(("[".repeat(PARSER_DEPTH + 1) + &"]".repeat(PARSER_DEPTH + 1)).as_bytes())
            .is_err()
    );
    assert!(preflight(" ".repeat(MAX_BYTES).as_bytes()).is_ok());
    assert!(preflight(",".repeat(PARSER_TOKENS).as_bytes()).is_ok());
    assert!(preflight(",".repeat(PARSER_TOKENS + 1).as_bytes()).is_err());
    assert_eq!(boundaries, [true; 3]);
    assert_eq!(accepted + rejected, CASES);
    assert!(started.elapsed() < std::time::Duration::from_secs(240));
    println!(
        "T seed=0 packages={CASES} accepted={accepted} refused={rejected} panics=0 partial=0 elapsed={:?}",
        started.elapsed()
    );
}

#[test]
fn macro_command_check_replay_and_exclusive_input() {
    use clap::Parser;
    assert!(
        crate::Cli::try_parse_from([
            "zeno-fcis",
            "transform",
            "check",
            "--original",
            "p",
            "--candidate",
            "p",
            "--macro-package",
            "p"
        ])
        .is_err()
    );
    assert!(
        crate::Cli::try_parse_from([
            "zeno-fcis",
            "transform",
            "check",
            "--original",
            "p",
            "--macro-package",
            "p",
            "--step-limit",
            "1"
        ])
        .is_err()
    );
    assert!(
        crate::Cli::try_parse_from([
            "zeno-fcis",
            "transform",
            "check",
            "--original",
            "p",
            "--macro-package",
            "p"
        ])
        .is_ok()
    );
}

#[test]
fn macro_discovery_cost_options_are_positive_and_can_exceed_the_defaults() {
    use clap::Parser;
    for option in ["--max-programs", "--work-units"] {
        for value in ["0", "-1"] {
            assert!(
                crate::Cli::try_parse_from([
                    "zeno-fcis",
                    "transform",
                    "discover",
                    "--program",
                    "unused.zcve",
                    "--out",
                    "unused",
                    option,
                    value,
                ])
                .is_err()
            );
        }
    }
    assert!(
        crate::Cli::try_parse_from([
            "zeno-fcis",
            "transform",
            "discover",
            "--program",
            "unused.zcve",
            "--out",
            "unused",
            "--max-programs",
            "64",
            "--work-units",
            "4000000",
        ])
        .is_ok()
    );
}
