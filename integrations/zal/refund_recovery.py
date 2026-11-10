"""Finite refund instruction recovery, with a separately reconstructed adapter check.

Only the registered refund business model (or its empty-start fixture) is admitted.
The physical receiver contract is an explicit assumption. This is an independent
Python certificate check, not a kernel proof or native receiver qualification.
"""
from collections import deque
from dataclasses import dataclass
import inspect
import json
import os
from pathlib import Path
import platform
import sys
import sysconfig
import time

import app_effects
from app_effects import parse_binding as parse_effect_binding
import behavior
import behavior2
import observation_game as game
import observations
import results as result
import refund_provenance
from finite_resources import LEGACY, ResourcePolicy, parser_policy, SCHEMA_ID_STOP

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "zal/refund-recovery-adapter/1"
SCHEMA_2 = "zal/refund-recovery-adapter/2"
THEORY = result.REFUND_ROUTE
FORMULA = "exists sigma in S: forall i in I: forall e in E: Safe and Complete"
# Structural scenario: approval, one uncertain attempt, then one recovery action.
HORIZON = 3
# Count 2 is the first safety violation; this scenario makes no larger count.
DUPLICATE_COUNT = 2
# Frozen registered version-1 allowances. Version 2 carries its caller policy.
LEGACY_LIMITS = result.Record.of(LEGACY.search_limits())
SOLVER_SECONDS = LEGACY.solver_seconds
# Exact parser semantic identities measured at the registration's source 3f4fa04c.
# Destination changes are outside these business semantics, and are compared separately.
BUSINESS_REVISIONS = frozenset(("599809c8521ad7f1016b5374472aeec8015c991b016bfd9f34b7a2e36fc11725",
                              "6eb7d6eaef058bc8bfcc465d96702df413415bb9a745468e7fb51c18d42c5993"))
SCOPE_TEXT = ("this refund model's selected instruction, amounts from the source domain, "
              "the displayed receiver contract and the three-transition scenario")
POSITIVE = ("Under the displayed receiver contract and checked correspondence to this refund "
            "model's selected instruction, an observation-based strategy can apply that instruction "
            "exactly once within this three-transition scenario.")
NEGATIVE = "No permitted observation-based strategy applies the instruction exactly once within this scenario"
# Declared profile-2 witness wire encoding (factory.py profile2 allocation).
# These schema IDs are outside format definitions, not search/size limits.
WITNESS_STATE_FIRST = 150
WITNESS_EVENT_FIRST = 120
WITNESS_FACT_FIRST = 160
WITNESS_INPUT_FIRST = 164
# Versioned app-effects/1 schema allocation (app_effects.lower, lines 121-134).
# Channels and payload schemas occupy disjoint ranges; payload integer types and
# fields use successive pairs of global u16 IDs. These are format definitions.
EFFECT_CHANNEL_FIRST = 600
EFFECT_PAYLOAD_FIRST = 700
EFFECT_VALUE_FIRST = 1000
EFFECT_FIELD_STRIDE = 2
# Original zal/effect-plan/1 premises (app_effects.lower's versioned format).
# These describe retained provenance, separately from the active D/N question.
PLAN_ASSUMPTIONS = ('host authenticates context',
                    'receiver deduplicates original delivery IDs',
                    'send success is not external settlement')
PLAN_FIELDS = frozenset(('format', 'revision', 'source_sha256', 'authority',
                         'channels', 'rules', 'never_sends', 'tuples', 'assumptions'))


def effect_channel_associations(channels, labels):
    """Independent allocation from parsed declarations; no generated oracle."""
    result.require(len(channels) <= EFFECT_PAYLOAD_FIRST-EFFECT_CHANNEL_FIRST,
                   'adapter.emission', 'channel allocation overlaps payload schema range')
    expected = {}
    allocated = []
    next_id = EFFECT_VALUE_FIRST
    for index, name in enumerate(sorted(channels)):
        channel = channels[name]
        channel_id, payload_id = EFFECT_CHANNEL_FIRST+index, EFFECT_PAYLOAD_FIRST+index
        allocated.extend((channel_id, payload_id))
        payload = []
        for field, low, high in channel['fields']:
            field_id = next_id+1
            allocated.extend((next_id, field_id))
            next_id += EFFECT_FIELD_STRIDE
            payload.append(dict(**labels[name]['fields'][field], name=field, field=field_id, low=low, high=high))
        expected[name] = dict(destination=channel['destination'], fields=labels[name]['fields'],
                              label=labels[name]['label'], id=channel_id, payload=payload)
    result.require(len(set(allocated)) == len(allocated) and all(0 <= n < SCHEMA_ID_STOP for n in allocated),
                   'adapter.emission', 'effect schema IDs overlap or exceed the declared u16 format')
    return expected


def witness_domain(model, binding, reference):
    """Decode table for the complete declared wire input, derived only from source.

    Order: state, declared variables, event, command fields, server-context fields.
    Within each root fields follow their declared schema IDs. A context-free
    binding has the format's explicit zero unit context. No generated map/table
    or lowering function supplies any part of this reference.
    """
    roots = {entry['name']: entry['source'] for entry in binding['observations']}
    fields = [(WITNESS_FACT_FIRST+i, name, True) for i, name in enumerate(model.facts)]
    fields += [(WITNESS_INPUT_FIRST+i, item.name, False) for i, item in enumerate(model.inputs)]
    states = {name: WITNESS_STATE_FIRST+i for i, name in enumerate(model.states)}
    events = {name: WITNESS_EVENT_FIRST+i for i, name in enumerate(model.events)}
    decoded = {}
    for row in reference:
        state, values, event, context = row['input']
        encoded = [states[state], *[values[v.name] for v in model.variables], events[event]]
        for root in ('command', 'server-context'):
            encoded += [int(context[name]) if fact else context[name]
                        for _, name, fact in sorted(fields) if roots[name] == root]
        if 'server-context' not in roots.values():
            encoded.append(0)
        decoded[tuple(encoded)] = row
    return decoded


def question(*, receiver, actions=("stop", "retry"), observation="partial", completion=True):
    result.require(receiver in ("D", "N"), "results.route", "exactly one receiver contract required")
    result.require(type(completion) is bool and observation in ("partial", "perfect") and
                   len(actions) == len(set(actions)) and set(actions) in ({"stop"}, {"stop", "retry"}),
                   "results.route", "outside every admitted cell")
    return result.Record.of(dict(theory=THEORY, formula=FORMULA if completion else
        "exists sigma in S: forall i in I: forall e in E: Safe", receiver=receiver,
        allowed_actions=sorted(actions), observer=observation, completion=completion, bound=HORIZON,
        shell=dict(attempt="absent or applied once; same uncertain reply", retry="completes",
                   receiver="deduplicates original delivery ID" if receiver == "D" else "applies again",
                   identity="original commit, delivery ID, destination and payload",
                   business_during_recovery="no new business commit", resources="one selected instruction")))


def admitted_question(q):
    value = q.wire()
    wanted = question(receiver=value.get("receiver"), actions=value.get("allowed_actions", ()),
                      observation=value.get("observer"), completion=value.get("completion"))
    result.require(q == wanted, "results.route", "outside every admitted cell")
    return value


def source_table(source, *, resource_policy=None):
    """Producer path. The validator below deliberately does not call this."""
    model, _, channels, sends, _, revision = app_effects.parse(source,
        **({} if resource_policy is None else {'resource_policy': resource_policy}))
    result.require(model.revision in BUSINESS_REVISIONS, "results.route", "outside every admitted cell")
    rows = []
    for row in model.inputs_domain():
        decision, entries = app_effects.interpret(model, channels, sends, row)
        rows.append(dict(input=list(row), result=decision, emitted=entries))
    key = lambda state, values: result.encode([state, values])
    reachable = {key(model.initial, model.initial_values()): []}
    changed = True
    while changed:
        changed = False
        for row in rows:
            before = key(*row["input"][:2])
            after = key(row["result"]["state"], row["result"]["variables"])
            if before in reachable and after not in reachable:
                reachable[after] = reachable[before] + [row]
                changed = True
    eligible = [row for row in rows if key(*row["input"][:2]) in reachable and
                any(entry["channel"] == "payment" for entry in row["emitted"])]
    return model, revision, rows, reachable, eligible


def produce_case(row, q, *, resource_policy=None):
    amount = row["input"][3]["amount"]
    states = ["start", "queued", "unknown0", "unknown1", "done", "missed", "duplicate"]
    actions = q["allowed_actions"]
    events = ["approve", "applied", "absent", *actions, "hold"]
    edges = [["start", "approve", "queued"], ["queued", "applied", "unknown1"],
             ["queued", "absent", "unknown0"]]
    for state in ("unknown0", "unknown1"):
        for action in actions:
            target = ("missed" if state == "unknown0" else "done") if action == "stop" else (
                "duplicate" if state == "unknown1" and q["receiver"] == "N" else "done")
            edges.append([state, action, target])
    edges.extend([[state, "hold", state] for state in ("done", "missed", "duplicate")])
    text = "\n".join(["zal 1;", "machine refund_recovery;", "states " + ", ".join(states) + ";",
         "events " + ", ".join(events) + ";", "context none;", "initial start;",
         "step atomic; frame control_only;", "default reject not_enabled unchanged;",
         *[f"rule r{i}: {s} + {a} [true] -> accept {t};" for i, (s, a, t) in enumerate(edges)]]) + "\n"
    model = behavior.parse(text, parser_policy=parser_policy(resource_policy))
    views = [dict(state="start", owner=1, observation=f"amount_{amount}_approval", events=["approve"]),
             dict(state="queued", owner=1, observation=f"amount_{amount}_queued", events=["applied", "absent"])]
    views += [dict(state=s, owner=0, observation=f"amount_{amount}_unknown", events=actions)
              for s in ("unknown0", "unknown1")]
    views += [dict(state=s, owner=1, observation=f"amount_{amount}_finished", events=["hold"])
              for s in ("done", "missed", "duplicate")]
    profile = game.parse_profile(dict(schema=game.SCHEMA if resource_policy is None else game.SCHEMA_2,
                  **({} if resource_policy is None else {'resource_policy': resource_policy.wire()}), model_revision=model.revision,
                  observation=q["observer"], bad_states=["duplicate"], states=views,
                  costs=[dict(event=e, units=0) for e in events], max_cost=None,
                  service_states=["done"] if q["completion"] else [],
                  response_bound=HORIZON if q["completion"] else None), model)
    payment, = [entry for entry in row["emitted"] if entry["channel"] == "payment"]
    return dict(amount=amount, source_tuple=row, payment=payment, retained_entries=row["emitted"],
        model=text, profile=profile.wire(), relation=edges,
        counts=dict(start=0, queued=0, unknown0=0, unknown1=1, done=1, missed=0, duplicate=DUPLICATE_COUNT),
        identity=dict(commit="selected business commit", delivery_id="original delivery ID",
                      ordinal=payment["ordinal"], destination=payment["destination"], payload=payment["payload"],
                      retry_reuses="commit, delivery ID, destination, payload"),
        step_count=dict(original_event=1, synthetic_response=0, horizon=HORIZON),
        excluded_events=[dict(state=v.state, events=sorted(set(events) - set(v.events))) for v in profile.states])


def produce(source, binding_text, q, *, resource_policy=None):
    value = admitted_question(q)
    model, revision, rows, reachable, eligible = source_table(source, resource_policy=resource_policy)
    files = app_effects.lower(source, binding_text,
        **({} if resource_policy is None else {'resource_policy': resource_policy}))
    cases = [produce_case(row, value, resource_policy=resource_policy) for row in eligible]
    return result.Record.of(dict(schema=SCHEMA if resource_policy is None else SCHEMA_2,
        **({} if resource_policy is None else {'resource_policy': resource_policy.wire()}), question=value, source=source, binding=binding_text,
        revision=revision, table=rows,
        reachable=[dict(configuration=json.loads(key), prefix=prefix) for key, prefix in sorted(reachable.items())],
        cases=cases, provenance=files,
        coverage=dict(eligible_starts=[result.digest(row) for row in eligible],
                      source_domain=result.digest(rows), amount_public=True, no_case_switch=True,
                      no_shared_recovery_resources=True)))


def validate(source, binding_text, q, candidate):
    """Reconstruct from source and shell semantics, never from submitted relations/cases.

The reference uses its own source BFS and payload evaluation. In particular it
does not call source_table, produce_case, produce or a generated mapping oracle.
app_effects is the admitted parser; the original model evaluator is its semantics.
"""
    def reject(obligation, message, missing=False):
        return result.Record.of(dict(accepted=False, obligation=obligation, detail=message,
                attempt_status="missing obligation" if missing else "candidate-rejected",
                reason="search incomplete" if missing else "certificate rejected",
                candidate_sha256=candidate.sha256, question_sha256=q.sha256))

    try:
        v = admitted_question(q)
        document = candidate.wire()
        modern = document.get('schema') == SCHEMA_2
        resource_policy = ResourcePolicy.parse(document['resource_policy']) if modern else None
        model, _, channels, sends, requirements, revision = app_effects.parse(source,
            **({} if resource_policy is None else {'resource_policy': resource_policy}))
        result.require(model.revision in BUSINESS_REVISIONS, "results.route", "outside every admitted cell")
        if document.get("schema") not in (SCHEMA, SCHEMA_2) or document.get("source") != source or document.get("binding") != binding_text:
            return reject("adapter.validate", "source or binding differs")
        if result.encode(document.get("question")) != result.encode(v) or document.get("revision") != revision:
            return reject("adapter.validate", "question or revision differs")
        try:
            binding = parse_effect_binding(model, channels, sends, revision, binding_text)
        except (behavior.Refusal, ValueError, KeyError, TypeError) as error:
            return reject('adapter.emission', 'source binding admission failed: '+str(error))
        public = binding["observations"]
        if not any(x.get("name") == "amount" and x.get("kind") == "input" and x.get("source") == "command" for x in public):
            return reject("adapter.coverage", "amount must be public before the controller acts")

        # Independent complete-domain evaluation, including every rejected input.
        reference = []
        for state, values, event, context in model.inputs_domain():
            decision = model.decide(state, values, event, context)
            entries = []
            for ordinal, (channel, expressions, key) in enumerate(sends.get(decision["rule"], ())):
                environment = behavior2._Step(state, dict(values), event, dict(context))
                payload = {name: behavior2.value_of(expr, environment) for name, expr in expressions.items()}
                if not all(lo <= payload[name] <= hi for name, lo, hi in channels[channel]["fields"]):
                    return reject("adapter.emission", "source payload outside declared domain")
                entries.append(dict(ordinal=ordinal, channel=channel, key=key,
                                    destination=channels[channel]["destination"], payload=payload))
            reference.append(dict(input=[state, values, event, context], result=decision, emitted=entries))
        if result.encode(document.get("table")) != result.encode(reference):
            return reject("adapter.emission", "full source tuple table differs")
        initial = result.encode([model.initial, model.initial_values()])
        queue, seen, prefixes = deque([initial]), {initial}, {initial: []}
        while queue:
            current = queue.popleft()
            for row in reference:
                if result.encode(row["input"][:2]) != current:
                    continue
                target = result.encode([row["result"]["state"], row["result"]["variables"]])
                if target not in seen:
                    seen.add(target); queue.append(target)
                    prefixes[target] = prefixes[current] + [row]
        eligible = [row for row in reference if result.encode(row["input"][:2]) in seen and
                    any(entry["channel"] == "payment" for entry in row["emitted"])]
        wanted_coverage = dict(eligible_starts=[result.digest(row) for row in eligible],
                              source_domain=result.digest(reference), amount_public=True,
                              no_case_switch=True, no_shared_recovery_resources=True)
        if result.encode(document.get("coverage")) != result.encode(wanted_coverage):
            return reject("adapter.coverage", "source-derived eligible coverage differs", True)
        if result.encode(document.get("reachable")) != result.encode([dict(configuration=json.loads(k), prefix=prefixes[k]) for k in sorted(seen)]):
            return reject("adapter.coverage", "source reachability or prefixes differ", True)
        cases = document.get("cases", [])
        amounts = [row["input"][3]["amount"] for row in eligible]
        if len(set(amounts)) != len(amounts):
            return reject("adapter.coverage", "public dispatch not injective for this model")
        if result.encode([case.get("amount") for case in cases]) != result.encode(amounts):
            return reject("adapter.coverage", "missing or extra source-derived amount case", True)
        # Check semantic plan fields from the parsed declarations and our entries.
        # Never call the producer's lowering generator as a reference oracle.
        files = document['provenance']
        plan = json.loads(files['zal-effect-plan.json'])
        mapping = json.loads(files['zal-source-map.json'])
        # Nonfinite decoded provenance is malformed evidence, as before the
        # shared retention encoder became total on rejected numeric values.
        result.rejected_numbers(plan, reject_nonfinite=True)
        if (type(plan) is not dict or set(plan) != PLAN_FIELDS or
            result.encode(plan['assumptions']) != result.encode(list(PLAN_ASSUMPTIONS))):
            return reject('adapter.emission', 'effect plan envelope or original versioned premises differ')
        if (files['zal-original.zal'] != source or files['zal-app-binding.json'] != binding_text or
            plan['format'] != 'zal/effect-plan/1' or plan['revision'] != revision or
            plan['source_sha256'] != result.digest(source.encode()) or plan['authority'] != 'none'):
            return reject('adapter.emission', 'effect plan source or format differs')
        labels = json.loads(binding_text)['ui']['channels']
        associations = effect_channel_associations(channels, labels)
        if result.encode(plan['channels']) != result.encode(associations):
            return reject('adapter.emission', 'effect plan channel and payload-field association differs')
        expected_rules = []
        for rule in model.rules:
            if rule.id not in sends:
                continue
            source_sends = [dict(channel=channel, ordinal=ordinal, key=key,
                                payload={field: term.render(True) for field, term in terms.items()})
                            for ordinal, (channel, terms, key) in enumerate(sends[rule.id])]
            expected_rules.append(dict(rule=rule.id, state=rule.source, event=rule.event,
                                       guard=rule.guard.render(True), sends=source_sends))
        if result.encode([{key: value for key, value in rule.items() if key != 'witness'}
            for rule in plan['rules']]) != result.encode(expected_rules):
            return reject('adapter.emission', 'effect plan ordered sends differ from parsed source')
        admissible = [row for row in reference if all(behavior2.holds(formula,
            behavior2._Step(row['input'][0], dict(row['input'][1]), None, {}))
            for _, formula in model.invariants)]
        decoded_inputs = witness_domain(model, json.loads(binding_text), reference)
        try:
            refund_provenance.check(files, model, json.loads(binding_text), channels, sends, requirements,
                                    reference, decoded_inputs, associations,
                                    component_steps=LEGACY.component_steps if resource_policy is None else resource_policy.component_steps)
        except result.Refusal as error:
            return reject(error.obligation, error.message)
        for rule in plan['rules']:
            witness = next((row for row in admissible if row['result']['rule'] == rule['rule'] and row['emitted']), None)
            if (rule['witness'] is None) != (witness is None):
                return reject('adapter.emission', 'effect plan witness entries differ')
            if witness is not None:
                try:
                    supplied = rule['witness']
                    if type(supplied) is not dict or set(supplied) != {'input', 'deliveries'} or type(supplied['input']) is not str:
                        return reject('adapter.emission', 'effect plan witness input encoding differs')
                    decoded = decoded_inputs.get(tuple(int(part) for part in supplied['input'].split()))
                except (ValueError, TypeError):
                    return reject('adapter.emission', 'effect plan witness input encoding differs')
                if (decoded is None or decoded not in admissible or decoded['result']['class'] != 'Accept' or
                    decoded['result']['rule'] != rule['rule'] or not decoded['emitted'] or
                    result.encode(supplied['deliveries']) != result.encode(decoded['emitted'])):
                    return reject('adapter.emission', 'effect plan witness input, admission or ordered emissions differ')
        sending_pairs = {(row['input'][0], row['input'][2]) for row in admissible if row['emitted']}
        never = sorted([state, event] for state in model.states for event in model.events
                       if (state, event) not in sending_pairs)
        if result.encode(plan['never_sends']) != result.encode(never) or result.encode(plan['tuples']) != result.encode(len(admissible)):
            return reject('adapter.emission', 'effect plan source-domain coverage differs')
        # These hashes establish only byte identity of retained generated artifacts.
        artifact_paths = dict(source='zal-original.zal', binding='zal-app-binding.json',
            project='project.zeno', policy='v2/policy.json', reference='tests/zal-authority-examples.txt',
            ui='ui.json', effect_plan='zal-effect-plan.json')
        if (mapping['revision'] != revision or any(mapping[name+'_sha256'] != result.digest(files[path].encode())
                                                  for name, path in artifact_paths.items())):
            return reject('adapter.emission', 'generated artifact provenance identity differs')
        for source_row, case in zip(eligible, cases):
            amount = source_row["input"][3]["amount"]
            payments = [entry for entry in source_row["emitted"] if entry["channel"] == "payment"]
            if (len(payments) != 1 or result.encode(case.get("payment")) != result.encode(payments[0]) or
                result.encode(case.get("source_tuple")) != result.encode(source_row) or
                result.encode(case.get("retained_entries")) != result.encode(source_row["emitted"])):
                return reject("adapter.emission", "selected payment or retained audit differs")
            payment = payments[0]
            identity = dict(commit="selected business commit", delivery_id="original delivery ID",
                            ordinal=payment["ordinal"], destination=payment["destination"], payload=payment["payload"],
                            retry_reuses="commit, delivery ID, destination, payload")
            if result.encode(case.get("identity")) != result.encode(identity):
                return reject("adapter.identity", "original instruction identity differs")
            if result.encode(case.get("step_count")) != result.encode(dict(original_event=1, synthetic_response=0, horizon=HORIZON)):
                return reject("adapter.step_count", "response phase is not an original transition")
            states = {"start", "queued", "unknown0", "unknown1", "done", "missed", "duplicate"}
            parsed = behavior.parse(case["model"], parser_policy=parser_policy(resource_policy))
            profile = game.parse_profile(case["profile"], parsed)
            if profile.policy != resource_policy:
                return reject('adapter.validate', 'case resource policy differs from adapter policy')
            if set(parsed.states) != states or parsed.initial != "start" or parsed.facts or parsed.invariants or parsed.obligations:
                return reject("adapter.successors", "game state domain or initial state differs")
            actions = set(v["allowed_actions"])
            events = {"approve", "applied", "absent", "hold"} | actions
            if set(parsed.events) != events:
                return reject("adapter.actions", "recovery action alphabet differs")
            actual_views = {view.state: view for view in profile.states}
            expected_relation = {("start", "approve"): "queued", ("queued", "absent"): "unknown0",
                                 ("queued", "applied"): "unknown1"}
            for state in states:
                uncertain = state in ("unknown0", "unknown1")
                terminal = state in ("done", "missed", "duplicate")
                expected_owner = 0 if uncertain else 1
                allowed = actions if uncertain else {"hold"} if terminal else {"approve"} if state == "start" else {"absent", "applied"}
                view = actual_views[state]
                if view.owner != expected_owner:
                    return reject("adapter.owners", "recovery decision owner differs")
                if set(view.events) != allowed:
                    missing = bool(allowed - set(view.events)) and state == "queued"
                    return reject("adapter.successors" if missing else "adapter.actions", "permitted actions differ", missing)
                label = "unknown" if uncertain else "finished" if terminal else "approval" if state == "start" else "queued"
                if view.observation != f"amount_{amount}_{label}":
                    return reject("adapter.observations", "hidden outcomes or public amount observation differs")
                if terminal:
                    expected_relation[state, "hold"] = state
                if uncertain:
                    for action in actions:
                        before = 0 if state == "unknown0" else 1
                        after = before if action == "stop" else 1 if v["receiver"] == "D" else before + 1
                        expected_relation[state, action] = {0: "missed", 1: "done", DUPLICATE_COUNT: "duplicate"}[after]
            if profile.observation != v["observer"]:
                return reject("adapter.observations", "observer differs")
            if (profile.bad_states != ("duplicate",) or profile.service_states != (("done",) if v["completion"] else ()) or
                profile.response_bound != (HORIZON if v["completion"] else None) or profile.max_cost is not None or any(c for _, c in profile.costs)):
                return reject("adapter.step_count", "safety/completion monitor differs")
            for state in sorted(states):
                for event in sorted(events):
                    decision = parsed.decide(state, event, {})
                    target = expected_relation.get((state, event))
                    if target is None:
                        if decision["class"] != "Reject" or decision["state"] != state or decision["reason"] != "not_enabled":
                            return reject("adapter.actions", "excluded event changes the state")
                    elif decision["class"] != "Accept" or decision["state"] != target:
                        missing = state == "queued" and event == "applied" and decision["class"] == "Reject"
                        return reject("adapter.successors", "opposing successor or transition differs", missing)
            if result.encode(sorted(case["relation"])) != result.encode(sorted([s, a, t] for (s, a), t in expected_relation.items())):
                return reject("adapter.successors", "submitted source-to-game relation differs")
            counts = {"start": 0, "queued": 0, "unknown0": 0, "unknown1": 1, "missed": 0, "done": 1, "duplicate": DUPLICATE_COUNT}
            if result.encode(case.get("counts")) != result.encode(counts):
                return reject("adapter.step_count", "application count mapping differs")
            excluded = [dict(state=view.state, events=sorted(events - set(view.events))) for view in profile.states]
            if result.encode(case.get("excluded_events")) != result.encode(excluded):
                return reject("adapter.actions", "excluded events differ")
        return result.Record.of(dict(accepted=True, obligation="adapter.validate", attempt_status=None, reason=None,
                candidate_sha256=candidate.sha256, question_sha256=q.sha256, coverage=wanted_coverage,
                evidence="certificate-checked", checker="independent Python source reconstruction",
                trusted_encoding="app_effects parser and finite-model semantics; registered shell semantics"))
    except result.Refusal:
        raise
    except (ValueError, KeyError, TypeError, IndexError) as error:
        return reject("adapter.validate", "malformed candidate: " + str(error))


def identities():
    """Conservative transitive Python/data identity, supplementing legacy bundles.

    All local ZAL/trace-game source and data are bound, including imported helpers
    omitted by the legacy source list. The standard library and interpreter are
    bound as a fixed set: unrelated harness imports cannot change freshness.
    Paths are provenance, never executable input.
"""
    local = sorted({p for base in (ROOT / "integrations/zal", ROOT / "tools/trace_game")
                    for p in base.rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".zal", ".txt")})
    dependencies = {str(p.relative_to(ROOT)): result.digest(p.read_bytes()) for p in local}
    standard = {}
    for directory, subdirs, files in os.walk(sysconfig.get_path("stdlib")):
        # This route uses the standard library only. Installed packages and bytecode
        # caches are not its source dependencies; .py and extension modules are bound.
        subdirs[:] = sorted(d for d in subdirs if d not in ("site-packages", "dist-packages", "__pycache__"))
        for name in sorted(files):
            p = Path(directory) / name
            if p.suffix in (".py", ".so", ".json"):
                standard[str(p.resolve())] = result.digest(p.read_bytes())
    return dict(local=dependencies, standard_library=standard), dict(version=sys.version,
        implementation=platform.python_implementation(), executable_sha256=result.digest(Path(sys.executable).read_bytes()))


def bindings(adapter, reports):
    a = adapter.wire(); dependencies, interpreter = identities()
    policy = ResourcePolicy.parse(a['resource_policy']) if a['schema'] == SCHEMA_2 else None
    checkers = observations.identities() if policy is None else observations.identities(resource_policy=policy)
    return result.bind(dict(source=a["source"].encode(), elaborated_model=a["table"], claim=a["question"],
        semantics=dict(theory=THEORY, shell=a["question"]["shell"]),
        observers=[c["profile"] for c in a["cases"]], domains=a["coverage"],
        arena=[r.get("compilation") for r in reports], fairness_event_mapping=[c["step_count"] for c in a["cases"]],
        reductions=dict(adapter=adapter.sha256, split=a["coverage"]), obligations=obligations(adapter),
        certificates=[r.get("packet") for r in reports], checkers=checkers,
        python_dependencies=dependencies, interpreter=interpreter))


def obligations(adapter):
    a = adapter.wire()
    rows = [dict(name="adapter.coverage", dependencies=["source", "binding", "shell"]),
            dict(name="adapter.validate", dependencies=["adapter.coverage", "source", "binding", "shell", "adapter"])]
    for case in a["cases"]:
        rows.append(dict(name=f"observation_game.verify.amount-{case['amount']}",
                         dependencies=["adapter.validate", "claim", "observer", "checker", f"case-{case['amount']}"]))
    rows.append(dict(name="refund.answer", dependencies=[row["name"] for row in rows]))
    return rows


def scope(adapter):
    a = adapter.wire()
    raw_plan = a["provenance"]["zal-effect-plan.json"]
    try:
        provenance = json.loads(raw_plan)
    except (ValueError, TypeError):
        # A rejected artifact may itself be undecodable (including an integer
        # token beyond the decoder's range). This is provenance, never an oracle.
        provenance = dict(schema='zal/rejected-json/1', value=raw_plan)
    return dict(description=SCOPE_TEXT, question=a["question"], active_receiver_contract=a["question"]["shell"],
                original_effect_plan_provenance=result.rejected_numbers(provenance),
                assumptions=[a["question"]["shell"], "public amount before action; isolated recovery case",
                             "perfect observation reveals the physical outcome" if a["question"]["observer"] == "perfect"
                             else "the physical outcome is hidden; own actions and responses are observed"],
                complete_procedure="finite sure safety; bounded service reduced to explicit monitor",
                evidence_scope="Python adapter certificate validation and independent arena certificate replay; no kernel proof")


def measured_check(model, profile, *, limits, seconds):
    """Observe actual charges in this invocation without altering legacy code/bytes."""
    game._limits(**limits)
    game.Budget(limits["max_states"], limits["max_edges"], limits["max_work"], seconds)
    work = dict(compiler=0, solver=0)
    observed = dict(max_states=0, max_edges=0, solver_seconds=0)
    solver_started = None
    old_trace = sys.gettrace()
    result.require(old_trace is None, "results.budget_record", "cannot replace an active trace observer")
    def observe(frame, event, arg):
        nonlocal solver_started
        if frame.f_code.co_filename == game.__file__:
            if "keys" in frame.f_locals:
                observed["max_states"] = max(observed["max_states"], len(frame.f_locals["keys"]))
            observed["max_edges"] = max(observed["max_edges"], frame.f_locals.get("edge_count", 0))
        if frame.f_code.co_filename == game.solve.__code__.co_filename:
            if frame.f_code.co_name == "construct":
                observed["max_states"] = max(observed["max_states"], len(frame.f_locals.get("nodes", [])))
                observed["max_edges"] = max(observed["max_edges"], frame.f_locals.get("edge_count", 0))
            if frame.f_code.co_name == "solve" and event == "call":
                # Version 2 observes the complete solver window from Budget's
                # monotonic deadline, which is created before solve is entered.
                # Subtract the deadline before adding seconds: an unchanged
                # clock at exhaustion must not round below the allowance.
                solver_started = (frame.f_locals['budget'].end
                                  if profile.policy is not None else time.perf_counter())
            if frame.f_code.co_name == "solve" and event == "return" and solver_started is not None:
                observed["solver_seconds"] = ((time.monotonic() - solver_started) + seconds
                                              if profile.policy is not None else time.perf_counter() - solver_started)
        if frame.f_code.co_name == "charge":
            if frame.f_code.co_filename == game.__file__:
                work["compiler"] = max(work["compiler"], frame.f_locals.get("work", 0))
            elif "self" in frame.f_locals and isinstance(frame.f_locals["self"], game.Budget):
                work["solver"] = max(work["solver"], frame.f_locals["self"].work)
        return observe
    wall, cpu = time.perf_counter(), time.process_time()
    try:
        sys.settrace(observe)
        if profile.policy is None:
            report = game.check(model, profile, **limits, seconds=seconds)
        else:
            result.require(limits == profile.policy.search_limits() and seconds == profile.policy.solver_seconds,
                           'results.binding', 'invocation allowances differ from explicit version-2 policy')
            report = game.check_with_policy(model, profile, policy=profile.policy)
    finally:
        sys.settrace(old_trace)
    return report, dict(search_work=work, observed=observed, wall_seconds=time.perf_counter()-wall,
                        cpu_seconds=time.process_time()-cpu, checker_work=("not instrumented; independent legacy bounds"
                            if profile.policy is None else "not instrumented; independent caller policy"))


def check_children(adapter, out, *, limits, seconds):
    """Caller must hold the appropriate lane. Each output directory is fresh."""
    records = []
    a = adapter.wire()
    policy = ResourcePolicy.parse(a['resource_policy']) if a['schema'] == SCHEMA_2 else None
    for case in a["cases"]:
        model = behavior.parse(case["model"], parser_policy=parser_policy(policy))
        profile = game.parse_profile(case["profile"], model)
        report, cost = measured_check(model, profile, limits=limits, seconds=seconds)
        directory = Path(out) / f"amount-{case['amount']}"
        checkers = observations.identities() if policy is None else observations.identities(resource_policy=policy)
        observations.write_bundle(directory, "game", case["model"].encode(), observations.encode(profile.wire()),
                                  report, checkers, limits, resource_policy=policy)
        replayed = False
        if report["status"] != "UNKNOWN":
            observations.verify(directory, directory / "model.zal", directory / "profile.json", resource_policy=policy)
            replayed = True
        (directory / "accounting.json").write_bytes(result.encode(cost))
        raw = (directory / "result.json").read_bytes()
        records.append(dict(**({} if policy is None else {'schema': 'zal/refund-invocation/2'}),
                            amount=case["amount"], report=observations.decode(raw), replayed=replayed, solver_seconds=seconds,
                            legacy_receipt=raw.decode('ascii'), legacy_sha256=result.digest(raw), accounting=cost))
    return records


def bound_receipt(child):
    """Retain exact legacy bytes; derive both the report and its digest from them."""
    try:
        raw = child['legacy_receipt'].encode('ascii')
        report = observations.decode(raw)
        digest = result.digest(raw)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise result.Refusal('results.binding', 'receipt decoding failed: '+type(error).__name__+': '+str(error)) from error
    try:
        result.require(result.encode(report) == result.encode(child['report']) and digest == child['legacy_sha256'],
                       'results.binding', 'receipt bytes, digest and report disagree')
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise result.Refusal('results.binding', 'receipt bytes, digest and report disagree') from error
    report_shape(report)
    return raw, report, digest


def report_shape(report):
    """Only envelope/container shape; certificate semantics stay with the checker."""
    result.require(type(report) is dict, 'results.binding', 'receipt report must be an object')
    result.require(report.get('schema') in ('zal/observation-game-result/1', 'zal/observation-game-result/2') and
                   report.get('status') in ('CHECKED', 'UNREALIZABLE', 'UNKNOWN'),
                   'results.binding', 'receipt report schema or status is invalid')
    fields = ('limits', 'scope') if report['status'] == 'UNKNOWN' else (
        'limits', 'scope', 'packet', 'compilation', 'verdict', 'adequacy')
    for field in fields:
        result.require(type(report.get(field)) is dict, 'results.binding',
                       'receipt report '+field+' must be an object')
    modern = report['schema'] == 'zal/observation-game-result/2'
    policy = ResourcePolicy.parse(report['resource_policy']) if modern else LEGACY
    result.require(set(report['limits']) == set(LEGACY_LIMITS.wire()) and
                   all(result.number(value, integer=True, maximum=policy.search_limits()[name])
                       for name, value in report['limits'].items()),
                   'results.binding', 'receipt report limits must be the declared integer allowances')
    # Version 1 retains its smaller-allowance wire. Version 2 generation records
    # exactly its policy's allowances (observation_game.selected_limits).
    result.require(not modern or result.encode(report['limits']) == result.encode(policy.search_limits()),
                   'results.binding', 'version-2 receipt limits must equal its exact policy allowances')
    if report['status'] == 'UNKNOWN':
        result.require(type(report.get('stop')) is str, 'results.binding',
                       'receipt report stop must be a string')


@dataclass(frozen=True)
class ReplayFailure:
    attempt: str
    obligation: str
    detail: str
    budget: object = None

    def normalize(self, *, bindings, scope, legacy):
        return result.unknown(self.attempt, self.obligation, bindings=bindings,
            scope=scope, detail=self.detail, budget=self.budget, legacy=legacy)


@dataclass(frozen=True)
class ConsumedCase:
    raw: object
    report: object
    digest: object
    failure: object


def child_envelope(case, child):
    """The complete version-1 child metadata, bound to its source-derived case.

    Zero seconds is a legal caller budget. Version 1 keeps its frozen wire
    allowances; version 2 carries an explicit policy and exact integer counts.
    """
    required = {'amount', 'report', 'replayed', 'solver_seconds', 'legacy_receipt', 'legacy_sha256'}
    modern = type(child) is dict and child.get('schema') == 'zal/refund-invocation/2'
    if modern:
        required.add('schema')
    result.require(type(child) is dict and required <= set(child) <= required | {'accounting'},
                   'results.binding', 'child envelope fields are missing or invalid')
    result.require(case is not None and type(child['amount']) is int and
                   result.encode(child['amount']) == result.encode(case['amount']),
                   'results.binding', 'child amount does not match its canonical source case')
    result.require(type(child['replayed']) is bool and type(child['legacy_receipt']) is str and
                   type(child['legacy_sha256']) is str,
                   'results.binding', 'child replay or receipt metadata has invalid types')
    policy = ResourcePolicy.parse(child['report']['resource_policy']) if modern else LEGACY
    invocation_metadata(child, exact_counts=modern, solver_ceiling=policy.solver_seconds)


def invocation_metadata(metadata, *, exact_counts=False, solver_ceiling=SOLVER_SECONDS):
    """One admission path for child and raw-receipt invocation metadata."""
    if 'solver_seconds' in metadata:
        result.require(result.number(metadata['solver_seconds'], maximum=solver_ceiling),
                       'results.binding', 'child solver allowance is outside the versioned route')
    if 'accounting' in metadata:
        cost = metadata['accounting']
        result.require(type(cost) is dict and {'search_work', 'observed'} <= set(cost) <=
                       {'search_work', 'observed', 'wall_seconds', 'cpu_seconds', 'checker_work'},
                       'results.binding', 'child accounting metadata is invalid')
        result.require(type(cost['search_work']) is dict and set(cost['search_work']) == {'compiler', 'solver'} and
                       all(result.number(n, integer=True, maximum=None if exact_counts else result.LEGACY_COUNT_MAX)
                           for n in cost['search_work'].values()),
                       'results.binding', 'child work counts must be nonnegative integers')
        result.require(result.number(sum(cost['search_work'].values()), integer=True,
                                     maximum=None if exact_counts else result.LEGACY_COUNT_MAX),
                       'results.binding', 'aggregate child work exceeds the frozen version-1 metadata encoding')
        observed = cost['observed']
        result.require(type(observed) is dict and set(observed) == {'max_states', 'max_edges', 'solver_seconds'} and
                       all(result.number(observed[k], integer=True, maximum=None if exact_counts else result.LEGACY_COUNT_MAX)
                           for k in ('max_states', 'max_edges')) and
                       result.number(observed['solver_seconds']),
                       'results.binding', 'child observed usage has invalid types')
        result.require(all(result.number(cost[k])
                           for k in ('wall_seconds', 'cpu_seconds') if k in cost) and
                       ('checker_work' not in cost or type(cost['checker_work']) is str),
                       'results.binding', 'child accounting fields have invalid types')


def consume_case(case, *, child=None, raw=None, accounting=None, solver_seconds=None):
    """Decode, validate shape and replay under the same typed boundary on both routes.

    Raw bytes remain unchanged, including failed decoding. Only a decoded report
    supplies report-dependent bindings; unavailable structure uses source-only
    bindings. Checker/certificate/budget classification remains replay_case's job.
    """
    try:
        if child is not None:
            raw = child['legacy_receipt'].encode('ascii')
            child_envelope(case, child)
            raw, report, digest = bound_receipt(child)
            # Decode/shape diagnostics precede the version cross-check. The
            # bound receipt is already an object, with its exact bytes checked.
            result.require((report['schema'] == 'zal/observation-game-result/2') ==
                           (child.get('schema') == 'zal/refund-invocation/2'),
                           'results.binding', 'invocation and receipt versions differ')
            accounting, solver_seconds = child.get('accounting'), child.get('solver_seconds')
            replayed = child['replayed']
        else:
            result.require(type(raw) is bytes, 'results.binding', 'original receipt bytes required')
            report = observations.decode(raw)
            report_shape(report)
            modern = report['schema'] == 'zal/observation-game-result/2'
            policy = ResourcePolicy.parse(report['resource_policy']) if modern else LEGACY
            invocation_metadata({**({'solver_seconds':solver_seconds} if solver_seconds is not None else {}),
                                 **({'accounting':accounting} if accounting is not None else {})},
                                exact_counts=modern, solver_ceiling=policy.solver_seconds)
            digest, replayed = result.digest(raw), True
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        detail = error.message if isinstance(error, result.Refusal) else type(error).__name__+': '+str(error)
        return ConsumedCase(raw, None, None,
            ReplayFailure('invalid or stale evidence', 'results.binding', detail))
    try:
        failure = (replay_case(case, report, accounting=accounting, solver_seconds=solver_seconds,
                               replayed=replayed) if case is not None else None)
    except Exception as error:
        failure = ReplayFailure('process or checker failure', 'observation_game.verify', str(error))
    return ConsumedCase(raw, report, digest, failure)


# Outside definitions: the named stop reasons of observation_game and knowledge.
BUDGET_STOPS = {
    'observation compilation work bound': 'max_work', 'solver work bound': 'max_work',
    'observation compilation state bound': 'max_states', 'knowledge state bound': 'max_states',
    'observation compilation edge bound': 'max_edges', 'knowledge edge bound': 'max_edges',
    'solver time bound': 'solver_seconds',
}


# Outside definition: knowledge.solve returns every solver stop with work.
# Raise sites: knowledge.Budget.charge (work/time) and knowledge.construct
# intern/edge_count (knowledge state/edge); observation_game._check copies work.
WORK_CARRYING_STOPS = frozenset(('solver work bound', 'solver time bound',
                                  'knowledge state bound', 'knowledge edge bound'))

# Outside definition: the fields observation_game._check adds to a version-2
# header for each UNKNOWN stop (search work, checker budget, or neither).
UNKNOWN_STOP_FIELDS = (frozenset(), frozenset(('work',)), frozenset(('checker_budget',)))


def search_budget_usage(accounting, limit, limits, solver_seconds):
    """Read saved usage and its caller-selected allowance; never re-time it."""
    usage = sum(accounting['search_work'].values()) if limit == 'max_work' else accounting['observed'][limit]
    allowance = solver_seconds if limit == 'solver_seconds' else limits[limit]
    return usage, allowance


def receipt_admission(case, report, *, accounting=None, solver_seconds=None):
    """Bind a version-2 receipt to its requested case before any status dispatch.

    The source-derived case, never the receipt, supplies the version, model and
    profile revisions, resource policy, header/scope and exact search allowances,
    using observation_game's own header rule. Child and raw receipts share this
    admission through replay_case. One UNKNOWN stop validator checks fields and
    exhaustion by the named stop's raising rule. Usage is never re-timed. Version 1
    receipts for version-1 cases keep their registered route unchanged.
    """
    declared = case.get('profile') if type(case) is dict else None
    modern_case = type(declared) is dict and declared.get('schema') == game.SCHEMA_2
    modern_receipt = type(report) is dict and report.get('schema') == 'zal/observation-game-result/2'
    if not (modern_case or modern_receipt):
        return
    result.require(modern_case and modern_receipt, 'results.binding',
                   'receipt version differs from the requested case')
    policy = ResourcePolicy.parse(case['profile']['resource_policy'])
    model = behavior.parse(case['model'], parser_policy=parser_policy(policy))
    profile = game.parse_profile(case['profile'], model)
    header = game._header(model, profile, policy.search_limits())
    for names, message in ((('model_revision', 'profile_revision'), 'stale observation subject'),
                           (('resource_policy',), 'receipt resource policy differs from the requested case'),
                           (('limits',), 'receipt search limits differ from the exact case policy'),
                           (tuple(header), 'observation result scope mismatch')):
        result.require(all(name in report and result.encode(report[name]) == result.encode(header[name])
                           for name in names), 'results.binding', message)
    result.require(solver_seconds is None or result.encode(solver_seconds) == result.encode(policy.solver_seconds),
                   'results.binding', 'invocation solver allowance differs from the exact case policy')
    if report.get('status') == 'UNKNOWN':
        result.require(frozenset(report) - frozenset(header) - {'status', 'stop'} in UNKNOWN_STOP_FIELDS and
                       ('work' not in report or result.number(report['work'], integer=True)),
                       'results.binding', 'version-2 stop record fields')
        if 'checker_budget' in report:
            record = report['checker_budget']
            result.require(type(record) is dict and set(record) ==
                           {'limit_name', 'allowance', 'observed', 'unit', 'coverage', 'measurement'},
                           'results.binding', 'checker budget record fields')
            name = record['limit_name']
            result.require(name in ('max_work', 'checker_seconds') and
                           record['allowance'] == getattr(policy, name) and
                           report['stop'] == 'certificate checker ' + name + ' bound' and
                           record['unit'] == ('seconds' if name == 'checker_seconds' else 'work charges'),
                           'results.binding', 'checker budget differs from the bound policy')
            result.budget_record(**record, exact_counts=True)
            result.require(record['observed'] >= record['allowance'] if name == 'checker_seconds' else
                           record['observed'] > record['allowance'],
                           'results.binding', 'checker budget stop must record exhaustion')
        else:
            stop = report['stop']
            limit = BUDGET_STOPS.get(stop)
            result.require(stop not in ('certificate checker max_work bound', 'certificate checker checker_seconds bound') and
                           ('work' in report) == (stop in WORK_CARRYING_STOPS or
                           'work' in report and limit is None),
                           'results.binding', 'search stop record fields differ from its raising rule')
            if limit is not None:
                if accounting is None or limit == 'solver_seconds' and solver_seconds is None:
                    return ReplayFailure('missing obligation', 'results.budget_record',
                                         'budget stop requires observed invocation usage and allowance: ' + stop)
                usage, allowance = search_budget_usage(accounting, limit, policy.search_limits(), policy.solver_seconds)
                exhausted = usage >= allowance if limit in ('max_states', 'solver_seconds') else usage > allowance
                result.require(exhausted and (stop != 'solver work bound' or report['work'] > allowance),
                               'results.binding', 'search budget stop must record exhaustion of the exact case allowance')


def replay_case(case, report, *, accounting=None, solver_seconds=None, replayed=True):
    """One typed failure path shared by parent closure and single-case replay.

    The checker uses Refusal for subject/header obligations, ValueError for arena
    certificate refusals and Limit for resource stops. Other exceptions are actual
    process/checker failures. An unrecognized certificate refusal stays rejected.
    """
    try:
        admission_failure = receipt_admission(case, report, accounting=accounting, solver_seconds=solver_seconds)
        if admission_failure is not None:
            return admission_failure
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        detail = error.message if isinstance(error, result.Refusal) else type(error).__name__+': '+str(error)
        return ReplayFailure('invalid or stale evidence', 'results.binding', detail)
    if report.get('status') == 'UNKNOWN':
        stop = report.get('stop', 'search incomplete')
        if report['schema'] == 'zal/observation-game-result/2' and 'checker_budget' in report:
            # Retain the observed invocation, just as for search accounting.
            # Re-timing it would change saved cards on every replay. This stop
            # establishes no verdict or attestation of historical resource use.
            budget = result.budget_record(**report['checker_budget'], exact_counts=True)
            return ReplayFailure('budget', 'results.budget_record', stop, budget)
        limit = BUDGET_STOPS.get(stop)
        if limit is None:
            return ReplayFailure('search incomplete', 'observation_game.verify', stop)
        if accounting is None or limit == 'solver_seconds' and solver_seconds is None:
            return ReplayFailure('missing obligation', 'results.budget_record',
                                 'budget stop requires observed invocation usage: ' + stop)
        usage, allowance = search_budget_usage(accounting, limit, report['limits'], solver_seconds)
        budget = result.budget_record(limit_name=limit, allowance=allowance, observed=usage,
            unit='seconds' if limit == 'solver_seconds' else 'work charges' if limit == 'max_work' else 'states' if limit == 'max_states' else 'edges',
            coverage='compilation or strategy search incomplete: ' + stop,
            measurement='observed invocation trace; compiler and solver charges recorded separately; whole-run times separate',
            exact_counts=report['schema'] == 'zal/observation-game-result/2')
        return ReplayFailure('budget', 'results.budget_record', stop, budget)
    if not replayed:
        return ReplayFailure('unresolved dependency', 'observation_game.verify', 'child replay open')
    try:
        policy = ResourcePolicy.parse(case['profile']['resource_policy']) if case['profile']['schema'] == game.SCHEMA_2 else None
        model = behavior.parse(case['model'], parser_policy=parser_policy(policy))
        profile = game.parse_profile(case['profile'], model)
        game.verify(model, profile, report)
    except game.CheckerLimit as error:
        return ReplayFailure('budget', 'results.budget_record', str(error),
                             result.budget_record(**error.record, exact_counts=True))
    except game.Limit as error:
        # verify repeats bounded search. Measure a separate replay of that allowance
        # instead of claiming an unobserved count for this exception.
        seconds = SOLVER_SECONDS if policy is None else policy.solver_seconds
        measured, usage = measured_check(model, profile, limits=report['limits'], seconds=seconds)
        if measured.get('status') == 'UNKNOWN':
            return replay_case(case, measured, accounting=usage, solver_seconds=seconds)
        return ReplayFailure('process or checker failure', 'observation_game.verify', str(error))
    except behavior.Refusal as error:
        attempt = ('invalid or stale evidence' if str(error) in
                   ('stale observation subject', 'observation result scope mismatch') else 'candidate-rejected')
        return ReplayFailure(attempt, 'observation_game.verify', str(error))
    except ValueError as error:
        return ReplayFailure('candidate-rejected', 'arena_check.safety', str(error))
    except Exception as error:
        return ReplayFailure('process or checker failure', 'observation_game.verify', str(error))
    return None


def close_parent(adapter, validation, children):
    """Only a matching closed adapter plus every checked child settles the parent."""
    a = adapter.wire()
    receipts = [consume_case(a['cases'][i] if i < len(a['cases']) else None, child=child)
                for i, child in enumerate(children)]
    legacy = [receipt.raw for receipt in receipts if type(receipt.raw) is bytes]
    invalid = next((receipt.failure for receipt in receipts if receipt.report is None), None)
    if invalid is not None:
        return invalid.normalize(bindings=bindings(adapter, []), scope=scope(adapter), legacy=legacy)
    reports = [receipt.report for receipt in receipts]
    bound, declared_scope = bindings(adapter, reports), scope(adapter)
    if validation is None:
        return result.unknown("unresolved dependency", "adapter.validate", bindings=bound, scope=declared_scope,
                              detail="independent adapter validation open")
    v = validation.wire()
    if v.get("candidate_sha256") != adapter.sha256:
        return result.unknown("invalid or stale evidence", "results.binding", bindings=bound, scope=declared_scope,
                              detail="adapter candidate differs from validation")
    a = adapter.wire()
    actual = validate(a["source"], a["binding"], result.Record.of(a["question"]), adapter)
    if actual != validation:
        return result.unknown("invalid or stale evidence", "results.binding", bindings=bound,
                              scope=declared_scope, detail="validation differs from source reconstruction")
    if not v["accepted"]:
        return result.unknown("missing obligation" if v["attempt_status"] == "missing obligation" else "unresolved dependency",
                              v["obligation"], bindings=bound, scope=declared_scope, detail=v)
    expected = [case["amount"] for case in adapter.wire()["cases"]]
    if result.encode([child["amount"] for child in children]) != result.encode(expected):
        return result.unknown("missing obligation", "adapter.coverage", bindings=bound, scope=declared_scope,
                              detail="a source-derived child is missing")
    if not expected:
        return result.make("holds-vacuously", bindings=bound, scope=declared_scope,
                           vacuity=dict(rule="Reach intersect Eligible is empty", eligible=[], coverage=v["coverage"]),
                           obligations=obligations(adapter))
    for receipt in receipts:
        if receipt.failure is not None:
            return receipt.failure.normalize(bindings=bound, scope=declared_scope, legacy=legacy)
    answer = "refuted" if any(r["status"] == "UNREALIZABLE" for r in reports) else "holds"
    nodes = [dict(obligation="adapter.validate", evidence="certificate-checked", checker="refund_recovery.validate",
                  trusted_encoding="app_effects and registered shell semantics", assumptions=declared_scope["assumptions"])]
    nodes += [dict(obligation=f"observation_game.verify.amount-{case['amount']}", evidence="certificate-checked",
                   checker="arena_check.check", trusted_encoding="observation_game.compile_game",
                   assumptions=[adapter.wire()["question"]["shell"]], receipt_sha256=receipt.digest)
              for case, receipt in zip(a['cases'], receipts)]
    wording = POSITIVE if answer == "holds" else NEGATIVE
    if not adapter.wire()["question"]["completion"]:
        wording = "An observation-based strategy keeps the selected instruction's application count at most one within this scenario; completion is not claimed." if answer == "holds" else "No permitted observation-based strategy keeps the selected instruction safe within this scenario."
    return result.make(answer, bindings=bound, scope={**declared_scope,
                       "answer": wording}, nodes=nodes,
                       obligations=obligations(adapter), legacy=legacy,
                       payload=dict(kind="strategy" if answer == "holds" else "counterstrategy",
                         value=[dict(amount=c['amount'], packet=receipt.report['packet'])
                                for c, receipt in zip(a['cases'], receipts)]))


def check_policy(adapter, validation, policy):
    """Exhaust every permitted environment continuation of one fixed policy.

This is a small fixed-policy trace check, not a second strategy solver. It reads
the actual validated model transitions, including both uncertain outcomes.
"""
    import ladder
    a = adapter.wire(); v = validation.wire()
    result.require(v['accepted'] and v['candidate_sha256'] == adapter.sha256,
                   'ladder.examples', 'adapter correspondence open')
    result.require(validate(a['source'], a['binding'], result.Record.of(a['question']), adapter) == validation,
                   'ladder.examples', 'adapter validation differs from source reconstruction')
    result.require(policy in a['question']['allowed_actions'], 'ladder.examples', 'policy is not legal')
    traces = []
    resources = ResourcePolicy.parse(a['resource_policy']) if a['schema'] == SCHEMA_2 else None
    for case in a['cases']:
        model = behavior.parse(case['model'], parser_policy=parser_policy(resources))
        profile = game.parse_profile(case['profile'], model)
        views = {view.state: view for view in profile.states}
        frontier = [(model.initial, [], [case['counts'][model.initial]])]
        for _ in range(HORIZON):
            following = []
            for state, prefix, counts in frontier:
                events = [policy] if views[state].owner == 0 else views[state].events
                for event in events:
                    decision = model.decide(state, event, {})
                    target = decision['state']
                    following.append((target, prefix + [dict(state=state, event=event, decision=decision)],
                                      counts + [case['counts'][target]]))
            frontier = following
        for state, prefix, counts in frontier:
            safe = all(count < DUPLICATE_COUNT for count in counts)
            complete = state == 'done' and counts[-1] == 1
            traces.append(dict(amount=case['amount'], events=prefix, counts=counts, Safe=safe,
                               Complete=complete, holds=safe and complete))
    failed = next((trace for trace in traces if not trace['holds']), None)
    context = ladder.refund_context(adapter)
    return result.Record.of(dict(policy=policy, result='refuted' if failed else 'holds' if traces else 'holds-vacuously',
        formula=a['question']['formula'], context_sha256=ladder.scope_identity(context),
        claim='forall i in I: forall e in E: Safe(policy, i, e) and Complete(policy, i, e)',
        evidence='exhaustive fixed-policy traces on the validated adapter; not a kernel proof',
        traces=traces, counterexample=failed, existence_result='unchanged'))


def normalize_case(adapter, validation, case_index, raw, *, observed_model=None, observed_profile=None,
                   accounting=None, solver_seconds=None):
    """Replay one conditional legacy claim, retaining its literal receipt bytes.

Failure classification is based on the named checker boundary. Unclassified
failures remain process/checker failures, never a semantic refutation.
"""
    a = adapter.wire(); case = a['cases'][case_index]
    receipt = consume_case(case, raw=raw, accounting=accounting, solver_seconds=solver_seconds)
    bound = bindings(adapter, [receipt.report] if receipt.report is not None else [])
    # A child has one source-derived start, not the combined public dispatch claim.
    bound['claim'] = dict(schema='zal/result-binding/1', sha256=result.digest(dict(question=a['question'], amount=case['amount'])))
    declared_scope = {**scope(adapter), 'case_amount': case['amount']}
    if receipt.report is None:
        return receipt.failure.normalize(bindings=bound, scope=declared_scope, legacy=[raw])
    expected = (case['model'].encode(), observations.encode(case['profile']))
    actual = (expected[0] if observed_model is None else observed_model,
              expected[1] if observed_profile is None else observed_profile)
    if actual != expected:
        return result.unknown('invalid or stale evidence', 'results.binding', bindings=bound,
                              scope=declared_scope, detail='expected model or observer bytes changed', legacy=[raw])
    if receipt.failure is not None:
        return receipt.failure.normalize(bindings=bound, scope=declared_scope, legacy=[raw])
    closed = (validation is not None and validation.wire().get('accepted') and
              validation == validate(a['source'], a['binding'], result.Record.of(a['question']), adapter))
    node = dict(obligation='observation_game.verify', evidence='certificate-checked', checker='arena_check.check',
                trusted_encoding='observation_game.compile_game and independently validated refund adapter',
                assumptions=declared_scope['assumptions'])
    return result.normalize_legacy(raw, route=THEORY, replayed=True, premise_closed=closed,
                                   bindings=bound, scope=declared_scope, nodes=[node])


def request_route(adapter, request):
    """The fixed v1 route admits only its explicit finite recovery scenario."""
    result.require(type(request) is dict and type(request.get('question')) is str,
                   'results.route', 'a question request is required')
    # Nonfinite metadata cannot match either admitted literal request. Retain
    # it as inert data so even the unsupported reply has canonical bindings.
    request = result.rejected_numbers(request)
    bound = bindings(adapter, [])
    bound['claim'] = dict(schema='zal/result-binding/1', sha256=result.digest(
        dict(route=THEORY, request=request)))
    declared_scope = {**scope(adapter), 'request':request}
    if request == dict(question='unrestricted eventual delivery', retries='unrestricted', horizon=None):
        return result.make('unsupported', bindings=bound, scope=declared_scope,
                           reason='outside every admitted cell')
    if request == dict(question='refund instruction recovery', horizon=HORIZON):
        return result.Record.of(dict(status='admitted', route=THEORY, question=adapter.wire()['question']))
    return result.make('unsupported', bindings=bound, scope=declared_scope, reason='not implemented')
