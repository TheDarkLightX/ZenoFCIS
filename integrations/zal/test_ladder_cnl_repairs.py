"""Controlled-English ladder repairs (2.8, S5 Problem 2; ANY-CONSTRUCT section 5).

Each test names one defect found by two independent searches of the ladder (Astra 6.2 and Fable 5.2, 2026-11-18)
and states the repaired behaviour. Every check is an assertion on render, parse, normal and evaluate; a crash is
recorded as a verdict string, so a regression fails by assertion rather than by error. Claims are finite checked on
the stated fixtures only.
"""
from contextlib import contextmanager
import json
import re
import unittest
from unittest.mock import patch

import ladder as L

# The tokenizer's pattern, without its size refusal: lengths are measured even where a budget would stop parsing.
TOKEN = r"<=>|=>|!=|<=|>=|∃!|[^\W\d]\w*|[0-9]+|[^\s]"
ENGLISH = ('formal', 'precise', 'intuitive', 'plain', 'question')


def context(symbols, definitions=(), domains=None):
    return L.Context.from_data({
        'theory': 'steps-over-integers', 'id': 'cnl-repairs', 'kind': 'law',
        'authority': {'status': 'OPEN', 'source': 'controlled-English repair tests'},
        'domains': domains or {'X': {'member': 'candidate', 'plural': 'candidates', 'noun': 'the search space'}},
        'symbols': symbols, 'definitions': list(definitions), 'formula': '0 = 0', 'fixtures': []})


# Two integer domains, a noun predicate and a plain predicate over D, and a zero-arity state function
# (Astra's context S, round 1). The world makes P true everywhere and Q true only at 0.
TWO = {'D': {'member': 'member', 'plural': 'members', 'noun': 'the member list', 'integer': True},
       'E': {'member': 'guest', 'plural': 'guests', 'noun': 'the guest list', 'integer': True}}
S_SYMBOLS = {'P': {'kind': 'predicate', 'arity': 1, 'args': ['D'], 'clause': '{0} is selected', 'noun': 'selected member'},
             'Q': {'kind': 'predicate', 'arity': 1, 'args': ['D'], 'clause': '{0} is red'},
             'g': {'kind': 'function', 'arity': 0, 'args': [], 'state': True, 'noun': 'level'}}
WORLD = {'domains': {'D': [0], 'E': [1]},
         'symbols': {'P': {'rows': [], 'default': True}, 'Q': {'rows': [[[0], True]], 'default': False}}}
NUMBERS = {'N': {'member': 'number', 'plural': 'numbers', 'integer': True}}
ATOM_Q = ('call', 'Q', False, (('int', 0),))
POSSESSIVE = {'P': {'kind': 'predicate', 'arity': 1, 'args': ['X'], 'clause': "{0}'s balance is positive"},
              'A': {'kind': 'predicate', 'arity': 1, 'args': ['X'], 'clause': '{0} is an account', 'noun': 'account'}}


def verdict(fn):
    """Run fn; return its value, or a verdict string naming the exception class (never raise)."""
    try:
        return fn()
    except L.Refusal as exc:
        return 'refused: ' + str(exc)
    except Exception as exc:  # a crash is a defect; report it as a value the assertion can compare
        return 'crashed: ' + type(exc).__name__ + ': ' + str(exc)


def round_trip(ctx, tree, rung):
    """(text, back): back is 'same', 'different: <typed>', 'refused: ...' or 'crashed: ...'."""
    text = verdict(lambda: L.render(tree, rung, ctx))
    if text.startswith(('refused: ', 'crashed: ')):
        return text, text

    def back():
        got = L.parse(text, rung, ctx)
        return 'same' if L.normal(got, ctx) == L.normal(tree, ctx) else 'different: ' + L.render(got, 'typed', ctx)
    return text, verdict(back)


class DomainTests(unittest.TestCase):
    """Fix 1: an idiom is used only when its inverse recovers exactly the bound domain."""

    def setUp(self):
        self.ctx = context(S_SYMBOLS, domains=TWO)

    def test_noun_idioms_keep_the_binder_domain(self):
        # Four idioms whose noun predicate is declared over D, bound over E: the truth value must not change.
        for source in ('forall v0 in E: P(v0) => Q(v0)', 'forall v0 in E: P(v0) => v0 = 0',
                       'exists v0 in E: P(v0) and v0 = 1', 'forall v0 in E: P(v0) => not Q(v0)'):
            tree = L.parse(source, 'typed', self.ctx)
            for rung in ('intuitive', 'plain', 'question'):
                with self.subTest(source=source, rung=rung):
                    text, back = round_trip(self.ctx, tree, rung)
                    self.assertEqual(back, 'same', text)
                    parsed = L.parse(text, rung, self.ctx)
                    self.assertEqual(L.evaluate(parsed, self.ctx, WORLD), L.evaluate(tree, self.ctx, WORLD), text)
                    if rung == 'question':  # the engine task names the bound domain too, not the noun's domain
                        self.assertNotIn('selected member', text.split('\n')[-1], text)

    def test_owner_existential_names_the_binder_domain(self):
        tree = L.parse('exists v0 in E: Q(v0)', 'typed', self.ctx)
        for rung in ('intuitive', 'plain', 'question'):
            with self.subTest(rung=rung):
                text, back = round_trip(self.ctx, tree, rung)
                self.assertEqual(back, 'same', text)

    def test_control_same_domain_idioms_keep_their_text(self):
        tree = L.parse('forall v0 in D: P(v0) => Q(v0)', 'typed', self.ctx)
        for rung, want in (('intuitive', 'Every selected member is red.'), ('plain', 'Every selected member is red.')):
            self.assertEqual(round_trip(self.ctx, tree, rung), (want, 'same'))


class PrimeTests(unittest.TestCase):
    """Fix 2: a zero-argument state function keeps its before and after forms on every rung."""

    def test_zero_argument_state_keeps_before_and_after(self):
        ctx = context(S_SYMBOLS, domains=TWO)
        before, after = (L.parse(s, 'typed', ctx) for s in ('Q(g())', "Q(g'())"))
        for rung in L.RUNGS:
            with self.subTest(rung=rung):
                (text_a, back_a), (text_b, back_b) = round_trip(ctx, before, rung), round_trip(ctx, after, rung)
                self.assertNotEqual(text_a, text_b)
                self.assertEqual((back_a, back_b), ('same', 'same'), (text_a, text_b))
        meanings = {row[0]: row[2] for row in L.legend(('and', before, after), ctx)}
        self.assertIn('before', meanings['g()']);self.assertIn('after', meanings['g′()'])
        self.assertFalse(any(m.endswith(' ') for m in meanings.values()), meanings)


class LexiconTests(unittest.TestCase):
    """Fix 3: names and clause templates are admitted before use; collisions are refused by name; case is kept."""

    def test_binder_named_like_a_noun_is_refused_by_name(self):
        ctx = context({'total': {'kind': 'function', 'arity': 0, 'args': [], 'noun': 'total'}}, domains=NUMBERS)
        for source in ('forall total in N: total = 1', 'forall total in N: total() = 1'):
            with self.subTest(source=source):
                got = verdict(lambda: L.parse(source, 'typed', ctx))
                self.assertIsInstance(got, str, 'a binder spelled like the noun "total" must be refused')
                self.assertRegex(got, r'^refused: .*total', got)
        # A zero-argument integer definition that calls a parameterised one: reserving nouns must not need expansion.
        nested = {**NUMBERS}
        defined = verdict(lambda: L.Context.from_data({
            'theory': 'steps-over-integers', 'id': 'nouns', 'kind': 'law', 'authority': {'status': 'OPEN', 'source': 't'},
            'domains': nested, 'symbols': {'f': {'kind': 'function', 'arity': 1, 'args': ['N'], 'state': True, 'noun': 'level'}},
            'definitions': [{'name': 'k', 'params': [{'name': 'z', 'domain': 'N'}], 'body': 'f(z)+1', 'noun': 'the shifted level'},
                            {'name': 'total', 'params': [], 'body': 'k(0)', 'noun': 'total'}], 'formula': '0 = 0', 'fixtures': []}))
        self.assertIsInstance(defined, L.Context, defined)
        self.assertEqual(round_trip(defined, L.parse('total() = 1', 'typed', defined), 'precise'), ('Total before the step equals 1.', 'same'))
        self.assertRegex(str(verdict(lambda: L.parse('forall total in N: total() = 1', 'typed', defined))), '^refused: .*total')
        for source in ('forall x in N: total() = 1', 'forall x in N: x = 1'):  # clean-name controls
            tree = L.parse(source, 'typed', ctx)
            for rung in L.RUNGS:
                with self.subTest(source=source, rung=rung):
                    self.assertEqual(round_trip(ctx, tree, rung)[1], 'same')

    def test_clause_equal_to_a_builtin_is_refused_by_name(self):
        builtin = {'Le': {'kind': 'predicate', 'arity': 2, 'args': ['N', 'N'], 'clause': '{0} is at most {1}'}}
        got = verdict(lambda: context(builtin, domains=NUMBERS))
        self.assertIsInstance(got, str, 'a clause spelled like the built-in "is at most" must be refused')
        self.assertRegex(got, r'^refused: .*Le.*<=', got)
        clean = {'Le': {'kind': 'predicate', 'arity': 2, 'args': ['N', 'N'], 'clause': '{0} is no more than {1}'}}
        ctx = context(clean, domains=NUMBERS)
        custom, native = (L.parse(s, 'typed', ctx) for s in ('forall x in N: Le(x, 1)', 'forall x in N: x <= 1'))
        for rung in L.RUNGS:
            with self.subTest(rung=rung):
                (a, back_a), (b, back_b) = round_trip(ctx, custom, rung), round_trip(ctx, native, rung)
                self.assertNotEqual(a, b);self.assertEqual((back_a, back_b), ('same', 'same'))

    def test_sentence_case_preserves_lexical_case(self):
        ctx = context({'zUSD': {'kind': 'function', 'arity': 0, 'args': [], 'noun': 'zUSD supply'}}, domains=NUMBERS)
        tree = L.parse('zUSD() = 1', 'typed', ctx)
        for rung in L.RUNGS:
            with self.subTest(rung=rung):
                text, back = round_trip(ctx, tree, rung)
                self.assertEqual(back, 'same', text);self.assertNotIn('ZUSD', text)
        self.assertEqual(L.render(tree, 'precise', ctx), 'zUSD supply equals 1.')
        control = context({'s': {'kind': 'function', 'arity': 0, 'args': [], 'noun': 'total supply'}}, domains=NUMBERS)
        self.assertEqual(L.render(L.parse('s() = 1', 'typed', control), 'precise', control), 'Total supply equals 1.')

    def test_subject_eliding_idiom_needs_the_subject_slot(self):
        ctx = context(POSSESSIVE)
        tree = L.parse('exists x in X: P(x)', 'typed', ctx)
        for rung in ENGLISH:
            with self.subTest(rung=rung):
                text, back = round_trip(ctx, tree, rung)
                self.assertNotRegex(text, r'[{}]', 'an unfilled template slot reached the text')
                self.assertEqual(back, 'same', text)


class CrashTests(unittest.TestCase):
    """Fix 4: no template raises IndexError or KeyError; a slot failure is a named refusal."""

    def test_possessive_clause_under_every_renders_or_refuses_by_name(self):
        ctx = context(POSSESSIVE)
        tree = L.parse('forall x in X: A(x) => P(x)', 'typed', ctx)
        for rung in ENGLISH:
            with self.subTest(rung=rung):
                text, back = round_trip(ctx, tree, rung)
                self.assertFalse(text.startswith('crashed: '), text)
                self.assertNotRegex(text, r'[{}]', text)
                self.assertEqual(back, 'same', text)

    def test_template_slot_failure_is_a_named_refusal(self):
        registry = json.loads(L.Path(L.__file__).with_name('ladder_en.json').read_text())
        for rule in registry['idioms']:
            if rule['name'] == 'every does':
                rule['template'] = 'every {noun} {missing_slot}'
        ctx = context({'P': {'kind': 'predicate', 'arity': 1, 'args': ['X'], 'clause': '{0} is open', 'noun': 'open order'},
                       'R': {'kind': 'predicate', 'arity': 1, 'args': ['X'], 'clause': '{0} is red'}})
        tree = L.parse('forall x in X: P(x) => R(x)', 'typed', ctx)
        with patch.object(L, 'REGISTRY', L.freeze(registry)):
            got = verdict(lambda: L.render(tree, 'intuitive', ctx))
        self.assertRegex(got, r'^refused: template.*missing_slot', got)


class QuestionTests(unittest.TestCase):
    """Fix 5: the question frame follows the folded clause; exactly-one stays unexpanded in the question."""

    def test_question_frame_follows_the_folded_clause(self):
        ctx = context({'P': {'kind': 'predicate', 'arity': 1, 'args': ['X'], 'clause': '{0} satisfies the required property'}},
                      [{'name': 'Solvable', 'params': [], 'body': 'exists x in X: P(x)', 'clause': 'the puzzle is solvable'}])
        tree = L.parse('exists x in X: P(x)', 'typed', ctx)
        text, back = round_trip(ctx, tree, 'question')
        self.assertTrue(text.startswith('Is it true that the puzzle is solvable?\n'), text)
        self.assertIn('Witness search', text);self.assertEqual(back, 'same', text)

    def test_exactly_one_stays_unexpanded_in_the_question(self):
        ctx = context(S_SYMBOLS, domains=TWO)
        lengths = []
        for depth in range(6):
            tree = L.parse(''.join(f'exists1 v{i} in D: ' for i in range(depth)) + 'Q(0)', 'typed', ctx)
            text, back = round_trip(ctx, tree, 'question')
            with self.subTest(depth=depth):
                self.assertEqual(back, 'same', text[:200])
                self.assertEqual(text.count('exactly one'), 2 * depth, text[:200])
            lengths.append(len(re.findall(TOKEN, text)))
        steps = {b - a for a, b in zip(lengths[1:], lengths[2:])}
        self.assertEqual(len(steps), 1, ('question length must grow by a constant per level', lengths))


class LimitTests(unittest.TestCase):
    """Fix 6: every budget has an operation, a unit and a reason; a stop is UNKNOWN and names its limit."""
    NAMES = ('MAX_TEXT', 'MAX_TOKENS', 'MAX_NODES', 'MAX_DEPTH', 'EARLEY_MAX_ITEMS')

    def test_every_limit_has_operation_unit_and_reason(self):
        table = getattr(L, 'LIMITS', None)
        self.assertIsNotNone(table, 'ladder.LIMITS must record each limit')
        self.assertEqual(set(table), set(self.NAMES))
        for name in self.NAMES:
            with self.subTest(limit=name):
                entry = table[name]
                for key in ('operation', 'unit', 'basis', 'reason'):
                    self.assertTrue(entry.get(key), (name, key))
                self.assertIn(entry['basis'], ('derived', 'measured', 'caller-adjustable'))
                self.assertEqual(entry['default'], getattr(L, name))

    def test_budget_stop_is_unknown_and_names_the_limit(self):
        ctx = context(S_SYMBOLS, domains=TWO)
        deep = ('int', 0)
        for _ in range(L.MAX_DEPTH):  # depth MAX_DEPTH + 2 under the comparison
            deep = ('+', deep, ('int', 1))
        wide = ('and',) + tuple(('call', 'Q', False, (('int', 0),)) for _ in range(L.MAX_NODES))  # MAX_NODES + 1 nodes
        stops = {
            'MAX_TEXT': verdict(lambda: L.tokenize(' ' * (L.MAX_TEXT + 1))),
            'MAX_TOKENS': verdict(lambda: L.tokenize('( ' * (L.MAX_TOKENS + 1))),
            'MAX_DEPTH': verdict(lambda: L.bounded(('=', deep, ('int', 0)))),
            'MAX_DEPTH (render)': verdict(lambda: L.render(('=', deep, ('int', 0)), 'precise', ctx)),
            'MAX_NODES': verdict(lambda: L.bounded(wide)),
        }
        with patch.object(L, 'EARLEY_MAX_ITEMS', 1):
            stops['EARLEY_MAX_ITEMS'] = verdict(lambda: L.parse('Q(0)', 'typed', ctx))
        # A stop inside a nested parse (a registered reading of the vault example's question, at 512 items, with
        # the question grammar already compiled) was reported as the semantic refusal "question-task"; it must stay
        # UNKNOWN.
        vault = L.load(L.Path(L.__file__).with_name('examples') / 'temporal/vault_drain.json')
        question = L.render(L.parse(vault.data['formula'], 'typed', vault), 'question', vault)
        L.parse(question, 'question', vault)  # compile and cache the grammar under the default budget
        with patch.object(L, 'EARLEY_MAX_ITEMS', 512):
            stops['EARLEY_MAX_ITEMS (nested)'] = verdict(lambda: L.parse(question, 'question', vault))
        # One reading whose expansion passes MAX_NODES beside a valid one: the parse is unknown, not the valid one.
        wide_reading = ATOM_Q
        for i in range(10):  # exists1 doubles its body per level when expanded
            wide_reading = ('exists1', f'v{i}', 'D', wide_reading)
        stops['MAX_NODES (admit)'] = verdict(lambda: L.admit([wide_reading, ATOM_Q], ctx))
        for label, got in stops.items():
            name = label.split(' ')[0]
            with self.subTest(limit=label):
                self.assertRegex(str(got), r'^refused: UNKNOWN:', got)
                self.assertIn(name + '=', str(got))

    def test_limits_are_caller_adjustable_and_fail_closed(self):
        ctx = context(S_SYMBOLS, domains=TWO)
        def balanced(count):  # a balanced conjunction stays 8 levels deep while its text passes MAX_TOKENS
            return 'Q(0)' if count == 1 else '(' + balanced(count // 2) + ') and (' + balanced(count - count // 2) + ')'
        text = balanced(64)  # 64 atoms of 4 tokens, 63 operators and 252 parentheses: 571 tokens
        self.assertGreater(len(re.findall(TOKEN, text)), L.MAX_TOKENS)
        self.assertRegex(verdict(lambda: L.parse(text, 'typed', ctx)), 'MAX_TOKENS=')
        adjust = getattr(L, 'limits', None)
        self.assertIsNotNone(adjust, 'ladder.limits(...) must let a caller set its own limits')
        with adjust(MAX_TOKENS=2 * L.MAX_TOKENS):
            self.assertEqual(verdict(lambda: L.validate(L.parse(text, 'typed', ctx), ctx)), 'bool')
        self.assertRegex(verdict(lambda: L.parse(text, 'typed', ctx)), 'MAX_TOKENS=', 'the override must not leak')
        for bad in ({'MAX_TOKENS': 0}, {'MAX_TOKENS': True}, {'MAX_TOKENS': 1.5}, {'MAX_TOKENS': '9'},
                    {'UNDECLARED_LIMIT': 1}, {'MAX_DEPTH': 10 ** 6}, {'MAX_TEXT': 10 ** 9}):
            with self.subTest(bad=bad):
                def enter():
                    with adjust(**bad):
                        return 'admitted'
                self.assertRegex(verdict(enter), r'^refused: limits:', bad)


if __name__ == '__main__':
    unittest.main()
