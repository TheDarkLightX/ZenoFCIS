"""Tic-tac-toe reference: positions, minimax, the rule guard, and exhaustive policy analysis.

A position is (mine, theirs): two 9-bit masks from the point of view of the side to move. Cells are numbered 0..8
row by row. X moves first, so X is to move when both sides have the same number of stones.

Policies map a position (mine, theirs) to a cell. Analysis follows the paper's Section 7: the share of nonterminal
positions where the policy plays an optimal move (one that keeps the minimax value), exact outcome probabilities
against an opponent who picks uniformly among legal moves, and the worst result against any opponent.
"""
from fractions import Fraction
from functools import lru_cache

LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
LINE_MASKS = [sum(1 << c for c in line) for line in LINES]
FULL = 0x1FF


def won(mask):
    return any(mask & m == m for m in LINE_MASKS)


def terminal(mine, theirs):
    return won(mine) or won(theirs) or (mine | theirs) == FULL


def empties(mine, theirs):
    return [c for c in range(9) if not (mine | theirs) >> c & 1]


@lru_cache(maxsize=None)
def value(mine, theirs):
    """Minimax value for the side to move: 1 win, 0 draw, -1 loss."""
    if won(theirs):
        return -1
    if (mine | theirs) == FULL:
        return 0
    return max(-value(theirs, mine | 1 << c) for c in empties(mine, theirs))


def optimal_moves(mine, theirs):
    best = value(mine, theirs)
    return [c for c in empties(mine, theirs) if -value(theirs, mine | 1 << c) == best]


def positions():
    """All nonterminal positions reachable from the empty board: dict (mine, theirs) -> 'X' or 'O' to move."""
    seen = {}
    stack = [(0, 0, "X")]
    while stack:
        mine, theirs, side = stack.pop()
        if (mine, theirs) in seen or terminal(mine, theirs):
            continue
        seen[(mine, theirs)] = side
        for c in empties(mine, theirs):
            stack.append((theirs, mine | 1 << c, "O" if side == "X" else "X"))
    return seen


def winning_cells(mine, theirs):
    return [c for c in empties(mine, theirs) if won(mine | 1 << c)]


def blocking_cells(mine, theirs):
    return [c for c in empties(mine, theirs) if won(theirs | 1 << c)]


def guard(mine, theirs, proposal):
    """The paper's rule guard. proposal is a 9-bit mask (one-hot when the network proposes one cell)."""
    wins, blocks, free = winning_cells(mine, theirs), blocking_cells(mine, theirs), empties(mine, theirs)
    if proposal and proposal & (proposal - 1) == 0:
        p = proposal.bit_length() - 1
        if p in free and (not wins or p in wins) and (wins or not blocks or p in blocks):
            return p
    return (wins or blocks or free)[0]


def rules_only(mine, theirs):
    return guard(mine, theirs, 0)


def outcome_vs_random(policy, policy_side):
    """Exact (win, draw, loss) probabilities for policy playing policy_side from the empty board."""
    @lru_cache(maxsize=None)
    def go(mine, theirs, side):
        if won(theirs):
            return (0, 0, 1) if side == policy_side else (1, 0, 0)
        if (mine | theirs) == FULL:
            return (0, 1, 0)
        other = "O" if side == "X" else "X"
        if side == policy_side:
            c = policy(mine, theirs)
            if not 0 <= c < 9 or (mine | theirs) >> c & 1:
                return (0, 0, 1)          # an illegal move counts as a loss
            return go(theirs, mine | 1 << c, other)
        moves = empties(mine, theirs)
        total = [Fraction(0)] * 3
        for c in moves:
            for i, v in enumerate(go(theirs, mine | 1 << c, other)):
                total[i] += Fraction(v, len(moves))
        return tuple(total)
    return go(0, 0, "X")


def worst_case(policy, policy_side):
    """Worst result for the policy from the empty board against any opponent: 1 win, 0 draw, -1 loss."""
    @lru_cache(maxsize=None)
    def go(mine, theirs, side):
        if won(theirs):
            return -1 if side == policy_side else 1
        if (mine | theirs) == FULL:
            return 0
        other = "O" if side == "X" else "X"
        if side == policy_side:
            c = policy(mine, theirs)
            if not 0 <= c < 9 or (mine | theirs) >> c & 1:
                return -1
            return go(theirs, mine | 1 << c, other)
        return min(go(theirs, mine | 1 << c, other) for c in empties(mine, theirs))
    return go(0, 0, "X")


def analyse(policy, side):
    pos = [p for p, s in positions().items() if s == side]
    optimal = sum(policy(*p) in optimal_moves(*p) for p in pos)
    illegal = sum(policy(*p) not in empties(*p) for p in pos)
    w, d, l = outcome_vs_random(policy, side)
    return {"side": side, "positions": len(pos), "optimal_pct": round(100 * optimal / len(pos), 1),
            "illegal_pct": round(100 * illegal / len(pos), 1), "vs_random": [str(w), str(d), str(l)],
            "vs_random_pct": [round(100 * float(x), 1) for x in (w, d, l)],
            "worst_case": {1: "win", 0: "draw", -1: "loss"}[worst_case(policy, side)]}


if __name__ == "__main__":
    pos = positions()
    print("nonterminal positions:", len(pos), "X to move:", sum(s == "X" for s in pos.values()),
          "O to move:", sum(s == "O" for s in pos.values()))
    first_optimal = lambda m, t: optimal_moves(m, t)[0]
    for name, pol in [("rules only", rules_only), ("minimax first optimal", first_optimal)]:
        for side in "XO":
            print(name, analyse(pol, side))
