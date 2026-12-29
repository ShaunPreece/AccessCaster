"""The main mix clip warning's exit (Project/clip_warning.py), offline: `stop_clip_warning` ends the
supervisor and closes its meter, including one still opening when the exit comes. A meter left open
at exit kills the process on macOS. Nothing touches a desk or an audio device.

Run: python DevTools/test_clip_warning.py
"""
from __future__ import annotations

import sys
import threading
import time

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import clip_warning
import meters
from _testkit import check, patched

STREAMS = {"ok": True, "streams": [{"id": "in-main", "name": "Main Stereo", "flow": meters.RECORDING,
                                    "role": "main"}]}


class FakeWatcher:
    made: list = []

    def __init__(self, *_args, opening_s=0.0, **_kwargs):
        self.opening_s = opening_s
        self.open = False
        self.error = ""
        FakeWatcher.made.append(self)

    def start(self) -> bool:
        time.sleep(self.opening_s)
        self.open = True
        return True

    def stop(self) -> None:
        self.open = False

    @property
    def running(self) -> bool:
        return self.open


def reset() -> None:
    FakeWatcher.made.clear()
    clip_warning._clip_quit.clear()
    clip_warning._clip_wake.clear()
    clip_warning._clip_watcher = None
    clip_warning._clip_supervisor = None


def wait_for(test, timeout=2.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.01)
    return False


with patched((clip_warning, {"clip_warning_on": lambda: True}),
             (meters, {"desk_streams": lambda: STREAMS, "Watcher": FakeWatcher})):
    reset()
    clip_warning.start_clip_warning()
    check("the supervisor opens the meter", wait_for(lambda: clip_warning._clip_watcher), True)
    clip_warning.stop_clip_warning()
    check("the exit closes it", [w.open for w in FakeWatcher.made], [False])
    check("and ends the supervisor", any(t.name == "clip-warning" for t in threading.enumerate()),
          False)

    reset()
    meters.Watcher = lambda *a, **k: FakeWatcher(*a, opening_s=0.3, **k)
    clip_warning.start_clip_warning()
    wait_for(lambda: FakeWatcher.made)
    clip_warning.stop_clip_warning()
    check("a meter still opening at the exit is closed too", [w.open for w in FakeWatcher.made],
          [False])
    check("and never kept", clip_warning._clip_watcher, None)

print("THE MAIN MIX STREAM: named, or taken from the hardware")


def inputs(*roles) -> dict:
    return {"ok": True, "reason": "", "streams": [
        {"id": f"in-{role or 'unknown'}", "name": role, "flow": meters.RECORDING, "role": role}
        for role in roles]}


with patched((meters, {"ROLES_FROM_HARDWARE": False})):
    check("where roles come from names, an input of no known role stands in for a missing main mix",
          clip_warning._main_mix_stream(inputs("chat", ""))["id"], "in-unknown")
    check("but Chat never does", clip_warning._main_mix_stream(inputs("chat")), None)
    # Windows lists the desk's inputs in no fixed order, and RODE's ASIO driver finds no inputs or
    # outputs while anything holds the multitrack one.
    for order in (("multitrack", "chat"), ("chat", "multitrack"), ("", "multitrack")):
        check(f"with the channels sent separately, nothing is opened: {order}",
              clip_warning._main_mix_stream(inputs(*order)), None)
with patched((meters, {"ROLES_FROM_HARDWARE": True})):
    check("where they come from the hardware, nothing else is taken for it",
          clip_warning._main_mix_stream(inputs("chat", "")), None)
    check("and the main mix is taken when it is there",
          clip_warning._main_mix_stream(STREAMS)["id"], "in-main")

print("SWITCHED ON WHILE THE CHANNELS ARE SENT SEPARATELY")
saved = {}
FakeWatcher.made.clear()
with patched((meters, {"desk_streams": lambda: inputs("chat", "multitrack"), "Watcher": FakeWatcher}),
             (clip_warning.settings_file, {"update": saved.update})):
    reply = clip_warning.action_set_clip_warning(True)
    check("the setting is kept", saved, {"clip_warning": True})
    check("the reply says the warning is paused, and why", reply["message"],
          f"The main mix will be announced when it clips. {clip_warning.MULTITRACK_PAUSE}")
    check("and the supervisor gives the same reason", clip_warning._clip_start(),
          clip_warning.MULTITRACK_PAUSE)
    check("with no meter opened", FakeWatcher.made, [])

sys.exit(_testkit.finish())
