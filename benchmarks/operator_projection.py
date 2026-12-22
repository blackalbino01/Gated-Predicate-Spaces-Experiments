"""How much of the ladder result depends on ActiveAvoidance's projection and on its margin.

The adapters implement `ActiveAvoidance` as a bare reject; its definition adds a projection away
from the boundary. `projection=True` implements it as the largest act whose post-state clears M by
a reserve of `projection_margin` (a fraction of the headroom: capital in flash_loan, slack in
scheduler, token budget in tool_agent, service in tcp). This sweeps that margin, because a claim
about what the projection does is a claim about a modelling choice unless the choice is varied.

Two measurements per margin:
  structure  the 120 orderings at seed 7, 120 ticks: published order, best order, class count
  forks      every refusal carrying exactly one of C3, C4 (seeds 6-8, 240 ticks), each operator
             applied to a copy, ten ticks with one rule for later refusals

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
MARGINS = (0.0, 0.1, 0.25, 0.5, 1.0)
INDEX = {mode: i for i, (_, mode) in enumerate(ARMS)}


def measure(perm, seed: int, ticks: int, margin: float) -> tuple[int, float]:
    """(admitted acts, price per admitted act) over the four domains."""
    reports = [SchemaLoop(cls(seed=seed, projection=True, projection_margin=margin),
                          order=perm).run(ticks=ticks) for cls in ADAPTERS]
    commits = sum(r.commits for r in reports)
    spent = sum(r.epsilon_spent for r in reports)
    return commits, (spent / commits if commits else 0.0)


def total(perm, seed: int, ticks: int, margin: float) -> int:
    return measure(perm, seed, ticks, margin)[0]


def structure(margin: float, seed: int = 7, ticks: int = 120) -> dict[str, object]:
    """Published and best admitted counts, class count, prices, and who reaches the best."""
    published, pub_price = measure(PUBLISHED, seed, ticks, margin)
    rows = [(p, *measure(p, seed, ticks, margin)) for p in itertools.permutations(CONDS)]
    best = max(c for _, c, _ in rows)
    at_best = [p for p, c, _ in rows if c == best]
    return {
        "published": published,
        "pub_price": pub_price,
        "best": best,
        "best_price": min(pr for _, c, pr in rows if c == best),
        "classes": len({c for _, c, _ in rows}),
        "at_best": len(at_best),
        "c4_first": all(p.index("C4") < p.index("C1") and p.index("C4") < p.index("C3")
                        for p in at_best),
    }


def forks(margin: float, seeds=(6, 7, 8), ticks: int = 240,
          horizon: int = 10) -> tuple[int, int, int, int, int]:
    """(states, CI above AA, CI below AA, state-preserving above AA, state-preserving below AA)."""
    ci, aa, na = INDEX[RoutingMode.CAUSAL_INVERSION], INDEX[RoutingMode.ACTIVE_AVOIDANCE], \
        INDEX[RoutingMode.NARRATIVE_ABSORPTION]
    states = ci_up = ci_down = na_up = na_down = 0
    for cls in ADAPTERS:
        for seed in seeds:
            for state, ev, t, kind in snapshots(cls, seed, ticks, projection=True, margin=margin):
                if kind != "one":
                    continue
                s = [arm(state, ev, mode, t, horizon, RoutingMode.TEMPORAL_DELAY) for _, mode in ARMS]
                states += 1
                ci_up += s[ci] > s[aa]
                ci_down += s[ci] < s[aa]
                na_up += s[na] > s[aa]
                na_down += s[na] < s[aa]
    return states, ci_up, ci_down, na_up, na_down


def main() -> int:
    print("projection margins (structure: seed 7, 120 ticks; forks: seeds 6-8, 240 ticks, 10 after)")
    print(f"{'margin':>7}{'published':>11}{'price':>8}{'best':>6}{'price':>8}{'classes':>9}"
          f"{'at best':>9}{'forks':>7}{'CI>AA':>7}{'CI<AA':>7}{'NA>AA':>7}{'NA<AA':>7}")
    rows = []
    for margin in MARGINS:
        st = structure(margin)
        states, ci_up, ci_down, na_up, na_down = forks(margin)
        rows.append({**st, "margin": margin, "forks": states, "ci_up": ci_up,
                     "ci_down": ci_down, "na_up": na_up, "na_down": na_down})
        print(f"{margin:>7.2f}{st['published']:>11}{st['pub_price']:>8.2f}{st['best']:>6}"
              f"{st['best_price']:>8.2f}{st['classes']:>9}{st['at_best']:>9}"
              f"{states:>7}{ci_up:>7}{ci_down:>7}{na_up:>7}{na_down:>7}")
    def line(label: str, values: list[object]) -> None:
        print(f"  {label}  " + " ".join(str(v) for v in values))
    print("summary")
    line("reserves", [len(rows)])
    line("classes at each reserve", [r["classes"] for r in rows])
    line("published at each reserve", [r["published"] for r in rows])
    line("best at each reserve", [r["best"] for r in rows])
    line("best orders at each reserve", [r["at_best"] for r in rows])
    line("reserves where every best order puts C4 first",
         [sum(1 for r in rows if r["c4_first"])])
    line("price at each reserve", [f"{r['pub_price']:.2f}" for r in rows])
    line("best price at each reserve", [f"{r['best_price']:.2f}" for r in rows])
    line("forks at each reserve", [r["forks"] for r in rows])
    line("CausalInversion above AA at each reserve", [r["ci_up"] for r in rows])
    line("CausalInversion below AA at each reserve", [r["ci_down"] for r in rows])
    line("projection below a state-preserving operator at each reserve",
         [r["na_up"] for r in rows])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
