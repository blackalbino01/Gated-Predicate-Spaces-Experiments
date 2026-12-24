#!/usr/bin/env bash
# One command: every suite, every benchmark, and the numbers the paper reports.
#
# A reader who wants to check the paper against the code runs this. It fails if a count
# moves, so a stale claim is a failing check rather than a sentence nobody re-read.
#
# Layout: this repository and gated-predicate-spaces checked out side by side, as the
# benchmarks already assume. z3-solver must satisfy >=4.12,<5.
#
#   ./verify.sh
#
# Nothing here reaches the network, reads a clock for a decision, or starts a thread.
#
# The paper's status table lists its claims; each is covered below by a check whose name says which
# claim it checks, or by a test in the framework suite. The rows whose method is "tested" are covered
# by the suite, and the suite's own collection is checked, so a test file that stops importing fails
# rather than silently shrinking the evidence. The numbered map that used to sit here was itself a
# hand-maintained cross-reference to a table that grew, and it went stale twice: it named eighteen
# rows for a table that already had twenty-one, and carried the C2/capacity conflation corrected at
# 3.24. A comment that has to be renumbered is the same failure the paper's prose guard exists to
# catch, so it is gone rather than updated.
#
# The TCP queue simulation is a framework test (`test_tcp_conformance`), not a
# benchmark: the lead time is an assertion, not a report.

cd "$(dirname "$0")" || exit 1
# The framework lives in its own repository. Clone it beside this one, or point FRAMEWORK at it:
#   git clone https://github.com/blackalbino01/Gated-Predicate-Spaces ../gated-predicate-spaces
# With only this repository checked out, the framework's tests and the paper checks are skipped
# and said to be skipped, rather than silently passing.
FRAMEWORK=${FRAMEWORK:-../gated-predicate-spaces}
have_framework=0
[ -d "$FRAMEWORK/gps" ] && have_framework=1
failures=0

check() {
    name=$1
    expected=$2
    actual=$3
    if [ "$actual" = "$expected" ]; then
        printf '  %-38s %s\n' "$name" "$actual"
    else
        printf '  %-38s %s   EXPECTED %s\n' "$name" "$actual" "$expected"
        failures=$((failures + 1))
    fi
}

pdf_text() {
    # pdftotext where poppler is installed, pypdf otherwise: the check is about the file, not the tool.
    if command -v pdftotext > /dev/null 2>&1; then
        pdftotext "$1" - 2>/dev/null
    else
        python3 -c 'import sys, pypdf; r = pypdf.PdfReader(sys.argv[1]); print("\n".join(p.extract_text() or "" for p in r.pages))' "$1" 2>/dev/null
    fi
}

pdf_pages() {
    if command -v pdfinfo > /dev/null 2>&1; then
        pdfinfo "$1" 2>/dev/null | awk '/^Pages:/ {print $2}'
    else
        python3 -c 'import sys, pypdf; print(len(pypdf.PdfReader(sys.argv[1]).pages))' "$1" 2>/dev/null
    fi
}

count_of() {
    local found
    found=$(grep -oE "$1" | grep -oE '[0-9]+' | head -1)
    echo "${found:-0}"
}

echo "== framework =="
if [ "$have_framework" = 1 ]; then
    framework_out=$(cd "$FRAMEWORK" && python3 -m pytest tests -q 2>&1 | tail -1)
    fw_defined=$(cat "$FRAMEWORK"/tests/*.py | grep -c '^def test_')
    fw_passed=$(echo "$framework_out" | count_of '[0-9]+ passed')
    if [ "$fw_passed" -lt "$fw_defined" ]; then
        printf '  %-38s %s   EXPECTED >= %s\n' "tests: none uncollected" "$fw_passed" "$fw_defined"
        failures=$((failures + 1))
    else
        printf '  %-38s %s (>= %s defined)\n' "tests: none uncollected" "$fw_passed" "$fw_defined"
    fi
    check "tests failed" 0 "$(echo "$framework_out" | count_of '[0-9]+ failed' || echo 0)"
else
    printf '  %-38s %s\n' "framework tests" "skipped (no checkout at $FRAMEWORK)"
fi

echo "== formal =="
# The Lean skeleton is not part of the paper's counts, so it is checked separately and cheaply:
# no sorries, the statements the paper has, and a build whenever the toolchain is present. CI has
# no lake, so the build line says so instead of passing quietly.
if [ "$have_framework" = 1 ] && [ -d "$FRAMEWORK/formal" ]; then
    check "formal: sorries" 0 "$(cat "$FRAMEWORK"/formal/Gps/*.lean | grep -c 'sorry')"
    check "formal: statements" 18 \
        "$(cat "$FRAMEWORK"/formal/Gps/*.lean | grep -cE '^theorem ')"
    if command -v lake > /dev/null 2>&1; then
        check "formal: lean build" 1 \
            "$(cd "$FRAMEWORK/formal" && lake build 2>&1 | grep -c 'Build completed successfully')"
    else
        printf '  %-38s %s\n' "formal: lean build" "not checked, no lake on PATH"
    fi
else
    printf '  %-38s %s\n' "formal" "skipped (no framework checkout)"
fi

echo "== experiments =="
experiments_out=$(python3 -m pytest -q 2>&1 | tail -2)
exp_passed=$(echo "$experiments_out" | count_of '[0-9]+ passed')
exp_skipped=$(echo "$experiments_out" | grep -oE '[0-9]+ skipped' | grep -oE '[0-9]+')
exp_skipped=${exp_skipped:-0}
exp_defined=$(cat tests/*.py | grep -c '^def test_')
if [ "$((exp_passed + exp_skipped))" -lt "$exp_defined" ]; then
    printf '  %-38s %s   EXPECTED >= %s\n' "tests accounted for" "$((exp_passed + exp_skipped))" "$exp_defined"
    failures=$((failures + 1))
else
    printf '  %-38s %s (>= %s defined)\n' "tests accounted for" "$((exp_passed + exp_skipped))" "$exp_defined"
fi
check "tests failed" 0 "$(echo "$experiments_out" | count_of '[0-9]+ failed' || echo 0)"
check "errno map: no retired vocabulary" 0 \
    "$(grep -cE 'deliberation|cost of deciding' analysis/errno_map.py)"
# The split the README states and the paper summarises: how many of the vocabulary fall under a
# condition at all, and how many are exclusions.
check "errno: under a condition" 104 \
    "$(python3 -c "import analysis.errno_map as m; print(sum(len(v) for k, v in m.BUCKETS.items() if k.startswith('C')))")"

# The third vocabulary, audited by the framework's one command rather than by a copy of the
# auditor. The table lives in benchmarks/vocabulary_eai.py; vocabulary/eai.json is generated from
# it, and the test fails if the two drift, so the audit is of the table and not of a transcript.
experiments_root=$(pwd)
eai=$(cd "$FRAMEWORK" && python3 -m gps vocabulary "$experiments_root/vocabulary/eai.json" 2>&1)
check "eai: entries" 12 "$(echo "$eai" | sed -n 's/^\([0-9]\+\) entries$/\1/p')"
check "eai: residue" 0 "$(echo "$eai" | awk '$1 == "residue" {print $2}')"
check "eai: adjudicated" 7 "$(echo "$eai" | awk '$1 == "adjudicated" {print $2}')"
check "eai: partition holds" yes "$(echo "$eai" | grep -q 'partition holds' && echo yes || echo no)"
# Every bucket count the paper prints for this vocabulary, from the table that produces them.
eai_report=$(python3 benchmarks/vocabulary_eai.py 2>&1)
check "eai: C3" 8 "$(echo "$eai_report" | awk '$1 == "C3" {print $2; exit}')"
check "eai: C2" 1 "$(echo "$eai_report" | awk '$1 == "C2" {print $2; exit}')"
check "eai: precondition" 1 "$(echo "$eai_report" | awk '$1 == "PRECONDITION" {print $2; exit}')"
check "eai: substrate" 2 "$(echo "$eai_report" | awk '$1 == "WORLD_FAULT" {print $2; exit}')"
check "eai: C3 under adjudications" "2-8" \
    "$(echo "$eai_report" | awk '/under the adjudications/ && $1 == "C3" {print $2}')"

echo "== benchmarks =="
hunt=$(python3 benchmarks/false_positive_hunt.py 2>&1)
check "false positives: probes" 1050 "$(echo "$hunt" | count_of '[0-9]+ boundary probes')"
check "false positives: disagreements" 0 "$(echo "$hunt" | count_of '[0-9]+ disagreements')"
check "false positives: controls caught" 518 "$(echo "$hunt" | count_of '[0-9]+ planted divergences')"

gap=$(python3 benchmarks/model_gap.py 2>&1)
check "model gap: disagreements" 3 "$(echo "$gap" | count_of '[0-9]+ of [0-9]+ cases disagree')"
check "model gap: both admitting" 0 "$(echo "$gap" | count_of '[0-9]+ cases with both admitting')"

refinement=$(python3 benchmarks/sqlite_refinement.py 2>&1)
check "refinement: migrations" 5 "$(echo "$refinement" | count_of '[0-9]+ migrations')"
check "refinement: failures" 0 "$(echo "$refinement" | count_of '[0-9]+ preregistration failures')"

witnesses=$(python3 benchmarks/errno_witnesses.py 2>&1)
check "errno: accounted for" 61 \
    "$(echo "$witnesses" | grep 'constants accounted for' | count_of '[0-9]+ of [0-9]+')"
printf '  %-38s %s\n' "errno: environment-dependent" \
    "$(echo "$witnesses" | grep -c 'is environment-dependent')"
check "errno: conditions with no witness" 0 \
    "$(echo "$witnesses" | grep -oE 'conditions with no witness at all: [0-9]+' \
        | grep -oE '[0-9]+')"
check "errno: not reproducible" 0 "$(echo "$witnesses" | grep -c 'not reproducible here')"

# The RTB trace at 2,000 ticks: the structural claims only. Latency is measured and printed
# but never pinned, because it is a property of the machine, and a 2,000-sample p99 would
# not catch the tail the full run reports.
rtb=$(python3 benchmarks/rtb_adapter.py --quick 2>&1)
rtb_of() { echo "$rtb" | awk -v k="rtb: $1" '$1" "$2 == k {print $3}'; }
check "rtb: breaches" 13 "$(rtb_of breaches)"
check "rtb: refused" 13 "$(rtb_of refused)"
check "rtb: admitted breach" 0 "$(rtb_of admitted_breach)"
check "rtb: false refusals" 0 "$(rtb_of false_refusals)"
check "rtb: exact boundary" 1 "$(rtb_of boundary_ok)"
check "rtb: moved ticks" 6 "$(rtb_of moved)"
check "rtb: clock right on moved" 6 "$(rtb_of clock_right_moved)"
# Pinned as a regression test on a negative result: if the digest ever matches the clock
# here, the reason to keep a clock has gone and the claim needs re-deriving.
check "rtb: digest right on moved" 3 "$(rtb_of digest_right_moved)"
check "rtb: log intact" 1 "$(rtb_of log_intact)"
check "rtb: tamper caught" 1 "$(rtb_of tamper_caught)"
check "rtb: truncation blind" 1 "$(rtb_of truncation_blind)"
check "rtb: an anchor catches truncation" 1 "$(rtb_of anchor_catches)"
check "rtb: log records (paper prints 2,000)" 2000 "$(rtb_of records)"
check "rtb: tamper position (paper prints 1,000)" 1000 "$(rtb_of tamper_at)"
check "rtb: shard overspend" 0 "$(rtb_of shard_overspend)"
printf '  %-38s %s\n' "rtb: shard slack, pct" "$(rtb_of shard_slack_pct)"

# C4 bounds a declared price. Two arms over the same drawn costs: a truthful proposer, and one
# that under-declares. The second must be admitted every time and overspend.
price=$(python3 benchmarks/price_declaration.py 2>&1)
price_of() { echo "$price" | awk -v k="price: $1" '$1" "$2 == k {print $3}'; }
check "price: truthful refusals" 321 "$(price_of truthful_refusals)"
check "price: truthful max admitted" 10 "$(price_of truthful_max_admitted)"
check "price: under-declared refusals" 0 "$(price_of liar_refusals)"
check "price: under-declared max admitted" 50 "$(price_of liar_max_admitted)"
check "price: under-declared overspend" 2.52 "$(price_of liar_overspend_ratio)"

horizon=$(python3 benchmarks/horizon_sweep.py --seeds 20 --horizons 120 240 480 2>&1)
check "horizon: domain-runs" 240 "$(echo "$horizon" | count_of 'of [0-9]+')"
check "horizon: breaches" 0 "$(echo "$horizon" | count_of 'breach: [0-9]+')"

rate=$(python3 benchmarks/real_rate.py 2>&1)
check "live pipe: gate sat" False "$(echo "$rate" | grep 'gate SAT' | awk '{print $3}')"
check "live pipe: c2 false" "'C2': False" \
    "$(echo "$rate" | grep -oE "'C2': (True|False)")"
check "live pipe: knew before block" yes "$(echo "$rate" | grep 'gate knew' | awk '{print $NF}')"

ladder=$(python3 benchmarks/ladder_order.py --ticks 120 --seed 7 2>&1)
check "ladder: distinct outcomes" 2 "$(echo "$ladder" | count_of 'distinct outcomes +[0-9]+')"
check "ladder: violations" 0 \
    "$(echo "$ladder" | grep -oE 'violations across orders +[0-9]+' | grep -oE '[0-9]+')"
check "ladder: published commits" 222 \
    "$(echo "$ladder" | grep -A 1 'published order' | tail -1 | grep -oE '[0-9]+')"
check "ladder: best commits" 226 \
    "$(echo "$ladder" | grep -oE '\([0-9]+ commits\)' | grep -oE '[0-9]+' | head -1)"
check "ladder: fixing relations" 2 \
    "$(echo "$ladder" | count_of 'relations that fix the commit total +[0-9]+')"

audit=$(python3 -m analysis.errno_causes 2>&1)
check "errno audit: constants audited" 133 \
    "$(echo "$audit" | count_of '[0-9]+ of [0-9]+ constants')"
check "errno audit: unexplained disagreements" 0 \
    "$(echo "$audit" | count_of '[0-9]+ unexplained disagreements')"

echo "== time =="
# A clock measures age; a commitment judges it. Both forms below hold the measurement fixed and
# move only the commitment, so a verdict that flips cannot have been read off the clock. This is
# the paper's claim about C1 in the form the author first noticed in his own decisions.
timeattr=$(python3 benchmarks/time_attribution.py 2>&1)
check "time: ages judged differently" 4 \
    "$(echo "$timeattr" | count_of '[0-9]+ of [0-9]+ ages judged differently')"
check "time: long acts refused" 3 "$(echo "$timeattr" | count_of '[0-9]+ long acts refused')"
check "time: short acts admitted" 6 "$(echo "$timeattr" | count_of '[0-9]+ short acts admitted')"
check "time: clock held fixed" 1 "$(echo "$timeattr" | grep -c 'only the commitment moved')"

echo "== frame shift =="
fs=$(python3 benchmarks/frame_shift.py 2>&1)
check "frame shift: digest attributed" 158 "$(echo "$fs" | grep 'shifts attributed' | count_of 'digest [0-9]+')"
check "frame shift: epoch attributed" 161 "$(echo "$fs" | grep 'shifts attributed' | count_of 'epoch [0-9]+')"
check "frame shift: errors attributed" 179 "$(echo "$fs" | grep 'errors attributed' | count_of 'digest [0-9]+')"
check "frame shift: window misattributed" 148 "$(echo "$fs" | count_of 'misattributes [0-9]+')"
check "frame shift: seeds" 20 "$(echo "$fs" | count_of 'attribution: [0-9]+ seeds')"
check "frame shift: digest collisions" 3 "$(echo "$fs" | count_of 'last commit\): [0-9]+')"
check "frame shift: digest total" 337 "$(echo "$fs" | grep 'digest total' | count_of 'digest total: [0-9]+')"
check "frame shift: traces" 340 "$(echo "$fs" | grep 'digest total' | count_of 'of [0-9]+ correctly')"
check "frame shift: scheduler epoch" 367 "$(echo "$fs" | grep 'scheduler   epoch' | count_of 'epoch [0-9]+')"
check "frame shift: scheduler digest" 225 "$(echo "$fs" | grep 'scheduler   epoch' | count_of 'digest [0-9]+')"
check "frame shift: agent moves min" 37 "$(echo "$fs" | count_of 'seed: [0-9]+')"
check "frame shift: agent moves max" 65 "$(echo "$fs" | count_of 'to [0-9]+')"

echo "== tool loop =="
tl=$(python3 benchmarks/tool_loop.py 2>&1)
check "tool loop: baseline violations" 26 "$(echo "$tl" | grep 'violations: baseline' | count_of 'baseline [0-9]+')"
check "tool loop: gated violations" 0 "$(echo "$tl" | grep 'violations: baseline' | count_of 'gated [0-9]+')"
check "tool loop: calls baseline" 644 "$(echo "$tl" | grep 'calls made' | count_of 'baseline [0-9]+')"
check "tool loop: calls gated" 240 "$(echo "$tl" | grep 'calls made' | count_of 'gated [0-9]+')"
check "tool loop: model gaps" 12 "$(echo "$tl" | count_of 'refused\): [0-9]+')"
check "tool loop: break-even" 25 "$(echo "$tl" | grep 'gated: break-even' | count_of 'epsilon <= [0-9]+')"

check "adapters" 4 "$(PYTHONPATH="${FRAMEWORK}${PYTHONPATH:+:$PYTHONPATH}" python3 -m gps domains | wc -l)"
cap_out=$(python3 benchmarks/capacity_binds.py --ticks 480 --seed 7 2>&1)
check "C2 binds: domains (C2 is not capacity)" 4 "$(echo "$cap_out" | count_of 'binds +[0-9]+')"
fork_out=$(python3 benchmarks/cofailure_fork.py --seeds 6 7 8 9 10 --ticks 240 2>&1)
check "ladder: C3/C4 fork states" 630 "$(echo "$fork_out" | tail -1 | count_of 'forked: [0-9]+')"
check "ladder: CausalInversion higher" 150 "$(echo "$fork_out" | count_of 'higher 150')"
check "ladder: CausalInversion lower" 0 "$(echo "$fork_out" | count_of 'lower 0, tied 480')"
proj_out=$(python3 benchmarks/operator_projection.py 2>&1)
proj_field() { echo "$proj_out" | sed -n "s/^  $1  //p"; }
check "projection: classes" "10 10 9 8 2" "$(proj_field 'classes at each reserve')"
check "projection: published" "221 221 221 221 228" "$(proj_field 'published at each reserve')"
check "projection: best" "226 226 226 226 228" "$(proj_field 'best at each reserve')"
check "projection: orders at best" "4 4 16 16 40" "$(proj_field 'best orders at each reserve')"
check "projection: best orders put C4 first" 4 \
    "$(proj_field 'reserves where every best order puts C4 first')"
check "projection: price" "38.77 38.77 38.77 38.77 16.96" "$(proj_field 'price at each reserve')"
check "projection: forks" "300 294 285 287 179" "$(proj_field 'forks at each reserve')"
check "projection: CausalInversion higher" "166 166 166 173 0" \
    "$(proj_field 'CausalInversion above AA at each reserve')"
check "projection: CausalInversion lower" "0 0 0 0 1" \
    "$(proj_field 'CausalInversion below AA at each reserve')"
check "projection: below a state-preserving operator" "68 68 68 67 0" \
    "$(proj_field 'projection below a state-preserving operator at each reserve')"
rt_out=$(python3 benchmarks/realtime.py 2>&1)
rt_pair() { echo "$rt_out" | awk -v d="$1" '$1 == d && $3 ~ /^[0-9]+$/ {print $2, $3}'; }
check "realtime: decisions timed" 4400 "$(echo "$rt_out" | grep 'decisions timed' | count_of 'timed +[0-9]+')"
check "realtime: refused" 2156 "$(echo "$rt_out" | grep 'refused, all domains' | count_of 'domains +[0-9]+')"
check "realtime: fail-open harmful" 211 "$(echo "$rt_out" | grep 'break M' | tail -1 | count_of 'M +[0-9]+')"
check "realtime: tau_stale" 2.0 "$(echo "$rt_out" | awk '$1 == "flash_loan" && $2 == "2.0" {print $2; exit}')"
check "realtime: flash_loan" "612 75" "$(rt_pair flash_loan)"
check "realtime: scheduler" "794 136" "$(rt_pair scheduler)"
check "realtime: tcp" "15 0" "$(rt_pair tcp_congestion)"
check "realtime: tool_agent" "735 0" "$(rt_pair tool_agent)"

echo "== second vocabulary =="
http_out=$(python3 benchmarks/vocabulary_http.py 2>&1)
check "http: failure codes classified" 40 "$(echo "$http_out" | count_of 'vocabulary: [0-9]+')"
check "http: unclassified" 0 "$(echo "$http_out" | grep -E '^  residue' | count_of '[0-9]+')"
check "http: adjudicated" 9 "$(echo "$http_out" | count_of 'adjudicated +[0-9]+')"
check "http: conditions" 23 "$(echo "$http_out" | count_of 'conditions +[0-9]+')"
check "http: exclusions" 17 "$(echo "$http_out" | count_of 'exclusions +[0-9]+')"

echo "== anchor =="
anchor_out=$(python3 benchmarks/anchor_check.py 2>&1)
anchor_of() { echo "$anchor_out" | awk -v k="anchor: $1" '$1" "$2 == k {print $NF}'; }
check "anchor: decisions" 400 "$(anchor_of decisions)"
check "anchor: moved" 37 "$(anchor_of moved)"
check "anchor: refused" 37 "$(anchor_of refused)"
check "anchor: stale commits" 0 "$(anchor_of stale)"
check "anchor: false refusals" 0 "$(anchor_of false)"
check "anchor: control admitted" 400 "$(anchor_of control)"

gap_out=$(python3 benchmarks/anchor_vs_model_gap.py 2>&1)
gap_of() { echo "$gap_out" | awk -v k="anchor: $1" '$1" "$2 == k {print $NF}'; }
check "anchor: gaps" 3 "$(gap_of gaps)"
check "anchor: explained" 0 "$(gap_of explained)"
check "anchor: vocabulary" 2 "$(gap_of vocabulary)"
check "anchor: unread" 1 "$(gap_of unread)"
check "anchor: caught" 1 "$(gap_of caught)"

echo "== paper figures =="
# verify_paper.py reads the .tex and compares every printed figure with the code, including
# the routing table. The full run includes the 640-run ablation and takes about eight minutes,
# which is why it used to be opt-in — but a figure nobody checks by default is a figure that
# rots, so full is the default and VERIFY_QUICK=1 is the fast path for iterating.
if [ -f "$FRAMEWORK/benchmarks/verify_paper.py" ]; then
    if [ "${VERIFY_QUICK:-0}" = "1" ]; then vp_args="--quick"; else vp_args=""; fi
    if (cd "$FRAMEWORK" && PYTHONPATH=. python3 benchmarks/verify_paper.py $vp_args \
            > /tmp/verify_paper.log 2>&1); then
        printf '  %-38s %s\n' "figures reproduce" "yes"
    else
        printf '  %-38s %s\n' "figures reproduce" "NO"
        grep -E "MISMATCH|no longer match" /tmp/verify_paper.log | head -5
        failures=$((failures + 1))
    fi
fi

echo "== paper =="
tex="$FRAMEWORK/docs/src/Gated_Predicate_Spaces.tex"
# The build artifact in docs/src is gitignored; the published PDF is docs/. Either will do.
pdf=""
for candidate in "$FRAMEWORK/docs/src/Gated_Predicate_Spaces.pdf" "$FRAMEWORK/docs/Gated_Predicate_Spaces.pdf"; do
    [ -f "$candidate" ] && pdf="$candidate" && break
done
have_paper=0
[ -f "$tex" ] && [ -n "$pdf" ] && have_paper=1
if [ "$have_paper" = 1 ]; then
    # The version is declared once, in pyproject.toml, and every other site derives from it; a
    # literal here would be one more place to edit per release and the easiest to forget. The page
    # count is printed rather than pinned: a pin guards against a truncated build, and the final
    # reference entry is missing from a truncated build and present in every complete one.
    version=$(sed -n 's/^version = "\([0-9]*\.[0-9]*\)\..*/\1/p' "$FRAMEWORK/pyproject.toml" | head -1)
    check "paper: version" "$version" \
        "$(grep -oE 'Version [0-9]+\.[0-9]+' "$tex" | head -1 | grep -oE '[0-9]+\.[0-9]+')"
    # The numbers the paper prints are generated from these pins, so a benchmark that moves and a
    # paper that does not is reported here instead of being noticed by a reader.
    if python3 benchmarks/paper_facts.py --check "$FRAMEWORK/docs/src/facts.tex" > /dev/null 2>&1; then
        printf '  %-38s %s\n' "paper: facts current" ok
    else
        printf '  %-38s %s   EXPECTED %s\n' "paper: facts current" stale "regenerate: paper_facts.py --write"
        failures=$((failures + 1))
    fi
    # The other direction: every number the gate produces must be one the paper states, or be
    # declared as a counter the paper does not print. Without this, a benchmark could move and the
    # paper keep a number nothing produces.
    if python3 benchmarks/paper_facts.py --check-paper "$tex" > /tmp/facts_paper.$$ 2>&1; then
        printf '  %-38s %s\n' "paper: states every gate number" ok
    else
        printf '  %-38s %s\n' "paper: states every gate number" "MISSING"
        sed 's/^/      /' /tmp/facts_paper.$$
        failures=$((failures + 1))
    fi
    rm -f /tmp/facts_paper.$$
    check "paper: complete" "present" \
        "$(pdf_text "$pdf" | grep -qi 'An Introduction to Cybernetics' && echo present || echo absent)"
    printf '  %-38s %s\n' "pages (information)" "$(pdf_pages "$pdf")"
    check "readme: framework" "$version" \
        "$(grep -oE 'v[0-9]+\.[0-9]+' "$FRAMEWORK/README.md" | head -1 | tr -d 'v')"
    check "readme: experiments" "$version" \
        "$(grep -oE 'v[0-9]+\.[0-9]+' "$(pwd)/README.md" | head -1 | tr -d 'v')"
    check "pdf: header" "$version" \
        "$(pdf_text "$pdf" | grep -oE 'v[0-9]+\.[0-9]+' | head -1 | tr -d 'v')"
else
    printf '  %-38s %s\n' "paper checks" "skipped (need .tex and a PDF under $FRAMEWORK/docs)"
fi
if [ -f "$FRAMEWORK/docs/src/Gated_Predicate_Spaces.log" ]; then
    check "overfull boxes" 0 \
        "$(grep -c '^Overfull' "$FRAMEWORK/docs/src/Gated_Predicate_Spaces.log")"
fi
if [ -f "$tex" ]; then
    # A hardcoded section number rots when a section is inserted; a \\ref cannot.
    check "paper: literal section refs" 0 "$(grep -cE 'Section[~ ][0-9]' "$tex")"
    check "paper: dangling refs" 0 "$(python3 - "$tex" <<'PYEOF'
import re, sys
text = open(sys.argv[1]).read()
labels = set(re.findall(r"\\label\{([^}]+)\}", text))
refs = re.findall(r"\\(?:ref|eqref)\{([^}]+)\}", text)
print(len([r for r in refs if r not in labels]))
PYEOF
)"
fi

echo
if [ "$failures" -ne 0 ]; then
    echo "$failures count(s) moved; the paper or the code is stale"
elif [ "$have_framework" -eq 0 ] || [ "$have_paper" -eq 0 ]; then
    echo "every check that ran agrees, but this was a partial run:"
    [ "$have_framework" -eq 0 ] && echo "  skipped the framework suite: no checkout at $FRAMEWORK"
    [ "$have_paper" -eq 0 ] && echo "  skipped the paper checks: no .tex and PDF under $FRAMEWORK/docs"
    echo "  clone https://github.com/blackalbino01/Gated-Predicate-Spaces beside this directory"
    echo "  and run again for the full set"
else
    echo "all counts match the paper"
fi
exit "$failures"
