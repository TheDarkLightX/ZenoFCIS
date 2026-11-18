"""Emit only the menus of a pinned native joint request."""
from pathlib import Path
from copy import deepcopy

import shift_family_card as cards
import shift_joint
import shift_search

from language_io import atomic_bytes, decode, path_parts, publish
from language_selection import canonical, digest
from problem_language import Refusal, Stopped, expand, fields, native_expr, require, terms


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


def projection(entry, scopes, interface, variables):
    path = entry["path"]
    kind = entry["kind"]
    require(type(path) is list and path and all(type(x) is str for x in path),
            "invalid joint projection", "policy-refused")

    def direct(term):
        for root in shift_joint.INTERFACES[interface]:
            for name in variables[root]:
                if term == ["get", ["get", ["var", root], ["const", "variables"]], ["const", name]]:
                    return "Int"
        if term[:1] == ["const"] and type(term[1]) in (int, bool):
            return "Bool" if type(term[1]) is bool else "Int"
        return None

    if path[0] == "local":
        require(len(path) == 2 and all(path[1] in s for s in scopes),
                "local projection must resolve at every shared occurrence", "policy-refused")
        binders = [s[path[1]] for s in scopes]
        require(all(b[0] == binders[0][0] for b in binders),
                "shared local resolves to different binders", "policy-refused")
        require(direct(binders[0][1]) == kind, "unissued local initializer or wrong sort", "policy-refused")
        return ["var", path[1]]
    require(len(path) == 3 and path[1] == "variables", "nonpublic machine projection", "policy-refused")
    expr = ["get", ["get", ["var", path[0]], ["const", "variables"]], ["const", path[2]]]
    require(direct(expr) == kind, "unissued projection or wrong sort", "policy-refused")
    return expr


def read_task(reader, owner, adapter):
    fields(adapter, "kind request_template hole_ports dependencies", "joint adapter")
    request_path, request = reader.get(owner, adapter["request_template"])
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
    for value in request["values"].values():
        path_parts(value)
        require(value in content, "missing pinned joint values", "different-problem")
    return request, hole_ports["holes"], content, resolved


def joint(task, language, directory, limits):
    directory.mkdir()
    template, projections, content, _ = task["_joint"]
    request = deepcopy(template)
    decoder = request["decoder"]
    sites = binding_sites(decoder["skeleton"])
    require(set(projections) == set(sites) == set(decoder["menus"]), "incomplete shared-hole projections")
    require(decoder["interface"] in shift_joint.INTERFACES, "unknown joint decoder interface")
    for name, data in content.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_bytes(path, data)
    base_path = directory / request["base"]["path"]
    base, source = cards.admit(decode(base_path.read_bytes()), base_path.parent)
    binding = request["cost_binding"]
    model = cards.bound_bindings(source, binding)
    target = base["target"]
    if target["kind"] == cards.TEMPLATE_KIND:
        target_model = cards.bound_bindings(cards.template(target, base_path.parent), binding)
    elif target["kind"] == "zal-model":
        target_model = cards.judge.table_export.behavior2.parse_any(
            (base_path.parent / target["path"]).read_text("ascii"), target.get("syntax", "symbolic"))
    else:
        target_model = None
    variables = {"x": {v.name for v in model.variables},
                 "z": {v.name for v in target_model.variables} if target_model else set()}
    count, lowerings = 1, {}
    for hole, entries in sorted(projections.items()):
        require(type(entries) is list and [e["kind"] for e in entries] ==
                [p["domain"]["kind"] for p in task["ports"]],
                "joint hole port sorts differ from public interface", "policy-refused")
        for entry in entries:
            fields(entry, "kind path", "joint projection")
        ports = [projection(e, sites[hole], decoder["interface"], variables) for e in entries]
        sizes = {i: (cards.expression_nodes({"expression": p}), 1 if p[0] == "var" else 3)
                 for i, p in enumerate(ports)}
        emitted, mapping = [], []
        for rank, node in enumerate(terms(language, [e["kind"] for e in entries], limits["roots"]), 1):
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
    path = directory / "language-request.json"
    publish(path, request)
    publish(directory / "lowering.json", {"schema": "zal/language-lowering/1", "menus": lowerings})
    try:
        plan = shift_joint.plan_path(path)
        publish(directory / "plan.json", plan)
        result = shift_joint.search_path(path, out=directory / "judge")
    except (ValueError, OSError) as error:
        raise Refusal(str(error), "outside-profile") from error
    status = result["status"]
    replay = any(r["status"] == "Found" and r["agrees"] for r in result["replays"])
    return {"task": task["id"], "status": {"Found": "found" if replay else "unknown",
                                          "Refuted": "certified-empty", "Unknown": "unknown"}[status],
            "scope": result["scope"], "evaluation": result["evaluation"],
            "cost": result["judge_calls"], "plan": plan, "replays": result["replays"]}
