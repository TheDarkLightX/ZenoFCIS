"""Bounded, checked sequence rewrites. Mining and matching only propose; the session checker accepts programs.

Rules use profile 2's whole-register/flag model, also for the shared instructions of profile 1. An x86 match
requires all modelled flags defined at its entry. Every rule replays independently of its donor and store.
"""
from __future__ import annotations

from pathlib import Path
import time

from . import index, profile2, realize, session, verify2
from .verify2 import FLAGS, REGISTERS, X86, _require, decode, machine_smt, require_defined_flag_reads, run_decoded
from .model import SCHEMA as PROFILE1, canonical, family, is_v4, limits, positive, read_json
from .targets import encode_program
from .costs import VALUES as COSTS
from .profile_bounds import WORD_BITS

SCHEMA = "zeno-fcis/machine-rewrite/1"
STORE = "zeno-fcis/machine-rewrites/1"
LIMIT = COSTS["REWRITE_ITEMS"]
WINDOW = COSTS["REWRITE_WINDOW"]
SOURCE_LIMIT = COSTS["REWRITE_SOURCES"]
STORE_BYTES = COSTS["REWRITE_BYTES"]
# Version-1 rule provenance is bounded at creation and independent replay.
# This is part of the existing rule format, not a search or machine word cost.
ORIGIN_CHARS = 256
DEFAULT_LIBRARY = Path(__file__).resolve().parents[2] / "test-data/machine-code/kernels"
PROOF_FIELDS = {"schema", "status", "target", "before_sha256", "after_sha256", "costs", "preconditions",
                "registers", "flags", "checker_sources", "query_sha256", "z3_version", "authority"}



def check_sequences(target, before, after, timeout_ms=COSTS["SOLVER_MS"]):
    """Compare two decoded sequences on every register and modelled flag, with all entry flags defined.

    Both functions include their canonical return, whose control/ABI effects remain outside this model. Equal
    final flag definedness is required as well as equal values. This proves a rule, never a whole-program proposal.
    No encoder, miner or session is imported here.
    """
    import hashlib
    from pathlib import Path
    try:
        _require(type(target) is str and target in REGISTERS, "UnsupportedTarget")
        _require(type(before) is bytes and type(after) is bytes, "SequencesMustBeBytes")
        _require(type(timeout_ms) is int and timeout_ms >= 1, "TimeoutMustBePositive")
        # A rule belongs to no problem, so it decodes under the larger registered profile-2 limits; every program a
        # rule proposes is still decoded and checked under its own problem's limits.
        first, second = decode(target, before, verify2.BUDGET), decode(target, after, verify2.BUDGET)
        require_defined_flag_reads(target, first)
        require_defined_flag_reads(target, second)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        return {"status": "refused", "reason": str(error)}
    sha = lambda data: hashlib.sha256(data).hexdigest()
    details = {"schema": "zeno-fcis/machine-sequence-check/1", "target": target,
               "before_sha256": sha(before), "after_sha256": sha(after),
               "costs": {"before": {"bytes": len(before), "instructions": len(first) - 1},
                         "after": {"bytes": len(after), "instructions": len(second) - 1}},
               "preconditions": ["all modelled entry flags defined"] if target == X86 else [],
               "registers": list(REGISTERS[target]), "flags": list(FLAGS) if target == X86 else [],
               "checker_sources": {name: sha(Path(__file__).with_name(name).read_bytes())
                                   for name in ("verify.py", "verify2.py")}, "authority": "none"}
    try:
        import z3 as z
        details["z3_version"] = z.get_version_string()
        context = z.Context()
        registers = {n: z.BitVec("rewrite_" + n, WORD_BITS, ctx=context) for n in REGISTERS[target]}
        flags = {n: z.Bool("rewrite_" + n, ctx=context) for n in FLAGS} if target == X86 else {}
        a, af = machine_smt(z, target, first, registers, flags, context)
        b, bf = machine_smt(z, target, second, registers, flags, context)
        differences = [a[n] != b[n] for n in registers]
        for name in flags:
            if (af[name] is None) != (bf[name] is None):
                differences.append(z.BoolVal(True, ctx=context))
            elif af[name] is not None:
                differences.append(af[name] != bf[name])
        solver = z.Solver(ctx=context)
        solver.add(z.Or(differences))
        details["query_sha256"] = sha(solver.to_smt2().encode())
        solver.set(timeout=timeout_ms)
        answer = solver.check()
        if answer == z.unsat:
            return {"status": "equivalent", **details}
        if answer != z.sat:
            return {"status": "inconclusive", "reason": "SolverUnknown:" + solver.reason_unknown(), **details}
        model = solver.model()
        values = {n: model.eval(v, model_completion=True).as_long() for n, v in registers.items()}
        initial_flags = {n: int(z.is_true(model.eval(v, model_completion=True))) for n, v in flags.items()}
        av = run_decoded(target, first, values, initial_flags if target == X86 else None)
        bv = run_decoded(target, second, values, initial_flags if target == X86 else None)
        if av == bv:
            return {"status": "inconclusive", "reason": "CounterexampleReplayMismatch", **details}
        return {"status": "counterexample", "initial_registers": {n: str(v) for n, v in values.items()},
                "initial_flags": initial_flags if target == X86 else None, **details}
    except Exception as error:
        return {"status": "inconclusive", "reason": "SolverOrReplayError:" + str(error), **details}


def _target(problem):
    if is_v4(problem) or family(problem) not in (PROFILE1, profile2.SCHEMA):
        return None
    return problem["target"].rsplit("/", 1)[0] + "/2"


def prove(target, before, after, objective, timeout_ms=COSTS["SOLVER_MS"], origin="supplied sequences"):
    """A rule only for a strict improvement proved equal by the independent checker, else None."""
    if objective not in ("bytes", "instructions"):
        raise ValueError("unknown rewrite objective")
    proof = check_sequences(target, before, after, timeout_ms)
    if proof["status"] != "equivalent" or proof["costs"]["after"][objective] >= proof["costs"]["before"][objective]:
        return None
    return {"schema": SCHEMA, "target": target, "objective": objective, "before_hex": before.hex(),
            "after_hex": after.hex(), "proof": proof, "origin": origin[:ORIGIN_CHARS]}


def _stored(value):
    if (not isinstance(value, dict) or set(value) != {"schema", "rules"} or value.get("schema") != STORE
            or not isinstance(value["rules"], list) or len(value["rules"]) > LIMIT):
        raise ValueError("malformed rewrite store")
    return value["rules"]


def replay(value, timeout_ms=COSTS["SOLVER_MS"]):
    """Rebuild every equality obligation. Established metadata or semantic failures outrank solver uncertainty."""
    failures, unsettled = [], []
    result = lambda: {"status": realize.outcome(failures, unsettled), "failures": failures,
                      "unsettled": unsettled, "authority": "none"}
    if isinstance(value, dict) and value.get("schema") == STORE:
        try:
            rules = _stored(value)
        except ValueError as error:
            failures.append(str(error))
            return result()
        for i, rule in enumerate(rules):
            checked = replay(rule, timeout_ms)
            failures += [f"rule {i}: {f}" for f in checked["failures"]]
            unsettled += [f"rule {i}: {f}" for f in checked["unsettled"]]
        return result()
    fields = {"schema", "target", "objective", "before_hex", "after_hex", "proof", "origin"}
    if (not isinstance(value, dict) or set(value) != fields or value["schema"] != SCHEMA
            or value["target"] not in (verify2.X86, verify2.RV64) or value["objective"] not in ("bytes", "instructions")
            or not all(realize.canonical_hex(value[key]) for key in ("before_hex", "after_hex"))
            or not isinstance(value["proof"], dict) or set(value["proof"]) != PROOF_FIELDS
            or value["proof"].get("status") != "equivalent" or type(value["origin"]) is not str
            or len(value["origin"]) > ORIGIN_CHARS):
        failures.append("malformed rewrite rule or proof")
        return result()
    fresh = check_sequences(value["target"], bytes.fromhex(value["before_hex"]),
                                   bytes.fromhex(value["after_hex"]), timeout_ms)
    for field in PROOF_FIELDS - {"status"}:
        if field in fresh and canonical(fresh[field]) != canonical(value["proof"][field]):
            failures.append(f"rewrite proof {field} differs from the rebuilt obligation")
    if "costs" in fresh and fresh["costs"]["after"][value["objective"]] >= fresh["costs"]["before"][value["objective"]]:
        failures.append("the rule is not strictly cheaper")
    if fresh["status"] == "inconclusive":
        unsettled.append("rewrite equality was not decided")
    elif fresh["status"] != "equivalent":
        failures.append("rewrite sequences do not recheck equivalent")
    return result()


def _sources(directory, problem, events, directories, donor_sessions):
    """Recorded equivalent programs, then library kernels; callers freshly check every donor before mining it."""
    for event in reversed(events):
        if event["status"] == "equivalent":
            yield problem, session._code(directory / f"{event['sequence']:04d}.bin", limits(problem)), \
                f"session event {event['sequence']}"
    for donor in donor_sessions:
        if donor.resolve() == directory.resolve():
            continue
        # Read a validated snapshot, then recheck its bytes. Do not nest two sessions' mutation locks.
        p, _, history = session._load(donor)
        for event in reversed(history):
            if event["status"] == "equivalent":
                yield p, session._code(donor / f"{event['sequence']:04d}.bin", limits(p)), str(donor)[:COSTS["NOTE_CHARS"]]
    for path, entry in index.entries(directories):
        p = session._validated(entry["problem"])
        yield p, bytes.fromhex(entry["code_hex"]), str(path)


def _fingerprint(target, code):
    """Only a rejection screen. Equal samples never accept a rule."""
    try:
        decoded = verify2.decode(target, code, verify2.BUDGET)
        verify2.require_defined_flag_reads(target, decoded)
        rows = []
        for sample in (0, 1):
            registers = {n: ((0x9E3779B97F4A7C15 * (i + 1)) ^ (verify2.MASK if sample else 0)) & verify2.MASK
                         for i, n in enumerate(verify2.REGISTERS[target])}
            flags = {n: (i + sample) % 2 for i, n in enumerate(verify2.FLAGS)} if target == verify2.X86 else None
            final, ff = verify2.run_decoded(target, decoded, registers, flags)
            rows.append((tuple(final[n] for n in verify2.REGISTERS[target]),
                         tuple(ff[n] for n in verify2.FLAGS) if target == verify2.X86 else ()))
        return tuple(rows)
    except (ValueError, TypeError, KeyError):
        return None


def mine(problem, checked, timeout_ms, deadline, existing=(), max_queries=LIMIT):
    """Candidate windows from checked donors; cheaper windows, palette forms and the empty sequence are RHSs."""
    positive(timeout_ms, "solver timeout")
    positive(max_queries, "rewrite queries")
    target, objective, bound = _target(problem), problem["objective"], limits(problem)
    palette = {tuple(f) for f in problem["grammar"]}
    windows = {}
    for code, origin in checked:
        forms = [i.form() for i in verify2.decode(target, code, verify2.BUDGET)[:-1]]
        for start in range(len(forms)):
            for width in range(min(WINDOW, len(forms) - start), 0, -1):
                part = forms[start:start + width]
                if all(tuple(f) in palette for f in part) and len(windows) < LIMIT:
                    windows.setdefault(encode_program(target, part, bound), (len(part), origin))
    candidates = {encode_program(target, [], bound): (0, "empty sequence"), **windows}
    candidates.update({encode_program(target, [form], bound): (1, "palette form") for form in problem["grammar"][:LIMIT]})
    cost = lambda code: len(code) if objective == "bytes" else candidates[code][0]
    signatures = {code: _fingerprint(target, code) for code in candidates}
    tried = {(r["target"], r["objective"], r["before_hex"], r["after_hex"]) for r in existing}
    rules, queries = [], 0
    for before, (_, origin) in windows.items():
        for after in sorted(candidates, key=lambda c: (cost(c), c)):
            if time.monotonic() >= deadline or queries >= max_queries:
                return rules, queries
            if (cost(after) >= cost(before) or signatures[before] is None or signatures[before] != signatures[after]
                    or (target, objective, before.hex(), after.hex()) in tried):
                continue
            queries += 1
            rule = prove(target, before, after, objective,
                         max(1, min(timeout_ms, int((deadline - time.monotonic()) * 1000))), origin)
            if rule is not None:
                rules.append(rule)
    return rules, queries


def proposals(problem, code, rules, deadline):
    """Match at decoded instruction boundaries and check the rule's flag precondition at the match position."""
    target = _target(problem)
    decoded = verify2.decode(target, code, verify2.BUDGET)
    forms, defined = [i.form() for i in decoded[:-1]], set(verify2.FLAGS)
    admitted = {tuple(f) for f in problem["grammar"]}
    patterns = [(i, [v.form() for v in verify2.decode(target, bytes.fromhex(r["before_hex"]), verify2.BUDGET)[:-1]],
                 [v.form() for v in verify2.decode(target, bytes.fromhex(r["after_hex"]), verify2.BUDGET)[:-1]])
                for i, r in enumerate(rules) if r["target"] == target and r["objective"] == problem["objective"]]
    for start, instruction in enumerate(decoded[:-1]):
        if time.monotonic() >= deadline:
            return
        if target != verify2.X86 or defined == set(verify2.FLAGS):
            for index_, before, after in patterns:
                if before and forms[start:start + len(before)] == before and all(tuple(f) in admitted for f in after):
                    replaced = forms[:start] + after + forms[start + len(before):]
                    if len(replaced) <= problem["max_instructions"]:
                        yield encode_program(problem["target"], replaced, limits(problem)), index_
        if target == verify2.X86:
            _, written, undefined = verify2.flag_effects(instruction)
            defined = (defined | set(written)) - set(undefined)


def improve(directory, directories=(), donor_sessions=(), timeout_ms=COSTS["SOLVER_MS"],
            deadline_ms=COSTS["SEARCH_DEADLINE_MS"]):
    """Mine, retain and apply rules to this session's incumbent. Every candidate uses the ordinary record/check path."""
    positive(timeout_ms, "solver timeout")
    positive(deadline_ms, "deadline")
    began, deadline = time.monotonic(), time.monotonic() + deadline_ms / 1000
    left = lambda: max(1, min(timeout_ms, int((deadline - time.monotonic()) * 1000)))
    with session._locked(directory):
        problem, manifest, events = session._load(directory)
        if _target(problem) is None:
            return {"status": "not-applicable", "reason": "rewrites need a register profile", "authority": "none"}
        path = directory / "rewrites.json"
        rules = _stored(read_json(path, STORE_BYTES)) if path.exists() else []
        for rule in rules:
            replayed = replay(rule, left())
            if replayed["status"] != "replayed":
                return replayed
            if time.monotonic() >= deadline:
                return {"status": "inconclusive", "reason": "rule replay deadline", "authority": "none"}
        incumbent = session._best(directory, problem, events)
        if incumbent is None:
            return {"status": "no-incumbent", "authority": "none"}
        if incumbent[2]["verification"]["cost"]["instructions"] == 0:
            return {"status": "no-improvement", "reason": "empty body", "authority": "none"}
        checked, sources, mined, queries = [], [], [], 0
        if not any(proposals(problem, incumbent[3], rules, deadline)):
            for p, code, origin in _sources(directory, problem, events, directories or [DEFAULT_LIBRARY], donor_sessions):
                if time.monotonic() >= deadline or len(sources) >= SOURCE_LIMIT or queries >= LIMIT:
                    break
                if _target(p) != _target(problem):
                    continue
                verdict = session._checker(p).check(p, code, left())
                sources.append({"origin": origin, "status": verdict["status"]})
                if verdict["status"] != "equivalent":
                    continue
                checked.append((code, origin))
                new, count = mine(problem, checked, timeout_ms, deadline, rules + mined, LIMIT - queries)
                mined += new
                queries += count
                if any(proposals(problem, incumbent[3], rules + mined, deadline)):
                    break
        rules += mined
        rules = rules[max(0, len(rules) - LIMIT):]
        session._replace(path, {"schema": STORE, "rules": rules}, STORE_BYTES)
        before, code, submitted, seen = incumbent[2]["verification"]["cost"], incumbent[3], [], set()
        while len(submitted) < LIMIT and time.monotonic() < deadline:
            for candidate, rule in proposals(problem, code, rules, deadline):
                if candidate in seen:
                    continue
                seen.add(candidate)
                result = session._record(directory, problem, manifest, events,
                    {"schema": "zeno-fcis/machine-proposal/1", "code_hex": candidate.hex(),
                     "provenance": {"kind": "local-search", "name": "checked-rewrite/1", "note": f"rule {rule}"}}, left())
                submitted.append({"status": result["status"], "sequence": result["sequence"], "rule": rule})
                if result["status"] == "equivalent":
                    code = candidate
                    break
                if len(submitted) >= LIMIT or time.monotonic() >= deadline:
                    break
            else:
                break
        best = session._best(directory, problem, events)[2]["verification"]["cost"]
        return {"status": "improved" if best[problem["objective"]] < before[problem["objective"]] else "no-improvement",
                "before": before, "after": best, "rules": len(rules), "mined": len(mined), "equality_queries": queries,
                "source_checks": sources, "proposals": submitted, "seconds": time.monotonic() - began,
                "authority": "none"}
