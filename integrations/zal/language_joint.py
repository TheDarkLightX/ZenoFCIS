"""Emit the menus of a pinned joint request and collect its candidate designs.

The producer stages the issued dependencies, writes a request whose menus are
the language's terms under the issued projections, and asks the search engine
for designs. It returns only what the standalone check re-derives and judges
itself: {"task", "designs"} where each design is {"choices", "tables"}.
"""
from copy import deepcopy
from pathlib import Path

import shift_joint

from language_io import atomic_bytes, publish
from language_verdict.joint import emitted
from language_verdict.wire import Refusal, Stopped, canonical, digest, require
from problem_language import expand, terms


def joint(task, language, directory, limits):
    directory.mkdir(exist_ok=True)
    issued = task["_joint"]
    request = deepcopy(issued["request"])
    decoder = request["decoder"]
    # Leave the pinned base and its endpoint-relative paths byte-identical.
    inputs = Path("inputs")
    request["base"]["path"] = str(inputs / issued["request"]["base"]["path"])
    request["values"] = {role: str(inputs / name)
                         for role, name in issued["request"]["values"].items()}
    for name, data in issued["content"].items():
        path = directory / inputs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_bytes(path, data)
    kinds = [port["domain"]["kind"] for port in task["ports"]]
    count = 1
    for hole, ports in sorted(issued["projections"].items()):
        menu = []
        for rank, node in enumerate(terms(language, kinds, limits["roots"]), 1):
            core = expand(node, language, limits["expanded_nodes"], limits["expanded_depth"])
            expression = emitted(core, ports)
            menu.append({"text": f"term-{rank}-{digest(canonical(expression))}",
                         "expression": expression})
        require(bool(menu), "empty generated joint menu", "outside-profile")
        count *= len(menu)
        if count > limits["roots"] or count > request["fold_allowance"]["value"]:
            raise Stopped("raw joint grammar product exceeds allocation")
        decoder["menus"][hole] = menu
    publish(directory / "language-request.json", request)


def propose_cards(directory, task_id):
    """Ask the joint engine for designs; keep only what the check re-derives."""
    try:
        path = directory / "language-request.json"
        publish(directory / "plan.json", shift_joint.plan_path(path))
        raw = shift_joint.search_path(path, out=directory / "judge")
    except Stopped:
        raise
    except (ValueError, OSError) as error:
        raise Refusal(str(error), "outside-profile") from error
    publish(directory / "judge/proposal.json",
            {k: raw[k] for k in ("request", "value_sets", "replays", "status")})
    designs = []
    for replay in raw["replays"]:
        design = replay["design"]
        designs.append({"choices": design["choices"], "tables": design["tables"]})
    return {"task": task_id, "designs": designs}
