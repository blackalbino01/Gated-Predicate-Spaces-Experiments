"""The tool-loop harness: determinism, safety, and the model gap it exposes."""

from __future__ import annotations

from benchmarks.tool_loop import (
    RESERVE,
    run_baseline,
    run_gated,
    sweep,
)


def test_both_arms_are_deterministic():
    assert run_baseline() == run_baseline()
    assert run_gated() == run_gated()


def test_the_gated_arm_commits_no_violation():
    """The reserve is protected by the model, not by the world. The gate must hold it."""
    assert run_gated().violations == 0


def test_the_baseline_commits_violations():
    """If this ever reaches zero the harness has stopped testing anything."""
    assert run_baseline().violations > 0


def test_the_gate_makes_fewer_calls_than_the_retrying_baseline():
    baseline, gated = run_baseline(), run_gated()
    assert gated.attempts < baseline.attempts
    assert baseline.rejected > 0 and gated.rejected == 0


def test_the_gate_admits_fewer_acts_than_the_retrying_baseline():
    """The price of the gate is acts not taken; a refusal is a lost act unless routed."""
    assert run_gated().admitted < run_baseline().admitted


def test_the_model_gap_is_real_and_attributable():
    """The gate admits some calls the world then refuses: staleness the age proxy misses."""
    gated = run_gated()
    assert gated.disagreements > 0
    assert set(gated.disagreement_causes) <= {"ESTALE", "EBUSY", "ENOSPC"}
    assert sum(gated.disagreement_causes.values()) == gated.disagreements


def test_recovery_through_temporal_delay_never_costs_safety():
    plain, recovered = run_gated(), run_gated(recover=True)
    assert recovered.violations == 0
    assert recovered.admitted >= plain.admitted


def test_cost_per_admitted_act_rises_with_epsilon():
    rows = sweep((5.0, 25.0, 100.0))
    per_act = [arm.per_admitted for _eps, arm, _recovered in rows]
    assert per_act == sorted(per_act)


def test_the_reserve_is_the_only_protected_key():
    """A guard against the world silently protecting more than the model knows."""
    baseline = run_baseline()
    assert baseline.violations > 0
    assert RESERVE == "reserve"
