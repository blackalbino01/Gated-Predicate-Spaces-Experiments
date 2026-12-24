"""Fast and slow are verdicts, not measurements.

A clock reports how old evidence is. It cannot report that the evidence is too old, because
"too old" needs a tolerance to compare against, and the tolerance belongs to the commitment,
not to the clock. Two consequences are measured here.

1. Two commitments holding the same age to different tolerances reach different verdicts.
   Every measurement is identical between them; only the tolerance moves.

2. The same elapsed span is refused as one act and admitted as two. The clock sees the same
   total; the decomposition into acts decides the verdict.

If speed were a property of the clock, neither could happen: identical durations cannot
produce different verdicts.

Usage::

    python3 benchmarks/time_attribution.py
"""

from __future__ import annotations

from gps.gate import DeductiveRoutingGate, GateConfig, GateSnapshot
from gps.scenario import build_invariant_layer

LEGAL = (520.0, 52.0, 30.0)

# Ages that a 2-tick commitment calls stale and an 8-tick commitment calls fresh.
TIGHT, LOOSE = 2.0, 8.0
AGES = (3.0, 4.5, 6.0, 7.5)
# Spans refused as one act and admitted as two, with the total elapsed span unchanged.
TOLERANCE = 4.0
SPANS = (5.0, 6.0, 7.0)


def _snapshot(age: float) -> GateSnapshot:
    return GateSnapshot(
        vector=LEGAL,
        v_env=2.0,
        v_sys=9.0,
        epsilon=1.0,
        age=age,
        coupled=True,
        probe_permitted=True,
        burned=0.0,
        rolling_burn=0.0,
    )


def _verdict(tolerance: float, age: float) -> tuple[bool, tuple[str, ...]]:
    """The verdict, and which conditions blocked it."""
    gate = DeductiveRoutingGate(build_invariant_layer(), GateConfig(tau_stale=tolerance))
    result = gate.evaluate(_snapshot(age))
    return result.sat, tuple(sorted(result.failed))


def measure() -> dict[str, object]:
    """Run both forms and return what was measured."""
    judged = [(age, _verdict(TIGHT, age), _verdict(LOOSE, age)) for age in AGES]

    one_act = {span: _verdict(TOLERANCE, span) for span in SPANS}
    two_acts = {span: [_verdict(TOLERANCE, span / 2), _verdict(TOLERANCE, 0.0)] for span in SPANS}

    return {
        "ages": AGES,
        "judged": judged,
        "flips": sum(1 for _, tight, loose in judged if tight[0] != loose[0]),
        "cases": len(judged),
        "one_act": one_act,
        "two_acts": two_acts,
        "spans": SPANS,
        "long_refused": sum(1 for sat, _ in one_act.values() if not sat),
        "short_admitted": sum(
            1 for verdicts in two_acts.values() for sat, _ in verdicts if sat
        ),
    }


def _word(verdict: tuple[bool, tuple[str, ...]]) -> str:
    sat, failed = verdict
    return "SAT" if sat else f"UNSAT({', '.join(failed)})"


def main() -> int:
    m = measure()
    print("time is a verdict, not a measurement")
    print()
    print(f"what the clock sees, both commitments: {', '.join(f'{a:g}' for a in m['ages'])}")
    print(f"{m['flips']} of {m['cases']} ages judged differently by a {TIGHT:g} and an {LOOSE:g} tolerance")
    for age, tight, loose in m["judged"]:
        print(f"  age {age:>4g}: tight {_word(tight):<5} loose {_word(loose):<5}")
    print()
    print(f"one span, two decompositions, tolerance {TOLERANCE:g}")
    for span in m["spans"]:
        one = m["one_act"][span]
        two = m["two_acts"][span]
        print(
            f"  span {span:g}: one act {_word(one):<5} "
            f"two acts {', '.join(_word(v) for v in two)}"
        )
    print()
    print(f"{m['long_refused']} long acts refused, {m['short_admitted']} short acts admitted, same span")
    print()
    print("the clock is identical in every comparison above; only the commitment moved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
