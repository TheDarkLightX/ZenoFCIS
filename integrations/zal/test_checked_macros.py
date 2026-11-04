"""Binding controls for the finite macro display; no execution oracle."""
from copy import deepcopy
import hashlib
import unittest

import checked_macros as m
from zal_notation import core


def definition(name):
    _, parameters, results, body, roots = m.READINGS[name]
    return deepcopy({"name": name, "profile": "zeno-fcis/finite-i128/1", "parameters": parameters,
            "results": results, "body": body, "roots": roots, "precondition": "parameter-domains",
            "frame": {"writes": [], "effects": [], "private_locals": []},
            "bounds": {"steps": len(body), "template_locals": len(body)},
            "witnesses": [["0"] * len(parameters)], "source_spans": [],
            "checker": "zeno-fcis/exact-macro-check/1", "expander": "zeno-fcis/ordered-macro-expander/1"})


class MacroDisplayTests(unittest.TestCase):
    def test_three_readings_and_registered_parser(self):
        for name in m.READINGS:
            d = definition(name)
            arguments = [[i, 0] for i in range(len(d["parameters"]))]
            source = m.render_call(d, arguments)
            registry = core.AdapterRegistry()
            adapter = m.register(registry, d)
            result = registry.parse(adapter, source, m.grammar())
            self.assertEqual(result["body"]["fields"]["entry_digest"], m.entry_digest(d))
            self.assertEqual(result["body"]["fields"]["arguments"], core.canonical(arguments))
            with self.assertRaises(core.NotationError):
                m.parse_call(source.replace("Entry", "entry"), d)
            stale = deepcopy(d)
            stale["witnesses"][0][0] = "1"
            with self.assertRaises(core.NotationError):
                m.parse_call(source, stale)
            d["body"][0][0] = "wrong"
            self.assertEqual(registry.parse(adapter, source, m.grammar()), result)

    def test_receipt_binding_and_honest_evidence_status(self):
        d = definition("ordered-sum-difference")
        # Supplied receipt data can be displayed, never promoted to checked evidence.
        receipt = m.native_bytes({"schema": "zeno-fcis/macro-receipt/1", "kind": "entry",
                                  "entry_sha256": m.entry_digest(d), "definition": d})
        pin = hashlib.sha256(receipt).hexdigest()
        view = m.display(d, receipt, pin, [[0, 0], [1, 0]])
        self.assertEqual(view["authority"], "none")
        self.assertTrue(view["evidence_status"].startswith("supplied;"))
        self.assertEqual(view["abstraction"]["schema"], "zal.abstraction/1")
        with self.assertRaises(core.NotationError):
            m.display(d, receipt + b" ", pin, [[0, 0], [1, 0]])
        with self.assertRaises(core.NotationError):
            m.display(d, receipt, pin, [[True, 0], [1, 0]])
        d["body"][1][0] = "Add"
        with self.assertRaises(core.NotationError):
            m.render_call(d, [[0, 0], [1, 0]])


if __name__ == "__main__":
    unittest.main()
