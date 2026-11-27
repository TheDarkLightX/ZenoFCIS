#!/usr/bin/env python3
"""Check or replay source-bound ZAL observation contracts. Standard library only."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import behavior
import behavior2
import observation_game
import relational_observation
import input_schema as S
import json_numbers
import model_work
from finite_resources import LEGACY, ResourcePolicy, parser_policy
from arena_spec import read_bounded
from resource_policy import READ_ALLOWANCE_MAX

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCHEMA = "zal/observation-bundle/1"
MAX_RESULT = LEGACY.max_artifact_bytes
SOURCES = tuple("integrations/zal/" + name for name in (
    "observations.py", "observation_game.py", "observation_symmetry.py", "relational_observation.py",
    "behavior.py", "behavior2.py", "model_work.py", "finite_program.py", "diagnostics.py", "symmetry2.py",
    "finite_resources.py", "input_schema.py", "json_numbers.py")) + tuple(
    "tools/trace_game/" + name for name in ("knowledge.py", "arena_spec.py", "arena_check.py", "game_spec.py", "resource_policy.py"))


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, maximum):
    need(type(maximum) is int and 0 < maximum <= READ_ALLOWANCE_MAX,
         'positive caller byte allowance must fit buffered-read type')
    need(not path.is_symlink() and path.is_file(), "regular input file required")
    with path.open("rb") as stream:
        return read_bounded(stream, maximum, "input byte bound")


def unique(items):
    result = {}
    for k, v in items:
        need(k not in result, "duplicate JSON key")
        result[k] = v
    return result


def no_number(_):
    raise ValueError("JSON requires integers, not floating-point or nonfinite numbers")


def decode(raw):
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_float=no_number, parse_constant=no_number,
                          parse_int=json_numbers.integer_hook(json_numbers.raising(ValueError)))
    except ValueError:
        # Only version 2 has real-valued caller deadlines in its receipt/header.
        # Every version-1 receipt retains its integer-only token format.
        value = json.loads(raw, object_pairs_hook=unique, **json_numbers.hooks(json_numbers.raising(ValueError)))
        need(type(value) is dict and value.get('schema') in
             ('zal/observation-game/2', 'zal/observation-game-result/2', 'zal/observation-bundle/2'),
             'JSON requires integers in the version-1 format')
        return value


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def identities(*, resource_policy=None):
    # Version 1 retains its registered source-admission behavior explicitly.
    if resource_policy is None:
        return {name: sha(read(ROOT / name, 1024 * 1024)) for name in SOURCES}
    need(type(resource_policy) is ResourcePolicy, 'owned checker resource policy required')
    sources = {}
    for name in SOURCES:
        path = ROOT / name
        need(not path.is_symlink() and path.is_file(), "regular input file required")
        with path.open('rb') as stream:
            sources[name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    return sources


# The observation game profile (zal/observation-game/1 and /2), from observation_game.Profile.wire and
# parse_profile, which checks every value against the model; the version-2 resource policy is
# resource_policy.ResourcePolicy.wire. It is kept here, beside the profile's readers (prepare and
# observation_diagrams), because observation bundles bind observation_game.py's bytes. The format is not
# recursive, so its depth is the schema's own.
_NAMES = S.array(S.STRING)
GAME_PROFILE_SCHEMA = S.check_schema(S.obj(
    {"schema": S.STRING, "model_revision": S.STRING, "observation": S.STRING, "bad_states": _NAMES,
     "states": S.array(S.obj({"state": S.STRING, "owner": S.INTEGER, "observation": S.STRING, "events": _NAMES})),
     "costs": S.array(S.obj({"event": S.STRING, "units": S.INTEGER})), "max_cost": S.nullable(S.INTEGER),
     "service_states": _NAMES, "response_bound": S.nullable(S.INTEGER)},
    {"resource_policy": S.obj({"schema": S.STRING, **{name: S.INTEGER for name in (
        "max_states", "max_edges", "max_work", "max_response", "max_cost", "max_label_chars", "max_source_bytes",
        "max_artifact_bytes", "component_steps")}, "solver_seconds": {"type": "number"},
        "checker_seconds": {"type": "number"}})}))
# The relational profile's schema sits beside its parser.
PROFILE_SCHEMAS = {"game": GAME_PROFILE_SCHEMA, "relational": relational_observation.PROFILE_SCHEMA}


@model_work.bounded
def prepare(mode, model_bytes, profile_bytes, *, resource_policy=None):
    value = decode(profile_bytes)
    need(mode in PROFILE_SCHEMAS, "observation mode")
    S.validate(value, PROFILE_SCHEMAS[mode], S.raising(ValueError, "observation profile: "))
    if mode == "game":
        if value.get('schema') == observation_game.SCHEMA_2:
            need(type(resource_policy) is ResourcePolicy and value['resource_policy'] == resource_policy.wire(),
                 'explicit expected observation resource policy required')
        source = model_bytes.decode("utf-8")
        first = next((line.strip() for line in source.splitlines() if line.strip() and not line.lstrip().startswith('#')), '')
        module = behavior2 if first in {'zal 2;', 'zal 3;'} else behavior
        model = module.parse(source, parser_policy=parser_policy(resource_policy))
        return model, observation_game.parse_profile(value, model)
    need(mode == "relational", "observation mode")
    model = behavior2.parse(model_bytes.decode("utf-8"))
    return model, relational_observation.parse_profile(value, model)


def evaluate(mode, model, profile, limits):
    if mode == "game":
        if profile.policy is not None:
            need(limits == profile.policy.search_limits(), 'caller limits differ from version-2 policy')
            return observation_game.check_with_policy(model, profile, policy=profile.policy)
        return observation_game.check(model, profile, **limits)
    return relational_observation.check(model, profile, **limits)


def safe_output(directory):
    need(not any(p.is_symlink() for p in (directory, *directory.absolute().parents)),
         "symbolic-link output refused")
    need(not directory.resolve().is_relative_to(ROOT), "evidence output must be outside source")
    need(not directory.exists(), "fresh evidence directory required")


def write_bundle(directory, mode, model_bytes, profile_bytes, report, sources, limits, *, resource_policy=None):
    safe_output(directory)
    result_bytes = encode(report)
    policy = LEGACY if resource_policy is None else resource_policy
    need(type(policy) is ResourcePolicy, 'owned bundle resource policy required')
    need(len(result_bytes) <= policy.max_artifact_bytes, "result byte bound")
    artifacts = {"model.zal": model_bytes, "profile.json": profile_bytes, "result.json": result_bytes}
    binding = dict(schema=SCHEMA if resource_policy is None else 'zal/observation-bundle/2',
                   **({} if resource_policy is None else {'resource_policy': policy.wire()}), mode=mode, authority="none", sources=sources,
                   python=list(sys.version_info[:3]), limits=limits,
                   artifacts={name: sha(raw) for name, raw in artifacts.items()})
    artifacts['binding.json'] = encode(binding)
    if resource_policy is not None:
        for name, raw in artifacts.items():
            need(len(raw) <= (policy.max_artifact_bytes if name == 'result.json' else policy.max_source_bytes),
                 'result byte bound' if name == 'result.json' else 'input byte bound')
    directory.mkdir(parents=True, exist_ok=False)
    for name, raw in artifacts.items():
        with (directory / name).open("xb") as stream:
            stream.write(raw)


def verify(directory, model_path, profile_path, *, resource_policy=None):
    """Verify exact expected input bytes and current checker sources; never run saved commands."""
    need(not directory.is_symlink(), "symbolic-link bundle refused")
    before = identities() if resource_policy is None else identities(resource_policy=resource_policy)
    policy = LEGACY if resource_policy is None else resource_policy
    need(type(policy) is ResourcePolicy, 'owned bundle resource policy required')
    binding = decode(read(directory / "binding.json", policy.max_source_bytes))
    modern = resource_policy is not None
    need(type(binding) is dict and set(binding) == {
        "schema", "mode", "authority", "sources", "python", "limits", "artifacts"} |
        ({'resource_policy'} if modern else set()), "bundle fields")
    need(binding["schema"] == ('zal/observation-bundle/2' if modern else SCHEMA) and binding["authority"] == "none", "bundle identity")
    if modern:
        need(binding['resource_policy'] == policy.wire(), 'bundle resource policy mismatch')
    need(binding["mode"] in ("game", "relational"), "bundle mode")
    need(encode(binding["sources"]) == encode(before), "checker source drift")
    need(encode(binding["python"]) == encode(list(sys.version_info[:3])), "Python version drift")
    need(type(binding["limits"]) is dict and set(binding["limits"]) == {"max_states", "max_edges", "max_work"},
         "bundle limits")
    need(type(binding["artifacts"]) is dict and set(binding["artifacts"]) == {
        "model.zal", "profile.json", "result.json"}, "bundle artifact coverage")
    files = {name: read(directory / name, policy.max_artifact_bytes if name == "result.json" else policy.max_source_bytes)
             for name in binding["artifacts"]}
    need(all(binding["artifacts"][name] == sha(raw) for name, raw in files.items()), "bundle artifact drift")
    need(files["model.zal"] == read(model_path, policy.max_source_bytes) and
         files["profile.json"] == read(profile_path, policy.max_source_bytes), "expected observation subject mismatch")
    model, profile = prepare(binding["mode"], files["model.zal"], files["profile.json"], resource_policy=resource_policy)
    report = decode(files["result.json"])
    need(type(report) is dict and report.get("status") != "UNKNOWN", "UNKNOWN is not completion evidence")
    if binding["mode"] == "game":
        observation_game._limits(**binding["limits"])
        need(encode(report.get("limits")) == encode(binding["limits"]), "game limits mismatch")
        observation_game.verify(model, profile, report)
    else:
        replay = evaluate("relational", model, profile, binding["limits"])
        need(encode(replay) == encode(report), "relational replay mismatch")
    after = identities() if resource_policy is None else identities(resource_policy=resource_policy)
    need(before == after, "checker source drift during replay")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Exit 0: checked claim; 1: checked counterexample or unrealizability; "
        "2: UNKNOWN/refusal. Game mode is sure safety with optional bounded service "
        "and abstract cost monitors. Relational mode checks all finite synchronized "
        "histories of the admitted finite model. Neither route qualifies native execution."))
    parser.add_argument("mode", choices=("game", "relational", "verify"))
    parser.add_argument("model", type=Path)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="fresh evidence directory; existing for verify")
    parser.add_argument("--max-states", type=int, default=4096)
    parser.add_argument("--max-edges", type=int, default=100000)
    parser.add_argument("--max-work", type=int, default=1000000)
    model_work.add_argument(parser)
    args = parser.parse_args(argv)
    return model_work.command(lambda: _main(args), args.budget_work)


def _main(args):
    try:
        if args.mode == "verify":
            report = verify(args.out, args.model, args.profile)
        else:
            safe_output(args.out)
            before = identities()
            raw_model, raw_profile = read(args.model, 64 * 1024), read(args.profile, 64 * 1024)
            model, profile = prepare(args.mode, raw_model, raw_profile)
            limits = dict(max_states=args.max_states, max_edges=args.max_edges, max_work=args.max_work)
            report = evaluate(args.mode, model, profile, limits)
            need(before == identities(), "checker source drift during evaluation")
            write_bundle(args.out, args.mode, raw_model, raw_profile, report, before, limits)
        status = report["status"]
        print(json.dumps(dict(status=status, authority="none", model_revision=report["model_revision"],
                              profile_revision=report["profile_revision"],
                              reason=report.get("reason", report.get("stop")), scope=report["scope"]), sort_keys=True))
        return {"CHECKED": 0, "UNREALIZABLE": 1, "COUNTEREXAMPLE": 1, "UNKNOWN": 2}[status]
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, RecursionError) as error:
        print(json.dumps(dict(status="UNKNOWN", authority="none", reason=str(error))))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
