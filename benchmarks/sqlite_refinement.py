#!/usr/bin/env python3
"""Refinement (iii) on real schemas: a migration may narrow admission, never widen it.

The framework's refinement tests run over adapters. A schema migration is the same question
asked of a system nobody here wrote, and it is the question that matters in practice: after
`ALTER TABLE`, is anything admissible that was not admissible before?

The check is a satisfiability query, not a grid. For a migration from schema A to schema B,
widening means a post-state admitted by B and not by A:

    exists post: B(post) and not A(post)

If that is unsatisfiable, B admits nothing A did not. If it is satisfiable, the model of the
query is the witness, and sqlite is then asked whether it really accepts that row. A grid
would miss exactly the narrow band a CHECK guard usually sits in; the solver does not.

Migrations are written as resulting schemas rather than ALTER statements, because sqlite
cannot narrow a CHECK in place: the ALTER is a table rebuild, and the rebuild is what the
schema says. Where an ALTER is expressible (`ADD COLUMN` with a CHECK) the DDL is the ALTER.

    PREREGISTRATION

    P1. narrow_check, add_check_column, tighten_not_null and split_table are refinements: unsat.
    P2. widen_control (dropping the lower CHECK bound) is not: sat, witness qty=0, and sqlite
        accepts qty=0 in B and rejects it in A.
    P3. For every migration, sqlite agrees with the predicate on every row of the probe grid.

    P2 is the control. A checker that reports "refinement" for every migration is worthless,
    and it would pass P1 and P3 while being blind.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

import z3  # noqa: E402

Post = dict[str, z3.ArithRef]
Predicate = Callable[[Post], z3.BoolRef]

BASE = "CREATE TABLE orders (sku TEXT PRIMARY KEY, qty INTEGER NOT NULL CHECK ({check}))"


def ddl(check: str, priority: bool = False) -> str:
    if not priority:
        return BASE.format(check=check)
    return (
        "CREATE TABLE orders (sku TEXT PRIMARY KEY, "
        f"qty INTEGER NOT NULL CHECK ({check}), "
        "priority INTEGER NOT NULL DEFAULT 0 CHECK (priority >= 0))"
    )


def qty_between(low: int, high: int) -> Predicate:
    return lambda post: z3.And(post["qty"] >= low, post["qty"] <= high)


def with_priority(pred: Predicate) -> Predicate:
    return lambda post: z3.And(pred(post), post["priority"] >= 0)


MIGRATIONS = {
    # name: (schema A, predicate A, schema B, predicate B)
    "narrow_check": (
        ddl("qty >= 1 AND qty <= 10"),
        qty_between(1, 10),
        ddl("qty >= 1 AND qty <= 5"),
        qty_between(1, 5),
    ),
    "add_check_column": (
        ddl("qty >= 1 AND qty <= 10"),
        qty_between(1, 10),
        ddl("qty >= 1 AND qty <= 10", priority=True),
        with_priority(qty_between(1, 10)),
    ),
    "tighten_not_null": (
        ddl("qty >= 0 AND qty <= 10"),
        qty_between(0, 10),
        ddl("qty >= 1 AND qty <= 10"),
        qty_between(1, 10),
    ),
    # A split is a shape change: the row survives as a parent plus a line, and admission is
    # the conjunction of both. Nothing is admissible after the split that was not before.
    "split_table": (
        ddl("qty >= 1 AND qty <= 10"),
        qty_between(1, 10),
        "CREATE TABLE orders (sku TEXT PRIMARY KEY); "
        "CREATE TABLE order_lines (sku TEXT REFERENCES orders(sku), "
        "qty INTEGER NOT NULL CHECK (qty >= 1 AND qty <= 10));",
        qty_between(1, 10),
    ),
    "widen_control": (
        ddl("qty >= 1 AND qty <= 10"),
        qty_between(1, 10),
        ddl("qty >= 0 AND qty <= 10"),
        qty_between(0, 10),
    ),
}

GRID = [{"qty": q, "priority": p} for q in range(-1, 12) for p in (0, 1)]


def widening_witness(pred_a: Predicate, pred_b: Predicate) -> dict[str, int] | None:
    """A post-state B admits and A does not, or None when B admits nothing new."""
    solver = z3.Solver()
    post: Post = {"qty": z3.Int("qty"), "priority": z3.Int("priority")}
    solver.add(pred_b(post), z3.Not(pred_a(post)))
    if solver.check() != z3.sat:
        return None
    model = solver.model()
    return {name: model.eval(var, model_completion=True).as_long() for name, var in post.items()}


def sqlite_accepts(schema: str, row: dict[str, int]) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        conn = sqlite3.connect(str(Path(tmp) / "m.db"), isolation_level=None)
        conn.executescript(schema)
        if "order_lines" in schema:
            try:
                conn.execute("INSERT INTO orders(sku) VALUES (?)", ("A",))
                conn.execute(
                    "INSERT INTO order_lines(sku, qty) VALUES (?, ?)", ("A", row["qty"])
                )
                return True
            except sqlite3.IntegrityError:
                return False
            finally:
                conn.close()
        if "priority" in schema:
            statement = "INSERT INTO orders(sku, qty, priority) VALUES (?, ?, ?)"
            values = ("A", row["qty"], row["priority"])
        else:
            statement = "INSERT INTO orders(sku, qty) VALUES (?, ?)"
            values = ("A", row["qty"])
        try:
            conn.execute(statement, values)
            return True
        except sqlite3.IntegrityError:
            return False
        finally:
            conn.close()


def main() -> int:
    print(f"\n{'migration':<20}{'verdict':<14}{'witness':<22}{'sqlite agrees':>14}")
    print("-" * 72)
    failures = 0
    for name, (schema_a, pred_a, schema_b, pred_b) in MIGRATIONS.items():
        witness = widening_witness(pred_a, pred_b)
        verdict = "widens" if witness else "refinement"

        agreements = 0
        for row in GRID:
            gate_b = z3.is_true(z3.simplify(
                pred_b({"qty": z3.IntVal(row["qty"]), "priority": z3.IntVal(row["priority"])})
            ))
            gate_a = z3.is_true(z3.simplify(
                pred_a({"qty": z3.IntVal(row["qty"]), "priority": z3.IntVal(row["priority"])})
            ))
            if sqlite_accepts(schema_b, row) == gate_b and sqlite_accepts(schema_a, row) == gate_a:
                agreements += 1

        shown = "-" if witness is None else f"qty={witness['qty']}, priority={witness['priority']}"
        print(f"{name:<20}{verdict:<14}{shown:<22}{agreements:>8}/{len(GRID)}")

        expected = name == "widen_control"
        if bool(witness) != expected:
            failures += 1
            print(f"  PREREGISTRATION FAILED: expected "
                  f"{'a widening' if expected else 'a refinement'}")
        if agreements != len(GRID):
            failures += 1
            print("  sqlite disagrees with the predicate on part of the grid")

    print("-" * 72)
    print(f"{len(MIGRATIONS)} migrations, {failures} preregistration failures")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
