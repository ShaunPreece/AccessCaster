"""Does a pad bank change leave the encoder bound to nothing, and what binds it again?

Each step injects one encoder turn (`encoderSignal`, +1, then -1 if that moved nothing) and looks
for ANY level that moved: the monitor, a virtual fader, a headphone pot or a channel gain. Something
moved means the encoder is bound; the opposite turn undoes it. Nothing moved either way means a dead
encoder.

    1. a turn as found
    2. after a bank change and back (what a pad restore does)
    3. if that left it dead: after `systemChannelSelected` 0 then -1 (select Mic 1, deselect),
       which no turn is made between, so no gain moves

`rebind` runs only the software double press (`systemChannelSelected` 0 then -1), then one turn:
whether it puts the encoder on the virtual faders and monitor, as a real double press does.

A TURN MOVES WHATEVER THE TOUCHSCREEN HAS SELECTED, which can be Mic 1's gain whatever
`systemChannelSelected` says. Run only with the owner's say-so, while Mic 1 is not in use.

However it ends, the probe puts back the bank and `systemChannelSelected`, and writes back the
monitor level, the virtual faders and the mic gains wherever a turn was not undone. A headphone
pot or a line channel's Level that a turn moved is printed for a person to put back: neither has a
confirmed write.
Writes: encoderSignal, selectedBank, systemChannelSelected, and on the way out the levels above.
Quit AccessCaster first (`python DevTools/app.py quit`).

Run: python DevTools/probe_encoder_bind.py [rebind]
"""
from __future__ import annotations

import sys
import time

import _bootstrap  # noqa: F401
import _desk
import channels
import desk_access
import model_tree
import rcp_read
import rcp_transfer as t
import soundpad

ENCODER = ("ENCODER", 0)
LEVELS = ("outputMonLevel", "faderLevel", "potLevel", "inputMicrophoneGain", "inputDigitalGain")
STATE = {"encoderColour": ("ENCODER", 0), "systemChannelSelected": ("SYSTEM", 0),
         "systemMixSelected": ("SYSTEM", 0), "selectedBank": ("GUI", 0)}
SETTLE_S = 0.8


def read():
    """(levels, state, blob): the levels by stream position, the state by name, and the dump."""
    blob = rcp_read.read_model_stable(fresh=True)
    return ({name: list(rcp_read.values(blob, name)) for name in LEVELS},
            {name: rcp_read.keyed_value(blob, key, name) for name, key in STATE.items()}, blob)


def mic_gains(blob) -> dict:
    """{mic channel: gain in dB} read at the address `channels.set_mic_gain` writes to."""
    try:
        return {ch: channels.mic_gain(blob, ch) for ch in [c["name"] for c in channels.active_ui_channels()
                                                      if c["kind"] == "mic"]}
    except RuntimeError:        # this desk's mic writes are not enabled
        return {}


def moved(before, after):
    return {name: [(i, a, b) for i, (a, b) in enumerate(zip(before[name], after[name])) if a != b]
            for name in LEVELS if before[name] != after[name]}


def turn(step: int) -> None:
    path = t.address_of(ENCODER, "encoderSignal")
    t.send_record(t._frame(t.build_address(path) + b"encoderSignal\x00"
                           + model_tree.encode_value([(step, "int"), (True, "bool")], "pair")))
    time.sleep(SETTLE_S)


def bound(label: str) -> bool:
    """One turn each way until a level moves, and that turn undone. Both ways, because a level at
    the top of its range takes a +1 turn and moves nothing, which is a bound encoder, not a dead one."""
    before, state, _blob = read()
    change = {}
    for step in (+1, -1):
        turn(step)
        change = moved(before, read()[0])
        if change:
            turn(-step)
            break
    print(f"{label}: {'BOUND' if change else 'DEAD'}  state={state}  moved={change}")
    return bool(change)


def put_back(start, start_state, start_blob) -> None:
    """Put the channel selection, the bank and every level with a confirmed write back as found."""
    _levels, state, _blob = read()
    if state["systemChannelSelected"] != start_state["systemChannelSelected"]:
        t.write_at(t.SYSTEM, "systemChannelSelected", "int", start_state["systemChannelSelected"])
        time.sleep(SETTLE_S)
    if state["selectedBank"] != start_state["selectedBank"]:
        soundpad.select_bank(start_state["selectedBank"])
        time.sleep(SETTLE_S)
    now, _state, blob = read()
    left = moved(start, now)
    was_gain, now_gain = mic_gains(start_blob), mic_gains(blob)
    gains = {ch: g for ch, g in was_gain.items() if g is not None and now_gain.get(ch) != g}
    if not left and not gains:
        print("every level is as it was at the start")
        return
    print(f"NOT BACK, writing the start values: {left} mic gains {gains}")
    # Restored from keyed reads, not the positional lists `moved` compares: a stray faderLevel
    # ahead of the FADER nodes would shift a positional list by one.
    was_mon = rcp_read.keyed_value(start_blob, t.OUTPUT, "outputMonLevel")
    if was_mon is not None and rcp_read.keyed_value(blob, t.OUTPUT, "outputMonLevel") != was_mon:
        t.set_monitor_level(was_mon)
    for i, (was, level) in enumerate(zip(t.fader_levels(start_blob), t.fader_levels(blob))):
        if was is not None and level != was:
            t.set_fader_level(i, was)
    for ch, db in gains.items():
        channels.set_mic_gain(ch, db)
    time.sleep(SETTLE_S)
    rest = moved(start, read()[0])
    print("now back" if not rest else f"STILL DIFFERENT, by hand: {rest}")


def double_press() -> None:
    """A channel button pressed twice, from software: select Mic 1, then nothing."""
    t.write_at(t.SYSTEM, "systemChannelSelected", "int", 0)
    time.sleep(SETTLE_S)
    t.write_at(t.SYSTEM, "systemChannelSelected", "int", -1)
    time.sleep(SETTLE_S)


def main() -> int:
    _desk.service()
    with desk_access.hid_lock:
        start, state, start_blob = read()
        bank = state["selectedBank"]
        print(f"start: {state}")
        try:
            if sys.argv[1:] == ["rebind"]:
                double_press()
                bound("after a software double press")
                return 0
            bound("1. as found")

            soundpad.select_bank(1 if bank == 0 else 0)
            time.sleep(SETTLE_S)
            soundpad.select_bank(bank)
            time.sleep(SETTLE_S)
            if not bound("2. after a bank change and back"):
                double_press()
                bound("3. after selecting and deselecting a channel")
        finally:
            put_back(start, state, start_blob)
            print(f"end: {read()[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
