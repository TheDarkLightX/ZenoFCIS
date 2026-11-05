"""Source-bound adapter controls. GameTests require a shared execution lane."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

import app_effects
import behavior
import refund_recovery as recovery
import results


def inputs(empty=False):
    source = (recovery.ROOT / "examples/zal-apps/refund/model.zal").read_text()
    binding_text = (recovery.ROOT / "examples/zal-apps/refund/binding.json").read_text()
    binding = json.loads(binding_text)
    if empty:
        source = source.replace("initial requested;", "initial draft;")
        binding["model_revision"] = app_effects.parse(source)[-1]
    return source, json.dumps(binding) if empty else binding_text


def mutate(adapter, control):
    """Regenerate the producer artifact identity. No reference validator data is used."""
    a = adapter.wire()
    if control == "A1":
        a["cases"] = [c for c in a["cases"] if c["amount"] != 2]
        a["coverage"]["eligible_starts"] = [results.digest(c["source_tuple"]) for c in a["cases"]]
    else:
        c = a["cases"][1 if control == "A6" else 0]
        if control == "A2":
            c["model"] = "\n".join(line for line in c["model"].splitlines() if "queued + applied" not in line) + "\n"
            c["relation"] = [e for e in c["relation"] if e[:2] != ["queued", "applied"]]
            next(v for v in c["profile"]["states"] if v["state"] == "queued")["events"].remove("applied")
        elif control == "A3":
            for v in c["profile"]["states"]:
                if v["state"].startswith("unknown"):
                    v["owner"] = 1
        elif control == "A4":
            c["model"] = c["model"].replace("events ", "events fresh, ")
            for s in ("unknown0", "unknown1"):
                c["model"] += f"rule fresh_{s}: {s} + fresh [true] -> accept duplicate;\n"
                c["relation"].append([s, "fresh", "duplicate"])
                next(v for v in c["profile"]["states"] if v["state"] == s)["events"].append("fresh")
            c["profile"]["costs"].append(dict(event="fresh", units=0))
        elif control == "A5":
            for v in c["profile"]["states"]:
                if v["state"].startswith("unknown"):
                    v["observation"] = v["state"]
        elif control == "A6":
            c["payment"]["channel"] = "audit"
        elif control == "A7":
            c["identity"]["delivery_id"] = "fresh delivery ID"
        elif control == "A8":
            c["step_count"]["synthetic_response"] = 1
        else:
            raise AssertionError(control)
        c["profile"]["model_revision"] = behavior.parse(c["model"]).revision
        events = set(behavior.parse(c["model"]).events)
        c["excluded_events"] = [dict(state=v["state"], events=sorted(events-set(v["events"])))
                                for v in sorted(c["profile"]["states"], key=lambda x: x["state"])]
    return results.Record.of(a)


class AdapterTests(unittest.TestCase):
    def test_full_source_and_independent_mutations(self):
        source, binding = inputs()
        for control, obligation in [("A0", "validate"), ("A1", "coverage"), ("A2", "successors"),
                ("A3", "owners"), ("A4", "actions"), ("A5", "observations"), ("A6", "emission"),
                ("A7", "identity"), ("A8", "step_count")]:
            q = recovery.question(receiver="N" if control in ("A2", "A5") else "D")
            a = recovery.produce(source, binding, q)
            self.assertEqual(len(a.wire()["table"]), 144)
            self.assertEqual(len(a.wire()["reachable"]), 4)
            if control != "A0":
                a = mutate(a, control)
            v = recovery.validate(source, binding, q, a).wire()
            self.assertEqual(v["obligation"], "adapter." + obligation, (control, v))
            self.assertEqual(v["accepted"], control == "A0")

    def test_empty_source(self):
        source, binding = inputs(True)
        self.assertEqual(results.digest(source.encode()), "b7cdfdc606479f3b3a147799979c284cd551aa3f74aa93f0d218791a21cbabf9")
        q = recovery.question(receiver="D")
        a = recovery.produce(source, binding, q)
        v = recovery.validate(source, binding, q, a)
        self.assertTrue(v.wire()["accepted"], v.wire())
        self.assertEqual(recovery.close_parent(a, v, []).wire()["result"], "holds-vacuously")


class GameTests(unittest.TestCase):
    def test_registered_answers_and_valid_child_bypass(self):
        out = Path(tempfile.mkdtemp(prefix="adapter-step2-", dir=os.environ["TMPDIR"]))
        source, binding = inputs()
        summary = []
        for receiver in ("D", "N"):
            q = recovery.question(receiver=receiver)
            a = recovery.produce(source, binding, q)
            v = recovery.validate(source, binding, q, a)
            children = recovery.check_children(a, out / receiver, limits=recovery.LEGACY_LIMITS.wire(), seconds=recovery.SOLVER_SECONDS)
            answer = recovery.close_parent(a, v, children).wire()
            self.assertEqual(answer["result"], "holds" if receiver == "D" else "refuted")
            self.assertEqual(recovery.close_parent(a, None, children).wire()["attempt_status"], "unresolved dependency")
            summary.append(dict(receiver=receiver, amounts=[c["amount"] for c in children], result=answer["result"]))
        for control in ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8"):
            q = recovery.question(receiver="N" if control in ("A2", "A5") else "D")
            a = mutate(recovery.produce(source, binding, q), control)
            v = recovery.validate(source, binding, q, a)
            children = recovery.check_children(a, out / control, limits=recovery.LEGACY_LIMITS.wire(), seconds=recovery.SOLVER_SECONDS)
            if control == "A2":
                self.assertEqual(children[0]["report"]["status"], "CHECKED")
            parent = recovery.close_parent(a, v, children).wire()
            self.assertEqual(parent["result"], "unknown")
            self.assertEqual(parent["attempt_status"], "missing obligation" if control in ("A1", "A2") else "unresolved dependency")
            summary.append(dict(control=control, validation=v.wire(), parent=parent["result"]))
        (out / "summary.json").write_bytes(results.encode(summary))
        print("Adapter evidence:", out)


if __name__ == "__main__":
    unittest.main()
