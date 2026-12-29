"""Unit tests for MIX SCHEMES: capture, the built-ins and apply. NO DEVICE, no HID, no writes.

Every device write is intercepted, so this is safe to run with the desk plugged in and recording.
What it pins down is the part a live test cannot show cheaply: that a scheme is keyed by NAME, so a
Pro II scheme applied to a Duo writes the outputs both desks have and SKIPS the ones only the Pro II
has, instead of writing Headphone 3's mix onto whatever sits at that index. That is the whole reason
the format stores keys rather than indices, and an index bug there is silent on the wire.

Run: python DevTools/test_schemes.py
"""
from __future__ import annotations

import os
import sys
import tempfile

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import channels
import chat_isolation
import devices
import fake_model
import output_mixes
import rcp_read
import rcp_transfer
import routing_schemes
from _testkit import as_device, check, check_true, patched


class capture_writes:
    """Intercept every device write routing_schemes.apply can make, recording it instead.

    The set_cross_point_* writers are replaced WHOLE, which also removes their
    _check_cross_point guard - that guard is the subject of its own test below, and leaving it in
    here would make an out-of-range write raise instead of showing up in the log.

    `on_faders` is the layout the desk reads back, which apply asks for to learn what is linked."""

    def __init__(self, on_faders=None, layout=None):
        self.log = []
        self.layout = layout or fake_model.node("Rodecaster", (), [
            fake_model.node("CHANNEL", {"channelInputSource": code})
            for code in (PRO2_SOURCES if on_faders is None else on_faders)])

    def __enter__(self):
        log = self.log
        layout = self.layout
        self._patch = patched((rcp_read, {"read_model_stable": lambda fresh=False: layout}),
                              (rcp_transfer, {
            "set_output_routing": lambda o, m: log.append(("mode", o, m)),
            "set_cross_point_excluded": lambda o, s, ex: log.append(("xpt", o, s, ex)),
            "set_cross_point_level": lambda o, s, v: log.append(("level", o, s, round(v, 3))),
            "set_cross_point_offset": lambda o, s, v: log.append(("offset", o, s, round(v, 3))),
            "set_cross_point_linked": lambda o, s, linked: log.append(("link", o, s, linked))}))
        self._patch.__enter__()
        return self

    def __exit__(self, *exc):
        return self._patch.__exit__(*exc)

    def modes(self):
        return [(o, m) for kind, o, m in [e for e in self.log if e[0] == "mode"]]

    def xpts(self):
        return [e for e in self.log if e[0] == "xpt"]

    def levels(self):
        return [e for e in self.log if e[0] == "level"]

    def offsets(self):
        return [e for e in self.log if e[0] == "offset"]


# --- a synthetic model blob carrying a full matrix ------------------------------------------------
# The MIX block's cross-points (the count the matrix guard checks) at read index
# 13*source + output, plus the MIXMINUSES nodes read_output_modes reads. mixLevelWithAnchor is the
# ASCII 'level|anchor' string: equal halves = LINKED (follows the fader), different = a manual level.

# The desk we pretend to read: Chat (output 8) on Custom carrying Mic 1 only, Headphone 1 (output 0)
# on Custom with USB 1 (source 7) pulled down to 0.4 by hand, everything else normal.
CHAT_OUT, HP1_OUT, MIC1_SRC, USB1_SRC = 8, 0, 0, 7
MODES = [0] * 11
MODES[CHAT_OUT] = 2
MODES[HP1_OUT] = 2
# EVERY row a scheme covers, off the device model rather than written out: that is the wide,
# mode-independent set (the nine plus RODE's four Expanded rows), and a fixture narrower than the
# reader walks fabricates "included" for the rows it leaves out.
# The pairs are apart: no pair is linked on this desk, and a scheme holds one only while it is.
PRO2_SOURCES = tuple(s["index"] for s in devices.PRO2.matrix.channel_sources)
PAIR_12, PAIR_23, PAIR_34 = (p["index"] for p in devices.PRO2.matrix.pair_sources)
ALL_ROWS = devices.PRO2.matrix.all_source_indices


def cell(o, s):
    """(excluded, level_string) for one cross-point of the synthetic desk."""
    if o == CHAT_OUT:
        return (s != MIC1_SRC), "1|1"
    if o == HP1_OUT and s == USB1_SRC:
        return False, "0.4|0"          # unlinked: level differs from the anchor
    # LINKED, in the desk's own digits: the two halves are formatted separately and need not match
    # as text. A fader at the bottom, and one at its first step.
    if o == HP1_OUT and s == 1:
        return False, "-3.00258e-06|0"
    if o == HP1_OUT and s == 2:
        return False, "0.00787401|0.00787402"
    if o == HP1_OUT and s == 3:
        return False, "9.87202e-08|0"
    return False, "0.75|0.75"          # linked: level == anchor


MIX = devices.PRO2.matrix.block
parts = []
for i in range(devices.PRO2.matrix.cell_count):   # the count the guard checks against
    s, o = divmod(i, devices.PRO2.matrix.row_stride)
    excluded, lvl = cell(o, s) if s in PRO2_SOURCES and o < 11 else (False, "0|0")
    parts.append((MIX, "mixDisabled", excluded))
    parts.append((MIX, "mixLevelWithAnchor", lvl))
# THE GRID SITS INSIDE ITS NAMED BLOCK, because the matrix read is block-scoped: RCSYNCMIX carries
# the same cross-point names, so an unscoped read returns two grids concatenated.
MODE_ROWS = [("MIXMINUSES", "outputMixMinus", m) for m in MODES]
blob = fake_model.encode(MODE_ROWS + parts)


# --- capture --------------------------------------------------------------------------------------

print("CAPTURE: what a scheme records")
# Held for the whole run: the folder is removed when this object goes, at exit however it ends.
schemes_dir = tempfile.TemporaryDirectory(prefix="ac_schemes_test_", ignore_cleanup_errors=True)
routing_schemes.SCHEMES_DIR = schemes_dir.name
with as_device(devices.PRO2):
    cap = routing_schemes.capture("show", blob)
check_true("capture reports ok", cap.get("ok"))
scheme = cap["scheme"]
check("every output of this desk is recorded, by KEY",
      sorted(scheme["outputs"]), sorted(o["key"] for o in devices.PRO2.matrix.outputs))
check("the Chat output's mode is Custom", scheme["outputs"]["Chat"]["mode"], 2)
check("Chat carries Mic 1", scheme["outputs"]["Chat"]["sources"]["Mic1"]["excluded"], False)
check("and excludes the SMART pads (where a screen reader would go down the line)",
      scheme["outputs"]["Chat"]["sources"]["SMARTpads"]["excluded"], True)
check("an EXCLUDED cross-point records nothing but that (its level is inert and drifts)",
      scheme["outputs"]["Chat"]["sources"]["Mic2"], {"excluded": True})
check("a linked cross-point records no level of its own",
      "level" in scheme["outputs"]["Headphone2"]["sources"]["USB1"], False)
check("an UNLINKED one records its manual level",
      scheme["outputs"]["Headphone1"]["sources"]["USB1"], {"excluded": False, "linked": False,
                                                           "level": 0.4})
check("a fader at the bottom ('-3.00258e-06|0') is linked, with no manual level to replay",
      scheme["outputs"]["Headphone1"]["sources"]["Mic2"], {"excluded": False, "linked": True})
check("so is one at its first step ('0.00787401|0.00787402')",
      scheme["outputs"]["Headphone1"]["sources"]["Mic3"], {"excluded": False, "linked": True})
check("and one a rounding above the bottom ('9.87202e-08|0')",
      scheme["outputs"]["Headphone1"]["sources"]["Mic4"], {"excluded": False, "linked": True})
check("a cell that will not parse is all Nones",
      rcp_read.decode_level_cell("abc|0"),
      {"level": None, "anchor": None, "linked": None, "offset": None})

print("\nDECODE: mixLink decides linked, and a linked cell may sit at an offset")
# Cells as a Pro II on fw 1.7.6 reports them.
decoded = rcp_read.decode_level_cell("0.115718|0.11811", True)
check("a linked cell away from its fader is still linked", decoded["linked"], True)
check("and its offset is level less anchor", round(decoded["offset"], 4), -0.0024)
check("a linked cell at its fader has no offset",
      rcp_read.decode_level_cell("0.755906|0.755906", True)["offset"], 0.0)
check("an unlinked cell has a level of its own and no offset",
      rcp_read.decode_level_cell("0.76|1", False),
      {"level": 0.76, "anchor": 1.0, "linked": False, "offset": None})
check("without mixLink, level equal to anchor is all there is to go on",
      rcp_read.decode_level_cell("0.115718|0.11811")["linked"], False)

print("\nCAPTURE: with mixLink in the grid, a linked source keeps its offset")
# The same desk with each cross-point's mixLink, and Chat (source 8) in Headphone 1 linked at an
# offset of -0.15 from its fader, which the level alone would read as unlinked.
CHAT_SRC = 8
linked_parts = []
for i in range(devices.PRO2.matrix.cell_count):
    s, o = divmod(i, devices.PRO2.matrix.row_stride)
    excluded, lvl = cell(o, s) if s in PRO2_SOURCES and o < 11 else (False, "0|0")
    link = not (o == HP1_OUT and s == USB1_SRC)
    if o == HP1_OUT and s == CHAT_SRC:
        lvl = "0.6|0.75"
    linked_parts += [(MIX, "mixDisabled", excluded), (MIX, "mixLevelWithAnchor", lvl),
                     (MIX, "mixLink", link)]
# Every source in the grid on a fader but Mic 4 (source 3): off a fader mixLink stays True whatever
# the link, so there the level alone decides.
STRIPS = [fake_model.node("CHANNEL", {"channelInputSource": code})
          for code in PRO2_SOURCES if code != 3]
linked_blob = fake_model.node("Rodecaster", (), STRIPS + [
    fake_model.node("MIXMINUSES", [("outputMixMinus", m) for m in MODES]),
    fake_model.node(MIX, [(name, value) for _block, name, value in linked_parts])])
with as_device(devices.PRO2):
    linked_scheme = routing_schemes.capture("offsets", linked_blob)["scheme"]
hp1 = linked_scheme["outputs"]["Headphone1"]["sources"]
check("the linked source at an offset records it, and stays linked",
      hp1["Chat"], {"excluded": False, "linked": True, "offset": -0.15})
check("the unlinked one still records its manual level",
      hp1["USB1"], {"excluded": False, "linked": False, "level": 0.4})
check("and one linked at its fader records no offset",
      hp1["Mic1"], {"excluded": False, "linked": True})
with as_device(devices.PRO2):
    off_fader = rcp_read.read_matrix_levels(linked_blob)["levels"][HP1_OUT][3]
check("a source on no fader is judged by mixLink too",
      (off_fader["linked"], round(off_fader["offset"], 3)), (True, 0.0))
check("a placeholder is its fader's level, not an offset or a level of its own",
      rcp_read.decode_level_cell("-1|0", True),
      {"level": 0.0, "anchor": 0.0, "linked": True, "offset": 0.0})
# RODE'S EXPANDED ROWS ARE IN THE SCHEME WHATEVER MODE THE DESK IS IN. The desk publishes their
# cross-points either way, and a scheme whose shape followed the mode left a Virtual A cell behind
# when one saved in Standard was applied in Expanded.
check("a Virtual A cross-point is recorded like any other",
      scheme["outputs"]["Chat"]["sources"]["VirtualA"], {"excluded": True})
check("and the wide set is what got captured, not the display set",
      len(scheme["outputs"]["Chat"]["sources"]), len(PRO2_SOURCES))
check("the desk it was taken from is stamped on it", scheme["device_name"], devices.PRO2.name)

print("\nCAPTURE: one output only, which is what makes a preset safe to fire mid-show")
with as_device(devices.PRO2):
    one = routing_schemes.capture("chatonly", blob, only="Chat")
    bad = routing_schemes.capture("nope", blob, only="Headphone9")
check_true("capture of a single output reports ok", one.get("ok"))
check("and records that output ALONE", sorted(one["scheme"]["outputs"]), ["Chat"])
check("with the same content the whole-desk capture gave it",
      one["scheme"]["outputs"]["Chat"], scheme["outputs"]["Chat"])
check("an output this desk does not have is refused rather than saved empty", bad.get("ok"), False)
with as_device(devices.PRO2):
    # The SCOPE SUFFIX is what the dropdown reads out, so it is pinned: a preset that rewrites
    # everything and one that touches a single output must never sound alike.
    check("a one-output preset says so", routing_schemes.scope_text(one["scheme"]), "Chat output only")
    check("a whole-desk one says so", routing_schemes.scope_text(scheme), "every output")
with as_device(devices.DUO):
    check("scope is answered for the desk in front of you, not the one it was saved on",
          routing_schemes.scope_text(scheme), "every output")

print("\nCAPTURE: a matrix that changed shape is refused, not half-saved")
with as_device(devices.PRO2):
    short = routing_schemes.capture("show", fake_model.encode(MODE_ROWS + parts[:40]))
check("capture refuses when the cross-point count is wrong", short.get("ok"), False)
check_true("and says why", "changed shape" in (short.get("message") or ""))
with as_device(devices.PRO2):
    old = routing_schemes.capture("show", fake_model.encode(
        [("SYSTEM", "systemFirmwareVersion", "1.6.8")] + MODE_ROWS + parts[:40]))
check_true("old firmware is named as the cause, with the fix",
           old.get("message", "").startswith("The desk's firmware is 1.6.8, older than 1.7.3")
           and "Updating the desk's firmware" in old.get("message", ""))
check_true("and no phone caller is blamed", "CallMe" not in old.get("message", ""))

print("\nSAVE and LIST (flat JSON files, one per scheme)")
with as_device(devices.PRO2):
    routing_schemes.save("show", scheme)
check("the saved scheme is listed", routing_schemes.list_names(), ["show"])
check("and loads back identical", routing_schemes.load("show")["scheme"] == scheme, True)
check("a name with a path separator in it is refused", routing_schemes.safe_name("a/b"), None)
check("as is one with a dot, so no scheme can be named ..", routing_schemes.safe_name(".."), None)
# A file that parses as JSON but is not a scheme is refused like an unreadable one, so one bad file
# cannot take the whole Mix preset list down.
for bad, text in (("list", "[]"), ("flat", '{"outputs": []}')):
    with open(routing_schemes._path(bad), "w", encoding="utf-8") as f:
        f.write(text)
check("JSON that is not a scheme does not load",
      [routing_schemes.load(n).get("ok") for n in ("list", "flat")], [False, False])
with as_device(devices.PRO2), patched((channels, {"usb_expanded": lambda: False})):
    listed = output_mixes.read_routing_schemes()
check("and the Mix preset list still lists the good one",
      [s["name"] for s in listed["saved"]], ["show"])
for bad in ("list", "flat"):
    os.remove(routing_schemes._path(bad))


# --- apply ----------------------------------------------------------------------------------------

print("\nAPPLY: the writes, and the order they go out in")
with as_device(devices.PRO2), capture_writes() as w:
    res = routing_schemes.apply({"outputs": {"Chat": scheme["outputs"]["Chat"]}}, pace=0)
check_true("apply reports ok", res["ok"])
check("only the output the scheme names is touched", res["outputs"], ["Chat output"])
check("its mode is written first",
      w.log[0], ("mode", 8, 2))
check("every source of the desk is set on that output, the pairs' rows included",
      len(w.xpts()), len(ALL_ROWS))
check("Mic 1 included, the rest excluded",
      sorted({(s, ex) for _k, _o, s, ex in w.xpts()}),
      sorted([(s, s not in (MIC1_SRC, PAIR_12)) for s in ALL_ROWS]))
check("and nothing else was written", w.modes(), [(8, 2)])

print("\nAPPLY: manual levels ride with the mix")
with as_device(devices.PRO2), capture_writes() as w:
    routing_schemes.apply({"outputs": {"Headphone1": scheme["outputs"]["Headphone1"]}}, pace=0)
check("the one unlinked cross-point gets its level back", w.levels(), [("level", 0, 7, 0.4)])
check("and it is unlinked first, or the write would be ignored",
      ("link", 0, 7, False) in w.log, True)

print("\nOFFSET WRITE: the fader's position rides with it when known")
check("with no anchor, the offset alone",
      rcp_transfer.cross_point_offset_value(-0.15), "-0.15|0")
check("with the fader's position, the level it lands at, so the desk model's copy reads true",
      rcp_transfer.cross_point_offset_value(0.1, 0.755906), "0.8559|0.7559")
check("decoded linked, that copy gives the offset back",
      round(rcp_read.decode_level_cell(
          rcp_transfer.cross_point_offset_value(0.1, 0.755906), True)["offset"], 4), 0.1)

print("\nAPPLY: a linked source's offset rides with the mix")
offset_scheme = {"outputs": {"Headphone1": {"mode": 2, "sources": {
    "USB1": {"excluded": False, "linked": True, "offset": -0.15}}}}}
with as_device(devices.PRO2), capture_writes() as w:
    routing_schemes.apply(offset_scheme, pace=0)
check("the offset is written", w.offsets(), [("offset", 0, 7, -0.15)])
check("after the include, whose link request clears it",
      w.log.index(("xpt", 0, 7, False)) < w.log.index(("offset", 0, 7, -0.15)), True)
check("and the source stays linked: no unlink, no level", (w.levels(),
      [e for e in w.log if e[0] == "link"]), ([], []))

print("\nAPPLY: a level goes back wherever the source is in, heard now or not")
main_mix = {"outputs": {"Headphone2": {"mode": 0, "sources": {
    "USB1": {"excluded": False, "linked": False, "level": 0.4}}}}}
with as_device(devices.PRO2), capture_writes() as w:
    routing_schemes.apply(main_mix, pace=0)
check("an output on Main Mix takes it too: the desk keeps the Custom mix for later", w.levels(),
      [("level", 1, 7, 0.4)])
excluded_level = {"outputs": {"Headphone2": {"mode": 2, "sources": {
    "USB1": {"excluded": True, "linked": False, "level": 0.4}}}}}
with as_device(devices.PRO2), capture_writes() as w:
    routing_schemes.apply(excluded_level, pace=0)
check("a source that is excluded from the mix does not", w.levels(), [])


# --- linked pairs: heard through a row of their own -------------------------------------------------

print("\nLINKED PAIRS: the pair's own row is what the desk plays")
LINKED = (0, 1, PAIR_34, -1)
p34, m3, m4 = "Mic3+Mic4", "Mic3", "Mic4"


def chat_cells(cells, on_faders):
    """{source code: excluded} as written to Chat for a Custom scheme of `cells`."""
    with as_device(devices.PRO2), capture_writes(on_faders) as log:
        routing_schemes.apply({"outputs": {"Chat": {"mode": 2, "sources": cells}}}, pace=0)
    return {s: ex for _k, _o, s, ex in log.xpts()}, log


with as_device(devices.PRO2):
    mic_only = {x["id"]: x for x in routing_schemes.builtins()}["chat-mic-only"]
for label, layout, kept in (("Mic 3 + 4 linked", LINKED, {0, PAIR_12}),
                            ("Mic 1 + 2 linked", (PAIR_12, -1, 2, 3), {0, PAIR_12}),
                            ("nothing linked", (0, 1, 2, 3), {0, PAIR_12})):
    got, _log = chat_cells(mic_only["scheme"]["outputs"]["Chat"]["sources"], layout)
    check(f"Chat = my mic only, {label}: only the rows holding Mic 1 are in",
          {s for s, ex in got.items() if not ex}, kept)
with as_device(devices.PRO2):
    named = {x["id"]: x for x in routing_schemes.builtins(vec=[PAIR_12, -1, 2, 3])}["chat-mic-only"]
check_true("and with Mic 1 in a pair, the description says the pair goes",
           named["description"].startswith("Only Mic 1 + 2 goes to the Chat output"),
           named["description"])

IN, OUT = {"excluded": False, "linked": True}, {"excluded": True}
OWN = {"excluded": False, "linked": False, "level": 0.4}
got, _log = chat_cells({m3: IN, m4: IN, p34: OUT}, LINKED)
check("a scheme saved with the pair linked puts each row back while it still is",
      (got[2], got[3], got[PAIR_34]), (False, False, True))
got, _log = chat_cells({m3: IN, m4: IN, p34: OUT}, (0, 1, 2, 3))
check("and once it is not, both mics take what the pair had", (got[2], got[3]), (True, True))
_got, log = chat_cells({m3: OWN, m4: IN}, LINKED)
check("one saved with the mics apart gives the pair its lower mic's level",
      ("level", CHAT_OUT, PAIR_34, 0.4) in log.log, True)
_got, log = chat_cells({m3: OWN, m4: IN}, (0, 1, 2, 3))
check("but writes no level to a pair that is not linked",
      [e for e in log.levels() if e[2] == PAIR_34], [])

pair_parts = []
for i in range(devices.PRO2.matrix.cell_count):
    s, o = divmod(i, devices.PRO2.matrix.row_stride)
    lvl = {PAIR_12: "-1|0", PAIR_34: "0.3|0.75"}.get(s, "0.75|0.75")
    pair_parts += [("mixDisabled", s == PAIR_34 and o == CHAT_OUT), ("mixLevelWithAnchor", lvl),
                   ("mixLink", s != PAIR_34)]
pair_blob = fake_model.node("Rodecaster", (), [
    fake_model.node("CHANNEL", {"channelInputSource": code}) for code in LINKED] + [
    fake_model.node("MIXMINUSES", [("outputMixMinus", m) for m in MODES]),
    fake_model.node(MIX, pair_parts)])
with as_device(devices.PRO2):
    paired = routing_schemes.capture("paired", pair_blob)["scheme"]
    said = routing_schemes.describe({"outputs": {"Chat": paired["outputs"]["Chat"]}})
    state = rcp_read.read_matrix_state(pair_blob)
check("the grid read covers the pair's row", state["excluded"][CHAT_OUT][PAIR_34], True)
check("a linked pair is saved: muted in Chat", paired["outputs"]["Chat"]["sources"][p34], OUT)
check("and at its own level in Headphone 1", paired["outputs"]["Headphone1"]["sources"][p34],
      {"excluded": False, "linked": False, "level": 0.3})
check("a pair that is not linked is not saved",
      [k for k in paired["outputs"]["Chat"]["sources"] if "+" in k], [p34])
check_true("the description counts the pair as one source, not three",
           "carrying 8 of 9 sources" in said, said)
with as_device(devices.PRO2), patched((channels, {"usb_expanded": lambda: False})):
    model = [(s["label"], s["carries"]) for s in output_mixes.matrix_model(LINKED)["sources"]]
    apart = [s["label"] for s in output_mixes.matrix_model((0, 1, 2, 3))["sources"]]
check("the page lists the pair in place of its two mics", model[:4],
      [("Mic 1", [0]), ("Mic 2", [1]), ("Mic 3 + 4", [2, 3]), ("USB 1 (Main Stereo)", [7])])
check("and the mics when nothing is linked", apart[:4], ["Mic 1", "Mic 2", "Mic 3", "Mic 4"])
with as_device(devices.PRO2), patched((rcp_read, {"read_model_stable": lambda fresh=False: pair_blob})):
    _mode, heard, levels = chat_isolation.ChatIsolation(0)._snapshot()
check("isolating one channel mutes a linked pair's row, and leaves the two mics' rows alone",
      [s for s in (0, 1, 2, 3, *(PAIR_12, PAIR_23, PAIR_34)) if s in heard], [0, 1, PAIR_34])
check("and the pair's own level is there to correct for", levels[PAIR_34]["level"], 0.3)


# --- the reason it is keyed by name ----------------------------------------------------------------

print("\nCROSS-DEVICE: a Pro II scheme applied to a Duo")
with as_device(devices.DUO), capture_writes() as w:
    res = routing_schemes.apply(scheme, pace=0)
duo_out_keys = [o["key"] for o in devices.DUO.matrix.outputs]
check("only outputs the Duo really has are written",
      sorted({o for _k, o, _m in [e for e in w.log if e[0] == "mode"]}),
      sorted(o["index"] for o in devices.DUO.matrix.outputs))
check("the Pro II-only outputs are named as skipped, not guessed at",
      sorted(res["skipped"]), sorted(["CallMe1", "Headphone3", "Headphone4", "Mic3", "Mic4"]))
check("the Duo's Headphone 1 is index 0 on both desks, so its mix does carry over",
      ("mode", 0, 2) in w.log, True)
check("and nothing was written to index 2 or 3 (the Pro II's Headphone 3 and 4)",
      [e for e in w.log if e[0] in ("mode", "xpt") and e[1] in (2, 3)], [])

print("\nMIX MINUS is not written to an output that does not offer it")
mm = {"outputs": {"Headphone1": {"mode": 1, "sources": {}}}}
with as_device(devices.PRO2), capture_writes() as w:
    routing_schemes.apply(mm, pace=0)
check("it falls back to that output's default mode", w.modes(), [(0, 0)])


# --- the built-ins ----------------------------------------------------------------------------------

print("\nBUILT-INS: derived from the connected desk, never stored")
with as_device(devices.PRO2):
    b = {x["id"]: x for x in routing_schemes.builtins()}
check("three of them on the Pro II", sorted(b), ["chat-mic-only", "chat-normal", "normal"])
check("only 'everything normal' is marked destructive",
      [k for k in b if b[k]["destructive"]], ["normal"])
check("'everything normal' names every output", len(b["normal"]["scheme"]["outputs"]),
      len(devices.PRO2.matrix.outputs))
check("and puts each one back to its default mode",
      {k: v["mode"] for k, v in b["normal"]["scheme"]["outputs"].items()},
      {o["key"]: o["default_mode"] for o in devices.PRO2.matrix.outputs})
check("the Chat presets touch the CHAT OUTPUT ONLY",
      (sorted(b["chat-mic-only"]["scheme"]["outputs"]),
       sorted(b["chat-normal"]["scheme"]["outputs"])), (["Chat"], ["Chat"]))
check("'Chat back to normal' writes MIX MINUS, the Chat output's own default, not the Main Mix",
      b["chat-normal"]["scheme"]["outputs"]["Chat"]["mode"], 1)
check("and re-includes every source, following the faders",
      all(not c["excluded"] and c["linked"]
          for c in b["chat-normal"]["scheme"]["outputs"]["Chat"]["sources"].values()), True)
check("'Chat = my mic only' keeps Mic 1 and nothing else",
      sorted(k for k, c in b["chat-mic-only"]["scheme"]["outputs"]["Chat"]["sources"].items()
             if not c["excluded"]), ["Mic1"])

with as_device(devices.DUO):
    duo_b = {x["id"]: x for x in routing_schemes.builtins()}
check("the Duo gets its own three, built from ITS matrix", sorted(duo_b), sorted(b))
check("and its 'everything normal' names only the Duo's outputs",
      sorted(duo_b["normal"]["scheme"]["outputs"]), sorted(duo_out_keys))
check("'Chat = my mic only' excludes the Duo's Headset, which the Pro II has no source for",
      duo_b["chat-mic-only"]["scheme"]["outputs"]["Chat"]["sources"]["Headset"]["excluded"], True)

print("\nBUILT-IN 'everything normal' resets every output, write for write")
with as_device(devices.PRO2), capture_writes() as w:
    routing_schemes.apply(b["normal"]["scheme"], pace=0)
check("every output gets its default mode",
      sorted(w.modes()), sorted((o["index"], o["default_mode"]) for o in devices.PRO2.matrix.outputs))
check("every cross-point of every output is re-included",
      len(w.xpts()), len(devices.PRO2.matrix.outputs) * len(ALL_ROWS))
check("and none of them is excluded", [e for e in w.xpts() if e[3]], [])

print("\nDESCRIBE: what the page says before you commit to a scheme")
with as_device(devices.PRO2):
    text = routing_schemes.describe(b["chat-mic-only"]["scheme"])
check_true("names the output and the mode", "Sets Chat output to a custom mix" in text)
check_true("and says how many sources survive", "carrying 1 of 10 sources" in text)
# THE COUNT FOLLOWS THE MODE while the stored scheme does not: the page shows 14 rows in Expanded
# and 10 in Standard, so a fixed denominator would name rows the user cannot see.
with as_device(devices.PRO2):
    wide = routing_schemes.describe(b["chat-mic-only"]["scheme"], expanded=True)
check_true("and counts Expanded's four when the desk is in Expanded",
           "carrying 1 of 14 sources" in wide)
with as_device(devices.PRO2):
    full = routing_schemes.describe(b["normal"]["scheme"])
check("a whole-desk scheme is summarised, not listed output by output (it is read aloud)",
      full, "Sets all 11 outputs to their normal mix.")
part = {"outputs": dict(list(b["normal"]["scheme"]["outputs"].items())[:4])}
part["outputs"]["Chat"] = {"mode": 0, "sources": {}}
with as_device(devices.PRO2):
    some = routing_schemes.describe(part)
check_true("a scheme naming SOME outputs does not claim to set all of them",
           some.startswith("Sets 5 outputs"))
check_true("and an output off its own default mode is named, not called normal",
           "4 to their normal mix, and Chat output to the main mix." in some)
with as_device(devices.DUO):
    warn = routing_schemes.describe(scheme)
check_true("a scheme with outputs this desk lacks says so up front", "would be skipped" in warn)

print("\nDELETE")
check_true("delete reports ok", routing_schemes.delete("show").get("ok"))
check("the store is empty again", routing_schemes.list_names(), [])
check("deleting what is not there is an error, not a silent success",
      routing_schemes.delete("show").get("ok"), False)

print()
sys.exit(_testkit.finish())
