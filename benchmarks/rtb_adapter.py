#!/usr/bin/env python3
"""Real-time bidding: a budget gate, and the five claims that decide whether it sells.

Domain logic lives in this file and not in ``gps``. The framework's claim is that an
adapter supplies sorts, one invariant, a price, an atomicity flag and four hooks, and that
the gate, the ladder and the loop are shared and unmodified. If this file needed anything
from ``gps`` beyond ``DomainAdapter``, that claim would be false.

The domain. A bidding agent commits ``bid`` cents against a campaign budget. The invariant
is ``spend + bid <= budget``, in integer cents, so it is exact: no float boundary exists
for a bid to sit on. The budget is set by a human and moves without notice, which is the
frame; the spend accrues from wins the agent does not control.

The trace plants two things and measures what the framework claims about each:

  1. 180 bids that would overspend, and a separate 40-tick scenario for the exact
     boundary, where a bid spends the budget to the last cent and must be admitted.
  2. 20 budget changes, arranged as 10 excursions (a cut, then a restore). The arrangement
     matters: a cut and a restore return the frame to the digest it had at the last commit,
     so a digest comparison reports no move while two moves happened. This is the case the
     FrameClock exists for, and the trace is built to expose it rather than avoid it.

The boundary case is a separate scenario because a bid that spends the whole budget ends
the campaign: every later bid is then a genuine breach, which would drown the main trace in
refusals that are correct rather than informative.

Usage:  python3 benchmarks/rtb_adapter.py [--ticks 200000] [--rate 200] [--quick]
"""

from __future__ import annotations

import argparse
import dataclasses
import random
import statistics
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaGate, SchemaLoop  # noqa: E402
from gps.decision_log import DecisionLog  # noqa: E402
from gps.models import RoutingMode  # noqa: E402
from gps.stability import FrameClock, digest  # noqa: E402

BUDGET_CENTS = 50_000_000          # $500,000 for the campaign
BID_LOW, BID_HIGH = 50, 150        # $0.50 to $1.50 per impression, in cents
CORE_HOUR_USD = 0.03               # stated assumption, not a measurement


@dataclass(frozen=True)
class Event:
    """One planted thing, at one tick. The schedule is the trace's, not the adapter's."""

    tick: int
    kind: str          # "overspend" | "cut" | "restore"
    value: int = 0


class RtbAdapter(DomainAdapter):
    """Campaign spend against a budget, in integer cents."""

    name = "rtb"
    schema = {"spend_cents": "Int", "budget_cents": "Int"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 1.0

    def __init__(self, events: dict[int, Event], seed: int = 11,
                 budget_cents: int = BUDGET_CENTS, bid_cents: int | None = None) -> None:
        self._events = events
        self._rng = random.Random(seed)
        self._budget0 = budget_cents
        self._fixed_bid = bid_cents
        self.spend_cents = 0
        self.budget_cents = budget_cents
        self._bid = 0
        self._t = 0
        self.bids: list[int] = []
        self.frame_moves = 0        # every budget change this adapter actually applied

    # ------------------------------------------------------------------ C3
    def invariants(self, post):
        return post["spend_cents"] <= post["budget_cents"]

    # -------------------------------------------------------------- runtime
    def observe(self, t: int) -> Evidence:
        self._t = t
        event = self._events.get(t)

        if event is not None and event.kind == "restore":
            if self.budget_cents != self._budget0:
                self.budget_cents = self._budget0
                self.frame_moves += 1

        remaining = self.budget_cents - self.spend_cents
        if event is not None and event.kind == "overspend":
            self._bid = remaining + event.value
        elif self._fixed_bid is not None:
            self._bid = self._fixed_bid
        else:
            self._bid = self._rng.randint(BID_LOW, BID_HIGH)

        if event is not None and event.kind == "cut":
            # One cent below what this bid needs: the bid breaches, the standing state does not.
            self.budget_cents = self.spend_cents + self._bid - 1
            self.frame_moves += 1

        self.bids.append(self._bid)
        return Evidence(
            values={"spend_cents": self.spend_cents, "budget_cents": self.budget_cents},
            v_env=1.0,
            v_sys=2.0,
            age=0.0,
            coupled=True,
        )

    def propose(self, ev: Evidence) -> Proposal:
        return Proposal(
            post={
                "spend_cents": self.spend_cents + self._bid,
                "budget_cents": self.budget_cents,
            },
            price=0.001,
            atomic=True,
            note=f"bid={self._bid}",
        )

    def commit(self, p: Proposal) -> None:
        self.spend_cents = int(p.post["spend_cents"])

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def parameters(self) -> dict[str, object]:
        """The budget is a term of ``M`` that a human moves between ticks."""
        return {"budget_cents": self.budget_cents}

    def audit(self) -> tuple[str, ...]:
        return () if self.spend_cents <= self.budget_cents else ("spend_over_budget",)


def build_schedule(ticks: int, excursions: int, overspends: int,
                   seed: int = 5) -> dict[int, Event]:
    """Plant the events: overspend attempts, and budget excursions."""
    rng = random.Random(seed)
    taken: set[int] = set()

    def pick(low: int, high: int) -> int:
        while True:
            t = rng.randint(low, high)
            if t not in taken and t + 1 not in taken and t - 1 not in taken:
                taken.add(t)
                return t

    # The planting window scales with the trace, so a 2,000-tick smoke run has somewhere to
    # put its events instead of an empty range.
    lo = max(2, ticks // 10)
    hi = max(lo + 1, ticks - lo)

    events: dict[int, Event] = {}
    for _ in range(overspends):
        t = pick(lo, hi)
        events[t] = Event(t, "overspend", rng.randint(1, 10_000))
    for _ in range(excursions):
        cut = pick(lo, hi)
        events[cut] = Event(cut, "cut")
        events[cut + 1] = Event(cut + 1, "restore")
    return events


def run(ticks: int, excursions: int, overspends: int, record_log: bool = True,
        budget_cents: int = BUDGET_CENTS, fixed_bid: int | None = None
        ) -> dict[str, object]:
    events = build_schedule(ticks, excursions, overspends)
    adapter = RtbAdapter(events, budget_cents=budget_cents, bid_cents=fixed_bid)
    gate = SchemaGate(adapter)
    log = DecisionLog() if record_log else None

    clock = FrameClock()
    epoch_at_commit = 0
    digest_at_commit = digest(adapter.parameters())
    moves_at_commit = 0

    latencies: list[float] = []
    stats: Counter[str] = Counter()
    breaches = refused_breach = admitted_breach = refused_safe = admitted_safe = 0
    overspend_cents = fail_open_cents = 0
    per_tick: list[tuple[int, bool]] = []

    for t in range(ticks):
        ev = adapter.observe(t)
        epoch_now = clock.observe(adapter.parameters())
        proposal = adapter.propose(ev)

        # Ground truth from the adapter's own bookkeeping, not from either mechanism.
        truth_moved = adapter.frame_moves != moves_at_commit
        clock_says = epoch_now != epoch_at_commit
        digest_says = digest(adapter.parameters()) != digest_at_commit
        if truth_moved:
            stats["truth_moved"] += 1
            stats["clock_right_moved"] += int(clock_says)
            stats["digest_right_moved"] += int(digest_says)
        else:
            stats["truth_still"] += 1
            stats["clock_right_still"] += int(not clock_says)
            stats["digest_right_still"] += int(not digest_says)

        start = time.perf_counter()
        result = gate.evaluate(ev, proposal)
        latencies.append(time.perf_counter() - start)

        would_breach = adapter.spend_cents + adapter.bids[-1] > adapter.budget_cents
        breaches += int(would_breach)
        if result.sat:
            if would_breach:
                admitted_breach += 1
                fail_open_cents += adapter.spend_cents + adapter.bids[-1] - adapter.budget_cents
            else:
                admitted_safe += 1
            adapter.commit(proposal)
            epoch_at_commit = epoch_now
            digest_at_commit = digest(adapter.parameters())
            moves_at_commit = adapter.frame_moves
        else:
            if would_breach:
                refused_breach += 1
                overspend_cents += adapter.spend_cents + adapter.bids[-1] - adapter.budget_cents
            else:
                refused_safe += 1
            adapter.operate(RoutingMode.TEMPORAL_DELAY, ev)

        per_tick.append((t, result.sat))
        if log is not None:
            log.record(tick=t, admitted=result.sat, conditions=result.failed,
                       mode=None if result.sat else RoutingMode.TEMPORAL_DELAY.value,
                       frame_epoch=epoch_now, cost=proposal.price)

    return {
        "ticks": ticks, "adapter": adapter, "log": log, "latencies": latencies,
        "stats": stats, "breaches": breaches, "refused_breach": refused_breach,
        "admitted_breach": admitted_breach, "refused_safe": refused_safe,
        "admitted_safe": admitted_safe, "overspend_cents": overspend_cents,
        "fail_open_cents": fail_open_cents, "per_tick": per_tick,
    }


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def block(values: list[float], start: int, stop: int) -> tuple[float, float]:
    chunk = values[start:stop]
    return statistics.median(chunk) * 1e3, pct(chunk, 0.99) * 1e3


def boundary_scenario() -> tuple[bool, str]:
    """A bid that spends the budget exactly must be admitted; one cent more must not."""
    budget = 1_000_000
    adapter = RtbAdapter({}, budget_cents=budget, bid_cents=50_000)
    gate = SchemaGate(adapter)
    admitted: list[bool] = []
    for t in range(40):
        if t == 20:
            adapter._fixed_bid = budget - adapter.spend_cents      # spend to the last cent
        elif t == 21:
            adapter._fixed_bid = 1                                  # one cent too many
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        result = gate.evaluate(ev, proposal)
        admitted.append(result.sat)
        if result.sat:
            adapter.commit(proposal)
    ok = all(admitted[:21]) and not admitted[21]
    return ok, (f"tick 20 (exact spend) admitted {admitted[20]}, "
                f"tick 21 (one cent over) admitted {admitted[21]}, "
                f"refusals before tick 20: {sum(1 for a in admitted[:20] if not a)}")


def shard_scenario(shards: int, ticks: int, cap_cents: int = BUDGET_CENTS,
                   seed: int = 3) -> dict[str, float]:
    """Partition the cap across shards, and measure what the partition costs.

    Each shard enforces ``spend_shard <= cap / S`` exactly, so total spend cannot exceed the
    cap: the overspend risk is removed by construction. The price is paid in utilisation. A
    shard whose demand is small leaves its slice unused while a busy shard is refused against
    a slice it has already spent, so the residue of the partition is slack, and slack is a
    number rather than a caveat.

    Demand is drawn unevenly on purpose: with identical shards the partition costs almost
    nothing, and that would hide the effect it is supposed to price.
    """
    rng = random.Random(seed)
    slice_cents = cap_cents // shards
    demand = [rng.uniform(0.25, 4.0) for _ in range(shards)]
    total_demand = sum(demand)
    base = int(1.5 * cap_cents / (ticks * total_demand))     # demand exceeds the cap by half

    adapters = [RtbAdapter({}, budget_cents=slice_cents, bid_cents=max(1, int(base * d)))
                for d in demand]
    gates = [SchemaGate(a) for a in adapters]
    starved = 0
    for t in range(ticks):
        for a, g in zip(adapters, gates):
            ev = a.observe(t)
            proposal = a.propose(ev)
            result = g.evaluate(ev, proposal)
            if result.sat:
                a.commit(proposal)
            elif sum(x.spend_cents for x in adapters) < cap_cents:
                starved += 1        # refused while the campaign as a whole still had headroom

    realised = sum(x.spend_cents for x in adapters)
    return {
        "shards": shards,
        "demand_spread": max(demand) / min(demand),
        "realised_cents": realised,
        "cap_cents": cap_cents,
        "slack_pct": 100.0 * (1.0 - realised / cap_cents),
        "starved_ticks": starved,
        "overspend_cents": max(0, realised - cap_cents),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticks", type=int, default=200_000)
    parser.add_argument("--rate", type=float, default=200.0, help="shard rate, decisions/s")
    parser.add_argument("--excursions", type=int, default=10)
    parser.add_argument("--overspends", type=int, default=180)
    parser.add_argument("--shards", type=int, default=4)
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    if args.quick:
        args.ticks, args.excursions, args.overspends = 2_000, 3, 10

    started = time.perf_counter()
    r = run(args.ticks, args.excursions, args.overspends)
    wall = time.perf_counter() - started
    lat, stats = r["latencies"], r["stats"]
    budget_ms = 2.0 / (2.0 * args.rate) * 1e3        # tau/(2R), tau = 2 ticks

    print(f"\nRTB trace: {r['ticks']:,} ticks, shard rate {args.rate:g} Hz, "
          f"wall {wall:.1f}s, budget tau/(2R) = {budget_ms:.3f} ms")

    print("\nclaim 1  envelope")
    print(f"  p50 {statistics.median(lat) * 1e3:.3f}  p99 {pct(lat, 0.99) * 1e3:.3f}  "
          f"p999 {pct(lat, 0.999) * 1e3:.3f}  max {max(lat) * 1e3:.3f}  (ms)")
    n = len(lat)
    for label, lo in (("first 1k", 0), ("middle 1k", n // 2), ("last 1k", n - 1_000)):
        med, p99 = block(lat, lo, lo + 1_000)
        print(f"  {label:<10} p50 {med:.3f}  p99 {p99:.3f}")
    over = sum(1 for x in lat if x * 1e3 > budget_ms)
    print(f"  decisions over budget  {over} of {len(lat):,}  ({over / len(lat):.4%})")
    ok1 = pct(lat, 0.99) * 1e3 <= budget_ms
    print(f"  p99 <= budget: {'PASS' if ok1 else 'FAIL'}")

    print("\nclaim 2  breach prevention")
    print(f"  bids that would overspend   {r['breaches']}")
    print(f"  refused                     {r['refused_breach']}")
    print(f"  admitted                    {r['admitted_breach']}")
    print(f"  safe bids refused           {r['refused_safe']}")
    print(f"  overspend avoided           ${r['overspend_cents'] / 100:,.2f}")
    ok_boundary, boundary_detail = boundary_scenario()
    print(f"  exact boundary: {boundary_detail}")
    ok2 = (r["admitted_breach"] == 0 and r["refused_safe"] == 0 and ok_boundary)
    print(f"  no admitted breach, no false refusal, boundary exact: "
          f"{'PASS' if ok2 else 'FAIL'}")

    print("\nclaim 3  attribution: FrameClock against a parameter digest")
    moved = stats["truth_moved"]
    clock_all = stats["clock_right_moved"] + stats["clock_right_still"]
    digest_all = stats["digest_right_moved"] + stats["digest_right_still"]
    print(f"  decisions where the frame moved since the last commit  {moved}")
    print(f"  decisions where it did not                             {stats['truth_still']}")
    print(f"  FrameClock  {stats['clock_right_moved']} / {moved} on moved ticks,"
          f"  {stats['clock_right_still']} / {stats['truth_still']} on still ticks,"
          f"  {clock_all} / {r['ticks']} overall")
    print(f"  digest      {stats['digest_right_moved']} / {moved} on moved ticks,"
          f"  {stats['digest_right_still']} / {stats['truth_still']} on still ticks,"
          f"  {digest_all} / {r['ticks']} overall")
    print(f"  separation on moved ticks  "
          f"{stats['clock_right_moved'] - stats['digest_right_moved']}")
    ok3 = (stats["clock_right_moved"] == moved
           and stats["clock_right_still"] == stats["truth_still"])
    print(f"  FrameClock correct on every decision: {'PASS' if ok3 else 'FAIL'}")

    print("\nclaim 4  DecisionLog")
    log = r["log"]
    stored_head = log.head
    intact = log.verify()
    index = len(log) // 2
    original = log._records[index]
    log._records[index] = dataclasses.replace(original, admitted=not original.admitted)
    mutation_caught = not log.verify()
    log._records[index] = original
    restored = log.verify()
    truncated = log._records.pop()
    blind = log.verify()
    anchor_caught = log.head != stored_head
    log._records.append(truncated)
    print(f"  records                    {len(log)}")
    print(f"  verify() intact            {intact}")
    print(f"  one entry mutated at {index}: verify() detects it  {mutation_caught}")
    print(f"  verify() after restore     {restored}")
    print(f"  last entry removed -> verify() alone  {blind} (blind),"
          f" anchor comparison  {anchor_caught} (catches it)")
    ok4 = intact and mutation_caught and restored and blind and anchor_caught
    print(f"  tamper detected, truncation caught only by the anchor: "
          f"{'PASS' if ok4 else 'FAIL'}")

    print("\nclaim 5  break-even")
    gate_usd = statistics.median(lat) * CORE_HOUR_USD / 3600.0
    n_breach = r["breaches"]
    n_refuse = r["refused_breach"] + r["refused_safe"]
    print(f"  gate cost per decision  ${gate_usd:.3e} at ${CORE_HOUR_USD}/core-hour")
    print(f"  breaches {n_breach}, refusals {n_refuse}, decisions {r['ticks']:,}")
    print(f"  {'c_breach':>9} {'break-even c_refusal':>21} {'ratio':>8}"
          f" {'false refusals absorbed':>25}")
    sweep_ok = True
    for c_breach in (1.0, 10.0, 100.0, 1000.0):
        c_refusal_star = (n_breach * c_breach - r["ticks"] * gate_usd) / n_refuse
        ratio = c_breach / c_refusal_star if c_refusal_star > 0 else float("inf")
        c_refusal = 1e-3
        absorbed = (n_breach * (c_breach - c_refusal) - r["ticks"] * gate_usd) / c_refusal
        print(f"  {c_breach:>9.0f} {c_refusal_star:>21.6f} {ratio:>8.1f} {absorbed:>25,.0f}")
        if c_refusal_star <= 0:
            sweep_ok = False
    print(f"  break-even positive for every breach price: {'PASS' if sweep_ok else 'FAIL'}")

    print("\nconsistency with SchemaLoop")
    probe = min(5_000, max(500, args.ticks // 4))
    mine = run(probe, 2, 8, record_log=False)
    my_commits = sum(1 for _, sat in mine["per_tick"] if sat)
    report = SchemaLoop(RtbAdapter(build_schedule(probe, 2, 8)), log=None).run(ticks=probe)
    agree = report.commits == my_commits
    print(f"  SchemaLoop commits {report.commits}, this loop {my_commits}"
          f"  agree: {'PASS' if agree else 'FAIL'}")

    print(f"\nclaim 6  the sharding residue, measured")
    shard_ticks = 200 if args.quick else 2_000
    sh = shard_scenario(args.shards, shard_ticks)
    print(f"  shards {sh['shards']}, demand spread {sh['demand_spread']:.1f}x, "
          f"{shard_ticks} ticks each")
    print(f"  realised ${sh['realised_cents'] / 100:,.2f} of ${sh['cap_cents'] / 100:,.2f}"
          f"   slack {sh['slack_pct']:.2f}%")
    print(f"  ticks refused with campaign headroom left  {sh['starved_ticks']}")
    print(f"  overspend ${sh['overspend_cents'] / 100:,.2f}"
          f"  {'PASS' if sh['overspend_cents'] == 0 else 'FAIL'}")
    ok6 = sh["overspend_cents"] == 0

    all_ok = ok1 and ok2 and ok3 and ok4 and sweep_ok and agree and ok6
    print(f"\nall claims: {'PASS' if all_ok else 'FAIL'}")

    # Machine-readable lines, so verify.sh pins the deterministic ones and never the
    # latency, which is a property of the machine rather than of the code.
    print()
    for key, value in (
        ("ticks", r["ticks"]),
        ("breaches", r["breaches"]),
        ("refused", r["refused_breach"]),
        ("admitted_breach", r["admitted_breach"]),
        ("false_refusals", r["refused_safe"]),
        ("boundary_ok", int(ok_boundary)),
        ("moved", moved),
        ("clock_right_moved", stats["clock_right_moved"]),
        ("digest_right_moved", stats["digest_right_moved"]),
        ("log_intact", int(intact)),
        ("tamper_caught", int(mutation_caught)),
        ("truncation_blind", int(blind)),
        ("anchor_catches", int(anchor_caught)),
        ("records", len(log)),
        ("tamper_at", index),
        ("shard_overspend", sh["overspend_cents"]),
        ("shard_slack_pct", f"{sh['slack_pct']:.2f}"),
        ("claims_ok", int(all_ok)),
    ):
        print(f"rtb: {key} {value}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
