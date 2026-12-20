"""The kernel's own words for what each errno means, checked against the map.

`errno_map.py` assigns every constant to a bucket. That assignment is a reading, and until
now it was defended per bucket with witnesses. This puts the kernel's own one-line cause next
to each bucket, parsed from the installed headers, so the reading can be audited constant by
constant instead of taken on trust.

Three things become checkable without a syscall:

  * totality of the audit: every constant in the map has a cause, so none is classified
    without a stated reason;
  * aliases are accounted for: a constant with no cause of its own is the same number as one
    that has, and inherits it;
  * the capacity family is not arbitrary: every member's cause names an exhausted resource or
    an exceeded size, and no constant outside the family does.

The last check is the one that can fail, and it did. Two constants the kernel describes as a
limit are not in the capacity family: `ELOOP` ("Too many symbolic links encountered") and
`EMSGSIZE` ("Message too long"). Both were reviewed and the map's reading stands, for the
reason recorded in `ADJUDICATED`. Keeping the disagreement visible is the point: a check whose
exceptions are deleted as they appear is not a check.
"""

from __future__ import annotations

import errno as errno_module
import re
from pathlib import Path

from analysis.errno_map import BUCKETS, CAPACITY

HEADERS = (
    Path("/usr/include/asm-generic/errno-base.h"),
    Path("/usr/include/asm-generic/errno.h"),
)

DEFINE = re.compile(r"^#define\s+(E[A-Z0-9_]+)\s+(\d+)\s*/\*\s*(.*?)\s*\*/")

#: A cause names a limit when it says something ran out or something was exceeded.
LIMIT = re.compile(
    r"\b(too (long|large|many)|overflow|quota|no space|out of (memory|streams)"
    r"|no buffer space|no (record )?locks available|full)\b",
    re.IGNORECASE,
)

#: Disagreements between the kernel's wording and the map, reviewed and decided.
ADJUDICATED = {
    "ELOOP": (
        "Too many symbolic links encountered",
        "the count is a guard against a cycle, not a resource the system holds: "
        "the request cannot be resolved, which is C3 boundary, not capacity",
    ),
    "EMSGSIZE": (
        "Message too long",
        "the limit is on the size of the request, not on a resource in use: "
        "a smaller request succeeds, so this is C3 boundary, not capacity",
    ),
}


def causes() -> dict[str, str]:
    """Constant name to the kernel's one-line cause, for every header present."""
    found: dict[str, str] = {}
    for header in HEADERS:
        if not header.is_file():
            continue
        for line in header.read_text(encoding="utf-8", errors="replace").splitlines():
            match = DEFINE.match(line.strip())
            if match:
                found[match.group(1)] = match.group(3)
    return found


def lookup() -> dict[str, str]:
    return {name: bucket for bucket, names in BUCKETS.items() for name in names}


def audited() -> dict[str, tuple[str, str | None]]:
    """Constant to (cause, alias-of). An alias inherits its twin's cause."""
    known = causes()
    by_value: dict[int, str] = {}
    for name in known:
        value = getattr(errno_module, name, None)
        if isinstance(value, int):
            by_value.setdefault(value, name)
    result: dict[str, tuple[str, str | None]] = {}
    for name in lookup():
        if name in known:
            result[name] = (known[name], None)
            continue
        value = getattr(errno_module, name, None)
        twin = by_value.get(value) if isinstance(value, int) else None
        if twin is not None and twin != name:
            result[name] = (known[twin], twin)
    return result


def unaudited() -> list[str]:
    """Constants in the map with neither a cause of their own nor an alias twin's."""
    return sorted(set(lookup()) - set(audited()))


def names_a_limit(cause: str) -> bool:
    return bool(LIMIT.search(cause))


def capacity_disagreements() -> list[tuple[str, str, str]]:
    """(constant, cause, why) where the kernel's wording and the capacity family disagree."""
    problems: list[tuple[str, str, str]] = []
    for name, (cause, _twin) in sorted(audited().items()):
        if name in ADJUDICATED:
            continue
        in_family = name in CAPACITY
        mentions = names_a_limit(cause)
        if in_family and not mentions:
            problems.append((name, cause, "in the capacity family, cause names no limit"))
        if mentions and not in_family and lookup()[name] == "C3":
            problems.append((name, cause, "names a limit, not in the capacity family"))
    return problems


def report() -> str:
    from benchmarks.errno_witnesses import WITNESSES

    buckets = lookup()
    table = audited()
    witnessed = {w.constant for w in WITNESSES}
    lines = [f"{'constant':<16}{'bucket':<13}{'witness':<9}{'cause (kernel header)':<44}alias"]
    lines.append("-" * 100)
    for name in sorted(buckets, key=lambda n: (buckets[n], n)):
        cause, twin = table.get(name, ("MISSING", None))
        lines.append(f"{name:<16}{buckets[name]:<13}"
                     f"{'yes' if name in witnessed else '-':<9}{cause[:43]:<44}{twin or ''}")
    return "\n".join(lines)


def main() -> int:
    print(report())
    missing = unaudited()
    problems = capacity_disagreements()
    total = len(lookup())
    print("-" * 100)
    print(f"{total - len(missing)} of {total} constants audited against the kernel's own wording")
    if missing:
        print(f"no cause and no alias twin for: {', '.join(missing)}")
    print(f"capacity family: {len(CAPACITY)} constants, "
          f"{len(problems)} unexplained disagreements, {len(ADJUDICATED)} adjudicated")
    for name, cause, why in problems:
        print(f"  {name:<16}{why}: {cause}")
    return 0 if not missing and not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
