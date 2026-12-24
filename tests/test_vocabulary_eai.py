"""The third-vocabulary experiment: the partition must be total over resolver failures too.

This one also asks the question the paper's sentence turns on. The partition claim is that every
failure lands in a bucket with a reason. The distribution claim is that the shares are stable.
For a vocabulary this small and this adjudicated, the second fails and the first holds, and the
test records both rather than reporting the one that survives.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from benchmarks.vocabulary_eai import (
    ADJUDICATED,
    CONDITIONS,
    EXCLUSIONS,
    MAP,
    absent_here,
    partition,
    rows,
    sensitivity,
    unclassified,
    universe,
)

JSON = Path(__file__).resolve().parents[1] / "vocabulary" / "eai.json"


def test_every_resolver_failure_this_platform_exposes_is_classified():
    """The falsifier. Any unclassified constant falsifies the partition claim here."""
    assert unclassified() == []


def test_the_table_covers_the_stdlib_and_nothing_else():
    assert absent_here() == []
    assert set(MAP) == set(universe())


def test_no_code_is_classified_twice_or_into_an_unknown_bucket():
    seen: set[str] = set()
    for code, (bucket, _reason) in MAP.items():
        assert bucket in CONDITIONS + EXCLUSIONS, f"{code} in unknown bucket {bucket}"
        assert code not in seen, f"{code} classified twice"
        seen.add(code)


def test_every_classification_states_a_mechanism():
    for code, (_bucket, reason) in MAP.items():
        assert reason.strip(), f"{code} has no reason"
        assert len(reason.split()) >= 3, f"{code} reason is a label, not a mechanism"


def test_the_counts_are_the_ones_reported():
    buckets = partition()
    assert len(MAP) == 12
    assert len(buckets["C3"]) == 8
    assert len(buckets["C2"]) == 1
    assert len(buckets["PRECONDITION"]) == 1
    assert len(buckets["WORLD_FAULT"]) == 2
    assert sum(len(v) for v in buckets.values()) == 12


def test_the_partition_is_total_and_disjoint():
    buckets = partition()
    assert sorted(sum(buckets.values(), [])) == sorted(universe())


def test_adjudicated_codes_name_a_real_alternative():
    for code, alternative in ADJUDICATED.items():
        assert code in MAP, f"{code} is adjudicated but not classified"
        named = re.match(r"(C[1-5]|PRECONDITION|WORLD_FAULT|OBSOLETE)", alternative)
        assert named, f"{code} alternative names no bucket: {alternative}"
        assert named.group(1) != MAP[code][0], f"{code} alternative repeats its assignment"


def test_the_distribution_is_not_stable_and_the_partition_is():
    """The finding this vocabulary adds: seven adjudications move C3 between 2 and 8."""
    spread = sensitivity()
    assert spread["C3"] == (2, 8), spread["C3"]
    assert spread["PRECONDITION"] == (1, 6), spread["PRECONDITION"]
    for bucket in CONDITIONS + EXCLUSIONS:
        assert spread[bucket][0] >= 0, f"{bucket} goes negative under some reading"


def test_the_committed_json_is_the_table():
    """The one command audits the file, so the file must be the table and not a copy of it."""
    committed = json.loads(JSON.read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(rows())), "regenerate: python benchmarks/vocabulary_eai.py --json"


def test_the_framework_auditor_accepts_the_committed_file():
    """The one command's verdict, asserted from the suite as well as from the gate."""
    from gps.vocabulary import Entry, audit

    committed = json.loads(JSON.read_text(encoding="utf-8"))
    report = audit(Entry(**row) for row in committed)
    assert report.ok, (report.residue, report.unclassified, report.unexplained)
    assert report.total == 12
    assert len(report.adjudicated) == 7
