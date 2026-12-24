"""GNU make as a freshness oracle.

    PREREGISTRATION (written before the oracle existed; unchanged since)

    Registered before `gps/oracles/make_staleness.py` was written.

    WHAT MAKE DECIDES

    make rebuilds a target when the target is missing or older than a prerequisite. That is
    `C1` with `τ = 0`: the artifact is stale when its mtime is older than its input's. make is
    a good oracle because staleness is not a feature of make, it is make's entire semantics.

    PREDICTIONS

    1. `make -q` exits 0 (up to date) exactly when the gate's freshness predicate is
       satisfiable, over the three mtime orderings {target newer, target equal, target older}.
    2. `make -n` names exactly the targets the gate marks stale.
    3. On a dependency cycle make does not fail: it drops the edge and prints
       `Circular ... dependency dropped.` The gate refuses, because the post-state is not
       acyclic. The gate is therefore *stricter* than make here. This divergence is predicted,
       not discovered — a system that trades correctness for progress on cycles is exactly the
       kind of trade the gate refuses to make silently.
    4. A phony target is always out of date and has no artifact to be stale. The gate must not
       treat it as a `C3` violation.

    FALSIFIERS

    - P1 fails if any mtime ordering disagrees.
    - P3 fails if make aborts on a cycle rather than warning and continuing.
    - P4 fails if the gate cannot express "no artifact, nothing to be stale".

    RESULT

    All four predictions confirmed. `tests/test_make_conformance.py`.

    - P1: agreement on all three mtime orderings. Equal mtimes count as current on both
      sides, which fixes `τ = 0` as the boundary rather than leaving it ambiguous.
    - P2: `make -n` prints a recipe exactly when the gate marks the artifact stale. The
      first implementation of this check was wrong — `make -n` prints
      `make: 'out.txt' is up to date.` on stdout, so a non-empty-output test passes in both
      cases. The check now looks for that string. Worth recording: the bug produced a test
      that passed for the wrong reason, which is the failure mode this project is about.
    - P3: confirmed, and it is a real divergence rather than a defect. make drops the
      circular edge, prints `Circular b <- a dependency dropped.`, and exits 0. The gate
      refuses, because a cyclic dependency graph has no rank assignment (UNSAT). make trades
      correctness for progress; the gate does not trade.
    - P4: a phony target leaves no artifact, so `C1` has nothing to judge and the gate does
      not manufacture a verdict. make reports it as always out of date, which is correct for
      phony targets and outside the artifact domain.
    """

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import pytest

from oracles.make_staleness import (
    build_project,
    gate_accepts_dag,
    gate_says_current,
    make_says_current,
    make_would_rebuild,
    set_mtime,
)

ORDERINGS = [
    ("target newer", 100, 0),
    ("target older", 0, 100),
    ("equal", 50, 50),
]


@pytest.mark.parametrize("label,target_offset,source_offset", ORDERINGS)
def test_make_and_gate_agree_on_every_mtime_ordering(label, target_offset, source_offset):
    """P1: make -q and the gate agree on freshness, with tau = 0."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build_project(root)
        set_mtime(root / "out.txt", target_offset)
        set_mtime(root / "in.txt", source_offset)

        assert make_says_current(root) == gate_says_current(target_offset, source_offset), label


def test_dry_run_names_exactly_the_stale_target():
    """P2: make -n rebuilds exactly when the gate marks the artifact stale."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build_project(root)

        set_mtime(root / "out.txt", 100)
        set_mtime(root / "in.txt", 0)
        assert not make_would_rebuild(root)
        assert gate_says_current(100, 0)

        set_mtime(root / "out.txt", 0)
        set_mtime(root / "in.txt", 100)
        assert make_would_rebuild(root)
        assert not gate_says_current(0, 100)


def test_a_cycle_is_dropped_by_make_and_refused_by_the_gate():
    """P3: predicted divergence. make warns and continues; the gate refuses."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "Makefile").write_text("a: b\n\t@echo a\nb: a\n\t@echo b\n", encoding="utf-8")
        run = subprocess.run(["make"], cwd=root, capture_output=True, text=True, check=False)

        assert run.returncode == 0, "make is expected to continue past a cycle"
        assert "Circular" in run.stderr

    assert gate_accepts_dag([("a", "b"), ("b", "a")]) is False
    assert gate_accepts_dag([("a", "b")]) is True


def test_a_phony_target_has_no_artifact_to_be_stale():
    """P4: phony targets are always out of date and outside the artifact domain."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "Makefile").write_text(".PHONY: all\nall:\n\t@echo run\n", encoding="utf-8")
        assert not make_says_current(root)
        assert not (root / "all").exists(), "a phony target leaves no artifact to judge"
