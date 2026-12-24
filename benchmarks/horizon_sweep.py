#!/usr/bin/env python3
"""Breach rate over seeds and horizons, instead of one seed and one horizon.

`run_cross_domain.py` reports zero violations at seed 7 and 120 ticks. That is a point, and
`tests/test_capacity_revocation.py` shows the point does not survive seed 8. This sweep reports
the rate: for each horizon, how many of N seeds breach, in which domain, and against which
invariant name.

    python benchmarks/horizon_sweep.py
    python benchmarks/horizon_sweep.py --seeds 20 --horizons 120 240 480 --json out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

from gps.adapters import ADAPTERS, SchemaLoop  # noqa: E402


def sweep(seeds: list[int], horizons: list[int]) -> list[dict]:
    rows = []
    for ticks in horizons:
        for cls in ADAPTERS:
            breaching = []
            names: Counter[str] = Counter()
            for seed in seeds:
                report = SchemaLoop(cls(seed=seed)).run(ticks=ticks)
                if report.violations:
                    breaching.append(seed)
                    names.update(report.violations)
            rows.append(
                {
                    "ticks": ticks,
                    "domain": report.domain,
                    "seeds": len(seeds),
                    "breaching": breaching,
                    "rate": round(len(breaching) / len(seeds), 3),
                    "invariants": dict(names),
                }
            )
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--horizons", type=int, nargs="+", default=[120, 240, 480])
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    seeds = list(range(1, args.seeds + 1))
    rows = sweep(seeds, args.horizons)

    print(f"\nBreach rate — seeds 1-{args.seeds}, horizons {args.horizons}")
    print("=" * 78)
    print(f"{'ticks':>7}{'domain':>17}{'breaching seeds':>18}{'rate':>7}  invariants")
    print("-" * 78)
    for r in rows:
        seeds_txt = ",".join(str(s) for s in r["breaching"]) or "-"
        names = ",".join(f"{k}x{v}" for k, v in r["invariants"].items()) or "-"
        print(f"{r['ticks']:>7}{r['domain']:>17}{seeds_txt:>18}{r['rate']:>7}  {names}")
    print("-" * 78)
    total = sum(len(r["breaching"]) for r in rows)
    print(f"domain-runs that breach: {total} of {len(rows) * len(seeds)}")

    if args.json:
        args.json.write_text(json.dumps({"seeds": seeds, "rows": rows}, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
