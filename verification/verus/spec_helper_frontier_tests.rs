use crate::helper_frontier::{self, Error, ErrorKind, Frontier};
use crate::syntax_certificate::{self, ANY, Decision, Node, Production, Symbol};
use alloc::vec;
use alloc::vec::Vec;

#[derive(Clone)]
enum Tree {
    Token(u32),
    Rule(&'static str, Vec<Tree>),
}

#[derive(Clone)]
struct Case {
    names: Vec<&'static str>,
    tags: Vec<u32>,
    productions: Vec<Production>,
    rhs: Vec<Symbol>,
    decisions: Vec<Decision>,
    nodes: Vec<Node>,
    edges: Vec<usize>,
    root: usize,
}

impl Case {
    fn new(tree: Tree) -> Self {
        let mut case = Self {
            names: Vec::new(),
            tags: Vec::new(),
            productions: Vec::new(),
            rhs: Vec::new(),
            decisions: Vec::new(),
            nodes: Vec::new(),
            edges: Vec::new(),
            root: 0,
        };
        case.root = case.append(tree);
        case
    }

    fn append(&mut self, tree: Tree) -> usize {
        let first_node = self.nodes.len();
        let start = self.tags.len();
        let (symbol, production, children) = match tree {
            Tree::Token(tag) => {
                self.tags.push(tag);
                (Symbol { terminal: true, tag }, 0, Vec::new())
            }
            Tree::Rule(name, children) => {
                let tag = self.names.len() as u32;
                self.names.push(name);
                let mut roots = Vec::new();
                for child in children {
                    roots.push(self.append(child));
                }
                let production = self.productions.len();
                let rhs_start = self.rhs.len();
                for &child in &roots {
                    self.rhs.push(self.nodes[child].symbol);
                }
                self.productions.push(Production { lhs: tag, rhs_start, rhs_len: roots.len() });
                self.decisions.push(Decision { lhs: tag, first: ANY, second: ANY, production });
                (Symbol { terminal: false, tag }, production, roots)
            }
        };
        let children_start = self.edges.len();
        self.edges.extend(children.iter().copied());
        self.nodes.push(Node {
            symbol,
            production,
            children_start,
            children_len: children.len(),
            start,
            end: self.tags.len(),
            first_node,
        });
        self.nodes.len() - 1
    }

    fn certified(&self) -> bool {
        syntax_certificate::check_derivation(
            &self.tags,
            &self.productions,
            &self.rhs,
            &self.nodes,
            &self.edges,
            &self.decisions,
            u32::MAX,
            self.nodes[self.root].symbol.tag,
            self.nodes.len(),
        )
    }

    fn raw(&self, node: usize) -> &[usize] {
        let record = self.nodes[node];
        &self.edges[record.children_start..record.children_start + record.children_len]
    }

    // Independent recursive specification: no pending stack, production helper
    // classifier, production expansion function or proof model is imported.
    fn reference(&self, node: usize) -> Vec<usize> {
        fn expand(case: &Case, child: usize, output: &mut Vec<usize>) {
            let n = case.nodes[child];
            if !n.symbol.terminal && case.names[n.symbol.tag as usize].starts_with('_') {
                for &next in case.raw(child) {
                    expand(case, next, output);
                }
            } else {
                output.push(child);
            }
        }
        let mut result = Vec::new();
        for &child in self.raw(node) {
            expand(self, child, &mut result);
        }
        result
    }

    /// The production walk, with stale caller buffers that must not leak in.
    fn walk(&self, node: usize) -> Result<(Vec<usize>, Option<usize>), Error> {
        let mut output = vec![usize::MAX];
        let mut pending = vec![usize::MAX];
        match helper_frontier::helper_frontier(
            &self.nodes,
            &self.edges,
            &self.names,
            node,
            &mut output,
            &mut pending,
        )? {
            Frontier::Direct(direct) => {
                let record = self.nodes[node];
                let own = &self.edges[record.children_start..record.children_start + record.children_len];
                assert!(core::ptr::eq(direct, own), "the direct case borrows the node's own slice");
                assert_eq!(output, vec![usize::MAX], "the direct case leaves output alone");
                assert_eq!(pending, vec![usize::MAX], "the direct case leaves pending alone");
                Ok((direct.to_vec(), None))
            }
            Frontier::Flattened { visits } => {
                assert!(visits <= self.nodes.len());
                Ok((output, Some(visits)))
            }
        }
    }

    fn check_node(&self, node: usize) {
        let (result, visits) = self.walk(node).expect("certified frontier");
        assert_eq!(result, self.reference(node));
        if let Some(visits) = visits {
            assert!(visits <= node - self.nodes[node].first_node);
        }
        let mut cursor = self.nodes[node].start;
        let mut previous = None;
        for &child in &result {
            assert_eq!(self.nodes[child].start, cursor);
            cursor = self.nodes[child].end;
            if let Some(previous) = previous {
                assert!(previous < child);
            }
            previous = Some(child);
            let n = self.nodes[child];
            assert!(n.symbol.terminal || !self.names[n.symbol.tag as usize].starts_with('_'));
        }
        assert_eq!(cursor, self.nodes[node].end);
    }

    fn check_root(&self) {
        assert!(self.certified());
        self.check_node(self.root);
    }
}

fn rule(name: &'static str, children: Vec<Tree>) -> Tree {
    Tree::Rule(name, children)
}

#[test]
fn reviewer_full_budget_is_available_on_acyclic_shared_child() {
    let mut case = Case::new(rule("Root", vec![rule("_Helper", vec![Tree::Token(3)])]));
    // The helper and the terminal's two occurrences use the entire node budget.
    case.edges.push(0);
    case.nodes[case.root].children_len += 1;
    assert!(!case.certified());
    assert_eq!(old_lowerer_parts(&case, case.root), Ok(vec![0, 0]));
    assert_eq!(case.walk(case.root), Ok((vec![0, 0], Some(case.nodes.len()))));
}

/// The budget counts popped occurrences, not distinct nodes, so repeated edges
/// can exceed it on an acyclic graph whose recursive frontier exists.
#[test]
fn reviewer_repeated_helper_edge_exceeds_budget_without_cycle() {
    let mut case = Case::new(rule("Root", vec![rule("_Helper", vec![Tree::Token(3)])]));
    // The root lists the helper twice.
    let helper = case.raw(case.root)[0];
    let token = case.raw(helper)[0];
    case.edges.push(helper);
    case.nodes[case.root].children_len += 1;
    assert!(!case.certified());
    for node in 0..case.nodes.len() {
        assert!(case.raw(node).iter().all(|&child| child < node), "every edge points to a lower node: acyclic");
    }
    assert_eq!(case.reference(case.root), vec![token, token]);
    // Entries the walk pops: each child occurrence, and below it each helper's own.
    fn popped(case: &Case, node: usize) -> usize {
        case.raw(node)
            .iter()
            .map(|&child| {
                let n = case.nodes[child];
                let helper = !n.symbol.terminal && case.names[n.symbol.tag as usize].starts_with('_');
                1 + if helper { popped(case, child) } else { 0 }
            })
            .sum()
    }
    assert!(popped(&case, case.root) > case.nodes.len(), "two helpers and two terminals against three nodes");
    assert_eq!(old_lowerer_parts(&case, case.root), Err((case.root, "cyclic derivation scaffolding")));
    let error = case.walk(case.root).unwrap_err();
    assert_eq!(error.kind, ErrorKind::CyclicScaffolding);
    assert_eq!(error.node, case.root);
}

#[test]
fn reviewer_direct_preserves_pending_sentinel() {
    let case = Case::new(rule("Root", vec![Tree::Token(3)]));
    assert!(case.certified());
    let mut output = vec![usize::MAX];
    let mut pending = vec![usize::MAX];
    assert!(matches!(
        helper_frontier::helper_frontier(
            &case.nodes, &case.edges, &case.names, case.root, &mut output, &mut pending,
        ),
        Ok(Frontier::Direct(_))
    ));
    assert_eq!(pending, vec![usize::MAX]);
}

type Refusal = (usize, &'static str);

/// The pre-2.8 `Lowerer::parts` loop, kept as an executable reference for the
/// refactor: the same name and child-range refusals in the same order.
fn old_lowerer_parts(case: &Case, node: usize) -> Result<Vec<usize>, Refusal> {
    let name = |at: usize| -> Result<&'static str, Refusal> {
        let n = case.nodes.get(at).ok_or((at, "missing derivation node"))?;
        if n.symbol.terminal {
            Ok("")
        } else {
            case.names
                .get(n.symbol.tag as usize)
                .copied()
                .ok_or((at, "unknown grammar rule"))
        }
    };
    let raw_children = |at: usize| -> Result<&[usize], Refusal> {
        let n = case.nodes.get(at).ok_or((at, "missing derivation node"))?;
        let end = n
            .children_start
            .checked_add(n.children_len)
            .ok_or((at, "invalid child range"))?;
        case.edges
            .get(n.children_start..end)
            .ok_or((at, "invalid child range"))
    };
    let children = raw_children(node)?;
    let mut has_scaffolding = false;
    for &child in children {
        has_scaffolding |= name(child)?.starts_with('_');
    }
    if !has_scaffolding {
        return Ok(children.to_vec());
    }
    let mut pending: Vec<usize> = children.iter().rev().copied().collect();
    let mut parts = Vec::new();
    let mut visited = 0usize;
    while let Some(child) = pending.pop() {
        visited += 1;
        if visited > case.nodes.len() {
            return Err((node, "cyclic derivation scaffolding"));
        }
        if name(child)?.starts_with('_') {
            pending.extend(raw_children(child)?.iter().rev().copied());
        } else {
            parts.push(child);
        }
    }
    Ok(parts)
}

/// The pre-2.8 resource-preflight loop. It indexes without checks and has no
/// cycle guard, so it is only run on certified trees.
fn old_resource_parts(case: &Case, node: usize) -> Vec<usize> {
    let mut output = Vec::new();
    let mut pending = Vec::new();
    let node = &case.nodes[node];
    pending.extend(
        case.edges[node.children_start..node.children_start + node.children_len]
            .iter()
            .rev()
            .copied(),
    );
    while let Some(child) = pending.pop() {
        let record = &case.nodes[child];
        let name = if record.symbol.terminal {
            ""
        } else {
            case.names.get(record.symbol.tag as usize).copied().unwrap_or("")
        };
        if name.starts_with('_') {
            pending.extend(
                case.edges[record.children_start..record.children_start + record.children_len]
                    .iter()
                    .rev()
                    .copied(),
            );
        } else {
            output.push(child);
        }
    }
    output
}

fn new_lowerer_view(case: &Case, node: usize) -> Result<Vec<usize>, Refusal> {
    case.walk(node)
        .map(|(parts, _)| parts)
        .map_err(|error| (error.node, error.message()))
}

/// Certified trees: every width up to 4 and nesting depth up to 3 of
/// alternating helper and named wrappers, with an empty helper on odd widths.
fn census() -> Vec<Case> {
    let mut cases = Vec::new();
    for width in 0..=4u32 {
        for depth in 0..=3usize {
            let mut children = Vec::new();
            for tag in 0..width {
                let mut tree = Tree::Token(tag);
                for level in 0..depth {
                    let name = match (level + tag as usize) % 3 {
                        0 => "_Scaffold",
                        1 => "Named",
                        _ => "_Other",
                    };
                    tree = rule(name, vec![tree]);
                }
                children.push(tree);
            }
            if width % 2 == 1 {
                children.push(rule("_Empty", vec![]));
            }
            cases.push(Case::new(rule("Root", children)));
        }
    }
    cases
}

#[test]
fn certified_epsilon_borrows_original_empty_slice() {
    let case = Case::new(rule("Root", vec![]));
    assert!(case.certified());
    assert_eq!(case.walk(case.root).unwrap().1, None);
    case.check_root();
}

#[test]
fn direct_terminals_borrow_the_exact_source_slice() {
    let case = Case::new(rule("Root", vec![Tree::Token(7), Tree::Token(9)]));
    let (parts, visits) = case.walk(case.root).unwrap();
    assert_eq!(visits, None);
    assert_eq!(parts.len(), 2);
    case.check_root();
}

#[test]
fn named_subtree_remains_opaque() {
    let case = Case::new(rule(
        "Root",
        vec![rule("Identifier", vec![Tree::Token(1), Tree::Token(2)]), Tree::Token(3)],
    ));
    case.check_root();
    assert_eq!(case.reference(case.root).len(), 2);
    assert_eq!(case.nodes[case.reference(case.root)[0]].children_len, 2);
}

#[test]
fn nested_helpers_preserve_order_and_epsilon() {
    let case = Case::new(rule(
        "Root",
        vec![
            rule("_Ids", vec![Tree::Token(1), rule("Identifier", vec![Tree::Token(2)])]),
            rule("_Arguments", vec![]),
            rule("_Generated", vec![rule("_Nested", vec![Tree::Token(3)]), Tree::Token(4)]),
        ],
    ));
    case.check_root();
    let (parts, visits) = case.walk(case.root).unwrap();
    assert_eq!(parts.len(), 4);
    // Three direct helpers, one nested helper and four kept nodes.
    assert_eq!(visits, Some(8));
}

/// The only helper with more than two children: its descendants must be popped
/// in source order, so a push order that depends on the child count is caught.
#[test]
fn helper_with_three_children_keeps_source_order() {
    let case = Case::new(rule(
        "Root",
        vec![rule(
            "_Three",
            vec![Tree::Token(1), rule("Named", vec![Tree::Token(2)]), Tree::Token(3)],
        )],
    ));
    case.check_root();
    let helper = case.raw(case.root)[0];
    assert_eq!(case.raw(helper).len(), 3);
    let (parts, visits) = case.walk(case.root).unwrap();
    assert_eq!(parts, case.raw(helper).to_vec());
    // One helper and its three kept children.
    assert_eq!(visits, Some(4));
}

#[test]
fn nonhelper_epsilon_nodes_are_retained() {
    let case = Case::new(rule(
        "Root",
        vec![rule("_Empty", vec![]), rule("NamedEmpty", vec![]), Tree::Token(1)],
    ));
    case.check_root();
    let expected = case.reference(case.root);
    assert_eq!(expected.len(), 2);
    assert_eq!(case.nodes[expected[0]].start, case.nodes[expected[0]].end);
}

#[test]
fn unicode_rule_names_use_the_same_exact_underscore_prefix() {
    // U+FF3F FULLWIDTH LOW LINE is not '_' and must not count as a helper.
    let case = Case::new(rule(
        "Root",
        vec![
            rule("Ω", vec![Tree::Token(1)]),
            rule("_雪", vec![Tree::Token(2)]),
            rule("\u{ff3f}x", vec![Tree::Token(3)]),
        ],
    ));
    case.check_root();
    assert_eq!(case.reference(case.root).len(), 3);
}

#[test]
fn terminal_tags_do_not_index_the_rule_name_table() {
    let case = Case::new(rule("Root", vec![Tree::Token(u32::MAX)]));
    case.check_root();
}

#[test]
fn missing_root_refuses() {
    let case = Case::new(rule("Root", vec![]));
    let error = case.walk(1).unwrap_err();
    assert_eq!(error.kind, ErrorKind::MissingNode);
    assert_eq!(error.node, 1);
}

#[test]
fn invalid_child_range_refuses_before_classification() {
    let mut case = Case::new(rule("Root", vec![]));
    case.nodes[case.root].children_start = usize::MAX;
    let error = case.walk(case.root).unwrap_err();
    assert_eq!(error.kind, ErrorKind::InvalidChildRange);
}

#[test]
fn unknown_nonterminal_name_refuses_at_that_child() {
    let mut case = Case::new(rule("Root", vec![rule("Named", vec![])]));
    let child = case.raw(case.root)[0];
    case.nodes[child].symbol.tag = 100;
    let error = case.walk(case.root).unwrap_err();
    assert_eq!(error.kind, ErrorKind::UnknownRule);
    assert_eq!(error.node, child);
}

#[test]
fn malformed_helper_cycle_still_hits_the_guard() {
    let mut case = Case::new(rule("Root", vec![rule("_Loop", vec![])]));
    let child = case.raw(case.root)[0];
    case.nodes[child].children_start = case.edges.len();
    case.nodes[child].children_len = 1;
    case.edges.push(child);
    assert!(!case.certified());
    let error = case.walk(case.root).unwrap_err();
    assert_eq!(error.kind, ErrorKind::CyclicScaffolding);
    assert_eq!(error.node, case.root);
}

#[test]
fn grammar_name_bound_checker_has_a_negative_control() {
    const GOOD: &[Production] = &[Production { lhs: 0, rhs_start: 0, rhs_len: 0 }];
    const BAD: &[Production] = &[Production { lhs: 1, rhs_start: 0, rhs_len: 0 }];
    const ACCEPTED: bool = helper_frontier::grammar_names_fit(GOOD, 1);
    const REFUSED: bool = helper_frontier::grammar_names_fit(BAD, 1);
    assert!(ACCEPTED);
    assert!(!REFUSED);
}

#[test]
fn independent_small_tree_census_checks_every_nonterminal_frontier() {
    for case in census() {
        case.check_root();
        for node in 0..case.nodes.len() {
            if !case.nodes[node].symbol.terminal {
                case.check_node(node);
            }
        }
    }
}

#[test]
fn shared_walk_matches_both_old_loops_on_every_certified_census_node() {
    for case in census() {
        assert!(case.certified());
        for node in 0..case.nodes.len() {
            if case.nodes[node].symbol.terminal {
                continue;
            }
            let new = case.walk(node).unwrap().0;
            assert_eq!(Ok(new.clone()), old_lowerer_parts(&case, node));
            assert_eq!(new, old_resource_parts(&case, node));
        }
    }
}

#[test]
fn shared_walk_matches_old_lowerer_refusals_on_malformed_trees() {
    let mut checked = 0;
    for base in census() {
        for victim in 0..base.nodes.len() {
            let mut variants = Vec::new();
            let mut unknown = base.clone();
            unknown.nodes[victim].symbol.tag = u32::MAX;
            variants.push(unknown);
            let mut range = base.clone();
            range.nodes[victim].children_len = base.edges.len() + 1;
            variants.push(range);
            if let Some(&first) = base.raw(victim).first() {
                let at = base.nodes[victim].children_start;
                let mut dangling = base.clone();
                dangling.edges[at] = base.nodes.len() + first;
                variants.push(dangling);
                let mut cycle = base.clone();
                cycle.edges[at] = victim;
                variants.push(cycle);
            }
            for case in variants {
                for node in 0..=case.nodes.len() {
                    assert_eq!(new_lowerer_view(&case, node), old_lowerer_parts(&case, node));
                    checked += 1;
                }
            }
        }
    }
    assert!(checked > 0);
}

#[test]
fn premise_counterexample_terminal_node_has_no_covering_frontier() {
    // Dropping the nonterminal premise: a terminal covers one token, but its
    // frontier is empty, so the coverage conclusion fails without it.
    let case = Case::new(rule("Root", vec![Tree::Token(5)]));
    assert!(case.certified());
    let terminal = case.raw(case.root)[0];
    assert!(case.nodes[terminal].symbol.terminal);
    let (parts, visits) = case.walk(terminal).unwrap();
    assert!(parts.is_empty() && visits.is_none());
    assert_ne!(case.nodes[terminal].start, case.nodes[terminal].end);
}

#[test]
fn premise_counterexample_grammar_names_must_cover_every_rule() {
    // Dropping the grammar-name premise on an otherwise certified tree: the
    // child's rule has no name, and the walk refuses instead of returning.
    let mut case = Case::new(rule("Root", vec![rule("_Helper", vec![Tree::Token(1)])]));
    assert!(case.certified());
    case.names.truncate(1);
    let error = case.walk(case.root).unwrap_err();
    assert_eq!(error.kind, ErrorKind::UnknownRule);
}
