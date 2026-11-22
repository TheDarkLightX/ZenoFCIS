"""The standalone candidate check. Producer modules are never imported here.

Lazy attribute access keeps `import language_verdict` itself free of every
submodule; each name loads only the layer that owns it.
"""

_WIRE = {"Refusal", "Stopped", "require", "agree", "fields", "canonical", "digest",
         "decode", "Reader", "hash_string", "path_parts", "file_bytes", "read_json",
         "publish", "DOCUMENT_BYTES", "JSON_DEPTH"}
_MODEL = {"INTEGER_MIN", "INTEGER_MAX", "KINDS", "SIGNATURES", "SCHEMA", "PROFILE",
          "THEORY", "ORDER", "RESERVED", "NATIVE_RESERVED", "identifier", "integer",
          "domain_values", "rows_for", "body_type", "admit", "children", "call_sites",
          "substitute", "term_size", "term_depth", "native_vocabulary_name"}
_GRAMMAR = {"IssuedGrammar", "expanded", "observation", "nodes", "OPERATIONS"}
_SCALAR = {"scalar_check"}
_JOINT = {"card_check", "card_agrees", "fill", "emitted", "issued_encoder", "read_task"}
_READING = {"check_reading", "reading_check", "definition_record", "reading_candidate"}
_CLI = {"check", "main", "KINDS", "POSITIVE", "STATUSES", "VERDICT_SCHEMA",
        "check_sha256", "loaded_local"}

_EXPORTS = (("wire", _WIRE), ("model", _MODEL), ("grammar", _GRAMMAR),
            ("scalar", _SCALAR), ("joint", _JOINT), ("reading", _READING),
            ("cli", _CLI))


def load_issue(path):
    from .issue import load_issue as _load
    return _load(path)


def __getattr__(name):
    import importlib
    for module, names in _EXPORTS:
        if name in names:
            return getattr(importlib.import_module(f".{module}", __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted({name for _, names in _EXPORTS for name in names} | {"load_issue"})
