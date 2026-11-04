#!/usr/bin/env python3
"""Generated complete-edge scan ladder; run through the owner's heavy lock."""
import argparse
import hashlib
import json
from pathlib import Path
import resource
import time

from catalogue_workbench.known_recipe_examples.sources import bellman, scc, zero_one

COUNTS = (1 << 16, 1 << 18, 1 << 20)  # Owner's requested observations.
MEMORY_BYTES = 8_000_000_000  # Owner's decimal eight-GB cap.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a fresh evidence path")
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    rows = []
    for count in COUNTS:
        for module in (bellman, zero_one, scc):
            began = time.perf_counter()
            if module is scc:
                # The last edge must be visited for this SCC result.
                edges = ((0, 1),) * (count - 1) + ((1, 0),)
                result = scc.scc(2, edges, max_edges=count)
                assert result.status == "ok" and result.components == ((0, 1),)
            else:
                edges = ((0, 1, 1),) * (count - 1) + ((0, 1, 0),)
                result = module.shortest_distances(2, edges, 0, max_edges=count)
                assert result.status == "ok" and result.distances == (0, 0)
                assert result.scanned >= count
            row = dict(case=module.__name__.rsplit(".", 1)[-1], edges=count,
                       seconds=time.perf_counter() - began,
                       peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            rows.append(row)
            print(json.dumps(row), flush=True)
    args.out.write_text(json.dumps(dict(observations=rows, memory_cap_bytes=MEMORY_BYTES,
        source_sha256={str(Path(m.__file__).relative_to(Path(__file__).resolve().parents[1])):
            hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in (bellman, zero_one, scc)},
        authority="none"), indent=2) + "\n")


if __name__ == "__main__":
    main()
