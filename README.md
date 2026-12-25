# gps-experiments

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25619184.svg)](https://doi.org/10.5281/zenodo.25619184)

Evidence for *Gated Predicate Spaces: Five Conditions for Admissible Action in Bounded
Systems* (Hussaini Muhammad Auwal, December 2026, v3.33).

The framework repository holds the mechanism. This one holds the oracles it is tested
against, the pre-registrations, the exhaustiveness checks and the numbers the paper prints.
It is separate so that the framework does not pin facts it does not depend on: a change to
an oracle cannot alter the reference implementation.

Python 3.11+, `z3-solver` (>=4.12,<5), `pydantic`, `pytest`, standard library. No network at
runtime, no ambient clock, no threads, no model calls. Eight witnesses need `CAP_SYS_ADMIN`
and skip without it, saying so.

---

## Start here

```bash
git clone https://github.com/blackalbino01/Gated-Predicate-Spaces ../gated-predicate-spaces
pip install -e ../gated-predicate-spaces -e ".[test,pdf]"
./verify.sh                         # ~15 min; VERIFY_QUICK=1 for the fast pass
```

`verify.sh` exits non-zero when any number the paper prints has moved. With only this
repository checked out it runs what it can, says what it skipped, and tells you how to get the
rest. The Limitations section states what the evidence does not establish.

---

## 1. What is here

| directory | contents |
|---|---|
| `oracles/` | systems that already decide, used as authorities: the kernel's permission check (`C3`), GNU make's staleness rule (`C1`), `RLIMIT_FSIZE` (capacity), `sqlite3` (an independent decision procedure), z3's resource limit (`C4`) |
| `analysis/` | the errno map (133 constants into eight buckets: five conditions, three exclusions), the audit of that map against the kernel's own wording, the inference and invariant-term analyses |
| `benchmarks/` | the four evidence runs the paper cites: false-positive sweep, refinement on a real schema, errno witnesses, plus horizon, ladder, rate, and second- and third-vocabulary studies |
| `tests/` | the suite over all of the above |
| `examples/` | `observe_capacity.py`, the observation example |
| `vocabulary/` | `eai.json`, the third failure vocabulary, generated from `benchmarks/vocabulary_eai.py` and audited by `python -m gps vocabulary` |
| `verify.sh` | one command that re-derives every number the paper states |

---

## 2. Claims and evidence

| claim | how it is checked | artifact | result |
|---|---|---|---|
| The gate agrees with the engine on the shared vocabulary | 1,050 boundary probes across four oracles, plus a positive control of planted divergences | `benchmarks/false_positive_hunt.py` | 0 disagreements; 518 controls detected; three cases outside the shared vocabulary disagree, one of them admitting what the kernel refuses |
| Refinement (iii) widens admission on a real schema | five migrations applied to sqlite, each pre-registered as refinement, widening or shape change | `benchmarks/sqlite_refinement.py` | 5 of 5 agree on every grid row |
| Each bucket's reading is witnessed | a scenario per constant, run, and compared against the bucket the map assigns | `benchmarks/errno_witnesses.py` | 61 of 133; every condition covered |
| Every constant is audited | the kernel's one-line cause for each constant, checked against its bucket; the capacity family must match the kernel's wording | `analysis/errno_causes.py` | 133 of 133 audited; 0 unexplained disagreements, 2 adjudicated |
| The ladder order is a choice, not a derivation | coordinate ascent on train seeds 1--3, then held-out seeds 6--10 at 120 and 240 ticks | `benchmarks/ladder_search.py` | order holds on unseen seeds; the gain is price per act |
| The order matters only through `C4`'s position | 120 permutations at two horizons, then a fork of the same state at every `C3`/`C4` refusal with each operator applied to a copy | `benchmarks/ladder_order.py`, `benchmarks/cofailure_fork.py` | 226 iff `C4` precedes both `C1` and `C3`; on 630 forks `CausalInversion` admits more later acts in 150 and fewer in none, and the other three operators are state-preserving |
| The two-class structure belongs to the adapters | the same sweep with `ActiveAvoidance`'s projection implemented, over reserves 0 to 1 of the headroom | `benchmarks/operator_projection.py` | eight to ten classes at reserves 0 to 0.5 with the published order at 221, and every best order (226) still puts `C4` first; at reserve 1 admissions rise to 228 but the price falls from 38.77 to 16.96, the degenerate comparison the price guard rejects |
| The gate runs live inside the C1 deadline | 1,100 decisions per domain in loop order, wall clock, three runs, medians | `benchmarks/realtime.py` | criterion is p99 <= tau/2R; p50 1.19-1.40 ms, p99 1.65-2.12 ms, so ~470 ticks/s per domain at half the budget, 99% inside the full budget at 1 kHz, none over up to 500 Hz |
| Concurrency is refused, processes are the shard | two threads deciding at once, then four processes | `benchmarks/realtime.py`, `tests/test_gate_thread_binding.py` | z3's default context is process-global, so the gate raises instead of corrupting; 4 processes give 1,727 decisions/s against 742 in one |
| Bypassing the gate costs safety | committing every refused proposal and auditing the result | `benchmarks/realtime.py` | 2,156 refusals, 211 fail audit when committed (75 of 612 flash_loan, 136 of 794 scheduler, none in tcp or tool_agent) |
| No breach over seeds and horizons | horizon sweeps across the four constructed domains | `benchmarks/horizon_sweep.py` | see the paper's Table |
| Each model's boundary is stated with a case, not sampled | one case per oracle where the model and the system disagree, in each direction | `benchmarks/model_gap.py` | 3 of 3 disagree; no case has both admitting |
| A breach is attributable to the frame rather than to the act | planted traces with shifts, errors, benign moves and the case that separates them; three attribution rules scored against labels the rules cannot see | `benchmarks/frame_shift.py` | digest 1.00 precision / 0.98 recall; epoch exact; the nearby-shift rule misattributes 148 errors |
| The gate pays for itself in front of a tool loop | 240 ticks, same scripted proposer in three arms: execute-and-retry, gate, gate with TemporalDelay recovery; tokens are the currency, a rejected call costs a round trip | `benchmarks/tool_loop.py` | 26 violations become 0; 644 calls become 240; still pays at 25 tokens per evaluation, not at 50 |
| An anchor does not explain a model gap | for each gap the model-gap run records, read the model's fields, take the anchor, re-read at commit, and classify by field sets; a control moves a file's mode between read and commit | `benchmarks/anchor_vs_model_gap.py` | 3 gaps, 0 explained by a move, 2 vocabulary and 1 unread field, control caught |
| `C1` can be decided rather than defaulted to | a decision carries the digest of the fields it read; the world is digested again at commit, over 400 decisions with a known move schedule and a control that never moves | `benchmarks/anchor_check.py` | 37 moved, 37 refused, 0 stale commits, 0 false refusals, 400 of 400 admitted in the control |
| The partition is not an artifact of errno | a second, independent failure vocabulary: the 40 failure codes of `http.HTTPStatus`, classified by the same eight buckets, with the falsifier written before the mapping | `benchmarks/vocabulary_http.py` | 0 residue; 23 conditions, 17 exclusions; 9 codes where a second bucket also fits |
| The naive capacity identity fails exactly at the filesystem reservation | `used + free = total` against `statvfs` on a real filesystem; the deficit must equal the reserved block count | `tests/test_capacity_observation.py` | deficit equals the reservation exactly (16,777,216 bytes on the development machine) |
| The budget checks a declaration, and a proposer can defeat it | two arms over the same drawn costs: a truthful proposer, and one that declares `min(cost, epsilon_max/2)` | `benchmarks/price_declaration.py` | truthful: 321 refusals, nothing over 10 tokens admitted, 450 spent of a 4,000 budget; under-declared: 0 refusals, 10,095 spent (252% of budget), declared total 1,929 |
| A domain from outside the paper fits the envelope, and the gate pays | a bidding agent against a campaign budget a human moves; 200,000 ticks at 200 Hz, 180 planted overspends, 10 budget excursions | `benchmarks/rtb_adapter.py` | p99 1.543 ms against a 5.000 ms budget; 190 of 190 breaches refused with 0 false refusals and $9,288.72 not spent; FrameClock 20/20 on moved ticks against the digest's 10/20; a mutated log entry caught, a truncated one only by the anchor |

The witness count is a limit of the platform, not of the method. Constants such as
`ENOSTR`, `ESTALE` and `EXFULL` are not producible on Linux by any scenario, and the paper
names them rather than inventing witnesses. The audit exists so that no constant is left
unexamined when it cannot be left unexamined by running.

### A real-time domain: the RTB adapter

`benchmarks/rtb_adapter.py` is the first domain built outside the paper's four constructed ones,
chosen because its decision rate sits near the measured ceiling and because nothing else enforces
its invariant at decision time. A bidding agent commits bids in integer cents against a campaign
budget that a human moves without notice. The file imports `DomainAdapter` and nothing else from
the framework, which tests the schema claim rather than describing it.

The adapter's default is 200,000 ticks; this table is that run. The paper reports the shorter
run, `--quick` (2,000 ticks at 200 Hz, budget `tau/(2R)` = 5.000 ms), because that is the one
`verify.sh` pins -- the numbers below are a hundredfold scale-up of the same adapter and nothing
in the gate repeats them:

| claim | measured |
|---|---|
| envelope | p50 1.034 ms, p99 1.543 ms, p999 2.097 ms, max 49.603 ms; 5 of 200,000 decisions over budget (0.0025%); p99 by block 1.715 / 1.412 / 1.507, so no drift |
| prevention | 190 planted breaches, 190 refused, 0 admitted, 0 false refusals, $9,288.72 of overspend not spent |
| exact boundary | a bid spending the budget to the last cent is admitted; one cent past it is not |
| attribution | 20 decisions where the frame had moved: FrameClock 20/20, digest 10/20 |
| audit | 200,000 records verify; one mutated entry caught; a truncated log is invisible to `verify()` and caught only by the stored anchor |
| cost | $8.6e-9 per decision at $0.03/core-hour; with no false refusals the gate pays for any breach costing more than a refusal, and would absorb ~1.9e8 false refusals at $1,000 against $0.001 |

Three qualifiers belong with those numbers, or the table misleads.

*The maximum is the operational figure, not the p99.* p99 at 3.2x margin says the gate is
comfortable. A 49.6 ms stall at 200 Hz is ten missed ticks, and five occurred. A gate absent for
ten ticks is a fail-open or a fail-closed decision rather than a measurement; the fail-open
accounting elsewhere in this README (2,156 refusals, 211 harmful) is the precedent for pricing it.

*The digest's overall score is 99.995%, and that is the number that hides the result.* On the 20
decisions where the frame had actually moved, the digest is right half the time and the clock is
right every time. The mechanism is the one the paper names: a cut and a restore return the budget
to the digest it held at the last commit, so the digest reports no move while two moves happened.
Twenty moved ticks is a thin denominator: this establishes that the mechanism fires, not its rate.

*Exactness is a property of the model, not of the domain.* Integer cents in one shard make
`spend + bid <= budget` exact in both directions. Committed spend in a real deployment is
aggregated across exchanges, where the boundary is fuzzy. That is the residue, and its cost is
measured below.

### The sharding residue

The gate decides in one process and refuses concurrency, so the shard is the unit of enforcement.
Partitioning the cap, `spend_shard <= cap / S`, removes overspend by construction: no combination
of shard outcomes can exceed the cap. It is paid for in utilisation. Four shards with demand drawn
unevenly (0.25x to 4.0x) realise $487,690.11 of $500,000.00, **slack 2.46%**, with 2,348 ticks
refused while the campaign as a whole still had headroom.

Slack is `1 - realised / total` and depends on how unevenly demand falls, so quote it with the
demand model or not at all: with identical shards the same code reports near-zero slack and proves
nothing about the cost of partitioning.

---

## 3. Reproduce

The two repositories are expected side by side. `conftest.py` finds `gps` in
`../gated-predicate-spaces` when it is not installed:

```
workspace/
  gated-predicate-spaces/
  gps-experiments/
```

```bash
git clone https://github.com/blackalbino01/Gated-Predicate-Spaces ../gated-predicate-spaces
pip install -e ../gated-predicate-spaces -e ".[test,pdf]"   # z3, pydantic, pytest, pypdf
./verify.sh                                                  # every suite, every benchmark
```

`FRAMEWORK=/path/to/gated-predicate-spaces` overrides the sibling location.

`verify.sh` exits non-zero when a count moves, so a stale claim fails rather than waiting to
be noticed. It checks the framework suite, this suite, every benchmark, every claim in the
paper's status table, and the paper's figures against the code, including the 640-run ablation,
which is why a full run takes about a quarter of an hour. `VERIFY_QUICK=1 ./verify.sh` skips the
ablation and the two long sweeps when you are iterating rather than checking.

Individually:

```bash
python -m pytest -q                       # the suite, ~26 s
python benchmarks/false_positive_hunt.py  # 1050 probes, 0 disagreements
python benchmarks/sqlite_refinement.py    # 5 migrations
python benchmarks/errno_witnesses.py      # 61 of 133, by scenario
python -m analysis.errno_causes           # 133 of 133 audited, per constant
python benchmarks/model_gap.py            # where model and system disagree
python benchmarks/ladder_search.py        # the order that admits most
python benchmarks/horizon_sweep.py
python benchmarks/real_rate.py
```

Some witnesses need `CAP_SYS_ADMIN` (`sudo -n`): the ones that create a network namespace or
remount a filesystem. Without it they skip, and the suite reports which.

---

## 4. What this does not establish

- **The witness set is a sample of the platform, not of failure.** 61 of 133 constants are
  produced by running. The other 72 are audited against the kernel's wording, which is
  reading, not running. The paper states both counts separately.
- **The audit checks consistency, not uniqueness.** It shows that every constant is
  classified with a stated reason and that the capacity family matches how the kernel
  describes it. It does not show that each bucket is the only reading its constants admit.
- **The choice of oracles is ours.** The systems are not ours (the kernel, make, sqlite and
  z3 decide for themselves), but selecting them is a judgement, and a system nobody chose
  might decide differently.
- **The ladder result is one metric.** The admitted count, climbed on seeds 1--3 and tested on 6--10.
  The ordering is measured under that metric; a different price metric was not swept.
- **The gap cases are three, not a survey.** Each oracle has at least one case where the
  model and the system disagree; the cases are found, not enumerated. The probe sweeps stay
  inside these boundaries, which is why they report zero.
- **Refinement is tested on one schema.** Five migrations on sqlite. It is a real schema and
  a real engine, not a survey.
- **The RTB trace is one shard with exact spend.** It does not model committed spend aggregated
  across exchanges, the gap between a bid and the clearing price, or a frame change that arrives
  and reverses between two observations. The partition removes overspend by construction and pays
  in slack; what it cannot do is make the shard see what another shard spent.

---

## 5. Reference

Hussaini Muhammad Auwal, *Gated Predicate Spaces: Five Conditions for Admissible Action in
Bounded Systems*, December 2026 (v3.33). Framework repository:
<https://github.com/blackalbino01/Gated-Predicate-Spaces>.
