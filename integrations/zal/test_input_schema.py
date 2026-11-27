"""Allowlist schemas close the user-input JSON class (2.8, round 15).

Every reader of a user JSON file checks the whole document against its format's schema before any other code reads
it, with one iterative validator. A non-recursive format's depth is the schema's own; a free-form field's bound is a
measured walker limit that CalibrationTests recheck. The tests drive the command-line routes, so each one fails by
assertion on a tree whose readers walk before they check.
"""

import http.client
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
_spec = importlib.util.spec_from_file_location("zal_deep_json_routes", HERE / "qa/deep_json_routes.py")
routes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(routes)
WATCHDOG_SECONDS = routes.WATCHDOG_SECONDS
DEEP = routes.RIGHT_SHAPE_DEPTH
NATIVE = os.environ.get("COVERAGE_TEST_BIN")
LADDER = HERE / "examples/ladders/dex_k.json"
UNUSED_REVISION = "0" * 64  # A well-formed revision; each refusal precedes any comparison with it.
# The F5 reproductions: Python's integer-string limit is 4,300 digits, so 5,000 digits passes no decoder.
HUGE_INTEGER_DIGITS = 5_000
# The F1 depths: the reviewer's shared-workspace evidence (500 to 2,000 failed) and ladder context (1,000 failed).
EVIDENCE_DEPTH, CONTEXT_DEPTH = 700, 1_000


def production(name, attribute=None):
    """A production module or attribute; a reader without it fails the test by assertion, not by an import error."""
    try:
        module = importlib.import_module(name)
    except ImportError as error:
        raise AssertionError(f"{name} is not importable: {error}") from None
    if attribute is None:
        return module
    if not hasattr(module, attribute):
        raise AssertionError(f"{name}.{attribute} is not defined")
    return getattr(module, attribute)


def nested(depth):
    return routes.nested_value(depth)


def snapshot(directory):
    return {str(path.relative_to(directory)): path.read_bytes() if path.is_file() else None
            for path in Path(directory).rglob("*")}


def workspace(path, example="order2.zal"):
    from shared import SharedWorkspace

    SharedWorkspace(path).initialize((HERE / "examples" / example).read_text(encoding="ascii"), base=HERE / "examples")
    return json.loads(path.read_text(encoding="ascii"))


def lowered_contract(directory):
    import behavior2
    import factory

    factory.write_new(factory.lower(behavior2.parse((HERE / "examples/order2.zal").read_text())), directory)
    return directory


class Routes(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = self.root / "out"

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode("utf-8"))
        return path

    def run_route(self, *argv, expected=2, stdin="", env=None):
        before = snapshot(self.root)
        try:
            result = subprocess.run([sys.executable, "-B", *map(str, argv)], cwd=HERE, input=stdin,
                                    capture_output=True, text=True, timeout=WATCHDOG_SECONDS,
                                    env={**os.environ, **(env or {})})
        except subprocess.TimeoutExpired:
            self.fail(f"no refusal within {WATCHDOG_SECONDS} s; a launcher that loaded its input is serving")
        diagnostics = result.stdout + result.stderr
        self.assertNotIn("Traceback (most recent call last)", diagnostics)
        self.assertEqual(result.returncode, expected, diagnostics[-2000:])
        self.assertEqual(snapshot(self.root), before, "a refused command must write nothing")
        self.assertFalse(self.out.exists())
        return result


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.S = production("input_schema")
        self.refuse = self.S.raising(ValueError, "test: ")

    def refused(self, value, schema, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            self.S.validate(value, self.S.check_schema(schema), self.refuse)

    def test_validator_walks_no_deeper_than_the_schema_without_recursion(self):
        S = self.S
        free = S.obj({"data": {"type": "json", "max_depth": 5}})
        self.assertEqual(S.max_depth(free), 5)
        # Far beyond the interpreter's recursion limit: an iterative check refuses it by name.
        self.refused({"data": nested(sys.getrecursionlimit() * 5)}, free, r"\$\.data: JSON nests deeper than 5")
        self.S.validate({"data": nested(4)}, free, self.refuse)
        closed = S.obj({"a": S.array(S.obj({"b": S.INTEGER}))})
        self.assertEqual(S.max_depth(closed), 4)
        self.refused({"a": [{"b": nested(DEEP)}]}, closed, r"\$\.a\[0\]\.b: expected integer, got array")

    def test_allowlist_refuses_every_shape_outside_the_schema(self):
        S = self.S
        schema = S.obj({"name": S.STRING, "count": S.INTEGER, "items": S.array(S.BOOLEAN)},
                       {"note": S.nullable(S.STRING), "table": S.mapping(S.enum("x", "y"))})
        good = {"name": "n", "count": 1, "items": [True], "note": None, "table": {"k": "x"}}
        self.assertIs(S.validate(good, S.check_schema(schema), self.refuse), good)
        for value, pattern in (
                ([], r"\$: expected object, got array"),
                ({**good, "extra": 1}, r"unknown key 'extra'"),
                ({k: v for k, v in good.items() if k != "count"}, r"missing key 'count'"),
                ({**good, "count": True}, r"\$\.count: expected integer, got boolean"),
                ({**good, "count": 1.5}, r"\$\.count: expected integer, got number"),
                ({**good, "items": [1]}, r"\$\.items\[0\]: expected boolean"),
                ({**good, "name": "\ud800"}, r"\$\.name: string contains a lone surrogate"),
                ({**good, "table": {"\udc00": "x"}}, r"lone surrogate"),
                ({**good, "table": {"k": "z"}}, r"not an admitted value"),
                ({**good, "note": float("nan")}, r"\$\.note: expected one of null, string, got number"),
        ):
            with self.subTest(value=repr(value)[:60]):
                self.refused(value, schema, pattern)
        self.refused({"n": float("nan")}, S.obj({"n": {"type": "number"}}), r"\$\.n: number is not finite")
        self.refused({"n": float("inf")}, S.obj({"n": {"type": "json", "max_depth": 2}}), r"not finite")

    def test_malformed_schema_definitions_are_refused(self):
        S = self.S
        for schema in ({"type": "json"}, {"type": "json", "max_depth": 0}, {"type": "set"},
                       {"any_of": [S.STRING, S.STRING]}, S.obj({}) | {"required": ["absent"]}):
            with self.subTest(schema=schema), self.assertRaises(TypeError):
                S.check_schema(schema)

    def native_argument_context(self, arguments):
        context = json.loads(LADDER.read_bytes())
        context["symbols"]["f"] = {"native": [{"args": arguments, "before": "pre.100.120"}]}
        return context

    def test_ladder_native_arguments_accept_integer_and_string_values(self):
        schema = production("ladder", "CONTEXT_SCHEMA")
        context = self.native_argument_context([-1, "alice"])
        self.assertEqual(self.S.decode(json.dumps(context), schema, self.refuse), context)

    def test_ladder_native_arguments_refuse_other_json_types(self):
        schema = production("ladder", "CONTEXT_SCHEMA")
        for value in (True, 1.5, None, [], {}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, r"\$\.symbols\.f\.native\[0\]\.args\[0\]:"):
                context = self.native_argument_context([value])
                self.S.decode(json.dumps(context), schema, self.refuse)

    def test_decoder_failures_refuse_with_the_readers_type(self):
        S = self.S
        schema = S.check_schema(S.obj({"v": S.INTEGER}))
        for text, pattern in (("[" * 30_000 + "]" * 30_000, r"^test: JSON nests too deeply$"),
                              ('{"v": 1', r"^test: \$: malformed JSON at line 1"),
                              ('{"v": ' + "9" * HUGE_INTEGER_DIGITS + "}", r"^test: \$: ")):
            with self.subTest(text=text[:20]), self.assertRaisesRegex(ValueError, pattern):
                S.decode(text, schema, self.refuse)


# Each registered user-input format: (module, schema attribute).
FORMAT_REGISTRY = json.loads((HERE / "qa/input_formats.json").read_bytes())


class CorpusTests(unittest.TestCase):
    """A legitimate input must pass: every shipped and fixture file of each format, and every writer's output."""

    def schemas(self):
        out = {}
        for dialect, entry in FORMAT_REGISTRY.items():
            self.assertTrue(entry["later_check"], dialect)
            module, case, method = entry["test"].split(".")
            self.assertTrue(callable(getattr(production(module, case), method, None)), entry["test"])
            if entry["schema"] is None:
                continue
            module, attribute, *variant = entry["schema"]
            value = production(module, attribute)
            if variant:
                out[dialect] = value[variant[0]]
            elif attribute == "POST_SCHEMAS":
                out.update({f"{dialect}/{name}": schema for name, schema in value.items()})
            else:
                out[dialect] = value
        return out

    def test_every_registered_schema_is_well_formed_and_bounded(self):
        S = production("input_schema")
        for name, schema in self.schemas().items():
            with self.subTest(schema=name):
                S.check_schema(schema)
                self.assertLess(S.max_depth(schema), DEEP, "the right-shape fixture must exceed every bound")

    def pinned_corpus(self):
        path = HERE / "qa/input_corpus.json"
        self.assertTrue(path.is_file(), "pin the exact fixture membership")
        return json.loads(path.read_bytes())

    def test_historical_workspaces_from_the_predecessor_writer_round_trip(self):
        shared = production("shared", "SharedWorkspace")
        directory = HERE / "test-data/historical-workspaces"
        self.assertEqual({path.name for path in directory.glob("*.json")}, {"v1-proposal.json", "v2-current.json"})
        v1 = shared(directory / "v1-proposal.json").load()
        self.assertIsNotNone(v1.proposal)
        rule = next(rule for rule in v1.proposal["model"].rules if rule.id == "blocked")
        self.assertIsNone(rule.target)
        self.assertEqual(rule.reason, "blocked")
        v2_file = directory / "v2-current.json"
        v2 = shared(v2_file).load()
        self.assertEqual(v2.view()["freshness"], {"checks": {"status": "stale"}})
        self.assertEqual(v2.evidence, json.loads(v2_file.read_bytes())["session"]["evidence"])

    def test_shipped_files_pass_their_schemas(self):
        expected = self.pinned_corpus()["files"]
        S = production("input_schema")
        refuse = S.raising(ValueError)
        policy = production("loop_workspace", "POLICY_SCHEMA")
        context_schema = production("ladder", "context_schema")
        binding = production("app_profile", "BINDING_SCHEMA")
        effects = production("app_profile", "EFFECT_BINDING_SCHEMA")
        game = production("observations", "GAME_PROFILE_SCHEMA")
        relational = production("relational_observation", "PROFILE_SCHEMA")
        files = [path for path in ROOT.rglob("*.json") if "node_modules" not in path.parts and ".git" not in path.parts]
        membership = dict(policy=[], context=[], binding=[], game=[], relational=[])
        for path in files:
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (UnicodeError, ValueError):
                continue
            if not isinstance(value, dict):
                continue
            if path.name == "policy.json" and path.parent.name == "v2":
                kind, schema = "policy", policy
            elif "theory" in value and isinstance(value.get("domains"), dict):
                kind, schema = "context", context_schema(value)
            elif value.get("format") == "zal/app-binding/1":
                kind, schema = "binding", effects if "channels" in value.get("ui", {}) else binding
            elif value.get("schema") in ("zal/observation-game/1", "zal/observation-game/2"):
                kind, schema = "game", game
            elif value.get("schema") == "zal/relational-observation/1":
                kind, schema = "relational", relational
            else:
                continue
            membership[kind].append(path.relative_to(ROOT).as_posix())
            with self.subTest(path=str(path.relative_to(ROOT))):
                S.validate(value, schema, refuse)
        self.assertEqual({kind: sorted(paths) for kind, paths in membership.items()}, expected)

    def test_written_workspaces_pass_their_schemas(self):
        expected = self.pinned_corpus()["workspace_writers"]
        validate = production("shared", "validate_workspace")
        shared = production("shared", "SharedWorkspace")
        with tempfile.TemporaryDirectory() as directory:
            examples = HERE / "examples"
            sources = sorted(path.relative_to(examples).as_posix() for path in examples.rglob("*.zal"))
            self.assertEqual(sources, sorted(expected))
            for index, source in enumerate(sources):
                path = Path(directory) / f"{index}.json"
                with self.subTest(source=source):
                    if expected[source] == "refused":
                        with self.assertRaises(ValueError):
                            workspace(path, source)
                        self.assertFalse(path.exists())
                    else:
                        saved = workspace(path, source)
                        self.assertEqual(saved["schema"], expected[source])
                        self.assertEqual(validate(path.read_text(encoding="ascii")), saved)
                        self.assertEqual(shared(path).load().model.revision, saved["session"]["model"]["revision"])


class WorkspaceRoundTripTests(Routes):
    def read_workspace(self, path):
        shared = production("shared")
        try:
            return shared.SharedWorkspace(path).load()
        except ValueError as error:
            self.fail(f"The workspace writer's output must reopen: {error}")

    def check_readers(self, path, session):
        def read_terminal(command):
            return json.loads(self.run_route("terminal.py", "review", "--workspace", path, "--json",
                                             expected=0, stdin=command + "\nquit\n").stdout)

        current = read_terminal("show")
        self.assertEqual(current["revision"], session.model.revision)
        if session.proposal is not None:
            self.assertEqual(read_terminal("candidate")["revision"], session.proposal["revision"])
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "zal_read", "arguments": {}}}) + "\n"
        packet = json.loads(self.run_route("mcp.py", "--workspace", path, expected=0, stdin=request).stdout)
        self.assertFalse(packet["result"]["isError"], packet)
        payload = json.loads(packet["result"]["content"][0]["text"])
        self.assertEqual({key: payload[key] for key in session.view()}, session.view())

    def test_current_and_proposed_reject_rules_round_trip(self):
        shared = production("shared")
        base = (HERE / "examples/order.zal").read_text()
        reject = base + "\nrule blocked: draft + approve [true] -> reject blocked unchanged;\n"
        for writer in ("api", "terminal"):
            for proposed in (False, True):
                with self.subTest(writer=writer, proposed=proposed):
                    target = self.root / f"{writer}-{proposed}.json"
                    workspace = shared.SharedWorkspace(target)
                    source = base if proposed else reject
                    if writer == "api":
                        workspace.initialize(source)
                    else:
                        path = self.write(f"{writer}-{proposed}.zal", source.encode())
                        result = subprocess.run([sys.executable, "-B", "terminal.py", "init", "--source", path,
                                                 "--workspace", target, "--json"], cwd=HERE, capture_output=True,
                                                text=True, timeout=WATCHDOG_SECONDS)
                        self.assertEqual(result.returncode, 0, result.stderr)
                    if proposed:
                        session = self.read_workspace(target)
                        session.propose_human(reject, "symbolic", session.model.revision)
                        workspace.save(session)
                    saved = json.loads(target.read_bytes())["session"]
                    model = saved["proposal"]["model"] if proposed else saved["model"]
                    self.assertIsNone(next(rule["target"] for rule in model["rules"] if rule["id"] == "blocked"))
                    self.check_readers(target, self.read_workspace(target))

    def test_historical_v2_is_readable_but_acceptance_still_requires_fresh_checks(self):
        shared = production("shared")
        review = production("extended_review")
        base = (HERE / "examples/order2.zal").read_text()
        for proposed in (False, True):
            with self.subTest(proposed=proposed):
                target = self.root / f"historical-{proposed}.json"
                workspace = shared.SharedWorkspace(target)
                with patch.object(review, "identity", return_value="0" * 64):
                    workspace.initialize(base, base=HERE / "examples")
                    if proposed:
                        session = self.read_workspace(target)
                        candidate = base.replace("order_dialogue", "revised_order")
                        self.assertNotEqual(candidate, base)
                        session.propose_human(candidate, "symbolic", session.model.revision)
                        workspace.save(session)
                saved = target.read_bytes()
                self.assertEqual(json.loads(saved)["session"]["freshness"]["checks"]["status"], "current")
                session = self.read_workspace(target)
                self.assertEqual(session.view()["freshness"]["checks"]["status"], "stale")
                self.check_readers(target, session)
                with self.assertRaisesRegex(ValueError, "stale"):
                    if proposed:
                        session.accept_human(session.model.revision, session.proposal["revision"], session.display_digest())
                    else:
                        session.accept_current_human(session.model.revision, session.display_digest())
                self.assertEqual(target.read_bytes(), saved)


@unittest.skipUnless(NATIVE, "set COVERAGE_TEST_BIN to the pinned zeno-fcis CLI")
class PolicyConstantTests(Routes):
    def check_contract(self, subject, edit, project=None):
        contract = self.root / subject
        shutil.copytree(ROOT / "examples" / subject, contract)
        policy = contract / "v2/policy.json"
        data = json.loads(policy.read_bytes())
        edit(data)
        policy.write_text(json.dumps(data), encoding="ascii")
        if project is not None:
            source = contract / "project.zeno"
            text = source.read_text(encoding="ascii")
            changed = project(text)
            self.assertNotEqual(text, changed)
            source.write_text(changed, encoding="ascii")
        native = subprocess.run([NATIVE, "contract", "diff", contract, contract, "--format", "json"],
                                capture_output=True, text=True, timeout=WATCHDOG_SECONDS)
        self.assertEqual(native.returncode, 0, native.stdout + native.stderr)
        self.assertEqual(json.loads(native.stdout)["status"], "classified")
        try:
            fields = production("loop_workspace", "fields_of")(contract)
        except ValueError as error:
            self.fail(f"Python refused the native-admitted contract: {error}")
        self.assertEqual(fields["policy"], data)

    def test_native_and_python_read_constant_variables(self):
        self.check_contract("guide-counter", lambda policy: policy["variables"].update(zero=0, always=True))

    def test_native_and_python_read_boolean_delivery_payload(self):
        def boolean_payload(policy):
            policy["leaf_bindings"]["109"] = ["Bool"]
            policy["cases"][5]["outbox"][0]["payload"]["132"] = True

        self.check_contract("dual-approval", boolean_payload, lambda source: source.replace(
            "field 110", "type 109 bool Confirmed;\nfield 132 104 confirmed 109;\nfield 110", 1))

    def test_case_condition_uses_the_expression_grammar_before_type_checking(self):
        text = (ROOT / "examples/guide-counter/v2/policy.json").read_text()
        data = json.loads(text)
        data["cases"][0]["when"] = 0
        try:
            parsed = production("loop_workspace", "contract_policy")(json.dumps(data))
        except ValueError as error:
            self.fail(f"A numeric expression must reach the native type check: {error}")
        self.assertIs(type(parsed["cases"][0]["when"]), int)


class CalibrationTests(Routes):
    """Recheck each measured walker limit: every route handles a document at the limit, and the schema refuses beyond."""

    def measured_limit(self, format_name):
        measurements = json.loads((HERE / "test-data/walker-depths.json").read_bytes())
        positions = measurements[format_name]["positions"]
        for position in positions:
            self.assertEqual(position["first_failing_depth"], position["largest_passing_depth"] + 1)
        return min(position["largest_passing_depth"] for position in positions)

    def test_workspace_walker_limit(self):
        limit = self.measured_limit("workspace")
        saved = workspace(self.root / "seed.json")
        (self.root / "seed.json").unlink()
        (self.root / "seed.json.lock").unlink()
        revision = saved["session"]["model"]["revision"]
        for depth, refused in ((limit, False), (limit + 1, True)):
            document = json.loads(json.dumps(saved))
            # $ > session > events > [0] > data: the data value starts at level 5.
            document["session"]["events"] = [{"sequence": 0, "act": "propose", "actor": "human", "revision": revision,
                                              "data": nested(depth - 4)}]
            path = self.write(f"ws-{depth}.json", document)
            self.write(f"ws-{depth}.json.lock", b"")
            for argv in (("terminal.py", "review", "--workspace", path),
                         ("workspace.py", "export", "--workspace", path, "--revision", revision, "--out", self.out),
                         ("workspace.py", "verify", "--workspace", path, "--revision", revision, "--out", self.out)):
                with self.subTest(depth=depth, command=argv[:2]):
                    if refused:
                        result = self.run_route(*argv)
                        self.assertIn("Shared workspace JSON is nested too deeply", result.stdout + result.stderr)
                        continue
                    # At the limit every walker finishes: the route answers or refuses, and never crashes.
                    result = subprocess.run([sys.executable, "-B", *map(str, argv)], cwd=HERE, input="",
                                            capture_output=True, text=True, timeout=WATCHDOG_SECONDS)
                    diagnostics = result.stdout + result.stderr
                    self.assertNotIn("Traceback (most recent call last)", diagnostics)
                    self.assertNotIn("nested too deeply", diagnostics)
                    self.assertIn(result.returncode, (0, 2), diagnostics[-2000:])
                    if self.out.exists():
                        import shutil
                        shutil.rmtree(self.out)

    def test_ladder_walker_limit(self):
        limit = self.measured_limit("ladder")
        source = json.loads(LADDER.read_text())
        for depth, expected in ((limit, None), (limit + 1, "nests deeper than")):
            context = json.loads(json.dumps(source))
            # $ > definitions > [0] > choice: the choice value starts at level 4.
            context["definitions"][0]["choice"] = nested(depth - 3)
            path = self.write(f"context-{depth}.json", context)
            # relational_profile refuses a context nested beyond its own 300-level cap before the ladder reader runs.
            for argv in (("ladder.py", "render", path), ("ladder.py", "lower", path),
                         ("ladder.py", "parse", "--rung", "typed", "true", "--context", path),
                         ("ladder.py", "same", path, LADDER), ("ladder.py", "find", path, "--corpus", LADDER.parent)):
                with self.subTest(depth=depth, command=argv[:2]):
                    result = self.run_route(*argv)
                    if expected is None:  # At the limit every walker finishes and a context check names the refusal.
                        self.assertNotIn("nests deeper than", result.stdout + result.stderr)
                        self.assertRegex(result.stdout, r"^REFUSED: context:")
                    else:
                        self.assertIn(expected, result.stdout + result.stderr)


class EntryPointTests(Routes):
    """F1: the walk after decoding starts only after the schema check."""

    def test_shared_workspace_is_checked_before_restore_and_session(self):
        for version, example in (("2", "order2.zal"), ("1", "order.zal")):
            saved = workspace(self.root / "seed.json", example)
            (self.root / "seed.json").unlink()
            (self.root / "seed.json.lock").unlink()
            revision = saved["session"]["model"]["revision"]
            for label, edit in (("evidence list", lambda s: s["session"].update(evidence=nested(EVIDENCE_DEPTH))),
                                ("deep evidence field", lambda s: s["session"]["evidence"].update(
                                    witness=nested(DEEP)) if version == "1" else s["session"]["evidence"].update(
                                    detail=nested(DEEP)))):
                document = json.loads(json.dumps(saved))
                edit(document)
                path = self.write(f"v{version}-{label}.json", document)
                self.write(f"v{version}-{label}.json.lock", b"")
                for argv in (("terminal.py", "review", "--workspace", path),
                             ("workspace.py", "export", "--workspace", path, "--revision", revision, "--out", self.out),
                             ("workspace.py", "verify", "--workspace", path, "--revision", revision, "--out", self.out),
                             ("run.py", "ui", "examples/order.zal", "--workspace", path, "--port", "0"),
                             ("server.py", "--workspace", path, "--port", "0")):
                    with self.subTest(version=version, fixture=label, command=argv[:2]):
                        result = self.run_route(*argv)
                        self.assertRegex(result.stdout + result.stderr, "Shared workspace JSON is nested too deeply|"
                                                                        "Unknown shared workspace format")
                with self.subTest(version=version, fixture=label, command="mcp.py"):
                    request = '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"zal_read","arguments":{}}}\n'
                    packet = json.loads(self.run_route("mcp.py", "--workspace", path, expected=0, stdin=request).stdout)
                    self.assertTrue(packet["result"]["isError"])

    def test_ladder_context_is_checked_before_freeze(self):
        ladder = production("ladder")
        Refusal = ladder.Refusal
        from_data = ladder.Context.from_data
        context = json.loads(LADDER.read_text())
        context["definitions"][0]["choice"] = nested(DEEP)
        for data, schema, pattern in (({**json.loads(LADDER.read_bytes()), "value": nested(CONTEXT_DEPTH)},
                                       production("ladder", "RELATIONAL_CONTEXT_SCHEMA"),
                                       r"^context: \$\.value: JSON nests deeper than"),
                                      (context, ladder.CONTEXT_SCHEMA, r"nests deeper than")):
            try:
                with self.assertRaisesRegex(Refusal, pattern):
                    from_data(data, schema)
            except RecursionError:
                self.fail("Context.from_data walked the data before checking it")
        path = self.write("context.json", {"value": nested(CONTEXT_DEPTH)})
        for argv in (("render", path), ("lower", path), ("parse", "--rung", "typed", "true", "--context", path)):
            with self.subTest(command=argv[0]):
                result = self.run_route("ladder.py", *argv)
                self.assertTrue(result.stdout.startswith("REFUSED: context: "), result.stdout)

    def test_ordinary_ladder_routes_use_the_same_closed_schema(self):
        data = json.loads(LADDER.read_bytes())
        data["review_note"] = "draft"
        path = self.write("project/dex_k.json", data)
        self.write("terminal.lock", b"")
        for arguments in (("ladder.py", "render", path), ("run.py", "check", path),
                          ("terminal.py", "init", "--source", path, "--workspace", self.root / "terminal", "--json")):
            with self.subTest(route=arguments[:2]):
                result = self.run_route(*arguments)
                self.assertIn("unknown key 'review_note'", result.stdout + result.stderr)
        request = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "zal_ladder_read", "arguments": {}}}) + "\n"
        result = self.run_route("mcp.py", "--workspace", self.out, expected=0, stdin=request,
                                env={"ZAL_LADDER_DIR": str(path.parent)})
        packet = json.loads(result.stdout)["result"]
        self.assertFalse(packet["isError"], packet)
        statements = json.loads(packet["content"][0]["text"])["statements"]
        item = next(row for row in statements if row["id"] == "project:dex_k")
        self.assertEqual(item["status"], "refused", item)
        self.assertIn("unknown key 'review_note'", item["refusal"])

    def test_schema_refusals_do_not_enter_ladder_or_binding_processing(self):
        ladder = production("ladder")
        app = production("app_profile")
        effects = production("app_effects")
        data = json.loads(LADDER.read_bytes())
        data["review_note"] = "draft"
        with self.subTest(reader="ladder"), patch.object(ladder.Context, "_build", wraps=ladder.Context._build) as build:
            with self.assertRaisesRegex(ladder.Refusal, "unknown key 'review_note'"):
                ladder.Context.from_data(data, ladder.CONTEXT_SCHEMA)
            self.assertEqual(build.call_count, 0)
        for module, name, call in ((app, "_validate_binding", lambda: app._parse_binding(None, "[]")),
                                  (effects, "_field_checks", lambda: effects._admit_binding(None, {}, {}, "rev", "[]"))):
            with self.subTest(reader=name), patch.object(module, name, wraps=getattr(module, name)) as validate:
                with self.assertRaisesRegex(ValueError, "binding must have exactly the declared keys"):
                    call()
                self.assertEqual(validate.call_count, 0)

    def test_relational_context_is_an_explicit_file_dialect(self):
        ladder = production("ladder")
        source = HERE / "relational_profile/vendor/examples/owner_cars_context.json"
        data = json.loads(source.read_bytes())
        data["review_note"] = {"bound_value": 1.5}
        path = self.write("bridge.json", data)
        with self.assertRaisesRegex(ladder.Refusal, "unknown key 'review_note'"):
            ladder.Context.from_data(data)
        result = self.run_route("-m", "relational_profile", "lower", "--context", path,
                                "--text", "exists x in D: Owner(x)", "--domain-size", "2", expected=0)
        self.assertEqual(json.loads(result.stdout)["status"], "Lowered")


class TopLevelShapeTests(Routes):
    """F2: a decodable top-level value of the wrong type is the route's own refusal."""

    def test_wrong_top_level_type_is_refused_on_every_reported_row(self):
        wrong = self.write("wrong.json", b"[]")
        corpus = self.root / "corpus"
        corpus.mkdir()
        (corpus / "wrong.json").write_bytes(b"[]")
        contract = lowered_contract(self.root / "contract")
        (contract / "v2/policy.json").write_bytes(b"[]")
        rows = [
            ("run.py", "lift", contract, "--cli", sys.executable, "--max-checks", "1", "--seconds", "1",
             "--out", self.out),
            ("lift_reading.py", contract, self.out),
            ("ladder.py", "same", wrong, LADDER), ("ladder.py", "same", LADDER, wrong),
            ("ladder.py", "find", wrong, "--corpus", HERE / "examples/ladders"),
            ("ladder.py", "find", LADDER, "--corpus", corpus),
            ("ladder.py", "render", wrong), ("ladder.py", "lower", wrong),
            ("ladder.py", "parse", "--rung", "typed", "true", "--context", wrong),
            ("-m", "relational_profile", "lower", "--context", wrong, "--text", "true", "--domain-size", "1"),
            ("-m", "relational_profile", "run-ladder", self.out, "--context", wrong, "--text", "true",
             "--domain-size", "1"),
            ("-I", "relational_profile/__main__.py", "lower", "--context", wrong, "--text", "true", "--domain-size", "1"),
            ("-I", "relational_profile/__main__.py", "run-ladder", self.out, "--context", wrong, "--text", "true",
             "--domain-size", "1"),
            ("observations.py", "game", "examples/order2.zal", wrong, "--out", self.out),
        ]
        for argv in rows:
            with self.subTest(argv=[getattr(item, "name", str(item)) for item in argv[:3]]):
                self.run_route(*argv)
        self.write("wrong.json.lock", b"")
        with self.subTest(argv="terminal.py capture show"):
            self.run_route("terminal.py", "capture", "show", "--workspace", wrong, "--cli", sys.executable, expected=1)


class TemporalAssumptionsTests(Routes):
    def test_null_is_allowed_for_safety_and_requires_assumptions_for_eventuality(self):
        data = json.loads((HERE / "examples/temporal/vault_drain.json").read_bytes())
        data["assumptions"] = None
        source = self.write("safety.json", data)
        result = self.run_route("ladder.py", "render", source, expected=0)
        self.assertIn("Assumptions: none declared", result.stdout)
        data["formula"] = re.sub(r"\balways\b", "eventually", data["formula"], count=1)
        eventual = self.write("eventual.json", data)
        result = self.run_route("ladder.py", "render", eventual)
        self.assertIn("temporal:explicit-assumptions-required", result.stdout)

    def test_assumption_object_has_exactly_three_declared_fields(self):
        data = json.loads((HERE / "examples/temporal/vault_drain.json").read_bytes())
        data["assumptions"]["review_note"] = "typo"
        source = self.write("extra.json", data)
        result = self.run_route("ladder.py", "render", source)
        self.assertIn("$.assumptions: unknown key 'review_note'", result.stdout)


class CoverageTests(Routes):
    """F3: a decodable policy that is not the rules format, or that the native reader calls contract-invalid,
    exits 65 before --out exists, as COVERAGE_CARD says."""

    def coverage(self, contract, binary):
        result = self.run_route("run.py", "coverage", contract, "--zal", "examples/order2.zal", "--out", self.out,
                                expected=65, env={"ZENO_FCIS_BIN": str(binary)})
        self.assertEqual(result.stdout, "")
        refusal = json.loads(result.stderr)
        self.assertEqual((refusal["status"], refusal["authority"]), ("refused", "none"))
        return refusal

    def test_decodable_non_rules_policy_exits_65_before_output(self):
        contract = lowered_contract(self.root / "contract")
        for text in ("[]", '{"value":"\\ud800"}', '{"value":' + "[" * DEEP + "]" * DEEP + "}"):
            with self.subTest(policy=text[:20]):
                (contract / "v2/policy.json").write_text(text, encoding="ascii")
                self.assertIn("v2/policy.json", self.coverage(contract, sys.executable)["reason"])

    @unittest.skipUnless(NATIVE, "set COVERAGE_TEST_BIN to the pinned zeno-fcis CLI")
    def test_native_contract_invalid_exits_65_before_output(self):
        contract = lowered_contract(self.root / "contract")
        policy = json.loads((contract / "v2/policy.json").read_text())
        policy["template"] = ""
        (contract / "v2/policy.json").write_text(json.dumps(policy), encoding="ascii")
        self.assertIn("contract-invalid", self.coverage(contract, NATIVE)["reason"])


@unittest.skipUnless(NATIVE, "set COVERAGE_TEST_BIN to the pinned zeno-fcis CLI")
class LoopInitTests(Routes):
    """F4: a refused loop init leaves no workspace, and a later good init succeeds."""

    def test_refused_init_leaves_nothing_and_a_later_init_succeeds(self):
        bad = lowered_contract(self.root / "bad")
        policy = json.loads((bad / "v2/policy.json").read_text())
        policy["template"] = ""  # Decodes and passes the loop's schema; native export-program refuses it.
        (bad / "v2/policy.json").write_text(json.dumps(policy), encoding="ascii")
        good = lowered_contract(self.root / "good")
        target = self.root / "loop.json"
        self.write("loop.json.lock", b"")  # The advisory lock beside a workspace path is not output.
        self.run_route("terminal.py", "loop", "init", "--contract", bad, "--workspace", target, "--cli", NATIVE)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["bad", "good", "loop.json.lock"])
        result = subprocess.run([sys.executable, "-B", "terminal.py", "loop", "init", "--contract", good,
                                 "--workspace", target, "--cli", NATIVE], cwd=HERE, capture_output=True, text=True,
                                timeout=WATCHDOG_SECONDS)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertTrue(target.is_file())


class ServerTests(Routes):
    """F5 and F6: the launcher and the POST handler refuse malformed input without a traceback."""

    def test_launcher_refuses_undecodable_workspaces_with_the_ui_packet(self):
        for label, data in (("invalid UTF-8", b'{"value":"\xff"}'), ("raw control", b'{"value":"\x01"}'),
                            ("huge integer", b'{"value":' + b"9" * HUGE_INTEGER_DIGITS + b"}")):
            path = self.write(f"{label}.json", data)
            self.write(f"{label}.json.lock", b"")
            with self.subTest(fixture=label):
                result = self.run_route("server.py", "--workspace", path, "--port", "0")
                packet = json.loads(result.stderr)
                self.assertEqual((packet["status"], packet["authority"]), ("refused", "none"))
                self.assertTrue(packet["diagnostic"])
        # Failures outside the workspace decoder reach the entry point itself: an absent workspace and a source
        # file that is not UTF-8.
        self.write("absent.json.lock", b"")
        source = self.write("source.zal", b"zal 1;\n# \xff\n")
        for label, argv in (("absent workspace", ("--workspace", self.root / "absent.json")),
                            ("source not UTF-8", ("--source", source))):
            with self.subTest(fixture=label):
                result = self.run_route("server.py", *argv, "--port", "0")
                packet = json.loads(result.stderr)
                self.assertEqual((packet["status"], packet["authority"]), ("refused", "none"))

    def test_post_bodies_outside_their_schema_are_400_and_the_server_stays_up(self):
        server = subprocess.Popen([sys.executable, "-B", "server.py", "--port", "0"], cwd=HERE, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(server.kill)
        banner = server.stdout.readline()
        port = int(re.search(r"127\.0\.0\.1:(\d+)", banner)[1])
        base = f"http://127.0.0.1:{port}"
        html = urllib.request.urlopen(base + "/", timeout=WATCHDOG_SECONDS).read().decode()
        token = re.search(r"token='([^']+)'", html)[1]
        headers = {"Content-Type": "application/json", "X-ZAL-Client": token, "Host": f"127.0.0.1:{port}"}
        state = json.loads(urllib.request.urlopen(urllib.request.Request(base + "/api/state", headers=headers),
                                                  timeout=WATCHDOG_SECONDS).read())
        revision = state["model"]["revision"]
        bodies = {"30,000-deep body": b"[" * 30_000 + b"]" * 30_000,
                  "wrong top level": b"[]",
                  "deep trace inputs": json.dumps({"revision": revision, "inputs": nested(DEEP)}).encode(),
                  "unknown key": json.dumps({"revision": revision, "inputs": [], "extra": 1}).encode()}
        for label, body in bodies.items():
            with self.subTest(body=label):
                self.assertLessEqual(len(body), 96 * 1024)
                request = urllib.request.Request(base + "/api/trace", data=body, headers=headers, method="POST")
                try:
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        urllib.request.urlopen(request, timeout=WATCHDOG_SECONDS)
                except (ConnectionError, http.client.HTTPException) as error:
                    self.fail(f"the server closed the request without a response: {error!r}")
                self.assertEqual(caught.exception.code, 400)
                self.assertTrue(json.loads(caught.exception.read())["error"])
        ok = urllib.request.Request(base + "/api/trace", headers=headers, method="POST",
                                    data=json.dumps({"revision": revision, "inputs": []}).encode())
        self.assertEqual(json.loads(urllib.request.urlopen(ok, timeout=WATCHDOG_SECONDS).read())["trace"], [])
        server.kill()
        _, stderr = server.communicate(timeout=WATCHDOG_SECONDS)
        self.assertNotIn("Traceback", stderr)


class DenseBindingTests(unittest.TestCase):
    """F8: round 13's rendered-projection check keeps the 50,344-byte dense-Unicode binding refused, by name."""

    def test_dense_unicode_binding_is_refused_by_the_rendered_projection_check(self):
        import app_effects
        import app_profile
        from finite_resources import LEGACY_PARSER

        label = "é" * 300  # 300 UTF-16 units, two UTF-8 bytes and a six-byte ASCII escape per character.
        states = [f"s{i}" for i in range(LEGACY_PARSER.states)]
        events = [f"e{i}" for i in range(LEGACY_PARSER.events)]
        reasons = [f"reason_{state}_{event}" for state in states for event in events[1:]]
        rules = []
        for i, state in enumerate(states):
            send = ", send audit(n = 0) key 0" if i == 0 else ""
            rules.append(f"rule advance_{state}: {state} + {events[0]} [true] -> accept "
                         f"{states[(i + 1) % len(states)]}{send};")
            rules.extend(f"rule refuse_{state}_{event}: {state} + {event} [true] -> reject reason_{state}_{event} "
                         "unchanged;" for event in events[1:])
        source = "\n".join(["zal 2;", "finite state machine wide_labels;", "states " + ", ".join(states) + ";",
                            "events " + ", ".join(events) + ";", f"initial {states[0]};", "context none;",
                            "step atomic; frame control_and_variables;", "default reject not_enabled unchanged;",
                            "effects 1;", 'channel audit to "audit-desk" carries n in 0..=0;', *rules, ""])
        revision = app_effects.parse(source)[-1]

        def parse_fields(parsed):
            model, _, channels, sends, _, _ = parsed
            return model, channels, sends
        field = {"label": label, "unit": label}
        ui = {"title": label, "action": field, "control": field, "variables": {},
              "states": dict.fromkeys(states, label), "reasons": dict.fromkeys([*reasons, "not_enabled"], label),
              "events": {event: {"label": label, "consequential": i == 0} for i, event in enumerate(events)},
              "channels": {"audit": {"label": label, "fields": {"n": field}}}}
        text = json.dumps({"format": app_profile.FORMAT, "model_revision": revision, "observations": [], "ui": ui},
                          ensure_ascii=False, separators=(",", ":"))
        self.assertEqual(len(text.encode("utf-8")), 50_344)  # Round 13's control, within the raw 64 KiB cap.
        for call in (lambda: app_effects.lower(source, text),
                     lambda: app_effects.parse_binding(*parse_fields(app_effects.parse(source)), revision, text)):
            with self.assertRaisesRegex(app_effects.b.Refusal,
                                        r"^app-effects: rendered app-profile binding exceeds the app profile byte budget$"):
                call()


if __name__ == "__main__":
    unittest.main()
