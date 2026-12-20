#!/usr/bin/env python3
"""Coverage of the errno classification, measured by reproducing the constants.

`analysis/errno_map.py` puts every POSIX error in a bucket. A classification is a claim about
the world, and the way to test it is to make the world produce each error and see whether the
bucket matches what the scenario was: a permission refusal should be C3, a non-blocking retry
should be C2, an interruption should be C5.

Each witness below provokes one constant with a real syscall and records the bucket the map
assigns. The report is coverage, not a verdict: how many constants have a witness in this
environment, and which buckets are left without one. A bucket with no witness is not a
refutation, it is an unmeasured region, and it is named as such.

    python benchmarks/errno_witnesses.py
"""

from __future__ import annotations

import errno
import os
import resource
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.errno_map import BUCKETS  # noqa: E402

LOOKUP = {name: bucket for bucket, names in BUCKETS.items() for name in names}


def _write_readonly(tmp: Path) -> None:
    path = tmp / "readonly"
    path.write_text("x")
    os.chmod(path, 0o444)
    with open(path, "w", encoding="utf-8"):
        pass


def _mkdir_existing(tmp: Path) -> None:
    (tmp / "exists").mkdir()
    (tmp / "exists").mkdir()


def _open_dir_for_write(tmp: Path) -> None:
    (tmp / "adir").mkdir()
    with open(tmp / "adir", "w", encoding="utf-8"):
        pass


def _not_a_directory(tmp: Path) -> None:
    (tmp / "plain").write_text("x")
    with open(tmp / "plain" / "below", "w", encoding="utf-8"):
        pass


def _remove_nonempty(tmp: Path) -> None:
    directory = tmp / "full"
    directory.mkdir()
    (directory / "child").write_text("x")
    os.rmdir(directory)


def _symlink_loop(tmp: Path) -> None:
    (tmp / "loop").symlink_to(tmp / "loop")
    with open(tmp / "loop", "r", encoding="utf-8"):
        pass


def _name_too_long(tmp: Path) -> None:
    with open(tmp / ("n" * 300), "w", encoding="utf-8"):
        pass


def _bad_seek(tmp: Path) -> None:
    target = tmp / "seekable"
    target.write_text("payload")
    with open(target, "rb") as handle:
        os.lseek(handle.fileno(), -1, os.SEEK_SET)


def _bad_descriptor(tmp: Path) -> None:
    del tmp
    os.read(9999, 1)


def _would_block(tmp: Path) -> None:
    del tmp
    read_fd, write_fd = os.pipe()
    os.set_blocking(read_fd, False)
    try:
        os.read(read_fd, 1)
    finally:
        os.close(read_fd)
        os.close(write_fd)


def _broken_pipe(tmp: Path) -> None:
    del tmp
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    try:
        os.write(write_fd, b"x" * 4096)
    finally:
        os.close(write_fd)


def _rlimit_child(body: str, resource_name: str, value: int) -> int | None:
    """Run `body` in a child with a resource limit, and return the errno it reported."""
    script = (
        "import os, resource, signal, sys\n"
        f"resource.setrlimit(resource.{resource_name}, ({value}, {value}))\n"
        "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
        "try:\n"
        f"    {body}\n"
        "except OSError as exc:\n"
        "    sys.exit(exc.errno)\n"
        "sys.exit(0)\n"
    )
    run = subprocess.run([sys.executable, "-c", script], capture_output=True, check=False)
    return run.returncode or None


def _file_too_big(tmp: Path) -> int | None:
    target = tmp / "big"
    return _rlimit_child(
        f"f = open({str(target)!r}, 'wb')\n"
        "    f.write(b'x' * 4096)\n"
        "    f.flush()\n"
        "    os.fsync(f.fileno())",
        "RLIMIT_FSIZE", 64,
    )


def _too_many_files(tmp: Path) -> int | None:
    del tmp
    return _rlimit_child(
        "fds = []\n"
        "    for _ in range(64):\n"
        "        fds.append(os.open(os.devnull, os.O_RDONLY))",
        "RLIMIT_NOFILE", 8,
    )


#: (constant, bucket the scenario implies, witness)
WITNESSES: list[tuple[str, str, Callable[[Path], object]]] = [
    ("ENOENT", "C3", lambda tmp: open(tmp / "missing", "r", encoding="utf-8").read()),
    ("EACCES", "C3", _write_readonly),
    ("EEXIST", "C3", _mkdir_existing),
    ("EISDIR", "C3", _open_dir_for_write),
    ("ENOTDIR", "C3", _not_a_directory),
    ("ENOTEMPTY", "C3", _remove_nonempty),
    ("ELOOP", "C3", _symlink_loop),
    ("ENAMETOOLONG", "C3", _name_too_long),
    ("EINVAL", "PRECONDITION", _bad_seek),
    ("EBADF", "PRECONDITION", _bad_descriptor),
    ("EAGAIN", "C2", _would_block),
    ("EPIPE", "C1", _broken_pipe),
    ("EFBIG", "C3", _file_too_big),
    ("EMFILE", "C3", _too_many_files),
]


def main() -> int:
    print(f"\n{'constant':<14}{'scenario':<14}{'map says':<12}{'obtained':<10}{'verdict'}")
    print("-" * 66)
    witnessed: set[str] = set()
    buckets_hit: set[str] = set()
    wrong = 0
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for constant, scenario_bucket, witness in WITNESSES:
            work = base / constant
            work.mkdir()
            obtained: object
            try:
                result = witness(work)
                obtained = result if isinstance(result, int) else None
            except OSError as exc:
                obtained = exc.errno
            except Exception as exc:  # noqa: BLE001 - a witness that breaks is data
                obtained = type(exc).__name__

            name = errno.errorcode.get(obtained, str(obtained)) if isinstance(obtained, int) else str(obtained)
            mapped = LOOKUP.get(constant, "-")
            if obtained == getattr(errno, constant, None):
                witnessed.add(constant)
                buckets_hit.add(scenario_bucket)
                verdict = "ok" if mapped == scenario_bucket else f"map says {mapped}"
                if mapped != scenario_bucket:
                    wrong += 1
            else:
                verdict = "not reproducible here"
            print(f"{constant:<14}{scenario_bucket:<14}{mapped:<12}{name:<10}{verdict}")

    total = sum(len(bucket) for bucket in BUCKETS.values())
    print("-" * 66)
    print(f"{len(witnessed)} of {total} constants witnessed in this environment")
    print(f"buckets with a witness: {', '.join(sorted(buckets_hit))}")
    missing = sorted(set(BUCKETS) - buckets_hit)
    print(f"buckets with no witness here: {', '.join(missing) if missing else 'none'}")
    print("  C5 has no witness from CPython: PEP 475 retries a syscall after a signal handler\n"
          "  returns, so EINTR is masked by the runtime. The constant is real; this runtime\n"
          "  will not produce it.")
    if "C4" in missing:
        print("  C4 is ETIMEDOUT, which needs a network timeout; the z3 oracle covers C4 by "
              "budget instead, and this environment has no network.")
    return 0 if wrong == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
