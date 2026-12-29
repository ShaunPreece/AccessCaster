"""Linux's install and self-update, offline: the installed-copy marker, the update platform and file
name, the installer (ProjectBuilds/linux/install.py) installing, reinstalling and updating in a
throwaway home, the hand-off unpacking a tarball and starting its installer, and the running copy's
socket answering "quit".

NOTHING REACHES THE USER'S OWN COPY. Every path is under a temporary folder: the home, the XDG
folders, the runtime directory with the socket, and the single-instance lock, so the running app's
lock and socket are never touched. Nothing is started: the installer's start and the hand-off's
Popen are replaced.

Run:  python DevTools/test_linux_install.py
"""
from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)

if sys.platform != "linux":
    print("Linux only: skipped.")
    sys.exit(0)

SCRATCH = tempfile.mkdtemp(prefix="acp-install-test-")
os.environ["XDG_RUNTIME_DIR"] = os.path.join(SCRATCH, "runtime")
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)

import _testkit  # noqa: E402
import app_updates  # noqa: E402
import autostart  # noqa: E402
import installed  # noqa: E402
import paths  # noqa: E402
from _testkit import check, check_in, check_true, patched  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402
from linux import APP_ID  # noqa: E402
from linux import install_handoff  # noqa: E402
from linux import tray as linux_tray  # noqa: E402
from mac import instance as posix_instance  # noqa: E402
from selfupdate import check as checks  # noqa: E402
from selfupdate import checker, downloader  # noqa: E402
from selfupdate.versions import UpdateVersion  # noqa: E402

INSTALLER_DIR = _bootstrap.repo_path("ProjectBuilds", "linux")
_spec = importlib.util.spec_from_file_location("linux_installer",
                                               os.path.join(INSTALLER_DIR, "install.py"))
installer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(installer)

PNG = bytes.fromhex("89504e470d0a1a0a")


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)
    os.chmod(path, mode)


def payload(version, where):
    """An unpacked release: the real installer, and a stand-in app."""
    top = os.path.join(where, f"AccessCaster-{version}-linux")
    for name in ("install.sh", "install.py", "uninstall.sh"):
        os.makedirs(top, exist_ok=True)
        shutil.copy(os.path.join(INSTALLER_DIR, name), top)
    write(os.path.join(top, "app", "version.py"), f'__version__ = "{version}"\n')
    write(os.path.join(top, "app", "tray.py"), "import sys\n")
    os.makedirs(os.path.join(top, "icons"))
    for size in (16, 48):
        with open(os.path.join(top, "icons", f"{size}.png"), "wb") as file:
            file.write(PNG)
    return top


def layout_in(home):
    layout = installer.Layout({"HOME": home, "XDG_RUNTIME_DIR": os.environ["XDG_RUNTIME_DIR"]})
    layout.lock = os.path.join(SCRATCH, "AccessCaster.lock")
    return layout


def tree(root):
    return sorted(os.listdir(root)) if os.path.isdir(root) else []


print("THE INSTALLER AGREES WITH THE APP")
check("the app id", installer.APP_ID, APP_ID)
check("the single-instance lock", installer.LOCK_PATH, posix_instance.LOCK_PATH)
check("the socket's name", installer.SOCKET_NAME, os.path.basename(linux_tray._socket_path()))
check("the quit request", installer.QUIT_REQUEST, linux_tray._QUIT)
check("the marker's name", installer.MARKER, installed.MARKER)
check_true("it gives up on a copy that will not quit before the app says the update failed",
           installer.QUIT_WITHIN_S < app_updates.NOT_BACK_WITHIN_S)
check_true("this run's socket is in the throwaway runtime folder",
           linux_tray._socket_path().startswith(SCRATCH))

print("\nTHE UPDATE PLATFORM")
check("a Linux x86_64 build is linux-x64", checks.platform_for("linux-x86_64"), "linux-x64")
check("a Linux ARM build has no folder", checks.platform_for("linux-aarch64"), None)
check("Windows is unchanged", checks.platform_for("win-amd64"), "windows-x64")
running = UpdateVersion.parse("3.4.1")
check("the Linux index", checks.index_url(running, "linux-x64"),
      "https://updates.slightperception.com/accesscaster/linux-x64/stable/index.json")
check("Linux downloads the tarball", downloader.file_name_for("3.5.0", "linux"),
      "AccessCaster-3.5.0-linux.tar.gz")
check("Windows downloads Setup", downloader.file_name_for("3.5.0", "win32"),
      "AccessCasterSetup-v3.5.0.exe")

print("\nTHE INSTALLED-COPY MARKER")
home = os.path.join(SCRATCH, "home")
root = os.path.join(home, ".local", "lib", "accesscaster")
app = os.path.join(root, "3.4.1", "app")
launcher = os.path.join(home, ".local", "bin", "accesscaster")
write(launcher, "#!/bin/sh\n", 0o755)
os.makedirs(app)
with patched((paths, {"RESOURCE_DIR": app})):
    check("no marker is not installed", installed.launcher(), None)
    check("so autostart refuses", autostart.app_exe(), None)
    check("and updates are not checked on their own", app_updates._auto_check_allowed(), False)
    write(os.path.join(app, installed.MARKER), json.dumps({"launcher": launcher, "root": root}))
    check("a marker names the launcher", installed.launcher(), launcher)
    check("which autostart starts", autostart.app_exe(), launcher)
    check("and the automatic check runs", app_updates._auto_check_allowed(), True)
    config = os.path.join(SCRATCH, "config")
    os.environ["XDG_CONFIG_HOME"] = config
    reply = autostart.set_enabled(True)
    check("autostart can be switched on", reply["ok"], True)
    with open(os.path.join(config, "autostart", "AccessCaster.desktop"), encoding="utf-8") as f:
        check_in("the entry starts the launcher at sign-in", f"Exec={launcher} --startup",
                 f.read())
    check("and reads back as this copy's", autostart.state()["message"].startswith(
        "AccessCaster starts when you sign in, in"), True)
    autostart.set_enabled(False)
    os.chmod(launcher, 0o644)
    check("a launcher that is not executable is not installed", installed.launcher(), None)
    os.chmod(launcher, 0o755)
    write(os.path.join(app, installed.MARKER),
          json.dumps({"launcher": launcher, "root": os.path.join(SCRATCH, "elsewhere")}))
    check("a marker for another folder is not this copy's", installed.launcher(), None)
    write(os.path.join(app, installed.MARKER), "not json")
    check("an unreadable marker is not installed", installed.launcher(), None)
shutil.rmtree(home)

print("\nINSTALLING")
home = os.path.join(SCRATCH, "home")
layout = layout_in(home)
first = payload("3.4.1", os.path.join(SCRATCH, "p1"))
check("it installs", installer.install(first, layout, False, "/usr/bin/python3"), "3.4.1")
check("current names the version", os.readlink(layout.current), "3.4.1")
check("the install folder holds the version, current and the uninstaller", tree(layout.root),
      ["3.4.1", "current", "uninstall.sh"])
with open(os.path.join(layout.current, "app", installed.MARKER), encoding="utf-8") as f:
    check("the marker names the launcher and the folder", json.load(f),
          {"launcher": layout.launcher, "root": layout.root})
check_true("the app is compiled", os.path.isdir(os.path.join(layout.current, "app",
                                                             "__pycache__")))
with open(layout.launcher, encoding="utf-8") as f:
    text = f.read()
check_in("the launcher runs the system's Python on current's tray.py",
         f"exec /usr/bin/python3 {layout.current}/app/tray.py \"$@\"", text)
check_true("the launcher is executable", os.stat(layout.launcher).st_mode & stat.S_IXUSR)
with open(layout.desktop, encoding="utf-8") as f:
    desktop = f.read()
for line in ("Name=AccessCaster", f"Exec={layout.launcher}", f"Icon={APP_ID}",
             f"StartupWMClass={APP_ID}", "Categories=AudioVideo;Audio;"):
    check_in(f"the menu entry has {line.split('=')[0]}", line + "\n", desktop)
if shutil.which("desktop-file-validate"):
    done = subprocess.run(["desktop-file-validate", layout.desktop], capture_output=True,
                          text=True)
    check("the menu entry validates", (done.returncode, done.stdout + done.stderr), (0, ""))
check_true("the icon is in the theme", os.path.isfile(
    os.path.join(layout.icons, "48x48", "apps", f"{APP_ID}.png")))
with open(layout.uninstaller, encoding="utf-8") as f:
    uninstaller = f.read()
check("the uninstaller has every path filled in", re.findall(r"@[A-Z_]+@", uninstaller), [])
done = subprocess.run(["sh", "-n", layout.uninstaller], capture_output=True)
check("and parses", done.returncode, 0)

print("\nREINSTALLING AND A NEW VERSION")
check("the same version reinstalls", installer.install(first, layout, False, "/usr/bin/python3"),
      "3.4.1")
check("leaving one version", tree(layout.root), ["3.4.1", "current", "uninstall.sh"])
second = payload("3.5.0", os.path.join(SCRATCH, "p2"))
installer.install(second, layout, False, "/usr/bin/python3")
check("a new version replaces the old", tree(layout.root), ["3.5.0", "current", "uninstall.sh"])
check("and current names it", os.readlink(layout.current), "3.5.0")

print("\nWHAT STOPS AN INSTALL")
held = os.open(layout.lock, os.O_RDONLY)
fcntl.flock(held, fcntl.LOCK_EX)
try:
    installer.install(first, layout, False, "/usr/bin/python3")
    refused = ""
except installer.Failed as exc:
    refused = str(exc)
os.close(held)
check_in("a running copy stops it", "AccessCaster is running", refused)
check("and nothing changed", os.readlink(layout.current), "3.5.0")
os.rename(layout.launcher, layout.launcher + ".ours")
write(layout.launcher, "#!/bin/sh\necho someone else\n", 0o755)
try:
    installer.install(first, layout, False, "/usr/bin/python3")
    refused = ""
except installer.Failed as exc:
    refused = str(exc)
check_in("a launcher it did not write stops it", "was not written by", refused)
with open(layout.launcher, encoding="utf-8") as f:
    check("and that file is left alone", f.read(), "#!/bin/sh\necho someone else\n")
os.replace(layout.launcher + ".ours", layout.launcher)
broken = payload("3.6.0", os.path.join(SCRATCH, "p3"))
write(os.path.join(broken, "app", "tray.py"), "def (:\n")
try:
    installer.install(broken, layout, False, "/usr/bin/python3")
    refused = ""
except installer.Failed as exc:
    refused = str(exc)
check_in("an app this Python cannot compile stops it", "does not run on", refused)
check("and nothing changed", tree(layout.root), ["3.5.0", "current", "uninstall.sh"])


class RunningCopy:
    """A copy holding the lock and listening on the socket, which lets the lock go when it is
    asked to quit, unless it is told to stay."""

    def __init__(self, layout, stays=False):
        self.requests = []
        self.stays = stays
        self.socket = layout.socket
        self.lock = os.open(layout.lock, os.O_RDONLY | os.O_CREAT, 0o644)
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(layout.socket)
        self.listener.listen(1)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        connection, _ = self.listener.accept()
        with connection:
            self.requests.append(connection.recv(4096))
        if not self.stays:
            self.close()

    def close(self):
        if self.lock is not None:
            os.close(self.lock)
            self.lock = None
        self.listener.close()
        try:
            os.unlink(self.socket)
        except FileNotFoundError:
            pass


print("\nUPDATING")
started = []
copy = RunningCopy(layout)
with patched((installer, {"start": lambda lay, args: started.append(args)})):
    check("an update installs", installer.install(first, layout, True, "/usr/bin/python3"),
          "3.4.1")
check("after asking the running copy to quit", copy.requests, [b"quit"])
check("current names the update", os.readlink(layout.current), "3.4.1")
check("the old version is gone", tree(layout.root), ["3.4.1", "current", "uninstall.sh"])
copy.close()

copy = RunningCopy(layout, stays=True)
with patched((installer, {"start": lambda lay, args: started.append(args),
                          "QUIT_WITHIN_S": 0.5})):
    try:
        installer.install(second, layout, True, "/usr/bin/python3")
        refused = ""
    except installer.Failed as exc:
        refused = str(exc)
copy.close()
check_in("a copy that does not quit stops the update", "did not close", refused)
check("and nothing changed", (os.readlink(layout.current), tree(layout.root)),
      ("3.4.1", ["3.4.1", "current", "uninstall.sh"]))
check("and nothing was started", started, [])

started.clear()
with patched((installer, {"start": lambda lay, args: started.append(args),
                          "install_icons": lambda *a: 1 / 0})):
    try:
        installer.install(second, layout, True, "/usr/bin/python3")
    except ZeroDivisionError:
        pass
check("a failure after the copy quit starts the app again", started, [["--updated"]])

with patched((installer, {"start": lambda lay, args: started.append(args)})):
    os.remove(os.path.join(layout.current, "app", installed.MARKER))
    try:
        installer.install(second, layout, True, "/usr/bin/python3")
        refused = ""
    except installer.Failed as exc:
        refused = str(exc)
check_in("there is nothing to update without an installed copy", "no installed", refused)


print("\nTHE HAND-OFF")


def tarball(source, path, extra=None):
    with tarfile.open(path, "w:gz") as archive:
        archive.add(source, arcname=os.path.basename(source))
        if extra is not None:
            info = tarfile.TarInfo(extra)
            info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
    return path


updates = os.path.join(SCRATCH, "updates")
os.makedirs(updates)
good = tarball(second, os.path.join(updates, "AccessCaster-3.5.0-linux.tar.gz"))
launches = []


def popen(args, **kwargs):
    launches.append((args, kwargs))


hand_root = os.path.join(SCRATCH, "handoff-root")
os.makedirs(hand_root)
marker = {"launcher": layout.launcher, "root": hand_root}
with patched((install_handoff.installed, {"marker": lambda: marker}),
             (install_handoff.subprocess, {"Popen": popen})):
    install_handoff.start(good)
    args, kwargs = launches[0]
    unpacked = [name for name in os.listdir(hand_root) if name.startswith(".update-")]
    check("it unpacks beside the install", len(unpacked), 1)
    script = os.path.join(hand_root, unpacked[0], "AccessCaster-3.5.0-linux", "install.sh")
    check("and runs the tarball's installer to update", args, ["/bin/sh", script, "--update"])
    check_true("in a session of its own, so it outlives this process",
               kwargs.get("start_new_session"))
    check("from its own folder", kwargs.get("cwd"), os.path.dirname(script))
    check_true("with its output in the log beside the tarball",
               os.path.isfile(os.path.join(updates, install_handoff.LOG_NAME)))
    shutil.rmtree(os.path.join(hand_root, unpacked[0]))

    for label, path in (
            ("a damaged tarball", os.path.join(updates, "damaged.tar.gz")),
            ("one reaching out of its folder", tarball(second, os.path.join(updates, "out.tgz"),
                                                       extra="../escaped")),
            ("one with no installer", tarball(os.path.join(second, "icons"),
                                              os.path.join(updates, "none.tgz")))):
        if label == "a damaged tarball":
            with open(path, "wb") as f:
                f.write(b"not a tarball")
        try:
            install_handoff.start(path)
            raised = False
        except OSError:
            raised = True
        check_true(f"{label} raises", raised)
        check("and leaves nothing behind", os.listdir(hand_root), [])
    check_true("nothing escaped", not os.path.exists(os.path.join(SCRATCH, "escaped")))

    def refuse(args, **kwargs):
        raise OSError("refused")

    with patched((install_handoff.subprocess, {"Popen": refuse})):
        try:
            install_handoff.start(good)
            raised = False
        except OSError:
            raised = True
    check_true("an installer that cannot start raises", raised)
    check("and leaves nothing behind", os.listdir(hand_root), [])

with patched((install_handoff.installed, {"marker": lambda: None})):
    try:
        install_handoff.start(good)
        raised = ""
    except OSError as exc:
        raised = str(exc)
check_in("a copy that is not installed cannot update itself", "not an installed one", raised)

print("\nA SIGNED LINUX UPDATE, DOWNLOADED FROM LOCAL FILES")
private = Ed25519PrivateKey.generate()
key_hex = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
artifact = open(good, "rb").read()
document = json.dumps({"version": "3.5.0", "url": "https://example.invalid/linux.tar.gz",
                       "sha256": hashlib.sha256(artifact).hexdigest(),
                       "notes": "Linux.", "released": "2026-12-10"}).encode()
files = {checks.index_url(running, "linux-x64"): document,
         checks.signature_url(running, "linux-x64"): private.sign(document)}
result = checker.run(running, "", get=files.get, public_key_hex=key_hex, platform="linux-x64")
check("the Linux index verifies and offers the update", result.verdict, checks.AVAILABLE)
check("a missing index, as before Linux is published, is a quiet could-not-check",
      checker.run(running, "", get={}.get, public_key_hex=key_hex,
                  platform="linux-x64").verdict, checks.COULD_NOT_CHECK)


def open_url(url):
    check("the download is the index's url", url, "https://example.invalid/linux.tar.gz")
    return io.BytesIO(artifact)


folder = os.path.join(SCRATCH, "downloads")
outcome, path = downloader.download(result.index, folder, open_url=open_url)
check("the tarball downloads and matches", (outcome, os.path.basename(path or "")),
      (downloader.READY, "AccessCaster-3.5.0-linux.tar.gz"))

print("\nTHE SOCKET'S QUIT")


class Owner:
    def __init__(self):
        self.calls = []

    def request_quit(self):
        self.calls.append("quit")

    def open_window(self):
        self.calls.append("open")


owner = Owner()
icon = linux_tray.Icon(owner)
with patched((linux_tray.wx, {"CallAfter": lambda fn, *args: fn(*args)})):
    icon.add()
    try:
        for request in (b"quit now", b"quitter", b"quit", b"open"):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
                c.connect(linux_tray._socket_path())
                c.sendall(request)
            time.sleep(0.2)
    finally:
        icon.remove()
check("quit is answered only as the whole request, through request_quit", owner.calls,
      ["quit", "open"])
check("the peer's user is read from the kernel", linux_tray._CREDENTIALS.size, 12)

shutil.rmtree(SCRATCH, ignore_errors=True)
print()
sys.exit(_testkit.finish())
