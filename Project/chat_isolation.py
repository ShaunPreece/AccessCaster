"""
AccessCaster - one channel on its own, for measuring: a temporary custom Chat mix carrying that
source alone, put back afterwards with the restore verified. Auto gain (`autogain_actions`) and the
level check (`level_check`) both listen through it, on the Chat capture endpoint.
"""

from __future__ import annotations

import threading
import time

import devices
import diagnostics
import meters
import rcp_read
import rcp_transfer
from desk_labels import CUSTOM
from wording import OS_NAME


NOT_RESTORED = ("WARNING: the Chat mix could not be put back. It may still be carrying one "
                "channel only. Check Routing, Output mixes, Chat.")

# A cross-point quieter than this cannot be measured through: correcting for it would multiply the
# noise floor up rather than the voice.
MIN_CROSSPOINT = 0.05
# The finest level a cross-point write carries, so a level put back may differ by this much.
LEVEL_STEP = 0.01

BUSY = ("Another measurement is already listening to one channel on the Chat mix. Wait for it to "
        "finish, or stop it first.")

# The one isolation that owns the Chat mix, from its __enter__ until a restore that succeeds. A
# second isolation entered meanwhile would snapshot the isolated mix as its "before", and the first
# one's restore would then pull the mix out from under the second's measurement.
_owner_lock = threading.RLock()
_owner: ChatIsolation | None = None


def endpoint_to_unity(endpoint_id: str) -> str:
    """Unmute the Chat capture endpoint and set its system level to 0 dB, and return the sentence
    saying what changed, which is "" when nothing did. Its level scales every reading and its mute
    makes a working microphone read as silence."""
    said = ""
    try:
        now = meters.endpoint_volume(endpoint_id)
        if now.get("muted") and meters.set_endpoint_mute(endpoint_id, False).get("ok"):
            said = f"Cleared the {OS_NAME} mute on the Chat device. "
        db = now.get("db")
        if ((db is None or abs(db) >= 0.2)
                and meters.set_endpoint_volume_db(endpoint_id, 0.0).get("ok")):
            said += f"{OS_NAME} level on the Chat device set to no change. "
    except Exception as exc:
        diagnostics.event("meters.chat_endpoint", "could not set the Chat endpoint", error=str(exc))
    return said


class ChatIsolation:
    """Make the Chat output carry ONE source for the length of a measurement, then put it back.
    Entered and restored under the HID lock.

    NOT the Main Multitrack USB device: switching that makes the unit RE-ENUMERATE ITS WHOLE USB
    AUDIO FUNCTION: all four desk endpoints go inactive for a second or two, Windows falls
    back to the computer's own sound card, taking the screen reader with it, and on the way back
    Windows picks a different default. Twice per run.

    A custom mix costs none of that, because nothing about the USB audio function changes. It is
    the same operation as the "Chat carries only Mic 1" preset this app already has, so it uses
    exactly the same calls, plus a snapshot and a verified restore.

    CHAT because it returns to the computer as its own capture endpoint, it is not the main mix, and
    a mix that is not the main one is what that output is for.

    IT IS POST-FADER, and that is corrected rather than ignored: the cross-point level is read and
    subtracted from the measurement, so the gain worked out does not move with the fader. Reading
    it is safer than writing the cross-point to unity and having that to put back as well.
    """

    def __init__(self, keep_source: int):
        self.keep = keep_source
        self.chat = rcp_transfer.CROSS_POINT_OUTPUT_INDEX["Chat"]
        self.level = 1.0
        self.mode_before = None
        self.excluded_before = {}
        self.levels_before = {}
        self.changed = False
        self.moved = []             # the sources written to, in order
        self.restored = False
        # A restore that failed leaves the mix owned by this isolation, and the next one to enter
        # retries it before taking the mix.
        self.abandoned = False

    def _claim(self) -> None:
        global _owner
        with _owner_lock:
            held = _owner
            if held is not None and held is not self:
                if not held.abandoned:
                    raise RuntimeError(BUSY)
                if not held.restore():
                    raise RuntimeError(NOT_RESTORED)
            _owner = self

    def _release(self) -> None:
        global _owner
        with _owner_lock:
            if _owner is self:
                _owner = None

    def _snapshot(self):
        blob = rcp_read.read_model_stable(fresh=True)
        m = devices.get_active_device().matrix
        excl = [bool(v) for v in rcp_read.block_values(blob, m.block, "mixDisabled", "bool")]
        if len(excl) != m.cell_count:
            raise RuntimeError(rcp_read.matrix_shape_refusal(blob, "the Chat mix"))
        # Isolating one channel means every OTHER row that can carry sound out: a linked pair's own
        # row, and the Expanded four, which carry the computer's audio. Leaving those in measures
        # the screen reader. A source on no fader carries none, and the desk will not relink one, so
        # its row is left alone.
        vec = rcp_read.strip_values(blob, "channelInputSource")
        got = {s: excl[m.row_stride * s + self.chat] for s in m.all_source_indices if s in vec}
        lv = rcp_read.read_matrix_levels(blob)
        if not lv.get("ok"):
            raise RuntimeError(lv.get("reason") or "could not read the mix levels")
        return lv["modes"].get(self.chat), got, lv["levels"].get(self.chat, {})

    def __enter__(self):
        self._claim()
        # A with block does not call __exit__ when __enter__ raises, so a write that fails part way
        # puts back what the earlier ones changed here, and says so if that fails too. A restore
        # with nothing changed only gives up the claim.
        try:
            self.mode_before, self.excluded_before, self.levels_before = self._snapshot()
            cell = self.levels_before.get(self.keep) or {}
            # Bringing an excluded source in links it, so it is heard at its fader's level.
            heard = "anchor" if self.excluded_before.get(self.keep) else "level"
            self.level = float(cell.get(heard) or 0.0)
            if self.keep not in self.excluded_before:
                raise RuntimeError("that channel is not on a fader, so it reaches no mix and "
                                   "nothing could be measured through it")
            if self.level < MIN_CROSSPOINT:
                raise RuntimeError("that channel is not reaching the Chat mix - its fader is down, "
                                   "or it is excluded there - so nothing could be measured "
                                   "through it")
            if self.mode_before != 2:
                self.changed = True
                rcp_transfer.set_output_routing(self.chat, CUSTOM)
                time.sleep(0.3)
            for src, was in self.excluded_before.items():
                want = (src != self.keep)
                if was != want:
                    self.changed = True
                    self.moved.append(src)
                    rcp_transfer.set_cross_point_excluded(self.chat, src, want)
                    time.sleep(0.05)
        except Exception as exc:
            if not self.restore():
                raise RuntimeError(f"{exc}. {NOT_RESTORED}") from exc
            raise
        if self.changed:
            time.sleep(0.6)            # let the mix settle before anything is measured
        return self

    def __exit__(self, *exc):
        self.restore()
        return False

    def _put_back(self, src: int) -> None:
        """One source's mute, link and level as they were. Including a source links it at its fader,
        so an offset or a level of its own is written after that. The desk keeps a Custom mix while
        the output is on another mode, so this is as true of one that is not heard now."""
        excluded = self.excluded_before[src]
        rcp_transfer.set_cross_point_excluded(self.chat, src, excluded)
        cell = self.levels_before.get(src) or {}
        if excluded:
            return
        if cell.get("linked") and cell.get("offset"):
            rcp_transfer.set_cross_point_offset(self.chat, src, cell["offset"])
        elif cell.get("linked") is False and cell.get("level") is not None:
            rcp_transfer.set_cross_point_linked(self.chat, src, False)
            rcp_transfer.set_cross_point_level(self.chat, src, cell["level"])

    def _same_level(self, src: int, levels_now: dict) -> bool:
        """Whether an included source has its link and its offset or own level back. A fader may
        have moved meanwhile, so a linked source's level itself is not compared."""
        if self.excluded_before[src]:
            return True
        was, now = self.levels_before.get(src) or {}, levels_now.get(src) or {}
        field = "offset" if was.get("linked") else "level"
        return (now.get("linked") == was.get("linked")
                and abs((now.get(field) or 0.0) - (was.get(field) or 0.0)) <= LEVEL_STEP)

    def restore(self) -> bool:
        """Put the Chat mix back exactly, and CHECK that it went back.

        Verified rather than assumed, for the same reason auto gain's processing restore is: leaving
        somebody's Chat output carrying one microphone would break the next call they took, and
        they would have no way of knowing why. A mix that already carried the one source had
        nothing written to it, so there is nothing to put back."""
        if self.restored or self.mode_before is None or not self.changed:
            self._release()
            return True
        try:
            for src in self.moved:
                self._put_back(src)
                time.sleep(0.05)
            if self.mode_before != 2:
                rcp_transfer.set_output_routing(self.chat, self.mode_before)
            time.sleep(0.6)
            mode_now, excl_now, levels_now = self._snapshot()
            # Only sources on a fader both times: the layout may change during a measurement, and
            # the desk ignores a link request for a source on no fader, so one that has left cannot
            # match. None in common is a layout that did not read, not a mix put back.
            both = self.excluded_before.keys() & excl_now.keys()
            self.restored = (bool(both) and mode_now == self.mode_before
                             and all(excl_now[src] == self.excluded_before[src] for src in both)
                             and all(self._same_level(src, levels_now)
                                     for src in self.moved if src in both))
        except Exception as exc:
            diagnostics.event("chat.restore_failed", str(exc))
        if self.restored:
            self._release()
        else:
            self.abandoned = True
        return self.restored
