"""Decide a scalar candidate: the rank-th term on every issued table row."""
from .grammar import IssuedGrammar, expanded, nodes, observation
from .wire import require


def scalar_check(context, task, language, candidate):
    """qualifies when the rank-th typed term equals the pinned table on every row."""
    require(type(candidate) is dict and set(candidate) <= {"task", "rank"},
            "scalar candidate carries unissued fields", "malformed")
    require(candidate.get("task") == task["id"], "candidate belongs to another task")
    rows, table, output = task["_rows"], task["_table"], task["output"]
    kinds = [d["kind"] for d in task["domain"]]
    rank = candidate.get("rank")
    def confirmed(ordinals):
        return [{"ordinal": i, "input": list(rows[i]), "required": table[i]} for i in ordinals]

    if rank is None:
        return "no-verdict", {"task": task["id"], "class": "open", "reason": "no checked scalar witness",
                              "confirmed": confirmed(task["adapter"]["initial_ordinals"])}
    require(type(rank) is int and not isinstance(rank, bool) and 1 <= rank,
            "candidate rank is not a positive ordinal")
    grammar = IssuedGrammar(language, kinds)
    total = sum(grammar.shells)
    require(rank <= min(total, context["limits"]["roots"]),
            "no checked scalar witness", "open")
    root = grammar.term(rank)
    core = expanded(root, language, context["limits"])
    lowest = None
    for ordinal, (row, required) in enumerate(zip(rows, table)):
        tag, actual = observation(core, row, output)
        if tag != "value" or actual != required:
            lowest = {"ordinal": ordinal, "inputs": {p["name"]: v for p, v in
                                                   zip(task["ports"], row)},
                      "required": required,
                      "observed": {"tag": tag, "value": actual}}
            break
    evidence = {"task": task["id"], "rank": rank, "surface": root,
                "surface_size": nodes(root), "expanded": core,
                "expanded_nodes": nodes(core), "rows": len(rows)}
    evidence["confirmed"] = confirmed(range(lowest["ordinal"] if lowest is not None else len(rows)))
    if lowest is not None:
        return "candidate-term-refuted", {**evidence, "lowest_failing_row": lowest}
    return "qualified", evidence
