"""At a fixed C3/C4 refusal, does the operator change what comes next?

Comparing two ladder orders cannot say whether C4-first admits more because of the operator it
chooses or because the two orders visit different states. This forks the same state: at every
refusal whose failed set carries C3 or C4, the adapter is snapshotted, each operator is applied
to a copy, and the copy runs a fixed number of ticks with one steering rule for every later
refusal. The arms differ only in the first operator, and because the adapter's random state is
copied, they see identical observations and proposals afterwards.

The co-failure (both C3 and C4) is reported separately from the control (exactly one of them).
If the ladder gain came from the joint failure, the effect should appear in the first block only.

    python benchmarks/cofailure_fork.py --seeds 6 7 8 9 10 --ticks 240 --horizon 10
"""

from __future__ import annotations

import argparse
import sys
from copy import deepcopy
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "gated-predicate-spaces"))

from gps.adapters import ADAPTERS  # noqa: E402
from gps.adapters.base import SchemaGate  # noqa: E402
from gps.models import RoutingMode  # noqa: E402
from gps.unsat_router import FeedforwardRouter  # noqa: E402

ARMS = (
    ("ActiveAvoidance", RoutingMode.ACTIVE_AVOIDANCE),
    ("CausalInversion", RoutingMode.CAUSAL_INVERSION),
    ("NarrativeAbsorption", RoutingMode.NARRATIVE_ABSORPTION),
    ("TemporalDelay", RoutingMode.TEMPORAL_DELAY),
)
BASELINE = 0  # ActiveAvoidance, the operator the published order gives C3


def snapshots(cls, seed: int, ticks: int, projection: bool = False,
              margin: float = 0.1) -> list[tuple[object, object, int, str]]:
    """States at refusals carrying C3 or C4, tagged by whether both fail."""
    adapter = cls(seed=seed, projection=projection, projection_margin=margin)
    gate = SchemaGate(adapter)
    found: list[tuple[object, object, int, str]] = []
    for t in range(ticks):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        result = gate.evaluate(ev, proposal)
        if result.sat:
            adapter.commit(proposal)
            continue
        failed = set(result.failed)
        if failed & {"C3", "C4"}:
            kind = "both" if {"C3", "C4"} <= failed else "one"
            found.append((deepcopy(adapter), ev, t, kind))
        adapter.operate(FeedforwardRouter.select(result.failed), ev)
    return found


def arm(state, ev, mode: RoutingMode, start: int, horizon: int, fixed: RoutingMode) -> int:
    adapter = deepcopy(state)
    gate = SchemaGate(adapter)
    adapter.operate(mode, ev)
    admitted = 0
    for t in range(start + 1, start + 1 + horizon):
        e = adapter.observe(t)
        proposal = adapter.propose(e)
        result = gate.evaluate(e, proposal)
        if result.sat:
            adapter.commit(proposal)
            admitted += 1
        else:
            adapter.operate(fixed, e)
    return admitted


def sign_test(wins: int, losses: int) -> float:
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n
    return min(1.0, 2 * tail)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[6, 7, 8, 9, 10])
    ap.add_argument("--ticks", type=int, default=240)
    ap.add_argument("--horizon", type=int, default=10)
    ap.add_argument("--fixed", choices=("delay", "avoid", "invert"), default="delay")
    ap.add_argument("--projection", action="store_true",
                    help="implement ActiveAvoidance's projection step instead of a bare reject")
    args = ap.parse_args()
    fixed = {"delay": RoutingMode.TEMPORAL_DELAY, "avoid": RoutingMode.ACTIVE_AVOIDANCE,
             "invert": RoutingMode.CAUSAL_INVERSION}[args.fixed]

    for kind, label in (("both", "both C3 and C4"), ("one", "exactly one of C3, C4")):
        per_domain: dict[str, list[tuple[int, int, int]]] = {}
        for cls in ADAPTERS:
            for seed in args.seeds:
                for state, ev, t, k in snapshots(cls, seed, args.ticks, args.projection):
                    if k != kind:
                        continue
                    scores = tuple(arm(state, ev, mode, t, args.horizon, fixed) for _, mode in ARMS)
                    per_domain.setdefault(cls.name, []).append(scores)
        total = sum(len(v) for v in per_domain.values())
        proj = "projecting" if args.projection else "reject-only"
        print(f"\nfork at refusals carrying {label}: {total} states, {args.horizon} ticks after "
              f"the intervention, then {fixed.name.lower()} for later refusals "
              f"(ActiveAvoidance {proj})")
        if not total:
            continue
        head = "".join(f"{name[:10]:>11}" for name, _ in ARMS)
        print(f"{'domain':16}{'n':>6}{head}")
        pooled: list[tuple[int, ...]] = []
        for name, rows in per_domain.items():
            means = "".join(f"{sum(r[i] for r in rows) / len(rows):>11.2f}"
                            for i in range(len(ARMS)))
            print(f"{name:16}{len(rows):>6}{means}")
            pooled += rows
        means = "".join(f"{sum(r[i] for r in pooled) / len(pooled):>11.2f}"
                        for i in range(len(ARMS)))
        print(f"{'pooled':16}{len(pooled):>6}{means}")
        for i, (name, _) in enumerate(ARMS):
            if i == BASELINE:
                continue
            wins = sum(1 for r in pooled if r[i] > r[BASELINE])
            losses = sum(1 for r in pooled if r[i] < r[BASELINE])
            print(f"  {name:20} vs ActiveAvoidance: higher {wins}, lower {losses}, "
                  f"tied {len(pooled) - wins - losses}, p={sign_test(wins, losses):.3f}")
        print(f"  states forked: {len(pooled)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
