#!/usr/bin/env python3
"""Run the frozen shift walkthrough with public CLI commands and compare their packets."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ZAL = Path(__file__).resolve().parents[1] / 'integrations/zal'
FROZEN = 'caf661fc819e0bc1988c5989420174c21a03854c8aee1ad9f54185f75e28d27f'
CONTROLS = '2ba33a4a8a7dd2b96a00b3dea98658d8ff84d9a2b1280209f27e55f341edd31e'
FROZEN_FAMILY_COUNT = 8  # the eight top-level requests registered in the frozen manifest
VERDICT_EXIT = {'Found': 0, 'Refuted': 1, 'Unknown': 2, 'planned': 0}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_packet(packet):
    manifest_path = packet / 'MANIFEST.json'
    control_path = packet / 'CONTROL-SHA256.json'
    require(sha(manifest_path) == FROZEN, 'frozen manifest digest mismatch')
    require(sha(control_path) == CONTROLS, 'supplemental control manifest digest mismatch')
    manifest = read(manifest_path)
    require(manifest['file_count'] == len(manifest['files']), 'frozen manifest member count mismatch')
    pins = manifest['files'] | read(control_path)
    for relative, expected in pins.items():
        member = packet / relative
        require(sha(member) == expected, f'member digest mismatch: {relative}')
    requests = sorted(packet.glob('answer-key/*/request.json'))
    expected = {packet / p for p in manifest['files'] if p.endswith('/request.json') and len(Path(p).parts) == 3}
    require(set(requests) == expected and len(requests) == FROZEN_FAMILY_COUNT,
            'expected exactly the eight frozen top-level requests')
    return requests


def invoke(out, label, tool, args, expected, destination=None, bindings=None):
    command = [sys.executable, '-B', str(ZAL / tool), *map(str, args)]
    time_file = out / (label + '.time')
    with (out / (label + '.stderr')).open('wb') as err:
        process = subprocess.run(['/usr/bin/time', '-q', '-f', '%e %M', '-o', str(time_file), *command],
                                 stdout=subprocess.PIPE, stderr=err)
    (out / (label + '.stdout')).write_bytes(process.stdout)
    require(process.returncode == VERDICT_EXIT[expected] and process.stdout,
            f'{label}: expected {expected}/{VERDICT_EXIT[expected]}, got exit {process.returncode}; see logs')
    result = json.loads(process.stdout)
    require(result['status'] == expected, f'{label}: expected {expected}, got {result["status"]}')
    if destination:
        require(read(destination / 'result.json') == result, f'{label}: stdout differs from result.json')
    seconds, rss = time_file.read_text().split()
    row = {'label': label, 'expected': expected, 'verdict': result['status'], 'exit': process.returncode,
           'bindings': bindings, 'seconds': float(seconds), 'peak_rss_kib': int(rss), 'command': command}
    with (out / 'measurements.jsonl').open('a') as stream:
        stream.write(json.dumps(row) + '\n')
    print(f'{label}: {expected}/{process.returncode}, {seconds}s, {rss} KiB', flush=True)
    return result


def replay_family(out, label, family, *, verdicts):
    result = read(family / 'result.json')
    for instance in result['development'] + result['held_out']:
        verdict = instance['verdict']
        if verdict not in verdicts:
            continue
        binding = instance['bindings']
        key = '-'.join(f'{k}{v}' for k, v in binding.items())
        name = label + '-' + key
        replay_instance(out, name, family / instance['artifacts'], verdict, result['budget_work_per_instance'], binding)


def replay_instance(out, name, path, verdict, budget, binding):
    # The parent family packet supplies the binding and allowance. The concrete
    # packet supplies the files the judge opens.
    packet = out / (name + '-packet')
    packet.mkdir()
    card = read(path / 'card.json')
    files = {'card.json', 'evidence.json', card['source']['path'], card['target']['path']}
    for file in files:
        shutil.copyfile(path / file, packet / file)
    replay = out / (name + '-replay')
    result = invoke(out, name, 'run.py', ['shift-check', packet / 'card.json', '--replay', packet / 'evidence.json',
                                        '--budget-work', budget, '--out', replay], verdict, replay, binding)
    require((path / 'evidence.json').read_bytes() == (replay / 'evidence.json').read_bytes(),
            f'{name}: current evidence bytes differ after relocation and replay')
    return result


def joint(out, label, request, archived):
    plan = invoke(out, label + '-plan', 'shift_joint.py', ['search', request, '--plan'], 'planned')
    destination = out / label
    # These two frozen scopes and the separate 81-table control exceed the registered
    # default literal census. Preserve the archived fold for comparison with the proposal.
    large_negative = label in {'h2-race','h6-laps','h6-census-fold'}
    expected = 'Unknown' if large_negative else archived['status']
    fresh = invoke(out, label, 'shift_joint.py', ['search', request, '--out', destination],
                   expected, destination, sorted(archived['J'] + archived['R'], key=lambda b: b['C']))
    # Search receipts and timings have new source/path identities. Compare the
    # frozen semantic results, bounded counts, choices and binding work.
    if large_negative:
        enum = fresh['enumeration']
        require(archived['status']=='Refuted' and enum['allowance'] < enum['designs'] == plan['flat_designs']
                and enum['designs_checked']==0 and fresh['refutation'] is None
                and fresh['blocked']==['kernel-enumeration-allowance-exceeded'], 'unexpected negative scope')
    for field in ('J', 'R', 'evaluation', 'designs'):
        observed = fresh['proposed_evaluation'] if large_negative and field=='evaluation' else fresh[field]
        require(observed == archived[field], f'{label}: archived {field} differs')
    calls = fresh['judge_calls']
    require(all(calls[key] == count for key, count in archived['judge_calls'].items()),
            f'{label}: archived probe and design-replay counts differ')
    confirmed = int(archived['status'] == 'Refuted')
    require(calls['confirmation_attempts'] == calls['confirmation_instances'] == confirmed and calls['confirmed_witnesses']
            == confirmed and calls['unmeasured_confirmation_instances'] == 0,
            f'{label}: confirmation counts differ')
    allowance = fresh['budget']['confirmation']['budget_work_per_instance']
    require(0 <= calls['confirmation_work'] <= confirmed * allowance, f'{label}: confirmation exceeded its allowance')
    replay_fields = ('design', 'status', 'bindings', 'scope', 'agrees', 'agrees_at_J')
    require(len(fresh['replays']) == len(archived['replays']), f'{label}: replay count differs')
    for index, (old, new) in enumerate(zip(archived['replays'], fresh['replays'])):
        require(all(old[field] == new[field] for field in replay_fields), f'{label}: replay {index} differs')
        if new['status'] == 'Found':
            replay_family(out, f'{label}-design{index}', destination / 'replays' / str(index), verdicts={'Found'})
    if fresh['status'] == 'Refuted':
        refutation = fresh['refutation']
        receipt = Path(refutation['evidence'])
        family = receipt.parents[2]
        probe = read(family / 'result.json')
        binding = refutation['bindings']
        require(binding in fresh['J'] and any(family / r['artifacts'] == receipt.parent
                and r['bindings'] == binding for r in probe['development'] + probe['held_out']),
                f'{label}: witness receipt does not match the reported binding')
        replayed = replay_instance(out, label + '-negative', receipt.parent, 'Refuted',
                                   probe['budget_work_per_instance'], binding)
        detail = replayed['evidence_card']['evidence']
        require(detail['coverage']['work'] == calls['confirmation_work'],
                f'{label}: confirmation work differs after relocation')
        cases = detail['case_report']['cases']
        cell = next(e for e in cases if e['case'] == refutation['case'])
        require(cell['failures'][refutation['obligation']]['first'] == refutation['witness'],
                f'{label}: refutation witness differs after replay')
    return fresh


def check_family(out, label, card, development, held_out, work, rows, expected):
    destination = out / label
    result = invoke(out, label, 'shift_family.py',
                    ['check', card, '--development', development, '--held-out', held_out,
                     '--budget-work', work, '--machine-row-allowance', rows,
                     '--witness-mode', 'first-k', '--witnesses', 1, '--out', destination],
                    'Refuted' if expected else 'Found', destination, read(development)['values'] + read(held_out)['values'])
    require(result['refuted_values'] == expected and not result['unknown_values'],
            f'{label}: expected Refuted at {expected}, got {result["refuted_values"]}; Unknown at {result["unknown_values"]}')
    return result


def heldout(packet, out, requests):
    for request in requests:
        family = request.parent.name
        archived = read(request.parent / 'search/result.json')
        fresh = joint(out, family, request, archived)
        inputs = read(request)
        values = {key: request.parent / path for key, path in inputs['values'].items()}
        work = inputs['budget_work']['value']
        rows = inputs['machine_row_allowance']['value']
        controls = packet / 'controls' / family
        for card in sorted((controls / 'cards').glob('*.json')):
            relocated = relocate_card(card, out, packet, family)
            expected = read(request.parent / 'control-flip.json')['refuted_values']
            check_family(out, card.stem, relocated, values['development'], values['held_out'], work, rows, expected)
        for card in sorted(controls.glob('single-*/instance/card.json')):
            label = card.parent.parent.name
            recorded = read(request.parent / label / 'judge-result.json')
            destination = out / f'{family}-{label}'
            replay = invoke(out, destination.name, 'run.py',
                            ['shift-check', card, '--budget-work', work, '--machine-row-allowance', rows,
                             '--witness-mode', 'first-k', '--witnesses', 1, '--out', destination],
                            recorded['status'], destination, {'C': int(label.split('-C')[1])})
            require(replay['failures'] == recorded['failures'], f'{destination.name}: frozen witnesses differ')
        decoder_controls = request.parent / 'control-decoder-break.json'
        if decoder_controls.is_file():
            check_decoder_controls(out / family, fresh, read(decoder_controls))


def relocate_card(card, out, packet, family):
    document = read(card)
    # The historical controls spelled these two endpoints with archive-local
    # absolute paths. Replace those locators only, and recheck both byte pins.
    for side, path in {'source': packet/'families'/family/'source.zal',
                       'target': packet/'answer-key'/family/'target.zal'}.items():
        require(sha(path) == document[side]['sha256'], f'{card}: {side} does not match frozen bytes')
        document[side]['path'] = str(path)
    result = out / card.name
    result.write_text(json.dumps(document) + '\n')
    return result


def rows(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def check_decoder_controls(search, result, controls):
    decoders = {row['id']: row for row in rows(search / 'decoders.jsonl')}
    negatives = rows(search / 'negatives.jsonl')
    archived_selection = result['designs']['selected']
    for control in controls:
        decoder = control['decoder']
        first = control['first']
        if first is not None:
            require(any(row['scope']['bindings'] == first['bindings']
                        and row['failures'].get(first['obligation'], {}).get('first') == first['witness']
                        and row['choice']['images'] == first['images'] and row['scope']['cell'] == first['cell']
                        and (matches_branch(row, decoders[decoder]) if 'branch' in row['scope']
                             else row['choice']['decoder'] == decoder)
                        for row in negatives), f'{search.name}: missing decoder witness for {decoder}')
        selected = sum(entry['decoder'] == decoder for entry in archived_selection)
        require(bool(selected) == bool(control['surviving_designs']),
                f'{search.name}: decoder {decoder} survival differs')


def matches_branch(row, decoder):
    choices = row['choice']['decoder_choices']
    return bool(choices) and all(decoder['choices'].get(hole) == choice for hole, choice in choices.items())


def census(packet, out):
    family = 'h6-laps'
    root = packet / 'answer-key' / family / 'native81'
    request = root / 'request.json'
    archived = read(root / 'search/result.json')
    fresh = joint(out, 'h6-census-fold', request, archived)
    controls = sorted((packet / 'controls' / family / 'native81/cards').glob('*.json'))
    expected = read(root / 'native81-rows.json')
    require(len(controls) == expected['tables'], 'native census card count differs')
    definitions = read(request)
    axis = fresh['axes'][0]['from']
    fold_counts = fresh['proposed_evaluation']['syntactic_count_by_binding']
    active_positions = {row['bindings']['C']: [expected['keys'].index(key) for key in row['active_keys'][axis]]
                        for row in fold_counts}
    flat_passed = {str(b['C']): 0 for b in expected['J']}
    projected = {b['C']: set() for b in expected['J']}
    for card, recorded in zip(controls, expected['rows']):
        proposal = relocate_card(card, out, packet, family)
        result = check_family(out, card.stem, proposal, root/'development.json', root/'held-out.json',
                              definitions['budget_work']['value'], definitions['machine_row_allowance']['value'],
                              recorded['refuted_values'])
        for instance in result['development'] + result['held_out']:
            if instance['verdict'] == 'Found':
                c = instance['bindings']['C']
                flat_passed[str(c)] += 1
                projected[c].add(tuple(recorded['table'][i] for i in active_positions[c]))
    require(flat_passed == expected['not_refuted_at'], 'native census raw per-binding counts differ from the archive')
    require(all(len(projected[row['bindings']['C']]) == row['count'] for row in fold_counts),
            'native census projected per-binding counts differ from the fold')


def shipped(out):
    root = ZAL / 'examples/shift-families'
    originals = {'identity': [], 'wrong-only-at-4': [{'C': 4}], 'wrong-only-at-21': [{'C': 21}]}
    withdrawal = {**originals, 'pause-class-round-1': [{'C': c} for c in (3, 4, 21)], 'pause-class-round-2': []}
    admissible = {**originals, 'pause-class': [], 'free-balance': [], 'free-balance-guarded': [],
                  'inadmissible-only': [], 'admissible-unreachable': [{'C': c} for c in (1, 2, 3, 4, 21)]}
    for directory, cases in [('withdrawal', withdrawal), ('admissible', admissible)]:
        base = root / directory
        for name, expected in cases.items():
            if directory == 'withdrawal':
                allowance = {'pause-class-round-1': 'pause-class-round-1-allowance',
                             'pause-class-round-2': 'pause-class-allowance'}.get(name, 'allowance')
                limits = read(base / (allowance + '.json'))
            else:
                registration = read(base / 'registration.json')['runs']
                key = ('original-controls' if name in originals else
                       'domain-controls' if name in {'inadmissible-only', 'admissible-unreachable'} else name)
                limits = registration[key]
            label = f'{directory}-{name}'
            check_family(out, label, base / (name + '.json'), base/'development.json', base/'held-out.json',
                         limits['budget_work'], limits['machine_row_allowance'], expected)
            if name in {'pause-class-round-2', 'pause-class', 'free-balance', 'admissible-unreachable'}:
                replay_family(out, label, out / label, verdicts={'Found', 'Refuted'})
    request = ZAL / 'examples/shift-joint/withdrawal/wide/request.json'
    label = 'withdrawal-wide'
    plan = invoke(out, label + '-plan', 'shift_joint.py', ['search', request, '--plan'], 'planned')
    binding_set = sorted(plan['J'] + plan['R'], key=lambda b: b['C'])
    target = out / label
    result = invoke(out, label, 'shift_joint.py', ['search', request, '--out', target],
                    'Found', target, binding_set)
    require(result['J'] == plan['J'] and result['R'] == plan['R'], 'withdrawal-wide: search bindings differ')
    require(len(result['replays']) == 1 and result['replays'][0]['agrees'],
            'withdrawal-wide: expected one selected design to replay at every listed binding')
    replay_family(out, label + '-design0', target / 'replays/0', verdicts={'Found'})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scenario', choices=('preflight', 'heldout', 'census', 'shipped'))
    parser.add_argument('--packet', type=Path)
    parser.add_argument('--out', type=Path)
    options = parser.parse_args()
    try:
        packet = options.packet.resolve() if options.packet else None
        if options.scenario != 'shipped':
            require(packet is not None, '--packet is required')
            requests = validate_packet(packet)
        if options.scenario == 'preflight':
            print('Verified all frozen manifest members, eight requests and supplemental controls.')
            return 0
        require(options.out is not None, '--out is required')
        out = options.out.resolve()
        out.mkdir(parents=True)
        if options.scenario == 'shipped':
            shipped(out)
        elif options.scenario == 'census':
            census(packet, out)
        else:
            heldout(packet, out, requests)
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
