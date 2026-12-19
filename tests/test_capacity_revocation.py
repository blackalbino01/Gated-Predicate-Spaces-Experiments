"""The one invariant breach in the four domains, and what causes it.

`run_cross_domain.py` reports zero violations at seed 7, 120 ticks. That is true, and it is a
point, not a rate: at seed 8 the scheduler breaches once at tick 32, and at 240 ticks seed 7
breaches too.

    DIAGNOSIS (measured, not inferred)

    The gate is not at fault. At tick 30 the scheduler admits `queue=8` against
    `capacity=8` — satisfiable, and true at the time. At tick 31 the same proposal is refused
    and nothing commits, so the queue stays at 8. At tick 32 `observe()` re-draws capacity as
    7, and `audit()` compares the standing queue against the new capacity.

    So the region moved under a state that no act touched. Every condition in the framework
    constrains an act; none constrains the world changing the parameters of the invariant
    between ticks. The scheduler states `queue <= capacity` with `capacity` as a post-state
    field that the environment re-draws each tick, which is what makes the breach reachable.

    This is a hole in the model of the domain, not a soundness bug in the gate, and the tests
    below separate the two so that neither claim absorbs the other.
"""

from __future__ import annotations

import pytest

from gps.adapters.base import SchemaGate
from gps.adapters.scheduler import SchedulerAdapter


def replay(seed: int, ticks: int) -> list[tuple[int, int, int, bool, tuple[str, ...]]]:
    adapter = SchedulerAdapter(seed=seed)
    gate = SchemaGate(adapter)
    rows = []
    for t in range(ticks):
        ev = adapter.observe(t)
        proposal = adapter.propose(ev)
        result = gate.evaluate(ev, proposal)
        if result.sat:
            adapter.commit(proposal)
        rows.append((t, int(ev.values["queue"]), int(ev.values["capacity"]),
                     result.sat, adapter.audit()))
    return rows


def test_the_gate_admits_only_what_holds_at_the_time():
    for t, queue, capacity, sat, _ in replay(seed=8, ticks=120):
        if sat:
            assert queue + 2 <= capacity or queue <= capacity, f"tick {t}"


def test_the_breach_arrives_without_an_act():
    rows = replay(seed=8, ticks=120)
    breached = [r for r in rows if r[4]]
    assert breached, "the recorded breach is gone; if the adapter was fixed, update this file"
    t, queue, capacity, sat, problems = breached[0]
    assert problems == ("queue_over_capacity",)
    assert (t, queue, capacity) == (32, 8, 7)
    assert not sat, "the breaching tick did not admit anything"


def test_the_queue_does_not_move_across_the_breach():
    rows = {t: r for t, *r in replay(seed=8, ticks=120)}
    queue_31, queue_32 = rows[31][0], rows[32][0]
    assert queue_31 == queue_32, "the queue moved, which would make this a C3 failure"
    assert not rows[31][2] and not rows[32][2], "a commit would make this a C3 failure"
    assert rows[31][1] != rows[32][1], "capacity did not change, so nothing was revoked"


def test_the_breach_is_a_rate_not_a_point():
    hits = [seed for seed in range(1, 11) if any(r[4] for r in replay(seed, 120))]
    assert hits, "no seed breaches at 120 ticks"
    assert len(hits) < 10, "every seed breaches; the zero-violation claim would be empty"
