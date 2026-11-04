"""Positive caller costs for graph inputs, game JSON and assembled metadata."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from catalogue_workbench.core.plugins import graph_reachability as graph
from trace_game import game_spec
import check_kb_assessment as assessment
import check_release_privacy as privacy
import check_runtime_refinement as refinement
import runtime_assembler as assembler
import strategy_knowledge_reference as knowledge
import usage_knowledge_reference as usage

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("caps_assembly_launch", ROOT / "tools/runtime-assembly/launch.py")
assembly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assembly)


def game_bytes(count):
    game = dict(schema=game_spec.SCHEMA, contract=".",
                actors=[dict(id="a", compromised=False, command={}, context={})],
                coalition_bound=1, compromised_actor_bound=0,
                objective=dict(kind="safety", formula="true"))
    return json.dumps(game).encode().ljust(count, b" ")


def package(work, count):
    root, data = work / "package", work / "data"
    (root / "evidence").mkdir(parents=True)
    env = {"ZENO_ASSEMBLY_DATA": str(data.resolve())}
    parties = []
    for i, (name, role) in enumerate((("operator", "170"), ("adapter", "171"), ("observer", "172")), 1):
        secret = work / (name + ".secret")
        secret.write_text(f"{i:064x}")
        secret.chmod(0o600)
        variable = "ZENO_ASSEMBLY_" + name.upper() + "_SECRET"
        env[variable] = str(secret.resolve())
        parties.append(dict(name=name, role=role, principal=f"{i+10:064x}", credential_env=variable))
    source = dict(format="zeno-fcis/app-assembly/1", profile="task-status-sqlite-local-test/1",
                  capabilities=["authenticated-loopback", "single-sqlite-store", "local-deduplicating-receiver"],
                  configuration=dict(address="127.0.0.1:8080", data_env="ZENO_ASSEMBLY_DATA", parties=parties))
    (root / "assembly.json").write_bytes(assembly.canonical(source).ljust(count, b" "))
    for name in ("app-server", "launch.py", "evidence/checks.json"):
        (root / name).write_bytes(b"inert fixture; never executed\n")
    files = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
             for name in ("app-server", "launch.py", "assembly.json", "evidence/checks.json")}
    receipt = dict(format="zeno-fcis/assembled-app/1", authority="none", files=files,
                   assembly_sha256=files["assembly.json"])
    (root / "package.json").write_bytes(assembly.canonical(receipt))
    return root, env


def resume_descriptor(work, count):
    state = b"{}"
    digest = hashlib.sha256(state).hexdigest()
    name = "state-" + digest + ".json"
    (work / name).write_bytes(state)
    path = work / "layer.json"
    path.write_bytes(json.dumps(dict(schema="zeno-fcis/kb-layer/2", state=dict(path=name, sha256=digest))).encode().ljust(count, b" "))
    return path


def candidate_metadata(work, count):
    files = {}
    for name in refinement.CANDIDATE_FILES:
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"inert metadata fixture")
        files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    path = work / "candidate.json"
    path.write_bytes(json.dumps(dict(schema="zeno-fcis/task-transport-candidate/1", profile=refinement.PROFILE,
        claim="finite-transport-representation-only", files=files)).encode().ljust(count, b" "))
    return path


class InputLimits(unittest.TestCase):
    def test_reference_text_limits_are_positive_and_reach_complete_parsing(self):
        count = knowledge.DEFAULT_TEXT_BYTES + 1
        source = "edge(a,b).".ljust(count)
        with self.assertRaises(ValueError):
            knowledge.KB(source)
        self.assertIn(("edge", ("a", "b")), knowledge.KB(source, max_text_bytes=count).proofs)
        self.assertIsNotNone(usage.Usage([source], max_text_bytes=count))
        for constructor in (lambda: knowledge.KB(source, max_text_bytes=0), lambda: usage.Usage([source], max_text_bytes=0)):
            with self.assertRaises(ValueError):
                constructor()

    def test_metadata_budgets_do_not_bypass_digest_or_privacy_rules(self):
        count = game_spec.DEFAULT_FILE_BYTES + 1
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            resume = resume_descriptor(root, count)
            with self.assertRaises(ValueError):
                assessment.resume_inputs(resume)
            self.assertEqual(assessment.resume_inputs(resume, count)[1], b"{}")
            with self.assertRaises(ValueError):
                assessment.resume_inputs(resume, 0)
            candidate = root / "candidate"
            candidate.mkdir()
            candidate_metadata(candidate, count)
            with self.assertRaises(refinement.Refused):
                refinement.candidate(candidate)
            self.assertEqual(len(refinement.candidate(candidate, count)[1]), len(refinement.CANDIDATE_FILES))
            with self.assertRaises(refinement.Refused):
                refinement.candidate(candidate, 0)
            metadata = root / "metadata.json"
            metadata.write_bytes(b"{}".ljust(count, b" "))
            with self.assertRaises(ValueError):
                assembler.decode(metadata)
            self.assertEqual(assembler.decode(metadata, count), {})
            allowlist = root / "allowlist.json"
            allowlist.write_bytes(json.dumps(dict(schema="zeno-fcis/release-privacy-allowlist/1", context_bytes=privacy.MATCH_CONTEXT_BYTES, entries=[])).encode().ljust(count, b" "))
            with self.assertRaises(ValueError):
                privacy.load_allowlist(allowlist)
            self.assertEqual(privacy.load_allowlist(allowlist, max_bytes=count), frozenset())
            marker = b"x" * count
            with self.assertRaises(ValueError):
                privacy.Scan((marker,))
            self.assertIsNotNone(privacy.Scan((marker,), max_marker_bytes=count).patterns["private-marker"].fullmatch(marker))
            with self.assertRaises(ValueError):
                privacy.Scan(max_marker_bytes=0)

    def test_graph_costs_are_positive_and_queries_above_default_preserve_order(self):
        for name in ("vertices", "edges", "queries"):
            for bad in (0, -1, True, 1.5):
                with self.assertRaises(graph.Refusal):
                    graph.Limits(**{name: bad})
        count = graph.DEFAULT_LIMITS.queries + 1
        case = dict(n=2, edges=[[0, 1]], queries=[[0, 0]] * (count - 1) + [[1, 0]])
        steps = ("graph_adjacency", "graph_warshall_bitsets", "graph_index_lookup", "graph_restore_query_order")
        with self.assertRaises(graph.Refusal):
            graph.evaluate(steps, case)
        limits = graph.Limits(queries=count)
        result = graph.evaluate(steps, case, limits=limits)
        self.assertEqual(result, graph.reference(case, limits=limits))
        self.assertEqual((len(result), result[-1]), (count, False))

    def test_game_intake_is_positive_and_reaches_full_validation(self):
        count = game_spec.DEFAULT_FILE_BYTES + 1
        raw = game_bytes(count)
        with self.assertRaises(ValueError):
            game_spec.decode(raw)
        with self.assertRaises(ValueError):
            game_spec.decode(raw, 0)
        self.assertEqual(game_spec.validate(game_spec.decode(raw, count))["schema"], game_spec.SCHEMA)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "game.json"
            path.write_bytes(raw)
            self.assertEqual(game_spec.load(path, count)[0]["actors"][0]["id"], "a")

    def test_assembly_metadata_selection_preserves_all_binding_checks(self):
        for value in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                assembly.metadata_limit({}, value)
        with self.assertRaises(ValueError):
            assembly.metadata_limit({"ZENO_ASSEMBLY_METADATA_BYTES": "0"})
        count = assembly.DEFAULT_METADATA_BYTES + 1
        with tempfile.TemporaryDirectory() as work:
            root, env = package(Path(work), count)
            with self.assertRaisesRegex(ValueError, "LaunchByteLimit"):
                assembly.validate(root, env)
            self.assertEqual(len(assembly.validate(root, env, count)[2]), 3)
            (root / "assembly.json").write_bytes(b" " * count)
            with self.assertRaisesRegex(ValueError, "LaunchArtifactDrift"):
                assembly.validate(root, env, count)


if __name__ == "__main__":
    unittest.main()
