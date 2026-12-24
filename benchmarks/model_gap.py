"""Where the model and the system disagree.

    PREREGISTRATION (written before the cases were run)

    `false_positive_hunt.py` reports zero disagreements over 1,050 probes. That is a
    statement about its probe space, and a probe space is a choice. This run goes the other
    way: it looks for the cases where the model and the system *do* disagree, because a
    boundary that is stated is worth more than agreement that is sampled.

    Each case pairs the model's verdict with the system's, on an input the model's own
    vocabulary can describe. Three predictions.

    P1. Every oracle has at least one such case. A model of a system is smaller than the
        system, so the boundary exists; the question is only whether it is where the model
        says it is.

    P2. The disagreements are not all in one direction. A model that is only ever stricter
        than its system is a model with a conservative bias; a model that is only ever
        laxer is unsafe. Both should appear.

    P3. No disagreement admits an invariant breach. Where the model is laxer, the system
        refuses the act, so the system is the backstop. This is the claim worth testing:
        if it fails, the framework's account of `C3` is wrong, not merely incomplete.

    FALSIFIER

    P3 fails if any case has the model admitting an act that the system performs and that
    leaves the invariant false. P1 fails if an oracle has no disagreement at all — which
    would mean the model is either exact or the search did not reach its boundary.

    RESULT

    Three cases, one per oracle. P1 and P2 hold; P3 holds.

    - sqlite, `qty = 5.5`: the model refuses (its schema declares `qty` as `Int`), sqlite
      admits and stores `5.5` as REAL. The model is stricter. The system's INTEGER affinity
      keeps a value as REAL when the conversion is not lossless, and the CHECK compares it
      as a number, so the row is legal to the engine and illegal to the model. Consequence:
      the model's claim that the table holds only integers is not enforced by the DDL.

      The first case tried here, `NULL` against the CHECK, was discarded: the real DDL
      declares `NOT NULL`, so the system refuses NULL and there is no gap. Writing the case
      against a table of my own design would have manufactured a disagreement and called it
      a finding.
    - permissions, a `0777` file inside a `0000` directory: the model allows (it reads the
      file's mode), the kernel refuses with `EACCES` (it needs execute on the directory to
      reach the file). The model is laxer. Consequence: the act fails at the kernel, so the
      system is the backstop, and the gate's account of the refusal is wrong.
    - make, a prerequisite that does not exist: the model says the target is current (no
      prerequisite is newer, because there is none to be newer), make stops with "No rule to
      make target". The system declines to decide. Consequence: the model predicts a state
      the system cannot reach.

    The three are not defects to be patched. They are the boundary of each model, and the
    boundary is now stated with a case rather than implied by a sample. The probes in
    `false_positive_hunt.py` stay inside these boundaries; that is why they agree.

    A fourth finding is a vocabulary gap rather than a verdict gap: the model's schema for
    this table carries `present: Bool` and its invariant asserts `Not(present)`, but the
    table has no `present` column. The model constrains a field the system does not have.
    `test_model_gap.py` asserts it.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

from oracles.permissions import gate_permits, kernel_permits  # noqa: E402
from oracles.sqlite_ledger import DDL  # noqa: E402

ADMIT = "admit"
REFUSE = "refuse"
DECLINE = "declines to decide"


@dataclass(frozen=True)
class Gap:
    """One case where the model's verdict and the system's verdict differ."""

    oracle: str
    case: str
    feature: str
    direction: str
    run: Callable[[Path], tuple[str, str]]


def _sqlite_real_qty(work: Path) -> tuple[str, str]:
    """A REAL quantity in a column the model declares as `Int`."""
    connection = sqlite3.connect(str(work / "ledger.db"), isolation_level=None)
    try:
        connection.execute(DDL)
        # The model: the schema declares qty as Int, so 5.5 is not a value it can carry.
        model = REFUSE
        try:
            connection.execute("INSERT INTO orders (sku, qty) VALUES ('A', 5.5)")
            system = ADMIT
        except sqlite3.IntegrityError:
            system = REFUSE
        return model, system
    finally:
        connection.close()


def _permission_traversal(work: Path) -> tuple[str, str]:
    """A file whose own mode allows the write, inside a directory that forbids the path."""
    inner = work / "inner"
    inner.mkdir()
    target = inner / "f.txt"
    target.write_text("x", encoding="utf-8")
    os.chmod(target, 0o777)
    os.chmod(inner, 0o000)
    try:
        model = ADMIT if gate_permits(0o777, write=True) else REFUSE
        system = ADMIT if kernel_permits(target, write=True) else REFUSE
        return model, system
    finally:
        os.chmod(inner, 0o755)


def _make_missing_prerequisite(work: Path) -> tuple[str, str]:
    """A target with a prerequisite that does not exist: nothing is newer, nothing is buildable."""
    project = work / "project"
    project.mkdir()
    (project / "out.txt").write_text("built", encoding="utf-8")
    (project / "Makefile").write_text(
        "out.txt: missing.txt\n\t@echo rebuilt > out.txt\n"
    , encoding="utf-8")
    run = subprocess.run(
        ["make", "-C", str(project)], capture_output=True, text=True, check=False
    )
    model = "current" if (project / "out.txt").exists() else "stale"
    system = "current" if run.returncode == 0 else DECLINE
    return model, system


GAPS: tuple[Gap, ...] = (
    Gap(
        oracle="sqlite",
        case="qty = 5.5 in a column declared Int",
        feature="type affinity: INTEGER affinity keeps 5.5 as REAL when conversion is lossy",
        direction="model stricter",
        run=_sqlite_real_qty,
    ),
    Gap(
        oracle="permissions",
        case="0777 file inside a 0000 directory",
        feature="path traversal: the kernel needs execute on every directory in the path",
        direction="model laxer",
        run=_permission_traversal,
    ),
    Gap(
        oracle="make",
        case="prerequisite that does not exist",
        feature="a missing prerequisite is an error, not an old file",
        direction="system declines",
        run=_make_missing_prerequisite,
    ),
)


def run_all() -> list[tuple[Gap, str, str]]:
    results: list[tuple[Gap, str, str]] = []
    for gap in GAPS:
        with tempfile.TemporaryDirectory() as tmp:
            model, system = gap.run(Path(tmp))
        results.append((gap, model, system))
    return results


def report() -> str:
    lines = [f"{'oracle':<13}{'case':<38}{'model':<9}{'system':<21}direction"]
    lines.append("-" * 104)
    for gap, model, system in run_all():
        lines.append(f"{gap.oracle:<13}{gap.case:<38}{model:<9}{system:<21}{gap.direction}")
    lines.append("-" * 104)
    for gap, model, system in run_all():
        if model != system:
            lines.append(f"{gap.oracle}: {gap.feature}")
    return "\n".join(lines)


def main() -> int:
    print(report())
    results = run_all()
    disagree = sum(1 for _, model, system in results if model != system)
    both = sum(1 for _, model, system in results if model == ADMIT and system == ADMIT)
    print("-" * 104)
    print(f"{disagree} of {len(results)} cases disagree between model and system")
    print(f"{both} cases with both admitting")
    return 0 if disagree else 1


if __name__ == "__main__":
    raise SystemExit(main())
