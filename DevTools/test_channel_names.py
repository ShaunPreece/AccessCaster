"""Unit tests for the user's own channel names (channel_names.py). NO DEVICE, no writes, and the
settings file is never touched: names go in through `apply_settings`, and a save is stubbed.

Run: python DevTools/test_channel_names.py
"""
from __future__ import annotations

import sys

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import change_words
import channel_actions
import channel_names
import devices
import faders
import profiles
from _testkit import check, check_in, check_true, patched

devices.force_device(devices.PRO2)
SERIAL = "TEST-SERIAL"
NAMES = {SERIAL: {"USB1": "Windows", "USB2": "Mac", "Mic3+Mic4": "Decks"}}
channel_names.apply_settings({channel_names.KEY: NAMES, channel_names.ONLY_KEY: False})

print("A DESK WITH NO NAMES IS RODE'S OWN MODEL")
check_true("no serial", channel_names.named(devices.PRO2, "") is devices.PRO2)
check_true("another desk's names do not reach it",
           channel_names.named(devices.PRO2, "OTHER") is devices.PRO2)

print("\nA RENAMED CHANNEL KEEPS RODE'S NAME BESIDE ITS OWN, EVERYWHERE IT IS LISTED")
v = channel_names.named(devices.PRO2, SERIAL)
check("the faders name it", v.fader.labels_for(False)[7], "Windows (USB 1)")
check("in Expanded too, where RODE call it USB 1 (System)", v.fader.labels_for(True)[7],
      "Windows (USB 1)")
check("a linked pair can be named", v.fader.all_labels[6], "Decks (Mic 3 + 4)")
check("the Channels page names it",
      next(c["label"] for c in v.ui_channels if c["name"] == "USB2"), "Mac (USB 2)")
check("and the pair's page", next(c["label"] for c in v.pair_channels if c["source_code"] == 6),
      "Decks (Mic 3 + 4)")
check("the routing rows name it",
      next(s["label"] for s in v.matrix.sources_for(False) if s["key"] == "USB1"),
      "Windows (USB 1)")
outputs = {o["key"]: o["label"] for o in v.matrix.outputs}
check("its output follows it", outputs["USB1"], "Windows output (USB 1)")
check("an output with no channel of that name is RODE's", outputs["Headphone1"], "Headphone 1")
check("an unnamed channel is RODE's", v.fader.labels_for(False)[0], "Mic 1")
check("keys are untouched, so nothing saved or written sees a name",
      [c["name"] for c in v.ui_channels], [c["name"] for c in devices.PRO2.ui_channels])
check_true("built once per set of names", channel_names.named(devices.PRO2, SERIAL) is v)

print("\nTHE ANNOUNCER SAYS BOTH NAMES UNLESS TOLD OTHERWISE")
check("both, by default", channel_names.spoken("Windows (USB 1)"), "Windows (USB 1)")
channel_names.apply_settings({channel_names.ONLY_KEY: True})
check("the custom name alone when chosen", channel_names.spoken("Windows (USB 1)"), "Windows")
check("an output too", channel_names.spoken("Windows output (USB 1)"), "Windows output")
check("a RODE name is never cut", channel_names.spoken("USB 2 (Secondary)"),
      "USB 2 (Secondary)")
with patched((devices, {"get_active_device": lambda: v})):
    check("the encoder says the short name", change_words.source_name(7), "Windows")
    check("the window keeps both", faders.channel_name(7), "Windows (USB 1)")
channel_names.apply_settings({channel_names.ONLY_KEY: False})

print("\nNAMING A CHANNEL")
saved = []
with patched((devices, {"active_serial": lambda: SERIAL}),
             (channel_names, {"set_name": lambda *a: saved.append(a)})):
    res = channel_actions.action_set_channel_name("Chat", "Mac")
    check("a name another channel has is refused", res["ok"], False)
    check_in("and says so", "already called Mac", res["message"])
    res = channel_actions.action_set_channel_name("Chat", "mic 1")
    check("RODE's name for another channel is refused, whatever the case", res["ok"], False)
    res = channel_actions.action_set_channel_name("Chat", "x" * (channel_names.MAX_LENGTH + 1))
    check("a name that is too long is refused", res["ok"], False)
    check("nothing refused was saved", saved, [])
    res = channel_actions.action_set_channel_name("Chat", "  Co-host   line ")
    check("a name is tidied and saved", saved, [(SERIAL, "Chat", "Co-host line")])
    check("the reply names it", res["message"], "Chat is now called Co-host line.")
    saved.clear()
    res = channel_actions.action_set_channel_name("USB1", "usb 1")
    check("RODE's own name clears it", saved, [(SERIAL, "USB1", "")])
    check("the reply says RODE's name is back", res["message"], "USB 1 has RODE's name again.")
with patched((devices, {"active_serial": lambda: ""})):
    res = channel_actions.action_set_channel_name("Chat", "Guest")
check("refused with no desk, since a name is kept per desk", res["ok"], False)
res = channel_actions.action_set_channel_name("NotAChannel", "Guest")
check("an unknown channel is refused", res["ok"], False)

print("\nA PROFILE PUTS ITS NAMES BACK, AND ONLY ITS NAMES")
put = []
prof = {profiles.NAMES_KEY: {"USB2": "Mac", "Mic4": "Guest", "Headset": "Not on a Pro II"}}
with patched((channel_names, {"set_all": lambda *a: put.append(a)})):
    check("restored as a whole set, leaving out a channel this desk has not got",
          (profiles.restore_names(prof, SERIAL), put),
          ("", [(SERIAL, {"USB2": "Mac", "Mic4": "Guest"})]))
    put.clear()
    check("a profile from before names leaves them alone", (profiles.restore_names({}, SERIAL), put),
          ("", []))
    check_in("with no serial it says so", "not restored", profiles.restore_names(prof, ""))
    check("and changes nothing", put, [])


def name_check(saved, now):
    return profiles.check({profiles.NAMES_KEY: saved}, b"", [],
                          fader_spec=devices.PRO2.fader, scope=profiles.SCOPE_SETUP,
                          names_now=now)


with patched((profiles.rcp_read, {"strip_values": lambda *a, **k: []}),
             (profiles.rcp_transfer, {"fader_levels": lambda *a, **k: []})):
    same = name_check({"USB2": "Mac"}, {"USB2": "Mac"})
    check("matching names pass", same["differ"], [])
    check_true("and are counted", same["checked"] >= 1)
    differ = name_check({"USB2": "Mac"}, {"USB2": "Mac", "USB1": "Windows"})
    check("a name the profile does not have is a difference", differ["differ"],
          ["USB 1's name reads Windows, the profile says RODE's own"])

channel_names.apply_settings({channel_names.KEY: {}})
sys.exit(_testkit.finish())
