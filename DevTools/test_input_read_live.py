"""LIVE round-trip of the addressed input read, on whichever desk is attached.

It writes ONE mic's gain and asserts the OTHER mics did not move, which catches a read map that
attributes one mic's value to another. The offline half is DevTools/test_input_read.py; this one
proves the addresses are right on real hardware, which no synthetic dump can.

SAFE AND REVERSIBLE. Every mic's gain is read first; each but Mic 1's is written, read back and
restored, and the final read is asserted to match the original. Mic 1 is never written by tests, so it
is only watched for moving. Nothing else is touched: no phantom power, no mic
type (which moves the gain), no processing.

Run: python DevTools/test_input_read_live.py
"""
from __future__ import annotations

import sys
import time

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import channels as c
import devices
import rcp_read as rr
from _testkit import check

SETTLE_S = 0.6          # the desk needs a moment before the next dump shows the write


def gains(dev, mics):
    """{name: gain} read fresh, by address."""
    blob = rr.read_model_stable(fresh=True)
    return {m["name"]: c.input_value(blob, m, "inputMicrophoneGain", dev) for m in mics}


dev = devices.get_active_device()
mics = [e for e in dev.ui_channels if e.get("kind") == "mic"]
print(f"device: {dev.name}, {len(mics)} mic input(s): {', '.join(m['label'] for m in mics)}")
if "channel_read" not in dev.caps or not mics:
    sys.exit("this desk has no verified mic read map - nothing to test")

written = [m for m in mics if m["name"] != "Mic1"]
original = gains(dev, mics)
print(f"baseline gains: {original}")
if any(v is None for v in original.values()):
    sys.exit(f"a mic gain read as None, so the addresses are wrong before we even write: {original}")

# A test value each mic can hold that is NOT its current one, and differs BETWEEN mics so a
# mis-attribution cannot hide behind two mics happening to match.
TEST = [33, 41, 27, 46]

try:
    for n, mic in enumerate(written):
        want = TEST[n % len(TEST)]
        if want == original[mic["name"]]:
            want = want + 1
        print(f"\nwriting {mic['label']} = {want} dB")
        c.set_mic_gain(mic["name"], want)
        time.sleep(SETTLE_S)
        now = gains(dev, mics)
        check(f"{mic['label']} reads back its own new value", now[mic["name"]], want)
        for other in mics:
            if other["name"] == mic["name"]:
                continue
            check(f"  {other['label']} did NOT move",
                  now[other["name"]], original[other["name"]])
        c.set_mic_gain(mic["name"], original[mic["name"]])
        time.sleep(SETTLE_S)
finally:
    # Restore unconditionally, even if an assertion above blew up.
    for mic in written:
        c.set_mic_gain(mic["name"], original[mic["name"]])
    time.sleep(SETTLE_S)

print()
check("every mic is back at its baseline", gains(dev, mics), original)

print()
sys.exit(_testkit.finish())
