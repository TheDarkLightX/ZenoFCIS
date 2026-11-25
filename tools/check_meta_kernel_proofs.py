#!/usr/bin/env python3
"""Check the meta-kernel rulebook (proofs/meta-kernel) on the installed Lean 4.32.0, offline.

Reuses the repository's Lean proof gate (tools/check_lean_proofs.py): the source-token refusal,
fresh compilation of byte snapshots, kernel replay with leanchecker, and the whole-module axiom
audit. This wrapper adds what the rulebook needs:

- modules are compiled in import order (the root module imports the others);
- every named theorem in the source inventory must have a `#print axioms` report, a manifest entry
  and an English reading in the comment above it. The generated inventory must match THEOREMS.md;
- every registered encoding license must match the digests of its structural kernel type and its
  transitive declaration records owned by the audited proof modules;
- the decision tables printed by the Lean definitions (tools/lean/MetaKernelTable.lean) must equal
  proofs/meta-kernel/gate-table.json. The Python differential in integrations/zal/test_meta_gate.py
  compares the Python gate against that file;
- `--controls` plants false statements and table mutations for Lean to reject, and provable
  changed statements and declarations for the pins to reject.
"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_lean_proofs as clp  # noqa: E402

ROOT = clp.ROOT
PROOFS = ROOT / "proofs" / "meta-kernel"
TABLE_TOOL = ROOT / "tools" / "lean" / "MetaKernelTable.lean"
LICENSE_TOOL = ROOT / "tools" / "lean" / "MetaKernelLicense.lean"
TABLE = PROOFS / "gate-table.json"
INVENTORY = PROOFS / "THEOREMS.md"
# The toolchain the lane brief names for the unified library (2026-11-23). The owner's five
# original files replay separately on Lean 4.19.0 (proofs/meta-kernel/PORT.md).
VERSION = "4.32.0"
# Lean's three standard axioms. The owner's Prune.lean uses classical case analysis on arbitrary
# predicates, so Classical.choice is allowed here; verification/lean keeps its stricter rule.
# The manifest pins the exact list per theorem, so a theorem that gains an axiom is refused.
ALLOWED = frozenset({"propext", "Quot.sound", "Classical.choice"})
AUDITOR_ANCHOR = "def allowedAxioms : Array Name := #[`propext, `Quot.sound]"
AUDITOR_ALLOWANCE = "def allowedAxioms : Array Name := #[`propext, `Quot.sound, `Classical.choice]"
THEOREM = re.compile(r"^theorem\s+([^\s:({\[]+)", re.M)
NAMESPACE = re.compile(r"^(namespace|end)\s+(\S+)\s*$", re.M)
READING = re.compile(r"/--(?P<doc>(?:(?!-/).)*)-/\s*(?P<declaration>^theorem)\s+", re.M | re.S)
SHA256_HEX_LENGTH = hashlib.sha256().digest_size * 2
REFLECTION_LICENSE = "MetaKernel.RegisteredEncoding.checked_reflection_keeps_scores"
# The first failed proof obligation is enough. Later diagnostics may cascade from it.
CONTROL_MAX_ERRORS = 1


def auditor_text():
    """The repository's auditor with this tree's axiom allowance; refuse an unexpected source."""
    text = clp.AUDITOR.read_text()
    if text.count(AUDITOR_ANCHOR) != 1:
        raise ValueError("module auditor allowance anchor is not unique")
    return text.replace(AUDITOR_ANCHOR, AUDITOR_ALLOWANCE)


def stated_theorems(source):
    """Map qualified names to readings attached at the same declaration position."""
    docs = {match.start("declaration"): " ".join(match.group("doc").split())
            for match in READING.finditer(source)}
    events = [(m.start(), "ns", m.group(1), m.group(2)) for m in NAMESPACE.finditer(source)]
    events += [(m.start(), "thm", m.group(1), None) for m in THEOREM.finditer(source)]
    stack, readings, short_names = [], {}, set()
    for position, kind, first, second in sorted(events):
        if kind == "thm":
            short = first.rsplit(".", 1)[-1]
            if short in short_names:
                raise ValueError(f"duplicate short theorem name: {short}")
            short_names.add(short)
            doc = docs.get(position, "")
            readings[".".join(stack + [first])] = doc[doc.index("Reading"):] if "Reading" in doc else None
        elif first == "namespace":
            stack.append(second)
        elif stack and stack[-1] == second:
            stack.pop()
    return readings


def import_order(snapshots):
    """Modules in dependency order; refuse a cycle or an import outside Std and this tree."""
    modules = {".".join(p.with_suffix("").parts): p for p in snapshots}
    needs = {name: [i for i in clp.IMPORT.findall(snapshots[path].decode()) if i in modules]
             for name, path in modules.items()}
    done, order = set(), []
    while len(order) < len(modules):
        ready = sorted(n for n in modules if n not in done and all(d in done for d in needs[n]))
        if not ready:
            raise ValueError("import cycle among proof modules")
        for name in ready:
            done.add(name)
            order.append(modules[name])
    return order


def run_table(build):
    code, text = clp.lean(VERSION, "--run", TABLE_TOOL, search_path=build)
    if code:
        raise ValueError(f"table tool failed: exit {code}\n{text}")
    return text


class StatementPinMismatch(ValueError):
    pass


class DeclarationPinMismatch(ValueError):
    pass


def json_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def license_records(build, theorem, modules):
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", theorem, re.ASCII):
        raise ValueError(f"invalid registered theorem name: {theorem}")
    module = theorem.rpartition(".")[0]
    code, output = clp.lean(VERSION, "--run", LICENSE_TOOL, module, theorem, *sorted(modules),
                            search_path=build)
    if code:
        raise ValueError(f"cannot read the compiled license of {theorem}: exit {code}\n{output}")
    records = json.loads(output)
    if not isinstance(records, dict) or records.keys() != {"statement", "declarations"}:
        raise ValueError(f"invalid compiled license for {theorem}")
    match records["statement"]:
        case [list(), list()]:
            pass
        case _:
            raise ValueError(f"invalid statement record for {theorem}")
    declarations = records["declarations"]
    if not isinstance(declarations, dict) or any(not isinstance(record, list) for record in declarations.values()):
        raise ValueError(f"invalid declaration closure for {theorem}")
    return records


def check_license_pin(build, theorem, pins, modules):
    expected_statement, expected_declarations = pins
    records = license_records(build, theorem, modules)
    statement = json_digest(records["statement"])
    if statement != expected_statement:
        raise StatementPinMismatch(
            f"statement pin mismatch for {theorem}: expected {expected_statement}, got {statement}")
    declarations = {name: json_digest(record) for name, record in records["declarations"].items()}
    closure = json_digest(declarations)
    if closure != expected_declarations:
        raise DeclarationPinMismatch(
            f"declaration pin mismatch for {theorem}: expected {expected_declarations}, got "
            f"{closure} (statement pin still matches {expected_statement})")
    return {"statement_sha256": statement, "declaration_sha256": closure, "declarations": declarations}


# Sound moves that the gate refuses, each with the reason and the truthful way to declare it
# (fix round 1, review findings F6, F9 and F10; decision c18899b54c04; fix round 2, count over a transport).
OVER_REFUSALS = [
    "## Sound moves the gate refuses", "",
    "The gate refuses these sound moves under the stated declarations.", "",
    "- **A count over a rearranged list with the same multiplicities.** `ExactTransport.perm_transport_sound` proves",
    "  the count is kept, but `full-enumeration` asserts only the same members. The score-keeping one-to-one",
    "  transport serves the count when the lists enumerate distinct accepted witnesses and the decoder",
    "  is a bijection. For scored lists with repetitions, restore the order and declare `exact-replay`.",
    "- **One optimum over a one-way transport whose judge is optimality.** Ask positive `existence`",
    "  for the judge \"is an optimum\". This carries a witness when one is found.",
    "- **A count over a plain one-to-one transport.** `Transport.oneToOne_count` keeps the number of accepted",
    "  witnesses. Preserving the number of minimizing occurrences requires more than plain one-to-one",
    "  transport guarantees (`Gate.count_is_not_sound_over_a_one_to_one_transport`). Declare",
    "  `one-to-one-keeps-scores` with the run-time score check when it holds. When the judge accepts exactly",
    "  the minimizers, filter the original list by membership in the decoded accepted witnesses.",
    "  This retains every occurrence of each minimizer. Declare `strict` with `literal-filter` and no transport.",
    "  If you can reproduce the full original list in order with its multiplicities and scores, declare",
    "  `exact-replay` with no transport.",
    "",
]

# A proof control names the declaration with the first failed obligation. Pin controls
# compile and replay the changed modules before checking the compiled license.
LABEL_PROOF = "    labelAdmits evidence claim bridge = true ↔ LabelSound evidence claim bridge := by\n"
BOUNDED_UPGRADE_OBLIGATION = (
    LABEL_PROOF,
    LABEL_PROOF + "  have : labelAdmits .bounded .exact false = false := by decide\n",
)
BOUNDED_UPGRADE_DECISION = "labelAdmits Label.bounded Label.exact false = false"
CHECKED_SCORED_PROOF = "  classical\n  obtain ⟨nodup, members, _⟩ := Transport.oneToOne_count s ys ny allY\n"
CONTROLS = (
    {"id": "checked-reflection-optimality-type-changes",
     "file": "MetaKernel/Prune.lean",
     # A definitionally equal result type leaves the elaborated definition bodies unchanged.
     "old": "def Optimal {α : Type u} (score : α → Int) (P : α → Prop) (a : α) : Prop :=",
     "new": "def Optimal {α : Type u} (score : α → Int) (P : α → Prop) (a : α) : "
            "(let result := Prop; result) :=",
     "replacements": (
         ("MetaKernel/ExactTransport.lean",
          "    · rintro ⟨b, hb, rfl⟩\n      exact opt b hb",
          "    · rintro ⟨b, hb, heq⟩\n"
          "      change a ∈ ys.map d ∧ ∀ x, x ∈ ys.map d → score a ≤ score x\n"
          "      rw [← heq]\n      exact opt b hb"),
     ),
     "pin": REFLECTION_LICENSE, "declarations": True},
    {"id": "checked-reflection-optimality-definition-changes",
     "file": "MetaKernel/Prune.lean",
     # Round-9 Opus review, variant C. This abbreviation preserves the proposition.
     "old": "def Optimal {α : Type u} (score : α → Int) (P : α → Prop) (a : α) : Prop :=\n"
            "  P a ∧ ∀ x, P x → score a ≤ score x",
     "new": "abbrev scoreLe (a b : Int) : Prop := a ≤ b\n\n"
            "def Optimal {α : Type u} (score : α → Int) (P : α → Prop) (a : α) : Prop :=\n"
            "  P a ∧ ∀ x, P x → scoreLe (score a) (score x)",
     "pin": REFLECTION_LICENSE, "declarations": True},
    {"id": "checked-reflection-question-kind-order-changes",
     "file": "MetaKernel/QuestionKinds.lean",
     # Round-10 Opus review, variant I.
     "old": "  | oneOptimum | allTies | orderedMinimizers | count | witnessIdentity | existence | bound",
     "new": "  | oneOptimum | allTies | orderedMinimizers | bound | witnessIdentity | existence | count",
     "pin": REFLECTION_LICENSE, "declarations": True},
    {"id": "checked-reflection-minimizers-type-changes",
     "file": "MetaKernel/QuestionKinds.lean",
     # Round-11 Opus review, variant T. The new result type is definitionally equal.
     "old": "def minimizers (score : α → Int) (xs : List α) : List α :=",
     "new": "def minimizers (score : α → Int) (xs : List α) : (fun T => T) (List α) :=",
     "pin": REFLECTION_LICENSE, "declarations": True},
    {"id": "checked-reflection-binder-rename",
     "file": "MetaKernel/RegisteredEncoding.lean",
     # Round-12 Opus review, variant S. Only the binder and its occurrences change.
     "old": "theorem checked_reflection_keeps_scores (score score' : Int → Int) (xs ys : List Int)\n"
            "    (nx : xs.Nodup) (ny : ys.Nodup)\n"
            "    (checked : ∀ y ∈ ys, -y ∈ xs ∧ score' y = score (-y))\n"
            "    (hsize : ys.length = xs.length)",
     "new": "theorem checked_reflection_keeps_scores (score score' : Int → Int) (sx ys : List Int)\n"
            "    (nx : sx.Nodup) (ny : ys.Nodup)\n"
            "    (checked : ∀ y ∈ ys, -y ∈ sx ∧ score' y = score (-y))\n"
            "    (hsize : ys.length = sx.length)",
     "proof_replacement": (
         "    ExactTransport.PreservedAlong kind score score' (fun y => -y) xs ys := by\n"
         "  have perm := reflected_coverage xs ys nx ny (fun y hy => (checked y hy).1) hsize",
         "    ExactTransport.PreservedAlong kind score score' (fun y => -y) sx ys := by\n"
         "  have perm := reflected_coverage sx ys nx ny (fun y hy => (checked y hy).1) hsize",
     ),
     "pin": REFLECTION_LICENSE, "pin_pass": True},
    {"id": "registered-reflection-with-an-identity-decoder",
     "file": "MetaKernel/RegisteredEncoding.lean",
     "old": "s.toTwoWay.toShift.decode = (fun y : Int => -y)",
     "new": "s.toTwoWay.toShift.decode = (fun y : Int => y)",
     "expect": "reflection_keeps_scores",
     "diagnostic_text": "transport.toTwoWay.toShift.decode = fun y => y\nin the application\n  And.intro rfl"},
    {"id": "reflection-coverage-without-equal-length",
     "file": "MetaKernel/RegisteredEncoding.lean",
     "old": "    (membership : ∀ y ∈ ys, -y ∈ xs)\n"
            "    (hsize : ys.length = xs.length) :\n"
            "    (ys.map (fun y => -y)).Perm xs := by\n",
     "new": "    (membership : ∀ y ∈ ys, -y ∈ xs) :\n"
            "    (ys.map (fun y => -y)).Perm xs := by\n"
            "  have hsize : ys.length = xs.length := by omega\n",
     "expect": "reflected_coverage"},
    {"id": "checked-reflection-requires-a-nonempty-source",
     "file": "MetaKernel/RegisteredEncoding.lean",
     "old": "    (hsize : ys.length = xs.length)\n    (kind : QuestionKind)",
     "new": "    (hsize : ys.length = xs.length) (_hne : xs ≠ [])\n    (kind : QuestionKind)",
     "proof_replacement": ("  · rfl\n  · decide\n", "  · rfl\n  · simp\n  · decide\n"),
     "pin": REFLECTION_LICENSE},
    {"id": "checked-reflection-count-definition-changes",
     "file": "MetaKernel/ExactTransport.lean",
     "old": "  | .count => (minimizers score' ys).length = (minimizers score xs).length",
     "new": "  | .count => (minimizers score xs).length = (minimizers score' ys).length",
     "replacements": (
         ("MetaKernel/ExactTransport.lean",
          "  case count =>\n    exact pruned.trans full",
          "  case count =>\n    exact full.trans pruned.symm"),
         ("MetaKernel/ExactTransport.lean",
          "    show (minimizers score' ys).length = (minimizers score (ys.map d)).length",
          "    show (minimizers score (ys.map d)).length = (minimizers score' ys).length"),
         ("MetaKernel/ExactTransport.lean",
          "    have b : (minimizers score' ys).length = (minimizers score (ys.map d)).length := base .count\n"
          "    show (minimizers score' ys).length = (minimizers score xs).length\n"
          "    rw [b]\n    exact (minimizers_perm score hperm).length_eq",
          "    have b : (minimizers score' ys).length = (minimizers score (ys.map d)).length := (base .count).symm\n"
          "    show (minimizers score xs).length = (minimizers score' ys).length\n"
          "    rw [b]\n    exact (minimizers_perm score hperm).length_eq.symm"),
         ("MetaKernel/ExactTransport.lean",
          "  case count => exact Iff.rfl",
          "  case count => exact ⟨Eq.symm, Eq.symm⟩"),
         ("MetaKernel/Gate.lean",
          "    have impossible : (1 : Nat) = 2 := count",
          "    have impossible : (2 : Nat) = 1 := count"),
         ("MetaKernel/Gate.lean",
          "  · show ¬ ((minimizers (fun _ => (0 : Int)) [false, true]).length =\n"
          "      (minimizers (fun b : Bool => if b then (1 : Int) else 0) [false, true]).length)",
          "  · show ¬ ((minimizers (fun b : Bool => if b then (1 : Int) else 0) [false, true]).length =\n"
          "      (minimizers (fun _ => (0 : Int)) [false, true]).length)"),
     ),
     "pin": REFLECTION_LICENSE, "declarations": True},

    {"id": "table-admits-weak-for-all-ties", "file": "MetaKernel/QuestionKinds.lean",
     "old": "  | .allTies, .weak, _ => false\n", "new": "  | .allTies, .weak, _ => true\n",
     "decision": True,
     "diagnostic_text": "¬admits QuestionKind.allTies CertificateKind.weak Shape.setLevel = true",
     "expect": "sound_of_admits"},
    {"id": "table-refuses-strict-for-all-ties", "file": "MetaKernel/QuestionKinds.lean",
     "old": "  | .allTies, _, _ => true\n", "new": "  | .allTies, _, _ => false\n",
     "expect": "not_sound_of_refuses"},
    {"id": "table-admits-set-level-strict-for-ordered-minimizers", "file": "MetaKernel/QuestionKinds.lean",
     "old": "  | _, _, .setLevel => false\n", "new": "  | _, _, .setLevel => true\n",
     "decision": True,
     "diagnostic_text": "¬admits QuestionKind.orderedMinimizers CertificateKind.strict Shape.setLevel = true",
     "expect": "ordered_of_admits"},
    {"id": "count-criterion-without-kept-optimum", "file": "MetaKernel/QuestionKinds.lean",
     "old": "    (hkept : ∃ a, a ∈ xs ∧ isMin score xs a = true ∧ keep a = true) :\n"
            "    (minimizers score (xs.filter keep)).length = (minimizers score xs).length ↔",
     "new": "    :\n    (minimizers score (xs.filter keep)).length = (minimizers score xs).length ↔",
     "proof_replacement": (
         "    rw [minimizers_filter score keep xs hkept] at h\n",
         "    have hkept : ∃ a, a ∈ xs ∧ isMin score xs a = true ∧ keep a = true := by assumption\n"
         "    rw [minimizers_filter score keep xs hkept] at h\n",
     ),
     "expect": "count_exact_criterion"},
    {"id": "label-rule-lets-a-bound-become-exact", "file": "MetaKernel/Gate.lean",
     "old": "    (decide (evidence = claim) && (decide (evidence = .exact) || bridge))\n",
     "new": "    (decide (claim = .exact) || (decide (evidence = claim) && bridge))\n",
     "proof_replacement": BOUNDED_UPGRADE_OBLIGATION,
     "decision": True,
     "diagnostic_text": BOUNDED_UPGRADE_DECISION,
     "expect": "labelAdmits_iff"},
    {"id": "zero-gap-label-rule-also-upgrades-bounded-to-exact", "file": "MetaKernel/Gate.lean",
     "old": "  decide (evidence = .exact ∧ claim = .bounded) ||\n",
     "new": "  decide ((evidence = .exact ∧ claim = .bounded) ∨\n"
            "    (evidence = .bounded ∧ claim = .exact)) ||\n",
     "proof_replacement": BOUNDED_UPGRADE_OBLIGATION,
     "decision": True,
     "diagnostic_text": BOUNDED_UPGRADE_DECISION,
     "expect": "labelAdmits_iff"},
    {"id": "scope-rule-admits-a-changed-scope", "file": "MetaKernel/Gate.lean",
     "old": "  | .changed => false\n", "new": "  | .changed => true\n",
     "decision": True, "diagnostic_text": "¬reuseAdmits ScopeRelation.changed = true",
     "expect": "reuseAdmits_iff"},
    {"id": "transport-rule-carries-an-absence-one-way", "file": "MetaKernel/Gate.lean",
     "old": "  | .negative, .oneWay => false\n", "new": "  | .negative, .oneWay => true\n",
     "decision": True,
     "diagnostic_text": "¬existenceTransportAdmits Polarity.negative TransportKind.oneWay = true",
     "expect": "existenceTransportAdmits_iff"},
    {"id": "reuse-without-the-same-verdict", "file": "MetaKernel/Reuse.lean",
     "old": "    (evidence : Holds marks old w) (legalNow : new.legal w)\n"
            "    (sameVerdict : new.verdict w = old.verdict w) : Holds marks new w :=\n"
            "  ⟨legalNow, sameVerdict ▸ evidence.2⟩",
     "new": "    (evidence : Holds marks old w) (legalNow : new.legal w) : Holds marks new w :=\n"
            "  ⟨legalNow, evidence.2⟩",
     "expect": "reuse"},
    {"id": "rearrangement-serves-order-and-identity", "file": "MetaKernel/ExactTransport.lean",
     "old": "    (hq : q ≠ .orderedMinimizers ∧ q ≠ .witnessIdentity) :\n", "new": "    :\n",
     "proof_replacement": (
         "    PreservedAlong q score score' d xs ys := by\n  obtain ⟨hperm, keeps⟩ := h\n",
         "    PreservedAlong q score score' d xs ys := by\n"
         "  have hq : q ≠ .orderedMinimizers ∧ q ≠ .witnessIdentity := by assumption\n"
         "  obtain ⟨hperm, keeps⟩ := h\n",
     ),
     "expect": "perm_transport_sound"},
    {"id": "exact-transport-without-score-keeping", "file": "MetaKernel/ExactTransport.lean",
     "old": "  ys.map d = xs ∧ ∀ y, y ∈ ys → score' y = score (d y)\n\n/-- A transport that is exact up to order",
     "new": "  ys.map d = xs ∧ ∀ y, y ∈ ys → score' y = score' y ∧ score (d y) = score (d y)\n\n"
            "/-- A transport that is exact up to order",
     "expect": "exact_transport_sound"},
    {"id": "accepted-count-rule-admits-a-two-way-transport", "file": "MetaKernel/Gate.lean",
     "old": "  | .oneToOneKeepsScores => true\n  | _ => false\n",
     "new": "  | .oneToOneKeepsScores => true\n  | .twoWay => true\n  | _ => false\n",
     "decision": True, "diagnostic_text": "¬acceptedCountTransportAdmits TransportKind.twoWay = true",
     "expect": "acceptedCountTransportAdmits_iff"},
    # Fix round 2: the transport rule must not carry a count again, and the counterexample must use two scores.
    {"id": "transport-rule-carries-a-count-again", "file": "MetaKernel/Gate.lean",
     "old": "  | _ => (decide (q = .existence) && existenceTransportAdmits pol tr) || scoredTransportAdmits q tr\n",
     "new": "  | _ => (decide (q = .existence) && existenceTransportAdmits pol tr) || "
            "scoredTransportAdmits q tr || decide (q = .count)\n",
     "earlier_obligation": "count_over_a_transport_is_refused",
     "expect": "gate_sound"},
    {"id": "keeps-scores-word-declared-without-its-score-obligation", "file": "MetaKernel/Gate.lean",
     "old": "  ∀ y, q.Judge y → score' y = score (s.decode y)\n",
     "new": "  ∀ y, q.Judge y → score' y = score' y ∧ score (s.decode y) = score (s.decode y)\n",
     "expect": "one_to_one_keeps_scores_sound"},
    {"id": "scored-transport-checks-an-unbound-decoder", "file": "MetaKernel/Gate.lean",
     "old": "    (keeps : KeepsScores s.toTwoWay.toShift score score')\n",
     "new": "    (keeps : ∃ d : q.Witness → p.Witness, ∀ y, q.Judge y → score' y = score (d y))\n",
     "proof_replacement": (
         CHECKED_SCORED_PROOF,
         "  classical\n  have keeps : KeepsScores s.toTwoWay.toShift score score' := by assumption\n"
         "  obtain ⟨nodup, members, _⟩ := Transport.oneToOne_count s ys ny allY\n",
     ),
     "expect": "one_to_one_keeps_scores_sound"},
    {"id": "scored-transport-accepts-duplicate-witnesses", "file": "MetaKernel/Gate.lean",
     "old": "(nx : xs.Nodup) (ny : ys.Nodup)",
     "new": "(nx : xs.Nodup ∨ xs ≠ []) (ny : ys.Nodup ∨ ys ≠ [])",
     "proof_replacement": (
         CHECKED_SCORED_PROOF,
         "  classical\n  have nx : xs.Nodup := by assumption\n"
         "  have ny : ys.Nodup := by assumption\n"
         "  obtain ⟨nodup, members, _⟩ := Transport.oneToOne_count s ys ny allY\n",
     ),
     "expect": "one_to_one_keeps_scores_sound"},
    {"id": "scored-transport-allows-omitted-source-witnesses", "file": "MetaKernel/Gate.lean",
     "old": "    (allX : ∀ x, x ∈ xs ↔ p.Judge x) (allY : ∀ y, y ∈ ys ↔ q.Judge y)\n"
            "    (keeps : KeepsScores s.toTwoWay.toShift score score')\n",
     "new": "    (allX : ∀ x, x ∈ xs → p.Judge x) (allY : ∀ y, y ∈ ys ↔ q.Judge y)\n"
            "    (keeps : KeepsScores s.toTwoWay.toShift score score')\n",
     "proof_replacement": (
         "    have same : x ∈ ys.map s.toTwoWay.toShift.decode ↔ x ∈ xs :=\n"
         "      (members x).trans (allX x).symm\n",
         "    have complete : p.Judge x → x ∈ xs := by assumption\n"
         "    have same : x ∈ ys.map s.toTwoWay.toShift.decode ↔ x ∈ xs :=\n"
         "      (members x).trans ⟨complete, allX x⟩\n",
     ),
     "expect": "one_to_one_keeps_scores_sound"},
    {"id": "scored-transport-trusts-empty-lists", "file": "MetaKernel/Gate.lean",
     "old": "    (allX : ∀ x, x ∈ xs ↔ p.Judge x) (allY : ∀ y, y ∈ ys ↔ q.Judge y)\n"
            "    (keeps : KeepsScores s.toTwoWay.toShift score score')\n",
     "new": "    (allX : xs = [] ∨ ∀ x, x ∈ xs ↔ p.Judge x)\n"
            "    (allY : ys = [] ∨ ∀ y, y ∈ ys ↔ q.Judge y)\n"
            "    (keeps : KeepsScores s.toTwoWay.toShift score score')\n",
     "proof_replacement": (
         CHECKED_SCORED_PROOF,
         "  classical\n  have allX : ∀ x, x ∈ xs ↔ p.Judge x := by assumption\n"
         "  have allY : ∀ y, y ∈ ys ↔ q.Judge y := by assumption\n"
         "  obtain ⟨nodup, members, _⟩ := Transport.oneToOne_count s ys ny allY\n",
     ),
     "expect": "one_to_one_keeps_scores_sound"},
    {"id": "scored-transport-checks-only-the-pruned-target", "file": "MetaKernel/Gate.lean",
     "old": "      KeepsScores s.toTwoWay.toShift score score' →\n      Preserved kind score' ys zs →",
     "new": "      (∀ y, y ∈ zs → score' y = score (s.toTwoWay.toShift.decode y)) →\n"
            "      Preserved kind score' ys zs →",
     "expect": "scoredTransport_sound"},
    {"id": "zero-gap-interval-from-membership-alone", "file": "MetaKernel/ExactTransport.lean",
     "old": "    (ha : Optimal score (· ∈ xs) a) :\n    NumericBound",
     "new": "    (ha : a ∈ xs) :\n    NumericBound",
     "proof_replacement": (
         "  refine ⟨⟨ha.2, ⟨a, ha.1, Int.le_refl _⟩⟩, ?_, ?_⟩\n",
         "  have ha : Optimal score (· ∈ xs) a := ⟨ha, by assumption⟩\n"
         "  refine ⟨⟨ha.2, ⟨a, ha.1, Int.le_refl _⟩⟩, ?_, ?_⟩\n",
     ),
     "expect": "exact_optimum_numeric_bound"},
    {"id": "scored-estimated-bound-is-treated-as-an-answer", "file": "MetaKernel/Gate.lean",
     "old": "  else if ¬ ClaimAnswers m then .claimIsNotAnAnswer\n",
     "new": "  else if ¬ (m.claim = .exact ∨ m.question = .bound) then .claimIsNotAnAnswer\n",
     "expect": "gate_iff"},
    {"id": "count-counterexample-proof-rejects-changed-target-score", "file": "MetaKernel/Gate.lean",
     "old": "    fun _ => 0, [false, true], [false, true], ?_, ?_, ?_, ?_, ?_⟩\n",
     "new": "    fun b : Bool => if b then 1 else 0, [false, true], [false, true], ?_, ?_, ?_, ?_, ?_⟩\n",
     "expect": "count_is_not_sound_over_a_one_to_one_transport",
     "diagnostic_text": "'show' tactic failed, pattern"},
    {"id": "value-cover-with-the-dependence-assumed-on-the-probes-only", "file": "MetaKernel/Summary.lean",
     "old": "(g : V → A) (depends : ∀ w, w ∈ members → q w = g (coord w))",
     "new": "(g : V → A) (depends : ∀ w, w ∈ probes → q w = g (coord w))",
     "expect": "value_cover_refutes_one_coordinate"},
    {"id": "family-filter-that-may-drop-family-members", "file": "MetaKernel/Family.lean",
     "old": "    (keeps : ∀ x, x ∈ xs → fam x = true → keep x = true) :\n"
            "    CertIn .strict score fam xs (xs.filter keep) :=\n"
            "  ⟨fun _ hx => (List.mem_filter.mp hx).1,\n"
            "    fun x hx hd hf => absurd (List.mem_filter.mpr ⟨hx, keeps x hx hf⟩) hd⟩",
     "new": "    : CertIn .strict score fam xs (xs.filter keep) := by\n"
            "  refine ⟨fun _ hx => (List.mem_filter.mp hx).1, ?_⟩\n"
            "  intro x hx hd hf\n"
            "  have selected : keep x = true := by assumption\n"
            "  exact absurd (List.mem_filter.mpr ⟨hx, selected⟩) hd",
     "expect": "filter_is_strict"},
    {"id": "false-statement-weak-keeps-all-ties", "file": "MetaKernel/QuestionKinds.lean",
     "old": "\nend MetaKernel\n",
     "new": "\ntheorem planted_false : admits .allTies .weak .setLevel = true := by decide\n"
            "\nend MetaKernel\n",
     "decision": True, "diagnostic_text": "admits QuestionKind.allTies CertificateKind.weak Shape.setLevel = true",
     "expect": "planted_false"},
)


def proof_diagnostic(control_id, theorem, lines, errors):
    starts = [n for n, line in enumerate(lines, 1)
              if re.match(rf"theorem\s+{re.escape(theorem)}\b", line)]
    if len(starts) != 1:
        raise ValueError(f"control {control_id}: expected declaration not found once")
    begin = starts[0]
    end = next((n for n, line in enumerate(lines, 1)
                if n > begin and re.match(r"(theorem|def|structure|inductive|end|#print|/--|/-!)", line)),
               len(lines) + 1)
    diagnostic = next((error[2] for error in errors if begin <= int(error[1]) < end), None)
    if diagnostic is None:
        raise ValueError(f"control {control_id} was not rejected at {theorem}")
    if re.search(r"unknown identifier|invalid field|invalid projection|function expected at|"
                 r"unexpected token|failed to synthesize", diagnostic, re.I):
        raise ValueError(f"control {control_id} did not build: {diagnostic}")
    return diagnostic.lstrip(": ")


def run_controls(snapshots, order, pins, manifest, modules):
    results = []
    digest = lambda data: hashlib.sha256(data).hexdigest()
    for control in CONTROLS:
        relative = Path(control["file"])
        source = snapshots[relative].decode()
        edits = [(control["file"], control["old"], control["new"])]
        if "proof_replacement" in control:
            edits.append((control["file"], *control["proof_replacement"]))
        edits.extend(control.get("replacements", ()))
        changes = {}
        for file, before, after in edits:
            path = Path(file)
            content = changes.get(path, snapshots[path]).decode()
            if content.count(before) != 1:
                raise ValueError(f"control anchor is not unique: {control['id']} ({file})")
            changes[path] = content.replace(before, after).encode()
        mutated = changes[relative]
        declaration_control = control.get("declarations", False)
        theorem = control.get("pin")
        stop = Path(*theorem.split(".")[:-1]).with_suffix(".lean") if declaration_control else relative
        with tempfile.TemporaryDirectory(prefix="meta-kernel-control-") as directory:
            temp = Path(directory)
            source_root, build = temp / "source", temp / "build"
            build.mkdir()
            for path, content in snapshots.items():
                target = source_root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(changes.get(path, content))
            code, output = None, ""
            for path in order:
                # Declaration controls also elaborate the unchanged license against the changed declarations.
                module = ".".join(path.with_suffix("").parts)
                out = build / path.with_suffix(".olean")
                out.parent.mkdir(parents=True, exist_ok=True)
                limit_errors = path == stop and not theorem and not control.get("earlier_obligation")
                diagnostic_limit = (f"-DmaxErrors={CONTROL_MAX_ERRORS}",) if limit_errors else ()
                code, output = clp.lean(VERSION, "-DwarningAsError=true", *diagnostic_limit, "--root", source_root,
                                        "-o", out, source_root / path, search_path=build)
                if code and (declaration_control or path != stop):
                    raise ValueError(f"control {control['id']}: {module} failed before the mutant\n{output}")
                if declaration_control:
                    expected = {name: manifest[name] for name in stated_theorems(snapshots[path].decode())}
                    clp.check_output(output, expected, ALLOWED)
                    if path in changes or path == stop:
                        clp.replay_module(VERSION, module, build)
                        clp.emit(f"CONTROL REPLAY {control['id']}: {module} exit 0")
                if path == stop:
                    break
            clp.emit(f"CONTROL {control['id']}: Lean exit {code}\n{output}")
            if theorem:
                if code != 0:
                    raise ValueError(f"control {control['id']} must elaborate before checking its pin")
                if not declaration_control:
                    expected = {name: manifest[name] for name in stated_theorems(source)}
                    clp.check_output(output, expected, ALLOWED)
                    clp.replay_module(VERSION, ".".join(stop.with_suffix("").parts), build)
                expected_error = DeclarationPinMismatch if declaration_control else StatementPinMismatch
                try:
                    checked = check_license_pin(build, theorem, pins[theorem], modules)
                except expected_error as refused:
                    if control.get("pin_pass"):
                        raise
                    clp.emit(f"CONTROL {control['id']}: {refused}")
                    results.append({"control": control["id"], "rejected_at": str(refused),
                                    "kind": "declaration-pin" if declaration_control else "statement-pin",
                                    "lean_exit": code, "normal_sha256": digest(snapshots[relative]),
                                    "mutated_sha256": digest(mutated),
                                    "changed_modules": {str(path): digest(raw) for path, raw in changes.items()}})
                    continue
                if control.get("pin_pass"):
                    clp.emit(f"CONTROL {control['id']}: both pins match")
                    results.append({"control": control["id"], "kind": "pin-agreement", "lean_exit": code,
                                    "normal_sha256": digest(snapshots[relative]), "mutated_sha256": digest(mutated),
                                    "statement_sha256": checked["statement_sha256"],
                                    "declaration_sha256": checked["declaration_sha256"]})
                    continue
                raise ValueError(f"control {control['id']} bypassed its pin")
        if code != 1:
            raise ValueError(f"control {control['id']} must exit with a Lean error, got {code}")
        # Check the first obligation. When a control names a second affected
        # theorem, also require that proof to fail at its own declaration.
        lines = mutated.decode().split("\n")
        errors = list(re.finditer(r":(\d+):\d+: error([^\n]*)", output))
        earlier = control.get("earlier_obligation")
        if earlier:
            proof_diagnostic(control["id"], earlier, lines, errors[:1])
        diagnostic = proof_diagnostic(control["id"], control["expect"], lines, errors if earlier else errors[:1])
        decided = "Tactic `decide` proved that the proposition" in diagnostic
        if control.get("decision") and not decided:
            raise ValueError(f"control {control['id']} did not reach its Lean decision: {diagnostic}")
        if "diagnostic_text" in control and control["diagnostic_text"] not in output:
            raise ValueError(f"control {control['id']} missed its expected diagnostic: {diagnostic}")
        results.append({"control": control["id"], "rejected_at": control["expect"], "exit": code,
                        "kind": "lean-decision" if decided else "proof-obligation",
                        "diagnostic": diagnostic,
                        "normal_sha256": digest(snapshots[relative]),
                        "mutated_sha256": digest(mutated)})
    return results


def inventory_bytes(snapshots, order, stated, named, scope_format):
    read = {}
    for path in order:
        for name, reading in stated_theorems(snapshots[path].decode()).items():
            if reading is None:
                raise ValueError(f"theorem without an English reading: {name}")
            read[name] = reading
    lines = ["# Theorems of the meta-kernel rulebook", "",
             "Generated by `python3 -B tools/check_meta_kernel_proofs.py --theorems FILE` from the readings in the",
             "sources and the axiom manifest. \"none\" means the theorem depends on no axioms.", "",
             "The inventory follows the rulebook layout. Start named theorem declarations at column one",
             "with plain `theorem`, place the reading in the preceding doc comment, and delimit",
             "namespaces with column-one `namespace NAME` and `end NAME`. Short theorem names",
             "must be unique within each source file. The module audit also checks compiled constants.", "",
             "| Theorem | Reading | Axioms |", "|---|---|---|"]
    for name in stated:
        text = read[name].replace("|", "\\|")
        lines.append(f"| `{name}` | {text} | {', '.join(named[name]) or 'none'} |")
    lines += ["", "## Scored license pin", "",
              f"Scope format `{scope_format}` binds two digests for `checked_reflection_keeps_scores`.",
              "`licensing_statement_sha256` hashes the JSON array of the normalized kernel type",
              "and the ordered universe parameter names from the compiled theorem.",
              "`licensing_declaration_sha256` hashes the reached declaration records.",
              "Starting at the compiled theorem type, the traversal follows constants and projection",
              "structures through local types, definition bodies, inductive constructor lists,",
              "constructors' parent inductives, and recursor rule constructors and right-hand sides.",
              "Compiled module ownership limits the traversal to the audited proof modules.",
              "The installed Lean core and Std library supply the trusted primitives.", "",
              "Each reached local constant contributes its declaration kind, normalized type, and ordered",
              "universe parameter names. Definitions add their normalized values. Inductives add their",
              "parameter and index counts and ordered constructor names. Constructors add their parent",
              "inductive, constructor index, parameter count, and field count. Recursors add their",
              "parameter, index, motive, and minor premise counts, their K-reduction flag, and ordered",
              "rules with constructor name, field count, and normalized right-hand side.",
              "Theorems, axioms, opaques, and quotient constants contribute the common fields.",
              "The expression encoding preserves kernel expression structure, including binder",
              "annotations and universe arguments, and discards term binder names and source metadata.",
              "Every retained Lean name is encoded recursively with distinct tags for the anonymous root,",
              "string components and numeric components. Closure keys are the compact JSON of those structures.",
              "For the closure, SHA-256 hashes each tagged declaration record, then the name-to-digest",
              "map. All hashes use compact ASCII-escaped JSON with sorted object keys, encoded as UTF-8.", "",
              "The traversal starts from the proposition. Lean replay checks proof steps such as",
              "`MetaKernel.mem_minimizers` against that proposition, and the axiom audit checks the",
              "assumptions used by the proof."]
    lines += ["", "## The gate's vocabulary", "",
              "The Lean table tool prints these descriptions of the rules and their intended interpretations",
              "in `proofs/meta-kernel/gate-table.json`. The Python gate carries the same wording.", ""]
    for group, words in json.loads(TABLE.read_text())["meanings"].items():
        lines += [f"### {group}", ""]
        if group == "family":
            lines += ["The answer is read over the retained family members; a checker whose retained list is the",
                      "family itself says so.", ""]
        lines += [f"- **{word}**: {sentence}" for word, sentence in words.items()] + [""]
    lines += OVER_REFUSALS
    lines += ["## Remark on zero-gap claims", "",
              "The Exact branch of a zero-gap Bounded claim supplies the premise of",
              "`exact_optimum_numeric_bound` when the Exact judge checks optimality.", ""]
    return ("\n".join(lines) + "\n").encode("utf-8")


class TheoremInventoryMismatch(ValueError):
    """The checked-in inventory is stale."""


def check_inventory(generated, committed):
    if generated != committed:
        raise TheoremInventoryMismatch(
            "generated theorem inventory differs from proofs/meta-kernel/THEOREMS.md; "
            "regenerate with --theorems FILE and review the diff")


def run_inventory_control(snapshots, order, stated, named, scope_format, committed):
    relative = Path("MetaKernel/Family.lean")
    normal = snapshots[relative]
    reading = b"Reading (the generalised literal-filter rule)"
    if normal.count(reading) != 1:
        raise ValueError("inventory control reading anchor is not unique")
    mutated = normal.replace(reading, b"Reading (the generalised literal-filter rule, edited)")
    generated = inventory_bytes({**snapshots, relative: mutated}, order, stated, named, scope_format)
    try:
        check_inventory(generated, committed)
    except TheoremInventoryMismatch as refused:
        clp.emit(f"CONTROL theorem-reading-changes: {refused}")
        return {"control": "theorem-reading-changes", "kind": "inventory",
                "rejected_at": str(refused), "normal_sha256": hashlib.sha256(normal).hexdigest(),
                "mutated_sha256": hashlib.sha256(mutated).hexdigest()}
    raise ValueError("changed theorem reading bypassed the inventory check")


NAME_COLLISION_CONTROL = """

private def checkNameCollision : IO Unit := do
  let flat := Name.str .anonymous "#x.y"
  let dotted := Name.str (Name.str .anonymous "#x") "y"
  unless flat != dotted && flat.toString == dotted.toString do
    throw (IO.userError "name collision setup failed")
  unless (normalizedValue (.const flat [])).compress !=
      (normalizedValue (.const dotted [])).compress && nameKey flat != nameKey dotted do
    throw (IO.userError "distinct Lean names share a pin encoding")

#eval checkNameCollision
"""


def run_name_control():
    normal = LICENSE_TOOL.read_text()
    start = normal.index("private def nameValue : Name → Json")
    end = normal.index("private def nameKey", start)
    mutated = normal[:start] + "private def nameValue (name : Name) : Json := toJson name.toString\n\n" + normal[end:]
    with tempfile.TemporaryDirectory(prefix="meta-kernel-name-control-") as directory:
        fixture = Path(directory) / "NameCollision.lean"
        fixture.write_text(normal + NAME_COLLISION_CONTROL)
        code, output = clp.lean(VERSION, "-DwarningAsError=true", fixture)
        if code:
            raise ValueError(f"structured name fixture failed: {output}")
        fixture.write_text(mutated + NAME_COLLISION_CONTROL)
        code, output = clp.lean(VERSION, "-DwarningAsError=true", fixture)
    clp.emit(f"CONTROL equal-print-lean-names: Lean exit {code}\n{output}")
    diagnostic = "distinct Lean names share a pin encoding"
    if code != 1 or re.findall(r": error[:(].*", output) != [f": error: {diagnostic}"]:
        raise ValueError("display-name mutation did not reach the name-collision check")
    return {"control": "equal-print-lean-names", "kind": "lean-evaluation", "lean_exit": code,
            "normal_lean_exit": 0, "rejected_at": diagnostic,
            "normal_sha256": hashlib.sha256(normal.encode()).hexdigest(),
            "mutated_sha256": hashlib.sha256(mutated.encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--report", type=Path, help="retain all module audits as JSON")
    parser.add_argument("--transcript", type=Path, help="retain the complete transcript")
    parser.add_argument("--theorems", type=Path, help="write the table of theorems, readings and axioms")
    parser.add_argument("--print-table", action="store_true",
                        help="emit the Lean-computed decision tables in place of the byte comparison")
    args = parser.parse_args()
    clp.ALLOWED = ALLOWED  # the reused gate reads this module global at each check
    files = clp.proof_files(PROOFS)
    if not files:
        raise ValueError("no proof files")
    manifest_bytes = (PROOFS / "AXIOMS.json").read_bytes()
    named = json.loads(manifest_bytes)
    sys.path.insert(0, str(ROOT / "integrations" / "zal"))
    from meta_gate_scores import ENCODINGS, SCORED_SCOPE_FORMAT
    pins = {}
    for encoding in ENCODINGS.values():
        theorem = encoding.licensing_theorem
        digests = (encoding.licensing_statement_sha256, encoding.licensing_declaration_sha256)
        if theorem not in named or any(len(digest) != SHA256_HEX_LENGTH or not re.fullmatch(r"[0-9a-f]+", digest)
                                       for digest in digests):
            raise ValueError(f"registered encoding has an unpinned theorem: {theorem}")
        if pins.setdefault(theorem, digests) != digests:
            raise ValueError(f"registered encodings disagree on pins for {theorem}")
    snapshots = {path.relative_to(PROOFS): path.read_bytes() for path in files}
    order = import_order(snapshots)
    modules = frozenset(".".join(p.with_suffix("").parts) for p in snapshots)
    stated = [name for path in order for name in stated_theorems(snapshots[path].decode())]
    if len(set(stated)) != len(stated):
        raise ValueError("a theorem name is stated twice")
    if set(stated) != set(named):
        raise ValueError("stated theorems and the axiom manifest differ: "
                         f"unlisted {sorted(set(stated) - set(named))}, "
                         f"unstated {sorted(set(named) - set(stated))}")
    generated = inventory_bytes(snapshots, order, stated, named, SCORED_SCOPE_FORMAT)
    committed = INVENTORY.read_bytes()
    if args.theorems and args.theorems.resolve() != INVENTORY.resolve():
        args.theorems.write_bytes(generated)
    check_inventory(generated, committed)
    code, output = clp.lean(VERSION, "--version")
    if code or f"version {VERSION}," not in output:
        raise ValueError(f"wrong or unavailable Lean {VERSION}: {output}")
    clp.emit(output.strip())
    auditor_source = auditor_text()
    results = {"schema": "zeno-fcis/meta-kernel-proof-check/4", "toolchain": VERSION,
               "source_sha256": {str(p): hashlib.sha256(b).hexdigest() for p, b in snapshots.items()},
               "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
               "gate_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               "license_tool_sha256": hashlib.sha256(LICENSE_TOOL.read_bytes()).hexdigest(),
               "reused_gate_sha256": hashlib.sha256(Path(clp.__file__).read_bytes()).hexdigest(),
               "auditor_sha256": hashlib.sha256(auditor_source.encode()).hexdigest(),
               "allowed_axioms": sorted(ALLOWED), "theorems": len(stated),
               "inventory_sha256": hashlib.sha256(generated).hexdigest(), "controls": []}
    with tempfile.TemporaryDirectory(prefix="meta-kernel-proof-check-") as directory:
        temp = Path(directory)
        source_root, build = temp / "source", temp / "build"
        build.mkdir()
        auditor = temp / "AuditModule.lean"
        auditor.write_text(auditor_source)
        for relative, content in snapshots.items():
            path = source_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        packets, seen = [], set()
        for relative in order:
            packet, reports = clp.check_module(VERSION, source_root / relative, source_root, build,
                                               named, auditor, modules)
            if seen & reports:
                raise ValueError("named theorem reported by multiple proof modules")
            seen |= reports
            packets.append(packet)
        if seen != set(named):
            raise ValueError(f"named axiom manifest coverage differs: {sorted(set(named) - seen)}")
        results["modules"] = packets
        results["statement_pins"] = {theorem: check_license_pin(build, theorem, digests, modules)
                                     for theorem, digests in pins.items()}
        table = run_table(build)
    table_bytes = table.encode("utf-8")
    if args.print_table:
        sys.stdout.write(table)
    elif table_bytes != TABLE.read_bytes():
        raise ValueError("the Lean-computed decision tables differ from proofs/meta-kernel/gate-table.json")
    results["table_sha256"] = hashlib.sha256(table_bytes).hexdigest()
    if args.controls:
        results["controls"] = [run_inventory_control(snapshots, order, stated, named,
                                                     SCORED_SCOPE_FORMAT, committed),
                               run_name_control()]
        results["controls"].extend(run_controls(snapshots, order, pins, named, modules))
    if args.report:
        args.report.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    table_status = "decision tables emitted" if args.print_table else "decision table bytes equal"
    clp.emit(f"PASS: {len(stated)} stated theorems kernel-replayed on Lean {VERSION}, axioms audited for every "
             f"module constant, manifest exact, inventory equal, license pins match, {table_status}, "
             f"controls: {len(results['controls'])}")
    if args.transcript:
        args.transcript.write_text("\n".join(clp.TRANSCRIPT) + "\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        raise SystemExit(str(error)) from error
