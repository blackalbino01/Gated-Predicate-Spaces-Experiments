"""Frame-shift attribution: the rule works, the fingerprint is the weak part."""

from __future__ import annotations

from benchmarks.frame_shift import (
    SEEDS,
    detect_epoch,
    detect_paper,
    detect_window,
    generate,
    run,
    score,
)


def test_generation_is_deterministic():
    assert generate(3) == generate(3)


def test_every_breach_carries_one_of_two_labels():
    for seed in SEEDS:
        for _tick, label in generate(seed).labels:
            assert label in {"shift", "error"}


def test_the_commit_position_rule_meets_the_pre_registered_precision():
    """The falsifier: precision at or below 0.75 means the rule does not separate them."""
    results = run()
    assert results["digest"]["precision"] >= 0.95
    assert results["digest"]["recall"] >= 0.90


def test_the_epoch_rule_is_exact():
    results = run()
    assert results["epoch"]["precision"] == 1.0
    assert results["epoch"]["recall"] == 1.0


def test_the_window_rule_is_worse_than_the_falsifier():
    """If a nearby shift were enough, the commit position would be doing no work."""
    results = run()
    assert results["window"]["precision"] < 0.75


def test_the_digest_has_collisions_and_the_epoch_does_not():
    """A frame that returns to an earlier value is invisible to a digest.

    This pins the known limitation. If digest recall ever reaches 1.0 the collision has
    stopped occurring and this test should be revisited rather than silently passing.
    """
    results = run()
    assert results["digest"]["recall"] < 1.0
    assert results["digest"]["fn"] > 0
    assert results["epoch"]["fn"] == 0


def test_no_rule_ever_calls_an_error_a_shift_without_paying_for_it():
    """Precision is the metric that matters: a misattributed error hides a real one."""
    results = run()
    assert results["digest"]["fp"] == 0
    assert results["epoch"]["fp"] == 0


def test_scoring_is_symmetric_on_a_perfect_detection():
    trace = generate(3)
    truth = dict(trace.labels)
    result = score(detect_epoch(trace), truth)
    assert result["precision"] == 1.0
    assert result["recall"] == 1.0
    assert result["accuracy"] == 1.0


def test_the_two_rules_disagree_on_the_discriminating_case():
    """A shift followed by a commit must split the two rules, or the comparison is empty."""
    disagreeing = 0
    for seed in SEEDS:
        trace = generate(seed)
        paper, window = detect_paper(trace), detect_window(trace)
        disagreeing += sum(1 for t in paper if paper[t] != window.get(t))
    assert disagreeing > 0
