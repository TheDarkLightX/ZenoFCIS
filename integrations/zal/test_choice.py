"""The step-level "any" construct (finite any, ⋔) and its finite judge, opt-in profile zal/finite-fsm-choice/1.

A declared choice move at a rule outcome: the named chooser takes exactly one decision from the finite set the
predicate allows, each time the site is reached; `initially any` fixes one value for the run. Inside a declared
choice, determinacy is replaced by existence (M2), class (M3) and robustness (M4); outside, RW2's determinacy and
existence are unchanged. Every verdict here is finite checked on the declared domain, never proved.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import behavior2
import choice
import choice_surfaces

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE / "examples" / "choice"
BASELINE = json.loads((HERE / "test-data" / "choice-legacy-baseline.json").read_text())


def load(name):
    return choice.load(EXAMPLES / name)


def text(name):
    return (EXAMPLES / name).read_text()


def x(state, event, variables=None, **context):
    return {"state": state, "variables": dict(variables or {}), "event": event, "context": context}


B12 = x("open", "settle", {"paid": 0}, ask=1, bid=2)


def decisions(model, site, where):
    return sorted(d["label"] for d in choice.answers(model, site, **where))


# --------------------------------------------------------------------------------------------- judge test 1
class LegacyBytesTests(unittest.TestCase):
    """J1: preserve legacy check bytes through the source-bound version change."""

    def test_legacy_check_bytes_match_after_recomputing_the_checker_identity(self):
        import workflow
        checker = workflow.checker_identity()
        self.assertEqual(checker, workflow._disk_checker_identity())
        self.assertNotEqual(checker, BASELINE["checker_identity"])
        actual = f'  "checker": "{checker}",\n'.encode()
        original = f'  "checker": "{BASELINE["checker_identity"]}",\n'.encode()
        for name, expected in BASELINE["fixtures"].items():
            run = subprocess.run([sys.executable, "-B", str(HERE / "run.py"), "check", str(HERE / "examples" / name)],
                                 capture_output=True, cwd=HERE)
            self.assertEqual(run.returncode, expected["exit"], name)
            self.assertEqual(json.loads(run.stdout)["checker"], checker, name)
            self.assertEqual(run.stdout.count(actual), 1, name)
            self.assertEqual(hashlib.sha256(run.stdout.replace(actual, original, 1)).hexdigest(),
                             expected["stdout_sha256"], name)
            self.assertEqual(hashlib.sha256(run.stderr).hexdigest(), expected["stderr_sha256"], name)

    def test_legacy_parsers_refuse_the_choice_header(self):
        for parse in (behavior2.parse, behavior2.parse_any):
            with self.assertRaises(Exception):
                parse(text("auction.zal"))

    def test_equal_output_overlap_is_still_refused_with_both_rule_ids(self):
        source = text("auction.zal").replace(
            "rule no_cross: open + settle [bid < ask] -> reject no_crossing unchanged;",
            "rule no_cross: open + settle [bid < ask] -> reject no_crossing unchanged;\n"
            "rule no_cross_again: open + settle [bid < ask] -> reject no_crossing unchanged;")
        report = choice.check(choice.parse(source))
        record = report["obligations"]["determinacy"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(sorted(item["rule"] for item in record["decisions"]), ["no_cross", "no_cross_again"])
        self.assertEqual(record["distinct_outcomes"], 1)
        self.assertEqual(report["status"], "counterexample")
        self.assertEqual(report["obligation"], "determinacy")

    def test_a_choice_site_overlapping_an_ordinary_rule_is_refused(self):
        source = text("auction.zal").replace("[bid < ask] -> reject", "[bid <= ask] -> reject")
        record = choice.check(choice.parse(source))["obligations"]["determinacy"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(sorted(item["rule"] for item in record["decisions"]), ["clear", "no_cross"])
        self.assertEqual(record["witness"]["context"]["ask"], record["witness"]["context"]["bid"])
        self.assertEqual(choice.check(load("auction.zal"))["obligations"]["determinacy"]["status"], "holds")

    def test_same_rows_under_system_caller_and_plain_input_give_three_keys(self):
        system = load("auction_price.zal")
        caller = choice.parse(text("auction_price.zal").replace("any[system]", "any[caller]"))
        plain = behavior2.parse(text("auction_price.zal").replace("zal 3 choice;", "zal 3;")
                                .replace("input bid in 0..=2;", "input bid in 0..=2;\ninput price in 0..=2;")
                                .replace("] -> any[system] price in 0..=2 where ask <= price & price <= bid: accept",
                                         " & ask <= price & price <= bid] -> accept")
                                .replace("policy lowest for clear: least;\n", ""))
        keys = {choice.relation_key(system), choice.relation_key(caller), choice.relation_key(plain)}
        self.assertEqual(len(keys), 3)
        self.assertEqual(choice.relation_key(system), choice.relation_key(load("auction_price.zal")))
        report = choice.diff(system, caller)
        self.assertEqual(report["interface"], [{"site": "clear", "field": "chooser", "before": "system",
                                                "after": "caller"}])
        self.assertEqual(report["relation"]["comparison"], "unchanged")

    def test_per_input_fixed_is_refused_by_name(self):
        with self.assertRaises(choice.ChoiceRefusal) as caught:
            choice.parse(text("auction.zal").replace("any[system]", "any[system, fixed]"))
        self.assertEqual(caught.exception.code, "choice-per-input-fixed")


# --------------------------------------------------------------------------------------------- the construct
class ConstructTests(unittest.TestCase):

    def test_symbolic_and_controlled_english_build_the_same_value(self):
        for name in sorted(p.name for p in EXAMPLES.glob("*.zal")):
            if not text(name).startswith("zal 3 choice;"):
                continue
            model = load(name)
            english = model.render(True)
            again = choice.parse(english, "english")
            self.assertEqual(again.data(), model.data(), name)
            self.assertEqual(choice.parse(model.render()).data(), model.data(), name)
            self.assertIn(choice.CHOICE_PHRASE, english, name)

    def test_single_field_shorthand_desugars_to_the_whole_decision_relation(self):
        self.assertEqual(choice.relation_key(load("auction.zal")), choice.relation_key(load("auction_price.zal")))
        full = [{k: v for k, v in d.items() if k != "label"} for d in choice.answers(load("auction.zal"), "clear", **B12)]
        short = [{k: v for k, v in d.items() if k != "label"}
                 for d in choice.answers(load("auction_price.zal"), "clear", **B12)]
        self.assertEqual(full, short)

    def test_site_chooser_and_lifetime_are_stored(self):
        model = load("auction.zal")
        site = model.site("clear")
        self.assertEqual((site.id, site.chooser, site.lifetime, site.form), ("clear", "system", "fresh", "catalog"))
        fixed = load("hub_initially.zal").initial_choices[0]
        self.assertEqual((fixed.name, fixed.chooser, fixed.lifetime), ("side", "system", "run"))
        self.assertEqual(load("game_fresh.zal").site("go").chooser, "router")
        self.assertNotIn("policies", model.data())
        self.assertEqual(model.revision, choice.parse(text("auction.zal").replace(": first;", ": last;")).revision)

    def test_refusals_by_name(self):
        cases = {
            "choice-bare-any": text("auction.zal").replace("any[system] d", "any d"),
            "choice-missing-chooser": text("auction.zal").replace("any[system]", "any[]"),
            "choice-per-input-fixed": text("auction.zal").replace("any[system]", "any[system, fixed]"),
            "choice-without-site": text("auction.zal") + "require free: any[system] d in quotes where true;\n",
            "choice-unbounded": text("auction.zal").replace("any[system]", "any_unbounded[system]"),
            "choice-unknown-chooser": text("auction.zal").replace("any[system]", "any[nobody]"),
            "choice-policy-unknown-site": text("auction.zal") + "policy stray for nowhere: first;\n",
        }
        for code, source in cases.items():
            with self.assertRaises(choice.ChoiceRefusal, msg=code) as caught:
                choice.parse(source)
            self.assertEqual(caught.exception.code, code)
        with self.assertRaises(choice.ChoiceRefusal) as caught:
            choice.parse(text("auction.zal").replace("where ask", "where ⊛ ask"))
        self.assertEqual(caught.exception.code, "choice-unbounded")

    def test_glyph_and_phrase_are_single_constants(self):
        self.assertEqual(choice.CHOICE_GLYPH, "⋔")
        self.assertEqual(choice.UNBOUNDED_GLYPH, "⊛")
        self.assertIn(choice.CHOICE_PHRASE, ("chooses any one", "may choose any one"))
        surfaces = choice_surfaces.render_surfaces(load("auction.zal"), "clear", **B12)
        self.assertIn(choice.CHOICE_GLYPH, surfaces["formula"])
        self.assertIn(choice.CHOICE_PHRASE, surfaces["english"])


# --------------------------------------------------------------------------------------------- judge test 2
class AuctionFanTests(unittest.TestCase):
    """The exact auction fan on b12 (ask 1, bid 2): {q1, q2}, through every surface."""

    def test_answer_set_at_b12_is_exactly_q1_q2(self):
        self.assertEqual(decisions(load("auction.zal"), "clear", B12), ["q1", "q2"])

    def test_every_surface_parses_back_to_the_same_tagged_relation(self):
        model = load("auction.zal")
        expected = choice_surfaces.tagged_relation(model, "clear", **B12)
        self.assertEqual([d["label"] for d in expected["decisions"]], ["q1", "q2"])
        self.assertEqual((expected["site"], expected["chooser"], expected["lifetime"]), ("clear", "system", "fresh"))
        surfaces = choice_surfaces.render_surfaces(model, "clear", **B12)
        for kind in ("formula", "typed", "english"):
            got = choice_surfaces.parse_surface(model, kind, surfaces[kind], **B12)
            self.assertEqual(got, expected, kind)
        got = choice_surfaces.parse_surface(model, "diagram", surfaces["diagram"], rows=surfaces["rows"], **B12)
        self.assertEqual(got, expected)

    def test_a_changed_surface_gives_a_distinguishing_relation(self):
        model = load("auction.zal")
        expected = choice_surfaces.tagged_relation(model, "clear", **B12)
        surfaces = choice_surfaces.render_surfaces(model, "clear", **B12)
        # The caller's verb follows the chooser (ChooserVerbTests): the changed sentence says "may choose".
        caller = choice_surfaces.parse_surface(
            model, "english", surfaces["english"].replace("the system chooses any one", "the caller may choose any one"), **B12)
        self.assertEqual(caller["chooser"], "caller")
        self.assertNotEqual(caller, expected)
        lines = surfaces["diagram"].splitlines()
        dropped = "\n".join(line for line in lines if "q1" not in line).replace("├", "└")
        with self.assertRaises(choice.ChoiceRefusal) as caught:
            choice_surfaces.parse_surface(model, "diagram", dropped, rows=surfaces["rows"], **B12)
        self.assertEqual(caught.exception.code, "diagram-row-mismatch")
        narrowed = choice_surfaces.parse_surface(model, "formula", surfaces["formula"].replace("≤ bid(x)", "< bid(x)"), **B12)
        self.assertEqual([d["label"] for d in narrowed["decisions"]], ["q1"])

    def test_singleton_empty_inactive_and_mixed_rows(self):
        model = load("auction.zal")
        self.assertEqual(decisions(model, "clear", x("open", "settle", {"paid": 0}, ask=2, bid=2)), ["q2"])
        inactive = choice.decide_all(model, **x("open", "settle", {"paid": 0}, ask=2, bid=1))
        self.assertEqual(inactive["site"], None)
        self.assertEqual([(d["class"], d["reason"]) for d in inactive["decisions"]], [("Reject", "no_crossing")])
        empty = choice.parse(text("auction.zal").replace("[ask <= bid] -> any", "[true] -> any")
                             .replace("rule no_cross: open + settle [bid < ask] -> reject no_crossing unchanged;\n", ""))
        record = choice.check(empty)["obligations"]["existence"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["site"], "clear")
        self.assertEqual(record["kind"], "empty-active-choice")
        self.assertGreater(record["witness"]["context"]["ask"], record["witness"]["context"]["bid"])
        self.assertEqual(record["candidates_tried"], ["q0", "q1", "q2"])
        mixed_source = text("auction.zal").replace(
            "decision q2 in quotes: accept cleared, paid = 2;",
            "decision q2 in quotes: accept cleared, paid = 2;\ndecision q_bad in quotes: reject invalid_price unchanged;")
        record = choice.check(choice.parse(mixed_source))["obligations"]["class"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(sorted({record["accept"]["class"], record["reject"]["class"]}), ["Accept", "Reject"])
        declared = choice.parse(mixed_source.replace("<= bid;", "<= bid, mixed;", 1))
        self.assertEqual(choice.check(declared)["obligations"]["class"]["status"], "holds")


# --------------------------------------------------------------------------------------------- judge test 3
class RobustnessTests(unittest.TestCase):
    """M4: every law on every run (fresh) or every choice function (initially any)."""

    def test_hub_deadline_fresh_fails_on_the_run_h_l_h_r(self):
        report = choice.check(load("hub_fresh.zal"))
        self.assertEqual(report["status"], "counterexample")
        self.assertEqual(report["obligation"], "robustness")
        record = report["obligations"]["robustness"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["law"], "return_left")
        trace = [(s["state"], s["outcome"]["state"]) for s in record["witness"]["trace"]]
        self.assertEqual(trace, [("hub", "left"), ("left", "hub"), ("hub", "right")])

    def test_hub_deadline_each_fixed_choice_passes(self):
        report = choice.check(load("hub_initially.zal"))
        self.assertEqual(report["status"], "pass-with-scope")
        record = report["obligations"]["robustness"]
        self.assertEqual(record["status"], "holds")
        self.assertEqual(record["choice_functions"], [{"side": 0}, {"side": 1}])
        for policy in ("go_left", "go_right"):
            self.assertEqual(choice.check(load("hub_fresh.zal"), policy=policy)["status"], "pass-with-scope", policy)

    def test_recurrence_game_fresh_wins_each_fixed_loses(self):
        fresh = choice.check(load("game_fresh.zal"))
        self.assertEqual(fresh["status"], "pass-with-scope")
        self.assertEqual(fresh["properties"]["visit_both"]["initial_wins"], True)
        fixed = choice.check(load("game_initially.zal"))
        self.assertEqual(fixed["status"], "counterexample")
        record = fixed["obligations"]["robustness"]
        self.assertEqual(record["law"], "visit_both")
        self.assertEqual(record["losing_choice_functions"], [{"side": 0}, {"side": 1}])

    def test_a_system_choice_belongs_to_the_opponent_in_a_game(self):
        report = choice.check(choice.parse(text("game_fresh.zal").replace("any[router]", "any[system]")))
        self.assertEqual(report["status"], "counterexample")
        self.assertEqual(report["obligations"]["robustness"]["law"], "visit_both")

    DEADLINE = "property reach_right: router can force within 2 (state == right);"

    def test_deadline_game_with_a_forcing_player_choice_is_refused_by_name(self):
        source = text("game_fresh.zal").replace(text("game_fresh.zal").splitlines()[-1], self.DEADLINE)
        with self.assertRaises(choice.ChoiceRefusal) as caught:
            choice.check(choice.parse(source))
        self.assertEqual(caught.exception.code, "choice-deadline-game")

    def test_deadline_games_the_solvers_support_are_solved(self):
        opponent = text("game_fresh.zal").replace(text("game_fresh.zal").splitlines()[-1], self.DEADLINE)
        report = choice.check(choice.parse(opponent.replace("any[router]", "any[system]")))
        self.assertEqual(report["status"], "counterexample")
        self.assertEqual(report["obligations"]["robustness"]["law"], "reach_right")
        fixed = text("game_initially.zal").replace(text("game_initially.zal").splitlines()[-1], self.DEADLINE)
        report = choice.check(choice.parse(fixed))
        self.assertEqual(report["status"], "pass-with-scope")
        self.assertEqual(report["properties"]["reach_right"]["quantifier"], "exists")

    def test_pay_the_ask_fails_on_the_free_auction_and_passes_the_forced_twin(self):
        law = "require pays_the_ask: (state == open & state' == cleared) => paid' == ask;\n"
        free = choice.check(choice.parse(text("auction.zal") + law))
        record = free["obligations"]["robustness"]
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["law"], "pays_the_ask")
        step = record["witness"]["step"]
        self.assertGreater(step["outcome"]["variables"]["paid"], step["context"]["ask"])
        self.assertEqual(record["witness"]["choice"]["site"], "clear")
        forced = choice.check(choice.parse(text("auction.zal").replace("where ask <= paid' & paid' <= bid",
                                                                      "where paid' == ask") + law))
        self.assertEqual(forced["obligations"]["robustness"]["status"], "holds")
        self.assertEqual(forced["status"], "pass-with-scope")

    def test_caller_ownership_honours_q2_and_system_policy_takes_q1(self):
        caller = choice.parse(text("auction.zal").replace("any[system]", "any[caller]").replace(
            "policy lowest for clear: first;\n", ""))
        lowered = choice.lower(caller)
        honoured = choice.dispatch(lowered, "clear", "q2", **B12)
        self.assertEqual((honoured["class"], honoured["variables"]["paid"]), ("Accept", 2))
        system = choice.lower(load("auction.zal"), policy="lowest")
        selected = choice.select(system, "clear", **B12)
        self.assertEqual(selected["label"], "q1")


# --------------------------------------------------------------------------------------------- judge test 4
class LoweringReplayTests(unittest.TestCase):
    """M7 and M8: the selector stays in A(x); the receipt binds the choice and the policy; replay uses the pin."""

    def setUp(self):
        self.model = load("auction.zal")
        self.table = choice.selector_table(self.model, "lowest")

    def swapped(self, label):
        rows = [dict(row) for row in self.table["rows"]]
        for row in rows:
            if row["input"] == B12:
                row["label"] = label
        return choice.with_rows(self.table, rows)

    def test_selector_row_swapped_to_an_ineligible_quote_fails_membership(self):
        self.assertEqual(choice.lowering_check(self.model, self.table)["status"], "holds")
        record = choice.lowering_check(self.model, self.swapped("q0"))
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["kind"], "outside-answer-set")
        self.assertEqual((record["witness"], record["selected"]), (B12, "q0"))
        self.assertEqual(record["allowed"], ["q1", "q2"])
        with self.assertRaises(choice.ChoiceRefusal) as caught:
            choice.lower(self.model, table=self.swapped("q0"))
        self.assertEqual(caught.exception.code, "lowering-refuted")

    def test_receipt_with_a_different_eligible_quote_disagrees_on_replay(self):
        receipt = choice.receipt(self.model, self.table, **B12)
        self.assertEqual((receipt["site"], receipt["chosen"]["label"], receipt["policy"]["name"]), ("clear", "q1", "lowest"))
        self.assertEqual(choice.replay(self.model, receipt, self.table)["status"], "replayed")
        tampered = json.loads(json.dumps(receipt))
        tampered["chosen"]["label"] = "q2"
        tampered["decision"]["variables"]["paid"] = 2
        result = choice.replay(self.model, tampered, self.table)
        self.assertEqual(result["status"], "replay-disagreement")
        self.assertEqual((result["stored"], result["regenerated"]), ("q2", "q1"))
        outside = json.loads(json.dumps(receipt))
        outside["chosen"]["label"] = "q0"
        self.assertEqual(choice.replay(self.model, outside, self.table)["status"], "membership-failure")

    def test_faithful_historical_build_replays_after_a_policy_upgrade(self):
        receipt = choice.receipt(self.model, self.table, **B12)
        upgraded = choice.parse(text("auction.zal").replace("policy lowest for clear: first;",
                                                            "policy lowest for clear: last;"))
        self.assertEqual(upgraded.revision, self.model.revision)
        self.assertEqual(choice.replay(upgraded, receipt, self.table)["status"], "replayed")
        result = choice.replay(upgraded, receipt, choice.selector_table(upgraded, "lowest"))
        self.assertEqual(result["status"], "pin-mismatch")
        self.assertEqual(result["pin"], "policy")

    def test_the_core_refuses_a_value_outside_the_answer_set(self):
        lowered = choice.lower(self.model, policy="lowest")
        refused = choice.dispatch(lowered, "clear", "q0", **B12)
        self.assertEqual((refused["class"], refused["reason"]), ("Reject", choice.NOT_ALLOWED))
        accepted = choice.dispatch(lowered, "clear", "q2", **B12)
        self.assertEqual(accepted["variables"]["paid"], 2)
        self.assertEqual(lowered["obligations"]["lowering"]["status"], "holds")

    def test_lowering_produces_a_contract_with_a_checked_command_field(self):
        lowered = choice.lower(self.model, policy="lowest")
        files = lowered["files"]
        self.assertIn("field 166 101 input_choice_clear", files["project.zeno"])
        self.assertIn(f"refused_{choice.NOT_ALLOWED}", files["project.zeno"])
        source_map = json.loads(files["zal-source-map.json"])
        self.assertEqual(source_map["bindings"]["choice_clear"]["root"], "command")
        pins = json.loads(files["zal-choice-policy.json"])
        self.assertEqual(pins["policies"]["clear"]["name"], "lowest")
        self.assertEqual(pins["policies"]["clear"]["table_digest"], self.table["digest"])
        self.assertEqual(pins["statement_revision"], self.model.revision)

    def test_lowering_a_system_choice_needs_a_named_policy(self):
        bare = choice.parse(text("auction.zal").replace("policy lowest for clear: first;\n", ""))
        self.assertEqual(choice.check(bare)["status"], "pass-with-scope")
        with self.assertRaises(choice.ChoiceRefusal) as caught:
            choice.lower(bare)
        self.assertEqual(caught.exception.code, "choice-policy-missing")

    def test_a_policy_term_outside_the_answer_set_fails_membership(self):
        model = choice.parse(text("auction_price.zal") + "policy bump for clear: value ask + 1;\n")
        record = choice.lowering_check(model, choice.selector_table(model, "bump"))
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["witness"]["context"]["ask"], record["witness"]["context"]["bid"])

    def test_two_run_law_holds_on_the_statement_and_fails_for_the_echo_policy(self):
        model = load("hidden.zal")
        self.assertEqual(choice.check(model)["obligations"]["two_run"]["status"], "holds")
        constant = choice.lower(model, policy="constant")
        self.assertEqual(constant["obligations"]["two_run"]["status"], "holds")
        with self.assertRaises(choice.ChoiceRefusal) as caught:
            choice.lower(model, policy="echo")
        self.assertEqual(caught.exception.code, "lowering-refuted")
        record = choice.two_run(model, choice.selector_table(model, "echo"))
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["secret"], "h")
        self.assertEqual({h: [d["variables"]["out"] for d in found] for h, found in record["observations"].items()},
                         {"0": [0], "1": [1]})
        self.assertEqual(choice.lowering_check(model, choice.selector_table(model, "echo"))["status"], "holds")


# --------------------------------------------------------------------------------------------- judge test 5
class DiffTests(unittest.TestCase):
    """M6: relation, chooser, lifetime and policy reported separately."""

    BOUNDED = "where ask <= paid' & paid' <= bid & paid' <= ask + 1"

    def test_narrowing_with_no_selected_row_changed(self):
        wide = load("auction.zal")
        narrow = choice.parse(text("auction.zal").replace("where ask <= paid' & paid' <= bid", self.BOUNDED))
        report = choice.diff(wide, narrow)
        self.assertEqual(report["relation"]["comparison"], "narrowed")
        self.assertEqual(report["relation"]["removed"], [{"input": x("open", "settle", {"paid": paid}, ask=0, bid=2),
                                                         "site": "clear", "label": "q2"} for paid in range(3)])
        self.assertEqual(report["relation"]["added"], [])
        self.assertEqual(report["policy"]["selected_rows_changed"], [])
        widened = choice.diff(narrow, wide)
        self.assertEqual(widened["relation"]["comparison"], "widened")
        self.assertEqual(widened["relation"]["added"], report["relation"]["removed"])

    def test_policy_only_change_is_reported_as_policy(self):
        old = load("auction.zal")
        new = choice.parse(text("auction.zal").replace(": first;", ": last;"))
        report = choice.diff(old, new)
        self.assertEqual(report["relation"]["comparison"], "unchanged")
        self.assertEqual(report["interface"], [])
        self.assertTrue(report["policy"]["changed"])
        changed = {json.dumps(row["input"], sort_keys=True): (row["before"], row["after"])
                   for row in report["policy"]["selected_rows_changed"]}
        self.assertEqual(changed[json.dumps(B12, sort_keys=True)], ("q1", "q2"))

    def test_reordered_candidates_change_nothing(self):
        source = text("auction.zal")
        lines = source.splitlines()
        q = [line for line in lines if line.startswith("decision ")]
        reordered = "\n".join(line for line in lines if not line.startswith("decision ")).replace(
            "catalog quotes: quote;", "catalog quotes: quote;\n" + "\n".join(reversed(q))) + "\n"
        report = choice.diff(load("auction.zal"), choice.parse(reordered))
        self.assertEqual(report["relation"]["comparison"], "unchanged")
        self.assertEqual(report["policy"]["selected_rows_changed"], [])

    def test_selected_rows_compare_decisions_not_labels(self):
        report = choice.diff(load("auction.zal"), load("auction_price.zal"))
        self.assertEqual(report["relation"]["comparison"], "unchanged")
        self.assertEqual(report["policy"]["selected_rows_changed"], [])

    def test_lifetime_change_is_an_interface_change(self):
        fresh = load("hub_fresh.zal")
        fixed = load("hub_initially.zal")
        report = choice.diff(fresh, fixed)
        fields = {(item["site"], item["field"]) for item in report["interface"]}
        self.assertIn(("go", "site"), fields)
        self.assertIn(("side", "lifetime"), fields)


# --------------------------------------------------------------------------------------------- M5
class CompositionTests(unittest.TestCase):

    def test_decoder_works_for_every_target_answer(self):
        record = choice.compose(load("u5_target.zal"), behavior2.parse(text("u5_decoder.zal")), event="decode")
        self.assertEqual(record["status"], "holds")
        self.assertEqual(record["intermediate_answers"], 2)

    def test_broken_decoder_is_refuted_at_the_answer_it_breaks(self):
        record = choice.compose(load("u5_target.zal"), behavior2.parse(text("u5_decoder_broken.zal")), event="decode")
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["kind"], "continuation-law")
        self.assertEqual(record["intermediate"]["variables"]["z"], -1)

    def test_stuck_continuation_is_refuted_even_when_the_union_is_nonempty(self):
        stuck = behavior2.parse(text("u5_decoder.zal").replace(
            "rule decode_negative: answered + decode [z < 0] -> accept decoded, out = 0 - z - 1;",
            "rule decode_negative: answered + decode [z < 0] -> accept decoded, out = 0 - z + 1;"))
        record = choice.compose(load("u5_target.zal"), stuck, event="decode")
        self.assertEqual(record["status"], "refuted")
        self.assertEqual(record["kind"], "no-continuation")
        self.assertEqual(record["intermediate"]["variables"]["z"], -1)


# --------------------------------------------------------------------------------------------- U1 to U5
class UseCaseTests(unittest.TestCase):
    """S5 section 2, each stated without an invented tie-break and judged with its exact answer set."""

    def test_u1_allocation_any_vault_with_room(self):
        model = load("u1_vaults.zal")
        both = x("open", "deposit", {"used_l": 0, "used_r": 0})
        self.assertEqual(decisions(model, "place", both), ["credit_l", "credit_r"])
        self.assertEqual(decisions(model, "place", x("open", "deposit", {"used_l": 1, "used_r": 0})), ["credit_r"])
        self.assertEqual(choice.check(model)["status"], "pass-with-scope")

    def test_u2_auction_any_clearing_price(self):
        model = load("auction_price.zal")
        self.assertEqual(decisions(model, "clear", x("open", "settle", {"paid": 0}, ask=0, bid=2)),
                         ["price=0", "price=1", "price=2"])
        self.assertEqual(choice.check(model)["status"], "pass-with-scope")

    def test_u3_search_any_valid_completion(self):
        model = load("u3_cells.zal")
        self.assertEqual(decisions(model, "complete", x("unsolved", "solve", {"a": 0, "b": 0})), ["c01", "c10"])
        self.assertEqual(choice.check(model)["status"], "pass-with-scope")

    def test_u4_wording_any_approved_text_one_reason(self):
        model = load("u4_wording.zal")
        found = choice.answers(model, "refuse", **x("open", "withdraw", amount=2))
        self.assertEqual([(d["class"], d["reason"], d["state"], d["returned"]) for d in found],
                         [("Reject", "over_limit", "open", {"wording": 1}), ("Reject", "over_limit", "open", {"wording": 2})])
        self.assertEqual(choice.check(model)["status"], "pass-with-scope")

    def test_u5_shift_any_valid_intermediate_answer(self):
        model = load("u5_target.zal")
        self.assertEqual(decisions(model, "respond", x("start", "solve", {"z": 0})), ["answer=-1", "answer=1"])
        self.assertEqual(choice.compose(model, behavior2.parse(text("u5_decoder.zal")), event="decode")["status"], "holds")


# --------------------------------------------------------------------------------------------- surface controls
class SurfaceControlTests(unittest.TestCase):
    """The owner's open choices are one constant each; the choice sentence never collides with ∀ or ∃."""

    def test_the_may_phrase_and_another_glyph_change_every_surface_at_once(self):
        saved = (choice.CHOICE_PHRASE, choice.CHOICE_GLYPH)
        try:
            choice.CHOICE_PHRASE, choice.CHOICE_GLYPH = "may choose any one", "⑂"
            model = choice.parse(text("auction.zal"))
            self.assertEqual(choice.parse(model.render(True), "english").data(), model.data())
            surfaces = choice_surfaces.render_surfaces(model, "clear", **B12)
            self.assertIn("may choose any one", surfaces["english"])
            self.assertIn("⑂", surfaces["formula"])
            expected = choice_surfaces.tagged_relation(model, "clear", **B12)
            for kind in ("formula", "english"):
                self.assertEqual(choice_surfaces.parse_surface(model, kind, surfaces[kind], **B12), expected, kind)
        finally:
            choice.CHOICE_PHRASE, choice.CHOICE_GLYPH = saved
        old = choice_surfaces.render_surfaces(load("auction.zal"), "clear", **B12)["english"]
        with self.assertRaises(choice.ChoiceRefusal):
            choice_surfaces.parse_surface(load("auction.zal"), "english", old.replace("chooses", "may choose"), **B12)

    def test_finite_and_unbounded_spellings_are_one_constant_each(self):
        self.assertEqual((choice.CHOICE_GLYPH, choice.TYPED_KEYWORD), ("⋔", "any"))
        self.assertEqual((choice.UNBOUNDED_GLYPH, choice.UNBOUNDED_KEYWORD), ("⊛", "any_unbounded"))
        for source in (text("auction.zal").replace("any[system]", "any_unbounded[system]"),
                       text("hub_initially.zal").replace("initially any[system]", "initially any_unbounded[system]"),
                       text("auction.zal").replace("where ask", "where ⊛ ask")):
            with self.assertRaises(choice.ChoiceRefusal) as caught:
                choice.parse(source)
            self.assertEqual(caught.exception.code, "choice-unbounded")
            self.assertIn("unbounded choice needs a proof route", str(caught.exception))
        saved = choice.TYPED_KEYWORD
        try:
            choice.TYPED_KEYWORD = "pick"
            for name in ("auction.zal", "hub_initially.zal"):
                renamed = text(name).replace("any[", "pick[")
                model = choice.parse(renamed)
                self.assertEqual(model.render(), choice.parse(model.render()).render(), name)
                self.assertIn("pick[", model.render(), name)
            surfaces = choice_surfaces.render_surfaces(choice.parse(text("auction.zal").replace("any[", "pick[")),
                                                       "clear", **B12)
            self.assertIn("-> pick[system]", surfaces["typed"])
        finally:
            choice.TYPED_KEYWORD = saved

    def test_choice_sentences_and_quantifier_sentences_never_share_a_text(self):
        import ladder
        model = load("auction.zal")
        site = model.site("clear")
        ctx = choice_surfaces.context(model, site)
        body = choice_surfaces._tree(site.where, site)
        quantified = [("forall", "x", "Inputs", (binder, "d", "Quotes", body)) for binder in ("forall", "exists")]
        readings = {ladder.render(tree, rung, ctx) for tree in quantified for rung in ("precise", "intuitive", "plain")}
        self.assertFalse(any(" any" in reading.lower() for reading in readings), readings)
        texts = set()
        for chooser in ("system", "caller"):
            variant = choice.parse(text("auction.zal").replace("any[system]", f"any[{chooser}]"))
            sentence = choice_surfaces.render_surfaces(variant, "clear", **B12)["english"]
            texts.add(sentence)
            with self.assertRaises(ladder.Refusal):
                ladder.parse(sentence, "precise", ctx)
        self.assertEqual(len(texts), 2)
        self.assertFalse(texts & readings)
        for reading in readings:
            with self.assertRaises(choice.ChoiceRefusal):
                choice_surfaces.parse_surface(model, "english", reading, **B12)

    def test_the_lowered_reference_table_refuses_outside_values(self):
        lowered = choice.lower(load("auction.zal"), policy="lowest")
        rows = [line for line in lowered["files"]["tests/zal-authority-examples.txt"].splitlines()
                if line.split(" | ")[0].split()[:3] == ["151", "0", "120"] and line.split(" | ")[0].split()[4:] == ["1", "2"]]
        self.assertEqual(sorted(rows), ["151 0 120 0 1 2 | reject 200 151 0 | -",
                                        "151 0 120 1 1 2 | accept - 150 1 | -",
                                        "151 0 120 2 1 2 | accept - 150 2 | -"])


# --------------------------------------------------------------------------------------------- the record
class ObligationRecordTests(unittest.TestCase):

    def test_every_check_names_its_obligations_with_scope(self):
        report = choice.check(load("auction.zal"))
        obligations = report["obligations"]
        self.assertEqual(obligations["schema"], choice.OBLIGATIONS_SCHEMA)
        self.assertEqual(obligations["scope"], "finite checked on the declared domain")
        for name in ("determinacy", "existence", "class", "robustness", "two_run"):
            self.assertIn(obligations[name]["status"], ("holds", "refuted", "not-applicable"), name)
            self.assertIn("meaning", obligations[name], name)
        # open x paid 0..2 x the six (ask, bid) pairs with ask <= bid
        self.assertEqual(obligations["existence"]["active_inputs"], 18)
        self.assertEqual(report["profile"], choice.PROFILE)

    def test_cli_check_exit_codes(self):
        ok = subprocess.run([sys.executable, "-B", str(HERE / "choice.py"), "check", str(EXAMPLES / "auction.zal")],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["status"], "pass-with-scope")
        bad = subprocess.run([sys.executable, "-B", str(HERE / "choice.py"), "check", str(EXAMPLES / "hub_fresh.zal")],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1, bad.stderr)


# --------------------------------------------------------------------------------------------- the verb follows the chooser
class ChooserVerbTests(unittest.TestCase):
    """Accepted default (lead, 2026-11-18): the caller is given a permission, "may choose any one"; the system and
    players take a value, "chooses any one". Each sentence parses back; the other verb is refused by name."""

    CALLER = text("auction.zal").replace("any[system]", "any[caller]")

    def test_the_verb_follows_the_chooser_and_parses_back(self):
        cases = ((self.CALLER, "the caller may choose any one quote d"), (text("auction.zal"), "the system chooses any one quote d"),
                 (text("game_fresh.zal"), "the router chooses any one"), (text("hub_initially.zal"), "the system chooses any one side"))
        for source, words in cases:
            model = choice.parse(source)
            english = model.render(True)
            with self.subTest(words=words):
                self.assertIn(words, english)
                self.assertEqual(choice.parse(english, "english").data(), model.data())
        self.assertEqual(getattr(choice, "CALLER_PHRASE", None), "may choose any one")
        self.assertEqual(choice.CHOICE_PHRASE, "chooses any one")

    def test_the_other_verb_is_refused_by_name(self):
        caller = choice.parse(self.CALLER).render(True)
        system = load("auction.zal").render(True)
        for english in (caller.replace("the caller may choose any one", "the caller chooses any one"),
                        system.replace("the system chooses any one", "the system may choose any one")):
            with self.subTest(english=english.splitlines()[-1][:80]):
                with self.assertRaises(choice.Refusal) as caught:
                    choice.parse(english, "english")
                self.assertEqual(getattr(caught.exception, "code", None), "choice-verb", caught.exception)

    def test_surfaces_follow_the_chooser(self):
        model = choice.parse(self.CALLER)
        surfaces = choice_surfaces.render_surfaces(model, "clear", **B12)
        self.assertIn("the caller may choose any one quote d", surfaces["english"])
        expected = choice_surfaces.tagged_relation(model, "clear", **B12)
        self.assertEqual(choice_surfaces.parse_surface(model, "english", surfaces["english"], **B12), expected)
        system = choice_surfaces.render_surfaces(load("auction.zal"), "clear", **B12)["english"]
        for model, english in ((model, surfaces["english"].replace("may choose any one", "chooses any one")),
                               (load("auction.zal"), system.replace("chooses any one", "may choose any one"))):
            with self.subTest(english=english[:60]):
                with self.assertRaises(choice.Refusal) as caught:
                    choice_surfaces.parse_surface(model, "english", english, **B12)
                self.assertEqual(getattr(caught.exception, "code", None), "choice-verb", caught.exception)
        words = choice_surfaces.legend()["words"]
        self.assertIn("may choose any one", words)
        self.assertIn("chooses any one", words)


# --------------------------------------------------------------------------------------------- the lowering gate
class LoweringGateTests(unittest.TestCase):
    """Lowering runs the source checks first: a policy is not meaning, so a statement whose check fails has no contract
    (choice-lowering-unchecked, with the failed check's kind and witness); a passing source lowers as before."""

    # The paper's round-5 review fixture (opus-28-paper-any-1 logs/r3checks/empty-caller.zal): at ask = bid = 0 the
    # caller's site is enabled and no price below the ask exists.
    EMPTY_CALLER = (text("auction_price.zal").replace("any[system]", "any[caller]")
                    .replace("where ask <= price & price <= bid", "where price < ask")
                    .replace("policy lowest for clear: least;\n", ""))
    WITNESS = {"state": "open", "variables": {"paid": 0}, "event": "settle", "context": {"ask": 0, "bid": 0}}

    def refusal(self, model, **options):
        with self.assertRaises(choice.Refusal) as caught:
            choice.lower(model, **options)
        return caught.exception

    def test_a_source_whose_check_fails_is_not_lowered(self):
        model = choice.parse(self.EMPTY_CALLER)
        report = choice.check(model)
        self.assertEqual((report["status"], report["obligation"]), ("counterexample", "existence"))
        self.assertEqual(report["obligations"]["existence"]["witness"], self.WITNESS)
        refused = self.refusal(model)
        self.assertEqual(getattr(refused, "code", None), "choice-lowering-unchecked", refused)
        self.assertEqual({k: (refused.details or {}).get(k) for k in ("status", "obligation", "kind", "witness")},
                         {"status": "counterexample", "obligation": "existence", "kind": "empty-active-choice",
                          "witness": self.WITNESS})

    def test_the_cli_refuses_and_names_the_failed_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty-caller.zal"
            path.write_text(self.EMPTY_CALLER)
            run = subprocess.run([sys.executable, "-B", str(HERE / "choice.py"), "lower", str(path)],
                                 capture_output=True, text=True, cwd=HERE)
        self.assertEqual(run.returncode, 2, run.stdout)
        out = json.loads(run.stdout)
        self.assertEqual((out["status"], out["code"]), ("refused", "choice-lowering-unchecked"))
        self.assertEqual((out["details"]["obligation"], out["details"]["witness"]), ("existence", self.WITNESS))

    def test_every_failed_check_refuses_lowering_by_its_kind(self):
        # Robustness: hub_fresh fails on the statement although each fixed policy passes check --policy.
        hub = self.refusal(load("hub_fresh.zal"), policy="go_left")
        details = getattr(hub, "details", None) or {}
        self.assertEqual((getattr(hub, "code", None), details.get("obligation"), details.get("law")),
                         ("choice-lowering-unchecked", "robustness", "return_left"))
        overlap = choice.parse(text("auction.zal").replace(
            "rule no_cross: open + settle [bid < ask] -> reject no_crossing unchanged;",
            "rule no_cross: open + settle [bid < ask] -> reject no_crossing unchanged;\n"
            "rule no_cross_again: open + settle [bid < ask] -> reject no_crossing unchanged;"))
        refused = self.refusal(overlap, policy="lowest")
        details = getattr(refused, "details", None) or {}
        self.assertEqual((getattr(refused, "code", None), details.get("obligation")), ("choice-lowering-unchecked", "determinacy"))

    def test_a_passing_source_lowers_byte_identically(self):
        baseline = json.loads((HERE / "test-data" / "choice-lowering-baseline.json").read_text())
        caller = text("auction.zal").replace("any[system]", "any[caller]").replace("policy lowest for clear: first;\n", "")
        with tempfile.TemporaryDirectory() as tmp:
            for name, expected in baseline["cases"].items():
                source = caller if name.endswith("no policy") else text(name)
                model = choice.parse(source)
                with self.subTest(name=name):
                    self.assertEqual(choice.check(model)["status"], "pass-with-scope")
                    lowered = choice.lower(model, policy=expected["policy"])
                    self.assertEqual({k: hashlib.sha256(v.encode()).hexdigest() for k, v in lowered["files"].items()},
                                     expected["files"])
                    self.assertEqual(hashlib.sha256(json.dumps(lowered["obligations"], sort_keys=True).encode()).hexdigest(),
                                     expected["obligations"])
                    self.assertEqual((lowered["statement_revision"], lowered["model"].revision),
                                     (expected["statement_revision"], expected["lowered_revision"]))
                    path = Path(tmp) / "source.zal"
                    path.write_text(source)
                    policy = ["--policy", expected["policy"]] if expected["policy"] else []
                    run = subprocess.run([sys.executable, "-B", str(HERE / "choice.py"), "lower", str(path), *policy],
                                         capture_output=True, cwd=HERE)
                    self.assertEqual((run.returncode, hashlib.sha256(run.stdout).hexdigest()),
                                     (expected["cli"]["exit"], expected["cli"]["stdout_sha256"]))


# --------------------------------------------------------------------------------------------- per-site policies
TWO_SITES = """zal 3 choice;
finite state machine auction;
states cleared, open;
events settle;
context none;
input bid in 0..=2;
var paid in 0..=2 initially 0;
initial open;
step atomic; frame control_and_variables;
default reject no_rule unchanged;
catalog quotes: quote;
decision q0 in quotes: accept cleared, paid = 0;
decision q1 in quotes: accept cleared, paid = 1;
decision q2 in quotes: accept cleared, paid = 2;
rule clear: open + settle [0 == bid] -> any[system] d in quotes where 0 <= paid' & paid' <= bid;
rule trade: open + settle [0 < bid] -> any[system] d in quotes where 0 <= paid' & paid' <= bid;
rule no_cross: open + settle [bid < 0] -> reject no_crossing unchanged;
policy low_equal for clear: first;
policy low_trade for trade: first;
"""
TWO_SITES_ALT = TWO_SITES + "policy high_trade for trade: last;\n"


class PerSitePolicyTests(unittest.TestCase):
    """Lowering chooses a policy per system site: {site: name} in the API, --policy SITE=NAME in the CLI; a site with
    one declared policy keeps it; a site with several needs an explicit choice (the paper lane's round-7 controls,
    opus-28-paper-any-1 logs/r7checks/two.zal and two-alt.zal)."""

    def refusal(self, model, **options):
        with self.assertRaises(choice.Refusal) as caught:
            choice.lower(model, **options)
        return getattr(caught.exception, "code", None)

    def lowered(self, model, **options):
        try:
            return choice.lower(model, **options)
        except choice.Refusal as error:
            self.fail(f"lowering refused: {error}")

    def pins(self, lowered):
        return {site: pin["name"] for site, pin in json.loads(lowered["files"]["zal-choice-policy.json"])["policies"].items()}

    def cli(self, source, *policies):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "two.zal"
            path.write_text(source)
            args = [arg for name in policies for arg in ("--policy", name)]
            run = subprocess.run([sys.executable, "-B", str(HERE / "choice.py"), "lower", str(path), *args],
                                 capture_output=True, text=True, cwd=HERE)
        return run.returncode, json.loads(run.stdout)

    def test_each_site_keeps_its_one_declared_policy_or_takes_the_named_one(self):
        two = choice.parse(TWO_SITES)
        self.assertEqual(self.pins(self.lowered(two)), {"clear": "low_equal", "trade": "low_trade"})
        named = self.lowered(two, policy="low_equal")  # one name selects at its own site; the other site keeps its one
        self.assertEqual(self.pins(named), {"clear": "low_equal", "trade": "low_trade"})
        self.assertEqual(self.lowered(two, policy={"trade": "low_trade"})["files"], self.lowered(two)["files"])
        alt = choice.parse(TWO_SITES_ALT)
        high = self.lowered(alt, policy={"trade": "high_trade"})
        self.assertEqual(self.pins(high), {"clear": "low_equal", "trade": "high_trade"})
        self.assertEqual(choice.select(high, "trade", "open", {"paid": 0}, "settle", {"bid": 2})["label"], "q2")
        self.assertEqual(self.pins(self.lowered(alt, policy="high_trade")), {"clear": "low_equal", "trade": "high_trade"})
        both = self.lowered(alt, policy={"clear": "low_equal", "trade": "low_trade"})
        self.assertEqual(choice.select(both, "trade", "open", {"paid": 0}, "settle", {"bid": 2})["label"], "q0")

    def test_a_site_with_several_policies_needs_an_explicit_choice(self):
        alt = choice.parse(TWO_SITES_ALT)
        self.assertEqual(self.refusal(alt), "choice-policy-ambiguous")
        self.assertEqual(self.refusal(alt, policy={"clear": "low_equal"}), "choice-policy-ambiguous")
        self.assertEqual(self.refusal(alt, policy={"trade": "low_equal"}), "choice-policy-mismatch")
        self.assertEqual(self.refusal(alt, policy={"nowhere": "low_equal"}), "choice-policy-unknown-site")
        self.assertEqual(self.refusal(alt, policy={"trade": "no_such_policy"}), "choice-policy-mismatch")

    def test_the_cli_takes_site_equals_name(self):
        code, out = self.cli(TWO_SITES_ALT, "trade=high_trade")
        self.assertEqual(code, 0, out)
        self.assertEqual(out["obligations"]["lowering"]["sites"]["trade"]["policy"], "high_trade")
        self.assertEqual(self.cli(TWO_SITES_ALT, "clear=low_equal", "trade=high_trade"), (code, out))
        self.assertEqual(self.cli(TWO_SITES, "low_equal")[0], 0)
        for policies, refusal in ((("trade=low_equal",), "choice-policy-mismatch"), ((), "choice-policy-ambiguous"),
                                  (("low_equal", "low_trade"), "choice-policy-form"),
                                  (("trade=high_trade", "trade=low_trade"), "choice-policy-form"),
                                  (("trade=high_trade", "low_equal"), "choice-policy-form")):
            with self.subTest(policies=policies):
                code, out = self.cli(TWO_SITES_ALT, *policies)
                self.assertEqual((code, out.get("code")), (2, refusal), out)

    def test_the_single_name_form_keeps_its_meaning_for_one_site_statements(self):
        baseline = json.loads((HERE / "test-data" / "choice-policy-single-name-baseline.json").read_text())
        for name, cases in baseline["cases"].items():
            for policy, expected in cases.items():
                with self.subTest(example=name, policy=policy):
                    run = subprocess.run([sys.executable, "-B", str(HERE / "choice.py"), "lower", str(EXAMPLES / name),
                                          "--policy", policy], capture_output=True, cwd=HERE)
                    self.assertEqual((run.returncode, hashlib.sha256(run.stdout).hexdigest()),
                                     (expected["exit"], expected["stdout_sha256"]))


# --------------------------------------------------------------------------------------------- unreadable sources
class SourceUnreadableTests(unittest.TestCase):
    """A missing or unreadable FILE is refused by name on every subcommand (choice-source-unreadable, with the path),
    exit 2 and no traceback."""

    def run_cli(self, *args):
        run = subprocess.run([sys.executable, "-B", str(HERE / "choice.py"), *args], capture_output=True, text=True, cwd=HERE)
        try:
            out = json.loads(run.stdout)
        except ValueError:
            out = {"stdout": run.stdout[-300:]}
        return run.returncode, out, run.stderr

    def test_every_subcommand_refuses_a_missing_or_unreadable_file_by_name(self):
        good = str(EXAMPLES / "auction.zal")
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing.zal")
            binary = Path(tmp) / "binary.zal"
            binary.write_bytes(b"zal 3 choice;\n\xff\xfe\n")
            cases = [(("check", missing), missing), (("lower", missing), missing), (("lower", missing, "--policy", "x"), missing),
                     (("diff", missing, good), missing), (("diff", good, missing), missing), (("check", tmp), tmp),
                     (("check", str(binary)), str(binary))]
            if os.geteuid() != 0:  # the owner cannot read a file with no permissions unless it is root
                locked = Path(tmp) / "locked.zal"
                locked.write_text(text("auction.zal"))
                locked.chmod(0)
                cases.append((("lower", str(locked)), str(locked)))
            for args, path in cases:
                with self.subTest(args=args[0], path=Path(path).name):
                    code, out, err = self.run_cli(*args)
                    self.assertEqual((code, out.get("status"), out.get("code")), (2, "refused", "choice-source-unreadable"), out)
                    self.assertEqual((out.get("details") or {}).get("path"), path)
                    self.assertNotIn("Traceback", err)
        with self.assertRaises(Exception) as caught:  # an OSError here is the defect: the API refuses by name too
            choice.load(Path(missing))
        self.assertEqual(getattr(caught.exception, "code", None), "choice-source-unreadable", repr(caught.exception))


if __name__ == "__main__":
    unittest.main()
