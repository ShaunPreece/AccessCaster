"""Offline test of the off-fader CHAIN STORE and `faders.follow_chains`. NO DEVICE, no HID writes.

WHY THIS EXISTS. Processing and effects live on a fader STRIP, never on a channel, so a channel with
no fader has no processing anywhere on the desk. Following only the channels present in BOTH
layouts leaves two silent ways to lose a voicing:

  * a channel LEAVES the layout, and the next occupant of its strip writes over the chain;
  * a channel RETURNS to the layout, and inherits whatever the previous occupant left there: Mic 2
    brought back onto the strip USB 1 has just vacated comes back with USB 1's processing (gate
    off, EQ flat, bypass on).

Stereo link makes it the ordinary path rather than an edge case, because linking a pair evicts the
upper mic and only the unlink hands it back.

WHAT IT PINS:
  * park/take is a POP, so a chain cannot be applied twice and later overwrite a real edit;
  * the store is keyed by DESK, so two units do not hand each other voicings;
  * parking happens BEFORE any chain write, because the pre-write snapshot is the only copy;
  * a returning channel with nothing parked is REPORTED, not silently left on a stranger's voicing;
  * a return that fails to land is parked AGAIN rather than dropped.

Run: python DevTools/test_fader_chains.py
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile

import _bootstrap  # noqa: F401  (puts Project/ on the path; import FIRST)
import _testkit
import channels
import device_page
import devices
import faders
import rcp_read
import rcp_transfer
from _testkit import check, check_in, patched


def chain(tag):
    """A chain dict distinguishable by tag, shaped like channels.read_chains returns."""
    return {"bools": {"noiseGateOn": bool(tag % 2)}, "floats": {"channelDepth": tag / 10.0},
            "fx_bools": {}, "fx_floats": {}, "marker": tag}


# --- the store, on its own -----------------------------------------------------------------
# Redirected to a scratch file so a test run never touches the user's real parked chains.
_scratch = os.path.join(tempfile.mkdtemp(prefix="ac_chaintest_"), "off_fader_chains.json")
atexit.register(shutil.rmtree, os.path.dirname(_scratch), True)
channels._paths.data_path = lambda *parts: _scratch

print("the off-fader chain store")
check("nothing parked reads back as None", channels.take_chain("DESK-A", 1), None)
channels.park_chain("DESK-A", 1, chain(7))
check("a parked chain comes back intact", channels.take_chain("DESK-A", 1), chain(7))
check("and taking it POPS it, so it cannot be applied twice",
      channels.take_chain("DESK-A", 1), None)
channels.park_chain("DESK-A", 2, chain(3))
check("another desk does not see it", channels.take_chain("DESK-B", 2), None)
check("the owning desk still does", channels.take_chain("DESK-A", 2), chain(3))
channels.park_chain("DESK-A", 3, {})
check("an empty chain is not parked (nothing to give back)",
      channels.take_chain("DESK-A", 3), None)
check("the store survives being re-read from disk", (channels.park_chain("DESK-A", 4, chain(9)) or
      channels._parked_load(channels._ORPHAN_FILE).get("DESK-A", {}).get("4")), chain(9))
channels.take_chain("DESK-A", 4)


# --- follow_chains, with the device mocked out --------------------------------------------
WRITES = []          # (strip, chain) for every write_chain call, in order
STATE = {}           # strip -> chain, as the desk would end up


class FakeSpec:
    count = 9


def fake_write_chain(strip_idx, desired, current=None, delay=0.02):
    WRITES.append((strip_idx, desired))
    STATE[strip_idx] = desired
    return {"written": len(desired.get("floats", {})) + len(desired.get("bools", {})),
            "props": []}


def desk(before, write_chain=fake_write_chain):
    """`patched` targets pointing the chain and fader calls at the fakes, with the desk seeded
    from a pre-write snapshot."""
    WRITES.clear()
    STATE.clear()
    STATE.update(enumerate(before))
    return ((channels, {"write_chain": write_chain,
                        "read_chains": lambda blob=None, strips=None: [STATE.get(i)
                                                                       for i in range(len(before))],
                        "chain_diff": lambda desired, current: (
                            [] if desired == current else ["differs"])}),
            (rcp_read, {"read_model": lambda *a, **k: b""}),
            (faders, {"active_faders": lambda: FakeSpec(),
                      "channel_name": lambda code, spec=None: f"Ch{code}"}),
            (device_page, {"hardware_id": lambda: "DESK-TEST"}))


print()
print("follow_chains: a channel that MOVES strip")
before = [chain(0), chain(1), chain(2)]
with patched(*desk(before)):
    note = faders.follow_chains([0, 1, 2], [1, 0, 2], before)
check("both chains travel with their channels", sorted(WRITES)[:2],
      sorted([(0, chain(1)), (1, chain(0))])[:2])
check_in("and the note says what followed", "followed", note)

print()
print("follow_chains: a channel that LEAVES the layout")
before = [chain(0), chain(1), chain(2)]
with patched(*desk(before)):
    note = faders.follow_chains([0, 1, 2], [0, 7, 2], before)
check("the departing channel's chain is parked", channels._parked_load(channels._ORPHAN_FILE)
      .get("DESK-TEST", {}).get("1"), chain(1))
check_in("and the user is told it is kept, not lost", "comes back", note)
check_in("the note is about PROCESSING, not the layout (reported separately)",
         "the processing for", note)

print()
print("follow_chains: a channel that RETURNS from off-fader")
before = [chain(0), chain(5), chain(2)]         # strip 1 holds a STRANGER's voicing
with patched(*desk(before)):
    note = faders.follow_chains([0, 7, 2], [0, 1, 2], before)
check("its own parked chain is written back onto the strip it landed on",
      STATE[1], chain(1))
check("and it is NOT left on the previous occupant's voicing", STATE[1] == chain(5), False)
check("the parked copy is consumed", channels.take_chain("DESK-TEST", 1), None)
check_in("the note says the channel got its processing back", "got its own processing back", note)

print()
print("follow_chains: a channel returns with NOTHING parked")
before = [chain(0), chain(5), chain(2)]
with patched(*desk(before)):
    note = faders.follow_chains([0, 7, 2], [0, 4, 2], before)
check("nothing is written for it (we have no chain to write)",
      [w for w in WRITES if w[0] == 1], [])
check_in("but the user is TOLD it is on whatever was there", "no stored processing", note)
with patched(*desk(before)):
    note = faders.follow_chains([0, 7, 2], [0, 4, 2], before, inherits=(4,))
check("unless the caller writes its processing next, as a profile restore does",
      "no stored processing" in note, False)

print()
print("follow_chains: a return that does not land is parked again")
before = [chain(0), chain(5), chain(2)]
channels.park_chain("DESK-TEST", 1, chain(1))


def silent_write(strip_idx, desired, current=None, delay=0.02):
    """A chain write the desk takes and does nothing with."""
    WRITES.append((strip_idx, desired))
    return {"written": 0, "props": []}


with patched(*desk(before, write_chain=silent_write)):
    note = faders.follow_chains([0, 7, 2], [0, 1, 2], before)
check_in("the failure is reported, not swallowed", "warning", note)
check("and the chain is parked again rather than dropped",
      channels.take_chain("DESK-TEST", 1), chain(1))

print()
print("the stereo link store")
check("nothing parked reads back as None", channels.take_link("DESK-LINK", 6), None)
channels.park_link("DESK-LINK", 6, True, False, True, 3)
check("a link's record comes back intact", channels.take_link("DESK-LINK", 6),
      {"lower": True, "upper": False, "pair": True, "upper_fader": 3})
check("and taking it POPS it", channels.take_link("DESK-LINK", 6), None)

print()
print("_unlink_mutes: what each mic gets back")
MIC3, MIC4 = 2, 3
kept = {"lower": True, "upper": False, "pair": True}
check("a muted Mic 3 linked with an open Mic 4 unlinks the same way",
      faders._unlink_mutes(kept, True, MIC3, MIC4), {MIC3: True, MIC4: False})
check("a pair opened while linked opens both",
      faders._unlink_mutes(kept, False, MIC3, MIC4), {MIC3: False, MIC4: False})
check("a pair muted while linked mutes both",
      faders._unlink_mutes({"lower": False, "upper": False, "pair": False}, True, MIC3, MIC4),
      {MIC3: True, MIC4: True})
check("a link made outside the app hands the pair's mute to both",
      faders._unlink_mutes(None, True, MIC3, MIC4), {MIC3: True, MIC4: True})

print()
print("action_set_stereo_link: a desk that does not take the link (T3-250)")
# The desk ignores every source write, so the read-back layout never carries the pair code.
with _testkit.as_device(devices.PRO2), patched(
        (faders, {"_stereo_link_gate": lambda: None, "chain_follow_on": lambda: False,
                  "read_fader_vector": lambda blob=None, spec=None:
                      list(devices.PRO2.fader.default_vector)}),
        (rcp_read, {"read_model": lambda *a, **k: b"",
                    "strip_values": lambda blob, name: [False] * 9}),
        (rcp_transfer, {"set_fader_source": lambda i, code: None})):
    res = faders.action_set_stereo_link(4, True)
check("the reply is a refusal, not an exception", res["ok"], False)
check_in("and it says the desk did not take the link", "did not take the link", res["message"])
check_in("and where Mic 1 is now", "Mic 1 is on", res["message"])

print()
print("action_set_stereo_link: linking two pairs and unlinking them is a round trip (T3-258)")
LAYOUT = list(devices.PRO2.fader.default_vector)


def set_source(i, code):
    LAYOUT[i] = code


with _testkit.as_device(devices.PRO2), patched(
        (faders, {"_stereo_link_gate": lambda: None, "chain_follow_on": lambda: False,
                  "read_fader_vector": lambda blob=None, spec=None: list(LAYOUT)}),
        (device_page, {"hardware_id": lambda: "DESK-ROUNDTRIP"}),
        (rcp_read, {"read_model": lambda *a, **k: b"",
                    "strip_values": lambda blob, name: [False] * 9}),
        (rcp_transfer, {"set_fader_source": set_source})):
    replies = [faders.action_set_stereo_link(code, on)
               for code, on in ((4, True), (6, True), (6, False), (4, False))]
check("every step succeeds", [r["ok"] for r in replies], [True] * 4)
check("Mic 4 goes back to the fader it left, not the first empty one",
      replies[2]["faders"][3], 3)
check("and the faders end as they started", LAYOUT, list(devices.PRO2.fader.default_vector))

print()
print("action_set_stereo_link: an unlink that fails keeps the link's record")
FAIL_ONCE = [True]


def set_source_failing_once(i, code):
    if FAIL_ONCE.pop() if FAIL_ONCE else False:
        raise OSError("the desk did not answer")
    LAYOUT[i] = code


with _testkit.as_device(devices.PRO2), patched(
        (faders, {"_stereo_link_gate": lambda: None, "chain_follow_on": lambda: False,
                  "read_fader_vector": lambda blob=None, spec=None: list(LAYOUT)}),
        (device_page, {"hardware_id": lambda: "DESK-UNLINK"}),
        (rcp_read, {"read_model": lambda *a, **k: b"",
                    "strip_values": lambda blob, name: [False] * 9}),
        (rcp_transfer, {"set_fader_source": set_source})):
    faders.action_set_stereo_link(6, True)
    with patched((rcp_transfer, {"set_fader_source": set_source_failing_once})):
        failed = faders.action_set_stereo_link(6, False)
        record = channels.peek_link(faders._layout_store_key(), 6)
        retried = faders.action_set_stereo_link(6, False)
    left = channels.peek_link(faders._layout_store_key(), 6)
check("the failed unlink says so", failed["ok"], False)
check("and keeps the record for the retry", (record or {}).get("upper_fader"), 3)
check("the retry succeeds", retried["ok"], True)
check("and puts Mic 4 back on the fader it left", retried["faders"][3], 3)
check("then the record is taken", left, None)

print()
raise SystemExit(_testkit.finish())
