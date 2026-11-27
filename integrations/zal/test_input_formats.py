"""Admission and model-relative checks for the named ZAL input dialects."""

from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import unittest

from test_input_schema import HERE, LADDER, NATIVE, ROOT, WATCHDOG_SECONDS, Routes, production, workspace


class InputFormatTests(Routes):
    def test_shared_workspace_checks_evidence_counts_and_guard_display(self):
        path = self.root / "shared.json"
        saved = workspace(path, "order.zal")
        shared = production("shared").SharedWorkspace(path)
        for keys, change, reason in (
            (("evidence", "input_tuples"), {}, "input_tuples"),
            (("model", "rules", 0, "guard"), {"not_a_guard": 123}, "guard"),
            (("model", "rules", 0, "guard"), ["false"], "guard"),
        ):
            with self.subTest(keys=keys, change=change):
                document = json.loads(json.dumps(saved))
                parent = document["session"]
                for key in keys[:-1]:
                    parent = parent[key]
                parent[keys[-1]] = change
                path.write_text(json.dumps(document), encoding="ascii")
                with self.assertRaisesRegex(ValueError, reason):
                    shared.load()

    def test_ladder_context_requires_structure_then_checks_choice_meaning(self):
        ladder = production("ladder")
        good = json.loads(LADDER.read_bytes())
        for data, reason in (({}, "theory"), ({**good, "theory": []}, "theory"),
                             ({**good, "profile": {}}, "profile-theory-mismatch"),
                             ({"theory": "steps-over-integers"}, "missing key 'kind'")):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, reason):
                ladder.check_context(data)
        data = json.loads(LADDER.read_bytes())
        data["symbols"][next(iter(data["symbols"]))]["choice"] = {"symbol": "x"}
        with self.assertRaisesRegex(ValueError, "choice"):
            ladder.Context.from_data(data)
        del data["symbols"][next(iter(data["symbols"]))]["choice"]
        data["definitions"][0]["choice"] = {"unknown": True}
        with self.assertRaisesRegex(ValueError, "choice"):
            ladder.Context.from_data(data)

    def test_terminal_trace_checks_shape_and_profile_one_checks_step_values(self):
        terminal = production("terminal")
        behavior = production("behavior")
        with self.assertRaisesRegex(ValueError, "unknown key 'extra'"):
            terminal.trace_inputs('[{"event":"submit","context":{},"extra":1}]')
        self.assertEqual(terminal.trace_inputs("submit authorized=no"), [{"event": "submit", "context": {"authorized": False}}])
        model = behavior.parse((HERE / "examples/order.zal").read_text())
        for trace, reason in (([{"event": "submit", "context": {"authorized": "yes"}}], "declared state/event/context domain"),
                              ([{"event": "submit", "context": {"authorized": True}}] * 65, "exceeds 64")):
            with self.subTest(length=len(trace)), self.assertRaisesRegex(ValueError, reason):
                behavior.replay(model, trace)
        mcp = production("mcp")
        bridge = mcp.Bridge(None)
        with self.assertRaisesRegex(ValueError, "boolean"):
            bridge.call("zal_trace", {"revision": model.revision, "inputs": [
                {"event": "submit", "context": {"authorized": "yes"}},
            ]})

    def test_policy_boundaries_refuse_duplicate_and_noncanonical_members(self):
        loop = production("loop_workspace")
        coverage = production("loop_coverage")
        text = (ROOT / "examples/guide-counter/v2/policy.json").read_text()
        data = json.loads(text)
        key = next(iter(data["leaf_bindings"]))
        data["leaf_bindings"]["0" + key] = data["leaf_bindings"].pop(key)
        for reader in (loop.contract_policy, coverage.read_policy):
            with self.subTest(reader=reader.__qualname__):
                with self.assertRaisesRegex(ValueError, "decimal ID|inadmissible spelling"):
                    reader(json.dumps(data))
                with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                    reader('{"template":"ignored",' + text.lstrip()[1:])
                for field in ("variables", "law_kinds", "leaf_bindings"):
                    original = json.loads(text)
                    del original[field]
                    with self.assertRaisesRegex(ValueError, f"missing key '{field}'"):
                        reader(json.dumps(original))
                for field in ("reason", "post", "outbox"):
                    original = json.loads(text)
                    del original["cases"][0][field]
                    with self.assertRaisesRegex(ValueError, f"missing key '{field}'"):
                        reader(json.dumps(original))
                original = json.loads(text)
                original["cases"][0]["class"] = "accept-ish"
                with self.assertRaisesRegex(ValueError, "accept-ish"):
                    reader(json.dumps(original))
                original = json.loads(text)
                original["roots"]["state"] = 0
                with self.assertRaisesRegex(ValueError, "roots.state"):
                    reader(json.dumps(original))

    def test_idiom_instance_metadata_has_a_later_value_check(self):
        coverage = production("loop_coverage")
        path = self.write("idioms.json", [dict(schema="v0", idiom="", law="", dimension="???", source="")])
        with self.assertRaisesRegex(ValueError, "invalid design idiom instance"):
            coverage._proposals(path, None, None, idioms=True)

    def test_capture_workspace_checks_its_writer_tag_revision_and_abi(self):
        capture = production("capture_workspace")
        good = {"schema": capture.SCHEMA, "session": "s", "tag": "capture", "revision": "a" * 64,
                "abi": {"inputs": [{"kind": "Bool"}], "outputs": [{"kind": "Int", "min": "-1", "max": "1"}]},
                "events": []}
        path = self.write("capture.json", good)
        reader = capture.CaptureWorkspace(path)
        self.assertEqual(reader.load(), good)
        for change in ({"tag": "other"}, {"revision": "x"}, {"abi": {"inputs": [{"kind": "NotADomain"}], "outputs": []}}):
            with self.subTest(change=change):
                path.write_text(json.dumps({**good, **change}), encoding="ascii")
                with self.assertRaisesRegex(ValueError, "capture-workspace-format"):
                    reader.load()

    def test_observation_game_checks_profile_values_and_names_the_diagram_dialect(self):
        observations = production("observations")
        observation_game = production("observation_game")
        examples = HERE / "examples/observations"
        model = examples / "delivery.zal"
        data = json.loads((examples / "delivery.partial.json").read_bytes())
        for key, val, reason in (("schema", "wrong", "profile schema"), ("observation", "other", "observation mode"),
                                 ("max_cost", -2, "cost bound"), ("states", [{**data["states"][0], "owner": 7},
                                  *data["states"][1:]], "state owner")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                observations.prepare("game", model.read_bytes(), json.dumps({**data, key: val}).encode())
        policy = replace(observations.LEGACY, solver_seconds=1.5)
        data.update(schema=observation_game.SCHEMA_2, resource_policy=policy.wire())
        path = self.write("observation-v2.json", data)
        _, profile = observations.prepare("game", model.read_bytes(), path.read_bytes(), resource_policy=policy)
        self.assertEqual(profile.policy, policy)
        diagram = production("observation_diagrams")
        with self.assertRaisesRegex(ValueError, "diagram game profile requires zal/observation-game/1"):
            diagram.artifacts(model, path)

    def test_relational_observation_checks_tag_and_secret_alternatives(self):
        parser = production("relational_observation")
        examples = HERE / "examples/observations"
        profile = json.loads((examples / "relational_delayed_leak.json").read_bytes())
        model = production("behavior2").parse((examples / "relational_delayed_leak.zal").read_text())
        for data, reason in (({**profile, "schema": "wrong"}, "relational profile schema"),
                             ({**profile, "initial_secret_values": {}}, "declared and nonempty")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                parser.parse_profile(data, model)

    def test_application_binding_checks_presentation_and_effect_channels(self):
        app = production("app_profile")
        data = json.loads((ROOT / "examples/zal-apps/refund/binding.json").read_bytes())
        del data["ui"]["channels"]
        data["ui"]["presentation"] = {"format": "v0", "commands": "any"}
        with self.assertRaisesRegex(ValueError, "ui.presentation"):
            app.check_binding(data)
        data["ui"]["presentation"] = {"format": app.PRESENTATION_FORMAT, "commands": "grouped"}
        with self.assertRaisesRegex(ValueError, "missing key 'channels'"):
            app.check_binding(data, app.EFFECT_BINDING_SCHEMA)

    def test_ui_answer_lists_and_export_digest_are_required(self):
        request = production("server", "request_body")
        for action, data, reason in (("answer", {"request_id": "q", "answers": {"q": []}}, "fewer than 1"),
                                     ("export", {"revision": "a" * 64}, "missing key 'examples_digest'")):
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, reason):
                request(action, json.dumps(data))

    def test_agent_proposal_fields_are_checked_before_altering_the_workspace(self):
        path = self.root / "proposal.json"
        workspace(path, "order.zal")
        saved = production("shared").SharedWorkspace(path)
        session = saved.load()
        before = session.view()
        with self.assertRaisesRegex(ValueError, "missing or extra fields"):
            session.agent_act({"act": "propose", "extra": True})
        self.assertEqual(session.view(), before)


@unittest.skipUnless(NATIVE, "set COVERAGE_TEST_BIN to the pinned zeno-fcis CLI")
class WrittenFormatTests(Routes):
    def success(self, *args):
        process = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=HERE, capture_output=True,
                                 text=True, timeout=WATCHDOG_SECONDS)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        return json.loads(process.stdout)

    def test_refine_check_requires_the_written_lift_sidecar_format(self):
        contract = ROOT / "examples/guide-counter"
        source = self.root / "reading.zal"
        self.success("run.py", "lift", contract, "--out", source, "--cli", NATIVE, "--max-checks", "262144",
                     "--seconds", str(WATCHDOG_SECONDS))
        arguments = ("run.py", "refine-check", source, contract, "--cli", NATIVE)
        self.assertEqual(self.success(*arguments)["status"], "refines")
        sidecar = Path(str(source) + ".source-map.json")
        data = json.loads(sidecar.read_bytes())
        del data["result"], data["source_sha256"]
        data["unexpected"] = True
        sidecar.write_text(json.dumps(data), encoding="ascii")
        refusal = self.run_route(*arguments)
        self.assertIn("unknown key 'unexpected'", refusal.stderr)

    def test_loop_workspace_has_its_own_closed_envelope_and_state_keys(self):
        target = self.root / "loop.json"
        contract = ROOT / "examples/guide-counter"
        self.success("terminal.py", "loop", "init", "--contract", contract, "--workspace", target, "--cli", NATIVE)
        reader = production("loop_workspace").LoopWorkspace(target)
        data = json.loads(target.read_bytes())
        self.assertEqual(reader.load(), data["loop"])
        data["loop"]["review_note"] = "unregistered"
        target.write_text(json.dumps(data), encoding="ascii")
        with self.assertRaisesRegex(ValueError, "unknown key 'review_note'"):
            reader.load()
