"""git merge as the oracle: does the model predict what git actually does?

The prediction below was recorded before this file existed. The
model under test is deliberately naive — "conflicts iff both sides touch the same
line" — because a naive model that survives is more informative than a fitted one.
If git conflicts where the model says clean, the model is too coarse and the miss is
reported rather than patched into the prediction.

    PREREGISTRATION (written before the oracle existed; unchanged since)

    Written before running. git's merge semantics are documented independently of this
    framework, and `git merge --abort` is an atomic-probe mechanism that predates it.

    PREDICTIONS

    1. Conflict. A merge conflicts iff the same region is modified on both sides.
       Prediction: 100% agreement over the cases tested, including the non-conflicting
       case where both sides edit different files.
    2. C5 is exact. `git merge --abort` restores the pre-merge tree hash exactly, not
       approximately. Prediction: `HEAD` and `git write-tree` are byte-identical before
       and after an aborted merge.
    3. C4 is vacuous. git does not budget a merge; there is no `ε_max`. Prediction:
       no `CausalInversion` in this domain.
    4. C2 is vacuous. There is no rate at which the repository moves; a merge is
       instantaneous with respect to its own state. Prediction: `C2` never binds.

    WHAT WOULD FALSIFY THE FRAMEWORK'S USE HERE

    A conflict that the model predicts as clean, or an abort that leaves the tree
    changed. Both are checkable by hash.

    ---

    RESULTS (APPENDED AFTER THE RUN — PREDICTIONS ABOVE ARE UNCHANGED)

    Prediction 1: partially falsified.

    | ours / theirs | observed | naive model |
    |---|---|---|
    | same line (1, 1) | conflict | conflict ✓ |
    | 1 and 3 | clean | clean ✓ |
    | ends (0, 4) | clean | clean ✓ |
    | adjacent (2, 3) | conflict | clean ✗ |

    git's merge is not line-isolated: edits within one line of each other are treated as
    one region, because the diff carries context. The naive model was too coarse. The
    corrected model is "conflict iff the edited regions overlap after context expansion",
    and it is recorded here as a correction rather than folded back into the prediction.

    Prediction 2: confirmed. `git merge --abort` restores `HEAD` and `write-tree`
    byte-identically, and leaves no `MERGE_HEAD` or staged residue. C5 is exact in this
    domain.

    Predictions 3 and 4: not tested. git has no probe budget and no rate, so `C4` and
    `C2` are structurally absent rather than measured vacuous. Recording that as a
    structural observation, not a result.
    """

from __future__ import annotations

import os
import subprocess

import pytest

ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_AUTHOR_DATE": "2020-01-01T00:00:00+0000",
    "GIT_COMMITTER_DATE": "2020-01-01T00:00:00+0000",
    "GIT_CONFIG_NOSYSTEM": "1",
}

BASE = "a\nb\nc\nd\ne\n"


def git(repo, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, env=ENV, check=False
    )


def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert git(r, "init", "-q", "-b", "main").returncode == 0
    (r / "f.txt").write_text(BASE, encoding="utf-8")
    git(r, "add", "f.txt")
    git(r, "commit", "-qm", "base")
    return r


def edit(r, line: int, text: str) -> None:
    lines = (r / "f.txt").read_text(encoding="utf-8").splitlines()
    lines[line] = text
    (r / "f.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def commit_on(r, branch: str, line: int, text: str) -> None:
    git(r, "checkout", "-q", branch)
    edit(r, line, text)
    git(r, "commit", "-qam", f"{branch}-{line}")


def conflicts(r, other: str = "other") -> bool:
    return git(r, "merge", other).returncode != 0


def prepare(tmp_path, ours_line: int, theirs_line: int):
    r = repo(tmp_path)
    git(r, "checkout", "-q", "-b", "other")
    edit(r, theirs_line, f"theirs{theirs_line}")
    git(r, "commit", "-qam", "theirs")
    git(r, "checkout", "-q", "main")
    edit(r, ours_line, f"ours{ours_line}")
    git(r, "commit", "-qam", "ours")
    return r


# ---------------------------------------------------------------- prediction 1
@pytest.mark.parametrize(
    "ours_line,theirs_line,expected",
    [
        (1, 1, True),   # same line
        (2, 2, True),   # same line, elsewhere
        (1, 3, False),  # one line apart in a five-line file
        (0, 4, False),  # the ends
        (2, 3, True),   # adjacent: the naive line-isolated model missed this
    ],
)
def test_conflict_model(tmp_path, ours_line, theirs_line, expected):
    """The corrected model: regions overlap after context expansion, not lines."""
    r = prepare(tmp_path, ours_line, theirs_line)
    assert conflicts(r) == expected


def test_the_naive_model_would_have_missed_adjacent_edits(tmp_path):
    """The documented falsification: different lines, and git still conflicts."""
    r = prepare(tmp_path, 2, 3)
    assert conflicts(r) is True
    naive_prediction = ours_line_is_not_theirs = 2 != 3
    assert naive_prediction is True, "the naive model predicted a clean merge"
    assert git(r, "status", "--porcelain").stdout.count("UU") > 0


# ---------------------------------------------------------------- prediction 2
def test_abort_restores_the_tree_exactly(tmp_path):
    r = prepare(tmp_path, 1, 1)
    head_before = git(r, "rev-parse", "HEAD").stdout.strip()
    tree_before = git(r, "write-tree").stdout.strip()

    assert conflicts(r)
    assert git(r, "merge", "--abort").returncode == 0

    assert git(r, "rev-parse", "HEAD").stdout.strip() == head_before
    assert git(r, "write-tree").stdout.strip() == tree_before
    assert (r / "f.txt").read_text(encoding="utf-8") == BASE.replace("b", "ours1")


def test_abort_leaves_nothing_staged(tmp_path):
    """C5, the part that matters: the probe leaves no residue."""
    r = prepare(tmp_path, 1, 1)
    assert conflicts(r)
    git(r, "merge", "--abort")
    assert git(r, "status", "--porcelain").stdout.strip() == ""
    assert not (r / ".git" / "MERGE_HEAD").exists()
