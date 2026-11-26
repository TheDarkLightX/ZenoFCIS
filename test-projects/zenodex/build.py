#!/usr/bin/env python3
"""Synthesize a keyed-account test contract using the unchanged Spot producer.

Funding is a synthetic fixture port. It supplies no live custody or actor authority.
The profile bounds account balances and their totals to the Spot reserve cap.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'core-apps/zenodex-spot/tools'))
from build_contracts import N, K, pool_contract


def replace(value, bindings):
    if isinstance(value, str):
        for old, new in bindings.items():
            value = re.sub(re.escape(old) + r'\b', new, value)
        return value
    if isinstance(value, dict): return {k: replace(v, bindings) for k, v in value.items()}
    if isinstance(value, list): return [replace(v, bindings) for v in value]
    return value


OPERATORS = ('->', '&&', '||', '==', '!=', '<=', '>=', '+', '-', '*', '<', '>')


def top_level_operators(formula):
    """The operator spellings that occur outside every group of `formula`."""
    depth, found, index = 0, set(), 0
    while index < len(formula):
        char = formula[index]
        if char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
        elif depth == 0:
            spelling = next((op for op in OPERATORS if formula.startswith(op, index)), None)
            if spelling is not None:
                found.add(spelling)
                index += len(spelling) - 1
        index += 1
    return found


def flatten_associative(formula):
    """Write left-folded && and || chains without their nested groups.

    Spot's Expr.binary groups every operation, so a chain of n conjuncts nests
    n groups deep, and the 2.7.0 checked parser refuses a map source nested
    deeper than 32 levels (ZENO-E0207). A group becomes ungrouped only when it
    opens right after another '(', the same operator follows it, and that
    operator is its only top-level one: `((a && b) && c)` -> `(a && b && c)`.
    && and || are associative, so every decision is unchanged.
    """
    while True:
        closing, opened = {}, []
        for index, char in enumerate(formula):
            if char == '(':
                opened.append(index)
            elif char == ')':
                closing[opened.pop()] = index
        for start in sorted(closing):
            end = closing[start]
            if start == 0 or formula[start - 1] != '(':
                continue
            inner = formula[start + 1:end]
            follows = next((op for op in ('&&', '||') if formula.startswith(f' {op} ', end + 1)), None)
            if follows is not None and top_level_operators(inner) == {follows}:
                formula = formula[:start] + inner + formula[end + 1:]
                break
        else:
            return formula


def build(out):
    c = pool_contract()
    c.name = 'keyed-spot-fixture'
    bindings = {'context.102.130': '1', 'context.102.131': '0',
                'context.102.132': '0', 'context.102.133': 'pre.100.163'}
    c.variables = replace(c.variables, bindings)
    c.cases = replace(c.cases, bindings)
    c.laws = [(i,n,s,replace(f,bindings),k) for i,n,s,f,k in c.laws]
    c.fields = [f for f in c.fields if not (f[0] == 'context' and f[1] in range(130,134))]
    c.fields.append(('context',135,'fixture_funding',0,1))
    for num,name in [(1804,'locked_shares'),(1805,'protocol_x'),(1806,'protocol_y'),(1807,'funded_x'),(1808,'funded_y')]:
        c.fields.append(('pre',num,name,0,N));c.genesis[str(num)] = 0
    c.declarations.extend([
        'type 3000 key AccountId;', 'type 3001 data Account;',
        f'type 3002 int AccountAmount in 0..={N};',
        'field 1500 3001 x 3002;', 'field 1501 3001 y 3002;', 'field 1502 3001 shares 3002;',
        'map 1800 100 accounts 3000 3001 capacity 1048576;',
        'summary 1801 100 account_x 3002 sum 1800.1500;',
        'summary 1802 100 account_y 3002 sum 1800.1501;',
        'summary 1803 100 provider_shares 3002 sum 1800.1502;',
        'field 140 101 actor 3000;', 'field 141 101 recipient 3000;',
        'entry 160 actor_account of 1800 at command.101.140;',
        'entry 170 recipient_account of 1800 at command.101.141;'])
    c.genesis.update({str(i):0 for i in (160,161,162,163,170,171,172,173,1801,1802,1803)})
    c.variables.update({
        'self_account': 'command.101.140 == command.101.141',
        'fund': 'command.101.120 == 5', 'create': 'command.101.120 == 0',
        'swap': 'command.101.120 == 1 || command.101.120 == 2',
        'add': 'command.101.120 == 3', 'remove': 'command.101.120 == 4',
        'debit_x': 'choose(create, command.101.122, choose(add, used0, choose(swap && command.101.121 == 0, gross, 0)))',
        'debit_y': 'choose(create, command.101.123, choose(add, used1, choose(swap && command.101.121 == 1, gross, 0)))',
        'credit_x': 'choose(remove, payout0, choose(swap && command.101.121 == 1, paid, 0))',
        'credit_y': 'choose(remove, payout1, choose(swap && command.101.121 == 0, paid, 0))',
        'share_delta': f'choose(create, command.101.126 - {K}, choose(add, mint, choose(remove, 0 - command.101.122, 0)))',
        'actor_x': 'pre.100.161 - debit_x + choose(self_account, credit_x, 0)',
        'actor_y': 'pre.100.162 - debit_y + choose(self_account, credit_y, 0)',
        'actor_shares': 'pre.100.163 + share_delta',
        'recipient_x': 'choose(self_account, actor_x, pre.100.171 + credit_x)',
        'recipient_y': 'choose(self_account, actor_y, pre.100.172 + credit_y)',
        'recipient_shares': 'choose(self_account, actor_shares, pre.100.173)',
        'next_protocol_x': 'pre.100.1805 + choose(swap && command.101.121 == 0, protocol, 0)',
        'next_protocol_y': 'pre.100.1806 + choose(swap && command.101.121 == 1, protocol, 0)',
    })
    def reject(reason, when, rule):
        return {'rule':rule,'when':when,'class':'Reject','reason':reason,'post':{},'outbox':[]}
    # Recipient equality is part of the full Spot shape contract.
    c.cases[0]['when'] = '(' + c.cases[0]['when'] + ') || ((create || add) && !self_account)'
    accepted = c.cases.pop()
    c.cases.extend([
        reject(224,'pre.100.161 < debit_x || pre.100.162 < debit_y','actor supplies both debits before receiving credits'),
        reject(225,f'actor_x > {N} || actor_y > {N} || recipient_x > {N} || recipient_y > {N} || actor_shares > {N}', 'declared account storage bounds'),
    ])
    accepted['post'].update({
        '160':'1', '161':'actor_x','162':'actor_y','163':'actor_shares',
        '170':'choose(self_account, 1, choose(credit_x + credit_y > 0, 1, pre.100.170))',
        '171':'recipient_x','172':'recipient_y','173':'recipient_shares',
        '1801':'pre.100.1801 - debit_x + credit_x',
        '1802':'pre.100.1802 - debit_y + credit_y',
        '1803':'pre.100.1803 + share_delta',
        '1804':f'choose(create, {K}, pre.100.1804)',
        '1805':'next_protocol_x','1806':'next_protocol_y'})
    c.cases.append(accepted)
    funding_post={
        '160':'1','161':'pre.100.161 + command.101.122','162':'pre.100.162 + command.101.123',
        '170':'1','171':'pre.100.171 + command.101.122','172':'pre.100.172 + command.101.123',
        '1801':'pre.100.1801 + command.101.122','1802':'pre.100.1802 + command.101.123',
        '1807':'pre.100.1807 + command.101.122','1808':'pre.100.1808 + command.101.123'}
    c.cases[:0]=[
        reject(200,'fund && (context.102.135 != 1 || context.102.134 != 1 || !self_account || command.101.121 != 0 || command.101.124 != 0 || command.101.125 != 0 || command.101.126 != 0)', 'unbound funding refuses except the explicit synthetic fixture'),
        reject(225,f'fund && (pre.100.1807 + command.101.122 > {N} || pre.100.1808 + command.101.123 > {N} || pre.100.161 + command.101.122 > {N} || pre.100.162 + command.101.123 > {N})','fixture funding respects storage limits'),
        {'rule':'synthetic fixture ingress, never live mint authority','when':'fund','class':'Accept','reason':None,'post':funding_post,'outbox':[]},
    ]
    # Preserve every native arithmetic law for economic commands.
    c.laws=[(i,n,s,f if k=='StateInvariant' else f'command.101.120 != 5 -> ({f})',k) for i,n,s,f,k in c.laws]
    extra=[
        ('all_absent_accounts_are_zero','commit, genesis','forall e in entries 1800 { post.100.e == 1 || (post.100.e.1500 == 0 && post.100.e.1501 == 0 && post.100.e.1502 == 0) }','StateInvariant'),
        ('token_x_conservation','commit, genesis','post.100.1801 + post.100.110 + post.100.1805 == post.100.1807','StateInvariant'),
        ('token_y_conservation','commit, genesis','post.100.1802 + post.100.111 + post.100.1806 == post.100.1808','StateInvariant'),
        ('shares_match_supply','commit, genesis','post.100.1803 + post.100.1804 == post.100.112','StateInvariant'),
        ('locked_shares_stay_locked','commit, genesis',f'(post.100.113 == 0 && post.100.1804 == 0) || (post.100.113 == 1 && post.100.1804 == {K})','StateInvariant'),
        ('funding_is_fixture_only','accept','command.101.120 != 5 || context.102.135 == 1','AuthoritySubjectRecipient'),
        ('no_hidden_token_x_ingress','commit','command.101.120 == 5 || post.100.1807 == pre.100.1807','AssetConservation'),
        ('no_hidden_token_y_ingress','commit','command.101.120 == 5 || post.100.1808 == pre.100.1808','AssetConservation'),
        ('provider_share_delta','accept','command.101.120 == 5 || post.100.163 - pre.100.163 == post.100.1803 - pre.100.1803','MintBurnAuthorization'),
    ]
    for index,(n,s,f,k) in enumerate(extra,600): c.laws.append((index,n,s,f,k))
    # The source Pool has no wallets: its required-accept law must include the
    # new account boundary's independent insufficient-balance/overflow reasons.
    # Retain that acceptance check; do not drop it to permit the new refusals.
    native = {name:replace(value.law,bindings) for name,value in c.expressions.items()}
    account_failures = [
        '(command.101.120 == 0 && (pre.100.161 < command.101.122 || pre.100.162 < command.101.123))',
        f'(command.101.120 == 3 && (pre.100.161 < ({native["used0"]}) || pre.100.162 < ({native["used1"]})))',
        f'((command.101.120 == 1 || command.101.120 == 2) && ((command.101.121 == 0 && pre.100.161 < ({native["gross"]})) || (command.101.121 == 1 && pre.100.162 < ({native["gross"]}))))',
        '((command.101.120 == 0 || command.101.120 == 3) && command.101.140 != command.101.141)',
        f'(command.101.120 == 4 && (pre.100.171 + ({native["payout0"]}) > {N} || pre.100.172 + ({native["payout1"]}) > {N}))',
        f'((command.101.120 == 1 || command.101.120 == 2) && ((command.101.121 == 1 && pre.100.171 + ({native["paid"]}) > {N}) || (command.101.121 == 0 && pre.100.172 + ({native["paid"]}) > {N})))',
    ]
    # The account-failure disjunction makes law 524 the one law nested deeper
    # than the 2.7.0 parser accepts; write its chains flat.
    c.laws=[(i,n,s,flatten_associative('(' + f + ') || (' + ' || '.join(account_failures) + ')') if i==524 else f,k) for i,n,s,f,k in c.laws]
    c.write(out)
    p=out/'project.zeno'
    p.write_text(p.read_text().replace('// Regenerate: python3 core-apps/zenodex-spot/tools/build_contracts.py','// Synthesized test fixture. Regenerate: python3 test-projects/zenodex/build.py --out DIR'))
    files=['core-apps/zenodex-spot/tools/build_contracts.py','test-projects/zenodex/build.py']
    (out/'SOURCES.json').write_text(json.dumps({'schema':'zenodex-buildthrough-sources/1','scope':'synthetic funding, keyed accounts, owner Spot arithmetic; no production authority','sources':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files}},indent=2)+'\n')


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();build(a.out)
