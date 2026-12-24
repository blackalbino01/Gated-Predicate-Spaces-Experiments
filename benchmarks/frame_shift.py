"""Frame-shift detector: can a breach be attributed to the frame rather than to the act?

PRE-REGISTRATION. Written before the run, and not edited afterwards.

Theorem 1 is conditional: five conditions hold of p, and the frame is stable between the
commit of p and the next audit, implies the standing state is still in M. The contrapositive
is what a reader wants in practice. When a breach appears, was it an act that should have been
refused, or a region that moved under a state no act touched?

The paper's rule: a breach is attributable to the frame iff the frame changed between the
commit that produced the standing state and the breach. Otherwise it is an erroneous admission.

Testing that rule against itself proves nothing, so the experiment compares two rules on the
same traces, against labels the generator planted and neither rule can see.

  paper rule   attribute to the frame iff digest(frame at last commit) != digest(frame at breach)
  window rule  attribute to the frame iff any frame change occurred in the last 5 ticks

The discriminating case is a shift followed by a commit. The act was admissible under the frame
the gate saw at commit time, but the frame had already moved, so the act was inadmissible and
the breach is the gate's. The paper rule calls it an error; the window rule calls it a shift,
because a shift is nearby.

Falsifier, written before the run. If the paper rule's precision on the shift class is at or
below 0.75, the commit position does not separate the two in practice and the attribution in
the paper's measurement section is decorative. If it is no better than the window rule, the commit position is doing
no work and the simpler rule should be preferred.
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

from gps.stability import FrameDigest, digest  # noqa: E402

TICKS = 120
SEEDS = tuple(range(1, 21))
WINDOW = 5


@dataclass(frozen=True)
class Tick:
    """What an observer can see: no planted labels."""

    t: int
    frame: FrameDigest
    epoch: int
    committed: bool
    x: float
    breach: bool


@dataclass(frozen=True)
class Trace:
    ticks: tuple[Tick, ...]
    labels: tuple[tuple[int, str], ...]


def generate(seed: int, ticks: int = TICKS) -> Trace:
    """Build a trace from planted events, each with one unambiguous cause.

    Four event kinds, placed at least three ticks apart so no two can be confused:

      shift_breach        the capacity drops below the standing state, no act. Labelled shift.
      error_breach        an act is committed that exceeds the capacity, no frame change.
                          Labelled error.
      benign_shift        the capacity moves and the state stays inside. No breach, no label.
      shift_then_commit   the capacity moves at t, and an act is committed at t+1 that exceeds
                          the new capacity. Labelled error: the act was inadmissible when it
                          was taken, even though a shift happened one tick earlier.

    A breach is an event, not a state, so the system recovers after one and the next event
    starts from a clean frame. The frame recorded on a tick is the one the breach was judged
    against, before recovery.
    """
    rng = random.Random(seed)
    capacity, x = 100.0, 0.0
    epoch = 0
    seen: list[Tick] = []
    labels: list[tuple[int, str]] = []

    planned: dict[int, str] = {}
    t = 3
    while t < ticks - 2:
        roll = rng.random()
        if roll < 0.30:
            planned[t] = "shift_breach"
        elif roll < 0.55:
            planned[t] = "error_breach"
        elif roll < 0.75:
            planned[t] = "benign_shift"
        else:
            planned[t] = "shift_then_commit"
        t += rng.randint(3, 6)

    commit_after_shift = False
    for tick in range(ticks):
        event = planned.get(tick)
        committed = shifted = False

        if event == "shift_breach":
            capacity = x - 5.0
            shifted = True
        elif event == "benign_shift":
            capacity = x + 40.0
            shifted = True
        elif event == "shift_then_commit":
            capacity = x + 10.0
            shifted = True
            commit_after_shift = True
        elif event == "error_breach":
            x += 60.0
            committed = True
        elif commit_after_shift:
            x += 60.0
            committed = True
            commit_after_shift = False
        else:
            # drift never breaches on its own: every breach in this trace is planted,
            # so a label is never an accident of the generator's arithmetic
            x = min(x + 5.0, capacity)

        breach = x > capacity
        frame = digest({"capacity": capacity})
        if breach:
            labels.append((tick, "error" if committed else "shift"))
            x, capacity = 0.0, 100.0
        if seen and seen[-1].frame != frame:
            epoch += 1

        seen.append(
            Tick(t=tick, frame=frame, epoch=epoch, committed=committed, x=x, breach=breach)
        )

    return Trace(ticks=tuple(seen), labels=tuple(labels))


def detect_paper(trace: Trace) -> dict[int, str]:
    """Attribute by whether the frame moved between the last commit and the breach."""
    out: dict[int, str] = {}
    last_commit: Tick | None = None
    for tick in trace.ticks:
        if tick.committed:
            last_commit = tick
        if not tick.breach:
            continue
        reference = last_commit.frame if last_commit is not None else trace.ticks[0].frame
        out[tick.t] = "shift" if reference != tick.frame else "error"
    return out


def detect_epoch(trace: Trace) -> dict[int, str]:
    """Attribute by whether the frame changed, counted rather than compared.

    A digest answers "is the frame now what it was". The question is "did the frame move",
    and those differ when a parameter returns to an earlier value. An epoch answers the
    second question, at the cost of one integer.
    """
    out: dict[int, str] = {}
    last_commit: Tick | None = None
    for tick in trace.ticks:
        if tick.committed:
            last_commit = tick
        if not tick.breach:
            continue
        reference = last_commit.epoch if last_commit is not None else 0
        out[tick.t] = "shift" if reference != tick.epoch else "error"
    return out


def detect_window(trace: Trace, window: int = WINDOW) -> dict[int, str]:
    """Attribute by whether any frame change happened recently."""
    changes: list[int] = []
    previous: FrameDigest | None = None
    for tick in trace.ticks:
        if previous is not None and tick.frame != previous:
            changes.append(tick.t)
        previous = tick.frame

    out: dict[int, str] = {}
    for tick in trace.ticks:
        if not tick.breach:
            continue
        near = any(tick.t - window <= c <= tick.t for c in changes)
        out[tick.t] = "shift" if near else "error"
    return out


def score(detected: dict[int, str], truth: dict[int, str]) -> dict[str, float]:
    tp = sum(1 for t, label in truth.items() if label == "shift" and detected.get(t) == "shift")
    fp = sum(1 for t, label in truth.items() if label == "error" and detected.get(t) == "shift")
    fn = sum(1 for t, label in truth.items() if label == "shift" and detected.get(t) != "shift")
    tn = sum(1 for t, label in truth.items() if label == "error" and detected.get(t) != "shift")
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    accuracy = (tp + tn) / max(1, len(truth))
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": precision, "recall": recall, "accuracy": accuracy,
    }


def run(seeds: tuple[int, ...] = SEEDS) -> dict[str, dict[str, float]]:
    rules = {"digest": detect_paper, "epoch": detect_epoch, "window": detect_window}
    totals = {name: {"tp": 0, "fp": 0, "fn": 0, "tn": 0} for name in rules}
    for seed in seeds:
        trace = generate(seed)
        truth = dict(trace.labels)
        for name, rule in rules.items():
            for key, value in score(rule(trace), truth).items():
                if key in totals[name]:
                    totals[name][key] += int(value)
    return {name: _finish(t) for name, t in totals.items()}


def _finish(totals: dict[str, int]) -> dict[str, float]:
    tp, fp, fn, tn = totals["tp"], totals["fp"], totals["fn"], totals["tn"]
    return {
        **totals,
        "precision": tp / (tp + fp) if tp + fp else 1.0,
        "recall": tp / (tp + fn) if tp + fn else 1.0,
        "accuracy": (tp + tn) / max(1, tp + fp + fn + tn),
    }


class _DigestClock:
    """The old fingerprint: return the digest itself, so the loop compares digests.

    ``SchemaLoop`` compares the value its clock returns at the commit with the value it
    returns at the audit. Returning a digest therefore reproduces the previous behaviour
    exactly, with the loop unchanged, which is what makes the two counts comparable.
    """

    def observe(self, parameters) -> FrameDigest:
        return digest(parameters)


def adapters(ticks: int = 120, seeds: tuple[int, ...] = (1, 2, 3, 4, 5)) -> dict[str, list[int]]:
    """The instrument on the framework's own domains, under both fingerprints."""
    from gps.adapters import base as base_module
    from gps.adapters.base import SchemaLoop
    from gps.adapters.scheduler import SchedulerAdapter
    from gps.adapters.tool_agent import ToolAgentAdapter

    real = base_module.FrameClock
    out: dict[str, list[int]] = {}
    try:
        for name, make in (("scheduler", SchedulerAdapter), ("tool_agent", ToolAgentAdapter)):
            for label, clock in (("epoch", real), ("digest", _DigestClock)):
                base_module.FrameClock = clock
                out[f"{name}.{label}"] = [
                    SchemaLoop(make(seed)).run(ticks=ticks).frame_moves for seed in seeds
                ]
    finally:
        base_module.FrameClock = real
    return out


def report() -> str:
    results = run()
    lines = [
        f"Frame-shift attribution: {len(SEEDS)} seeds x {TICKS} ticks",
        "",
        f"  {'rule':<10}{'tp':>5}{'fp':>5}{'fn':>5}{'tn':>5}"
        f"{'precision':>11}{'recall':>9}{'accuracy':>10}",
        "  " + "-" * 54,
    ]
    for name in ("digest", "epoch", "window"):
        s = results[name]
        lines.append(
            f"  {name:<10}{s['tp']:>5.0f}{s['fp']:>5.0f}{s['fn']:>5.0f}{s['tn']:>5.0f}"
            f"{s['precision']:>11.2f}{s['recall']:>9.2f}{s['accuracy']:>10.2f}"
        )
    digest, epoch, window = results["digest"], results["epoch"], results["window"]
    lines += [
        "",
        f"  shifts attributed correctly: digest {digest['tp']:.0f} of "
        f"{digest['tp'] + digest['fn']:.0f}, epoch {epoch['tp']:.0f} of "
        f"{epoch['tp'] + epoch['fn']:.0f}",
        f"  errors attributed correctly: digest {digest['tn']:.0f} of "
        f"{digest['tn'] + digest['fp']:.0f}, epoch {epoch['tn']:.0f} of "
        f"{epoch['tn'] + epoch['fp']:.0f}",
        f"  window rule misattributes {window['fp']:.0f} errors as shifts",
        f"  digest collisions (frame returned to a value it held at the last commit): "
        f"{digest['fn']:.0f}",
        f"  digest total: {digest['tp'] + digest['tn']:.0f} of "
        f"{digest['tp'] + digest['fn'] + digest['tn'] + digest['fp']:.0f} correctly attributed",
    ]
    moves = adapters()
    sched_e, sched_d = sum(moves["scheduler.epoch"]), sum(moves["scheduler.digest"])
    agent_e = moves["tool_agent.epoch"]
    lines += [
        "",
        "  On the framework's own adapters, five seeds at 120 ticks:",
        f"    scheduler   epoch {sched_e} moves, digest {sched_d} moves "
        f"(missed {sched_e - sched_d})",
        f"    tool_agent  epoch {sum(agent_e)} moves, digest {sum(moves['tool_agent.digest'])} moves",
        f"    agent per seed: {min(agent_e)} to {max(agent_e)}",
    ]
    return "\n".join(lines)


def main() -> int:
    print(report())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
