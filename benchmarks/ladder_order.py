#!/usr/bin/env python3
"""Is the routing ladder's order load-bearing, or decorative?

`gps/unsat_router.py` fixes the order C3 > C5 > C4 > C1 > C2 and gives a reason for the top
two positions. The reason is an argument, not a measurement: nothing has compared that order
against the other 119. If the loop's outcome is the same under every permutation, the ladder
is under-determined and the ordering is a choice presented as a law. If it differs, the
published order can be ranked, and the ranking is a result.

Each permutation is installed into the router's module-level table and the four domains are
run with the same seed and tick count. Nothing in the framework is modified.

    WHAT THIS FOUND (post-hoc, seeds 1-5 and 7, not pre-registered)

    Two outcomes, not 120. Every order yields 0 violations, so the ladder is not a safety
    mechanism at all. Throughput splits on one predicate: **C4 before both C1 and C3** gives
    more commits, and every other order gives fewer. On seed 7 that is 226 against 222; across
    seeds 1-5 at 120 and 240 ticks the C4-first order is never worse and up to +15 commits.

    PREREGISTRATION (written after that finding, before seeds 6-10 were run)

    P1. On seeds 6-10, at 120 and 240 ticks, the C4-first order commits at least as much as the
        published order in every configuration.
    P2. The gain appears only in flash_loan and tool_agent. scheduler and tcp_congestion are
        unchanged, because their refusals are not multi-condition in the way that makes the
        ladder's order visible.
    P3. Violations stay at 0 in every configuration, in both orders.

    Falsifiers: P1 fails on any configuration where C4-first commits fewer. P2 fails if a third
    domain moves. P3 fails on any violation.

    python benchmarks/ladder_order.py
    python benchmarks/ladder_order.py --ticks 240 --json ladder.json
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

import gps.unsat_router as router  # noqa: E402
from gps.adapters import ADAPTERS, SchemaLoop  # noqa: E402

PUBLISHED = tuple(condition for condition, _ in router.ROUTING_TABLE)
MODE_OF = dict(router.ROUTING_TABLE)


def run(perm: tuple[str, ...], ticks: int, seed: int) -> dict:
    router.ROUTING_TABLE = tuple((c, MODE_OF[c]) for c in perm)
    commits = {}
    modes: Counter[str] = Counter()
    violations = 0
    refusals = 0
    for cls in ADAPTERS:
        report = SchemaLoop(cls(seed=seed)).run(ticks=ticks)
        commits[report.domain] = report.commits
        refusals += report.refusals
        violations += len(report.violations)
        modes.update(report.modes)
    return {
        "order": ">".join(perm),
        "commits": commits,
        "total_commits": sum(commits.values()),
        "refusals": refusals,
        "violations": violations,
        "modes": dict(modes),
    }


CONDITIONS = sorted(PUBLISHED)
PAIRS = list(itertools.combinations(CONDITIONS, 2))


def relations(order: str) -> dict[tuple[str, str], bool]:
    seq = order.split(">")
    return {(a, b): seq.index(a) < seq.index(b) for a, b in PAIRS}


def determining_relations(rows: list[dict]) -> list[tuple[str, str]]:
    """Smallest set of pairwise relations that fixes the commit total.

    A relation here is "X is ahead of Y" for one pair. If grouping the 120 orders by a set of
    relations leaves the commit total constant inside every group, nothing outside that set
    moves the outcome, and the set is the whole of what the ladder's order controls.
    """
    for size in range(1, len(PAIRS) + 1):
        for combo in itertools.combinations(PAIRS, size):
            groups: dict[tuple, set[int]] = {}
            for row in rows:
                key = tuple(relations(row["order"])[pair] for pair in combo)
                groups.setdefault(key, set()).add(row["total_commits"])
            if all(len(totals) == 1 for totals in groups.values()):
                return list(combo)
    return PAIRS


def signature(row: dict) -> tuple:
    return (tuple(sorted(row["commits"].items())), row["refusals"], row["violations"])


def compare(seeds: list[int], ticks: int) -> int:
    published = ">".join(PUBLISHED)
    alternative = "C4>C3>C5>C1>C2"
    print(f"\npublished {published}  vs  {alternative}")
    print(f"{'ticks':>6}{'seed':>6}{'published':>11}{'C4-first':>10}{'delta':>7}  domains differing")
    print("-" * 72)
    worse = 0
    for ticks_ in (ticks, ticks * 2):
        for seed in seeds:
            pub = run(tuple(published.split(">")), ticks_, seed)
            alt = run(tuple(alternative.split(">")), ticks_, seed)
            delta = alt["total_commits"] - pub["total_commits"]
            worse += delta < 0
            moved = {k: (pub["commits"][k], alt["commits"][k])
                     for k in pub["commits"] if pub["commits"][k] != alt["commits"][k]}
            print(f"{ticks_:>6}{seed:>6}{pub['total_commits']:>11}"
                  f"{alt['total_commits']:>10}{delta:>+7}  {moved or '-'}")
            if pub["violations"] or alt["violations"]:
                print("  VIOLATION")
    print("-" * 72)
    print(f"configurations where the published order commits more: {worse}")
    return 1 if worse else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ticks", type=int, default=120)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--compare", action="store_true",
                    help="published order against the C4-first order, across seeds")
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(6, 11)))
    args = ap.parse_args()

    if args.compare:
        return compare(args.seeds, args.ticks)

    rows = [run(p, args.ticks, args.seed) for p in itertools.permutations(PUBLISHED)]
    rows.sort(key=lambda r: (-r["total_commits"], r["order"]))

    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault(signature(r), []).append(r)

    published = next(r for r in rows if r["order"] == ">".join(PUBLISHED))
    rank = [r["order"] for r in rows].index(published["order"]) + 1
    best, worst = rows[0], rows[-1]

    print(f"\nLadder permutations — {args.ticks} ticks, seed {args.seed}, {len(rows)} orders")
    print("=" * 78)
    print(f"distinct outcomes          {len(groups)} of {len(rows)} orders")
    print(f"published order            {published['order']}")
    print(f"  commits                  {published['total_commits']}")
    print(f"  rank by commits          {rank} of {len(rows)}")
    print(f"best                       {best['order']}  ({best['total_commits']} commits)")
    print(f"worst                      {worst['order']}  ({worst['total_commits']} commits)")
    print(f"violations across orders   {sum(r['violations'] for r in rows)}")
    print()
    for sig, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        total, refusals, violations = sig[0][0][1] * 0 or sum(dict(sig[0]).values()), sig[1], sig[2]
        print(f"  {len(members):>3} orders  commits={total:>5}  refusals={refusals:>4}  "
              f"violations={violations}  e.g. {members[0]['order']}")

    rels = determining_relations(rows)
    print(f"\nrelations that fix the commit total   {len(rels)} of {len(PAIRS)}: "
          + ", ".join(f"{a}<{b}" for a, b in rels))
    by_relation: dict[tuple, list[int]] = {}
    for row in rows:
        rel = relations(row["order"])
        by_relation.setdefault(tuple(rel[pair] for pair in rels), []).append(row["total_commits"])
    for key, totals in sorted(by_relation.items()):
        label = "  ".join(f"{a}<{b}={str(v):5}" for (a, b), v in zip(rels, key))
        print(f"  {len(totals):>3} orders  commits={min(totals):>5}  {label}")

    if args.json:
        args.json.write_text(json.dumps({"ticks": args.ticks, "seed": args.seed,
                                        "published": published, "rows": rows}, indent=2) + "\n")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
