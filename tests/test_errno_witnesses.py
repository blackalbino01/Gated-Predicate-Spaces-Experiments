"""Every witnessed errno constant lands in the bucket the map assigns.

The classification is a claim about the world. These tests make the world produce each
constant and compare the bucket with what the scenario was: a permission refusal is C3, a
non-blocking retry is C2, a broken pipe is C1. A constant that this environment cannot
produce is not silently passed; the witness list is explicit and the coverage is reported.
"""

from __future__ import annotations

import errno
import tempfile
from pathlib import Path

import pytest

from benchmarks.errno_witnesses import LOOKUP, WITNESSES


@pytest.mark.parametrize("constant,scenario_bucket,witness", WITNESSES,
                         ids=[w[0] for w in WITNESSES])
def test_the_constant_is_reproduced_and_bucketed_as_the_scenario_says(
    constant, scenario_bucket, witness
):
    with tempfile.TemporaryDirectory() as tmp:
        try:
            result = witness(Path(tmp))
            obtained = result if isinstance(result, int) else None
        except OSError as exc:
            obtained = exc.errno
    assert obtained == getattr(errno, constant), f"{constant} not reproduced: {obtained}"
    assert LOOKUP[constant] == scenario_bucket
