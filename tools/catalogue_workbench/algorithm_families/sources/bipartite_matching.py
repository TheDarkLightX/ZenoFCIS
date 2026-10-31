"""Maximum bipartite matching by augmenting paths (Kuhn 1955; Berge 1957), and
the minimum vertex cover obtained from it by alternating search (Konig 1931).

(left, right, edges): left, right >= 0 vertex counts and a tuple of (l, r) pairs
with 0 <= l < left and 0 <= r < right; repeated pairs count once. Result:
('ok', (size, cover_left, cover_right)): size is the maximum matching size and
the cover consists of the left vertices not reachable, and the right vertices
reachable, by alternating paths from unmatched left vertices. That cover does
not depend on which maximum matching was found: its left part is the set of left
vertices matched by every maximum matching, its right part their complement's
neighbours. ('reject', 'invalid-input') for malformed input.
"""


def _valid(left, right, edges):
    return (type(left) is int and type(right) is int and left >= 0 and right >= 0
            and type(edges) is tuple and all(
                type(edge) is tuple and len(edge) == 2 and type(edge[0]) is int and type(edge[1]) is int
                and 0 <= edge[0] < left and 0 <= edge[1] < right for edge in edges))


def _neighbours(left, edges):
    return [sorted({r for l, r in edges if l == u}) for u in range(left)]


def _augmenting_matching(left, right, neighbours):
    match_left, match_right = [None] * left, [None] * right

    def augment(u, seen):
        for r in neighbours[u]:
            if not seen[r]:
                seen[r] = True
                if match_right[r] is None or augment(match_right[r], seen):
                    match_left[u], match_right[r] = r, u
                    return True
        return False

    for u in range(left):
        augment(u, [False] * right)
    return match_left, match_right


def _cover(left, right, neighbours, match_left, match_right, starts):
    reached_left, reached_right = [False] * left, [False] * right
    stack = list(starts)
    for u in starts:
        reached_left[u] = True
    while stack:
        u = stack.pop()
        for r in neighbours[u]:
            if not reached_right[r] and match_left[u] != r:
                reached_right[r] = True
                partner = match_right[r]
                if partner is not None and not reached_left[partner]:
                    reached_left[partner] = True
                    stack.append(partner)
    return (tuple(u for u in range(left) if not reached_left[u]),
            tuple(r for r in range(right) if reached_right[r]))


def matching(left, right, edges):
    if not _valid(left, right, edges):
        return ('reject', 'invalid-input')
    neighbours = _neighbours(left, edges)
    match_left, match_right = _augmenting_matching(left, right, neighbours)
    unmatched = [u for u in range(left) if match_left[u] is None]
    cover_left, cover_right = _cover(left, right, neighbours, match_left, match_right, unmatched)
    return ('ok', (left - len(unmatched), cover_left, cover_right))


# Deliberately wrong variants; check() must refute each on the finite domain.

def mutant_greedy_without_augmenting(left, right, edges):
    if not _valid(left, right, edges):
        return ('reject', 'invalid-input')
    neighbours = _neighbours(left, edges)
    match_left, match_right = [None] * left, [None] * right
    for u in range(left):  # takes the first free neighbour and never rearranges
        for r in neighbours[u]:
            if match_right[r] is None:
                match_left[u], match_right[r] = r, u
                break
    unmatched = [u for u in range(left) if match_left[u] is None]
    cover_left, cover_right = _cover(left, right, neighbours, match_left, match_right, unmatched)
    return ('ok', (left - len(unmatched), cover_left, cover_right))


def mutant_search_from_every_left_vertex(left, right, edges):
    if not _valid(left, right, edges):
        return ('reject', 'invalid-input')
    neighbours = _neighbours(left, edges)
    match_left, match_right = _augmenting_matching(left, right, neighbours)
    unmatched = [u for u in range(left) if match_left[u] is None]
    cover_left, cover_right = _cover(left, right, neighbours, match_left, match_right, range(left))
    return ('ok', (left - len(unmatched), cover_left, cover_right))


def mutant_cover_is_matched_left(left, right, edges):
    if not _valid(left, right, edges):
        return ('reject', 'invalid-input')
    neighbours = _neighbours(left, edges)
    match_left, _ = _augmenting_matching(left, right, neighbours)
    matched = tuple(u for u in range(left) if match_left[u] is not None)
    return ('ok', (len(matched), matched, ()))  # not a cover when an unmatched vertex has an edge
