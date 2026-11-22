"""Shared allocations for the language qualification fixtures."""

from language_verdict.issue import NATIVE_MAX_CELLS, NATIVE_MAX_WORK
from language_verdict.model import MAX_EXPANDED_NODES

# Issued fixtures use up to three ordered tasks and two proposal attempts.
FIXTURE_TASKS = 3
FIXTURE_ATTEMPTS = 2
FIXTURE_ROWS = 8  # The largest Boolean/integer port product is 2 × 2 × 2.
# Initial verification needs at most one meaning call and one call per row.
# Each base/proposal run can take one admission and one decision per task.
# A learner can take at most one call per row plus its final decision.
# Add one vocabulary preflight and a render pass (admission and two readings).
FIXTURE_CALLS = (
    FIXTURE_TASKS * (1 + FIXTURE_ROWS)
    + (1 + FIXTURE_ATTEMPTS) * (1 + FIXTURE_TASKS)
    + FIXTURE_TASKS * (1 + FIXTURE_ROWS)
    + 1
    + 1 + 2
)


def fixture_allocations(surface_nodes):
    limits = {
        "surface_nodes": (surface_nodes, "nodes", "Exact surface cut of the supplied grammar."),
        "body_nodes": (7, "nodes", "Covers the fixture word bodies through a complete depth-three binary tree."),
        "definitions": (2, "words", "Paired-word tests need two; ordinary fixtures use at most one."),
        "expanded_nodes": (MAX_EXPANDED_NODES, "nodes", "Native expanded expression ceiling."),
        "expanded_depth": (32, "levels", "Baseline for fixtures that explicitly lower or raise the depth cut."),
        "rows": (FIXTURE_ROWS, "rows", "Three binary ports fit exactly."),
        "roots": (2048, "ranks", "Preserved fixture prefix; includes all 570 base/triple control ranks."),
        "attempts": (FIXTURE_ATTEMPTS, "attempts", "Two proposals exercise revision and exhaustion."),
        "native_work": (NATIVE_MAX_WORK, "steps", "Use the pinned learner's work ceiling."),
        "native_cells": (NATIVE_MAX_CELLS, "cells", "Use the pinned learner's cell ceiling."),
        "reading_rows": (16, "rows", "Covers a product of four binary argument carriers."),
        "check_calls": (FIXTURE_CALLS, "calls", "Bound original verification, history replay, and a new run."),
    }
    return {name: {"value": value, "unit": unit, "basis": "fixture",
                   "reason": reason, "evidence": __name__}
            for name, (value, unit, reason) in limits.items()}
