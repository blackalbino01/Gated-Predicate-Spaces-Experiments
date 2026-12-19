"""The kernel's permission check as an authority oracle.

    PREREGISTRATION (written before the oracle existed; unchanged since)

    `gps/analysis/errno_map.py` classifies `EACCES`, `EPERM` and `EROFS` as `C3`, reading
    authority as an invariant: a write is admissible only if the state permits it. This tests
    that reading against the kernel that produces those codes.

    PREDICTIONS

    1. For a non-root process, writing to a file raises `PermissionError` exactly when the
       mode lacks the owner write bit. Modes `0o644`, `0o600`, `0o444`, `0o244`, `0o400`.
    2. Reading raises `PermissionError` exactly when the mode lacks the owner read bit.
    3. As root, prediction 1 fails for every mode, because root bypasses the check. The test
       must *skip* rather than pass silently: a skipped check reported as a pass is the failure
       mode this project exists to avoid.
    4. The kernel's answer depends only on the mode, not on the file's content or size.

    FALSIFIER

    Any mode where the gate's authority predicate and the kernel's answer disagree, at
    `euid != 0`.

    RESULT

    Confirmed. `tests/test_permissions_conformance.py`, at `euid != 0`.

    - P1: the gate and the kernel agree on write for all five modes, including `0o244` — group
      write without owner write, which is the case a naive "has a write bit" test would get
      wrong.
    - P2: agreement on read for all five modes.
    - P3: the root branch is *not exercised* in this environment. The test skips when
      `geteuid() == 0`, and a separate test asserts the bypass only when running as root. On
      a normal CI runner this means one test is skipped, and the skip is visible rather than
      absorbed into a pass.
    - P4: a 1-byte file and a 1 MB file with the same mode produce the same verdict.

    This supports the classification of `EACCES`, `EPERM` and `EROFS` as `C3`: authority
    behaves as an invariant on the state, not as a separate condition.
    """

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from oracles.permissions import gate_permits, kernel_permits

MODES = [0o644, 0o600, 0o444, 0o244, 0o400]


def _file_with_mode(root: Path, mode: int, size: int = 1) -> Path:
    path = root / "payload.bin"
    path.write_bytes(b"x" * size)
    os.chmod(path, mode)
    return path


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses the permission check")
@pytest.mark.parametrize("mode", MODES)
def test_write_agrees_on_every_mode(mode):
    """P1: gate authority and kernel agree for write."""
    with tempfile.TemporaryDirectory() as tmp:
        path = _file_with_mode(Path(tmp), mode)
        assert gate_permits(mode, write=True) == kernel_permits(path, write=True), oct(mode)


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses the permission check")
@pytest.mark.parametrize("mode", MODES)
def test_read_agrees_on_every_mode(mode):
    """P2: gate authority and kernel agree for read."""
    with tempfile.TemporaryDirectory() as tmp:
        path = _file_with_mode(Path(tmp), mode)
        assert gate_permits(mode, write=False) == kernel_permits(path, write=False), oct(mode)


@pytest.mark.skipif(os.geteuid() == 0, reason="root bypasses the permission check")
def test_the_verdict_does_not_depend_on_content_or_size():
    """P4: only the mode matters."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        small = _file_with_mode(root, 0o444, size=1)
        assert not kernel_permits(small, write=True)

        big = root / "big.bin"
        big.write_bytes(b"x" * 1_000_000)
        os.chmod(big, 0o444)
        assert not kernel_permits(big, write=True)


def test_root_is_reported_not_silently_passed():
    """P3: as root every mode is writable, so the test must skip rather than claim a pass."""
    if os.geteuid() != 0:
        pytest.skip("not root; the bypass cannot be observed here")
    with tempfile.TemporaryDirectory() as tmp:
        path = _file_with_mode(Path(tmp), 0o444)
        assert kernel_permits(path, write=True) is True, "root bypasses the check"
