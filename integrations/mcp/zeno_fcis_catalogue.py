"""Read-only access to the 2.8 catalogue workbench: the unified index, syllabus coverage, ZAL-derived filtering,
fresh rechecks and bounded finite search for registered goals.

Every call runs `tools/catalogue_workbench/cli.py` from the repository root as a separate process with a time limit
and checks the response contract. Nothing here writes to the repository, admits an entry, or grants authority.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "tools" / "catalogue_workbench" / "cli.py"
ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
KINDS = ("goal", "operator", "recipe", "family", "kernel", "idiom", "palette")
GOALS = ("membership", "first-original-index", "batch-lower-bounds", "graph-reachability")
ENTRY_ID = re.compile(r"(goal|operator|recipe|family|kernel|idiom|palette):[a-z0-9][a-z0-9._-]{0,127}")
CLASS_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


class CatalogueToolError(ValueError):
    """A refused catalogue request."""


def _run(arguments, timeout=900, accept=(0,)):
    """Run the CLI in its own process group; at the time limit the whole group is killed, children included."""
    try:
        process = subprocess.Popen([sys.executable, "-B", str(CLI), *arguments], cwd=ROOT, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, start_new_session=True)
    except OSError as error:
        raise CatalogueToolError("The catalogue command could not start.") from error
    try:
        stdout, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise CatalogueToolError("The catalogue command did not complete within its time limit.") from error
    try:
        value = json.loads(stdout)
    except json.JSONDecodeError as error:
        raise CatalogueToolError("Invalid catalogue response.") from error
    if process.returncode not in accept or (isinstance(value, dict) and value.get("status") == "refused"):
        reason = value.get("reason") if isinstance(value, dict) else None
        raise CatalogueToolError(reason or f"The catalogue command exited {process.returncode}.")
    return value, process.returncode


def _checked(value, schema):
    if not isinstance(value, dict) or value.get("schema") != schema or value.get("authority") not in ("none", None):
        raise CatalogueToolError("Unexpected catalogue response contract.")
    return value


def catalogue_summary() -> dict[str, Any]:
    """Counts by kind, evidence state, evidence basis, target and quality grade, the unmet grade criteria most
    frequent first, the defect log status, syllabus coverage totals and source status.

    Every count comes from evidence re-established during the call (rechecked now, or a record whose binding to the
    current bytes was verified now)."""
    return _checked(_run(["catalogue", "--summary"])[0], "zeno-fcis/catalogue-summary/1")


def catalogue_coverage() -> dict[str, Any]:
    """Status of every problem of the declared 75-problem syllabus: checked, example-only or missing."""
    return _checked(_run(["coverage"])[0], "zeno-fcis/catalogue-coverage/1")


def catalogue_entry(entry_id: str) -> dict[str, Any]:
    """One index entry with every check rerun live now: contract, evidence with its check and basis, quality grade
    with the criteria behind it, further checks, syllabus, sources and dedup scope."""
    if not isinstance(entry_id, str) or not ENTRY_ID.fullmatch(entry_id):
        raise CatalogueToolError("Use an exact entry id such as kernel:abs-x86 from catalogue_query.")
    return _checked(_run(["show", "--id", entry_id], accept=(0,))[0], "zeno-fcis/catalogue-entry/1")


def catalogue_query(classes: list[str], kind: str | None = None) -> dict[str, Any]:
    """Entries whose ZAL-derived ontology classes include every given class; unknown is not false."""
    if (not isinstance(classes, list) or not 1 <= len(classes) <= 8
            or any(not isinstance(name, str) or not CLASS_NAME.fullmatch(name) for name in classes)):
        raise CatalogueToolError("Supply 1-8 ontology class names such as MachineKernel or TargetRV64I.")
    if kind is not None and kind not in KINDS:
        raise CatalogueToolError("kind must be one of " + ", ".join(KINDS))
    arguments = ["query"] + [part for name in classes for part in ("--class", name)]
    if kind is not None:
        arguments += ["--kind", kind]
    return _checked(_run(arguments)[0], "zeno-fcis/catalogue-query/1")


def catalogue_recheck(entry_id: str) -> dict[str, Any]:
    """Rerun one entry's checks now, with native execution for x86 kernels. Status established, refuted,
    not-established or stale; the index stores no verdict."""
    if not isinstance(entry_id, str) or not ENTRY_ID.fullmatch(entry_id):
        raise CatalogueToolError("Use an exact entry id such as kernel:abs-x86 from catalogue_query.")
    value, _ = _run(["recheck", "--id", entry_id], accept=(0, 1, 2, 65))
    return _checked(value, "zeno-fcis/catalogue-recheck/1")


def catalogue_defects() -> dict[str, Any]:
    """The defect log: each defect or process gap with its cause, why earlier checks missed it, its containment,
    the process change and the tests that guard it, validated, with counts and the open and unguarded records."""
    value, _ = _run(["defects"], timeout=120, accept=(0, 1))
    return _checked(value, "zeno-fcis/catalogue-defects/1")


def workbench_search(goal: str, max_candidates: int = 32) -> dict[str, Any]:
    """Bounded finite search for one registered goal, routed by the in-tree ZAL frontend and checked case by case."""
    if goal not in GOALS:
        raise CatalogueToolError("goal must be one of " + ", ".join(GOALS))
    if type(max_candidates) is not int or not 1 <= max_candidates <= 32:
        raise CatalogueToolError("max_candidates must be an integer in 1..32")
    value, code = _run(["search", "--goal", goal, "--max-candidates", str(max_candidates)], accept=(0, 1, 2))
    if not isinstance(value, dict) or "outcome" not in value or "source_identity" not in value:
        raise CatalogueToolError("Unexpected search response contract.")
    return dict(value, exit=code, authority="none")


TOOLS = (catalogue_summary, catalogue_coverage, catalogue_entry, catalogue_query, catalogue_recheck,
         catalogue_defects, workbench_search)
