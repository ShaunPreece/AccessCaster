"""Linux's `folders.open_focused`, through `xdg-open`, which hands the folder to the desktop's own
file browser.

Under GNOME, KDE and most desktops `xdg-open` passes the folder on and returns at once. Its generic
fallback runs the file browser itself and returns only when that window closes, so the exit status
is waited for only briefly: still running then means it is holding the window it opened.

The file browser takes the focus when the desktop lets it. A Wayland compositor may instead
announce that the window is ready without moving the user into it; nothing here can change that.
"""
import subprocess
import threading

_XDG_OPEN = "xdg-open"
# How long `xdg-open` is given to report a failure before it is taken to have opened the folder.
_ANSWER_S = 5.0


def open_focused(folder: str) -> None:
    process = subprocess.Popen([_XDG_OPEN, folder], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               start_new_session=True)
    try:
        _out, err = process.communicate(timeout=_ANSWER_S)
    except subprocess.TimeoutExpired:
        # Reaped when the file browser it is holding closes.
        threading.Thread(target=process.communicate, daemon=True, name="xdg-open").start()
        return
    if process.returncode:
        reason = (err or b"").decode("utf-8", "replace").strip()[-300:]
        raise OSError(f"xdg-open exited with status {process.returncode}"
                      + (f": {reason}" if reason else ""))
