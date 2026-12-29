"""Unit tests for the per-strip CHAIN diff and its write ORDER. NO DEVICE, no HID, no writes.

THE ORDER IS LOAD-BEARING: in SIMPLE mode the desk derives most of the chain from the three VoxLab
knobs, so a derived value written BEFORE a knob is recomputed away and the swap fails on the desk
while every write reports success. These tests pin the rules down:
  mode first -> knobs -> neutral params -> derived family -> preset marker LAST.

Run: python DevTools/test_chain.py
"""
from __future__ import annotations

import contextlib
import sys

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import channels as c
import devices
import faders
import mic_presets
import rcp_read
import rcp_transfer
from _testkit import as_device, check, check_in, hold_desk, patched

# PIN THE DESK AND ITS FADER LAYOUT. `proc_key` resolves a channel to the strip it is sitting
# on RIGHT NOW, so without this the order checks below read the attached desk's live layout and
# fail on any desk that has Mic 2 off its fader - which says nothing about the write order this
# file exists to pin. Offline tests must not depend on what happens to be plugged in.
devices.force_device(devices.PRO2)
hold_desk(list(devices.PRO2.fader.default_vector))


def chain(**over):
    """A full chain dict with every value at a known baseline, plus overrides."""
    ch = {
        "bools": {p: False for p in c.CHAIN_BOOL_PROPS},
        "floats": {p: 0.5 for p in c.CHAIN_FLOAT_PROPS},
        "fx_bools": {p: False for p in c.CHAIN_FX_BOOL_PROPS},
        "fx_floats": {p: 0.5 for p in c.CHAIN_FX_FLOAT_PROPS},
        "marker": 1,
    }
    for group, vals in over.items():
        if group == "marker":
            ch["marker"] = vals
        else:
            ch[group].update(vals)
    return ch


print("NOTHING TO DO WHEN THE CHAINS MATCH")
a = chain()
check("identical chains produce no writes", c.chain_diff(a, a), [])
check("a full write when there is no current", len(c.chain_diff(a, None)),
      len(c.CHAIN_BOOL_PROPS) + len(c.CHAIN_FLOAT_PROPS) + len(c.CHAIN_FX_BOOL_PROPS)
      + len(c.CHAIN_FX_FLOAT_PROPS) + 1)

print("\nFLOAT EPSILON: DEVICE ROUNDING IS NOT A CHANGE")
near = chain(floats={"eqLowGain": 0.5 + 1e-9})
check("a float32-rounding difference is ignored", c.chain_diff(near, a), [])
real = chain(floats={"eqLowGain": 0.6})
check("a real difference is written", [p for _k, p, _v in c.chain_diff(real, a)], ["eqLowGain"])

print("\nWRITE ORDER")
full = c.chain_diff(chain(bools={c.CHAIN_ADVANCED_PROP: True},
                          floats={p: 0.9 for p in c.CHAIN_FLOAT_PROPS},
                          marker=2), a)
names = [p for _k, p, _v in full]
check("processing MODE is first", names[0], c.CHAIN_ADVANCED_PROP)
check("preset marker is last", names[-1], c.CHAIN_PRESET_MARKER_PROP)
for knob in c.VOXLAB_KNOB_PROPS:
    for derived in c.DERIVED_FLOAT_PROPS:
        if names.index(knob) > names.index(derived):
            check(f"{knob} before {derived}", False, True)
            break
    else:
        continue
    break
else:
    check("every VoxLab knob is written before every derived param", True, True)
check("derived params sit after the neutral ones",
      names.index("aphexAEMix") > names.index("hpfSlope"), True)

print("\nONLY THE DIFFERENCES")
one = chain(floats={"channelDepth": 0.8})
check("a single changed knob is one write", [p for _k, p, _v in c.chain_diff(one, a)],
      ["channelDepth"])
check("marker-only change is one write", [p for _k, p, _v in c.chain_diff(chain(marker=2), a)],
      [c.CHAIN_PRESET_MARKER_PROP])

print("\nMISSING VALUES ARE SKIPPED, NOT WRITTEN AS None")
holey = chain()
holey["floats"]["eqLowGain"] = None
holey["bools"][c.CHAIN_ADVANCED_PROP] = None
check("None values produce no write", c.chain_diff(holey, a), [])

print("\nTHE CHAIN COVERS EVERY PROCESSING SETTING A STRIP HOLDS")
check("advanced flag is in the chain", c.CHAIN_ADVANCED_PROP in c.CHAIN_BOOL_PROPS, True)
check("bypass is in the chain", "channelBypassProcessing" in c.CHAIN_BOOL_PROPS, True)
check("the FX block is in the chain",
      ("echoOn" in c.CHAIN_FX_BOOL_PROPS and "echoMix" in c.CHAIN_FX_FLOAT_PROPS), True)
check("the 38 params are in the chain", len(c.CHAIN_FLOAT_PROPS), 38)
check("both stereo pan legs are in the chain",
      {"channelPanL", "channelPanR"} <= set(c.CHAIN_FLOAT_PROPS), True)
# Q IS AN INDEPENDENT, WRITABLE PARAMETER, so the chain has to carry it or moving a channel to
# another fader quietly reshapes its EQ. The tempting inference the other way - the RODE app never
# sends Q, yet Q moves in the model diffs, so the device must recompute it - is false: writing a
# band's gain moves no Q, writing a band's frequency moves no Q, and writing Q directly lands and
# reads back exactly.
check("all three Q values ARE in the chain, because Q is independent and writable",
      sorted(p for p in c.CHAIN_FLOAT_PROPS if p.endswith("Q")),
      ["eqHighQ", "eqLowQ", "eqMidQ"])


# ---------------------------------------------------------------------------------------------
# BOTH LAYOUT PATHS MUST CARRY THE CHAIN. action_set_fader (move one fader) is the obvious one;
# action_reset_faders (back to the default layout) is the one that gets missed, and it moves EVERY
# channel at once, so it is the worst place to lack it - a reset without it silently leaves each
# chain on its old strip and hands USB 1 a mic voicing with the gate on. No device: the layout read,
# the chain read/write and the fader write are all stubbed.
# ---------------------------------------------------------------------------------------------
PRO2_DEFAULT = list(devices.PRO2_FADERS.default_vector)   # (0,1,2,3,10,11,7,8,9)
# A layout in real use: USB 1 (code 7) pulled onto strip 1 so a real fader controls the PC audio,
# which pushes Mic 2 (code 1) down to strip 6. A reset from here sends USB 1 to strip 6, where Mic
# 2's voicing sits, so without the chains following, the PC audio comes up gated.
IN_USE_VEC = [0, 7, 2, 3, 10, 11, 1, 8, 9, 9]
GATED_STRIP = 6                                           # where Mic 2's voicing sits before the reset


class fake_desk:
    """Stand in for the desk: a layout plus one chain per strip, recording every write."""

    def __init__(self, vec, gated_strip=GATED_STRIP, dev=devices.PRO2):
        self.vec = list(vec)
        self.dev = dev
        # One strip carries a MIC voicing with the noise gate ON; the rest are neutral. If the
        # chains do NOT follow, whoever lands on that strip inherits the gate - the actual symptom.
        self.chains = [chain(bools={"noiseGateOn": True}) if i == gated_strip else chain()
                       for i in range(len(vec))]
        self.fader_writes = []
        self.chain_writes = []

    def __enter__(self):
        self._stack = contextlib.ExitStack()
        self._stack.enter_context(as_device(self.dev))
        self._stack.enter_context(patched(
            (rcp_read, {"read_model": lambda *a, **k: b""}),
            (faders, {"read_fader_vector": lambda *a, **k: list(self.vec)}),
            (c, {"read_chains": lambda *a, **k: [dict(ch) for ch in self.chains],
                 "write_chain": self._write_chain}),
            (rcp_transfer, {"set_fader_source": self._set_fader})))
        return self

    def __exit__(self, *exc):
        return self._stack.__exit__(*exc)

    def _set_fader(self, i, code):
        self.fader_writes.append((i, code))
        self.vec[i] = code

    def _write_chain(self, dst, want, current):
        diff = c.chain_diff(want, current)
        self.chain_writes.append((dst, len(diff)))
        self.chains[dst] = dict(want)          # the desk now holds it, so the read-back agrees
        return {"written": len(diff)}


def gate_on(desk, code):
    """Is the noise gate on for whichever strip `code` sits on now?"""
    return desk.chains[desk.vec.index(code)]["bools"]["noiseGateOn"]


print("\nRESET FADERS CARRIES THE CHAIN")
with fake_desk(IN_USE_VEC) as desk:
    res = faders.action_reset_faders()
check("the reset succeeds", res.get("ok"), True)
check("it wrote the default layout", [code for _i, code in desk.fader_writes], PRO2_DEFAULT)
check("it reports that the chains moved", "followed" in res["message"], True)
# THE POINT. USB 1 lands on strip 6, where the gated mic voicing sits. Its own chain has to arrive
# with it, or USB 1 comes up gated.
check("USB 1 landed on the strip that held the gated voicing", desk.vec.index(7), GATED_STRIP)
check("USB 1 is NOT gated: its own chain followed it", gate_on(desk, 7), False)
check("and Mic 2's voicing followed Mic 2, gate still on", gate_on(desk, 1), True)

print("\nRESET FADERS DROPS A LINK IT TAKES OFF THE FADERS")
# The reset unlinks the pair without the unlink that would take its record, and a record left behind
# would decide the mutes of a later unlink.
paired = list(PRO2_DEFAULT)
pair_code, lower, upper, _label = devices.PRO2_FADERS.stereo_pairs[0]
paired[paired.index(lower)] = pair_code
paired[paired.index(upper)] = -1
taken = []
with fake_desk(paired), patched((c, {"take_link": lambda _desk, code: taken.append(code)})):
    faders.action_reset_faders()
check("the pair's link record is taken", taken, [pair_code])

print("\nRESET FADERS CARRIES THE LEVEL")
# A channel landing on a virtual fader takes that strip's level, so one moved from a fader at 20
# onto one at 100 would jump, and onto one at zero would go silent.
swapped = list(PRO2_DEFAULT)
swapped[6], swapped[7] = swapped[7], swapped[6]
levels = [0] * 6 + [100, 20, 64]
level_writes = []
with fake_desk(swapped) as desk, patched(
        (rcp_transfer, {"fader_levels": lambda _blob: levels,
                        "set_fader_level": lambda i, v: level_writes.append((i, v))})):
    res = faders.action_reset_faders()
check("each channel moved between virtual faders keeps its own level",
      sorted(level_writes), [(6, 20), (7, 100)])
check_in("and the reply says so", "kept its level of 16 percent", res["message"])

print("\nA RESET THAT CHANGES NOTHING WRITES NO CHAIN")
with fake_desk(PRO2_DEFAULT) as desk:
    faders.action_reset_faders()
check("already on the default, so nothing moves", desk.chain_writes, [])

print("\nTHE DUO CARRIES CHAINS TOO")
with fake_desk(IN_USE_VEC, dev=devices.DUO) as desk:
    res_duo = faders.action_reset_faders()
check("the reset succeeds on a Duo", res_duo.get("ok"), True)
check("a reset moves the chains on a Duo as it does on a Pro II", bool(desk.chain_writes), True)

# ---------------------------------------------------------------------------------------------
# MOVING A CHANNEL ONTO AN EMPTY FADER. A desk with more faders than sources has one spare, and the
# Duo ships that way. The naive swap reports success and does the wrong thing: the displaced
# "channel" is nothing, so the old slot keeps the source, and resolving the duplicate that makes
# overwrites the very slot the user asked for, leaving a CALLER on the empty fader.
# ---------------------------------------------------------------------------------------------
print("\nA CHANNEL MOVES ONTO AN EMPTY FADER, AND VACATES THE ONE IT LEFT")
DUO_FACTORY = [0, 1, 10, 11, 2, 7, 8, 9, -1]
duo_order = [code for code, _ in devices.DUO.fader.assignable]
with as_device(devices.DUO):
    got = faders._tidy_fader_target(DUO_FACTORY, 8, 2, duo_order)
    check("the Headset really lands on the empty fader", got[8], 2)
    check("and the fader it came from is now the empty one", got[4], -1)
    check("no caller is conjured onto a fader", 16 in got, False)
    check("still exactly one empty fader", got.count(-1), 1)
    check("every source still appears exactly once",
          sorted(x for x in got if x >= 0), sorted(x for x in DUO_FACTORY if x >= 0))
    check("an occupied-to-occupied swap still swaps",
          faders._tidy_fader_target(DUO_FACTORY, 6, 7, duo_order),
          [0, 1, 10, 11, 2, 8, 7, 9, -1])

# The Pro II has MORE sources than faders, so it has no empty strip. Pinned anyway, so the
# empty-fader handling cannot disturb its swaps.
print("\nAND THE PRO II IS UNCHANGED (more sources than faders, so no empty strip)")
PRO2_FACTORY = [0, 1, 2, 3, 10, 11, 7, 8, 9]
pro2_order = [code for code, _ in devices.PRO2.fader.assignable]
check("a swap still swaps", faders._tidy_fader_target(PRO2_FACTORY, 0, 8, pro2_order),
      [8, 1, 2, 3, 10, 11, 7, 0, 9])
check("bringing the off-fader source on still displaces one",
      faders._tidy_fader_target(PRO2_FACTORY, 0, 16, pro2_order),
      [16, 1, 2, 3, 10, 11, 7, 8, 9])


# ---------------------------------------------------------------------------------------------
# A LINKED PAIR MOVES LIKE ANY CHANNEL. `fader_choices` is the one list the page offers and the
# write accepts, so a pair on a fader must be in it and its two mics must not: Mic 3 on a fader of
# its own while 3 + 4 is linked would be heard twice.
# ---------------------------------------------------------------------------------------------
print("\nA LINKED PAIR IS OFFERED, AND ITS MICS ARE NOT")
PAIR_34 = 6
LINKED = [0, 1, 11, 7, 8, 9, 16, PAIR_34, 10]     # 3 + 4 on fader 8, Call Me on 7, Bluetooth on 9
linked_codes = [code for code, _name in faders.fader_choices(LINKED, devices.PRO2.fader)]
check("the pair is offered, in Mic 3's place", linked_codes[:3], [0, 1, PAIR_34])
check("neither of its mics is", {2, 3} & set(linked_codes), set())
check("it is named, not offered as a bare number",
      dict(faders.fader_choices(LINKED, devices.PRO2.fader))[PAIR_34], "Mic 3 + 4")
unlinked_codes = [code for code, _name in faders.fader_choices(PRO2_FACTORY, devices.PRO2.fader)]
check("with nothing linked no pair is offered, since that would be a link",
      set(devices.PRO2.fader.pair_map) & set(unlinked_codes), set())
check("and both mics are", {2, 3} <= set(unlinked_codes), True)


def no_levels():
    return patched((rcp_transfer, {"fader_levels": lambda _blob: [50] * 9,
                                   "set_fader_level": lambda i, v: None}))


print("\nMOVING A LINKED PAIR SWAPS IT, PROCESSING AND ALL")
with fake_desk(LINKED, gated_strip=7) as desk, no_levels():
    res = faders.action_set_fader(6, PAIR_34)
check("the move succeeds", res.get("ok"), True)
check("the pair is on fader 7 and Call Me took fader 8", desk.vec[6:8], [PAIR_34, 16])
check("only those two faders were written", sorted(i for i, _c in desk.fader_writes), [6, 7])
check("the pair's processing went with it", gate_on(desk, PAIR_34), True)
check("and Call Me's went with Call Me", gate_on(desk, 16), False)

print("\nA LINKED MIC OR AN UNLINKED PAIR IS REFUSED, AND NOTHING IS WRITTEN")
with fake_desk(LINKED) as desk:
    res = faders.action_set_fader(0, 2)
check("Mic 3 on a fader of its own is refused while linked", res.get("ok"), False)
check_in("and the reply says why", "linked into Mic 3 + 4", res["message"])
check("nothing was written", desk.fader_writes, [])
with fake_desk(LINKED) as desk:
    res = faders.action_set_fader(0, 4)
check("putting Mic 1 + 2 on a fader is refused: that is a link", res.get("ok"), False)
check("nothing was written", desk.fader_writes, [])


# ---------------------------------------------------------------------------------------------
# A PRESET CARRIES ITS MODULE SET. Without it, applying a preset to a strip whose modules are
# switched off writes all the values, reports the preset name, and sounds identical, because the
# chain is not engaged. So modules are preset DATA, and the master on/off
# (channelBypassProcessing) deliberately is NOT: that one is the operator's control.
# ---------------------------------------------------------------------------------------------
print("\nPRESETS CARRY THEIR MODULE SET")
factory = mic_presets._load_factory_presets()
check("all three factory presets are still there", sorted(factory), ["Broadcast", "Neutral", "Podcast Studio"])
for pname, props in factory.items():
    mods = [k for k in props if k in c.PROCESSING_MODULE_BOOLS]
    check(f"'{pname}' names every module", len(mods), len(c.PROCESSING_MODULE_BOOLS))
    check(f"'{pname}' does NOT carry the master on/off",
          "channelBypassProcessing" in props, False)
check("saving a preset records the modules too",
      all(m in mic_presets._PRESET_PROPS for m in c.PROCESSING_MODULE_BOOLS), True)
check("saving a preset still does NOT record the master on/off",
      "channelBypassProcessing" in mic_presets._PRESET_PROPS, False)
# A saved preset that holds only part of the chain leaves the rest of the target strip untouched,
# so a copy from one mic to another reports success and still sounds different.
check("saving a preset records every chain value except the pan position",
      sorted(p for p in c.CHAIN_FLOAT_PROPS if p not in mic_presets._PRESET_PROPS),
      ["channelPan", "channelPanL", "channelPanR"])


def saved_from(strip_floats):
    """What "save as" records from a strip whose chain holds `strip_floats` and every module on."""
    chain = {"floats": strip_floats, "bools": {m: True for m in c.PROCESSING_MODULE_BOOLS}
             | {c.CHAIN_ADVANCED_PROP: True, "channelBypassProcessing": False}, "marker": -1}
    with patched((rcp_read, {"read_model_stable": lambda: b""}),
                 (c, {"read_chains": lambda blob: [chain], "channel_strip_index": lambda ch: 0})):
        return mic_presets._read_channel_preset_props("Mic1")


full = {p: 0.25 for p in c.CHAIN_FLOAT_PROPS}
saved = saved_from(full)
check("a saved preset holds the EQ frequencies and Qs",
      all(p in saved for p in ("eqLowShelf", "eqMidBell", "eqHighBell", "eqLowQ", "eqMidQ", "eqHighQ")),
      True)
check("a saved preset holds the compressor ratio, attack and release",
      all(p in saved for p in ("compressorRatio", "compressorAttack", "compressorRelease")), True)
check("a saved preset does not hold the pan position",
      [p for p in ("channelPan", "channelPanL", "channelPanR") if p in saved], [])
check("a saved preset does not hold the master on/off", "channelBypassProcessing" in saved, False)


def built_order(props):
    """The property names, in the order apply_processing_preset would put them on the wire."""
    sent = []
    with patched((rcp_transfer, {"send_records_paced": lambda recs, delay=0: sent.extend(recs) or 0}),
                 (c, {"_require_processing": lambda: None})):
        c.apply_processing_preset(2, props)
    order = []
    for rec in sent:
        for name in list(props):
            if name.encode() in rec:
                order.append(name)
                break
    return order


check("a saved preset applies cleanly: every key is one apply_processing_preset accepts",
      len(built_order(saved)), len(saved))

order = built_order(factory["Podcast Studio"])
check("every property is written once", len(order), len(factory["Podcast Studio"]))
check("the preset marker is written LAST", order[-1], c.CHAIN_PRESET_MARKER_PROP)
last_module = max(i for i, n in enumerate(order) if n in c.PROCESSING_MODULE_BOOLS)
first_float = min(i for i, n in enumerate(order) if n in c.PRESET_FLOAT_PROPS)
check("modules are written BEFORE the parameters", last_module < first_float, True)
last_knob = max(i for i, n in enumerate(order) if n in c.VOXLAB_KNOB_PROPS)
first_derived = min(i for i, n in enumerate(order) if n in c.DERIVED_FLOAT_PROPS)
check("the VoxLab knobs are written BEFORE the values they derive", last_knob < first_derived, True)

print("\nAN OLDER SAVED PRESET (no module keys) STILL APPLIES")
legacy = {k: v for k, v in factory["Neutral"].items() if k not in c.PROCESSING_MODULE_BOOLS}
legacy_order = built_order(legacy)
check("it writes only what it carries", len(legacy_order), len(legacy))
check("no module is invented for it",
      [n for n in legacy_order if n in c.PROCESSING_MODULE_BOOLS], [])

print()
sys.exit(_testkit.finish())
