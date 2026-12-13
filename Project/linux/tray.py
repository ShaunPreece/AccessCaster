"""Linux's `tray`: no icon. GNOME shows none without an extension, so on Linux the app runs on in
the background while its window is closed, and is found again the way any app is: by starting it.
A second start hands over to the running copy through a socket in the user's runtime directory,
and that copy shows and raises its window. Control+Q in the window quits (`native.frame`).

The socket takes two requests, each the whole of what a connection sends, and only from this
user's own processes: "open", with an activation token after a space, and "quit", which the
installer sends to replace this copy in an update (`linux/install_handoff.py`). Quit goes through
`request_quit`, as the user's does, so a desk part-way through a change keeps the app running.

Notifications are wx's NotificationMessage, which GTK sends to the desktop's notification
service. On Wayland a window is raised only with an activation token from whoever started it, so
the second start passes its own along with the request.
"""
from __future__ import annotations

import ctypes
import os
import socket
import struct
import subprocess
import threading
import time

import wx
import wx.adv
from gi.repository import GLib

import diagnostics
from linux import APP_ID

# Before the toolkit starts: GTK takes the program name as the window's app id, which is how the
# desktop matches the window to the installed app and its name.
GLib.set_prgname(APP_ID)
GLib.set_application_name("AccessCaster")

APP_NAME = "AccessCaster"
_SHOW_TIMEOUT_S = 10.0
_OPEN = b"open"
_QUIT = b"quit"
_CREDENTIALS = struct.Struct("3i")       # struct ucred: pid, uid, gid


def _socket_path() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return os.path.join(runtime, "AccessCaster.socket")


class Icon:
    """The running copy's side: what an icon would do, without one, and the socket a second start
    asks through."""

    def __init__(self, owner):
        self._owner = owner
        self._notice = None
        self._listener = None

    def add(self) -> None:
        path = _socket_path()
        try:
            os.unlink(path)       # left by a copy that ended without closing it; the lock is ours
        except FileNotFoundError:
            pass
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(path)
        os.chmod(path, 0o600)
        listener.listen(4)
        self._listener = listener
        threading.Thread(target=self._serve, args=(listener,), name="open-requests",
                         daemon=True).start()

    def remove(self) -> None:
        listener, self._listener = self._listener, None
        if listener is None:
            return
        listener.close()
        try:
            os.unlink(_socket_path())
        except FileNotFoundError:
            pass

    def destroy(self) -> None:
        self.remove()

    def _serve(self, listener) -> None:
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return              # closed by `remove`
            with connection:
                connection.settimeout(2.0)
                try:
                    if _peer_uid(connection) != os.getuid():
                        continue
                    request = connection.recv(4096)
                except OSError:
                    continue
            word, _, token = request.partition(b" ")
            if word == _OPEN:
                wx.CallAfter(self._open, token.decode(errors="ignore"))
            elif request == _QUIT:
                diagnostics.event("app.quit_requested", "the installer asked")
                wx.CallAfter(self._owner.request_quit)

    def _open(self, token: str) -> None:
        if token:
            for window in wx.GetTopLevelWindows():
                _set_activation_token(window, token)
        self._owner.open_window()

    def notify(self, text: str, title: str) -> None:
        wx.CallAfter(self._show_notice, text, title)

    def _show_notice(self, text: str, title: str) -> None:
        notice = wx.adv.NotificationMessage(title, text)
        notice.Bind(wx.adv.EVT_NOTIFICATION_MESSAGE_CLICK,
                    lambda _event: self._owner.notice_chosen())
        notice.Show()
        self._notice = notice        # held, or the click has nothing left to arrive at

    def post_open(self) -> None:
        wx.CallAfter(self._owner.open_window)

    def show_from_other_thread(self):
        shown = threading.Event()
        handle = []

        def show():
            handle.append(self._owner.show_window())
            shown.set()

        wx.CallAfter(show)
        return handle[0] if shown.wait(_SHOW_TIMEOUT_S) else None


def _peer_uid(connection) -> int:
    """The user id of the process at the other end of a connection, from the kernel."""
    raw = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _CREDENTIALS.size)
    return _CREDENTIALS.unpack(raw)[1]


def _set_activation_token(window, token: str) -> None:
    """Let `window`'s next raise use `token`, which Wayland asks for before it moves the focus."""
    gtk = ctypes.CDLL("libgtk-3.so.0")
    gtk.gtk_window_set_startup_id.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    gtk.gtk_window_set_startup_id(int(window.GetGtkWidget()), token.encode())


def install_app_menu(owner) -> None:
    """Linux has no app menu bar of the system's."""


def window_to_raise(handle: int) -> int:
    return handle


def quit_asked_by_user() -> bool:
    """wx asks its end-session question on Linux only when the session ends."""
    return False


def find_running(wait_s: float):
    """This user's running copy's socket, or None. The socket is in the user's own runtime
    directory, so another account's copy is never found."""
    path = _socket_path()
    deadline = time.monotonic() + wait_s
    while True:
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            probe.connect(path)
            probe.close()
            return path
        except OSError:
            probe.close()
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.2)


def open_running(running) -> None:
    token = os.environ.get("XDG_ACTIVATION_TOKEN") or os.environ.get("DESKTOP_STARTUP_ID") or ""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(2.0)
        try:
            connection.connect(running)
            connection.sendall(_OPEN + (b" " + token.encode() if token else b""))
        except OSError as exc:
            diagnostics.event("app.open_running_failed", str(exc))


def show_refusal(text: str) -> None:
    """A GTK message dialog, a real modal dialog to the screen reader, made with a wx app of its
    own since none is running yet."""
    app = wx.App()
    wx.MessageBox(text, APP_NAME, wx.OK | wx.ICON_WARNING)
    app.Destroy()


def open_log(path: str, folder: str) -> None:
    """With the desktop's own handler for the file, or for the folder when there is no log yet."""
    subprocess.Popen(["xdg-open", folder if path is None else path])
