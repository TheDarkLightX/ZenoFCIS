#!/usr/bin/env python3
"""Replay an active-pool withdrawal counterexample, then emit its finite game.

The controller may withdraw its existing share or wait. It need not contribute
new capital or trade. The environment may remain idle. Every turn is granted.
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import os
import subprocess
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'core-apps/zenodex-spot/tools'))
from spot_reference import World, Command, step
from native_check import expected_observation, parse_observation, world_json, state_values, command_values

def probe(world, command, expected, out, label, cli):
    argv=[str(cli), "--no-kb", "contract", "probe", "explain", str(ROOT/"core-apps/zenodex-spot"), "--input", " ".join(map(str,state_values(world)+command_values(command)+(1,))), "--out", str(out/(label+".json"))]
    result=subprocess.run(argv,capture_output=True,text=True,timeout=300)
    record={"argv":argv,"cwd":str(ROOT),"exit_code":result.returncode,"timeout_seconds":300,"environment":{k:os.environ[k] for k in ("ZENO_FCIS_Z3","ZENO_FCIS_CVC5") if k in os.environ},"stdout":result.stdout,"stderr":result.stderr}
    (out/(label+".command.json")).write_text(json.dumps(record,indent=2)+"\n")
    assert result.returncode==0, result.stderr
    packet=json.loads((out/(label+".json")).read_text())
    actual=packet["result"]["authority"]
    assert "example" in actual,actual
    assert parse_observation(actual["example"])==expected_observation(expected),actual
    return packet


def game(directory):
    n=2
    def predecessor(table):
        return f'exists j in table 110 {{ next0[i] == j + 1 && {table}[j] }}'
    lines=['zeno 1;','project 1 share_withdrawal_game;','namespace 2 withdrawal;',
           'type 100 state State;','type 101 command Command;','type 102 context Context;',
           'type 105 int Next in 0..=2;','type 107 int Bit in 0..=1;',
           'const table 110 mover 107 size 2 [0,0];',
           'const table 111 goal 107 size 2 [0,1];',
           'const table 800 next0 105 size 2 [1,2];',
           'field 210 100 unused 107;','variant 150 101 TryWithdrawal none;',
           'variant 180 102 Session none;','reason 200 zero_payout precedence 0;',
           'component 400 game { owns 100; reads pre.100; writes post.100; contexts context.102; budget steps 4096; }',
           'merge [400];',
           f'derived table 700 reach[i] in table 110 rounds {n} {{ when true then goal[i] == 1 || ({predecessor("reach")}); default false; }};']
    for k in range(1,n+1):
        after='true' if k==1 else predecessor('z'+str(k-1))
        lines.append(f'derived table {700+k} z{k}[i] in table 110 rounds {n} {{ when true then ({predecessor("z"+str(k))}) || (goal[i] == 1 && ({after})); default false; }};')
    lines += ['law 500 state_bit on commit, genesis = post.100.210 <= 1;',
              'law 600 reachable_from_dust on commit = reach[0];',
              'law 601 reachable_from_exit on commit = reach[1];',
              'law 610 recurrent_from_dust on commit = z2[0];',
              'law 611 recurrent_from_exit on commit = z2[1];']
    directory.mkdir(parents=True,exist_ok=True);(directory/'project.zeno').write_text('\n'.join(lines)+'\n')
    # Independent set computation over every declared state, not text expansion.
    successors={0:{0},1:{1}};goals={1};states=set(successors)
    cp=lambda x:{i for i in states if successors[i]&x}
    r=set()
    while True:
        new=goals|cp(r)
        if new==r:break
        r=new
    z=states.copy()
    while True:
        y=set()
        while True:
            new=(goals&cp(z))|cp(y)
            if new==y:break
            y=new
        if y==z:break
        z=y
    assert r==z=={1}
    (directory/'REFERENCE.json').write_text(json.dumps({'states':['active dust share','exited absorbing goal'],'successors':{'0':[0],'1':[1]},'reach':sorted(r),'buchi':sorted(z),'scope':'withdraw existing share or wait, no required new capital/trading; idle environment; recurrence means remaining exited, not repeated payouts'},indent=2)+'\n')


def main():
    p=argparse.ArgumentParser();p.add_argument('--cli',required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--game',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    world=World(None,(0,0,0,0,1001,1001,10,10));rows=[]
    for name,cmd in [('create',Command(0,a=1001,b=1001,sqrt=1001)),('other-trader-swap',Command(1,a=3,actor=1,recipient=1)),('provider-withdraw',Command(4,a=1))]:
        result=step(world,cmd)
        probe(world,cmd,result,a.out,name,cli=Path(a.cli))
        rows.append({'name':name,'pre':world_json(world),'command':asdict(cmd),'reason':result.reason,'post':world_json(result.post)})
        world=result.post
    assert world.pool.status==0 and world.shares[0]==1
    assert rows[-1]['reason']=='ZERO_PAYOUT' and rows[-1]['pre']==rows[-1]['post']
    assert (world.pool.r0,world.pool.r1,world.pool.supply)==(1004,1000,1001)
    assert world.balances[4:6]==(0,0)
    rejected=[]
    for name,cmd in [
        ('retry-create',Command(0,a=1001,b=1001,sqrt=1001)),
        ('try-swap-in',Command(1,a=3)),
        ('try-swap-out',Command(2,a=1,limit0=1000)),
        ('try-add',Command(3,a=1004,b=1000)),
        ('try-zero-burn',Command(4,a=0)),
        ('try-one-burn',Command(4,a=1)),
        ('try-two-burn',Command(4,a=2)),
        ('try-unknown-command',Command(5,a=1))]:
        result=step(world,cmd);assert result.reason is not None and result.post==world and result.effects==()
        probe(world,cmd,result,a.out,name,cli=Path(a.cli));rejected.append({'name':name,'command':asdict(cmd),'reason':result.reason})
    (a.out/'COMMAND_CASES.json').write_text(json.dumps({'provider_wallet':[0,0],'cases':rejected,'scope':'native representatives; all-amount command partition follows the separately stated source guard argument, not exhaustive enumeration'},indent=2)+'\n')
    (a.out/'WITNESS.json').write_text(json.dumps({'trace':rows,'share':1,'payout_x':1,'payout_y':0,'reason':219,'paused':False,'provider_wallet':[0,0],'native_replayed':True},indent=2)+'\n')
    game(a.game)
    print('PASS: exact native Spot decisions confirm reachable active-pool ZERO_PAYOUT; no policy changed')

if __name__=='__main__':main()
