"""Linux's `desk_drives`: the desk's volumes, found through sysfs and mounted through UDisks.

A block device is the desk's when the nearest USB device above it in sysfs carries RODE's vendor
ID. The desk's pad storage is a FAT file system on the whole device, with no partition table, or
on a partition of it. A desktop's automounter mounts it under /run/media when the desk presents
its media; where nothing does, `desk_roots` asks UDisks to mount it, as the signed-in user, so a
root here exists only while the desk presents its storage.

Linux keeps the device and its mount after the desk leaves transfer mode, so `dismount` before
transfer mode ends is what stops a stale mount outliving it. Linux raises no dialog for a read
that fails on a half-mounted volume, so `quiet_errors` has nothing to silence.
"""
from __future__ import annotations

import contextlib
import os
import subprocess

import diagnostics
import rcp_hid

_UDISKSCTL = "udisksctl"
_TIMEOUT_S = 30
_SYS_BLOCK = "/sys/class/block"


def _unescape(field: str) -> str:
    """A path from /proc/self/mountinfo, where space, tab, newline and backslash are octal."""
    for code, char in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
        field = field.replace(code, char)
    return field


def _mounts() -> list[tuple[str, str]]:
    """(mount point, device node) for every mounted file system."""
    mounts = []
    with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            left, _, right = line.partition(" - ")
            fields, source = left.split(), right.split()
            if len(fields) > 4 and len(source) > 1:
                mounts.append((_unescape(fields[4]), source[1]))
    return mounts


def _is_desk(block: str) -> bool:
    """Whether the block device `block` (such as "sda1") sits on RODE's USB device."""
    path = os.path.realpath(os.path.join(_SYS_BLOCK, block))
    while path.startswith("/sys/devices/"):
        try:
            with open(os.path.join(path, "idVendor"), encoding="ascii") as fh:
                return int(fh.read().strip(), 16) == rcp_hid.RODE_VENDOR_ID
        except FileNotFoundError:
            path = os.path.dirname(path)
        except (OSError, ValueError):
            return False
    return False


def _partitioned(block: str) -> bool:
    """Whether `block` is a disk with partitions, which hold its file systems instead."""
    folder = os.path.join(_SYS_BLOCK, block)
    return any(os.path.exists(os.path.join(folder, child, "partition"))
               for child in os.listdir(folder))


def _desk_blocks() -> list[str]:
    """The desk's block devices that hold media and may hold a file system: an unpartitioned
    disk, or each partition of one."""
    blocks = []
    for block in sorted(os.listdir(_SYS_BLOCK)):
        try:
            with open(os.path.join(_SYS_BLOCK, block, "size"), encoding="ascii") as fh:
                size = int(fh.read().strip())
        except (OSError, ValueError):
            continue
        if size and not _partitioned(block) and _is_desk(block):
            blocks.append(block)
    return blocks


def _udisks(*args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run([_UDISKSCTL, *args, "--no-user-interaction"], capture_output=True,
                              text=True, timeout=_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        diagnostics.event("transfer.udisks_failed", f"{' '.join(args)}: {exc}")
        return None


def desk_roots() -> set[str]:
    """Empty when the system cannot be asked, so a caller looking for the desk's volume finds
    nothing rather than somebody else's. A desk device with media and no mount is mounted; one
    that will not mount is skipped."""
    try:
        blocks = _desk_blocks()
        mounts = _mounts()
    except OSError as exc:
        diagnostics.event("transfer.roots_failed", str(exc))
        return set()
    roots = set()
    for block in blocks:
        node = f"/dev/{block}"
        mounted = [root for root, source in mounts if source == node]
        if not mounted:
            done = _udisks("mount", "-b", node)
            if done is not None and done.returncode == 0:
                diagnostics.event("transfer.mount", node)
                mounted = [root for root, source in _mounts() if source == node]
        roots.update(mounted)
    return roots


def name(root: str) -> str:
    return os.path.basename(os.path.normpath(root)) or root


def flush(root: str) -> None:
    """Linux's `sync` returns once every cached write is on the media."""
    os.sync()


def dismount(root: str) -> bool:
    """Unmount the volume, which writes out what is cached for it first. A volume a process
    still holds a file open on is unmounted by force: those files are lost either way once the
    desk takes the media."""
    node = next((source for mounted, source in _mounts() if mounted == root), None)
    if node is None:
        return False
    for force in ((), ("--force",)):
        done = _udisks("unmount", "-b", node, *force)
        if done is None:
            return False
        if done.returncode == 0:
            diagnostics.event("transfer.dismount", root, forced=bool(force), dismounted=True)
            return True
    diagnostics.event("transfer.dismount_failed", f"{root}: {done.stderr.strip()[-300:]}")
    return False


def quiet_errors():
    return contextlib.nullcontext()
