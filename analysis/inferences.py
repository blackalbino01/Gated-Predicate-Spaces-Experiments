"""What each pre-registered prediction turned out to be.

The registrations themselves live in the docstrings of the tests that enforce them. This
module is the single record of their outcome, and it exists for two reasons: a prediction
cannot be dropped by deleting a docstring, and a falsification cannot be reworded into a
confirmation.

`tests/test_inferences.py` enforces the ledger: every module carrying a PREREGISTRATION block
must be covered, every named test must exist in that module, and anything that is not
CONFIRMED must carry the reason.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass


class Outcome(enum.Enum):
    CONFIRMED = "confirmed"
    FALSIFIED = "falsified"
    NOT_TESTED = "not tested"
    EXCLUDED = "excluded"


MODULES = {
    "git": "tests/test_git_conformance.py",
    "sqlite": "tests/test_sqlite_conformance.py",
    "make": "tests/test_make_conformance.py",
    "permissions": "tests/test_permissions_conformance.py",
    "z3": "tests/test_z3_budget.py",
    "capacity": "tests/test_capacity_observation.py",
}


@dataclass(frozen=True)
class Prediction:
    id: str
    statement: str
    outcome: Outcome
    evidence: str
    test: str = ""

    @property
    def module(self) -> str:
        return MODULES[self.id.split(".")[0]]


INFERENCES: tuple[Prediction, ...] = (
    Prediction(
        "git.1",
        "A merge conflicts iff both sides modify the same region; 100% agreement with git.",
        Outcome.FALSIFIED,
        "Adjacent edits (lines 2 and 3) conflict in git and merge clean in the model: 3 of 4 "
        "cases agree, the fourth is a miss. git is not line-isolated; the model was too coarse.",
        "test_the_naive_model_would_have_missed_adjacent_edits",
    ),
    Prediction(
        "git.2",
        "`git merge --abort` restores the pre-merge tree hash exactly, not approximately.",
        Outcome.CONFIRMED,
        "HEAD and write-tree byte-identical after abort; no MERGE_HEAD, nothing staged.",
        "test_abort_restores_the_tree_exactly",
    ),
    Prediction(
        "git.3",
        "C4 is vacuous in git: no probe budget exists, so CausalInversion never fires.",
        Outcome.NOT_TESTED,
        "git has no budget to measure. C4 is structurally absent here, not measured vacuous, "
        "and recording it as a pass would overstate the coverage.",
    ),
    Prediction(
        "git.4",
        "C2 is vacuous in git: a merge is instantaneous with respect to the repository state.",
        Outcome.NOT_TESTED,
        "No rate exists to compare, so C2 cannot bind and cannot be exercised. Same standing "
        "as git.3.",
    ),
    Prediction(
        "sqlite.1",
        "On a fresh snapshot the gate's verdict equals sqlite's outcome on 100% of cases.",
        Outcome.CONFIRMED,
        "90/90 over 3 table states x 6 quantities x 5 keys.",
        "test_gate_matches_sqlite_exhaustively",
    ),
    Prediction(
        "sqlite.2",
        "C4 is vacuous: a single INSERT has constant cost, so no proposal is unaffordable.",
        Outcome.CONFIRMED,
        "CausalInversion never fires across 200 ticks.",
        "test_c4_is_vacuous_here",
    ),
    Prediction(
        "sqlite.3",
        "C1 is load-bearing: without freshness tracking the gate admits writes sqlite rejects.",
        Outcome.CONFIRMED,
        "10 false positives without tracking, 0 with it, 10 TemporalDelay; the ablation "
        "changes one variable and nothing else.",
        "test_stale_snapshot_produces_false_positives",
    ),
    Prediction(
        "sqlite.4",
        "C5 holds trivially: a failed INSERT leaves no row behind.",
        Outcome.CONFIRMED,
        "Engine atomicity; no residue after a refusal.",
        "test_gate_matches_sqlite_exhaustively",
    ),
    Prediction(
        "make.1",
        "`make -q` exits 0 exactly when the gate's freshness predicate is satisfiable, over "
        "three mtime orderings.",
        Outcome.CONFIRMED,
        "All three orderings agree; equal mtimes count as current on both sides, which fixes "
        "tau = 0 as the boundary rather than leaving it ambiguous.",
        "test_make_and_gate_agree_on_every_mtime_ordering",
    ),
    Prediction(
        "make.2",
        "`make -n` names exactly the targets the gate marks stale.",
        Outcome.CONFIRMED,
        "A recipe is printed exactly when the gate marks the artifact stale.",
        "test_dry_run_names_exactly_the_stale_target",
    ),
    Prediction(
        "make.3",
        "On a cycle make drops the edge and warns; the gate refuses, so the gate is stricter.",
        Outcome.CONFIRMED,
        "Predicted divergence, not a discovered one: make warns and continues, the gate "
        "refuses an unsatisfiable rank assignment.",
        "test_a_cycle_is_dropped_by_make_and_refused_by_the_gate",
    ),
    Prediction(
        "make.4",
        "A phony target has no artifact to be stale; the gate must not read that as C3.",
        Outcome.CONFIRMED,
        "The gate expresses 'no artifact, nothing to be stale' without a violation.",
        "test_a_phony_target_has_no_artifact_to_be_stale",
    ),
    Prediction(
        "permissions.1",
        "Writing raises PermissionError exactly when the mode lacks the owner write bit.",
        Outcome.CONFIRMED,
        "Modes 0o644, 0o600, 0o444, 0o244, 0o400: the kernel and the gate agree on all five.",
        "test_write_agrees_on_every_mode",
    ),
    Prediction(
        "permissions.2",
        "Reading raises PermissionError exactly when the mode lacks the owner read bit.",
        Outcome.CONFIRMED,
        "Same five modes, read side.",
        "test_read_agrees_on_every_mode",
    ),
    Prediction(
        "permissions.3",
        "As root, prediction 1 fails for every mode; the test must skip visibly, not pass.",
        Outcome.EXCLUDED,
        "This suite runs unprivileged, so the root branch is not reachable here. The skip is "
        "reported as a skip and never as a pass, which is the part of the prediction the "
        "environment can still check.",
        "test_root_is_reported_not_silently_passed",
    ),
    Prediction(
        "permissions.4",
        "The verdict depends only on the mode, not on the file's content or size.",
        Outcome.CONFIRMED,
        "Varying content and size at a fixed mode does not move the verdict.",
        "test_the_verdict_does_not_depend_on_content_or_size",
    ),
    Prediction(
        "z3.1",
        "Below a threshold z3 returns unknown on a fixed hard instance; above it, sat or "
        "unsat; both reproducible across runs.",
        Outcome.CONFIRMED,
        "pigeonhole(7): 6,005 units under a 5,000 budget gives unknown, 21,005 under 20,000 "
        "gives unknown, 45,133 under 100,000 gives unsat. Verdicts and costs repeat exactly.",
        "test_a_budget_below_the_threshold_yields_unknown",
    ),
    Prediction(
        "z3.2",
        "The gate must treat unknown as a refusal, and refuse an unaffordable decided probe "
        "on C4.",
        Outcome.CONFIRMED,
        "unknown is refused on C3; a decided probe over budget is refused on C4. A gate that "
        "maps unknown to allow has no C4 at all.",
        "test_the_gate_refuses_an_unknown",
    ),
    Prediction(
        "z3.3",
        "Probe cost is not a function of input size, so C4 cannot be checked before the probe.",
        Outcome.CONFIRMED,
        "easy(200) and easy(1000) are decided under budgets that the 49-variable "
        "pigeonhole(7) exhausts. A size-based estimate mispredicts, so C4 has to be a limit "
        "imposed during the probe.",
        "test_cost_is_not_a_function_of_input_size",
    ),
    Prediction(
        "capacity.1",
        "used + free == total is false on a real filesystem, and the deficit equals the "
        "reservation exactly.",
        Outcome.CONFIRMED,
        "Fails in 5 of 5 samples, deficit 16,777,216 bytes = 4,096 blocks at 4,096 bytes.",
        "test_the_naive_identity_is_refuted_by_exactly_the_reservation",
    ),
    Prediction(
        "capacity.2",
        "used + free + reserved == total holds exactly, with no tolerance.",
        Outcome.CONFIRMED,
        "5 of 5 samples, no tolerance.",
        "test_the_corrected_capacity_identity_holds_on_the_real_filesystem",
    ),
    Prediction(
        "capacity.3",
        "bavail < bfree whenever the reservation is non-zero, so a law stated against total "
        "overstates what the actor may spend.",
        Outcome.CONFIRMED,
        "Holds wherever the reservation is non-zero; a capacity law against total is false "
        "about free.",
        "test_the_corrected_capacity_identity_holds_on_the_real_filesystem",
    ),
    Prediction(
        "capacity.4",
        "used <= total and avail >= 0 hold in every sample, including the naive ones.",
        Outcome.CONFIRMED,
        "Holds everywhere, including the samples where the identity fails.",
        "test_the_corrected_capacity_identity_holds_on_the_real_filesystem",
    ),
)


def by_outcome(outcome: Outcome) -> tuple[Prediction, ...]:
    return tuple(p for p in INFERENCES if p.outcome is outcome)


def summary() -> dict[str, int]:
    return {o.name.lower(): len(by_outcome(o)) for o in Outcome}


if __name__ == "__main__":
    for p in INFERENCES:
        print(f"{p.id:<14} {p.outcome.value:<11} {p.test or '-'}")
    print()
    for name, count in summary().items():
        print(f"{name:<12} {count}")
