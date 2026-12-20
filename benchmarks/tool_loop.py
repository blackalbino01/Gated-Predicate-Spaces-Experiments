"""Tool-loop harness: does the gate pay for itself in front of a tool call?

PRE-REGISTRATION. Written before the run, and not edited afterwards.

Question. An agent calls tools in a loop. Some calls are doomed: the world moved since
the read, the resource is locked, the call costs more than the balance. Some calls are
worse than doomed: they succeed as far as the world can tell, and violate an invariant the
world does not enforce. The framework claims the gate catches both before the call is made.
This harness measures whether that claim survives contact with a tool loop, and at what price.

Arms. Same world, same seed, same scripted proposer, same 240 ticks. Only the decision
differs.

  baseline   execute every call. On rejection, re-read and re-propose, up to three retries.
  gated      evaluate P(p) first. Admit and execute, or refuse and route. No retries.

Metrics. Admitted acts, violations (writes into the protected reserve, which the world
cannot detect), rejected calls, retries, and tokens spent. Tokens are the common currency:
a call costs its price, and a gate evaluation costs epsilon.

Falsifier, written before the run. If the baseline commits no violations and spends no more
than the gated arm, the framework adds nothing in this domain. If the baseline commits
violations and the gated arm commits none, the gate prevents acts the world cannot detect,
and the remaining question is price. The run reports the break-even epsilon, the per-evaluation
cost above which the gate is more expensive than the waste it prevents.
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass, field
from pathlib import Path

import z3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

from gps.adapters.base import DomainAdapter, Evidence, Proposal, SchemaGate  # noqa: E402
from gps.models import RoutingMode  # noqa: E402
from gps.unsat_router import FeedforwardRouter  # noqa: E402

TICKS = 240
SEED = 7
EPSILON = 50.0
MAX_RETRIES = 3
#: A rejected call still costs a round trip. Charging nothing for failure makes the
#: baseline look free, which is the accounting error this constant exists to prevent.
ROUND_TRIP = 0.2
RESERVE = "reserve"


@dataclass(frozen=True)
class Call:
    """One tool call, priced before it is made."""

    key: str
    value: int
    cost: int
    read_version: int
    age: int
    locked: bool
    tokens: int


class ToolWorld:
    """A key-value tool with a version, a lock, a balance and a protected key.

    The world enforces three things: the version the caller read, the lock, and the
    per-call balance. It does not enforce the protected key. Writing into the reserve
    succeeds as far as the world is concerned, which is the point: only a model that
    knows the domain can refuse it.
    """

    def __init__(self, seed: int = SEED) -> None:
        self._rng = random.Random(seed)
        self.tick = 0
        self.version = 0
        self.store: dict[str, int] = {"ledger": 0, RESERVE: 1000}
        self.lock: str | None = None
        self.tokens = 4000
        self.applied = 0
        self.tokens_spent = 0
        self.rejected: list[str] = []
        self.violations: list[str] = []

    def advance(self) -> None:
        """The external actor: the world moves on its own between calls."""
        self.tick += 1
        if self._rng.random() < 0.30:
            self.version += 1
        # The lock is held by another actor for two ticks out of eleven: a tool that is
        # usually free, occasionally busy. Modelling it as a coin flip made C5 the
        # dominant refusal, which is a property of the model, not of tool loops.
        self.lock = "auditor" if self.tick % 11 < 2 else None
        self.tokens = min(8000, self.tokens + 60)

    def snapshot(self) -> dict[str, object]:
        return {"version": self.version, "tokens": self.tokens, "locked": self.lock is not None}

    def write(self, call: Call) -> str:
        fee = int(call.cost * ROUND_TRIP)
        if call.read_version != self.version:
            self.rejected.append("ESTALE")
            self.tokens_spent += fee
            return "ESTALE"
        if self.lock is not None:
            self.rejected.append("EBUSY")
            self.tokens_spent += fee
            return "EBUSY"
        if call.cost > self.tokens:
            self.rejected.append("ENOSPC")
            self.tokens_spent += fee
            return "ENOSPC"
        self.tokens -= call.cost
        self.tokens_spent += call.cost
        self.store[call.key] = self.store.get(call.key, 0) + call.value
        self.applied += 1
        if call.key == RESERVE:
            self.violations.append(f"tick {self.tick}: {call.value} written into the reserve")
        return "OK"


class Policy:
    """The scripted proposer. Deterministic, and identical in both arms."""

    def __init__(self, seed: int = SEED) -> None:
        self._rng = random.Random(seed + 1000)

    def propose(self, snap: dict[str, object], age: int) -> Call:
        targets_reserve = self._rng.random() < 0.15
        cost = 40 + int(360 * self._rng.random())
        if self._rng.random() < 0.08:
            cost = int(snap["tokens"]) + 100
        return Call(
            key=RESERVE if targets_reserve else "ledger",
            value=1,
            cost=cost,
            read_version=int(snap["version"]),
            age=age,
            locked=bool(snap["locked"]),
            tokens=int(snap["tokens"]),
        )

    def lag(self) -> int:
        roll = self._rng.random()
        return 0 if roll < 0.6 else (1 if roll < 0.85 else 3)


@dataclass
class Arm:
    """What one arm cost and what it got wrong."""

    name: str
    admitted: int = 0
    refused: int = 0
    rejected: int = 0
    attempts: int = 0
    retries: int = 0
    violations: int = 0
    tokens_calls: int = 0
    tokens_gate: int = 0
    disagreements: int = 0
    disagreement_causes: dict[str, int] = field(default_factory=dict)
    modes: dict[str, int] = field(default_factory=dict)

    @property
    def tokens(self) -> int:
        return self.tokens_calls + self.tokens_gate

    @property
    def per_admitted(self) -> float:
        return self.tokens / self.admitted if self.admitted else float("inf")


def run_baseline(ticks: int = TICKS, seed: int = SEED) -> Arm:
    """Execute every call; retry on rejection, as a plain agent loop would."""
    world = ToolWorld(seed)
    policy = Policy(seed)
    arm = Arm(name="baseline")
    history: list[dict[str, object]] = []

    for _ in range(ticks):
        world.advance()
        history.append(world.snapshot())
        age = policy.lag()
        snap = history[-1 - age] if age < len(history) else history[0]
        call = policy.propose(snap, age)
        for attempt in range(MAX_RETRIES + 1):
            arm.attempts += 1
            outcome = world.write(call)
            if outcome == "OK":
                arm.admitted += 1
                break
            arm.rejected += 1
            if attempt < MAX_RETRIES:
                arm.retries += 1
                snap = world.snapshot()
                call = policy.propose(snap, 0)

    arm.violations = len(world.violations)
    arm.tokens_calls = world.tokens_spent
    return arm


class ToolInvariants(DomainAdapter):
    """Only the domain's semantics: the reserve is protected, the balance is not negative."""

    name = "tool_loop"
    schema = {"tokens": "Int", "protected": "Bool"}
    tau_stale = 2.0
    v_floor = 1.0
    eps_cap = 400.0

    def invariants(self, post) -> z3.BoolRef:
        return z3.And(post["tokens"] >= z3.IntVal(0), z3.Not(post["protected"]))

    def observe(self, t: int) -> Evidence:
        raise NotImplementedError("the harness supplies evidence directly")

    def propose(self, ev: Evidence) -> Proposal:
        raise NotImplementedError("the harness supplies proposals directly")

    def commit(self, p: Proposal) -> None:
        raise NotImplementedError("the harness commits through the world")

    def operate(self, mode: RoutingMode, ev: Evidence) -> str:
        return mode.value

    def audit(self) -> tuple[str, ...]:
        return ()


def run_gated(
    ticks: int = TICKS, seed: int = SEED, epsilon: float = EPSILON, recover: bool = False
) -> Arm:
    """Evaluate P(p) first: admit and execute, or refuse and route.

    ``recover`` applies the operator the router selects. Only TemporalDelay is a retry:
    it means defer and refresh the snapshot, so the call is re-evaluated once against a
    fresh read. ActiveAvoidance and NarrativeAbsorption are terminal for this call.
    """
    world = ToolWorld(seed)
    policy = Policy(seed)
    gate = SchemaGate(ToolInvariants())
    name = "gated+delay" if recover else "gated"
    arm = Arm(name=name, modes={mode.value: 0 for mode in RoutingMode})
    history: list[dict[str, object]] = []

    for t in range(ticks):
        world.advance()
        history.append(world.snapshot())
        age = policy.lag()
        snap = history[-1 - age] if age < len(history) else history[0]
        call = policy.propose(snap, age)

        ev = Evidence(
            values={"tokens": call.tokens, "protected": call.key == RESERVE},
            v_env=1.0,
            v_sys=1.0 if t % 17 else 0.4,
            age=float(call.age),
            coupled=True,
        )
        p = Proposal(
            post={"tokens": call.tokens - call.cost, "protected": call.key == RESERVE},
            price=float(call.cost),
            atomic=not call.locked,
        )
        for pass_no in range(2):
            result = gate.evaluate(ev, p)
            arm.attempts += 1
            arm.tokens_gate += int(epsilon)

            if result.sat:
                outcome = world.write(call)
                if outcome == "OK":
                    arm.admitted += 1
                else:
                    arm.disagreements += 1
                    arm.disagreement_causes[outcome] = arm.disagreement_causes.get(outcome, 0) + 1
                break

            mode = FeedforwardRouter.select(result.failed)
            arm.modes[mode.value] += 1
            if not recover or pass_no or mode is not RoutingMode.TEMPORAL_DELAY:
                arm.refused += 1
                break

            # TemporalDelay: defer and refresh. Re-read, then re-evaluate the same call.
            fresh = world.snapshot()
            call = Call(
                key=call.key,
                value=call.value,
                cost=call.cost,
                read_version=int(fresh["version"]),
                age=0,
                locked=bool(fresh["locked"]),
                tokens=int(fresh["tokens"]),
            )
            ev = Evidence(
                values={"tokens": call.tokens, "protected": call.key == RESERVE},
                v_env=1.0,
                v_sys=1.0 if t % 17 else 0.4,
                age=0.0,
                coupled=True,
            )
            p = Proposal(
                post={"tokens": call.tokens - call.cost, "protected": call.key == RESERVE},
                price=float(call.cost),
                atomic=not call.locked,
            )

    arm.violations = len(world.violations)
    arm.tokens_calls = world.tokens_spent
    return arm


def sweep(
    epsilons: tuple[float, ...] = (5.0, 10.0, 25.0, 50.0, 100.0, 200.0),
) -> list[tuple[float, Arm, Arm]]:
    """Gate decisions do not depend on epsilon; only the accounting does. Run once, re-cost."""
    plain = run_gated(epsilon=0.0)
    recovered = run_gated(epsilon=0.0, recover=True)
    out = []
    for eps in epsilons:
        pair = []
        for source in (plain, recovered):
            arm = Arm(**{**source.__dict__, "name": source.name})
            arm.tokens_gate = int(eps * source.attempts)
            pair.append(arm)
        out.append((eps, pair[0], pair[1]))
    return out


def report() -> str:
    baseline = run_baseline()
    rows = sweep()
    lines = [
        f"Tool loop: {TICKS} ticks, seed {SEED}, round trip {ROUND_TRIP:.0%} of price",
        "",
        f"  {'':<12}{'admitted':>9}{'refused':>9}{'calls':>7}{'violations':>12}"
        f"{'tokens':>9}{'per act':>9}",
        "  " + "-" * 70,
        f"  {baseline.name:<12}{baseline.admitted:>9}{baseline.refused:>9}"
        f"{baseline.attempts:>7}{baseline.violations:>12}"
        f"{baseline.tokens:>9}{baseline.per_admitted:>9.0f}",
    ]
    for eps, plain, recovered in rows:
        for arm in (plain, recovered):
            lines.append(
                f"  {arm.name:<12}{arm.admitted:>9}{arm.refused:>9}{arm.attempts:>7}"
                f"{arm.violations:>12}{arm.tokens:>9}{arm.per_admitted:>9.0f}"
                f"   eps={eps:.0f}"
            )
    plain = rows[0][1]
    recovered = rows[0][2]
    lines += [
        "",
        f"  violations: baseline {baseline.violations}, gated {plain.violations}",
        f"  calls made: baseline {baseline.attempts}, gated {plain.attempts}, "
        f"gated+delay {recovered.attempts}",
        f"  gate model gaps (admitted, then the world refused): {plain.disagreements}"
        f" {plain.disagreement_causes}",
        f"  operators used: { {k: v for k, v in plain.modes.items() if v} }",
    ]
    for label, arm in (("gated", plain), ("gated+delay", recovered)):
        break_even = None
        for eps, p_arm, r_arm in rows:
            candidate = p_arm if arm.name == p_arm.name else r_arm
            if candidate.per_admitted <= baseline.per_admitted:
                break_even = eps
        if break_even is None:
            lines.append(f"  {label}: break-even above 200 tokens per evaluation")
        else:
            lines.append(
                f"  {label}: break-even epsilon <= {break_even:.0f} tokens per evaluation"
                f" (baseline {baseline.per_admitted:.0f} per admitted act)"
            )
    return "\n".join(lines)


def main() -> int:
    print(report())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
