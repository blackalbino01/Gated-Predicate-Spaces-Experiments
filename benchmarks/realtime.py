"""Can the gate run live? Three questions, in the order a deployment asks them.

1. Deadline. C1 is `coupled and age <= tau_stale`, so evidence may lag its observation by at most
   tau_stale ticks. At a tick rate R the budget for one decision is tau_stale / R seconds. That is a
   property of the model, not of the machine, and it is the number an operator must meet.

2. Cost. The gate calls a solver. This measures the wall-clock cost of one decision per domain,
   which is a property of the machine and is reported, not pinned.

3. Price of skipping it. If a deadline forces the gate to be bypassed, what does the bypass admit?
   Committing the proposals the gate refuses and auditing the result counts what fail-open costs.

    python benchmarks/realtime.py
"""

from __future__ import annotations

import sys
import time
from copy import deepcopy
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "gated-predicate-spaces"))

from gps.adapters import ADAPTERS, SchemaGate  # noqa: E402
from gps.unsat_router import FeedforwardRouter  # noqa: E402

TICKS = 1_200
WARMUP = 100
RATES = (10, 100, 1_000)


def costs(cls, seed: int = 7) -> list[float]:
    """Wall-clock seconds for one gate decision, in loop order."""
    adapter = cls(seed=seed)
    gate = SchemaGate(adapter)
    samples: list[float] = []
    for t in range(TICKS):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        start = time.perf_counter_ns()
        result = gate.evaluate(ev, proposal)
        elapsed = time.perf_counter_ns() - start
        if t >= WARMUP:
            samples.append(elapsed / 1e9)
        if result.sat:
            adapter.commit(proposal)
        else:
            adapter.operate(FeedforwardRouter.select(result.failed), ev)
    return samples


def bypass(cls, seed: int = 7) -> tuple[int, int]:
    """(refused proposals, refused proposals that leave the domain failing audit when committed)."""
    adapter = cls(seed=seed)
    gate = SchemaGate(adapter)
    refused = harmful = 0
    for t in range(TICKS):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        result = gate.evaluate(ev, proposal)
        if result.sat:
            adapter.commit(proposal)
            continue
        refused += 1
        probe = deepcopy(adapter)
        probe.commit(proposal)
        if probe.audit():
            harmful += 1
        adapter.operate(FeedforwardRouter.select(result.failed), ev)
    return refused, harmful


def percentile(samples: list[float], q: float) -> float:
    ordered = sorted(samples)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def main() -> int:
    print("deadline from the model: C1 gives tau_stale ticks of lag, so the budget is tau_stale / R")
    print(f"{'domain':16}{'tau_stale':>11}" + "".join(f"{f'budget @ {r}Hz':>15}" for r in RATES))
    for cls in ADAPTERS:
        a = cls(seed=7)
        row = "".join(f"{1000.0 * a.tau_stale / r:>14.1f}ms" for r in RATES)
        print(f"{a.name:16}{a.tau_stale:>11.1f}{row}")

    print("\ncost per decision, wall clock (this machine; not a property of the model)")
    print(f"{'domain':16}{'decisions':>11}{'p50':>10}{'p99':>10}{'max':>10}{'rate':>12}")
    per_domain = {}
    for cls in ADAPTERS:
        samples = costs(cls)
        per_domain[cls(seed=7).name] = samples
        print(f"{cls(seed=7).name:16}{len(samples):>11}{1000 * median(samples):>9.3f}ms"
              f"{1000 * percentile(samples, 0.99):>9.3f}ms{1000 * max(samples):>9.3f}ms"
              f"{1.0 / percentile(samples, 0.99):>10.0f}/s")

    print("\ncan it keep up? a decision over budget means the evidence is older than tau_stale")
    print(f"{'rate':>8}{'budget':>10}{'over budget':>14}{'fail-closed refusals':>23}"
          f"{'headroom at p99':>18}")
    pooled = [x for samples in per_domain.values() for x in samples]
    tau = max(cls(seed=7).tau_stale for cls in ADAPTERS)
    for rate in (10, 50, 100, 250, 500, 1_000, 2_000):
        budget = tau / rate
        over = sum(1 for x in pooled if x > budget)
        p99 = percentile(pooled, 0.99)
        print(f"{rate:>6}Hz{1000 * budget:>9.1f}ms{100 * over / len(pooled):>13.1f}%"
              f"{100 * over / len(pooled):>22.1f}%{budget / p99:>17.1f}x")

    print("\nprice of skipping the gate under deadline pressure")
    print(f"{'domain':16}{'refused':>9}{'fail-open would break M':>25}")
    total_refused = total_harmful = 0
    for cls in ADAPTERS:
        refused, harmful = bypass(cls)
        total_refused += refused
        total_harmful += harmful
        print(f"{cls(seed=7).name:16}{refused:>9}{harmful:>25}")
    print(f"{'all domains':16}{total_refused:>9}{total_harmful:>25}")
    print("\nsummary")
    print(f"  domains  {len(ADAPTERS)}")
    print(f"  decisions timed  {sum(len(v) for v in per_domain.values())}")
    print(f"  refused, all domains  {total_refused}")
    print(f"  fail-open would break M  {total_harmful}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
