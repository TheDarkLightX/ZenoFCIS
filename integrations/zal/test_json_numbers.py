"""Exact numeric meaning across the ZAL JSON readers: planted lexemes and a differential check.

Every reader that ingests ZAL JSON either keeps a number's exact decimal value or refuses it with a named
`json_numbers` reason. Accepted numbers agree three ways: the source lexeme, the in-memory model and its canonical
JSON output denote the same decimal. Readers that do not use the policy are listed below with the reason, so a new
reader cannot be added silently.
"""
from __future__ import annotations

import ast
from decimal import Decimal
import importlib.util
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import json_numbers as N  # noqa: E402
import app_profile  # noqa: E402
import codex_transport  # noqa: E402
import ladder  # noqa: E402
import loop_learn  # noqa: E402
import loop_strategy_modes  # noqa: E402
import loop_versions  # noqa: E402
import loop_workspace  # noqa: E402
import observations  # noqa: E402
import program_synthesis  # noqa: E402
import relational_observation  # noqa: E402
import report_numbers  # noqa: E402
import semantic_library  # noqa: E402
import terminal  # noqa: E402
import word_kernel  # noqa: E402
from finite_library import prototype  # noqa: E402
from zal_notation import core, normalizer  # noqa: E402

# Other modules put directories holding their own run.py first on sys.path, so load this CLI module by path.
_spec = importlib.util.spec_from_file_location("zal_run_cli", HERE / "run.py")
zal_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(zal_run)

SAFE = (1 << 53) - 1
ACCEPTED = ["0", "1", "-1", "9007199254740993", str(1 << 64), "123456789012345678901234567890", "1.0", "0.1",
            "1.50", "1e2", "1E2", "1e-07", "-0.0", "5e-324", "1.7976931348623157e308"]
REFUSED = {"-0": N.NEGATIVE_ZERO, "0.30000000000000001": N.INEXACT, "1e-400": N.INEXACT, "-1e-400": N.INEXACT,
           "1e400": N.NONFINITE, "-1e400": N.NONFINITE, "NaN": N.NONFINITE, "Infinity": N.NONFINITE,
           "-Infinity": N.NONFINITE, "9" * 4301: N.TOO_LONG, "1." + "0" * 4300: N.TOO_LONG}
MALFORMED = ["01", "+1", ".5", "1.", "0x10", "1e", "--1"]


def integral(lexeme):
    return not any(mark in lexeme for mark in ".eE")


def wrap(lexeme):
    return '{"v":' + lexeme + '}'


def file_reader(read):
    def reader(text):
        with tempfile.TemporaryDirectory(prefix="zal-json-numbers-") as folder:
            path = Path(folder) / "value.json"
            path.write_text(text, encoding="utf-8")
            return read(path)
    return reader


def contract_reader(text, read):
    """A contract directory whose v2/policy.json is the given text."""
    with tempfile.TemporaryDirectory(prefix="zal-json-numbers-contract-") as folder:
        root = Path(folder)
        (root / "v2").mkdir()
        (root / "project.zeno").write_text("", encoding="ascii")
        (root / "v2" / "policy.json").write_text(text, encoding="ascii")
        return read(root)


# Readers that return the parsed document, and keep every number whose exact value they can represent.
FULL = {
    "zal_notation.core.loads": lambda text: core.loads(text)["v"],
    "semantic_library.load": lambda text: semantic_library.load(text)["v"],
    "finite_library.prototype hooks": lambda text: json.loads(text, **prototype._number_hooks())["v"],
    "ladder hooks": lambda text: json.loads(text, **ladder._number_hooks())["v"],
    "loop_learn.strict_json": lambda text: loop_learn.strict_json(text)["v"],
    "run.user_json": lambda text: zal_run.user_json(text)["v"],
}
# Readers that admit integers only; fraction lexemes keep each reader's own refusal.
INTEGER = {
    "loop_versions.strict_json": lambda text: loop_versions.strict_json(text)["v"],
    "observations.decode": lambda text: observations.decode(text)["v"],
    "relational_observation.load_profile": file_reader(lambda path: relational_observation.load_profile(path)[0]["v"]),
    "word_kernel.read_json": file_reader(lambda path: word_kernel.read_json(path)["v"]),
    "terminal.trace_inputs": lambda text: terminal.trace_inputs(
        '[{"event":"submit","context":' + text + '}]')[0]["context"]["v"],
}
# Readers whose structure checks follow parsing; only their number refusals are observable here.
REFUSING = {
    "app_profile._parse_binding": lambda text: app_profile._parse_binding(None, text),
    "program_synthesis._binding": lambda text: program_synthesis._binding(text.encode(), None),
    "loop_strategy_modes.strict_problem": lambda text: loop_strategy_modes.strict_problem(text),
    "finite_library.prototype.loads": lambda text: prototype.loads(text),
    "ladder.load": file_reader(ladder.load),
    "ladder.file_theory": file_reader(ladder.file_theory),
    "loop_workspace.fields_of": lambda text: contract_reader(text, loop_workspace.fields_of),
}

# Every other json.load(s) call under integrations/zal, by "path:function", with why it does not use the policy.
UNCOVERED = {
    "machine_lenses.py:audit_symmetry": "internal: canonical configurations and letters from interpreted source table",
    "machine_lenses.py:cell": "internal: canonical interpreter-generated outcome",
    "machine_lenses.py:execution_view": "internal: canonical interpreter outcome in an owned tree node",
    "machine_lenses.py:restore_symmetry": "internal: canonical interpreted configuration; candidate rows are admitted separately",
    "machine_lenses.py:restore_tree": "internal: replayed canonical interpreter outcomes",
    "machine_lenses.py:symmetry_view": "internal: canonical enumerated configurations and letters",
    "finite_machine.py:Step.accepted": "internal: canonical interpreter-generated outcome, never outside JSON",
    "finite_machine.py:trace": "internal: canonical interpreted machine letters",
    "simulation.py:check": "internal: canonical owned configurations, letters and interpreter outcomes",
    "simulation.py:check.observed": "internal: canonical interpreter outcome projected by admitted field names",
    "simulation.py:check.product_trace": "internal: canonical letters from interpreted source tables",
    # Canonical values already admitted/generated by these tools, not outside JSON.
    "finite_program.py:evaluate": "internal: owned snapshot and returned value serialized by canonical()",
    "finite_program.py:evaluate.run": "internal: immutable constant compiled through canonical()",
    "finite_routes.py:envelope": "internal: normalize owned finite-library result tuples",
    "loop_workspace.py:LoopWorkspace._dispatch": "internal: canonical Act payload admitted by parse_act",
    "negative_memory.py:render_act": "internal: canonical immutable Act payload admitted by parse_act",
    "negative_memory.py:from_event": "internal: canonical immutable Act payload from the checked transcript",
    "problem_card.py:interpret": "internal: canonical values enumerated by the finite type interpreter",
    "problem_card.py:assessed_relation": "internal: canonical finite relation and fault records",
    "problem_card.py:problem_evidence": "internal: owned canonical statement and enumerated relation",
    "problem_card.py:generate": "internal: canonical enumerated relation and fault records",
    "shift_check.py:_interpret_card": "internal: canonical tool-enumerated relation values",
    "shift_fibres.py:report": "internal: canonical interpreted relation values; no outside JSON or supplied answer table",
    "shift_fibres.py:report.values": "internal: canonical target-universe values from the completed interpreter table",
    "shift_repair.py:Repair._tabulate": "internal: canonical interpreted relation values",
    "shift_repair.py:Repair._tabulate.answers": "internal: canonical target-universe values",
    "shift_repair.py:Repair._tabulate.decode": "internal: canonical source-input values",
    "shift_value_cost.py:evaluate": "internal: canonical tool-enumerated relation values",
    "run.py:dispatch": "internal: normalize owned converted model tuples for its evidence card",
    "refund_provenance.py:check": "own output: source map generated by factory, compared with original model",
    "refund_recovery.py:produce": "internal: canonical configuration keys generated in this invocation",
    "refund_recovery.py:validate": "internal: canonical configuration keys, regenerated factory files and binding previously admitted by _parse_binding",
    "refund_recovery.py:scope": "provenance only: returned plan is not a decision; semantic results require independent replay",
    "results.py:Record.wire": "internal: owned canonical bytes generated by Record",
    "results.py:normalize_legacy": "internal: adapter for independently replayed legacy tool output; status alone has no authority",
    "review_workspace.py:consequences": "own output: generated and retained effect plans for display comparison",
    # Existing offline QA scripts decode their fixtures/tool replies, never decide a user proposal.
    "check_review_corpus.py:run": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs.py:controls_br2": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs.py:controls_br5": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs11.py:policy_cases.native_budget": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs2.py:controls_b23": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs3.py:controls_b34": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs3.py:main": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs4.py:plan_adapter": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs4.py:controls_b41": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs4.py:controls_provenance.observe": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs4.py:controls_binding.observe": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs4.py:main": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs5.py:run": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs6.py:run": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs8.py:provenance_controls": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs8.py:routing_controls": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs8.py:run": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_repairs9.py:run": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:numeric_boundary": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:deep_fields": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:mutate.decode": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:mutate": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:mutate.edit": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:pools": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:repair_adapter_hashes": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:envelopes": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:finish_replay": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_sweeps.py:main": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_workspace.py:Replay.__init__": "developer QA tool: fixture or observed reply, no decision authority",
    "check_review_workspace.py:main": "developer QA tool: fixture or observed reply, no decision authority",
    # Open: these ingest outside JSON and still use plain number parsing.
    "category_profile/adapter.py:_capture": "own protocol: pinned category capsule",
    "category_profile/provider/build.py:main": "own protocol: pinned category capsule",
    "category_profile/provider/main.py:<module>": "own protocol: pinned category capsule",
    "category_profile/provider/profile.py:prepare_request": "own protocol: pinned category capsule",
    "category_profile/provider/profile.py:captured": "own protocol: pinned category capsule",
    "category_profile/provider/profile.py:binding": "own protocol: pinned category capsule",
    "category_profile/provider/profile.py:execute": "own protocol: pinned category capsule",
    "category_profile/provider/profile.py:main": "own protocol: pinned category capsule",
    "relational_profile/bridge.py:_scope_identity": "own exact handling: decimal tokens kept as typed strings",
    "relational_profile/bridge.py:_context_descriptor": "internal: compares the bundled registry",
    "relational_profile/profile.py:_load_manifest": "own protocol: pinned relational manifest",
    "relational_profile/qualify.py:main": "own protocol: a vendored relational example request",
    "relational_profile/qualify.py:main.evidence": "own protocol: evidence the upstream suites write in this run",
    "relational_profile/qualify.py:mutations.worker": "own protocol: a compiled mutant worker's reply",
    "run.py:ladder_json_refusal": "routing only: the ladder tool reads the file again",
    "zal_notation/syntax.py:parse_text.scan": "decodes a JSON string literal; no number can occur",
    "loop_doors.py:family_instances": "repository data under core-components",
    "ladder.py:<module>": "repository data: the bundled ladder registry",
    # Internal: copies or re-reads of data this process already holds or wrote in canonical form.
    "loop_learn.py:specification": "internal copy", "loop_learn.py:view": "internal copy",
    "loop_versions.py:handle": "internal copy", "observation_diagrams.py:render": "internal copy",
    "observation_diagrams.py:_observation_label": "internal: labels written by the adapter",
    "server.py:Workspace.view": "internal copy", "server.py:Workspace.notify": "internal copy",
    "workflow.py:owned_examples": "internal copy", "workflow.py:Session.__init__": "internal copy",
    "workflow.py:Session.example_comparison": "internal copy", "workflow.py:Session.record": "internal copy",
    "workflow.py:Session.view": "internal copy", "zal_notation/lenses.py:check": "internal: labels written by the projection",
    "zal_notation/lenses.py:SourceSnapshot.context": "internal copy", "zal_notation/normalizer.py:alpha_normalize": "internal copy",
    "app_profile.py:lower": "own output: source map written by the factory",
    "app_profile.py:_main": "own output: source map written by the factory",
    "loop_workspace.py:LoopWorkspace._prepare_subject": "owned family manifest and core-instance metadata",
    "input_schema.py:decode": "delegates numeric hooks to the separately inventoried schema callers",
    "loop_coverage.py:native_contract_check": "native CLI reply: only its error code is read, never a decision",
    "qa/deep_json_routes.py:check_route": "developer QA tool: fixture or observed reply, no decision authority",
    "qa/deep_json_routes.py:deep_evidence_workspace": "developer QA tool: its own generated workspace fixture",
    "qa/deep_json_routes.py:recorded_attempt": "developer QA tool: checks the route's attempt record and reply",
    "withdrawal_pilot.py:load_graph": "checked tool output: the native graph CLI",
    "check_lowering.py:run": "checked tool output", "factory.py:refine_check": "checked tool output",
    "loop_coverage.py:Judge.review": "checked tool output", "loop_doors.py:run": "checked tool output",
    "probe_codex.py:probe": "checked tool output", "withdrawal_pilot.py:native": "checked tool output",
    "check_loop_workspace.py:historical_incomplete": "developer check tool",
    "check_loop_workspace.py:drift_workspace": "developer check tool",
    "check_withdrawal_pilot.py:bind_source": "developer check tool", "check_withdrawal_pilot.py:planted": "developer check tool",
    "setup.py:claude_config": "developer setup tool",
}


def json_reads(path):
    """(function, covered) for each JSON loader, including the schema decoder at its call site."""
    found = []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    schema_aliases = {"S", "input_schema"}  # ladder.py also loads the validator as S from captured bytes.
    decoder_aliases = set()
    for statement in ast.walk(tree):
        if isinstance(statement, ast.Import):
            schema_aliases.update(alias.asname or alias.name for alias in statement.names if alias.name == 'input_schema')
        if isinstance(statement, ast.ImportFrom) and statement.module == 'input_schema':
            decoder_aliases.update(alias.asname or alias.name for alias in statement.names if alias.name == 'decode')

    def walk(node, where):
        for child in ast.iter_child_nodes(node):
            inner = where
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = child.name if where == "<module>" else where + "." + child.name
            if isinstance(child, ast.Call):
                call = child.func
                owner = call.value.id if isinstance(call, ast.Attribute) and isinstance(call.value, ast.Name) else None
                schema_decode = ((owner in schema_aliases and call.attr == 'decode') or
                                 (isinstance(call, ast.Name) and call.id in decoder_aliases))
                if not (schema_decode or (owner == 'json' and call.attr in ('load', 'loads'))):
                    walk(child, inner)
                    continue
                # zal_notation/core.py and finite_library/prototype.py write the same policy inline as
                # _number_hooks(), because the category capsule pins their import closure.
                names = {arg.arg for arg in child.keywords}
                required = {'parse_int', 'parse_float', 'parse_constant'} if schema_decode else {'parse_int'}
                covered = required <= names or any(arg.arg is None and ast.unparse(arg.value).split("(")[0] in
                        ("json_numbers.hooks", "json_numbers.integer_only", "_number_hooks") for arg in child.keywords)
                found.append((where, covered))
            walk(child, inner)
    walk(tree, "<module>")
    return found


class Policy(unittest.TestCase):
    def loads(self, lexeme):
        return json.loads(wrap(lexeme), **N.hooks(N.raising(ValueError)))["v"]

    def test_accepted_numbers_keep_their_exact_decimal_value(self):
        for lexeme in ACCEPTED:
            with self.subTest(lexeme=lexeme):
                value = self.loads(lexeme)
                self.assertIs(type(value), int if integral(lexeme) else float)
                self.assertEqual(Decimal(json.dumps(value)), Decimal(lexeme))
        self.assertEqual(math.copysign(1, self.loads("-0.0")), -1.0)

    def test_planted_lexemes_refuse_with_their_reason(self):
        for lexeme, reason in REFUSED.items():
            with self.subTest(lexeme=lexeme[:20]), self.assertRaisesRegex(ValueError, "^" + reason + ": "):
                self.loads(lexeme)
        for lexeme in MALFORMED:
            with self.subTest(lexeme=lexeme), self.assertRaises(json.JSONDecodeError):
                self.loads(lexeme)


class IntegerOnly(unittest.TestCase):
    def loads(self, lexeme):
        return json.loads(wrap(lexeme), **N.integer_only(N.raising(ValueError), N.I128))["v"]

    def test_contract_policy_numbers_match_the_rust_rules_reader(self):
        for lexeme in ("0", "-1", str((1 << 127) - 1), str(-(1 << 127))):
            self.assertEqual(self.loads(lexeme), int(lexeme))
        cases = {"-0": N.NEGATIVE_ZERO, "1.0": N.NOT_INTEGER, "1e2": N.NOT_INTEGER, "0.5": N.NOT_INTEGER,
                 str(1 << 127): N.OUT_OF_RANGE, str(-(1 << 127) - 1): N.OUT_OF_RANGE, "NaN": N.NONFINITE,
                 "9" * 4301: N.TOO_LONG}
        for lexeme, reason in cases.items():
            with self.subTest(lexeme=lexeme[:20]), self.assertRaisesRegex(ValueError, "^" + reason + ": "):
                self.loads(lexeme)

    def test_policy_readers_refuse_by_name(self):
        for lexeme, reason in (("1.0", N.NOT_INTEGER), ("-0", N.NEGATIVE_ZERO), (str(1 << 127), N.OUT_OF_RANGE)):
            with self.subTest(lexeme=lexeme), self.assertRaisesRegex(ValueError, "v2/policy.json: " + reason):
                contract_reader(wrap(lexeme), loop_workspace.fields_of)


class Readers(unittest.TestCase):
    def test_schema_decoder_calls_require_the_caller_numeric_hooks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'sample.py'
            path.write_text('''import input_schema as aliases
from input_schema import decode as decode_value

def bypass(text):
    return aliases.decode(text, schema, refuse)

def direct(text):
    return decode_value(text, schema, refuse)

def covered(text):
    return S.decode(text, schema, refuse, **json_numbers.hooks(reject))
''')
            self.assertEqual(json_reads(path), [('bypass', False), ('direct', False), ('covered', True)])

    def test_full_readers_agree_with_source_and_canonical_form(self):
        for lexeme in ACCEPTED:
            values = {name: read(wrap(lexeme)) for name, read in FULL.items()}
            with self.subTest(lexeme=lexeme):
                first = next(iter(values.values()))
                for name, value in values.items():
                    self.assertIs(type(value), type(first), name)
                    self.assertEqual(json.dumps(value), json.dumps(first), name)
                self.assertEqual(Decimal(json.dumps(first)), Decimal(lexeme))
                token = normalizer.canonical_json(wrap(lexeme))["result"][5:-1]
                self.assertEqual(token, lexeme, "the exact-token reader keeps the source spelling")

    def test_integer_readers_agree_and_keep_their_fraction_refusal(self):
        for lexeme in ACCEPTED:
            for name, read in INTEGER.items():
                with self.subTest(reader=name, lexeme=lexeme):
                    if integral(lexeme):
                        self.assertEqual(read(wrap(lexeme)), int(lexeme))
                    else:
                        with self.assertRaises(ValueError):
                            read(wrap(lexeme))

    def test_every_reader_refuses_planted_lexemes_by_name(self):
        policy = {**dict.fromkeys(FULL, "full"), **dict.fromkeys(INTEGER, "integer"),
                  "app_profile._parse_binding": "full", "program_synthesis._binding": "integer",
                  "finite_library.prototype.loads": "full", "ladder.load": "full", "ladder.file_theory": "full",
                  "loop_workspace.fields_of": "policy",
                  "loop_strategy_modes.strict_problem": "integer"}
        readers = {**FULL, **INTEGER, **REFUSING}
        for lexeme, reason in REFUSED.items():
            for name, read in readers.items():
                # Integer-only readers refuse fractions and NaN/Infinity with their own existing reasons.
                whole = integral(lexeme) and lexeme[-1].isdigit()
                named = policy[name] in ("full", "policy") or whole
                expected = reason
                if policy[name] == "policy" and not whole:
                    # Contract policy readers admit integers only, as the Rust contract reader does.
                    expected = N.NONFINITE if lexeme.lstrip("-") in ("NaN", "Infinity") else N.NOT_INTEGER
                with self.subTest(reader=name, lexeme=lexeme[:20]):
                    with self.assertRaises(ValueError) as caught:
                        read(wrap(lexeme))
                    if named:
                        self.assertIn(expected + ": ", str(caught.exception))
        for lexeme in MALFORMED:
            for name, read in readers.items():
                with self.subTest(reader=name, lexeme=lexeme), self.assertRaises(ValueError):
                    read(wrap(lexeme))

    def test_mcp_requests_refuse_planted_numbers_by_name(self):
        with tempfile.TemporaryDirectory(prefix="zal-json-numbers-mcp-") as folder:
            lines = [json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})[:-1] + ',"params":{"v":' + lexeme + "}}"
                     for lexeme in ("1e400", "-0", "0.30000000000000001")]
            done = subprocess.run([sys.executable, "-B", str(HERE / "mcp.py"), "--workspace", str(Path(folder) / "ws.json")],
                                  input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=60, check=False)
            replies = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual([reply["error"]["message"].split(":")[1].strip() for reply in replies],
                         [N.NONFINITE, N.NEGATIVE_ZERO, N.INEXACT])

    def agent_session(self, lines):
        """Feed newline-delimited messages from a stand-in app-server process through the real reader."""
        events = []
        client = codex_transport.AppServer(events.append, executable=sys.executable)
        script = "import sys\nfor line in sys.argv[1:]:\n    sys.stdout.write(line + '\\n')\n"
        client.process = subprocess.Popen([sys.executable, "-c", script, *lines], stdout=subprocess.PIPE)
        try:
            client._read()
        finally:
            client.process.wait(timeout=30)
            client.process.stdout.close()
        return events

    def test_agent_transport_keeps_exact_numbers_or_closes_with_the_reason(self):
        kept = self.agent_session(['{"method":"item/agentMessage/delta","params":{"v":0.1,"w":18446744073709551616}}'])
        self.assertEqual(kept[0]["params"], {"v": 0.1, "w": 1 << 64})
        self.assertEqual(kept[-1]["method"], "zal/transportError")
        for lexeme, reason in (("1e400", N.NONFINITE), ("-0", N.NEGATIVE_ZERO), ("0.30000000000000001", N.INEXACT)):
            with self.subTest(lexeme=lexeme):
                events = self.agent_session(['{"method":"first","params":{}}',
                                             '{"method":"second","params":{"v":' + lexeme + '}}',
                                             '{"method":"third","params":{}}'])
                self.assertEqual([event["method"] for event in events], ["first", "zal/transportError"])
                self.assertEqual(events[1]["params"]["message"], f"agent message: {reason}: {lexeme}")

    @unittest.skipUnless(shutil.which("node"), "the browser runtime differential needs node")
    def test_browser_runtime_agrees_except_beyond_the_safe_integer_range(self):
        script = ('const fs=require("fs");const rows=JSON.parse(fs.readFileSync(0,"utf8"));'
                  'process.stdout.write(JSON.stringify(rows.map(t=>JSON.stringify(JSON.parse(t)))));')
        done = subprocess.run(["node", "-e", script], input=json.dumps(ACCEPTED), capture_output=True, text=True,
                              timeout=60, check=True)
        diverged = [lexeme for lexeme, shown in zip(ACCEPTED, json.loads(done.stdout)) if Decimal(shown) != Decimal(lexeme)]
        beyond = [lexeme for lexeme in ACCEPTED if integral(lexeme) and abs(int(lexeme)) > SAFE]
        self.assertEqual(diverged, beyond)
        self.assertTrue(all(type(report_numbers.encode(int(lexeme))) is str for lexeme in beyond),
                        "the browser route receives integers beyond 2^53-1 as decimal strings")

    def test_every_json_reader_uses_the_policy_or_is_listed(self):
        uncovered, covered = set(), 0
        for path in sorted(HERE.rglob("*.py")):
            relative = path.relative_to(HERE).as_posix()
            if (path.name.startswith("test_") or "tests" in path.parts or "vendor" in path.parts
                    or "__pycache__" in path.parts or path.name == "json_numbers.py"):
                continue
            for where, ok in json_reads(path):
                covered += ok
                if not ok:
                    uncovered.add(f"{relative}:{where}")
        self.assertEqual(sorted(uncovered - set(UNCOVERED)), [], "a new JSON reader needs the policy or a listed reason")
        self.assertEqual(sorted(set(UNCOVERED) - uncovered), [], "a listed reader no longer exists or now uses the policy")
        self.assertGreaterEqual(covered, 19)


if __name__ == "__main__":
    unittest.main()
