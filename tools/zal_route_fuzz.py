#!/usr/bin/env python3
"""Seeded, schema-aware mutational fuzzer for the registered ZAL file routes.

Every route in integrations/zal/qa/deep_json_routes.txt runs on generated inputs. Inputs come from the route
driver's four fixtures and, for a route that reads a registered format, from documents generated from that format's
allowlist schema and from its shipped files. Each input is then mutated: nesting below and above the bound, a wrong
type at a node of every level, an extra and a missing key, sizes around each byte cap, invalid UTF-8, a control
character, a lone surrogate, a huge integer and NaN.

Oracle, for every execution:
- the candidate never prints a traceback;
- an input the candidate accepts (exit 0) is accepted by the baseline tree too, with the same stdout, stderr and
  written files once the checker identities are substituted and every other 64-hex digest is masked (source-bound
  identities derive from changed sources; the byte gate verifies them, this oracle only locates them);
- every other input gets the route's documented refusal: its registered exit (or the driver's recorded outcome),
  refusal output, and no written path.
An execution that breaks the oracle is new when the candidate's outcome differs from the baseline's, pre-existing
when both trees give the same outcome, and known on the vendored adapter row (decision 88a59be42375).

The seed and the budget are the caller's and are recorded. The execution count is the remaining budget divided by
the mean time of one execution (the candidate run, plus the baseline run for an accepted input), measured on one
execution per route before fuzzing. Each failure is minimized (fewer keys and items) and kept as a reproduction
with --keep; --regressions replays kept ones first.
This finds counterexamples within its budget; it is not a proof that none exist.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / "integrations/zal"
REGRESSIONS = ZAL / "qa/fuzz-regressions"
SCHEMA = "zal/route-fuzz/1"
_spec = importlib.util.spec_from_file_location("zal_deep_json_routes", ZAL / "qa/deep_json_routes.py")
routes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(routes)

MUTATIONS = ("depth-below-bound", "depth-above-bound", "depth-above-decoder", "wrong-type", "wrong-top-level",
             "extra-key", "missing-key", "size-below-cap", "size-at-cap", "size-above-cap", "invalid-utf8",
             "control-character", "lone-surrogate", "huge-integer", "nan")
# The C decoder's limit on CPython 3.12.3 (review F1, measured 9,997 levels); one level beyond exercises it.
DECODER_LIMIT = 9_997
# Python's integer-string conversion limit is 4,300 digits; one more exercises every reader's number policy.
HUGE_DIGITS = 4_301
# Byte caps of the registered readers (each named where it is defined), and the largest file this fuzzer writes:
# shared.MAX_SNAPSHOT and loop_workspace.MAX_BYTES (32 MiB) are left to the driver's fixtures, so one execution stays
# within the lane's disk and time allowance.
BYTE_CAPS = {"app_profile.MAX_BINDING_BYTES": 65_536, "server POST bound": 96 * 1024,
             "relational_observation.MAX_PROFILE_BYTES": 65_536, "observation_diagrams profile bound": 65_536,
             "loop_coverage.MAX_FILE": 1 << 20, "capture_workspace.MAX_BYTES": 2 << 20}
# Minimization stops after this many executions per failure: each costs one candidate run, and the budget pays them.
MINIMIZE_EXECUTIONS = 64
# Routes whose prepared inputs are sessions written by the candidate's own code; the baseline would read them as
# another checker's, so their accepted outputs are compared for exit and traceback only.
SESSION_INPUTS = ("{review_workspace}", "{word_session}", "{language_session}", "{category_runtime}",
                  "{relational_runtime}", "{issue}", "{measure_issue}", "{language}")

# Registered formats: the schema and the routes that read it through the driver's input slots.
FORMATS = {
    "shared workspace": ("shared", "WORKSPACE_SCHEMAS", ("terminal-review-workspace", "workspace-export",
                                                         "workspace-verify", "ui-workspace", "mcp-workspace",
                                                         "server-workspace", "terminal-init-workspace")),
    "ladder context": ("ladder", "CONTEXT_SCHEMA", ("ladder-render", "ladder-lower", "ladder-parse-context",
                                                    "ladder-same-left", "ladder-same-right", "ladder-find-subject",
                                                    "relational-lower-context", "relational-run-ladder-context")),
    "trace": ("behavior", "TRACE_SCHEMA", ("story-trace",)),
    "contract policy": ("loop_workspace", "POLICY_SCHEMA", ("coverage-policy", "lift-policy", "lift-reading-policy",
                                                            "table-policy", "terminal-loop-policy")),
    "idioms": ("loop_coverage", "IDIOMS_SCHEMA", ("coverage-idioms",)),
    "capture workspace": ("capture_workspace", "WORKSPACE_SCHEMA", ("terminal-capture-show",)),
    "observation game profile": ("observations", "GAME_PROFILE_SCHEMA", ("observations-game",
                                                                         "observation-diagrams-game")),
    "relational profile": ("relational_observation", "PROFILE_SCHEMA", ("observations-relational",
                                                                        "relational-observation",
                                                                        "observation-diagrams-relational")),
    "effect-app binding": ("app_profile", "EFFECT_BINDING_SCHEMA", ("effect-app-plan", "effect-app-export",
                                                                   "app-effects-plan", "app-effects-export")),
    "app binding": ("app_profile", "BINDING_SCHEMA", ("app-profile",)),
}


def schema_of(module, attribute):
    sys.path[:0] = [str(ZAL), str(ROOT)]
    value = getattr(__import__(module), attribute)
    return list(value.values()) if attribute.endswith("SCHEMAS") else [value]


# -- generation -----------------------------------------------------------------------------------------------------
def generate(schema, rng):
    """One document admitted by schema; json nodes get a small free-form value, never deeper than their bound."""
    def build(node, depth):
        if "any_of" in node:
            return build(rng.choice(node["any_of"]), depth)
        kind = node["type"]
        if kind == "json":
            return rng.choice([None, True, 1, "x", [], {}, [1, "a"], {"k": "v"}])
        if kind == "object":
            keys = list(node.get("required", ())) + [k for k in node["properties"] if k not in node.get("required", ())
                                                     and rng.random() < 0.5]
            return {key: build(node["properties"][key], depth + 1) for key in keys}
        if kind == "map":
            return {f"k{i}": build(node["values"], depth + 1) for i in range(rng.randrange(3))}
        if kind == "array":
            low = node.get("min_items", 0)
            return [build(node["items"], depth + 1) for _ in range(low + rng.randrange(3))]
        if kind == "tuple":
            return [build(item, depth + 1) for item in node["items"]]
        if kind == "string":
            return rng.choice(node["enum"]) if "enum" in node else rng.choice(["", "a", "zal", "0" * 64])
        if kind == "integer":
            low, high = node.get("minimum", -3), node.get("maximum", 3)
            return rng.randint(low, high)
        if kind == "number":
            return rng.choice([0, 1, 0.5])
        if kind == "boolean":
            return rng.random() < 0.5
        return None
    return build(schema, 1)


def nodes(value):
    """Every (path, value) of a document, iteratively; paths are tuples of keys and indices."""
    out, stack = [], [((), value)]
    while stack:
        path, item = stack.pop()
        out.append((path, item))
        if isinstance(item, dict):
            stack.extend(((*path, key), child) for key, child in item.items())
        elif isinstance(item, list):
            stack.extend(((*path, index), child) for index, child in enumerate(item))
    return out


def replace(value, path, new):
    if not path:
        return new
    copy = json.loads(json.dumps(value))
    target = copy
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = new
    return copy


def depth_of(value):
    return max(len(path) for path, _ in nodes(value)) + 1


def nest(value, depth):
    for _ in range(depth):
        value = [value]
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def mutate(kind, document, bound, rng):
    """Bytes for one mutation of a decoded document; None when the mutation does not apply."""
    points = nodes(document)
    path, item = rng.choice(points)
    if kind.startswith("depth-"):
        target = {"depth-below-bound": bound - 1, "depth-above-bound": bound + 1,
                  "depth-above-decoder": DECODER_LIMIT + 1}[kind]
        extra = target - len(path)  # The node at path sits at level len(path) + 1.
        if extra < 1:
            return None
        marker = "zal-fuzz-depth"
        return encode(replace(document, path, marker)).replace(f'"{marker}"'.encode(), b"[" * extra + b"]" * extra, 1)
    if kind == "wrong-type":
        options = [value for value in ([], {}, "x", 7, None, True) if type(value) is not type(item)]
        return encode(replace(document, path, rng.choice(options)))
    if kind == "wrong-top-level":
        return encode(rng.choice([value for value in ([], {}, "", 0, None, True) if type(value) is not type(document)]))
    if kind == "extra-key":
        objects = [p for p, v in points if isinstance(v, dict)]
        if not objects:
            return None
        where = rng.choice(objects)
        target = dict(nodes(document))[where]
        return encode(replace(document, where, {**target, "zz_unregistered": 1}))
    if kind == "missing-key":
        objects = [(p, v) for p, v in points if isinstance(v, dict) and v]
        if not objects:
            return None
        where, target = rng.choice(objects)
        drop = rng.choice(sorted(target))
        return encode(replace(document, where, {k: v for k, v in target.items() if k != drop}))
    if kind.startswith("size-"):
        cap = rng.choice(sorted(BYTE_CAPS.values()))
        raw = encode(document)
        size = {"size-below-cap": cap - 1, "size-at-cap": cap, "size-above-cap": cap + 1}[kind]
        return raw + b" " * (size - len(raw)) if size > len(raw) else None
    strings = [p for p, v in points if isinstance(v, str)]
    if kind in {"invalid-utf8", "control-character"}:
        if not strings:
            return None
        marker = "zal-fuzz"
        raw = encode(replace(document, rng.choice(strings), marker))
        return raw.replace(marker.encode("utf-8"), b"\xff" if kind == "invalid-utf8" else b"\x01", 1)
    if kind == "lone-surrogate":
        return json.dumps(replace(document, path, "\ud800")).encode("ascii")
    if kind == "huge-integer":
        marker = "zal-fuzz-number"
        return encode(replace(document, path, marker)).replace(f'"{marker}"'.encode(), b"9" * HUGE_DIGITS, 1)
    if kind == "nan":
        marker = "zal-fuzz-number"
        return encode(replace(document, path, marker)).replace(f'"{marker}"'.encode(), b"NaN", 1)
    raise ValueError(kind)


# -- execution ------------------------------------------------------------------------------------------------------
def identities(tree):
    script = ("from workflow import checker_identity; import json; print(json.dumps([checker_identity()]))")
    return json.loads(subprocess.check_output([sys.executable, "-B", "-c", script], cwd=tree / "integrations/zal"))


def files(directory):
    return {str(p.relative_to(directory)): p.read_bytes() for p in sorted(directory.rglob("*")) if p.is_file()}


def execute(tree, name, arguments, inputs, request, scratch):
    """Run one route in tree; return (exit, stdout, stderr, written digests, written bytes), then restore scratch."""
    before = files(scratch)
    before_dirs = {p for p in scratch.rglob("*") if p.is_dir()}
    command = [sys.executable, "-B", *(arg.format_map(inputs) for arg in arguments)]
    try:
        process = subprocess.run(command, cwd=tree / "integrations/zal", input=request, capture_output=True,
                                 text=True, errors="replace",
                                 env={**os.environ, "ZENO_FCIS_BIN": str(inputs["native"])},
                                 timeout=routes.WATCHDOG_SECONDS)
        outcome = [process.returncode, process.stdout, process.stderr]
    except subprocess.TimeoutExpired:
        outcome = ["timeout", "", ""]
    after = files(scratch)
    written = {path: data for path, data in after.items() if before.get(path) != data}
    new_dirs = {p for p in scratch.rglob("*") if p.is_dir()} - before_dirs
    for path in sorted(set(after) - set(before)):
        (scratch / path).unlink()
    for path, data in before.items():
        if after.get(path) != data:
            (scratch / path).write_bytes(data)
    for directory in sorted(new_dirs, key=lambda p: -len(p.parts)):
        shutil.rmtree(directory, ignore_errors=True)
    written_dirs = [str(d.relative_to(scratch)) + "/" for d in new_dirs]
    digests = {path: hashlib.sha256(data).hexdigest() for path, data in written.items()}
    digests.update(dict.fromkeys(written_dirs, None))
    return (*outcome, digests, written)


HEX64 = __import__("re").compile(r"\b[0-9a-f]{64}\b")
KNOWN = {"relational-vendor-adapter-context"}  # Decision 88a59be42375: 2.8 known limitation.


def same(candidate, baseline, substitutions):
    """Equal outcomes across trees: exit, stdout, stderr and written files, identities substituted, digests masked."""
    def norm(text):
        for old, new in substitutions:
            text = text.replace(old, new)
        return HEX64.sub("<digest>", text)
    return (candidate[0] == baseline[0] and norm(candidate[1]) == norm(baseline[1])
            and norm(candidate[2]) == norm(baseline[2])
            and {k: norm(v.decode("utf-8", "replace")) for k, v in candidate[4].items()} ==
            {k: norm(v.decode("utf-8", "replace")) for k, v in baseline[4].items()})


def judge(name, expected, candidate, fixture="fuzz"):
    """Oracle failures of one candidate execution; 'accepted' means the baseline comparison decides."""
    exit_code, stdout, stderr, written, _ = candidate
    failures = []
    if "Traceback (most recent call last)" in stdout + stderr:
        failures.append("traceback")
    if exit_code == "timeout":
        return failures + ["timeout"], False
    want, outcome, _ = routes.OUTCOMES.get((fixture, name), (expected, "refused", None))
    refused = routes.refusal_output(name, stdout, stderr, fixture)
    if exit_code == 0 and not (expected == 0 and refused):
        return failures, True
    if exit_code not in (expected, want):
        failures.append(f"exit {exit_code}, documented {expected}")
    if written and outcome != "recorded":
        failures.append("refusal wrote " + ", ".join(sorted(written)))
    if not refused:
        failures.append("missing refusal output")
    return failures, False


class Runner:
    def __init__(self, baseline, native, scratch):
        self.baseline, self.native, self.scratch = baseline, native, scratch
        old, new = identities(baseline), identities(ROOT)
        # Checker identities, then the two trees' own paths, which outputs that name a source file carry.
        self.substitutions = [*zip(old, new), (str(baseline.resolve()), str(ROOT)), (str(baseline), str(ROOT))]
        self.registered = {row[0]: (int(row[1]), row[2:]) for row in routes.registered_routes()}

    def run(self, name, payload, fixture="fuzz"):
        expected, arguments = self.registered[name]
        directory = Path(tempfile.mkdtemp(dir=self.scratch))
        try:
            inputs = routes.Inputs(directory, self.native, payload=(payload, payload))
            for argument in arguments:  # Prepare every input before observing the filesystem.
                argument.format_map(inputs)
            request = ""
            if name == "mcp-workspace":
                request = '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"zal_read","arguments":{}}}\n'
            elif name == "terminal-review-propose":
                request = f"propose {inputs['object']}\nquit\n"
            compare = not any(slot in argument for slot in SESSION_INPUTS for argument in arguments)
            candidate = execute(ROOT, name, arguments, inputs, request, directory)
            failures, accepted = judge(name, expected, candidate)
            if not (failures or accepted) or (accepted and not compare):
                kind = "known" if failures and name in KNOWN else ("new" if failures else "ok")
                return kind, failures, candidate[0]
            baseline = execute(self.baseline, name, arguments, inputs, request, directory)
            identical = same(candidate, baseline, self.substitutions)
            if accepted and not failures:
                return ("ok", [], 0) if identical else ("new", ["accepted outcome differs from baseline"], 0)
            if name in KNOWN:
                return "known", failures, candidate[0]
            return ("pre-existing" if identical else "new"), failures, candidate[0]
        finally:
            shutil.rmtree(directory, ignore_errors=True)


def minimize(runner, name, payload, failures):
    """Fewer keys and items, then less depth, while the same failure kinds persist; bounded by MINIMIZE_EXECUTIONS."""
    signature = sorted(f.split(" ")[0] for f in failures)
    spent = 0
    try:
        document = json.loads(payload)
    except (ValueError, UnicodeError, RecursionError):
        return payload, spent  # Undecodable or past the decoder: the payload is already its own class's minimum.
    changed = True
    while changed and spent < MINIMIZE_EXECUTIONS:
        changed = False
        for path, item in sorted(nodes(document), key=lambda row: len(row[0])):
            if spent >= MINIMIZE_EXECUTIONS or not path:
                continue
            parent = dict(nodes(document))[path[:-1]]
            smaller = ({k: v for k, v in parent.items() if k != path[-1]} if isinstance(parent, dict)
                       else [v for i, v in enumerate(parent) if i != path[-1]])
            candidate = replace(document, path[:-1], smaller)
            spent += 1
            _, got, _ = runner.run(name, encode(candidate))
            if sorted(f.split(" ")[0] for f in got) == signature:
                document, changed = candidate, True
                break
    return encode(document), spent


def keep(name, payload, failures, seed, mutation):
    REGRESSIONS.mkdir(exist_ok=True)
    digest = hashlib.sha256(name.encode() + b"\0" + payload).hexdigest()[:12]
    path = REGRESSIONS / f"{name}-{digest}.json"
    record = {"schema": "zal/route-fuzz-regression/1", "route": name, "mutation": mutation, "seed": seed,
              "failures": failures, "payload_base64": base64.b64encode(payload).decode("ascii")}
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return path


def inputs_for(name, rng, documents):
    """(payload bytes, mutation) for one execution of route name."""
    mutation = rng.choice(MUTATIONS)
    formats = [fmt for fmt, (_, _, names) in FORMATS.items() if name in names]
    if formats and rng.random() < 0.75:
        schemas, seeds, bound = documents[rng.choice(formats)]
        document = rng.choice(seeds) if seeds and rng.random() < 0.5 else generate(rng.choice(schemas), rng)
    else:
        document = rng.choice(documents["fixtures"])
        bound = routes.RIGHT_SHAPE_DEPTH
    payload = mutate(mutation, document, bound, rng)
    return (payload, mutation) if payload is not None else (encode(document), "generated")


def corpus(module, attribute):
    """Shipped documents of a format, for seeds; generated workspaces stand in for the workspace format."""
    import input_schema as S

    schemas = schema_of(module, attribute)
    seeds = []
    for path in sorted(ROOT.rglob("*.json")):
        if "node_modules" in path.parts or "fuzz-regressions" in path.parts or path.stat().st_size > 1 << 20:
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            for schema in schemas:
                S.validate(value, schema, S.raising(ValueError))
                seeds.append(value)
                break
        except (ValueError, UnicodeError, RecursionError):
            continue
    bound = max(S.max_depth(schema) for schema in schemas)
    return schemas, seeds[:16], bound


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--baseline", type=Path, required=True, help="extracted predecessor tree (ead1d6b6)")
    parser.add_argument("--native", type=Path, required=True, help="pinned zeno-fcis CLI")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--budget-seconds", type=float, required=True, help="caller wall-time budget for fuzzing")
    parser.add_argument("--output", type=Path, required=True, help="new JSON report on the build drive")
    parser.add_argument("--route", action="append", help="registered route to fuzz, repeatable (default: all)")
    parser.add_argument("--regressions", action="store_true", help="replay kept reproductions first")
    parser.add_argument("--keep", action="store_true", help="keep a minimized reproduction of each failure")
    options = parser.parse_args()
    sys.path[:0] = [str(ZAL), str(ROOT)]
    os.chdir(ZAL)
    scratch = Path(tempfile.mkdtemp(prefix="zal-route-fuzz-"))
    runner = Runner(options.baseline.resolve(strict=True), options.native.resolve(strict=True), scratch)
    names = options.route or list(runner.registered)
    unknown = set(names) - set(runner.registered)
    if unknown:
        parser.error(f"unregistered routes: {sorted(unknown)}")
    report = {"schema": SCHEMA, "seed": options.seed, "budget_seconds": options.budget_seconds, "routes": len(names),
              "mutations": list(MUTATIONS), "byte_caps": BYTE_CAPS, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
              "regressions": [], "failures": [], "counts": {}}
    if options.regressions and REGRESSIONS.is_dir():
        for path in sorted(REGRESSIONS.glob("*.json")):
            record = json.loads(path.read_text())
            kind, failures, code = runner.run(record["route"], base64.b64decode(record["payload_base64"]))
            report["regressions"].append({"file": path.name, "route": record["route"], "class": kind,
                                          "failures": failures})
    rng = random.Random(options.seed)
    documents = {fmt: corpus(module, attribute) for fmt, (module, attribute, _) in FORMATS.items()}
    # The driver's fixtures as decoded documents; the 30,000-level array is past the decoder, so [] stands in for it.
    documents["fixtures"] = [json.loads(routes.FIXTURES[name]()[0]) if name != "deep-30000" else []
                             for name in sorted(routes.FIXTURES)]
    # Measure one execution per route; the measured mean sets the execution count for the remaining budget.
    started = time.monotonic()
    executions = []
    for name in names:
        payload, mutation = inputs_for(name, rng, documents)
        kind, failures, code = runner.run(name, payload)
        executions.append((name, mutation, kind, failures, code, payload))
    measured = (time.monotonic() - started) / len(names)
    remaining = max(0, int((options.budget_seconds - (time.monotonic() - started)) / measured))
    report.update(measured_seconds_per_execution=round(measured, 4), calibration_executions=len(names),
                  planned_executions=remaining)
    journal = options.output.with_suffix(".failures.jsonl").open("x")
    for name, mutation, kind, failures, code, payload in executions:
        if failures:
            journal.write(json.dumps({"route": name, "mutation": mutation, "class": kind, "failures": failures,
                                      "payload_base64": base64.b64encode(payload).decode("ascii")}) + "\n")
    for index in range(remaining):
        name = names[index % len(names)]
        payload, mutation = inputs_for(name, rng, documents)
        kind, failures, code = runner.run(name, payload)
        executions.append((name, mutation, kind, failures, code, payload))
        if failures:
            journal.write(json.dumps({"route": name, "mutation": mutation, "class": kind, "failures": failures,
                                      "payload_base64": base64.b64encode(payload).decode("ascii")}) + "\n")
            journal.flush()
    journal.close()
    counts = report["counts"]
    for name, mutation, kind, failures, code, payload in executions:
        row = counts.setdefault(name, {"executions": 0, "accepted": 0, "refused": 0, "new": 0, "pre-existing": 0,
                                       "known": 0})
        row["executions"] += 1
        row["accepted" if code == 0 else "refused"] += 1
        if failures:
            row[kind] += 1
            report["failures"].append({"route": name, "mutation": mutation, "class": kind, "failures": failures,
                                       "payload_sha256": hashlib.sha256(payload).hexdigest(),
                                       "payload_bytes": len(payload),
                                       "payload_base64": base64.b64encode(payload).decode("ascii")})
    classes = [entry["class"] for entry in report["failures"]]
    report.update(executions=len(executions), failing_executions=len(classes), new=classes.count("new"),
                  pre_existing=classes.count("pre-existing"), known=classes.count("known"),
                  finished_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ"))
    with options.output.open("x") as stream:  # The verdict is recorded before any minimization runs.
        stream.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if options.keep:
        # One minimized reproduction per route and failure signature; each costs at most MINIMIZE_EXECUTIONS.
        kept = {}
        for entry in report["failures"]:
            signature = (entry["route"], entry["class"], tuple(sorted(f.split(" ")[0] for f in entry["failures"])))
            if signature in kept:
                entry["reproduction"] = kept[signature]
                continue
            payload = base64.b64decode(entry["payload_base64"])
            small, spent = minimize(runner, entry["route"], payload, entry["failures"])
            path = keep(entry["route"], small, entry["failures"], options.seed, entry["mutation"])
            kept[signature] = str(path.relative_to(ROOT))
            entry.update(minimized_bytes=len(small), minimization_executions=spent, reproduction=kept[signature])
        options.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    shutil.rmtree(scratch, ignore_errors=True)
    print(json.dumps({key: report[key] for key in ("seed", "routes", "executions", "failing_executions", "new",
                                                   "pre_existing", "known", "measured_seconds_per_execution")}))
    return 1 if report["new"] or any(row["class"] == "new" for row in report["regressions"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
