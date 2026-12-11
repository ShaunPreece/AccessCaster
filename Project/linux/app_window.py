"""Linux's `app_window.raise_window`, through GTK as wx drives it: un-minimise the window, show it
and present it (`Raise`, which is `gtk_window_present`), asking the window manager to activate it.

THE WINDOW MANAGER DECIDES, AND ON WAYLAND IT OFTEN SAYS NO. A Wayland compositor moves the focus
to a window only with an activation token from the user's own action (xdg-activation), and a
request without one is commonly refused: GNOME then shows a notification that the app is ready
rather than moving the focus. So nothing here assumes the raise worked; the window's own active
state is read back.

ACTIVATION IS ASYNCHRONOUS. The answer arrives through the main loop, and the main thread, where
the window lives, cannot wait for it without blocking it. Called from another thread, the result
is whether the window became active within `_SETTLE_S`. Called on the main thread, it is whether
the window is shown and activation was asked for, and the settled outcome is logged as
`window.raise` once the answer has had time to arrive.

`handle` is a top-level window's `GetHandle()`, found again among wx's top-level windows.
"""
import threading
import time

import wx

import diagnostics

# How long the window manager is given to answer an activation before the outcome is judged.
_SETTLE_S = 0.5
# How long another thread waits for the main thread to run a call at all.
_MAIN_TIMEOUT_S = 2.0


def _find(handle: int):
    return next((window for window in wx.GetTopLevelWindows() if window.GetHandle() == handle),
                None)


def _bring(handle: int) -> bool:
    window = _find(handle)
    if window is None:
        return False
    if window.IsIconized():
        window.Iconize(False)
    if not window.IsShown():
        window.Show()
    window.Raise()
    return bool(window.IsShown())


def _is_active(handle: int) -> bool:
    window = _find(handle)
    return bool(window is not None and window.IsActive())


def _on_main(call):
    """`call()` on the main thread, waited for; None when the main thread did not run it in time."""
    done = threading.Event()
    result = []

    def run():
        try:
            result.append(call())
        finally:
            done.set()

    wx.CallAfter(run)
    done.wait(_MAIN_TIMEOUT_S)
    return result[0] if result else None


def _settled(handle: int) -> None:
    diagnostics.event("window.raise", "raised" if _is_active(handle) else "not raised")


def raise_window(handle: int) -> bool:
    if wx.GetApp() is None:
        return False
    if wx.IsMainThread():
        asked = _bring(handle)
        if asked:
            wx.CallLater(int(_SETTLE_S * 1000), _settled, handle)
        else:
            diagnostics.event("window.raise", "not raised", reason="no such window")
        return asked
    started = time.monotonic()
    if not _on_main(lambda: _bring(handle)):
        diagnostics.event("window.raise", "not raised", reason="no window, or no answer")
        return False
    while True:
        active = bool(_on_main(lambda: _is_active(handle)))
        if active or time.monotonic() - started >= _SETTLE_S:
            break
        time.sleep(0.02)
    diagnostics.event("window.raise", "raised" if active else "not raised",
                      waited_ms=round((time.monotonic() - started) * 1000))
    return active
