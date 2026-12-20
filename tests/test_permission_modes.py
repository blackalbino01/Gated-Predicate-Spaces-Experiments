"""The permission oracle is two-mode by construction; this proves neither mode is silent.

As a user, the root test skips because the bypass cannot be observed. As root, the bypass
tests skip because there is no permission check to observe. Each skip is correct in its mode.
What must not happen is a test skipped in *both* modes: that test never runs, and a green
suite would say nothing about it. The check below runs the file twice and compares.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

FILE = "tests/test_permissions_conformance.py"
RESULT = re.compile(r"^(\S+::\S+)\s+(PASSED|SKIPPED|FAILED|ERROR)", re.MULTILINE)


def _admin_available() -> bool:
    try:
        return subprocess.run(["sudo", "-n", "true"], capture_output=True,
                              check=False).returncode == 0
    except FileNotFoundError:
        return False


def _outcomes(as_root: bool) -> dict[str, str]:
    command = [sys.executable, "-m", "pytest", FILE, "-v", "--no-header",
               "-p", "no:cacheprovider"]
    if as_root:
        site = os.path.dirname(os.path.dirname(pytest.__file__))
        command = ["sudo", "-n", "env", f"PYTHONPATH={site}:{os.getcwd()}:"
                   f"{os.getcwd()}/../gated-predicate-spaces", sys.executable, *command[1:]]
    run = subprocess.run(command, capture_output=True, text=True, check=False)
    return {match.group(1): match.group(2).lower()
            for match in RESULT.finditer(run.stdout)}


def test_no_permission_test_is_skipped_in_both_modes():
    as_user = _outcomes(as_root=False)
    assert as_user, "the user run collected nothing"
    if not _admin_available():
        pytest.skip("needs CAP_SYS_ADMIN to run the second mode")
    as_root = _outcomes(as_root=True)

    assert set(as_user) == set(as_root), "the two modes collected different tests"
    silent = [test for test in as_user
              if as_user[test] == "skipped" and as_root[test] == "skipped"]
    assert silent == [], f"skipped in both modes, so never run: {silent}"

    # and the modes must actually differ, or the comparison proves nothing
    assert any(as_user[t] != as_root[t] for t in as_user), "the two runs behaved identically"
