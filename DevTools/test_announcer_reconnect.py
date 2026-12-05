"""Offline check: the announcer survives the desk re-enumerating under a new USB identity.

WHAT IT PINS. Writing `outputMultiMode`, `engineMode` or `systemMainMode` takes the desk off the
bus for about three seconds, and it comes back with a DIFFERENT product id and HID path, because
the product id encodes the audio configuration (0x0037 in mode 0, 0x0094 in mode 5, and so on).
A reader that remembers the interface it opened therefore retries a path that will never open
again, for as long as the app runs. Those three properties are ones the app itself writes, so the
failure lands on the user at the moment they change a USB setting - and an announcer that has
stopped speaking is indistinguishable from an app that has died.

So the desk listener (`desk_live`) must resolve the interface AGAIN on every reopen, and the
announcer following it must say when it comes back. A blip too short to have swallowed a press
stays quiet, since a reconnect announcement is only useful when there was a silence to explain.

Offline: the interface list, the handle and the speech are all stubbed, so no unit is needed and
no USB setting is touched.

    python DevTools/test_announcer_reconnect.py
"""
from __future__ import annotations

import contextlib
import sys
import threading
import time

import _bootstrap  # noqa: F401
import _testkit
import announcer
import desk_live
import devices
import rcp_hid
import rcp_transfer
import service
import speech
import usb_audio
from _testkit import check, patched

service.install_announcer_hooks()   # whose reconnect is under test


class FakeIface:
    """Just enough of rcp_hid.RodeInterface to be opened and logged."""

    def __init__(self, product_id, path):
        self.product_id = product_id
        self.path = path
        self.interface_number = 9
        self.serial_number = "GVTEST01"


class FakeDev:
    """A handle that reads nothing until it is told the desk has gone, then fails like hidapi."""

    def __init__(self, iface):
        self.iface = iface
        self.dead = False

    def read(self, _len, timeout_ms=0):
        if self.dead:
            raise OSError("read error")
        time.sleep(0.005)
        return []


STANDARD = FakeIface(0x0037, b"path-mode-0")
EXPANDED = FakeIface(0x0094, b"path-mode-5")


class Rig:
    """Runs the real listener and `announcer._loop` over a fake desk that can be re-enumerated
    under them."""

    def __init__(self, speak_after, greeting=announcer.GREETING_ON):
        self.greeting = greeting
        self.iface = STANDARD
        self.opened = []          # every interface the listener opened, in order
        self.said = []
        self.seeded = 0
        self.dev = None
        self.speak_after = speak_after
        self.seeded_mode = None   # outputMultiMode a re-seed would read; None = unreadable
        self.tidied = []          # every _tidy_after_standard call, by its `spoken` argument
        self.followed = []        # every _virtual_devices_follow call, as (mode, arrived)
        self.half = None          # the desk's name while its USB 2 half alone is on the bus

    # -- the stubs the loop calls --------------------------------------------
    def find(self, *a, **k):
        return self.iface

    def audio_only(self, *a, **k):
        return None if self.iface else self.half

    def open(self, iface, purpose):
        if iface is not self.iface:
            # A remembered path outlives the device it named.
            raise OSError("open failed")
        self.opened.append(iface)
        self.dev = FakeDev(iface)
        return self.dev

    def say(self, text):
        self.said.append(text)

    def seed(self, st):
        self.seeded += 1
        # What adopting a real read would leave in the desk model.
        _testkit.hold(rcp_transfer.OUTPUT, "outputMultiMode", self.seeded_mode, "int")

    def tidy(self, spoken):
        self.tidied.append(spoken)
        return ""

    def follow(self, raw_mode, arrived):
        self.followed.append((raw_mode, arrived))
        return ""

    def re_enumerate(self, to_iface, gap):
        """Take the desk off the bus, wait, and bring it back as a different USB device."""
        self.dev.dead = True
        self.iface = None                      # nothing on the bus at all
        time.sleep(gap)
        self.iface = to_iface

    def __enter__(self):
        _testkit.hold_desk(without=("outputMultiMode",))
        self._stack = contextlib.ExitStack()
        self._stack.enter_context(patched(
            (rcp_transfer, {"find_control_interface": self.find}),
            (rcp_hid, {"find_control_interface": self.find, "open_handle": self.open,
                       "audio_only_name": self.audio_only,
                       "close_handle": lambda dev, purpose="": None}),
            (desk_live, {"RETRY_S": 0.02}),     # the real 0.3 s only paces the retries
            # BOTH FOLLOW-UPS OF A RECONNECT ARE STUBBED: the real ones read the desk and move
            # Windows' default audio device, which is the user's screen reader.
            (speech, {"say": self.say}),
            (usb_audio, {"_tidy_after_standard": self.tidy,
                         "_virtual_devices_follow": self.follow}),
            (announcer, {"seed": self.seed,
                         "_RECONNECT_SPEAK_AFTER_S": self.speak_after})))
        speech.enabled.set()
        self.thread = threading.Thread(target=announcer._loop, args=(None, self.greeting),
                                       daemon=True)
        self.thread.start()
        time.sleep(0.15)                       # let it open and greet
        return self

    def __exit__(self, *exc):
        speech.enabled.clear()
        self.thread.join(timeout=3.0)
        desk_live.stop()
        self._stack.close()


print("\nTHE DESK RETURNS AS A DIFFERENT USB DEVICE")
with Rig(speak_after=0.05) as rig:
    check("it opens the desk that is actually there", rig.opened, [STANDARD])
    check("and greets once", rig.said, ["Announcements on."])
    rig.re_enumerate(EXPANDED, gap=0.3)
    time.sleep(0.5)
    check("it reopens on the NEW interface, not the remembered one",
          rig.opened[-1], EXPANDED)
    check("exactly two opens: it does not thrash", len(rig.opened), 2)
    check("it says it is back, because silence cannot be interpreted",
          rig.said[-1], f"{devices.get_active_device().name} reconnected.")
    check("it does not greet a second time, which would read as a restart",
          rig.said.count("Announcements on."), 1)
    check("and it re-seeds, since mutes and levels can move while it is deaf",
          rig.seeded, 2)

print("\nTHE APP'S OWN START-UP NAMES THE APP")
with Rig(speak_after=0.05, greeting=announcer.GREETING_STARTED) as rig:
    check("it greets with the app's name", rig.said, ["AccessCaster started."])

print("\nSTARTED BEFORE THE DESK IS SWITCHED ON")
rig = Rig(speak_after=0.05)
rig.iface = None                          # nothing on the bus when the announcer starts
with rig:
    check("it greets at once and says the desk is not there yet", rig.said,
          ["Announcements on. The desk is not connected yet."])
    check("and stays on, waiting for it",
          (rig.thread.is_alive(), speech.enabled.is_set()), (True, True))
    check("nothing is seeded from a desk that is not there", rig.seeded, 0)
    rig.iface = STANDARD
    time.sleep(0.4)
    check("the desk arriving is said", rig.said[-1],
          f"{devices.get_active_device().name} connected.")
    check("and seeds the desk model", rig.seeded, 1)
    check("without a second greeting", len(rig.said), 2)

print("\nSTARTED WITH ONLY THE DESK'S USB 2 HALF CONNECTED")
rig = Rig(speak_after=0.05)
rig.iface, rig.half = None, "RODECaster Pro II"
with rig:
    check("it says the desk is there for audio only, not that it is missing", rig.said,
          ["Announcements on. The RODECaster Pro II is connected for audio only."])

print("\nA BLIP TOO SHORT TO HAVE LOST ANYTHING STAYS QUIET")
with Rig(speak_after=5.0) as rig:
    rig.re_enumerate(EXPANDED, gap=0.05)
    time.sleep(0.4)
    check("it still reconnects", rig.opened[-1], EXPANDED)
    check("but says nothing about it", rig.said, ["Announcements on."])
    check("and does not pay for a re-seed", rig.seeded, 1)

print("\nA DESK THAT NEVER COMES BACK DOES NOT SPIN")
with Rig(speak_after=0.05) as rig:
    rig.dev.dead = True
    rig.iface = None
    time.sleep(0.4)
    check("no handle is opened while nothing is on the bus", len(rig.opened), 1)
    check("and it is still running, ready for a replug",
          (rig.thread.is_alive(), desk_live._thread.is_alive()), (True, True))

print("\nA USB MODE THAT MOVED WHILE WE WERE DEAF IS SAID, NOT SWALLOWED")
# The desk can drop out of Expanded on its own, and the change is otherwise invisible: the push
# announcing it is sent while the desk is off the bus, so only a comparison across the reconnect
# can see it. 5 is post-fader multitrack plus Expanded, 2 is the same output mode without it.
# Leaving Expanded says only that: the faders it empties are said by _tidy_after_standard, which
# the reconnect starts on its own thread because it writes.
check("leaving Expanded says so", announcer.usb_mode_change(5, 2),
      "The desk has left Expanded USB input.")
check("entering it says so", announcer.usb_mode_change(2, 5), "USB input is now Expanded.")
check("an output-mode change names the new mode",
      announcer.usb_mode_change(0, 2),
      "USB output to this computer is now every channel, post-fader.")
check("an unchanged mode says nothing, so a plain reconnect is not narrated",
      announcer.usb_mode_change(5, 5), "")
check("and an unreadable mode never speaks a guess", announcer.usb_mode_change(None, 2), "")

rig = Rig(speak_after=0.05)
rig.seeded_mode = 5                       # the desk was in Expanded when the announcer started
with rig:
    rig.seeded_mode = 2                   # ...and comes back out of it unprompted
    rig.re_enumerate(EXPANDED, gap=0.3)
    time.sleep(0.5)
    check("the reconnect reports the change instead of just saying it is back",
          rig.said[-1], "The desk has left Expanded USB input.")
    check("and starts the spoken fader tidy", rig.tidied, [True])
    check("and the virtual-devices follow-up, as an arrival", rig.followed, [(2, True)])

print("\nA MODE THE APP'S OWN SWITCH WROTE IS NOT SAID AGAIN")
# The page's reply has said it, and it would land on top of Windows and RODE's driver.
rig = Rig(speak_after=0.05)
rig.seeded_mode = 5
with rig:
    rig.seeded_mode = 2
    usb_audio._usb_mode_written = (2, time.monotonic())
    said_before = len(rig.said)
    rig.re_enumerate(EXPANDED, gap=0.3)
    time.sleep(0.5)
    check("the reconnect stays quiet", rig.said[said_before:], [])
    check("but still tidies and follows up", (rig.tidied, rig.followed), ([True], [(2, True)]))
    check("and the mark is used up, so a later touchscreen change is said",
          usb_audio._usb_mode_written_by_app(2), False)
usb_audio._usb_mode_written = (2, time.monotonic() - 60)
check("a write too old to be this reconnect is not ours",
      usb_audio._usb_mode_written_by_app(2), False)

print("\nTHE SHIPPED CONSTANTS ARE SANE")
check("a reconnect is only spoken after a real gap",
      announcer._RECONNECT_SPEAK_AFTER_S > 0, True)
check("retries back off, or an absent desk is re-enumerated forever at full speed",
      desk_live.RETRY_SLOW_S > desk_live.RETRY_S, True)

sys.exit(_testkit.finish())
