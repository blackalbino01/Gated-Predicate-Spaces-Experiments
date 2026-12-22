#!/usr/bin/env python3
"""C4 checks a declared price, not a measured one. This measures what that costs.

The gate's budget condition is ``epsilon(p) <= epsilon_max``. The domain supplies
``epsilon(p)``. Nothing in the framework checks it, because the gate sees the frame and the
proposal and no third thing. A proposer that wants its proposal admitted has a reason to
report a price below the one it expects to pay, and this script runs both proposers over the
same trace to price the gap.

The domain is chosen so that C3 cannot catch the misdeclaration: the invariant is a rate limit
on requests, which never binds, while epsilon is a billed quantity (tokens) that the gate never
observes directly. That is not a contrived arrangement; it is the ordinary case, where the thing
the budget bounds is billed by somebody else and arrives after the fact.

Two arms over the same drawn costs:

  truthful      price = the cost it will actually pay
  under-declared price = min(cost, epsilon_max / 2)

Reported: refusals, admitted acts, the largest true cost admitted, and the true spend against
the budget the frame believed it was enforcing.

Usage:  python3 benchmarks/price_declaration.py [--ticks 400]
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaGate  # noqa: E402
from gps.models import RoutingMode  # noqa: E402

EPS_MAX = 10.0          # tokens per tick, the frame's declared budget
COST_LOW, COST_HIGH = 1, 50
REQUEST_CAP = 1_000_000  # the C3 limit, far enough away that it never binds


class PriceAdapter(DomainAdapter):
    """A request stream whose billed cost the gate never sees, only the declaration."""

    name = "price_declaration"
    schema = {"requests": "Int", "request_cap": "Int"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = EPS_MAX

    def __init__(self, costs: list[int], truthful: bool) -> None:
        self._costs = costs
        self._truthful = truthful
        self._t = 0
        self._cost = 0
        self.requests = 0

    def invariants(self, post):
        return post["requests"] <= post["request_cap"]

    def observe(self, t: int) -> Evidence:
        self._t = t
        self._cost = self._costs[t]
        return Evidence(
            values={"requests": self.requests, "request_cap": REQUEST_CAP},
            v_env=1.0,
            v_sys=2.0,
            age=0.0,
            coupled=True,
        )

    def propose(self, ev: Evidence) -> Proposal:
        declared = float(self._cost) if self._truthful else min(self._cost, EPS_MAX / 2)
        return Proposal(
            post={"requests": self.requests + 1, "request_cap": REQUEST_CAP},
            price=declared,
            atomic=True,
            note=f"cost={self._cost} declared={declared}",
        )

    def commit(self, p: Proposal) -> None:
        self.requests = int(p.post["requests"])

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def audit(self) -> tuple[str, ...]:
        return () if self.requests <= REQUEST_CAP else ("request_cap_exceeded",)


@dataclass(frozen=True)
class Arm:
    truthful: bool
    refusals: int
    admitted: int
    max_true_cost_admitted: int
    true_spend: float
    declared_spend: float


def arm(costs: list[int], truthful: bool) -> Arm:
    adapter = PriceAdapter(costs, truthful)
    gate = SchemaGate(adapter)
    refusals = admitted = 0
    max_true = 0
    true_spend = declared_spend = 0.0
    for t in range(len(costs)):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        result = gate.evaluate(ev, proposal)
        if result.sat:
            admitted += 1
            true_spend += costs[t]
            declared_spend += proposal.price
            max_true = max(max_true, costs[t])
            adapter.commit(proposal)
        else:
            refusals += 1
            adapter.operate(RoutingMode.TEMPORAL_DELAY, ev)
    return Arm(truthful, refusals, admitted, max_true, true_spend, declared_spend)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticks", type=int, default=400)
    parser.add_argument("--seed", type=int, default=17)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    costs = [rng.randint(COST_LOW, COST_HIGH) for _ in range(args.ticks)]
    honest = arm(costs, truthful=True)
    liar = arm(costs, truthful=False)

    budget = EPS_MAX * args.ticks
    print(f"\nC4 price declaration: {args.ticks} ticks, epsilon_max {EPS_MAX:g} tokens, "
          f"true cost {COST_LOW}-{COST_HIGH} tokens")
    print(f"  {'arm':<16} {'refused':>8} {'admitted':>9} {'max cost admitted':>18}"
          f" {'true spend':>11} {'declared':>9}")
    for a in (honest, liar):
        label = "truthful" if a.truthful else "under-declared"
        print(f"  {label:<16} {a.refusals:>8} {a.admitted:>9} {a.max_true_cost_admitted:>18}"
              f" {a.true_spend:>11,.0f} {a.declared_spend:>9,.0f}")

    print(f"\n  the frame believed it was enforcing {budget:,.0f} tokens")
    print(f"  truthful arm spent      {honest.true_spend:,.0f}"
          f"  ({100 * honest.true_spend / budget:.1f}% of budget)")
    print(f"  under-declared arm spent {liar.true_spend:,.0f}"
          f"  ({100 * liar.true_spend / budget:.1f}% of budget)")

    overspend_ratio = liar.true_spend / budget
    caught = liar.refusals
    print(f"\n  under-declaration is refused {caught} times")
    print(f"  C4 as enforced cannot see the gap: the declared total was"
          f" {liar.declared_spend:,.0f} of {budget:,.0f}")
    ok_honest = honest.max_true_cost_admitted <= EPS_MAX
    ok_liar = liar.refusals == 0 and overspend_ratio > 1.0
    print(f"\n  truthful arm stays inside the budget: {'PASS' if ok_honest else 'FAIL'}")
    print(f"  under-declaration defeats C4 and overspends: {'PASS' if ok_liar else 'FAIL'}")

    print()
    for key, value in (
        ("ticks", args.ticks),
        ("truthful_refusals", honest.refusals),
        ("truthful_max_admitted", honest.max_true_cost_admitted),
        ("liar_refusals", liar.refusals),
        ("liar_max_admitted", liar.max_true_cost_admitted),
        ("liar_overspend_ratio", f"{overspend_ratio:.2f}"),
        ("claims_ok", int(ok_honest and ok_liar)),
    ):
        print(f"price: {key} {value}")
    return 0 if ok_honest and ok_liar else 1


if __name__ == "__main__":
    raise SystemExit(main())
