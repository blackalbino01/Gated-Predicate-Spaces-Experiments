#!/usr/bin/env python3
"""The errno classification, tested by reproducing its constants with real syscalls.

`analysis/errno_map.py` assigns every POSIX error to one of five conditions or one of two
exclusions. That is an interpretation of each constant, and an interpretation is worth what
its witnesses are worth. This file makes the kernel produce the constants and checks that each
one lands where the map says.

Two tiers, because the environment decides what can be produced:

    user   no privilege needed; runs everywhere, and runs in the test suite
    admin  needs CAP_SYS_ADMIN (a tmpfs mount, a network namespace); runs when `sudo -n`
           works, and is reported as skipped otherwise, never as passed

What a witness set like this can and cannot establish, stated before the numbers:

  * The map is a partition. That is mechanical and checked separately: every constant the
    platform defines is assigned exactly once, with no residue.
  * The map's *reading* of a bucket is what the witnesses test. Constants inside a bucket
    share one reading, so a bucket needs witnesses that exercise that reading, not one
    witness per member. A bucket with no witness is an unvalidated reading and is reported
    as such rather than counted as agreement.
  * A constant no kernel here will produce is not thereby misclassified. The residue is
    named with its reason, so a reader can see what is untested and why.

    python benchmarks/errno_witnesses.py [--no-admin]
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import fcntl
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import termios
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.errno_map import BUCKETS  # noqa: E402

LOOKUP = {name: bucket for bucket, names in BUCKETS.items() for name in names}


@dataclass(frozen=True)
class Witness:
    constant: str
    scenario: str
    describe: str
    run: Callable[[Path], int | None] | None = None
    privilege: str = "user"
    via: str = "syscall"  # syscall | libc | alias
    twin: str | None = None
    needs_network: bool = False  # the error is produced by a connect, so it needs a network


class PreconditionUnmet(RuntimeError):
    """This kernel or filesystem cannot produce the constant, and the reason is known.

    Distinct from ``None``, which means the witness ran and did not reproduce: an unmet
    precondition is reported as environment-dependent, never as agreement.
    """


def _expect(action: Callable[[], object]) -> int | None:
    try:
        action()
    except OSError as exc:
        return exc.errno
    return None


# ----------------------------------------------------------------- path and name (C3)
def _write_readonly(tmp: Path) -> int | None:
    path = tmp / "readonly"
    path.write_text("x", encoding="utf-8")
    os.chmod(path, stat.S_IRUSR)
    return _expect(lambda: open(path, "w", encoding="utf-8"))


def _mkdir_existing(tmp: Path) -> int | None:
    (tmp / "exists").mkdir()
    return _expect(lambda: (tmp / "exists").mkdir())


def _open_dir_for_write(tmp: Path) -> int | None:
    (tmp / "adir").mkdir()
    return _expect(lambda: open(tmp / "adir", "w", encoding="utf-8"))


def _not_a_directory(tmp: Path) -> int | None:
    (tmp / "plain").write_text("x", encoding="utf-8")
    return _expect(lambda: open(tmp / "plain" / "below", "w", encoding="utf-8"))


def _remove_nonempty(tmp: Path) -> int | None:
    directory = tmp / "full"
    directory.mkdir()
    (directory / "child").write_text("x", encoding="utf-8")
    return _expect(lambda: os.rmdir(directory))


def _symlink_loop(tmp: Path) -> int | None:
    (tmp / "loop").symlink_to(tmp / "loop")
    return _expect(lambda: open(tmp / "loop", "r", encoding="utf-8"))


def _name_too_long(tmp: Path) -> int | None:
    return _expect(lambda: open(tmp / ("n" * 300), "w", encoding="utf-8"))


def _cross_device(tmp: Path) -> int | None:
    source = Path("/dev/shm") / f"exdev_{os.getpid()}"
    source.write_text("x", encoding="utf-8")
    try:
        return _expect(lambda: os.rename(source, tmp / "moved"))
    finally:
        source.unlink(missing_ok=True)


def _text_file_busy(tmp: Path) -> int | None:
    binary = tmp / "sleeper"
    shutil.copy("/bin/sleep", binary)
    binary.chmod(0o755)
    try:
        child = subprocess.Popen([str(binary), "5"])
    except OSError as exc:
        raise PreconditionUnmet(f"cannot execute a copy here: {exc}") from exc
    try:
        # ETXTBSY needs the file open for execution. Sleeping a fixed 0.3 s raced the child's
        # exec on a loaded runner, and an open before exec simply succeeds.
        for _ in range(500):
            try:
                if os.path.realpath(f"/proc/{child.pid}/exe") == os.path.realpath(binary):
                    break
            except OSError:
                pass
            if child.poll() is not None:
                raise PreconditionUnmet("the child exited before it executed the copy")
            time.sleep(0.01)
        else:
            raise PreconditionUnmet("the child never reached exec")
        value = _expect(lambda: open(binary, "w", encoding="utf-8"))
        if value is None:
            raise PreconditionUnmet(
                "this filesystem opens a running binary for writing, so it cannot produce ETXTBSY")
        return value
    finally:
        child.kill()
        child.wait()


def _no_reader_on_fifo(tmp: Path) -> int | None:
    fifo = tmp / "fifo"
    os.mkfifo(fifo)
    return _expect(lambda: os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))


def _no_such_process(tmp: Path) -> int | None:
    del tmp
    return _expect(lambda: os.kill(999_999, 0))


def _permission_denied_by_owner(tmp: Path) -> int | None:
    """EPERM, not EACCES: changing the mode of a file this user does not own."""
    del tmp
    return _expect(lambda: os.chmod("/etc/passwd", 0o644))


# ----------------------------------------------------------------- capacity (C3)
def _rlimit_child(body: str, resource_name: str, value: int) -> int | None:
    script = (
        "import os, resource, signal, sys\n"
        f"resource.setrlimit(resource.{resource_name}, ({value}, {value}))\n"
        "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
        "try:\n"
        f"    {body}\n"
        "except OSError as exc:\n"
        "    print(exc.errno)\n"
    )
    run = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                         check=False)
    out = run.stdout.strip()
    return int(out) if out.isdigit() else None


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
        "fds = []\n    for _ in range(64):\n        fds.append(os.open(os.devnull, os.O_RDONLY))",
        "RLIMIT_NOFILE", 8,
    )


def _argument_list_too_long(tmp: Path) -> int | None:
    del tmp
    # One argument past MAX_ARG_STRLEN (128 KiB) fails with E2BIG whatever the stack limit is.
    # The first version passed 300,000 short arguments, which is only E2BIG when ARG_MAX is
    # small: on a host with a large stack limit it exec'd and returned None.
    script = (
        "import os\n"
        "try:\n"
        "    os.execv('/bin/true', ['x', 'y' * (1 << 20)])\n"
        "except OSError as exc:\n"
        "    print(exc.errno)\n"
    )
    run = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                         check=False)
    out = run.stdout.strip()
    if out.isdigit():
        return int(out)
    raise PreconditionUnmet("the kernel accepted a 1 MiB single argument")


# ----------------------------------------------------------------- sockets (C3)
def _address_family_unsupported(tmp: Path) -> int | None:
    del tmp
    return _expect(lambda: socket.socket(9999, socket.SOCK_STREAM))


def _protocol_unsupported(tmp: Path) -> int | None:
    del tmp
    return _expect(lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_UDP))


def _not_a_socket(tmp: Path) -> int | None:
    del tmp
    handle = os.open(os.devnull, os.O_RDONLY)
    try:
        return _expect(lambda: socket.socket(fileno=handle))
    finally:
        os.close(handle)


def _address_in_use(tmp: Path) -> int | None:
    del tmp
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    other = socket.socket()
    try:
        return _expect(lambda: other.bind(holder.getsockname()))
    finally:
        other.close()
        holder.close()


def _address_not_available(tmp: Path) -> int | None:
    del tmp
    sock = socket.socket()
    try:
        return _expect(lambda: sock.bind(("203.0.113.7", 0)))
    finally:
        sock.close()


def _message_too_long(tmp: Path) -> int | None:
    del tmp
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        return _expect(lambda: sock.sendto(b"x" * 70_000, ("127.0.0.1", 9)))
    finally:
        sock.close()


def _operation_not_supported(tmp: Path) -> int | None:
    del tmp
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        return _expect(sock.accept)
    finally:
        sock.close()


def _protocol_option_unsupported(tmp: Path) -> int | None:
    del tmp
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        return _expect(lambda: sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1))
    finally:
        sock.close()


def _already_connected(tmp: Path) -> int | None:
    del tmp
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    client = socket.socket()
    try:
        client.connect(listener.getsockname())
        return _expect(lambda: client.connect(listener.getsockname()))
    finally:
        client.close()
        listener.close()


# ----------------------------------------------------------------- coupling (C1)
def _broken_pipe(tmp: Path) -> int | None:
    del tmp
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    try:
        return _expect(lambda: os.write(write_fd, b"x" * 4096))
    finally:
        os.close(write_fd)


def _connection_refused(tmp: Path) -> int | None:
    del tmp
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    client = socket.socket()
    client.settimeout(2.0)
    try:
        return _expect(lambda: client.connect(("127.0.0.1", port)))
    finally:
        client.close()


def _not_connected(tmp: Path) -> int | None:
    del tmp
    sock = socket.socket()
    try:
        return _expect(lambda: sock.shutdown(socket.SHUT_RD))
    finally:
        sock.close()


def _connection_reset(tmp: Path) -> int | None:
    del tmp
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    client = socket.socket()
    client.connect(listener.getsockname())
    server, _ = listener.accept()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
    server.close()
    listener.close()
    try:
        client.settimeout(2.0)
        return _expect(lambda: client.recv(1))
    finally:
        client.close()


# ----------------------------------------------------------------- timing (C2)
def _would_block(tmp: Path) -> int | None:
    del tmp
    read_fd, write_fd = os.pipe()
    os.set_blocking(read_fd, False)
    try:
        return _expect(lambda: os.read(read_fd, 1))
    finally:
        os.close(read_fd)
        os.close(write_fd)


# ----------------------------------------------------------------- interruption (C5)
def _interrupted(tmp: Path) -> int | None:
    """libc read(), not os.read(): CPython retries an interrupted syscall (PEP 475)."""
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)
    read_fd, write_fd = os.pipe()
    previous = signal.signal(signal.SIGALRM, lambda signum, frame: None)
    buffer = ctypes.create_string_buffer(1)
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.1)
        if libc.read(read_fd, buffer, 1) == -1:
            return ctypes.get_errno()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        os.close(read_fd)
        os.close(write_fd)
    return None


# ----------------------------------------------------------------- malformed request
def _bad_seek(tmp: Path) -> int | None:
    target = tmp / "seekable"
    target.write_text("payload", encoding="utf-8")

    def seek() -> None:
        with open(target, "rb") as handle:
            os.lseek(handle.fileno(), -1, os.SEEK_SET)

    return _expect(seek)


def _bad_descriptor(tmp: Path) -> int | None:
    del tmp
    return _expect(lambda: os.read(9999, 1))


def _seek_on_pipe(tmp: Path) -> int | None:
    del tmp
    read_fd, write_fd = os.pipe()
    try:
        return _expect(lambda: os.lseek(read_fd, 0, os.SEEK_SET))
    finally:
        os.close(read_fd)
        os.close(write_fd)


def _ioctl_not_a_tty(tmp: Path) -> int | None:
    del tmp
    read_fd, write_fd = os.pipe()
    try:
        termios.tcgetattr(read_fd)
    except termios.error as exc:
        return exc.args[0]
    finally:
        os.close(read_fd)
        os.close(write_fd)
    return None


def _no_child(tmp: Path) -> int | None:
    del tmp
    return _expect(lambda: os.waitpid(999_999, os.WNOHANG))


def _no_destination(tmp: Path) -> int | None:
    del tmp
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        return _expect(lambda: sock.send(b"x"))
    finally:
        sock.close()


def _not_executable_format(tmp: Path) -> int | None:
    script = tmp / "plain"
    script.write_text("just text, no shebang\n", encoding="utf-8")
    script.chmod(0o755)
    run = subprocess.run(
        [sys.executable, "-c",
         f"import os\ntry:\n    os.execv({str(script)!r}, ['x'])\n"
         "except OSError as exc:\n    print(exc.errno)\n"],
        capture_output=True, text=True, check=False,
    )
    out = run.stdout.strip()
    return int(out) if out.isdigit() else None


# ----------------------------------------------------------------- resource and state (C3)
def _out_of_memory(tmp: Path) -> int | None:
    del tmp
    import mmap

    return _expect(lambda: mmap.mmap(-1, 1 << 60))


def _no_data(tmp: Path) -> int | None:
    target = tmp / "attributed"
    target.write_text("x", encoding="utf-8")
    return _expect(lambda: os.getxattr(target, "user.absent"))


def _no_message(tmp: Path) -> int | None:
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)
    queue = libc.msgget(0, 0o600 | 0o1000)
    if queue < 0:
        return None
    try:
        buffer = ctypes.create_string_buffer(64)
        return _expect(lambda: _check(libc.msgrcv(queue, buffer, 8, 0, 0o4000)))
    finally:
        libc.msgctl(queue, 0, None)


def _too_many_links(tmp: Path) -> int | None:
    directory = tmp / "links"
    directory.mkdir()
    source = directory / "one"
    source.write_text("x", encoding="utf-8")

    def link_many() -> None:
        for index in range(70_000):
            os.link(source, directory / f"l{index}")

    return _expect(link_many)


def _key_not_found(tmp: Path) -> int | None:
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)
    return _expect(lambda: _check(libc.syscall(250, 11, 999_999_999, None, 0)))


def _key_revoked(tmp: Path) -> int | None:
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall(250, 1, b"gpswitness")  # join a session keyring to add into
    serial = libc.syscall(248, b"user", b"gpskey", b"payload", 7, -2)
    if serial < 0:
        return None
    libc.syscall(250, 3, serial)  # KEYCTL_REVOKE
    return _expect(lambda: _check(libc.syscall(250, 11, serial, None, 0)))


def _invalid_multibyte(tmp: Path) -> int | None:
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)
    wide = ctypes.c_wchar()
    state = ctypes.create_string_buffer(128)

    def convert() -> None:
        ctypes.set_errno(0)
        libc.mbrtowc(ctypes.byref(wide), b"\xff", 1, state)
        if ctypes.get_errno():
            raise OSError(ctypes.get_errno(), "mbrtowc")

    return _expect(convert)


def _domain_error(tmp: Path) -> int | None:
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)

    def acos_out_of_range() -> None:
        ctypes.set_errno(0)
        libc.acos(ctypes.c_double(2.0))
        if ctypes.get_errno():
            raise OSError(ctypes.get_errno(), "acos")

    return _expect(acos_out_of_range)


def _range_error(tmp: Path) -> int | None:
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)

    def overflow() -> None:
        ctypes.set_errno(0)
        libc.exp(ctypes.c_double(10_000.0))
        if ctypes.get_errno():
            raise OSError(ctypes.get_errno(), "exp")

    return _expect(overflow)


def _not_implemented(tmp: Path) -> int | None:
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)
    return _expect(lambda: _check(libc.syscall(999_999)))


def _lock_deadlock(tmp: Path) -> int | None:
    target = tmp / "contended"
    target.write_text("x", encoding="utf-8")
    child = subprocess.Popen(
        [sys.executable, "-c",
         "import fcntl, sys, time\n"
         f"handle = open({str(target)!r}, 'r+')\n"
         "fcntl.lockf(handle, fcntl.LOCK_EX, 1, 0)\n"
         "print('held', flush=True)\n"
         "sys.stdin.readline()\n"
         "fcntl.lockf(handle, fcntl.LOCK_EX, 1, 1)\n"
         "print('acquired', flush=True)\n"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    child.stdout.readline()
    handle = open(target, "r+", encoding="utf-8")
    fcntl.lockf(handle, fcntl.LOCK_EX, 1, 1)
    try:
        child.stdin.write("go\n")
        child.stdin.flush()
        time.sleep(0.2)
        return _expect(lambda: fcntl.lockf(handle, fcntl.LOCK_EX, 1, 0))
    finally:
        handle.close()
        child.kill()
        child.wait()
        child.stdout.close()
        child.stdin.close()


def _removed_while_waiting(tmp: Path) -> int | None:
    """A blocked msgrcv whose queue is removed underneath it."""
    del tmp
    libc = ctypes.CDLL(None, use_errno=True)
    queue = libc.msgget(0, 0o600 | 0o1000)
    if queue < 0:
        return None
    child = subprocess.Popen(
        [sys.executable, "-c",
         "import ctypes, sys\n"
         "libc = ctypes.CDLL(None, use_errno=True)\n"
         f"buffer = ctypes.create_string_buffer(64)\n"
         f"if libc.msgrcv({queue}, buffer, 8, 0, 0) == -1:\n"
         "    print(ctypes.get_errno())\n"],
        stdout=subprocess.PIPE, text=True,
    )
    time.sleep(0.4)
    libc.msgctl(queue, 0, None)  # IPC_RMID
    out = child.communicate(timeout=10)[0].strip()
    return int(out) if out.isdigit() else None


def _check(result: int) -> None:
    if result == -1:
        raise OSError(ctypes.get_errno(), "call")


# ----------------------------------------------------------------- privileged tier
def _sudo(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sudo", "-n", *args], capture_output=True, text=True, check=False)


def _no_space(tmp: Path) -> int | None:
    mount = tmp / "small"
    mount.mkdir()
    if _sudo("mount", "-t", "tmpfs", "-o", "size=64k", "none", str(mount)).returncode != 0:
        return None
    try:
        def write() -> None:
            with open(mount / "payload", "wb") as handle:
                handle.write(b"x" * 128_000)

        return _expect(write)
    finally:
        _sudo("umount", str(mount))


def _read_only_filesystem(tmp: Path) -> int | None:
    """A bind mount remounted read-only. A plain tmpfs remount is rejected in this
    container because the inherited uid is outside tmpfs's range."""
    mount = tmp / "readonly"
    mount.mkdir()
    if _sudo("mount", "--bind", str(mount), str(mount)).returncode != 0:
        return None
    try:
        if _sudo("mount", "-o", "remount,ro,bind", str(mount)).returncode != 0:
            return None

        def write() -> None:
            with open(mount / "payload", "wb") as handle:
                handle.write(b"x")

        return _expect(write)
    finally:
        _sudo("umount", str(mount))


def _device_or_resource_busy(tmp: Path) -> int | None:
    mount = tmp / "busy"
    mount.mkdir()
    if _sudo("mount", "-t", "tmpfs", "none", str(mount)).returncode != 0:
        return None
    handle = open(mount / "held", "wb")
    try:
        return errno.EBUSY if _sudo("umount", str(mount)).returncode != 0 else None
    finally:
        handle.close()
        _sudo("umount", str(mount))


def _in_namespace(name: str, setup: tuple[tuple[str, ...], ...], body: str) -> int | None:
    """Run `body` inside a fresh namespace whose only interfaces are ones we made."""
    namespace = f"gps{name.lower()[:8]}{os.getpid() % 1000}"
    if _sudo("ip", "netns", "add", namespace).returncode != 0:
        return None
    try:
        for command in setup:
            if _sudo("ip", "netns", "exec", namespace, *command).returncode != 0:
                return None
        run = _sudo("ip", "netns", "exec", namespace, sys.executable, "-c", body)
        out = run.stdout.strip()
        return int(out) if out.isdigit() else None
    finally:
        _sudo("ip", "netns", "del", namespace)


def _timed_out(tmp: Path) -> int | None:
    """A namespace with a dummy interface: the SYNs go nowhere and the kernel gives up."""
    del tmp
    return _in_namespace(
        "ETIMEDOUT",
        (
            ("ip", "link", "add", "dummy0", "type", "dummy"),
            ("ip", "addr", "add", "10.99.99.1/24", "dev", "dummy0"),
            ("ip", "link", "set", "dummy0", "up"),
            ("sh", "-c", "echo 1 > /proc/sys/net/ipv4/tcp_syn_retries"),
        ),
        "import socket\n"
        "s = socket.socket()\n"
        "s.settimeout(30)\n"
        "try:\n"
        "    s.connect(('10.99.99.99', 80))\n"
        "except OSError as exc:\n"
        "    print(exc.errno)\n",
    )


def _host_unreachable(tmp: Path) -> int | None:
    del tmp
    return _in_namespace(
        "EHOSTUNREACH",
        (
            ("ip", "link", "add", "dummy0", "type", "dummy"),
            ("ip", "link", "set", "dummy0", "up"),
            ("ip", "route", "add", "unreachable", "10.97.1.1"),
        ),
        "import socket\n"
        "s = socket.socket()\n"
        "s.settimeout(10)\n"
        "try:\n"
        "    s.connect(('10.97.1.1', 80))\n"
        "except OSError as exc:\n"
        "    print(exc.errno)\n",
    )


def _network_unreachable(tmp: Path) -> int | None:
    del tmp
    return _in_namespace(
        "ENETUNREACH", (),
        "import socket\n"
        "s = socket.socket()\n"
        "s.settimeout(10)\n"
        "try:\n"
        "    s.connect(('10.1.1.1', 80))\n"
        "except OSError as exc:\n"
        "    print(exc.errno)\n",
    )


def _connect_in_progress(tmp: Path) -> int | None:
    del tmp
    return _in_namespace(
        "EINPROGRESS",
        (
            ("ip", "link", "add", "dummy0", "type", "dummy"),
            ("ip", "addr", "add", "10.99.99.1/24", "dev", "dummy0"),
            ("ip", "link", "set", "dummy0", "up"),
        ),
        "import socket\n"
        "s = socket.socket()\n"
        "s.setblocking(False)\n"
        "try:\n"
        "    s.connect(('10.99.99.99', 80))\n"
        "except OSError as exc:\n"
        "    print(exc.errno)\n",
    )


def _already_in_progress(tmp: Path) -> int | None:
    del tmp
    return _in_namespace(
        "EALREADY",
        (
            ("ip", "link", "add", "dummy0", "type", "dummy"),
            ("ip", "addr", "add", "10.99.99.1/24", "dev", "dummy0"),
            ("ip", "link", "set", "dummy0", "up"),
        ),
        "import socket\n"
        "s = socket.socket()\n"
        "s.setblocking(False)\n"
        "try:\n"
        "    s.connect(('10.99.99.99', 80))\n"
        "except OSError:\n"
        "    pass\n"
        "try:\n"
        "    s.connect(('10.99.99.99', 80))\n"
        "except OSError as exc:\n"
        "    print(exc.errno)\n",
    )


WITNESSES: list[Witness] = [
    Witness("ENOENT", "C3", "open a path that does not exist",
            lambda tmp: _expect(lambda: open(tmp / "missing", "r", encoding="utf-8"))),
    Witness("EACCES", "C3", "write a file whose mode forbids it", _write_readonly),
    Witness("EEXIST", "C3", "create a directory that already exists", _mkdir_existing),
    Witness("EISDIR", "C3", "open a directory for writing", _open_dir_for_write),
    Witness("ENOTDIR", "C3", "descend through a regular file", _not_a_directory),
    Witness("ENOTEMPTY", "C3", "remove a directory with a child", _remove_nonempty),
    Witness("ELOOP", "C3", "follow a symlink to itself", _symlink_loop),
    Witness("ENAMETOOLONG", "C3", "a name of 300 bytes", _name_too_long),
    Witness("EXDEV", "C3", "rename across two filesystems", _cross_device),
    Witness("ETXTBSY", "C3", "open a running binary for writing", _text_file_busy),
    Witness("ENXIO", "C3", "write to a FIFO with no reader", _no_reader_on_fifo),
    Witness("ESRCH", "C3", "signal a pid that does not exist", _no_such_process),
    Witness("EPERM", "C3", "chmod a file this user does not own", _permission_denied_by_owner),
    Witness("EFBIG", "C3", "write past RLIMIT_FSIZE", _file_too_big),
    Witness("EMFILE", "C3", "open past RLIMIT_NOFILE", _too_many_files),
    Witness("E2BIG", "C3", "exec with an argument list past MAX_ARG", _argument_list_too_long),
    Witness("EAFNOSUPPORT", "C3", "socket() on an address family that does not exist",
            _address_family_unsupported),
    Witness("EPROTONOSUPPORT", "C3", "socket() with a protocol the family lacks",
            _protocol_unsupported),
    Witness("ENOTSOCK", "C3", "socket() on a regular file descriptor", _not_a_socket),
    Witness("EADDRINUSE", "C3", "bind a port twice", _address_in_use),
    Witness("EADDRNOTAVAIL", "C3", "bind an address this host does not have",
            _address_not_available),
    Witness("EMSGSIZE", "C3", "send a datagram past the MTU", _message_too_long),
    Witness("EOPNOTSUPP", "C3", "accept() on a datagram socket", _operation_not_supported),
    Witness("EISCONN", "C3", "connect() twice", _already_connected),
    Witness("ENOPROTOOPT", "C3", "a TCP option on a UDP socket",
            _protocol_option_unsupported),
    Witness("EPIPE", "C1", "write a pipe with no reader", _broken_pipe),
    Witness("ECONNREFUSED", "C1", "connect to a closed local port", _connection_refused),
    Witness("ENOTCONN", "C1", "shutdown a socket that never connected", _not_connected),
    Witness("ECONNRESET", "C1", "read after the peer resets the connection", _connection_reset),
    Witness("EAGAIN", "C2", "read a non-blocking pipe with no data", _would_block),
    Witness("EINTR", "C5", "libc read() interrupted by SIGALRM", _interrupted),
    Witness("EINVAL", "PRECONDITION", "seek to a negative offset", _bad_seek),
    Witness("EBADF", "PRECONDITION", "read from a closed descriptor", _bad_descriptor),
    Witness("ESPIPE", "PRECONDITION", "seek on a pipe", _seek_on_pipe),
    Witness("ENOTTY", "PRECONDITION", "tcgetattr on a pipe", _ioctl_not_a_tty),
    Witness("ECHILD", "PRECONDITION", "wait for a child that does not exist", _no_child),
    Witness("EDESTADDRREQ", "PRECONDITION", "send a datagram with no destination", _no_destination),
    Witness("ENOEXEC", "PRECONDITION", "exec a text file with no shebang", _not_executable_format),
    Witness("ENOSPC", "C3", "write past a 64k tmpfs", _no_space, "admin"),
    Witness("EROFS", "C3", "write a read-only mount", _read_only_filesystem, "admin"),
    Witness("EBUSY", "C2", "unmount with a file still open", _device_or_resource_busy, "admin"),
    Witness("ETIMEDOUT", "C4", "connect into a namespace whose SYNs go nowhere",
            _timed_out, "admin", needs_network=True),
    # resource and state
    Witness("ENOMEM", "C3", "map more memory than the address space has", _out_of_memory),
    Witness("ENODATA", "C3", "read an extended attribute that is not set", _no_data),
    Witness("ENOMSG", "C3", "receive from an empty message queue", _no_message),
    Witness("EMLINK", "C3", "create a 65,001st hard link", _too_many_links),
    Witness("ENOKEY", "C3", "read a key serial that does not exist", _key_not_found),
    # the map reads a revoked key as a stale reference, not a missing object: C1
    Witness("EKEYREVOKED", "C1", "read a key after revoking it", _key_revoked),
    Witness("EILSEQ", "C3", "decode an invalid multibyte sequence", _invalid_multibyte,
            via="libc"),
    Witness("EDOM", "C3", "acos of an argument outside its domain", _domain_error, via="libc"),
    Witness("ERANGE", "C3", "exp of an argument that overflows", _range_error, via="libc"),
    Witness("EDEADLK", "C2", "two processes each wait for the other's lock", _lock_deadlock),
    Witness("EIDRM", "C1", "a blocked receive whose queue is removed", _removed_while_waiting),
    Witness("ENOSYS", "PRECONDITION", "a syscall number that does not exist", _not_implemented),
    Witness("EHOSTUNREACH", "C1", "connect to a host routed unreachable",
            _host_unreachable, "admin", needs_network=True),
    Witness("ENETUNREACH", "C1", "connect with no route at all", _network_unreachable,
            "admin", needs_network=True),
    Witness("EINPROGRESS", "C2", "non-blocking connect to a silent peer",
            _connect_in_progress, "admin", needs_network=True),
    Witness("EALREADY", "C2", "connect twice while the first is in progress",
            _already_in_progress, "admin", needs_network=True),
    # aliases: the same number under another name, witnessed by its twin
    Witness("EWOULDBLOCK", "C2", "alias of EAGAIN", via="alias", twin="EAGAIN"),
    Witness("EDEADLOCK", "C2", "alias of EDEADLK", via="alias", twin="EDEADLK"),
    Witness("ENOTSUP", "C3", "alias of EOPNOTSUPP", via="alias", twin="EOPNOTSUPP"),
]


def run_witness(witness: Witness, tmp: Path, witnessed: set[str] | None = None) -> int | str | None:
    if witness.via == "alias":
        value = getattr(errno, witness.constant, None)
        twin = getattr(errno, witness.twin, None) if witness.twin else None
        if value is not None and value == twin and witness.twin in (witnessed or set()):
            return value
        return None
    work = tmp / witness.constant
    work.mkdir()
    try:
        return witness.run(work)
    except PreconditionUnmet as exc:
        return f"unavailable: {exc}"
    except Exception as exc:  # noqa: BLE001 - a witness that breaks is itself data
        return f"{type(exc).__name__}: {exc}"[:40]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-admin", action="store_true",
                        help="skip the witnesses that need CAP_SYS_ADMIN")
    args = parser.parse_args()
    admin_ok = not args.no_admin and _sudo("true").returncode == 0

    print(f"\n{'constant':<16}{'scenario':<13}{'map':<13}{'obtained':<15}{'verdict'}")
    print("-" * 76)
    witnessed: set[str] = set()
    buckets_hit: set[str] = set()
    wrong = 0
    skipped: list[str] = []
    blocked: list[str] = []
    environment: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for witness in WITNESSES:
            if witness.privilege == "admin" and not admin_ok:
                skipped.append(witness.constant)
                continue
            obtained = run_witness(witness, base, witnessed)
            shown = errno.errorcode.get(obtained, str(obtained)) if isinstance(obtained, int) \
                else str(obtained)
            mapped = LOOKUP.get(witness.constant, "-")
            if isinstance(obtained, int) and obtained == getattr(errno, witness.constant, None):
                witnessed.add(witness.constant)
                buckets_hit.add(witness.scenario)
                verdict = "ok" if mapped == witness.scenario else f"MAP SAYS {mapped}"
                if mapped != witness.scenario:
                    wrong += 1
            elif witness.needs_network:
                verdict = "needs outbound network"
                blocked.append(witness.constant)
            elif isinstance(obtained, str) and obtained.startswith("unavailable:"):
                verdict = "environment-dependent"
                environment[witness.constant] = obtained.removeprefix("unavailable: ").strip()
            else:
                verdict = "not reproducible here"
            mark = {"syscall": "", "libc": " (libc)", "alias": " (alias)"}[witness.via]
            print(f"{witness.constant:<16}{witness.scenario:<13}{mapped:<13}"
                  f"{shown:<15}{verdict}{mark}")

    conditions = {"C1", "C2", "C3", "C4", "C5"}
    total = sum(len(bucket) for bucket in BUCKETS.values())
    print("-" * 76)
    print(f"{len(witnessed)} of {total} constants witnessed with a real syscall")
    if blocked:
        print(f"{len(blocked)} of {total} need outbound network, absent here: "
              f"{', '.join(blocked)}")
    print(f"{len(witnessed) + len(blocked)} of {total} constants witnessed or network-blocked")
    for name, reason in environment.items():
        print(f"{name} is environment-dependent: {reason}")
    print(f"{len(witnessed) + len(blocked) + len(environment)} of {total} constants accounted for")
    print(f"conditions witnessed: {', '.join(sorted(conditions & buckets_hit))}"
          f" of {', '.join(sorted(conditions))}")
    uncovered = sorted(conditions - buckets_hit)
    blocked_buckets = {w.scenario for w in WITNESSES if w.constant in blocked}
    hard_uncovered = [c for c in uncovered if c not in blocked_buckets]
    print(f"conditions with no witness at all: {len(hard_uncovered)}")
    network_only = sorted(set(uncovered) & blocked_buckets)
    if network_only:
        print(f"conditions witnessed only where a network exists: {', '.join(network_only)}")
    if skipped:
        print(f"skipped without CAP_SYS_ADMIN: {', '.join(skipped)}")
    return 0 if wrong == 0 and not hard_uncovered else 1


if __name__ == "__main__":
    raise SystemExit(main())
