import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

from language_verdict.wire import Refusal, canonical, digest


if importlib.util.find_spec("language_synthesis"):
    import language_synthesis as selection
else:
    selection = None


# Expected wire bytes from the issued Boolean grammar and the selected XOR body.
XOR_LANGUAGE = (
    b'{"definitions":[{"args":["Bool","Bool"],"body":["and",["not",["and",'
    b'["arg",0],["arg",1]]],["or",["arg",0],["arg",1]]],"id":"f0","result":"Bool"}],'
    b'"grammar":{"order":"size-production-children/1","start":"Bool","surface_nodes":12},'
    b'"literals":[],"operators":["and","or","not"],"profile":"scalar-strict/1",'
    b'"schema":"zal/problem-language/1","types":["Bool"]}\n'
)
AND_NOT = ["and", ["arg", 0], ["not", ["arg", 1]]]


class SelectionTests(unittest.TestCase):
    def entry(self, name):
        method = getattr(selection, name, None)
        self.assertTrue(callable(method), f"selection entry point missing: {name}")
        return method

    def choose(self, families, **caps):
        try:
            return self.entry("choose")(families, **caps)
        except Refusal as error:
            self.fail(f"public-template selection was refused: {error}")

    def fixture(self):
        self.entry("choose")
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        source = Path(selection.__file__)
        for name in ("language_verdict", "problem_language.py", "finite_program.py", "zal_notation"):
            (root / name).symlink_to(source.parent / name)
        shutil.copytree(selection.TEMPLATE_ROOT, root / "language_templates")
        (root / source.name).write_bytes(source.read_bytes())
        return root

    def invoke(self, root, *args, injected="", preload="", isolated=False):
        source = root / Path(selection.__file__).name
        original = source.read_text()
        anchor = '\nif __name__ == "__main__":\n    main()'
        self.assertEqual(original.count(anchor), 1)
        source.write_text(original.replace(anchor, "\n" + dedent(injected) + anchor))
        flags = ["-I", "-B"] if isolated else ["-B"]
        if preload:
            # Seed the invoking interpreter only. Inheritable descriptors are
            # deliberately created after this launcher has started.
            runner = (
                "import sys\n"
                "sys.path.insert(0, sys.argv.pop(1))\n"
                "import language_synthesis as selection\n"
                + dedent(preload) + "\nselection.main()\n"
            )
            command = [sys.executable, *flags, "-c", runner, str(root), *args]
        else:
            command = [sys.executable, *flags, str(source), *args]
        try:
            return subprocess.run(command, cwd=root, capture_output=True)
        finally:
            source.write_text(original)

    def refused(self, proc, reason):
        self.assertEqual(proc.returncode, 2, proc.stderr.decode())
        self.assertIn(reason.encode(), proc.stderr)
        self.assertEqual(proc.stdout, b"")

    def test_derived_bounds_and_three_formal_words(self):
        try:
            rows = self.entry("derive")(["copy_sync", "selector"])["families"]
        except Refusal as error:
            self.fail(f"public-template derivation was refused: {error}")
        for family, baseline, total, first_gain in (
            ("copy_sync", 14, 20, 8), ("selector", 78, 140, 4)
        ):
            with self.subTest(family=family):
                row = rows[family]
                self.assertEqual((row["base"], row["keys"]), (baseline, total))
                self.assertEqual(row["first_gain"], {"body_nodes": first_gain, "formals": 2})
                self.assertEqual(row["first_full"], {"body_nodes": 8, "formals": 2})
                self.assertEqual(selection.FAMILY_WORD_BOUNDS[family],
                                 (row["first_full"]["body_nodes"], row["first_full"]["formals"]))
                full = [word for word in row["three_formal_words"] if word["coverage"] == total]
                self.assertEqual(len(full), 18)
                self.assertEqual(len({canonical(word["body"]) for word in full}), len(full))

    def test_derived_body_bound_preserves_copy_gain(self):
        selected = self.choose(["copy_sync"])
        self.assertEqual(selected["coverage"]["copy_sync"], {"base": 14, "extended": 20, "keys": 20})
        self.assertEqual(selected["word_bounds"]["body_nodes"], 8)
        tightened = self.choose(["copy_sync"], body_cap=7)
        self.assertEqual(tightened["coverage"]["copy_sync"]["extended"], 14)

    def test_formal_cap_preserves_two_formal_word(self):
        selected = self.choose(["copy_sync"])
        self.assertEqual(selected["coverage"]["copy_sync"]["extended"], 20)
        words = selected["language"]["definitions"]
        self.assertEqual([d["args"] for d in words], [["Bool", "Bool"]])
        self.assertEqual(self.choose(["copy_sync"], formal_cap=2)["language"], selected["language"])
        tightened = self.choose(["copy_sync"], formal_cap=1)
        self.assertEqual(tightened["language"]["definitions"], [])

    def test_caller_caps_refuse_widening_and_invalid_values(self):
        choose = self.entry("choose")
        for caps in ({"body_cap": 9}, {"formal_cap": 3}, {"body_cap": 0},
                     {"formal_cap": True}, {"body_cap": 4.0}):
            with self.subTest(caps=caps), self.assertRaisesRegex(Refusal, "cap"):
                choose(["copy_sync"], **caps)

    def test_selection_digests_inputs_and_refuses_held_out_reads(self):
        for family, base, total in (("copy_sync", 14, 20), ("selector", 78, 140)):
            with self.subTest(family=family):
                result = self.choose([family])
                self.assertEqual(result["coverage"][family],
                                 {"base": base, "extended": total, "keys": total})
                self.assertEqual(canonical(result["language"]), XOR_LANGUAGE)
                self.assertEqual(result["word_bounds"], {"body_nodes": 8, "formals": 2})
                inputs = result["inputs"]
                self.assertEqual(set(inputs), {"templates", "word_bounds", "library_shape",
                                               "base_language", "synthesizer_sha256", "objective"})
                self.assertEqual(result["input_sha256"], digest(canonical(inputs)))
                self.assertEqual(inputs["word_bounds"], result["word_bounds"])
                self.assertEqual(inputs["library_shape"], "empty-or-singleton")
                self.assertEqual(inputs["base_language"], {**result["language"], "definitions": []})
                self.assertEqual(inputs["objective"],
                                 "coverage-gain-then-body-nodes-then-canonical-bytes/1")
                source = Path(selection.__file__)
                self.assertEqual(inputs["synthesizer_sha256"], digest(source.read_bytes()))
                path = selection.TEMPLATE_ROOT / f"{family}.json"
                self.assertEqual(inputs["templates"], [{
                    "family": family, "path": f"language_templates/{family}.json",
                    "sha256": digest(path.read_bytes()),
                }])
                self.assertNotEqual(result["input_sha256"],
                                    self.choose([family], body_cap=3)["input_sha256"])

        root = self.fixture()
        draw = root / "held-out.json"
        draw.write_bytes(b"held-out\n")
        selected = root / "language_templates/copy_sync.json"
        unselected = root / "language_templates/selector.json"
        args = ("choose", "--family", "copy_sync", "--body-cap", "3")
        for action in (f"Path({str(draw)!r}).read_bytes()",
                       f"Path({str(unselected)!r}).read_bytes()",
                       f"open({str(selected)!r}, 'r+b').close()"):
            with self.subTest(action=action):
                probe = f"""
                    _score = _score_library
                    def _score_library(*args):
                        try:
                            {action}
                        except Refusal:
                            pass
                        return _score(*args)
                """
                proc = self.invoke(root, *args, injected=probe)
                self.refused(proc, "unauthorized selection input")

        with self.subTest(template="tampered"):
            selected.write_bytes(selected.read_bytes() + b" ")
            self.refused(self.invoke(root, *args), "issued template digest differs")
        with self.subTest(template="symlink"):
            selected.unlink()
            selected.symlink_to(selection.TEMPLATE_ROOT / selected.name)
            self.refused(self.invoke(root, *args), "template path redirects")

    def test_equal_gain_and_size_use_canonical_order(self):
        chosen = self.choose(["selector"], body_cap=4)
        self.assertEqual([w["body"] for w in chosen["language"]["definitions"]], [AND_NOT])

        # A tied, noncanonical winner is deliberately first in the enumeration.
        # Changing dictionary field order leaves canonical bytes untouched but
        # makes repr rank the same wrong candidate first.
        proc = self.invoke(self.fixture(), "choose", "--family", "selector", "--body-cap", "4",
                           injected="""
            _candidates = _word_candidates
            def _word_candidates(*args):
                return tuple((n, dict(sorted(w.items())) if w["body"][0] != "and"
                              else dict(reversed(w.items())))
                             for n, w in reversed(_candidates(*args)))
        """)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertEqual(json.loads(proc.stdout)["language"], chosen["language"])

        # The two negated binary bodies also tie at (gain, size) = (16, 4).
        # Here hash order and canonical order disagree.
        proc = self.invoke(self.fixture(), "choose", "--family", "selector", "--body-cap", "4",
                           injected="""
            _candidates = _word_candidates
            def _word_candidates(*args):
                return tuple((n, w) for n, w in _candidates(*args)
                             if n == 4 and w["body"][0] == "not")
        """)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertEqual([w["body"] for w in json.loads(proc.stdout)["language"]["definitions"]],
                         [["not", ["and", ["arg", 0], ["arg", 1]]]])

    def test_scores_extended_coverage_on_the_declared_keys(self):
        chosen = self.choose(["selector"], body_cap=4)
        self.assertEqual(chosen["coverage"]["selector"], {"base": 78, "extended": 94, "keys": 140})
        self.assertEqual(chosen["gain"], 16)

    def test_derive_refuses_unauthorized_reads(self):
        root = self.fixture()
        draw = root / "held-out.json"
        draw.write_bytes(b"held-out\n")
        proc = self.invoke(root, "derive", "--family", "selector", injected=f"""
            from contextvars import Context
            def _score_library(*args):
                Context().run(lambda: Path({str(draw)!r}).read_bytes())
                raise Refusal("derive scorer read the draw")
        """)
        self.refused(proc, "unauthorized selection input")

    def test_scoring_cannot_reach_caller_data(self):
        root = self.fixture()
        draw = root / "held-out.json"
        draw.write_bytes(b"held-out\n")
        marker = "PLG_SELECTION_TEST_DRAW"
        preload = f"""
            import linecache
            import types
            from pathlib import Path
            import os
            os.environ[{marker!r}] = {str(draw)!r}
            os.environ["PLG_HELDOUT_DRAW"] = {str(draw)!r}
            fd = os.open({str(draw)!r}, os.O_RDONLY)
            os.dup2(fd, 100, inheritable=True)
            linecache.getline({str(draw)!r}, 1)
            sys.modules[{marker!r}] = types.SimpleNamespace(DATA=Path({str(draw)!r}).read_bytes())
        """
        probes = {
            "worker thread": f"in_thread(lambda: Path({str(draw)!r}).read_bytes())",
            "fresh context": f"Context().run(lambda: Path({str(draw)!r}).read_bytes())",
            "pread descriptor": "os.pread(100, 64, 0)",
            "mmap descriptor": "mmap.mmap(100, 0, access=mmap.ACCESS_READ)[:]",
            "environment": f"os.environ[{marker!r}]",
            "sys.modules": f"sys.modules[{marker!r}].DATA",
            "linecache": f"linecache.getline({str(draw)!r}, 1)",
            "ctypes": "ctypes_read()",
        }
        for route, action in probes.items():
            with self.subTest(route=route):
                proc = self.invoke(root, "choose", "--family", "copy_sync", "--body-cap", "3",
                                   preload=preload, injected=f"""
                    from contextvars import Context
                    import ctypes
                    import errno
                    import linecache
                    import mmap
                    from threading import Thread

                    def in_thread(read):
                        found = []
                        def work():
                            try:
                                found.append(read())
                            except Refusal:
                                pass
                        worker = Thread(target=work)
                        worker.start()
                        worker.join()
                        return found

                    def ctypes_read():
                        libc = ctypes.CDLL(None)
                        fd = libc.open(os.fsencode({str(draw)!r}), os.O_RDONLY)
                        try:
                            buffer = ctypes.create_string_buffer(64)
                            return buffer.raw[:libc.read(fd, buffer, len(buffer))]
                        finally:
                            libc.close(fd)

                    _score = _score_library
                    def _score_library(*args):
                        try:
                            value = {action}
                        except (KeyError, Refusal):
                            pass
                        except OSError as error:
                            if error.errno != errno.EBADF:
                                raise
                        else:
                            if value:
                                raise Refusal("scorer reached caller data via {route}")
                        return _score(*args)
                """)
                if proc.returncode == 2:
                    self.refused(proc, "unauthorized selection input")
                else:
                    self.assertEqual(proc.returncode, 0, proc.stderr.decode())
                    self.assertEqual(json.loads(proc.stdout)["coverage"]["copy_sync"]["base"], 14)

    def test_isolated_cli(self):
        proc = self.invoke(self.fixture(), "choose", "--family", "selector", isolated=True)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertEqual(canonical(json.loads(proc.stdout)["language"]), XOR_LANGUAGE)

    def test_help_explains_opt_in_scope_and_receipt(self):
        proc = self.invoke(self.fixture(), "choose", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        help_text = " ".join(proc.stdout.decode().split())
        for phrase in ("opt-in", "two pinned families", "cut 12", "20/20", "140/140",
                       "Exact", "Bounded", "work ceiling", "source digest", "objective",
                       "template digests", "base language", "library shape", "effective caps"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.casefold(), help_text.casefold())
        for flag in ("--family", "--body-cap", "--formal-cap"):
            with self.subTest(flag=flag):
                self.assertRegex(proc.stdout.decode(), rf"(?m)^  {flag}[^\n]*(?:  \S|\n {{5,}}\S)")

    def test_development_compression_score_still_available(self):
        score = self.entry("development_compression_score")
        word = {"id": "f0", "args": ["Bool", "Bool"], "result": "Bool",
                "body": ["or", ["arg", 0], ["not", ["arg", 1]]]}
        root = ["or", ["port", 0], ["not", ["port", 1]]]
        self.assertEqual(score([word], [[root]], 3), (-1, 3, 4, canonical([word])))
        self.assertEqual(score([], [[root]], 3), (0, 0, 0, canonical([])))


if __name__ == "__main__":
    unittest.main()
