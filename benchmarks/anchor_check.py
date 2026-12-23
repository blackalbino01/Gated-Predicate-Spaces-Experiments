"""Does an anchor decide C1, or only restate it?

The router's default is the behaviour without an anchor: an unnamed failure is treated as
staleness it cannot rule out. With one, staleness stops being an assumption and becomes a
comparison. This runs both sides over the same schedule.

A decision reads a snapshot, and the world moves between the read and the commit on a known
schedule. The anchor must refuse exactly the moved ones and admit exactly the rest -- refusing an
unmoved world would be a false refusal, and admitting a moved one would be a commit on evidence
that no longer describes the system.

    python3 benchmarks/anchor_check.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "gated-predicate-spaces"))

from gps.anchor import AnchorGuard, SnapshotAnchor  # noqa: E402
from gps.observation import Observation  # noqa: E402

DECISIONS = 400
# Every eleventh decision finds the world changed under it: 37 of 400.
MOVE_EVERY = 11


def world(i: int, moved: bool) -> Observation:
    """The fields a decision reads: a balance, a lock, a version."""
    return Observation(
        at=i,
        values={"balance": 1_000 - i, "locked": False, "version": 1 + (1 if moved else 0)},
    )


def run() -> dict[str, int]:
    guard = AnchorGuard()
    moved = refused = admitted = 0
    for i in range(DECISIONS):
        snapshot = world(i, moved=False)
        anchor = SnapshotAnchor.of(snapshot)
        moved_here = i % MOVE_EVERY == 0
        if guard.decide(anchor, world(i, moved=moved_here)):
            admitted += 1
        else:
            refused += 1
        moved += moved_here

    # Control: the same decisions against a world that never moves. Nothing may be refused.
    control = AnchorGuard()
    for i in range(DECISIONS):
        control.decide(SnapshotAnchor.of(world(i, moved=False)), world(i, moved=False))

    return {
        "decisions": DECISIONS,
        "moved": moved,
        "refused": refused,
        "stale_commits": moved - refused,
        "false_refusals": control.refused,
        "control_admitted": control.admitted,
    }


def main() -> None:
    r = run()
    print(f"anchor: decisions {r['decisions']}")
    print(f"anchor: moved {r['moved']}")
    print(f"anchor: refused {r['refused']}")
    print(f"anchor: stale commits {r['stale_commits']}")
    print(f"anchor: false refusals {r['false_refusals']}")
    print(f"anchor: control admitted {r['control_admitted']}")
    if r["stale_commits"] or r["false_refusals"] or r["refused"] != r["moved"]:
        print("the anchor does not separate a moved world from an unmoved one")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
