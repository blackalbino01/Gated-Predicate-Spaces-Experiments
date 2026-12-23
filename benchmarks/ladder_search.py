#!/usr/bin/env python3
"""Is the ladder's form wrong, or only its order?

The permutation sweep shows 120 orders collapsing to two outcomes, which means a total order
over the five conditions carries about one bit of routing information. A total order is a
restriction: it forces the choice for a failure set to depend only on the top-ranked member.
A mapping from failure sets to operators is strictly more expressive, and the question is
whether that extra expressiveness buys anything real.

    PREREGISTRATION (written before the held-out seeds were run)

    Train: seeds 1-3, 120 ticks. Climb: coordinate ascent over the failure sets that occur,
    one operator at a time, starting from the best total order found by permutation.
    Test:  seeds 6-10, 120 and 240 ticks, never seen during the climb.

    P1. The climbed mapping commits at least as much as the best total order on held-out
        seeds, in every configuration.
    P2. The gain is under 2% of commits. A total order that carries one bit is expected to be
        near-sufficient, and a larger gain would say the restriction costs real work.
    P3. Violations stay at 0 for both.

    Falsifier for the ladder form: P2 fails, i.e. the mapping beats the best order by more
    than 2% on data it was not fitted to. Then the paper's section on the four operators should
    describe a mapping and not an order.

    A mapping fitted over the occurring subsets on four domains is a large model for a small
    system, so the held-out seeds are the whole value of this run. A train-only gain is noise
    and is reported as such.

    RESULTS (seeds 6-10, held out; the climb saw 1-3)

    P1 held: 1212 against 1194 commits at 120 ticks, 2542 against 2502 at 240.
    P2 held: +1.51% and +1.60%, both under the 2% bar, so the ladder form survives.
    P3 held: 0 violations in every configuration.

    The gain is not work. Price per commit falls from 42.97 to 20.32 at 120 ticks and from
    42.25 to 18.84 at 240, because the climbed mapping sends every single-condition failure
    to CausalInversion, which shrinks each act. A policy that makes every act smaller commits
    more often while doing less, and the commit count cannot tell the two apart.

    That is the finding worth keeping, and it cuts both ways. It kills the mapping as an
    improvement, and it forces the same check on the order comparison in `ladder_order.py`:
    there, price per commit is unchanged between the two orders (40.64 against 39.92 at seed
    7), so that gain is work rather than arithmetic.
"""

from __future__ import annotations

import argparse
import itertools
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

import gps.unsat_router as router  # noqa: E402
from gps.adapters import ADAPTERS  # noqa: E402
from gps.adapters.base import SchemaGate  # noqa: E402
from gps.models import RoutingMode  # noqa: E402

MODES = list(RoutingMode)
PUBLISHED = ("C3", "C5", "C4", "C1", "C2")
BEST_ORDER = ("C4", "C3", "C5", "C1", "C2")
CONDITIONS = "C1 C2 C3 C4 C5".split()


def install(order: tuple[str, ...]):
    """The ladder as validated pairs. Nothing global is touched, so no run can leak."""
    return router.validated_order(order)


def full_order_policy(table) -> dict[frozenset[str], RoutingMode]:
    """Every subset mapped by whichever member ranks first in the given table."""
    return {
        frozenset(combo): router.FeedforwardRouter.select(list(combo), table)
        for r in range(1, 6)
        for combo in itertools.combinations(CONDITIONS, r)
    }


def rollout(cls, seed: int, ticks: int, policy: dict[frozenset[str], RoutingMode]):
    adapter = cls(seed=seed)
    gate = SchemaGate(adapter)
    commits = violations = 0
    spent = 0.0
    seen: set[frozenset[str]] = set()
    for t in range(ticks):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        result = gate.evaluate(ev, proposal)
        if result.sat:
            adapter.commit(proposal)
            commits += 1
            spent += proposal.price
        else:
            key = frozenset(result.failed)
            seen.add(key)
            adapter.operate(policy.get(key, router.FeedforwardRouter.select(sorted(key))), ev)
        violations += len(adapter.audit())
    return commits, violations, spent, seen


def score(policy, seeds, ticks) -> tuple[int, int, float]:
    total = violations = 0
    spent = 0.0
    for seed in seeds:
        for cls in ADAPTERS:
            commits, viol, cost, _ = rollout(cls, seed, ticks, policy)
            total += commits
            violations += viol
            spent += cost
    return total, violations, spent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--test", type=int, nargs="+", default=[6, 7, 8, 9, 10])
    ap.add_argument("--ticks", type=int, default=120)
    args = ap.parse_args()

    occurred: Counter[frozenset[str]] = Counter()
    for order in (PUBLISHED, BEST_ORDER, ("C5", "C1", "C4", "C2", "C3"), ("C2", "C1", "C3", "C4", "C5")):
        base = full_order_policy(install(order))
        for seed in args.train:
            for cls in ADAPTERS:
                _, _, _, seen = rollout(cls, seed, args.ticks, base)
                occurred.update(seen)
    subsets = sorted(occurred, key=lambda s: (len(s), sorted(s)))
    print(f"failure sets that occur: {len(subsets)}")
    for subset in subsets:
        print(f"   {sorted(subset)} x{occurred[subset]}")

    best_table = install(BEST_ORDER)
    order_policy = {s: router.FeedforwardRouter.select(sorted(s), best_table) for s in subsets}
    order_score, order_viol, order_spent = score(order_policy, args.train, args.ticks)
    print(f"\nbest total order on train: {order_score} commits, {order_viol} violations")

    policy = dict(order_policy)
    best = order_score
    for sweep in range(3):
        improved = False
        for key in subsets:
            for mode in MODES:
                if mode is policy[key]:
                    continue
                trial = dict(policy)
                trial[key] = mode
                got, viol, _ = score(trial, args.train, args.ticks)
                if viol == 0 and got > best:
                    best, policy, improved = got, trial, True
        print(f"  sweep {sweep + 1}: train {best} commits")
        if not improved:
            break
    changes = {tuple(sorted(k)): v.value for k, v in policy.items() if v is not order_policy[k]}
    print(f"climbed mapping differs on {len(changes)} of {len(subsets)} subsets: {changes}")

    print(f"\nheld-out, seeds {args.test}")
    print(f"{'ticks':>6}{'order':>10}{'mapping':>10}{'delta':>8}{'pct':>8}"
          f"{'eps/commit o':>14}{'eps/commit m':>14}  viol")
    print("-" * 82)
    for ticks in (args.ticks, args.ticks * 2):
        order_commits, order_v, order_cost = score(order_policy, args.test, ticks)
        map_commits, map_v, map_cost = score(policy, args.test, ticks)
        pct = 100.0 * (map_commits - order_commits) / order_commits
        print(f"{ticks:>6}{order_commits:>10}{map_commits:>10}{map_commits - order_commits:>+8}"
              f"{pct:>7.2f}%{order_cost / order_commits:>14.3f}{map_cost / map_commits:>14.3f}"
              f"  {order_v}/{map_v}")
    print("\nA mapping that commits more at a lower price per commit has bought commits by")
    print("making every act smaller, which the commit count cannot distinguish from real work.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
