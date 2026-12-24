"""The inference ledger, checked against the registrations it summarises.

A pre-registration that nobody can drop is the only kind worth writing. These tests make the
ledger in `analysis/inferences.py` total over the modules that carry a registration, and make
a prediction without an outcome or without a reason fail rather than pass.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from analysis.inferences import INFERENCES, MODULES, Outcome, by_outcome

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"


def _registered_modules() -> set[str]:
    found = set()
    for path in sorted(TESTS.glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        if "PREREGISTRATION" in path.read_text(encoding="utf-8"):
            found.add(str(path.relative_to(ROOT)))
    return found


def _test_names(module: str) -> set[str]:
    tree = ast.parse((ROOT / module).read_text(encoding="utf-8"))
    return {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}


def test_every_registration_is_covered():
    missing = _registered_modules() - set(MODULES.values())
    assert not missing, f"registered but absent from the ledger: {sorted(missing)}"


def test_every_module_in_the_ledger_exists():
    missing = [m for m in MODULES.values() if not (ROOT / m).is_file()]
    assert not missing, f"ledger names a module that is not there: {missing}"


def test_every_named_test_exists():
    for p in INFERENCES:
        if not p.test:
            continue
        assert p.test in _test_names(p.module), f"{p.id} names {p.test}, which is not in {p.module}"


def test_a_prediction_with_a_test_is_not_unresolved():
    for p in INFERENCES:
        if p.outcome is Outcome.NOT_TESTED:
            assert not p.test, f"{p.id} is NOT_TESTED but names {p.test}"
        else:
            assert p.test, f"{p.id} is {p.outcome.value} but names no test"


def test_every_prediction_carries_evidence():
    for p in INFERENCES:
        assert len(p.evidence.strip()) > 20, f"{p.id} has no usable evidence"


def test_ids_are_unique_and_prefixed_by_a_known_module():
    ids = [p.id for p in INFERENCES]
    assert len(ids) == len(set(ids)), "duplicate prediction id"
    for p in INFERENCES:
        assert p.id.split(".")[0] in MODULES, f"{p.id} has no module"
        assert p.module in MODULES.values()


def test_the_falsification_is_kept():
    falsified = by_outcome(Outcome.FALSIFIED)
    assert falsified, "a ledger with no falsification is not a ledger"
    assert any(p.id == "git.1" for p in falsified), "the git conflict miss must stay recorded"


def test_each_module_contributes_at_least_one_prediction():
    for name, module in MODULES.items():
        assert any(p.id.split(".")[0] == name for p in INFERENCES), f"{module} contributes nothing"
