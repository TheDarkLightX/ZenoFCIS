"""Optional offline copies: bswap, popcount and rotate, from GCC/rustc at -O2/-Os.

Run under the shared heavy lock. Compiler output is untrusted until the
existing byte checker accepts it. Keep every attempt and only the cheapest
proved copy per specification (instructions, then bytes), without optimality.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from build_operator_library import Commands, ROOT, admission, sha, write
from tools.machine_code import profile4

# These fixed one-function inputs are small. Bound a hung compiler while
# allowing startup delays on the shared machine.
COMPILER_TIMEOUT_SECONDS = 120
FORMS = {
    "bswap-u64": ("__builtin_bswap64(x)", "x.swap_bytes()", lambda x: int.from_bytes(x.to_bytes(8, "little"), "big")),
    "popcount-u64": ("__builtin_popcountll(x)", "x.count_ones() as u64", int.bit_count),
    "rotl13-u64": ("(x << 13) | (x >> 51)", "x.rotate_left(13)", lambda x: ((x << 13) | (x >> 51)) & ((1 << 64) - 1)),
}


def expression(name):
    if name == "bswap-u64":
        terms = [["extract", k + 7, k, "x"] for k in range(0, 64, 8)]
        result = terms[0]
        for term in terms[1:]:
            result = ["concat", result, term]
        return result
    if name == "rotl13-u64":
        return ["rotl", "x", ["const", 64, "13"]]
    terms = [["zext", 64, ["extract", k, k, "x"]] for k in range(64)]
    while len(terms) > 1:
        terms = [["add", terms[k], terms[k + 1]] for k in range(0, len(terms), 2)]
    return terms[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    args = parser.parse_args()
    out, library = args.out.resolve(), args.library.resolve()
    out.mkdir(); library.mkdir()
    commands = Commands(out)
    home = Path.home()
    rustc = home / ".rustup/toolchains/1.97.1-x86_64-unknown-linux-gnu/bin/rustc"
    rv_bin = (home / ".risc0/toolchains/v2024.1.5-cpp-x86_64-unknown-linux-gnu"
              / "riscv32im-linux-x86_64/bin")
    compiler_records = {}
    for label, binary in [("gcc", Path("/usr/bin/gcc")), ("rustc", rustc),
                          ("rv-gcc", rv_bin / "riscv32-unknown-elf-gcc")]:
        compiler_records[label] = {"path": str(binary), "sha256": sha(binary.resolve().read_bytes()),
                                   "version": subprocess.check_output([str(binary), "--version"], text=True).splitlines()[0]}
    report = {"schema": "compiler-word-copies/1", "compilers": compiler_records, "cases": [], "authority": "none",
              "selection": "fewest instructions, then bytes, among these proved compiler copies only"}
    for name, (c_expr, rust_expr, reference) in FORMS.items():
        for arch in ("x86", "rv64"):
            folder = out / (name + "-" + arch)
            folder.mkdir()
            problem = {"schema": profile4.SCHEMA, "target": profile4.X86 if arch == "x86" else profile4.RV64,
                       "features": ["popcnt"] if name == "popcount-u64" and arch == "x86" else
                                   ["m"] if arch == "rv64" else [],
                       "inputs": ["x"], "regions": [], "tables": [], "let": [], "requires": [],
                       "outputs": [expression(name)], "memory": {}, "secret": [], "grammar": "admitted",
                       "max_instructions": profile4.V4_MAX_BODY_INSTRUCTIONS, "objective": "instructions"}
            profile4.validate_problem(problem)
            # Independent integer sanity checks on each bit and its complement,
            # plus every byte position. Equivalence still comes only from SMT.
            vectors = [0, (1 << 64) - 1] + [1 << k for k in range(64)] + [((1 << 64) - 1) ^ (1 << k) for k in range(64)]
            vectors += [0x0123456789abcdef, 0xfedcba9876543210]
            dag = profile4.Dag(problem)
            assert all(dag.expected({"x": x})[0] == [reference(x)] for x in vectors)
            write(folder / "problem.json", problem)
            c = "typedef unsigned long long U;\n_Static_assert(sizeof(U)==8,\"64-bit word\");\n" + f"U kernel(U x) {{ return {c_expr}; }}\n"
            rust = f'#[no_mangle]\npub extern "C" fn kernel(x: u64) -> u64 {{ {rust_expr} }}\n'
            (folder / "source.c").write_text(c)
            (folder / "source.rs").write_text(rust)
            row = {"operation": name, "arch": arch, "attempts": [], "status": "unchecked",
                   "specification_vectors": len(vectors)}
            report["cases"].append(row)
            variants = [("gcc", "O2"), ("gcc", "Os"), ("rustc", "O2"), ("rustc", "Os")] if arch == "x86" else [("rv-gcc", "O2"), ("rv-gcc", "Os")]
            proved = []
            for compiler, optimization in variants:
                variant = compiler + "-" + optimization
                directory = folder / variant
                directory.mkdir()
                obj = directory / "kernel.o"
                binary = compiler_records[compiler]["path"]
                if compiler == "rustc":
                    cmd = [binary, "--edition=2021", "--crate-type=lib", "--emit=obj", "-C", "panic=abort",
                           "-C", "opt-level=" + ("2" if optimization == "O2" else "s"), str(folder / "source.rs"), "-o", str(obj)]
                    if name == "popcount-u64":
                        cmd += ["-C", "target-feature=+popcnt"]
                else:
                    cmd = [binary, "-" + optimization, "-ffunction-sections", "-fno-lto", "-fno-stack-protector",
                           "-c", str(folder / "source.c"), "-o", str(obj)]
                    cmd += ["-march=rv64im", "-mabi=lp64"] if arch == "rv64" else ["-mpopcnt"] if name == "popcount-u64" else []
                done = subprocess.run(cmd, capture_output=True, text=True, timeout=COMPILER_TIMEOUT_SECONDS)
                write(directory / "compile.json", {"command": cmd, "exit": done.returncode, "stdout": done.stdout, "stderr": done.stderr})
                if done.returncode:
                    raise ValueError("compiler failed; see compile.json")
                prefix = str(rv_bin / "riscv32-unknown-elf-") if arch == "rv64" else ""
                relocations = subprocess.check_output([prefix + "objdump", "-r", "-j", ".text.kernel", str(obj)], text=True)
                (directory / "relocations.txt").write_text(relocations)
                (directory / "disassembly.txt").write_text(subprocess.check_output([prefix + "objdump", "-dr", "-j", ".text.kernel", str(obj)], text=True))
                subprocess.run([prefix + "objcopy", "-O", "binary", "--only-section=.text.kernel", str(obj), str(directory / "code.bin")], check=True)
                code = (directory / "code.bin").read_bytes()
                result = admission(problem, code)
                if re.search(r"\bR_[A-Z0-9_]+\b", relocations):
                    result = {"status": "refused", "reason": "UnresolvedRelocations", "decoder": result}
                attempt = {"compiler": compiler, "optimization": optimization, "code_hex": code.hex(),
                           "code_sha256": sha(code), "object_sha256": sha(obj.read_bytes()), **result}
                row["attempts"].append(attempt)
                if result["status"] != "admitted":
                    continue
                write(directory / "proposal.json", {"schema": "zeno-fcis/machine-proposal/1", "code_hex": code.hex(),
                      "provenance": {"kind": "local-search", "name": variant,
                                     "note": "Unmodified offline compiler bytes for the recorded scalar reference; no instruction search."}})
                opened, _, rc = commands.run("open", "--problem", folder / "problem.json", "--session", directory / "session")
                if rc or opened["status"] != "opened":
                    raise ValueError("could not open compiler-copy session")
                checked, log, rc = commands.run("candidate", "--session", directory / "session", "--proposal", directory / "proposal.json", "--solver-ms", 5000)
                attempt.update(status=checked["status"], verdict_command=log,
                               verification=checked.get("verification", checked))
                if checked["status"] == "equivalent" and not rc:
                    proved.append((result["cost"]["instructions"], result["cost"]["bytes"], variant, directory))
            if proved:
                instructions, size, variant, selected = min(proved)
                entry = name + "-" + arch
                for command in [
                    ("emit", "--session", selected / "session", "--out", selected / "artifact"),
                    ("replay", "--artifact", selected / "artifact"),
                    ("library", "add", "--artifact", selected / "artifact", "--dir", library,
                     "--name", entry, "--summary", f"{name}: unmodified {variant} compiler copy.", "--route", "proposal")]:
                    result, log, rc = commands.run(*command, "--solver-ms", 5000)
                    if rc or result["status"] not in ("emitted", "replayed", "added"):
                        raise ValueError(f"compiler-copy qualification failed: {log}")
                row.update(status="checked", selected=variant, cost={"instructions": instructions, "bytes": size},
                           entry=entry, artifact=str((selected / "artifact").relative_to(out)), minimal=False)
            print(name, arch, row["status"], row.get("selected", ""), flush=True)
            write(out / "report.json", report)
    result, log, rc = commands.run("library", "check", "--native", "--dir", library, "--solver-ms", 5000)
    if rc or result["status"] != "checked":
        raise ValueError(f"compiler-copy library check failed: {log}")
    report["native"] = result["native_summary"]
    report["final_command"] = log
    write(out / "report.json", report)


if __name__ == "__main__":
    main()
