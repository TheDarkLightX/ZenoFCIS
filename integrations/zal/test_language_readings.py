"""Reading graph and scalar syntax controls ported to the checked interfaces."""

import itertools
import unittest
from unittest.mock import patch
import problem_language as pl
from language_verdict import reading as checked_reading
from test_language_revise import A, B, X, Y, INT, TRIPLE, HERE, definition, language


class Readings(unittest.TestCase):
    def test_collision_faults_and_all_seven_rungs(self):
        overflow = definition("overflow", ["sub", ["add", A, ["Int", "1"]], ["Int", "1"]])
        rows = [(pl.INTEGER_MAX - 1,), (pl.INTEGER_MAX,)]
        try:
            review = checked_reading.check_reading(overflow, rows)
        except pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(review["status"], "reading-checked")
        self.assertEqual(len(review["round_trips"]), 7)
        import ladder

        ctx = ladder.Context.from_data(review["context"])
        for rung, reading in review["round_trips"].items():
            parsed = ladder.parse(reading, rung, ctx)
            for (x,), defined, supplied_offset in itertools.product(rows, (True, False), (0, -1)):
                with self.subTest(rung=rung, x=x, defined=defined, offset=supplied_offset):
                    values = {"D": defined, "arg0": x, "out": x + supplied_offset}
                    fixture = {
                        "domains": {"T": ["call"]},
                        "symbols": {k: {"rows": [[["call"], v]]} for k, v in values.items()},
                    }
                    expected = (
                        (defined and supplied_offset == 0) if x < pl.INTEGER_MAX else not defined
                    )
                    self.assertEqual(ladder.evaluate(parsed, ctx, fixture), expected)

    def test_defined_integer_rung_excludes_a_second_result(self):
        import ladder

        one = ["Int", "1"]
        word = definition("back", ["sub", ["add", A, one], one])
        rows = [(pl.INTEGER_MAX - 1,), (pl.INTEGER_MAX,)]
        try:
            reading = checked_reading.check_reading(word, rows)
        except pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(reading["status"], "reading-checked")
        parse = ladder.parse

        def extra_result(text, rung, ctx):
            if text == ctx.data["formula"]:
                text = text.replace(
                    "out(t) = ((arg0(t) + 1) - 1)",
                    "((out(t) = ((arg0(t) + 1) - 1)) or (out(t) = -1))",
                )
            return parse(text, rung, ctx)

        with patch.object(ladder, "parse", side_effect=extra_result):
            with self.assertRaisesRegex(pl.Refusal, "reading disagreement"):
                checked_reading.check_reading(word, rows)

    def test_empty_reading_carrier_is_open(self):
        reading = checked_reading.check_reading(TRIPLE, [])
        self.assertEqual(reading["status"], "open")
        self.assertEqual(reading["reason"], "unbound reading scope")

    def test_exhaustive_tiny_chart(self):
        from functools import cache

        @cache
        def roots(size):
            if size == 1:
                return [X, Y]
            return [
                ["add", a, b]
                for i in range(1, size - 1)
                for a in roots(i)
                for b in roots(size - i - 1)
            ]

        model = language(size=7)
        actual = list(pl.terms(model, ["Int", "Int"], 102))
        expected = list(itertools.chain.from_iterable(roots(i) for i in range(1, 8)))
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual), 102)
        self.assertEqual(
            [pl.syntax_rank(model, ["Int", "Int"], node) for node in actual],
            list(range(1, len(actual) + 1)),
        )
        mixed = language(
            [TRIPLE],
            size=5,
            operators=("add", "lt", "and", "not"),
            start="Bool",
            literals=[["Int", "0"], ["Int", "1"]],
        )
        kinds = ["Bool", "Int"]
        count, _ = pl.chart(mixed, kinds)
        cut = mixed["grammar"]["surface_nodes"]
        roots = list(pl.terms(mixed, kinds, sum(count("Bool", n) for n in range(1, cut + 1))))
        self.assertEqual(
            [pl.syntax_rank(mixed, kinds, node) for node in roots], list(range(1, len(roots) + 1))
        )

    def test_fault_reading_rejects_an_unguarded_output_occurrence(self):
        import ladder

        word = definition("inc", ["add", A, ["Int", "1"]])
        parse = ladder.parse

        def restrict_output(text, rung, ctx):
            # Change the source graph once, before rendering its seven equivalent readings.
            if text == ctx.data["formula"]:
                text += " and (D(t) or (out(t) != 17))"
            return parse(text, rung, ctx)

        with patch.object(ladder, "parse", side_effect=restrict_output):
            with self.assertRaisesRegex(pl.Refusal, "undefined integer output"):
                checked_reading.check_reading(word, [(pl.INTEGER_MAX,)])

    def test_fault_row_rejects_defined_at_any_integer_result(self):
        import ladder

        one = ["Int", "1"]
        word = definition("back", ["sub", ["add", A, one], one])
        # The mathematical RHS equals MAX on this fault. Also exercise a
        # fault-only carrier, where no successful row can trigger a shape check.
        fault = (pl.INTEGER_MAX,)
        parse = ladder.parse

        def omit_forward(text, rung, ctx):
            if text == ctx.data["formula"]:
                guard = f"(((arg0(t) + 1) <= {pl.INTEGER_MAX}))"
                text = text.replace(f"(D(t) => {guard})", "(D(t) => D(t))")
            return parse(text, rung, ctx)

        for rows in ([fault], [(pl.INTEGER_MAX - 1,), fault]):
            with self.subTest(rows=rows):
                try:
                    reading = checked_reading.check_reading(word, rows)
                except pl.Refusal as error:
                    self.fail(str(error))
                self.assertEqual(reading["status"], "reading-checked")
                with patch.object(ladder, "parse", side_effect=omit_forward):
                    with self.assertRaisesRegex(pl.Refusal, "reading disagreement"):
                        checked_reading.check_reading(word, rows)

    def test_local_projection_is_by_binding_identity(self):
        from language_verdict.joint import binding_sites, projection

        scopes = binding_sites(
            [
                "list",
                ["let", "v", ["const", 0], ["shared", "h"]],
                ["let", "v", ["const", 1], ["shared", "h"]],
            ]
        )["h"]
        args = {"x": {"p": (0, 1)}, "z": {}}
        with self.assertRaisesRegex(pl.Refusal, "different binders"):
            projection({"kind": "Int", "path": ["local", "v"]}, scopes, "g: D x Y' -> Y", args, INT)
        with self.assertRaisesRegex(pl.Refusal, "unissued projection"):
            projection(
                {"kind": "Int", "path": ["x", "variables", "private"]},
                scopes,
                "g: D x Y' -> Y",
                args,
                INT,
            )
        with self.assertRaisesRegex(pl.Refusal, "shadowed decoder local"):
            binding_sites(["let", "x", ["const", 0], ["shared", "h"]])

    def test_native_declaration_preserves_formal_order(self):
        from language_learn import declaration

        body = definition("difference", ["sub", A, B], ("Int", "Int"))
        task = {
            "ports": [{"name": "a", "domain": INT}, {"name": "b", "domain": INT}],
            "output": INT,
        }
        native = declaration(task, language([body]), [])
        self.assertEqual(native["primitives"][0]["body"], "(p0 - p1)")
        self.assertEqual([p["name"] for p in native["primitives"][0]["parameters"]], ["p0", "p1"])

    def test_native_reserved_name_contract(self):
        import re

        rust = HERE.parents[1] / "crates/zeno-fcis-loop-doors/src"
        expr = (rust / "expr.rs").read_text().split("pub const RESERVED", 1)[1].split("];", 1)[0]
        primitive = (
            (rust / "learn.rs")
            .read_text()
            .split("fn primitive_name(", 1)[1]
            .split("impl Primitive", 1)[0]
        )
        expected = set(re.findall(r'"([a-z_]+)"', expr + primitive))
        self.assertEqual(pl.NATIVE_RESERVED, expected)
        profile = {"ports": [], "literals": [], "operators": ["add"]}
        limits = {"surface_nodes": 4, "definitions": 1, "body_nodes": 5}
        for name in expected:
            with self.subTest(name=name), self.assertRaisesRegex(pl.Refusal, "reserved"):
                __import__("language_verdict.model", fromlist=["admit"]).admit(
                    language([{**TRIPLE, "id": name}]), profile, limits
                )

    def test_order_preflight_and_raw_fault_tags(self):
        sub = definition("difference", ["sub", A, B], ("Int", "Int"))
        model = language([sub, TRIPLE])
        node = ["call", "difference", X, Y]
        self.assertEqual(pl.expand(node, model, 256, 32), ["sub", X, Y])
        from language_verdict.grammar import expanded

        self.assertEqual(
            expanded(node, model, {"expanded_nodes": 3, "expanded_depth": 2}), ["sub", X, Y]
        )
        self.assertEqual(pl.observe(["sub", X, X], [pl.INTEGER_MAX]), ("value", 0))
        overflow = ["sub", ["add", X, ["Int", "1"]], ["Int", "1"]]
        self.assertEqual(pl.observe(overflow, [pl.INTEGER_MAX])[0], "arithmetic")
        self.assertEqual(pl.observe(X, [2], INT)[0], "output-domain")
        with self.assertRaisesRegex(pl.Refusal, "expanded-node"):
            pl.expand(["call", "triple", ["call", "triple", X]], model, 12, 32)
        with self.assertRaisesRegex(pl.Refusal, "expanded-depth"):
            pl.expand(["call", "triple", X], model, 256, 2)

    def test_reading_checker_requires_wrong_interpretations_to_fail(self):
        import ladder

        double = definition("double", ["add", A, A])
        evaluate = ladder.evaluate

        def allow_undefined(node, ctx, fixture):
            # An incorrect interpreter admits undefined even for the safe call double(1).
            if not fixture["symbols"]["D"]["rows"][0][1]:
                return True
            return evaluate(node, ctx, fixture)

        invert = definition("invert", ["not", A], args=("Bool",), result="Bool")
        with patch.object(ladder, "evaluate", side_effect=allow_undefined):
            # The integer case also has a structural residual. The finite Boolean
            # case independently requires the checker to try wrong interpretations.
            for word, rows in ((double, [(1,)]), (invert, [(True,), (False,)])):
                with (
                    self.subTest(word=word["id"]),
                    self.assertRaisesRegex(pl.Refusal, "reading disagreement"),
                ):
                    checked_reading.check_reading(word, rows)

    def test_safe_interval_sides_preserve_underflow(self):
        word = definition("previous", ["sub", A, ["Int", "1"]])
        low = pl.INTEGER_MIN
        try:
            reading = checked_reading.check_reading(word, [(low,), (low + 1,)])
        except pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(reading["status"], "reading-checked")
        self.assertIn(str(low), reading["statement"])
        self.assertNotIn(str(pl.INTEGER_MAX), reading["statement"])
        self.assertEqual(
            [(r["status"], r["value"]) for r in reading["observations"]],
            [("arithmetic", None), ("value", low)],
        )

    def test_undefined_integer_on_all_success_carrier(self):
        import ladder
        import problem_language as pl

        parse = ladder.parse

        def changed(text, rung, ctx):
            if text == ctx.data["formula"]:
                text = "forall t in T: out(t) = (arg0(t) + (2 * #{s in T: not D(s)}))"
            return parse(text, rung, ctx)

        with patch.object(ladder, "parse", changed):
            with self.assertRaisesRegex(pl.Refusal, "reading disagreement"):
                checked_reading.check_reading(definition("identity", A), [(0,), (1,)])

    def test_undefined_integer_output_is_free_on_every_rung(self):
        import ladder

        one = ["Int", "1"]
        word = definition("increment_back", ["sub", ["add", A, one], one])
        row = (pl.INTEGER_MAX,)
        try:
            review = checked_reading.check_reading(word, [row])
        except pl.Refusal as error:
            self.fail(str(error))
        self.assertEqual(
            review["observations"],
            [{"arguments": list(row), "status": "arithmetic", "value": None}],
        )
        ctx = ladder.Context.from_data(review["context"])
        fixture = {
            "domains": {"T": ["call"]},
            "symbols": {
                k: {"rows": [[["call"], v]]}
                for k, v in {"arg0": row[0], "D": False, "out": -1}.items()
            },
        }
        self.assertEqual(set(review["round_trips"]), set(ladder.RUNGS))
        for rung, reading in review["round_trips"].items():
            self.assertTrue(ladder.evaluate(ladder.parse(reading, rung, ctx), ctx, fixture), rung)

        evaluate = ladder.evaluate

        def disallow_negative(node, ctx, fixture):
            symbols = fixture["symbols"]
            if not symbols["D"]["rows"][0][1] and symbols["out"]["rows"][0][1] < 0:
                return False
            return evaluate(node, ctx, fixture)

        with patch.object(ladder, "evaluate", side_effect=disallow_negative):
            with self.assertRaisesRegex(pl.Refusal, "reading disagreement"):
                checked_reading.check_reading(word, [row])

    def test_09_reading_ownership_and_guards(self):
        word = definition("next", ["add", A, ["Int", "1"]])
        rows = [(pl.INTEGER_MAX - 1,), (pl.INTEGER_MAX,)]
        candidate = checked_reading.reading_candidate
        with patch.object(
            checked_reading, "reading_candidate", side_effect=lambda d, c: (candidate(d, c)[0], [])
        ):
            reply = checked_reading.check_reading(word, rows)
        self.assertEqual(reply["status"], "reading-checked")
        self.assertTrue(reply["guards"])
        word["body"] = ["Int", "99"]
        self.assertEqual(reply["definition"]["body"][0], "add")

    def test_reading_definition_has_only_typed_issued_fields(self):
        word = definition("next", ["add", A, ["Int", "1"]])
        with self.assertRaisesRegex(pl.Refusal, "unexpected fields"):
            checked_reading.check_reading(dict(word, authority="invented"), [(0,)])
        with self.assertRaisesRegex(pl.Refusal, "reading body sort"):
            checked_reading.check_reading(dict(word, result="Bool"), [(0,)])
        with self.assertRaisesRegex(pl.Refusal, "general integer readings are not offered"):
            checked_reading.check_reading(word, None)

    def test_reading_refuses_mistyped_carriers(self):
        for kind, wrong in (("Bool", 1), ("Int", True), ("Int", pl.INTEGER_MAX + 1)):
            word = definition("identity", A, (kind,), kind)
            with (
                self.subTest(kind=kind, wrong=wrong),
                self.assertRaisesRegex(pl.Refusal, "typed singleton"),
            ):
                checked_reading.check_reading(word, [(wrong,)])

    def test_reading_budget_precedes_generating_tuples(self):
        word = definition("pairs", ["add", A, B], ["Int", "Int"])
        limit = 3
        context = {
            "profile": {"ports": [{"domain": {"kind": "Int", "min": 0, "max": limit - 1}}]},
            "limits": {"reading_rows": limit},
        }
        with patch.object(
            checked_reading, "product", side_effect=AssertionError("product before bound")
        ):
            with self.assertRaisesRegex(pl.Refusal, "allocation"):
                checked_reading.reading_check(context, language([word]), {"word": "pairs"})
