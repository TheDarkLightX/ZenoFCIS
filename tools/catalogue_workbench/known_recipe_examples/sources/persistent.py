"""Known persistent sum tree. Every public operation validates untrusted structure."""
from dataclasses import dataclass

MAX_N = 128

class Refusal(ValueError):
    pass

@dataclass(frozen=True, slots=True)
class Tree:
    n: int
    root: tuple | None

def _node(total, left=None, right=None):
    return (total, left, right)

def build(values):
    if type(values) is not tuple: raise Refusal('input-container')
    if len(values) > MAX_N: raise Refusal('resource-cap')
    if any(type(x) is not int for x in values): raise Refusal('input-element')
    def go(lo, hi):
        if hi - lo == 1: return _node(values[lo])
        mid = (lo + hi) // 2
        left, right = go(lo, mid), go(mid, hi)
        return _node(left[0] + right[0], left, right)
    return Tree(len(values), go(0, len(values)) if values else None)

def validate(tree):
    if type(tree) is not Tree: raise Refusal('tree-type')
    try: tree.n, tree.root
    except AttributeError as error: raise Refusal('tree-fields') from error
    if type(tree.n) is not int or tree.n < 0: raise Refusal('tree-length')
    if tree.n > MAX_N: raise Refusal('resource-cap')
    if tree.n == 0:
        if tree.root is not None: raise Refusal('empty-root')
        return 0
    def go(node, lo, hi):
        if type(node) is not tuple or len(node) != 3 or type(node[0]) is not int:
            raise Refusal('node-shape')
        if hi - lo == 1:
            if node[1] is not None or node[2] is not None: raise Refusal('leaf-children')
            return node[0]
        mid = (lo + hi) // 2
        total = go(node[1], lo, mid) + go(node[2], mid, hi)
        if total != node[0]: raise Refusal('node-sum')
        return total
    return go(tree.root, 0, tree.n)

def query(tree, start, stop):
    validate(tree)
    if type(start) is not int or type(stop) is not int: raise Refusal('range-type')
    if not 0 <= start <= stop <= tree.n: raise Refusal('range-bounds')
    def go(node, lo, hi):
        if stop <= lo or hi <= start: return 0
        if start <= lo and hi <= stop: return node[0]
        mid = (lo + hi) // 2
        return go(node[1], lo, mid) + go(node[2], mid, hi)
    return 0 if start == stop else go(tree.root, 0, tree.n)

def assign(tree, index, value):
    validate(tree)
    if type(index) is not int: raise Refusal('index-type')
    if not 0 <= index < tree.n: raise Refusal('index-bounds')
    if type(value) is not int: raise Refusal('value-type')
    def go(node, lo, hi):
        if hi - lo == 1: return _node(value)
        mid = (lo + hi) // 2
        if index < mid: left, right = go(node[1], lo, mid), node[2]
        else: left, right = node[1], go(node[2], mid, hi)
        return _node(left[0] + right[0], left, right)
    return Tree(tree.n, go(tree.root, 0, tree.n))

def wrong_branch(tree, index, value):
    """Control: assigns the mirrored index instead of the requested one."""
    return assign(tree, tree.n - 1 - index, value)

def closed_query(tree, start, stop):
    """Control: mistakenly treats the endpoint as inclusive."""
    return query(tree, start, min(stop + 1, tree.n))

def overwrite_history(versions, updated):
    """Control: replaces the first version, destroying persistence."""
    return (updated,) + versions[1:] + (updated,)
