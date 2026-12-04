"""A lost encoder put back on the virtual faders and monitor (Project/encoder_home.py), offline: a
turn nothing follows does it, a turn a level follows does not, nor one while a channel button holds
the encoder, nor one against the stop of the ring entry the encoder last moved, and it is not
repeated until a level moves.
Nothing touches a desk.

Run: python DevTools/test_encoder_home.py
"""
from __future__ import annotations

import sys
from types import SimpleNamespace

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import desk_model
import devices
import encoder_home
from _testkit import as_device, check, patched

NOW = [100.0]
FIXES = []
MONITOR_KEY = ("OUTPUT", 0)


def turn(step):
    return SimpleNamespace(name="encoderSignal", kind="pair", value=[(step, "int"), (True, "bool")])


def press():
    return SimpleNamespace(name="encoderPressed", kind="bool", value=True)


def monitor_moved():
    return SimpleNamespace(name="outputMonLevel", kind="float", value=0.5, key=MONITOR_KEY)


def fader_moved(index):
    return SimpleNamespace(name="faderLevel", kind="int", value=64,
                           key=("PHYSICALINTERFACE", 0, "FADER", index))


def watcher():
    return encoder_home.Watcher(lambda: FIXES.append(1))


def later(w, seconds=0.5):
    NOW[0] += seconds
    w._check()


def working_turn(w, step, moved):
    w._push(turn(step))
    w._push(moved)
    later(w)


def desk(selected=-1, faders=0.5, monitor=0.5):
    return patched(
        (encoder_home.time, {"monotonic": lambda: NOW[0]}),
        (desk_model, {"selected_channel": lambda: selected,
                      "fader_level": faders if callable(faders) else lambda _i: faders,
                      "monitor_level": lambda: monitor}))


with as_device(devices.PRO2):
    with desk():
        w = watcher()
        w._push(turn(1))
        later(w, 0.2)
        check("nothing is done inside the wait", FIXES, [])
        later(w, 0.3)
        check("a turn nothing follows puts the encoder back", FIXES, [1])
        w._push(turn(1))
        later(w)
        check("not again while nothing has moved", FIXES, [1])
        working_turn(w, 1, monitor_moved())
        w._push(turn(1))
        later(w)
        check("but again once a level has moved", FIXES, [1, 1])

    FIXES.clear()
    with desk():
        w = watcher()
        working_turn(w, 1, monitor_moved())
        check("a turn a level follows is left alone", FIXES, [])

    with desk(selected=0):
        w = watcher()
        w._push(turn(1))
        later(w)
        check("a turn while a channel button holds the encoder is left alone", FIXES, [])

    with desk(selected=None):
        w = watcher()
        w._push(turn(1))
        later(w)
        check("and one before the selection is known", FIXES, [])

    # One virtual fader full, one at 0 and the monitor full: some level is at a stop either way.
    levels = {6: 0.0156, 7: 1.0, 8: 0.0}
    with desk(faders=lambda i: levels.get(i), monitor=1.0):
        w = watcher()
        w._push(turn(-1))
        later(w)
        check("with the entry unknown, other levels at a stop do not block it", FIXES, [1])

    FIXES.clear()
    with desk(faders=lambda i: levels.get(i), monitor=1.0):
        w = watcher()
        working_turn(w, -1, monitor_moved())
        w._push(turn(1))
        later(w)
        check("a turn up on a monitor at full is against the stop", FIXES, [])
        w._push(turn(-1))
        later(w)
        check("a turn down on it is not", FIXES, [1])

    FIXES.clear()
    with desk(faders=lambda i: levels.get(i), monitor=1.0):
        w = watcher()
        working_turn(w, 1, fader_moved(8))
        w._push(turn(-1))
        later(w)
        check("a turn down on a fader at 0 is against the stop", FIXES, [])
        w._push(press())
        w._push(turn(-1))
        later(w)
        check("after a press the entry is unknown again", FIXES, [1])

    FIXES.clear()
    with desk():
        w = watcher()
        w._push(turn(1))
        w._lost()
        later(w)
        check("a turn before the desk went away is forgotten", FIXES, [])

sys.exit(_testkit.finish())
