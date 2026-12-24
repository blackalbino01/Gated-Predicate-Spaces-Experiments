"""Does the partition survive a third vocabulary, and does the distribution?

PRE-REGISTRATION. Written before the mapping, and not edited afterwards.

Universe. Every ``EAI_*`` constant the running interpreter's ``socket`` module exposes: the
name-resolution failures of ``getaddrinfo``. The enumeration comes from the standard library, so
this vocabulary was not chosen here, and the platform that runs the test decides the universe.
Twelve constants on glibc. The previous two vocabularies were chosen by the operating system and
by the IETF; this one was chosen by neither, which is the point of adding it.

Buckets. The eight categories of the errno map, with the same criteria, and one rule that keeps
this map from being an invention: **every constant is assigned by the mechanism that made the
call fail, following the errno constant that names the same mechanism.** A resolver failure that
means "this address family is unsupported" is ``EAFNOSUPPORT`` by another name, and the errno map
already placed that in ``C3``; a resolver failure that means "retry later" is ``EAGAIN``, placed
in ``C2``; a malformed flag is ``EINVAL``, placed in ``PRECONDITION``. Where the analogy is
contested, the alternative is recorded in ``ADJUDICATED`` rather than hidden.

Falsifier, written before the mapping. Residue above zero falsifies the partition claim for this
vocabulary, as it would for any other. A second falsifier is specific to a vocabulary this small:
if the distribution over buckets is stable under every reading of the adjudicated constants, the
third vocabulary adds nothing the first two did not already show. If it is unstable, the paper's
existing sentence is what survives: the partition transfers and the distribution does not.

Rule for ambiguity. Assigned by mechanism; the alternative reading is listed. Bending a criterion
to avoid residue is the failure this pre-registration exists to prevent.

Names. The table uses the errno map's exclusion names (``PRECONDITION``, ``WORLD_FAULT``,
``OBSOLETE``) so the three tables read alike. The JSON that ``gps vocabulary`` audits is written in
the framework's names (``precondition``, ``substrate``, ``obsolete``), because those are the names
the paper prints.
"""

from __future__ import annotations

import socket

CONDITIONS = ("C1", "C2", "C3", "C4", "C5")
EXCLUSIONS = ("PRECONDITION", "WORLD_FAULT", "OBSOLETE")

#: name -> (bucket, reason). The reason names the mechanism and the errno constant it shares.
MAP: dict[str, tuple[str, str]] = {
    "EAI_ADDRFAMILY": ("C3", "no address of the requested family for this name, as EAFNOSUPPORT"),
    "EAI_AGAIN": ("C2", "the resolver cannot serve at the rate asked; retry, as EAGAIN"),
    "EAI_BADFLAGS": ("PRECONDITION", "ai_flags malformed; no proposal can be formed, as EINVAL"),
    "EAI_FAIL": ("WORLD_FAULT", "non-recoverable resolver failure; the substrate faulted"),
    "EAI_FAMILY": ("C3", "ai_family unsupported for this name, as EAFNOSUPPORT"),
    "EAI_MEMORY": ("C3", "allocating the answer failed; obligation exceeds capacity, as ENOMEM"),
    "EAI_NODATA": ("C3", "the name has no address records; absent target, as ENODATA"),
    "EAI_NONAME": ("C3", "name or service unknown; absent target, as ENOENT"),
    "EAI_OVERFLOW": ("C3", "the caller's answer buffer is too small; a bound, as EOVERFLOW"),
    "EAI_SERVICE": ("C3", "service unsupported for this socket type, as EPROTONOSUPPORT"),
    "EAI_SOCKTYPE": ("C3", "socket type unsupported, as ESOCKTNOSUPPORT"),
    "EAI_SYSTEM": ("WORLD_FAULT", "the resolver deferred to errno; the substrate reported it"),
}

#: Constants where two buckets fit. The alternative is recorded, not discarded.
ADJUDICATED: dict[str, str] = {
    "EAI_ADDRFAMILY": "PRECONDITION (the request names a family the resolver cannot serve)",
    "EAI_AGAIN": "C4 (the caller's resolution budget expired)",
    "EAI_FAMILY": "PRECONDITION (the request names a family the resolver cannot serve)",
    "EAI_MEMORY": "WORLD_FAULT (the failure is in the resolver's substrate, not the caller's bound)",
    "EAI_OVERFLOW": "PRECONDITION (the caller's buffer, not the system's capacity)",
    "EAI_SERVICE": "PRECONDITION (the request names a service the socket type cannot carry)",
    "EAI_SOCKTYPE": "PRECONDITION (the request names a socket type the resolver cannot serve)",
}


def universe() -> dict[str, int]:
    """The failure vocabulary, taken from the standard library rather than typed by hand."""
    return {name: getattr(socket, name) for name in dir(socket) if name.startswith("EAI_")}


def absent_here() -> list[str]:
    """Constants named in the table that this platform does not define."""
    return sorted(set(MAP) - set(universe()))


def unclassified() -> list[str]:
    """Constants this platform exposes that the table does not classify."""
    return sorted(set(universe()) - set(MAP))


def partition() -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = {b: [] for b in CONDITIONS + EXCLUSIONS}
    for name, (bucket, _reason) in MAP.items():
        buckets[bucket].append(name)
    return {b: sorted(names) for b, names in buckets.items()}


def sensitivity() -> dict[str, tuple[int, int]]:
    """Per-bucket range over all 2**7 readings of the adjudicated constants."""
    from itertools import product

    base = {b: 0 for b in CONDITIONS + EXCLUSIONS}
    for bucket, _reason in MAP.values():
        base[bucket] += 1
    alternatives = {name: alt.split()[0] for name, alt in ADJUDICATED.items()}

    lo, hi = dict(base), dict(base)
    for flip in product((0, 1), repeat=len(alternatives)):
        counts = dict(base)
        for (name, alt), on in zip(alternatives.items(), flip):
            if on:
                counts[MAP[name][0]] -= 1
                counts[alt] += 1
        for bucket in counts:
            lo[bucket] = min(lo[bucket], counts[bucket])
            hi[bucket] = max(hi[bucket], counts[bucket])
    return {b: (lo[b], hi[b]) for b in base}


#: The experiments' exclusion names, in the framework's spelling.
AUDITOR_NAMES = {"PRECONDITION": "precondition", "WORLD_FAULT": "substrate", "OBSOLETE": "obsolete"}


def rows() -> list[dict[str, object]]:
    """The table as the auditor reads it: what ``gps vocabulary`` is pointed at."""
    return [
        {
            "code": name,
            "bucket": AUDITOR_NAMES.get(bucket, bucket),
            "reason": reason,
            "also": (AUDITOR_NAMES.get(ADJUDICATED[name].split()[0], ADJUDICATED[name].split()[0]),)
            if name in ADJUDICATED
            else (),
        }
        for name, (bucket, reason) in sorted(MAP.items())
    ]


def report() -> str:
    total = len(MAP)
    lines = [f"EAI constants classified: {total}", ""]
    for bucket, names in partition().items():
        lines.append(f"  {bucket:<13} {len(names):>3}  {100.0 * len(names) / total:5.1f}%")
    lines.append("")
    lines.append(f"  residue        {len(unclassified())}")
    lines.append(f"  adjudicated    {len(ADJUDICATED)}")
    for bucket, (low, high) in sensitivity().items():
        if low != high:
            lines.append(f"  {bucket:<13} {low}-{high} under the adjudications")
    return "\n".join(lines)


if __name__ == "__main__":
    import json
    import sys

    if "--json" in sys.argv:
        print(json.dumps(rows(), indent=2))
    else:
        print(report())
