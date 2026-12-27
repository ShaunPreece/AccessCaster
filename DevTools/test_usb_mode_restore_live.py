"""END-TO-END: does a whole profile restore carry the desk between Standard and Expanded USB input,
with the fader layout each mode allows?

This drives the app's own actions (`profile_actions.snapshot_profile` and `restore_profile`, and
`usb_audio.action_set_usb_expanded` to set each mode up) on the attached desk:

  1. the desk is saved as it was found, as the safety net;
  2. in Standard, Mic 1 + 2 are linked onto Mic 1's fader and Mic 2's fader is left empty, and that
     is saved as the Standard profile;
  3. in Expanded, Mic 3 + 4 are linked onto Mic 3's fader, Mic 4's fader is left empty and Game
     goes on the last fader that carries no mic, and that is saved as the Expanded profile;
  4. the Standard profile is restored over the Expanded desk, then the Expanded profile over the
     Standard desk; after each the USB mode and the whole layout are read back here, and the
     restore's reply must say every setting it checked matches.

REVERSIBLE. When the as-found save fails, the run stops with nothing written. Otherwise, however
the run goes, the as-found profile is restored at the end and the desk is read back against it; the
three test profiles are deleted only when that read-back matches, so a failed
put-back leaves the as-found profile to restore by hand. Every USB mode change re-enumerates the
desk, so its audio devices drop for a couple of seconds each time (six or seven times in all).

Needs AccessCaster quit: it holds the desk.

Usage: python DevTools/test_usb_mode_restore_live.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: F401
import _desk
import desk_access
import devices
import faders
import profile_actions
import rcp_read
import rcp_transfer as t
import recorder
import usb_audio

START, STANDARD, EXPANDED = ("usb mode test start", "usb mode test standard",
                             "usb mode test expanded")
MICS = (0, 1, 2, 3)
PAIR_12, PAIR_34 = 4, 6
GAME = 12
SETTLE = 0.9
# A mode change takes the desk off the bus for a couple of seconds; reads fail until it is back.
BACK_TIMEOUT = 45


def read() -> dict:
    """The layout (the written slots only) and the raw `outputMultiMode`, from a fresh dump,
    retried while the desk is re-enumerating."""
    spec = faders.active_faders()
    end = time.monotonic() + BACK_TIMEOUT
    while True:
        try:
            with desk_access.hid_lock:
                blob = rcp_read.read_model_stable(fresh=True)
            usb = recorder.read_usb_multitrack(blob)
            if usb is None:
                raise RuntimeError("no outputMultiMode in the dump")
            return {"layout": list(faders.read_fader_vector(blob, spec))[:spec.vector_length],
                    "usb": usb}
        except Exception as exc:
            if time.monotonic() >= end:
                raise RuntimeError(f"the desk could not be read: {exc}") from exc
            time.sleep(1.5)


def set_layout(target, expanded: bool) -> list:
    """Write a whole layout with the app's layout writer, chains following. Returns what it
    refused."""
    def write(i, code):
        t.set_fader_source(i, code)
        time.sleep(SETTLE)
    with desk_access.hid_lock:
        return faders.restore_layout(target, faders.active_faders(), expanded, write)["refused"]


def wait(status, what: str) -> dict:
    last = _desk.wait_for_job(status, timeout=300)
    print(f"   {what}: {last.get('message')}")
    return last


def main() -> int:
    _desk.service()
    dev = devices.get_active_device()
    spec = faders.active_faders()
    start = read()
    _, expanded0 =recorder.split_usb_multitrack(start["usb"])
    print(f"{dev.name}. As found: USB mode {start['usb']} "
          f"({'Expanded' if expanded0 else 'Standard'}), layout {start['layout']}")

    plain = spec.code_set | {-1}
    if any(c not in plain for c in start["layout"]):
        print("The layout carries a linked pair or an Expanded source. Unlink and clear them first. "
              "Nothing was written.")
        return 2
    seat = {c: start["layout"].index(c) for c in MICS if c in start["layout"]}
    if len(seat) < len(MICS):
        print("Mics 1 to 4 must each be on a fader. Nothing was written.")
        return 2
    game_seat = max(i for i in range(spec.count) if i not in seat.values())

    standard = list(start["layout"])
    standard[seat[0]], standard[seat[1]] = PAIR_12, -1
    expanded = list(start["layout"])
    expanded[seat[2]], expanded[seat[3]], expanded[game_seat] = PAIR_34, -1, GAME
    print(f"Standard layout to save: {standard}")
    print(f"Expanded layout to save: {expanded}")

    fail = 0

    def check(label, ok, detail=""):
        nonlocal fail
        print(f"   {'ok  ' if ok else 'FAIL'} {label}" + (f": {detail}" if detail and not ok else ""))
        fail += 0 if ok else 1
        return ok

    def save(name) -> bool:
        """Save the desk as profile `name`. Returns whether the save started and ended ok."""
        profile_actions.delete_profile(name, force=True)
        reply = profile_actions.snapshot_profile(name)
        if not check(f"the save of '{name}' starts", reply.get("ok"), str(reply.get("message"))):
            return False
        last = wait(profile_actions.profile_save_status, "saved")
        return check(f"the save of '{name}' ends ok", last.get("ok") is True,
                     str(last.get("message")))

    def restore(name, want_usb, want_layout) -> bool:
        reply = profile_actions.restore_profile(name)
        check(f"the restore of '{name}' starts", reply.get("ok"), str(reply.get("message")))
        said = str(wait(profile_actions.profile_restore_status, "restored").get("message") or "")
        check("the reply says everything it read back matches", "checked match the profile" in said,
              said)
        after = read()
        usb_ok = check("the USB mode is the profile's", after["usb"] == want_usb,
                       f"{after['usb']}, the profile says {want_usb}")
        layout_ok = check("the layout is the profile's", after["layout"] == want_layout,
                          f"{after['layout']}, the profile says {want_layout}")
        return usb_ok and layout_ok

    def switch(on: bool):
        reply = usb_audio.action_set_usb_expanded(on)
        print(f"   {reply.get('message')}")
        check(f"Expanded turns {'on' if on else 'off'}", reply.get("ok"))
        time.sleep(3)

    # The as-found profile is the only way back, so nothing is written until it is saved.
    print("-- saving the desk as found --")
    if not save(START):
        print(f"   '{START}' was not saved. Nothing was written.")
        return 2

    put_back = False
    try:
        print("-- setting up Standard: Mic 1 + 2 linked, an empty fader --")
        if expanded0:
            switch(False)
        refused = set_layout(standard, False)
        check("nothing refused", not refused, str(refused))
        now = read()
        check("the desk is in Standard with that layout",
              not recorder.split_usb_multitrack(now["usb"])[1] and now["layout"] == standard,
              f"USB {now['usb']}, layout {now['layout']}")
        std_usb = now["usb"]
        save(STANDARD)

        print("-- setting up Expanded: Mic 3 + 4 linked, an empty fader, Game on a fader --")
        switch(True)
        refused = set_layout(expanded, True)
        check("nothing refused", not refused, str(refused))
        now = read()
        check("the desk is in Expanded with that layout",
              recorder.split_usb_multitrack(now["usb"])[1] and now["layout"] == expanded,
              f"USB {now['usb']}, layout {now['layout']}")
        exp_usb = now["usb"]
        save(EXPANDED)

        print("-- restoring the Standard profile over the Expanded desk --")
        restore(STANDARD, std_usb, standard)

        print("-- restoring the Expanded profile over the Standard desk --")
        restore(EXPANDED, exp_usb, expanded)
    finally:
        print("-- putting the desk back as found --")
        try:
            put_back = restore(START, start["usb"], start["layout"])
        except Exception as exc:
            print(f"   COULD NOT restore '{START}': {exc}")
            fail += 1
        if put_back:
            for name in (START, STANDARD, EXPANDED):
                gone = profile_actions.delete_profile(name, force=True)
                check(f"'{name}' is deleted", gone.get("ok"), str(gone.get("message")))
        else:
            print(f"   The desk does not match '{START}'. Kept every test profile; restore "
                  f"'{START}' from the Profiles page.")

    print("\nALL CHECKS PASSED" if not fail else f"\n{fail} CHECK(S) FAILED")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
