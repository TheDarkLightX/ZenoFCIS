"""Optional positive caller caps; default admission is bounded by measured work."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

import adt
import behavior2
import effects
from behavior import Refusal
from finite_resources import LEGACY_PARSER, parser_caps

HERE = Path(__file__).parent
EXAMPLES = HERE / "examples"
CONTRACT = HERE.parents[1] / "examples/guide-counter"

# The 2.8 baseline geometric refusal thresholds. Tests also exercise them as caller policies.
OLD_CONFIGURATIONS = 4096
OLD_TUPLES = 16384
OLD_RANGE_VALUES = 64
OLD_STATEMENTS = 96
OLD_VARIABLES = 4
OLD_RULES = 32
OLD_FORMULA_NODES = 128

# The review's duplicate-flag witness uses the smallest positive cap and a
# loose cap that admits the four configurations of the shipped order example.
STRICT_DOMAIN_CAP = 1
LOOSE_DOMAIN_CAP = 100
# The review measured the relay's larger carrier rendering and typed rendering.
RELAY_CARRIER_BYTES = 1405
RELAY_TYPED_BYTES = 1471
# The round-8 review padded the shipped refund to its 867-byte English carrier.
REFUND_SOURCE_BYTES = 867
# The round-10 review measured shell_effects.zal and its canonical English rendering.
EFFECT_SIGNATURE_SOURCE_BYTES = 6836
EFFECT_SIGNATURE_ENGLISH_BYTES = 7932

# 2 states x 9 x 9 values = 162 configurations; 162 x 1 event x 2 contexts x 9 x 9 inputs = 26244 tuples.
WIDE = """zal 2;
machine wide_slot;
states empty, holding;
events record;
context authorized;
input cmd_key in 0..=8;
input cmd_value in 0..=8;
var key in 0..=8 initially 0;
var value in 0..=8 initially 0;
initial empty;
step atomic; frame control_and_variables;
default reject r200_not_authorized unchanged;
rule first: empty + record [authorized] -> accept holding, key = cmd_key, value = cmd_value;
rule again: holding + record [authorized] -> accept holding, key = cmd_key, value = cmd_value;
"""


class DomainCapsTests(unittest.TestCase):
    def test_effect_signature_round_trip_uses_explicit_byte_cap(self):
        source = EXAMPLES / "shell_effects.zal"
        self.assertEqual(source.stat().st_size, EFFECT_SIGNATURE_SOURCE_BYTES)
        first_line = source.read_text(encoding="ascii").splitlines()[0]
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-effect-round-trip-")))
        english = scratch / "shell_effects.english"
        exact = ("--max-source-bytes", EFFECT_SIGNATURE_ENGLISH_BYTES)
        rendered = self.run_cli(*exact, "render", source, "--to", "english")
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        english.write_bytes(rendered.stdout.encode("ascii"))
        self.assertEqual(english.stat().st_size, EFFECT_SIGNATURE_ENGLISH_BYTES)
        symbolic_check = self.run_cli(*exact, "check", source)
        english_check = self.run_cli(*exact, "check", english, "--syntax", "english")
        self.assertEqual(symbolic_check.returncode, 0, symbolic_check.stderr)
        self.assertEqual(english_check.returncode, 0, english_check.stderr)
        self.assertEqual(json.loads(english_check.stdout)["revision"],
                         json.loads(symbolic_check.stdout)["revision"])

        for limit in (EFFECT_SIGNATURE_SOURCE_BYTES, EFFECT_SIGNATURE_ENGLISH_BYTES - 1):
            for args in (("render", source, "--to", "english"), ("check", source)):
                with self.subTest(limit=limit, command=args[0]):
                    result = self.run_cli("--max-source-bytes", limit, *args)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    reason = f"Canonical model exceeds {limit} source bytes"
                    self.assertEqual(json.loads(result.stderr), {
                        "status": "refused", "diagnostic": reason,
                        "source_diagnostic": {
                            "schema": "zal/source-diagnostic/1", "code": "controlled-grammar",
                            "reason": reason, "location": {"file": str(source), "line": 1, "column": 1},
                            "suggested_fix": "Use one complete controlled-grammar declaration per line; "
                                             "see docs/zal/GRAMMAR.md.",
                            "source_line": first_line, "location_scope": "operation",
                        },
                        "authority": "none",
                    })

    def assert_effect_refusal(self, result, diagnostic):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        packet = json.loads(result.stderr)
        self.assertEqual(packet["status"], "refused")
        self.assertEqual(packet["diagnostic"], diagnostic)
        self.assertEqual(packet["source_diagnostic"]["reason"], diagnostic)
        self.assertEqual(packet["authority"], "none")

    def test_effect_signature_default_input_refusal_names_64_kib(self):
        limit = LEGACY_PARSER.source_bytes
        raw = (EXAMPLES / "shell_effects.zal").read_bytes()
        exact = raw + b"#" + b" " * (limit - len(raw) - len(b"#\n")) + b"\n"
        self.assertEqual(len(exact), limit)
        source = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-effect-input-"))) / "shell.zal"
        source.write_bytes(exact)
        control = self.run_cli("check", source)
        self.assertEqual(control.returncode, 0, control.stderr)
        self.assertEqual(json.loads(control.stdout)["status"], "pass-with-scope")
        source.write_bytes(exact + b" ")
        self.assertEqual(source.stat().st_size, limit + 1)
        for args in (("check", source), ("render", source, "--to", "english")):
            with self.subTest(command=args[0]):
                self.assert_effect_refusal(self.run_cli(*args), "Source must be ASCII text at most 64 KiB")

    def effect_source_with_english_bytes(self, english_bytes):
        """shell_effects.zal plus padding statements whose canonical English rendering has english_bytes bytes.

        Each statement renders on its own line, so the measured growths add; fixed-width names keep each
        growth independent of its position. The callers check the resulting size through the CLI.
        """
        base = (EXAMPLES / "shell_effects.zal").read_text(encoding="ascii")
        start = len(effects.parse(base).render(True))

        def growth(line):
            return len(effects.parse(base + line + "\n").render(True)) - start

        def record(index, fields):
            members = ", ".join(f"f{field:02d}: list ..=1 of int 0..=1" for field in range(fields))
            return f"type Pad{index:02d} = {{{members}}};"

        def law(statement):
            return f'law 65535 pad: "{statement}";'

        full = growth(record(0, adt.MAX_MEMBERS))
        law_overhead = growth(law("s")) - len("s")
        count = (english_bytes - start - law_overhead) // full
        rest = english_bytes - start - law_overhead - count * full
        for fields in range(adt.MAX_MEMBERS + 1):
            last = [record(count, fields)] if fields else []
            statement = rest - sum(map(growth, last))
            if statement > 0 and re.fullmatch(effects.STATEMENT_TEXT, "s" * statement):
                break
        else:
            self.fail(f"no padding reaches {english_bytes} English bytes")
        lines = [record(index, adt.MAX_MEMBERS) for index in range(count)] + last + [law("s" * statement)]
        return base + "".join(line + "\n" for line in lines)

    def test_effect_signature_default_canonical_refusal_names_64_kib(self):
        limit = LEGACY_PARSER.source_bytes
        source = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-effect-canonical-"))) / "shell.zal"
        source.write_text(self.effect_source_with_english_bytes(limit), encoding="ascii")
        self.assertLessEqual(source.stat().st_size, limit)
        control = self.run_cli("render", source, "--to", "english")
        self.assertEqual(control.returncode, 0, control.stderr)
        self.assertEqual(len(control.stdout.encode("ascii")), limit)
        source.write_text(self.effect_source_with_english_bytes(limit + 1), encoding="ascii")
        # The input fits the default; only the canonical English rendering is one byte over it.
        self.assertLessEqual(source.stat().st_size, limit)
        for args in (("check", source), ("render", source, "--to", "english")):
            with self.subTest(command=args[0]):
                self.assert_effect_refusal(self.run_cli(*args),
                                           "Canonical symbolic or English source exceeds 64 KiB")

    def test_effect_app_input_errors_are_structured_on_both_entry_points(self):
        refund = HERE.parents[1] / "examples/zal-apps/refund"
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-effect-input-")))
        missing = scratch / "missing.zal"
        invalid = scratch / "binding.json"
        invalid.write_text("{broken", encoding="ascii")
        routes = ((HERE / "run.py", "effect-app"), (HERE / "app_effects.py",))
        for route in routes:
            for source, binding, reason in (
                (missing, refund / "binding.json", missing.name),
                (refund / "model.zal", invalid, "Expecting property name"),
            ):
                with self.subTest(entry=route[0].name, reason=reason):
                    result = subprocess.run(
                        [sys.executable, "-B", *map(str, route), "--source", str(source),
                         "--binding", str(binding), "--plan"],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    packet = json.loads(result.stderr)
                    self.assertEqual(packet["status"], "refused")
                    self.assertIn(reason, packet["reason"])
                    self.assertEqual(packet["authority"], "none")

    def test_effect_app_refuses_wrong_event_binding_shapes_on_both_entry_points(self):
        refund = HERE.parents[1] / "examples/zal-apps/refund"
        shipped = (refund / "binding.json").read_text(encoding="utf-8")
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-effect-events-")))
        no_events = json.loads(shipped)
        del no_events["ui"]["events"]
        text_event = json.loads(shipped)
        text_event["ui"]["events"]["approve"] = "x"
        no_approve = json.loads(shipped)
        del no_approve["ui"]["events"]["approve"]
        routes = ((HERE / "run.py", "effect-app"), (HERE / "app_effects.py",))
        for label, binding, reason in (
            ("no-events", no_events, "ui must have exactly the declared keys"),
            ("text-event", text_event, "event approve must have exactly the declared keys"),
            ("no-approve", no_approve, "ui.events must name every declared item exactly once"),
        ):
            path = scratch / f"{label}.json"
            path.write_text(json.dumps(binding, indent=2) + "\n", encoding="utf-8")
            for route in routes:
                with self.subTest(entry=route[0].name, binding=label):
                    result = subprocess.run(
                        [sys.executable, "-B", *map(str, route), "--source", str(refund / "model.zal"),
                         "--binding", str(path), "--plan"],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(json.loads(result.stderr), {
                        "status": "refused", "reason": "app-binding: " + reason, "authority": "none",
                    })

    def test_repeated_domain_flags_use_the_positive_minimum(self):
        order = EXAMPLES / "order2.zal"
        model = behavior2.parse(order.read_text(encoding="ascii"))
        # The suite also imports other command drivers named run.
        main = run_path(str(HERE / "run.py"))["main"]

        def policy_at_admission(*_):
            with behavior2.domain_caps() as caps:
                self.assertEqual(caps, {cap: STRICT_DOMAIN_CAP})
            return model

        command = ("render", str(order), "--to", "symbolic")
        # Observe the policy at real CLI dispatch for all flags, including
        # those that govern features absent from this model, such as traces.
        with patch.object(sys, "path", sys.path.copy()):
            for cap in behavior2.DOMAIN_CAPS:
                flag = "--max-" + cap.replace("_", "-")
                tight = (flag, str(STRICT_DOMAIN_CAP))
                loose = (flag, str(LOOSE_DOMAIN_CAP))
                for label, args in (
                    ("root", (*tight, *loose, *command)),
                    ("command", (*command, *tight, *loose)),
                    ("both", (*tight, *loose, *command, *loose, *loose)),
                    ("command tighter", (*loose, *command, *tight)),
                ):
                    with self.subTest(flag=flag, repeat=label), redirect_stdout(StringIO()):
                        with patch.object(behavior2, "parse_any", side_effect=policy_at_admission) as parse:
                            self.assertEqual(main(args), 0)
                        parse.assert_called_once()
                invalid = (flag, "0")
                for label, args in (
                    ("root", (*invalid, *loose, *command)),
                    ("command", (*command, *invalid, *loose)),
                ):
                    with self.subTest(flag=flag, invalid=label), redirect_stderr(StringIO()) as errors:
                        with redirect_stdout(StringIO()), self.assertRaises(SystemExit) as refusal:
                            main(args)
                        self.assertEqual(refusal.exception.code, 2)
                        self.assertIn("positive integer", errors.getvalue())

        flag = "--max-configurations"
        for args in (
            ("check", order, flag, STRICT_DOMAIN_CAP, flag, LOOSE_DOMAIN_CAP),
            (flag, LOOSE_DOMAIN_CAP, "check", order, flag, STRICT_DOMAIN_CAP),
        ):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn(f"caller allows at most {STRICT_DOMAIN_CAP} configurations", result.stderr)

    def test_typed_renderings_use_explicit_byte_cap_on_render_and_check(self):
        relay = EXAMPLES / "relay_typed.zal"
        for args in (
            ("render", relay, "--to", "english"),
            ("render", relay, "--to", "symbolic"),
            ("check", relay),
        ):
            with self.subTest(command=args[0], target=args[-1]):
                rejected = self.run_cli(*args, "--max-source-bytes", RELAY_CARRIER_BYTES)
                accepted = self.run_cli(*args, "--max-source-bytes", RELAY_TYPED_BYTES)
                self.assertEqual(accepted.returncode, 0, accepted.stderr)
                if args[0] == "render":
                    size = len(accepted.stdout.encode("ascii"))
                    self.assertLessEqual(size, RELAY_TYPED_BYTES)
                    if args[-1] == "english":
                        self.assertEqual(size, RELAY_TYPED_BYTES)
                self.assertEqual(rejected.returncode, 2, rejected.stderr or repr(len(rejected.stdout)))
                self.assertEqual(rejected.stdout, "")
                packet = json.loads(rejected.stderr)
                self.assertEqual(packet["status"], "refused")
                self.assertEqual(packet["diagnostic"], f"Canonical model exceeds {RELAY_CARRIER_BYTES} source bytes")
                self.assertEqual(packet["authority"], "none")

    def test_typed_admission_keeps_both_default_renderings_parseable(self):
        from adt import MAX_MEMBERS, MAX_TYPES

        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-typed-round-trip-")))
        source = scratch / "wide.zal"
        # The field name length keeps symbolic syntax within the parser budget
        # while the English spelling of the maximum record inventory overflows.
        members = ", ".join(f"field{i:02}abcdefghijklmn: bool" for i in range(MAX_MEMBERS))
        types = "".join(f"type Record{i:02} = {{{members}}};\n" for i in range(MAX_TYPES))
        order = (EXAMPLES / "order2.zal").read_text(encoding="ascii")
        text = order.replace("zal 2;", "zal typed 1;").replace("initial draft;", types + "initial draft;")
        source.write_text(text, encoding="ascii")
        limit = LEGACY_PARSER.source_bytes
        self.assertLessEqual(source.stat().st_size, limit)
        for args in (("render", source, "--to", "english"), ("render", source, "--to", "symbolic"),
                     ("check", source)):
            with self.subTest(command=args):
                result = self.run_cli(*args)
                detail = result.stderr
                if result.returncode == 0 and args[-1] == "english":
                    rendered = scratch / "rendered.zal"
                    rendered.write_text(result.stdout, encoding="ascii")
                    replay = self.run_cli("check", rendered, "--syntax", "english")
                    detail = f"emitted {rendered.stat().st_size} bytes, parse-back exit {replay.returncode}: {replay.stderr}"
                self.assertEqual(result.returncode, 2, detail)
                self.assertEqual(result.stdout, "")
                packet = json.loads(result.stderr)
                self.assertEqual(packet["status"], "refused")
                self.assertEqual(packet["diagnostic"], f"Canonical model exceeds {limit} source bytes")
                self.assertEqual(packet["authority"], "none")

    def test_effect_app_parser_caps_are_structured_refusals(self):
        refund = HERE.parents[1] / "examples/zal-apps/refund"
        model = refund / "model.zal"
        plan = ("effect-app", "--source", model, "--binding", refund / "binding.json", "--plan")
        control = self.run_cli(*plan)
        self.assertEqual(control.returncode, 0, control.stderr)
        self.assertEqual(json.loads(control.stdout)["format"], "zal/effect-plan/1")
        # Shipped refund declares three states and two events. Each cap is
        # one below the corresponding raw source dimension.
        state_cap = 3 - 1
        event_cap = 2 - 1
        source_cap = model.stat().st_size - 1
        for flag, cap, diagnostic in (
            ("--max-states", state_cap, f"states needs 1..{state_cap} distinct names"),
            ("--max-events", event_cap, f"events needs 1..{event_cap} distinct names"),
            ("--max-source-bytes", source_cap, "source must fit caller ASCII source budget"),
        ):
            with self.subTest(flag=flag):
                result = self.run_cli(flag, cap, *plan)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                packet = json.loads(result.stderr)
                self.assertEqual(packet["status"], "refused")
                self.assertIn(diagnostic, packet["reason"])
                self.assertEqual(packet["authority"], "none")

    def test_effect_app_caps_raw_bytes_before_utf8_decode(self):
        refund = HERE.parents[1] / "examples/zal-apps/refund"
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-effect-source-")))
        source = scratch / "refund.zal"
        original = (refund / "model.zal").read_bytes()
        padding = REFUND_SOURCE_BYTES - len(original) - len(b"#\n")
        exact = original + b"#" + b" " * padding + b"\n"
        self.assertEqual(len(exact), REFUND_SOURCE_BYTES)
        args = ("--max-source-bytes", REFUND_SOURCE_BYTES, "effect-app", "--source", source,
                "--binding", refund / "binding.json", "--plan")
        source.write_bytes(exact)
        accepted = self.run_cli(*args)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(json.loads(accepted.stdout)["format"], "zal/effect-plan/1")

        source.write_bytes(exact + b"\xff")
        rejected = self.run_cli(*args)
        self.assertEqual(rejected.returncode, 2, rejected.stderr)
        self.assertEqual(rejected.stdout, "")
        packet = json.loads(rejected.stderr)
        self.assertEqual(packet["status"], "refused")
        self.assertEqual(packet["reason"], "app-effects: source must fit caller ASCII source budget")
        self.assertEqual(packet["authority"], "none")

    def test_effect_app_refuses_invalid_utf8_within_source_cap(self):
        refund = HERE.parents[1] / "examples/zal-apps/refund"
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-effect-encoding-")))
        source = scratch / "refund.zal"
        original = (refund / "model.zal").read_bytes()
        marker = b"#\xff"
        source.write_bytes(original + b"#" + b" " * (REFUND_SOURCE_BYTES - len(original) - len(marker)) + b"\xff")
        self.assertEqual(source.stat().st_size, REFUND_SOURCE_BYTES)
        result = self.run_cli("--max-source-bytes", REFUND_SOURCE_BYTES, "effect-app",
                              "--source", source, "--binding", refund / "binding.json", "--plan")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(json.loads(result.stderr), {
            "status": "refused", "reason": "app-effects: invalid UTF-8", "authority": "none",
        })

    def test_standalone_effect_app_refuses_malformed_and_oversized_source(self):
        refund = HERE.parents[1] / "examples/zal-apps/refund"
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-standalone-effect-")))
        source = scratch / "refund.zal"
        original = (refund / "model.zal").read_bytes()
        limit = LEGACY_PARSER.source_bytes
        exact = original + b"#" + b" " * (limit - len(original) - len(b"#\n")) + b"\n"
        command = (sys.executable, "-B", str(HERE / "app_effects.py"), "--source", str(source),
                   "--binding", str(refund / "binding.json"), "--plan")
        source.write_bytes(exact)
        control = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(control.returncode, 0, control.stderr)
        self.assertEqual(json.loads(control.stdout)["format"], "zal/effect-plan/1")
        for raw, reason in ((exact[:-1] + b"\xff", "invalid UTF-8"),
                            (exact + b" ", "input exceeds existing profile byte budget"),
                            (exact + b"\xff", "input exceeds existing profile byte budget")):
            with self.subTest(size=len(raw), malformed=raw.endswith(b"\xff")):
                source.write_bytes(raw)
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(json.loads(result.stderr), {
                    "status": "refused", "reason": f"app-effects: {reason}", "authority": "none",
                })

    def raw_source_fixture(self, original, parse=behavior2.parse):
        work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-raw-cap-")))
        raw = original.read_bytes()
        model = parse(raw.decode("ascii"))
        limit = max(len(raw) + len(b"#\n"), len(model.render(False)), len(model.render(True)))
        exact = raw + b"#" + b" " * (limit - len(raw) - len(b"#\n")) + b"\n"
        source = work / original.name
        source.write_bytes(exact)
        return source, exact, model, replace(LEGACY_PARSER, source_bytes=limit)

    def test_tables_cap_raw_model_bytes_before_ascii_decode(self):
        import factory
        import table_export

        source, exact, model, policy = self.raw_source_fixture(EXAMPLES / "order2.zal")
        export = source.parent / "contract"
        factory.write_new(factory.lower(model), export)
        with parser_caps(policy):
            for name, args, kwargs in (
                ("model", (source,), {}),
                ("export", (export,), {"model_source": source}),
            ):
                with self.subTest(reader=name):
                    source.write_bytes(exact)
                    self.assertEqual(table_export.generate(*args, **kwargs)["origin"]["source"]["kind"],
                                     "zal-" + name)
                    source.write_bytes(exact + b"\xff")
                    with self.assertRaisesRegex(ValueError, "source exceeds exchange byte allowance"):
                        table_export.generate(*args, **kwargs)

    def test_machine_lens_and_simulation_loader_caps_raw_source(self):
        from finite_machine import read_source

        source, exact, model, policy = self.raw_source_fixture(EXAMPLES / "order2.zal")
        with parser_caps(policy):
            self.assertEqual(read_source(source).model.revision, model.revision)
            source.write_bytes(exact + b"\xff")
            with self.assertRaisesRegex(ValueError, "source exceeds exchange byte allowance"):
                read_source(source)

    def test_choice_caps_raw_source_at_the_default_limit(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-choice-source-")))
        source = scratch / "choice.zal"
        raw = (EXAMPLES / "choice/auction.zal").read_bytes()
        limit = LEGACY_PARSER.source_bytes
        comment = b"\n#"
        exact = raw + comment + b" " * (limit - len(raw) - len(comment))
        self.assertEqual(len(exact), limit)
        command = [sys.executable, "-B", str(HERE / "choice.py"), "check", str(source)]
        source.write_bytes(exact)
        control = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(control.returncode, 0, control.stdout + control.stderr)
        self.assertEqual(json.loads(control.stdout)["status"], "pass-with-scope")
        # The second input is one byte over the cap and not valid UTF-8: the cap decides before decoding.
        for over in (exact + b" ", exact + b"\xff"):
            with self.subTest(malformed=over.endswith(b"\xff")):
                source.write_bytes(over)
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stderr, "")
                packet = json.loads(result.stdout)
                self.assertEqual(packet["status"], "refused")
                self.assertEqual(packet["code"], "choice-source")
                self.assertIn(f"Source exceeds {limit} source bytes", packet["message"])

    def test_coverage_caps_raw_model_bytes_before_utf8_decode(self):
        import factory
        import loop_coverage

        source, exact, model, policy = self.raw_source_fixture(EXAMPLES / "order2.zal")
        proposal = source.parent / "proposal.txt"
        proposal.write_text("require always: true;\n", encoding="ascii")
        project = factory.lower(model)["project.zeno"]
        with parser_caps(policy):
            self.assertEqual(len(loop_coverage.proposals(proposal, source, project, lambda: 9000)), 1)
            source.write_bytes(exact + b"\xff")
            with self.assertRaisesRegex(ValueError, f"Source exceeds {policy.source_bytes} source bytes"):
                loop_coverage.proposals(proposal, source, project, lambda: 9000)

    def test_coverage_model_caps_return_cli_refusal(self):
        import factory

        source, exact, model, policy = self.raw_source_fixture(EXAMPLES / "order2.zal")
        export = source.parent / "contract"
        factory.write_new(factory.lower(model), export)
        proposal = source.parent / "proposal.txt"
        proposal.write_text("require always: true;\n", encoding="ascii")
        out = source.parent / "coverage"
        # The shipped order model has one configuration per state.
        configurations = len(model.states) - 1
        byte_reason = f"Source exceeds {policy.source_bytes} source bytes"
        for raw, cap, reason in (
            (exact + b" ", ("--max-source-bytes", policy.source_bytes), byte_reason),
            (exact + b"\xff", ("--max-source-bytes", policy.source_bytes), byte_reason),
            (exact[:-1] + b"\xff", ("--max-source-bytes", policy.source_bytes), "invalid UTF-8"),
            (exact, ("--max-configurations", configurations), f"caller allows at most {configurations} configurations"),
        ):
            with self.subTest(cap=cap, size=len(raw), malformed=raw.endswith(b"\xff")):
                source.write_bytes(raw)
                # Admission must refuse before invoking the native judge.
                with patch.dict(os.environ, {"ZENO_FCIS_BIN": sys.executable}):
                    result = self.run_cli(*cap, "coverage", export, "--zal", source,
                                          "--proposals", proposal, "--out", out)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                packet = json.loads(result.stderr)
                self.assertEqual(packet["status"], "refused")
                self.assertIn(reason, packet["reason"])
                self.assertEqual(packet["authority"], "none")
                self.assertFalse(out.exists())

        source.write_bytes(exact)
        proposal.write_text("require malformed: (;\n", encoding="ascii")
        with patch.dict(os.environ, {"ZENO_FCIS_BIN": sys.executable}):
            result = self.run_cli("coverage", export, "--zal", source, "--proposals", proposal, "--out", out)
        self.assertEqual(result.returncode, 65, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(json.loads(result.stderr)["status"], "refused")
        self.assertFalse(out.exists())

    def test_coverage_admits_zal_without_proposals_or_idioms(self):
        import factory

        source, exact, model, policy = self.raw_source_fixture(EXAMPLES / "order2.zal")
        contract = source.parent / "contract"
        factory.write_new(factory.lower(model), contract)
        for label, raw, reason in (
            ("over-cap", exact + b" ", f"Source exceeds {policy.source_bytes} source bytes"),
            ("ill-formed", b"zal 2;\nmalformed;\n", "controlled grammar"),
        ):
            with self.subTest(label=label):
                out = source.parent / label
                source.write_bytes(raw)
                with patch.dict(os.environ, {"ZENO_FCIS_BIN": sys.executable}):
                    result = self.run_cli("--max-source-bytes", policy.source_bytes, "coverage",
                                          contract, "--zal", source, "--out", out)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                packet = json.loads(result.stderr)
                self.assertEqual(packet["status"], "refused")
                self.assertIn(reason, packet["reason"])
                self.assertEqual(packet["authority"], "none")
                self.assertFalse(out.exists())

    def test_coverage_refuses_a_zal_model_with_other_lowering_as_a_model_refusal(self):
        import factory

        order = EXAMPLES / "order2.zal"
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-coverage-mismatch-")))
        contract = scratch / "contract"
        factory.write_new(factory.lower(behavior2.parse(order.read_text(encoding="ascii"))), contract)
        # Extra context facts lower to observation fields the order contract does not declare.
        five_facts = scratch / "five-facts.zal"
        five_facts.write_text(order.read_text(encoding="ascii").replace(
            "context authorized;", "context authorized, flag_a, flag_b, flag_c, flag_d;"), encoding="ascii")
        for model, part in ((EXAMPLES / "withdrawal_game2.zal", "variants"), (five_facts, "fields")):
            with self.subTest(model=model.name):
                behavior2.parse(model.read_text(encoding="ascii"))
                out = scratch / ("out-" + part)
                with patch.dict(os.environ, {"ZENO_FCIS_BIN": sys.executable}):
                    result = self.run_cli("coverage", contract, "--zal", model, "--out", out)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(json.loads(result.stderr), {
                    "status": "refused",
                    "reason": f"ZAL model and contract do not share the profile-2 lowering {part}",
                    "authority": "none",
                })
                self.assertFalse(out.exists())

    def test_shift_endpoints_cap_raw_model_bytes_before_ascii_decode(self):
        import factory
        import shift_check
        from zal_notation.core import digest

        source, exact, model, policy = self.raw_source_fixture(EXAMPLES / "order2.zal")
        export = source.parent / "contract"
        files = factory.lower(model)
        factory.write_new(files, export)
        source_hash = sha256(exact).hexdigest()
        export_hash = digest({"model": source_hash,
                              **{name: sha256(text.encode("ascii")).hexdigest() for name, text in files.items()}})
        with parser_caps(policy):
            for reference in (
                {"kind": "zal-model", "path": source.name, "sha256": source_hash},
                {"kind": "zal-export", "path": export.name, "model_source": source.name, "sha256": export_hash},
            ):
                with self.subTest(endpoint=reference["kind"]):
                    source.write_bytes(exact)
                    _, snapshots = shift_check.verify_statement(reference, source.parent)
                    self.assertEqual(snapshots[0], (source, exact))
                    source.write_bytes(exact + b"\xff")
                    with self.assertRaisesRegex(ValueError, "source exceeds exchange byte allowance"):
                        shift_check.verify_statement(reference, source.parent)

    def test_instantiate_caps_raw_template_bytes_before_ascii_decode(self):
        source, exact, _, policy = self.raw_source_fixture(EXAMPLES / "templates/bounded-counter.zal",
                                                           behavior2.parse_template)
        args = ("--max-source-bytes", policy.source_bytes, "instantiate", source, "--param", "C=5")
        out = source.parent / "raw-limit.zal"
        accepted = self.run_cli(*args, "--out", out)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertTrue(out.is_file())
        source.write_bytes(exact + b"\xff")
        rejected = self.run_cli(*args, "--out", source.parent / "over.zal")
        self.assertEqual(rejected.returncode, 2, rejected.stderr)
        self.assertEqual(rejected.stdout, "")
        packet = json.loads(rejected.stderr)
        self.assertEqual(packet["status"], "refused")
        self.assertEqual(packet["reason"], f"template: ASCII source exceeds {policy.source_bytes} source bytes")
        self.assertEqual(packet["authority"], "none")

    def test_shift_family_caps_raw_template_bytes_before_ascii_decode(self):
        import shift_family_card

        source, exact, model, policy = self.raw_source_fixture(EXAMPLES / "templates/bounded-counter.zal",
                                                               behavior2.parse_template)
        reference = {"kind": "zal-template", "path": source.name,
                     "sha256": sha256(exact).hexdigest(), "accepting_output": True}
        with parser_caps(policy):
            self.assertEqual(shift_family_card.template(reference, source.parent).revision, model.revision)
            over = exact + b"\xff"
            source.write_bytes(over)
            reference["sha256"] = sha256(over).hexdigest()
            with self.assertRaisesRegex(ValueError, "source exceeds exchange byte allowance"):
                shift_family_card.template(reference, source.parent)

    def test_parser_caps_use_positive_minimum_and_refuse_at_admission(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-parser-caps-")))
        order = EXAMPLES / "order2.zal"
        model = behavior2.parse(order.read_text(encoding="ascii"))
        # Source admission includes both canonical renderings.
        source_bytes = max(order.stat().st_size, *(len(model.render(english)) for english in (False, True)))
        for flag, accepted, refused, diagnostic in (
            ("--max-states", len(model.states), 1, "states needs 1..1 distinct names"),
            ("--max-events", len(model.events), 1, "events needs 1..1 distinct names"),
            ("--max-source-bytes", source_bytes, 1, "source bytes"),
        ):
            good = (flag, str(accepted))
            bad = (flag, str(refused))
            with self.subTest(flag=flag, case="accepted"):
                result = self.run_cli("check", order, *good)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["revision"], model.revision)
            for name, args in (
                ("root", (*bad, "check", order)),
                ("command", ("check", order, *bad)),
                ("root and command", (*bad, "check", order, *good)),
                ("repeated", ("check", order, *bad, *good)),
                ("auxiliary route", (*bad, "table", order, "--out", scratch / f"{flag}.json")),
            ):
                with self.subTest(flag=flag, case=name):
                    result = self.run_cli(*args)
                    self.assertIn(diagnostic, result.stderr + result.stdout)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertNotIn("unrecognized arguments", result.stderr)
            for value in ("0", "-1", "not-an-integer"):
                with self.subTest(flag=flag, invalid=value):
                    result = self.run_cli(flag, value, *good, "check", order)
                    self.assertIn("positive integer", result.stderr)
                    self.assertEqual(result.returncode, 2, result.stderr)

    def test_source_byte_cap_counts_original_crlf_bytes(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="zal-crlf-cap-")))
        limit = behavior2.MAX_SOURCE
        model = (EXAMPLES / "order2.zal").read_bytes()
        comment = b"#\n"
        normalized = comment * ((limit - len(model)) // len(comment)) + model
        lf = work / "lf.zal"
        lf.write_bytes(normalized)
        crlf = work / "crlf.zal"
        crlf.write_bytes(normalized.replace(b"\n", b"\r\n"))
        self.assertLessEqual(lf.stat().st_size, limit)
        self.assertGreater(crlf.stat().st_size, limit)
        cap = ("--max-source-bytes", str(limit))
        control = self.run_cli(*cap, "check", lf)
        self.assertEqual(control.returncode, 0, control.stderr)
        for command, args in (
            ("primary", (*cap, "check", crlf)),
            ("diff candidate", ("diff", lf, crlf, *cap)),
        ):
            with self.subTest(source=command):
                result = self.run_cli(*args)
                self.assertIn(f"Source exceeds {limit} source bytes", result.stderr)
                self.assertEqual(result.returncode, 2, result.stderr)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(HERE / "run.py"), *map(str, args)],
                              capture_output=True, text=True)

    def test_configuration_cap_reaches_cli_command_families(self):
        cap = ("--max-configurations", "1")
        order = EXAMPLES / "order2.zal"
        # The review probes give these shift, lens and simulation fixtures this allowance.
        route_work = "1000000"
        with tempfile.TemporaryDirectory(prefix="zal-cli-caps-") as scratch:
            work = Path(scratch)
            shift_fixtures = EXAMPLES / "shifts/review"
            card = json.loads((shift_fixtures / "zal_model_vacuous_c2.json").read_bytes())
            (work / order.name).write_bytes(order.read_bytes())
            card["source"].update(path=order.name, sha256=sha256(order.read_bytes()).hexdigest())
            target = shift_fixtures / card["target"]["path"]
            (work / target.name).write_bytes(target.read_bytes())
            shift_card = work / "shift.json"
            shift_card.write_text(json.dumps(card), encoding="ascii")
            # Coverage reads and caps its ZAL model before calling the native judge.
            proposal = work / "proposal.txt"
            proposal.write_text("require always: true;\n", encoding="ascii")
            # The lift is refused in scalar interpretation, before native checks.
            native_checks = "12"  # The guide-counter fixture's declared scalar rows.
            # The fixture has no executable. The positive seconds parameter is required by lift.
            native_seconds = "1"
            simulation = EXAMPLES / "simulation"
            cases = (
                ("instantiate", 2, (*cap, "instantiate", EXAMPLES / "templates/bounded-counter.zal",
                                    "--param", "C=5", "--out", work / "instantiated.zal")),
                ("lift", 2, (*cap, "lift", CONTRACT, "--out", work / "lifted.zal", "--cli", work / "unavailable-native",
                              "--max-checks", native_checks, "--seconds", native_seconds)),
                ("model root", 2, (*cap, "check", order)),
                ("model command", 2, ("check", order, *cap)),
                ("coverage", 2, (*cap, "coverage", CONTRACT, "--zal", order, "--proposals", proposal,
                                   "--out", work / "coverage")),
                ("shift", 2, (*cap, "shift-check", shift_card, "--budget-work", route_work, "--out", work / "shift")),
                ("table", 2, (*cap, "table", order, "--out", work / "table.json")),
                ("lens", 2, (*cap, "lens", "check", order, "--lens", "execution-tree", "--depth", "1",
                              "--budget-work", route_work)),
                ("simulation", 2, (*cap, "simulate-check", simulation / "transfer.zal",
                                    simulation / "debit-credit.zal", "--map", simulation / "map.json",
                                    "--budget-work", route_work, "--out", work / "simulation")),
            )
            for family, refusal_exit, args in cases:
                with self.subTest(family=family):
                    result = subprocess.run([sys.executable, "-B", str(HERE / "run.py"), *map(str, args)],
                                            env={**os.environ, "ZENO_FCIS_BIN": sys.executable},
                                            capture_output=True, text=True)
                    output = result.stdout + result.stderr
                    self.assertIn("caller allows at most 1 configurations", output, f"{family}: {output}")
                    self.assertEqual(result.returncode, refusal_exit, f"{family}: {output}")

    def test_symmetry_generator_count_is_a_positive_caller_cap(self):
        source = ("zal 2;\nmachine symmetries;\nstates idle, waiting, ready;\nevents tick;\n"
                  "context none;\ninitial idle;\nstep atomic; frame control_and_variables;\n"
                  "default reject closed unchanged;\n"
                  + "".join(f"symmetry swap_{i}: swap (waiting ready);\n" for i in range(5)))
        with self.assertRaisesRegex(Refusal, "finiteness"):
            behavior2.parse(source)
        with behavior2.domain_caps(symmetry_generators=4), self.assertRaisesRegex(Refusal, "4 symmetry generators"):
            behavior2.parse(source)
        with behavior2.domain_caps(symmetry_generators=5):
            model = behavior2.parse(source)
            self.assertEqual(len(model.symmetries), 5)
            self.assertEqual(behavior2.check(model)["status"], "pass-with-scope")
        with self.assertRaises(Refusal), behavior2.domain_caps(symmetry_generators=0):
            pass

    def test_legacy_nested_guard_keeps_canonical_admission(self):
        # Each pair adds two parser depth levels. At the old formula depth
        # boundary, a negation before the leaf adds no formula recursion.
        groups = behavior2.MAX_PARSE_DEPTH // 2
        guard = "(" * groups + "!false" + ")" * groups
        small = WIDE.replace("..=8", "..=1")
        source = small.replace("[authorized]", f"[{guard}]", 1)
        nested = behavior2.parse(source)
        canonical = behavior2.parse(small.replace("[authorized]", "[!false]", 1))
        self.assertEqual(nested.revision, canonical.revision)
        self.assertEqual(behavior2.check(nested), behavior2.check(canonical))
        with self.assertRaisesRegex(Refusal, "Formula nesting"):
            behavior2.parse(source.replace(f"[{guard}]", f"[({guard})]"))

    def test_default_work_budget_and_explicit_caps_admit(self):
        self.assertEqual(behavior2.check(behavior2.parse(WIDE))["status"], "pass-with-scope")
        with behavior2.domain_caps(162, 26244):
            model = behavior2.parse(WIDE)
            report = behavior2.check(model)
            self.assertEqual(report["status"], "pass-with-scope")
            self.assertEqual(report["input_tuples"], 26244)
        # The absence of caller caps is restored after the context.
        self.assertEqual(behavior2.parse(WIDE).name, "wide_slot")

    def test_a_cap_below_the_domain_still_refuses(self):
        with behavior2.domain_caps(162, 26243), self.assertRaisesRegex(Refusal, "refuses more than 162 and 26243"):
            behavior2.parse(WIDE)

    def test_variable_cap(self):
        five = WIDE.replace("var value in 0..=8 initially 0;\n",
                            "var value in 0..=8 initially 0;\nvar v3 in 0..=0 initially 0;\n"
                            "var v4 in 0..=0 initially 0;\nvar v5 in 0..=0 initially 0;\n")
        with behavior2.domain_caps(162, 26244, OLD_VARIABLES), self.assertRaisesRegex(Refusal, "4 variables"):
            behavior2.parse(five)
        with behavior2.domain_caps(162, 26244, 5):
            self.assertEqual(behavior2.check(behavior2.parse(five))["status"], "pass-with-scope")
        with self.assertRaises(Refusal), behavior2.domain_caps(162, 26244, 0):
            pass

    def test_formula_node_cap(self):
        wide_guard = " | ".join(f"(key == {k} & value == {k})" for k in range(9)) + " | " + \
            " | ".join(f"(cmd_key == {k} & cmd_value == {k})" for k in range(9))
        source = WIDE.replace("rule first: empty + record [authorized]", f"rule first: empty + record [authorized & ({wide_guard})]")
        with behavior2.domain_caps(162, 26244, formula_nodes=OLD_FORMULA_NODES), self.assertRaisesRegex(Refusal, "exceeds 128 nodes"):
            behavior2.parse(source)
        with behavior2.domain_caps(162, 26244, 4, 256):
            self.assertEqual(behavior2.check(behavior2.parse(source))["status"], "pass-with-scope")

    def test_formula_node_cap_covers_invariants(self):
        # 27 distinct pairs (about 190 canonical nodes): above the default 128, below 256.
        wide = " | ".join(f"(key == {k} & value == {(k + shift) % 9})" for shift in range(3) for k in range(9)) + " | key >= 0"
        source = WIDE + f"invariant wide_true: {wide};\n"
        with behavior2.domain_caps(162, 26244, formula_nodes=OLD_FORMULA_NODES), self.assertRaisesRegex(Refusal, "exceeds 128 nodes"):
            behavior2.parse(source)
        with behavior2.domain_caps(162, 26244, 4, 256):
            self.assertEqual(behavior2.check(behavior2.parse(source))["status"], "pass-with-scope")

    def test_export_of_more_than_four_variables_keeps_type_ids_distinct(self):
        import re
        from factory import lower
        six = WIDE.replace("var value in 0..=8 initially 0;\n",
                           "var value in 0..=8 initially 0;\nvar v3 in 0..=0 initially 0;\n"
                           "var v4 in 0..=0 initially 0;\nvar v5 in 0..=0 initially 0;\nvar v6 in 0..=0 initially 0;\n")
        with behavior2.domain_caps(162, 26244, 6):
            files = lower(behavior2.parse(six))
        types = [int(t) for t in re.findall(r"(?m)^type ([0-9]+) ", files["project.zeno"])]
        self.assertEqual(len(types), len(set(types)))
        # The first four variable types keep the frozen layout.
        self.assertIn("type 107 int Variable0 in 0..=8;", files["project.zeno"])
        self.assertIn("type 113 int Variable4 in 0..=0;", files["project.zeno"])

    def test_rule_cap(self):
        many = WIDE + "".join(f"rule spare_{k}: holding + record [!authorized & key == {k % 9} & value == {k // 9}] -> "
                              f"reject r201_spare unchanged;\n" for k in range(31))
        with behavior2.domain_caps(162, 26244, rules=OLD_RULES), self.assertRaisesRegex(Refusal, "32 rules"):
            behavior2.parse(many)
        with behavior2.domain_caps(162, 26244, 4, 128, 33):
            self.assertEqual(behavior2.check(behavior2.parse(many))["status"], "pass-with-scope")

    def test_caps_must_be_positive_integers(self):
        for bad in (0, -1, 1.5, True, "10"):
            with self.subTest(bad=bad), self.assertRaises(Refusal):
                with behavior2.domain_caps(bad, 10):
                    pass

    def test_cli_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "wide.zal"
            source.write_text(WIDE, encoding="ascii")
            run = [sys.executable, "-B", str(HERE / "run.py"), "check", str(source)]
            plain = subprocess.run(run, capture_output=True, text=True, cwd=HERE.parents[1])
            self.assertEqual(plain.returncode, 0, plain.stderr)
            wide = subprocess.run(run + ["--max-configurations", "162", "--max-tuples", "26244"],
                                  capture_output=True, text=True, cwd=HERE.parents[1])
            self.assertEqual(wide.returncode, 0, wide.stderr)
            self.assertEqual(json.loads(wide.stdout)["status"], "pass-with-scope")
            bad = subprocess.run(run + ["--max-tuples", "0"], capture_output=True, text=True, cwd=HERE.parents[1])
            self.assertEqual(bad.returncode, 2)
            self.assertIn("positive integers", bad.stderr)


if __name__ == "__main__":
    unittest.main()
