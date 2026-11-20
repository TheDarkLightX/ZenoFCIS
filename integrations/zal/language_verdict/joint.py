"""Check the complete ordered menu and whole cards on issuer-named bindings."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import shift_family
import finite_program
import json
import shift_search
from language_io import Reader, decode, publish
from language_selection import canonical, digest
from problem_language import require
from language_offer import reason
from .grammar import IssuedGrammar, expanded
from .common import agree, artifact


def fill(skeleton, choices):
    """Instantiate the issued skeleton with independently emitted expressions."""
    if isinstance(skeleton, list):
        if skeleton[:1] == ["shared"]:
            return choices[skeleton[1]]
        return [fill(element, choices) for element in skeleton]
    if isinstance(skeleton, dict):
        return {key: fill(value, choices) for key, value in skeleton.items()}
    return skeleton


def shape(term):
    if term[0] in ("var", "const"):
        return 1, 1
    children = [shape(child) for child in term[1:]]
    return 1 + sum(n for n, _ in children), 1 + max(d for _, d in children)


def emitted(core, ports):
    tag = core[0]
    if tag == "port":
        path = ports[core[1]]["path"]
        if path[0] == "local":
            return ["var", path[1]]
        node = ["var", path[0]]
        for selector in path[1:]:
            node = ["get", node, ["const", selector]]
        return node
    if tag == "Int":
        return ["const", int(core[1])]
    return [tag, *(emitted(child, ports) for child in core[1:])]


def issued_encoder(base, axes, tables):
    encoder = deepcopy(base["encoder"])
    fields = encoder["expression"][1]["variables"][1]
    for axis in axes:
        name = axis["from"]
        values = tables[name]
        agree(set(values) == {str(k) for k in axis["keys"]} and
              all(type(v) is int and v in axis["image"] for v in values.values()), "unissued encoder table")
        selector = ["get", ["get", ["var", "x"], ["const", "variables"]], ["const", name]]
        tree = ["const", "no-table-entry"]
        for k in reversed(axis["keys"]):
            tree = ["if", ["eq", selector, ["const", k]], ["const", values[str(k)]], tree]
        fields[axis["to"]] = tree
    return encoder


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
    for pin in adapter["dependencies"]:
        _, raw = reader.get(origin, pin, raw=True)
        agree(artifact(directory / prefix / pin["path"]) == raw, "joint dependency differs from issue")
    agree(lowerings["schema"] == "zal/language-lowering/1" and
          issued_holes.keys() == decoder["menus"].keys() == lowerings["menus"].keys(),
          "joint menu differs from issued holes")
    lowerings = lowerings["menus"]
    issued_grammar = IssuedGrammar(language, kinds)
    total = sum(issued_grammar.shells)
    agree(total > 0 and total ** len(issued_holes) <= min(limits["roots"], template["fold_allowance"]["value"]),
          "joint menu exceeds issued grammar allocation")
    choices = {}
    for hole, issued in issued_holes.items():
        menu = decoder["menus"][hole]
        mapping = lowerings[hole]
        require(len(menu) == len(mapping) == total, f"joint menu length differs at hole {hole}", "trusted-disagreement")
        choices[hole] = {}
        for rank, (row, entry) in enumerate(zip(mapping, menu), 1):
            term = issued_grammar.term(rank)
            core = expanded(term, language, limits)
            expr = emitted(core, issued)
            label = f"term-{rank}-{digest(canonical(expr))}"
            agree(canonical(row) == canonical({"rank":rank, "surface":term, "core":core}),
                  f"joint syntax differs at hole {hole}, rank {rank}")
            agree(canonical(entry) == canonical({"text":label, "expression":expr}),
                  f"joint port binding differs at hole {hole}, rank {rank}")
            nodes, depth = shape(expr)
            agree(nodes <= limits["expanded_nodes"] and depth <= limits["expanded_depth"],
                  "joint expression exceeds issued expansion allocation")
            choices[hole][label] = expr
    pins = {p["path"]: p["sha256"] for p in adapter["dependencies"]}
    value_keys = {role: pins[name] for role, name in template["values"].items()}
    expected["decoder"]["menus"] = {h: [{"text": label, "expression": expr} for label, expr in options.items()]
                                     for h, options in choices.items()}
    agree(canonical(request) == canonical(expected), "joint request differs from issued roles or test")
    return expected, choices, origin, template, value_keys


def check_cards(request, choices, proposals, directory, recorded, origin, template, value_keys):
    """Check the actual whole card and each binding with the family judge."""
    import behavior2
    import shift_family_card as cards
    reader = Reader(origin.parent)
    base_path, base = reader.get(origin, template["base"])
    endpoints = {role: reader.get(base_path, {k: base[role][k] for k in ("path", "sha256")}, raw=True)[1]
                 for role in ("source", "target")}
    source = endpoints["source"]
    role_files = {role: reader.get(origin, {"path": name, "sha256": value_keys[role]}, raw=True)[1]
                  for role, name in template["values"].items()}
    sets = {role: decode(raw)["values"] for role, raw in role_files.items()}
    replay_bindings = {canonical(binding) for binding in sets["replay_held_out"]}
    agree(all(canonical(binding) in replay_bindings for binding in sets["held_out"]),
          "replay role omits an issued held-out binding")
    endpoint = base["source"]
    if endpoint["kind"] == cards.TEMPLATE_KIND:
        parsed = behavior2.parse_template(source.decode("ascii"), endpoint.get("syntax", "symbolic"))
        models = [cards.bound_bindings(parsed, bindings) for bindings in sets["development"] + sets["held_out"]]
    else:
        models = [behavior2.parse_any(source.decode("ascii"), endpoint.get("syntax", "symbolic"))]
    axes = []
    for axis in template["encoder_axes"]:
        values = {k for m in models for v in m.variables if v.name == axis["from"] for k in range(v.low, v.high + 1)}
        agree(bool(values), "missing issued encoder keys")
        axes.append(dict(axis, keys=sorted(values)))
    agree(len(proposals) <= template["replay_allowance"]["value"], "joint replay allowance")
    names = [Path(r["card"]).name for r in proposals]
    agree(len(set(names)) == len(names), "duplicate whole-card witness")
    checked_cards = []
    for replay in proposals:
        relative = Path("judge/replay-cards") / Path(replay["card"]).name
        card_bytes = artifact(directory / relative)
        agree(digest(card_bytes) == replay["card_sha256"], "joint card digest differs")
        card = decode(card_bytes)
        design = replay["design"]
        selected = design["choices"]
        agree(selected.keys() == choices.keys() and all(label in choices[h] for h, label in selected.items()),
              "replayed card names an unissued choice")
        decoder = request["decoder"]
        expression = fill(decoder["skeleton"], {h: choices[h][label] for h, label in selected.items()})
        agree(canonical(card["decoder"]["program"]["expression"]) == canonical(expression),
              "replayed card decoder differs from selected syntax")
        expected = deepcopy(base)
        agree(set(design["tables"]) == {a["from"] for a in axes}, "unissued encoder axes")
        encoder = issued_encoder(expected, axes, design["tables"])
        expected.update(id=relative.stem, encoder=encoder,
                        decoder={"interface": decoder["interface"], "program": {
                            "schema": finite_program.PROFILE, "expression": expression}})
        for role in ("source", "target"):
            local = Path(request["base"]["path"]).parent / expected[role]["path"]
            expected[role]["path"] = str(recorded / local)
        agree(canonical(expected) == canonical(card), "whole card differs from issued base or encoder")
        with TemporaryDirectory() as temp:
            # The direct judge and the published binding lists use the same
            # issuer snapshots, even when staged files move during a check.
            scratch = Path(temp)
            for role, raw in endpoints.items():
                path = scratch / role
                path.write_bytes(raw)
                expected[role]["path"] = str(path)
            for role, raw in role_files.items():
                (scratch / role).write_bytes(raw)
            candidate = scratch / "card.json"
            publish(candidate, expected)
            direct = shift_family.check_path(candidate, development=scratch / "development",
                held_out=scratch / "replay_held_out", budget_work=template["replay_budget_work"]["value"],
                machine_row_allowance=template["machine_row_allowance"]["value"], out=Path(temp) / "check",
                witness_mode="first-k", witnesses=shift_search.REPLAY_WITNESSES)
        for role, issued_role in (("development", "development"), ("held_out", "replay_held_out")):
            agree(canonical([r["bindings"] for r in direct[role]]) == canonical(sets[issued_role]),
                  "whole-card judge changed the issued bindings")
        outcomes = direct["development"] + direct["held_out"]
        checked = {json.dumps(i["bindings"], sort_keys=True, separators=(",", ":"), ensure_ascii=True): i["verdict"] for i in outcomes}
        reports = {k: v["verdict"] for k,v in replay["bindings"].items()}
        card_status = ("Refuted" if "Refuted" in checked.values() else
                       "Found" if checked and all(v == "Found" for v in checked.values()) else "Unknown")
        agrees = bool(outcomes) and all(i["verdict"] == "Found" and
                   (i.get("coverage") or {}).get("completed") is True for i in outcomes)
        agree(checked == reports and replay["status"] == direct["status"] == card_status and replay["agrees"] is agrees,
              "whole-card replay differs at issued bindings")
        checked_cards.append({"card": str(directory / relative), "card_sha256": digest(card_bytes),
                              "status": card_status, "agrees": agrees, "bindings": checked})
    return checked_cards


def judge_joint(owner, task, language, directory, limits, saved=None):
    request, choices, origin, template, value_keys = menu_check(owner, task, language, directory, limits)
    if saved and "plan" in saved:
        # v1 search diagnostics included floating-point timings. Only identified
        # card proposals are read from this file, with the same verifier below.
        result = json.loads(artifact(directory / "judge/result.json"), parse_float=str)
    else:
        result = decode(artifact(directory / "judge/proposal.json"))
    agree(result["request"]["sha256"] == digest(canonical(request)) and
          {role: v["sha256"] for role, v in result["value_sets"].items()} == value_keys,
          "joint fold input differs from issued request or bindings")
    recorded = directory.absolute()
    if saved and "plan" in saved:  # pre-2.8 archive locations
        recorded = Path(saved["plan"]["request"]["path"]).parent
    replays = check_cards(request, choices, result["replays"], directory, recorded, origin, template, value_keys)
    found = any(r["agrees"] for r in replays)
    agree(found == (result["status"] == "Found"), "joint fold differs from original whole-card replay")
    answer = {"task":task["id"], "status":"found" if found else "unknown", "replays":replays}
    if not found and result["status"] == "Refuted":
        answer.update(status="not-offered", reason=reason("certified-empty"))
    if saved is not None:
        status = "not-offered" if saved["status"] == "certified-empty" else saved["status"]
        agree(status == answer["status"], "joint status differs on replay")
        agree([r["card_sha256"] for r in saved.get("replays", [])] == [r["card_sha256"] for r in replays],
              "joint card selection differs on replay")
    return answer
