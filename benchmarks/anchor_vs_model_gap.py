"""Does an anchor explain the model gaps? No — and that is the finding.

The question this answers is whether a fifth routing outcome is warranted. The case for one: when
the model's prediction and the system's verdict differ, the gate has no outcome that names it, so
it defers as suspected staleness. If those disagreements were the world moving under the decision,
an anchor would retire them and no new outcome would be needed. If they survive the anchor, the
difference is the model's and a router cannot act on it.

For each of the three gaps `model_gap.py` records, this reads the fields the model reads, takes the
anchor, re-reads them at commit, and asks whether the world moved. It then classifies the gap by
the field sets: where the system reads a field the model never read, the decision was
under-observed; where the sets are equal, the model saw everything the system saw and still
differed.

    python3 benchmarks/anchor_vs_model_gap.py

A control runs the other way: a file whose mode changes between the read and the commit. If the
anchor does not catch that, the comparison is decorative and the run fails.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
SIBLING = HERE.parent.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

from gps.anchor import SnapshotAnchor  # noqa: E402
from gps.observation import Observation  # noqa: E402
from model_gap import GAPS  # noqa: E402
from oracles.sqlite_ledger import DDL  # noqa: E402


def _sqlite_reads(work: Path) -> dict[str, int]:
    """What the model reads: the declared column type and the row count."""
    connection = sqlite3.connect(str(work / "reads.db"), isolation_level=None)
    try:
        connection.execute(DDL)
        declared = [r[2] for r in connection.execute("PRAGMA table_info(orders)") if r[1] == "qty"]
        rows = connection.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    finally:
        connection.close()
    return {"qty_declared_integer": int(declared[0].upper() == "INTEGER"), "rows": rows}


def _permission_modes(work: Path) -> dict[str, int]:
    directory = work / "d"
    directory.mkdir(exist_ok=True)
    entry = directory / "f"
    entry.write_text("x", encoding="utf-8")
    entry.chmod(0o777)
    # Stat before the directory loses traversal: afterwards the file cannot be reached, which is
    # the case under test rather than a setup problem.
    file_mode = entry.stat().st_mode & 0o777
    directory.chmod(0o000)
    try:
        dir_mode = directory.stat().st_mode & 0o777
    finally:
        directory.chmod(0o755)
    return {"file_mode": file_mode, "dir_mode": dir_mode}


def _permission_reads(work: Path) -> dict[str, int]:
    """What the model reads: the file's mode. Nothing else."""
    return {"file_mode": _permission_modes(work)["file_mode"]}


def _permission_system_reads(work: Path) -> dict[str, int]:
    """What the kernel reads: the file's mode and the directory's, because traversal needs it."""
    return _permission_modes(work)


def _make_reads(work: Path) -> dict[str, int]:
    """What the model reads: the target's prerequisite list, which is empty."""
    makefile = work / "Makefile"
    makefile.write_text("all: out\n\nout:\n\ttouch out\n", encoding="utf-8")
    rules = [line for line in makefile.read_text(encoding="utf-8").splitlines() if line.startswith("out:")]
    prereqs = rules[0].split(":", 1)[1].split() if rules else []
    return {"target_prerequisites": len(prereqs)}


MODEL_READS = {
    "sqlite": _sqlite_reads,
    "permissions": _permission_reads,
    "make": _make_reads,
}
SYSTEM_READS = {**MODEL_READS, "permissions": _permission_system_reads}


def control() -> bool:
    """A world that moves between the read and the commit. The anchor must see it."""
    with tempfile.TemporaryDirectory() as tmp:
        entry = Path(tmp) / "f"
        entry.write_text("x", encoding="utf-8")
        entry.chmod(0o644)
        anchor = SnapshotAnchor.of(Observation(at=0, values={"file_mode": entry.stat().st_mode & 0o777}))
        entry.chmod(0o600)
        now = Observation(at=0, values={"file_mode": entry.stat().st_mode & 0o777})
        return not anchor.describes(now)


def run() -> list[tuple[str, str, bool, bool]]:
    """(oracle, case, world moved, a field went unread) for each recorded gap."""
    rows = []
    for gap in GAPS:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            snapshot = Observation(at=0, values=MODEL_READS[gap.oracle](work))
            anchor = SnapshotAnchor.of(snapshot)
            model_verdict, system_verdict = gap.run(work)
            assert model_verdict != system_verdict, f"{gap.oracle}: the recorded gap did not reproduce"
            moved = not anchor.describes(Observation(at=0, values=MODEL_READS[gap.oracle](work)))
            unread = bool(set(SYSTEM_READS[gap.oracle](work)) - set(snapshot.values))
            rows.append((gap.oracle, gap.case, moved, unread))
    return rows


def main() -> None:
    rows = run()
    caught = control()
    explained = sum(1 for _, _, moved, _ in rows if moved)
    unread = sum(1 for _, _, _, missing in rows if missing)

    for oracle, case, moved, missing in rows:
        world = "world moved" if moved else "world still"
        why = "field never read" if missing else "model vocabulary"
        print(f"  {oracle:<13}{case:<40}{world:<14}{why}")
    print(f"anchor: gaps {len(rows)}")
    print(f"anchor: explained {explained}")
    print(f"anchor: vocabulary {len(rows) - unread}")
    print(f"anchor: unread {unread}")
    print(f"anchor: caught {int(caught)}")
    if not caught:
        print("the anchor did not catch a world that moved: the comparison is decorative")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
