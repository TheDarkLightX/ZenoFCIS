"""Readings of the goal routing ontologies, for people to read and to state requests at a level that suits them.

The workbench routes a request by classifying its ZAL ontology with the bound in-tree frontend (zal_adapter). This
package adds the views of zal_notation.ontology_readings over the same ontologies, with phrases for their names
(goal_vocabulary.json) and closed questions that state a request (goal_questions.json):

- `readings(example_id, source)`: the formula, Precise English, plain reading and diagram of a source, with the
  answers it states and how it routes;
- `compose(example_id, answers)`: the exact ZAL source that a set of answers states, with its readings;
- `from_precise(example_id, text)`: the exact ZAL source that a Precise English text states.

Every source these produce is ordinary ZAL notation. A search parses and classifies it again with the bound
frontend, so a reading or a composed source never decides a route by itself; `route` reports what that check says.
The readings module and these files are not part of the source identity, because nothing they produce is evidence.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import zal_adapter
from zal_notation import ontology_readings
from zal_notation.ontology_cnl import parse_ontology_cnl, render_ontology_cnl

HERE = Path(__file__).resolve().parent
QUESTIONS_SCHEMA = 'zenofcis.workbench-goal-questions/1'


class ReadingError(ValueError):
    """A reading, composition or Precise English text was refused: the request's fault."""


class ReadingUnavailable(RuntimeError):
    """The readings' own data is missing or malformed: the server's fault, never reported as a refusal."""


def _load(name):
    path = HERE / name
    if path.is_symlink() or not path.is_file():
        raise ReadingUnavailable(f'{name} is missing')
    try:
        return json.loads(path.read_text())
    except ValueError as error:
        raise ReadingUnavailable(f'{name} is not valid JSON') from error


def vocabulary():
    return _load('goal_vocabulary.json')


def _example(example_id):
    examples = {item['id']: item for item in zal_adapter.examples()}
    if example_id not in examples:
        raise ReadingError('unknown goal; choose one of ' + ', '.join(examples))
    return examples[example_id]


def template(example_id):
    """The question template of one goal: its registered ontology without the facts the questions state.

    The template is validated here, so question data that forms no valid template (a duplicate id, an option hidden
    inside another) is reported as the readings' own fault, never as a refused request."""
    spec = _load('goal_questions.json')
    if type(spec) is not dict or spec.get('schema') != QUESTIONS_SCHEMA:
        raise ReadingUnavailable('unsupported goal question schema')
    example = _example(example_id)  # an unknown goal is the request's fault
    try:
        base = parse_ontology_cnl(example['zal_source'])
        asked = {fact['id'] for question in spec['questions'] for option in question['options']
                 for fact in option['facts']}
        base['facts'] = [fact for fact in base['facts'] if fact['id'] not in asked]
        value = {'schema': ontology_readings.QUESTIONS_SCHEMA, 'base': base,
                 'questions': copy.deepcopy(spec['questions'])}
        ontology_readings.validate_template(value)
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise ReadingUnavailable(f'goal_questions.json forms no valid question template for {example_id}: '
                                 f'{error}'[:400]) from error
    return value


def route(example_id, source):
    """What the bound routing check says about a source for one goal: routed, or refused with its reason."""
    try:
        contract = zal_adapter.parse_contract(source, example_id)
    except zal_adapter.AdapterError as error:
        return {'goal': example_id, 'status': 'refused', 'reason': str(error)}
    return {'goal': example_id, 'status': 'routed', 'requirements': contract['requirements']}


def _routes(answers):
    """For each registered goal, whether these answers would route there; absence of a route is unknown, not no."""
    found = []
    for goal in zal_adapter.GOALS:
        try:
            source = render_ontology_cnl(ontology_readings.compile_answers(template(goal), answers))
        except ValueError:
            continue
        if route(goal, source)['status'] == 'routed':
            found.append(goal)
    return found


def _refusing(action):
    """Run one request; a malformed or refused input becomes a ReadingError. Any other failure, including a
    KeyError or TypeError from a bug, propagates, so the server reports it as an internal failure."""
    try:
        return action()
    except ReadingUnavailable:
        raise
    except (ValueError, RecursionError) as error:
        raise ReadingError(str(error)) from error


def readings(example_id, source):
    def build():
        document = parse_ontology_cnl(source)
        form = template(example_id)  # outside the try below: a fault in its data is never shown as unanswerable
        try:
            questions = ontology_readings.recover_answers(form, document)
            asked = None
        except ValueError as error:
            questions, asked = None, str(error)
        value = ontology_readings.readings(document, vocabulary())
        value['questions'] = dict(ontology_readings.questions_view(form), answers=questions, unanswerable=asked)
        value['route'] = route(example_id, source)
        return value
    return _refusing(build)


def compose(example_id, answers):
    def build():
        document = ontology_readings.compile_answers(template(example_id), answers)
        source = render_ontology_cnl(document)
        value = readings(example_id, source)
        return {'zal_source': source, 'readings': value, 'routes_to': _routes(answers), 'authority': 'none'}
    return _refusing(build)


def from_precise(example_id, text):
    """The exact source a Precise English text states, read with the phrases of the goal's registered names."""
    def build():
        table = ontology_readings.vocabulary(parse_ontology_cnl(_example(example_id)['zal_source']), vocabulary())
        source = render_ontology_cnl(ontology_readings.parse_precise(text, table))
        return {'zal_source': source, 'readings': readings(example_id, source), 'authority': 'none'}
    return _refusing(build)
