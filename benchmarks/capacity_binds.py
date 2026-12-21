"""The capacity inequality is refused in each domain, not merely expressible in it.

Proposition (capacity form) says every domain's region is one inequality
``obligation <= capacity``. Counting adapter classes does not check that: a domain could carry
the inequality and never let it bind. This runs each domain and counts the refusals whose failed
set contains ``C2``, which is that inequality being enforced on a proposed post-state.

    python benchmarks/capacity_binds.py --ticks 480 --seed 7
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "gated-predicate-spaces"))

from gps.adapters import ADAPTERS, SchemaLoop  # noqa: E402
from gps.decision_log import DecisionLog  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticks", type=int, default=480)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    binds = 0
    print(f"{'domain':16}{'commits':>9}{'refusals':>10}{'C2 refusals':>13}")
    for cls in ADAPTERS:
        log = DecisionLog()
        report = SchemaLoop(cls(seed=args.seed), log=log).run(ticks=args.ticks)
        c2 = sum(1 for r in log if "C2" in r.conditions)
        binds += c2 > 0
        print(f"{report.domain:16}{report.commits:>9}{args.ticks - report.commits:>10}{c2:>13}")
    print(f"\ndomains where C2 binds  {binds}")
    return 0 if binds == len(ADAPTERS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
