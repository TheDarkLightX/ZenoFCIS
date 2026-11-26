"""Profile-2 scalar parameter templates; no unlisted-instance verdicts.

A template is immutable syntax, not a finite state machine. Every concrete instance is
admitted anew by the ordinary parser, including all its resource limits.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

import behavior2 as B
import model_work
from behavior import Refusal, canonical, source_lines
from finite_resources import parser_policy

PROFILE='zal/finite-fsm-template/2'
# A distinct constant namespace avoids confusing an unbound parameter with an
# observation, state, rule label or mutable variable in the concrete grammar.
PARAM=r'[A-Z][A-Za-z0-9_]{0,31}'


def need(test,message):
    if not test:raise Refusal('template: '+message)


def rename(text,mapping):
    return re.sub(r'\b[A-Za-z_][A-Za-z_0-9]*\b',lambda m:str(mapping.get(m[0],m[0])),text)


@dataclass(frozen=True)
class Template:
    parameters:tuple
    statements:tuple
    aliases:tuple
    profile:str=PROFILE

    def __post_init__(self):
        def owned(value):
            return (value is None or type(value) in (str,int) or isinstance(value,(B.Expr,B.Update))
                    or type(value) is tuple and all(owned(v) for v in value))
        need(self.profile==PROFILE and all(owned(v) and type(v) is tuple for v in
             (self.parameters,self.statements,self.aliases)), 'template data must be owned immutable tuples')

    def data(self):
        def owned(x):
            if isinstance(x,(B.Expr,B.Update)):return x.data()
            return [owned(v) for v in x] if isinstance(x,tuple) else x
        return {'profile':self.profile,'parameters':owned(self.parameters),
                'statements':owned(self.statements),'aliases':owned(self.aliases)}

    @property
    def revision(self):return hashlib.sha256(canonical(self.data()).encode('ascii')).hexdigest()

    def render(self,english=False):
        unalias=dict(self.aliases)
        def value(x):return rename(x.render(english),unalias) if isinstance(x,(B.Expr,B.Update)) else str(x)
        lines=['ZAL version 2.' if english else 'zal 2;']
        lines += [f'Parameter {n} is an integer at least {lo}.' if english else f'param {n} in {lo}..;' for n,lo in self.parameters]
        for kind,args in self.statements:
            if kind=='header':continue
            a=tuple(value(x) for x in args)
            if kind in {'name','states','events','facts','initial','default','frame'}:
                symbolic={'name':'finite state machine {};','states':'states {};','events':'events {};','facts':'context {};',
                          'initial':'initial {};','default':'default reject {} unchanged;',
                          'frame':'step atomic; frame control_and_variables;'}
                prose={'name':'The finite state machine is {}.','states':'The states are {}.','events':'The events are {}.',
                       'facts':'The context observations are {}.','initial':'Initially the state is {}.',
                       'default':'Otherwise reject because {} and keep the state unchanged.',
                       'frame':'Each step is atomic. Only the control state and the declared variables may change.'}
                lines.append((prose if english else symbolic)[kind].format(*a))
            elif kind=='input':
                lines.append(('The input {} is an integer from {} to {} inclusive.' if english else 'input {} in {}..={};').format(*a))
            elif kind=='var':
                lines.append(('The variable {} is an integer from {} to {} inclusive, initially {}.' if english else 'var {} in {}..={} initially {};').format(*a))
            elif kind=='rule':
                rid,state,event,guard,target,reason,updates=args
                if target:
                    changes=(' and ' if english else ', ').join(value(u) for u in updates)
                    outcome=(f'move to {target}'+(f' with {changes}' if changes else '')) if english else f'accept {target}'+(', '+changes if changes else '')
                else:outcome=f'reject because {reason} and keep the state unchanged' if english else f'reject {reason} unchanged'
                lines.append(f'Rule {rid}: when the state is {state} and the event is {event}, if {value(guard)}, {outcome}.' if english else f'rule {rid}: {state} + {event} [{value(guard)}] -> {outcome};')
            elif kind in {'invariant','require','property','fairness'}:
                name,formula=args
                if kind=='fairness':lines.append(f'Fairness {name}: assume ({B._bare(value(formula))}) happens infinitely often.' if english else f'fairness {name}: infinitely often ({B._bare(value(formula))});')
                else:
                    label={'invariant':'Invariant','require':'Requirement','property':'Property'}[kind]
                    lines.append(f'{label} {name}: {value(formula)}.' if english else f'{kind} {name}: {value(formula)};')
            elif kind=='player':lines.append(f'Player {a[0]} moves in {a[1]}.' if english else f'player {a[0]} moves in {a[1]};')
            elif kind=='unresolved':lines.append(f'Unresolved {a[0]}: {a[1]}.' if english else f'unresolved {a[0]}: {a[1]};')
            elif kind=='symmetry':
                from symmetry2 import render_declaration
                lines.append(render_declaration(args[0],args[1],english))
            else:raise Refusal('template: unsupported statement '+kind)
        return '\n'.join(lines)+'\n'

    def instantiate(self,bindings):
        need(type(bindings) is dict and set(bindings)=={n for n,_ in self.parameters},'give every parameter exactly once')
        for name,low in self.parameters:
            need(type(bindings[name]) is int and low<=bindings[name]<=B.MAX_LITERAL,'binding below lower bound or outside concrete literal profile: '+name)
        # Only complete identifier tokens are substituted. The parameter namespace
        # cannot name any mutable variable, label, state, event or reason.
        text='\n'.join(line for line in self.render().splitlines() if not line.startswith('param '))+'\n'
        return B.parse(rename(text,bindings))


def has_parameters(text):
    return any(line.startswith(('param ','Parameter ')) for _,_,line in source_lines(text))


@model_work.bounded
def parse(text,syntax='symbolic'):
    source_limit = parser_policy(None).source_bytes
    overflow = ('ASCII source exceeds profile byte bound' if source_limit == B.MAX_SOURCE
                else f'ASCII source exceeds {source_limit} source bytes')
    need(type(text) is str and text.isascii() and len(text.encode('ascii'))<=source_limit, overflow)
    need(syntax in {'symbolic','english'},'choose symbolic or english')
    english=syntax=='english';lines=source_lines(text)
    B.check_statement_count(lines)
    pp=rf'Parameter ({PARAM}) is an integer at least ({B.INTEGER})\.' if english else rf'param ({PARAM}) in ({B.INTEGER})\.\.;'
    parameters=[];body=[]
    for _,_,line in lines:
        match=re.fullmatch(pp,line)
        if match:parameters.append((match[1],int(match[2])))
        else:body.append(line)
    need(parameters,'declare at least one parameter')
    need(len({n for n,_ in parameters})==len(parameters),'duplicate parameter')
    need(all(abs(lo)<=B.MAX_LITERAL for _,lo in parameters),'lower bound exceeds concrete literal profile')
    parameters=tuple(sorted(parameters));used=set(re.findall(r'\b[A-Za-z_][A-Za-z_0-9]*\b','\n'.join(body)));aliases={}
    for index,(name,_) in enumerate(parameters):
        alias='template_constant_'+str(index)
        while alias in used:alias+='x'
        need(re.fullmatch(B.NAME,alias) is not None,'no available parameter alias in concrete identifier profile')
        aliases[name]=alias;used.add(alias)
    singles=B.grammar_patterns(english);patterns=B.statement_patterns(english)
    scalar=rf'(?:{B.INTEGER}|{PARAM})'
    for key in ('input','var'):patterns[key]=patterns[key].replace(B.INTEGER,scalar)
    fields={};found={key:[] for key in patterns}
    for line in body:
        for key,pattern in singles.items():
            match=re.fullmatch(pattern,line)
            if match:
                need(key not in fields,'duplicate '+key);fields[key]=match.groups();break
        else:
            for key,pattern in patterns.items():
                match=re.fullmatch(pattern,line)
                if match:found[key].append(match.groups());break
            else:raise Refusal('template: not in profile-2 template grammar: '+line)
    need(set(fields)==set(singles),'missing explicit profile-2 declarations')
    def names(key):return set() if fields[key][0]=='none' else {n.strip() for n in fields[key][0].split(',')}
    decl={'states':names('states'),'events':names('events'),'facts':names('facts'),
          'variables':{x[0] for x in found['var']}|set(aliases.values()),'inputs':{x[0] for x in found['input']}}
    def formula(raw,scope):
        need(not any(re.search(r'\b'+re.escape(n)+r"\s*'",raw) or re.search(r'\b'+re.escape(n)+r' after this event',raw) for n in aliases),'parameters have no next value')
        return B.parse_formula(rename(raw,aliases),decl,scope,english)
    statements=[(key,fields[key]) for key in singles]
    for key in ('input','var'):
        for args in sorted(found[key]):
            for term in args[1:]:need(re.fullmatch(B.INTEGER,term) or term in aliases,'undeclared scalar parameter '+term)
            statements.append((key,args))
    for rid,state,event,guard,outcome in sorted(found['rule']):
        target,reason,updates=B._outcome_parts(rid,rename(outcome,aliases),english,decl,decl['states'])
        need(not any(u.variable in aliases.values() for u in updates),'cannot update a parameter')
        statements.append(('rule',(rid,state,event,formula(guard,'guard'),target,reason,updates)))
    for key,scope in (('invariant','invariant'),('require','step'),('fairness','step'),('property','property')):
        statements += [(key,(name,formula(raw,scope))) for name,raw in sorted(found[key])]
    need(not found['game'],'instantiate game declarations after binding parameters; template game objectives are unsupported')
    statements += [('player',args) for args in sorted(found['player'])]
    statements += [('unresolved',args) for args in sorted(found['unresolved'])]
    from symmetry2 import parse_declarations
    statements += [('symmetry',args) for args in parse_declarations(found['symmetry'],english)]
    template=Template(parameters,tuple(statements),tuple(sorted((v,k) for k,v in aliases.items())))
    # This is an admission check at the declared lower endpoint only. It grants
    # no claim for larger bindings; all instances are parsed again on request.
    template.instantiate(dict(parameters))
    need(all(len(template.render(e).encode('ascii'))<=source_limit for e in (False,True)),
         'canonical template exceeds profile byte bound' if source_limit == B.MAX_SOURCE
         else f'canonical template exceeds {source_limit} source bytes')
    return template


def add_command(sub):
    p=sub.add_parser('instantiate',help='Bind profile-2 template parameters; no unlisted-instance claim')
    p.add_argument('source',type=Path);p.add_argument('--syntax',choices=['symbolic','english'],default='symbolic')
    p.add_argument('--param',action='append',required=True,help='NAME=INTEGER, once for each declared parameter')
    p.add_argument('--out',type=Path,required=True);p.add_argument('--to',choices=['symbolic','english'],default='symbolic')
    model_work.add_argument(p, dest="command_model_budget_work")


def main(options):
    try:
        need(not any(p.is_symlink() for p in (options.source,*options.source.absolute().parents)),'source path contains symbolic link')
        source_limit = parser_policy(None).source_bytes
        with options.source.open('rb') as stream:raw=stream.read(source_limit+1)
        need(len(raw)<=source_limit, 'source exceeds profile byte bound' if source_limit == B.MAX_SOURCE
             else f'ASCII source exceeds {source_limit} source bytes')
        text=raw.decode('ascii')
        template=parse(text,options.syntax);bindings={}
        for raw in options.param:
            match=re.fullmatch(rf'({PARAM})=({B.INTEGER})',raw)
            need(match is not None,'binding reads NAME=INTEGER')
            need(match[1] not in bindings,'duplicate binding');bindings[match[1]]=int(match[2])
        model=template.instantiate(bindings)
        need(not any(p.is_symlink() for p in (options.out,*options.out.absolute().parents)),'output path contains symbolic link')
        with options.out.open('x',encoding='ascii') as stream:stream.write(model.render(options.to=='english'))
        print(json.dumps({'status':'instantiated','template_revision':template.revision,'revision':model.revision,
                          'bindings':bindings,'scope':'any requested verification is finite checked on the declared domain; this binding only',
                          'verification':'not run','authority':'none'}));return 0
    except (ValueError,OSError,KeyError,TypeError) as error:
        import sys
        print(json.dumps({'status':'refused','reason':str(error),'authority':'none'}),file=sys.stderr);return 2
