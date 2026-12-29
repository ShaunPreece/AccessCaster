"""Unit tests for a LINKED STEREO PAIR as a channel of its own. NO DEVICE, no HID, no writes.

A linked pair is its own source code, heard through its own INPUTSOURCE node and processed on the
strip of the fader it sits on (RODECASTER_PROTOCOL 6.5). So while one is linked the Channels page
lists the pair in place of its two mics, every mic write addresses the pair's node, a shortcut made
for one of its mics acts on the pair, and a first link gives the pair its lower mic's input values.

Run: python DevTools/test_stereo_pairs.py
"""
from __future__ import annotations

import sys

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import channels
import devices
import faders
import layout_fixture
import mute_solo
import rcp_transfer
from _testkit import check, hold_desk, patched

devices.force_device(devices.PRO2)
PRO2 = devices.PRO2
DEFAULT = list(PRO2.fader.default_vector)           # Mic 1 to 4 on faders 1 to 4
LINKED_34 = [0, 1, 6, -1, 10, 11, 7, 8, 9]          # Mic 3 + 4 on fader 3, fader 4 empty


def names(entries):
    return [e["name"] for e in entries]


print("EACH PAIR IS A STEREO MIC CHANNEL WITH ITS OWN SOURCE CODE")
pairs = {p["name"]: p for p in PRO2.pair_channels}
check("the Pro II has three", sorted(pairs), ["Mic1+Mic2", "Mic2+Mic3", "Mic3+Mic4"])
check("named as the desk names it", pairs["Mic3+Mic4"]["label"], "Mic 3 + 4")
check("a mic channel, stereo, on code 6, joining codes 2 and 3",
      {k: pairs["Mic3+Mic4"][k] for k in ("kind", "stereo", "source_code", "pair")},
      {"kind": "mic", "stereo": True, "source_code": 6, "pair": (2, 3)})
check("the Duo has one, Mic 1 + 2", names(devices.DUO.pair_channels), ["Mic1+Mic2"])
check("its input is INPUTSOURCE[6]", PRO2.input_key(pairs["Mic3+Mic4"]), ("INPUTSOURCE", 6))
check("and a push there names it", PRO2.channel_for_input_key(("INPUTSOURCE", 6))["name"],
      "Mic3+Mic4")

print("\nTHE CHANNELS PAGE LISTS A LINKED PAIR IN PLACE OF ITS TWO MICS")
plain = names(PRO2.ui_channels_for(False))
check("nothing linked: the list is unchanged", names(PRO2.shown_channels(False, DEFAULT)), plain)
shown = names(PRO2.shown_channels(False, LINKED_34))
check("Mic 3 + 4 linked: the pair stands where Mic 3 was, and Mic 4 is gone",
      shown, [n for n in plain if n != "Mic4"][:2] + ["Mic3+Mic4"] + plain[4:])
check("two pairs linked at once both show",
      names(PRO2.shown_channels(False, [4, -1, 6, -1, 10, 11, 7, 8, 9]))[:2],
      ["Mic1+Mic2", "Mic3+Mic4"])

print("\nREAD: THE PAIR HAS A WHOLE RECORD, AND A PROFILE KEEPS THE MICS INSIDE IT")
hold_desk(LINKED_34)
blob = channels.desk_model.snapshot()
recs = channels.read_channels(blob)
pair_rec = next(r for r in recs if r["name"] == "Mic3+Mic4")
check("the window gets the pair, not Mic 3 and Mic 4",
      [r["name"] for r in recs if r["name"].startswith("Mic3") or r["name"] == "Mic4"],
      ["Mic3+Mic4"])
check("on a fader, a stereo mic with a gain and effects",
      (pair_rec["on_fader"], pair_rec["stereo"], pair_rec["kind"], "level_db" in pair_rec,
       "effects" in pair_rec), (True, True, "mic", True, True))
every = [r["name"] for r in channels.read_channels(blob, every_input=True)]
check("every_input puts the two mics first, then the list as shown",
      every[:2] + [n for n in every[2:] if n in ("Mic3+Mic4",)], ["Mic3", "Mic4", "Mic3+Mic4"])

print("\nA NAME RESOLVES WHATEVER IS LINKED, AND A MIC'S NAME FINDS WHERE IT IS HEARD")
check("a pair is a mic channel even while unlinked", channels.is_mic_channel("Mic1+Mic2"), True)
check("a line channel is not", channels.is_mic_channel("USB1"), False)
check("Mic 3 is carried by the pair while linked", channels.live_channel("Mic3", LINKED_34),
      "Mic3+Mic4")
check("and so is Mic 4", channels.live_channel("Mic4", LINKED_34), "Mic3+Mic4")
check("Mic 1 is itself", channels.live_channel("Mic1", LINKED_34), "Mic1")
check("Mic 3 is itself once unlinked", channels.live_channel("Mic3", DEFAULT), "Mic3")
check("mic 3 by number is Mic3", channels.mic_name(3), "Mic3")

print("\nA FIRST LINK GIVES THE PAIR ITS LOWER MIC'S INPUT")
mic3, pair = rcp_transfer.input_key(2), rcp_transfer.input_key(6)


def input_blob(mic_values, pair_values):
    values = {(mic3, p): v for p, v in mic_values.items()}
    values.update({(pair, p): v for p, v in pair_values.items()})
    return layout_fixture.skeleton(layout_fixture.PRO2_177, values)


SM7B = {"inputMicrophoneType": 10, "inputMicrophoneGain": 55, "inputInstrumentGain": 0,
        "inputPower": 0, "inputPhaseFlip": False}
PODMIC = dict(SM7B, inputMicrophoneType=4, inputMicrophoneGain=50)


def seed(mic_values, pair_values):
    writes, chains_put = [], []
    chain = {"bools": {}, "floats": {"eqLowGain": 0.25}, "fx_bools": {}, "fx_floats": {},
             "marker": -1}
    with patched((channels._t, {"write_at": lambda key, prop, kind, v: writes.append((key, prop, v))}),
                 (channels, {"read_chains": lambda _blob: [chain] * 10,
                             "await_settled_chain": lambda strip: writes.append(("settled", strip)),
                             "write_chain": lambda strip, want, now: chains_put.append(strip)}),
                 (channels._r, {"read_model": lambda fresh=False: b""})):
        done = channels.seed_pair_input("Mic3+Mic4", "Mic3", input_blob(mic_values, pair_values))
    return done, writes, chains_put


done, writes, chains_put = seed(SM7B, PODMIC)
check("a different voicing: every value is written to the PAIR's node",
      {w[0] for w in writes if w[0] != "settled"}, {pair})
check("type first, then the wait for the voicing, then the rest",
      [w[1] for w in writes][:3], ["inputMicrophoneType", 2, "inputMicrophoneGain"])
check("with the mic's values", [(w[1], w[2]) for w in writes if w[0] == pair],
      [(p, SM7B[p]) for p in channels.SEEDED_INPUT_PROPS])
check("and the chain the voicing replaced is put back on the pair's strip", chains_put, [2])
done, writes, chains_put = seed(SM7B, dict(SM7B, inputMicrophoneGain=40))
check("the same voicing: only what differs is written", [w[1] for w in writes],
      ["inputMicrophoneGain"])
check("and the chain is left alone", chains_put, [])
check("nothing differs: nothing is written", seed(SM7B, SM7B)[1], [])

print("\nMUTING A PAIR BY ITS FADER REPORTS ON THE PAIR'S OWN MIX ROW")
asked = []
with patched((mute_solo, {"_strip_toggle_gate": lambda what: None,
                          "_mute_reach_message": lambda who, sources: asked.append(sources)}),
             (faders, {"read_fader_vector": lambda blob=None, spec=None: LINKED_34}),
             (rcp_transfer, {"write_at": lambda *args: None})):
    mute_solo.action_set_fader_mute(2, True)
    mute_solo.action_set_fader_mute(0, True)
check("the pair's row, not its two mics' rows, which reach nothing; a mic's own row otherwise",
      asked, [[6], [0]])

sys.exit(_testkit.finish())
