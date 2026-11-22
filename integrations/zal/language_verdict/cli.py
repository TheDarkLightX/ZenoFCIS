"""The standalone check command.

`python3 -I -B -m language_verdict KIND --issue I --language L [--candidate C]`

One closed output document on stdout; nothing else is written. Exits 0 for
the four positive statements, 2 for ordinary refusal or incomplete work,
and 3 for an internal disagreement. It never exits 1.
"""
import argparse
from pathlib import Path
import sys

from . import model, issue
from .grammar import IssuedGrammar
from .wire import Interrupted, Refusal, canonical, decode, digest, file_bytes, require


KINDS = ("admission", "scalar", "card", "reading")
POSITIVE = ("admitted", "qualified", "card-qualified", "reading-checked")
STATUSES = POSITIVE + ("candidate-term-refuted", "no-verdict", "incomplete")
VERDICT_SCHEMA = "zal/language-verdict/2"
PACKAGE = Path(__file__).resolve().parent
ZAL = PACKAGE.parent


def check_sha256():
    """Digest of the check's own source, bound into every verdict."""
    return digest(canonical({path.name: digest(path.read_bytes())
                             for path in sorted(PACKAGE.glob("*.py"))}))


def loaded_local():
    """Local modules the kind actually loaded, named by file digest."""
    loads = {}
    for name, module in sys.modules.items():
        file = getattr(module, "__file__", None)
        if file is None:
            continue
        path = Path(file).resolve()
        if path.is_relative_to(ZAL.parents[1]) and name != "__main__":
            loads[name] = digest(path.read_bytes())
    return dict(sorted(loads.items()))


def run_kind(kind, context, language, candidate):
    if kind == "admission":
        require(candidate is None, "admission takes no candidate", "malformed")
        return "admitted", {"definitions": len(language["definitions"]),
                            "shells": IssuedGrammar(language, [
                                p["domain"]["kind"] for p in
                                context["profile"]["ports"]]).shells}
    require(candidate is not None, "candidate required", "malformed")
    require(type(candidate) is dict, "candidate must be an object", "malformed")
    if kind == "scalar":
        require(context["issue"]["adapter"] == "learn", "issue names no learn tasks",
                "different-problem")
        task = next((t for t in context["tasks"] if t["id"] == candidate.get("task")),
                    None)
        require(task is not None, "unissued task id", "malformed")
        from .scalar import scalar_check
        return scalar_check(context, task, language, candidate)
    if kind == "card":
        require(context["issue"]["adapter"] == "joint", "issue names no joint tasks",
                "different-problem")
        task = next((t for t in context["tasks"] if t["id"] == candidate.get("task")),
                    None)
        require(task is not None, "unissued task id", "malformed")
        from .joint import card_check
        return card_check(context, task, language, candidate)
    from .reading import reading_check
    return reading_check(context, language, candidate)


def check(kind, issue_path, language_bytes, candidate):
    """Return the closed verdict document for (kind, issue, language, candidate)."""
    candidate = decode(canonical(candidate))
    context = issue.load_issue(Path(issue_path))
    context["calls"].charge()
    with context["deadline"].checking():
        language = model.admit(decode(language_bytes), context["profile"],
                               context["limits"], base=context["base"])
        status, evidence = run_kind(kind, context, language, candidate)
    if context["tables"]:
        evidence = {**evidence, "tables": context["tables"]}
    context["deadline"].remaining()
    return {"schema": VERDICT_SCHEMA, "kind": kind, "status": status,
            "issue_sha256": context["issue_sha256"],
            "language_sha256": digest(language_bytes),
            "candidate_sha256": digest(canonical(candidate)) if candidate is not None else None,
            "check_sha256": check_sha256(), "loads": loaded_local(), "evidence": evidence}


def verdict_document(kind, issue_path, language_bytes, candidate):
    """Return the closed verdict or an explicit incomplete outcome and its exit code.

    A refused check still binds the inputs it read: the envelope digests are
    computed from the raw bytes, which exist independently of the refusal.
    """
    try:
        document = check(kind, issue_path, language_bytes, candidate)
        code = 0 if document["status"] in POSITIVE else 2
    except Exception as error:
        try:
            issue_sha256 = digest(file_bytes(Path(issue_path)))
        except Exception:
            issue_sha256 = None
        if isinstance(error, Refusal):
            reason, cls, inside = str(error), error.status, \
                error.status == "trusted-disagreement"
        elif isinstance(error, OSError):
            reason, cls, inside = str(error), "malformed", False
        else:
            reason, cls, inside = f"{type(error).__name__}: {error}", \
                "trusted-disagreement", True
        status = "incomplete" if isinstance(error, Interrupted) else "no-verdict"
        document = {"schema": VERDICT_SCHEMA, "kind": kind, "status": status,
                    "issue_sha256": issue_sha256,
                    "language_sha256": digest(language_bytes),
                    "candidate_sha256": digest(canonical(candidate))
                    if candidate is not None else None,
                    "check_sha256": check_sha256(), "loads": loaded_local(),
                    "evidence": {"class": cls, "reason": reason}}
        if hasattr(error, "table_check"):
            document["evidence"]["table_check"] = error.table_check
        code = 3 if inside else 2
    return document, code


def main(argv=None):
    arguments = argparse.ArgumentParser(prog="language_verdict")
    arguments.add_argument("kind", choices=KINDS)
    arguments.add_argument("--issue", required=True)
    arguments.add_argument("--language", required=True)
    arguments.add_argument("--candidate")
    from .claims import claim_argument
    claim_argument(arguments)
    try:
        options = arguments.parse_args(argv)
    except Refusal as error:
        sys.stdout.write(canonical({"status": error.status, "reason": str(error)})
                         .decode("ascii") + "\n")
        return 2
    try:
        language_bytes = file_bytes(Path(options.language))
        candidate = decode(file_bytes(Path(options.candidate))) \
            if options.candidate else None
    except Exception as error:
        document, code = _input_refusal(options.kind, error)
    else:
        document, code = verdict_document(options.kind, options.issue,
                                          language_bytes, candidate)
    sys.stdout.write(canonical(document).decode("ascii") + "\n")
    return code


def _input_refusal(kind, error):
    """A language or candidate file the check could not even open."""
    cls = error.status if isinstance(error, Refusal) else "malformed"
    inside = cls == "trusted-disagreement"
    if not isinstance(error, (Refusal, OSError)):
        cls, inside = "trusted-disagreement", True
    return {"schema": VERDICT_SCHEMA, "kind": kind, "status": "no-verdict",
            "issue_sha256": None, "language_sha256": None, "candidate_sha256": None,
            "check_sha256": check_sha256(), "loads": loaded_local(),
            "evidence": {"class": cls, "reason": str(error)}}, 3 if inside else 2
