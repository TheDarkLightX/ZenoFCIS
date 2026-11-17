"""Exhaustive tiny-domain differential using only production ZAL decisions.

Generate every binary source relation, every binary input-aware decoder map,
and the six distinct supported obligation sets. A constant original encoder
exposes family obstructions. For each scope that yields K2/K3 records, test
all binary target relations and encoders against the full production judge.
"""
from collections import Counter
from copy import deepcopy
import itertools
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'integrations/zal'))
import shift_check as judge
import shift_reason_check as checker
import shift_reason_spec as spec
import shift_reason_store as store
from finite_evidence import sha
from test_shift_check import BUDGET, expr, problem
from test_shift_fibres import expression_nodes
from zal_notation.core import canonical

from shift_witness_qa import check_machine, MIN_FREE_BYTES
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, required=True)
args = parser.parse_args()
check_machine()
OUT = args.out
OUT.mkdir(exist_ok=False)
DOMAIN = (0, 1)  # The complete declared int 0..=1 type, not a search cutoff.
RELATIONS = tuple(itertools.product((False, True), repeat=len(DOMAIN)**2))
DECODERS = tuple(itertools.product(DOMAIN, repeat=len(DOMAIN)**2))
ENCODERS = tuple(itertools.product(DOMAIN, repeat=len(DOMAIN)))
OBLIGATIONS = tuple((strength, required) for strength in ('sound-for-yes', 'sound-for-no', 'exact')
                    for required in ([], ['nonvacuity']))
REGISTERED_ORIGIN_SCOPES = 1536  # The review's complete binary origin domain.
REGISTERED_APPLICATION_CANDIDATES = 30464  # The registered applicable binary population.
start = time.monotonic()
counts = Counter({'hit_disagreements': 0, 'Found_candidates_pruned': 0})
build = judge.identity(witness_mode='reasons')
plan = {'command': sys.argv, 'cwd': os.getcwd(), 'affinity': sorted(os.sched_getaffinity(0)),
        'driver_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'domain': list(DOMAIN), 'source_relations': len(RELATIONS), 'decoder_maps': len(DECODERS),
        'obligation_sets': len(OBLIGATIONS), 'origin_scopes': len(RELATIONS)*len(DECODERS)*len(OBLIGATIONS),
        'target_relations_per_applicable_scope': len(RELATIONS), 'encoders_per_target': len(ENCODERS),
        'budget_work': BUDGET, 'budget_source': 'Existing test_shift_check.BUDGET; semantic steps derive from AST node counts',
        'claim': 'For generated well-formed binary cards, every returned prefilter hit has full-judge status Refuted',
        'exclusions': 'Larger domains, model/export endpoints, semantic faults, concurrent or private-method mutation',
        'judge_build': build}
(OUT / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')

def guard(label):
    check_machine()
    df = subprocess.run(['df', '-B1G', '--output=avail', '/'], capture_output=True, text=True, check=True)
    disk = os.statvfs('/')
    free = disk.f_bavail * disk.f_frsize
    with (OUT / 'disk.jsonl').open('a') as stream:
        stream.write(json.dumps({'label': label, 'df': df.stdout, 'free_bytes': free}) + '\n')
    if free < MIN_FREE_BYTES:
        raise RuntimeError('STOP: below 6 GiB')

def relation_card(bits):
    terms = [['and', ['eq', ['var', 'x'], ['const', x]], ['eq', ['var', 'y'], ['const', y]]]
             for (x, y), bit in zip(itertools.product(DOMAIN, repeat=2), bits) if bit]
    term = ['or', *terms]
    card = problem(term, input_type='int 0..=1', answer_type='int 0..=1')
    card['semantic_bound'] = {'steps': expression_nodes(term), 'reason': 'Syntactic node count of eager scalar relation'}
    return canonical(card)

def decoder_term(outputs):
    # Table rows are a complete function of (x,z), encoded as scalar ifs.
    return ['if', ['eq', ['var', 'x'], ['const', 0]],
            ['if', ['eq', ['var', 'z'], ['const', 0]], ['const', outputs[0]], ['const', outputs[1]]],
            ['if', ['eq', ['var', 'z'], ['const', 0]], ['const', outputs[2]], ['const', outputs[3]]]]

def encoder_term(outputs):
    return ['if', ['eq', ['var', 'x'], ['const', 0]], ['const', outputs[0]], ['const', outputs[1]]]

target_texts = [relation_card(bits) for bits in RELATIONS]
origin_target_text = relation_card((True, False, True, False))
with (OUT / 'progress.jsonl').open('w') as progress:
    for source_index, source_bits in enumerate(RELATIONS):
        guard('source-relation-' + str(source_index))
        root = OUT / ('source-' + str(source_index))
        root.mkdir()
        source_text = relation_card(source_bits)
        (root / 'source.json').write_text(source_text)
        for decoder_index, outputs in enumerate(DECODERS):
            term = decoder_term(outputs)
            for obligation_index, (strength, required) in enumerate(OBLIGATIONS):
                (root / 'target.json').write_text(origin_target_text)
                document = {'schema': judge.PROFILE,
                            'source': {'kind': 'problem-card', 'path': 'source.json', 'sha256': sha(source_text.encode())},
                            'target': {'kind': 'problem-card', 'path': 'target.json', 'sha256': sha(origin_target_text.encode())},
                            'encoder': expr(['const', 0]),
                            'decoder': {'interface': "g: D x Y' -> Y", 'program': expr(term)},
                            'strength': strength, 'required': required,
                            'semantic_bound': {'steps': expression_nodes(term),
                                               'reason': 'Decoder AST node count bounds each scalar program evaluation'}}
                result = judge.check(document, base=root, budget_work=BUDGET, witness_mode='reasons')
                counts['origin_scopes'] += 1
                emitted = spec.expand_report(result['evidence_card']['evidence']['reason_report'])
                checker.validate_many(emitted, budget_work=BUDGET)
                counts['origin_certificates_rechecked'] += len(emitted)
                rules = [row for row in emitted if row['kind'] in {'K2', 'K3'}]
                if not rules:
                    counts['scopes_without_family_rule'] += 1
                    continue
                counts['scopes_with_family_rule'] += 1
                session = store.Session(root / ('rules-' + str(decoder_index) + '-' + str(obligation_index) + '.jsonl'),
                                        budget_work=BUDGET)
                session.admit_many(rules)
                cache = {}  # Filled solely by the production judge with interpreted immutable tables.
                for target_index, target_text in enumerate(target_texts):
                    (root / 'target.json').write_text(target_text)
                    document['target']['sha256'] = sha(target_text.encode())
                    for encoding in ENCODERS:
                        document['encoder'] = expr(encoder_term(encoding))
                        hit = session.prefilter(document, base=root, budget_work=BUDGET, enabled=True)
                        # First mode, named: this differential must not follow the judge's 2.8 default.
                        full = judge.check(document, base=root, budget_work=BUDGET, _cache=cache, witness_mode='first')
                        counts['application_candidates'] += 1
                        counts['full_' + full['status']] += 1
                        if hit is not None:
                            counts['hits_' + hit['kind']] += 1
                            if full['status'] != 'Refuted':
                                counts['hit_disagreements'] += 1
                                counts['Found_candidates_pruned'] += int(full['status'] == 'Found')
                                failure = {'source_index': source_index, 'decoder_index': decoder_index,
                                           'obligation_index': obligation_index, 'target_index': target_index,
                                           'encoder': list(encoding), 'document': document, 'hit': hit, 'full_judge': full}
                                (OUT / 'FAILURE.json').write_text(json.dumps(failure, indent=2) + '\n')
                                raise AssertionError('PREFILTER/FULL-JUDGE DISAGREEMENT')
                (OUT / 'counts.json').write_text(json.dumps(counts, indent=2) + '\n')
        update = {'source_relation_complete': source_index, 'counts': dict(counts), 'seconds': time.monotonic()-start}
        progress.write(json.dumps(update) + '\n'); progress.flush()
        print(json.dumps(update), flush=True)
assert counts['origin_scopes'] == plan['origin_scopes'] == REGISTERED_ORIGIN_SCOPES
assert counts['application_candidates'] == REGISTERED_APPLICATION_CANDIDATES
assert judge.identity(witness_mode='reasons') == build
summary = {'complete': True, 'counts': dict(counts), 'seconds': time.monotonic()-start, 'judge_build': build}
(OUT / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary), flush=True)
