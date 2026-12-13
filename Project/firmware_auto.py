"""AccessCaster - the desk's firmware check, made automatically: once for each desk each time the
app runs, soon after the desk connects, when AccessCaster checks for its own updates at start-up
(`app_updates.checks_at_start`).

ASKING, NEVER INSTALLING. A check is the touchscreen's Check for Update (`firmware.check_unasked`):
one request, answered within a second, that changes nothing unless RODE has something newer, when
the desk records the version it is offered. Installing stays a choice made on Device > Hardware.

NOTHING IS WRITTEN TO A DESK WHOSE AS-FOUND QUESTION IS OPEN (`baseline.settled`). The as-found
backup has to record the desk before this app changes anything, so a desk met for the first time
is left alone until its offer has been taken or declined. Nor is anything written while a job is
running, or while the desk is recording or in a call.

WHO IS TOLD. A version found is asked in the window, with Device > Hardware's install question, as
the app's own update is (`app_updates`): at once if the window is in front, otherwise the next time
it comes to the front (`ask_in_window`, installed by `tray.py`). Once per version per desk; every
other outcome is only logged.

Installed copies only (`ALLOWED`): a DevTools run starts the service too, and must not write to a
desk unasked. The desk simulator sets it, since every write there reaches a simulated desk.
"""
from __future__ import annotations

import threading
import time

import app_updates
import baseline
import desk_live
import devices
import diagnostics
import firmware
import installed
import settings_file

# settings.json key, {USB serial: the firmware version that desk was last asked about}.
_TOLD_KEY = "firmware_check_told"

# How long after a desk connecting before its check: the reconnect's own reads and the as-found
# offer come first, and an update can wait a minute.
SETTLE_S = 60
# How often a desk not yet checked this run is looked at again: one whose as-found question was
# still open, or that was busy recording or in a call.
POLL_S = 600

ALLOWED = installed.launcher() is not None

# Installed by tray.py: asks a waiting question at once if the window is in front, and otherwise
# leaves it for the next time it is. None in a DevTools run, where a found version is only logged.
ask_in_window = None

_lock = threading.Lock()
_wake = threading.Event()
_started = False
_checked = set()        # the serials checked since the app started
_ask = False            # a found version is waiting to be asked in the window


def start() -> None:
    """Follow the desk connecting, and keep the schedule. Called once, from `service.start`."""
    global _started
    if _started or not ALLOWED:
        return
    _started = True
    desk_live.Follower("firmware check", (), on_connected=lambda _gap: _wake.set()).start()
    threading.Thread(target=_loop, daemon=True, name="firmware-check").start()


def _loop() -> None:
    while True:
        _wake.wait(POLL_S)
        _wake.clear()
        time.sleep(SETTLE_S)
        try:
            check_if_due()
        except Exception as exc:
            diagnostics.event("firmware.auto_failed", f"{exc}")


def _per_desk(key: str) -> dict:
    got = settings_file.load().get(key)
    return dict(got) if isinstance(got, dict) else {}


def check_if_due() -> dict | None:
    """Check the connected desk if it has not been checked since the app started and nothing
    stands in the way. The check's reply, or None when none was made."""
    serial = desk_live.serial()
    if not app_updates.checks_at_start() or serial in _checked:
        return None
    if not baseline.settled(serial, devices.get_active_device().product_id):
        return None
    reply = firmware.check_unasked(serial)
    if reply.get("skipped"):
        # Not counted as checked, so the next look tries again.
        diagnostics.event("firmware.auto_skipped", reply["skipped"])
        return reply
    _checked.add(serial)
    update = reply.get("firmware_update") or {}
    diagnostics.event("firmware.auto_checked", reply.get("message") or "",
                      available=bool(update.get("available")))
    if update.get("available"):
        _tell(serial, update.get("version") or "")
    return reply


def _tell(serial: str, version: str) -> None:
    """Ask once per version per desk: the desk goes on offering an update it has not installed,
    and being asked on every start would be a nag. Device > Hardware still offers it."""
    global _ask
    told = _per_desk(_TOLD_KEY)
    if told.get(serial) == version:
        return
    settings_file.update(**{_TOLD_KEY: {**told, serial: version}})
    diagnostics.event("firmware.auto_found", version or "a version with no number")
    with _lock:
        _ask = True
    if ask_in_window is not None:
        ask_in_window()


def take_ask() -> bool:
    """True once per found version; the window asks as it comes to the front."""
    global _ask
    with _lock:
        asked, _ask = _ask, False
    return asked
