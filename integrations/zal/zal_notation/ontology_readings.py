"""Readings of an ontology above its exact notation, so a person can read and write at the level that suits them.

The exact controlled English of ontology_cnl.py stays the source of truth: JSON-quoted names, one statement per line
and fixed templates. This module adds views of the same zal.ontology/1 document, from the most compact to the most
familiar:

Formula          description-logic symbols, for a compact technical view (reading only)
Precise English  the same statements in ordinary words: each name is replaced by its phrase from a vocabulary and
                 rules use the variables X, Y, Z. It parses back to the identical document.
Diagram          individuals, their stated and concluded classes, and their links, as nodes and edges (reading only)
Plain            what each individual is, what follows and why, individual by individual (reading only)
Questions        closed questions whose answers add facts to a base ontology. Answers compile to a document, and a
                 document recovers its answers; a document the questions cannot express is refused.

A person can therefore state meaning by answering questions or by writing Precise English, read it back as plain
sentences or a diagram, and still hand over the exact notation the checker uses. A writable view is accepted only
when it parses to exactly one document; a sentence that can be read two ways, or not at all, is refused, never
guessed.

A vocabulary (zal.ontology-vocabulary/1) gives names their phrases. A class phrase is a predicate ("needs a search",
"is a query over a finite sequence"), an individual phrase is a noun phrase ("the request"), and a property phrase
places {subject} and {object} ("{subject} uses {object} as its representation"). A name without a phrase gets one
derived from its spelling, or its quoted name when that would collide. A vocabulary is refused when two names share
a phrase, when one individual phrase begins another, or when a phrase uses a reserved word or a character outside
plain words.

Meaning is compared in a normal form that ignores the order of declarations, statements and guards; equal normal
forms mean the same document meaning in this profile. None of these views adds meaning or authority: classification
stays with ontology.py, and anything not concluded is unknown, not false.
"""
from __future__ import annotations

import copy
import json
import re

from .core import NotationError, canonical, keys, loads, name, need
from .ontology import SCHEMA, classify_ontology, validate_ontology
from .ontology_cnl import parse_ontology_cnl, render_ontology_cnl

VOCABULARY_SCHEMA = "zal.ontology-vocabulary/1"
QUESTIONS_SCHEMA = "zal.ontology-questions/1"
READING_SCHEMA = "zal.ontology-reading/1"
DIAGRAM_SCHEMA = "zal.ontology-diagram/1"
RUNGS = ("formula", "precise", "diagram", "plain", "questions")
VARIABLES = ("X", "Y", "Z", "W", "V", "U", "T", "S", "R")
DECLARATIONS = (("individuals", "Individuals"), ("classes", "Classes"), ("properties", "Properties"))
RESERVED = {"if", "it", "anything", "nothing", "and", "then", "so", "because"}
VERBS = {"needs", "requires", "preserves", "uses", "has", "asks", "works", "returns", "keeps", "contains",
         "includes", "accepts", "rejects", "supports", "depends", "holds", "produces", "reads", "writes", "must",
         "can", "may"}
MAX_PHRASE = 200
_WORD = r"[A-Za-z0-9][A-Za-z0-9'-]*"
_PLAIN = re.compile(rf"{_WORD}(?: {_WORD})*")
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ABSENCE = "Anything not concluded here is unknown, not false."


# ----------------------------------------------------------------------------------------------------- vocabulary

def _words(text):
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).replace("_", " ").replace("-", " ")
    return [word.lower() for word in spaced.split()]


def _quoted(value):
    """A name as a JSON string; braces are escaped so that no quoted name can look like a {placeholder}."""
    return json.dumps(value, ensure_ascii=True).replace("{", "\\u007b").replace("}", "\\u007d")


def _default(kind, value):
    """A phrase from the name's spelling, or the quoted name when the spelling makes no safe phrase."""
    words = _words(value)
    phrase = " ".join(words)
    quoted = _quoted(value)
    if kind == "properties":
        return "{subject} " + (phrase if words and _PLAIN.fullmatch(phrase) else quoted) + " {object}"
    if not words or not _PLAIN.fullmatch(phrase) or words[0] in RESERVED:
        return quoted
    if kind == "classes":
        return phrase if words[0] in VERBS else "is " + phrase
    return quoted if phrase.upper() in VARIABLES else phrase


def _phrase_ok(text, where):
    need(type(text) is str and 0 < len(text) <= MAX_PHRASE, f"{where}: expected a phrase of 1..{MAX_PHRASE} characters")
    if text.startswith('"'):
        value = loads('{"phrase":' + text + "}")["phrase"]  # the shared JSON policy; a string, never a number
        need(type(value) is str and _quoted(value) == text, f"{where}: quoted phrases use plain JSON escapes")
        return
    need(_PLAIN.fullmatch(text) is not None, f"{where}: use plain words separated by single spaces")


def _template_parts(template, where):
    """(middle, tail) of '{subject} middle {object} tail'."""
    need(type(template) is str and template.startswith("{subject} ") and template.count("{subject}") == 1
         and template.count("{object}") == 1, f"{where}: a property phrase starts with {{subject}} and places "
                                              "{{object}} once")
    middle, _, tail = template[len("{subject} "):].partition("{object}")
    need(template.endswith("{object}") or "{object} " in template, f"{where}: a space follows {{object}}")
    middle, tail = middle.rstrip(" "), tail.lstrip(" ")
    need(middle and middle == template[len("{subject} "):].split(" {object}")[0], f"{where}: words must separate "
                                                                                 "{subject} and {object}")
    for part in (middle, tail):
        if part:
            _phrase_ok(part, where)
    return middle, tail


def vocabulary(document, supplied=None):
    """The complete vocabulary for one document: supplied phrases, then defaults; refused when ambiguous."""
    validate_ontology(document)
    supplied = {"schema": VOCABULARY_SCHEMA, "classes": {}, "properties": {}, "individuals": {}} \
        if supplied is None else supplied
    keys(supplied, {"schema", "classes", "properties", "individuals"}, {"description"}, "vocabulary")
    need(supplied["schema"] == VOCABULARY_SCHEMA, "unsupported vocabulary schema")
    result = {"schema": VOCABULARY_SCHEMA, "classes": {}, "properties": {}, "individuals": {}}
    for kind in ("classes", "properties", "individuals"):
        table = supplied[kind]
        need(type(table) is dict, f"vocabulary {kind}: expected an object")
        for value, phrase in table.items():
            name(value, f"vocabulary {kind} name")
            (_template_parts if kind == "properties" else _phrase_ok)(phrase, f"phrase of {value!r}")
        for value in document[kind]:
            result[kind][value] = table.get(value, _default(kind, value))
        used = list(result[kind].values())
        if len(set(used)) != len(used):  # fall back to quoted names for colliding defaults only
            for value in document[kind]:
                if value not in table and used.count(result[kind][value]) > 1:
                    result[kind][value] = (_quoted(value) if kind != "properties"
                                           else "{subject} " + _quoted(value) + " {object}")
    _check_vocabulary(result)
    return result


def _fold(phrase):
    """Plain phrases compare without case (a sentence capitalises its first word); quoted phrases exactly."""
    return phrase if phrase.startswith('"') else phrase.lower()


def _check_vocabulary(table):
    for kind in ("classes", "properties", "individuals"):
        phrases = list(table[kind].values())
        folded = [_fold(phrase) for phrase in phrases]
        need(len(set(folded)) == len(folded), f"vocabulary {kind}: two names share a phrase")
    for value, phrase in table["individuals"].items():
        _phrase_ok(phrase, f"phrase of {value!r}")
        first = phrase.split(" ")[0].lower()
        need(first not in RESERVED and phrase not in VARIABLES, f"phrase of {value!r}: starts with a reserved word")
    individuals = sorted(table["individuals"].values(), key=len)
    for index, shorter in enumerate(individuals):
        for longer in individuals[index + 1:]:
            need(not _fold(longer).startswith(_fold(shorter) + " "),
                 f"individual phrase {shorter!r} begins {longer!r}; make one of them distinct")
    for value, phrase in table["classes"].items():
        _phrase_ok(phrase, f"phrase of {value!r}")
        need(phrase.split(" ")[0].lower() not in {"and", "then"}, f"phrase of {value!r}: starts with a reserved word")
    for value, template in table["properties"].items():
        _template_parts(template, f"phrase of {value!r}")


# ------------------------------------------------------------------------------------------------------ rendering

def _cap(text):
    return text[:1].upper() + text[1:]


def _label(value):
    if _LABEL.fullmatch(value) and value not in {word for _, word in DECLARATIONS}:
        return value
    return _quoted(value)


def _link(table, prop, subject, obj):
    """A link sentence: subject, the property's middle words, object, then its tail, in one pass, so that no
    phrase placed in the sentence is ever read as a placeholder."""
    middle, tail = _template_parts(table["properties"][prop], prop)
    return f"{subject} {middle} {obj}" + (f" {tail}" if tail else "")


def _condition_text(table, axiom):
    parts = [f"X {table['classes'][cls]}" for cls in axiom["all"]]
    for index, guard in enumerate(axiom["some"]):
        variable = VARIABLES[index + 1]
        parts += [_link(table, guard["property"], "X", variable), f"{variable} {table['classes'][guard['class']]}"]
    return " and ".join(parts)


def _axiom_sentence(table, axiom):
    kind, classes = axiom["kind"], table["classes"]
    if kind == "subclass":
        return f"Anything that {classes[axiom['sub']]} {classes[axiom['super']]}."
    if kind == "classify":
        return f"If {_condition_text(table, axiom)}, then X {classes[axiom['class']]}."
    if kind == "subproperty":
        return f"If {_link(table, axiom['sub'], 'X', 'Y')}, then {_link(table, axiom['super'], 'X', 'Y')}."
    if kind in ("domain", "range"):
        target = "X" if kind == "domain" else "Y"
        return f"If {_link(table, axiom['property'], 'X', 'Y')}, then {target} {classes[axiom['class']]}."
    first, second = axiom["classes"]
    return f"It is never true that X {classes[first]} and X {classes[second]}."


def _fact_sentence(table, fact, subject=None):
    if fact["kind"] == "type":
        who = subject or table["individuals"][fact["individual"]]
        return f"{who} {table['classes'][fact['class']]}"
    who = subject or table["individuals"][fact["subject"]]
    return _link(table, fact["property"], who, table["individuals"][fact["object"]])


def render_precise(document, supplied=None):
    """Precise English for a document, with the complete vocabulary it was written with."""
    table = vocabulary(document, supplied)
    header = render_ontology_cnl({key: document[key] for key in ("schema", "id", "version", "description", "origin")
                                  if key in document} | {"classes": [], "properties": [], "individuals": [],
                                                          "axioms": [], "facts": []}).splitlines()
    lines = list(header)
    for kind, word in DECLARATIONS:
        if document[kind]:
            lines.append(f"{word}: " + "; ".join(table[kind][value] for value in document[kind]) + ".")
    lines += [f"{_label(axiom['id'])}: {_axiom_sentence(table, axiom)}" for axiom in document["axioms"]]
    lines += [f"{_label(fact['id'])}: {_cap(_fact_sentence(table, fact))}." for fact in document["facts"]]
    return {"schema": READING_SCHEMA, "rung": "precise", "text": "\n".join(lines) + "\n", "vocabulary": table,
            "authority": "none"}


# ---------------------------------------------------------------------------------------------------------- parse

class _Phrases:
    def __init__(self, table):
        self.table = table
        self.classes = {phrase: value for value, phrase in table["classes"].items()}
        self.individuals = {phrase: value for value, phrase in table["individuals"].items()}
        self.properties = {value: _template_parts(template, value) for value, template in table["properties"].items()}

    def subjects(self, text):
        """(individual, rest) for every individual phrase that starts the sentence (first letter in any case)."""
        for phrase, value in self.individuals.items():
            if text[:1].lower() == phrase[:1].lower() and text[1:].startswith(phrase[1:]) and (
                    text[len(phrase):len(phrase) + 1] == " "):
                yield value, text[len(phrase) + 1:]

    def objects(self, text):
        for phrase, value in self.individuals.items():
            if text.startswith(phrase) and text[len(phrase):len(phrase) + 1] in ("", " "):
                yield value, text[len(phrase) + 1:]

    def classes_at(self, text):
        for phrase, value in self.classes.items():
            if text.startswith(phrase) and text[len(phrase):len(phrase) + 1] in ("", " "):
                yield value, text[len(phrase) + 1:]


def _one(readings, what):
    readings = list(readings)
    need(readings, f"{what}: no reading with this vocabulary")
    need(len(readings) == 1, f"{what}: can be read in {len(readings)} ways; change a phrase in the vocabulary")
    return readings[0]


def _fact_readings(phrases, label, body):
    for subject, rest in phrases.subjects(body):
        for cls, after in phrases.classes_at(rest):
            if after == "":
                yield {"id": label, "kind": "type", "individual": subject, "class": cls}
        for prop, (middle, tail) in phrases.properties.items():
            if rest.startswith(middle + " "):
                for obj, after in phrases.objects(rest[len(middle) + 1:]):
                    if after == tail:
                        yield {"id": label, "kind": "property", "subject": subject, "property": prop, "object": obj}


def _atoms(phrases, text):
    """Every way to read text as atoms joined by ' and ': ('class', V, C) or ('link', V, P, W)."""
    if text == "":
        yield []
        return
    for variable in VARIABLES:
        if not text.startswith(variable + " "):
            continue
        rest = text[len(variable) + 1:]
        found = []
        for cls, after in phrases.classes_at(rest):
            found.append((("class", variable, cls), after))
        for prop, (middle, tail) in phrases.properties.items():
            if rest.startswith(middle + " "):
                after_middle = rest[len(middle) + 1:]
                for other in VARIABLES:
                    ending = other + (" " + tail if tail else "")
                    if after_middle.startswith(ending) and after_middle[len(ending):len(ending) + 1] in ("", " "):
                        found.append((("link", variable, prop, other), after_middle[len(ending) + 1:]))
        for atom, after in found:
            if after == "":
                yield [atom]
            elif after.startswith("and "):
                for more in _atoms(phrases, after[len("and "):]):
                    yield [atom] + more


def _classify(label, atoms, conclusion):
    """A classification axiom from its condition atoms, or None when they are not X-guards with fresh witnesses."""
    if conclusion[:2] != ("class", "X"):
        return None
    axiom = {"id": label, "kind": "classify", "all": [], "some": [], "class": conclusion[2]}
    index, fresh = 0, 1
    while index < len(atoms):
        atom = atoms[index]
        if atom[:2] == ("class", "X"):
            axiom["all"].append(atom[2])
            index += 1
            continue
        if fresh >= len(VARIABLES) or index + 1 >= len(atoms):
            return None
        witness = VARIABLES[fresh]
        follow = atoms[index + 1]
        if atom[0] != "link" or atom[1] != "X" or atom[3] != witness or follow[:2] != ("class", witness):
            return None
        axiom["some"].append({"property": atom[2], "class": follow[2]})
        index, fresh = index + 2, fresh + 1
    return axiom if axiom["all"] or axiom["some"] else None


def _rule_readings(phrases, label, body):
    if body.startswith("Anything that "):
        for sub, rest in phrases.classes_at(body[len("Anything that "):]):
            for sup, after in phrases.classes_at(rest):
                if after == "":
                    yield {"id": label, "kind": "subclass", "sub": sub, "super": sup}
        return
    if body.startswith("It is never true that "):
        for atoms in _atoms(phrases, body[len("It is never true that "):]):
            if len(atoms) == 2 and atoms[0][:2] == ("class", "X") and atoms[1][:2] == ("class", "X"):
                yield {"id": label, "kind": "disjoint", "classes": [atoms[0][2], atoms[1][2]]}
        return
    need(body.startswith("If ") and ", then " in body, "a rule reads 'If ..., then ...'")
    text = body[len("If "):]
    splits = [index for index in range(len(text)) if text.startswith(", then ", index)]
    for index in splits:  # a quoted phrase may itself contain ', then'; every split is tried
        yield from _rule_split(phrases, label, text[:index], text[index + len(", then "):])


def _rule_split(phrases, label, conditions, conclusion):
    for atoms in _atoms(phrases, conditions):
        for ends in _atoms(phrases, conclusion):
            if len(ends) != 1:
                continue
            end = ends[0]
            if len(atoms) == 1 and atoms[0] == ("link", "X", atoms[0][2], "Y"):
                prop = atoms[0][2]
                if end[0] == "link" and end[1:2] == ("X",) and end[3] == "Y":
                    yield {"id": label, "kind": "subproperty", "sub": prop, "super": end[2]}
                elif end[0] == "class" and end[1] in ("X", "Y"):
                    yield {"id": label, "kind": "domain" if end[1] == "X" else "range", "property": prop,
                           "class": end[2]}
                continue
            axiom = _classify(label, atoms, end)
            if axiom is not None:
                yield axiom


def _segments(text, lookup):
    """Every way to read text as known phrases separated by '; '."""
    for phrase, value in lookup.items():
        if text == phrase:
            yield [value]
        elif text.startswith(phrase + "; "):
            for rest in _segments(text[len(phrase) + 2:], lookup):
                yield [value] + rest


def _split_label(line):
    if line.startswith('"'):
        decoder = json.JSONDecoder()
        try:
            label, end = decoder.raw_decode(line)
        except ValueError as error:
            raise NotationError("invalid quoted label") from error
        need(type(label) is str and line[end:end + 2] == ": ", "expected ': ' after the label")
        return label, line[end + 2:]
    found = _LABEL.match(line)
    need(found is not None and line[found.end():found.end() + 2] == ": ", "a statement starts with its label")
    return found[0], line[found.end() + 2:]


def parse_precise(text, table):
    """The document a Precise English text states with the given complete vocabulary; refused unless unique."""
    need(type(text) is str and len(text.encode("utf-8")) <= 512_000, "Precise English must be bounded text")
    _check_vocabulary(table)
    phrases = _Phrases(table)
    header, declared, axioms, facts = [], {}, [], []
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if line.split(" ", 1)[0] in ("Ontology", "Description", "Origin"):
                header.append(line)
                continue
            word = line.split(":", 1)[0]
            if word in {word for _, word in DECLARATIONS} and line.startswith(word + ": "):
                kind = next(key for key, label in DECLARATIONS if label == word)
                need(kind not in declared, f"{word} declared twice")
                need(line.endswith("."), "a declaration ends with a full stop")
                lookup = {"individuals": phrases.individuals, "classes": phrases.classes,
                          "properties": {template: value for value, template in table["properties"].items()}}[kind]
                declared[kind] = _one(_segments(line[len(word) + 2:-1], lookup), word)
                continue
            label, body = _split_label(line)
            need(body.endswith("."), "a statement ends with a full stop")
            body = body[:-1]
            if body.startswith(("Anything that ", "It is never true that ", "If ")):
                axioms.append(_one(_rule_readings(phrases, label, body), "rule"))
            else:
                facts.append(_one(_fact_readings(phrases, label, body), "fact"))
        except NotationError as error:
            raise NotationError(f"Precise English line {number}: {error}") from error
    need(header, "missing Ontology statement")
    document = parse_ontology_cnl("\n".join(header) + "\n")
    for kind, _ in DECLARATIONS:
        document[kind] = declared.get(kind, [])
    document["axioms"], document["facts"] = axioms, facts
    validate_ontology(document)
    return document


# ---------------------------------------------------------------------------------------------------------- views

def normal_form(document):
    """The document's meaning without the order of its declarations, statements or guards."""
    validate_ontology(document)
    value = copy.deepcopy(document)
    for kind in ("classes", "properties", "individuals"):
        value[kind] = sorted(value[kind])
    for axiom in value["axioms"]:
        if axiom["kind"] == "classify":
            axiom["all"] = sorted(axiom["all"])
            axiom["some"] = sorted(axiom["some"], key=lambda guard: (guard["property"], guard["class"]))
        if axiom["kind"] == "disjoint":
            axiom["classes"] = sorted(axiom["classes"])
    value["axioms"] = sorted(value["axioms"], key=lambda axiom: axiom["id"])
    value["facts"] = sorted(value["facts"], key=lambda fact: fact["id"])
    return value


def same_meaning(first, second):
    return canonical(normal_form(first)) == canonical(normal_form(second))


def render_formula(document):
    """Description-logic symbols; a reading only."""
    validate_ontology(document)
    n = lambda value: value if _LABEL.fullmatch(value) else _quoted(value)
    lines = []
    for axiom in document["axioms"]:
        kind = axiom["kind"]
        if kind == "subclass":
            body = f"{n(axiom['sub'])} ⊑ {n(axiom['super'])}"
        elif kind == "classify":
            terms = [n(cls) for cls in axiom["all"]] + [f"∃{n(g['property'])}.{n(g['class'])}" for g in axiom["some"]]
            body = " ⊓ ".join(terms) + f" ⊑ {n(axiom['class'])}"
        elif kind == "subproperty":
            body = f"{n(axiom['sub'])} ⊑ {n(axiom['super'])}"
        elif kind == "domain":
            body = f"∃{n(axiom['property'])}.⊤ ⊑ {n(axiom['class'])}"
        elif kind == "range":
            body = f"⊤ ⊑ ∀{n(axiom['property'])}.{n(axiom['class'])}"
        else:
            body = f"{n(axiom['classes'][0])} ⊓ {n(axiom['classes'][1])} ⊑ ⊥"
        lines.append(f"[{axiom['id']}] {body}")
    for fact in document["facts"]:
        body = (f"{n(fact['class'])}({n(fact['individual'])})" if fact["kind"] == "type" else
                f"{n(fact['property'])}({n(fact['subject'])}, {n(fact['object'])})")
        lines.append(f"[{fact['id']}] {body}")
    return {"schema": READING_SCHEMA, "rung": "formula", "text": "\n".join(lines) + "\n",
            "legend": {"⊑": "every ... is ...", "⊓": "and", "∃P.C": "has a P link to something that is C",
                       "⊤": "anything", "∀P.C": "everything it has a P link to is C", "⊥": "nothing (a contradiction)",
                       "C(a)": "a is C", "P(a, b)": "a has a P link to b"},
            "authority": "none"}


def _classified(document, report):
    if report is None:
        report = classify_ontology(document)
    need(type(report) is dict and report.get("schema") == "zal.ontology-classification/1",
         "expected a zal.ontology-classification/1 report")
    return report


def _list(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _depths(report):
    """{fact id: derivation depth}: 0 for a stated fact, else one more than its deepest premise."""
    proofs = {proof["fact"]: proof for proof in report["proofs"]}
    depth = {fact_id: 0 for fact_id in proofs}
    changed = True
    while changed:  # proofs are acyclic, so this settles within one pass per derivation level
        changed = False
        for fact_id, proof in proofs.items():
            if proof["rule"] != "asserted":
                value = 1 + max((depth.get(p, 0) for p in proof["premises"]), default=0)
                if value != depth[fact_id]:
                    depth[fact_id], changed = value, True
    return depth


def _predicate(table, fact):
    """What a fact says of its subject, without the subject: a class phrase, or a link's words and object."""
    if fact["kind"] == "type":
        return table["classes"][fact["class"]]
    middle, tail = _template_parts(table["properties"][fact["property"]], fact["property"])
    return f"{middle} {table['individuals'][fact['object']]}" + (f" {tail}" if tail else "")


def _about(fact):
    return fact["individual"] if fact["kind"] == "type" else fact["subject"]


def _premise_order(fact, individual):
    """The individual's own classes, then its links, then what is known about the things it links to."""
    rank = 0 if _about(fact) == individual and fact["kind"] == "type" else 1 if _about(fact) == individual else 2
    return rank, canonical(fact)


def plain_reading(document, supplied=None, report=None):
    """What each individual is, what follows and why, from a classification of the document."""
    table = vocabulary(document, supplied)
    report = _classified(document, report)
    facts = {fact["id"]: fact for fact in report["facts"]}
    proofs = {proof["fact"]: proof for proof in report["proofs"]}
    axioms = {axiom["id"]: axiom for axiom in document["axioms"]}
    depth = _depths(report)
    people = []
    for individual in document["individuals"]:
        phrase = table["individuals"][individual]
        stated, concluded, links = [], [], []
        for fact in report["facts"]:
            proof = proofs[fact["id"]]
            if _about(fact) != individual:
                continue
            if fact["kind"] == "type":
                item = {"class": fact["class"], "phrase": table["classes"][fact["class"]]}
            else:
                item = {"property": fact["property"], "object": fact["object"], "phrase": _predicate(table, fact)}
            if proof["rule"] == "asserted" and fact["kind"] == "type":
                stated.append(dict(item, fact=proof["assertion"]))
            elif proof["rule"] == "asserted":
                links.append(dict(item, text=_fact_sentence(table, fact, "it"), fact=proof["assertion"]))
            else:  # a concluded class or link: the rule and the facts it rests on
                premises = sorted((facts[p] for p in proof["premises"]), key=lambda f: _premise_order(f, individual))
                reasons = [_fact_sentence(table, f, "it" if _about(f) == individual else None) for f in premises]
                concluded.append(dict(item, rule=proof["axiom"], because=reasons, fact_id=fact["id"],
                                      rule_text=_axiom_sentence(table, axioms[proof["axiom"]])))
        position = {fact["id"]: index for index, fact in enumerate(document["facts"])}
        stated.sort(key=lambda item: position.get(item["fact"], len(position)))  # in the order they were stated
        links.sort(key=lambda item: position.get(item["fact"], len(position)))
        concluded.sort(key=lambda item: (depth[item["fact_id"]], item["phrase"]))  # premises before conclusions
        sentences = []
        if stated:
            sentences.append(f"{_cap(phrase)} {_list([item['phrase'] for item in stated])}.")
        for link in links:
            sentences.append(f"{'It' if sentences else _cap(phrase)} {link['phrase']}.")
        for item in concluded:
            lead = "So it" if sentences else _cap(phrase)
            sentences.append(f"{lead} {item['phrase']}, because {_list(item['because'])} (rule {item['rule']}).")
        if not sentences:
            sentences.append(f"Nothing is stated or concluded about {phrase}.")
        people.append({"individual": individual, "phrase": phrase, "stated": stated, "links": links,
                       "concluded": concluded, "text": " ".join(sentences)})
    notes = []
    if report["status"] == "incomplete":
        notes.append(f"The classification stopped early ({report.get('reason')}); more may follow than is shown.")
    elif report["status"] == "inconsistent":
        notes.append("The statements contradict each other: " + json.dumps(report.get("contradiction"),
                                                                            sort_keys=True) + ".")
    elif report["status"] != "classified":
        notes.append(f"The document was not classified ({report['status']}).")
    text = "\n\n".join(person["text"] for person in people)
    return {"schema": READING_SCHEMA, "rung": "plain", "status": report["status"], "individuals": people,
            "notes": notes, "absence": ABSENCE, "text": "\n\n".join([text] + notes + [ABSENCE]) + "\n",
            "vocabulary": table, "authority": "none"}


def explain(document, individual, class_name, supplied=None, report=None):
    """A numbered chain from stated facts to one concluded class, each step stated or concluded by a rule."""
    table = vocabulary(document, supplied)
    report = _classified(document, report)
    facts = {fact["id"]: fact for fact in report["facts"]}
    proofs = {proof["fact"]: proof for proof in report["proofs"]}
    target = next((fact["id"] for fact in report["facts"] if fact["kind"] == "type"
                   and fact["individual"] == individual and fact["class"] == class_name), None)
    if target is None:
        return {"schema": READING_SCHEMA, "rung": "explain", "status": "not-established", "steps": [],
                "absence": ABSENCE, "authority": "none"}
    order, seen = [], set()

    def visit(fact_id):  # premises first; proofs are acyclic and premises precede their conclusions
        if fact_id in seen:
            return
        seen.add(fact_id)
        for premise in proofs[fact_id]["premises"]:
            visit(premise)
        order.append(fact_id)
    visit(target)
    number = {fact_id: index + 1 for index, fact_id in enumerate(order)}
    steps = []
    for fact_id in order:
        proof = proofs[fact_id]
        step = {"step": number[fact_id], "text": _cap(_fact_sentence(table, facts[fact_id])) + "."}
        if proof["rule"] == "asserted":
            step.update(basis="stated", statement=proof["assertion"])
        else:
            step.update(basis="concluded", rule=proof["axiom"], from_steps=[number[p] for p in proof["premises"]],
                        rule_text=_axiom_sentence(table, {a["id"]: a for a in document["axioms"]}[proof["axiom"]]))
        steps.append(step)
    return {"schema": READING_SCHEMA, "rung": "explain", "status": "explained", "steps": steps,
            "absence": ABSENCE, "authority": "none"}


def diagram(document, supplied=None, report=None):
    """One small drawing per individual: what is stated about it, then what follows, step by step, and from what.

    Columns: the individual; its stated classes, its links and the facts about other individuals that its
    conclusions use; then each concluded class at one column per derivation step. A stated edge joins the
    individual to what is stated; a because edge joins each premise to the conclusion it supports, with its rule."""
    table = vocabulary(document, supplied)
    report = _classified(document, report)
    facts = {fact["id"]: fact for fact in report["facts"]}
    proofs = {proof["fact"]: proof for proof in report["proofs"]}
    panels = []
    for individual in document["individuals"]:
        nodes, edges, index = [], [], {}
        def node(key, kind, label, column, **extra):
            if key not in index:
                index[key] = f"n{len(nodes)}"
                nodes.append(dict({"id": index[key], "kind": kind, "label": label, "column": column}, **extra))
            return index[key]
        root = node(("individual",), "individual", table["individuals"][individual], 0)
        position = {fact["id"]: index for index, fact in enumerate(document["facts"])}
        own = sorted((fact for fact in report["facts"] if _about(fact) == individual),
                     key=lambda f: (f["kind"] != "type", position.get(proofs[f["id"]]["assertion"], len(position))))
        for fact in own:  # stated classes, then stated links, in the order they were written
            proof = proofs[fact["id"]]
            if proof["rule"] != "asserted":
                continue
            if fact["kind"] == "type":
                target = node(fact["id"], "stated", table["classes"][fact["class"]], 1,
                              **{"class": fact["class"], "statement": proof["assertion"]})
            else:
                target = node(fact["id"], "link", _predicate(table, fact), 1, property=fact["property"],
                              object=fact["object"], statement=proof["assertion"])
            edges.append({"from": root, "to": target, "kind": "stated"})
        step = {fact_id: 0 for fact_id in index if fact_id != ("individual",)}
        concluded = [fact for fact in own if proofs[fact["id"]]["rule"] != "asserted"]
        changed = True
        while changed:  # derivation depth within this drawing; proofs are acyclic
            changed = False
            for fact in concluded:
                premises = proofs[fact["id"]]["premises"]
                depth = 1 + max((step.get(p, 0) for p in premises), default=0)
                if step.get(fact["id"]) != depth:
                    step[fact["id"]], changed = depth, True
        for fact in sorted(concluded, key=lambda f: (step[f["id"]], canonical(f))):
            proof = proofs[fact["id"]]
            detail = ({"class": fact["class"]} if fact["kind"] == "type"
                      else {"property": fact["property"], "object": fact["object"]})
            target = node(fact["id"], "concluded", _predicate(table, fact), 1 + step[fact["id"]],
                          rule=proof["axiom"], **detail)
            for premise in proof["premises"]:
                source = index.get(premise)
                if source is None:  # a fact about another individual, explained in its own drawing
                    source = node(premise, "external", _cap(_fact_sentence(table, facts[premise])), 1,
                                  about=_about(facts[premise]))
                edges.append({"from": source, "to": target, "kind": "because", "rule": proof["axiom"]})
        panels.append({"individual": individual, "label": table["individuals"][individual], "nodes": nodes,
                       "edges": edges, "columns": 1 + max(item["column"] for item in nodes)})
    return {"schema": DIAGRAM_SCHEMA, "status": report["status"], "panels": panels, "absence": ABSENCE,
            "key": {"stated": "stated in the document", "link": "a stated link to another individual",
                    "external": "a fact about another individual that a conclusion uses",
                    "concluded": "concluded by the named rule from the facts joined to it"},
            "authority": "none"}


# ------------------------------------------------------------------------------------------------------ questions

def _template(template):
    keys(template, {"schema", "base", "questions"}, {"description"}, "question template")
    need(template["schema"] == QUESTIONS_SCHEMA, "unsupported question template schema")
    validate_ontology(template["base"])
    need(type(template["questions"]) is list and 1 <= len(template["questions"]) <= 32, "1..32 questions")
    seen_questions = set()
    taken = {fact["id"] for fact in template["base"]["facts"]} | {axiom["id"] for axiom in template["base"]["axioms"]}
    for question in template["questions"]:
        keys(question, {"id", "ask", "choose", "options"}, {"help"}, "question")
        name(question["id"], "question id")
        need(question["id"] not in seen_questions, "duplicate question id")
        seen_questions.add(question["id"])
        need(type(question["ask"]) is str and question["ask"].strip(), "a question asks something")
        need(question["choose"] in ("one", "any"), "choose is 'one' or 'any'")
        need(type(question["options"]) is list and 1 <= len(question["options"]) <= 32, "1..32 options")
        option_ids, question_facts = set(), set()
        for option in question["options"]:
            keys(option, {"id", "label", "facts"}, {"help"}, "option")
            name(option["id"], "option id")
            need(option["id"] not in option_ids, "duplicate option id")
            option_ids.add(option["id"])
            need(type(option["label"]) is str and option["label"].strip(), "an option has a label")
            need(type(option["facts"]) is list, "option facts must be a list")
            own = set()
            for fact in option["facts"]:
                need(type(fact) is dict and type(fact.get("id")) is str, "an option fact needs an id")
                need(fact["id"] not in taken, "a fact id is used by the base or by another question")
                need(fact["id"] not in own, "duplicate fact id in one option")
                # Options of a choose-one question exclude each other, so they may state the same fact id.
                need(question["choose"] == "one" or fact["id"] not in question_facts,
                     "options of a choose-any question need distinct fact ids")
                own.add(fact["id"])
            question_facts |= own
            trial = copy.deepcopy(template["base"])
            trial["facts"] += copy.deepcopy(option["facts"])
            validate_ontology(trial)
        # Recovery must find exactly the options that were chosen, so no option may be hidden inside another.
        # An option with no facts is recovered only as the one remaining answer of a choose-one question.
        sets = [frozenset(canonical(fact) for fact in option["facts"]) for option in question["options"]]
        stating = [facts for facts in sets if facts]
        for index, first in enumerate(stating):
            for second in stating[index + 1:]:
                need(not (first <= second or second <= first),
                     f"question {question['id']}: one option's facts contain another's, so answers could not be "
                     "recovered")
        need(len(sets) - len(stating) <= (1 if question["choose"] == "one" else 0),
             f"question {question['id']}: at most one option of a choose-one question, and none of a choose-any "
             "question, may state no fact")
        taken |= question_facts


def validate_template(template):
    """Refuse (NotationError) a question template whose answers could not be compiled and recovered exactly."""
    _template(template)


def compile_answers(template, answers):
    """The document stated by a set of answers: the base ontology plus the facts of every chosen option."""
    _template(template)
    need(type(answers) is dict and set(answers) == {q["id"] for q in template["questions"]},
         "answer every question, and only those")
    document = copy.deepcopy(template["base"])
    for question in template["questions"]:
        chosen = answers[question["id"]]
        options = {option["id"]: option for option in question["options"]}
        if question["choose"] == "one":
            need(type(chosen) is str and chosen in options, f"question {question['id']}: choose one listed option")
            chosen = [chosen]
        else:
            need(type(chosen) is list and len(set(chosen)) == len(chosen) and all(
                type(item) is str and item in options for item in chosen),
                 f"question {question['id']}: choose listed options, each once")
        for option in question["options"]:  # in the template's order, whatever order the answers list
            if option["id"] in chosen:
                document["facts"] += copy.deepcopy(option["facts"])
    validate_ontology(document)
    return document


def recover_answers(template, document):
    """The answers that state this document; refused when the questions cannot express it exactly."""
    _template(template)
    validate_ontology(document)
    base = template["base"]
    outside = {key: value for key, value in document.items() if key != "facts"}
    need(canonical(normal_form(dict(outside, facts=[]))) == canonical(normal_form(dict(base, facts=[]))),
         "the document changes more than the questions ask; edit it as Precise English or notation instead")
    present = {fact["id"]: canonical(fact) for fact in document["facts"]}
    used = set()
    for fact in base["facts"]:
        need(present.get(fact["id"]) == canonical(fact), "the document changes a fact the questions do not ask about")
        used.add(fact["id"])
    answers = {}
    for question in template["questions"]:
        def stated(option):
            return [present.get(fact["id"]) == canonical(fact) for fact in option["facts"]]
        full = [option for option in question["options"] if option["facts"] and all(stated(option))]
        # Options of a choose-one question may share an identical fact: a fact that a fully stated option states
        # does not make another option partly stated, but any other fact of a partly stated option does.
        explained = {canonical(fact) for option in full for fact in option["facts"]}
        for option in question["options"]:
            if option not in full:
                need(not any(state and canonical(fact) not in explained
                             for fact, state in zip(option["facts"], stated(option))),
                     f"question {question['id']}: option {option['id']} is only partly stated")
        used |= {fact["id"] for option in full for fact in option["facts"]}
        full = [option["id"] for option in full]
        empty = [option["id"] for option in question["options"] if not option["facts"]]
        if question["choose"] == "one":
            if not full and len(empty) == 1:
                full = empty
            need(len(full) == 1, f"question {question['id']}: the document does not state exactly one option")
            answers[question["id"]] = full[0]
        else:
            answers[question["id"]] = full
    need(used == set(present), "the document states facts the questions cannot express")
    need(same_meaning(compile_answers(template, answers), document), "the answers do not restate the document")
    return answers


def questions_view(template, document=None):
    """The questions with their options and, for a document, the answers it states."""
    _template(template)
    answers = recover_answers(template, document) if document is not None else None
    return {"schema": READING_SCHEMA, "rung": "questions",
            "questions": [{"id": q["id"], "ask": q["ask"], "choose": q["choose"], "help": q.get("help"),
                           "options": [{"id": o["id"], "label": o["label"], "help": o.get("help")}
                                       for o in q["options"]]} for q in template["questions"]],
            "answers": answers, "authority": "none"}


def checked_precise(document, supplied=None):
    """Precise English that parses back to the identical document; any other text is refused, never shown."""
    precise = render_precise(document, supplied)
    need(parse_precise(precise["text"], precise["vocabulary"]) == document,
         "Precise English does not parse back to the document; refusing the reading")
    return precise


def readings(document, supplied=None, template=None):
    """Every view of one document at once, with the notation they all stand for."""
    report = classify_ontology(document)
    precise = checked_precise(document, supplied)
    value = {"schema": READING_SCHEMA, "notation": render_ontology_cnl(document), "status": report["status"],
             "formula": render_formula(document), "precise": precise, "plain": plain_reading(document, supplied, report),
             "diagram": diagram(document, supplied, report), "authority": "none",
             "scope": "Views of one document. Each writable view parses back to it; none adds meaning or authority."}
    if template is not None:
        value["questions"] = questions_view(template, document)
    return value


# ---------------------------------------------------------------------------------------------------- command line

def _read_bounded(path):
    from pathlib import Path
    data = Path(path).read_bytes()
    need(len(data) <= 512_000, f"{path}: larger than 512000 bytes")
    return data.decode("utf-8")


def main(argv=None):
    """Read an ontology at one rung, or turn Precise English back into the exact notation.

    python3 -m zal_notation.ontology_readings --source FILE [--vocabulary FILE] [--rung RUNG]
    python3 -m zal_notation.ontology_readings --from-precise --source FILE --vocabulary FILE

    Text rungs (formula, precise, plain) print text; diagram and all print JSON. `--rung precise --json` prints the
    text with the complete vocabulary it was written with, which `--from-precise` needs to read it back.
    Exit 0 on success, 2 when the input is refused.
    """
    import argparse
    import sys
    parser = argparse.ArgumentParser(prog="python3 -m zal_notation.ontology_readings",
                                     description=main.__doc__.split("\n\n")[0])
    parser.add_argument("--source", required=True, help="exact ZAL notation, or Precise English with --from-precise")
    parser.add_argument("--vocabulary", help="a zal.ontology-vocabulary/1 file of phrases")
    parser.add_argument("--rung", choices=("formula", "precise", "plain", "diagram", "all"), default="plain")
    parser.add_argument("--from-precise", action="store_true", help="read --source as Precise English")
    parser.add_argument("--json", action="store_true", help="print JSON for every rung")
    args = parser.parse_args(argv)
    try:
        text = _read_bounded(args.source)
        supplied = loads(_read_bounded(args.vocabulary)) if args.vocabulary else None
        if args.from_precise:
            need(supplied is not None, "--from-precise needs the complete vocabulary the text was written with")
            table = {key: supplied[key] for key in ("schema", "classes", "properties", "individuals")}
            sys.stdout.write(render_ontology_cnl(parse_precise(text, table)))
            return 0
        document = parse_ontology_cnl(text)
        if args.rung == "all":
            value = readings(document, supplied)
        elif args.rung == "precise":
            value = checked_precise(document, supplied)
        elif args.rung == "formula":
            value = render_formula(document)
        elif args.rung == "plain":
            value = plain_reading(document, supplied)
        else:
            value = diagram(document, supplied)
        if args.json or args.rung in ("diagram", "all"):
            sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
        else:
            sys.stdout.write(value["text"])
        return 0
    except (NotationError, ValueError, KeyError, OSError, UnicodeError) as error:
        sys.stdout.write(json.dumps({"status": "refused", "reason": str(error)[:2000], "authority": "none"}) + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
