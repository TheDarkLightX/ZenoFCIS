import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent, indent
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

# Neither adjacent body cap can fit a new Boolean word, so the selected
# language stays identical while the receipt must distinguish the caps.
TIGHT_BODY_CAP, NEXT_BODY_CAP = 2, 3
# One formal is below the pinned two-formal bound and cannot express XOR.
TIGHT_FORMAL_CAP = 1

# The current local import closure, excluding the synthesizer and its bootstrap.
DEPENDENCY_SOURCES = (
    "finite_program.py",
    "language_verdict/__init__.py",
    "language_verdict/model.py",
    "language_verdict/wire.py",
    "problem_language.py",
    "zal_notation/__init__.py",
    "zal_notation/abstractions.py",
    "zal_notation/builtin.py",
    "zal_notation/core.py",
    "zal_notation/lens_library.py",
    "zal_notation/normalizer.py",
    "zal_notation/reasoning.py",
    "zal_notation/semantics.py",
    "zal_notation/sharing.py",
    "zal_notation/story.py",
    "zal_notation/syntax.py",
)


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
        bootstrap = source.with_name("language_synthesis_worker.py")
        shutil.copyfile(bootstrap, root / bootstrap.name)
        return root

    def invoke(self, root, *args, injected="", preload="", worker_setup="", isolated=False):
        source = root / Path(selection.__file__).name
        original = source.read_text()
        anchor = '\nif __name__ == "__main__":\n    main()'
        self.assertEqual(original.count(anchor), 1)
        bootstrap = root / "language_synthesis_worker.py"
        if worker_setup:
            startup = bootstrap.read_text()
            enter = "    modules = MappingProxyType("
            self.assertEqual(startup.count(enter), 1)
            bootstrap.write_text(startup.replace(enter, indent(dedent(worker_setup), "    ") + enter))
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
            source.write_text(original.replace(anchor, "\n" + dedent(injected) + anchor))
            return subprocess.run(command, cwd=root, capture_output=True)
        finally:
            source.write_text(original)
            if worker_setup:
                bootstrap.write_text(startup)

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
        tightened = self.choose(["copy_sync"], formal_cap=TIGHT_FORMAL_CAP)
        self.assertEqual(tightened["language"]["definitions"], [])
        for scope, payload in (("receipt", tightened), ("inputs", tightened["inputs"])):
            with self.subTest(scope=scope):
                self.assertEqual(payload["word_bounds"]["formals"], TIGHT_FORMAL_CAP)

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
                self.assertEqual(result["gain"], total - base)
                self.assertEqual(canonical(result["language"]), XOR_LANGUAGE)
                self.assertEqual(result["word_bounds"], {"body_nodes": 8, "formals": 2})
                inputs = result["inputs"]
                with self.subTest(field="schema"):
                    self.assertEqual(result["schema"], "zal/problem-language-selection/2")
                self.assertEqual(set(inputs), {"templates", "word_bounds", "library_shape",
                                               "base_language", "synthesizer_sha256", "objective",
                                               "module_manifest", "launcher_sha256"})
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
                tight = self.choose([family], body_cap=TIGHT_BODY_CAP)
                next_cap = self.choose([family], body_cap=NEXT_BODY_CAP)
                self.assertEqual(tight["language"], next_cap["language"])
                with self.subTest(field="input_sha256"):
                    self.assertNotEqual(result["input_sha256"], next_cap["input_sha256"])
                    self.assertNotEqual(tight["input_sha256"], next_cap["input_sha256"])
                for cap, capped in ((TIGHT_BODY_CAP, tight), (NEXT_BODY_CAP, next_cap)):
                    for scope, payload in (("receipt", capped), ("inputs", capped["inputs"])):
                        with self.subTest(body_cap=cap, scope=scope):
                            self.assertEqual(payload["word_bounds"]["body_nodes"], cap)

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
        proc = self.invoke(root, "derive", "--family", "selector",
                           worker_setup="import contextvars\n", injected=f"""
            from contextvars import Context
            def _score_library(*args):
                Context().run(lambda: Path({str(draw)!r}).read_bytes())
                raise Refusal("derive scorer read the draw")
        """)
        self.refused(proc, "unauthorized selection input")

    def test_worker_enters_custody_before_executing_synthesizer(self):
        root = self.fixture()
        draw = root / "held-out.json"
        draw.write_bytes(b"held-out\n")
        proc = self.invoke(root, "choose", "--family", "copy_sync", "--body-cap", "3", injected=f"""
            if __name__ != "__main__":
                try:
                    Path({str(draw)!r}).read_bytes()
                except Refusal:
                    pass
        """)
        self.refused(proc, f"policy-refused: unauthorized selection input: {draw}")

    def test_scorer_cannot_start_a_child_and_has_kernel_limits(self):
        root = self.fixture()
        probe = """
            import resource

            def check_limits_and_fork(*args):
                if any(resource.getrlimit(resource.RLIMIT_NPROC)):
                    raise Refusal("selection process limit missing")
                if resource.getrlimit(resource.RLIMIT_NOFILE) != (0, 0):
                    raise Refusal("selection descriptor limit missing")
                child = os.fork()
                if child == 0:
                    os._exit(0)
                os.waitpid(child, 0)
                raise Refusal("synthesizer started a child")
        """
        for phase in ("startup", "scoring"):
            with self.subTest(phase=phase):
                action = ('if __name__ != "__main__":\n    check_limits_and_fork()\n'
                          if phase == "startup" else "_score_library = check_limits_and_fork\n")
                proc = self.invoke(root, "choose", "--family", "copy_sync", "--body-cap", "3",
                                   injected=dedent(probe) + action)
                self.refused(proc, "policy-refused: unauthorized selection input operation: os.fork")

    def test_scorer_cannot_open_file_after_closing_stdin(self):
        root = self.fixture()
        draw = root / "held-out.json"
        draw.write_bytes(b"held-out\n")
        proc = self.invoke(root, "choose", "--family", "copy_sync", "--body-cap", "3", injected=f"""
            import errno

            def _score_library(*args):
                stdin_fd = sys.stdin.fileno()
                os.close(stdin_fd)
                # Linux dup2 reports EBADF when the target is outside RLIMIT_NOFILE.
                try:
                    os.dup2(sys.stdout.fileno(), stdin_fd)
                except OSError as error:
                    if error.errno != errno.EBADF:
                        raise Refusal(f"unexpected descriptor error: {{error}}")
                else:
                    os.close(stdin_fd)
                    raise Refusal("scorer acquired a descriptor after closing stdin")
                Path({str(draw)!r}).read_bytes()
        """)
        self.refused(proc, f"policy-refused: unauthorized selection input: {draw}")

    def test_directory_listing_is_refused_at_startup_and_in_scoring(self):
        root = self.fixture()
        for operation in ("listdir", "scandir"):
            for phase in ("startup", "scoring"):
                with self.subTest(operation=operation, phase=phase):
                    action = f"os.{operation}({str(root)!r})"
                    probe = (f'if __name__ != "__main__":\n    {action}\n'
                             if phase == "startup" else
                             f"def _score_library(*args):\n    {action}\n")
                    proc = self.invoke(root, "choose", "--family", "copy_sync", "--body-cap", "3",
                                       injected=probe)
                    self.refused(proc, f"policy-refused: unauthorized selection input operation: os.{operation}")

    def test_worker_validates_exact_template_count_and_digest(self):
        root = self.fixture()
        for replacement, reason in (
            ("(*raw, other)", "selection template count differs"),
            ("()", "selection template count differs"),
            ("(other,)", "issued template digest differs: copy_sync"),
        ):
            with self.subTest(replacement=replacement):
                proc = self.invoke(root, "choose", "--family", "copy_sync", "--body-cap", "3",
                                   injected=f"""
                    if __name__ == "__main__":
                        _issue = _issued_templates
                        def _issued_templates(families):
                            families, raw = _issue(families)
                            other = (TEMPLATE_ROOT / "selector.json").read_bytes()
                            return families, {replacement}
                """)
                self.refused(proc, f"policy-refused: {reason}")

    def test_every_worker_dependency_changes_the_receipt(self):
        self.entry("choose")
        source_root = Path(selection.__file__).parent
        source_names = ("language_synthesis.py", *DEPENDENCY_SOURCES)
        bootstrap = "language_synthesis_worker.py"
        if (source_root / bootstrap).is_file():
            source_names += (bootstrap,)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(selection.TEMPLATE_ROOT, root / "language_templates")
            for name in source_names:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_root / name, path)

            def receipt_bytes():
                proc = subprocess.run(
                    [sys.executable, "-I", "-B", str(root / "language_synthesis.py"),
                     "choose", "--family", "copy_sync", "--body-cap", "1"],
                    cwd=root, capture_output=True,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr.decode())
                return proc.stdout

            clean = receipt_bytes()
            self.assertEqual(receipt_bytes(), clean)
            before = json.loads(clean)
            for name in source_names:
                with self.subTest(module=name):
                    path = root / name
                    original = path.read_bytes()
                    changed = original + b"\n# Receipt binding probe.\n"
                    try:
                        path.write_bytes(changed)
                        after = json.loads(receipt_bytes())
                    finally:
                        path.write_bytes(original)
                    self.assertNotEqual(after["input_sha256"], before["input_sha256"])
                    self.assertEqual(after["language"], before["language"])
                    after_manifest = after["inputs"].get("module_manifest", {})
                    self.assertEqual(after_manifest.get("modules", {}).get(name), digest(changed))

            manifest = before["inputs"].get("module_manifest")
            self.assertIsNotNone(manifest, "worker receipt omits the module manifest")
            self.assertEqual(manifest["schema"], "zal/selection-module-manifest/1")
            self.assertEqual(list(manifest["modules"]), sorted(source_names))
            self.assertEqual(manifest["modules"],
                             {name: digest((root / name).read_bytes()) for name in source_names})

    def test_inline_launcher_snapshot_changes_receipt(self):
        root = self.fixture()
        args = ("choose", "--family", "copy_sync", "--body-cap", str(TIGHT_BODY_CAP))
        marker = "\n# Receipt snapshot probe.\n"
        clean = self.invoke(root, *args, isolated=True)
        changed = self.invoke(root, *args, isolated=True,
                              preload=f"selection._WORKER_BOOTSTRAP += {marker!r}")
        for proc in (clean, changed):
            self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        before, after = (json.loads(proc.stdout) for proc in (clean, changed))
        self.assertEqual(before["language"], after["language"])
        self.assertEqual(before["inputs"]["module_manifest"], after["inputs"]["module_manifest"])
        with self.subTest(field="input_sha256"):
            self.assertNotEqual(before["input_sha256"], after["input_sha256"])
        for receipt, launcher in ((before, selection._WORKER_BOOTSTRAP),
                                  (after, selection._WORKER_BOOTSTRAP + marker)):
            with self.subTest(receipt=receipt["input_sha256"], field="launcher_sha256"):
                self.assertEqual(receipt["inputs"].get("launcher_sha256"),
                                 digest(launcher.encode("utf-8")))

    def test_subcommand_help_scopes_measurements_and_isolation(self):
        root = self.fixture()
        for mode in ("choose", "derive"):
            proc = self.invoke(root, mode, "--help", isolated=True)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode())
            help_text = " ".join(proc.stdout.decode().split())
            with self.subTest(mode=mode, claim="native comparison"):
                self.assertIn("in every measured arm", help_text)
            with self.subTest(mode=mode, claim="isolation"):
                self.assertIn("docs/zal/PROBLEM_LANGUAGES.md for the isolation scope", help_text)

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
        # The production ceiling prevents starting threads after entry. Start
        # this fixture thread beforehand to exercise process-wide auditing.
        worker_setup = """
            import contextvars
            import ctypes
            import errno
            import linecache
            import mmap
            from queue import Queue
            import threading

            requests, replies = Queue(), Queue()
            def work():
                while True:
                    read = requests.get()
                    try:
                        replies.put((read(), None))
                    except Exception as error:
                        replies.put((None, error))

            threading.Thread(target=work, daemon=True).start()
            def selection_test_read(read):
                requests.put(read)
                value, error = replies.get()
                if error is not None:
                    raise error
                return value

            threading.selection_test_read = selection_test_read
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
                                   preload=preload, worker_setup=worker_setup, injected=f"""
                    from contextvars import Context
                    import ctypes
                    import errno
                    import linecache
                    import mmap

                    def in_thread(read):
                        from threading import selection_test_read
                        try:
                            return selection_test_read(read)
                        except Refusal:
                            return None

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
