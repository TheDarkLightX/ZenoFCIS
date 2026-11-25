//! Ghost-only certificate projection and ordered frontier mathematics.
//! The executable is in the adjacent production module, not duplicated here.
//! Recovered from the 2.7 local frontier harness (model SHA-256
//! 603f5a07b74d4c92f48401c12268868b916615e71985b562361d7278124a239f); this
//! copy replaces that model's `Cow` views with the certified-root predicate.
use super::*;
use crate::syntax_certificate::model as certificate;
use crate::syntax_certificate::{Decision, Symbol};
use vstd::{prelude::*, string::StringSliceAdditionalSpecFns};

verus! {

pub open spec fn grammar_named(productions: Seq<Production>, count: int) -> bool {
    forall|i: int| #![trigger productions[i]] 0 <= i < productions.len() ==> productions[i].lhs < count
}

pub open spec fn name_available(nodes: Seq<Node>, names: Seq<&str>, i: int) -> bool {
    0 <= i < nodes.len() && (nodes[i].symbol.terminal || nodes[i].symbol.tag < names.len())
}

pub open spec fn helper(nodes: Seq<Node>, names: Seq<&str>, i: int) -> bool {
    name_available(nodes, names, i) && !nodes[i].symbol.terminal
        && names[nodes[i].symbol.tag as int].spec_bytes().len() > 0
        && names[nodes[i].symbol.tag as int].spec_bytes()[0] == b'_'
}

pub open spec fn child_range(nodes: Seq<Node>, edges: Seq<usize>, i: int) -> bool {
    0 <= i < nodes.len()
        && nodes[i].children_start as int + nodes[i].children_len as int <= edges.len()
}

pub open spec fn direct(nodes: Seq<Node>, edges: Seq<usize>, i: int) -> Seq<usize> {
    if child_range(nodes, edges, i) {
        edges.subrange(nodes[i].children_start as int,
            nodes[i].children_start as int + nodes[i].children_len as int)
    } else { Seq::empty() }
}

pub open spec fn shape(nodes: Seq<Node>, edges: Seq<usize>, i: int) -> bool {
    &&& child_range(nodes, edges, i)
    &&& nodes[i].first_node <= i
    &&& nodes[i].start <= nodes[i].end
    &&& if nodes[i].symbol.terminal {
        nodes[i].children_len == 0 && nodes[i].first_node == i
            && nodes[i].end as int == nodes[i].start as int + 1
    } else {
        &&& forall|j: int| #![trigger direct(nodes, edges, i)[j]] 0 <= j < nodes[i].children_len ==> {
            let child = direct(nodes, edges, i)[j] as int;
            &&& 0 <= child < i
            &&& nodes[child].first_node as int == if j == 0 { nodes[i].first_node as int }
                else { direct(nodes, edges, i)[j - 1] as int + 1 }
            &&& nodes[child].start == if j == 0 { nodes[i].start }
                else { nodes[direct(nodes, edges, i)[j - 1] as int].end }
        }
        &&& if nodes[i].children_len == 0 {
            nodes[i].first_node == i && nodes[i].start == nodes[i].end
        } else {
            let last = direct(nodes, edges, i).last() as int;
            last + 1 == i && nodes[last].end == nodes[i].end
        }
    }
}

pub open spec fn all_shape(nodes: Seq<Node>, edges: Seq<usize>) -> bool {
    forall|i: int| #![trigger shape(nodes, edges, i)] 0 <= i < nodes.len() ==> shape(nodes, edges, i)
}

pub open spec fn forest_valid(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>) -> bool {
    all_shape(nodes, edges)
        && forall|i: int| #![trigger name_available(nodes, names, i)] 0 <= i < nodes.len() ==> name_available(nodes, names, i)
}

pub open spec fn valid_indices(nodes: Seq<Node>, work: Seq<usize>) -> bool {
    forall|i: int| #![trigger work[i]] 0 <= i < work.len() ==> work[i] < nodes.len()
}

pub open spec fn has_helper(nodes: Seq<Node>, names: Seq<&str>, work: Seq<usize>) -> bool {
    exists|i: int| #![trigger work[i]] 0 <= i < work.len() && helper(nodes, names, work[i] as int)
}

pub open spec fn reverse<A>(s: Seq<A>) -> Seq<A> {
    Seq::new(s.len(), |i: int| s[s.len() - 1 - i])
}

/// Whether the pending work can finish with this many visits. Each occurrence
/// costs one visit, including repeated edges to the same node.
#[verifier::opaque]
pub open spec fn walk_fits(
    nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, work: Seq<usize>, budget: nat,
) -> bool
    decreases budget,
{
    if work.len() == 0 {
        true
    } else if budget == 0 {
        false
    } else {
        let child = work.last() as int;
        let rest = work.drop_last();
        &&& name_available(nodes, names, child)
        &&& if helper(nodes, names, child) {
            child_range(nodes, edges, child)
                && walk_fits(nodes, edges, names, rest + reverse(direct(nodes, edges, child)),
                    (budget - 1) as nat)
        } else {
            walk_fits(nodes, edges, names, rest, (budget - 1) as nat)
        }
    }
}

pub open spec fn frontier_fits(
    nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, node: int,
) -> bool {
    let direct = direct(nodes, edges, node);
    &&& child_range(nodes, edges, node)
    &&& forall|i: int| 0 <= i < direct.len() ==> name_available(nodes, names, #[trigger] direct[i] as int)
    &&& (!has_helper(nodes, names, direct)
        || walk_fits(nodes, edges, names, reverse(direct), nodes.len()))
}

pub open spec fn concatenate(rows: Seq<Seq<usize>>) -> Seq<usize>
    decreases rows.len(),
{
    if rows.len() == 0 { Seq::empty() }
    else { rows[0] + concatenate(rows.subrange(1, rows.len() as int)) }
}

#[verifier::opaque]
pub open spec fn expand(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, i: int) -> Seq<usize>
    decreases i,
{
    if !shape(nodes, edges, i) { Seq::empty() }
    else if helper(nodes, names, i) {
        concatenate(Seq::new(nodes[i].children_len as nat, |j: int|
            if 0 <= j < nodes[i].children_len {
                expand(nodes, edges, names, direct(nodes, edges, i)[j] as int)
            } else { Seq::empty() }))
    } else { seq![i as usize] }
}

pub open spec fn expanded(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, work: Seq<usize>) -> Seq<usize>
    decreases work.len(),
{
    if work.len() == 0 { Seq::empty() }
    else { expand(nodes, edges, names, work[0] as int)
        + expanded(nodes, edges, names, work.subrange(1, work.len() as int)) }
}

pub open spec fn frontier(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, i: int) -> Seq<usize> {
    expanded(nodes, edges, names, direct(nodes, edges, i))
}

pub open spec fn width(nodes: Seq<Node>, i: int) -> nat {
    if 0 <= i < nodes.len() { (i + 1 - nodes[i].first_node as int) as nat } else { 0 }
}

pub open spec fn mass(nodes: Seq<Node>, work: Seq<usize>) -> nat
    decreases work.len(),
{
    if work.len() == 0 { 0 }
    else { width(nodes, work[0] as int) + mass(nodes, work.subrange(1, work.len() as int)) }
}

pub open spec fn covers(nodes: Seq<Node>, result: Seq<usize>, start: int, end: int) -> bool
    decreases result.len(),
{
    if result.len() == 0 { start == end }
    else {
        let first = result[0] as int;
        0 <= first < nodes.len() && nodes[first].start == start
            && nodes[first].start <= nodes[first].end
            && covers(nodes, result.subrange(1, result.len() as int), nodes[first].end as int, end)
    }
}

pub open spec fn opaque_frontier(nodes: Seq<Node>, names: Seq<&str>, result: Seq<usize>) -> bool {
    &&& valid_indices(nodes, result)
    &&& forall|i: int| #![trigger result[i]] 0 <= i < result.len() ==> !helper(nodes, names, result[i] as int)
    &&& forall|i: int, j: int| #![trigger result[i], result[j]] 0 <= i < j < result.len() ==> result[i] < result[j]
}

/// The certified case of the theorem: a valid forest (implied by a complete
/// derivation, see `complete_to_forest`) and an in-range nonterminal node.
pub open spec fn certified_root(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, i: int) -> bool {
    forest_valid(nodes, edges, names) && 0 <= i < nodes.len() && !nodes[i].symbol.terminal
}

/// Only a witness helper: the actual classifier retains arbitrary strings.
pub proof fn ascii_prefix(s: &str)
    requires vstd::string::is_ascii(s), s@.len() > 0,
    ensures s.spec_bytes().len() == s@.len(),
        s.spec_bytes()[0] == s@[0] as u8,
{
    vstd::string::is_ascii_spec_bytes(s);
    assert(s.spec_bytes() =~= Seq::new(s@.len(), |i: int| s@[i] as u8));
    assert(s.spec_bytes().len() > 0);
    assert(s.spec_bytes()[0] == s@[0] as u8);
}

pub proof fn shape_children(nodes: Seq<Node>, edges: Seq<usize>, i: int)
    requires shape(nodes, edges, i),
    ensures child_range(nodes, edges, i),
        direct(nodes, edges, i).len() == nodes[i].children_len,
        valid_indices(nodes, direct(nodes, edges, i)),
        forall|j: int| #![trigger direct(nodes, edges, i)[j]]
            0 <= j < direct(nodes, edges, i).len() ==> direct(nodes, edges, i)[j] < i,
{
    let work = direct(nodes, edges, i);
    assert(child_range(nodes, edges, i));
    assert(work.len() == nodes[i].children_len);
    assert forall|j: int| #![trigger work[j]] 0 <= j < work.len() implies
        work[j] < i && work[j] < nodes.len() by {
        if nodes[i].symbol.terminal {
            assert(work.len() == 0);
        } else {
            assert(0 <= (direct(nodes, edges, i)[j] as int) < i);
        }
    }
}

pub proof fn valid_prefix(nodes: Seq<Node>, work: Seq<usize>, count: int)
    requires valid_indices(nodes, work), 0 <= count <= work.len(),
    ensures valid_indices(nodes, work.subrange(0, count)),
{
    let prefix = work.subrange(0, count);
    assert forall|k: int| #![trigger prefix[k]] 0 <= k < prefix.len() implies
        prefix[k] < nodes.len() by {
        assert(prefix[k] == work[k]);
    }
}

pub proof fn valid_push(nodes: Seq<Node>, work: Seq<usize>, item: usize)
    requires valid_indices(nodes, work), item < nodes.len(),
    ensures valid_indices(nodes, work.push(item)),
{
    let extended = work.push(item);
    assert forall|k: int| #![trigger extended[k]] 0 <= k < extended.len() implies
        extended[k] < nodes.len() by {
        if k < work.len() { assert(extended[k] == work[k]); }
        else { assert(k == work.len() && extended[k] == item); }
    }
}

pub proof fn child_first_lower(nodes: Seq<Node>, edges: Seq<usize>, i: int, offset: int)
    requires all_shape(nodes, edges), 0 <= i < nodes.len(), !nodes[i].symbol.terminal,
        0 <= offset < nodes[i].children_len,
    ensures nodes[i].first_node <= nodes[direct(nodes, edges, i)[offset] as int].first_node,
    decreases offset,
{
    assert(shape(nodes, edges, i));
    shape_children(nodes, edges, i);
    let child = direct(nodes, edges, i)[offset] as int;
    assert(nodes[child].first_node as int == if offset == 0 { nodes[i].first_node as int }
        else { direct(nodes, edges, i)[offset - 1] as int + 1 });
    if offset > 0 {
        child_first_lower(nodes, edges, i, offset - 1);
        let previous = direct(nodes, edges, i)[offset - 1] as int;
        assert(shape(nodes, edges, previous));
        assert(nodes[previous].first_node <= previous);
    }
}

pub proof fn forest_node(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, i: int)
    requires forest_valid(nodes, edges, names), 0 <= i < nodes.len(),
    ensures shape(nodes, edges, i), name_available(nodes, names, i),
        child_range(nodes, edges, i), direct(nodes, edges, i).len() == nodes[i].children_len,
        valid_indices(nodes, direct(nodes, edges, i)),
        forall|j: int| #![trigger direct(nodes, edges, i)[j]]
            0 <= j < direct(nodes, edges, i).len() ==> {
                let child = direct(nodes, edges, i)[j] as int;
                nodes[i].first_node <= nodes[child].first_node <= child < i
            },
{
    assert(all_shape(nodes, edges));
    assert(shape(nodes, edges, i));
    assert(name_available(nodes, names, i));
    shape_children(nodes, edges, i);
    assert forall|j: int| #![trigger direct(nodes, edges, i)[j]]
        0 <= j < direct(nodes, edges, i).len() implies {
            let child = direct(nodes, edges, i)[j] as int;
            nodes[i].first_node <= nodes[child].first_node <= child < i
        } by {
        let child = direct(nodes, edges, i)[j] as int;
        assert(!nodes[i].symbol.terminal);
        assert(shape(nodes, edges, child));
        child_first_lower(nodes, edges, i, j);
    }
}

pub proof fn helper_push(nodes: Seq<Node>, names: Seq<&str>, work: Seq<usize>, item: usize)
    ensures has_helper(nodes, names, work.push(item))
        == (has_helper(nodes, names, work) || helper(nodes, names, item as int)),
{
    let extended = work.push(item);
    assert(extended.len() == work.len() + 1);
    assert(extended[work.len() as int] == item);
    if has_helper(nodes, names, work) {
        let index = choose|index: int| #![trigger work[index]]
            0 <= index < work.len() && helper(nodes, names, work[index] as int);
        assert(extended[index] == work[index]);
        assert(has_helper(nodes, names, extended));
    }
    if helper(nodes, names, item as int) {
        assert(helper(nodes, names, extended[work.len() as int] as int));
        assert(has_helper(nodes, names, extended));
    }
    if has_helper(nodes, names, extended) {
        let index = choose|index: int| #![trigger extended[index]]
            0 <= index < extended.len() && helper(nodes, names, extended[index] as int);
        if index < work.len() {
            assert(extended[index] == work[index]);
            assert(has_helper(nodes, names, work));
        } else {
            assert(index == work.len());
            assert(helper(nodes, names, item as int));
        }
    }
}

pub proof fn opaque_append(nodes: Seq<Node>, names: Seq<&str>, a: Seq<usize>, b: Seq<usize>, split: int)
    requires opaque_frontier(nodes, names, a), opaque_frontier(nodes, names, b),
        forall|k: int| #![trigger a[k]] 0 <= k < a.len() ==> a[k] < split,
        forall|k: int| #![trigger b[k]] 0 <= k < b.len() ==> split <= b[k],
    ensures opaque_frontier(nodes, names, a + b),
{
    let joined = a + b;
    assert forall|k: int| #![trigger joined[k]] 0 <= k < joined.len() implies
        joined[k] < nodes.len() && !helper(nodes, names, joined[k] as int) by {
        if k < a.len() {
            assert(joined[k] == a[k]);
        } else {
            assert(0 <= k - a.len() < b.len());
            assert(joined[k] == b[k - a.len()]);
        }
    }
    assert forall|i: int, j: int| #![trigger joined[i], joined[j]]
        0 <= i < j < joined.len() implies joined[i] < joined[j] by {
        if j < a.len() {
            assert(joined[i] == a[i] && joined[j] == a[j]);
        } else if i >= a.len() {
            assert(joined[i] == b[i - a.len()] && joined[j] == b[j - a.len()]);
        } else {
            assert(joined[i] == a[i] && joined[j] == b[j - a.len()]);
            assert(a[i] < split <= b[j - a.len()]);
        }
    }
}

pub proof fn expanded_map(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, work: Seq<usize>)
    ensures expanded(nodes, edges, names, work)
        == concatenate(Seq::new(work.len(), |i: int|
            if 0 <= i < work.len() { expand(nodes, edges, names, work[i] as int) }
            else { Seq::empty() })),
    decreases work.len(),
{
    let rows = Seq::new(work.len(), |i: int|
        if 0 <= i < work.len() { expand(nodes, edges, names, work[i] as int) }
        else { Seq::empty() });
    reveal_with_fuel(expanded, 2);
    reveal_with_fuel(concatenate, 2);
    if work.len() > 0 {
        let tail = work.subrange(1, work.len() as int);
        expanded_map(nodes, edges, names, tail);
        assert(rows.len() == work.len());
        assert(rows[0] == expand(nodes, edges, names, work[0] as int));
        assert(rows.subrange(1, rows.len() as int)
            =~= Seq::new(tail.len(), |i: int|
                if 0 <= i < tail.len() { expand(nodes, edges, names, tail[i] as int) }
                else { Seq::empty() }));
        assert(expanded(nodes, edges, names, work)
            == expand(nodes, edges, names, work[0] as int) + expanded(nodes, edges, names, tail));
        assert(concatenate(rows) == rows[0] + concatenate(rows.subrange(1, rows.len() as int)));
    } else {
        assert(rows =~= Seq::<Seq<usize>>::empty());
    }
}

pub proof fn expand_at(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, i: int)
    requires forest_valid(nodes, edges, names), 0 <= i < nodes.len(), i <= usize::MAX,
    ensures expand(nodes, edges, names, i)
        == if helper(nodes, names, i) { frontier(nodes, edges, names, i) } else { seq![i as usize] },
{
    forest_node(nodes, edges, names, i);
    reveal_with_fuel(expand, 2);
    if helper(nodes, names, i) {
        let work = direct(nodes, edges, i);
        expanded_map(nodes, edges, names, work);
        let node_rows = Seq::new(nodes[i].children_len as nat, |j: int|
            if 0 <= j < nodes[i].children_len {
                expand(nodes, edges, names, direct(nodes, edges, i)[j] as int)
            } else { Seq::empty() });
        let work_rows = Seq::new(work.len(), |j: int|
            if 0 <= j < work.len() { expand(nodes, edges, names, work[j] as int) }
            else { Seq::empty() });
        assert(node_rows =~= work_rows);
        assert(exists|rows: Seq<Seq<usize>>| #![trigger concatenate(rows)]
            rows.len() == node_rows.len()
            && (forall|j: int| #![trigger rows[j], node_rows[j]]
                0 <= j < rows.len() ==> rows[j] == node_rows[j])
            && expand(nodes, edges, names, i) == concatenate(rows));

        let definition_rows = choose|rows: Seq<Seq<usize>>| #![trigger concatenate(rows)]
            rows.len() == node_rows.len()
            && (forall|j: int| #![trigger rows[j], node_rows[j]]
                0 <= j < rows.len() ==> rows[j] == node_rows[j])
            && expand(nodes, edges, names, i) == concatenate(rows);

        assert(definition_rows =~= node_rows);
        assert(concatenate(definition_rows) == concatenate(node_rows));
        assert(expand(nodes, edges, names, i) == concatenate(node_rows));
        assert(frontier(nodes, edges, names, i) == expanded(nodes, edges, names, work));
    } else {
        assert(expand(nodes, edges, names, i) == seq![i as usize]);
    }
}

pub proof fn sequence_algebra(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, a: Seq<usize>, b: Seq<usize>)
    requires valid_indices(nodes, a), valid_indices(nodes, b),
    ensures
        expanded(nodes, edges, names, a + b)
            == expanded(nodes, edges, names, a) + expanded(nodes, edges, names, b),
        mass(nodes, a + b) == mass(nodes, a) + mass(nodes, b),
        reverse(a + b) == reverse(b) + reverse(a),
        reverse(reverse(a)) == a,
        mass(nodes, reverse(a)) == mass(nodes, a),
        valid_indices(nodes, reverse(a)),
    decreases a.len(),
{
    reveal_with_fuel(expanded, 2);
    reveal_with_fuel(mass, 2);
    assert(reverse(a + b) =~= reverse(b) + reverse(a));
    assert(reverse(reverse(a)) =~= a);
    assert forall|k: int| #![trigger reverse(a)[k]] 0 <= k < reverse(a).len() implies
        reverse(a)[k] < nodes.len() by {
        assert(0 <= a.len() - 1 - k < a.len());
        assert(reverse(a)[k] == a[a.len() - 1 - k]);
    }
    if a.len() > 0 {
        let tail = a.subrange(1, a.len() as int);
        assert(a == seq![a[0]] + tail);
        assert(tail.len() + 1 == a.len());
        assert((a + b)[0] == a[0]);
        assert((a + b).subrange(1, (a + b).len() as int) =~= tail + b);
        assert(valid_indices(nodes, tail));
        sequence_algebra(nodes, edges, names, tail, b);
        assert(valid_indices(nodes, reverse(tail)));
        assert(reverse(tail).len() < a.len());
        sequence_algebra(nodes, edges, names, reverse(tail), seq![a[0]]);
        assert(reverse(a) =~= reverse(tail) + seq![a[0]]);
        assert(expanded(nodes, edges, names, a + b)
            == expand(nodes, edges, names, a[0] as int) + expanded(nodes, edges, names, tail + b));
        assert(mass(nodes, a + b) == width(nodes, a[0] as int) + mass(nodes, tail + b));
        assert(mass(nodes, a) == width(nodes, a[0] as int) + mass(nodes, tail));
        assert(mass(nodes, seq![a[0]]) == width(nodes, a[0] as int));
    } else {
        assert(a =~= Seq::<usize>::empty());
        assert(reverse(a) =~= Seq::<usize>::empty());
    }
}

pub proof fn expanded_append(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, a: Seq<usize>, b: Seq<usize>)
    requires valid_indices(nodes, a), valid_indices(nodes, b),
    ensures expanded(nodes, edges, names, a + b)
        == expanded(nodes, edges, names, a) + expanded(nodes, edges, names, b),
{
    sequence_algebra(nodes, edges, names, a, b);
}

pub proof fn mass_push(nodes: Seq<Node>, edges: Seq<usize>, work: Seq<usize>, item: usize)
    requires valid_indices(nodes, work), item < nodes.len(),
    ensures mass(nodes, work.push(item)) == mass(nodes, work) + width(nodes, item as int),
{
    valid_push(nodes, Seq::empty(), item);
    sequence_algebra(nodes, edges, Seq::<&str>::empty(), work, seq![item]);
    assert(work.push(item) =~= work + seq![item]);
    reveal_with_fuel(mass, 2);
    assert(mass(nodes, seq![item]) == width(nodes, item as int));
}

pub proof fn mass_lower_bound(nodes: Seq<Node>, edges: Seq<usize>, work: Seq<usize>)
    requires all_shape(nodes, edges), valid_indices(nodes, work),
    ensures mass(nodes, work) >= work.len(),
    decreases work.len(),
{
    if work.len() > 0 {
        assert(shape(nodes, edges, work[0] as int));
        mass_lower_bound(nodes, edges, work.subrange(1, work.len() as int));
    }
}

pub proof fn pop_algebra(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, pending: Seq<usize>)
    requires all_shape(nodes, edges), valid_indices(nodes, pending), pending.len() > 0,
    ensures
        valid_indices(nodes, pending.drop_last()),
        mass(nodes, pending) == mass(nodes, pending.drop_last()) + width(nodes, pending.last() as int),
        width(nodes, pending.last() as int) >= 1,
        expanded(nodes, edges, names, reverse(pending))
            == expand(nodes, edges, names, pending.last() as int)
                + expanded(nodes, edges, names, reverse(pending.drop_last())),
{
    mass_lower_bound(nodes, edges, pending);
    assert(pending =~= pending.drop_last() + seq![pending.last()]);
    assert(valid_indices(nodes, pending.drop_last()));
    assert(valid_indices(nodes, seq![pending.last()]));
    sequence_algebra(nodes, edges, names, pending.drop_last(), seq![pending.last()]);
    sequence_algebra(nodes, edges, names, seq![pending.last()], reverse(pending.drop_last()));
    assert(pending == pending.drop_last().push(pending.last()));
    assert(shape(nodes, edges, pending.last() as int));
    assert(reverse(pending) =~= seq![pending.last()] + reverse(pending.drop_last()));
    reveal_with_fuel(expanded, 2);
    reveal_with_fuel(mass, 2);
    assert(mass(nodes, seq![pending.last()]) == width(nodes, pending.last() as int));
    assert(expanded(nodes, edges, names, seq![pending.last()])
        == expand(nodes, edges, names, pending.last() as int));
}

pub proof fn child_prefix_mass(nodes: Seq<Node>, edges: Seq<usize>, i: int, count: int)
    requires all_shape(nodes, edges), 0 <= i < nodes.len(), !nodes[i].symbol.terminal,
        0 <= count <= nodes[i].children_len,
    ensures mass(nodes, direct(nodes, edges, i).subrange(0, count))
        == if count == 0 { 0 } else { direct(nodes, edges, i)[count - 1] as int + 1 - nodes[i].first_node as int },
    decreases count,
{
    assert(shape(nodes, edges, i));
    shape_children(nodes, edges, i);
    if count > 0 {
        child_prefix_mass(nodes, edges, i, count - 1);
        let last_id = direct(nodes, edges, i)[count - 1];
        let last = last_id as int;
        assert(0 <= last < i);
        assert(shape(nodes, edges, last));
        assert(nodes[last].first_node as int == if count == 1 { nodes[i].first_node as int }
            else { direct(nodes, edges, i)[count - 2] as int + 1 });
        let prefix = direct(nodes, edges, i).subrange(0, count - 1);
        valid_prefix(nodes, direct(nodes, edges, i), count - 1);
        mass_push(nodes, edges, prefix, last_id);
        assert(direct(nodes, edges, i).subrange(0, count)
            =~= prefix.push(last_id));
        reveal_with_fuel(mass, 2);
        assert(width(nodes, last) == last + 1 - nodes[last].first_node as int);
    } else {
        assert(direct(nodes, edges, i).subrange(0, 0) =~= Seq::<usize>::empty());
    }
}

pub proof fn children_mass(nodes: Seq<Node>, edges: Seq<usize>, i: int)
    requires all_shape(nodes, edges), 0 <= i < nodes.len(), !nodes[i].symbol.terminal,
    ensures mass(nodes, direct(nodes, edges, i)) == i - nodes[i].first_node as int,
{
    assert(shape(nodes, edges, i));
    shape_children(nodes, edges, i);
    child_prefix_mass(nodes, edges, i, nodes[i].children_len as int);
    assert(direct(nodes, edges, i).subrange(0, nodes[i].children_len as int)
        =~= direct(nodes, edges, i));
    if nodes[i].children_len == 0 {
        assert(nodes[i].first_node == i);
    } else {
        assert(direct(nodes, edges, i)[nodes[i].children_len as int - 1] as int + 1 == i);
    }
}

pub proof fn no_helpers_expand(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, work: Seq<usize>)
    requires forest_valid(nodes, edges, names), valid_indices(nodes, work), !has_helper(nodes, names, work),
    ensures expanded(nodes, edges, names, work) == work,
    decreases work.len(),
{
    if work.len() > 0 {
        reveal_with_fuel(expand, 2);
        no_helpers_expand(nodes, edges, names, work.subrange(1, work.len() as int));
    }
}

#[verifier::spinoff_prover]
pub proof fn frontier_properties(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, i: int)
    requires forest_valid(nodes, edges, names), 0 <= i < nodes.len(), !nodes[i].symbol.terminal,
    ensures
        covers(nodes, frontier(nodes, edges, names, i), nodes[i].start as int, nodes[i].end as int),
        opaque_frontier(nodes, names, frontier(nodes, edges, names, i)),
        forall|j: int| #![trigger frontier(nodes, edges, names, i)[j]] 0 <= j < frontier(nodes, edges, names, i).len() ==>
            nodes[i].first_node <= frontier(nodes, edges, names, i)[j] < i,
    decreases i,
{
    forest_node(nodes, edges, names, i);
    let children = direct(nodes, edges, i);
    assert forall|j: int| #![trigger children[j]] 0 <= j < children.len() implies
        covers(nodes, expand(nodes, edges, names, children[j] as int),
            nodes[children[j] as int].start as int, nodes[children[j] as int].end as int)
        && opaque_frontier(nodes, names, expand(nodes, edges, names, children[j] as int))
        && (forall|k: int| #![trigger expand(nodes, edges, names, children[j] as int)[k]] 0 <= k < expand(nodes, edges, names, children[j] as int).len() ==>
            nodes[children[j] as int].first_node <= expand(nodes, edges, names, children[j] as int)[k] <= children[j]) by {
        let child = children[j] as int;
        assert(0 <= child < i);
        forest_node(nodes, edges, names, child);
        assert(child <= usize::MAX);
        if helper(nodes, names, child) {
            assert(!nodes[child].symbol.terminal);
            frontier_properties(nodes, edges, names, child);
        }
        expand_at(nodes, edges, names, child);
        reveal_with_fuel(covers, 2);
        if helper(nodes, names, child) {
            assert(expand(nodes, edges, names, child) == frontier(nodes, edges, names, child));
        } else {
            assert(expand(nodes, edges, names, child) == seq![child as usize]);
            assert(covers(nodes, seq![child as usize], nodes[child].start as int, nodes[child].end as int));
        }
    }
    frontier_prefix_properties(nodes, edges, names, i, children.len() as int);
    assert(children.subrange(0, children.len() as int) =~= children);
    if children.len() == 0 {
        assert(nodes[i].start == nodes[i].end);
    } else {
        assert(nodes[children.last() as int].end == nodes[i].end);
    }
}

#[verifier::spinoff_prover]
pub proof fn frontier_prefix_properties(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>, i: int, count: int)
    requires forest_valid(nodes, edges, names), 0 <= i < nodes.len(), !nodes[i].symbol.terminal,
        0 <= count <= nodes[i].children_len,
        forall|j: int| #![trigger direct(nodes, edges, i)[j]] 0 <= j < count ==>
            covers(nodes, expand(nodes, edges, names, direct(nodes, edges, i)[j] as int),
                nodes[direct(nodes, edges, i)[j] as int].start as int,
                nodes[direct(nodes, edges, i)[j] as int].end as int)
            && opaque_frontier(nodes, names, expand(nodes, edges, names, direct(nodes, edges, i)[j] as int))
            && (forall|k: int| #![trigger expand(nodes, edges, names, direct(nodes, edges, i)[j] as int)[k]] 0 <= k < expand(nodes, edges, names, direct(nodes, edges, i)[j] as int).len() ==>
                nodes[direct(nodes, edges, i)[j] as int].first_node
                    <= expand(nodes, edges, names, direct(nodes, edges, i)[j] as int)[k]
                    <= direct(nodes, edges, i)[j]),
    ensures
        covers(nodes, expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, count)),
            nodes[i].start as int,
            if count == 0 { nodes[i].start as int } else { nodes[direct(nodes, edges, i)[count - 1] as int].end as int }),
        opaque_frontier(nodes, names, expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, count))),
        forall|k: int| #![trigger expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, count))[k]] 0 <= k < expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, count)).len() ==>
            nodes[i].first_node <= expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, count))[k] < i
            && (count > 0 ==> expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, count))[k]
                <= direct(nodes, edges, i)[count - 1]),
    decreases count,
{
    forest_node(nodes, edges, names, i);
    reveal_with_fuel(expanded, 2);
    if count > 0 {
        frontier_prefix_properties(nodes, edges, names, i, count - 1);
        let prefix = direct(nodes, edges, i).subrange(0, count - 1);
        let last = direct(nodes, edges, i)[count - 1];
        assert(last < i);
        valid_prefix(nodes, direct(nodes, edges, i), count - 1);
        valid_push(nodes, Seq::empty(), last);
        assert(direct(nodes, edges, i).subrange(0, count) =~= prefix + seq![last]);
        expanded_append(nodes, edges, names, prefix, seq![last]);
        let left = expanded(nodes, edges, names, prefix);
        let right = expand(nodes, edges, names, last as int);
        assert(expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, count)) == left + right);
        assert(nodes[last as int].start == if count == 1 { nodes[i].start }
            else { nodes[direct(nodes, edges, i)[count - 2] as int].end });
        assert(covers(nodes, left, nodes[i].start as int, nodes[last as int].start as int));
        assert(covers(nodes, right, nodes[last as int].start as int, nodes[last as int].end as int));
        covers_append(nodes, left, right,
            nodes[i].start as int, nodes[last as int].start as int, nodes[last as int].end as int);
        assert(opaque_frontier(nodes, names, left));
        assert(opaque_frontier(nodes, names, right));
        assert forall|k: int| #![trigger left[k]] 0 <= k < left.len() implies
            left[k] < nodes[last as int].first_node by {
            if count == 1 {
                assert(prefix =~= Seq::<usize>::empty());
                assert(left == Seq::<usize>::empty());
            } else {
                assert(left[k] <= direct(nodes, edges, i)[count - 2]);
                assert(nodes[last as int].first_node as int == direct(nodes, edges, i)[count - 2] as int + 1);
            }
        }
        assert forall|k: int| #![trigger right[k]] 0 <= k < right.len() implies
            nodes[last as int].first_node <= right[k] <= last by { }
        opaque_append(nodes, names, left, right, nodes[last as int].first_node as int);
        let joined = left + right;
        assert forall|k: int| #![trigger joined[k]] 0 <= k < joined.len() implies
            nodes[i].first_node <= joined[k] < i && joined[k] <= last by {
            if k < left.len() {
                assert(joined[k] == left[k]);
                assert(left[k] < nodes[last as int].first_node <= last);
            } else {
                assert(joined[k] == right[k - left.len()]);
                assert(nodes[i].first_node <= nodes[last as int].first_node);
            }
        }
    } else {
        assert(direct(nodes, edges, i).subrange(0, 0) =~= Seq::<usize>::empty());
        assert(expanded(nodes, edges, names, direct(nodes, edges, i).subrange(0, 0)) == Seq::<usize>::empty());
    }
}

pub proof fn covers_append(nodes: Seq<Node>, a: Seq<usize>, b: Seq<usize>, start: int, middle: int, end: int)
    requires covers(nodes, a, start, middle), covers(nodes, b, middle, end),
    ensures covers(nodes, a + b, start, end),
    decreases a.len(),
{
    reveal_with_fuel(covers, 2);
    if a.len() > 0 {
        let tail = a.subrange(1, a.len() as int);
        assert((a + b)[0] == a[0]);
        assert((a + b).subrange(1, (a + b).len() as int) =~= tail + b);
        covers_append(nodes, tail, b, nodes[a[0] as int].end as int, middle, end);
    } else {
        assert(start == middle);
        assert(a + b =~= b);
    }
}

pub proof fn valid_append(nodes: Seq<Node>, a: Seq<usize>, b: Seq<usize>)
    requires valid_indices(nodes, a), valid_indices(nodes, b),
    ensures valid_indices(nodes, a + b),
{
    let joined = a + b;
    assert forall|k: int| #![trigger joined[k]] 0 <= k < joined.len() implies
        joined[k] < nodes.len() by {
        if k < a.len() { assert(joined[k] == a[k]); }
        else { assert(joined[k] == b[k - a.len()]); }
    }
}

/// One walk step that pops a helper and pushes its children in reverse: the
/// pending frontier is unchanged and the pending mass drops by exactly one.
#[verifier::spinoff_prover]
pub proof fn descend_step(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>,
    before: Seq<usize>, child: int, descendants: Seq<usize>, after: Seq<usize>)
    requires
        forest_valid(nodes, edges, names),
        valid_indices(nodes, before), before.len() > 0, child == before.last() as int,
        helper(nodes, names, child),
        descendants == direct(nodes, edges, child),
        after == before.drop_last() + reverse(descendants),
    ensures
        valid_indices(nodes, after),
        mass(nodes, after) + 1 == mass(nodes, before),
        expanded(nodes, edges, names, reverse(after))
            == expanded(nodes, edges, names, reverse(before)),
{
    let remainder = before.drop_last();
    pop_algebra(nodes, edges, names, before);
    forest_node(nodes, edges, names, child);
    children_mass(nodes, edges, child);
    assert(child <= usize::MAX);
    expand_at(nodes, edges, names, child);
    sequence_algebra(nodes, edges, names, descendants, Seq::empty());
    valid_append(nodes, remainder, reverse(descendants));
    sequence_algebra(nodes, edges, names, remainder, reverse(descendants));
    sequence_algebra(nodes, edges, names, descendants, reverse(remainder));
    assert(reverse(after) == descendants + reverse(remainder));
    assert(expand(nodes, edges, names, child) == expanded(nodes, edges, names, descendants));
    assert(mass(nodes, descendants) + 1 == width(nodes, child));
}

/// One walk step that pops a non-helper and appends it to the output.
pub proof fn keep_step(nodes: Seq<Node>, edges: Seq<usize>, names: Seq<&str>,
    before: Seq<usize>, child: int)
    requires
        forest_valid(nodes, edges, names),
        valid_indices(nodes, before), before.len() > 0, child == before.last() as int,
        !helper(nodes, names, child),
    ensures
        valid_indices(nodes, before.drop_last()),
        mass(nodes, before.drop_last()) < mass(nodes, before),
        seq![child as usize] + expanded(nodes, edges, names, reverse(before.drop_last()))
            == expanded(nodes, edges, names, reverse(before)),
{
    pop_algebra(nodes, edges, names, before);
    assert(0 <= child < nodes.len());
    assert(child <= usize::MAX);
    expand_at(nodes, edges, names, child);
}

// The following bridge derives every structural input fact from the existing
// root-based certificate. It does not assume a caller-provided global forest.
pub proof fn local_shape(tags: Seq<u32>, productions: Seq<Production>, rhs: Seq<Symbol>,
    nodes: Seq<Node>, edges: Seq<usize>, decisions: Seq<Decision>, eof: u32, i: int)
    requires certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, eof, i),
    ensures shape(nodes, edges, i),
{
    let node = nodes[i];
    assert(child_range(nodes, edges, i));
    assert(direct(nodes, edges, i).len() == node.children_len);
    if !node.symbol.terminal {
        assert forall|j: int| #![trigger direct(nodes, edges, i)[j]]
            0 <= j < node.children_len implies {
                let child = direct(nodes, edges, i)[j] as int;
                &&& 0 <= child < i
                &&& nodes[child].first_node as int == if j == 0 { node.first_node as int }
                    else { direct(nodes, edges, i)[j - 1] as int + 1 }
                &&& nodes[child].start == if j == 0 { node.start }
                    else { nodes[direct(nodes, edges, i)[j - 1] as int].end }
            } by {
            assert(certificate::child_link(rhs, nodes, edges, i, j));
            assert(direct(nodes, edges, i)[j] == edges[node.children_start as int + j]);
            if j > 0 {
                assert(direct(nodes, edges, i)[j - 1] == edges[node.children_start as int + j - 1]);
            }
        }
        if node.children_len > 0 {
            assert(direct(nodes, edges, i).last()
                == edges[node.children_start as int + node.children_len as int - 1]);
        }
    }
    assert(shape(nodes, edges, i));
}

pub proof fn local_projection(tags: Seq<u32>, productions: Seq<Production>, rhs: Seq<Symbol>,
    nodes: Seq<Node>, edges: Seq<usize>, decisions: Seq<Decision>, eof: u32, names: Seq<&str>, i: int)
    requires certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, eof, i),
        grammar_named(productions, names.len() as int),
    ensures shape(nodes, edges, i), name_available(nodes, names, i),
{
    local_shape(tags, productions, rhs, nodes, edges, decisions, eof, i);
    if !nodes[i].symbol.terminal {
        let production = nodes[i].production as int;
        assert(0 <= production < productions.len());
        assert(productions[production].lhs == nodes[i].symbol.tag);
        assert(productions[production].lhs < names.len());
    }
    assert(name_available(nodes, names, i));
}

/// Eliminate only the root-local part of the opaque certificate relation.
pub proof fn derivation_local(tags: Seq<u32>, productions: Seq<Production>, rhs: Seq<Symbol>,
    nodes: Seq<Node>, edges: Seq<usize>, decisions: Seq<Decision>, eof: u32, i: int)
    requires certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof, i),
    ensures certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, eof, i),
{
    reveal_with_fuel(certificate::derives, 1);
    assert(certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, eof, i));
}

/// Project one actual flat-edge child without mixing in frontier shape facts.
pub proof fn derivation_child_at(tags: Seq<u32>, productions: Seq<Production>, rhs: Seq<Symbol>,
    nodes: Seq<Node>, edges: Seq<usize>, decisions: Seq<Decision>, eof: u32, i: int, offset: int)
    requires certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof, i),
        0 <= offset < nodes[i].children_len,
    ensures certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof,
        edges[nodes[i].children_start as int + offset] as int),
{
    reveal_with_fuel(certificate::derives, 1);
    assert(certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, eof, i));
    assert(!nodes[i].symbol.terminal) by {
        if nodes[i].symbol.terminal {
            assert(nodes[i].children_len == 0);
        }
    }
    assert(edges[nodes[i].children_start as int + offset] < i);
    assert(certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof,
        edges[nodes[i].children_start as int + offset] as int));
}

#[verifier::spinoff_prover]
pub proof fn derives_shape(tags: Seq<u32>, productions: Seq<Production>, rhs: Seq<Symbol>,
    nodes: Seq<Node>, edges: Seq<usize>, decisions: Seq<Decision>, eof: u32, i: int)
    requires certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof, i),
    ensures certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, eof, i),
        shape(nodes, edges, i),
        forall|j: int| #![trigger direct(nodes, edges, i)[j]]
            0 <= j < direct(nodes, edges, i).len() ==>
                certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof,
                    direct(nodes, edges, i)[j] as int),
{
    derivation_local(tags, productions, rhs, nodes, edges, decisions, eof, i);
    local_shape(tags, productions, rhs, nodes, edges, decisions, eof, i);
    shape_children(nodes, edges, i);
    assert forall|j: int| #![trigger direct(nodes, edges, i)[j]]
        0 <= j < direct(nodes, edges, i).len() implies
            certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof,
                direct(nodes, edges, i)[j] as int) by {
        assert(!nodes[i].symbol.terminal);
        assert(0 <= j < nodes[i].children_len);
        derivation_child_at(tags, productions, rhs, nodes, edges, decisions, eof, i, j);
        assert(direct(nodes, edges, i)[j] == edges[nodes[i].children_start as int + j]);
    }
}

pub proof fn child_cover(nodes: Seq<Node>, edges: Seq<usize>, i: int, count: int, target: int)
    requires shape(nodes, edges, i), !nodes[i].symbol.terminal,
        0 <= count <= nodes[i].children_len,
        nodes[i].first_node <= target,
        target < if count == 0 { nodes[i].first_node as int } else { direct(nodes, edges, i)[count - 1] as int + 1 },
        forall|j: int| #![trigger direct(nodes, edges, i)[j]] 0 <= j < count ==> nodes[direct(nodes, edges, i)[j] as int].first_node <= direct(nodes, edges, i)[j],
    ensures exists|j: int| #![trigger direct(nodes, edges, i)[j]] 0 <= j < count && nodes[direct(nodes, edges, i)[j] as int].first_node <= target <= direct(nodes, edges, i)[j],
    decreases count,
{
    shape_children(nodes, edges, i);
    if count > 0 {
        let last = direct(nodes, edges, i)[count - 1] as int;
        if target >= nodes[last].first_node {
            assert(nodes[last].first_node <= target <= last);
        } else {
            assert(count > 1);
            assert(nodes[last].first_node as int == direct(nodes, edges, i)[count - 2] as int + 1);
            child_cover(nodes, edges, i, count - 1, target);
        }
    }
}

#[verifier::spinoff_prover]
pub proof fn derive_at(tags: Seq<u32>, productions: Seq<Production>, rhs: Seq<Symbol>,
    nodes: Seq<Node>, edges: Seq<usize>, decisions: Seq<Decision>, eof: u32, i: int, target: int)
    requires certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof, i),
        nodes[i].first_node <= target <= i,
    ensures certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof, target),
    decreases i,
{
    derives_shape(tags, productions, rhs, nodes, edges, decisions, eof, i);
    if target < i {
        assert(!nodes[i].symbol.terminal);
        shape_children(nodes, edges, i);
        assert forall|j: int| #![trigger direct(nodes, edges, i)[j]] 0 <= j < nodes[i].children_len implies
            nodes[direct(nodes, edges, i)[j] as int].first_node <= direct(nodes, edges, i)[j] by {
            let child = direct(nodes, edges, i)[j] as int;
            assert(certificate::derives(tags, productions, rhs, nodes, edges, decisions, eof, child));
            derives_shape(tags, productions, rhs, nodes, edges, decisions, eof, child);
        }
        child_cover(nodes, edges, i, nodes[i].children_len as int, target);
        let j = choose|j: int| #![trigger direct(nodes, edges, i)[j]] 0 <= j < nodes[i].children_len
            && nodes[direct(nodes, edges, i)[j] as int].first_node <= target <= direct(nodes, edges, i)[j];
        assert(direct(nodes, edges, i)[j] < i);
        derive_at(tags, productions, rhs, nodes, edges, decisions, eof,
            direct(nodes, edges, i)[j] as int, target);
    }
}

#[verifier::spinoff_prover]
pub proof fn complete_to_forest(tags: Seq<u32>, productions: Seq<Production>, rhs: Seq<Symbol>,
    nodes: Seq<Node>, edges: Seq<usize>, decisions: Seq<Decision>, eof: u32,
    root_tag: u32, max_nodes: usize, names: Seq<&str>)
    requires certificate::complete_derivation(tags, productions, rhs, nodes, edges, decisions, eof, root_tag, max_nodes),
        grammar_named(productions, names.len() as int),
    ensures forest_valid(nodes, edges, names),
{
    assert forall|i: int| #![trigger shape(nodes, edges, i)] 0 <= i < nodes.len() implies
        shape(nodes, edges, i) by {
        derive_at(tags, productions, rhs, nodes, edges, decisions, eof, nodes.len() as int - 1, i);
        derives_shape(tags, productions, rhs, nodes, edges, decisions, eof, i);
    }
    assert(all_shape(nodes, edges));
    assert forall|i: int| #![trigger name_available(nodes, names, i)] 0 <= i < nodes.len() implies
        name_available(nodes, names, i) by {
        derive_at(tags, productions, rhs, nodes, edges, decisions, eof, nodes.len() as int - 1, i);
        derives_shape(tags, productions, rhs, nodes, edges, decisions, eof, i);
        local_projection(tags, productions, rhs, nodes, edges, decisions, eof, names, i);
    }
}

/// Constructed premises, including an empty borrowed path and a nonempty owned
/// path. These are proof obligations, not assumed examples or execution claims.
#[verifier::spinoff_prover]
pub proof fn nonvacuity_borrowed_and_owned()
{
    reveal_strlit("Root");
    reveal_strlit("_Ids");
    assert("_Ids"@ =~= seq!['_', 'I', 'd', 's']);
    assert(vstd::string::is_ascii("_Ids"));
    assert("_Ids"@.len() > 0);
    ascii_prefix("_Ids");
    assert("_Ids".spec_bytes()[0] == b'_');
    let empty_tags = Seq::<u32>::empty();
    let empty_rhs = Seq::<Symbol>::empty();
    let empty_edges = Seq::<usize>::empty();
    let empty_productions = seq![Production { lhs: 0, rhs_start: 0, rhs_len: 0 }];
    let empty_decisions = seq![Decision { lhs: 0, first: crate::syntax_certificate::ANY,
        second: crate::syntax_certificate::ANY, production: 0 }];
    let empty_nodes = seq![Node { symbol: Symbol { terminal: false, tag: 0 }, production: 0,
        children_start: 0, children_len: 0, start: 0, end: 0, first_node: 0 }];
    let empty_names = seq!["Root"];
    assert(certificate::selection_at(empty_decisions, 0, u32::MAX, u32::MAX, 0, 0));
    assert(certificate::local_derivation(empty_tags, empty_productions, empty_rhs,
        empty_nodes, empty_edges, empty_decisions, u32::MAX, 0));
    certificate::prefix_sound(empty_tags, empty_productions, empty_rhs, empty_nodes,
        empty_edges, empty_decisions, u32::MAX, 1);
    assert(certificate::complete_derivation(empty_tags, empty_productions, empty_rhs,
        empty_nodes, empty_edges, empty_decisions, u32::MAX, 0, 1));
    complete_to_forest(empty_tags, empty_productions, empty_rhs, empty_nodes,
        empty_edges, empty_decisions, u32::MAX, 0, 1, empty_names);
    assert(frontier(empty_nodes, empty_edges, empty_names, 0) == Seq::<usize>::empty());
    assert(!has_helper(empty_nodes, empty_names, direct(empty_nodes, empty_edges, 0)));

    let tags = seq![7u32];
    let productions = seq![Production { lhs: 1, rhs_start: 0, rhs_len: 1 },
        Production { lhs: 0, rhs_start: 1, rhs_len: 1 }];
    let rhs = seq![Symbol { terminal: true, tag: 7 }, Symbol { terminal: false, tag: 1 }];
    let decisions = seq![Decision { lhs: 1, first: crate::syntax_certificate::ANY,
        second: crate::syntax_certificate::ANY, production: 0 },
        Decision { lhs: 0, first: crate::syntax_certificate::ANY,
        second: crate::syntax_certificate::ANY, production: 1 }];
    let nodes = seq![
        Node { symbol: Symbol { terminal: true, tag: 7 }, production: 0,
            children_start: 0, children_len: 0, start: 0, end: 1, first_node: 0 },
        Node { symbol: Symbol { terminal: false, tag: 1 }, production: 0,
            children_start: 0, children_len: 1, start: 0, end: 1, first_node: 0 },
        Node { symbol: Symbol { terminal: false, tag: 0 }, production: 1,
            children_start: 1, children_len: 1, start: 0, end: 1, first_node: 0 },
    ];
    let edges = seq![0usize, 1usize];
    let names = seq!["Root", "_Ids"];
    assert(certificate::selection_at(decisions, 1, 7, u32::MAX, 0, 0));
    assert(certificate::selection_at(decisions, 0, 7, u32::MAX, 1, 1));
    assert forall|i: int| #![trigger certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, u32::MAX, i)] 0 <= i < 3 implies certificate::local_derivation(tags,
        productions, rhs, nodes, edges, decisions, u32::MAX, i) by {
        if i == 0 { } else if i == 1 { } else { assert(i == 2); }
    }
    certificate::prefix_sound(tags, productions, rhs, nodes, edges, decisions, u32::MAX, 3);
    assert(certificate::complete_derivation(tags, productions, rhs, nodes, edges,
        decisions, u32::MAX, 0, 3));
    complete_to_forest(tags, productions, rhs, nodes, edges, decisions, u32::MAX, 0, 3, names);
    forest_node(nodes, edges, names, 0);
    forest_node(nodes, edges, names, 1);
    forest_node(nodes, edges, names, 2);
    assert(1 <= usize::MAX);
    expand_at(nodes, edges, names, 0);
    expand_at(nodes, edges, names, 1);
    reveal_with_fuel(expanded, 4);
    assert(direct(nodes, edges, 2) == seq![1usize]);
    assert(direct(nodes, edges, 2)[0] == 1usize);
    assert(helper(nodes, names, 1));
    assert(has_helper(nodes, names, direct(nodes, edges, 2)));
    assert(expand(nodes, edges, names, 0) == seq![0usize]);
    assert(expand(nodes, edges, names, 1) == seq![0usize]);
    assert(frontier(nodes, edges, names, 2) == seq![0usize]);
    children_mass(nodes, edges, 2);
    assert(mass(nodes, direct(nodes, edges, 2)) == 2);

    // Give the root a second edge to the terminal. The three occurrences
    // consume the whole node budget even though all edges still go backward.
    let shared = nodes.update(2, Node { children_len: 2, ..nodes[2] });
    let shared_edges = edges.push(0);
    assert(!shape(shared, shared_edges, 2));
    assert(!certified_root(shared, shared_edges, names, 2));
    assert(frontier_fits(shared, shared_edges, names, 2)) by {
        reveal(walk_fits);
        let one_terminal = seq![0usize];
        let two_terminals = seq![0usize, 0usize];
        assert(one_terminal.drop_last() =~= Seq::<usize>::empty());
        assert(two_terminals.drop_last() =~= one_terminal);
        assert(name_available(shared, names, 0) && !helper(shared, names, 0));
        assert(walk_fits(shared, shared_edges, names, Seq::empty(), 0));
        assert(walk_fits(shared, shared_edges, names, one_terminal, 1));
        assert(walk_fits(shared, shared_edges, names, two_terminals, 2));
        let work = reverse(direct(shared, shared_edges, 2));
        assert(work =~= seq![0usize, 1usize]);
        assert(work.drop_last() + reverse(direct(shared, shared_edges, 1)) =~= two_terminals);
    }

    // The same certified tree with a named child retains that entire child;
    // the nested terminal is not promoted into the parent's immediate view.
    reveal_strlit("Identifier");
    assert("Identifier"@ =~= seq!['I', 'd', 'e', 'n', 't', 'i', 'f', 'i', 'e', 'r']);
    assert(vstd::string::is_ascii("Identifier"));
    assert("Identifier"@.len() > 0);
    ascii_prefix("Identifier");
    assert("Identifier".spec_bytes()[0] == b'I');
    let opaque_names = seq!["Root", "Identifier"];
    complete_to_forest(tags, productions, rhs, nodes, edges, decisions, u32::MAX, 0, 3, opaque_names);
    forest_node(nodes, edges, opaque_names, 2);
    expand_at(nodes, edges, opaque_names, 1);
    assert(!helper(nodes, opaque_names, 1));
    assert(!has_helper(nodes, opaque_names, direct(nodes, edges, 2)));
    no_helpers_expand(nodes, edges, opaque_names, direct(nodes, edges, 2));
    assert(frontier(nodes, edges, opaque_names, 2) == seq![1usize]);
}

/// A complete ordered certificate with nested and sibling helpers, two empty
/// helper intervals, a retained empty named node and an opaque named subtree.
#[verifier::spinoff_prover]
pub proof fn nonvacuity_nested_multiple_helpers()
{
    reveal_strlit("Root");
    reveal_strlit("_Outer");
    reveal_strlit("_Inner");
    reveal_strlit("_Empty");
    reveal_strlit("_SiblingEmpty");
    reveal_strlit("NamedEmpty");
    reveal_strlit("Identifier");
    assert("_Outer"@ =~= seq!['_', 'O', 'u', 't', 'e', 'r']);
    assert(vstd::string::is_ascii("_Outer"));
    assert("_Outer"@.len() > 0);
    ascii_prefix("_Outer");
    assert("_Outer".spec_bytes()[0] == b'_');
    assert("_Inner"@ =~= seq!['_', 'I', 'n', 'n', 'e', 'r']);
    assert(vstd::string::is_ascii("_Inner"));
    assert("_Inner"@.len() > 0);
    ascii_prefix("_Inner");
    assert("_Inner".spec_bytes()[0] == b'_');
    assert("_Empty"@ =~= seq!['_', 'E', 'm', 'p', 't', 'y']);
    assert(vstd::string::is_ascii("_Empty"));
    assert("_Empty"@.len() > 0);
    ascii_prefix("_Empty");
    assert("_Empty".spec_bytes()[0] == b'_');
    assert("_SiblingEmpty"@ =~= seq!['_', 'S', 'i', 'b', 'l', 'i', 'n', 'g', 'E', 'm', 'p', 't', 'y']);
    assert(vstd::string::is_ascii("_SiblingEmpty"));
    assert("_SiblingEmpty"@.len() > 0);
    ascii_prefix("_SiblingEmpty");
    assert("_SiblingEmpty".spec_bytes()[0] == b'_');
    assert("NamedEmpty"@ =~= seq!['N', 'a', 'm', 'e', 'd', 'E', 'm', 'p', 't', 'y']);
    assert(vstd::string::is_ascii("NamedEmpty"));
    assert("NamedEmpty"@.len() > 0);
    ascii_prefix("NamedEmpty");
    assert("NamedEmpty".spec_bytes()[0] == b'N');
    assert("Identifier"@ =~= seq!['I', 'd', 'e', 'n', 't', 'i', 'f', 'i', 'e', 'r']);
    assert(vstd::string::is_ascii("Identifier"));
    assert("Identifier"@.len() > 0);
    ascii_prefix("Identifier");
    assert("Identifier".spec_bytes()[0] == b'I');
    let tags = seq![7u32, 8u32, 9u32];
    let names = seq!["Root", "_Outer", "_Inner", "_Empty", "_SiblingEmpty", "NamedEmpty", "Identifier"];
    let productions = seq![
        Production { lhs: 3, rhs_start: 0, rhs_len: 0 },
        Production { lhs: 2, rhs_start: 0, rhs_len: 2 },
        Production { lhs: 1, rhs_start: 2, rhs_len: 2 },
        Production { lhs: 4, rhs_start: 4, rhs_len: 0 },
        Production { lhs: 5, rhs_start: 4, rhs_len: 0 },
        Production { lhs: 6, rhs_start: 4, rhs_len: 1 },
        Production { lhs: 0, rhs_start: 5, rhs_len: 4 },
    ];
    let rhs = seq![Symbol { terminal: false, tag: 3 }, Symbol { terminal: true, tag: 8 },
        Symbol { terminal: true, tag: 7 }, Symbol { terminal: false, tag: 2 },
        Symbol { terminal: true, tag: 9 }, Symbol { terminal: false, tag: 1 },
        Symbol { terminal: false, tag: 4 }, Symbol { terminal: false, tag: 5 },
        Symbol { terminal: false, tag: 6 }];
    let decisions = Seq::new(productions.len(), |i: int| Decision {
        lhs: productions[i].lhs, first: crate::syntax_certificate::ANY,
        second: crate::syntax_certificate::ANY, production: i as usize });
    let nodes = seq![
        Node { symbol: Symbol { terminal: true, tag: 7 }, production: 0,
            children_start: 0, children_len: 0, start: 0, end: 1, first_node: 0 },
        Node { symbol: Symbol { terminal: false, tag: 3 }, production: 0,
            children_start: 0, children_len: 0, start: 1, end: 1, first_node: 1 },
        Node { symbol: Symbol { terminal: true, tag: 8 }, production: 0,
            children_start: 0, children_len: 0, start: 1, end: 2, first_node: 2 },
        Node { symbol: Symbol { terminal: false, tag: 2 }, production: 1,
            children_start: 0, children_len: 2, start: 1, end: 2, first_node: 1 },
        Node { symbol: Symbol { terminal: false, tag: 1 }, production: 2,
            children_start: 2, children_len: 2, start: 0, end: 2, first_node: 0 },
        Node { symbol: Symbol { terminal: false, tag: 4 }, production: 3,
            children_start: 4, children_len: 0, start: 2, end: 2, first_node: 5 },
        Node { symbol: Symbol { terminal: false, tag: 5 }, production: 4,
            children_start: 4, children_len: 0, start: 2, end: 2, first_node: 6 },
        Node { symbol: Symbol { terminal: true, tag: 9 }, production: 0,
            children_start: 4, children_len: 0, start: 2, end: 3, first_node: 7 },
        Node { symbol: Symbol { terminal: false, tag: 6 }, production: 5,
            children_start: 4, children_len: 1, start: 2, end: 3, first_node: 7 },
        Node { symbol: Symbol { terminal: false, tag: 0 }, production: 6,
            children_start: 5, children_len: 4, start: 0, end: 3, first_node: 0 },
    ];
    let edges = seq![1usize, 2usize, 0usize, 3usize, 7usize, 4usize, 5usize, 6usize, 8usize];
    assert forall|i: int| #![trigger productions[i]] 0 <= i < productions.len() implies certificate::selection_at(
        decisions, productions[i].lhs, 7, 8, i as usize, i) by {
        assert forall|j: int| #![trigger productions[j]] 0 <= j < i implies productions[j].lhs != productions[i].lhs by { }
    }
    assert forall|i: int| #![trigger certificate::local_derivation(tags, productions, rhs, nodes, edges, decisions, u32::MAX, i)] 0 <= i < nodes.len() implies certificate::local_derivation(
        tags, productions, rhs, nodes, edges, decisions, u32::MAX, i) by {
        if !nodes[i].symbol.terminal {
            let p = nodes[i].production as int;
            assert(certificate::selection_at(decisions, nodes[i].symbol.tag,
                certificate::lookahead(tags, nodes[i].start as int, u32::MAX),
                certificate::lookahead(tags, nodes[i].start as int + 1, u32::MAX), p as usize, p));
        }
    }
    certificate::prefix_sound(tags, productions, rhs, nodes, edges, decisions, u32::MAX, 10);
    assert(certificate::complete_derivation(tags, productions, rhs, nodes, edges,
        decisions, u32::MAX, 0, 10));
    complete_to_forest(tags, productions, rhs, nodes, edges, decisions, u32::MAX, 0, 10, names);
    forest_node(nodes, edges, names, 9);
    assert(8 <= usize::MAX);
    expand_at(nodes, edges, names, 0);
    expand_at(nodes, edges, names, 1);
    expand_at(nodes, edges, names, 2);
    expand_at(nodes, edges, names, 3);
    expand_at(nodes, edges, names, 4);
    expand_at(nodes, edges, names, 5);
    expand_at(nodes, edges, names, 6);
    expand_at(nodes, edges, names, 8);
    reveal_with_fuel(expanded, 6);
    assert(direct(nodes, edges, 9)[0] == 4usize);
    assert(helper(nodes, names, 4));
    assert(has_helper(nodes, names, direct(nodes, edges, 9)));
    assert(expand(nodes, edges, names, 1) == Seq::<usize>::empty());
    assert(expand(nodes, edges, names, 3) == seq![2usize]);
    assert(expand(nodes, edges, names, 4) == seq![0usize, 2usize]);
    assert(expand(nodes, edges, names, 5) == Seq::<usize>::empty());
    assert(expand(nodes, edges, names, 6) == seq![6usize]);
    assert(expand(nodes, edges, names, 8) == seq![8usize]);
    assert(frontier(nodes, edges, names, 9) == seq![0usize, 2usize, 6usize, 8usize]);
    frontier_properties(nodes, edges, names, 9);
    assert(covers(nodes, seq![0usize, 2usize, 6usize, 8usize], 0, 3));
    assert(nodes[6].start == nodes[6].end);
    assert(nodes[8].children_len == 1 && !frontier(nodes, edges, names, 9).contains(7usize));
    children_mass(nodes, edges, 9);
    assert(mass(nodes, direct(nodes, edges, 9)) == 9);
}
}
