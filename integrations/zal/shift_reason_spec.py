"""Frozen specification bytes and deterministic certificate presentation.

This module contains no core minimisation, fibre classification, obstruction
decision or region growth. Shared operations are parsing, interpretation,
scope identity and serialization of the card's own semantics.
"""
from copy import deepcopy
from dataclasses import dataclass
import math
import json
import json_numbers
from pathlib import Path
import tempfile
from types import MappingProxyType

import finite_program as program
import problem_card
from finite_evidence import read_bytes, sha
from zal_notation.core import canonical, digest, keys, loads, need

PROFILE = 'zal/shift-reason/1'
HARD = ('K1', 'K2', 'K3', 'K4')
MEMORY_KIND = {'K1': 'counterexample', 'K2': 'impossibility',
               'K3': 'impossibility', 'K4': 'counterexample'}
CONTEXT_FIELDS = frozenset({'candidate', 'candidate_sha256', 'frozen', 'scope'})
RECORD_FIELDS = {'schema', 'kind', 'candidate', 'candidate_sha256', 'frozen',
                 'scope', 'certificate', 'certificate_sha256', 'id'}
# These fields define source meaning; paths locate bytes and are not semantics.
SOURCE_SEMANTICS = ('kind', 'syntax', 'accepting_output')
# The existing zal_notation.core._bounded string limit, unchanged. Chunking
# transports frozen file bytes without enlarging that shared JSON profile.
FROZEN_TEXT_CHUNK_CHARACTERS = 16000


def value(text):
    """Decode only an interpreter-created canonical finite value."""
    return json.loads(text, **json_numbers.hooks(json_numbers.raising(ValueError)))


def freeze(verified):
    def chunks(raw):
        text = raw.decode('utf-8')
        return [text[i:i + FROZEN_TEXT_CHUNK_CHARACTERS]
                for i in range(0, len(text), FROZEN_TEXT_CHUNK_CHARACTERS)]
    return {side: [chunks(raw) for _, raw in verified[side][1]] for side in ('source', 'target')}


def frozen_relations(document, frozen, meter, cache=None):
    """Interpret pinned bytes, including after their original paths change.

    Model/export snapshots are placed in exclusive temporary storage solely
    to use the card interpreter's existing file API. No supplied relation is
    admitted as an interpreted answer table. Completed immutable relations
    may be reused within the caller's invocation, keyed by all semantic bytes.
    """
    import shift_check
    import table_export
    keys(frozen, {'source', 'target'}, where='reason frozen endpoints')
    result = []
    for side in ('source', 'target'):
        ref = document[side]
        files = frozen[side]
        need(type(files) is list and all(type(chunks) is list and bool(chunks)
             and all(type(text) is str for text in chunks) for chunks in files), 'reason-frozen-bytes')
        texts = [''.join(chunks) for chunks in files]
        cache_key = (canonical(ref), canonical(texts))
        if cache is not None and cache_key in cache:
            meter.charge()
            result.append(cache[cache_key])
            continue
        if ref['kind'] == 'problem-card':
            need(len(texts) == 1 and sha(texts[0].encode()) == ref['sha256'], 'reason-frozen-sha256: ' + side)
            admitted = problem_card.admit(loads(texts[0]))
            meter.charge()
            relation = problem_card.interpret(admitted, meter)
            need(not relation.faults, 'reason-frozen-predicate-fault: ' + side)
        else:
            need(ref['kind'] in {'zal-model', 'zal-export'}, 'reason-unsupported-endpoint: ' + side)
            with tempfile.TemporaryDirectory(prefix='zal-reason-spec-') as folder:
                root = Path(folder)
                reference = deepcopy(ref)
                if ref['kind'] == 'zal-model':
                    need(len(texts) == 1, 'reason-frozen-model-files')
                    reference['path'] = 'model.zal'
                    (root / 'model.zal').write_text(texts[0])
                else:
                    need(len(texts) == len(table_export.EXPORT_FILES) + 1, 'reason-frozen-export-files')
                    reference.update(path='export', model_source='model.zal')
                    (root / 'model.zal').write_text(texts[0])
                    for filename, text in zip(table_export.EXPORT_FILES, texts[1:]):
                        path = root / 'export' / filename
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(text)
                relation, _ = shift_check.statement(reference, root, meter)
        if cache is not None:
            cache[cache_key] = relation
        result.append(relation)
    return tuple(result)


@dataclass(frozen=True)
class Context:
    document: str
    frozen: str
    source: problem_card.Relation
    target: problem_card.Relation
    encoder: tuple
    decoder: tuple | None
    interface: str | None
    steps: int
    required: frozenset
    source_rows: object
    target_rows: object
    source_universe: frozenset
    target_universe: frozenset


def context(document, frozen, meter, cache=None):
    import shift_check
    canonical(document)
    keys(document, {'schema', 'source', 'target', 'encoder', 'required', 'strength', 'semantic_bound'},
         {'decoder', 'id'}, where='reason candidate')
    need(document['schema'] == shift_check.PROFILE, 'reason-candidate-schema')
    need(document['strength'] in shift_check.STRENGTH, 'reason-candidate-strength')
    required = document['required']
    need(type(required) is list and all(type(o) is str and o in shift_check.OBLIGATIONS for o in required)
         and len(set(required)) == len(required), 'reason-candidate-obligations')
    required = frozenset(required) | shift_check.STRENGTH[document['strength']]
    need('C1' not in required or 'decoder' in document, 'C1 requires a decoder')
    for side in ('source', 'target'):
        keys(document[side], {'kind', 'path', 'sha256'},
             {'syntax', 'model_source', 'accepting_output'}, where=side)
        if 'C2' in required and document[side]['kind'] in {'zal-model', 'zal-export'}:
            need('accepting_output' in document[side], side + ': functional existence claim requires an accepting-output predicate')
    steps = program.bound(document['semantic_bound'])
    encoder = program.compile_program(document['encoder'], {'x'})
    decoder = interface = None
    if 'decoder' in document:
        keys(document['decoder'], {'interface', 'program'}, where='decoder')
        interface = document['decoder']['interface']
        need(interface in {"g: D x Y' -> Y", "g: Y' -> Y"}, 'unsupported decoder interface')
        decoder = program.compile_program(document['decoder']['program'],
                                          {'x', 'z'} if interface == "g: D x Y' -> Y" else {'z'})
    source, target = frozen_relations(document, frozen, meter, cache)
    return Context(canonical(document), canonical(frozen), source, target, encoder,
                   decoder, interface, steps, required,
                   MappingProxyType(dict(zip(source.inputs, source.answers))),
                   MappingProxyType(dict(zip(target.inputs, target.answers))),
                   frozenset(source.universe), frozenset(target.universe))


def scope(document, frozen, target):
    import shift_check
    ref = document['source']
    card_id = loads(''.join(frozen['source'][0]))['id'] if ref['kind'] == 'problem-card' else ref['path']
    return {'card_id': card_id, 'card_sha256': ref['sha256'],
            'source_semantics': {k: deepcopy(ref[k]) for k in SOURCE_SEMANTICS if k in ref},
            'decoder_id': digest(document.get('decoder')),
            'target_answer_universe': [value(z) for z in target.universe],
            'required_obligations': sorted(frozenset(document['required']) | shift_check.STRENGTH[document['strength']]),
            'semantic_bound': deepcopy(document['semantic_bound']),
            'judge_build': shift_check.identity(witness_mode='reasons')}


def mismatch(expected, actual):
    for field in expected:
        if field not in actual or canonical(expected[field]) != canonical(actual[field]):
            return field
    if set(actual) != set(expected):
        return 'fields'
    return None


def record(kind, certificate, document, frozen, reason_scope):
    body = {'schema': PROFILE, 'kind': kind, 'candidate': deepcopy(document),
            'candidate_sha256': digest(document), 'frozen': deepcopy(frozen),
            'scope': deepcopy(reason_scope), 'certificate': deepcopy(certificate),
            'certificate_sha256': digest(certificate)}
    return {**body, 'id': digest(body)}


def coordinates(source):
    """Declared finite coordinate orders, with named or indexed coordinates.

    Each axis follows its first occurrence in the interpreter's declared
    domain enumeration. Canonical values distinguish Boolean and integer
    coordinates. The complete Cartesian-product check is a domain-format
    check, without classifying a failure or choosing a region.
    """
    values = [value(x) for x in source.inputs]
    need(bool(values), 'K4-requires-coordinate-tuples')
    first = values[0]
    named = type(first) is dict
    need(named or type(first) is list, 'K4-requires-coordinate-tuples')
    names = sorted(first) if named else list(range(len(first)))
    axes, indexes, points = [[] for _ in names], [{} for _ in names], []
    for item in values:
        need(type(item) is type(first) and (sorted(item) == names if named else len(item) == len(names)),
             'K4-requires-coordinate-tuples')
        point = []
        for i, coordinate in enumerate(names):
            text = canonical(item[coordinate])
            if text not in indexes[i]:
                indexes[i][text] = len(axes[i])
                axes[i].append(deepcopy(item[coordinate]))
            point.append(indexes[i][text])
        points.append(tuple(point))
    need(len(set(points)) == math.prod(len(axis) for axis in axes),
         'K4-requires-rectangular-coordinate-domain')
    return names, points, axes


def render(row):
    """The sole reason text: a fixed phrase and the canonical certificate."""
    certificate = row['certificate']
    phrases = {'K1': 'candidate fails at this witness',
               'K2': 'these merged inputs have no common permitted target option',
               'K3': 'this input has no permitted target option',
               'K4': 'candidate fails this obligation throughout this maximal box'}
    return row['kind'] + ': ' + phrases[row['kind']] + '; certificate=' + canonical(certificate)


def split_record(row):
    """Lossless transport factorisation, with no decision or authority flag."""
    return ({k: deepcopy(row[k]) for k in CONTEXT_FIELDS},
            {k: deepcopy(v) for k, v in row.items() if k not in CONTEXT_FIELDS})


def expand_report(report):
    rows = report.get('records', [])
    if not rows:
        return []
    common = report.get('context')
    need(type(common) is dict and set(common) == CONTEXT_FIELDS, 'reason-report-context')
    expanded = []
    for row in rows:
        need(type(row) is dict and not (set(row) & CONTEXT_FIELDS), 'reason-report-repeated-context')
        expanded.append({**deepcopy(common), **deepcopy(row)})
    return expanded
