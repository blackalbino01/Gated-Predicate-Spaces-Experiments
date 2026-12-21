"""Commit count is not policy-invariant, so it has to be checked against price.

A routing policy changes the size of the acts it permits, not only how many it permits. A
policy that shrinks every proposal commits more often while doing less, and the commit count
cannot distinguish that from real work. `benchmarks/ladder_search.py` found exactly this: a
climbed mapping beats the best total order by 1.5% of commits at half the price per commit.

The order comparison that the paper relies on passes the check, and these tests keep it
passing. If a future change makes the C4-first gain arithmetic rather than work, the paper's
Section 4.2 sentence stops being true and this fails first.
"""

from __future__ import annotations

import gps.unsat_router as router
from gps.adapters import ADAPTERS
from gps.adapters.base import SchemaGate

PUBLISHED = "C3>C5>C4>C1>C2"
C4_FIRST = "C4>C3>C5>C1>C2"


def measure(order: str, seed: int = 7, ticks: int = 120) -> tuple[int, float]:
    table = router.validated_order(order.split(">"))
    commits = 0
    spent = 0.0
    for cls in ADAPTERS:
        adapter = cls(seed=seed)
        gate = SchemaGate(adapter)
        for t in range(ticks):
            ev = adapter.observe(t)
            proposal = adapter.propose(ev)
            result = gate.evaluate(ev, proposal)
            if result.sat:
                adapter.commit(proposal)
                commits += 1
                spent += proposal.price
            else:
                adapter.operate(router.FeedforwardRouter.select(result.failed, table), ev)
    return commits, spent / commits


def test_the_order_gain_is_work_and_not_arithmetic():
    published, published_price = measure(PUBLISHED)
    c4_first, c4_first_price = measure(C4_FIRST)
    assert router.ROUTING_TABLE == router.validated_order(None), "measure() moved the default"
    assert c4_first > published, "the C4-first order must commit more"
    assert abs(c4_first_price - published_price) / published_price < 0.05, (
        "price per commit moved, so the extra commits may be smaller acts rather than more work"
    )
