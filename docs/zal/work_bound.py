"""Evaluate the charge bounds in BOUND.md with exact integer arithmetic."""
import json
from math import comb

# Frozen legacy plain profile limits from 99152ced. See BOUND.md.
CONTROL_STATES = 8
CONFIGURATIONS = 4096
TUPLES = 16384
STATEMENTS = 96
RULES = 32
VARIABLES = 4
FORMULA_NODES = 128
INVARIANTS = 8
REQUIREMENTS = 8
PROPERTIES = 8
GAMES = 4
FAIRNESS = 4
GAME_GOALS = 4
WITHIN = 64
TRACE = 64
GENERATORS = 4
NATIVE_TABLE_NODES = 64
EXCHANGE_BYTES = 2_000_000
SOURCE_BYTES = 65_536
IR_DEPTH = 24


def check_terms(c, t, f, i, h, p, a, u):
    """Additional deterministic-path charges. p counts nontrivial triggers."""
    return {
        "advisory_invariants": i * c * (1 + f),
        "advisory_premises": h * t * f,
        "advisory_triggers": p * t * (1 + f),
        "advisory_fairness": fair_cycles(c, t, f, a) if a else 0,
        "range_witness": u,
    }


def fair_cycles(c, t, f, a):
    return 3 * c + (3 + (4 + a) * f) * t


def deterministic_core(c, t, f, r, u, i, h):
    """Pool/row work, breadth-first reachability, and ordinary law/report work."""
    outcome = 1 + r * f + u
    return {
        "raw_graph": c + t + t * (1 + outcome),
        "reachability": t,
        "ordinary_laws": (2 * c + t) * i * f + h * t * (1 + 2 * f) + t + c + f * IR_DEPTH,
    }


def property_costs(c, t, f, a, deadline):
    # Tarjan, SCC labels, predecessor construction, per-trigger searches, lasso.
    search = c + (1 + 2 * f) * t
    lasso = (a + 2) * search + 6 * a * t * f
    return {
        "liveness": 2 * fair_cycles(c, t, f, a) + 2 * t + t * (1 + 5 * f + c + 2 * search) + lasso,
        "next": t * (1 + f + t * f) + c,
        "bounded": t * (1 + (deadline + 2) * f) + c + deadline * t * f,
        "safety": t * (1 + f) + c,
    }


def lowering_after_check(c, t, f, r, u, i, p):
    outcome = 1 + r * f + u
    return c + 2 * t + t * (i * f + 4 * outcome + p * f) + t + (3 * c + 1) * outcome


def bounds():
    c, t, f = CONFIGURATIONS, TUPLES, FORMULA_NODES
    r, u = RULES, VARIABLES * f
    i, h, p, a, g = INVARIANTS, REQUIREMENTS, PROPERTIES, FAIRNESS, GAME_GOALS
    parse = STATEMENTS + 2
    enumerate_domain = c + 2 * t
    outcome = 1 + r * f + u
    overlap = 1 + r * f + r * u
    truth_tree = f * IR_DEPTH
    domains = c + t
    nondeterministic = domains + (1 + overlap) * t + c * i * f + 2 * r * u
    core = deterministic_core(c, t, f, r, u, i, h)
    graph_work = core["raw_graph"] + core["reachability"]
    deterministic = sum(core.values())
    terms = check_terms(c, t, f, i, h, p, a, u)
    # Range refusal and final advisories are disjoint paths.
    deterministic_extra = max(terms["range_witness"],
                              sum(value for name, value in terms.items() if name != "range_witness"))
    safety_extra = max(terms["range_witness"], terms["advisory_invariants"] + terms["advisory_premises"])

    properties = property_costs(c, t, f, a, WITHIN)
    safety_property = properties["safety"]
    property_work = max(properties.values())

    # A property splits into up to trigger / hold / goal. Games instead contribute
    # up to GAME_GOALS state predicates per declaration.
    claim_predicates = i + h + a + 3 * (p - GAMES) + g * GAMES
    symmetry = GENERATORS * (
        enumerate_domain + 2 * overlap * t
        + claim_predicates * (enumerate_domain + 2 * (outcome + f) * t)
        + (i + g * GAMES) * c * (1 + 2 * f)
    )
    orbit = domains + (GENERATORS + 1) * c + 3 * t

    def fixed_point(n, m):
        levels = n + 1
        return levels * (1 + (n + m) * (1 + g * levels * (1 + a * levels)))

    def parity(n, m):
        # Closed form of D2,D3 in BOUND.md. D2 sums local costs over j=1..n;
        # D3 sums those D2 prefixes too. An empty call is included in each.
        k = n * a * g
        edges = m * a * g
        weighted_sizes = 2 * (edges + 2) * comb(k, 2) + 4 * comb(k, 3)
        weighted_prefixes = 2 * (edges + 2) * comb(k, 3) + 4 * comb(k, 4)
        return 1 + n + k + edges + 2 * k + 3 * comb(k, 2) + weighted_sizes + weighted_prefixes

    # A rival owns at least one control state with the same variable product.
    n, m = c + (CONTROL_STATES - 1) * t // CONTROL_STATES, 2 * t
    finite_game = c * (1 + (g + a + 1) * f) + fixed_point(n, m) + parity(n, m)
    deadline = c * (1 + f) + WITHIN * (
        c + m + 2 * n + m + (2 * n + 1) * (3 * n + m)
    )
    ordinary_check = parse + symmetry + orbit + max(nondeterministic, deterministic + deterministic_extra + p * property_work)
    # A game report has no step narrative. A failed ordinary claim stops before
    # game solving, so the paths do not add their maximum costs.
    check = ordinary_check + GAMES * max(0, finite_game - property_work, deadline - property_work)
    witness_length = (a + 4) * c + WITHIN
    narrative = (witness_length + r + 2) * outcome + (2 * witness_length ** 2 + 6 * witness_length + i + a) * f
    safety_check = parse + symmetry + orbit + max(nondeterministic, deterministic + safety_extra + p * safety_property)
    export = safety_check + lowering_after_check(c, t, f, r, u, i, p)
    export_game = parse + graph_work + c * (1 + (g + a + 1) * f) + max(
        fixed_point(NATIVE_TABLE_NODES, m), t + WITHIN
    )
    explain = parse + outcome + r * (truth_tree + u) + (h * (truth_tree + f) + 3 * i * f)
    why_not = parse + enumerate_domain + (2 * t + 1) * outcome + t + t * i * f + r * f
    replay = parse + 4 * TRACE * outcome + 2 * p * TRACE ** 3 * f
    raw_table = parse + enumerate_domain + t * (1 + 2 * outcome) + c * i * f + domains
    paired_observation = parse + c * i * f + 2 * t * t * (outcome + i * f)
    endpoint = max(raw_table, export)
    shift = 4 * EXCHANGE_BYTES * endpoint
    # Comparison and synthesis routes can need two parses and two tables,
    # plus replay of each side. The largest of these is a lens auto-check.
    two_models = 4 * (raw_table + symmetry + orbit + export)
    effect_export = export + parse + enumerate_domain + t * (i * f + outcome + SOURCE_BYTES)
    machine_candidates = EXCHANGE_BYTES * two_models
    return {
        "check, typed check, staged machine review and check story": max(check, ordinary_check + narrative),
        "plain check without games": ordinary_check,
        "lower, export, ordinary qualify and refine-check": export,
        "export-game": export_game,
        "parse, render, legend, instantiate, coverage": 2 * parse,
        "explain and what-if": 2 * explain,
        "why-not": why_not,
        "trace replay and finite trace properties": replay,
        "diff, convert, decisions, lift, app lowering, table, lens, simulation": two_models,
        "delivery effect lowering": effect_export,
        "lens and simulation candidate lists": machine_candidates,
        "relational observation and diagrams": 2 * paired_observation,
        "observation game, verification and diagrams": 4 * raw_table,
        "program synthesis": safety_check + raw_table,
        "shift, value and candidate manifests": shift,
        "shift family (per endpoint meter)": endpoint,
        "nested fixed point, one game": fixed_point(n, m),
        "parity recursion, one game": parity(n, m),
    }


if __name__ == "__main__":
    routes = bounds()
    print(json.dumps({"routes": routes, "maximum": max(routes.values())}, indent=2))
