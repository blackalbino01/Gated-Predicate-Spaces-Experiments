# Gated Predicate Spaces — experiments

Evidence for the framework in `../gated-predicate-spaces`. This repository applies the
gate to systems nobody here wrote, and checks observations against invariants.

The framework is a dependency, not a copy. Install it first:

    pip install -e ../gated-predicate-spaces

Then:

    python -m pytest tests -q
    python examples/observe_capacity.py
    python benchmarks/real_rate.py

## What is here

| path | what it is |
|---|---|
| `oracles/` | adapters for systems that already decide: sqlite3, git, the kernel (`RLIMIT_FSIZE`, permissions), GNU make, z3 |
| `analysis/` | the errno enumeration: all 133 constants classified against the five conditions |
| `tests/` | conformance tests, one per oracle, plus the exhaustiveness study |
| `docs/prereg/` | pre-registrations, written before the code, annotated with results and never rewritten |
| `docs/EXHAUSTIVENESS.md` | the residue argument for the errno vocabulary |
| `docs/PLAN.md` | working plan and results log |
| `examples/observe_capacity.py` | checking an observed filesystem against the capacity law |
| `benchmarks/real_rate.py` | a real OS pipe, a real clock, all at the edge |

## Why it is separate

The framework's published repository contains the mechanics, the tests of the mechanics,
and the paper. It does not contain evidence about other systems, because that evidence is
about the world rather than about the framework, and it changes on a different schedule.

Every test here is expected to pass against an installed framework. If one fails, either
the framework changed or the world did — and the pre-registration is what lets you tell
which.
