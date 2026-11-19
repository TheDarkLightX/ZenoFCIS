"""Check the complete ordered menu and whole cards on issuer-named bindings."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import shift_family
import shift_joint
import shift_search
from language_io import Reader, decode, publish, replay_card
from language_selection import canonical, digest
from problem_language import Refusal, chart, require, syntax_rank
from .common import agree, artifact


def matches_binding(core, emitted, issued):
    """Match the native tree against the independently checked, indexed expansion."""
    tag = core[0]
    if tag == "port":
        path = issued[core[1]]["path"]
        if path[0] == "local":
            return emitted == ["var", path[1]]
        # Peel the selectors off the native tree in reverse. The authority is
        # the path in the pinned hole-ports document, independent of emission.
        for selector in reversed(path[1:]):
            if not (type(emitted) is list and len(emitted) == 3 and emitted[0] == "get"
                    and emitted[2] == ["const", selector]):
                return False
            emitted = emitted[1]
        return emitted == ["var", path[0]]
    if tag == "Int":
        return (type(emitted) is list and len(emitted) == 2 and emitted[0] == "const"
                and type(emitted[1]) is int and emitted[1] == int(core[1]))
    return (type(emitted) is list and len(emitted) == len(core) and emitted[0] == tag
            and all(matches_binding(child, actual, issued) for child, actual in zip(core[1:], emitted[1:])))


def matches_surface(term, core, bodies, actuals=()):
    """Read a reported call against a bounded core without emitting another tree."""
    tag = term[0]
    if tag == "call":
        return matches_surface(bodies[term[1]], core, bodies, term[2:])
    if tag == "arg":
        # A definition has indexed formals and no calls to other words.
        return matches_surface(actuals[term[1]], core, bodies)
    if tag == "port":
        return (len(term) == len(core) == 2 and core[0] == "port" and
                type(term[1]) is int and type(core[1]) is int and term[1] == core[1])
    if tag == "Int":
        return term == core
    return (tag == core[0] and len(term) == len(core)
            and all(matches_surface(child, other, bodies, actuals)
                    for child, other in zip(term[1:], core[1:])))


def matches_card(skeleton, actual, choices):
    """Check the judged decoder against the issued skeleton at every hole."""
    if isinstance(skeleton, list) and skeleton[:1] == ["shared"]:
        return canonical(choices[skeleton[1]]) == canonical(actual)
    if type(actual) is not type(skeleton):
        return False
    if isinstance(skeleton, list):
        return len(skeleton) == len(actual) and all(
            matches_card(a, b, choices) for a, b in zip(skeleton, actual))
    if isinstance(skeleton, dict):
        return actual.keys() == skeleton.keys() and all(
            matches_card(v, actual[k], choices) for k, v in skeleton.items())
    return skeleton == actual


def shape(term):
    if term[0] in ("var", "const"):
        return 1, 1
    children = [shape(child) for child in term[1:]]
    return 1 + sum(n for n, _ in children), 1 + max(d for _, d in children)


def menu_check(owner, task, language, directory, limits):
    adapter = task["adapter"]
    reader = Reader(owner.parent)
    origin, template = reader.get(owner, adapter["request_template"])
    _, holes = reader.get(owner, adapter["hole_ports"])
    request = decode(artifact(directory / "language-request.json"))
    lowerings = decode(artifact(directory / "lowering.json"))
    issued_holes = holes["holes"]
    decoder = request["decoder"]
    kinds = [p["domain"]["kind"] for p in task["ports"]]
    expected = deepcopy(template)
    # Earlier archives staged inputs beside the request. Either layout must
    # bind the same bytes in every role, including the replay-only bindings.
    prefix = Path("inputs") if request["base"]["path"] == "inputs/" + template["base"]["path"] else Path()
    expected["base"]["path"] = str(prefix / template["base"]["path"])
    expected["values"] = {role: str(prefix / name) for role, name in template["values"].items()}
    expected["decoder"]["menus"] = decoder["menus"]
    agree(canonical(request) == canonical(expected), "joint request differs from issued roles or test")
    for pin in adapter["dependencies"]:
        _, raw = reader.get(origin, pin, raw=True)
        agree(artifact(directory / prefix / pin["path"]) == raw, "joint dependency differs from issue")
    agree(lowerings["schema"] == "zal/language-lowering/1" and
          issued_holes.keys() == decoder["menus"].keys() == lowerings["menus"].keys(),
          "joint menu differs from issued holes")
    lowerings = lowerings["menus"]
    grammar = language["grammar"]
    count, _ = chart(language, kinds)
    total = sum(count(grammar["start"], n) for n in range(1, grammar["surface_nodes"] + 1))
    agree(total > 0 and total ** len(issued_holes) <= min(limits["roots"], template["fold_allowance"]["value"]),
          "joint menu exceeds issued grammar allocation")
    bodies = {d["id"]: d["body"] for d in language["definitions"]}
    choices = {}
    for hole, issued in issued_holes.items():
        menu = decoder["menus"][hole]
        mapping = lowerings[hole]
        require(len(menu) == len(mapping) == total, f"joint menu length differs at hole {hole}", "trusted-disagreement")
        choices[hole] = {}
        for rank, (row, entry) in enumerate(zip(mapping, menu), 1):
            label = f"term-{rank}-{digest(canonical(entry['expression']))}"
            require(type(row["rank"]) is int and rank == row["rank"] == syntax_rank(language, kinds, row["surface"])
                    and entry["text"] == label
                    and matches_surface(row["surface"], row["core"], bodies),
                    f"joint syntax differs at hole {hole}, rank {rank}", "trusted-disagreement")
            nodes, depth = shape(entry["expression"])
            agree(nodes <= limits["expanded_nodes"] and depth <= limits["expanded_depth"],
                  "joint expression exceeds issued expansion allocation")
            choices[hole][label] = entry["expression"]
            require(matches_binding(row["core"], entry["expression"], issued),
                    f"joint port binding differs at hole {hole}, rank {row['rank']}", "trusted-disagreement")
    pins = {p["path"]: p["sha256"] for p in adapter["dependencies"]}
    value_keys = {role: pins[name] for role, name in template["values"].items()}
    return request, choices, origin, template, value_keys


def check_cards(request, choices, row, directory, origin, template):
    """Check the actual whole card and each binding with the family judge."""
    admitted = shift_joint.admit(directory / "language-request.json")
    recorded = Path(row["plan"]["request"]["path"]).parent
    for replay in row["replays"]:
        relative, card = replay_card(replay, recorded, directory)
        design = replay["design"]
        selected = design["choices"]
        agree(selected.keys() == choices.keys() and all(label in choices[h] for h, label in selected.items()),
              "replayed card names an unissued choice")
        decoder = request["decoder"]
        agree(card["decoder"]["interface"] == decoder["interface"] and
              matches_card(decoder["skeleton"], card["decoder"]["program"]["expression"],
                           {h: choices[h][label] for h, label in selected.items()}),
              "replayed card decoder differs from selected syntax")
        tables = []
        for axis in admitted["axes"]:
            table = design["tables"][axis["from"]]
            agree(set(table) == {str(k) for k in axis["keys"]} and
                  all(type(v) is int and v in axis["image"] for v in table.values()), "unissued encoder table")
            tables.append([table[str(k)] for k in axis["keys"]])
        expected = decode(admitted["base_raw"])
        expected.update(id=card["id"], encoder=shift_joint.encoder_with(admitted, tables),
                        decoder={"interface": decoder["interface"], "program": {
                            "schema": shift_joint.program.PROFILE, "expression": card["decoder"]["program"]["expression"]}})
        for role in ("source", "target"):
            local = Path(request["base"]["path"]).parent / expected[role]["path"]
            expected[role]["path"] = str(recorded / local)
        agree(canonical(expected) == canonical(card), "whole card differs from issued base or encoder")
        with TemporaryDirectory() as temp:
            # The replay judge opens the issuer endpoints and ordered role files.
            issuer_base = origin.parent / template["base"]["path"]
            for role in ("source", "target"):
                card[role]["path"] = str(issuer_base.parent / decode(admitted["base_raw"])[role]["path"])
            candidate = Path(temp) / relative.name
            publish(candidate, card)
            direct = shift_family.check_path(candidate, development=origin.parent / template["values"]["development"],
                held_out=origin.parent / template["values"]["replay_held_out"], budget_work=admitted["replay_budget_work"],
                machine_row_allowance=admitted["machine_row_allowance"], out=Path(temp) / "check",
                witness_mode="first-k", witnesses=shift_search.REPLAY_WITNESSES)
        checked = {shift_joint.canonical(i["bindings"]): (i["verdict"], i["work"])
                   for i in direct["development"] + direct["held_out"]}
        reported = {k: (v["verdict"], v["work"]) for k, v in replay["bindings"].items()}
        search_bindings = {shift_joint.canonical(b) for b in row["plan"]["J"]}
        found = {shift_joint.canonical(i["bindings"]) for i in direct["development"] + direct["held_out"]
                 if i["verdict"] == "Found" and (i.get("coverage") or {}).get("completed") is True}
        at_j = search_bindings <= found and all(replay["bindings"][k]["predicted"] == checked[k][1]
                                                 for k in search_bindings)
        agree(replay["agrees_at_J"] is at_j and replay["agrees"] is (at_j and found == set(checked)),
              "joint agreement differs on original bindings")
        agree(canonical(checked) == canonical(reported) and replay["status"] == direct["status"],
              "whole-card replay differs at issued bindings")


def judge_joint(owner, task, language, directory, limits, saved=None):
    request, choices, origin, template, value_keys = menu_check(owner, task, language, directory, limits)
    path = directory / "language-request.json"
    with TemporaryDirectory() as temp:
        try:
            plan = shift_joint.plan_path(path)
            out = directory / "judge" if saved is None else Path(temp) / "judge"
            result = shift_joint.search_path(path, out=out)
        except (OSError, ValueError) as error:
            raise Refusal(str(error), "outside-profile") from error
        request_key = digest(canonical(request))
        agree(plan["request"]["sha256"] == result["request"]["sha256"] == request_key and
              {role: v["sha256"] for role, v in result["value_sets"].items()} == value_keys,
              "joint fold input differs from issued request or bindings")
        replay = any(r["status"] == "Found" and r["agrees"] for r in result["replays"])
        if result["status"] == "Found":
            agree(replay and result["evaluation"]["exists"], "joint fold has no qualifying whole-card replay")
        if result["status"] == "Refuted":
            agree(not replay and result["evaluation"]["exists"] is False, "joint absence differs from conditioned fold")
        status = {"Found": "found", "Refuted": "certified-empty",
                  "Unknown": "unknown"}[result["status"]]
        row = {"task": task["id"], "status": status, "scope": result["scope"], "evaluation": result["evaluation"],
               "cost": result["judge_calls"], "plan": plan, "replays": result["replays"]}
        if saved is None:
            publish(directory / "plan.json", plan)
        else:
            agree(canonical({k:v for k,v in saved["plan"].items() if k != "request"}) ==
                  canonical({k:v for k,v in plan.items() if k != "request"}), "joint plan differs from issue")
            for field in ("status", "scope", "evaluation", "cost"):
                agree(canonical(saved[field]) == canonical(row[field]), f"joint {field} differs on replay")
            def replay_claims(value):
                return [{k: v for k, v in replay.items() if k not in ("card", "card_sha256")} for replay in value["replays"]]
            agree(canonical(replay_claims(saved)) == canonical(replay_claims(row)), "joint replay selection or binding claims differ")
            row = saved
        check_cards(request, choices, row, directory, origin, template)
        return row
