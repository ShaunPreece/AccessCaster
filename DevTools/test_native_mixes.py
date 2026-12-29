"""The native window's Output mixes page (Project/native/routing_mixes.py), offline: a linked pair is
one source of a Custom sub-mix in place of its two mics, its controls act on the pair's own row, and
the chosen source is kept when linking or unlinking rebuilds the page.

Run: python DevTools/test_native_mixes.py
"""
from __future__ import annotations

import sys
from types import SimpleNamespace

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _a11y
import _testkit
import channels
import devices
import output_mixes
import wx
from _native_fakes import FakeDesk, FakeFrame
from _testkit import check, patched
from desk_labels import CUSTOM
from native import routing_mixes

devices.force_device(devices.PRO2)
app = wx.App()

APART = [0, 1, 2, 3, 10, 11, 7, 8, 9]
LINKED = [0, 1, 6, -1, 10, 11, 7, 8, 9]          # Mic 3 + 4, source code 6, on fader 3
OUTPUTS = {o["index"] for o in devices.PRO2.matrix.outputs}
ROWS = devices.PRO2.matrix.all_source_indices
HEADPHONE_1 = 0

desk = FakeDesk()
# Every output on Custom and every source in at its fader, but the pair's row muted in Headphone 1.
desk.matrix = {"ok": True, "modes": dict.fromkeys(OUTPUTS, CUSTOM),
               "excluded": {o: {s: o == HEADPHONE_1 and s == 6 for s in ROWS} for o in OUTPUTS}}
desk.levels = {"mix": {"ok": True, "levels": {
    o: {s: {"level": 0.75, "anchor": 0.75, "linked": True, "offset": 0.0} for s in ROWS}
    for o in OUTPUTS}}}
frame = FakeFrame(desk)
section = SimpleNamespace(frame=frame, desk=desk)


def built(vec, previous=None):
    return routing_mixes.OutputMixesPage(section, output_mixes.matrix_model(vec), previous)


def chosen(page):
    return page.sources.list.GetStringSelection()


with patched((channels, {"usb_expanded": lambda: False}),
             (output_mixes, {"read_routing_schemes": lambda: {"ok": False}})):
    print("NOTHING LINKED")
    apart = built(APART)
    check("each mic is a source", list(apart.sources.list.GetStrings())[:4],
          [f"Mic {n}, linked" for n in (1, 2, 3, 4)])
    apart.sources.list.SetSelection(3)
    apart.sources.show(retarget=True)

    print("\nMIC 3 + 4 LINKED, WITH MIC 4 CHOSEN")
    linked = built(LINKED, apart)
    check("the pair stands in place of the two mics, with its own row's state",
          list(linked.sources.list.GetStrings())[:3],
          ["Mic 1, linked", "Mic 2, linked", "Mic 3 + 4, muted"])
    check("it is the source chosen, since it carries Mic 4 now", chosen(linked), "Mic 3 + 4, muted")
    check("its controls are named for it", linked.sources.mute.box.GetLabel(), "Mute Mic 3 + 4")
    check("and act on the pair's row", linked.sources._index, 6)
    check("the mute shows that row", linked.sources.mute.box.GetValue(), True)

    print("\nUNLINKED AGAIN")
    again = built(APART, linked)
    check("the pair's lower mic is chosen", chosen(again), "Mic 3, linked")
    again.sources.list.SetSelection(4)
    again.sources.show(retarget=True)
    check("a source below the pair keeps its place when a pair is linked",
          chosen(built(LINKED, again)), "USB 1 (Main Stereo), linked")

frame.window.Destroy()
_a11y.check_windows("Output mixes")
sys.exit(_testkit.finish())
