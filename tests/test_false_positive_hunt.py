"""The gate admits what the system rejects: a rate, not a witness.

The claim that the gate never admits what the system rejects used to rest on one case, the
sqlite ablation. This runs the sweep over 1050 boundary points in four oracles and requires
two things at once:

    0 disagreements with the real models, and
    every planted divergence found by the same sweep when the model is deliberately weakened.

The second half is what makes the first half mean anything. A sweep that cannot fail reports
zeros whether or not the models are sound.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from benchmarks.false_positive_hunt import CONTROLS, hunt_fsize, hunt_make, hunt_permissions, hunt_sqlite

HUNTS = {
    "permissions": hunt_permissions,
    "fsize": hunt_fsize,
    "make": hunt_make,
    "sqlite": hunt_sqlite,
}


@pytest.mark.parametrize("name", sorted(HUNTS))
def test_the_model_never_admits_what_the_system_rejects(name):
    hunt = HUNTS[name]
    with tempfile.TemporaryDirectory() as tmp:
        probes, misses = hunt(Path(tmp))
    assert probes > 0, "a sweep with no probes proves nothing"
    assert misses == [], f"{name} disagreed at the boundary: {misses[:3]}"


@pytest.mark.parametrize("name", sorted(HUNTS))
def test_the_sweep_finds_a_planted_divergence(name):
    hunt = HUNTS[name]
    with tempfile.TemporaryDirectory() as tmp:
        _, control = hunt(Path(tmp), CONTROLS[name])
    assert control, f"the {name} sweep is blind to a planted false positive"
