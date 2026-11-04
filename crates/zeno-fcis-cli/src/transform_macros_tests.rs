use super::*;
use zeno_fcis_codec::CanonicalEncode;
use zeno_fcis_synthesis::finite::{Op, Program};

fn encode(p: &Program) -> Vec<u8> {
    p.value().unwrap().canonical_bytes().unwrap()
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
                Instruction::Primitive(Term::from_op(op).unwrap().map(|i| Ok(Port(*i, 0))).unwrap())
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
    Program::try_new(inputs, outputs, nodes, roots).unwrap()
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
        assert_eq!(original.evaluate(&[a, b]).unwrap(), vec![i128::MIN + 1]);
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
        vec![Op::Int(i128::MIN), Op::Add(0, 0)],
        vec![1],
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
        let checked = check(&original, &bytes, entry).unwrap();
        assert!(replay(&original, &bytes, checked.receipt(), entry).is_ok());
        let value: Value = serde_json::from_slice(checked.receipt()).unwrap();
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
    let c = check(&original, &bytes, None).unwrap();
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
    cases.push(serde_json::to_string(&v).unwrap());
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
    let c = check(&original, &wire(&p, &original), None).unwrap();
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
