//! Checked macro expansion, refusal boundaries and deterministic discovery.

use zeno_fcis_codec::CanonicalEncode;
use zeno_fcis_synthesis::finite::checked_macros::*;
use zeno_fcis_synthesis::finite::{Domain, Op, PROFILE, Program};

fn bytes(p: &Program) -> Vec<u8> {
    p.value()
        .unwrap_or_else(|error| panic!("convert the program to a value: {error:?}"))
        .canonical_bytes()
        .unwrap_or_else(|error| panic!("convert the program to a value: {error:?}"))
}
fn specimen() -> (Vec<u8>, Package) {
    let original = Program::try_new(
        vec![INT, INT],
        vec![INT, INT],
        vec![Op::Input(0), Op::Input(1), Op::Add(0, 1), Op::Sub(0, 1)],
        vec![2, 3],
    )
    .unwrap_or_else(|error| panic!("admit the test fixture: {error:?}"));
    let entry = Entry {
        name: "ordered-sum-difference".into(),
        parameters: vec![INT, INT],
        results: vec![INT, INT],
        body: vec![Term::Add(0, 1), Term::Sub(0, 1)],
        roots: vec![0, 1],
        frame: Frame::default(),
        steps: 2,
        template_locals: 2,
        witnesses: vec![vec![2, 1]],
        spans: vec![],
    };
    (
        bytes(&original),
        Package {
            profile: PROFILE.into(),
            inputs: vec![INT, INT],
            outputs: vec![INT, INT],
            entries: vec![entry],
            surface: vec![
                Instruction::Primitive(Term::Input(0)),
                Instruction::Primitive(Term::Input(1)),
                Instruction::Call {
                    entry: 0,
                    arguments: vec![Port(0, 0), Port(1, 0)],
                },
            ],
            roots: vec![Port(2, 0), Port(2, 1)],
            node_bound: 4,
            byte_bound: MAX_BYTES,
        },
    )
}
#[test]
fn checked_macros_identity_bounds_witnesses_and_immutable_result() {
    let (original, mut package) = specimen();
    let checked = check(&original, &package)
        .unwrap_or_else(|error| panic!("check the macro on its full domain: {error:?}"));
    assert_eq!(checked.bytes(), original);
    assert_eq!(checked.mapping().len(), 4);
    assert_eq!(
        checked.mapping()[3],
        Source {
            surface: 2,
            entry: Some(0),
            body: Some(1)
        }
    );
    assert_eq!(checked.witnesses()[0][0].output, vec![3, 1]);
    assert_eq!(checked.witnesses()[0][0].steps, 4); // two witness Inputs plus the body
    package.entries[0].body[0] = Term::Sub(0, 1);
    assert_eq!(
        check(&original, &package)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::IdentityMismatch
    );
    assert_eq!(checked.bytes(), original); // caller mutation cannot alter evidence
    package.entries[0].body[0] = Term::Add(0, 1);
    package.byte_bound = original.len();
    assert!(check(&original, &package).is_ok());
    package.byte_bound -= 1;
    assert_eq!(
        check(&original, &package)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::ExpansionLimit
    );
}
#[test]
fn checked_macros_refuse_unproved_premises_and_frames() {
    let (original, mut p) = specimen();
    p.entries[0].parameters[0] = Domain::Int { min: 0, max: 10 };
    assert_eq!(
        check(&original, &p)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::PreconditionUnproved
    );
    p.entries[0].parameters[0] = INT;
    p.entries[0].frame.private_locals.push("scratch".into());
    assert_eq!(
        check(&original, &p)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::Frame
    );
    p.entries[0].frame = Frame::default();
    p.entries[0].body[1] = Term::Add(0, 3); // forward/self reference
    assert_eq!(
        check(&original, &p)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::Reference
    );
}
#[test]
fn checked_macros_ranges_aliases_and_hidden_results() {
    assert_eq!(
        range(&Term::Add(0, 1), &[], |_| Ok(Domain::Int {
            min: 1,
            max: 1
        }))
        .unwrap_or_else(|error| panic!("admit the test fixture: {error:?}")),
        INT
    );
    let domains = [
        Domain::Bool,
        Domain::Int { min: 1, max: 2 },
        Domain::Int { min: 4, max: 5 },
    ];
    assert_eq!(
        range(&Term::Select(0, 1, 2), &[], |i| Ok(domains[*i]))
            .unwrap_or_else(|error| panic!("admit the test fixture: {error:?}")),
        Domain::Int { min: 1, max: 5 }
    );
    let (original, mut p) = specimen();
    p.roots[0] = Port(2, 2);
    assert_eq!(
        check(&original, &p)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::Reference
    );
    p.roots[0] = Port(2, 0);
    p.entries[0].results[0] = Domain::Int { min: 0, max: 10 };
    assert_eq!(
        check(&original, &p)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::Type
    );
    p.entries[0].results[0] = INT;
    p.entries[0].body[0] = Term::Input(0);
    assert_eq!(
        check(&original, &p)
            .err()
            .unwrap_or_else(|| panic!("the invalid fixture must be refused")),
        Refusal::Frame
    );
}
