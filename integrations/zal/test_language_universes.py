"""Whole-tree enumeration and whole-card construction for the finite PLG gates."""

from copy import deepcopy
import itertools
import unittest
from unittest.mock import patch

import test_language_publication as pub
import test_language_revise as fixture
from test_language_revise import A, B, INT, definition, language
from test_language_verdict import evaluate
from test_shift_joint import STAY, GRID, filled, flat, lookup, source_keys


def scalar_trees(model, kinds):
    """Build complete typed trees by integer compositions, without rank decoding."""
    ops = {
        "add": (["Int", "Int"], "Int"),
        "sub": (["Int", "Int"], "Int"),
        "lt": (["Int", "Int"], "Bool"),
        "not": (["Bool"], "Bool"),
    }
    words = {d["id"]: d for d in model["definitions"]}
    rules = [([name], *ops[name]) for name in model["operators"]]
    rules += [(["call", name], w["args"], w["result"]) for name, w in words.items()]
    shells = {}
    start = model["grammar"]["start"]

    def subst(body, values):
        if body[0] == "arg":
            return values[body[1]]
        if body[0] == "Int":
            return body
        return [body[0], *(subst(c, values) for c in body[1:])]

    for size in range(1, model["grammar"]["surface_nodes"] + 1):
        for sort in ("Int", "Bool"):
            trees = []
            if size == 1:
                leaves = [["port", i] for i, k in enumerate(kinds) if k == sort]
                leaves += [lit for lit in model["literals"] if lit[0] == sort]
                trees.extend((leaf, leaf) for leaf in leaves)
            for head, inputs, result in rules:
                if result != sort:
                    continue
                for split in itertools.product(range(1, size), repeat=len(inputs)):
                    if sum(split) != size - 1:
                        continue
                    for children in itertools.product(
                        *(shells[k, n] for k, n in zip(inputs, split))
                    ):
                        cores = [c for _, c in children]
                        core = (
                            subst(words[head[1]]["body"], cores)
                            if head[0] == "call"
                            else [*head, *cores]
                        )
                        trees.append(([*head, *(s for s, _ in children)], core))
            shells[sort, size] = trees
        yield from shells[start, size]


class Universes(unittest.TestCase):
    setUp = fixture.Production.setUp
    write = fixture.Production.write
    shell = fixture.Production.shell
    issue = fixture.Production.issue
    learn_task = fixture.Production.learn_task
    verdict = pub.Decisions.verdict
    joint_case = fixture.Production.joint_case

    @unittest.skipUnless(fixture.NATIVE, "requires PLG_NATIVE")
    def test_all_scalar_ranks_and_first_unissued(self):
        bit = {"kind": "Bool"}
        rev = definition("rev", ["sub", B, A], ["Int", "Int"])
        inc = definition("inc", ["add", A, ["Int", "1"]])
        identity = definition("identity", A, ["Bool"], "Bool")
        cases = [
            (
                language(size=7),
                (INT, INT),
                {**INT, "max": 4},
                [["Input", 0], ["Input", 1], ["Add", 0, 0], ["Add", 2, 0], ["Add", 3, 1]],
                lambda x, y: 3 * x + y,
                102,
            ),
            (
                language([rev], size=5, operators=["sub"]),
                (INT, INT),
                {**INT, "min": -1},
                [["Input", 0], ["Input", 1], ["Sub", 0, 1]],
                lambda x, y: x - y,
                74,
            ),
            (
                language([identity], size=4, operators=["not"], start="Bool"),
                (bit,),
                bit,
                [["Input", 0]],
                lambda x: x,
                15,
            ),
            (
                language([inc], size=5, literals=[["Int", "1"]]),
                (INT,),
                INT,
                [["Input", 0]],
                lambda x: x,
                66,
            ),
            (
                language(size=3, operators=["lt", "not"], start="Bool"),
                (bit, INT),
                bit,
                [["Input", 0]],
                lambda b, x: b,
                4,
            ),
        ]
        root = self.root
        for n, (model, domains, output, program, target, count) in enumerate(cases):
            self.root = root / str(n)
            self.root.mkdir()
            with self.subTest(model=model):
                task = self.learn_task(program, domains, output)
                base = {**model, "definitions": []}
                issue = self.issue([task], base)
                rows = list(
                    itertools.product(
                        *[
                            (False, True) if d["kind"] == "Bool" else range(d["min"], d["max"] + 1)
                            for d in domains
                        ]
                    )
                )
                trees = list(scalar_trees(model, [d["kind"] for d in domains]))
                self.assertEqual(len(trees), count)
                wins = []
                for rank, (surface, core) in enumerate(trees, 1):
                    code, doc = self.verdict("scalar", issue, model, {"task": "task", "rank": rank})
                    e = doc["evidence"]
                    mismatch = None
                    labels = []
                    for i, row in enumerate(rows):
                        try:
                            value = evaluate(core, row)
                            tag = "value"
                            if (
                                output["kind"] == "Int"
                                and not output["min"] <= value <= output["max"]
                            ):
                                tag, value = "output-domain", None
                        except OverflowError:
                            tag, value = "arithmetic", None
                        required = target(*row)
                        if tag != "value" or value != required:
                            mismatch = {
                                "ordinal": i,
                                "inputs": dict(zip([p["name"] for p in task["ports"]], row)),
                                "required": required,
                                "observed": {"tag": tag, "value": value},
                            }
                            break
                        labels.append({"ordinal": i, "input": list(row), "required": required})
                    self.assertEqual(
                        (e.get("surface"), e.get("expanded")), (surface, core), (rank, doc)
                    )

                    def node_count(tree):
                        return 1 + sum(node_count(c) for c in tree[1:] if isinstance(c, list))

                    self.assertEqual(
                        (e["rank"], e["surface_size"], e["expanded_nodes"]),
                        (rank, node_count(surface), node_count(core)),
                    )
                    self.assertEqual(
                        (code, doc["status"]),
                        (0, "qualified") if mismatch is None else (2, "candidate-term-refuted"),
                        rank,
                    )
                    self.assertEqual(e.get("lowest_failing_row"), mismatch)
                    self.assertEqual(e["confirmed"], labels)
                    if code == 0:
                        wins.append(rank)
                print(
                    f"scalar fixture {n + 1}: {len(trees)} ranks, {len(wins)} qualified, first {wins[:1]}",
                    flush=True,
                )
                code, doc = self.verdict(
                    "scalar", issue, model, {"task": "task", "rank": len(trees) + 1}
                )
                self.assertEqual((code, doc["evidence"]["class"]), (2, "open"))

    @unittest.skipUnless(fixture.NATIVE, "requires PLG_NATIVE")
    def test_expansion_cut_and_overflow_at_every_rank(self):
        # The independent expansion of add(x, MAX) faults at x=1. The cut
        # admits its first application, and excludes two nested applications.
        ceiling = ["Int", str((1 << 127) - 1)]
        edge = definition("edge", ["add", A, ceiling])
        model = language([edge], size=3, operators=[], literals=[ceiling])
        task = self.learn_task([["Input", 0]], (INT,), INT)
        issue = self.issue(
            [task],
            {**model, "definitions": []},
            allocations={
                "expanded_nodes": {
                    "value": 3,
                    "unit": "nodes",
                    "basis": "fixture",
                    "reason": "One binary application occupies three nodes.",
                    "evidence": self.id(),
                }
            },
        )
        trees = list(scalar_trees(model, ["Int"]))
        self.assertEqual(len(trees), 6)
        expected = [
            "qualified",
            "candidate-term-refuted",
            "candidate-term-refuted",
            "candidate-term-refuted",
            "no-verdict",
            "no-verdict",
        ]
        for rank, (surface, core) in enumerate(trees, 1):
            code, doc = self.verdict("scalar", issue, model, {"task": "task", "rank": rank})
            self.assertEqual((doc["status"], code), (expected[rank - 1], 0 if rank == 1 else 2))
            evidence = doc["evidence"]
            if rank > 4:
                self.assertEqual(evidence["class"], "outside-profile")
            else:
                self.assertEqual((evidence["surface"], evidence["expanded"]), (surface, core))
                if rank > 1:
                    self.assertEqual(
                        evidence["lowest_failing_row"]["observed"],
                        {"tag": "arithmetic" if rank == 4 else "output-domain", "value": None},
                    )

        code, doc = self.verdict("scalar", issue, model, {"task": "task", "rank": len(trees) + 1})
        self.assertEqual((code, doc["evidence"]["class"]), (2, "open"))

    def compare_cards(self, task, profile, base, model, expressions):
        """Independently construct every whole card and compare the exact judge argument.

        One real family invocation per design suffices after file/operand equality.
        The oracle takes per-rank expressions from the fixture, never from PLG.
        """
        import language_joint
        from language_verdict import issue as issuer, joint

        issue = self.issue([task], base, profile, adapter="joint")
        ctx = issuer.load_issue(issue)
        (task,) = ctx["tasks"]
        request_path = self.root / task["adapter"]["request_template"]["path"]
        req = pub.read(request_path)
        base_card = pub.read(self.root / req["base"]["path"])
        axes = req["encoder_axes"]
        keys = [source_keys(request_path, a["from"]) for a in axes]
        producer = self.root / "producer"
        language_joint.joint(task, model, producer, ctx["limits"])
        menus = pub.read(producer / "language-request.json")["decoder"]["menus"]
        self.assertEqual(
            menus,
            {
                h: [{"text": pub.choice(i, e), "expression": e} for i, e in enumerate(es, 1)]
                for h, es in expressions.items()
            },
        )
        holes = sorted(expressions)
        actual_judge = joint.shift_family.check_path
        checked_designs = 0
        wins = []
        for selected in itertools.product(*(enumerate(expressions[h], 1) for h in holes)):
            choices = {h: pub.choice(i, e) for h, (i, e) in zip(holes, selected)}
            decoder = filled(req["decoder"]["skeleton"], dict(zip(holes, [e for _, e in selected])))
            for leaves in itertools.product(
                *(itertools.product(a["image"], repeat=len(k)) for a, k in zip(axes, keys))
            ):
                expected = deepcopy(base_card)
                expected["decoder"] = {
                    "interface": req["decoder"]["interface"],
                    "program": {"schema": "zal/finite-expression/1", "expression": decoder},
                }
                tables = {}
                for a, k, values in zip(axes, keys, leaves):
                    tables[a["from"]] = dict(zip(map(str, k), values))
                    expected["encoder"]["expression"][1]["variables"][1][a["to"]] = lookup(
                        a["from"], k, values
                    )
                judged = []

                def compare(path, **kw):
                    card = pub.read(path)
                    expected["id"] = "verdict-card"
                    for role in ("source", "target"):
                        source = self.root / base_card[role]["path"]
                        self.assertEqual(
                            (path.parent / card[role]["path"]).read_bytes(), source.read_bytes()
                        )
                        expected[role]["path"] = role
                    self.assertEqual(card, expected)
                    self.assertEqual(path.read_bytes(), fixture.raw(expected))
                    self.assertEqual(
                        pub.read(kw["development"]),
                        pub.read(self.root / req["values"]["development"]),
                    )
                    self.assertEqual(
                        pub.read(kw["held_out"]),
                        pub.read(self.root / req["values"]["replay_held_out"]),
                    )
                    report = actual_judge(path, **kw)
                    judged.extend(report["development"] + report["held_out"])
                    return report

                candidate = {
                    "task": task["id"],
                    "designs": [{"choices": choices, "tables": tables}],
                }
                with patch.object(joint.shift_family, "check_path", compare):
                    status, evidence = joint.card_check(ctx, task, model, candidate)
                self.assertEqual(
                    evidence["designs"][0]["card_sha256"], pub.digest(fixture.raw(expected))
                )
                self.assertTrue(judged)
                self.assertLessEqual({i["verdict"] for i in judged}, {"Found", "Refuted"})
                agrees = all(i["verdict"] == "Found" and i["coverage"]["completed"] for i in judged)
                self.assertEqual(
                    (status, evidence["designs"][0]["agrees"]),
                    ("card-qualified" if agrees else "no-verdict", agrees),
                )
                checked_designs += 1
                if agrees:
                    wins.append(tuple(i for i, _ in selected))
        print(
            f"{self._testMethodName}: {checked_designs} designs, {len(wins)} qualified", flush=True
        )
        return wins

    def test_binary_card_universe(self):
        one = ["Int", "1"]

        def flip(q):
            fields = q["decoder"]["skeleton"][1]["variables"][1]
            fields["p"] = ["sub", ["const", 1], fields["p"]]
            for key, n in [("card_allowance", 12), ("fold_allowance", 6), ("replay_allowance", 24)]:
                q[key] = {
                    "value": n,
                    "reason": "Six decoder ranks, two images, four encoder tables.",
                }
            for key in ("budget_work", "replay_budget_work"):
                q[key]["value"] += q["machine_row_allowance"]["value"] * 21
            card = pub.read(self.root / "base.json")
            card["semantic_bound"]["steps"] += 21
            q["base"] = fixture.pin(self.write("base.json", card))

        task, profile = self.joint_case(STAY, "positive.json", ["p", "c"], flip)
        task["domain"][1] = task["ports"][1]["domain"] = {**INT, "max": 3}
        profile.update(operators=["add", "sub"], literals=[one])
        base = language(size=3, operators=[])
        word = definition("flip_second", ["sub", ["add", one, ["sub", A, A]], B], ["Int", "Int"])
        p, c = pub.project("p"), pub.project("c")
        expressions = [
            p,
            c,
            *[
                ["sub", ["add", ["const", 1], ["sub", a, a]], b]
                for a, b in itertools.product([p, c], repeat=2)
            ],
        ]
        wins = self.compare_cards(
            task, profile, base, {**base, "definitions": [word]}, {"d": expressions}
        )
        self.assertCountEqual(wins, [(3,), (5,)] * 4)

    def test_stay_and_literal_card_universes(self):
        for literal in (False, True):

            def modify(req):
                if literal:
                    fields = req["decoder"]["skeleton"][1]["variables"][1]
                    fields["p"] = [
                        "if",
                        [
                            "eq",
                            ["const", ["shared", "d"]],
                            ["list", ["const", "shared"], ["const", "d"]],
                        ],
                        ["const", 0],
                        ["shared", "d"],
                    ]
                    card = pub.read(self.root / "base.json")
                    card["semantic_bound"] = {
                        "steps": 55,
                        "reason": "55 nodes in the largest decoder with the list guard.",
                    }
                    req["base"] = fixture.pin(self.write("base.json", card))

            task, profile = self.joint_case(STAY, "positive.json", ["p"], modify)
            base = language(size=2)
            wins = self.compare_cards(task, profile, base, base, {"d": [pub.project("p")]})
            self.assertEqual(wins, [] if literal else [(1,)] * 4)

    def size_card_budget(self, req, generated):
        from shift_family_card import expression_nodes

        decoder = req["decoder"]
        holes = sorted(generated)
        # Both the template and generated menus go through named admission.
        sizes = []
        for menus in (
            generated,
            {h: [m["expression"] for m in decoder["menus"][h]] for h in holes},
        ):
            for choices in itertools.product(*(menus[h] for h in holes)):
                expression = filled(decoder["skeleton"], dict(zip(holes, choices)))
                sizes.append(expression_nodes({"expression": expression}))
        card = pub.read(self.root / "base.json")
        previous = card["semantic_bound"]["steps"]
        steps = max(previous, *sizes)
        card["semantic_bound"] = {
            "steps": steps,
            "reason": f"The largest filled decoder has {max(sizes)} nodes; the original bound is {previous}.",
        }
        req["base"] = fixture.pin(self.write("base.json", card))
        extra = (steps - previous) * req["machine_row_allowance"]["value"]
        for account in ("budget_work", "replay_budget_work"):
            req[account]["value"] += extra
            req[account]["reason"] += (
                f" The measured additional decoder nodes require {extra} row steps."
            )

    def test_grid_predecessor_universe(self):
        def modify(req):
            decoder = req["decoder"]
            drop = decoder["skeleton"][1]["variables"][2][1]
            drop["a"] = deepcopy(decoder["menus"]["DA"][0]["expression"])
            drop["a"][2] = ["shared", "DA"]
            drop["b"] = decoder["menus"].pop("DB")[1]["expression"]
            self.size_card_budget(
                req, {"DA": [pub.project("a"), ["sub", pub.project("a"), ["const", 1]]]}
            )

        task, profile = self.joint_case(GRID, "request.json", ["a"], modify)
        one = ["Int", "1"]
        profile.update(operators=["sub"], literals=[one])
        base = language(size=2, operators=[])
        wins = self.compare_cards(
            task,
            profile,
            base,
            {**base, "definitions": [definition("pred", ["sub", A, one])]},
            {"DA": [pub.project("a"), ["sub", pub.project("a"), ["const", 1]]]},
        )
        self.assertTrue(wins)
        self.assertEqual(set(wins), {(2,)})

    def test_session_replays_exact_flat_winners(self):
        task, profile = self.joint_case(STAY, "positive.json", ["p"])
        base = language(size=2)
        issue = self.issue([task], base, profile, adapter="joint")
        pub.Decisions.open(self, issue)
        model = {**base, "definitions": [definition("identity", A)]}
        attempt = pub.Decisions.candidate(self, model)
        self.assertEqual(attempt["tasks"][0]["status"], "card-qualified")
        path = self.session / "runs/first/joint_case"
        req = pub.read(path / "language-request.json")
        p = pub.project("p")
        self.assertEqual(
            req["decoder"]["menus"]["d"],
            [{"expression": p, "text": pub.choice(i, p)} for i in (1, 2)],
        )
        # The native joint proposer coalesces identical expressions by the first
        # menu entry. Compare all of its returned maps against the flat search.
        flat_rows, _ = flat(path / "language-request.json", self.root / "flat")
        expected = {
            (choices[0], leaves[0])
            for (choices, leaves), record in flat_rows.items()
            if all(v == "Found" for v in record["verdicts"].values())
        }
        candidate = pub.read(path / "candidate.json")
        actual = {
            (d["choices"]["d"], tuple(d["tables"]["p"][str(i)] for i in (0, 1)))
            for d in candidate["designs"]
        }
        self.assertEqual(actual, expected)
        checked = pub.read(path / "verdict.json")["evidence"]["designs"]
        self.assertEqual(len(checked), 4)
        self.assertTrue(
            all(d["agrees"] and set(d["bindings"].values()) == {"Found"} for d in checked)
        )

    def test_two_holes_with_different_projections(self):
        p, c = pub.project("p"), pub.project("c")
        expressions = {"a": [p, ["add", p, p]], "b": [c, ["add", c, c]]}
        for positive in (False, True):

            def configure(req):
                ports = req["decoder"]["skeleton"][1]["variables"][1]
                shared = req["decoder"]["menus"].pop("d")
                req["decoder"]["menus"] = {h: [shared[0]] for h in ("a", "b")}
                if positive:
                    condition = [
                        "and",
                        ["eq", ["shared", "a"], ["add", p, p]],
                        ["eq", ["shared", "b"], c],
                    ]
                    ports["p"] = ["if", condition, p, ["const", 0]]
                else:
                    ports["p"] = ["sub", ["add", ["shared", "a"], ["shared", "b"]], p]
                for k, v in (
                    ("fold_allowance", 4),
                    ("card_allowance", 8),
                    ("replay_allowance", 16),
                ):
                    req[k] = {
                        "value": v,
                        "reason": "Two unary terms per hole, two images and four maps.",
                    }
                self.size_card_budget(req, expressions)

            task, profile = self.joint_case(STAY, "positive.json", ["p"], configure)
            task["domain"][0] = task["ports"][0]["domain"] = {**INT, "max": 3}
            holes = pub.read(self.root / "holes.json")
            holes["holes"]["b"][0]["path"][-1] = "c"
            task["adapter"]["hole_ports"] = fixture.pin(self.write("holes.json", holes))
            base = language(size=2)
            double = definition("double", ["add", A, A])
            wins = self.compare_cards(
                task, profile, base, {**base, "definitions": [double]}, expressions
            )
            self.assertEqual(wins, [(2, 1)] * 4 if positive else [])

    def test_flip_and_identity_universes(self):
        for flip in (False, True):

            def configure(req):
                if flip:
                    variables = req["decoder"]["skeleton"][1]["variables"][1]
                    variables["p"] = ["sub", ["const", 1], variables["p"]]
                    card = pub.read(self.root / "base.json")
                    card["semantic_bound"]["steps"] += 2
                    req["base"] = fixture.pin(self.write("base.json", card))

            task, profile = self.joint_case(STAY, "positive.json", ["p"], configure)
            base = language(size=2)
            profile.update(operators=["add", "sub"], literals=[["Int", "1"]])
            p = pub.project("p")
            word = (
                definition("flip", ["sub", ["Int", "1"], A]) if flip else definition("identity", A)
            )
            expressions = [p, ["sub", ["const", 1], p] if flip else p]
            wins = self.compare_cards(
                task, profile, base, {**base, "definitions": [word]}, {"d": expressions}
            )
            self.assertCountEqual(wins, [(2,)] * 4 if flip else [(1,), (2,)] * 4)
