//! Explicit preparation budgets preserve input meaning and fail closed.
use std::collections::BTreeMap;
use zeno_fcis_contract::internals::declarations::{Declarations, Leaf};
use zeno_fcis_contract::internals::expr::{self, Ast, Binary};
use zeno_fcis_contract::internals::quantity;

fn declarations() -> Declarations {
    Declarations::read(
        include_str!("../../../examples/guide-counter/project.zeno"),
        &BTreeMap::from([(108, Leaf::Bool)]),
    )
    .unwrap_or_else(|error| panic!("read fixture declarations: {error:?}"))
}

fn tree(count: usize) -> Ast {
    assert!(count > 0);
    if count == 1 {
        return Ast::Bool(true);
    }
    if count.is_multiple_of(2) {
        return Ast::Not(Box::new(tree(count - 1)));
    }
    let left = (count - 1) / 2;
    Ast::Binary(
        Binary::And,
        Box::new(tree(left)),
        Box::new(tree(count - 1 - left)),
    )
}

#[test]
fn explicit_visit_and_expansion_costs_cross_the_old_ceiling() {
    let d = declarations();
    let count = quantity::DEFAULT_MAX_VISITS + 1;
    let ast = tree(count);
    assert!(quantity::lower(&d, &ast).is_err());
    assert_eq!(
        quantity::lower_with_visit_limit(&d, &ast, false, count)
            .unwrap_or_else(|error| panic!("lower the fixture under the visit limit: {error:?}")),
        ast
    );
    assert!(expr::expand_with_limits(&ast, &BTreeMap::new(), true).is_err());
    assert_eq!(
        expr::expand_with_budget(&ast, &BTreeMap::new(), count)
            .unwrap_or_else(|error| panic!("expand the fixture under the visit limit: {error:?}")),
        ast
    );
    assert!(quantity::lower_with_visit_limit(&d, &ast, false, 0).is_err());
    assert!(quantity::assignment_with_visit_limit(&d, &ast, 110, 0).is_err());
    assert!(quantity::condition_with_visit_limit(&d, &ast, 0).is_err());
    assert!(expr::expand_with_budget(&ast, &BTreeMap::new(), 0).is_err());
    assert!(expr::parse_for_project_with_expansion_limit("", "true", 0).is_err());
}

#[test]
#[ignore = "scale measurement; run through the shared heavy lock"]
fn measure_preparation_nodes() {
    let count: usize = std::env::var("CAPS_SWEEP_COUNT")
        .unwrap_or_else(|error| panic!("caller count: {error:?}"))
        .parse()
        .unwrap_or_else(|error| panic!("positive count: {error:?}"));
    let d = declarations();
    let ast = tree(count);
    let began = std::time::Instant::now();
    let lowered = quantity::lower_with_visit_limit(&d, &ast, false, count)
        .unwrap_or_else(|error| panic!("lower the fixture under the visit limit: {error:?}"));
    assert_eq!(lowered, ast);
    let quantity_seconds = began.elapsed().as_secs_f64();
    drop(lowered);
    let began = std::time::Instant::now();
    let expanded = expr::expand_with_budget(&ast, &BTreeMap::new(), count)
        .unwrap_or_else(|error| panic!("expand the fixture under the visit limit: {error:?}"));
    assert_eq!(expanded, ast);
    println!(
        "CAPS_MEASURE {{\"case\":\"preparation\",\"nodes\":{count},\"quantity_seconds\":{quantity_seconds},\"expansion_seconds\":{}}}",
        began.elapsed().as_secs_f64()
    );
}
