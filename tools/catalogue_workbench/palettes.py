"""Machine-code instruction palettes: closed records, validation and measured effectiveness.

A palette is a list of at most 32 instruction forms that exact search and `realize` may use. A family palette is
written once for an idiom family (rightmost-bit tricks, compare-and-select, carry chains, saturation, sign and
absolute value) and measured against every library register problem of its target and input/output shape: the
library problem keeps its specification, length bound and objective, its grammar is replaced by the palette, and
exact search runs at a fixed budget.

    python3 -B tools/catalogue_workbench/palettes.py validate --dir test-data/machine-code/palettes
    python3 -B tools/catalogue_workbench/palettes.py measure --palette FILE --out FILE [--problem NAME]...

The machine-code tool decides everything here. Form admission uses its own problem validation, proposal encoder
and checker palette rule, loaded from `tools/machine_code` under a private module name (nothing is added to
`sys.path`). Measurement runs the tool's CLI in a child process, one at a time, under `nice -n 10` with a 3 GiB
address-space limit. A measured outcome is a record of one search at one budget: "none-within-budget" is never a
claim that no kernel exists, and a reached or lower cost says nothing about programs outside the palette.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MACHINE = ROOT / "tools" / "machine_code"
KERNELS = ROOT / "test-data" / "machine-code" / "kernels"
SCHEMA = "zeno-fcis/machine-palette/1"
MAX_FORMS = 32
BUDGET = {"max_candidates": 100_000, "max_checks": 128, "deadline_ms": 60_000, "solver_ms": 2000}
PROFILE1 = ("x86_64-sysv-register/1", "rv64i-register/1")
PROFILE2 = ("x86_64-sysv-register/2", "rv64i-register/2")
STATUSES = ("reached-library-cost", "below-library-cost", "above-library-cost", "none-within-budget", "refused")
FOUND = ("reached-library-cost", "below-library-cost", "above-library-cost")
TOP_KEYS = {"schema", "name", "target", "family", "summary", "forms", "inputs", "outputs", "rules", "measured"}
MEASURED_KEYS = {"budget", "date", "checker_sources_sha256", "outcomes"}
OUTCOME_KEYS = {"problem", "status", "found_cost", "library_cost", "proposed", "seconds", "stop_reason"}
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
FAMILY = re.compile(r"[a-z][a-z0-9-]{0,47}")
STOP = re.compile(r"[a-z][a-z0-9-]{0,63}")
SOURCE = re.compile(r"[A-Za-z0-9_]{1,64}\.py")
SHA256 = re.compile(r"[0-9a-f]{64}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PRINTABLE = re.compile(r"[ -~]+")
_PACKAGE = "zeno_palettes_machine_code"


class PaletteRefused(ValueError):
    """A palette record, or a request about one, that is refused with a stated reason."""


def _require(condition: bool, reason: str):
    if not condition:
        raise PaletteRefused(reason)


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def _pairs(items):
    result = {}
    for key, value in items:
        _require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _bad_constant(value):
    raise PaletteRefused(f"non-JSON constant: {value}")


def read_json(path: Path):
    path = Path(path)
    _require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 1 << 20,
             f"{path.name}: JSON input must be a regular non-symlink file of at most 1 MiB")
    return json.loads(path.read_text(encoding="ascii"), object_pairs_hook=_pairs, parse_constant=_bad_constant)


def _machine(name: str):
    """One module of the repository's `tools/machine_code` package, loaded under a private package name."""
    if _PACKAGE not in sys.modules:
        spec = importlib.util.spec_from_file_location(_PACKAGE, MACHINE / "__init__.py",
                                                      submodule_search_locations=[str(MACHINE)])
        package = importlib.util.module_from_spec(spec)
        sys.modules[_PACKAGE] = package
        try:
            spec.loader.exec_module(package)
        except BaseException:
            del sys.modules[_PACKAGE]
            raise
    return importlib.import_module(f"{_PACKAGE}.{name}")


_MODEL = _machine("model")  # the machine-code tool's own limits
# A measurement runs the tool's `search`, so its solver budget has that command's ceiling.
BUDGET_RANGES = {"max_candidates": (1, 100_000), "max_checks": (1, 128), "deadline_ms": (1, 60_000),
                 "solver_ms": (1, _MODEL.SOLVER_MS_CEILINGS["search"])}


def _probe_problem(target: str, inputs: int, outputs: int, forms: list) -> dict:
    """The smallest problem of the palette's shape that declares `forms` as its grammar."""
    if target in PROFILE1:
        return {"schema": "zeno-fcis/machine-problem/1", "target": target, "inputs": ["x", "y"],
                "expression": ["const", "0"], "grammar": forms, "max_instructions": 1, "objective": "bytes"}
    return {"schema": "zeno-fcis/machine-problem/2", "target": target, "inputs": [f"in{i}" for i in range(inputs)],
            "outputs": [["const", "0"]] * outputs, "grammar": forms, "max_instructions": 1, "objective": "bytes"}


def tool_admits(target: str, inputs: int, outputs: int, forms: list):
    """Refuse unless the machine-code tool admits `forms` as the grammar of a problem of this target and shape.

    Three of the tool's own rules run: the closed problem validator (at most 32 forms, atom shapes), the proposal
    encoder used by `open` (every form encodes, no two forms share an encoding) and the independent checker's
    palette rule (`InvalidDeclaredInstruction`)."""
    session = _machine("session")
    try:
        problem = session._validated(_probe_problem(target, inputs, outputs, forms))
        session._grammar(problem)
        session._checker(problem)._palette(problem["target"], problem["grammar"])
    except (ValueError, KeyError, TypeError, IndexError, OverflowError) as error:
        raise PaletteRefused(f"the machine-code tool refuses the palette: {error or type(error).__name__}") from None


def library(directory: Path = KERNELS) -> dict:
    """Library entry name -> {target, inputs, outputs, cost, objective, problem}, from every entry file."""
    entries = {}
    for path in sorted(Path(directory).glob("*.json")):
        value = read_json(path)
        problem = value["problem"]
        entries[value["name"]] = {"target": problem["target"], "inputs": len(problem["inputs"]),
                                  "outputs": len(problem["outputs"]) if "outputs" in problem else 1,
                                  "cost": value["cost"], "objective": problem["objective"], "problem": problem}
    return entries


def _rank(cost: dict, objective: str) -> tuple:
    other = "instructions" if objective == "bytes" else "bytes"
    return cost[objective], cost[other]


def compare(found: dict, library_cost: dict, objective: str) -> str:
    """The outcome status of a checked kernel against the library cost, objective first and then the other cost,
    as the search ranks candidates."""
    mine, theirs = _rank(found, objective), _rank(library_cost, objective)
    return "reached-library-cost" if mine == theirs else "below-library-cost" if mine < theirs else "above-library-cost"


def _cost(value, where: str) -> dict:
    _require(type(value) is dict and set(value) == {"bytes", "instructions"}, f"{where}: cost fields differ")
    _require(type(value["bytes"]) is int and 1 <= value["bytes"] <= 256, f"{where}: bytes outside 1..256")
    _require(type(value["instructions"]) is int and 0 <= value["instructions"] <= _MODEL.MAX_BODY_INSTRUCTIONS,
             f"{where}: instructions outside 0..{_MODEL.MAX_BODY_INSTRUCTIONS}")
    return value


def _text(value, limit: int, where: str) -> str:
    _require(type(value) is str and 1 <= len(value) <= limit and PRINTABLE.fullmatch(value) is not None,
             f"{where} must be 1..{limit} printable ASCII characters")
    return value


def _shape(entry: dict):
    target, inputs, outputs = entry["target"], entry["inputs"], entry["outputs"]
    _require(target in PROFILE1 + PROFILE2, "target must be a register target of profile 1 or 2")
    _require(type(inputs) is int and type(outputs) is int, "inputs and outputs must be integers")
    if target in PROFILE1:
        _require(inputs == 2 and outputs == 1, "a profile-1 palette has 2 inputs and 1 output")
    else:
        _require(0 <= inputs <= 6 and 1 <= outputs <= 2, "a profile-2 palette has 0..6 inputs and 1..2 outputs")


def validate(entry: dict, kernels: Path = KERNELS, draft: bool = False) -> dict:
    """Return `entry` when it is a valid palette record; otherwise raise PaletteRefused with the reason.

    A draft (for `measure`) may omit `measured`; every other field is checked in full."""
    _require(type(entry) is dict, "a palette record is a JSON object")
    keys = TOP_KEYS - ({"measured"} if draft and "measured" not in entry else set())
    _require(set(entry) == keys, "palette fields differ from the closed schema: " + ",".join(sorted(set(entry) ^ keys)))
    _require(entry["schema"] == SCHEMA, "unsupported palette schema")
    _require(type(entry["name"]) is str and NAME.fullmatch(entry["name"]) is not None, "name must match " + NAME.pattern)
    _require(type(entry["family"]) is str and FAMILY.fullmatch(entry["family"]) is not None,
             "family must match " + FAMILY.pattern)
    _text(entry["summary"], 300, "summary")
    _shape(entry)
    forms = entry["forms"]
    _require(type(forms) is list and 1 <= len(forms) <= MAX_FORMS, f"forms must hold 1..{MAX_FORMS} instruction forms")
    for index, form in enumerate(forms):
        try:
            tool_admits(entry["target"], entry["inputs"], entry["outputs"], [form])
        except PaletteRefused as error:
            raise PaletteRefused(f"form {index} {json.dumps(form)}: {error}") from None
    tool_admits(entry["target"], entry["inputs"], entry["outputs"], forms)
    rules = entry["rules"]
    _require(type(rules) is list and len(rules) <= 12, "rules must be a list of at most 12 strings")
    for rule in rules:
        _text(rule, 160, "each rule")
    if "measured" in entry:
        _measured(entry, kernels)
    return entry


def _measured(entry: dict, kernels: Path):
    measured = entry["measured"]
    _require(type(measured) is dict and set(measured) == MEASURED_KEYS, "measured fields differ from the closed schema")
    budget = measured["budget"]
    _require(type(budget) is dict and set(budget) == set(BUDGET_RANGES), "budget fields differ from the closed schema")
    for key, (low, high) in BUDGET_RANGES.items():
        _require(type(budget[key]) is int and low <= budget[key] <= high, f"budget {key} outside {low}..{high}")
    date = measured["date"]
    _require(type(date) is str and DATE.fullmatch(date) is not None, "date must be YYYY-MM-DD")
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        raise PaletteRefused("date is not a calendar date") from None
    sources = measured["checker_sources_sha256"]
    _require(type(sources) is dict and sources, "checker_sources_sha256 must name the checker source files")
    for name, value in sources.items():
        _require(SOURCE.fullmatch(name) is not None and type(value) is str and SHA256.fullmatch(value) is not None,
                 "checker_sources_sha256 maps a .py file name to a lowercase SHA-256")
    outcomes = measured["outcomes"]
    _require(type(outcomes) is list, "outcomes must be a list")
    known = library(kernels)
    seen = set()
    for outcome in outcomes:
        _outcome(entry, outcome, known, budget)
        _require(outcome["problem"] not in seen, f"outcome for {outcome['problem']} is repeated")
        seen.add(outcome["problem"])


def _outcome(entry: dict, outcome, known: dict, budget: dict):
    _require(type(outcome) is dict and set(outcome) == OUTCOME_KEYS, "outcome fields differ from the closed schema")
    name = outcome["problem"]
    _require(type(name) is str and name in known, f"outcome names no library entry: {name}")
    kernel = known[name]
    _require(kernel["target"] == entry["target"], f"outcome {name} has target {kernel['target']}, not the palette's")
    _require((kernel["inputs"], kernel["outputs"]) == (entry["inputs"], entry["outputs"]),
             f"outcome {name} has another input/output shape than the palette")
    status = outcome["status"]
    _require(status in STATUSES, f"outcome {name}: unknown status")
    _require(outcome["library_cost"] == _cost(outcome["library_cost"], f"outcome {name} library_cost")
             and outcome["library_cost"] == kernel["cost"], f"outcome {name}: library_cost differs from the entry")
    if status in FOUND:
        found = _cost(outcome["found_cost"], f"outcome {name} found_cost")
        _require(compare(found, kernel["cost"], kernel["objective"]) == status,
                 f"outcome {name}: status disagrees with the found and library costs")
    else:
        _require(outcome["found_cost"] is None, f"outcome {name}: {status} carries no found_cost")
    proposed = outcome["proposed"]
    _require(type(proposed) is int and 0 <= proposed <= budget["max_candidates"],
             f"outcome {name}: proposed outside 0..max_candidates")
    seconds = outcome["seconds"]
    _require(type(seconds) in (int, float) and math.isfinite(seconds) and 0 <= seconds <= 3600,
             f"outcome {name}: seconds outside 0..3600")
    _require(type(outcome["stop_reason"]) is str and STOP.fullmatch(outcome["stop_reason"]) is not None,
             f"outcome {name}: stop_reason must match " + STOP.pattern)


def load(directory: Path) -> dict:
    """Palette name -> record for every `<name>.json` in `directory`, read strictly (canonical JSON, file named after
    the record). Only a README.md may sit beside them."""
    directory = Path(directory)
    _require(directory.is_dir() and not directory.is_symlink(), f"{directory}: not a directory")
    palettes = {}
    for path in sorted(directory.iterdir()):
        if path.name == "README.md":
            continue
        _require(path.suffix == ".json" and path.is_file() and not path.is_symlink(), f"{path.name}: unexpected file")
        entry = read_json(path)
        _require(path.read_bytes() == canonical(entry) + b"\n", f"{path.name}: not canonical JSON with one newline")
        _require(type(entry) is dict and entry.get("name") == path.stem, f"{path.name}: file name differs from name")
        palettes[path.stem] = entry
    return palettes


def checker_sources() -> dict:
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(MACHINE.glob("*.py"))}


def _limits():
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))
    os.nice(10)


def _tool(*args, timeout: int) -> tuple:
    """(exit status, parsed JSON or None, wall seconds) for one machine-code CLI command run from the root."""
    began = time.monotonic()
    try:
        done = subprocess.run([sys.executable, "-B", "-m", "tools.machine_code.run", *args], cwd=ROOT,
                              capture_output=True, text=True, timeout=timeout, preexec_fn=_limits)
    except subprocess.TimeoutExpired:
        return None, None, time.monotonic() - began
    try:
        parsed = json.loads(done.stdout) if done.stdout.strip() else None
    except json.JSONDecodeError:
        parsed = None
    return done.returncode, parsed if type(parsed) is dict else None, time.monotonic() - began


def shaped_problems(entry: dict, kernels: Path = KERNELS) -> list:
    """Names of the library entries with the palette's target and input/output shape, sorted."""
    return sorted(name for name, kernel in library(kernels).items()
                  if (kernel["target"], kernel["inputs"], kernel["outputs"])
                  == (entry["target"], entry["inputs"], entry["outputs"]))


def effectiveness(entry: dict, problems=None, budget: dict = BUDGET, kernels: Path = KERNELS,
                  artifacts: Path = None, progress=None) -> list:
    """Measure the palette: one outcome per library problem of its target and shape (or the named subset).

    Each problem keeps its library specification, length bound and objective; its grammar becomes the palette.
    Exact search runs once at `budget`. With `artifacts`, a kernel below the library cost is also emitted and
    replayed into `artifacts/<problem>/`; the library itself is never changed."""
    validate(entry, kernels, draft=True)
    known = library(kernels)
    shaped = shaped_problems(entry, kernels)
    if problems is None:
        problems = shaped
    for name in problems:
        _require(name in shaped, f"{name} is not a library problem of the palette's target and shape")
    _require(set(budget) == set(BUDGET_RANGES), "budget fields differ")
    outcomes = []
    with tempfile.TemporaryDirectory(prefix="palette-measure-") as scratch:
        for name in problems:
            kernel = known[name]
            problem = dict(kernel["problem"], grammar=entry["forms"])
            work = Path(scratch) / name
            work.mkdir()
            (work / "problem.json").write_bytes(canonical(problem) + b"\n")
            outcome = {"problem": name, "status": "refused", "found_cost": None, "library_cost": kernel["cost"],
                       "proposed": 0, "seconds": 0.0, "stop_reason": "refused"}
            status, result, _ = _tool("open", "--problem", str(work / "problem.json"), "--session",
                                      str(work / "session"), timeout=300)
            if status == 0 and result is not None and result.get("status") == "opened":
                status, result, seconds = _tool(
                    "search", "--session", str(work / "session"),
                    "--max-candidates", str(budget["max_candidates"]), "--max-checks", str(budget["max_checks"]),
                    "--deadline-ms", str(budget["deadline_ms"]), "--solver-ms", str(budget["solver_ms"]),
                    timeout=budget["deadline_ms"] // 1000 + 300)
                outcome["seconds"] = round(seconds, 3)
            if result is not None and result.get("status") == "refused":
                pass  # the tool's own refusal, of the problem or of the search request
            elif result is None or result.get("status") not in ("checked-candidate", "no-checked-candidate",
                                                                 "inconclusive"):
                # A crash or a timeout is not a refusal: the question stays open.
                outcome.update(status="none-within-budget",
                               stop_reason="process-timeout" if status is None else "tool-error")
            else:
                proposed = result.get("proposed")
                outcome["proposed"] = proposed if type(proposed) is int else 0
                stop = result.get("stop_reason")
                outcome["stop_reason"] = stop if type(stop) is str and STOP.fullmatch(stop) else "inconclusive"
                verdicts = result.get("checker_verdicts")
                if outcome["stop_reason"] == "grammar-exhausted" and (type(verdicts) is not list or any(
                        type(v) is not dict or v.get("status") not in ("equivalent", "counterexample", "refused")
                        for v in verdicts)):
                    # An undecided checker answer: exhausting the grammar no longer rules out a kernel.
                    outcome["stop_reason"] = "grammar-exhausted-undecided"
                if result["status"] == "checked-candidate":
                    outcome["found_cost"] = _cost(result["cost"], f"search result for {name}")
                    outcome["status"] = compare(outcome["found_cost"], kernel["cost"], kernel["objective"])
                else:
                    outcome["status"] = "none-within-budget"
                    if result["status"] == "inconclusive":
                        outcome["stop_reason"] = "inconclusive"
            if outcome["status"] == "below-library-cost" and artifacts is not None:
                _keep(work, Path(artifacts) / name)
            outcomes.append(outcome)
            if progress is not None:
                progress(outcome)
    return outcomes


def _keep(work: Path, destination: Path):
    """Emit and replay a below-library-cost kernel; write the replay answer beside the artifact."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    _require(not destination.exists(), f"{destination}: already exists")
    status, emitted, _ = _tool("emit", "--session", str(work / "session"), "--out", str(destination), timeout=300)
    replayed = None
    if status == 0:
        _, replayed, _ = _tool("replay", "--artifact", str(destination), timeout=300)
    (destination.parent / (destination.name + ".replay.json")).write_bytes(
        canonical({"emit": emitted, "replay": replayed}) + b"\n")


def measure(entry: dict, problems=None, artifacts: Path = None, progress=None) -> dict:
    """The palette record with a freshly measured block (today's UTC date, current checker source hashes).

    An earlier measured block is replaced, not validated: once the library changes, its recorded library costs are
    stale by design, and remeasuring is how a palette record catches up."""
    draft = {key: value for key, value in entry.items() if key != "measured"}
    outcomes = effectiveness(draft, problems, artifacts=artifacts, progress=progress)
    measured = {"budget": dict(BUDGET), "date": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
                "checker_sources_sha256": checker_sources(), "outcomes": outcomes}
    return validate({**draft, "measured": measured})


def counts(entry: dict) -> dict:
    tally = {status: 0 for status in STATUSES}
    for outcome in entry.get("measured", {}).get("outcomes", []):
        tally[outcome["status"]] += 1
    return tally


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate or measure machine-code instruction palettes.")
    commands = parser.add_subparsers(dest="command", required=True)
    checked = commands.add_parser("validate", help="exit 0 only if every palette in the directory is valid")
    checked.add_argument("--dir", required=True, type=Path)
    measured = commands.add_parser("measure", help="search every library problem of the palette's shape with it")
    measured.add_argument("--palette", required=True, type=Path)
    measured.add_argument("--out", required=True, type=Path, help="new file; never overwrites")
    measured.add_argument("--problem", action="append", help="restrict to these library entries; repeatable")
    measured.add_argument("--artifacts", type=Path, help="emit and replay kernels below the library cost here")
    args = parser.parse_args(argv)
    if args.command == "validate":
        rows, valid = [], True
        try:
            palettes = load(args.dir)
        except (PaletteRefused, ValueError, OSError) as error:
            palettes, valid = {}, False
            rows.append({"palette": None, "status": "refused", "reason": str(error)})
        for name, entry in palettes.items():
            try:
                validate(entry)
                rows.append({"palette": name, "status": "valid", "forms": len(entry["forms"]), "counts": counts(entry)})
            except (PaletteRefused, ValueError, KeyError, TypeError) as error:
                valid = False
                rows.append({"palette": name, "status": "refused", "reason": str(error)})
        valid = valid and bool(palettes)
        print(json.dumps({"status": "valid" if valid else "refused", "palettes": rows}, sort_keys=True))
        return 0 if valid else 1
    try:
        _require(not args.out.exists(), f"{args.out}: already exists")
        entry = read_json(args.palette)
        report = lambda outcome: print(json.dumps(outcome, sort_keys=True), file=sys.stderr, flush=True)
        result = measure(entry, args.problem, args.artifacts, report)
    except (PaletteRefused, ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({"status": "refused", "reason": str(error)}, sort_keys=True))
        return 65
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("xb") as stream:
        stream.write(canonical(result) + b"\n")
    print(json.dumps({"status": "measured", "palette": result["name"], "counts": counts(result)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
