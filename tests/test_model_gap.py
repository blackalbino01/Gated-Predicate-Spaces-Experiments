"""The boundary of each model, asserted rather than sampled.

`test_false_positive_hunt.py` shows the models agree inside their probe space. This pins the
cases outside it: one per oracle, each a disagreement, each with the direction that was
claimed for it. A gap that stops reproducing fails here, and a gap that reproduces in the
other direction fails too.
"""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

import pytest

from benchmarks.model_gap import ADMIT, DECLINE, GAPS, REFUSE
from oracles.sqlite_ledger import DDL, SqliteLedgerAdapter


def _verdicts(gap):
    with tempfile.TemporaryDirectory() as tmp:
        return gap.run(Path(tmp))


@pytest.mark.parametrize("gap", GAPS, ids=lambda g: g.oracle)
def test_the_model_and_the_system_disagree(gap):
    model, system = _verdicts(gap)
    assert model != system, f"{gap.oracle}: the model matches the system here"


@pytest.mark.parametrize("gap", GAPS, ids=lambda g: g.oracle)
def test_the_direction_is_the_one_stated(gap):
    model, system = _verdicts(gap)
    if gap.direction == "model stricter":
        assert (model, system) == (REFUSE, ADMIT)
    elif gap.direction == "model laxer":
        assert (model, system) == (ADMIT, REFUSE)
    else:
        assert gap.direction == "system declines"
        assert system == DECLINE


def test_no_case_has_both_admitting():
    """P3: where the model is laxer the system refuses, so the system is the backstop."""
    for gap in GAPS:
        model, system = _verdicts(gap)
        assert not (model == ADMIT and system == ADMIT), f"{gap.oracle}: both admitted"


def test_the_schema_carries_a_field_the_table_does_not_have():
    """The vocabulary gap: `present` is in the model's schema and in no column."""
    connection = sqlite3.connect(":memory:")
    connection.execute(DDL)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(orders)")}
    connection.close()
    assert "present" in SqliteLedgerAdapter.schema
    assert "present" not in columns
