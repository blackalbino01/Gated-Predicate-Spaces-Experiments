"""The second-vocabulary experiment: the partition must be total over HTTP failures."""

from __future__ import annotations

import re

from benchmarks.vocabulary_http import (
    ADJUDICATED,
    CONDITIONS,
    EXCLUSIONS,
    MAP,
    counts,
    partition,
    residue,
    unknown,
    universe,
)


def test_every_failure_code_is_classified():
    """The falsifier. More than two unclassified constants falsifies the generality claim."""
    assert residue() == []


def test_the_map_covers_the_stdlib_and_nothing_else():
    assert set(MAP) == set(universe())


def test_no_code_is_classified_twice_or_into_an_unknown_bucket():
    seen: set[int] = set()
    for code, (bucket, _reason) in MAP.items():
        assert bucket in CONDITIONS + EXCLUSIONS, f"{code} in unknown bucket {bucket}"
        assert code not in seen, f"{code} classified twice"
        seen.add(code)


def test_every_classification_states_a_mechanism():
    for code, (_bucket, reason) in MAP.items():
        assert reason.strip(), f"{code} has no reason"
        assert len(reason.split()) >= 3, f"{code} reason is a label, not a mechanism"


def test_the_counts_are_the_ones_reported():
    c = counts()
    assert sum(c.values()) == 40
    assert sum(c[b] for b in CONDITIONS) == 23
    assert sum(c[b] for b in EXCLUSIONS) == 17


def test_the_partition_is_total_and_disjoint():
    buckets = partition()
    assert sum(len(v) for v in buckets.values()) == 40
    assert sorted(sum(buckets.values(), [])) == sorted(universe())


def test_adjudicated_codes_name_a_real_alternative():
    for code, alternative in ADJUDICATED.items():
        assert code in MAP, f"{code} is adjudicated but not classified"
        named = re.match(r"(C[1-5]|PRECONDITION|WORLD_FAULT|OBSOLETE)", alternative)
        assert named, f"{code} alternative names no bucket: {alternative}"
        assert named.group(1) != MAP[code][0], f"{code} alternative repeats its assignment"


def test_the_budget_bucket_is_the_thin_one():
    """C4 is the thinnest bucket in both vocabularies; this records it rather than hiding it."""
    c = counts()
    assert c["C4"] <= 2
    assert len([k for k in ADJUDICATED if MAP[k][0] == "C4"]) == len(
        [k for k in MAP if MAP[k][0] == "C4"]
    ), "every C4 member is also readable as another bucket"
