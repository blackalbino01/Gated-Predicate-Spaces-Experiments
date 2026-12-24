#!/usr/bin/env python3
"""Where the gate's model and the system's own decision disagree.

The paper's claim is that the gate never admits what the system rejects. Until now that claim
rested on one witness: the sqlite ablation, where a stale snapshot lets a duplicate key
through and sqlite raises IntegrityError. One witness is not a rate, and it is not a search.

Every oracle here already ships two functions that answer the same question from opposite
sides: a gate-side predicate reading the model, and a system-side call that asks the engine.
The hunt runs them against each other over the boundary of each system's own predicate, where
an off-by-one or an unmodelled clause would show up.

    false positive (FP): the gate admits, the system rejects. This is the claim under test.
    false negative (FN): the gate refuses, the system would have accepted. Wasteful, not unsafe.

Coverage is exhaustive where the space is small (permission modes: all 512), exhaustive over
the boundary where it is not (fsize: five points around the limit), and combinatorial over
mtime orderings (make: nine). Not covered here, with reasons:

    git      the state space is commits and refs; `tests/test_git_conformance.py` covers the
             adjacency case and records the falsification rather than smoothing it.
    pipe,fs  these are the C2 lead-time measurements in `benchmarks/run_comparison.py`; they
             have no admission model to disagree with.
    z3       its oracle tests C4 (cost against budget), not C3 (model against system).

    python benchmarks/false_positive_hunt.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIBLING = ROOT.parent / "gated-predicate-spaces"
if SIBLING.is_dir():
    sys.path.insert(0, str(SIBLING))

from gps.adapters.base import Proposal, SchemaGate  # noqa: E402

from oracles.fsize_limit import kernel_accepts  # noqa: E402
from oracles.make_staleness import (  # noqa: E402
    EPOCH,
    build_project,
    gate_says_current,
    make_would_rebuild,
    set_mtime,
)
from oracles.permissions import gate_permits, kernel_permits  # noqa: E402
from oracles.sqlite_ledger import QTY_CHOICES, SqliteLedgerAdapter  # noqa: E402


def hunt_permissions(tmp: Path, gate_fn=None) -> tuple[int, list[tuple[str, str, bool, bool]]]:
    """All 512 modes, read and write. The gate reads the owner bits; the kernel decides."""
    probes = 0
    misses = []
    path = tmp / "perm_target"
    path.write_text("payload\n", encoding="utf-8")
    for mode in range(0o1000):
        os.chmod(path, mode)
        for write in (True, False):
            gate = (gate_fn or gate_permits)(mode, write)
            kernel = kernel_permits(path, write)
            probes += 1
            if gate != kernel:
                misses.append((f"mode={oct(mode)}", "write" if write else "read", gate, kernel))
    return probes, misses


def hunt_fsize(tmp: Path, gate_fn=None) -> tuple[int, list[tuple[str, str, bool, bool]]]:
    """Five points around the limit: an off-by-one would appear at n == limit."""
    del tmp
    limit = 64
    probes = 0
    misses = []
    for n_bytes in range(limit - 2, limit + 3):
        gate = (gate_fn or (lambda n, lim: n <= lim))(n_bytes, limit)
        kernel = kernel_accepts(n_bytes, limit)
        probes += 1
        if gate != kernel:
            misses.append((f"bytes={n_bytes}", f"limit={limit}", gate, kernel))
    return probes, misses


def hunt_make(tmp: Path, gate_fn=None) -> tuple[int, list[tuple[str, str, bool, bool]]]:
    """Nine mtime orderings. make treats equal mtimes as current; so must the gate."""
    probes = 0
    misses = []
    root = tmp / "make_project"
    root.mkdir()
    build_project(root)
    for target_offset in (-1, 0, 1):
        for source_offset in (-1, 0, 1):
            set_mtime(root / "out.txt", target_offset)
            set_mtime(root / "in.txt", source_offset)
            gate = (gate_fn or gate_says_current)(target_offset, source_offset)
            kernel = not make_would_rebuild(root)
            probes += 1
            if gate != kernel:
                misses.append((f"target{target_offset:+d}", f"source{source_offset:+d}",
                               gate, kernel))
    return probes, misses


def hunt_sqlite(tmp: Path, gate_fn=None) -> tuple[int, list[tuple[str, str, bool, bool]]]:
    """The CHECK bound and the primary key, both sides of the key's presence."""
    probes = 0
    misses = []
    adapter = SqliteLedgerAdapter(tmp / "hunt.db", seed=1, turnover=False)
    adapter.world_insert("A", 5)
    ev = adapter.observe(0)
    for sku in ("A", "B"):
        for qty in QTY_CHOICES:
            present = sku in adapter._snapshot
            proposal = Proposal(post={"qty": qty, "present": present}, price=1.0, atomic=True)
            gate = (gate_fn or (lambda post: SchemaGate(adapter).evaluate(
                ev, Proposal(post=post, price=1.0, atomic=True)).sat))(proposal.post)
            kernel = adapter.would_accept(sku, qty)
            probes += 1
            if gate != kernel:
                misses.append((f"sku={sku}", f"qty={qty}", gate, kernel))
    adapter._conn.close()
    return probes, misses


CONTROLS = {
    # A deliberately weakened model per oracle: the sweep must find each planted divergence,
    # or it is not measuring anything.
    "permissions": lambda mode, write: True,
    "fsize": lambda n, lim: n <= lim + 1,
    "make": lambda t_off, s_off: t_off >= s_off - 1,
    "sqlite": lambda post: 1 <= post["qty"] <= 10,
}


def run(name, hunt, tmp: Path, gate_fn=None):
    directory = tmp / (name + ("_control" if gate_fn else ""))
    directory.mkdir()
    return hunt(directory, gate_fn)


def main() -> int:
    hunts = {
        "permissions": hunt_permissions,
        "fsize": hunt_fsize,
        "make": hunt_make,
        "sqlite": hunt_sqlite,
    }
    total = 0
    disagreements = 0
    controls_found = 0
    print(f"\n{'oracle':<14}{'probes':>8}{'FP':>6}{'FN':>6}   control (weakened model)")
    print("-" * 78)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for name, hunt in hunts.items():
            probes, misses = run(name, hunt, base)
            fp = sum(1 for m in misses if m[2] and not m[3])
            fn = sum(1 for m in misses if not m[2] and m[3])
            total += probes
            disagreements += len(misses)

            _, control = run(name, hunt, base, CONTROLS[name])
            control_fp = sum(1 for m in control if m[2] and not m[3])
            controls_found += control_fp
            print(f"{name:<14}{probes:>8}{fp:>6}{fn:>6}   {control_fp} planted FP found")
    print("-" * 78)
    print(f"{total} boundary probes, {disagreements} disagreements")
    print(f"positive control: {controls_found} planted divergences detected across "
          f"{len(hunts)} oracles")
    sensitive = controls_found >= len(hunts)
    if not sensitive:
        print("the sweep is blind to at least one planted divergence, so its zeros mean nothing")
    return 0 if (disagreements == 0 and sensitive) else 1


if __name__ == "__main__":
    raise SystemExit(main())
