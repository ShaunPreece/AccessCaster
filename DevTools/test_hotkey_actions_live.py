"""Run each hotkey ACTION against the real desk and print the sentence it would speak.

The Win32 half is covered by DevTools/test_win_hotkeys.py (no desk needed). This is the other half: the
actions themselves, which compose the app's own writes and then have to describe what happened in
one spoken line. A wrong field name here does not crash anything - it comes out of the speakers as a
Python error - so it is worth reading the sentences once.

EXCLUSIVE: stop the running service first (this opens the same USB device). The announcer and
cough keys are each pressed twice, the second press made however the first part ends, so neither is
left changed, and the run fails when either did not come back. The recording test refuses while a take
is running, always stops the one it starts, and leaves that throwaway take to delete from the
Recording page.

Run:  python DevTools/test_hotkey_actions_live.py [--record]
"""

import sys
import time

import _bootstrap  # noqa: F401  - puts Project/ on sys.path
import _testkit
import commands
import desk_access
import recorder
import recording
import speech
from _testkit import check, check_true


def main():
    do_record = "--record" in sys.argv

    print("--- say what the desk is doing ---")
    print(repr(commands._say_state()))

    print("\n--- announcements on/off (twice, so it ends as it started) ---")
    was = speech.enabled.is_set()
    try:
        print(repr(commands._toggle_announcer()))
    finally:
        print(repr(commands._toggle_announcer()))
    check("announcer back where it started", speech.enabled.is_set(), was)

    print("\n--- the cough key (twice: mute what is open, then open exactly those) ---")
    before = _mic_mutes()
    print("before:", before)
    print(repr(commands._cough_key()))
    try:
        print("after press 1:", _mic_mutes())
    finally:
        # The second press opens exactly the mics the first one muted, which commands holds.
        if commands._muted_mics:
            print(repr(commands._cough_key()))
    after = _mic_mutes()
    print("after press 2:", after)
    check("every mic's mute is back", after, before)

    if do_record:
        print("\n--- start and stop a recording ---")
        recording.watcher()
        time.sleep(2.0)                       # let the watcher hear the current state
        # The key stops a take that is already running, so pressing it then would end the user's.
        if check_true("no take is already running", not _taking()):
            try:
                print(repr(commands.run("rec.toggle")))
                time.sleep(4.0)
                check_true("the first press started a take", _taking())
                print(repr(commands.run("rec.toggle")))
                check_true("the second press stopped it", not _taking())
            finally:
                # Commanded rather than toggled, so it stops a take left running and starts none.
                # The read brings the watcher up to date, which is what a stop is judged against.
                recording.read()
                print(repr(recording.action_record("stop")))
            print("delete the take from the Recording page: it is a throwaway.")
    else:
        print("\n(recording not tested; pass --record to include it)")
    return _testkit.finish()


def _taking() -> bool:
    """Whether the desk is recording or paused, from a fresh read."""
    now = recording.read()
    if not now.get("ok"):
        raise RuntimeError(now.get("message") or "the recorder could not be read")
    return now.get("state") in (recorder.RECORDING, recorder.PAUSED)


def _mic_mutes() -> dict:
    import channels
    import rcp_read
    with desk_access.hid_lock:
        blob = rcp_read.read_model_stable()
    mutes = [v for v, _k in rcp_read.find_all(blob, "channelOutputMute")]
    out = {}
    for c in channels.active_ui_channels():
        if c.get("kind") != "mic":
            continue
        strip = channels.strip_on_fader(c["name"])
        if strip is not None:
            out[c["name"]] = bool(mutes[strip]) if strip < len(mutes) else None
    return out


if __name__ == "__main__":
    raise SystemExit(main())
