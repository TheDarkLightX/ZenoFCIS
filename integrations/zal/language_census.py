"""Advisory client for the private ADP census process."""

from hashlib import file_digest
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

from language_verdict.model import SIGNATURES, admit
from language_verdict.wire import Interrupted, canonical, decode, digest, file_bytes, require


def tagged(value):
    return {"bool": value} if type(value) is bool else {"int": str(value)}


def expression(term):
    tag, *operands = term
    if tag in ("port", "arg", "Int"):
        return {tag.lower(): operands[0]}
    return {"apply": {"op": tag, "args": [expression(t) for t in operands]}}


def engine_packet(context, task, language, allowance):
    """Encode the private stage-1 analyzer's ordered-surface input."""
    def recipe(head, args, sort, body):
        return {"head": head, "args": args, "sort": sort, "body": expression(body)}

    recipes = [recipe(["port", i], [], port["domain"]["kind"], ["port", i])
               for i, port in enumerate(task["ports"])]
    recipes.extend(recipe(literal, [], "Int", literal) for literal in language["literals"])
    for op in language["operators"]:
        args, sort = SIGNATURES[op]
        recipes.append(recipe([op], args, sort, [op, *[["arg", i] for i in range(len(args))]]))
    recipes.extend(recipe(["call", d["id"]], d["args"], d["result"], d["body"])
                   for d in language["definitions"])
    output = task["output"]
    domain = ("Bool" if output["kind"] == "Bool" else
              {"Int": {key: str(output[key]) for key in ("min", "max")}})
    caps = context["limits"]
    return {"recipes": recipes, "start": language["grammar"]["start"],
            "cut": language["grammar"]["surface_nodes"],
            "rows": [list(map(tagged, row)) for row in task["_rows"]],
            "target": list(map(tagged, task["_table"])), "domain": domain,
            "nodes": caps["expanded_nodes"], "depth": caps["expanded_depth"],
            "last": str(caps["roots"]), "issued_roots": str(caps["roots"]), "bytes": allowance}


def measure(context, language_path, task_id, engine, allowance, checked, bound_verdict):
    require(context["issue"]["adapter"] == "learn", "census requires a scalar learn issue",
            "outside-profile")
    require(context["arms"]["feedback"] == "full", "census requires full feedback",
            "policy-refused")
    task = next((task for task in context["tasks"] if task["id"] == task_id), None)
    require(task is not None, "unissued task", "unissued")
    require(0 < allowance <= sys.maxsize, "invalid census byte allocation")
    raw = file_bytes(language_path)
    language = admit(decode(raw), context["profile"], context["limits"], base=context["base"])
    packet = engine_packet(context, task, language, allowance)
    engine = engine.resolve()
    with engine.open("rb") as stream:
        engine_hash = file_digest(stream, "sha256").hexdigest()
    context["calls"].charge()
    try:
        result = subprocess.run([engine, "analyze"], input=canonical(packet), capture_output=True,
                                timeout=context["deadline"].remaining())
    except subprocess.TimeoutExpired as error:
        raise Interrupted("census watchdog expired") from error
    if result.returncode < 0:
        raise Interrupted(f"census worker interrupted by signal {-result.returncode}")

    answer = decode(result.stdout)
    if (result.returncode, answer.get("status")) != (0, "complete"):
        return {"status": "incomplete" if answer.get("status") == "partial" else "measurement-failed",
                "authority": "none", "reason": answer.get("reason", "census process refused"),
                "exit": 2}
    for shell in answer["shells"]:
        classes = shell["classes"]
        shell["redundancy"] = (
            {"programs": shell["eligible_total_mass"], "classes": classes} if classes else None
        )
        shell["first_witness_rank"] = next(
            (group["first_rank"] for group in shell["projected"] if group["vector"] == packet["target"]),
            None)
    first = answer["first"]
    witness = None
    if first is not None:
        candidate = canonical({"task": task_id, "rank": int(first["rank"])})
        with TemporaryDirectory() as scratch:
            frozen = Path(scratch)
            supplied = frozen / "language.json"
            supplied.write_bytes(raw)
            proposal = frozen / "candidate.json"
            proposal.write_bytes(candidate)
            stdout, code = checked("scalar", context, supplied, proposal)
        verdict = bound_verdict(stdout, context, raw, candidate)
        evidence = verdict["evidence"]
        require((code, verdict["status"], evidence.get("rank"), evidence.get("surface_size"),
                 evidence.get("surface")) ==
                (0, "qualified", int(first["rank"]), first["size"], first["surface"]),
                "census first witness disagrees with the standalone check", "measurement-failed")
        witness = {"rank": first["rank"], "size": first["size"],
                   "verdict_sha256": digest(stdout)}
    return {"schema": "zal/language-census/1", "status": "measured", "authority": "none",
            "issue_sha256": context["issue_sha256"], "language_sha256": digest(raw),
            "engine_sha256": engine_hash, "task": task_id, "allowance_bytes": allowance,
            "first_witness": witness, "coverage": answer["coverage"],
            "syntax_mass": answer["syntax_mass"], "budget": answer["budget"],
            "shells": answer["shells"]}
