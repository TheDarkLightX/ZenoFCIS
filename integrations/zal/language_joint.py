"""Emit only the menus of a pinned native joint request."""
from pathlib import Path
from copy import deepcopy

import behavior2
import shift_family_card as cards
import shift_joint
import shift_search

from language_io import atomic_bytes, decode, path_parts, publish
from language_selection import canonical, digest
from problem_language import Refusal, Stopped, domain_values, expand, fields, native_expr, require, syntax_rank, terms


def binding_sites(tree):
    sites = {}

    def visit(node, path=(), scope=None):
        scope = {} if scope is None else scope
        if node[0] == "shared":
            sites.setdefault(node[1], []).append(scope)
        elif node[0] not in {"const", "var", "param"}:
            for index, child in shift_search.children(node):
                child_scope = scope
                if node[0] == "let" and index == 3:
                    require(node[1] not in scope and node[1] not in ("x", "z"),
                            "shadowed decoder local", "policy-refused")
                    child_scope = {**scope, node[1]: (path, node[2])}
                visit(child, (*path, index), child_scope)

    visit(tree)
    return sites


def projection(entry, scopes, interface, variables, domain):
    path, kind = entry["path"], entry["kind"]
    require(type(path) is list and path and all(type(x) is str for x in path),
            "invalid joint projection", "policy-refused")
    if path[0] == "local":
        require(len(path) == 2 and all(path[1] in s for s in scopes),
                "local projection must resolve at every shared occurrence", "policy-refused")
        binders = [s[path[1]] for s in scopes]
        require(all(b[0] == binders[0][0] for b in binders),
                "shared local resolves to different binders", "policy-refused")
        term = binders[0][1]
        expr = ["var", path[1]]
    else:
        require(len(path) == 3 and path[1] == "variables", "nonpublic machine projection", "policy-refused")
        term = expr = ["get", ["get", ["var", path[0]], ["const", "variables"]], ["const", path[2]]]

    if term[:1] == ["const"] and type(term[1]) in (bool, int):
        actual = "Bool" if type(term[1]) is bool else "Int"
        low = high = term[1]
    else:
        bounds = next((bounds for root in shift_joint.INTERFACES[interface]
                       for name, bounds in variables[root].items()
                       if term == ["get", ["get", ["var", root], ["const", "variables"]], ["const", name]]), None)
        require(bounds is not None, "unissued projection or local initializer", "policy-refused")
        actual, (low, high) = "Int", bounds
    require(actual == kind, "wrong joint projection sort", "policy-refused")
    allowed = domain_values(domain)
    require(low in allowed and high in allowed,
            f"joint projection {path} supplies {low}..{high} outside declared {domain}", "outside-profile")
    return expr


def variable_ranges(endpoint, raw, bindings):
    if endpoint["kind"] == cards.TEMPLATE_KIND:
        template = behavior2.parse_template(raw.decode("ascii"), endpoint.get("syntax", "symbolic"))
        models = (cards.bound_bindings(template, binding) for binding in bindings)
    elif endpoint["kind"] == "zal-model":
        models = [behavior2.parse_any(raw.decode("ascii"), endpoint.get("syntax", "symbolic"))]
    else:
        return {}
    ranges = {}
    for model in models:
        for v in getattr(model, "variables", ()):
            low, high = ranges.get(v.name, (v.low, v.high))
            ranges[v.name] = min(low, v.low), max(high, v.high)
    return ranges


def read_task(reader, owner, adapter, ports):
    fields(adapter, "kind request_template hole_ports dependencies", "joint adapter")
    request_path, request = reader.get(owner, adapter["request_template"])
    # Validate the joint judge's named allocations before opening any session.
    for field in ("fold_allowance", "card_allowance", "replay_allowance", "budget_work",
                  "replay_budget_work", "machine_row_allowance"):
        try:
            shift_search.named_value(request.get(field), field.replace("_", " "))
        except ValueError as error:
            raise Refusal(str(error), "malformed") from error
    _, hole_ports = reader.get(owner, adapter["hole_ports"])
    fields(hole_ports, "schema holes", "hole ports")
    require(hole_ports["schema"] == "zal/language-hole-ports/1", "hole-port profile")
    require(type(adapter["dependencies"]) is list, "joint dependency list")
    content = {}
    for pin in adapter["dependencies"]:
        path, raw = reader.get(request_path, pin, raw=True)
        relative = path.relative_to(request_path.parent).as_posix()
        require(relative not in content, "duplicate joint dependency")
        content[relative] = raw
    base_path, base = reader.get(request_path, request["base"])
    require(base_path.relative_to(request_path.parent).as_posix() in content, "missing base dependency")
    resolved = {}
    for role in ("source", "target"):
        endpoint = base[role]
        relative = (base_path.parent / Path(*path_parts(endpoint["path"]))).relative_to(request_path.parent)
        require(relative.as_posix() in content and digest(content[relative.as_posix()]) == endpoint["sha256"],
                f"missing pinned joint {role}", "different-problem")
        resolved[role] = relative.as_posix()
    bindings = {}
    for value in request["values"].values():
        path_parts(value)
        require(value in content, "missing pinned joint values", "different-problem")
        for binding in decode(content[value])["values"]:
            bindings[canonical(binding)] = binding
    variables = {root: variable_ranges(base[role], content[resolved[role]], bindings.values())
                 for root, role in (("x", "source"), ("z", "target"))}
    decoder = request["decoder"]
    sites = binding_sites(decoder["skeleton"])
    holes = hole_ports["holes"]
    require(set(holes) == set(sites) == set(decoder["menus"]), "incomplete shared-hole projections")
    require(decoder["interface"] in shift_joint.INTERFACES, "unknown joint decoder interface")
    projections = {}
    for hole, entries in holes.items():
        require(type(entries) is list and len(entries) == len(ports), "incomplete joint port list")
        projections[hole] = []
        for entry, port in zip(entries, ports):
            fields(entry, "kind path", "joint projection")
            require(entry["kind"] == port["domain"]["kind"],
                    "joint hole port sorts differ from public interface", "policy-refused")
            projections[hole].append(projection(entry, sites[hole], decoder["interface"], variables, port["domain"]))
    return request, projections, content, holes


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


def pinned_artifact(directory, relative, expected):
    path = directory / relative
    require(path.is_file(), f"missing joint artifact: {relative}", "open")
    data = path.read_bytes()
    require(digest(data) == expected, f"joint artifact digest differs: {relative}", "trusted-disagreement")
    return data


def replay_card(replay, recorded, directory):
    card_path = Path(replay["card"])
    relative = Path("judge/replay-cards") / card_path.name
    require(card_path == recorded / relative, "joint card outside its run", "trusted-disagreement")
    return relative, decode(pinned_artifact(directory, relative, replay["card_sha256"]))


def joint_view(row, directory, portable):
    """Check the run files before projecting either live locations or portable identities."""
    if "plan" not in row:
        return row
    request_pin = row["plan"]["request"]
    recorded = Path(request_pin["path"]).parent
    directory = directory.absolute()
    require(recorded.parts[-2:] == directory.parts[-2:] and Path(request_pin["path"]).name == "language-request.json",
            "joint request outside its run", "trusted-disagreement")
    request = decode(pinned_artifact(directory, "language-request.json", request_pin["sha256"]))
    base_path = Path(*path_parts(request["base"]["path"]))
    base = decode(pinned_artifact(directory, base_path, request["base"]["sha256"]))
    # Include the base (which pins the relative endpoint names) and each named
    # value-set's bytes. Older requests kept the same inputs beside the outputs.
    values = {role: digest((directory / Path(*path_parts(name))).read_bytes())
              for role, name in request["values"].items()}
    request_key = digest(canonical({**request, "base": request["base"]["sha256"], "values": values}))
    endpoints = {role: base_path.parent / Path(*path_parts(base[role]["path"])) for role in ("source", "target")}
    for role, path in endpoints.items():
        pinned_artifact(directory, path, base[role]["sha256"])
    replays = []
    for replay in row["replays"]:
        relative, card = replay_card(replay, recorded, directory)
        for role, endpoint_path in endpoints.items():
            endpoint = card[role]
            require(Path(endpoint["path"]) == recorded / endpoint_path and endpoint["sha256"] == base[role]["sha256"],
                    f"joint {role} differs from pinned base", "trusted-disagreement")
            card[role] = {**endpoint, "path": base[role]["path"]}
        if portable:
            replays.append({**replay, "card": relative.as_posix(), "card_sha256": digest(canonical(card))})
        else:
            replays.append({**replay, "card": str(directory / relative)})
    pin = ({"path": "language-request.json", "sha256": request_key} if portable else
           {**request_pin, "path": str(directory / "language-request.json")})
    return {**row, "plan": {**row["plan"], "request": pin}, "replays": replays}


def joint(task, language, directory, limits):
    directory.mkdir()
    template, projections, content, issued_holes = task["_joint"]
    request = deepcopy(template)
    decoder = request["decoder"]
    # Leave the pinned base and its endpoint-relative paths byte-identical.
    inputs = Path("inputs")
    request["base"]["path"] = str(inputs / template["base"]["path"])
    request["values"] = {role: str(inputs / name) for role, name in template["values"].items()}
    for name, data in content.items():
        path = directory / inputs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_bytes(path, data)
    kinds = [port["domain"]["kind"] for port in task["ports"]]
    count, lowerings = 1, {}
    for hole, ports in sorted(projections.items()):
        sizes = {i: (cards.expression_nodes({"expression": p}), 1 if p[0] == "var" else 3)
                 for i, p in enumerate(ports)}
        emitted, mapping = [], []
        for rank, node in enumerate(terms(language, kinds, limits["roots"]), 1):
            core = expand(node, language, limits["expanded_nodes"], limits["expanded_depth"], sizes)
            expression = native_expr(core, ports)
            emitted.append({"text": f"term-{rank}-{digest(canonical(expression))}", "expression": expression})
            mapping.append({"rank": rank, "surface": node, "core": core})
        require(bool(emitted), "empty generated joint menu", "outside-profile")
        count *= len(emitted)
        if count > limits["roots"] or count > request["fold_allowance"]["value"]:
            raise Stopped("raw joint grammar product exceeds allocation")
        decoder["menus"][hole] = emitted
        lowerings[hole] = mapping
    # Check the final menu under its issued hole ID, before sending it to the judge.
    bodies = {d["id"]: d["body"] for d in language["definitions"]}
    choices = {}
    for hole, issued in issued_holes.items():
        menu = decoder["menus"][hole]
        mapping = lowerings[hole]
        require(len(menu) == len(mapping), f"joint menu length differs at hole {hole}", "trusted-disagreement")
        choices[hole] = {}
        for rank, (row, entry) in enumerate(zip(mapping, menu), 1):
            label = f"term-{rank}-{digest(canonical(entry['expression']))}"
            require(type(row["rank"]) is int and rank == row["rank"] == syntax_rank(language, kinds, row["surface"])
                    and entry["text"] == label
                    and matches_surface(row["surface"], row["core"], bodies),
                    f"joint syntax differs at hole {hole}, rank {rank}", "trusted-disagreement")
            choices[hole][label] = entry["expression"]
            require(matches_binding(row["core"], entry["expression"], issued),
                    f"joint port binding differs at hole {hole}, rank {row['rank']}", "trusted-disagreement")
    path = directory / "language-request.json"
    publish(path, request)
    publish(directory / "lowering.json", {"schema": "zal/language-lowering/1", "menus": lowerings})
    try:
        plan = shift_joint.plan_path(path)
        publish(directory / "plan.json", plan)
        result = shift_joint.search_path(path, out=directory / "judge")
    except (ValueError, OSError) as error:
        raise Refusal(str(error), "outside-profile") from error
    for replayed in result["replays"]:
        _, checked = replay_card(replayed, directory.absolute(), directory)
        selected = replayed["design"]["choices"]
        require(selected.keys() == choices.keys() and all(label in choices[h] for h, label in selected.items()),
                "replayed card names an unissued choice", "trusted-disagreement")
        card = checked["decoder"]
        require(card["interface"] == template["decoder"]["interface"] and
                matches_card(template["decoder"]["skeleton"], card["program"]["expression"],
                             {h: choices[h][label] for h, label in selected.items()}),
                "replayed card decoder differs from selected syntax", "trusted-disagreement")
    status = result["status"]
    replay = any(r["status"] == "Found" and r["agrees"] for r in result["replays"])
    return {"task": task["id"], "status": {"Found": "found" if replay else "unknown",
                                          "Refuted": "certified-empty", "Unknown": "unknown"}[status],
            "scope": result["scope"], "evaluation": result["evaluation"],
            "cost": result["judge_calls"], "plan": plan, "replays": result["replays"]}
