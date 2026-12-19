"""Which invariant terms the environment can move without an act.

Finding 2 in `tests/test_capacity_revocation.py` is a scheduler breach caused by capacity
being re-drawn under a standing queue. The question this module answers is whether that is one
adapter or a property of the class.

For each domain adapter it intersects two sets:

* the post-state fields the invariant actually constrains, read off the z3 expression rather
  than the source text;
* the post-state fields that change between two consecutive observations with no commit in
  between, which is the environment moving the region on its own.

A field in both is a term the invariant treats as fixed and the world treats as free. That is
the shape of a breach no condition can prevent, because no act is involved.

    python -m analysis.invariant_terms
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

import z3  # noqa: E402

from gps.adapters import ADAPTERS  # noqa: E402

SORTS = {"Int": z3.Int, "Real": z3.Real, "Bool": z3.Bool}


def constrained_fields(cls) -> set[str]:
    """The schema fields that appear in the invariant expression."""
    adapter = cls(seed=1)
    post = {name: SORTS[sort](name) for name, sort in adapter.schema.items()}
    used: set[str] = set()

    def walk(expr) -> None:
        if z3.is_const(expr) and expr.decl().kind() == z3.Z3_OP_UNINTERPRETED:
            used.add(expr.decl().name())
        for child in expr.children():
            walk(child)

    walk(adapter.invariants(post))
    return used


def mutable_without_act(cls, ticks: int = 120, seed: int = 7) -> set[str]:
    """Fields that differ between consecutive observations when nothing is committed."""
    adapter = cls(seed=seed)
    moved: set[str] = set()
    previous: dict | None = None
    for t in range(ticks):
        current = dict(adapter.observe(t).values)
        if previous is not None:
            moved |= {k for k, v in current.items() if k in previous and previous[k] != v}
        previous = current
    return moved


def exposed(cls, ticks: int = 120) -> set[str]:
    return constrained_fields(cls) & mutable_without_act(cls, ticks)


def report(ticks: int = 120) -> dict[str, dict[str, list[str]]]:
    out = {}
    for cls in ADAPTERS:
        adapter = cls(seed=1)
        out[adapter.name] = {
            "constrained": sorted(constrained_fields(cls)),
            "mutable": sorted(mutable_without_act(cls, ticks)),
            "exposed": sorted(exposed(cls, ticks)),
        }
    return out


if __name__ == "__main__":
    for domain, row in report().items():
        flag = "EXPOSED " + ",".join(row["exposed"]) if row["exposed"] else "clean"
        print(f"{domain:<16} constrained={','.join(row['constrained']):<34} {flag}")
