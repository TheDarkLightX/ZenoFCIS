"""Allowlist schemas for ZAL user-input JSON and the one iterative validator every file reader uses.

A schema is plain data (dicts, lists, strings and integers), kept once beside the reader of its format. Each
node names one JSON type:

- `{"type": "object", "properties": {KEY: SCHEMA}, "required": [KEY, ...]}`: exactly these keys may occur, the
  required ones must; no other key is admitted unless the format declares `"additional": SCHEMA`. For example,
  the relational bridge dialect declares extension values that it binds into the context identity.
- `{"type": "map", "values": SCHEMA, "keys": STRING_SCHEMA, "max_items": N}`: an object whose keys are data.
- `{"type": "array", "items": SCHEMA, "min_items": N, "max_items": N}` and `{"type": "tuple", "items": [SCHEMA,
  ...]}` (a fixed-length array, position by position).
- `{"type": "string", "enum": [...], "max_length": N, "pattern": REGEX}`, `{"type": "integer", "minimum": N,
  "maximum": N}`, `{"type": "number"}` (an integer or a finite fraction), `{"type": "boolean"}`, `{"type":
  "null"}`.
- `{"type": "json", "max_depth": N}`: any JSON value whose nodes sit at most N levels deep in the document. Only a
  recursive or checker-produced field takes this type, and its N is a measured walker limit recorded beside the
  schema that uses it. `"nonfinite": true` admits overflowed decimals that a caller binds by their raw token.
- `{"any_of": [SCHEMA, ...]}`: alternatives of distinct JSON types, so the value's type selects one without trial.

Every string and object key must be Unicode scalar values (no lone surrogates), and every number must be finite;
the native Rust readers refuse both, and these schemas are the specification their typed decoders match.
Depth counts the root as level 1, so `[]` is depth 1 and the review's 30,000-level array is depth 30,000. A schema
without a `json` node has a finite depth that `max_depth` computes from the schema alone; the validator never walks
deeper than the schema admits, and it uses an explicit stack, not recursion.
"""
from __future__ import annotations

from collections.abc import Mapping
import math
import re

# A refusal shows at most this many characters of user text, as json_numbers.raising does for a lexeme.
SHOWN_CHARS = 40

# A decoded document holds dicts and lists; a reader that validates frozen data (ladder.Context.from_data) passes
# mappings and tuples, which mean the same JSON values.
_KINDS = {"object": Mapping, "map": Mapping, "array": (list, tuple), "tuple": (list, tuple), "string": str,
          "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}
_SCALARS = {str: "string", bool: "boolean", int: "integer", float: "number", type(None): "null"}
_SURROGATE = re.compile("[\ud800-\udfff]")


def _shown(text):
    text = str(text)
    return text if len(text) <= SHOWN_CHARS else text[:SHOWN_CHARS] + "..."


def _path(parts):
    out = "$"
    for part in parts:
        out += f"[{part}]" if type(part) is int else "." + _shown(part)
    return out


def _json_type(value):
    if isinstance(value, Mapping):
        return "object"
    if isinstance(value, (list, tuple)):
        return "array"
    return _SCALARS.get(type(value))


def _alternative(schema, value):
    """The any_of alternative whose type admits value; None when none does."""
    kind = _json_type(value)
    for option in schema["any_of"]:
        expected = option.get("type")
        if expected == "json" or expected == kind or (expected in {"object", "map"} and kind == "object") or \
                (expected in {"array", "tuple"} and kind == "array") or (expected == "number" and kind == "integer"):
            return option
    return None


def check_schema(schema):
    """Raise TypeError for a malformed schema definition; schemas are repository data, not user input."""
    stack = [schema]
    while stack:
        node = stack.pop()
        if type(node) is not dict:
            raise TypeError("schema node must be a dict")
        if "any_of" in node:
            kinds = [option.get("type") for option in node["any_of"]]
            groups = [{"object": "object", "map": "object", "array": "array", "tuple": "array",
                       "number": "number", "integer": "number"}.get(kind, kind) for kind in kinds]
            if set(node) != {"any_of"} or len(set(groups)) != len(groups) or "json" in kinds:
                raise TypeError("any_of alternatives need distinct JSON types")
            stack.extend(node["any_of"])
            continue
        kind = node.get("type")
        if kind != "json" and kind not in _KINDS:
            raise TypeError(f"unknown schema type {kind!r}")
        if kind == "json" and (type(node.get("max_depth")) is not int or node["max_depth"] < 1):
            raise TypeError("a json node needs a measured positive max_depth")
        if kind == "object":
            if not set(node.get("required", ())) <= set(node["properties"]):
                raise TypeError("required keys must be declared properties")
            stack.extend(node["properties"].values())
            if "additional" in node:
                stack.append(node["additional"])
        elif kind == "map":
            stack.append(node["values"])
            if "keys" in node:
                stack.append(node["keys"])
        elif kind == "array":
            stack.append(node["items"])
        elif kind == "tuple":
            stack.extend(node["items"])
    return schema


def max_depth(schema):
    """The deepest level a document admitted by schema can reach; json nodes contribute their measured bound."""
    deepest = 0
    stack = [(schema, 1)]
    while stack:
        node, depth = stack.pop()
        if "any_of" in node:
            stack.extend((option, depth) for option in node["any_of"])
            continue
        kind = node["type"]
        if kind == "json":
            deepest = max(deepest, node["max_depth"])
        elif kind == "object":
            deepest = max(deepest, depth)
            stack.extend((child, depth + 1) for child in [*node["properties"].values(), *(
                [node["additional"]] if "additional" in node else [])])
        elif kind == "map":
            deepest = max(deepest, depth)
            stack.append((node["values"], depth + 1))
        elif kind == "array":
            deepest = max(deepest, depth)
            stack.append((node["items"], depth + 1))
        elif kind == "tuple":
            deepest = max(deepest, depth)
            stack.extend((child, depth + 1) for child in node["items"])
        else:
            deepest = max(deepest, depth)
    return deepest


def _scalar(value, path, refuse, nonfinite=False):
    if type(value) is str and _SURROGATE.search(value):
        refuse(f"{_path(path)}: string contains a lone surrogate")
    if type(value) is float and not math.isfinite(value) and not nonfinite:
        refuse(f"{_path(path)}: number is not finite")


def _free(value, path, depth, limit, refuse, nonfinite=False):
    """Check a free-form JSON value iteratively: depth within limit, scalar spellings admissible."""
    stack = [(value, depth)]
    while stack:
        item, level = stack.pop()
        if level > limit:
            refuse(f"{_path(path)}: JSON nests deeper than {limit} levels")
        if isinstance(item, Mapping):
            for key, child in item.items():
                if type(key) is not str:
                    refuse(f"{_path(path)}: object key is not a string")
                _scalar(key, path, refuse)
                stack.append((child, level + 1))
        elif isinstance(item, (list, tuple)):
            stack.extend((child, level + 1) for child in item)
        elif _json_type(item) is None:
            refuse(f"{_path(path)}: not a JSON value")
        else:
            _scalar(item, path, refuse, nonfinite)


def validate(value, schema, refuse):
    """Check the whole decoded document against schema before any other code reads it.

    refuse(message) must raise; the reader passes its own refusal type and prefix, so each route keeps its
    documented refusal and exit. Returns value unchanged when it is admitted.
    """
    stack = [(value, schema, (), 1)]
    while stack:
        item, node, path, depth = stack.pop()
        if "any_of" in node:
            chosen = _alternative(node, item)
            if chosen is None:
                refuse(f"{_path(path)}: expected one of {', '.join(o['type'] for o in node['any_of'])}, "
                       f"got {_json_type(item) or 'non-JSON'}")
            node = chosen
        kind = node["type"]
        if kind == "json":
            _free(item, path, depth, node["max_depth"], refuse, node.get("nonfinite", False))
            continue
        python = _KINDS[kind]
        if not isinstance(item, python) or (type(item) is bool and kind in {"integer", "number"}):
            refuse(f"{_path(path)}: expected {kind}, got {_json_type(item) or 'non-JSON'}")
        _scalar(item, path, refuse)
        if kind == "string":
            if "enum" in node and item not in node["enum"]:
                refuse(f"{_path(path)}: {_shown(item)!r} is not an admitted value")
            if "max_length" in node and len(item) > node["max_length"]:
                refuse(f"{_path(path)}: string longer than {node['max_length']} characters")
            if "pattern" in node and not re.fullmatch(node["pattern"], item):
                refuse(f"{_path(path)}: {_shown(item)!r} has an inadmissible spelling")
        elif kind in {"integer", "number"}:
            if "enum" in node and item not in node["enum"]:
                refuse(f"{_path(path)}: {_shown(item)} is not an admitted value")
            if "minimum" in node and item < node["minimum"]:
                refuse(f"{_path(path)}: below {node['minimum']}")
            if "maximum" in node and item > node["maximum"]:
                refuse(f"{_path(path)}: above {node['maximum']}")
        elif kind == "boolean" and "enum" in node and item not in node["enum"]:
            refuse(f"{_path(path)}: {str(item).lower()} is not an admitted value")
        elif kind == "object":
            unknown = sorted(set(item) - set(node["properties"]), key=repr)
            if unknown and "additional" not in node:
                refuse(f"{_path(path)}: unknown key {_shown(unknown[0])!r}")
            missing = [key for key in node.get("required", ()) if key not in item]
            if missing:
                refuse(f"{_path(path)}: missing key {missing[0]!r}")
            for key, child in item.items():
                if type(key) is not str:
                    refuse(f"{_path(path)}: object key is not a string")
                _scalar(key, path, refuse)
                stack.append((child, node["properties"].get(key, node.get("additional")), (*path, key), depth + 1))
        elif kind == "map":
            if "max_items" in node and len(item) > node["max_items"]:
                refuse(f"{_path(path)}: more than {node['max_items']} entries")
            keys = node.get("keys", {"type": "string"})
            for key, child in item.items():
                stack.append((key, keys, (*path, key), depth))
                stack.append((child, node["values"], (*path, key), depth + 1))
        elif kind == "array":
            if len(item) < node.get("min_items", 0):
                refuse(f"{_path(path)}: fewer than {node['min_items']} items")
            if "max_items" in node and len(item) > node["max_items"]:
                refuse(f"{_path(path)}: more than {node['max_items']} items")
            stack.extend((child, node["items"], (*path, index), depth + 1) for index, child in enumerate(item))
        elif kind == "tuple":
            if len(item) != len(node["items"]):
                refuse(f"{_path(path)}: expected exactly {len(node['items'])} items")
            stack.extend((child, sub, (*path, index), depth + 1)
                         for index, (child, sub) in enumerate(zip(item, node["items"])))
    return value


def raising(error_type, prefix=""):
    """A refuse(message) callback that raises error_type(prefix + message)."""
    def refuse(message):
        raise error_type(prefix + message)
    return refuse


# The decoder-limit refusal keeps the wording each reader already pinned ("context: JSON nests too deeply").
NESTS_TOO_DEEPLY = "JSON nests too deeply"


def decode(text, schema, refuse, **loads):
    """json.loads text with the reader's own hooks, then validate it; decoding failures also refuse.

    The C decoder's own nesting limit (about 9,997 levels on Python 3.12.3) raises RecursionError before any schema
    check can run; it becomes the same refusal. Number hooks that raise keep their own error type.
    """
    import json

    try:
        value = json.loads(text, **loads)
    except RecursionError:
        refuse(NESTS_TOO_DEEPLY)
    except json.JSONDecodeError as error:
        refuse(f"$: malformed JSON at line {error.lineno} column {error.colno}")
    except ValueError as error:
        if type(error) is not ValueError:  # A reader's own refusal from a number hook keeps its message.
            raise
        refuse("$: " + _shown(error))  # Python's integer-string conversion limit names no position.
    return validate(value, schema, refuse)


# Common leaf schemas.
STRING = {"type": "string"}
INTEGER = {"type": "integer"}
BOOLEAN = {"type": "boolean"}
NULL = {"type": "null"}
SHA256 = {"type": "string", "pattern": "[0-9a-f]{64}"}


def obj(required, optional=None):
    """An object schema with these required and optional properties; no other key is admitted."""
    properties = {**required, **(optional or {})}
    return {"type": "object", "properties": properties, "required": list(required)}


def array(items, **bounds):
    return {"type": "array", "items": items, **bounds}


def mapping(values, **options):
    return {"type": "map", "values": values, **options}


def nullable(schema):
    return {"any_of": [NULL, schema]}


def enum(*values):
    return {"type": "string", "enum": list(values)}
