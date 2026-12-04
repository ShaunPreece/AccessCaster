"""Keep the encoder on the virtual faders and monitor.

The desk can leave the encoder bound to nothing: it still reports each turn (`encoderSignal`), but
no level follows. The one dead encoder seen so far was at the app's start, so the encoder is put
back whenever the desk connects, before anyone turns it. A turn that nothing follows within
`DEAD_S` puts it back too. `service.start` supplies the put-back, `faders.action_reset_encoder`.

Putting it back is a channel button pressed twice, and between the two presses the encoder turns
that channel's gain, so it is never done while a channel button holds the encoder (that channel's
gain is the target, and the channel button gives it back), nor for a turn against the end of the
range of the entry `encoder_ring` knows the encoder is on, which legitimately moves nothing. With
the entry not known, a dead turn puts the encoder back once, and not again until a level moves.
"""
from __future__ import annotations

import time

import desk_live
import desk_model
import diagnostics
import encoder_ring

# What a working turn pushes: a virtual fader or the monitor on the levels ring, a headphone pot, a
# channel's gain, or a cross-point the fader carries.
MOVES = frozenset({"faderLevel", "outputMonLevel", "potLevel", "inputMicrophoneGain",
                   "inputDigitalGain", "mixLevelWithAnchor"})
DEAD_S = 0.45       # a turn with no level change within this was a turn against nothing
_TICK_S = 0.1


class Watcher:
    """`put_back()` runs on the follower's thread."""

    def __init__(self, put_back):
        self._do_put_back = put_back
        self._turn = None           # (when, step) of the turn waiting for a level to follow
        self._tried = False         # put back after a dead turn, and nothing has moved since
        self._connected = False     # the desk has connected and the encoder is not yet put back
        self._follower = None

    def start(self) -> None:
        self._follower = desk_live.Follower(
            "encoder home", MOVES | {"encoderSignal"}, on_push=self._push,
            on_connected=self._connect, on_lost=self._lost, on_tick=self._check,
            tick_s=_TICK_S).start()

    def _connect(self, _gap) -> None:
        self._connected = True
        self._check()

    def _lost(self) -> None:
        self._turn, self._tried, self._connected = None, False, False

    def _push(self, push) -> None:
        if push.name == "encoderSignal":
            value = push.value
            step = value[0][0] if push.kind == "pair" and value and value[0][1] == "int" else 0
            self._turn = (time.monotonic(), step) if step else None
        elif self._turn is not None:
            self._turn, self._tried = None, False     # a level followed the turn
        self._check()

    def _check(self) -> None:
        if self._connected:
            # The desk model holds the selection once the desk has been read after connecting.
            selected = desk_model.selected_channel()
            if selected is not None:
                self._connected = False
                if selected == -1:
                    self._put_back("the desk connected")
        if self._turn is None:
            return
        at, step = self._turn
        if time.monotonic() - at < DEAD_S:
            return
        self._turn = None
        if desk_model.selected_channel() != -1 or encoder_ring.at_limit(step) or self._tried:
            return
        self._tried = True
        self._put_back("a turn moved nothing", step=step, on=encoder_ring.entry() or "unknown")

    def _put_back(self, why: str, **detail) -> None:
        diagnostics.event("encoder_home.put_back", why, **detail)
        try:
            self._do_put_back()
        except Exception as exc:    # a failed write must never take the listener down
            diagnostics.event("encoder_home.failed", str(exc))
