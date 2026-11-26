"""Bind a context-free ZAL model to the existing finite knowledge-game checker.

The observation profile is an explicit environment/observer contract, not an
inferred deployment model. No production effects or authoritative decisions.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import sys

from behavior import Model, Refusal, canonical
import behavior2
import input_schema as S

TRACE_TOOLS = Path(__file__).resolve().parents[2] / "tools" / "trace_game"
if str(TRACE_TOOLS) not in sys.path:
    sys.path.insert(0, str(TRACE_TOOLS))
from arena_spec import parse as parse_arena
from arena_check import check as check_certificate, CheckerLimit
from knowledge import Budget, Limit, solve
from resource_policy import LEGACY, ResourcePolicy

SCHEMA = "zal/observation-game/1"
SCHEMA_2 = "zal/observation-game/2"
MAX_WORK = LEGACY.max_work


def need(condition, message):
    if not condition:
        raise Refusal(message)


def names(value, domain, label, nonempty=False):
    need(type(value) is list and all(type(x) is str for x in value), label)
    need(len(value) == len(set(value)) and set(value) <= set(domain), label)
    need(bool(value) or not nonempty, label)
    return tuple(sorted(value))


@dataclass(frozen=True)
class StateView:
    state: str
    owner: int
    observation: str
    events: tuple


@dataclass(frozen=True)
class Profile:
    model_revision: str
    observation: str
    bad_states: tuple
    states: tuple
    costs: tuple
    max_cost: int | None
    service_states: tuple
    response_bound: int | None
    policy: ResourcePolicy | None = None

    def wire(self):
        value = dict(schema=SCHEMA if self.policy is None else SCHEMA_2, model_revision=self.model_revision,
                    observation=self.observation, bad_states=list(self.bad_states),
                    states=[dict(state=s.state, owner=s.owner, observation=s.observation,
                                 events=list(s.events)) for s in self.states],
                    costs=[dict(event=e, units=u) for e, u in self.costs],
                    max_cost=self.max_cost, service_states=list(self.service_states),
                    response_bound=self.response_bound)
        if self.policy is not None:
            value['resource_policy'] = self.policy.wire()
        return value

    @property
    def revision(self):
        return hashlib.sha256(canonical(self.wire()).encode()).hexdigest()


# The observation game profile (zal/observation-game/1 and /2), from Profile.wire and parse_profile below, which
# checks every value against the model; the version-2 resource policy is resource_policy.ResourcePolicy.wire. The
# format is not recursive, so its depth is the schema's own.
_NAMES = S.array(S.STRING)
PROFILE_SCHEMA = S.check_schema(S.obj(
    {"schema": S.STRING, "model_revision": S.STRING, "observation": S.STRING, "bad_states": _NAMES,
     "states": S.array(S.obj({"state": S.STRING, "owner": S.INTEGER, "observation": S.STRING, "events": _NAMES})),
     "costs": S.array(S.obj({"event": S.STRING, "units": S.INTEGER})), "max_cost": S.nullable(S.INTEGER),
     "service_states": _NAMES, "response_bound": S.nullable(S.INTEGER)},
    {"resource_policy": S.obj({"schema": S.STRING, **{name: S.INTEGER for name in (
        "max_states", "max_edges", "max_work", "max_response", "max_cost", "max_label_chars", "max_source_bytes",
        "max_artifact_bytes", "component_steps")}, "solver_seconds": {"type": "number"},
        "checker_seconds": {"type": "number"}})}))


def parse_profile(value, model):
    S.validate(value, PROFILE_SCHEMA, S.raising(Refusal, "observation profile: "))
    need(type(model) in {Model, behavior2.Machine} and not model.facts and not model.obligations,
         "observation games require context-free finite machines without unresolved obligations")
    if type(model) is behavior2.Machine:
        need(not (model.variables or model.inputs or model.requirements or model.fairness or model.properties or model.players or model.games),
             "observation games: profile-2 state views require no variables, inputs or additional temporal/game claims")
    fields = {"schema", "model_revision", "observation", "bad_states", "states", "costs",
              "max_cost", "service_states", "response_bound"}
    need(type(value) is dict, 'observation profile object')
    modern = value.get('schema') == SCHEMA_2
    need(set(value) == fields | ({'resource_policy'} if modern else set()), "observation profile fields")
    need(value["schema"] in (SCHEMA, SCHEMA_2), "observation profile schema")
    try:
        policy = ResourcePolicy.parse(value['resource_policy']) if modern else None
    except (ValueError, TypeError) as error:
        raise Refusal('invalid observation resource policy: ' + str(error)) from error
    limits = policy if modern else LEGACY
    need(value["model_revision"] == model.revision, "observation model revision mismatch")
    need(value["observation"] in ("partial", "perfect"), "observation mode")
    bad = names(value["bad_states"], model.states, "bad states")
    service = names(value["service_states"], model.states, "service states")
    bound, cost_bound = value["response_bound"], value["max_cost"]
    need(bound is None or type(bound) is int and 0 <= bound <= limits.max_response, "response bound outside profile allowance")
    need((bound is None and not service) or (bound is not None and bool(service)),
         "service states require an explicit response bound")
    need(cost_bound is None or type(cost_bound) is int and 0 <= cost_bound <= limits.max_cost,
         "abstract cost bound outside profile allowance")
    rows = value["states"]
    need(type(rows) is list and len(rows) == len(model.states), "complete state views required")
    views = []
    for row in rows:
        need(type(row) is dict and set(row) == {"state", "owner", "observation", "events"},
             "state view fields")
        need(type(row["state"]) is str and row["state"] in model.states, "state view name")
        need(type(row["owner"]) is int and row["owner"] in (0, 1), "state owner")
        obs = row["observation"]
        # Printable ASCII is the observation-label wire alphabet, not a budget.
        need(type(obs) is str and 0 < len(obs) <= limits.max_label_chars and all(32 <= ord(c) < 127 for c in obs),
             "printable observation label within caller allowance required")
        events = names(row["events"], model.events, "nonempty permitted event alphabet", True)
        views.append(StateView(row["state"], row["owner"], obs, events))
    need({s.state for s in views} == set(model.states), "duplicate or missing state view")
    if value["observation"] == "partial":
        signatures = {}
        for row in views:
            signature = row.owner, row.events if row.owner == 0 else ()
            need(signatures.setdefault(row.observation, signature) == signature,
                 "observation must reveal owner and enabled controller actions")
    costs = value["costs"]
    need(type(costs) is list and len(costs) == len(model.events), "complete event cost table required")
    charged = []
    for row in costs:
        need(type(row) is dict and set(row) == {"event", "units"}, "cost row fields")
        need(type(row["event"]) is str and row["event"] in model.events, "cost event")
        need(type(row["units"]) is int and 0 <= row["units"] <= limits.max_cost, "cost units outside profile allowance")
        charged.append((row["event"], row["units"]))
    need({e for e, _ in charged} == set(model.events), "duplicate or missing event cost")
    result = Profile(model.revision, value["observation"], bad,
                   tuple(sorted(views, key=lambda s: s.state)), tuple(sorted(charged)),
                   cost_bound, service, bound, policy)
    if getattr(model, "symmetries", ()):
        from observation_symmetry import profile_obligations
        profile_obligations(model, result)
    return result


def _limits(max_states, max_edges, max_work):
    for value in (max_states, max_edges, max_work):
        need(type(value) is int and value >= 0, "invalid observation checking limit")


def selected_limits(profile, max_states, max_edges, max_work):
    """Only version 1 selects its frozen compatibility allowances implicitly."""
    supplied = dict(max_states=max_states, max_edges=max_edges, max_work=max_work)
    base = LEGACY if profile.policy is None else profile.policy
    selected = {name: getattr(base, name) if value is None else value for name, value in supplied.items()}
    _limits(**selected)
    if profile.policy is None:
        need(all(v <= LEGACY.search_limits()[k] for k, v in selected.items()), 'version-1 observation allowance exceeded')
    else:
        need(selected == profile.policy.search_limits(), 'version-2 allowances must match explicit profile policy')
    return selected


def compile_game(model, profile, *, max_states=None, max_edges=None, max_work=None):
    """Build every reachable monitored node; limits raise Limit, never truncate.

Environment events are private physical choices. Controller event responses
expose class/reason before the next projected world. Rule identifiers are not
observations. Cost and response monitors add no secret controller inputs.
"""
    profile = parse_profile(profile.wire(), model)
    limits = selected_limits(profile, max_states, max_edges, max_work)
    max_states, max_edges, max_work = (limits[k] for k in ('max_states', 'max_edges', 'max_work'))
    views = {v.state: v for v in profile.states}
    costs = dict(profile.costs)
    work = 0

    def charge(n=1):
        nonlocal work
        work += n
        if work > max_work:
            raise Limit("observation compilation work bound")

    if getattr(model, "symmetries", ()):
        import symmetry2
        # Charge the complete state/event domain for each declared generator.
        charge(len(model.states) * len(model.events) * len(model.symmetries))
        symmetry2.check_obligations(model)
    # Check the complete source relation, including excluded protocol events.
    decisions = {}
    for state in model.states:
        for event in model.events:
            charge()
            decisions[state, event] = (model.decide(state, {}, event, {}) if type(model) is behavior2.Machine
                                       else model.decide(state, event, {}))
    invariant_bad = {s for s in model.states
                     if any(not (behavior2.holds(f, behavior2._Step(s, {}, None, {})) if type(model) is behavior2.Machine
                                 else f.value(s, {})) for _, f in model.invariants)}
    keys, index, nodes, metadata, transitions = [], {}, [], [], []
    marks = []
    edge_count = 0

    def intern(key):
        charge()
        if key not in index:
            if len(keys) >= max_states:
                raise Limit("observation compilation state bound")
            index[key] = len(keys)
            keys.append(key)
        return index[key]

    def advance(state, spent, elapsed, served, event, decision):
        return _advance(profile, costs, state, spent, elapsed, served, event, decision)

    initially_served = model.initial in profile.service_states
    root = intern(("world", model.initial, 0, 0, initially_served))
    for key in keys:
        charge()
        i = index[key]
        phase = key[0]
        if phase == "cost_exceeded":
            owner, obs, row = 1, {"phase": "cost_exceeded"}, [("hold", i)]
            is_bad = True
            info = dict(phase=phase)
        elif phase == "response":
            _, state, spent, elapsed, served, event = key
            decision = decisions[state, event]
            target = advance(state, spent, elapsed, served, event, decision)
            owner = 1
            obs = dict(phase="response", action=event, outcome=decision["class"], reason=decision["reason"])
            row = [("continue", intern(target))]
            # A failed service/cost obligation is marked on the following world.
            is_bad = False
            info = dict(phase=phase, state=state, event=event, spent=spent, elapsed=elapsed,
                        served=served, outcome=decision["class"], reason=decision["reason"])
        else:
            _, state, spent, elapsed, served = key
            view = views[state]
            owner, obs = view.owner, dict(phase="world", view=view.observation)
            row = []
            is_bad = (state in profile.bad_states or state in invariant_bad or
                      profile.response_bound is not None and not served and elapsed >= profile.response_bound)
            info = dict(phase=phase, state=state, spent=spent, elapsed=elapsed, served=served)
            for event in view.events:
                charge()
                decision = decisions[state, event]
                target_key = (("response", state, spent, elapsed, served, event) if owner == 0
                              else advance(state, spent, elapsed, served, event, decision))
                target = intern(target_key)
                row.append((event, target))
                transitions.append(dict(source=i, event=event, target=target,
                                        outcome=dict(decision), cost_units=costs[event]))
        if profile.observation == "perfect":
            obs["concrete_node"] = i
        edge_count += len(row)
        if edge_count > max_edges:
            raise Limit("observation compilation edge bound")
        nodes.append(dict(owner=owner, observation=canonical(obs), edges=[list(e) for e in row]))
        metadata.append(info)
        if is_bad:
            marks.append(i)

    arena = parse_arena(dict(schema="zeno-fcis/arena/1" if profile.policy is None else 'zeno-fcis/arena/2', observation=profile.observation,
                             roots=[root], objective=dict(kind="safety", states=marks), nodes=nodes), policy=profile.policy)
    return dict(arena=arena, nodes=metadata, transitions=transitions, work=work,
                excluded_events=[dict(state=v.state, events=sorted(set(model.events)-set(v.events)))
                                 for v in profile.states])

def _advance(profile, costs, state, spent, elapsed, served, event, decision):
    next_spent = spent + costs[event] if profile.max_cost is not None else 0
    if profile.max_cost is not None and next_spent > profile.max_cost:
        return ("cost_exceeded",)
    next_served = served or decision["state"] in profile.service_states
    next_elapsed = (min(elapsed + 1, profile.response_bound) if
                    profile.response_bound is not None and not served else elapsed)
    return ("world", decision["state"], next_spent, next_elapsed, next_served)


def _header(model, profile, limits):
    header = dict(schema="zal/observation-game-result/1" if profile.policy is None else 'zal/observation-game-result/2', model_revision=model.revision,
                  profile_revision=profile.revision, authority="none", limits=limits,
                  scope=dict(semantics="context-free finite ZAL model; declared environment only",
                             objective="sure safety", observation=profile.observation,
                             responses="controller action, outcome class and reason are observed",
                             environment="physical branch labels are hidden; target views are observed",
                             cost="declared abstract event units; no runtime or time bound",
                             completion="not claimed" if profile.response_bound is None else
                             "first service visit within the declared number of original model transitions"))
    if profile.policy is not None:
        header['resource_policy'] = profile.policy.wire()
    return header


def _adequacy(profile, arena):
    return dict(service_required=profile.response_bound is not None,
                controller_nodes=sum(n["owner"] == 0 for n in arena["nodes"]),
                bad_nodes=len(arena["objective"]["states"]))


def check(model, profile, *, max_states=LEGACY.max_states, max_edges=LEGACY.max_edges,
          max_work=LEGACY.max_work, seconds=LEGACY.solver_seconds):
    """The unchanged version-1 entry point, including its introspectable defaults."""
    need(profile.policy is None, 'version-2 generation requires check_with_policy')
    return _check(model, profile, max_states=max_states, max_edges=max_edges, max_work=max_work, seconds=seconds)


def check_with_policy(model, profile, *, policy):
    """Version 2 requires its caller's full policy; no smaller-profile defaults."""
    need(type(policy) is ResourcePolicy and profile.policy == policy, 'explicit matching version-2 policy required')
    return _check(model, profile, **policy.search_limits(), seconds=policy.solver_seconds)


def _check(model, profile, *, max_states, max_edges, max_work, seconds):
    """Independent backend certificate replay; no certificate for incomplete work."""
    profile = parse_profile(profile.wire(), model)
    limits = selected_limits(profile, max_states, max_edges, max_work)
    max_states, max_edges, max_work = (limits[k] for k in ('max_states', 'max_edges', 'max_work'))
    allowance = LEGACY.solver_seconds if profile.policy is None else profile.policy.solver_seconds
    seconds = allowance if seconds is None else seconds
    need(type(seconds) in (int, float) and 0 <= seconds <= allowance, 'solver allowance differs from profile policy')
    result = _header(model, profile, limits)
    try:
        # Compile and solve share the work allowance; the checker has its own
        # independently charged checker allowance from the same caller policy.
        compiled = compile_game(model, profile, max_states=max_states, max_edges=max_edges, max_work=max_work)
        budget = Budget(max_states, max_edges, max_work-compiled["work"], seconds)
        if getattr(model, "symmetries", ()):
            from observation_symmetry import solve as orbit_solve
            packet, symmetry = orbit_solve(model, compiled, budget)
        else:
            packet, symmetry = solve(compiled["arena"], budget), None
        if packet.get("status") == "UNKNOWN":
            result.update(status="UNKNOWN", stop=packet["stop"], work=compiled["work"]+packet["work"])
            return result
        verdict = check_certificate(packet, compiled["arena"], policy=profile.policy)
        if symmetry is not None: result["symmetry"] = symmetry
        result.update(status="CHECKED" if not verdict["losing_concrete_roots"] else "UNREALIZABLE",
                      packet=packet, verdict=verdict,
                      compilation={**compiled, "arena": compiled["arena"].wire()},
                      adequacy=_adequacy(profile, packet["game"]))
        return result
    except CheckerLimit as error:
        result.update(status='UNKNOWN', stop=str(error), checker_budget=error.record)
        return result
    except (ValueError, RecursionError) as error:
        result.update(status="UNKNOWN", stop=str(error) or "recursion bound")
        return result


def verify(model, profile, result):
    """Rebuild within the declared search allowance and independently check the certificate.

The bounded search is repeated to validate the admitted work allowance. The
certificate checker, not that repeated search, establishes the game verdict.
Neither work units nor the solver deadline measure native runtime resources.
"""
    profile = parse_profile(profile.wire(), model)
    need(type(result) is dict and result.get("schema") == ('zal/observation-game-result/1' if profile.policy is None else 'zal/observation-game-result/2'),
         "observation result schema")
    need(result.get("model_revision") == model.revision and result.get("profile_revision") == profile.revision,
         "stale observation subject")
    need(result.get("status") in ("CHECKED", "UNREALIZABLE"), "UNKNOWN is not a certificate")
    limits = result.get("limits")
    need(type(limits) is dict and set(limits) == {"max_states", "max_edges", "max_work"},
         "observation result limits")
    selected_limits(profile, **limits)
    header = _header(model, profile, limits)
    need(set(result) == set(header) | {"status", "packet", "verdict", "compilation", "adequacy"} | ({"symmetry"} if getattr(model, "symmetries", ()) else set())
         and all(canonical(result[k]) == canonical(v) for k, v in header.items()), "observation result scope mismatch")
    compiled = compile_game(model, profile, **limits)
    need(canonical(result.get("compilation")) == canonical({**compiled, "arena": compiled["arena"].wire()}),
         "observation adapter mismatch")
    budget = Budget(limits["max_states"], limits["max_edges"], limits["max_work"]-compiled["work"],
                    LEGACY.solver_seconds if profile.policy is None else profile.policy.solver_seconds)
    if getattr(model, "symmetries", ()):
        from observation_symmetry import solve as orbit_solve
        replay, symmetry = orbit_solve(model, compiled, budget)
        need(canonical(result.get("symmetry")) == canonical(symmetry), "observation symmetry evidence mismatch")
    else:
        replay = solve(compiled["arena"], budget)
    need(replay.get("status") != "UNKNOWN", "observation search allowance cannot reproduce completion")
    verdict = check_certificate(result["packet"], compiled["arena"], policy=profile.policy)
    expected = "CHECKED" if not verdict["losing_concrete_roots"] else "UNREALIZABLE"
    need(result["status"] == expected and canonical(result.get("verdict")) == canonical(verdict), "observation verdict mismatch")
    need(canonical(result["adequacy"]) == canonical(_adequacy(profile, compiled["arena"].wire())), "observation adequacy mismatch")
    return verdict
