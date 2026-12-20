"""Does the five-condition partition survive a second vocabulary?

PRE-REGISTRATION. Written before the mapping, and not edited afterwards.

Universe. Failure responses only: every 4xx and 5xx member of ``http.HTTPStatus``, which
carries the IANA registry. 1xx, 2xx and 3xx are not failures and are out of the universe by
construction. The enumeration comes from the standard library, so this vocabulary was not
chosen here.

Buckets. The five conditions and the three exclusions of the errno map, with the same
criteria:

  C1            the evidence about the resource is stale, or the act must be preceded by a
                re-read
  C2            the rate of arriving work exceeds the rate the system can serve
  C3            the act would leave the invariant region: bound, capacity, policy, or an
                absent target
  C4            the act exceeded the time or effort budget allotted to it, whichever party
                set that budget
  C5            the act cannot be applied atomically: a lock, or a dependency that did not
                commit
  PRECONDITION  the request is malformed or unsupported, so no proposal exists
  WORLD_FAULT   the substrate failed: upstream, gateway, or server-internal processing
  OBSOLETE      the code carries no operational semantics

Falsifier, written before the mapping. A code that fits none of the five conditions and
none of the three exclusions is residue. The errno map has zero residue over 133 constants.
If this vocabulary leaves more than two constants unclassified, the partition is an artifact
of errno and the framework's generality claim fails.

Rule for ambiguity. Where two buckets both fit, the code is assigned by mechanism (what made
the act fail) rather than by which party reports it, and the case is listed in ADJUDICATED
with the alternative reading. Bending a criterion to avoid residue is the failure this
pre-registration exists to prevent.
"""

from __future__ import annotations

from http import HTTPStatus

CONDITIONS = ("C1", "C2", "C3", "C4", "C5")
EXCLUSIONS = ("PRECONDITION", "WORLD_FAULT", "OBSOLETE")

#: code -> (bucket, reason). The reason states the mechanism, not the phrasing of the RFC.
MAP: dict[int, tuple[str, str]] = {
    400: ("PRECONDITION", "malformed syntax; no proposal can be formed"),
    401: ("C3", "no valid credentials; authority is part of the region"),
    402: ("OBSOLETE", "reserved since RFC 2068; no operational semantics"),
    403: ("C3", "policy forbids the act"),
    404: ("C3", "target lies outside the region"),
    405: ("PRECONDITION", "method unsupported for this target"),
    406: ("PRECONDITION", "the representation asked for cannot be produced as specified"),
    407: ("C3", "proxy authority required"),
    408: ("C4", "the client exceeded the wait budget the server allotted"),
    409: ("C1", "the act was computed against a state that has since changed"),
    410: ("C3", "target permanently outside the region"),
    411: ("PRECONDITION", "framing incomplete; no proposal can be formed"),
    412: ("C1", "the conditional evidence no longer holds"),
    413: ("C3", "payload exceeds the server's capacity"),
    414: ("C3", "request line exceeds capacity"),
    415: ("PRECONDITION", "representation unsupported; the body cannot be interpreted"),
    416: ("C3", "the requested interval lies outside the object"),
    417: ("PRECONDITION", "the stated expectation cannot be met"),
    418: ("OBSOLETE", "joke code (RFC 2324); no operational semantics"),
    421: ("PRECONDITION", "request directed at an authority that cannot serve it"),
    422: ("C3", "content well-formed but violates the resource's rules"),
    423: ("C5", "resource locked against concurrent commit"),
    424: ("C5", "a prerequisite act did not commit"),
    425: ("C1", "the exchange is too fresh to be trusted against replay"),
    426: ("PRECONDITION", "protocol upgrade required before the act is meaningful"),
    428: ("C1", "the client supplied no freshness evidence"),
    429: ("C2", "arriving rate exceeds service rate"),
    431: ("C3", "header block exceeds capacity"),
    451: ("C3", "legal policy forbids the act"),
    500: ("WORLD_FAULT", "server-internal failure; the substrate faulted, not the request"),
    501: ("PRECONDITION", "method not implemented at all"),
    502: ("WORLD_FAULT", "upstream returned an unusable response"),
    503: ("C2", "temporarily unable to serve: overload or maintenance"),
    504: ("C4", "upstream exceeded the gateway's wait budget"),
    505: ("PRECONDITION", "protocol version unsupported"),
    506: ("WORLD_FAULT", "negotiation misconfigured inside the server"),
    507: ("C3", "storage capacity exhausted"),
    508: ("WORLD_FAULT", "processing loop detected in the chain"),
    510: ("OBSOLETE", "experimental extension (RFC 2774); no deployment"),
    511: ("C3", "network authority required"),
}

#: Codes where two buckets fit. The alternative is recorded, not discarded.
ADJUDICATED: dict[int, str] = {
    408: "C1 (the exchange's observation window closed)",
    409: "C3 (the post-state would violate the invariant as it now stands)",
    421: "WORLD_FAULT (the connection reached the wrong substrate)",
    503: "WORLD_FAULT (maintenance rather than load)",
    504: "WORLD_FAULT (the upstream is at fault, not the budget)",
    508: "C3 (the loop is a boundary the act cannot leave)",
    418: "C3 (a permanent policy refusal, if the code were taken seriously)",
    402: "C3 (a payment boundary, if the code carried semantics)",
    510: "PRECONDITION (an unmet extension requirement, if it were deployed)",
}


def universe() -> dict[int, str]:
    """The failure vocabulary, taken from the standard library rather than typed by hand."""
    return {s.value: s.name for s in HTTPStatus if 400 <= s.value < 600}


def partition() -> dict[str, list[int]]:
    buckets: dict[str, list[int]] = {b: [] for b in CONDITIONS + EXCLUSIONS}
    for code, (bucket, _reason) in MAP.items():
        buckets[bucket].append(code)
    return {b: sorted(codes) for b, codes in buckets.items()}


def sensitivity() -> dict[str, tuple[int, int]]:
    """Per-bucket range over all 2**n flips of the adjudicated codes to their alternative.

    Residue stays zero under every flip, because each alternative is itself one of the eight
    buckets. What moves is the distribution, and the width of the range is the honest
    uncertainty in the counts.
    """
    from itertools import product

    base = {b: 0 for b in CONDITIONS + EXCLUSIONS}
    for bucket, _reason in MAP.values():
        base[bucket] += 1
    alternatives = {code: alt.split()[0] for code, alt in ADJUDICATED.items()}

    lo, hi = dict(base), dict(base)
    for flip in product((0, 1), repeat=len(alternatives)):
        c = dict(base)
        for use_alternative, (code, alt) in zip(flip, alternatives.items()):
            if use_alternative:
                c[MAP[code][0]] -= 1
                c[alt] += 1
        for bucket, n in c.items():
            lo[bucket] = min(lo[bucket], n)
            hi[bucket] = max(hi[bucket], n)
    return {b: (lo[b], hi[b]) for b in lo}


def residue() -> list[int]:
    return sorted(set(universe()) - set(MAP))


def unknown() -> list[int]:
    return sorted(set(MAP) - set(universe()))


def counts() -> dict[str, int]:
    return {b: len(c) for b, c in partition().items()}


def report() -> str:
    total = len(universe())
    c = counts()
    lines = [
        f"HTTP failure vocabulary: {total} codes (4xx and 5xx of http.HTTPStatus)",
        "",
        f"  {'bucket':<14}{'codes':>6}",
        "  " + "-" * 20,
    ]
    ranges = sensitivity()
    for bucket in CONDITIONS + EXCLUSIONS:
        lo, hi = ranges[bucket]
        span = f"{lo}-{hi}" if lo != hi else ""
        lines.append(f"  {bucket:<14}{c[bucket]:>6}   {span:>5}")
    lines += [
        "  " + "-" * 20,
        f"  {'total':<14}{sum(c.values()):>6}",
        f"  {'residue':<14}{len(residue()):>6}",
        "",
        f"  conditions   {sum(c[b] for b in CONDITIONS)} of {total}",
        f"  exclusions   {sum(c[b] for b in EXCLUSIONS)} of {total}",
        f"  adjudicated  {len(ADJUDICATED)} codes where a second bucket also fits",
        f"  ranges       over all 2**{len(ADJUDICATED)} adjudication flips; residue stays zero",
    ]
    return "\n".join(lines)


def main() -> int:
    print(report())
    left = residue()
    if left:
        print(f"\nRESIDUE: {left}")
        print("More than two unclassified constants falsifies the generality claim.")
        return 1
    print("\nZero residue: every failure code fits one of the eight buckets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
