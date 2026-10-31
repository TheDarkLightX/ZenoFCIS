"""Algorithm families added for syllabus problems that had no checked entry.

Beyond the shared family tests, these require that every mutant is refuted by
a value it returned (never by an exception), and they check three references
against an outside statement of their meaning: the standard library's date
arithmetic, the inverse transform, and the words an automaton accepts.
"""
import datetime
from itertools import product
from pathlib import Path
import unittest

import algorithm_families as families
from algorithm_families.registry import FAMILIES

PACKAGE = Path(families.__file__).resolve().parent
ADDED = {
    'maximum-independent-set': 'adm2-16.2',
    'edge-colouring-backtracking': 'adm2-16.8',
    'graph-isomorphism-refinement': 'adm2-16.9',
    'feedback-vertex-set-branching': 'adm2-16.11',
    'minimum-bisection-branch-and-bound': 'adm2-16.6',
    'maximum-set-packing': 'adm2-18.2',
    'shortest-common-superstring': 'adm2-18.9',
    'dfa-minimization-hopcroft': 'adm2-18.7',
    'number-theoretic-transform': 'adm2-13.11',
    'civil-date-day-number': 'adm2-14.8',
}


def _reference(family_id):
    record = next(r for r in FAMILIES if r['id'] == family_id)
    path = record['reference'][0]
    return families._load(path, (PACKAGE / path).read_bytes())


class AddedFamilyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {family_id: families.check(family_id) for family_id in ADDED}

    def test_each_added_family_is_registered_for_its_syllabus_problem(self):
        records = {record['id']: record for record in FAMILIES}
        for family_id, problem in ADDED.items():
            with self.subTest(family=family_id):
                self.assertEqual(records[family_id]['syllabus'], (problem,))
                self.assertGreaterEqual(len(records[family_id]['mutants']), 2)

    def test_each_added_family_is_finite_checked(self):
        for family_id, result in self.results.items():
            with self.subTest(family=family_id):
                self.assertEqual(result['status'], 'finite-checked', result['scope'])
                self.assertEqual(result['cases_checked'], result['case_count'])

    def test_every_mutant_is_refuted_by_a_returned_value(self):
        for family_id, result in self.results.items():
            for mutant_id, witness in result['mutant_witnesses'].items():
                with self.subTest(family=family_id, mutant=mutant_id):
                    self.assertFalse(type(witness['actual']) is dict and 'raised' in witness['actual'],
                                     witness)
                    self.assertFalse(type(witness['expected']) is dict and 'raised' in witness['expected'],
                                     witness)
                    self.assertNotEqual(witness['actual'], witness['expected'])


class ReferenceMeaningTests(unittest.TestCase):
    def test_civil_date_reference_matches_the_standard_library(self):
        reference = _reference('civil-date-day-number').reference
        epoch = datetime.date(1970, 1, 1)
        for year in range(1, 10000):
            for month in range(1, 13):
                for day in (1, 28, 29, 30, 31):
                    try:
                        date = datetime.date(year, month, day)
                    except ValueError:
                        self.assertEqual(reference(year, month, day), ('reject', 'invalid-date'))
                        continue
                    self.assertEqual(reference(year, month, day),
                                     ('ok', ((date - epoch).days, date.isoweekday())))

    def test_transform_reference_inverts_with_the_inverse_root(self):
        reference = _reference('number-theoretic-transform').reference
        for n in (1, 2, 4, 8, 16):
            inverse_root = pow(pow(3, 16 // n, 17), -1, 17)
            inverse_n = pow(n, -1, 17)
            for values in ([tuple((i * 7 + seed) % 17 for i in range(n)) for seed in range(17)]
                           + [tuple(int(i == p) for i in range(n)) for p in range(n)]):
                spectrum = reference(values)[1]
                back = tuple(inverse_n * sum(spectrum[j] * pow(inverse_root, i * j, 17) for j in range(n)) % 17
                             for i in range(n))
                self.assertEqual(back, values)

    def test_minimization_reference_output_is_a_minimal_equivalent_automaton(self):
        """Same words accepted, every state reachable, states pairwise distinguishable: the definition."""
        reference = _reference('dfa-minimization-hopcroft').reference

        def accepts(table, final, state, word):
            for symbol in word:
                state = table[state][symbol]
            return final[state]

        for n in (1, 2, 3):
            words = [w for length in range(2 * n + 2) for w in product(range(2), repeat=length)]
            for flat in product(range(n), repeat=2 * n):
                table = tuple(flat[2 * s:2 * s + 2] for s in range(n))
                for final in product((False, True), repeat=n):
                    small_table, small_final = reference(table, final)[1]
                    m = len(small_table)
                    self.assertTrue(all(accepts(table, final, 0, w) == accepts(small_table, small_final, 0, w)
                                        for w in words))
                    reached = {0}
                    for _ in range(m):
                        reached |= {small_table[s][c] for s in reached for c in (0, 1)}
                    self.assertEqual(reached, set(range(m)))
                    answers = {tuple(accepts(small_table, small_final, s, w) for w in words) for s in range(m)}
                    self.assertEqual(len(answers), m)

if __name__ == '__main__':
    unittest.main()
