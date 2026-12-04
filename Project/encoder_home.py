"""A turn of the encoder that moves nothing, with no channel selected: put the encoder back on the
virtual faders and monitor.

The desk can leave the encoder bound to nothing. It still reports each turn (`encoderSignal`), but
no level follows. This listener hears every turn and every level the encoder can move on the one
listener (`desk_live`), whether or not announcements are on, and a turn that nothing follows within
`DEAD_S` runs `on_dead`, which `service.start` supplies (`faders.action_reset_encoder`).

Left alone: a turn while a channel button holds the encoder (that channel's gain is its target, and
the channel button gives it back), and a turn against the end of the range of the ring entry the
encoder is known to be on, which legitimately moves nothing.

Which entry the encoder is on is known only from a level that moved after a turn: the desk does not
publish it (docs/PROJECT_GUIDE.md, "The encoder"). Until then, a dead turn may be against a stop or
against nothing, so the encoder is put back. Once put back, it is not put back again until a level
moves: a put-back that was not needed costs one harmless double press, and repeating it would cost
one on every turn against a stop.
"""
from __future__ import annotations

import time

import desk_live
import desk_model
import diagnostics

# What a working turn pushes: a virtual fader or the monitor on the levels ring, a headphone pot, a
# channel's gain, or a cross-point the fader carries.
MOVES = frozenset({"faderLevel", "outputMonLevel", "potLevel", "inputMicrophoneGain",
                   "inputDigitalGain", "mixLevelWithAnchor"})
DEAD_S = 0.45       # a turn with no level change within this was a turn against nothing
_TICK_S = 0.1
_FADER = ("PHYSICALINTERFACE", 0, "FADER")


def _entry_of(push):
    """The ring entry a level push names: ("fader", index), ("monitor", 0), or None for a level
    that is not on the ring."""
    if push.name == "outputMonLevel":
        return ("monitor", 0)
    key = push.key
    if push.name == "faderLevel" and key and tuple(key[:3]) == _FADER:
        return ("fader", key[3])
    return None


def _at_limit(entry, step: int) -> bool:
    """Whether the ring entry is at the end this turn goes towards."""
    kind, index = entry
    level = desk_model.monitor_level() if kind == "monitor" else desk_model.fader_level(index)
    if level is None or not step:
        return False
    return level <= 0.001 if step < 0 else level >= 0.999


class Watcher:
    """`on_dead()` runs on the follower's thread after a turn that moved nothing."""

    def __init__(self, on_dead):
        self._on_dead = on_dead
        self._turn = None           # (when, step) of the turn waiting for a level to follow
        self._entry = None          # the ring entry the encoder last moved, None when not known
        self._tried = False         # put back, and nothing has moved since
        self._follower = None

    def start(self) -> None:
        self._follower = desk_live.Follower(
            "encoder home", MOVES | {"encoderSignal", "encoderPressed"}, on_push=self._push,
            on_lost=self._lost, on_tick=self._check, tick_s=_TICK_S).start()

    def _lost(self) -> None:
        self._turn, self._entry, self._tried = None, None, False

    def _push(self, push) -> None:
        if push.name == "encoderSignal":
            value = push.value
            step = value[0][0] if push.kind == "pair" and value and value[0][1] == "int" else 0
            self._turn = (time.monotonic(), step) if step else None
        elif push.name == "encoderPressed":
            self._entry = None      # a press moves the encoder along the ring
        elif self._turn is not None:
            # A level followed the turn: the encoder works, and this says what it is on.
            self._turn, self._tried = None, False
            self._entry = _entry_of(push)
        self._check()

    def _check(self) -> None:
        if self._turn is None:
            return
        at, step = self._turn
        now = time.monotonic()
        if now - at < DEAD_S:
            return
        self._turn = None
        if desk_model.selected_channel() != -1:
            return
        if self._entry is not None:
            if _at_limit(self._entry, step):
                return
        elif self._tried:
            return
        diagnostics.event("encoder_home.put_back", "a turn moved nothing", step=step,
                          on=self._entry or "unknown")
        self._entry, self._tried = None, True
        try:
            self._on_dead()
        except Exception as exc:    # a failed write must never take the listener down
            diagnostics.event("encoder_home.failed", str(exc))
