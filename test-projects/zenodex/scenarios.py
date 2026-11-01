#!/usr/bin/env python3
"""Generate concrete-key scenarios from the existing immutable Spot reference.

The evidence shell folds all non-actor users into the reference's second user.
Only the exact actor and recipient receive user effects. No decision authority.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'core-apps/zenodex-spot/tools'))
from spot_reference import Command, Pool, World, step
from build_contracts import REASONS


def key(n): return f'{n:064x}'


class Scenario:
    def __init__(self,name):
        self.name=name;self.accounts={};self.pool=None;self.protocol=[0,0];self.funded=[0,0];self.steps=[];self.trace=[]
    def append(self,actor,recipient,cmd,*,fund=False):
        before=tuple(sorted(self.accounts.items()))
        a=list(self.accounts.get(actor,(0,0,0)));r=list(self.accounts.get(recipient,(0,0,0)))
        reason=None
        if fund:
            a[0]+=cmd.a;a[1]+=cmd.b;self.funded[0]+=cmd.a;self.funded[1]+=cmd.b;self.accounts[actor]=tuple(a)
        else:
            others=[v for k,v in self.accounts.items() if k!=actor]
            other=tuple(sum(v[i] for v in others) for i in range(3))
            p=self.pool
            world=World(p,(0 if p is None else p.r0,0 if p is None else p.r1,*self.protocol,a[0],a[1],other[0],other[1]),(a[2],other[2],0 if p is None else 1000))
            command=Command(cmd.action,cmd.direction,cmd.a,cmd.b,cmd.limit0,cmd.limit1,cmd.sqrt,0,0 if actor==recipient else 1)
            decision=step(world,command);reason=decision.reason
            assert world==World(p,world.balances,world.shares), 'immutable reference input changed'
            if reason is None:
                self.pool=decision.post.pool;self.protocol=list(decision.post.balances[2:4])
                users={actor:a}
                if actor!=recipient:users[recipient]=r
                for e in decision.effects:
                    if e.channel==302:
                        if e.source==0:users[actor][2]+=e.amount
                    else:
                        asset=e.channel-300
                        if e.source==0:users[actor][asset]-=e.amount
                        elif e.source==1:users[recipient][asset]-=e.amount
                        if e.destination==0:users[actor][asset]+=e.amount
                        elif e.destination==1:users[recipient][asset]+=e.amount
                self.accounts.update({k:tuple(v) for k,v in users.items() if k in self.accounts or any(v)})
            else:assert before==tuple(sorted(self.accounts.items())), 'reject changed owned fixture state'
        p=self.pool;total=[sum(v[i] for v in self.accounts.values()) for i in range(3)]
        scalars={110:0 if p is None else p.r0,111:0 if p is None else p.r1,112:0 if p is None else p.supply,113:int(p is not None),114:0,
                 1801:total[0],1802:total[1],1803:total[2],1804:0 if p is None else 1000,1805:self.protocol[0],1806:self.protocol[1],1807:self.funded[0],1808:self.funded[1]}
        assert total[0]+scalars[110]+self.protocol[0]==self.funded[0], 'token X conservation'
        assert total[1]+scalars[111]+self.protocol[1]==self.funded[1], 'token Y conservation'
        assert total[2]+scalars[1804]==scalars[112], 'provider share conservation'
        entries=[]
        for k in sorted({actor,recipient}):
            v=self.accounts.get(k);entries.append({'map':1800,'key':key(k),'record':None if v is None else {str(1500+i):v[i] for i in range(3)}})
        expect={'class':'Accept' if reason is None else 'Reject','scalars':{str(k):v for k,v in scalars.items()},'entries':entries}
        if reason is not None:expect['reason']=REASONS[reason]
        self.steps.append({'command':{str(120+i):v for i,v in enumerate([5 if fund else cmd.action,cmd.direction,cmd.a,cmd.b,cmd.limit0,cmd.limit1,cmd.sqrt])}|{'140':key(actor),'141':key(recipient)},'context':{'134':1,'135':int(fund)},'expect':expect})
        self.trace.append({'actor':actor,'recipient':recipient,'command':asdict(cmd),'fund':fund,'reason':reason,'scalars':scalars})
        return reason
    def packet(self): return {'name':self.name,'steps':self.steps}


def build(out,providers=64):
    s=Scenario('many providers and exact owner rounding')
    for i in range(1,providers+1):s.append(i,i,Command(5,a=100000,b=100000),fund=True)
    assert s.append(1,1,Command(0,a=10000,b=10000,sqrt=10000)) is None
    for i in range(2,providers+1):assert s.append(i,i,Command(3,a=100,b=100)) is None
    # Explicit protocol-fee split, reverse direction, exact-output, and aliases.
    for i in range(1,17):
        assert s.append(i,providers+1-i,Command(1,direction=i%2,a=10000)) is None
    assert s.append(1,1,Command(2,a=1,limit0=1000)) is None
    for i in range(2,providers+1):assert s.append(i,i,Command(4,a=100)) is None
    d=Scenario('active one-share provider cannot withdraw after a swap')
    d.append(1,1,Command(5,a=2000,b=2000),fund=True)
    assert d.append(1,1,Command(0,a=1001,b=1001,sqrt=1001)) is None
    assert d.append(1,1,Command(1,a=3)) is None
    assert d.append(1,1,Command(4,a=1))=='ZERO_PAYOUT'
    n=Scenario('rejections preserve account balances and shares')
    n.append(1,1,Command(5,a=2000,b=2000),fund=True)
    n.append(2,2,Command(5,a=100,b=100),fund=True)
    n.append(1,1,Command(0,a=1001,b=1001,sqrt=1001))
    assert n.append(2,2,Command(4,a=1))=='INSUFFICIENT_LP'
    assert n.append(2,1,Command(1,a=1000))=='INSUFFICIENT_BALANCE'
    assert n.append(1,1,Command(1,a=1))=='ZERO_NET'
    assert n.append(1,1,Command(3,a=1,b=1,limit0=2))=='SLIPPAGE'
    packets=[s.packet(),d.packet(),n.packet()]
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps({'schema':'zeno-fcis/collection-scenarios/1','scenarios':packets},indent=2)+'\n')
    out.with_suffix('.reference.json').write_text(json.dumps({'providers':providers,'sequences':{s.name:s.trace,d.name:d.trace,n.name:n.trace},'scope':'finite concrete keys, source Spot reference; fixture funding is synthetic'},indent=2)+'\n')
    print(json.dumps({'scenarios':len(packets),'steps':sum(len(x['steps']) for x in packets),'providers':providers,'input_bytes':out.stat().st_size}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();build(a.out)
