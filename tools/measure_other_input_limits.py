#!/usr/bin/env python3
"""Generated Python input ladder; invoke under the owner's heavy lock."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import resource
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from test_other_input_limits import (assembly, game_spec, graph, game_bytes, package,
    assessment, privacy, refinement, assembler, knowledge, usage, resume_descriptor, candidate_metadata)

COUNTS = (1 << 16, 1 << 18, 1 << 20)  # Requested observations.
MEMORY_BYTES = 8_000_000_000  # Owner's cap.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.work.exists():
        parser.error("choose fresh evidence paths")
    args.work.mkdir(parents=True)
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    rows = []
    steps = ("graph_adjacency", "graph_repeated_bfs", "graph_restore_query_order")
    def record(kind, count, run):
        began = time.perf_counter()
        result = run()
        row = dict(case=kind, count=count, seconds=time.perf_counter() - began, result=result,
                   peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        rows.append(row)
        print(json.dumps(row), flush=True)
        args.out.write_text(json.dumps(dict(observations=rows, memory_cap_bytes=MEMORY_BYTES,
            source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (Path(module.__file__) for module in (graph, game_spec, assembly, assessment, privacy, refinement, assembler, knowledge, usage))},
            authority="none"), indent=2) + "\n")
    for count in COUNTS:
        def queries():
            case = dict(n=2, edges=[[0, 1]], queries=[[0, 0]] * (count - 1) + [[1, 0]])
            limits = replace(graph.DEFAULT_LIMITS, queries=count)
            result = graph.evaluate(steps, case, limits=limits)
            assert result == graph.reference(case, limits=limits)
            assert len(result) == count and result[-1] is False
            return len(result)
        record("graph-queries-full", count, queries)
        def edges():
            case = dict(n=2, edges=[[0, 1]] * count, queries=[[0, 1]])
            limits = replace(graph.DEFAULT_LIMITS, edges=count)
            assert graph.evaluate(steps, case, limits=limits) == graph.reference(case, limits=limits) == [True]
            return count
        record("graph-edge-intake-and-bfs", count, edges)
        def vertices():
            case = dict(n=count, edges=[], queries=[[count - 1, count - 1]])
            limits = replace(graph.DEFAULT_LIMITS, vertices=count)
            assert graph.evaluate(steps, case, limits=limits) == graph.reference(case, limits=limits) == [True]
            return count
        record("graph-vertex-intake-and-bfs", count, vertices)
        work = args.work / str(count)
        work.mkdir()
        work.chmod(0o700)  # The existing checkpoint reader requires a private parent.
        path = work / "game.json"
        path.write_bytes(game_bytes(count))
        record("game-json-and-validation", count, lambda: len(game_spec.load(path, count)[0]["actors"]))
        root, env = package(work, count)
        record("assembly-metadata-binding-only", count, lambda: len(assembly.validate(root, env, count)[2]))
        record("assembly-producer-json-only", count, lambda: len(assembler.decode(root / "assembly.json", count)))
        resume = resume_descriptor(work, count)
        record("resume-descriptor-binding-only", count, lambda: len(assessment.resume_inputs(resume, count)[2]))
        candidate = work / "candidate"
        candidate.mkdir()
        candidate_metadata(candidate, count)
        record("refinement-candidate-metadata-only", count, lambda: len(refinement.candidate(candidate, count)[1]))
        allowlist = work / "allowlist.json"
        allowlist.write_bytes(json.dumps(dict(schema="zeno-fcis/release-privacy-allowlist/1", context_bytes=privacy.MATCH_CONTEXT_BYTES, entries=[])).encode().ljust(count, b" "))
        record("privacy-allowlist-json-only", count, lambda: len(privacy.load_allowlist(allowlist, max_bytes=count)))
        marker = b"x" * count
        record("privacy-literal-regex", count, lambda: privacy.Scan((marker,), max_marker_bytes=count).patterns["private-marker"].fullmatch(marker) is not None)
        text = "edge(a,b).".ljust(count)
        record("knowledge-reference-parsing", count, lambda: len(knowledge.KB(text, max_text_bytes=count).proofs))
        record("usage-reference-parsing", count, lambda: len(usage.Usage([text], max_text_bytes=count).kb.proofs))


if __name__ == "__main__":
    main()
