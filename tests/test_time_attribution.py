"""Fast and slow are verdicts about a commitment, not measurements of a clock.

``benchmarks/time_attribution.py`` prints what was measured. These tests assert the properties
that make the distinction real, and each one is the thing that would be false if speed were a
property of the clock rather than of the commitment the evidence is held against.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

from gps.gate import GateConfig  # noqa: E402
from time_attribution import LOOSE, TIGHT, measure  # noqa: E402


def test_the_same_age_is_judged_both_ways_by_two_commitments() -> None:
    m = measure()
    assert m["cases"] > 0
    assert m["flips"] == m["cases"], "identical ages produced the same verdict; speed is being read off the clock"


def test_the_flip_hangs_on_c1_alone() -> None:
    """If other conditions moved with the tolerance, the flip would prove nothing about time."""
    for age, tight, loose in measure()["judged"]:
        assert tight == (False, ("C1",)), f"age {age} tight: {tight}"
        assert loose == (True, ()), f"age {age} loose: {loose}"


def test_only_the_tolerance_differs_between_the_two_commitments() -> None:
    """The verdict moves because the commitment moved, not because the rest of the gate did."""
    tight = GateConfig(tau_stale=TIGHT).model_dump()
    loose = GateConfig(tau_stale=LOOSE).model_dump()
    assert {key for key in tight if tight[key] != loose[key]} == {"tau_stale"}


def test_the_same_span_is_refused_as_one_act_and_admitted_as_two() -> None:
    """The act is cut in two; the elapsed span is not."""
    m = measure()
    spans = m["spans"]
    assert m["long_refused"] == len(spans)
    assert m["short_admitted"] == 2 * len(spans)
    for span in spans:
        assert m["one_act"][span] == (False, ("C1",)), f"span {span} as one act"
        for verdict in m["two_acts"][span]:
            assert verdict == (True, ()), f"span {span} cut in two: {verdict}"
