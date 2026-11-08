"""Deterministic refund review cards and trusted-host staging predicates.

All public values own canonical bytes. Generated proposals enter only the inert
candidate path. A Host is a host-supplied context, not authentication by role name.
This increment stages review; it does not execute or authorize delivery.
"""
from dataclasses import dataclass
import json

import ladder
import observation_game as game
import refund_recovery as recovery
import results as r

CARDS = ("question", "possible worlds", "destination and consequences", "evidence")
CHANGE_CLASSES = frozenset(("weakened goal", "stronger assumptions", "permissions", "effects",
                           "invalid evidence", "checker", "configuration", "observer"))


def snapshot(adapter, validation, children, *, request=None):
    """Regenerate and replay before freezing the complete small question."""
    a = adapter.wire()
    actual = recovery.validate(a["source"], a["binding"], r.Record.of(a["question"]), adapter)
    r.require(validation is None or actual == validation, "results.binding", "validation differs from independent regeneration")
    answer = recovery.close_parent(adapter, validation, children)
    if request is not None:
        routed = recovery.request_route(adapter, request)
        if routed.wire().get('result') == 'unsupported':
            answer = routed
    # Timings are retained in each bundle's accounting.json. They are not meaning,
    # proof inputs or part of an approval's semantic identity.
    invalid_envelope = (answer.wire()['attempt_status'] == 'invalid or stale evidence' and
                        answer.wire()['obligations'][0]['name'] == 'results.binding')
    semantic_children = [{key: value for key, value in child.items() if key != 'accounting' or invalid_envelope}
                         if type(child) is dict else child for child in children]
    for saved, child in zip(semantic_children, children):
        if (not invalid_envelope and type(child) is dict and type(child.get('report')) is dict and child['report'].get('status') == 'UNKNOWN' and
            child.get('accounting') is not None):
            # Budget classification needs the measured charges, never wall/CPU time.
            cost = child['accounting']
            saved['accounting'] = ({key: cost[key] for key in ('search_work', 'observed')}
                                   if type(cost) is dict and {'search_work','observed'} <= set(cost) else cost)
    value = dict(schema="zal/review-snapshot/1", adapter=a, validation=validation.wire() if validation else None,
        children=semantic_children, answer=answer.wire(), context=ladder.plain_data(ladder.refund_context(adapter).data),
        obligations=recovery.obligations(adapter), authority="none")
    if request is not None:
        value.update(schema='zal/review-snapshot/2', request=request)
    # Every retained field stays canonical even when routing replaces a parent
    # refusal with an unsupported result. Markers cannot admit numeric evidence.
    return r.Record.of(r.rejected_numbers(value))


def _checked_snapshot(snapshot_record):
    """One consumption path for cards, freshness and admission; caches never decide."""
    s = snapshot_record.wire()
    adapter = r.Record.of(s['adapter'])
    def invalid(detail, bindings=None):
        return None, r.unknown('invalid or stale evidence', 'results.binding',
            bindings=recovery.bindings(adapter, []) if bindings is None else bindings,
            scope=recovery.scope(adapter), detail=detail)
    required = {'schema','adapter','validation','children','answer','context','obligations','authority'}
    fields = required | ({'request'} if s.get('schema') == 'zal/review-snapshot/2' else set())
    if (set(s) != fields or s.get('schema') not in ('zal/review-snapshot/1','zal/review-snapshot/2') or
        s.get('authority') != 'none'):
        return invalid('snapshot envelope fields, version or authority differ')
    expected = ladder.plain_data(ladder.refund_context(adapter).data)
    if r.encode(s.get('context')) != r.encode(expected):
        return invalid('display context differs from the checked question')
    a = adapter.wire()
    checked = recovery.validate(a['source'], a['binding'], r.Record.of(a['question']), adapter)
    if 'validation' not in s:
        return invalid('saved validation is missing')
    if s['validation'] is not None and checked != r.Record.of(s['validation']):
        return invalid('saved validation differs from source reconstruction')
    if r.encode(s.get('obligations')) != r.encode(recovery.obligations(adapter)):
        return invalid('saved obligations differ from source reconstruction')
    if type(s.get('children')) is not list:
        return invalid('saved receipt list is missing or invalid')
    fresh = recovery.close_parent(adapter, checked if s['validation'] is not None else None, s['children'])
    if 'request' in s:
        routed = recovery.request_route(adapter, s['request'])
        if routed.wire().get('result') == 'unsupported':
            fresh = routed
    if fresh != r.Record.of(s.get('answer')):
        # A current version-2 replay can exhaust independently of the saved
        # successful invocation. Keep its typed stop; it admits no saved verdict.
        if (a.get('schema') == recovery.SCHEMA_2 and fresh.wire()['attempt_status'] == 'budget' and
            r.encode(fresh.wire()['bindings']) == r.encode(s.get('answer', {}).get('bindings'))):
            return None, fresh
        return invalid('saved answer differs from checked evidence', fresh.wire()['bindings'])
    if (fresh.wire()['attempt_status'] == 'invalid or stale evidence' and
        fresh.wire()['obligations'][0]['name'] == 'results.binding'):
        return None, fresh
    s['answer'] = fresh.wire()
    for child in s['children']:
        try:
            child['report'] = recovery.bound_receipt(child)[1]
        except r.Refusal:
            # Invalid evidence remains in the retained receipt and typed result.
            child['report'] = None
    return s, None


def checked_snapshot(snapshot_record):
    """Malformed saved envelopes refuse before projection, freshness or staging."""
    try:
        return _checked_snapshot(snapshot_record)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as error:
        bound=r.bind({key:None for key in r.BINDINGS})
        scope=dict(description='unestablished review snapshot',assumptions=[])
        try:
            adapter=r.Record.of(snapshot_record.wire()['adapter'])
            bound,scope=recovery.bindings(adapter,[]),recovery.scope(adapter)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
            pass
        return None,r.unknown('invalid or stale evidence','results.binding',bindings=bound,scope=scope,
                              detail='invalid snapshot envelope: '+str(error))


def current(snapshot_record):
    """No saved freshness flag supplies admission authority; replay current inputs."""
    s, failure = checked_snapshot(snapshot_record)
    return failure is None and s['validation'] is not None and s['answer']['result'] in (
        'holds', 'refuted', 'holds-vacuously')


def _prefixes(roots, edges):
    """Retain a reachable witness prefix, with observed labels and own actions."""
    prefixes = {root: [] for root in roots}
    todo = list(roots)
    for node in todo:
        for action, target in edges[node]:
            if target not in prefixes:
                prefixes[target] = prefixes[node] + [dict(node=node, action=action, target=target)]
                todo.append(target)
    return prefixes


def adequacy(snapshot_record):
    s, failure = checked_snapshot(snapshot_record)
    if failure is not None:
        return r.Record.of(dict(status='unknown', cases=[], open_obligations=failure.wire()['obligations'],
                                source_snapshot=snapshot_record.sha256))
    return _adequacy(s, snapshot_record.sha256)


def _adequacy(s, source_snapshot):
    """Project only the receipt-derived reports of a consumed snapshot."""
    cases = []
    if (s['answer']['result'] not in ('holds', 'refuted', 'holds-vacuously') or
        s['validation'] is None or not s['validation']['accepted'] or
        any(child['report']['status'] == 'UNKNOWN' for child in s['children'])):
        return r.Record.of(dict(status='unknown', cases=[], open_obligations=s['answer']['obligations'],
                                source_snapshot=source_snapshot))
    for case, child in zip(s["adapter"]["cases"], s["children"]):
        report = child["report"]
        r.require(child["replayed"] and report["status"] in ("CHECKED", "UNREALIZABLE"),
                  "cards.adequacy", "checked observation game required")
        arena, meta = report["compilation"]["arena"], report["compilation"]["nodes"]
        prefixes = _prefixes(arena["roots"], [node["edges"] for node in arena["nodes"]])
        groups = {}
        for i, node in enumerate(arena["nodes"]):
            if i in prefixes and "state" in meta[i]:
                groups.setdefault(node["observation"], []).append(i)
        static = []
        for observation, nodes in sorted(groups.items()):
            values = sorted({case["counts"][meta[i]["state"]] for i in nodes})
            static.append(dict(observation=observation, nodes=nodes, values=values,
                adequate=len(values) == 1,
                states=sorted({meta[i]["state"] for i in nodes}),
                prefixes=[prefixes[i] for i in nodes]))
        knowledge = report["packet"]["knowledge"]
        history_classes, decisions = [], []
        if knowledge:
            histories = _prefixes(knowledge["roots"], knowledge["edges"])
            winning = set(report["packet"]["certificate"]["winning"])
            for i, node in enumerate(knowledge["nodes"]):
                values = sorted({case["counts"][meta[j]["state"]] for j in node["belief"] if "state" in meta[j]})
                states = sorted({meta[j].get("state") for j in node["belief"] if "state" in meta[j]})
                phases = sorted({meta[j]["phase"] for j in node["belief"]})
                row = dict(node=i, belief=node["belief"], own_action=node["action"], states=states,
                           counts=values, phases=phases, owner=knowledge["owners"][i],
                           history=histories[i], adequate=len(values) <= 1)
                history_classes.append(row)
                if node["action"] is None and phases == ["world"] and knowledge["owners"][i] == 0:
                    legal = sorted(set.intersection(*[
                        {action for action, _ in arena["nodes"][j]["edges"]} for j in node["belief"]]))
                    winning_actions = sorted(action for action, target in knowledge["edges"][i] if target in winning)
                    decisions.append(dict(**row, legal_actions=legal, winning_actions=winning_actions))
        cases.append(dict(amount=case["amount"], state_classes=static, knowledge_classes=history_classes,
                          recovery_decisions=decisions, empty_reachability=not prefixes,
                          state_view_adequate=all(row["adequate"] for row in static)))
    return r.Record.of(dict(observer=s["adapter"]["question"]["observer"], cases=cases,
        rule="equal views imply equal answers; decision adequacy uses observation and own-action histories",
        stale_on="observer or snapshot change", source_snapshot=source_snapshot))


def effect_permissions(adapter):
    a = adapter.wire(); permissions = []
    if "retry" in a["question"]["allowed_actions"]:
        for case in a["cases"]:
            entry = case["payment"]
            permissions.append(dict(operation="recovery-send", destination=entry["destination"],
                channel=entry["channel"], payload_domain=[entry["payload"]], delivery_id="reuse original",
                commit="original selected commit", principal="controller"))
    return sorted(permissions, key=r.encode)


def effects_evidence(before, candidate_adapter):
    """An original-ID receipt cannot answer a changed instruction/effect question."""
    old = before.wire(); prior = r.Record.of(old['adapter'])
    if prior.sha256 != candidate_adapter.sha256:
        return r.unknown('invalid or stale evidence', 'detectors.effects', bindings=old['answer']['bindings'],
                         scope=old['answer']['scope'], detail='effect identity changed; separate review and fresh correspondence required')
    return r.Record.of(old['answer'])


def regenerate_obligations(source, binding, q, *, resource_policy=None):
    """Regenerate from trusted source, never an incoming dependency list."""
    regenerated = recovery.produce(source, binding, q, resource_policy=resource_policy)
    validation = recovery.validate(source, binding, q, regenerated)
    r.require(validation.wire()["accepted"], "detectors.invalidation", "source correspondence open")
    return recovery.obligations(regenerated)


def invalidation(before, after, submitted_obligations):
    old, new = before.wire(), after.wire()
    a = new["adapter"]
    policy = game.ResourcePolicy.parse(a['resource_policy']) if a['schema'] == recovery.SCHEMA_2 else None
    expected = regenerate_obligations(a["source"], a["binding"], r.Record.of(a["question"]), resource_policy=policy)
    if r.encode(submitted_obligations) != r.encode(expected):
        return r.unknown("missing obligation", "detectors.invalidation", bindings=new["answer"]["bindings"],
                          scope=new["answer"]["scope"], detail=dict(expected=expected, submitted=submitted_obligations))
    changed = [key for key in r.BINDINGS if old["answer"]["bindings"][key] != new["answer"]["bindings"][key]]
    dependency_change = old["obligations"] != expected
    return r.Record.of(dict(status="recheck required" if changed or dependency_change else "unchanged",
        changed_bindings=changed, changed_or_new_dependencies=dependency_change,
        invalidated=[row["name"] for row in expected] if changed or dependency_change else [],
        retained_before=before.sha256, retained_after=after.sha256,
        method="conservative full refund-question recheck; no incremental proof reuse"))


def correspondence(before, after, old_reasked):
    """The old formula/domain/observer/premises stay fixed on the candidate behavior."""
    old, new, asked = before.wire(), after.wire(), old_reasked.wire()
    old_q, new_q, asked_q = [x["adapter"]["question"] for x in (old, new, asked)]
    retained = ("formula", "observer", "shell", "receiver", "completion", "bound", "theory")
    same_inputs = lambda a: [row["input"] for row in a["adapter"]["table"]]
    eligible_inputs = lambda a: [case['source_tuple']['input'] for case in a['adapter']['cases']]
    good = (all(old_q[key] == asked_q[key] for key in retained) and
            r.encode(old.get('request')) == r.encode(asked.get('request')) and
            asked_q["allowed_actions"] == new_q["allowed_actions"] and
            asked["adapter"]["source"] == new["adapter"]["source"] and
            same_inputs(old) == same_inputs(new) == same_inputs(asked) and
            r.encode(eligible_inputs(old)) == r.encode(eligible_inputs(new)) == r.encode(eligible_inputs(asked)))
    return dict(available=good, retained_fields=list(retained) + ["source domain"] +
                (['request'] if old.get('request') is not None or asked.get('request') is not None else []),
                input_pairs=[dict(old=row, candidate=row) for row in same_inputs(old)] if good else [],
                reason=None if good else "old question correspondence unresolved")


def outcome_summary(answer):
    """A result projection; full results remain in the retained change snapshots."""
    return {key: answer[key] for key in ('result', 'attempt_status', 'reason')}


def receiver_correspondence(after, contrast):
    """Exactly the candidate question under the other receiver premise.

    A perfect-observation result remains a separate question. It cannot answer
    the registered contrast for a partial-observation candidate.
    """
    candidate, other = after.wire()['adapter'], contrast.wire()['adapter']
    q = candidate['question']
    wanted = recovery.question(receiver='N' if q['receiver']=='D' else 'D',
        actions=q['allowed_actions'], observation=q['observer'], completion=q['completion']).wire()
    return (r.encode(other['question']) == r.encode(wanted) and
            r.encode(after.wire().get('request')) == r.encode(contrast.wire().get('request')) and
            other['source'] == candidate['source'] and other['binding'] == candidate['binding'] and
            r.encode(other['coverage']['source_domain']) == r.encode(candidate['coverage']['source_domain']) and
            r.encode([row['input'] for row in other['table']]) ==
            r.encode([row['input'] for row in candidate['table']]))


def contrast_summary(answer):
    return dict(**outcome_summary(answer), question=answer['scope']['question'],
                critical_assumptions=answer['scope']['assumptions'])


def comparison_obligations(before, after, receiver_contrast):
    """The registered stop-to-retry review requires both receiver branches."""
    old, new = before.wire()['adapter']['question'], after.wire()['adapter']['question']
    retry_review = (old['allowed_actions'] == ['stop'] and
                    new['allowed_actions'] == ['retry', 'stop'] and new['completion'])
    if retry_review and receiver_contrast is None:
        return [dict(name='comparison.receiver_contrast', status='open',
                     detail='registered retry review requires matching opposing-receiver evidence')]
    return []


def consequences(before, after, old_reasked, receiver_contrast=None):
    old, new = before.wire(), after.wire()
    old_a, new_a = old["adapter"], new["adapter"]
    old_q, new_q = old_a["question"], new_a["question"]
    classes, changes = [], {}
    mapping = correspondence(before, after, old_reasked)
    reasked_answer=old_reasked.wire()['answer']
    if not mapping['available']:
        pending_bindings={**new['answer']['bindings'],
            **{key:old['answer']['bindings'][key] for key in ('claim','domains','observers','semantics')}}
        for key,value in (('arena',None),('certificates',None),('reductions',mapping)):
            pending_bindings[key]=dict(schema='zal/result-binding/1',sha256=r.digest(value))
        reasked_answer=r.unknown('unresolved dependency','comparison.correspondence',bindings=pending_bindings,
            scope={key:value for key,value in old['answer']['scope'].items() if key!='answer'},
            detail=dict(reason=mapping['reason'],candidate_snapshot=after.sha256)).wire()
    if old_q["formula"] != new_q["formula"]:
        classes.append("weakened goal")
        changes["weakened goal"] = dict(old=old_q["formula"], new=new_q["formula"],
                old_reasked=reasked_answer, correspondence=mapping)
    if old_q["shell"] != new_q["shell"]:
        classes.append("stronger assumptions")
        changes["stronger assumptions"] = dict(old=old_q["shell"], new=new_q["shell"],
            implication="unclassified assumption change; review required; old recheck retains old premises")
    if old_q["observer"] != new_q["observer"]:
        classes += ["observer", "stronger assumptions"]
        changes["observer"] = dict(old=old_q["observer"], new=new_q["observer"])
    if old_q["allowed_actions"] != new_q["allowed_actions"]:
        classes.append("permissions")
        changes["permissions"] = dict(old=old_q["allowed_actions"], new=new_q["allowed_actions"])
    old_effects = effect_permissions(r.Record.of(old_a)); new_effects = effect_permissions(r.Record.of(new_a))
    old_plan = json.loads(old_a["provenance"]["zal-effect-plan.json"])
    new_plan = json.loads(new_a["provenance"]["zal-effect-plan.json"])
    business_unchanged = ([row["emitted"] for row in old_a["table"]] == [row["emitted"] for row in new_a["table"]])
    effect_changed = (old_plan != new_plan or old_effects != new_effects or
                      [case["identity"] for case in old_a["cases"]] != [case["identity"] for case in new_a["cases"]])
    if effect_changed:
        classes.append("effects")
    added = [effect for effect in new_effects if effect not in old_effects]
    changes["effects"] = dict(business_outbox="unchanged" if business_unchanged else "changed",
        allowed_actions=dict(old=old_q["allowed_actions"], new=new_q["allowed_actions"]),
        old_permissions=old_effects, new_permissions=new_effects, newly_permitted_effects=added,
        old_ordered_plan=old_plan, new_ordered_plan=new_plan,
        required_receiver_contract=new_q["shell"],
        premise_already_present=old_q["shell"]["receiver"] == new_q["shell"]["receiver"],
        receiver_contrast=receiver_contrast.wire()["answer"] if receiver_contrast else None,
        new_send_after_unknown=bool(added))
    for name in ("checkers", "python_dependencies", "interpreter"):
        if old["answer"]["bindings"][name] != new["answer"]["bindings"][name]:
            classes.append("checker")
    if (old_q["bound"] != new_q["bound"] or old_q["theory"] != new_q["theory"] or
        r.encode(old_a.get('resource_policy')) != r.encode(new_a.get('resource_policy')) or
        r.encode([c['source_tuple']['input'] for c in old_a['cases']]) !=
        r.encode([c['source_tuple']['input'] for c in new_a['cases']])):
        classes.append("configuration")
    invalidated = invalidation(before, after, new["obligations"])
    if invalidated.wire().get("status") != "unchanged":
        classes.append("invalid evidence")
    return r.Record.of(dict(schema="zal/review-consequences/1", classes=sorted(set(classes)), changes=changes,
        open_obligations=comparison_obligations(before, after, receiver_contrast) +
            ([] if mapping['available'] else [dict(name='comparison.correspondence', status='open',
                                                  detail=mapping['reason'])]),
        old_claim=dict(formula=old_q["formula"], result=outcome_summary(old["answer"]),
                       observer=old_q["observer"], assumptions=old_q["shell"]),
        old_reasked=reasked_answer, correspondence=mapping,
        new_claim=new["answer"], invalidation=invalidated.wire(), effects=added,
        before_sha256=before.sha256, after_sha256=after.sha256))


def review_change(before, after, old_reasked, receiver_contrast=None):
    change = consequences(before, after, old_reasked, receiver_contrast)
    return r.Record.of(dict(schema="zal/review-change/1", before=before.wire(), after=after.wire(),
        old_reasked=old_reasked.wire(), receiver_contrast=receiver_contrast.wire() if receiver_contrast else None,
        consequences=change.wire(), audit=dict(previous_snapshot=before.sha256, candidate_snapshot=after.sha256,
            retained="complete source, claims, results, bindings and receipts remain in both snapshots")))


def checked_change(change, displayed=None):
    """Consume one exact comparison for both display and admission.

    Submitted summaries and audit identities are caches. Every retained snapshot
    is consumed first; only a regenerated, exactly matching change is projected.
    """
    subject = None

    def invalid(detail):
        bound = r.bind({key: None for key in r.BINDINGS})
        scope = dict(description='unestablished comparison subject', assumptions=[])
        try:
            if subject is not None:
                adapter = r.Record.of(subject['adapter'])
                bound, scope = recovery.bindings(adapter, []), recovery.scope(adapter)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
            pass  # No established source subject; retain explicit unbound identities.
        scope = {**scope, 'saved_change': dict(sha256=change.sha256, bytes=len(change.raw))}
        return None, r.unknown('invalid or stale evidence', 'results.binding',
            bindings=bound, scope=scope, detail=detail)

    try:
        c = change.wire()
        candidates = ([displayed.wire()] if displayed is not None else
                      [c.get('after'), c.get('before')] if type(c) is dict else [])
        subject = next((s for s in candidates if type(s) is dict and type(s.get('adapter')) is dict), None)
        if displayed is not None and r.Record.of(c['after']) != displayed:
            return invalid('change candidate differs from displayed snapshot')
        records = [r.Record.of(c[key]) for key in ('before', 'after', 'old_reasked')]
        contrast = r.Record.of(c['receiver_contrast']) if c['receiver_contrast'] is not None else None
        for record in records + ([contrast] if contrast is not None else []):
            consumed, failure = checked_snapshot(record)
            if failure is not None:
                if failure.wire()['attempt_status'] == 'budget':
                    return None, failure
                return invalid('comparison snapshot integrity failed')
        if contrast is not None and not receiver_correspondence(records[1], contrast):
            return invalid('receiver contrast changes a question field other than the receiver premise')
        expected = review_change(*records, contrast)
        if expected != change:
            return invalid('comparison differs from checked regeneration')
        comparison = expected.wire()['consequences']
        return comparison, None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as error:
        return invalid('invalid comparison: '+str(error))


def summary_text(value, prefix=''):
    """Readable field-level text. Lists retain every item; nothing is truncated."""
    lines = []
    for key, item in value.items():
        label = prefix + key.replace('_', ' ')
        if isinstance(item, dict):
            lines.append(summary_text(item, label + ': '))
        elif isinstance(item, list):
            lines.append(label + ':')
            for row in item:
                lines.append('  ' + (summary_text(row).replace('\n', '; ') if isinstance(row, dict)
                                     else str(row)))
        else:
            lines.append(label + ': ' + ('none' if item is None else str(item)))
    return '\n'.join(lines)


def cards(snapshot_record, *, expanded, change=None, generated_explanation=None):
    """Synthesize text and JSON projections. Generated explanation has no authority."""
    r.require(type(expanded) in (tuple, list) and len(expanded) == len(CARDS) and
              all(type(flag) is bool for flag in expanded), "cards.layout", "one Boolean per card required")
    s, failure = checked_snapshot(snapshot_record)
    comparison = None
    if failure is None and change is not None:
        comparison, failure = checked_change(change, snapshot_record)
    if failure is not None:
        # Do not parse or render the unbound context, even on the safety-only route.
        value = failure.wire()
        summary = dict(result=value['result'], attempt_status=value['attempt_status'],
                       reason=value['reason'], freshness=value['freshness'],
                       critical_assumptions=value['scope']['assumptions'],
                       open_obligations=value['obligations'])
        if value['attempt_status'] == 'budget':
            summary['budget'] = value['budget']
        return r.Record.of(dict(schema='zal/review-cards/1', semantic_input=None,
            obligations=value['obligations'], result=value,
            cards=[dict(name=name, expanded=flag, summary=summary, details=None)
                   for name, flag in zip(CARDS, expanded)],
            text=r.json_text(summary, sort_keys=True, indent=2),
            cross_links=dict(source_snapshot=snapshot_record.sha256, change=change.sha256 if change else None), execution_authority='none'))
    a = s['adapter']; answer = s['answer']
    previous = change.wire()['before']['answer'] if comparison else None
    context = ladder.Context.from_data(s["context"])
    examples = []
    if a["question"]["completion"] and s["validation"] is not None and s["validation"]["accepted"]:
        examples = [recovery.check_policy(r.Record.of(a), r.Record.of(s["validation"]), action)
                    for action in a["question"]["allowed_actions"]]
    ladder_view = ladder.refund_display(context, examples)
    worlds = _adequacy(s, snapshot_record.sha256).wire()
    q = a['question']
    changes = comparison['changes'] if comparison else {}
    effects = changes.get('effects', {})
    summaries = [dict(wording=('No admitted route for the displayed request.' if answer['result']=='unsupported'
                              else ladder_view['rungs']['question']), result=answer['result'],
                    vacuous=answer['result'] == 'holds-vacuously',
                    scenario=dict(description=answer['scope']['description'], bound=q['bound'],
                        eligible_amounts=[case['amount'] for case in a['cases']], observer=q['observer'],
                        allowed_actions=q['allowed_actions']),
                    request=s.get('request'),
                    critical_assumptions=answer['scope']['assumptions'],
                    old_claim=comparison['old_claim'] if comparison else None,
                    old_reasked=outcome_summary(comparison['old_reasked']) if comparison else None,
                    new_outcome=outcome_summary(answer),
                    open_obligations=answer['obligations'] if answer['result']=='unknown' else [],
                    comparison_obligations=comparison['open_obligations'] if comparison else []),
                 dict(knowledge=[dict(amount=c['amount'], decisions=[
                        {key:d[key] for key in ('states','counts','legal_actions','winning_actions')}
                        for d in c['recovery_decisions']]) for c in worlds['cases']],
                      unknown=('the uncertain reply does not reveal whether the instruction applied'
                               if q['observer'] == 'partial' else 'the perfect observer reveals the physical outcome'),
                      status=worlds.get('status', 'checked knowledge classes')),
                 dict(destinations=[case['identity'] for case in a['cases']],
                      allowed_actions=q['allowed_actions'], receiver=q['shell'],
                      recovery_effects=effect_permissions(r.Record.of(a)),
                      consequences=dict(classes=comparison['classes'],
                        business_outbox=effects['business_outbox'], allowed_actions=effects['allowed_actions'],
                        newly_permitted_effects=effects['newly_permitted_effects'],
                        new_send_after_unknown=effects['new_send_after_unknown'],
                        required_receiver_contract=effects['required_receiver_contract'],
                        receiver_contrast=contrast_summary(effects['receiver_contrast']) if effects['receiver_contrast'] else None,
                        stronger_assumptions=changes.get('stronger assumptions'), observer=changes.get('observer')) if comparison else None),
                 dict(strength=answer['scope']['evidence_scope'], freshness=answer['freshness'],
                      attempt_status=answer['attempt_status'], reason=answer['reason'],
                      budget=answer['budget'],
                      open_obligations=[dict(name=row['name'], status=row.get('status'))
                                        for row in answer['obligations']] if answer['result'] == 'unknown' else [],
                      comparison_obligations=comparison['open_obligations'] if comparison else [],
                      previous=dict(scope=dict(description=previous['scope']['description'],
                            question=previous['scope']['question'],assumptions=previous['scope']['assumptions']),
                          attempt_status=previous['attempt_status'],reason=previous['reason'],budget=previous['budget'],
                          open_obligations=[dict(name=o['name'],status=o.get('status')) for o in previous['obligations']]
                            if previous['result']=='unknown' else []) if previous else None,
                      realization=answer['realization'], human_agreement=answer['human_agreement'], execution_authority='none')]
    details = [dict(ladder=ladder_view, question=q, old_new_comparison=comparison), worlds,
               dict(plan=a['provenance'], tuples=a['table'], effects=effect_permissions(r.Record.of(a)), comparison=comparison),
               dict(result=answer, bindings=answer['bindings'], obligations=s['obligations'], validation=s['validation'],
                    certificates=[child['report'] for child in s['children']],
                    receipts=[dict(bytes=child['legacy_receipt'], sha256=child['legacy_sha256']) for child in s['children']],
                    replay='trusted registry: refund-observation-recovery/1; saved commands are never executed')]
    projections = [dict(name=name, expanded=flag, summary=summary, details=detail if flag else None,
                        details_ref=dict(source_snapshot=snapshot_record.sha256, card=name, sha256=r.digest(detail),
                                         change=change.sha256 if change else None))
                   for name, flag, summary, detail in zip(CARDS, expanded, summaries, details)]
    text = '\n\n'.join(card['name'].capitalize() + '\n' + summary_text(card['summary']) +
            ('\n' + r.json_text(card['details'], sort_keys=True, indent=2) if card['expanded'] else '') for card in projections)
    return r.Record.of(dict(schema="zal/review-cards/1", semantic_input=s["context"],
        obligations=s["obligations"], result=answer, cards=projections, text=text,
        cross_links=dict(source_snapshot=snapshot_record.sha256, adapter=r.digest(a),
                         change=change.sha256 if change else None), execution_authority="none"))


@dataclass(frozen=True)
class Host:
    """Trusted host input. Constructing or naming a principal does not authenticate it."""
    principal: str
    base_revision: str
    now: float
    previous_clock: float
    revoked: frozenset

    def __post_init__(self):
        r.require(type(self.revoked) is frozenset, "admission.revoked", "immutable revocation snapshot required")


def grant(*, principal, base_revision, classes, effects, issued_at, lifetime, revocation_id,
          covered_changes=()):
    r.require(r.number(lifetime) and lifetime > 0 and r.number(issued_at, minimum=None),
              "admission.lifetime_or_clock", "finite positive caller-set lifetime and valid issuance clock required")
    r.require(bool(principal) and bool(base_revision) and bool(revocation_id), "admission.grant", "grant identity required")
    return r.Record.of(dict(schema="zal/review-grant/1", principal=principal, base_revision=base_revision,
        classes=sorted(set(classes)), effects=list(effects), issued_at=issued_at, lifetime=lifetime,
        revocation_id=revocation_id, covered_changes=list(covered_changes), execution_authority="none"))


def approval_binding(change, active_grant, principal):
    return dict(change_sha256=change.sha256, grant_sha256=active_grant.sha256, principal=principal,
                base_meaning=r.digest(change.wire()["before"]["context"]),
                candidate_meaning=r.digest(change.wire()["after"]["context"]))


def host_review(change, active_grant, host, *, response, review_id):
    """Called by a trusted host after an actual response; fixtures label their origin."""
    r.require(type(host) is Host and response in ("approved", "rejected") and bool(review_id),
              "admission.required_review", "explicit host-bound review response required")
    return r.Record.of(dict(schema="zal/review-approval/1", binding=approval_binding(change, active_grant, host.principal),
                           response=response, review_id=review_id, recorded_at=host.now))


def saved_admission(record, kind):
    """Consume the complete saved schema before any indexing or membership.

    Shape is separate from the live grant, clock and exact approval predicates.
    A saved approval is checked even when a grant also covers the change.
    """
    obligation = 'admission.' + kind
    try:
        value = record.wire()
    except (ValueError, TypeError, AttributeError, RecursionError) as error:
        raise r.Refusal(obligation, 'cannot decode saved ' + kind + ': ' + str(error)) from error
    fields = (set(('schema', 'principal', 'base_revision', 'classes', 'effects',
                   'issued_at', 'lifetime', 'revocation_id', 'covered_changes', 'execution_authority'))
              if kind == 'grant' else set(('schema', 'binding', 'response', 'review_id', 'recorded_at')))
    r.require(type(value) is dict and set(value) == fields and
              value['schema'] == 'zal/review-' + kind + '/1', obligation, 'invalid saved ' + kind + ' schema or fields')
    text = lambda item: type(item) is str and bool(item)
    digest = lambda item: (type(item) is str and len(item) == len(r.digest(b'')) and
                           all(c in '0123456789abcdef' for c in item))
    if kind == 'grant':
        r.require(all(text(value[key]) for key in ('principal', 'base_revision', 'revocation_id')) and
                  value['execution_authority'] == 'none', obligation, 'invalid grant identity or authority')
        r.require(type(value['classes']) is list and all(type(c) is str and c in CHANGE_CLASSES for c in value['classes']),
                  obligation, 'grant classes must be registered strings in a list')
        r.require(type(value['covered_changes']) is list and all(digest(d) for d in value['covered_changes']),
                  obligation, 'grant coverage must be a list of exact SHA-256 digests')
        effects = value['effects']
        effect_fields = {'operation', 'destination', 'channel', 'payload_domain', 'delivery_id', 'commit', 'principal'}
        r.require(type(effects) is list, obligation, 'grant effects must be a list')
        for effect in effects:
            r.require(type(effect) is dict and set(effect) == effect_fields and
                      all(text(effect[key]) for key in effect_fields - {'payload_domain'}) and
                      effect['operation'] == 'recovery-send' and effect['delivery_id'] == 'reuse original' and
                      effect['commit'] == 'original selected commit' and effect['principal'] == 'controller' and
                      type(effect['payload_domain']) is list and all(type(payload) is dict and
                          all(text(k) and type(v) is int for k, v in payload.items())
                          for payload in effect['payload_domain']), obligation, 'invalid typed recovery effect')
        r.require(r.number(value['issued_at'], minimum=None) and r.number(value['lifetime']) and value['lifetime'] > 0,
                  'admission.lifetime_or_clock', 'invalid saved issuance clock or lifetime')
    else:
        r.require(text(value['review_id']) and value['response'] in ('approved', 'rejected') and
                  r.number(value['recorded_at'], minimum=None), obligation, 'invalid saved review response or clock')
        binding = value['binding']
        r.require(type(binding) is dict and set(binding) ==
                  {'change_sha256', 'grant_sha256', 'principal', 'base_meaning', 'candidate_meaning'} and
                  all(text(v) for v in binding.values()), 'admission.approval_binding', 'invalid saved approval binding')
    return value


def stage(change, active_grant, approval, host, *, required_review=True):
    """Validate saved schemas, replay evidence, then check every live predicate."""
    def refuse(condition, detail):
        return r.Record.of(dict(status="refused", obligation="admission." + condition,
                               detail=detail, execution_authority="none"))
    if active_grant is None:
        return refuse("missing_grant", "a grant is required")
    r.require(type(host) is Host, "admission.principal", "host context required")
    try:
        g = saved_admission(active_grant, 'grant')
        a = saved_admission(approval, 'approval') if approval is not None else None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as error:
        condition = error.obligation.removeprefix('admission.') if isinstance(error, r.Refusal) else 'grant'
        return refuse(condition, 'invalid saved admission record: ' + str(error))
    if (type(host.principal) is not str or type(host.base_revision) is not str or
        any(type(identity) is not str or not identity for identity in host.revoked) or type(required_review) is not bool):
        return refuse('grant', 'invalid host revocation or review context')
    if g["principal"] != host.principal:
        return refuse("principal", "host principal differs from grant")
    consequence, failure = checked_change(change)
    if failure is not None:
        return refuse("evidence", failure.wire()['obligations'][0]['detail'])
    if consequence['open_obligations']:
        return refuse('evidence', consequence['open_obligations'])
    c = change.wire()
    if not consequence['correspondence']['available']:
        return refuse('evidence', 'old question correspondence unresolved')
    for key in ('before', 'after', 'old_reasked', 'receiver_contrast'):
        # checked_change already regenerated these exact immutable records.
        # Inspect the verified answers, without repeating the same checker calls.
        if c[key] is not None and (c[key]['validation'] is None or
            c[key]['answer']['result'] not in ('holds','refuted','holds-vacuously')):
            return refuse('evidence', 'comparison evidence is not current and complete: '+key)
    if g["base_revision"] != host.base_revision or host.base_revision != r.digest(c["before"]["context"]):
        return refuse("base", "current base differs from grant or reviewed change")
    clocks = (host.now, host.previous_clock, g["issued_at"], g["lifetime"])
    if (any(not r.number(t, minimum=None) for t in clocks) or
        g["lifetime"] <= 0 or not r.number(g["issued_at"] + g["lifetime"], minimum=None) or
        host.now < host.previous_clock or host.now < g["issued_at"]):
        return refuse("lifetime_or_clock", "invalid lifetime, future issuance, or clock rollback")
    if host.now >= g["issued_at"] + g["lifetime"]:
        return refuse("expired", "grant lifetime ended")
    if g["revocation_id"] in host.revoked:
        return refuse("revoked", "grant has been revoked")
    if not set(consequence["classes"]) <= CHANGE_CLASSES or not set(consequence["classes"]) <= set(g["classes"]):
        return refuse("change_subset", "detected change class is not covered")
    if not {r.encode(e) for e in consequence["effects"]} <= {r.encode(e) for e in g["effects"]}:
        return refuse("effect_subset", "new recovery effect is not covered")
    covered = change.sha256 in g["covered_changes"]
    if required_review and approval is None:
        return refuse("required_review", "required response remains unanswered")
    if approval is not None:
        if a["binding"] != approval_binding(change, active_grant, host.principal):
            return refuse("approval_binding", "approval does not bind this exact change, evidence and grant")
        if not g['issued_at'] <= a['recorded_at'] <= host.now:
            return refuse('approval', 'review clock is outside the live grant interval')
        if a["response"] != "approved":
            return refuse("required_review", "review did not approve")
    elif not covered:
        return refuse("required_review", "neither exact approval nor explicit grant coverage")
    return r.Record.of(dict(status="staged", obligation="admission.stage", change_sha256=change.sha256,
                            grant_sha256=active_grant.sha256, execution_authority="none",
                            atomic_dispatch="requires later runtime enforcer"))


def review_batch(pending, *, decisions_per_review):
    r.require(type(decisions_per_review) is int and decisions_per_review > 0,
              "admission.review_batch", "positive caller-set decision count required")
    return r.Record.of(dict(visible=list(pending[:decisions_per_review]), pending=list(pending[decisions_per_review:]),
                           approval="none; overflow remains pending"))


def submit_generated(state, proposal, *, operation="candidate"):
    """The only model-input path. It cannot call trusted-host admission functions."""
    if operation in ("adoption", "result", "approval", "grant"):
        return r.Record.of(dict(status="refused", obligation="ai." + operation, state=state.wire()))
    r.require(operation == "candidate", "ai.pending", "unknown operation")
    allowed = {"formula", "assumptions", "explanation", "wording", "interpretations"}
    forbidden = set(proposal) - allowed
    if forbidden:
        target = next((name for name in ("adoption", "result", "approval", "grant") if name in forbidden), "adoption")
        return r.Record.of(dict(status="refused", obligation="ai." + target, state=state.wire()))
    choices = proposal.get("interpretations", [])
    known = {entry['typed'] for entry in ladder.REGISTRY['refund_readings']}
    if len(set(choices)) > 1 or proposal.get("formula") not in known:
        return r.Record.of(dict(status="unresolved", obligation="ai.ambiguity", candidate=proposal,
                               selected_interpretation=None, state=state.wire()))
    # Candidate formalizations remain inert even when they happen to parse.
    return r.Record.of(dict(status="pending", obligation="ai.pending", candidate=proposal, state=state.wire(),
                           authority="none", review="trusted host review or explicit valid grant required"))
