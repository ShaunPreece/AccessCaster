"""Install AccessCaster for this user from the unpacked tarball this file is in, or update the
installed copy. `install.sh` runs it once it has checked the system has what the app needs.

    ~/.local/lib/accesscaster/<version>/app/    the app: tray.py and the rest, and installed.json
    ~/.local/lib/accesscaster/current           a link to the version that runs
    ~/.local/lib/accesscaster/uninstall.sh
    ~/.local/bin/accesscaster                   the launcher: the system's python3 on current's tray.py
    $XDG_DATA_HOME/applications/<APP_ID>.desktop        the menu entry
    $XDG_DATA_HOME/icons/hicolor/<n>x<n>/apps/<APP_ID>.png

The user's own data (`paths.DATA_DIR`, $XDG_DATA_HOME/AccessCaster) is never touched.

THE NEW VERSION IS MADE READY BEFORE THE RUNNING ONE IS ASKED TO GO: copied, marked and compiled in
a staging folder beside the versions, so the only step between the old copy quitting and the new
one starting is a rename and a link. `current` is replaced with a rename, so it always names a
whole version.

`--update` is the app updating itself (`linux/install_handoff.py`): it asks the running copy to
quit through its socket, as the user's Quit does, so a desk part-way through a change keeps it
running; waits for the single-instance lock to come free; swaps; and starts the new copy with its
window open. When the copy does not quit in time nothing changes. When anything fails after it
has quit, whatever `current` names is started again, so the app comes back either way, and the
version it comes back on tells it whether the update took.

Without `--update` a running copy stops the install: replacing the files under a running app is
not safe, and quitting it is the user's call.
"""
from __future__ import annotations

import compileall
import fcntl
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time

# The same values as the app's: `linux.APP_ID`, `mac.instance.LOCK_PATH` (which Linux's
# `instance` uses) and the socket in `linux/tray.py`. DevTools/test_linux_install.py compares them.
APP_ID = "io.github.ShaunPreece.AccessCaster"
LOCK_PATH = "/tmp/AccessCaster.lock"
SOCKET_NAME = "AccessCaster.socket"
QUIT_REQUEST = b"quit"
MARKER = "installed.json"     # `installed.MARKER`

# A line every launcher this installer writes carries, so a file of the same name that it did not
# write is never replaced or removed.
LAUNCHER_TAG = "# AccessCaster launcher, written by its installer."

# How long an update waits for the running copy to quit. Under the 180 seconds after which the
# app's update dialog says the update has not installed (`app_updates.NOT_BACK_WITHIN_S`), so by
# then this has given up and changed nothing.
QUIT_WITHIN_S = 120

UPDATED_ARG = "--updated"
_VERSION = re.compile(r'^__version__\s*=\s*"([^"]+)"', re.M)
# The names this installer makes in the install folder, and so the only ones it removes.
_OURS = re.compile(r"^(\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?|\.staging-\d+|\.old-\d+|\.update-.+)$")


class Failed(Exception):
    """Ends the install with a sentence for the user."""


class Layout:
    """Where everything goes, from this user's home and XDG variables."""

    def __init__(self, env):
        home = env.get("HOME") or os.path.expanduser("~")
        data = env.get("XDG_DATA_HOME", "")
        if not os.path.isabs(data):
            data = os.path.join(home, ".local", "share")
        runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self.root = os.path.join(home, ".local", "lib", "accesscaster")
        self.current = os.path.join(self.root, "current")
        self.uninstaller = os.path.join(self.root, "uninstall.sh")
        self.launcher = os.path.join(home, ".local", "bin", "accesscaster")
        self.desktop = os.path.join(data, "applications", f"{APP_ID}.desktop")
        self.icons = os.path.join(data, "icons", "hicolor")
        self.data_dir = os.path.join(data, "AccessCaster")
        self.socket = os.path.join(runtime, SOCKET_NAME)
        self.lock = LOCK_PATH


def say(text: str) -> None:
    print(text, flush=True)


def read_version(app: str) -> str:
    try:
        with open(os.path.join(app, "version.py"), encoding="utf-8") as file:
            found = _VERSION.search(file.read())
    except OSError:
        found = None
    if found is None:
        raise Failed("This folder does not hold a complete copy of AccessCaster.")
    return found.group(1)


def is_installed(layout: Layout) -> bool:
    return os.path.isfile(os.path.join(layout.current, "app", MARKER))


def check_launcher_is_ours(layout: Layout) -> None:
    """Stop before anything changes when the launcher's name is taken by a file this installer
    did not write."""
    try:
        with open(layout.launcher, encoding="utf-8", errors="replace") as file:
            text = file.read(4096)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise Failed(f"Could not read {layout.launcher}: {exc.strerror}. Nothing has been "
                     "changed.") from exc
    if LAUNCHER_TAG not in text:
        raise Failed(f"{layout.launcher} already exists and was not written by AccessCaster's "
                     "installer, so it has been left alone. Move it, then run this again. "
                     "Nothing has been changed.")


def stage(payload: str, layout: Layout, python: str) -> str:
    """The new version, complete, in a staging folder in the install folder: the app, its marker
    and its compiled files. Compiling here also proves this Python can read every file."""
    staged = os.path.join(layout.root, f".staging-{os.getpid()}")
    shutil.rmtree(staged, ignore_errors=True)
    os.makedirs(layout.root, exist_ok=True)
    app = os.path.join(staged, "app")
    shutil.copytree(os.path.join(payload, "app"), app,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    with open(os.path.join(app, MARKER), "w", encoding="utf-8") as file:
        json.dump({"launcher": layout.launcher, "root": layout.root}, file)
    if not compileall.compile_dir(app, quiet=1):
        shutil.rmtree(staged, ignore_errors=True)
        raise Failed(f"This version of AccessCaster does not run on {python}. Nothing has been "
                     "changed.")
    return staged


def take_lock(path: str):
    """The single-instance lock, taken without waiting, or None while a copy holds it. Opened as
    the app opens it, read-only, so a file another account created still locks."""
    fd = os.open(path, os.O_RDONLY | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def ask_to_quit(path: str) -> bool:
    """Ask this user's running copy to quit, as its Quit does. False when no copy answers."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(2.0)
        try:
            connection.connect(path)
            connection.sendall(QUIT_REQUEST)
        except OSError:
            return False
    return True


def wait_for_lock(path: str, within_s: float):
    deadline = time.monotonic() + within_s
    while True:
        fd = take_lock(path)
        if fd is not None or time.monotonic() >= deadline:
            return fd
        time.sleep(0.25)


def swap(staged: str, layout: Layout, version: str) -> None:
    """Move the staged version into place and point `current` at it."""
    final = os.path.join(layout.root, version)
    aside = os.path.join(layout.root, f".old-{os.getpid()}")
    if os.path.lexists(final):
        os.rename(final, aside)
    try:
        os.rename(staged, final)
    except OSError:
        if os.path.lexists(aside):
            os.rename(aside, final)
        raise
    link = os.path.join(layout.root, ".current-new")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(version, link)
    os.replace(link, layout.current)


def remove_others(layout: Layout, version: str, keep: str) -> None:
    """Remove the versions this one replaces, and what an interrupted install left: only names
    this installer makes, and never `keep`, the folder this install is running from."""
    keep = os.path.realpath(keep)
    for name in os.listdir(layout.root):
        path = os.path.join(layout.root, name)
        if name == version or not _OURS.match(name) or os.path.islink(path):
            continue
        if keep == os.path.realpath(path) or keep.startswith(os.path.realpath(path) + os.sep):
            continue
        shutil.rmtree(path, ignore_errors=True)


def write_file(path: str, text: str, mode: int = 0o644) -> None:
    """Written whole, then renamed into place."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    partial = path + ".partial"
    with open(partial, "w", encoding="utf-8") as file:
        file.write(text)
    os.chmod(partial, mode)
    os.replace(partial, path)


def exec_argument(arg: str) -> str:
    """One argument as a desktop entry's Exec value holds it (`linux/autostart.py` says how)."""
    arg = arg.replace("%", "%%")
    if re.fullmatch(r"[A-Za-z0-9_./+,:@-]+", arg):
        return arg
    quoted = re.sub(r'(["`$\\])', r"\\\1", arg)
    return '"' + quoted.replace("\\", "\\\\") + '"'


def launcher_text(python: str, layout: Layout) -> str:
    tray = os.path.join(layout.current, "app", "tray.py")
    return (f"#!/bin/sh\n{LAUNCHER_TAG}\n"
            f'exec {shlex.quote(python)} {shlex.quote(tray)} "$@"\n')


def desktop_text(layout: Layout) -> str:
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.5",
        "Name=AccessCaster",
        "Comment=Control a RODECaster Pro II or Duo from the keyboard, with a screen reader",
        f"Exec={exec_argument(layout.launcher)}",
        f"Icon={APP_ID}",
        "Terminal=false",
        "StartupNotify=true",
        f"StartupWMClass={APP_ID}",
        "Categories=AudioVideo;Audio;",
        "",
    ])


def install_icons(payload: str, layout: Layout) -> None:
    folder = os.path.join(payload, "icons")
    for name in sorted(os.listdir(folder)):
        size, ext = os.path.splitext(name)
        if ext != ".png" or not size.isdigit():
            continue
        target = os.path.join(layout.icons, f"{size}x{size}", "apps", f"{APP_ID}.png")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(folder, name), target + ".partial")
        os.replace(target + ".partial", target)
    # GTK ignores an icon cache older than the theme's folder, so the new icons are seen.
    os.utime(layout.icons)


def uninstaller_text(payload: str, layout: Layout) -> str:
    with open(os.path.join(payload, "uninstall.sh"), encoding="utf-8") as file:
        text = file.read()
    values = {"@ROOT@": layout.root, "@LAUNCHER@": layout.launcher,
              "@DESKTOP@": layout.desktop, "@ICONS@": layout.icons,
              "@APP_ID@": APP_ID, "@DATA@": layout.data_dir, "@LOCK@": layout.lock,
              "@TAG@": LAUNCHER_TAG}
    for key, value in values.items():
        text = text.replace(key, shlex.quote(value))
    return text


def start(layout: Layout, args: list[str]) -> None:
    """Start the installed app, detached from this process and its session."""
    subprocess.Popen([layout.launcher] + args, start_new_session=True, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, cwd=os.path.expanduser("~"))


def install(payload: str, layout: Layout, update: bool, python: str) -> str:
    app = os.path.join(payload, "app")
    version = read_version(app)
    if update and not is_installed(layout):
        raise Failed("There is no installed AccessCaster to update. Nothing has been changed.")
    check_launcher_is_ours(layout)
    if not update:
        lock = take_lock(layout.lock)
        if lock is None:
            raise Failed("AccessCaster is running, in this account or another. Quit it, with "
                         "Control+Q in its window, then run this again. Nothing has been "
                         "changed.")
        os.close(lock)

    say(f"Preparing AccessCaster version {version}.")
    staged = stage(payload, layout, python)
    try:
        if update:
            say("Asking the running AccessCaster to close.")
            ask_to_quit(layout.socket)
            lock = wait_for_lock(layout.lock, QUIT_WITHIN_S)
            if lock is None:
                raise Failed("AccessCaster did not close, so the update was not installed. "
                             "Nothing has been changed.")
        else:
            lock = take_lock(layout.lock)
            if lock is None:
                raise Failed("AccessCaster started while it was being installed. Quit it, then "
                             "run this again. Nothing has been changed.")
        try:
            swap(staged, layout, version)
            write_file(layout.launcher, launcher_text(python, layout), 0o755)
            write_file(layout.desktop, desktop_text(layout))
            install_icons(payload, layout)
            write_file(layout.uninstaller, uninstaller_text(payload, layout), 0o755)
        except BaseException:
            if update and is_installed(layout):
                start(layout, [UPDATED_ARG])
            raise
        finally:
            os.close(lock)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    remove_others(layout, version, payload)
    return version


def main(argv: list[str]) -> int:
    if argv not in ([], ["--update"]):
        say("Usage: sh install.sh")
        return 2
    update = argv == ["--update"]
    payload = os.path.dirname(os.path.abspath(__file__))
    layout = Layout(os.environ)
    try:
        version = install(payload, layout, update, sys.executable)
    except Failed as exc:
        say(str(exc))
        return 1
    except OSError as exc:
        say(f"AccessCaster could not be installed: {exc}")
        return 1
    if update:
        start(layout, [UPDATED_ARG])
        say(f"AccessCaster version {version} is installed and starting.")
        # The unpacked update is in the install folder; the next install clears anything left.
        top = os.path.dirname(payload)
        if os.path.basename(top).startswith(".update-"):
            shutil.rmtree(top, ignore_errors=True)
        return 0
    say(f"AccessCaster version {version} is installed. Start it from your applications menu, "
        f"or with the command {layout.launcher}.")
    say(f"To uninstall it, run {layout.uninstaller}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
