"""Free choice ("any") and lexicon admission in the controlled-English ladder (2.8).

Rules E1 to E4 are the parse rules of the H5 lane's candidate C2 (proposed by Fable 5.2, 2026-11-18), ported into
the ladder that carries the controlled-English repairs. A clause of a definition that declares `choice` (here
"{0} may choose any vault": every vault is permitted, and there is one) reads as free choice only where it is
asserted:
- E1: the clause is admitted only at a position where every operator above it is upward monotone in that argument
  (positions by the monotonicity calculus: van Benthem 1986; Sanchez Valencia 1991). An "any" inside a
  downward-entailing context reads as existential (Ladusaw 1979, negative polarity licensing), so the clause is
  refused by name: under "not" (`keyword:not-any`), in the "if" part of a conditional and so in a universal's
  restrictor (`keyword:if-any`), in the body of "at most k" (`keyword:any-downward`), and at non-monotone
  positions: the operands of "if and only if", the body of "exactly one" and of "exactly k"
  (`keyword:any-nonmonotone`). How readers take these texts is unchecked until a reading study reads them.
- E2: the plain rung never folds an expanded body back into a choice clause at such a position.
- E3: the sign of unbounded choice is refused by name (`unbounded-choice`), with choice.py's spellings.
- E4: the word "any" belongs only to the clause of a definition that declares finite choice.
The lexicon admission rules refuse at context load, by name, the lexicon classes of the limits search (LX1 to LX5);
LX7 and LX8 stay parse-time refusals. Every check is finite checked on the stated fixtures only.
"""
import copy
import json
import re
import unittest

import choice
import ladder as L

ENGLISH = ('formal', 'precise', 'intuitive', 'plain')
TEXT_RUNGS = (*ENGLISH, 'question')

# The H5 lane's proposal P1 (proposed, not agreed): parties, vaults and the stipulated permission table May.
P1 = {
    'theory': 'steps-over-integers', 'id': 'h5_context', 'kind': 'law',
    'authority': {'status': 'OPEN', 'source': 'H5 proposal P1; proposed, not agreed'},
    'scope': 'Finite declared parties and vaults; permission is the stipulated table May.',
    'domains': {'Parties': {'member': 'party', 'plural': 'parties', 'noun': 'the party list'},
                'Vaults': {'member': 'vault', 'plural': 'vaults', 'noun': 'the vault list'}},
    'symbols': {'Caller': {'kind': 'predicate', 'arity': 1, 'args': ['Parties'], 'clause': '{0} is a caller', 'noun': 'caller'},
                'May': {'kind': 'predicate', 'arity': 2, 'args': ['Parties', 'Vaults'], 'clause': '{0} may choose {1}'},
                'Chose': {'kind': 'predicate', 'arity': 2, 'args': ['Parties', 'Vaults'], 'clause': '{0} chose {1}'}},
    'definitions': [
        {'name': 'MayEither', 'params': [{'name': 'p', 'domain': 'Parties'}, {'name': 'a', 'domain': 'Vaults'},
                                         {'name': 'b', 'domain': 'Vaults'}],
         'body': 'May(p, a) and May(p, b)', 'clause': '{0} may choose {1} or {2}'},
        {'name': 'MayAny', 'params': [{'name': 'p', 'domain': 'Parties'}],
         'body': '(exists v in Vaults: May(p, v)) and (forall v in Vaults: May(p, v))',
         'clause': '{0} may choose any vault',
         'choice': {'symbol': '⋔', 'chooser': 'caller', 'lifetime': 'fresh', 'finite': True}},
        {'name': 'MustChoose', 'params': [{'name': 'p', 'domain': 'Parties'}, {'name': 'a', 'domain': 'Vaults'}],
         'body': 'May(p, a) and (forall v in Vaults: (May(p, v) => v = a))', 'clause': '{0} must choose {1}'},
        {'name': 'MustEither', 'params': [{'name': 'p', 'domain': 'Parties'}, {'name': 'a', 'domain': 'Vaults'},
                                          {'name': 'b', 'domain': 'Vaults'}],
         'body': 'May(p, a) and May(p, b) and (forall v in Vaults: (May(p, v) => (v = a or v = b)))',
         'clause': '{0} must choose {1} or {2}'},
        {'name': 'MayNone', 'params': [{'name': 'p', 'domain': 'Parties'}],
         'body': 'not (exists v in Vaults: May(p, v))', 'clause': '{0} may choose no vault'}],
    'formula': 'forall p in Parties: (Caller(p) => MayAny(p))', 'fixtures': []}


def world(parties, vaults, callers, may, chose=()):
    return {'domains': {'Parties': list(parties), 'Vaults': list(vaults)},
            'symbols': {'Caller': {'rows': [[[c], True] for c in callers], 'default': False},
                        'May': {'rows': [[list(r), True] for r in may], 'default': False},
                        'Chose': {'rows': [[list(r), True] for r in chose], 'default': False}}}


# The H5 fixture worlds: W1 only l permitted; W2 both; W3 no vault; W4 two callers with one vault each; W5 none.
W = {'W1': world('c', 'lr', 'c', [('c', 'l')], [('c', 'l')]), 'W2': world('c', 'lr', 'c', [('c', 'l'), ('c', 'r')], [('c', 'l')]),
     'W3': world('c', '', 'c', []), 'W4': world('cd', 'lr', 'cd', [('c', 'l'), ('d', 'r')]), 'W5': world('c', 'lr', 'c', [])}
EX3 = 'exists p in Parties: (exists u in Vaults: (exists w in Vaults: (u != w and %s)))'
# The H5 puzzle files (formula, registered fixture truths), as in the lane's P1 manifest.
PUZZLES = {
    'fc_sentence': (EX3 % 'MayEither(p, u, w)', {'W1': False, 'W2': True}),
    'fc_both': (EX3 % '(May(p, u) and May(p, w))', {'W1': False, 'W2': True}),
    'fc_twin_or': (EX3 % '(May(p, u) or May(p, w))', {'W1': True, 'W2': True}),
    'ross_must': ('exists p in Parties: (exists u in Vaults: MustChoose(p, u))', {'W1': True, 'W2': False}),
    'ross_must_or': (EX3 % 'MustEither(p, u, w)', {'W1': False, 'W2': True}),
    'ross_twin_fact': ('forall p in Parties: (forall u in Vaults: (forall w in Vaults: (Chose(p, u) => (Chose(p, u) or Chose(p, w)))))',
                       {'W1': True, 'W2': True}),
    'scope_any': ('forall p in Parties: (Caller(p) => MayAny(p))', {'W2': True, 'W4': False, 'W3': False}),
    'scope_twin_every': ('forall p in Parties: (Caller(p) => (forall v in Vaults: May(p, v)))', {'W2': True, 'W4': False, 'W3': True}),
    'scope_twin_some': ('forall p in Parties: (Caller(p) => (exists v in Vaults: May(p, v)))', {'W4': True, 'W3': False}),
    'scope_twin_one_for_all': ('exists v in Vaults: (forall p in Parties: (Caller(p) => May(p, v)))', {'W4': False, 'W2': True}),
    'no_sentence': ('forall p in Parties: (Caller(p) => MayNone(p))', {'W5': True, 'W1': False}),
    'notany_reading_none': ('forall p in Parties: (Caller(p) => not (exists v in Vaults: May(p, v)))', {'W1': False, 'W5': True}),
}
ANY_BODY = '((exists v in Vaults: May(p, v)) and (forall v in Vaults: May(p, v)))'
NOT_ALL = 'forall p in Parties: (Caller(p) => not %s)' % ANY_BODY
NEGATED_ANY = re.compile(r'\b(not|[Nn]o)\b[^.?\n]*\bany\b')


def verdict(fn):
    """Run fn; return its value, or a verdict string naming the refusal or the exception class (never raise)."""
    try:
        return fn()
    except L.Refusal as exc:
        return 'refused: ' + str(exc)
    except Exception as exc:  # a crash is a defect; report it as a value the assertion can compare
        return 'crashed: ' + type(exc).__name__ + ': ' + str(exc)


def str_verdict(fn):
    """The verdict as text: a parsed tree or a context is shown by its repr, so an assertion on text fails cleanly."""
    return str(verdict(fn))


def context(edit=None, base=P1):
    data = copy.deepcopy(base)
    if edit:
        edit(data)
    return L.Context.from_data(data)


def definition(data, name):
    return next(d for d in data['definitions'] if d['name'] == name)


def round_trip(ctx, tree, rung):
    """(text, back): back is 'same', 'different: <typed>', 'refused: ...' or 'crashed: ...'."""
    text = verdict(lambda: L.render(tree, rung, ctx))
    if text.startswith(('refused: ', 'crashed: ')):
        return text, text

    def back():
        got = L.parse(text, rung, ctx)
        return 'same' if L.normal(got, ctx) == L.normal(tree, ctx) else 'different: ' + L.render(got, 'typed', ctx)
    return text, verdict(back)


def call(name, *args):
    return ('call', name, False, tuple(('var', a) for a in args))


def every_caller(body):
    return ('forall', 'p', 'Parties', ('=>', call('Caller', 'p'), body))


class ChoiceKeywordTests(unittest.TestCase):
    """E1: a declared-choice clause is refused by name under "not" and in the "if" part of a conditional."""

    def setUp(self):
        self.ctx = context()

    def test_negated_choice_clause_is_refused_by_name(self):
        texts = [('intuitive', 'No caller may choose any vault.'), ('plain', 'No caller may choose any vault.'),
                 *((rung, 'For every party p, if p is a caller, then not p may choose any vault.')
                   for rung in ('precise', 'intuitive', 'plain')),
                 ('typed', 'forall p in Parties: (Caller(p) => not MayAny(p))'),
                 ('typed', 'not (forall p in Parties: (Caller(p) and MayAny(p)))'),
                 ('typed', 'forall p in Parties: not not MayAny(p)')]
        for rung, text in texts:
            with self.subTest(rung=rung, text=text):
                self.assertRegex(str_verdict(lambda: L.parse(text, rung, self.ctx)), r'^refused: keyword:not-any:MayAny\b')
        tree = every_caller(('not', call('MayAny', 'p')))
        for rung in L.RUNGS:
            with self.subTest(render=rung):
                self.assertRegex(str_verdict(lambda: L.render(tree, rung, self.ctx)), r'^refused: keyword:not-any:MayAny\b')
        for rung in ('precise', 'intuitive', 'plain'):  # "may not ... any" is not a sentence of this lexicon
            with self.subTest(rung=rung):
                self.assertRegex(str_verdict(lambda: L.parse('Every caller may not choose any vault.', rung, self.ctx)),
                                 r'^refused: ')

    def test_choice_clause_in_the_if_part_is_refused_by_name(self):
        texts = [*((rung, 'For every party p, if p may choose any vault, then p is a caller.')
                   for rung in ('precise', 'intuitive', 'plain')),
                 ('typed', 'forall p in Parties: (MayAny(p) => Caller(p))'),
                 ('typed', 'forall p in Parties: ((Caller(p) and MayAny(p)) => Caller(p))'),
                 # The nearest operator that licenses the existential reading names the refusal.
                 ('typed', 'forall p in Parties: not (MayAny(p) => Caller(p))')]
        for rung, text in texts:
            with self.subTest(rung=rung, text=text):
                self.assertRegex(str_verdict(lambda: L.parse(text, rung, self.ctx)), r'^refused: keyword:if-any:MayAny\b')
        for tree in (('forall', 'p', 'Parties', ('=>', call('MayAny', 'p'), call('Caller', 'p'))),):
            for rung in L.RUNGS:
                with self.subTest(tree=tree, render=rung):
                    self.assertRegex(str_verdict(lambda: L.render(tree, rung, self.ctx)), r'^refused: keyword:if-any:MayAny\b')

    def test_asserted_choice_clause_is_admitted_on_every_rung(self):
        for source in ('forall p in Parties: (Caller(p) => MayAny(p))', 'exists p in Parties: MayAny(p)',
                       'forall p in Parties: (Caller(p) => (MayAny(p) and Caller(p)))',
                       'forall p in Parties: (Caller(p) or MayAny(p))'):
            tree = L.parse(source, 'typed', self.ctx)
            for rung in L.RUNGS:
                with self.subTest(source=source, rung=rung):
                    text, back = round_trip(self.ctx, tree, rung)
                    self.assertEqual(back, 'same', text)


class PolarityTests(unittest.TestCase):
    """E1 by the monotonicity calculus: refused at downward and non-monotone positions, admitted at upward ones."""

    def setUp(self):
        self.ctx = context()

    def test_downward_and_nonmonotone_positions_are_refused_by_name(self):
        cases = {
            'any-downward': [('intuitive', 'There is at most one party p such that p may choose any vault.'),
                             ('plain', 'There is at most one party p such that p may choose any vault.'),
                             ('typed', '#{p in Parties: MayAny(p)} <= 1'), ('typed', '1 >= #{p in Parties: MayAny(p)}'),
                             ('typed', '#{p in Parties: MayAny(p)} < 2'), ('typed', '2 - #{p in Parties: MayAny(p)} >= 1')],
            'any-nonmonotone': [('intuitive', 'There is exactly one party p such that p may choose any vault.'),
                                ('precise', 'There exists exactly one party p such that p may choose any vault.'),
                                ('typed', 'exists1 p in Parties: MayAny(p)'), ('typed', '#{p in Parties: MayAny(p)} = 1'),
                                ('typed', '#{p in Parties: MayAny(p)} != 2'), ('typed', '#{p in Parties: MayAny(p)} * 2 >= 2'),
                                ('typed', 'forall p in Parties: (MayAny(p) <=> Caller(p))'),
                                ('typed', 'forall p in Parties: (Caller(p) <=> MayAny(p))')],
        }
        for keyword, texts in cases.items():
            for rung, text in texts:
                with self.subTest(rung=rung, text=text):
                    self.assertRegex(str_verdict(lambda: L.parse(text, rung, self.ctx)), r'^refused: keyword:%s:MayAny\b' % keyword)
        at_most_one = ('<=', ('count', 'p', 'Parties', call('MayAny', 'p')), ('int', 1))
        for rung in L.RUNGS:
            with self.subTest(render=rung):
                self.assertRegex(str_verdict(lambda: L.render(at_most_one, rung, self.ctx)), r'^refused: keyword:any-downward:MayAny\b')

    def test_a_choice_clause_in_a_universal_restrictor_is_refused(self):
        # With a noun the restricted universal reads "For every free chooser p, ..."; its restrictor is the "if" part.
        ctx = context(lambda d: definition(d, 'MayAny').update(noun='free chooser'))
        for rung, text in (('intuitive', 'For every free chooser p, p is a caller.'), ('plain', 'For every free chooser p, p is a caller.'),
                           ('typed', 'forall p in Parties: (MayAny(p) => Caller(p))')):
            with self.subTest(rung=rung):
                self.assertRegex(str_verdict(lambda: L.parse(text, rung, ctx)), r'^refused: keyword:if-any:MayAny\b')

    def test_upward_positions_are_admitted_and_round_trip(self):
        for source in ('#{p in Parties: MayAny(p)} >= 2', '2 <= #{p in Parties: MayAny(p)}', '#{p in Parties: MayAny(p)} > 1',
                       '#{p in Parties: (Caller(p) and MayAny(p))} - 1 >= 1', 'exists p in Parties: (MayAny(p) and Caller(p))'):
            tree = L.parse(source, 'typed', self.ctx)
            for rung in L.RUNGS:
                with self.subTest(source=source, rung=rung):
                    text, back = round_trip(self.ctx, tree, rung)
                    self.assertEqual(back, 'same', text)
        self.assertEqual(L.render(L.parse('#{p in Parties: MayAny(p)} >= 2', 'typed', self.ctx), 'plain', self.ctx),
                         'The number of parties p such that p may choose any vault is at least 2.')

    def test_the_computed_polarity_and_the_licensing_rule(self):
        polarities = getattr(L, 'choice_polarities', None)
        self.assertIsNotNone(polarities, 'ladder.choice_polarities computes each choice clause\'s position polarity')

        def signs(source):
            return list(polarities(L.parse(source, 'typed', self.ctx) if isinstance(source, str) else source, self.ctx))
        count = ('count', 'p', 'Parties', call('MayAny', 'p'))
        self.assertEqual(signs('#{p in Parties: MayAny(p)} >= 2'), [('MayAny', ('+', '+'), '+')])
        self.assertEqual(signs(('<=', count, ('int', 1))), [('MayAny', ('-', '+'), '-')])
        # 1 >= 2 - count composes to upward (it says count >= 1), yet two downward arguments lie on the path.
        self.assertEqual(signs(('>=', ('int', 1), ('-', ('int', 2), count))), [('MayAny', ('-', '-', '+'), '+')])
        self.assertEqual(signs(('exists1', 'p', 'Parties', call('MayAny', 'p'))), [('MayAny', ('0',), '0')])
        # Two negations compose to an upward position, yet the inner one licenses the existential reading (Ladusaw
        # 1979): the clause stays refused.
        double = ('forall', 'p', 'Parties', ('not', ('not', call('MayAny', 'p'))))
        self.assertEqual(signs(double), [('MayAny', ('+', '-', '-'), '+')])
        self.assertRegex(str_verdict(lambda: L.render(double, 'plain', self.ctx)), r'^refused: keyword:not-any:MayAny\b')


class FoldGuardTests(unittest.TestCase):
    """E2: the plain rung prints the body in full where the choice clause would be refused, and parses it back."""

    def test_expanded_body_at_a_refused_position_is_printed_in_full(self):
        ctx = context()
        for source in (NOT_ALL, 'forall p in Parties: (%s => Caller(p))' % ANY_BODY,
                       'forall p in Parties: (Caller(p) <=> %s)' % ANY_BODY, 'forall p in Parties: not %s' % ANY_BODY,
                       '#{p in Parties: %s} <= 1' % ANY_BODY, '#{p in Parties: %s} = 1' % ANY_BODY,
                       'exists1 p in Parties: %s' % ANY_BODY):
            tree = L.parse(source, 'typed', ctx)
            for rung in TEXT_RUNGS:
                with self.subTest(source=source, rung=rung):
                    text, back = round_trip(ctx, tree, rung)
                    self.assertEqual(back, 'same', text)
                    self.assertNotRegex(text.split('\n')[0], NEGATED_ANY)
                    self.assertNotRegex(text.split('\n')[0], r'\bif\b[^,]*\bany\b')
                    self.assertNotRegex(text.split('\n')[0], r'\b(at most|exactly) one\b.*\bany\b')

    def test_asserted_expanded_body_still_folds(self):
        ctx = context()
        tree = L.parse('forall p in Parties: (Caller(p) => %s)' % ANY_BODY, 'typed', ctx)
        self.assertEqual(L.render(tree, 'plain', ctx), 'Every caller may choose any vault.')


class UnboundedChoiceTests(unittest.TestCase):
    """E3: the sign and the keyword of unbounded choice are refused by name, with choice.py's spellings."""

    def test_the_spellings_are_choice_py_constants(self):
        names = ('CHOICE_GLYPH', 'UNBOUNDED_GLYPH', 'UNBOUNDED_KEYWORD', 'CHOICE_WORD')
        self.assertEqual(tuple(getattr(L, name, None) for name in names),
                         (choice.CHOICE_GLYPH, choice.UNBOUNDED_GLYPH, choice.UNBOUNDED_KEYWORD, choice.TYPED_KEYWORD))
        self.assertEqual(set(getattr(L, 'CHOICE_LIFETIMES', ())), {choice.FRESH, choice.RUN})
        for spelling in (choice.UNBOUNDED_GLYPH, choice.UNBOUNDED_KEYWORD):  # the choice profile refuses both too
            with self.subTest(profile=spelling):
                with self.assertRaisesRegex(choice.ChoiceRefusal, '^choice-unbounded: '):
                    choice.parse('zal 3 choice;\n' + spelling + '\n')

    def test_unbounded_choice_in_a_text_is_refused_by_name(self):
        ctx = context()
        glyph, keyword = choice.UNBOUNDED_GLYPH, choice.UNBOUNDED_KEYWORD
        for rung, text in (('typed', 'forall p in Parties: ' + glyph + ' MayAny(p)'),
                           ('typed', 'forall p in Parties: ' + keyword + '(p)'),
                           ('formula', '∀p ∈ Parties : ' + glyph + 'MayAny(p)'),
                           ('precise', 'For every party p, p may choose ' + glyph + ' vault.')):
            with self.subTest(rung=rung, text=text):
                self.assertRegex(str_verdict(lambda: L.parse(text, rung, ctx)), r'^refused: unbounded-choice at token \d+; expected')

    def test_context_declaring_unbounded_choice_is_refused_by_name(self):
        glyph = choice.UNBOUNDED_GLYPH
        for change in ({'symbol': glyph}, {'finite': False}, {'symbol': glyph, 'finite': False}):
            with self.subTest(change=change):
                got = verdict(lambda: context(lambda d: definition(d, 'MayAny')['choice'].update(change)))
                self.assertRegex(str(got), r'^refused: context:unbounded-choice:MayAny\b')
        got = verdict(lambda: context(lambda d: definition(d, 'MayAny')['choice'].pop('finite')))
        self.assertRegex(str(got), r'^refused: context:unbounded-choice:MayAny\b')


class AnyWordTests(unittest.TestCase):
    """E4: the word "any" belongs only to the clause of a definition that declares finite choice."""

    def test_any_outside_a_choice_clause_is_refused_at_load(self):
        cases = {
            'context:any-needs-choice:May': lambda d: d['symbols']['May'].update(clause='{0} may choose any {1}'),
            'context:any-needs-choice:MayNone': lambda d: definition(d, 'MayNone').update(clause='{0} may not choose any vault'),
            'context:any-needs-choice:Caller': lambda d: d['symbols']['Caller'].update(noun='any caller'),
            'context:any-needs-choice:Vaults': lambda d: d['domains']['Vaults'].update(member='any vault'),
            'context:any-needs-choice:Parties': lambda d: d['domains']['Parties'].update(noun='Any party'),
            'context:any-needs-choice:MayAny': lambda d: definition(d, 'MayAny').update(noun='party free to choose any vault'),
        }
        for reason, edit in cases.items():
            with self.subTest(reason=reason):
                self.assertRegex(str(verdict(lambda: context(edit))), '^refused: ' + re.escape(reason) + r'\b')

    def test_choice_clause_shape_is_refused_at_load(self):
        cases = {
            'context:choice-clause:MayAny': [lambda d: definition(d, 'MayAny').update(clause='{0} may choose every vault'),
                                             lambda d: definition(d, 'MayAny').update(clause='{0} may not choose any vault'),
                                             lambda d: definition(d, 'MayAny').update(clause='{0} may choose no vault or any vault'),
                                             lambda d: definition(d, 'MayAny').update(clause='any vault may be chosen by {0}')],
            'context:choice-needs-definition:May': [lambda d: d['symbols']['May'].update(choice=dict(definition(d, 'MayAny')['choice']))],
            'context:choice-shape:MayAny': [lambda d: definition(d, 'MayAny')['choice'].update(lifetime='forever'),
                                            lambda d: definition(d, 'MayAny')['choice'].update(chooser=''),
                                            lambda d: definition(d, 'MayAny')['choice'].update(extra=1),
                                            lambda d: definition(d, 'MayAny').update(choice=['⋔'])],
        }
        for reason, edits in cases.items():
            for i, edit in enumerate(edits):
                with self.subTest(reason=reason, case=i):
                    self.assertRegex(str(verdict(lambda: context(edit))), '^refused: ' + re.escape(reason) + r'\b')

    def test_universal_is_never_rendered_any(self):
        ctx = context()
        tree = L.parse(PUZZLES['scope_twin_every'][0], 'typed', ctx)
        self.assertEqual([r for r in L.RUNGS if re.search(r'\bany\b', L.render(tree, r, ctx))], [])


class PuzzleTests(unittest.TestCase):
    """The H5 fixtures still hold: free choice (Kamp 1973), Ross (1941), scope, the "no" form and the chooser."""

    @classmethod
    def setUpClass(cls):
        cls.ctx = context()
        cls.trees = {name: L.parse(source, 'typed', cls.ctx) for name, (source, _) in PUZZLES.items()}

    def normal(self, name):
        return L.normal(self.trees[name], self.ctx)

    def text(self, name, rung):
        return L.render(self.trees[name], rung, self.ctx)

    def test_every_puzzle_keeps_its_fixture_truths_and_parses_back(self):
        for name, (_, truths) in PUZZLES.items():
            with self.subTest(name=name):
                self.assertEqual({w: L.evaluate(self.trees[name], self.ctx, W[w]) for w in truths}, truths)
            for rung in TEXT_RUNGS:
                with self.subTest(name=name, rung=rung):
                    text, back = round_trip(self.ctx, self.trees[name], rung)
                    self.assertEqual(back, 'same', text)

    def test_free_choice(self):
        self.assertEqual(self.normal('fc_sentence'), self.normal('fc_both'))
        self.assertNotEqual(self.normal('fc_sentence'), self.normal('fc_twin_or'))
        self.assertEqual([r for r in ENGLISH if self.text('fc_sentence', r) == self.text('fc_twin_or', r)], [])

    def test_ross(self):
        self.assertNotEqual(self.normal('ross_must'), self.normal('ross_must_or'))
        self.assertEqual([L.evaluate(self.trees[n], self.ctx, W['W1']) for n in ('ross_must', 'ross_must_or')], [True, False])
        twin = L.parse(EX3 % '(MustChoose(p, u) or MustChoose(p, w))', 'typed', self.ctx)
        self.assertNotEqual(L.normal(twin, self.ctx), self.normal('ross_must_or'))
        for rung in ('precise', 'intuitive', 'plain'):
            with self.subTest(rung=rung):
                text, back = round_trip(self.ctx, twin, rung)
                self.assertEqual(back, 'same', text)
                self.assertNotEqual(text, self.text('ross_must_or', rung))

    def test_scope_sentence_has_one_parse_and_it_is_free_choice(self):
        for rung in ('intuitive', 'plain'):
            got = L.normal(L.parse('Every caller may choose any vault.', rung, self.ctx), self.ctx)
            with self.subTest(rung=rung):
                self.assertEqual(got, self.normal('scope_any'))
                for twin in ('scope_twin_every', 'scope_twin_some', 'scope_twin_one_for_all'):
                    self.assertNotEqual(got, self.normal(twin), twin)
        self.assertEqual([L.evaluate(self.trees[n], self.ctx, W['W3']) for n in ('scope_twin_every', 'scope_any')], [True, False])

    def test_no_form_is_the_accepted_negative(self):
        for rung in ('intuitive', 'plain'):
            text = self.text('no_sentence', rung)
            with self.subTest(rung=rung):
                self.assertNotRegex(text, r'\b(not|any)\b')
                self.assertEqual(L.normal(L.parse(text, rung, self.ctx), self.ctx), self.normal('no_sentence'))
        not_all = L.parse(NOT_ALL, 'typed', self.ctx)
        self.assertNotEqual(L.normal(not_all, self.ctx), self.normal('notany_reading_none'))

    def test_the_chooser_is_part_of_the_compared_scope(self):
        system = context(lambda d: definition(d, 'MayAny')['choice'].update(chooser='system'))
        self.assertNotEqual(L.scope_identity(system), L.scope_identity(self.ctx))


DEX_K = json.loads((L.Path(L.__file__).with_name('examples') / 'ladders' / 'dex_k.json').read_text())
NUMBERS = {'member': 'number', 'plural': 'numbers', 'noun': 'numbers', 'integer': True}


def dex(edit):
    return verdict(lambda: context(edit, base=DEX_K))


class LexiconAdmissionTests(unittest.TestCase):
    """The lexicon classes of the limits search: LX1 to LX5 refused by name at load; LX7 and LX8 at parse."""

    def test_lx1_idiom_noun_equal_to_a_domain_member_is_refused(self):
        # dex_k with the member word of T set to S's noun: "For every accepted swap t, t is an accepted swap." reads
        # as the binder and as the restricted idiom.
        got = dex(lambda d: d['domains']['T'].update(member='accepted swap', plural='accepted swaps'))
        self.assertRegex(str(got), r'^refused: context:noun-equals-member: S\b')
        two = {'T': DEX_K['domains']['T'], 'U': {'member': 'accepted  swap', 'plural': 'accepted swaps', 'noun': 'swaps'}}
        self.assertRegex(str(dex(lambda d: d.update(domains=two))), r'^refused: context:noun-equals-member: S\b')
        ctx = dex(None)  # control: the shipped context loads and its idiom round-trips
        tree = L.parse('forall t in T: S(t) => S(t)', 'typed', ctx)
        for rung in TEXT_RUNGS:
            with self.subTest(rung=rung):
                self.assertEqual(round_trip(ctx, tree, rung)[1], 'same')

    def test_lx2_clause_equal_to_a_builtin_is_refused(self):
        def edit(d):
            d['domains']['N'] = dict(NUMBERS)
            d['symbols']['Le'] = {'kind': 'predicate', 'arity': 2, 'args': ['N', 'N'], 'clause': '{0} is at most {1}'}
        self.assertRegex(str(dex(edit)), r'^refused: context:clause-collides-with-builtin: Le\b')

    def test_lx3_sentence_case_that_does_not_round_trip_is_refused(self):
        def nouns(first, second):
            def edit(d):
                d['domains']['N'] = dict(NUMBERS)
                d['symbols']['a1'] = {'kind': 'function', 'arity': 0, 'args': [], 'noun': first}
                d['symbols']['a2'] = {'kind': 'function', 'arity': 0, 'args': [], 'noun': second}
            return edit
        self.assertRegex(str(dex(nouns('alice balance', 'Alice balance'))), r'^refused: context:sentence-case-collision: ')
        self.assertRegex(str(dex(nouns('every balance', 'Every balance'))), r'^refused: context:sentence-case-collision: ')

        def names(d):  # the formal rung begins with the symbol name: "F of 0 equals 1." reads as f or F
            d['domains']['N'] = dict(NUMBERS)
            d['symbols']['f'] = {'kind': 'function', 'arity': 1, 'args': ['N'], 'noun': 'fee'}
            d['symbols']['F'] = {'kind': 'function', 'arity': 1, 'args': ['N'], 'noun': 'fund'}
        self.assertRegex(str(dex(names)), r'^refused: context:sentence-case-collision: ')
        # Controls: mixed-case words keep their case (the LX3 class zUSD), and words that never begin a sentence
        # may differ only in case.
        ctx = dex(lambda d: d['symbols'].update(z={'kind': 'function', 'arity': 0, 'args': [], 'noun': 'zUSD supply', 'state': False}))
        tree = L.parse('z() = 0', 'typed', ctx)
        for rung in L.RUNGS:
            with self.subTest(rung=rung):
                self.assertEqual(round_trip(ctx, tree, rung)[1], 'same')
        self.assertIsInstance(dex(lambda d: d['domains'].update(N={**NUMBERS, 'member': 'Number'})), L.Context)
        for path in sorted((L.Path(L.__file__).with_name('examples')).glob('*/*.json')):
            data = json.loads(path.read_text())
            if isinstance(data, dict) and data.get('theory') in L.REGISTRY['theories'] and 'symbols' in data:
                with self.subTest(shipped=path.name):
                    self.assertIsInstance(verdict(lambda: L.Context.from_data(data)), L.Context)

    def test_lx4_slot_glued_to_a_word_is_refused(self):
        def pair(clause):
            return lambda d: d['definitions'].append({'name': 'Pair', 'params': [{'name': 'z', 'domain': 'T'}, {'name': 'w', 'domain': 'T'}],
                                                      'body': 'S(z) and S(w)', 'clause': clause})
        cases = [('S', lambda d: d['symbols']['S'].update(clause='{0}s balance is positive')),  # "ts balance": one token
                 ('Pair', pair('{0} pairs with x{1}')), ('Pair', pair('{0}{1} are swaps')), ('Pair', pair('{0} and {1}2 swap'))]
        for name, edit in cases:
            with self.subTest(name=name, case=cases.index((name, edit))):
                self.assertRegex(str(dex(edit)), r'^refused: context:clause-slot-glued: %s\b' % name)
        # Control: the possessive of the LX4 class keeps a separate token after its slot and round-trips.
        ctx = dex(lambda d: d['symbols']['S'].update(clause="{0}'s balance is positive"))
        tree = L.parse('forall t in T: S(t) => S(t)', 'typed', ctx)
        for rung in TEXT_RUNGS:
            with self.subTest(rung=rung):
                self.assertEqual(round_trip(ctx, tree, rung)[1], 'same')

    def test_lx5_literal_braces_are_refused(self):
        self.assertRegex(str(dex(lambda d: d['symbols']['S'].update(clause='{0} is a {{0}} swap'))),
                         r'^refused: context:clause-template: S\b')
        self.assertRegex(str(dex(lambda d: d['symbols']['S'].update(noun='accepted {swap}'))), r'^refused: context:lexicon-braces: ')

    def test_lx7_two_entries_with_one_text_stay_a_parse_time_refusal(self):
        # test_ladder.test02 and test04 load such a lexicon on purpose and require the refusal at parse time.
        ctx = dex(lambda d: d['symbols'].update(U=copy.deepcopy(d['symbols']['S'])))
        self.assertIsInstance(ctx, L.Context)
        text = L.render(L.parse('forall t in T: S(t) => S(t)', 'typed', ctx), 'precise', ctx)
        self.assertRegex(str_verdict(lambda: L.parse(text, 'precise', ctx)), r'^refused: ambiguous at token \d+; expected')

    def test_lx8_composed_clause_stays_a_parse_time_refusal(self):
        # Open: a clause equal to another clause plus "and" needs a grammar-level injectivity check.
        def edit(d):
            d['symbols']['Nw'] = {'kind': 'predicate', 'arity': 1, 'args': ['T'], 'clause': '{0} is new'}
            d['symbols']['S']['clause'] = '{0} is new and 0 equals 0'
        ctx = dex(edit)
        self.assertIsInstance(ctx, L.Context)
        text = L.render(L.parse('forall t in T: S(t) => S(t)', 'typed', ctx), 'precise', ctx)
        self.assertRegex(str_verdict(lambda: L.parse(text, 'precise', ctx)), r'^refused: ambiguous at token \d+; expected')


TEMPORAL = L.Path(L.__file__).with_name('examples') / 'temporal'


class RegisteredReadingTests(unittest.TestCase):
    """E4 for registered readings, and the shipped reading that said "any" for a universal (keyword rule: a
    universal is never printed "any")."""

    def test_no_shipped_reading_or_registry_text_says_any(self):
        def texts(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict) or hasattr(value, 'items'):
                for item in value.values():
                    yield from texts(item)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    yield from texts(item)
        self.assertEqual([s for s in texts(L.REGISTRY) if re.search(r'\bany\b', s, re.I)], [])
        for path in sorted(TEMPORAL.glob('*.json')):
            for reading in json.loads(path.read_text()).get('readings', ()):
                with self.subTest(path=path.name, version=reading['version']):
                    self.assertEqual([k for k in ('intuitive', 'plain', 'question') if re.search(r'\bany\b', reading.get(k, ''), re.I)], [])

    def test_the_vault_reading_says_every_and_round_trips(self):
        ctx = L.load(TEMPORAL / 'vault_drain.json')
        tree = L.parse(ctx.data['formula'], 'typed', ctx)
        text = L.render(tree, 'intuitive', ctx)
        self.assertEqual(text, 'For every asset, no admitted operation sequence reaches uncompensated vault loss in that asset.')
        self.assertEqual(L.normal(L.parse(text, 'intuitive', ctx), ctx), L.normal(tree, ctx))

    def test_a_reading_that_says_any_outside_a_declared_choice_is_refused_at_load(self):
        data = json.loads((TEMPORAL / 'vault_drain.json').read_text())
        data['readings'][0]['intuitive'] = 'no admitted operation sequence reaches uncompensated vault loss in any asset'
        self.assertRegex(str_verdict(lambda: L.Context.from_data(data)), r'^refused: context:any-needs-choice:reading\b')


class LegendTests(unittest.TestCase):
    """The legend of a context that declares a choice says what "any" means and what it does not say."""

    def test_choice_legend_line(self):
        self.assertEqual(getattr(L, 'CHOICE_LEGEND', None), "Here 'any' means free choice among all the listed options. "
                         'It does not say that the options give the same result.')
        ctx = context()
        tree = L.parse(P1['formula'], 'typed', ctx)
        self.assertEqual(L.legend_text(tree, ctx).splitlines()[-1], L.CHOICE_LEGEND)
        self.assertEqual(L.ladder_text(tree, ctx).count(L.CHOICE_LEGEND), 1)
        plain = dex(None)
        text = L.ladder_text(L.parse(plain.data['formula'], 'typed', plain), plain)
        self.assertNotIn("Here 'any' means", text)


class NormalFormBudgetTests(unittest.TestCase):
    """The exists1 normal form (expand without a caller's bound) stops at MAX_NODES as UNKNOWN."""

    def test_nested_exactly_one_stops_at_the_node_budget(self):
        ctx = dex(None)
        atom = ('call', 'S', False, (('var', 'v0'),))  # bound by the innermost binder
        for depth in (7, 16):  # 7: the first depth above MAX_NODES (LIMITS.md); 16: the 65.3 s case at 7e16921e
            tree = atom
            for i in range(depth):
                tree = ('exists1', f'v{i}', 'T', tree)
            with self.subTest(depth=depth):
                got = verdict(lambda: L.normal(tree, ctx))
                self.assertRegex(str(got), r'^refused: UNKNOWN:tree-budget MAX_NODES=%d ' % L.MAX_NODES)
                self.assertRegex(str(verdict(lambda: L.evaluate(tree, ctx, {'domains': {'T': [0]}, 'symbols': {
                    'S': {'rows': [], 'default': True}}}))), r'^refused: UNKNOWN:tree-budget MAX_NODES=')
        with L.limits(MAX_NODES=64):
            tree = atom
            for i in range(4):
                tree = ('exists1', f'v{i}', 'T', tree)
            self.assertRegex(str(verdict(lambda: L.normal(tree, ctx))), r'^refused: UNKNOWN:tree-budget MAX_NODES=64 ')


if __name__ == '__main__':
    unittest.main()
