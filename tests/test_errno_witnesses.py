"""Every witnessed errno constant lands in the bucket the map assigns.

The classification is a claim about the world. These tests make the world produce each
constant and compare the bucket with what the scenario was: a permission refusal is C3, a
non-blocking retry is C2, an interruption is C5.

Two properties are enforced, not merely reported:

  * every constant in the witness set is reproduced, and lands where the map says;
  * every condition has at least one witness, so the paper's claim that all five are
    witnessed fails the suite if a witness is removed.

The privileged witnesses need CAP_SYS_ADMIN and are skipped, never passed, without it.
"""

from __future__ import annotations

import errno
import subprocess
import tempfile
from pathlib import Path

import pytest

from benchmarks.errno_witnesses import LOOKUP, WITNESSES, run_witness

CONDITIONS = {"C1", "C2", "C3", "C4", "C5"}


def _admin_available() -> bool:
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True,
                              check=False).returncode == 0
    except FileNotFoundError:
        return False


@pytest.mark.parametrize("witness", WITNESSES, ids=[w.constant for w in WITNESSES])
def test_the_constant_is_reproduced_and_bucketed_as_the_scenario_says(witness):
    if witness.privilege == "admin" and not _admin_available():
        pytest.skip("needs CAP_SYS_ADMIN")
    with tempfile.TemporaryDirectory() as tmp:
        obtained = run_witness(witness, Path(tmp))
    assert obtained == getattr(errno, witness.constant), f"{witness.constant} -> {obtained}"
    assert LOOKUP[witness.constant] == witness.scenario


def test_every_condition_has_at_least_one_witness():
    covered = {witness.scenario for witness in WITNESSES}
    assert CONDITIONS <= covered, f"no witness for {sorted(CONDITIONS - covered)}"


def test_the_witness_set_does_not_invent_constants():
    assert all(w.constant in LOOKUP for w in WITNESSES)
