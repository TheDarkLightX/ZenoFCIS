//! The one helper-node flattening shared by `Lowerer::parts` and the resource
//! preflight's `parts`.
//!
//! Generated EBNF helper rules are named with a leading `_`. A node's helper
//! frontier keeps each non-helper child and replaces each helper child by that
//! child's own frontier, in source order. Named syntax constructs and terminals
//! stay opaque. The walk is checked by Verus in the `helper-frontier` kernel of
//! `verification/verus/spec_parser_profile.json`; the ghost specification is in
//! `helper_frontier_model.rs`.

use crate::syntax_certificate::{Node, Production};
use alloc::vec::Vec;

#[cfg(verus_keep_ghost)]
use vstd::{prelude::*, string::StringSliceAdditionalSpecFns};

/// Why a walk refused. No certified derivation reaches any of these.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ErrorKind {
    MissingNode,
    InvalidChildRange,
    UnknownRule,
    CyclicScaffolding,
}

/// A refusal at one derivation node.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Error {
    pub(crate) node: usize,
    pub(crate) kind: ErrorKind,
}

impl Error {
    pub(crate) fn message(self) -> &'static str {
        match self.kind {
            ErrorKind::MissingNode => "missing derivation node",
            ErrorKind::InvalidChildRange => "invalid child range",
            ErrorKind::UnknownRule => "unknown grammar rule",
            ErrorKind::CyclicScaffolding => "cyclic derivation scaffolding",
        }
    }
}

/// Where a successful walk left the frontier.
#[cfg_attr(verus_keep_ghost, verus_verify)]
#[derive(Debug)]
pub(crate) enum Frontier<'a> {
    /// No direct child is a helper. The frontier is the node's own child slice;
    /// nothing was written to the caller's buffers.
    Direct(&'a [usize]),
    /// The frontier is in the caller's `output` buffer, after `visits` popped
    /// pending entries. Runtime callers ignore the count; the proved contract
    /// and the kernel's native tests read it.
    #[allow(dead_code)]
    Flattened { visits: usize },
}

/// A compile-time grammar check, never an all-node preparation pass.
#[cfg_attr(verus_keep_ghost, verus_spec(result =>
    ensures result == model::grammar_named(productions@, name_count as int),
))]
pub(crate) const fn grammar_names_fit(productions: &[Production], name_count: usize) -> bool {
    let mut index = 0usize;
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant index <= productions.len(),
            forall|j: int| 0 <= j < index ==> productions@[j].lhs < name_count,
        decreases productions.len() - index,
    ))]
    while index < productions.len() {
        if productions[index].lhs as usize >= name_count {
            return false;
        }
        index += 1;
    }
    true
}

#[cfg_attr(verus_keep_ghost, verus_spec(result =>
    ensures match result {
        Ok(found) => model::name_available(nodes@, names@, node as int)
            && found == model::helper(nodes@, names@, node as int),
        Err(error) => !model::name_available(nodes@, names@, node as int) && error.node == node
            && (error.kind == ErrorKind::MissingNode || error.kind == ErrorKind::UnknownRule),
    },
))]
fn is_helper(nodes: &[Node], names: &[&str], node: usize) -> Result<bool, Error> {
    let Some(record) = nodes.get(node) else {
        return Err(Error {
            node,
            kind: ErrorKind::MissingNode,
        });
    };
    if record.symbol.terminal {
        return Ok(false);
    }
    let Some(name) = names.get(record.symbol.tag as usize) else {
        return Err(Error {
            node,
            kind: ErrorKind::UnknownRule,
        });
    };
    let bytes = name.as_bytes();
    Ok(!bytes.is_empty() && bytes[0] == b'_')
}

#[cfg_attr(verus_keep_ghost, verus_spec(result =>
    ensures match result {
        Ok(found) => model::child_range(nodes@, children@, node as int)
            && found@ == model::direct(nodes@, children@, node as int),
        Err(error) => !model::child_range(nodes@, children@, node as int) && error.node == node
            && (error.kind == ErrorKind::MissingNode || error.kind == ErrorKind::InvalidChildRange),
    },
))]
fn raw_children<'a>(
    nodes: &[Node],
    children: &'a [usize],
    node: usize,
) -> Result<&'a [usize], Error> {
    let Some(record) = nodes.get(node) else {
        return Err(Error {
            node,
            kind: ErrorKind::MissingNode,
        });
    };
    if record.children_start > children.len()
        || record.children_len > children.len() - record.children_start
    {
        return Err(Error {
            node,
            kind: ErrorKind::InvalidChildRange,
        });
    }
    Ok(&children[record.children_start..record.children_start + record.children_len])
}

/// Computes the helper frontier of `node`. Refusal order: the node's child
/// range, then every direct child's name, then the walk. The walk visits at
/// most `nodes.len()` popped entries; popping one more refuses as cyclic
/// scaffolding.
///
/// Proved for every input: termination; `Flattened` reports at most
/// `nodes.len()` visits; `Direct` is the node's own child slice with no helper.
/// Refusal is impossible when the direct scan and, if needed, the expansion
/// can finish within their checks and the walk's visit budget.
/// Proved when the forest premise holds (a complete derivation implies it, see
/// `model::complete_to_forest`) and `node` is an in-range nonterminal: no
/// refusal, the result is exactly `model::frontier`, and the walk visits at
/// most `node - first_node < nodes.len()` entries.
#[cfg_attr(verus_keep_ghost, verus_spec(result =>
    ensures
        match result {
            Ok(Frontier::Direct(direct)) => model::child_range(nodes@, children@, node as int)
                && direct@ == model::direct(nodes@, children@, node as int)
                && !model::has_helper(nodes@, names@, direct@),
            Ok(Frontier::Flattened { visits }) => visits <= nodes.len()
                && model::has_helper(nodes@, names@, model::direct(nodes@, children@, node as int)),
            Err(error) => !model::frontier_fits(nodes@, children@, names@, node as int)
                && (error.kind == ErrorKind::CyclicScaffolding ==> error.node == node),
        },
        model::certified_root(nodes@, children@, names@, node as int) ==> match result {
            Ok(Frontier::Direct(direct)) =>
                direct@ == model::frontier(nodes@, children@, names@, node as int),
            Ok(Frontier::Flattened { visits }) =>
                final(output)@ == model::frontier(nodes@, children@, names@, node as int)
                && visits as int <= node as int - nodes@[node as int].first_node as int,
            Err(_) => false,
        },
        model::certified_root(nodes@, children@, names@, node as int) ==>
            model::covers(nodes@, model::frontier(nodes@, children@, names@, node as int),
                nodes@[node as int].start as int, nodes@[node as int].end as int)
            && model::opaque_frontier(nodes@, names@,
                model::frontier(nodes@, children@, names@, node as int)),
))]
pub(crate) fn helper_frontier<'a>(
    nodes: &[Node],
    children: &'a [usize],
    names: &[&str],
    node: usize,
    output: &mut Vec<usize>,
    pending: &mut Vec<usize>,
) -> Result<Frontier<'a>, Error> {
    #[cfg(verus_keep_ghost)]
    proof_decl! {
        let ghost certified = model::certified_root(nodes@, children@, names@, node as int);
        let ghost fits = model::frontier_fits(nodes@, children@, names@, node as int);
    }
    #[cfg(verus_keep_ghost)]
    proof! {
        if certified {
            model::forest_node(nodes@, children@, names@, node as int);
            model::frontier_properties(nodes@, children@, names@, node as int);
        }
    }
    let direct = raw_children(nodes, children, node)?;
    let mut has_scaffolding = false;
    let mut index = 0usize;
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant
            certified == model::certified_root(nodes@, children@, names@, node as int),
            fits == model::frontier_fits(nodes@, children@, names@, node as int),
            index <= direct.len(),
            model::child_range(nodes@, children@, node as int),
            direct@ == model::direct(nodes@, children@, node as int),
            certified ==> model::valid_indices(nodes@, direct@),
            has_scaffolding == model::has_helper(nodes@, names@, direct@.subrange(0, index as int)),
        decreases direct.len() - index,
    ))]
    while index < direct.len() {
        // Evaluate every direct name, preserving the former refusal order.
        #[cfg(verus_keep_ghost)]
        proof! {
            if fits {
                assert(model::name_available(nodes@, names@, direct@[index as int] as int));
            }
            if certified {
                model::forest_node(nodes@, children@, names@, direct@[index as int] as int);
            }
        }
        let found = is_helper(nodes, names, direct[index])?;
        #[cfg(verus_keep_ghost)]
        proof! {
            model::helper_push(nodes@, names@, direct@.subrange(0, index as int), direct@[index as int]);
            assert(direct@.subrange(0, index as int).push(direct@[index as int])
                =~= direct@.subrange(0, index as int + 1));
        }
        has_scaffolding = has_scaffolding || found;
        index += 1;
    }
    #[cfg(verus_keep_ghost)]
    proof! {
        assert(index == direct.len());
        assert(direct@.subrange(0, index as int) =~= direct@);
    }
    if !has_scaffolding {
        #[cfg(verus_keep_ghost)]
        proof! {
            assert(!model::has_helper(nodes@, names@, direct@));
            if certified {
                model::no_helpers_expand(nodes@, children@, names@, direct@);
            }
        }
        return Ok(Frontier::Direct(direct));
    }

    output.clear();
    pending.clear();
    extend_reversed(pending, direct);
    let mut visited = 0usize;
    #[cfg(verus_keep_ghost)]
    proof! {
        assert(Seq::<usize>::empty() + model::reverse(direct@) =~= model::reverse(direct@));
        assert(pending@ == model::reverse(direct@));
        if certified {
            model::forest_node(nodes@, children@, names@, node as int);
            model::children_mass(nodes@, children@, node as int);
            model::sequence_algebra(nodes@, children@, names@, direct@, Seq::empty());
            assert(model::valid_indices(nodes@, pending@));
            assert(output@ + model::expanded(nodes@, children@, names@, model::reverse(pending@))
                =~= model::frontier(nodes@, children@, names@, node as int));
        }
    }
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant
            certified == model::certified_root(nodes@, children@, names@, node as int),
            fits == model::frontier_fits(nodes@, children@, names@, node as int),
            fits ==> model::walk_fits(nodes@, children@, names@, pending@,
                (nodes.len() - visited) as nat),
            visited <= nodes.len(),
            model::has_helper(nodes@, names@, model::direct(nodes@, children@, node as int)),
            certified ==> model::valid_indices(nodes@, pending@),
            certified ==> output@ + model::expanded(nodes@, children@, names@, model::reverse(pending@))
                == model::frontier(nodes@, children@, names@, node as int),
            certified ==> visited as int + model::mass(nodes@, pending@)
                <= node as int - nodes@[node as int].first_node as int,
        decreases nodes.len() - visited,
    ))]
    while !pending.is_empty() {
        #[cfg(verus_keep_ghost)]
        proof_decl! { let ghost before = pending@; let ghost output_before = output@; }
        let child = match pending.pop() {
            Some(child) => child,
            None => {
                return Err(Error {
                    node,
                    kind: ErrorKind::CyclicScaffolding,
                });
            }
        };
        #[cfg(verus_keep_ghost)]
        proof! {
            assert(child == before.last());
            assert(pending@ == before.drop_last());
            if fits {
                reveal(model::walk_fits);
                assert(visited < nodes.len());
                assert(model::name_available(nodes@, names@, child as int));
                if model::helper(nodes@, names@, child as int) {
                    assert(model::child_range(nodes@, children@, child as int));
                }
            }
            if certified {
                model::pop_algebra(nodes@, children@, names@, before);
                model::forest_node(nodes@, children@, names@, child as int);
            }
        }
        // A certified walk never reaches this guard (see the invariant).
        if visited == nodes.len() {
            return Err(Error {
                node,
                kind: ErrorKind::CyclicScaffolding,
            });
        }
        visited += 1;
        if is_helper(nodes, names, child)? {
            let descendants = raw_children(nodes, children, child)?;
            #[cfg(verus_keep_ghost)]
            proof_decl! { let ghost remainder = pending@; }
            extend_reversed(pending, descendants);
            #[cfg(verus_keep_ghost)]
            proof! {
                if certified {
                    model::descend_step(nodes@, children@, names@, before, child as int,
                        descendants@, pending@);
                }
            }
        } else {
            output.push(child);
            #[cfg(verus_keep_ghost)]
            proof! {
                if certified {
                    model::keep_step(nodes@, children@, names@, before, child as int);
                    assert(output@ =~= output_before + seq![child]);
                }
            }
        }
        #[cfg(verus_keep_ghost)]
        proof! {
            if certified {
                assert(output@ + model::expanded(nodes@, children@, names@, model::reverse(pending@))
                    =~= output_before + model::expanded(nodes@, children@, names@, model::reverse(before)));
            }
        }
    }
    #[cfg(verus_keep_ghost)]
    proof! {
        if certified {
            assert(model::reverse(pending@) =~= Seq::<usize>::empty());
            assert(output@ =~= model::frontier(nodes@, children@, names@, node as int));
        }
    }
    Ok(Frontier::Flattened { visits: visited })
}

/// Pushes `items` in reverse, so that popping `pending` yields them in source
/// order: the old `pending.extend(items.iter().rev().copied())`.
#[cfg_attr(verus_keep_ghost, verus_spec(
    ensures final(pending)@ == old(pending)@ + model::reverse(items@),
))]
fn extend_reversed(pending: &mut Vec<usize>, items: &[usize]) {
    let mut cursor = items.len();
    #[cfg_attr(verus_keep_ghost, verus_spec(
        invariant
            cursor <= items.len(),
            pending@ == old(pending)@ + model::reverse(items@.subrange(cursor as int, items.len() as int)),
        decreases cursor,
    ))]
    while cursor > 0 {
        cursor -= 1;
        pending.push(items[cursor]);
        #[cfg(verus_keep_ghost)]
        proof! {
            assert(pending@ =~= old(pending)@
                + model::reverse(items@.subrange(cursor as int, items.len() as int)));
        }
    }
    #[cfg(verus_keep_ghost)]
    proof! {
        assert(items@.subrange(0, items.len() as int) =~= items@);
    }
}

#[cfg(verus_keep_ghost)]
#[path = "helper_frontier_model.rs"]
pub(crate) mod model;
