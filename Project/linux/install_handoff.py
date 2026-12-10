"""Linux's `install_handoff`: the downloaded tarball unpacked beside the installed app, and its own
installer started detached to replace this copy and start the new one.

The tarball is `ProjectBuilds/build_linux.py`'s, already verified against the signed index's
SHA-256. It is unpacked into a folder in the install folder (`installed.marker()["root"]`), and its
`install.sh --update` runs in a session of its own, so it outlives this process. The installer
asks this copy to quit through the single-instance socket (`linux/tray.py`), which quits as the
user's Quit does, waits for the lock to come free, swaps the versions and starts the new copy,
which opens its window. Its output goes to `install.log` beside the tarball, which stays when an
update fails.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tempfile

import installed
from selfupdate.checker import log

INSTALLER = "install.sh"
UPDATE_ARG = "--update"
LOG_NAME = "install.log"


def start(installer: str) -> None:
    found = installed.marker()
    if found is None:
        raise OSError("This copy of AccessCaster is not an installed one, so it cannot update "
                      "itself.")
    folder = tempfile.mkdtemp(prefix=".update-", dir=found["root"])
    try:
        script = _unpack(installer, folder)
        with open(os.path.join(os.path.dirname(installer), LOG_NAME), "ab") as output:
            subprocess.Popen(["/bin/sh", script, UPDATE_ARG], cwd=os.path.dirname(script),
                             start_new_session=True, close_fds=True, stdin=subprocess.DEVNULL,
                             stdout=output, stderr=subprocess.STDOUT)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    log(f"started {script} {UPDATE_ARG}")


def _unpack(tarball: str, folder: str) -> str:
    """Unpack into `folder` and return the installer's path: one top folder holding install.sh.
    The data filter refuses a member that would land outside `folder`, a link pointing out of it,
    and a device file."""
    try:
        with tarfile.open(tarball, "r:gz") as archive:
            archive.extractall(folder, filter="data")
    except (tarfile.TarError, EOFError) as exc:
        raise OSError(f"{tarball} could not be unpacked: {exc}") from exc
    tops = os.listdir(folder)
    script = os.path.join(folder, tops[0], INSTALLER) if len(tops) == 1 else ""
    if not os.path.isfile(script):
        raise OSError(f"{tarball} holds no installer")
    return script
