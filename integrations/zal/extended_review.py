"""Cooperative local review for finite machines, statements and evidence cards.

Document values own immutable source strings and parser outputs. A Session is a
stateful preparation handle, never a decision or publication capability. Human
review binds source, rendering and evidence; MCP only reads or proposes.
"""
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import shlex

import behavior2 as B
import typed2
from behavior import Refusal, MAX_SOURCE
from finite_evidence import read_bytes, sha
from zal_notation.core import canonical, digest, keys, loads, need
from workflow import checker_identity
from loop_workspace import MAX_EVENTS

SCHEMA = 'zal/shared-workspace/2'
REPLAY = 'zal/review-evidence/1'
REVIEW_KINDS = frozenset({'machine','typed-machine','ladder','ontology','shift','value','replayed-evidence','unverified-evidence'})
# Ontology review and rendering share the existing notation host. Bind that
# host, not just the review wrapper and the machine-profile interpreter.
_FILES = (Path(__file__), Path(__file__).with_name('json_numbers.py'),
          Path(__file__).with_name('finite_resources.py'),
          Path(__file__).with_name('loop_workspace.py'),
          Path(__file__).resolve().parents[2] / 'tools/trace_game/resource_policy.py',
          *sorted((Path(__file__).parent / 'zal_notation').glob('*.py')))
_LOADED = {str(p.relative_to(Path(__file__).resolve().parents[2])): sha(read_bytes(p)) for p in _FILES}


def identity():
    need({str(p.relative_to(Path(__file__).resolve().parents[2])): sha(read_bytes(p)) for p in _FILES} == _LOADED,
         'review implementation changed; restart')
    return digest({'review': _LOADED, 'checker': checker_identity()})


def extended(source):
    first = next((line.strip() for line in source.splitlines() if line.strip() and not line.lstrip().startswith('#')), '')
    return first not in {'zal 1;', 'ZAL version 1.'}


@dataclass(frozen=True)
class Document:
    kind: str
    source: str
    base: str
    budget_work: int | None
    machine: object = None

    @classmethod
    def parse(cls, source, syntax='symbolic', *, base='.', budget_work=None):
        try: return cls._parse(source,syntax,base=base,budget_work=budget_work)
        except (KeyError,TypeError,AttributeError,RecursionError) as error:
            raise Refusal('review document admission: ' + str(error)) from error
        except ValueError as error:
            # The ladder context schema now names the shape errors the walk used to raise as TypeError.
            if type(error).__name__ == 'ShapeRefusal': raise Refusal('review document admission: ' + str(error)) from error
            raise

    @classmethod
    def _parse(cls, source, syntax='symbolic', *, base='.', budget_work=None):
        need(type(source) is str and len(source.encode('utf-8')) <= MAX_SOURCE, 'review source exceeds the finite source allowance')
        need(budget_work is None or type(budget_work) is int and budget_work >= 0, 'review needs a nonnegative caller budget-work')
        base = str(Path(base).resolve())
        if source.lstrip().startswith('{'):
            data = loads(source)
            schema = data.get('schema')
            if schema == 'zal.ontology/1':
                from zal_notation.ontology import validate_ontology
                validate_ontology(data); kind = 'ontology'
            elif schema in {'zal/shift-card/1', 'zal/shift-value/1', REPLAY}:
                need(budget_work is not None, 'shift review requires --budget-work')
                kind = {'zal/shift-card/1':'shift', 'zal/shift-value/1':'value', REPLAY:'replayed-evidence'}[schema]
            elif schema in {'zal/evidence-card/1', 'zal/shift-check-result/1', 'zal/shift-value-result/1'}:
                evidence = data if schema == 'zal/evidence-card/1' else data.get('evidence_card')
                need(type(evidence) is dict and evidence.get('schema') == 'zal/evidence-card/1', 'review evidence-card required')
                kind = 'unverified-evidence'
            elif 'theory' in data:
                import ladder as L
                context = L.Context.from_data(data); L.parse(data['formula'], 'typed', context)
                kind = 'ladder'
            else: raise Refusal('Unsupported review document schema: ' + str(schema))
            return cls(kind, canonical(data), base, budget_work)
        first = next((line.strip() for line in source.splitlines() if line.strip() and not line.lstrip().startswith('#')), '')
        english = first.startswith('ZAL ')
        import model_work
        with model_work.using(budget_work=budget_work):
            if first in {'zal typed 1;', 'ZAL typed version 1.'}:
                model = typed2.parse(source, 'english' if english else syntax); kind = 'typed-machine'
            elif first in {'zal 2;', 'zal 3;', 'ZAL version 2.', 'ZAL version 3.'}:
                model = B.parse(source, 'english' if english else syntax); kind = 'machine'
            else: raise Refusal('Unsupported review profile: ' + first)
        return cls(kind, model.render(), base, budget_work, model)

    @property
    def revision(self):
        return digest({'kind': self.kind, 'source': self.source, 'base': self.base, 'budget_work': self.budget_work})

    def data(self):
        return {'kind': self.kind, 'source': self.source, 'base': self.base, 'budget_work': self.budget_work,
                'revision': self.revision, 'symbolic': self.render(), 'english': self.render(True)}

    def render(self, english=False):
        if self.machine is not None: return self.machine.render(english)
        data = loads(self.source)
        if self.kind == 'ladder' and english:
            import ladder as L
            context = L.Context.from_data(data)
            return L.ladder_text(L.parse(data['formula'], 'typed', context), context)
        if self.kind == 'ontology' and english:
            from zal_notation.ontology_cnl import render_ontology_cnl
            return render_ontology_cnl(data)
        return json.dumps(data, indent=2, ensure_ascii=True) + '\n'


def inspect(document, prior=None):
    try: return _inspect(document,prior)
    except (KeyError,TypeError,AttributeError,RecursionError) as error:
        raise Refusal('review check admission: ' + str(error)) from error


def _inspect(document, prior=None):
    """Recheck validity; retained timing samples are never relabeled certified."""
    identity()
    kind = document.kind
    card = None
    if kind in {'machine', 'typed-machine'}:
        import model_work
        module = B if kind == 'machine' else typed2
        try:
            with model_work.using(budget_work=document.budget_work):
                detail = module.check(document.machine, checker_identity())
        except model_work.Exhausted as error:
            detail = error.report()
        status = 'unfinished' if detail['status'] == 'UNKNOWN' else detail['status']
        scope = 'cooperative agreement to the displayed finite machine and its stated checks'
    elif kind == 'ladder':
        detail = {'status':'syntax-checked', 'truth':'not-checked', 'authority':'none'}
        status = 'pass-with-scope'; scope = 'agreement to the statement meaning; no truth claim'
    elif kind == 'ontology':
        from zal_notation.ontology_tools import classify
        from zal_notation.ontology import MAX_FACTS, MAX_WORK
        detail = classify(loads(document.source), max_facts=MAX_FACTS,
                          max_work=MAX_WORK if document.budget_work is None else document.budget_work)
        answer = detail['result']['status']
        status = 'pass-with-scope' if answer == 'classified' else 'counterexample' if answer == 'inconsistent' else 'unfinished'
        scope = 'agreement to the ontology; consistency is conditional on its finite rule profile'
    elif kind in {'shift', 'value', 'replayed-evidence'}:
        import shift_check
        import shift_value
        request = loads(document.source)
        if kind == 'replayed-evidence':
            keys(request, {'schema','request','evidence_card'}, where='review evidence replay')
            need(request['request'].get('schema') == shift_check.PROFILE, 'review evidence replay currently requires a shift request')
            # First mode, named: review must not follow the judge's 2.8 default (repair).
            detail = shift_check.verdict.whole(canonical(request['request']).encode(), document.base,
                                               dict(budget_work=document.budget_work,witness_mode='first'))
            offered = request['evidence_card']; fresh = deepcopy(detail['evidence_card'])
            # A caller may preserve an explicitly unresolved optimum, never promote it.
            if offered.get('result',{}).get('optimality') == 'unresolved': fresh['result']['optimality'] = 'unresolved'
            need(canonical(offered) == canonical(fresh), 'review evidence does not match fresh shift checking')
            detail['evidence_card'] = fresh
        elif kind == 'shift':
            detail = shift_check.verdict.whole(document.source.encode(), document.base,
                                               dict(budget_work=document.budget_work,witness_mode='first'))   # named, as above
        elif prior is not None and request['metric']['kind'] == 'estimated':
            checked = deepcopy(request); checked['metric'] = {'kind':'certified','aggregate':'expected'}
            fresh = shift_value.check(checked, base=document.base, budget_work=document.budget_work)
            need(prior['checker'] == identity() and prior['revision'] == document.revision, 'stale measurement source/checker binding')
            old = prior['detail']
            need(old['status'] == 'Found' and fresh['status'] == 'Found' and
                 fresh['evidence_card']['evidence']['measurement']['certified_counts'] == old['evidence_card']['evidence']['measurement']['certified_counts'],
                 'measured snapshot semantic/count replay failed')
            detail = deepcopy(old)
        else:
            detail = shift_value.check(request, base=document.base, budget_work=document.budget_work)
        card = detail['evidence_card']
        status = {'Found':'pass-with-scope','Refuted':'counterexample','Unknown':'unfinished'}[detail['status']]
        scope = 'agreement to the exact checked card; estimated timing is a retained sample, never a certified bound'
    else:
        detail = loads(document.source)
        card = detail if detail['schema'] == 'zal/evidence-card/1' else detail['evidence_card']
        status = 'unverified'
        scope = 'proposed evidence for reading only; a source request is required before acceptance'
    return {'schema':'zal/review-check/1', 'revision':document.revision, 'checker':identity(), 'status':status,
            'card':deepcopy(card), 'detail':deepcopy(detail), 'scope':scope, 'authority':'none'}


def binding(document, evidence):
    return {'revision':document.revision, 'rendering_sha256':sha(document.render(True).encode('utf-8')),
            'card_sha256':digest(evidence['card']) if evidence['card'] is not None else digest(evidence),
            'checker':evidence['checker']}


def diff(a, b):
    if a.kind == b.kind == 'machine': return B.semantic_diff(a.machine, b.machine)
    if a.kind == b.kind == 'typed-machine':
        return {'comparison':'typed-source-change', 'before':a.source, 'after':b.source,
                'scope':'typed declarations and encoding may change; no semantic equivalence claim'}
    return {'comparison':'document-change', 'before':a.source, 'after':b.source,
            'scope':'exact statement change; no unstated equivalence claim'}


class Session:
    extended = True
    workspace_schema = SCHEMA

    def __init__(self, document, evidence=None):
        self.model = document
        self.evidence = inspect(document) if evidence is None else deepcopy(evidence)
        need(self.evidence['revision'] == document.revision, 'review evidence revision mismatch')
        self.proposal = None; self.events = []; self.agreement = 'seed-example'; self.realization = 'not-run'; self.selected = 'document'

    def objects(self): return {'document'}

    def record(self, act, actor, data):
        need(len(self.events) < MAX_EVENTS, 'review event allowance exhausted; preserve this workspace and begin another')
        self.events.append({'sequence':len(self.events), 'act':act, 'actor':actor, 'revision':self.model.revision, 'data':deepcopy(data)})
        return deepcopy(self.events[-1])

    def agent_act(self, request):
        keys(request, {'act','base_revision','object_ids','message','syntax','surface'}, where='review proposal')
        need(request['act'] == 'propose', 'model acts cannot answer or accept; only propose is admitted')
        need(request['base_revision'] == self.model.revision, 'Stale review revision')
        need(type(request['object_ids']) is list and all(x in self.objects() for x in request['object_ids']), 'unknown review object')
        need(type(request['message']) is str and request['syntax'] in {'symbolic','english'}, 'review message and syntax required')
        candidate = Document.parse(request['surface'], request['syntax'], base=self.model.base, budget_work=self.model.budget_work)
        need(candidate.revision != self.model.revision, 'Candidate is the current revision')
        evidence = inspect(candidate)
        self.proposal = {'base_revision':self.model.revision, 'revision':candidate.revision, 'model':candidate,
                         'evidence':evidence, 'binding':binding(candidate,evidence), 'message':request['message'],
                         'diff':diff(self.model,candidate), 'agreement':'pending-human'}
        return self.record('propose','agent', {k:v for k,v in request.items() if k != 'surface'})

    def propose_human(self, surface, syntax, revision):
        self.agent_act({'act':'propose','base_revision':revision,'object_ids':['document'],'message':'Proposed for terminal review.',
                        'syntax':syntax,'surface':surface})
        self.events[-1]['actor'] = 'human'

    def display_digest(self):
        candidate = self.proposal
        return digest(binding(candidate['model'],candidate['evidence']) if candidate else binding(self.model,self.evidence))

    def accept_human(self, base, revision, displayed_digest=None):
        p = self.proposal
        need(p is not None and base == self.model.revision == p['base_revision'] and revision == p['revision'], 'Stale review acceptance')
        need(displayed_digest == self.display_digest(), 'Displayed rendering or card changed; review again')
        fresh = inspect(p['model'], p['evidence'])
        need(fresh == p['evidence'] and binding(p['model'],fresh) == p['binding'], 'Current review checks are stale')
        need(fresh['status'] == 'pass-with-scope', 'Current checks failed or are unverified; acceptance is blocked')
        self.record('agree','human', {**p['binding'], 'scope':fresh['scope'], 'card':fresh['card']})
        self.model = p['model']; self.evidence = fresh; self.proposal = None; self.agreement = 'human-accepted'

    def accept_current_human(self, revision, displayed_digest=None):
        need(self.proposal is None and revision == self.model.revision, 'Stale current review')
        need(displayed_digest == self.display_digest(), 'Displayed rendering or card changed; review again')
        fresh = inspect(self.model,self.evidence)
        need(fresh == self.evidence and fresh['status'] == 'pass-with-scope', 'Current checks failed, stale or unverified; acceptance is blocked')
        self.record('agree','human', {**binding(self.model,fresh), 'scope':fresh['scope'], 'card':fresh['card']})
        self.agreement = 'human-accepted'

    def reject_human(self, base, revision):
        need(self.proposal is not None and base == self.model.revision and revision == self.proposal['revision'], 'Stale review rejection')
        self.record('reject-proposal','human', {'revision':revision}); self.proposal = None

    def view(self):
        proposal = None if self.proposal is None else {**self.proposal,'model':self.proposal['model'].data()}
        return deepcopy({'model':self.model.data(), 'evidence':self.evidence, 'proposal':proposal, 'events':self.events,
            'agreement':self.agreement, 'realization':self.realization, 'selected':self.selected,
            # ReviewClient's existing token slot now binds rendering AND evidence.
            'examples_digest':self.display_digest(),
            'freshness':{'checks':{'status':'current' if self.evidence['checker'] == identity() else 'stale'}}})

    @classmethod
    def restore(cls, data):
        def document(value):
            result = Document.parse(value['source'], base=value['base'], budget_work=value['budget_work'])
            need(result.data() == value, 'review document revision/rendering mismatch'); return result
        model = document(data['model']); session = cls(model,data['evidence'])
        need(data['agreement'] in {'seed-example','human-accepted'} and data['realization'] == 'not-run', 'review status mismatch')
        events = data['events']
        need(type(events) is list and len(events) <= MAX_EVENTS and all(e['sequence'] == n and e['actor'] in {'human','agent'} for n,e in enumerate(events)), 'review event history malformed')
        session.events = deepcopy(events); session.agreement = data['agreement']
        if data['proposal'] is not None:
            p = deepcopy(data['proposal']); p['model'] = document(p['model'])
            need(p['base_revision'] == model.revision and p['revision'] == p['model'].revision and p['binding'] == binding(p['model'],p['evidence']), 'review proposal binding mismatch')
            session.proposal = p
        view = session.view()
        saved_current = {'checks': {'status': 'current'}}
        if view['freshness']['checks']['status'] == 'stale' and data['freshness'] == saved_current:
            # A checker upgrade makes a saved current check stale at read time.
            view['freshness'] = saved_current
        need(view == data, 'review workspace snapshot mismatch')
        return session

    def review(self, candidate=False):
        p = self.proposal if candidate else None
        doc,evidence = (p['model'],p['evidence']) if p else (self.model,self.evidence)
        return {'kind':'extended-review', 'revision':doc.revision, 'agreement':p['agreement'] if p else self.agreement,
                'realization':self.realization, 'document_kind':doc.kind, 'english':doc.render(True), 'symbolic':doc.render(),
                'binding':binding(doc,evidence), 'evidence':deepcopy(evidence), 'diff':deepcopy(p['diff']) if p else None,
                'story':{'scope':'exact checker report and witnesses; no invented trace', 'report':deepcopy(evidence['detail'])},
                'freshness':self.view()['freshness']}

    def command(self,line):
        words = shlex.split(line)
        if not words: return None
        name,args = words[0],words[1:]
        if name == 'show' and not args: return self.review()
        if name in {'candidate','review'} and not args: return self.review(True) if self.proposal else {'status':'no candidate'}
        if name == 'check' and not args: return inspect(self.model,self.evidence)
        if name == 'story' and args in ([],['candidate']): return self.review(args == ['candidate'])
        if name == 'diff' and not args: return self.review(True)
        if name == 'translate' and args in (['english'],['symbolic']): return self.review()
        if name == 'propose' and 1 <= len(args) <= 2:
            source = read_bytes(args[0],MAX_SOURCE).decode('utf-8')
            self.propose_human(source,args[1] if len(args)>1 else 'symbolic',self.model.revision)
            return self.review(True)
        if name == 'accept' and len(args) == 3:
            self.accept_human(*args); return {'agreement':self.agreement,'revision':self.model.revision,'realization':self.realization}
        if name == 'reject' and len(args) == 2:
            self.reject_human(*args); return {'status':'proposal rejected'}
        if name == 'cancel' and not args:
            if self.proposal: self.reject_human(self.model.revision,self.proposal['revision'])
            return {'status':'proposal cancelled'}
        raise Refusal('Unsupported command for this review kind; use show, propose, candidate, check, story, diff, accept or reject')

    def mcp(self,name,args):
        if name == 'zal_check': return inspect(self.model,self.evidence)
        if name == 'zal_compare':
            candidate = Document.parse(args['surface'],args['syntax'],base=self.model.base,budget_work=self.model.budget_work)
            return diff(self.model,candidate)
        if name == 'zal_propose':
            self.agent_act({'act':'propose',**args}); return self.view()
        if name == 'zal_narrate': return self.review(bool(self.proposal))
        raise Refusal('Unsupported MCP operation for this review kind; model acceptance is unavailable')


def human_text(result):
    evidence = result['evidence']; lines = [f"Review {result['document_kind']} at {result['revision']}",
        'Agreement: ' + result['agreement'], '', result['english'].rstrip(), '',
        'Check: ' + evidence['status'], 'Scope: ' + evidence['scope']]
    if evidence['card'] is not None:
        card = evidence['card']; lines += ['Validity: ' + card['result']['validity'], 'Optimality: ' + card['result']['optimality'],
            'Cost evidence: ' + card['cost']['kind'] + (' (empirical sample)' if card['cost']['kind'] == 'estimated' else ''),
            json.dumps(card,indent=2)]
    if result.get('diff') is not None: lines += ['Change:',json.dumps(result['diff'],indent=2)]
    lines += ['Checker report / story:',json.dumps(result['story']['report'],indent=2),
              'Review binding: ' + canonical(result['binding']), 'Cooperative local review; no execution or publication authority.']
    return '\n'.join(lines)
