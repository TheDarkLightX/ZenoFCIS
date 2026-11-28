"""Stage the Python modules and sibling resources for the isolated controls."""
import ast
from pathlib import Path
import shutil
import sys


def copy_scratch_sources(source, scratch, *modules):
    """Follow the flat modules' loading imports and literal sibling paths.

    The callers supply test entry modules. Function-local imports for other
    routes (such as the ladder CLI) are outside this staging closure. A
    literal with_name also covers ladder's direct loading of validator bytes.
    """
    pending = [(f"{module}.py", "test entry point") for module in modules]
    required = set()
    while pending:
        name, importer = pending.pop()
        if name in required:
            continue
        path = source / name
        if not path.exists():
            raise FileNotFoundError(f"{importer} requires missing sibling {path}")
        required.add(name)
        if path.suffix != ".py":
            continue

        tree = ast.parse(path.read_bytes(), filename=str(path))
        for statement in tree.body:
            if isinstance(statement, ast.Import):
                imports = [alias.name for alias in statement.names]
            elif isinstance(statement, ast.ImportFrom) and statement.module:
                imports = [statement.module]
            else:
                continue
            for imported in imports:
                module = imported.split(".", 1)[0]
                if module not in sys.stdlib_module_names:
                    pending.append((f"{module}.py", name))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "with_name" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                sibling = node.args[0].value
                if Path(sibling).name != sibling or sibling in ("", ".", ".."):
                    raise ValueError(f"{name} has an invalid sibling name {sibling!r}")
                pending.append((sibling, name))

    for name in sorted(required):
        path = source / name
        if path.is_dir():
            shutil.copytree(path, scratch / name)
        else:
            shutil.copyfile(path, scratch / name)
