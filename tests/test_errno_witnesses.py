"""The errno map, tested two ways: by running the kernel and by reading it.

The witnesses make the kernel produce a constant and check the bucket against what the
scenario was. The audit puts the kernel's own one-line cause next to every constant, so none
is classified without a stated reason. Both are enforced, and the audit carries a control:
removing an adjudication must make the disagreement reappear, or the check is blind.
"""

from __future__ import annotations

import errno
import subprocess
import tempfile
from pathlib import Path

import pytest

from analysis import errno_causes
from analysis.errno_map import CAPACITY
from benchmarks.errno_witnesses import LOOKUP, WITNESSES, run_witness

CONDITIONS = {"C1", "C2", "C3", "C4", "C5"}


def _admin_available() -> bool:
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True,
                              check=False).returncode == 0
    except FileNotFoundError:
        return False


@pytest.fixture(scope="module")
def obtained() -> dict[str, int | str | None]:
    results: dict[str, int | str | None] = {}
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        witnessed: set[str] = set()
        for witness in WITNESSES:
            if witness.via == "alias":
                continue
            if witness.privilege == "admin" and not _admin_available():
                results[witness.constant] = "skipped"
                continue
            value = run_witness(witness, base)
            if value is None and witness.privilege == "admin":
                # The environment would not produce it: a namespace, a remount. The user
                # tier stays strict, and verify.sh asserts the aggregate count, so an
                # admin witness that silently broke is still caught.
                results[witness.constant] = "skipped"
                continue
            results[witness.constant] = value
            if value == getattr(errno, witness.constant, None):
                witnessed.add(witness.constant)
        for witness in WITNESSES:
            if witness.via == "alias":
                results[witness.constant] = run_witness(witness, base, witnessed)
    return results


@pytest.mark.parametrize("witness", WITNESSES, ids=[w.constant for w in WITNESSES])
def test_the_constant_is_reproduced_and_bucketed_as_the_scenario_says(witness, obtained):
    value = obtained[witness.constant]
    if value == "skipped":
        pytest.skip("the environment would not produce this witness")
    assert value == getattr(errno, witness.constant), f"{witness.constant} -> {value}"
    assert LOOKUP[witness.constant] == witness.scenario


def test_every_condition_has_at_least_one_witness():
    covered = {witness.scenario for witness in WITNESSES}
    assert CONDITIONS <= covered, f"no witness for {sorted(CONDITIONS - covered)}"


def test_the_witness_set_does_not_invent_constants():
    assert all(w.constant in LOOKUP for w in WITNESSES)


def test_every_constant_is_audited_against_the_kernels_wording():
    assert errno_causes.unaudited() == []


def test_aliases_inherit_their_twins_cause():
    table = errno_causes.audited()
    for alias, twin in (("EWOULDBLOCK", "EAGAIN"), ("EDEADLOCK", "EDEADLK"),
                        ("ENOTSUP", "EOPNOTSUPP")):
        cause, inherited_from = table[alias]
        assert inherited_from == twin
        assert cause == table[twin][0]


def test_the_capacity_family_matches_the_kernel_wording():
    assert errno_causes.capacity_disagreements() == []
    assert len(CAPACITY) == 17


def test_the_capacity_check_would_catch_a_disagreement(monkeypatch):
    monkeypatch.delitem(errno_causes.ADJUDICATED, "ELOOP")
    problems = errno_causes.capacity_disagreements()
    assert any(name == "ELOOP" for name, _, _ in problems), "the check cannot see ELOOP"
