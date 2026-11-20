"""The contextual single-call credit policy and comparison over frozen rows."""
from language_offer import refuse
from itertools import product

import finite_program
from problem_language import (KINDS, MAX_EXPANDED_DEPTH, MAX_EXPANDED_NODES,
                              Stopped, call_sites, children, expand, observe, require)

POLICY = "contextual-single-call/1"


def stripped(language):
    return {**language, "definitions": []}


def credit_receipt(status, reason, work=0, **evidence):
    return {"policy": POLICY, "status": status, "reason": reason, "work": work,
            "used_calls": [], "forbidden_wirings": {}, "collision_pairs": [],
            "intervention_rows": [], **evidence}


def audit(language, root, kinds, rows, target, work, limits=None, *, issued_literals):
    refuse("scalar credit")


def _experimental_audit(language, root, kinds, rows, target, work, limits=None, *, issued_literals):
    meter = finite_program.Work(work)
    definitions = {d["id"]: d for d in language["definitions"]}
    caps = (limits["expanded_nodes"], limits["expanded_depth"]) if limits else (
        # Regression calls without an issue use the native common profile.
        MAX_EXPANDED_NODES, MAX_EXPANDED_DEPTH,
    )
    forbidden, pairs, interventions = {}, [], []
    sites = list(call_sites(root))

    def finish(status, reason):
        return credit_receipt(status, reason, meter.used, used_calls=sites, forbidden_wirings=forbidden,
                              collision_pairs=pairs, intervention_rows=interventions)

    def vector(expression):
        lowered = expand(expression, language, *caps)
        return [observe(lowered, row, meter=meter) for row in rows]

    def intervene(node, word):
        if node[:2] == ["call", word]:
            return ["neutral", definitions[word]["result"]]
        tag = node[:2] if node[0] == "call" else node[:1]
        return [*tag, *(intervene(c, word) for c in children(node))] if children(node) else node

    if len(rows) != len(target) or not rows or any(t[0] != "value" for t in target):
        return finish("credit-unknown", "incomplete-protected-target")
    leaves = {k: [["port", i] for i, kind in enumerate(kinds) if kind == k] for k in KINDS}
    leaves["Int"].extend(issued_literals)
    output_kind = "Bool" if type(target[0][1]) is bool else "Int"
    used_words = dict.fromkeys(site["word"] for site in sites)
    if not used_words:
        return finish("credit-refused", "no-generated-use")
    try:
        for word in used_words:
            d = definitions[word]
            if d["result"] != output_kind:
                continue
            for actuals in product(*(leaves[k] for k in d["args"])):
                term = expand(["call", word, *actuals], language, *caps)
                if all(observe(term, row, meter=meter) == value for row, value in zip(rows, target)):
                    forbidden.setdefault(word, []).append(list(actuals))
        if forbidden:
            return finish("credit-refused", "direct-restatement")
        if all(t == target[0] for t in target):
            return finish("credit-refused", "constant-answer")
        for site in sites:
            term = ["call", site["word"], *site["actuals"]]
            first = {}
            for n, observation in enumerate(vector(term)):
                i = first.setdefault(observation, n)
                if target[i] != target[n]:
                    pairs.append({"word": site["word"], "path": site["path"], "rows": [i, n],
                                  "observation": observation, "targets": [target[i], target[n]]})
                    break
            else:
                return finish("credit-refused", "call-value-can-encode-answer")
        for word in used_words:
            for n, value in enumerate(vector(intervene(root, word))):
                if value != target[n]:
                    interventions.append({"word": word, "row": n, "ablated": value,
                                          "target": target[n]})
                    break
            else:
                return finish("credit-refused", "dead-generated-use")
    except (finite_program.BudgetStop, Stopped):
        return finish("credit-unknown", "audit-budget")
    return finish("live", "all-uses-incomplete-and-live")


def qualifies(row):
    return row["status"] == "found"


def margin(candidate, rival):
    if not qualifies(candidate):
        return False
    if not qualifies(rival):
        return True
    return (candidate["native_work"] < rival["native_work"] and all(
        candidate["cost"][k] <= rival["cost"][k] for k in ("labels", "capture", "verifier")))


def score_comparison(task_ids, families, arms, eligible):
    refuse("transfer scoring")


def _experimental_score_comparison(task_ids, families, arms, eligible):
    """Derive all denominators and preservation checks from the frozen manifest."""
    require(len(task_ids) == len(set(task_ids)) and set(families) == set(task_ids)
            and set(eligible) <= set(task_ids), "comparison manifest mismatch")
    known = {"found", "certified-empty", "refuted", "stopped", "unknown"}
    require(set(arms) == {"generated", "base", "random", "first_random", "greedy"},
            "comparison arms mismatch")
    for name, arm in arms.items():
        require(set(arm) == set(task_ids) and all(row["status"] in known for row in arm.values()),
                f"{name}: missing or invalid comparison result")
    generated = arms["generated"]
    scores = {}
    for name, arm in arms.items():
        if name == "generated":
            continue
        losses, gains, net, newly = [], [], 0, 0
        joint_saving = None
        for t in eligible:
            g, r = generated[t], arm[t]
            if qualifies(r) and not qualifies(g):
                losses.append(t)
            if qualifies(g) and qualifies(r) and "plan" in g:
                # One instance is a judge invocation at one binding. Fold cost,
                # scalar learner work and experimental scalar credit have other units.
                units = ("probe_instances", "replay_instances")
                joint_saving = (joint_saving or 0) + sum(r["cost"][k] - g["cost"][k] for k in units)
                continue
            credited = g.get("credit", {}).get("status") == "credited"
            if credited and margin(g, r):
                gains.append(t)
                newly += not qualifies(r)
            if qualifies(g) and qualifies(r):
                saving = r["native_work"] - g["native_work"]
                net += saving if saving <= 0 or (credited and margin(g, r)) else 0
        scores[name] = {"lost": losses, "credited_gains": gains, "credited_new": newly,
                        "net_native_work_saved": net}
        if joint_saving is not None:
            scores[name]["net_joint_instances_saved"] = joint_saving
    family_set = set(families.values())
    passed = bool(family_set) and all(not s["lost"] and
        {families[t] for t in s["credited_gains"]} == family_set
        and (s["credited_new"] or s["net_native_work_saved"] > 0) for s in scores.values())
    return {"status": "transfer-supported" if passed else "transfer-not-demonstrated",
            "raw_denominator": len(task_ids), "eligible_denominator": len(eligible),
            "qualified_raw": {name: sum(map(qualifies, arm.values())) for name, arm in arms.items()},
            "qualified_eligible": {name: sum(qualifies(arm[t]) for t in eligible)
                                   for name, arm in arms.items()},
            "rivals": scores}
