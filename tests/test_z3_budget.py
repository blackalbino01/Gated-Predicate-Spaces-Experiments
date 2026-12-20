"""z3's resource limit as a C4 oracle.

    PREREGISTRATION (written before the oracle existed; unchanged since)

    `C4` is the condition the errno enumeration found almost nowhere: 1 of 133 constants. z3
    exposes a resource limit, after which it stops and returns `unknown`. That is the closest
    thing available to a real `C4` witness, and it is *installed by the caller*, which is the
    paper's claim — no system supplies `C4`, so it has to be chosen.

    PREDICTIONS

    1. Below a threshold, z3 returns `unknown` on a fixed hard instance; above it, `sat` or
       `unsat`. For a fixed instance and a fixed `rlimit`, the result is reproducible.
    2. The gate must treat `unknown` as a refusal. Admissibility has not been established, and
       `unknown` is not `sat`. A gate that maps `unknown` to "allow" has no `C4` at all.
    3. Probe cost is not a function of input size. A 200-variable easy instance is decided
       under a budget that a much smaller hard instance exhausts. So a cost estimate computed
       from input size will mispredict, and `C4` cannot be checked before the probe — it has to
       be a limit imposed during it.

    FALSIFIER

    P3 fails if a size-based estimate orders every instance correctly. P2 fails if the
    implementation treats `unknown` as admissible.

    RESULT

    All three predictions confirmed. `tests/test_z3_budget.py`.

    - P1: `pigeonhole(7)` costs 6,005 units under a 5,000 budget (unknown), 21,005 under
      20,000 (unknown), and 45,133 under 100,000 (unsat). Verdicts and costs are identical
      across runs and across histories.
    - P2: the gate refuses `unknown` on `C3` — admissibility was not established — and
      separately refuses a *decided* probe on `C4` when its cost exceeds the budget.
    - P3: confirmed, and it is the important one. `easy(200)` and `easy(1000)` are decided
      under budgets that `pigeonhole(7)` — 49 variables — exhausts. Cost is not a function of
      input size, so `C4` cannot be checked before the probe. It has to be a limit imposed
      during it.

    A MEASUREMENT TRAP, RECORDED

    z3's `rlimit count` statistic is cumulative across every solve in the process, not per
    solve. Reading it directly overstates a probe by the sum of everything that ran before it,
    including the gate's own solvers. The first version of the oracle did exactly that and
    reported 72,143 as the cost of one solve; that number is 6,005 + 21,005 + 45,133, the sum
    of three.

    The oracle now measures a delta, and the baseline is taken from the live counter rather
    than from zero, because the gate itself may already have run a solver. This is not a
    falsification of P1 — the cost is reproducible once measured correctly — but it is the
    kind of error that would have put a wrong number in the paper with a straight face.
    """

from __future__ import annotations

import pytest
import z3

from oracles.z3_budget import easy, gate_on, measure, pigeonhole, probe

#: The absolute costs below are a property of the solver build, not of the framework. The
#: relations hold on any build; the numbers are recorded for one, and checked only against it.
PINNED_SOLVER = "4.16.0"
RECORDED_EXHAUSTED_COST = 6_005
RECORDED_TIGHT_COST = 21_005
RECORDED_DECIDED_COST = 45_133


def _decided_cost() -> int:
    """The cost of deciding the fixed instance, measured on the solver at hand."""
    return measure(pigeonhole(7), 100_000)[1]


def test_a_budget_below_the_threshold_yields_unknown():
    """P1: the limit bites, and the answer is unknown rather than a wrong answer."""
    verdict, spent = measure(pigeonhole(7), 5_000)
    assert verdict == "unknown"
    assert spent > 5_000, "an exhausted probe overshoots the budget and says so"


def test_a_budget_above_the_threshold_decides():
    """P1: with room, the same instance is decided."""
    verdict, spent = measure(pigeonhole(7), 100_000)
    assert verdict == "unsat"
    assert spent == _decided_cost()


def test_the_probe_is_reproducible():
    """P1: same instance, same budget, same verdict and same cost."""
    first = measure(pigeonhole(7), 20_000)
    assert first == measure(pigeonhole(7), 20_000)
    assert first[0] == "unknown", "and it is unknown at that budget, not merely repeatable"


def test_the_cost_statistic_is_cumulative_not_per_solve():
    """A trap worth pinning: `rlimit count` sums every solve in the process.

    Reading it directly overstates a probe by everything that ran before it. This is why
    `measure` subtracts the previous reading.
    """
    _, first = probe(pigeonhole(7), 100_000)
    _, second = probe(pigeonhole(7), 100_000)
    assert second > first, "the statistic accumulates"
    assert second - first == _decided_cost(), "and the difference is the cost of one probe"


def test_the_gate_refuses_an_unknown():
    """P2: unknown is not sat. A gate that admits it has no C4 at all."""
    admissible, failed = gate_on("unknown", 6_005, eps_cap=10_000)
    assert admissible is False
    assert "C3" in failed


def test_the_gate_refuses_a_decidable_probe_it_cannot_afford():
    """C4 in isolation: the act is decidable, and still refused for cost."""
    cost = _decided_cost()
    admissible, failed = gate_on("unsat", cost, eps_cap=cost - 1_000)
    assert admissible is False
    assert failed == ("C4",)

    admissible, failed = gate_on("unsat", cost, eps_cap=cost + 1_000)
    assert admissible is True
    assert failed == ()


def test_the_measurement_does_not_depend_on_history():
    """The trap the oracle fell into, pinned: interleaved work must not move a measurement.

    With a global baseline, a probe measured after two direct probes and a gate evaluation
    reported three times its cost. The baseline is now taken inside `measure`, so the same
    probe measures the same wherever it appears in a history.
    """
    clean = measure(pigeonhole(7), 100_000)[1]
    probe(pigeonhole(7), 100_000)
    probe(pigeonhole(7), 100_000)
    gate_on("unsat", 1, eps_cap=10)
    assert measure(pigeonhole(7), 100_000)[1] == clean


def test_the_recorded_costs_belong_to_the_pinned_solver():
    """Absolute figures are a property of the build. Another build gets a skip, not a failure.

    Everything else in this file asserts relations, which hold on any z3. Only this test
    pins a number, and it says so rather than letting a reader on z3 5.x conclude that the
    budget result is broken.
    """
    if z3.get_version_string() != PINNED_SOLVER:
        pytest.skip(f"costs recorded on z3 {PINNED_SOLVER}; this build is "
                    f"{z3.get_version_string()}")
    assert measure(pigeonhole(7), 100_000) == ("unsat", RECORDED_DECIDED_COST)
    assert measure(pigeonhole(7), 20_000)[1] == RECORDED_TIGHT_COST
    assert measure(pigeonhole(7), 5_000)[1] == RECORDED_EXHAUSTED_COST


def test_cost_is_not_a_function_of_input_size():
    """P3: 49 variables are unaffordable where 200 and 1000 are decided."""
    assert measure(pigeonhole(7), 5_000)[0] == "unknown", "49 variables, budget gone"
    assert measure(easy(200), 5_000)[0] == "sat", "200 variables, decided"
    assert measure(easy(1000), 20_000)[0] == "sat", "1000 variables, decided"
