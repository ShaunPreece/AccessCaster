"""END-TO-END: does a profile restore put back what its scope covers and leave the rest, and does
the check after a restore say what the desk really holds? `--scope setup` (the default) is "Restore
setup only"; `--scope everything` is the ordinary restore, without pads.

This drives the app's own actions (`profile_actions.snapshot_profile` and `restore_profile`) on the
attached desk, with one mic channel as the thing that is moved:

  1. the desk is saved as a profile;
  2. the mic's gain and one EQ value are changed and its fader is emptied (all three are setup),
     and the monitor speaker level is nudged (which is NOT setup);
  3. the profile is restored, in the scope asked for;
  4. the desk is read here, apart from the restore's own check: the fader layout, the gain and the
     EQ value are as saved, the monitor level is still the nudged one after a setup restore and
     back as saved after a whole one, the USB mode is as found, and the restore's reply says every
     setting it checked matches;
  5. with the gain moved again, `profiles.check` names that one setting and no other.

REVERSIBLE. The mic's gain, EQ value and fader and the monitor level are recorded first and put
back at the end however the run goes, and the profile it saved is deleted. Run it with the mic's
channel not in use: for about a minute it is off its fader with a gain 1 dB out.

Usage: python DevTools/test_restore_scope_live.py [--channel Mic2] [--scope setup|everything]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: F401
import _desk
import channels
import devices
import profile_actions
import profiles
import rcp_read
import rcp_transfer as t

NAME = "restore scope live test"
PROP = "eqLowGain"
SETTLE = 0.9


def read(mic: str) -> dict:
    """What this test moves and what it watches, off one fresh dump."""
    blob = rcp_read.read_model_stable(fresh=True)
    chans = channels.read_channels(blob, every_input=True)
    rec = next(c for c in chans if c["name"] == mic)
    return {"blob": blob, "chans": chans,
            "layout": list(rcp_read.strip_values(blob, "channelInputSource")),
            "gain": rec.get("level_db"), "eq": (rec.get("params") or {}).get(PROP),
            "monitor": rcp_read.keyed_value(blob, t.OUTPUT, "outputMonLevel"),
            "usb": rcp_read.keyed_value(blob, t.OUTPUT, "outputMultiMode")}


def wait(status, what: str) -> dict:
    last = _desk.wait_for_job(status, timeout=240,
                              on_status=lambda s: None)
    print(f"   {what}: {last.get('message')}")
    return last


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="Mic2")
    ap.add_argument("--scope", default=profiles.SCOPE_SETUP, choices=profiles.SCOPES)
    args = ap.parse_args()
    mic, scope = args.channel, args.scope
    whole = scope == profiles.SCOPE_EVERYTHING
    dev = devices.get_active_device()
    code = next(c["source_code"] for c in dev.ui_channels if c["name"] == mic)

    start = read(mic)
    if code not in start["layout"]:
        print(f"{mic} is not on a fader, so there is nothing to move. Nothing was written.")
        return 2
    strip = start["layout"].index(code)
    print(f"{dev.name}. {mic} as found: fader {strip + 1}, gain {start['gain']}, {PROP} "
          f"{start['eq']!r}; monitor level {start['monitor']!r}, USB mode {start['usb']}; "
          f"layout {start['layout']}")
    gain_off = start["gain"] + (1 if start["gain"] < 60 else -1)
    eq_off = round(start["eq"] + (0.05 if start["eq"] < 0.9 else -0.05), 4)
    monitor_off = round(start["monitor"] + (0.01 if start["monitor"] < 0.9 else -0.01), 4)

    fail = 0

    def check(label, ok, detail=""):
        nonlocal fail
        print(f"   {'ok  ' if ok else 'FAIL'} {label}" + (f": {detail}" if detail and not ok else ""))
        fail += 0 if ok else 1

    try:
        print("-- saving the desk as a profile --")
        reply = profile_actions.snapshot_profile(NAME)
        check("the save starts", reply.get("ok"), str(reply.get("message")))
        wait(profile_actions.profile_save_status, "saved")

        print("-- moving the setup, and one thing that is not setup --")
        channels.set_mic_gain(mic, gain_off)
        time.sleep(SETTLE)
        channels.set_channel_processing(mic, PROP, eq_off)
        time.sleep(SETTLE)
        t.set_fader_source(strip, -1)
        time.sleep(SETTLE)
        t.set_monitor_level(monitor_off)
        time.sleep(SETTLE)
        moved = read(mic)
        check("the fader is empty and the gain is off", moved["layout"][strip] == -1
              and moved["gain"] == gain_off, f"{moved['layout']}, gain {moved['gain']}")
        check("the monitor level is nudged", abs(moved["monitor"] - monitor_off) < 0.002,
              repr(moved["monitor"]))

        print(f"-- restoring {'everything' if whole else 'the setup only'} --")
        reply = profile_actions.restore_profile(NAME, scope=scope)
        check("the restore starts", reply.get("ok"), str(reply.get("message")))
        done = wait(profile_actions.profile_restore_status, "restored")
        said = str(done.get("message") or "")
        check("the reply says what was restored",
              ("Restored profile" if whole else "Restored the setup from") in said, said)
        check("and that everything it read back matches", "checked match the profile" in said, said)

        after = read(mic)
        check("the layout is as saved", after["layout"] == start["layout"],
              f"{after['layout']} against {start['layout']}")
        check("the gain is as saved", after["gain"] == start["gain"], str(after["gain"]))
        check(f"{PROP} is as saved", after["eq"] is not None
              and abs(after["eq"] - start["eq"]) <= profiles.CHECK_FLOAT_EPS, repr(after["eq"]))
        want_monitor = start["monitor"] if whole else monitor_off
        check("the monitor level is as saved" if whole else "the monitor level was left alone",
              abs(after["monitor"] - want_monitor) < 0.002,
              f"{after['monitor']!r}, saved {start['monitor']!r}, nudged to {monitor_off!r}")
        check("the USB mode is as found", after["usb"] == start["usb"], str(after["usb"]))
        check("the desk kept its USB product id", devices.get_active_device().product_id
              == dev.product_id)

        print("-- the check, with one setting off --")
        channels.set_mic_gain(mic, gain_off)
        time.sleep(SETTLE)
        off = read(mic)
        prof = profiles.load(NAME)["prof"]
        result = profiles.check(prof, off["blob"], off["chans"], fader_spec=dev.fader,
                                scope=scope)
        label = next(c["label"] for c in dev.ui_channels if c["name"] == mic)
        check("it names that one setting and no other", result["differ"]
              == [f"{label} gain reads {gain_off} decibels, the profile says {start['gain']} decibels"],
              str(result["differ"]))
        print(f"   {profiles.check_words(result)}")
    finally:
        print("-- putting everything back --")
        for what, write in (("fader", lambda: t.set_fader_source(strip, code)),
                            ("gain", lambda: channels.set_mic_gain(mic, start["gain"])),
                            (PROP, lambda: channels.set_channel_processing(mic, PROP, start["eq"])),
                            ("monitor level", lambda: t.set_monitor_level(start["monitor"]))):
            try:
                write()
                time.sleep(SETTLE)
            except Exception as exc:
                print(f"   COULD NOT put the {what} back: {exc}")
                fail += 1
        end = read(mic)
        check("the desk is as it was found", end["layout"] == start["layout"]
              and end["gain"] == start["gain"] and abs(end["eq"] - start["eq"]) <= 0.002
              and abs(end["monitor"] - start["monitor"]) < 0.002,
              f"layout {end['layout']}, gain {end['gain']}, {PROP} {end['eq']!r}, monitor "
              f"{end['monitor']!r}")
        gone = profile_actions.delete_profile(NAME, force=True)
        check("the test profile is deleted", gone.get("ok"), str(gone.get("message")))

    print("\nALL CHECKS PASSED" if not fail else f"\n{fail} CHECK(S) FAILED")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
