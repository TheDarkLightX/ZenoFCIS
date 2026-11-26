"""Deeply nested JSON on the checker-closure readers is a structured refusal.

Each test drives one closure site through its command-line entry points. The
fixture and watchdog are the registered route audit's, so the depth is the one
the round-12 review reproduced. The bound itself stays the interpreter's
recursion limit; these tests add no limit of their own.
"""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("zal_deep_json_routes", HERE / "qa/deep_json_routes.py")
routes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(routes)
NESTED = routes.NESTED
WATCHDOG_SECONDS = routes.WATCHDOG_SECONDS
LADDER = HERE / "examples/ladders/dex_k.json"
UNUSED_REVISION = "0" * 64  # A well-formed revision; the refusal precedes any comparison with it.


def snapshot(directory):
    return {str(path.relative_to(directory)): path.read_bytes() if path.is_file() else None
            for path in Path(directory).rglob("*")}


class ClosureJsonDepthTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.deep = self.root / "deep.json"
        self.deep.write_bytes(NESTED)
        # A wrapping object reaches run.py's ladder-JSON recognizer, which only reads an opening brace.
        self.object = self.root / "object.json"
        self.object.write_bytes(b'{"value":' + NESTED + b'}')
        # Stateful readers lock beside the workspace; keep the lock in the fixture.
        (self.root / "deep.json.lock").write_bytes(b"")
        self.corpus = self.root / "corpus"
        self.corpus.mkdir()
        (self.corpus / "deep.json").write_bytes(NESTED)
        self.out = self.root / "out"

    def invoke(self, *argv):
        before = snapshot(self.root)
        result = subprocess.run([sys.executable, "-B", *map(str, argv)], cwd=HERE, input="",
                                capture_output=True, text=True, timeout=WATCHDOG_SECONDS)
        self.assertNotIn("Traceback (most recent call last)", result.stdout + result.stderr)
        self.assertEqual(result.returncode, 2, result.stderr[-2000:])
        self.assertEqual(snapshot(self.root), before, "a refused command must write nothing")
        self.assertFalse(self.out.exists())
        return result

    def assert_packet(self, result, diagnostic):
        packet = json.loads(result.stderr)
        self.assertEqual(packet["status"], "refused")
        self.assertEqual(packet["authority"], "none")
        self.assertEqual(packet["diagnostic"], diagnostic)
        return packet

    def test_ladder_json_discriminator_refuses_nested_source(self):
        for argv in (("check", self.object), ("render", self.object, "--to", "english"),
                     ("lower", self.object, "--out", self.out),
                     ("export-game", self.object, "--property", "sample", "--out", self.out),
                     ("why-not", self.object, "--input", "{}", "--want", "{}")):
            with self.subTest(command=argv[0]):
                result = self.invoke("run.py", *argv)
                self.assertEqual(result.stdout, "")
                self.assert_packet(result, "Source JSON nests too deeply")

    def test_story_trace_decoder_refuses_nested_trace(self):
        result = self.invoke("run.py", "story", "examples/order.zal", "--trace", self.deep)
        self.assertEqual(result.stdout, "")
        self.assert_packet(result, "input: JSON nests too deeply")

    def test_shared_workspace_decoder_refuses_nested_workspace(self):
        for argv in (("run.py", "ui", "examples/order.zal", "--workspace", self.deep),
                     ("terminal.py", "review", "--workspace", self.deep),
                     ("workspace.py", "export", "--workspace", self.deep, "--revision", UNUSED_REVISION,
                      "--out", self.out),
                     ("workspace.py", "verify", "--workspace", self.deep, "--revision", UNUSED_REVISION,
                      "--out", self.out),
                     ("server.py", "--workspace", self.deep)):
            with self.subTest(command=argv[:2]):
                result = self.invoke(*argv)
                if argv[0] != "terminal.py":  # The interactive review prints its help before loading.
                    self.assertEqual(result.stdout, "")
                self.assert_packet(result, "Shared workspace JSON is nested too deeply")

    def test_ladder_context_and_theory_readers_refuse_nested_files(self):
        for argv in (("render", self.deep), ("lower", self.deep),
                     ("parse", "--rung", "typed", "true", "--context", self.deep),
                     ("same", self.deep, LADDER), ("same", LADDER, self.deep),
                     ("find", self.deep, "--corpus", HERE / "examples/ladders"),
                     ("find", LADDER, "--corpus", self.corpus)):
            with self.subTest(argv=[getattr(item, "name", item) for item in argv]):
                result = self.invoke("ladder.py", *argv)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout, "REFUSED: context: JSON nests too deeply\n")


if __name__ == "__main__":
    unittest.main()
