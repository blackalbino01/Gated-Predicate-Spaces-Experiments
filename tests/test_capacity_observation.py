"""The capacity law against a real filesystem.

Predictions were committed in ``docs/prereg/observation.md`` before this file existed.
The naive identity is what a program assumes when it calls ``shutil.disk_usage()``; the
corrected one accounts for the root reservation.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from gps.observation import Observation, Outcome, check

ROOT = Path(__file__).resolve().parents[2] / "gated-predicate-spaces"

CAPACITY_SCHEMA = {"total": "Int", "used": "Int", "free": "Int", "reserved": "Int"}
CAPACITY = {
    "naive": lambda v: v["used"] + v["free"] == v["total"],
    "corrected": lambda v: v["used"] + v["free"] + v["reserved"] == v["total"],
}


def _sample(at: int) -> Observation:
    st = os.statvfs(ROOT)
    block = st.f_frsize
    return Observation(
        at=at,
        values={
            "total": st.f_blocks * block,
            "used": (st.f_blocks - st.f_bfree) * block,
            "free": st.f_bavail * block,
            "reserved": (st.f_bfree - st.f_bavail) * block,
        },
    )


def test_the_corrected_capacity_identity_holds_on_the_real_filesystem():
    """The corrected identity holds exactly, with no tolerance."""
    for verdict in check([_sample(0), _sample(1)], CAPACITY, CAPACITY_SCHEMA):
        assert verdict.detail["corrected"] is Outcome.HOLDS


def test_the_naive_identity_is_refuted_by_exactly_the_reservation():
    """The deficit is the reserved block count, not approximately it."""
    obs = _sample(0)
    if obs.values["reserved"] == 0:
        pytest.skip("this filesystem reserves nothing; the deficit cannot be observed")

    verdict = check([obs], CAPACITY, CAPACITY_SCHEMA)[0]
    assert verdict.detail["naive"] is Outcome.VIOLATED

    gap = obs.values["total"] - (obs.values["used"] + obs.values["free"])
    assert gap == obs.values["reserved"]


def test_without_observing_the_reservation_the_correction_is_undetermined():
    """The gap is visible; its cause is not. What you conclude is bounded by what you saw."""
    obs = _sample(0)
    if obs.values["reserved"] == 0:
        pytest.skip("no reservation on this filesystem")

    partial = Observation(at=0, values={**obs.values, "reserved": None})
    verdict = check([partial], CAPACITY, CAPACITY_SCHEMA)[0]
    assert verdict.detail["naive"] is Outcome.VIOLATED
    assert verdict.detail["corrected"] is Outcome.UNDETERMINED
