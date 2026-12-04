"""Where the encoder is on its ring: the virtual faders, then the monitor level.

The desk does not publish the encoder's ring position (docs/PROJECT_GUIDE.md, "The encoder"), so
it is worked out from the pushes: a level that moves names the entry, a short press of the encoder
moves one along, a hold's mute names the entry it muted, and a channel button released (strip
selected, then none) leaves the encoder on the monitor level.

`desk_live` applies each push here straight after the desk model, before any subscriber hears it,
so the announcer and `encoder_home` read one position, always current, whether or not announcements
are on.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

import desk_model
import devices

# A short press runs about 200 to 475 ms and moves the encoder one entry along. A hold mutes the
# entry instead, pushing the mute about 750 ms in while still held, and does not move it. The mute
# is what tells the two apart; this duration is the backstop for a desk that pushes no mute.
HOLD_S = 0.9

# What the last release of the encoder did.
ADVANCED = "advanced"       # a short press moved the encoder one entry along
HELD = "held"               # a hold, which mutes and leaves the position alone
SELECTED = "selected"       # a channel button holds the encoder, which a press does not release
UNKNOWN = "unknown"         # a short press from a position not known, so still not known

_FADER = ("PHYSICALINTERFACE", 0, "FADER")
_MONITOR = ("monitor", 0)

_lock = threading.Lock()
_entry: Optional[tuple] = None
_down_at: Optional[float] = None
_held = False
_last_press: Optional[str] = None


def ring() -> tuple:
    """The press order for the connected desk: the faders with no physical pot, then the monitor.
    On a Pro II that is faders 7, 8 and 9, then the monitor. The Duo's order follows the same rule
    and has not been watched on a desk."""
    spec = devices.get_active_device().fader
    return tuple(("fader", i) for i in range(spec.physical, spec.count)) + (_MONITOR,)


def entry() -> Optional[tuple]:
    """The ring entry the encoder is on, ("fader", index) or ("monitor", 0), or None until known."""
    with _lock:
        return _entry


def last_press() -> Optional[str]:
    """What the most recent release of the encoder did (ADVANCED, HELD, SELECTED or UNKNOWN)."""
    with _lock:
        return _last_press


def level(entry_: tuple) -> Optional[float]:
    """Where a ring entry sits, 0 to 1, from the desk model, or None when it is not known."""
    kind, index = entry_
    return desk_model.monitor_level() if kind == "monitor" else desk_model.fader_level(index)


def at_limit(step: int) -> bool:
    """Whether a turn of `step` meets the end of the range of the entry the encoder is on, where
    it legitimately moves nothing. False whenever the entry or its level is not known."""
    here = entry()
    if here is None or not step:
        return False
    lvl = level(here)
    if lvl is None:
        return False
    return lvl <= 0.001 if step < 0 else lvl >= 0.999


def home() -> None:
    """The encoder has been put on the virtual faders and monitor by a channel button pressed
    twice, which leaves it on the monitor level."""
    _set(_MONITOR)


def forget() -> None:
    global _entry, _down_at, _held, _last_press
    with _lock:
        _entry, _down_at, _held, _last_press = None, None, False, None


def place(entry_: tuple) -> None:
    """Put the position on `entry_`, when it is on this desk's ring."""
    if entry_ in ring():
        _set(entry_)


def _set(entry_: Optional[tuple]) -> None:
    global _entry
    with _lock:
        _entry = entry_


def apply_push(name: str, node, value, kind: str, was) -> None:
    """Follow one push from the desk. `node` is the push's key, `was` the value it replaced in
    the desk model."""
    global _entry, _down_at, _held, _last_press
    if name == "faderLevel":
        if node and tuple(node[:3]) == _FADER:
            place(("fader", node[3]))
    elif name == "outputMonLevel":
        place(_MONITOR)
    elif name == "systemChannelSelected":
        if kind == "int" and value == -1 and was is not None and was != -1:
            home()
    elif name == "encoderPressed" and kind == "bool":
        if value:
            with _lock:
                _down_at, _held = time.monotonic(), False
            return
        with _lock:
            held = _held or (_down_at is not None and time.monotonic() - _down_at >= HOLD_S)
            _down_at, _held = None, False
        selected = desk_model.selected_channel()
        with _lock:
            if held:
                _last_press = HELD
            elif selected is not None and selected >= 0:
                _last_press = SELECTED
            elif _entry is None:
                _last_press = UNKNOWN
            else:
                order = ring()
                at = order.index(_entry) if _entry in order else -1
                _entry = order[(at + 1) % len(order)] if at >= 0 else None
                _last_press = ADVANCED if _entry is not None else UNKNOWN
    elif name in ("outputMonMute", "channelOutputMute") and kind == "bool":
        # A mute during a press is the desk's hold, which mutes the encoder's ring target; with a
        # channel button holding the encoder it mutes nothing, and the mute is `encoder_hold`'s.
        if name == "outputMonMute" and value == was:
            return
        with _lock:
            if _down_at is None:
                return
            _held = True
        if name == "outputMonMute":
            place(_MONITOR)
            return
        selected = desk_model.selected_channel()
        strip = node[1] if node and node[0] == "CHANNEL" and node[1] < 16 else -1
        if (selected is None or selected < 0) and strip >= 0:
            place(("fader", strip))
