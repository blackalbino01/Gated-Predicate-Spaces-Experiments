"""The invariant breach that used to be here, and the part the fix cannot remove.

History, measured before the fix: at 20 seeds the scheduler breached `queue_over_capacity` on
15% of seeds at 120 ticks, 55% at 240 and 90% at 480. The gate was never at fault. At tick 30
it admitted `queue=8` against `capacity=8`, which held; at tick 31 the same proposal was
refused and nothing committed; at tick 32 `observe()` re-drew capacity as 7 and `audit()`
compared the standing queue against the new capacity. The region moved under a state that no
act touched.

The adapter now floors capacity at the queue already accepted. Breach rate: 0 of 240 runs.

What the fix does not address, and what these tests keep visible: no condition constrains the
world moving the parameters of an invariant between ticks. The framework now states that as the
hypothesis of its soundness claim (`gps/stability.py`, the paper's Remark on stability) and counts the
two failures separately, so a breach is attributed to the gate or to the frame rather than to
both. `analysis.invariant_terms` still reports environment-mutable terms in three domains; they
are safe only because each invariant is one-sided in the direction the environment moves the
term, which is a property of the models, not of the gate.
"""

from __future__ import annotations

from analysis.invariant_terms import report
from gps.adapters import ADAPTERS, SchemaLoop
from gps.adapters.scheduler import SchedulerAdapter

KNOWN_EXPOSED = {
    "flash_loan": {"blocks_left"},
    "scheduler": {"capacity"},
    "tcp_congestion": set(),
    "tool_agent": {"conforms", "tokens"},
}


def test_no_domain_breaches_across_seeds():
    for cls in ADAPTERS:
        for seed in range(1, 11):
            report_ = SchemaLoop(cls(seed=seed)).run(ticks=120)
            assert not report_.violations, f"{report_.domain} seed {seed}: {report_.violations}"


def test_capacity_never_falls_below_the_standing_queue():
    adapter = SchedulerAdapter(seed=8)
    for t in range(120):
        ev = adapter.observe(t)
        assert ev.values["capacity"] >= ev.values["queue"], f"tick {t}"


def test_the_framework_counts_the_frame_it_assumes():
    report = SchemaLoop(SchedulerAdapter(seed=8)).run(ticks=120)
    assert report.frame_moves > 0, "the instrument must see capacity being re-drawn"
    assert report.frame_moves_into_violation == 0, "no move may carry a standing state out of M"


def test_the_screen_still_names_every_mutable_invariant_term():
    found = {domain: set(row["exposed"]) for domain, row in report().items()}
    assert found == KNOWN_EXPOSED, (
        "a new invariant term is environment-mutable, or one was removed: "
        f"{ {d: sorted(v) for d, v in found.items()} }"
    )
