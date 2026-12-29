"""A source's own level and offset in a Custom mix, offline, against a desk that answers as a Pro II
does: a level written to a linked cross-point is an offset, including a source relinks it, and a
link or unlink request for a source on no fader is ignored (PROJECT_GUIDE part 2). What a level check
or auto gain borrows (`chat_isolation`), and what a mix preset or profile writes
(`routing_schemes.apply`), must leave each level where it was or where it was asked for.

Run: python DevTools/test_mix_levels.py
"""
from __future__ import annotations

import sys

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import chat_isolation
import desk_model
import devices
import fake_model
import output_mixes
import rcp_read
import rcp_transfer
import routing_schemes
from _testkit import check, check_true, patched
from desk_labels import CUSTOM, MIX_MINUS

devices.force_device(devices.PRO2)
MATRIX = devices.PRO2.matrix
CHAT = 8
MIC1, MIC2, MIC3, USB1, GAME = 0, 1, 2, 7, 12


class Desk:
    """The routing matrix, a cross-point as [muted, linked, level], with every fader at 1.0."""

    def __init__(self, on_faders):
        self.on_faders = list(on_faders)
        self.modes = [0] * 13
        self.modes[CHAT] = CUSTOM
        self.cells = {(o, s): [False, True, 1.0]
                      for o in range(MATRIX.row_stride) for s in range(30)}
        self.level_writes = []

    def mode(self, output, mode):
        self.modes[output] = mode

    def link(self, output, source, linked):
        cell = self.cells[output, source]
        if source in self.on_faders:
            cell[1] = linked
            if linked:
                cell[2] = 1.0

    def mute(self, output, source, muted):
        self.link(output, source, not muted)
        self.cells[output, source][0] = muted

    def level(self, output, source, level):
        cell = self.cells[output, source]
        self.level_writes.append((output, source))
        cell[2] = 1.0 + level if cell[1] else level

    def offset(self, output, source, offset, _anchor=0.0):
        self.level(output, source, offset)

    def read(self, fresh=False):
        rows = []
        for i in range(MATRIX.cell_count):
            source, output = divmod(i, MATRIX.row_stride)
            muted, linked, level = self.cells[output, source]
            rows += [("mixDisabled", muted), ("mixLink", linked),
                     ("mixLevelWithAnchor", f"{level:g}|1")]
        return fake_model.node("Rodecaster", (), [
            fake_model.node("CHANNEL", {"channelInputSource": code}) for code in self.on_faders] + [
            fake_model.node("MIXMINUSES", [("outputMixMinus", m) for m in self.modes]),
            fake_model.node(MATRIX.block, rows)])

    def attached(self):
        return patched(
            (rcp_read, {"read_model_stable": self.read}),
            (rcp_transfer, {"set_output_routing": self.mode, "set_cross_point_linked": self.link,
                            "set_cross_point_excluded": self.mute,
                            "set_cross_point_level": self.level,
                            "set_cross_point_offset": self.offset}),
            (desk_model, {"strip_vector": lambda: list(self.on_faders)}),
            (chat_isolation.time, {"sleep": lambda _s: None}))

    def chat(self, *sources):
        return [tuple(round(v, 3) if isinstance(v, float) else v for v in self.cells[CHAT, s])
                for s in sources]


def hand_set():
    """Chat on Custom: Mic 1 at its own 80 percent, Mic 2 15 below its fader, USB 1 at its own 40
    percent, Mic 3 muted, and Game, on no fader, at an offset of -0.3."""
    desk = Desk([MIC1, MIC2, MIC3, USB1])
    desk.cells[CHAT, MIC1] = [False, False, 0.8]
    desk.cells[CHAT, MIC2] = [False, True, 0.85]
    desk.cells[CHAT, USB1] = [False, False, 0.4]
    desk.cells[CHAT, MIC3] = [True, False, 0.2]
    desk.cells[CHAT, GAME] = [False, True, 0.7]
    return desk


print("A LEVEL CHECK LEAVES THE CHAT MIX AS IT WAS")
HEARD = (MIC1, MIC2, USB1, GAME)
for mode, name in ((CUSTOM, "Custom"), (MIX_MINUS, "Mix Minus, with a Custom mix kept behind it")):
    desk = hand_set()
    desk.modes[CHAT] = mode
    before = desk.chat(*HEARD)
    with desk.attached():
        with chat_isolation.ChatIsolation(MIC1) as iso:
            check(f"{name}: Mic 1 alone is in, of what is on a fader",
                  [s for s in desk.on_faders if not desk.cells[CHAT, s][0]], [MIC1])
            check("and is corrected for its own level", iso.level, 0.8)
    check("every level, link and offset is back", desk.chat(*HEARD), before)
    check("Mic 3 is still muted", desk.cells[CHAT, MIC3][0], True)
    check("the mode is back, and it says so", (desk.modes[CHAT], iso.restored), (mode, True))

desk = hand_set()
with desk.attached(), chat_isolation.ChatIsolation(MIC3) as iso:
    check("a muted source comes in at its fader's level, and is corrected for that",
          (iso.level, desk.chat(MIC3)[0][2]), (1.0, 1.0))

desk = hand_set()
with desk.attached(), patched((rcp_transfer, {"set_cross_point_level": lambda *_a: None})):
    iso = chat_isolation.ChatIsolation(MIC3)
    iso.__enter__()
    check("a level the desk does not take back is not called restored", iso.restore(), False)
with desk.attached():
    check("and putting it back again succeeds", iso.restore(), True)
check("with the levels as they were", desk.chat(*HEARD), hand_set().chat(*HEARD))

for change, faders in (("a channel taken off its fader", [MIC1, MIC3, USB1]),
                       ("a channel put on a fader", [MIC1, MIC2, MIC3, USB1, GAME])):
    desk = hand_set()
    with desk.attached():
        iso = chat_isolation.ChatIsolation(MIC1)
        iso.__enter__()
        desk.on_faders = faders
        check(f"{change} during a measurement does not fail the restore", iso.restore(), True)
    check("and what stayed on a fader is as it was", desk.chat(MIC1, USB1),
          hand_set().chat(MIC1, USB1))

desk = hand_set()
with desk.attached():
    iso = chat_isolation.ChatIsolation(MIC1)
    iso.__enter__()
    desk.on_faders = []
    check("a layout that reads as empty is not called restored", iso.restore(), False)
    desk.on_faders = hand_set().on_faders
    check("and the next try puts it back", iso.restore(), True)

with desk.attached():
    try:
        chat_isolation.ChatIsolation(GAME).__enter__()
        said = ""
    except RuntimeError as exc:
        said = str(exc)
check_true("a channel on no fader is refused, saying so", "not on a fader" in said, said)

print("\nA MIX PRESET PUTS BACK WHAT IT SAVED, WHATEVER THE MODE AND THE FADERS")
for mode in (CUSTOM, MIX_MINUS):
    desk = hand_set()
    desk.modes[CHAT] = mode
    before = desk.chat(*HEARD)
    saved = routing_schemes.capture("show", desk.read())["scheme"]
    for source in HEARD:
        desk.mute(CHAT, source, False)
    desk.cells[CHAT, GAME][2] = 1.0
    with desk.attached():
        result = routing_schemes.apply(saved, pace=0)
    check(f"mode {mode}: every level and offset is back", desk.chat(*HEARD), before)
    check("and nothing is reported", (result["unset"], result["ok"]), ([], True))


def chat_scheme(key, cell):
    return {"outputs": {"Chat": {"mode": CUSTOM, "sources": {key: cell}}}}


print("\nA PRESET'S LEVEL FOR A CHANNEL THAT HAS LEFT ITS FADER")
OWN_40 = {"excluded": False, "linked": False, "level": 0.4}
desk = Desk([MIC1])
with desk.attached():
    result = routing_schemes.apply(chat_scheme("Mic3", OWN_40), pace=0)
    reply = output_mixes._apply_scheme(chat_scheme("Mic3", OWN_40), "Show")
check("is not written, or it would land above the fader", desk.chat(MIC3), [(False, True, 1.0)])
check("and the channel is named", result["unset"], ["Mic 3"])
check_true("in the reply too", "Mic 3 is not on a fader" in reply["message"], reply["message"])
desk.cells[CHAT, MIC3] = [False, False, 1.0]
with desk.attached():
    result = routing_schemes.apply(chat_scheme("Mic3", OWN_40), pace=0)
check("one that left it unlinked takes the level", (desk.chat(MIC3), result["unset"]),
      ([(False, False, 0.4)], []))
desk.cells[CHAT, MIC3] = [False, True, 1.4]
with desk.attached():
    routing_schemes.apply(chat_scheme("Mic3", {"excluded": False, "linked": True}), pace=0)
check("and a preset that has it at its fader clears an offset", desk.chat(MIC3), [(False, True, 1.0)])

desk = Desk([MIC1, GAME])
with desk.attached():
    routing_schemes.apply(chat_scheme("Game", {"excluded": False, "linked": False, "level": -1.0}),
                          pace=0)
check("a saved placeholder level never silences the source", desk.chat(GAME), [(False, True, 1.0)])

print("\nTHE PAGE'S LINK CHECK BOX, ON NO FADER")
desk = Desk([MIC1])
with desk.attached():
    refused = output_mixes.action_set_cross_point_link(CHAT, MIC3, False)
    allowed = output_mixes.action_set_cross_point_link(CHAT, MIC1, False)
check("is refused, since the desk would ignore it", (refused["ok"], allowed["ok"]), (False, True))
check_true("and says why", "Mic 3 is not on a fader" in refused["message"], refused["message"])

sys.exit(_testkit.finish())
