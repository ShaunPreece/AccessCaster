"""Whether this copy is an installed AccessCaster, and the program that starts it.

Only an installed copy sets itself to start at sign-in (`autostart`) and checks for updates on its
own (`app_updates`): a copy run from source is not the user's installed app, and a startup entry or
an update aimed at it would break when the source moves, or replace the installed app from a
process that is not it.

  - A frozen build (Windows, macOS) is installed by construction, and is started by its own
    executable.
  - Linux installs the app's own Python files (`ProjectBuilds/linux/install.py`), which run on the
    system's Python, so nothing about the process says it is installed. The installer writes
    `MARKER` beside the installed `tray.py`, naming the launcher it wrote and the folder it
    installed into. A source tree has no marker.
"""
from __future__ import annotations

import json
import os
import sys

import paths

MARKER = "installed.json"


def marker() -> dict | None:
    """{"launcher", "root"} from the installer's marker, or None when there is none or it does not
    describe this copy: a launcher that is not an executable file, or a root this copy is not
    inside, as with a marker copied along with the files."""
    try:
        with open(os.path.join(paths.RESOURCE_DIR, MARKER), encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    launcher, root = data.get("launcher"), data.get("root")
    if not (isinstance(launcher, str) and isinstance(root, str)
            and os.path.isabs(launcher) and os.path.isabs(root)):
        return None
    if not (os.path.isfile(launcher) and os.access(launcher, os.X_OK)):
        return None
    here = os.path.realpath(paths.RESOURCE_DIR)
    if not here.startswith(os.path.realpath(root) + os.sep):
        return None
    return {"launcher": launcher, "root": root}


def launcher() -> str | None:
    """The program that starts this installed copy, or None when this copy is not installed."""
    if getattr(sys, "frozen", False):
        exe = os.path.abspath(sys.executable)
        return exe if os.path.isfile(exe) else None
    found = marker()
    return found["launcher"] if found is not None else None
