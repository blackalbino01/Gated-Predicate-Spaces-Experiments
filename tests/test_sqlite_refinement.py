"""Refinement (iii) against a real table, with a widening control.

A migration may narrow what the schema admits. It may not widen it. The check is a
satisfiability query rather than a grid, so a CHECK guard's narrow band cannot slip between
sample points, and the control is a migration that does widen: if the checker cannot see that
one, its "refinement" verdicts mean nothing.
"""

from __future__ import annotations

import pytest
import z3

from benchmarks.sqlite_refinement import MIGRATIONS, GRID, sqlite_accepts, widening_witness

REFINEMENTS = [name for name in MIGRATIONS if name != "widen_control"]


@pytest.mark.parametrize("name", REFINEMENTS)
def test_a_real_migration_admits_nothing_new(name):
    _, pred_a, _, pred_b = MIGRATIONS[name]
    assert widening_witness(pred_a, pred_b) is None


def test_dropping_a_bound_is_caught_with_a_witness():
    _, pred_a, _, pred_b = MIGRATIONS["widen_control"]
    witness = widening_witness(pred_a, pred_b)
    assert witness is not None, "the checker is blind to a widening migration"
    assert witness["qty"] == 0


def test_sqlite_accepts_the_widening_witness_after_and_rejects_it_before():
    schema_a, _, schema_b, _ = MIGRATIONS["widen_control"]
    row = {"qty": 0, "priority": 0}
    assert sqlite_accepts(schema_b, row) is True
    assert sqlite_accepts(schema_a, row) is False


@pytest.mark.parametrize("name", sorted(MIGRATIONS))
def test_sqlite_agrees_with_the_predicate_across_the_grid(name):
    schema_a, pred_a, schema_b, pred_b = MIGRATIONS[name]
    for row in GRID:
        values = {"qty": z3.IntVal(row["qty"]), "priority": z3.IntVal(row["priority"])}
        gate_b = z3.is_true(z3.simplify(pred_b(values)))
        gate_a = z3.is_true(z3.simplify(pred_a(values)))
        assert sqlite_accepts(schema_b, row) == gate_b
        assert sqlite_accepts(schema_a, row) == gate_a
