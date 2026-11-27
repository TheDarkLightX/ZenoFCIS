"""Experimental ZAL authoring CLI; the factory remains the execution target."""

import argparse
import contextlib
from dataclasses import replace
from functools import partial
import json
import os
from pathlib import Path
import shlex
import sys

# Keep the word-kernel profile separate from existing ZAL model dispatch.
if __name__ == "__main__" and sys.argv[1:2] == ["word-kernel"]:
    from word_kernel import main as word_kernel_main
    raise SystemExit(word_kernel_main(sys.argv[2:]))

import behavior
from behavior import MAX_SOURCE
import behavior2
import model_work
from factory import ObligationRefusal, lower, qualify, write_new
from finite_resources import LEGACY_PARSER, limited_parser_policy, parser_caps
import input_schema
import json_numbers
from symmetry2 import MAX_GENERATORS
from workflow import checker_identity


PARSER_CAPS = ("states", "events", "source_bytes")


def verdict_exit(result):
    """Map core verdict fields to exits; successful query results stay successful."""
    if "comparison" in result:
        return {"same-functional-observations-on-declared-domain": 0, "different": 1}.get(result["comparison"], 2)
    if result.get("status") in {"counterexample", "fail", "none-in-scope"}:
        return 1
    if result.get("status") in {"unfinished", "unsupported", "UNKNOWN", "unknown", "inconclusive"}:
        return 2
    return 0


def user_json(text, schema=None):
    """A user-supplied JSON argument; every number keeps its exact value or refuses by name.

    With a schema (the --trace file), the whole document is checked against it before any other code reads it."""
    try:
        value = json.loads(text, **json_numbers.hooks(json_numbers.raising(behavior.Refusal, "input: ")))
    except RecursionError as error:
        raise behavior.Refusal("input: JSON nests too deeply") from error
    if schema is not None:
        input_schema.validate(value, schema, input_schema.raising(behavior.Refusal, "input: "))
    return value


def ladder_json_refusal(source, path):
    """Route ladder JSON to its own tool without changing ZAL source parsing."""
    if not source.lstrip().startswith("{"):
        return None
    try:
        data = json.loads(source)
    except RecursionError as error:
        raise behavior.Refusal("Source JSON nests too deeply") from error
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    from ladder import PROFILE as LADDER_PROFILE, REGISTRY as LADDER_REGISTRY, TEMPORAL_PROFILE, TEMPORAL_THEORY, \
        context_schema

    schema = data.get("profile")
    theory = data.get("theory")
    if schema is None and isinstance(theory, str) and theory in LADDER_REGISTRY["theories"]:
        schema = TEMPORAL_PROFILE if theory == TEMPORAL_THEORY else LADDER_PROFILE
    if not isinstance(schema, str):
        return None
    if schema not in {LADDER_PROFILE, TEMPORAL_PROFILE}:
        return None
    # A file that names a ladder profile is a ladder context: check the whole document before naming its tool.
    input_schema.validate(data, context_schema(data), input_schema.raising(behavior.Refusal, "Source JSON: "))
    command = "python3 -I integrations/zal/ladder.py render " + shlex.quote(str(path))
    return {
        "status": "refused",
        "reason": "wrong-input-format",
        "schema": schema,
        "command": command,
        "message": f"This is a {schema} ladder JSON file, not ZAL source. To render it, run this command from the repository root: {command}",
        "authority": "none",
    }


def syntax_mismatch(source, syntax):
    """Name the flag for a header in the other surface syntax; the parsers keep their own refusals."""
    for number, line in enumerate(source.splitlines(), 1):
        header = line.strip()
        if not header or header.startswith("#"):
            continue
        if header.startswith("ZAL ") and header.endswith(".") and syntax != "english":
            return behavior.Refusal(f"The header {header!r} is the English syntax; pass --syntax english",
                                    location=(number, 1))
        if header.startswith("zal ") and header.endswith(";") and syntax == "english":
            return behavior.Refusal(f"The header {header!r} is the symbolic syntax; omit --syntax english",
                                    location=(number, 1))
        return None
    return None


def positive_size(text, *, diagnostic="expected a positive integer"):
    try:
        size = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(diagnostic) from None
    if size <= 0:
        raise argparse.ArgumentTypeError(diagnostic)
    return size


def add_domain_caps(parser, *, prefix="max_"):
    domain_size = partial(positive_size, diagnostic="domain caps must be positive integers")
    for cap in (*behavior2.DOMAIN_CAPS, *PARSER_CAPS):
        parser_cap = cap in PARSER_CAPS
        label = cap.replace("_", " ")
        if parser_cap:
            help_text = "optional positive machine parser cap on " + label
        elif cap == "symmetry_generators":
            help_text = f"default {MAX_GENERATORS}; a positive value replaces the default; nested values take the minimum"
        else:
            help_text = "optional positive profile 2/3 cap on " + label
        parser.add_argument("--max-" + cap.replace("_", "-"), dest=prefix + cap,
                            type=positive_size if parser_cap else domain_size, action="append",
                            default=argparse.SUPPRESS, help=help_text)


def minimum_caps(options, prefix, names):
    return {name: min(values) for name in names if (values := getattr(options, prefix + name, None))}


def read_capped_source(path, limit):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise behavior.Refusal(f"Source exceeds {limit} source bytes")
    return raw


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["word-kernel"]:
        from word_kernel import main as word_kernel_main
        return word_kernel_main(argv[1:])
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from guide_help import example_help
    exit_help = "Exit 0 positive/answered, 1 counterexample/different/none-in-scope, 2 UNKNOWN/unfinished/unsupported/refused."
    parser = argparse.ArgumentParser(description=__doc__, epilog=exit_help + example_help("zal"), formatter_class=argparse.RawDescriptionHelpFormatter)
    model_work.add_argument(parser, dest="model_budget_work", root=True)
    add_domain_caps(parser, prefix="root_max_")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("word-kernel", help="Read, question, synthesize and replay source-bound u64 machine kernels")
    import app_effects
    effect_app = sub.add_parser("effect-app", help="Prepare a finite model and its declared application effects")
    app_effects.add_options(effect_app, budget_dest="command_model_budget_work")
    add_domain_caps(effect_app)
    import param_templates
    param_templates.add_command(sub)
    import lift
    lift.add_command(sub)
    import table_export
    table_export.add_command(sub)
    import problem_card
    problem_card.add_command(sub)
    import finite_routes
    finite_routes.add_commands(sub)
    import shift_check
    shift_check.add_command(sub)
    import shift_value
    shift_value.add_command(sub)
    import simulation
    simulation.add_command(sub)
    import loop_coverage
    loop_coverage.add_command(sub)
    for command in ["legend", "check", "render", "export", "export-game", "qualify", "diff", "ui", "story", "why-not", "what-if",
                    "lower", "refine-check", "explain", "guide", "convert"]:
        p = sub.add_parser(command, epilog=exit_help + example_help("zal"), formatter_class=argparse.RawDescriptionHelpFormatter)
        p.add_argument("source", type=Path, nargs="?" if command in {"legend", "ui"} else None,
                       default=Path(__file__).parent / "examples/order.zal")
        p.add_argument("--syntax", choices=["symbolic", "english"], default="symbolic")
        model_work.add_argument(p, dest="command_model_budget_work")
        if command == "convert":
            p.add_argument("--to-profile", choices=["2"], required=True)
            p.add_argument("--out", type=Path, required=True)
        if command == "check":
            p.add_argument("--no-symmetry", action="store_true", help="Check the full graph after validating symmetry obligations")
        add_domain_caps(p)
        if command == "render":
            p.add_argument("--to", choices=["symbolic", "english"], required=True)
        if command in {"export", "export-game", "lower"}:
            p.add_argument("--out", type=Path, required=command in {"export", "export-game"})
        if command == "export":
            p.add_argument("--refinement-only", action="store_true",
                           help="Also export one-state profile 2 models, for native contract refine-check only; "
                                "the output is marked not factory-qualified")
        if command == "export-game":
            p.add_argument("--property", required=True)
        if command == "refine-check":
            p.add_argument("contract", type=Path)
            p.add_argument("--cli", type=Path, required=True)
            p.add_argument("--max-checks", type=int, default=262144)
        if command == "qualify":
            p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
            p.add_argument("--cli", type=Path)
            p.add_argument("--out", type=Path)
        if command == "diff":
            p.add_argument("candidate", type=Path)
            p.add_argument("--candidate-syntax", choices=["symbolic", "english"], default="symbolic")
        if command == "story":
            p.add_argument("--trace", type=Path, help="JSON array of {event, context} inputs to tell instead of the check counterexample")
        if command in {"why-not", "what-if"}:
            p.add_argument("--input", required=True, help="JSON object: state, event, context and, in profile 2, variables")
        if command == "why-not":
            p.add_argument("--want", required=True, help="JSON object naming the wanted outcome")
            p.add_argument("--scope", choices=["context", "input"], default="context")
        if command == "what-if":
            p.add_argument("--change", required=True, help="JSON object of named input changes")
        if command in {"explain", "guide"}:
            p.add_argument("--topic", default="", help="port:NAME or type:NAME to explain; a construct or object ID for guide")
            p.add_argument("--human", action="store_true", help="Print plain text instead of JSON")
        if command == "explain":
            p.add_argument("--input", help="JSON object of state, variables, event and context")
        if command == "ui":
            p.add_argument("--port", type=int, default=8765)
            p.add_argument("--workspace", type=Path, help="Use an existing terminal/MCP shared workspace")
    options = parser.parse_args(argv)
    # The new flags use a distinct destination. Earlier lens, simulation and
    # shift --budget-work options keep their own counters and meanings.
    return model_work.command(lambda: dispatch(options), *(options.model_budget_work or ()),
                              *(getattr(options, "command_model_budget_work", None) or ()))


def dispatch(options):
    # These modules are already loaded while registering the argument parsers.
    import param_templates
    import lift
    import table_export
    import problem_card
    import finite_routes
    import shift_check
    import shift_value
    import simulation
    import loop_coverage
    # Optional caller size caps are independent of the invocation work meter.
    source_cap = None
    with contextlib.ExitStack() as caps_stack:
        try:
            for prefix in ("root_max_", "max_"):
                caps_stack.enter_context(behavior2.domain_caps(**minimum_caps(options, prefix, behavior2.DOMAIN_CAPS)))
                sizes = minimum_caps(options, prefix, PARSER_CAPS)
                if sizes:
                    policy = replace(LEGACY_PARSER, **{
                        cap: min(size, getattr(LEGACY_PARSER, cap)) for cap, size in sizes.items()
                    })
                    caps_stack.enter_context(parser_caps(policy))
                    if "source_bytes" in sizes:
                        source_cap = limited_parser_policy(LEGACY_PARSER).source_bytes
        except behavior.Refusal as error:
            print(json.dumps({"status": "refused", "reason": str(error), "authority": "none"}), file=sys.stderr)
            return 2
        if options.command == "effect-app":
            from app_effects import execute
            return execute(options)
        if options.command == "instantiate":
            return param_templates.main(options)
        if options.command == "lift":
            return lift.main(options)
        if options.command == "problem":
            return problem_card.main(options)
        if options.command == "table":
            return table_export.main(options)
        if options.command in {"relation", "lens", "finite-library"}:
            return finite_routes.main(options)
        if options.command == "shift-value":
            return shift_value.main(options)
        if options.command == "simulate-check":
            return simulation.main(options)
        if options.command == "shift-check":
            return shift_check.main(options)
        if options.command == "coverage":
            return loop_coverage.main(options)
        source = ""
        try:
            # A supplied byte cap counts file bytes before newline translation.
            raw_source = read_capped_source(options.source, source_cap) if source_cap is not None else None
            try:
                if raw_source is not None:
                    source = raw_source.decode("ascii")
                else:
                    with options.source.open(encoding="ascii") as stream:
                        source = stream.read(MAX_SOURCE + 1)
            except UnicodeDecodeError as ascii_error:
                if raw_source is None:
                    with options.source.open("rb") as stream:
                        raw_source = stream.read(MAX_SOURCE + 1)
                try:
                    json_source = raw_source.decode("utf-8")
                except UnicodeDecodeError:
                    raise ascii_error
                format_refusal = ladder_json_refusal(json_source, options.source)
                if format_refusal is None:
                    raise ascii_error
                print(json.dumps(format_refusal, indent=2), file=sys.stderr)
                return 2
            format_refusal = ladder_json_refusal(source, options.source)
            if format_refusal is not None:
                print(json.dumps(format_refusal, indent=2), file=sys.stderr)
                return 2
            mismatch = syntax_mismatch(source, options.syntax)
            if mismatch is not None:
                raise mismatch
            first =next((line.strip() for line in source.splitlines() if line.strip() and not line.lstrip().startswith("#")), "")
            if first in {"zal effects 1;", "ZAL effects version 1.", "zal typed 1;", "ZAL typed version 1."}:
                return typed_or_effects(options, source, first)
            if options.command == "guide":
                raise behavior.Refusal("The guide command supports zal/effects/1 and zal/typed-fsm/1 sources")
            if options.command == "render" and param_templates.has_parameters(source):
                print(behavior2.parse_template(source, options.syntax).render(options.to == "english"), end="")
                return 0
            model = behavior2.parse_any(source, options.syntax)
            profile = behavior2 if isinstance(model, behavior2.Machine) else behavior
            if options.command == "render":
                print(model.render(options.to == "english"), end="")
                return 0
            if options.command == "check":
                result = (profile.check(model, checker_identity(), no_symmetry=options.no_symmetry)
                          if profile is behavior2 else profile.check(model, checker_identity()))
                if profile is behavior2 and model.symmetries:
                    from negative_memory import notify_tool
                    notify_tool('symmetry-accepted', {'model_revision': model.revision,
                                                      'symmetries': [name for name, _ in model.symmetries]})
            elif options.command == "explain":
                if profile is not behavior2:
                    raise behavior.Refusal("The explain command supports zal/effects/1 and zal/typed-fsm/1 sources")
                if options.input is None:
                    raise behavior.Refusal("Profile-2 explain needs --input with state, variables, event and context")
                given = user_json(options.input)
                keys = {"state", "variables", "event", "context"}
                if not isinstance(given, dict) or set(given) != keys:
                    raise behavior.Refusal("Profile-2 explain input names exactly state, variables, event and context")
                result = profile.explain(model, given["state"], given["variables"], given["event"],
                                        given["context"], checker_identity())
            elif options.command == "legend":
                result = profile.legend(model)
            elif options.command == "convert":
                from finite_evidence import card
                candidate = behavior2.lift_profile1(model)
                result = behavior2.profile1_comparison(model, candidate)
                result['card'] = card(problem={'profile': behavior.PROFILE, 'revision': model.revision},
                    candidate=json.loads(json.dumps(candidate.data())), evidence={'coverage': {'inputs': len(list(model.inputs()))},
                    'witnesses': result['witnesses']}, answer='Found' if result['comparison'] ==
                    'same-functional-observations-on-declared-domain' else 'Refuted')
                if result['comparison'] == 'same-functional-observations-on-declared-domain':
                    with options.out.open('x', encoding='ascii') as stream:
                        stream.write(candidate.render())
            elif options.command == "diff":
                candidate_source = (read_capped_source(options.candidate, source_cap).decode("ascii")
                                    if source_cap is not None else options.candidate.read_text(encoding="ascii"))
                candidate = behavior2.parse_any(candidate_source, options.candidate_syntax)
                result = behavior2.cross_profile_diff(model, candidate)
            elif options.command == "story":
                import explain
                if options.trace:
                    result = explain.narrate_trace(model, user_json(options.trace.read_text(encoding="ascii"),
                                                                    behavior.TRACE_SCHEMA), checker_identity())
                else:
                    result = explain.narrate_check(model, profile.check(model, checker_identity()), checker_identity())
            elif options.command in {"why-not", "what-if"}:
                import explain
                import explain2
                given = user_json(options.input)
                keys = {"state", "event", "context"} | ({"variables"} if profile is behavior2 else set())
                if not isinstance(given, dict) or set(given) != keys:
                    raise behavior.Refusal("The input names exactly " + ", ".join(sorted(keys)))
                module = explain2 if profile is behavior2 else explain
                head = [given["state"], *([given["variables"]] if profile is behavior2 else []), given["event"], given["context"]]
                if options.command == "why-not":
                    result = module.why_not(model, *head, user_json(options.want), options.scope, checker_identity())
                else:
                    result = module.what_if(model, *head, user_json(options.change), checker_identity())
            elif options.command in {"export", "lower"}:
                if options.out is None:
                    raise behavior.Refusal("Finite-FSM lowering needs --out with an absent or empty directory")
                only = getattr(options, "refinement_only", False)
                write_new(lower(model, refinement_only=only), options.out)
                result = {"status": "lowered" if options.command == "lower" else "exported",
                          "revision": model.revision, "authority": "none"}
                if only:
                    result["export_use"] = "refinement-only; not factory-qualified"
            elif options.command == "export-game":
                return write_game_export(model, options, source)
            elif options.command == "refine-check":
                from factory import refine_check
                sidecar = Path(str(options.source) + ".source-map.json")
                if sidecar.exists():
                    result, code = lift.replay(model, options.contract, sidecar, options.cli, options.max_checks)
                else:
                    result, code = refine_check(model, options.contract, options.cli, options.max_checks)
                print(json.dumps(result, indent=2))
                return code
            elif options.command == "qualify":
                root = options.root.resolve()
                target = Path(os.environ.get("CARGO_TARGET_DIR", str(root / "target")))
                if not target.is_absolute():
                    target = root / target
                cli = options.cli.resolve() if options.cli else target / "debug/zeno-fcis"
                result = qualify(model, root, cli, options.out)
            else:
                if profile is behavior2:
                    raise behavior.Refusal("The browser workspace supports profile zal/finite-fsm/1 only")
                from server import serve
                serve(source if options.syntax == "symbolic" else model.render(), Path.cwd(), options.port, options.workspace)
                return 0
            print(json.dumps(result, indent=2))
            return verdict_exit(result)
        except (ValueError, OSError) as error:
            from diagnostics import describe
            refusal = {"status": "refused", "diagnostic": str(error),
                       "source_diagnostic": describe(error, source, options.source)}
            if isinstance(error, ObligationRefusal):
                refusal.update(obligation=error.obligation, obligations=error.obligations)
            print(json.dumps({**refusal, "authority": "none"}), file=sys.stderr)
            return 2


def write_game_export(model, options, source):
    """Bind paths and emit the immutable core result without interpreting status."""
    decision = behavior2.export_game_decision(model, options.property, str(options.out),
                                               source, str(options.source))
    if decision.text is not None:
        options.out.parent.mkdir(parents=True, exist_ok=True)
        options.out.write_text(decision.text, encoding="ascii")
    print(decision.status_json, file=sys.stderr if decision.to_stderr else sys.stdout)
    return decision.exit_code


def typed_or_effects(options, source, first):
    """Render, check, lower, explain and guide for effect signatures and typed machines."""
    import effects
    import effects_guide
    import typed2
    module = effects if first in {"zal effects 1;", "ZAL effects version 1."} else typed2
    model = module.parse(source, options.syntax)
    if options.command == "export-game":
        return write_game_export(model, options, source)
    signatures = isinstance(model, effects.Signatures)
    if options.command == "render":
        print(model.render(options.to == "english"), end="")
        return 0
    if options.command == "check":
        result = effects.check(model, checker_identity()) if signatures else typed2.check(model, checker_identity(), no_symmetry=options.no_symmetry)
        if not signatures and model.machine.symmetries:
            from negative_memory import notify_tool
            notify_tool('symmetry-accepted', {'model_revision': model.revision,
                                              'symmetries': [name for name, _ in model.machine.symmetries]})
    elif options.command == "legend":
        result = effects_guide.legend(model)
    elif options.command == "lower" and signatures:
        record = effects.lower(model)
        result = {"status": "lowered", "revision": model.revision, "schema": model.schema, "bytes": len(record),
                  "identity": effects.identity(model), "canonical": record.hex(), "authority": "none"}
    elif options.command == "guide":
        result = effects_guide.guide(model, options.topic, checker_identity())
    elif options.command == "explain" and signatures:
        result = effects_guide.explain(model, options.topic)
    elif options.command == "explain" and options.input:
        given = user_json(options.input)
        if not isinstance(given, dict) or set(given) != {"state", "variables", "event", "context"}:
            raise behavior.Refusal("The input names exactly context, event, state, variables")
        result = typed2.explain(model, given["state"], given["variables"], given["event"], given["context"],
                                checker_identity())
    else:
        raise behavior.Refusal(f"The {options.command} command does not support {model.data()['profile']} sources")
    if getattr(options, "human", False) and result.get("kind") in {"language-help", "type-explanation", "effect-explanation"}:
        print(effects_guide.human_text(result))
    else:
        print(json.dumps(result, indent=2))
    return verdict_exit(result)


if __name__ == "__main__":
    raise SystemExit(main())
