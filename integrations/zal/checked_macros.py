"""Digest-bound display of ordered finite macros; no equivalence judgment."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sys

from zal_notation import core
from zal_notation.abstractions import make_entry
from zal_notation.builtin import generic_pack, model, term
from zal_notation.sharing import make_context, make_discussion

INTERPRETATION = "zal/finite-macro-display/1"
# Match the admitted representation's parameter/result and surface ceilings.
MAX_PORTS = 4
MAX_SURFACE = 256
# The native package and receipt doors have the same byte ceilings.
MAX_PACKAGE_BYTES = 64 * 1024
MAX_RECEIPT_BYTES = 4 * MAX_PACKAGE_BYTES
INT = {"kind": "Int", "min": str(-(2**127)), "max": str(2**127 - 1)}
BOOL = {"kind": "Bool"}
READINGS = {
    "eager-or": (
        "Negate a, then b, conjoin those results, then negate that result",
        [BOOL, BOOL], [BOOL], [["Not", 0], ["Not", 1], ["And", 2, 3], ["Not", 4]], [3]),
    "guarded-inequality": (
        "Compare a and b for equality, negate that result, then conjoin guard with it",
        [INT, INT, BOOL], [BOOL], [["Eq", 0, 1], ["Not", 3], ["And", 2, 4]], [2]),
    "ordered-sum-difference": (
        "Compute the sum of a and b, then their difference; refuse on the first overflow",
        [INT, INT], [INT, INT], [["Add", 0, 1], ["Sub", 0, 1]], [0, 1]),
}


def native_bytes(value):
    """Rust transform canonical JSON includes one terminal newline."""
    return (core.canonical(value) + "\n").encode("utf-8")


def entry_digest(definition):
    return hashlib.sha256(native_bytes(definition)).hexdigest()


def _reading(definition):
    core.need(type(definition) is dict and definition.get("name") in READINGS,
              "display requires a reviewed entry")
    sentence, parameters, results, body, roots = READINGS[definition["name"]]
    core.need(definition.get("profile") == "zeno-fcis/finite-i128/1"
              and definition.get("parameters") == parameters
              and definition.get("results") == results
              and definition.get("body") == body and definition.get("roots") == roots,
              "reading does not describe this exact ordered definition")
    core.need(definition.get("precondition") == "parameter-domains"
              and definition.get("frame") == {"writes": [], "effects": [], "private_locals": []}
              and definition.get("bounds") == {"steps": len(body), "template_locals": len(body)},
              "reading has different conditions or bounds")
    return sentence


def _arguments(arguments, arity):
    core.need(type(arguments) is list and len(arguments) == arity <= MAX_PORTS,
              "wrong argument count")
    for port in arguments:
        core.need(type(port) is list and len(port) == 2
                  and all(type(n) is int for n in port)
                  and 0 <= port[0] < MAX_SURFACE and 0 <= port[1] < MAX_PORTS,
                  "invalid argument port")
    # Actual earlier-reference, port availability and type checks are native.
    return arguments


def render_call(definition, arguments):
    sentence = _reading(definition)
    _arguments(arguments, len(definition["parameters"]))
    return f"{sentence}. Entry {entry_digest(definition)}; arguments {core.canonical(arguments)}."


def grammar():
    return {"schema": "zal.grammar/1", "id": INTERPRETATION, "version": 1,
            "kind": "term", "root": "Call", "constructors": {
                "Call": {"result": "Call", "fields": {"entry_digest": "str", "arguments": "str"},
                         "children": []}}}


def parse_call(source, definition):
    core.need(type(source) is str and len(source.encode("utf-8")) <= MAX_PACKAGE_BYTES,
              "invalid call text")
    match = re.fullmatch(r".+\. Entry ([0-9a-f]{64}); arguments (\[.*\])\.", source)
    core.need(match is not None and match[1] == entry_digest(definition), "stale entry binding")
    arguments = core.loads('{"arguments":' + match[2] + '}')["arguments"]
    core.need(source == render_call(definition, arguments), "altered reading or noncanonical arguments")
    return model(grammar(), term("Call", entry_digest=match[1], arguments=core.canonical(arguments)))


def register(registry, definition):
    """Explicit host registration for this definition; supplies no evaluator."""
    _reading(definition)
    pinned = deepcopy(definition)
    identifier = INTERPRETATION + "/" + entry_digest(pinned)
    registry.register_parser(identifier, lambda source: parse_call(source, pinned))
    return identifier


def display(definition, receipt_bytes, expected_receipt_sha256, arguments):
    core.need(len(receipt_bytes) <= MAX_RECEIPT_BYTES, "receipt byte limit")
    core.need(hashlib.sha256(receipt_bytes).hexdigest() == expected_receipt_sha256,
              "stale receipt binding")
    receipt = core.loads(receipt_bytes.decode("utf-8"))
    core.need(receipt.get("schema") == "zeno-fcis/macro-receipt/1" and receipt.get("kind") == "entry"
              and receipt.get("definition") == definition
              and receipt.get("entry_sha256") == entry_digest(definition), "entry/receipt mismatch")
    reading = render_call(definition, arguments)
    registry = core.AdapterRegistry()
    adapter = register(registry, definition)
    g = grammar()
    parsed = registry.parse(adapter, reading, g)
    context = make_context(g, parsed, semantics={"profile": INTERPRETATION,
        "parameters": {"definition": deepcopy(definition), "receipt_sha256": expected_receipt_sha256},
        "description": "Digest and port binding only. Native transform check/replay establishes exact expansion."},
        assumptions=["The receipt is supplied evidence; this display has not replayed it.",
                     "The complete definition and its precondition are bound by the entry digest."],
        observation={"id": "exact-call-binding", "description": "Display identity, ordered body and argument ports.",
                     "keeps": ["entry_digest", "arguments"], "omits": ["execution", "equivalence_verdict"]})
    abstraction = make_entry(definition["name"], definition["name"], story=reading,
        purpose="Read and bind an exact ordered representation macro.",
        discussion=make_discussion(context, generic_pack(g), title=definition["name"]),
        requirements=[{"id": "binding", "statement": "The reading parses to this digest and these ports.", "anchors": ["root"]}],
        tags=["finite-macro", "display"])
    return {"schema": "zal.finite-macro-view/1", "interpretation": INTERPRETATION,
            "entry_digest": entry_digest(definition), "receipt_digest": expected_receipt_sha256,
            "reading": reading, "arguments": deepcopy(arguments), "abstraction": abstraction,
            "evidence_status": "supplied; replay with transform replay --macro-package", "authority": "none"}


def _read(path, limit):
    with Path(path).open("rb") as stream:
        data = stream.read(limit + 1)
    core.need(len(data) <= limit, "file byte limit")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", required=True)
    parser.add_argument("--receipt", required=True)
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--arguments", required=True, help="Canonical JSON list of [surface, port] pairs")
    args = parser.parse_args()
    try:
        definition = core.loads(_read(args.entry, MAX_PACKAGE_BYTES).decode("utf-8"))
        arguments = core.loads('{"arguments":' + args.arguments + '}')["arguments"]
        receipt = _read(args.receipt, MAX_RECEIPT_BYTES)
        print(core.canonical(display(definition, receipt, args.receipt_sha256, arguments)))
        return 0
    except (ValueError, OSError) as error:
        print(json.dumps({"status": "refused", "reason": str(error), "authority": "none"}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
