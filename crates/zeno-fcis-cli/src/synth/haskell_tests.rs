//! Compile the production emitter through the production GHC runner. Expected
//! results come from Program.evaluate; V2's nonbinding Step count locates the
//! first arithmetic refusal independently of the emitted node labels.
#![allow(clippy::unwrap_used)]

use super::{Case, HaskellEmitter, TargetEmitter, runner};
use std::{fs, path::Path};
use zeno_fcis_synthesis::finite::{
    Domain, Error, Op, Program, V2ExecutionFailure, V2Resource, v2_zero_limits,
};
use zeno_fcis_synthesis::finite_runtime::import_program;

const I128: Domain = Domain::Int {
    min: i128::MIN,
    max: i128::MAX,
};
// Keep each in-memory corpus within the synthesis profile's input-table bound.
// Exceeding it fails the test; no tuple is sampled or silently dropped.
const MAX_TEST_TUPLES: usize = 65_536;
const EDGES: [i128; 12] = [
    i128::MIN,
    i128::MIN + 1,
    -i128::MAX,
    -2,
    -1,
    0,
    1,
    2,
    1_i128 << 64,
    1_i128 << 100,
    i128::MAX - 1,
    i128::MAX,
];

const FIXTURE: &str = r#"module Main where
import Transition (transition, Refusal(..))

render :: Either Refusal [Integer] -> String
render (Right values) = unwords ("ok" : map show values)
render (Left InputDomain) = "input-domain"
render (Left (Arithmetic node)) = "arithmetic " ++ show node
render (Left OutputDomain) = "output-domain"

main :: IO ()
main = interact (unlines . map (render . transition . map read . words) . lines)
"#;

fn product(fields: &[Vec<i128>]) -> Vec<Vec<i128>> {
    let mut rows = vec![vec![]];
    for field in fields {
        assert!(rows.len().checked_mul(field.len()).unwrap() <= MAX_TEST_TUPLES);
        rows = rows
            .iter()
            .flat_map(|prefix| {
                field.iter().map(move |value| {
                    let mut row = prefix.clone();
                    row.push(*value);
                    row
                })
            })
            .collect();
    }
    rows
}

fn tuples(program: &Program) -> Vec<Vec<i128>> {
    let fields = program
        .inputs()
        .iter()
        .map(|domain| {
            let (min, max) = domain.bounds();
            let width = max.checked_sub(min).and_then(|n| n.checked_add(1)).unwrap();
            assert!(width <= MAX_TEST_TUPLES as i128);
            (min..=max).collect()
        })
        .collect::<Vec<_>>();
    product(&fields)
}

fn expected(program: &Program, input: &[i128]) -> String {
    match program.evaluate(input) {
        Ok(values) => format!(
            "ok {}",
            values
                .iter()
                .map(i128::to_string)
                .collect::<Vec<_>>()
                .join(" ")
        ),
        Err(Error::Invalid("input-domain")) => "input-domain".into(),
        Err(Error::Invalid("output-domain")) => "output-domain".into(),
        Err(Error::Arithmetic) => {
            // At most one Step per node, charged BEFORE its attempted execution.
            // This bound cannot bind, even if the very last node refuses.
            let limits =
                v2_zero_limits().with_limit(V2Resource::Step, program.nodes().len() as u64);
            let (result, usage) = program.execute_v2(input, limits).into_parts();
            assert_eq!(result, Err(V2ExecutionFailure::Arithmetic));
            format!(
                "arithmetic {}",
                usage.used(V2Resource::Step).checked_sub(1).unwrap()
            )
        }
        other => panic!("unexpected canonical result: {other:?}"),
    }
}

fn compare(program: &Program, source: &str, inputs: &[Vec<i128>]) -> Vec<String> {
    let cases = inputs
        .iter()
        .map(|input| Case {
            input: input.clone(),
            output: vec![],
        })
        .collect::<Vec<_>>();
    let tool = std::env::var_os("GHC_BIN").map(std::path::PathBuf::from);
    let run = runner::run_haskell(source, &cases, tool.as_deref(), FIXTURE)
        .unwrap_or_else(|e| panic!("GHC run did not complete: {}: {}", e.code, e.message));
    let stdout = String::from_utf8(run.stdout).unwrap();
    assert!(stdout.ends_with('\n'), "unterminated output");
    let rows = stdout.lines().collect::<Vec<_>>();
    assert_eq!(rows.len(), inputs.len(), "incomplete or extra output");
    rows.into_iter()
        .zip(inputs)
        .enumerate()
        .filter_map(|(index, (actual, input))| {
            let expected = expected(program, input);
            (actual != expected)
                .then(|| format!("row {index}, input {input:?}: expected {expected}, got {actual}"))
        })
        .collect()
}

fn check(name: &str, program: &Program, inputs: &[Vec<i128>]) {
    let source = HaskellEmitter.emit(program).unwrap();
    let differences = compare(program, &source, inputs);
    assert!(differences.is_empty(), "{name}: {}", differences.join("\n"));
    println!("HASKELL {name}: {} tuples agree", inputs.len());
}

fn program(inputs: Vec<Domain>, outputs: Vec<Domain>, nodes: Vec<Op>, roots: Vec<u16>) -> Program {
    Program::try_new(inputs, outputs, nodes, roots).unwrap()
}

#[test]
#[ignore = "requires GHC; tools/check_haskell_adapter.py reports missing GHC as SKIP (exit 77)"]
fn haskell_differential_all_fixture_tuples() {
    let crate_dir = Path::new(env!("CARGO_MANIFEST_DIR"));
    let mut total = 0;
    for (directory, count) in [
        (crate_dir.join("tests/fixtures/i128-door-programs"), 16),
        (
            crate_dir.join("../zeno-fcis-program-search/tests/data/selectors"),
            8,
        ),
    ] {
        let mut paths = fs::read_dir(directory)
            .unwrap()
            .map(|e| e.unwrap().path())
            .filter(|p| p.extension().is_some_and(|e| e == "zcve"))
            .collect::<Vec<_>>();
        paths.sort();
        assert_eq!(
            paths.len(),
            count,
            "fixture coverage changed; review the corpus"
        );
        for path in paths {
            let p = import_program(&fs::read(&path).unwrap()).unwrap();
            let inputs = tuples(&p);
            total += inputs.len();
            check(path.file_name().unwrap().to_str().unwrap(), &p, &inputs);
        }
    }
    println!("HASKELL corpus total: {total} tuples across 24 programs");
}

#[test]
#[ignore = "requires GHC; tools/check_haskell_adapter.py reports missing GHC as SKIP (exit 77)"]
fn haskell_differential_i128_edges_and_refusals() {
    let binary = product(&[EDGES.to_vec(), EDGES.to_vec()]);
    for (name, op, output) in [
        ("add", Op::Add(0, 1), I128),
        ("sub", Op::Sub(0, 1), I128),
        ("mul", Op::Mul(0, 1), I128),
        ("div-floor", Op::DivFloor(0, 1), I128),
        ("div-ceil", Op::DivCeil(0, 1), I128),
        ("eq", Op::Eq(0, 1), Domain::Bool),
        ("lt", Op::Lt(0, 1), Domain::Bool),
    ] {
        let p = program(
            vec![I128; 2],
            vec![output],
            vec![Op::Input(0), Op::Input(1), op],
            vec![2],
        );
        check(name, &p, &binary);
    }
    let ternary = product(&[EDGES.to_vec(), EDGES.to_vec(), EDGES.to_vec()]);
    for (name, op) in [
        ("mul-div-floor", Op::MulDivFloor(0, 1, 2)),
        ("mul-div-ceil", Op::MulDivCeil(0, 1, 2)),
        ("signed-mul-div-floor", Op::SignedMulDivFloor(0, 1, 2)),
    ] {
        let p = program(
            vec![I128; 3],
            vec![I128],
            vec![Op::Input(0), Op::Input(1), Op::Input(2), op],
            vec![3],
        );
        check(name, &p, &ternary);
    }
    let mut products = vec![vec![0; 6], vec![i128::MAX; 6]];
    for at in 0..6 {
        for value in EDGES {
            let mut row = vec![i128::MAX; 6];
            row[at] = value;
            products.push(row);
        }
    }
    let mut nodes = (0..6).map(Op::Input).collect::<Vec<_>>();
    nodes.push(Op::ProductsGe([0, 1, 2], [3, 4, 5]));
    check(
        "products-ge",
        &program(vec![I128; 6], vec![Domain::Bool], nodes, vec![6]),
        &products,
    );

    let p = program(
        vec![Domain::Bool; 2],
        vec![Domain::Bool; 5],
        vec![
            Op::Input(0),
            Op::Input(1),
            Op::Bool(true),
            Op::And(0, 1),
            Op::Not(0),
            Op::Eq(0, 1),
            Op::Select(0, 1, 2),
            Op::Bool(false),
        ],
        vec![3, 4, 5, 6, 7],
    );
    check(
        "bool-and-input-admission",
        &p,
        &product(&[vec![-1, 0, 1, 2], vec![-1, 0, 1, 2]]),
    );
    check("input-arity", &p, &[vec![], vec![0], vec![0, 1, 0]]);
    let p = program(
        vec![I128],
        vec![Domain::Int { min: -1, max: 1 }],
        vec![Op::Input(0)],
        vec![0],
    );
    check("output-domain", &p, &product(&[EDGES.to_vec()]));
    let p = program(vec![], vec![I128], vec![Op::Int(i128::MIN)], vec![0]);
    check("zero-inputs", &p, &[vec![], vec![0]]);

    let p = lazy_select_program();
    check("eager-select", &p, &[vec![0], vec![1], vec![2]]);
    let p = ordered_failure_program();
    check("first-of-two-dead-refusals", &p, &[vec![]]);
    // An output-domain failure must not outrank a later dead arithmetic node.
    let p = program(
        vec![],
        vec![Domain::Int { min: 0, max: 0 }],
        vec![Op::Int(1), Op::Int(i128::MIN), Op::Sub(1, 0)],
        vec![0],
    );
    check("arithmetic-before-output-domain", &p, &[vec![]]);

    // Exercise all extended arities and the first node beyond profile 1's cap.
    let mut nodes = (0..64).map(Op::Input).collect::<Vec<_>>();
    nodes.resize(257, Op::Int(0));
    let p = Program::try_new_extended(vec![I128; 64], vec![I128; 64], nodes, (0..64).collect())
        .unwrap();
    check(
        "extended-profile",
        &p,
        &[vec![i128::MIN; 64], vec![i128::MAX; 64]],
    );
    assert!(HaskellEmitter.emit(&p).unwrap().contains(p.profile()));
}

fn lazy_select_program() -> Program {
    program(
        vec![Domain::Bool],
        vec![I128],
        vec![
            Op::Input(0),
            Op::Int(i128::MAX),
            Op::Int(1),
            Op::Add(1, 2),
            Op::Select(0, 3, 2),
        ],
        vec![4],
    )
}

fn ordered_failure_program() -> Program {
    program(
        vec![],
        vec![I128],
        vec![
            Op::Int(i128::MAX),
            Op::Int(1),
            Op::Int(0),
            Op::Add(0, 1),
            Op::DivFloor(1, 2),
        ],
        vec![1],
    )
}

fn replace_once(source: &str, from: &str, to: &str) -> String {
    assert_eq!(
        source.matches(from).count(),
        1,
        "control no longer hits production source"
    );
    source.replacen(from, to, 1)
}

fn killed(name: &str, p: &Program, mutant: &str, inputs: &[Vec<i128>], witness: &str) {
    // Compilation, exit, framing and missing tools panic separately. Only a
    // completed semantic mismatch counts as killing a planted fault.
    let differences = compare(p, mutant, inputs);
    assert!(!differences.is_empty(), "{name} survived");
    assert!(differences[0].contains(witness), "{}", differences[0]);
    println!(
        "CONTROL {name}: differential FAIL as required: {}",
        differences[0]
    );
}

#[test]
#[ignore = "requires GHC; tools/check_haskell_adapter.py reports missing GHC as SKIP (exit 77)"]
fn haskell_production_source_controls_are_killed() {
    let p = program(
        vec![I128],
        vec![I128],
        vec![Op::Input(0), Op::Int(0), Op::Add(0, 1)],
        vec![2],
    );
    let inputs = vec![vec![i128::MAX]];
    check("overflow-control-baseline", &p, &inputs);
    let mutant = replace_once(
        &HaskellEmitter.emit(&p).unwrap(),
        "i128Max = 170141183460469231731687303715884105727",
        "i128Max = 170141183460469231731687303715884105726",
    );
    killed(
        "wrong-overflow-bound",
        &p,
        &mutant,
        &inputs,
        "got arithmetic 2",
    );

    let p = lazy_select_program();
    let inputs = vec![vec![0], vec![1]];
    check("lazy-select-control-baseline", &p, &inputs);
    let mutant = replace_once(
        &HaskellEmitter.emit(&p).unwrap(),
        "  v3 <- checkedI128 3 (v1 + v2)",
        "  let v3 = checkedI128 3 (v1 + v2)",
    );
    let mutant = replace_once(
        &mutant,
        "  v4 <- strictValue (if v0 == 1 then v3 else v2)",
        "  v4 <- if v0 == 1 then v3 else strictValue v2",
    );
    killed(
        "lazy-select",
        &p,
        &mutant,
        &inputs,
        "expected arithmetic 3, got ok 1",
    );

    let p = ordered_failure_program();
    check("reordered-control-baseline", &p, &[vec![]]);
    let mutant = replace_once(
        &HaskellEmitter.emit(&p).unwrap(),
        "  v3 <- checkedI128 3 (v0 + v1)\n  v4 <- if v2 == 0 then Left (Arithmetic 4) else checkedI128 4 (v1 `div` v2)",
        "  v4 <- if v2 == 0 then Left (Arithmetic 4) else checkedI128 4 (v1 `div` v2)\n  v3 <- checkedI128 3 (v0 + v1)",
    );
    killed(
        "reordered-failure",
        &p,
        &mutant,
        &[vec![]],
        "expected arithmetic 3, got arithmetic 4",
    );
}
