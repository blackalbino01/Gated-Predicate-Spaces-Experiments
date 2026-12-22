"""The ladder result with ActiveAvoidance's projection step implemented.

The adapters implement `ActiveAvoidance` as a bare reject. Its definition in the paper adds a
projection away from the boundary: reject *and* project. This runs the two measurements the paper
reports with that projection in place, so the reader can see how much of the ladder result belongs
to the ladder and how much to the adapters leaving three operators state-preserving.

    python benchmarks/operator_projection.py
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "gated-predicate-spaces"))
sys.path.insert(0, str(ROOT / "benchmarks"))

from cofailure_fork import ARMS, arm, snapshots  # noqa: E402
from gps.adapters import ADAPTERS, SchemaLoop  # noqa: E402
from gps.models import RoutingMode  # noqa: E402

CONDS = ("C1", "C2", "C3", "C4", "C5")
PUBLISHED = ("C3", "C5", "C4", "C1", "C2")


def total(perm, seed: int, ticks: int) -> int:
    return sum(SchemaLoop(cls(seed=seed, projection=True), order=perm).run(ticks=ticks).commits
               for cls in ADAPTERS)


def sweep(seed: int, ticks: int) -> tuple[int, int, int, int]:
    published = total(PUBLISHED, seed, ticks)
    rows = [total(p, seed, ticks) for p in itertools.permutations(CONDS)]
    best = max(rows)
    return published, best, len(set(rows)), rows.count(best)


def fork(seeds: list[int], ticks: int, horizon: int) -> tuple[int, int, int]:
    """Forks carrying exactly one of C3, C4, with ActiveAvoidance projecting."""
    higher = lower = states = 0
    ci = [i for i, (_, m) in enumerate(ARMS) if m is RoutingMode.CAUSAL_INVERSION][0]
    aa = [i for i, (_, m) in enumerate(ARMS) if m is RoutingMode.ACTIVE_AVOIDANCE][0]
    fixed = RoutingMode.TEMPORAL_DELAY
    for cls in ADAPTERS:
        for seed in seeds:
            for state, ev, t, kind in snapshots(cls, seed, ticks, projection=True):
                if kind != "one":
                    continue
                scores = [arm(state, ev, mode, t, horizon, fixed) for _, mode in ARMS]
                states += 1
                higher += scores[ci] > scores[aa]
                lower += scores[ci] < scores[aa]
    return states, higher, lower


def main() -> int:
    published, best, classes, at_best = sweep(7, 120)
    print("projection sweep (seed 7, 120 ticks)")
    print(f"  published order  {published}")
    print(f"  best order  {best}")
    print(f"  distinct outcomes  {classes}")
    print(f"  orders at best  {at_best}")
    states, higher, lower = fork([6, 7, 8, 9, 10], 240, 10)
    print("projection fork (seeds 6-10, 240 ticks, 10 ticks after)")
    print(f"  states  {states}")
    print(f"  CausalInversion higher  {higher}")
    print(f"  CausalInversion lower  {lower}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
