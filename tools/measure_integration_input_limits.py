#!/usr/bin/env python3
"""Generated offline ingestion ladder; run through the owner's heavy lock."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import resource
import sqlite3
import time

from test_integration_input_limits import (ROOT, imports, telemetry, Commons,
    mcp_helpers, telemetry_bytes)

COUNTS = (1 << 16, 1 << 18, 1 << 20)  # Owner's requested observations.
MEMORY_BYTES = 8_000_000_000  # Owner's decimal eight-GB cap.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.work.exists():
        parser.error("choose fresh evidence paths")
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    args.work.mkdir(parents=True)
    rows = []
    functions = mcp_helpers()
    for count in COUNTS:
        work = args.work / str(count)
        work.mkdir()
        def record(case, function):
            start = time.perf_counter()
            function()
            row = dict(case=case, count=count, seconds=time.perf_counter() - start,
                       peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            rows.append(row)
            print(json.dumps(row), flush=True)
        problem = work / "problem.json"
        problem.write_text(json.dumps(dict(profile=functions["PROFILE"],
            inputs=[dict(type=dict(kind="int", min=0, max=count - 1))],
            outputs=[dict(type=dict(kind="bool"))])))
        def assessment():
            result = functions["assess_finite_problem"](str(problem), count)
            assert result["within_tuple_limits"] and result["input_tuples"] == count
        record("mcp-arithmetic-assessment-no-sdk-or-enumeration", assessment)
        path = work / "inbox.txt"
        raw = b"original full source".ljust(count, b" ")
        path.write_bytes(raw)
        def inbox():
            row, = imports.inbox(path, max_text_bytes=count)
            assert hashlib.sha256(raw).hexdigest() in row["evidence_refs"][0]
        record("inbox-intake-full-digest", inbox)
        database = work / "source.sqlite3"
        with sqlite3.connect(database) as db:
            db.executescript("CREATE TABLE records(id TEXT,type TEXT,body TEXT,author TEXT,updated_seq INTEGER); CREATE TABLE events(seq INTEGER,actor TEXT,kind TEXT,subject TEXT,body TEXT,hash TEXT);")
            text = '{"claim":"example"}'.ljust(count)
            db.execute("INSERT INTO records VALUES(?,?,?,?,?)", ("one", "lesson", text, "caps", 1))
        def source():
            row, = imports.commons(database, max_text_bytes=count)
            assert row["claim"] == "example" and hashlib.sha256(text.encode()).hexdigest() in row["evidence_refs"][0]
        record("readonly-source-row-intake-full-digest", source)
        path = work / "telemetry.jsonl"
        path.write_bytes(telemetry_bytes(count))
        def imported():
            with closing(Commons(work / "store", "caps")) as store:
                assert telemetry.import_telemetry(store, path, max_line_bytes=count)["imported"] == 1
                assert telemetry.import_telemetry(store, path, max_line_bytes=count)["duplicates"] == 1
                assert store.verify()["ok"]
        record("telemetry-intake-local-chain-and-deduplication", imported)
    paths = ("integrations/mcp/zeno_fcis_synthesis.py", "integrations/knowledge/import_sources.py",
             "integrations/commons/telemetry.py", "integrations/commons/cli.py",
             "tools/test_integration_input_limits.py")
    args.out.write_text(json.dumps(dict(observations=rows, memory_cap_bytes=MEMORY_BYTES,
        source_sha256={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in paths},
        authority="none"), indent=2) + "\n")


if __name__ == "__main__":
    main()
