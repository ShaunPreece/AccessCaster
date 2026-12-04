"""The encoder's ring position (Project/encoder_ring.py) and the encoder put back on the virtual
faders and monitor (Project/encoder_home.py), offline.

The ring position follows levels, presses, holds and a channel button released. The encoder is put
back when the desk connects with no channel selected, and after a turn nothing follows, but never
while a channel button holds the encoder, nor for a turn against the stop of the entry it is on,
and not again until a level moves.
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
import encoder_ring
from _testkit import as_device, check, patched

NOW = [100.0]
FIXES = []
MONITOR = ("monitor", 0)


def turn(step):
    return SimpleNamespace(name="encoderSignal", kind="pair", value=[(step, "int"), (True, "bool")],
                           key=None, was=None)


def pressed(down):
    return SimpleNamespace(name="encoderPressed", kind="bool", value=down, key=None, was=None)


def monitor_moved():
    return SimpleNamespace(name="outputMonLevel", kind="float", value=0.5, key=("OUTPUT", 0),
                           was=None)


def fader_moved(index):
    return SimpleNamespace(name="faderLevel", kind="int", value=64,
                           key=("PHYSICALINTERFACE", 0, "FADER", index), was=None)


def strip_muted(strip):
    return SimpleNamespace(name="channelOutputMute", kind="bool", value=True,
                           key=("CHANNEL", strip), was=False)


def monitor_muted():
    return SimpleNamespace(name="outputMonMute", kind="bool", value=True, key=("OUTPUT", 0),
                           was=False)


def selection(value, was):
    return SimpleNamespace(name="systemChannelSelected", kind="int", value=value, key=("SYSTEM", 0),
                           was=was)


def feed(push, w=None):
    """One push as the listener hands it on: the ring position first, then the subscriber."""
    encoder_ring.apply_push(push.name, push.key, push.value, push.kind, push.was)
    if w is not None and push.name in encoder_home.MOVES | {"encoderSignal"}:
        w._push(push)


def tap(w=None, during=(), held_for=0.3):
    feed(pressed(True), w)
    for push in during:
        feed(push, w)
    NOW[0] += held_for
    feed(pressed(False), w)


def put_back():
    FIXES.append(1)
    encoder_ring.home()


def watcher():
    encoder_ring.forget()
    return encoder_home.Watcher(put_back)


def later(w, seconds=0.5):
    NOW[0] += seconds
    w._check()


def working_turn(w, step, moved):
    feed(turn(step), w)
    feed(moved, w)
    later(w)


def desk(selected=-1, faders=0.5, monitor=0.5):
    sel = selected if callable(selected) else lambda: selected
    return patched(
        (encoder_home.time, {"monotonic": lambda: NOW[0]}),
        (encoder_ring.time, {"monotonic": lambda: NOW[0]}),
        (desk_model, {"selected_channel": sel,
                      "fader_level": faders if callable(faders) else lambda _i: faders,
                      "monitor_level": lambda: monitor}))


with as_device(devices.PRO2):
    print("THE RING POSITION")
    with desk():
        encoder_ring.forget()
        tap()
        check("a press from an unknown position leaves it unknown", encoder_ring.entry(), None)
        check("and says so", encoder_ring.last_press(), encoder_ring.UNKNOWN)
        feed(fader_moved(7))
        check("a virtual fader that moves places it", encoder_ring.entry(), ("fader", 7))
        feed(fader_moved(2))
        check("a physical fader does not", encoder_ring.entry(), ("fader", 7))
        tap()
        check("a short press moves one along", encoder_ring.entry(), ("fader", 8))
        check("and is an advance", encoder_ring.last_press(), encoder_ring.ADVANCED)
        tap()
        tap()
        check("past the monitor it goes round to the first virtual fader",
              encoder_ring.entry(), ("fader", 6))
        tap(during=[strip_muted(6)])
        check("a hold's mute leaves it where it is", encoder_ring.entry(), ("fader", 6))
        check("and is a hold", encoder_ring.last_press(), encoder_ring.HELD)
        tap(held_for=encoder_ring.HOLD_S + 0.05)
        check("a long press with no mute is still a hold", encoder_ring.entry(), ("fader", 6))
        tap(during=[monitor_muted()])
        check("a hold that mutes the monitor places it there", encoder_ring.entry(), MONITOR)
        tap(during=[strip_muted(7)])
        check("a hold that mutes a virtual fader places it there", encoder_ring.entry(),
              ("fader", 7))
        feed(selection(-1, 0))
        check("a channel button released leaves it on the monitor", encoder_ring.entry(), MONITOR)
        feed(fader_moved(6))
        feed(selection(-1, -1))
        check("a resting push of no selection does not", encoder_ring.entry(), ("fader", 6))

    with desk(selected=0):
        encoder_ring.place(("fader", 6))
        tap()
        check("a press while a channel button holds the encoder does not move it",
              encoder_ring.entry(), ("fader", 6))
        check("and says so", encoder_ring.last_press(), encoder_ring.SELECTED)
        tap(during=[strip_muted(0)])
        check("nor does a hold's mute of the selected channel", encoder_ring.entry(), ("fader", 6))

    print("\nPUT BACK WHEN THE DESK CONNECTS")
    FIXES.clear()
    with desk():
        w = watcher()
        w._connect(None)
        check("with no channel selected", FIXES, [1])
        check("which leaves it on the monitor", encoder_ring.entry(), MONITOR)
        later(w)
        check("once", FIXES, [1])

    FIXES.clear()
    with desk(selected=0):
        w = watcher()
        w._connect(None)
        later(w)
        check("never while a channel button holds the encoder", FIXES, [])

    FIXES.clear()
    known = [None]
    with desk(selected=lambda: known[0]):
        w = watcher()
        w._connect(None)
        later(w)
        check("not before the selection is known", FIXES, [])
        known[0] = -1
        later(w)
        check("but as soon as it is", FIXES, [1])

    print("\nPUT BACK AFTER A DEAD TURN")
    FIXES.clear()
    with desk():
        w = watcher()
        feed(turn(1), w)
        later(w, 0.2)
        check("nothing is done inside the wait", FIXES, [])
        later(w, 0.3)
        check("a turn nothing follows puts the encoder back", FIXES, [1])
        feed(turn(1), w)
        later(w)
        check("not again while nothing has moved", FIXES, [1])
        working_turn(w, 1, monitor_moved())
        feed(turn(1), w)
        later(w)
        check("but again once a level has moved", FIXES, [1, 1])

    FIXES.clear()
    with desk():
        w = watcher()
        working_turn(w, 1, monitor_moved())
        check("a turn a level follows is left alone", FIXES, [])

    with desk(selected=0):
        w = watcher()
        feed(turn(1), w)
        later(w)
        check("a turn while a channel button holds the encoder is left alone", FIXES, [])

    with desk(selected=None):
        w = watcher()
        feed(turn(1), w)
        later(w)
        check("and one before the selection is known", FIXES, [])

    # One virtual fader full, one at 0 and the monitor full: some level is at a stop either way.
    levels = {6: 0.0156, 7: 1.0, 8: 0.0}
    with desk(faders=lambda i: levels.get(i), monitor=1.0):
        w = watcher()
        feed(turn(-1), w)
        later(w)
        check("with the entry unknown, other levels at a stop do not block it", FIXES, [1])

    FIXES.clear()
    with desk(faders=lambda i: levels.get(i), monitor=1.0):
        w = watcher()
        working_turn(w, -1, monitor_moved())
        feed(turn(1), w)
        later(w)
        check("a turn up on a monitor at full is against the stop", FIXES, [])
        feed(turn(-1), w)
        later(w)
        check("a turn down on it is not", FIXES, [1])

    FIXES.clear()
    with desk(faders=lambda i: levels.get(i), monitor=1.0):
        w = watcher()
        # The cross-point a fader carries can arrive before the fader's own level.
        working_turn(w, 1, SimpleNamespace(name="mixLevelWithAnchor", kind="bytes", value=b"",
                                           key=("MIX", 0), was=None))
        feed(fader_moved(8))
        feed(turn(-1), w)
        later(w)
        check("a turn down on a fader at 0 is against the stop", FIXES, [])
        tap(w)
        feed(turn(1), w)
        later(w)
        check("so is one up on the monitor a press on", FIXES, [])

    FIXES.clear()
    with desk(monitor=1.0):
        w = watcher()
        w._connect(None)
        FIXES.clear()
        feed(turn(1), w)
        later(w)
        check("after a put-back a turn up on a monitor at full is against the stop", FIXES, [])

    FIXES.clear()
    with desk():
        w = watcher()
        feed(turn(1), w)
        w._lost()
        later(w)
        check("a turn before the desk went away is forgotten", FIXES, [])

sys.exit(_testkit.finish())
