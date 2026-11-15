"""Owned immutable interpreter tables for finite profile-1/2 machine tools.

Preparation reads source bytes; table construction and reachability spend the
caller's explicit meter. No proposed outcome or successor enters these tables.
"""
from collections import deque
from dataclasses import dataclass
import itertools
import json
import math
from pathlib import Path

import behavior
import behavior2
from finite_evidence import read_bytes,sha
from zal_notation.core import canonical,need


@dataclass(frozen=True)
class Source:
    path: str
    raw: bytes
    model: object

    @property
    def version(self):return sha(self.raw)

    def problem(self,semantics):
        return {'id':self.model.name,'version_sha256':self.version,
                'statement':{'kind':'zal-model','path':self.path,'sha256':self.version},
                'domains':{},'assumptions':[],'semantics_version':semantics}


def read_source(path,syntax='symbolic'):
    path=Path(path)
    raw=read_bytes(path,behavior.MAX_SOURCE)
    model=behavior2.parse_any(raw.decode('ascii'),syntax)
    need(getattr(model,'profile',behavior.PROFILE) in {behavior.PROFILE,behavior2.PROFILE},'machine tools support ZAL profiles 1 and 2 only')
    return Source(str(path.absolute()),raw,model)


def unchanged(source):
    need(read_bytes(source.path,behavior.MAX_SOURCE)==source.raw,'machine source changed during checking: '+source.path)


@dataclass(frozen=True)
class Step:
    successor: int
    outcome: str

    @property
    def accepted(self):return json.loads(self.outcome)['class']=='Accept'


@dataclass(frozen=True)
class Table:
    configurations: tuple[str,...]
    letters: tuple[str,...]
    rows: tuple[tuple[Step,...],...]
    initial: int


def configuration(value):
    need(type(value) is dict and set(value) in ({'state'},{'state','variables'}),'configuration needs state and optional variables')
    need(type(value['state']) is str and type(value.get('variables',{})) is dict,'invalid configuration fields')
    return canonical({'state':value['state'],'variables':value.get('variables',{})})


def table(source,work):
    model=source.model
    variables=getattr(model,'variables',())
    contexts=list(model.contexts()) if isinstance(model,behavior2.Machine) else [dict(zip(model.facts,v)) for v in itertools.product((False,True),repeat=len(model.facts))]
    count=len(model.states)*math.prod(v.high-v.low+1 for v in variables)
    need(count<=behavior2.MAX_CONFIGURATIONS,'machine exceeds finite configuration profile')
    need(count*len(model.events)*len(contexts)<=behavior2.MAX_TUPLES,'machine exceeds finite step-tuple profile')
    configs=list(model.configurations()) if isinstance(model,behavior2.Machine) else [(s,{}) for s in model.states]
    configurations=tuple(configuration({'state':s,'variables':v}) for s,v in configs)
    need(len(configurations)==count and len(set(configurations))==count,'configuration enumeration count mismatch')
    indices={c:i for i,c in enumerate(configurations)}
    letters=tuple(canonical({'event':e,'context':c}) for e in model.events for c in contexts)
    rows=[]
    for state,values in configs:
        row=[]
        for text in letters:
            work.charge()
            letter=json.loads(text)
            result=(model.decide(state,dict(values),letter['event'],letter['context']) if isinstance(model,behavior2.Machine)
                    else model.decide(state,letter['event'],letter['context']))
            outcome={k:v for k,v in result.items() if k!='rule'}
            successor=configuration({'state':result['state'],'variables':result.get('variables',{})})
            need(successor in indices,'interpreter successor outside declared domain')
            row.append(Step(indices[successor],canonical(outcome)))
        rows.append(tuple(row))
    initial=configuration({'state':model.initial,'variables':model.initial_values() if variables else {}})
    unchanged(source)
    return Table(configurations,letters,tuple(rows),indices[initial])


def reachable(table,work):
    order=[table.initial];parents={table.initial:None};queue=deque(order)
    while queue:
        here=queue.popleft()
        for letter,step in enumerate(table.rows[here]):
            work.charge()
            if step.accepted and step.successor not in parents:
                parents[step.successor]=(here,letter)
                order.append(step.successor);queue.append(step.successor)
    return tuple(order),parents


def trace(table,parents,here):
    letters=[]
    while parents[here] is not None:
        here,letter=parents[here];letters.append(json.loads(table.letters[letter]))
    return list(reversed(letters))
