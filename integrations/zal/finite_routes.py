"""Read-only CLI/MCP routes to the existing finite relation, lens and library APIs."""
from copy import deepcopy
import json
from pathlib import Path
import model_work

from finite_evidence import card, read_bytes, read_json, sha, write_json
from finite_library import prototype as finite
from zal_notation import lens_library, lenses, reasoning
from zal_notation.core import canonical, digest, keys, need

# The existing lens host binds the whole notation host and finite prototype.
# Add this route and card transport so semantic cards bind their implementation.
_FILES = (Path(__file__), Path(__file__).with_name('finite_evidence.py'))
_LOADED = {p.name: sha(read_bytes(p)) for p in _FILES}


def identity():
    need({p.name: sha(read_bytes(p)) for p in _FILES} == _LOADED and
         lenses._implementation_identity() == lenses.IMPLEMENTATION,
         'finite route checker changed; restart before checking')
    return digest({'routes': _LOADED, 'notation': lenses.IMPLEMENTATION})


POSITIVE = frozenset({'Found', 'checked', 'covers-within-finite-profile', 'observationally-equivalent-finite-machines',
                      'exact-quotient-within-finite-model'})
NEGATIVE = frozenset({'Refuted', 'refuted', 'counterexample', 'distinguishing-trace', 'not-an-exact-quotient',
                      'stronger-assumptions', 'nonimplementable-candidate', 'inconsistent-request', 'vacuous-request'})


def envelope(result, request, scope, *, query=False):
    result = json.loads(json.dumps(result, allow_nan=False))  # normalize the finite library's tuples
    status = result.get('status') if type(result) is dict else None
    answer = 'Found' if status in POSITIVE else 'Refuted' if status in NEGATIVE else 'Unknown'
    evidence = card(problem={'id': 'supplied finite data', 'version_sha256': digest(request),
                             'statement': {'kind': 'finite-data', 'sha256': digest(request)},
                             'domains': result.get('domain', {}) if type(result) is dict else {},
                             'assumptions': [scope], 'semantics_version': {'profile':'zal/finite-routes/1', 'checker_identity':identity()}},
                    candidate=request, answer=answer,
                    unresolved=[] if answer != 'Unknown' else ['no-positive-checker-verdict'],
                    evidence={'membership': {'result_sha256': digest(result)},
                              'witnesses': [result.get('counterexample', result.get('witness'))]
                              if answer == 'Refuted' else []})
    if type(result) is dict and 'evidence_card' in result:
        evidence = deepcopy(result['evidence_card'])
    if query and status not in {'incomplete', 'unsupported', 'unsupported-or-stale'}:
        code = 0
    elif type(result) is bool:
        code = 0 if result else 1
    else:
        code = 0 if status in POSITIVE else 1 if status in NEGATIVE else 2
    return {'result': result, 'evidence_card': evidence, 'exit_code': code, 'authority': 'none'}


def relation(arguments):
    keys(arguments, {'left', 'right', 'relation'},
         {'input_map', 'left_observation', 'right_observation', 'exact', 'require_provenance'}, 'relation request')
    result = reasoning.check_relation(**arguments)
    scope = ('Relation between tool-regenerated one-step tables; no total shift claim.' if arguments.get('require_provenance') else
             'Relation between the supplied tables; the target-answer quantifier is unchecked against any problem statement.')
    return envelope(result, arguments, scope)


def lens(action, arguments):
    fields = {'model_source': {'model_path'}, 'source': {'contract'}, 'discover': {'source'},
              'apply': {'source', 'lens_id', 'parameters', 'budget_work'},
              'check': {'source', 'application', 'budget_work'},
              'verify': {'source', 'application', 'receipt'}, 'restore': {'source', 'application'}}
    need(action in fields, 'unknown lens action')
    keys(arguments, fields[action], {'budget_work'} if action == 'restore' else set(), where='lens request')
    if action == 'model_source':
        result = lenses.make_model_source(arguments['model_path'])
    elif action == 'source':
        result = lenses.make_source(finite.from_data(arguments['contract']))
    else:
        source = arguments['source']
        if type(source) is dict and set(source) == {'library', 'entry_digest'}:
            prefix = (source['library'], source['entry_digest'])
            if action == 'discover': result = lens_library.discover(*prefix)
            elif action == 'apply': result = lens_library.apply(*prefix, arguments['lens_id'], arguments['parameters'], budget=arguments['budget_work'])
            elif action == 'check': result = lens_library.check(*prefix, arguments['application'], arguments['budget_work'])
            elif action == 'verify': result = lens_library.verify_receipt(*prefix, arguments['application'], arguments['receipt'])
            else: result = lens_library.restore(*prefix, arguments['application'], budget=arguments.get('budget_work'))
        else:
            if action == 'discover': result = lenses.discover(source)
            elif action == 'apply': result = lenses.apply(source, arguments['lens_id'], arguments['parameters'], budget=arguments['budget_work'])
            elif action == 'check': result = lenses.check(source, arguments['application'], arguments['budget_work'])
            elif action == 'verify': result = lenses.verify_receipt(source, arguments['application'], arguments['receipt'])
            else: result = lenses.zoom_back(source, arguments['application'], budget=arguments.get('budget_work'))
    if action == 'check' and result.get('status') == 'checked':
        from negative_memory import notify_tool
        notify_tool('lens-checked', {'lens_id': arguments['application'].get('lens_id') or arguments['application']['definition']['id'],
                                   'source_sha256': digest(arguments['source']), 'receipt_sha256': digest(result)})
    return envelope(result, {'action': action, **arguments},
                    'Existing finite lens API scope only; constructing, restoring or reproducing a refuted receipt does not establish a checked lens.',
                    query=action in {'model_source', 'source', 'discover', 'apply', 'restore'})


def library(action, arguments):
    fields = {'fit': {'left', 'right', 'budget_work'}, 'distinguish': {'left', 'right', 'budget_work'},
              'projection': {'left', 'mapping', 'budget_work'}, 'meet': {'left', 'right', 'budget_work'},
              'product': {'left', 'right', 'budget_work'}}
    need(action in fields, 'unknown finite-library action')
    keys(arguments, fields[action], where='finite-library request')
    left = finite.from_data(arguments['left'])
    work = finite.Budget(arguments['budget_work'])
    if action == 'projection':
        result = finite.check_projection(left, arguments['mapping'], work)
    else:
        right = finite.from_data(arguments['right'])
        operation = {'fit': finite.fit, 'distinguish': finite.distinguish, 'meet': finite.meet,
                     'product': finite.independent_product}[action]
        result = operation(left, right, work)
        if isinstance(result, finite.Contract):
            result = result.data()
    return envelope(result, {'action': action, **arguments},
                    'Existing finite-library API scope on the supplied contract data; no source-provenance or total representation-transfer claim.',
                    query=action in {'meet', 'product'})


def dispatch(name, arguments):
    # Every request is bounded inert JSON; no code, adapter or authority field is accepted.
    canonical(arguments)
    definition = next((d for d in tool_definitions() if d['name'] == name), None)
    need(definition is not None, 'unknown finite tool')
    schema = definition['inputSchema']
    keys(arguments, set(schema['required']), set(schema['properties']) - set(schema['required']), 'finite request')
    types = {'object': dict, 'array': list, 'string': str, 'integer': int, 'boolean': bool}
    for key, value in arguments.items():
        spec = schema['properties'][key]
        need(type(value) is types[spec['type']], 'invalid finite request type: ' + key)
        if spec['type'] == 'integer': need(value >= spec['minimum'], 'invalid budget')
    try:
        if name == 'zal_relation_check': return relation(arguments)
        if name.startswith('zal_lens_'): return lens(name.removeprefix('zal_lens_'), arguments)
        if name.startswith('zal_finite_'): return library(name.removeprefix('zal_finite_'), arguments)
        raise ValueError('unknown finite tool')
    except finite.Incomplete as error:
        return envelope({'status': 'incomplete', 'reason': str(error)}, arguments, 'Finite work allowance exhausted.')
    except lenses.Unsupported as error:
        return envelope({'status': 'unsupported', 'reason': str(error)}, arguments, 'No checker for this construction.')


def tool_definitions():
    obj = {'type': 'object'}
    value_list = {'type': 'array'}
    budget = {'type': 'integer', 'minimum': 0}
    definitions = [('zal_relation_check', {'left': obj, 'right': obj, 'relation': {'type': 'string'},
                    'exact': {'type': 'boolean'}, 'require_provenance': {'type': 'boolean'},
                    'input_map': value_list, 'left_observation': value_list, 'right_observation': value_list},
                    ['left', 'right', 'relation'])]
    for action, fields in {
        'model_source': {'model_path': {'type': 'string'}},
        'source': {'contract': obj}, 'discover': {'source': obj},
        'apply': {'source': obj, 'lens_id': {'type': 'string'}, 'parameters': obj, 'budget_work': budget},
        'check': {'source': obj, 'application': obj, 'budget_work': budget},
        'verify': {'source': obj, 'application': obj, 'receipt': obj},
        'restore': {'source': obj, 'application': obj, 'budget_work': budget},
    }.items():
        definitions.append(('zal_lens_' + action, fields, [key for key in fields if action != 'restore' or key != 'budget_work']))
    for action in ('fit', 'distinguish', 'projection', 'meet', 'product'):
        fields = {'left': obj, 'mapping' if action == 'projection' else 'right': obj, 'budget_work': budget}
        definitions.append(('zal_finite_' + action, fields, list(fields)))
    return [{'name': name, 'description': 'Read-only finite tool route with a scoped evidence card; no acceptance or optimality. Authority: none.',
             'inputSchema': {'type': 'object', 'additionalProperties': False, 'properties': deepcopy(properties), 'required': required}}
            for name, properties, required in definitions]


def add_commands(sub):
    relation = sub.add_parser('relation', help='Compare finite relations using the existing checker')
    for field in ('left', 'right'):
        relation.add_argument('--' + field, type=Path, required=True)
    relation.add_argument('--relation', choices=['equivalence', 'refinement', 'abstraction'], required=True)
    relation.add_argument('--exact', action='store_true')
    relation.add_argument('--require-provenance', action='store_true')
    for field in ('input-map', 'left-observation', 'right-observation'):
        relation.add_argument('--' + field, type=Path)
    relation.add_argument('--out', type=Path)
    lenses = sub.add_parser('lens', help='Construct, check, replay and restore existing lenses').add_subparsers(dest='action', required=True)
    for action in ('source', 'discover', 'apply', 'check', 'verify', 'restore'):
        p = lenses.add_parser(action)
        p.add_argument('entry', type=Path)
        p.add_argument('--out', type=Path)
        if action in {'apply', 'check'}:
            p.add_argument('--lens', required=action == 'apply')
            p.add_argument('--parameters', type=Path)
            p.add_argument('--generators', type=Path)
            p.add_argument('--depth', type=int)
            p.add_argument('--claim-depth', type=int)
            p.add_argument('--candidates', type=Path)
        if action in {'apply', 'check'}: p.add_argument('--budget-work', type=int, required=True)
        if action in {'check', 'verify', 'restore'}: p.add_argument('--application', type=Path, required=action != 'check')
        if action == 'restore': p.add_argument('--budget-work', type=int)
        if action == 'verify': p.add_argument('--receipt', type=Path, required=True)
        if action in {'source', 'discover', 'verify'}: model_work.add_argument(p, dest="command_model_budget_work")
    lib = sub.add_parser('finite-library', help='Call the existing finite-library checks and constructions').add_subparsers(dest='action', required=True)
    for action in ('fit', 'distinguish', 'projection', 'meet', 'product'):
        p = lib.add_parser(action)
        p.add_argument('--left', type=Path, required=True)
        p.add_argument('--mapping' if action == 'projection' else '--right', type=Path, required=True)
        p.add_argument('--budget-work', type=int, required=True)
        p.add_argument('--out', type=Path)


def read_value(path):
    # Maps and observation arrays are JSON values; wrap only for the bounded reader.
    from finite_evidence import read_bytes
    from zal_notation.core import loads
    return loads('{"value":' + read_bytes(path).decode('utf-8') + '}')['value']


def model_lens_route(options):
    import machine_lenses as machine
    import finite_program as program
    source=machine.make_source(options.entry)
    action=options.action
    if action=='source':return envelope(source,source,'Pinned ZAL source context; no lens claim.',query=True)
    if action=='discover':return envelope(lenses.discover(source),source,'Registered machine lens candidates only.',query=True)
    if action=='verify':
        result={'status':'checked' if machine.verify(source,read_json(options.application),read_json(options.receipt)) else 'refuted'}
        return envelope(result,{'source':source,'application':read_json(options.application)},'Exact machine receipt replay.')
    need(options.budget_work is not None,'machine lens requires --budget-work')
    if getattr(options,'candidates',None) is not None:
        need(options.application is None and options.lens is None and options.parameters is None
             and options.generators is None and options.depth is None and options.claim_depth is None,
             'candidate scope cannot be combined with a single lens application')
        result=machine.candidates(source,options.candidates,budget_work=options.budget_work)
        return envelope(result,read_json(options.candidates),'Finite checked on the declared domain; listed candidates only.')
    params=read_json(options.parameters) if getattr(options,'parameters',None) else {}
    if getattr(options,'generators',None) is not None:
        document=read_json(options.generators)
        keys(document,{'schema','generators'},where='symmetry generators')
        need(document['schema']=='zal/symmetry-generators/1','unsupported generator schema')
        need('generators' not in params,'duplicate generators parameter');params['generators']=document['generators']
    for field,key in (('depth','depth'),('claim_depth','claim_depth')):
        if getattr(options,field,None) is not None:
            need(key not in params,'duplicate '+key+' parameter');params[key]=getattr(options,field)
    application=read_json(options.application) if getattr(options,'application',None) is not None else None
    work=program.Work(options.budget_work)
    try:
        if application is None:
            need(getattr(options,'lens',None) is not None,'give --lens or --application')
            application=machine.apply(source,options.lens,params,budget_work=options.budget_work,_work=work)
        if action=='apply':result=application
        elif action=='restore':result=machine.restore(source,application,budget_work=options.budget_work,_work=work)
        else:result=machine.check(source,application,budget_work=options.budget_work,_work=work)
    except model_work.Exhausted:
        raise
    except program.BudgetStop as error:
        candidate=application or {'lens_id':options.lens,'parameters':params}
        evidence=card(problem=machine.source_of(source).problem(machine.identity()),candidate=candidate,answer='Unknown',unresolved=[str(error)],
                      evidence={'coverage':{'completed':False,'work':work.used,'budget_work':options.budget_work}})
        result={'status':'incomplete','reason':str(error),'work':work.used,'evidence_card':evidence,'authority':'none'}
    return envelope(result,{'source':source,'application':application,'parameters':params},
                    'Finite checked on the declared domain; candidate construction alone is not a checked lens.',query=action=='apply')


def main(options):
    import sys
    try:
        if options.command == 'relation':
            arguments = {'left': read_json(options.left), 'right': read_json(options.right), 'relation': options.relation,
                         'exact': options.exact, 'require_provenance': options.require_provenance}
            for field in ('input_map', 'left_observation', 'right_observation'):
                if getattr(options, field) is not None: arguments[field] = read_value(getattr(options, field))
            name = 'zal_relation_check'
        elif options.command == 'lens' and options.entry.suffix == '.zal':
            result = model_lens_route(options)
            if options.out: write_json(options.out, result)
            print(canonical(result))
            return result['exit_code']
        elif options.command == 'lens':
            arguments = {'contract' if options.action == 'source' else 'source': read_json(options.entry)}
            if options.action == 'apply':
                arguments.update(lens_id=options.lens, parameters=read_json(options.parameters) if options.parameters else {})
            if options.action in {'apply', 'check'}: arguments['budget_work'] = options.budget_work
            if options.action in {'check', 'verify', 'restore'}:
                need(options.application is not None, 'checking a JSON source requires --application')
                arguments['application'] = read_json(options.application)
            if options.action == 'restore' and options.budget_work is not None: arguments['budget_work'] = options.budget_work
            if options.action == 'verify': arguments['receipt'] = read_json(options.receipt)
            name = 'zal_lens_' + options.action
        else:
            arguments = {'left': read_json(options.left), 'budget_work': options.budget_work}
            field = 'mapping' if options.action == 'projection' else 'right'
            arguments[field] = read_json(getattr(options, field))
            name = 'zal_finite_' + options.action
        result = dispatch(name, arguments)
        if options.out: write_json(options.out, result['result'])
        print(json.dumps(result))
        return result['exit_code']
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2
