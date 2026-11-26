"""Trusted startup for the one-request problem-language synthesis worker."""

from hashlib import sha256
from importlib import import_module
from importlib.machinery import PathFinder, SourceFileLoader
from pathlib import Path
import resource
import sys
from contextlib import contextmanager
from types import MappingProxyType

# Linux counts processes and threads for the real UID. A zero limit forbids
# creating either in the unprivileged worker.
_PROCESS_LIMIT = 0
# RLIMIT_NOFILE is one greater than the highest descriptor number the worker
# can newly allocate. The worker only uses inherited descriptors 0–2, so it
# can forbid new descriptors even if one of those streams closes.
_DESCRIPTOR_LIMIT = 0


def _preload(root, digests):
    # Prime the synthesizer's standard library imports before exposing the
    # repository path. Import the two local dependencies and their closure.
    for dependency in ("argparse", "contextlib", "functools", "itertools", "os",
                       "pathlib", "subprocess", "sys", "types"):
        import_module(dependency)

    class SnapshotLoader(SourceFileLoader):
        def get_code(self, fullname):
            source = self.get_data(self.path)
            digests[Path(self.path).relative_to(root).as_posix()] = sha256(source).hexdigest()
            return self.source_to_code(source, self.path)

    class RepositoryFinder(PathFinder):
        @classmethod
        def find_spec(cls, fullname, path=None, target=None):
            spec = super().find_spec(fullname, path, target)
            if spec and spec.origin and Path(spec.origin).is_relative_to(root):
                if not isinstance(spec.loader, SourceFileLoader):
                    raise ImportError(f"selection dependency has no Python source: {fullname}")
                # Compile the same bytes we hash, even if a pyc already exists.
                spec.loader = SnapshotLoader(fullname, spec.origin)
            return spec

    sys.path.insert(0, str(root))
    finder_index = sys.meta_path.index(PathFinder)
    sys.meta_path[finder_index] = RepositoryFinder
    try:
        import_module("language_verdict.wire")
        import_module("problem_language")
    finally:
        sys.meta_path[finder_index] = PathFinder


@contextmanager
def _custody():
    from language_verdict.wire import Refusal, require

    audit_probe = "zal.language_selection.custody"
    denied = None
    observed = False

    def audit(event, args):
        nonlocal denied, observed
        if event == audit_probe:
            observed = True
            return
        if event == "open":
            denied = f"unauthorized selection input: {args[0]}"
        elif (event in {"os.listdir", "os.scandir", "subprocess.Popen", "os.system",
                        "os.posix_spawn", "os.exec", "os.fork", "os.forkpty", "mmap.__new__"}
              or event.startswith(("ctypes.", "socket."))):
            denied = f"unauthorized selection input operation: {event}"
        else:
            return
        raise Refusal(denied)

    # This hook is process-wide and lives until the one-request worker exits.
    sys.addaudithook(audit)
    try:
        sys.audit(audit_probe)
        require(observed, "selection custody hook unavailable", "policy-refused")
        process_limit = (_PROCESS_LIMIT, _PROCESS_LIMIT)
        descriptor_limit = (_DESCRIPTOR_LIMIT, _DESCRIPTOR_LIMIT)
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, process_limit)
            resource.setrlimit(resource.RLIMIT_NOFILE, descriptor_limit)
        except (OSError, ValueError) as error:
            raise Refusal("cannot set selection custody limits") from error
        require(resource.getrlimit(resource.RLIMIT_NPROC) == process_limit,
                "selection process limit differs", "policy-refused")
        require(resource.getrlimit(resource.RLIMIT_NOFILE) == descriptor_limit,
                "selection descriptor limit differs", "policy-refused")
        yield
    finally:
        if denied is not None:
            raise Refusal(denied)


def run(bootstrap_path, bootstrap_sha256, source_path, *args):
    path = Path(source_path)
    source = path.read_bytes()
    digests = {Path(bootstrap_path).name: bootstrap_sha256, path.name: sha256(source).hexdigest()}
    _preload(path.parent, digests)
    from language_verdict.wire import Refusal, canonical

    modules = MappingProxyType(dict(sorted(digests.items())))
    scope = {"__name__": "_language_synthesis_worker", "__file__": source_path}
    try:
        with _custody():
            exec(compile(source, source_path, "exec"), scope)
            result = scope["_worker"](modules, *args)
            output = canonical(result)
    except Refusal as error:
        sys.stderr.write(f"{error.status}: {error}\n")
        sys.exit(2)
    sys.stdout.buffer.write(output)
