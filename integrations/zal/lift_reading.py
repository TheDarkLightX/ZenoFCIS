"""Mechanical ZAL readings by the lane's proposed lift rules (opus-28-zal-readings-1).

This module generates a proposal: a ZAL profile 3 reading of a scalar contract and its tie (a field
correspondence for the native mapped refine-check). It judges nothing. The tools decide: run.py check,
run.py export --refinement-only, and zeno-fcis contract refine-check with the tie's /2 table.

Rules applied (PATTERNS.md of the lane): P0 ordered cases -> disjoint rules; P0r reason names r<ID>_<name>;
P1 first Boolean state field -> control states; E2 else a data state field with at most 8 variants ->
control states; T2 else one control state; P2 a data command field (or data command root) -> events;
P2i/E1/E3 other command and context fields -> inputs (Booleans in the context -> facts, P3); E4 other
Boolean state fields -> 0..1 variables. Laws stay native (refine-check compares behaviour).
A construct outside these rules is refused by name.
"""
import json
import re
from pathlib import Path

import behavior2 as B
from behavior import Refusal
from loop_workspace import fields_of

TOKEN = re.compile(r'\s*(?:(\d+)|([A-Za-z_][A-Za-z_0-9]*(?:\.[0-9]+)*)|(&&|\|\||==|!=|<=|>=|->|[!<>+\-()*,\[\]{}]))')


def tokenize(text):
    pos, out = 0, []
    text = text.strip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise Refusal(f'lift-reading: cannot read expression near {text[pos:pos + 20]!r}')
        out.append(m.group(1) or m.group(2) or m.group(3))
        pos = m.end()
        while pos < len(text) and text[pos].isspace():
            pos += 1
    return out


class Parser:
    def __init__(self, text, resolve):
        self.t, self.i, self.resolve = tokenize(text), 0, resolve

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, want=None):
        tok = self.peek()
        if want is not None and tok != want:
            raise Refusal(f'lift-reading: expected {want} got {tok}')
        self.i += 1
        return tok

    def parse(self):
        node = self.implies()
        if self.peek() is not None:
            raise Refusal(f'lift-reading: unexpected token {self.peek()}')
        return node

    def implies(self):
        left = self.orx()
        if self.peek() == '->':
            self.take()
            return ('or', ('not', left), self.implies())
        return left

    def orx(self):
        node = self.andx()
        while self.peek() == '||':
            self.take()
            node = ('or', node, self.andx())
        return node

    def andx(self):
        node = self.unary()
        while self.peek() == '&&':
            self.take()
            node = ('and', node, self.unary())
        return node

    def unary(self):
        if self.peek() == '!':
            self.take()
            return ('not', self.unary())
        return self.cmp()

    def cmp(self):
        left = self.term()
        if self.peek() in ('==', '!=', '<', '<=', '>', '>='):
            op = self.take()
            return ('cmp', op, left, self.term())
        return left

    def term(self):
        node = self.atom()
        while self.peek() in ('+', '-'):
            op = self.take()
            node = ('add' if op == '+' else 'sub', node, self.atom())
        return node

    def atom(self):
        tok = self.take()
        if tok == '(':
            node = self.implies()
            self.take(')')
            return node
        if tok.isdigit():
            return ('int', int(tok))
        if tok in ('true', 'false'):
            return ('bool', tok == 'true')
        if tok == 'choose' and self.peek() == '(':
            self.take('(')
            c = self.implies(); self.take(',')
            a = self.implies(); self.take(',')
            b = self.implies(); self.take(')')
            return ('choose', c, a, b)
        if self.peek() == '(':
            raise Refusal(f'lift-reading: function {tok} has no ZAL profile 3 form')
        return self.resolve(tok)


def first_choose(node):
    if not isinstance(node, tuple):
        return None
    if node[0] == 'choose':
        return node[1]
    for part in node[1:]:
        found = first_choose(part)
        if found is not None:
            return found
    return None


def pick(node, cond, branch):
    """Replace every choose on COND by its BRANCH (True: then, False: else); P6 case splitting."""
    if not isinstance(node, tuple):
        return node
    if node[0] == 'choose' and node[1] == cond:
        return pick(node[2] if branch else node[3], cond, branch)
    return tuple(pick(part, cond, branch) if isinstance(part, tuple) else part for part in node)


def elim_choose(node):
    """A formula with choose inside a comparison becomes (c & F[a]) | (!c & F[b])."""
    if not isinstance(node, tuple):
        return node
    if node[0] in ('and', 'or'):
        return (node[0], elim_choose(node[1]), elim_choose(node[2]))
    if node[0] == 'not':
        return ('not', elim_choose(node[1]))
    if node[0] == 'choose':
        c = node[1]
        return ('or', ('and', elim_choose(c), elim_choose(node[2])), ('and', ('not', elim_choose(c)), elim_choose(node[3])))
    cond = first_choose(node)
    if cond is None:
        return node
    return ('or', ('and', elim_choose(cond), elim_choose(pick(node, cond, True))),
            ('and', ('not', elim_choose(cond)), elim_choose(pick(node, cond, False))))


def pe(node, env):
    """Partial evaluation under known field values (control state and event)."""
    op = node[0]
    if op == 'field':
        return ('int', env[node[1]]) if node[1] in env else node
    if op in ('int', 'bool'):
        return node
    if op == 'not':
        a = pe(node[1], env)
        if a[0] == 'bool':
            return ('bool', not a[1])
        if a[0] == 'int':
            return ('bool', a[1] == 0)
        return ('not', a)
    if op in ('and', 'or'):
        a, b = truth(pe(node[1], env)), truth(pe(node[2], env))
        for x, y in ((a, b), (b, a)):
            if x[0] == 'bool':
                if op == 'and':
                    return y if x[1] else ('bool', False)
                return ('bool', True) if x[1] else y
        return (op, a, b)
    if op == 'cmp':
        a, b = pe(node[2], env), pe(node[3], env)
        if a[0] == 'int' and b[0] == 'int':
            x, y = a[1], b[1]
            return ('bool', {'==': x == y, '!=': x != y, '<': x < y, '<=': x <= y, '>': x > y, '>=': x >= y}[node[1]])
        return ('cmp', node[1], a, b)
    if op in ('add', 'sub'):
        a, b = pe(node[1], env), pe(node[2], env)
        if a[0] == 'int' and b[0] == 'int':
            return ('int', a[1] + b[1] if op == 'add' else a[1] - b[1])
        return (op, a, b)
    raise Refusal('lift-reading: unknown node ' + op)


def truth(node):
    return ('bool', node[1] != 0) if node[0] == 'int' else node


def propose(contract):
    info = fields_of(Path(contract))
    project = info['zeno']
    if re.search(r'^channel\s', project, re.M):
        raise Refusal('lift-reading: delivery channels (N1)')
    if any(c.get('class') not in ('Accept', 'Reject') for c in info['cases']):
        raise Refusal('lift-reading: committed-failure outcome')
    names, kinds, ranges, state = info['names'], info['kinds'], info['ranges'], info['state']
    roots = info['roots']
    variants = info['variants']
    kind = dict(zip(names, kinds))
    span = dict(zip(names, ranges))
    reserved = B.RESERVED
    def zname(name, suffix):
        return name + '_' + suffix if name in reserved else name
    path_of = {v: k for k, v in info['paths'].items() if not k.startswith('post.')}
    # Control state.
    bool_state = [n for n in state if kind[n] == 'Bool']
    data_state = [n for n in state if n in variants]
    control, states, control_value = None, ['ready'], {}
    # A single data-typed state field (a phase) is the control state before any Boolean (E2 before P1):
    # the development readings with both kinds (approval-queue) used the phase.
    if len(data_state) == 1 and len(variants[data_state[0]]) <= B.LEGACY_PARSER.states:
        control = data_state[0]
        states = [v.lower() for v in variants[control]]
        control_value = {v.lower(): i for v, i in variants[control].items()}
        rule_used = 'E2'
    elif bool_state:
        control = bool_state[0]
        states = [f'not_{control}', control]
        control_value = {f'not_{control}': 0, control: 1}
        rule_used = 'P1'
    else:
        rule_used = 'T2'
    # Event.
    cmd_fields = [n for n in names if roots.get(n) == 'command']
    event_field = next((n for n in cmd_fields if n in variants), None)
    events = [v.lower() for v in variants[event_field]] if event_field else ['request']
    event_value = {v.lower(): i for v, i in variants[event_field].items()} if event_field else {}
    # Observations and variables.
    facts, inputs, zvars = [], [], []
    zal_of = {}
    for n in names:
        if n == control or n == event_field:
            continue
        if n in state:
            zal_of[n] = zname(n, 'var')
            zvars.append(n)
        elif roots.get(n) == 'context' and kind[n] == 'Bool':
            zal_of[n] = zname(n, 'fact')
            facts.append(n)
        else:
            lo, hi = span[n]
            if (lo, hi) == (0, 0) and n in ('command', 'context'):
                continue  # a unit root carries nothing
            zal_of[n] = zname(n, 'input')
            inputs.append(n)
    aliases = info['variables']

    def resolve(tok):
        if tok in aliases:
            return Parser(str(aliases[tok]), resolve).parse()
        name = info['paths'].get(tok, tok if tok in names else None)
        if name is None:
            raise Refusal(f'lift-reading: unknown name {tok}')
        return ('field', name)

    def zal_formula(node):
        op = node[0]
        if op == 'bool':
            return 'true' if node[1] else 'false'
        if op == 'field':
            n = node[1]
            if n in facts:
                return zal_of[n]
            return f'{zal_of[n]} == 1'
        if op == 'int':
            return 'true' if node[1] else 'false'
        if op == 'not':
            inner = node[1]
            if inner[0] == 'field' and inner[1] in facts:
                return '!' + zal_of[inner[1]]
            return f'!({zal_formula(inner)})'
        if op in ('and', 'or'):
            return f'({zal_formula(node[1])} {"&" if op == "and" else "|"} {zal_formula(node[2])})'
        if op == 'cmp':
            a, b = node[2], node[3]
            for x, y in ((a, b), (b, a)):
                if x[0] == 'field' and x[1] in facts and y[0] == 'int' and node[1] in ('==', '!='):
                    positive = (y[1] == 1) == (node[1] == '==')
                    return zal_of[x[1]] if positive else '!' + zal_of[x[1]]
            return f'{zal_term(a)} {node[1]} {zal_term(b)}'
        raise Refusal('lift-reading: no formula form for ' + op)

    def zal_term(node):
        op = node[0]
        if op == 'int':
            return str(node[1])
        if op == 'bool':
            return '1' if node[1] else '0'
        if op == 'field':
            if node[1] in facts:
                raise Refusal('lift-reading: a fact used as an integer')
            return zal_of[node[1]]
        if op in ('add', 'sub'):
            return f'{zal_term(node[1])} {"+" if op == "add" else "-"} {zal_term(node[2])}'
        raise Refusal('lift-reading: no term form for ' + op)

    def text_of(value):
        return ('true' if value else 'false') if isinstance(value, bool) else str(value)
    parsed = [elim_choose(Parser(text_of(c['when']), resolve).parse()) for c in info['cases']]
    fid_of = {n: int(p.rsplit('.', 1)[1]) for p, n in info['paths'].items() if p.startswith('pre.')}
    reason_name = {rid: name for name, rid in info['reason_ids'].items()}
    rules = []
    for s in states:
        for e in events:
            env = {}
            if control:
                env[control] = control_value[s]
            if event_field:
                env[event_field] = event_value[e]
            earlier = ('bool', False)
            for index, (case, guard) in enumerate(zip(info['cases'], parsed)):
                g = pe(('and', guard, ('not', earlier)), env)
                earlier = pe(('or', earlier, guard), env)
                g = truth(g)
                if g == ('bool', False):
                    continue
                text = zal_formula(g)
                rid = f'c{index}_s{states.index(s)}_{e}'[:28]  # ZAL identifiers are at most 32 characters
                if case['class'] == 'Reject':
                    rules.append(f'rule {rid}: {s} + {e} [{text}] -> reject r{case["reason"]}_{reason_name[case["reason"]]} unchanged;')
                    continue
                post = case.get('post', {})
                values = {}
                if control and str(fid_of[control]) in post:
                    values['__control__'] = Parser(text_of(post[str(fid_of[control])]), resolve).parse()
                for n in zvars:
                    key = str(fid_of[n])
                    if key in post:
                        v = Parser(text_of(post[key]), resolve).parse()
                        if kind[n] == 'Bool' and v[0] in ('and', 'or', 'not', 'cmp') or (v[0] == 'field' and kind.get(v[1]) == 'Bool' and v[1] in facts):
                            v = ('choose', v, ('int', 1), ('int', 0))
                        values[n] = v
                work, done = [(g, values)], []
                while work:
                    guard_now, vals = work.pop()
                    cond = next((first_choose(v) for v in vals.values() if first_choose(v) is not None), None)
                    if cond is None:
                        done.append((guard_now, vals))
                        continue
                    for branch in (True, False):
                        c = elim_choose(cond)
                        g2 = truth(pe(('and', guard_now, c if branch else ('not', c)), env))
                        if g2 != ('bool', False):
                            work.append((g2, {k: pick(v, cond, branch) for k, v in vals.items()}))
                for part, (guard_now, vals) in enumerate(sorted(done, key=lambda item: zal_formula(item[0]))):
                    target = s
                    if '__control__' in vals:
                        value = pe(vals['__control__'], env)
                        if value[0] == 'bool':
                            value = ('int', int(value[1]))
                        if value[0] != 'int' or value[1] not in control_value.values():
                            raise Refusal('lift-reading: the control field is written by a non-constant')
                        target = next(k for k, v in control_value.items() if v == value[1])
                    updates = []
                    for n in sorted(zvars, key=lambda x: zal_of[x]):
                        if n not in vals:
                            continue
                        value = pe(vals[n], env)
                        if value[0] == 'bool':
                            value = ('int', int(value[1]))
                        if value == ('field', n):
                            continue
                        updates.append(f'{zal_of[n]} = {zal_term(value)}')
                    suffix = f'_{part}' if len(done) > 1 else ''
                    rules.append(f'rule {rid}{suffix}: {s} + {e} [{zal_formula(guard_now)}] -> accept {target}'
                                 + (', ' + ', '.join(updates) if updates else '') + ';')
    # The rule count is reported, not capped here: run.py check applies the profile cap, or the
    # caller's explicit --max-rules equal to this count.
    reasons = sorted(info['reason_ids'].items(), key=lambda kv: kv[1])
    default = f'r{reasons[0][1]}_{reasons[0][0]}' if reasons else 'r200_never'
    genesis = info['genesis']
    def init(n):
        g = genesis[str(fid_of[n])]
        return int(g) if not isinstance(g, bool) else int(g)
    initial = states[0]
    if control:
        g = genesis[str(fid_of[control])]
        g = int(g) if isinstance(g, bool) else g
        initial = next(k for k, v in control_value.items() if v == g)
    lines = ['zal 3;', f'# Mechanical reading of {Path(contract).name} by the lane\'s proposed lift rules ({rule_used}). Generated; not judged.',
             f'machine {re.sub(r"[^a-z0-9_]", "_", Path(contract).name.lower())};',
             f'states {", ".join(states)};', f'events {", ".join(events)};',
             f'context {", ".join(zal_of[n] for n in facts) or "none"};']
    lines += [f'input {zal_of[n]} in {span[n][0]}..={span[n][1]};' for n in inputs]
    lines += [f'var {zal_of[n]} in {span[n][0]}..={span[n][1]} initially {init(n)};' for n in zvars]
    lines += [f'initial {initial};', 'step atomic; frame control_and_variables;', f'default reject {default} unchanged;']
    lines += rules
    # The tie (field correspondence) for the mapped refine-check.
    if control:
        if rule_used == 'P1':
            sexpr = f"'{control}' if {control} else 'not_{control}'"
        else:
            sexpr = ' else '.join(f"'{k}' if {control} == {v}" for k, v in control_value.items()) + " else None"
    else:
        sexpr = "'ready'"
    if event_field:
        eexpr = ' else '.join(f"'{k}' if {event_field} == {v}" for k, v in event_value.items()) + ' else None'
    else:
        eexpr = "'request'"
    tie = {'state': {'state': sexpr, **{zal_of[n]: n for n in zvars}},
           'input': {'event': eexpr, **{zal_of[n]: n for n in facts + inputs}},
           'export': 'refinement-only' if len(states) == 1 else None,
           'state_law_lemma': ' && '.join(f'({law["text"]})' for law in info['laws']
                                          if {s.strip() for s in law['scopes'].split(',')} == {'commit', 'genesis'}
                                          and 'pre.' not in law['text'] and 'command.' not in law['text'] and 'context.' not in law['text']) or None,
           'rules_applied': rule_used, 'variables': len(zvars), 'rules': len(rules)}
    return '\n'.join(lines) + '\n', tie


def main(argv):
    import sys
    contract, out = Path(argv[1]), Path(argv[2])
    try:
        text, tie = propose(contract)
    except (Refusal, KeyError, ValueError, StopIteration) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    if (out / "reading.zal").exists():
        raise SystemExit("lift-reading: output reading exists; refusing to overwrite")
    (out / 'reading.zal').write_text(text)
    (out / 'tie.json').write_text(json.dumps(tie, indent=1) + '\n')
    print(json.dumps({'status': 'proposed', 'rules_applied': tie['rules_applied'], 'authority': 'none'}))
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv))
