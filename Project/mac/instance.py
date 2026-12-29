"""macOS's `instance.claim`: an exclusive `flock` on a file every account can open.

The file is in /Users/Shared, which every account can write to. Not in /tmp: macOS deletes files
there after 3 days unused, and a second copy would then lock a new file while the first still runs.
It is opened read-only, which is all `flock` needs, so an account that did not create it can still
take the lock. The descriptor is held for the life of the process and the system drops the lock
when the process ends, however it ends.
"""
import contextlib
import fcntl
import os

import diagnostics

LOCK_PATH = "/Users/Shared/AccessCaster.lock"
_held = None


def claim() -> bool:
    """A file that will not open is read as held, by another account's copy."""
    global _held
    if _held is not None:
        return True
    try:
        fd = os.open(LOCK_PATH, os.O_RDONLY | os.O_CREAT, 0o644)
    except OSError as exc:
        diagnostics.event("instance.lock_failed", str(exc))
        return False
    # A strict umask creates the file unreadable to other accounts, and the file outlives this
    # process, so they could never start the app. Only the file's owner may change it.
    with contextlib.suppress(PermissionError):
        os.fchmod(fd, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return False
    _held = fd
    return True
