"""Readings above the exact ontology notation: every writable view parses back to the same document, ambiguous or
unknown phrasing is refused, and the plain reading, explanation and diagram follow from the classification."""
import copy
import json
from pathlib import Path
import unittest

from zal_notation.core import NotationError
from zal_notation.ontology import classify_ontology, ontology_example
from zal_notation.ontology_cnl import parse_ontology_cnl, render_ontology_cnl
from zal_notation import ontology_readings as readings

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "ontology"

FORMS = '''Ontology "forms" version 1.
Description "Every admitted axiom form.".
Class "Amount".
Class "Wide".
Class "Word".
Class "Signed".
Class "Unsigned".
Class "NeedsCare".
Property "uses".
Property "dependsOn".
Individual "balance".
Individual "w".
Axiom "word-wide": every "Word" is "Wide".
Axiom "care": if an individual is "Amount" and has "uses" some "Wide", then it is "NeedsCare".
Axiom "uses-depends": every link of "uses" is a link of "dependsOn".
Axiom "users": subjects of "uses" are "Amount".
Axiom "used": objects of "uses" are "Word".
Axiom "signs": no individual is both "Signed" and "Unsigned".
Fact "kind": "w" is "Unsigned".
Fact "link": "balance" relates by "uses" to "w".
'''
FORMS_VOCABULARY = {
    "schema": "zal.ontology-vocabulary/1",
    "classes": {"Amount": "is an amount", "Wide": "is wide", "Word": "is a word", "Signed": "is signed",
                "Unsigned": "is unsigned", "NeedsCare": "needs care"},
    "properties": {"uses": "{subject} uses {object}", "dependsOn": "{subject} depends on {object} at run time"},
    "individuals": {"balance": "the balance", "w": "w"},
}


def defi():
    document = parse_ontology_cnl((EXAMPLES / "defi_arithmetic.english.txt").read_text())
    return document, json.loads((EXAMPLES / "defi_arithmetic.vocabulary.json").read_text())


class PreciseEnglish(unittest.TestCase):
    def test_every_document_and_vocabulary_round_trips_exactly(self):
        document, vocabulary = defi()
        cases = [(document, vocabulary), (document, None), (ontology_example(), None),
                 (parse_ontology_cnl(FORMS), FORMS_VOCABULARY), (parse_ontology_cnl(FORMS), None)]
        for document, vocabulary in cases:
            with self.subTest(ontology=document["id"], vocabulary=vocabulary is not None):
                precise = readings.render_precise(document, vocabulary)
                self.assertEqual(readings.parse_precise(precise["text"], precise["vocabulary"]), document)

    def test_every_rule_form_reads_as_itself(self):
        precise = readings.render_precise(parse_ontology_cnl(FORMS), FORMS_VOCABULARY)["text"]
        for line in ("word-wide: Anything that is a word is wide.",
                     "care: If X is an amount and X uses Y and Y is wide, then X needs care.",
                     "uses-depends: If X uses Y, then X depends on Y at run time.",
                     "users: If X uses Y, then X is an amount.",
                     "used: If X uses Y, then Y is a word.",
                     "signs: It is never true that X is signed and X is unsigned.",
                     "kind: W is unsigned.", "link: The balance uses w."):
            self.assertIn(line, precise.splitlines())

    def test_a_person_can_write_new_statements_in_precise_english(self):
        document, vocabulary = defi()
        precise = readings.render_precise(document, vocabulary)
        text = precise["text"] + "extra: U256 is an amount.\n"
        parsed = readings.parse_precise(text, precise["vocabulary"])
        self.assertEqual(parsed["facts"][-1], {"id": "extra", "kind": "type", "individual": "u256", "class": "Amount"})
        self.assertIn("NeedsWideArithmetic", classify_ontology(parsed)["types"]["swapBalance"])

    def test_unknown_or_malformed_sentences_are_refused_not_guessed(self):
        document, vocabulary = defi()
        precise = readings.render_precise(document, vocabulary)
        for line in ("extra: U256 is a big number.", "extra: Someone is an amount.", "U256 is an amount.",
                     "extra: If X is an amount then X needs wide arithmetic.", "extra: U256 is an amount",
                     "Individuals: the swap balance; nobody."):
            with self.subTest(line=line), self.assertRaises(NotationError):
                readings.parse_precise(precise["text"] + line + "\n", precise["vocabulary"])

    def test_a_sentence_that_reads_two_ways_is_refused(self):
        source = ('Ontology "two" version 1.\nClass "Big".\nClass "RedHeavy".\nClass "BigRed".\nClass "Heavy".\n'
                  'Individual "a".\nAxiom "r": every "Big" is "RedHeavy".\n')
        document = parse_ontology_cnl(source)
        vocabulary = {"schema": "zal.ontology-vocabulary/1", "properties": {}, "individuals": {"a": "a"},
                      "classes": {"Big": "is big", "RedHeavy": "red thing is heavy", "BigRed": "is big red thing",
                                  "Heavy": "is heavy"}}
        precise = readings.render_precise(document, vocabulary)
        with self.assertRaisesRegex(NotationError, "2 ways"):
            readings.parse_precise(precise["text"], precise["vocabulary"])

    def test_a_class_phrase_that_looks_like_a_link_is_refused_where_it_collides(self):
        source = ('Ontology "links" version 1.\nClass "LikesBob".\nProperty "likes".\nIndividual "alice".\n'
                  'Individual "bob".\nFact "f": "alice" is "LikesBob".\n')
        vocabulary = {"schema": "zal.ontology-vocabulary/1", "classes": {"LikesBob": "likes bob"},
                      "properties": {"likes": "{subject} likes {object}"},
                      "individuals": {"alice": "alice", "bob": "bob"}}
        precise = readings.render_precise(parse_ontology_cnl(source), vocabulary)
        with self.assertRaisesRegex(NotationError, "2 ways"):
            readings.parse_precise(precise["text"], precise["vocabulary"])

    def test_ambiguous_vocabularies_are_refused_when_loaded(self):
        document, vocabulary = defi()
        cases = [
            ("individuals", {"swapBalance": "the swap", "signedPnl": "the swap balance"}),  # one begins another
            ("individuals", {"swapBalance": "u256"}),  # shared with a default
            ("classes", {"Amount": "is full width"}),  # shared with another class
            ("individuals", {"swapBalance": "if needed"}),  # reserved first word
            ("classes", {"Amount": "is, an amount"}),  # punctuation
            ("properties", {"usesRepresentation": "{object} represents {subject}"}),  # subject must come first
            ("properties", {"usesRepresentation": "{subject} {object}"}),  # nothing between them
        ]
        for kind, change in cases:
            broken = copy.deepcopy(vocabulary)
            broken[kind].update(change)
            with self.subTest(change=change), self.assertRaises(NotationError):
                readings.vocabulary(document, broken)

    def round_trips(self, sources):
        for source in sources:
            document = parse_ontology_cnl(source)
            with self.subTest(ontology=document["id"]):
                precise = readings.render_precise(document)
                self.assertEqual(readings.parse_precise(precise["text"], precise["vocabulary"]), document)
                readings.readings(document)  # the bundle's own round-trip check passes too

    def test_names_that_look_like_placeholders_keep_their_meaning(self):
        # A quoted name that contains a placeholder is never substituted; one once became another subject.
        self.round_trips([
            'Ontology "braces" version 1.\nProperty "uses".\nIndividual "{object}".\nIndividual "c".\n'
            'Individual "d".\nFact "f": "{object}" relates by "uses" to "c".\n',
            'Ontology "template" version 1.\nClass "A".\nProperty "{subject}x{object}".\nIndividual "a".\n'
            'Individual "b".\nFact "f": "a" relates by "{subject}x{object}" to "b".\n',
        ])

    def test_names_that_differ_only_in_case_or_contain_then_are_read(self):
        # The notation accepts both; the readings once refused them.
        self.round_trips([
            'Ontology "case" version 1.\nClass "Red".\nClass "red".\nIndividual "a".\n'
            'Fact "f": "a" is "Red".\nFact "g": "a" is "red".\n',
            'Ontology "then" version 1.\nClass "A, then B".\nClass "C".\nIndividual "a".\n'
            'Axiom "r": if an individual is "A, then B", then it is "C".\n',
        ])

    def test_names_without_phrases_get_safe_defaults(self):
        table = readings.vocabulary(parse_ontology_cnl(FORMS))
        self.assertEqual(table["classes"]["NeedsCare"], "needs care")
        self.assertEqual(table["classes"]["Amount"], "is amount")
        self.assertEqual(table["properties"]["dependsOn"], "{subject} depends on {object}")
        source = 'Ontology "q" version 1.\nClass "A-b".\nClass "a b".\nIndividual "it".\n'
        table = readings.vocabulary(parse_ontology_cnl(source))
        self.assertEqual(sorted(table["classes"].values()), ['"A-b"', '"a b"'])  # colliding defaults are quoted
        self.assertEqual(table["individuals"]["it"], '"it"')  # a reserved word is quoted
        precise = readings.render_precise(parse_ontology_cnl(source))
        self.assertEqual(readings.parse_precise(precise["text"], precise["vocabulary"]), parse_ontology_cnl(source))


class Views(unittest.TestCase):
    def test_plain_reading_states_conclusions_with_their_reasons(self):
        document, vocabulary = defi()
        plain = readings.plain_reading(document, vocabulary)
        balance = next(item for item in plain["individuals"] if item["individual"] == "swapBalance")
        self.assertEqual([item["class"] for item in balance["stated"]], ["Amount"])
        wide = next(item for item in balance["concluded"] if item["class"] == "NeedsWideArithmetic")
        self.assertEqual(wide["rule"], "wide-requirement")
        self.assertEqual(wide["because"], ["it is an amount", "it is represented as u256", "u256 is full width"])
        self.assertTrue(balance["text"].startswith("The swap balance is an amount. It is represented as u256."))
        self.assertIn(readings.ABSENCE, plain["text"])
        self.assertEqual(plain["status"], "classified")

    def test_a_concluded_link_reads_as_a_conclusion_with_its_rule(self):
        plain = readings.plain_reading(parse_ontology_cnl(FORMS), FORMS_VOCABULARY)
        balance = next(item for item in plain["individuals"] if item["individual"] == "balance")
        self.assertEqual([link["property"] for link in balance["links"]], ["uses"])  # only the stated link
        depends = next(item for item in balance["concluded"] if item.get("property") == "dependsOn")
        self.assertEqual((depends["rule"], depends["because"]), ("uses-depends", ["it uses w"]))
        self.assertTrue(balance["text"].startswith("The balance uses w. So it depends on w at run time, because"))
        w = next(item for item in plain["individuals"] if item["individual"] == "w")
        self.assertLess(w["text"].index("is a word"), w["text"].index("is wide"))  # premises come first

    def test_an_incomplete_classification_is_said_plainly(self):
        document, vocabulary = defi()
        report = classify_ontology(document, max_work=40)
        self.assertEqual(report["status"], "incomplete")
        plain = readings.plain_reading(document, vocabulary, report)
        self.assertTrue(plain["notes"] and "stopped early" in plain["notes"][0])

    def test_explanation_is_a_numbered_chain_from_stated_facts(self):
        document, vocabulary = defi()
        chain = readings.explain(document, "swapBalance", "NeedsWideArithmetic", vocabulary)
        self.assertEqual(chain["status"], "explained")
        steps = chain["steps"]
        self.assertEqual([step["step"] for step in steps], list(range(1, len(steps) + 1)))
        self.assertEqual(steps[-1]["text"], "The swap balance needs wide arithmetic.")
        for step in steps:
            if step["basis"] == "concluded":
                self.assertTrue(all(earlier < step["step"] for earlier in step["from_steps"]))
        self.assertEqual({step["basis"] for step in steps}, {"stated", "concluded"})
        missing = readings.explain(document, "swapBalance", "NeedsSignedArithmetic", vocabulary)
        self.assertEqual((missing["status"], missing["steps"]), ("not-established", []))

    def test_diagram_draws_every_fact_once_and_flows_from_premises_to_conclusions(self):
        for document, vocabulary in (defi(), (parse_ontology_cnl(FORMS), FORMS_VOCABULARY)):
            with self.subTest(ontology=document["id"]):
                self.check_drawing(document, vocabulary)
        document, vocabulary = defi()
        drawing = readings.diagram(document, vocabulary)
        balance = next(panel for panel in drawing["panels"] if panel["individual"] == "swapBalance")
        wide = next(node for node in balance["nodes"] if node.get("class") == "NeedsWideArithmetic")
        sources = {edge["from"] for edge in balance["edges"] if edge["to"] == wide["id"]}
        labels = {node["label"] for node in balance["nodes"] if node["id"] in sources}
        self.assertEqual(labels, {"is an amount", "is represented as u256", "U256 is full width"})

    def check_drawing(self, document, vocabulary):
        drawing = readings.diagram(document, vocabulary)
        report = classify_ontology(document)
        proofs = {proof["fact"]: proof for proof in report["proofs"]}
        stated_links = sum(1 for fact in report["facts"]
                           if fact["kind"] == "property" and proofs[fact["id"]]["rule"] == "asserted")
        nodes = [node for panel in drawing["panels"] for node in panel["nodes"]]
        self.assertEqual(sum(1 for node in nodes if node["kind"] in ("stated", "concluded", "link")),
                         len(report["facts"]))  # every fact once: stated, a stated link, or concluded
        self.assertEqual(sum(1 for node in nodes if node["kind"] == "link"), stated_links)
        for panel in drawing["panels"]:
            columns = {node["id"]: node["column"] for node in panel["nodes"]}
            self.assertEqual([node["kind"] for node in panel["nodes"] if node["column"] == 0], ["individual"])
            for edge in panel["edges"]:
                self.assertLess(columns[edge["from"]], columns[edge["to"]])
                self.assertEqual(edge["kind"] == "because", bool(edge.get("rule")))
            for node in panel["nodes"]:
                self.assertEqual(node["kind"] == "concluded", bool(node.get("rule")))
                if node["kind"] == "external":
                    self.assertNotEqual(node["about"], panel["individual"])

    def test_formula_uses_description_logic_symbols(self):
        text = readings.render_formula(parse_ontology_cnl(FORMS))["text"]
        for line in ("[word-wide] Word ⊑ Wide", "[care] Amount ⊓ ∃uses.Wide ⊑ NeedsCare",
                     "[uses-depends] uses ⊑ dependsOn", "[users] ∃uses.⊤ ⊑ Amount", "[used] ⊤ ⊑ ∀uses.Word",
                     "[signs] Signed ⊓ Unsigned ⊑ ⊥", "[kind] Unsigned(w)", "[link] uses(balance, w)"):
            self.assertIn(line, text.splitlines())

    def test_meaning_ignores_order_but_not_content(self):
        document, _ = defi()
        shuffled = copy.deepcopy(document)
        shuffled["facts"].reverse()
        shuffled["classes"].reverse()
        self.assertTrue(readings.same_meaning(document, shuffled))
        changed = copy.deepcopy(document)
        changed["facts"][0]["class"] = "FullWidth"
        self.assertFalse(readings.same_meaning(document, changed))

    def test_readings_bundle_checks_its_own_round_trip(self):
        document, vocabulary = defi()
        value = readings.readings(document, vocabulary)
        self.assertEqual(value["notation"], render_ontology_cnl(document))
        self.assertEqual(value["authority"], "none")
        self.assertEqual({"formula", "precise", "plain", "diagram"} <= set(value), True)


class CommandLine(unittest.TestCase):
    def run_main(self, *arguments):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = readings.main(list(arguments))
        return code, out.getvalue()

    def test_precise_english_round_trips_through_the_command_line(self):
        import tempfile
        source, vocabulary = EXAMPLES / "defi_arithmetic.english.txt", EXAMPLES / "defi_arithmetic.vocabulary.json"
        code, precise = self.run_main("--source", str(source), "--vocabulary", str(vocabulary), "--rung", "precise")
        self.assertEqual(code, 0)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "precise.txt"
            path.write_text(precise)
            code, notation = self.run_main("--from-precise", "--source", str(path), "--vocabulary", str(vocabulary))
        self.assertEqual((code, notation), (0, source.read_text()))
        code, plain = self.run_main("--source", str(source), "--vocabulary", str(vocabulary))
        self.assertIn("So it needs wide arithmetic", plain)

    def test_refusals_exit_2_with_a_reason(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.txt"
            path.write_text("not an ontology\n")
            code, output = self.run_main("--source", str(path))
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(output)["status"], "refused")
            code, _ = self.run_main("--from-precise", "--source", str(path))  # no vocabulary
            self.assertEqual(code, 2)

    def test_precise_english_that_would_not_parse_back_is_refused_not_printed(self):
        from unittest.mock import patch
        source = EXAMPLES / "defi_arithmetic.english.txt"
        real = readings.render_precise

        def drifted(document, supplied=None):  # a rendering that names another individual
            value = real(document, supplied)
            return dict(value, text=value["text"].replace("Swap balance uses", "Signed pnl uses"))
        with patch.object(readings, "render_precise", side_effect=drifted):
            code, output = self.run_main("--source", str(source), "--rung", "precise")
            self.assertEqual((code, json.loads(output)["status"]), (2, "refused"))
            with self.assertRaises(NotationError):
                readings.readings(parse_ontology_cnl(source.read_text()))


TEMPLATE_BASE = '''Ontology "requests" version 1.
Class "Sequence".
Class "Graph".
Class "Integers".
Class "Sorted".
Class "NeedsSearch".
Individual "request".
Axiom "search": every "Sequence" is "NeedsSearch".
Fact "always": "request" is "Integers".
'''


def template():
    return {"schema": "zal.ontology-questions/1", "base": parse_ontology_cnl(TEMPLATE_BASE), "questions": [
        {"id": "shape", "ask": "What does it work on?", "choose": "one", "options": [
            {"id": "sequence", "label": "A sequence",
             "facts": [{"id": "shape", "kind": "type", "individual": "request", "class": "Sequence"}]},
            {"id": "graph", "label": "A graph",
             "facts": [{"id": "shape", "kind": "type", "individual": "request", "class": "Graph"}]},
            {"id": "unsure", "label": "Not sure", "facts": []}]},
        {"id": "extras", "ask": "Which also hold?", "choose": "any", "options": [
            {"id": "sorted", "label": "It is sorted",
             "facts": [{"id": "sorted", "kind": "type", "individual": "request", "class": "Sorted"}]}]}]}


class Questions(unittest.TestCase):
    def test_answers_compile_and_a_document_recovers_its_answers(self):
        for answers in ({"shape": "sequence", "extras": ["sorted"]}, {"shape": "graph", "extras": []},
                        {"shape": "unsure", "extras": []}):
            with self.subTest(answers=answers):
                document = readings.compile_answers(template(), answers)
                self.assertEqual(readings.recover_answers(template(), document), answers)
        document = readings.compile_answers(template(), {"shape": "sequence", "extras": []})
        self.assertIn("NeedsSearch", classify_ontology(document)["types"]["request"])

    def test_a_document_the_questions_cannot_express_is_refused(self):
        document = readings.compile_answers(template(), {"shape": "sequence", "extras": []})
        extra = copy.deepcopy(document)
        extra["facts"].append({"id": "more", "kind": "type", "individual": "request", "class": "Graph"})
        changed_base = copy.deepcopy(document)
        changed_base["facts"][0]["class"] = "Sorted"
        new_rule = copy.deepcopy(document)
        new_rule["axioms"].append({"id": "x", "kind": "subclass", "sub": "Graph", "super": "NeedsSearch"})
        for broken in (extra, changed_base, new_rule):
            with self.assertRaises(NotationError):
                readings.recover_answers(template(), broken)

    def test_bad_answers_and_templates_are_refused(self):
        for answers in ({"shape": "tree", "extras": []}, {"shape": "sequence"}, {"shape": ["sequence"], "extras": []},
                        {"shape": "sequence", "extras": ["sorted", "sorted"]}, {"shape": "sequence", "extras": [],
                                                                                "more": 1}):
            with self.subTest(answers=answers), self.assertRaises(NotationError):
                readings.compile_answers(template(), answers)
        clash = template()
        clash["questions"][1]["options"][0]["facts"][0]["id"] = "always"  # used by the base
        twice = template()
        twice["questions"][1]["options"].append(copy.deepcopy(twice["questions"][1]["options"][0]))
        twice["questions"][1]["options"][-1]["id"] = "again"  # choose-any options need distinct fact ids
        for broken in (clash, twice):
            with self.assertRaises(NotationError):
                readings.compile_answers(broken, {"shape": "sequence", "extras": []})

    def test_templates_whose_answers_could_not_be_recovered_are_refused(self):
        sequence = {"id": "shape", "kind": "type", "individual": "request", "class": "Sequence"}
        sorted_too = {"id": "sorted", "kind": "type", "individual": "request", "class": "Sorted"}
        shapes = [
            [{"id": "a", "label": "A", "facts": [sequence]}, {"id": "b", "label": "B", "facts": [sequence, sorted_too]}],
            [{"id": "a", "label": "A", "facts": [sequence]}, {"id": "b", "label": "B", "facts": [dict(sequence)]}],
            [{"id": "a", "label": "A", "facts": []}, {"id": "b", "label": "B", "facts": []}],
        ]
        for options in shapes:
            broken = template()
            broken["questions"][0]["options"] = options
            with self.subTest(options=[o["id"] for o in options]), self.assertRaises(NotationError):
                readings.compile_answers(broken, {"shape": "a", "extras": []})
        empty_any = template()
        empty_any["questions"][1]["options"].append({"id": "nothing", "label": "Nothing", "facts": []})
        with self.assertRaises(NotationError):
            readings.compile_answers(empty_any, {"shape": "sequence", "extras": []})

    def test_choose_one_options_that_share_a_fact_recover_their_answers(self):
        """Options of a choose-one question may share an identical fact without containing each other; a fact the
        chosen option states does not make another option partly stated, but a fact no chosen option explains does."""
        sequence = {"id": "shape", "kind": "type", "individual": "request", "class": "Sequence"}
        sorted_too = {"id": "order", "kind": "type", "individual": "request", "class": "Sorted"}
        graph_too = {"id": "size", "kind": "type", "individual": "request", "class": "Graph"}
        shared = template()
        shared["questions"][0]["options"] = [
            {"id": "big", "label": "Sorted sequence", "facts": [sequence, sorted_too]},
            {"id": "small", "label": "Sequence and graph", "facts": [dict(sequence), graph_too]}]
        readings.validate_template(shared)
        for answer in ("big", "small"):
            with self.subTest(answer=answer):
                answers = {"shape": answer, "extras": []}
                document = readings.compile_answers(shared, answers)
                self.assertEqual(readings.recover_answers(shared, document), answers)
        document = readings.compile_answers(shared, {"shape": "big", "extras": []})
        only_shared = copy.deepcopy(document)
        only_shared["facts"] = [fact for fact in only_shared["facts"] if fact["id"] != "order"]
        both = copy.deepcopy(document)
        both["facts"].append(dict(graph_too))
        for broken, reason in ((only_shared, "only partly stated"), (both, "exactly one option")):
            with self.subTest(reason=reason), self.assertRaisesRegex(NotationError, reason):
                readings.recover_answers(shared, broken)

    def test_questions_view_lists_options_and_the_answers_of_a_document(self):
        document = readings.compile_answers(template(), {"shape": "graph", "extras": ["sorted"]})
        view = readings.questions_view(template(), document)
        self.assertEqual(view["answers"], {"shape": "graph", "extras": ["sorted"]})
        self.assertEqual([option["id"] for option in view["questions"][0]["options"]], ["sequence", "graph", "unsure"])


if __name__ == "__main__":
    unittest.main()
