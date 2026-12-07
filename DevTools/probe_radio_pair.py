"""Does writing `radioPair` put the desk into pairing for a RODE wireless transmitter?

The desk publishes RADIO (radioPair int -1, radioPaired int 0, radioUnpair str), two RADIOTX slots
under it (txConnected, txDeviceSN, txBatteryLevel ...) and RADIORX (rxRadioId). Pairing is a
touchscreen flow ("Pair New Device"), and nothing here has ever seen a transmitter, so what
`radioPair` takes is unknown. This probe finds out, one value per run.

    look            read the radio state, then listen for the radio's pushes. Writes nothing.
    pair <value>    write radioPair = <value>, beep once, and listen while the owner short-presses
                    the transmitter's power button; beep twice at the end. Then read the desk
                    again and print what changed.
    unpair <sn>     write radioUnpair = <sn> (a serial read off txDeviceSN) and print what changed.

`pair` puts radioPair back to what it read first when the desk ends the window holding the written
value and no transmitter is paired or connected. A pairing that worked is left as it is.

Writes: radioPair or radioUnpair, on RADIO. Nothing else. Quit AccessCaster first.

Run: python DevTools/probe_radio_pair.py look [seconds]
     python DevTools/probe_radio_pair.py pair <value> [seconds]
     python DevTools/probe_radio_pair.py unpair <serial>
"""
from __future__ import annotations

import re
import sys
import time
import winsound

import _bootstrap  # noqa: F401
import _desk
import model_tree
import rcp_read
import rcp_transfer as t

RADIO = ("RADIO", 0)
WATCH = re.compile(r"^(radio|tx[A-Z]|rx[A-Z]|inputWireless|inputMicrophoneType$|inputType$|"
                   r"channelWireless)")
BLOCKS = ("RADIO", "RADIOTX", "RADIORX")
INPUT_PROPS = ("inputWirelessSN", "inputMicrophoneType", "inputType")


def state() -> dict:
    """{(block, path, property): value} for the radio blocks and each input's wireless values."""
    root, _used, _tail = model_tree.parse(rcp_read.read_model_stable(fresh=True))
    out = {}
    for node in model_tree.walk(root):
        if node.name in BLOCKS:
            for prop, value, _kind in node.props:
                out[(node.name, tuple(node.path()), prop)] = value
        elif node.name == "INPUTSOURCE":
            for prop, value, _kind in node.props:
                if prop in INPUT_PROPS:
                    out[(node.name, tuple(node.path()), prop)] = value
    return out


def show_radio(st: dict) -> None:
    for (block, path, prop), value in st.items():
        if block in BLOCKS:
            print(f"  {block}{list(path)} {prop} = {value!r}")


def changes(before: dict, after: dict) -> list:
    return [(k, before.get(k), after.get(k)) for k in sorted(set(before) | set(after), key=str)
            if before.get(k) != after.get(k)]


def listen(seconds: float) -> int:
    """Print each watched push for `seconds`; return how many there were."""
    seen = other = 0
    with _desk.push_handle("radio pair probe") as dev:
        for at, path, name, value in _desk.pushes(dev, seconds):
            if WATCH.search(name):
                seen += 1
                print(f"  {at:6.2f} s  {list(path)} {name} = {value!r}")
            else:
                other += 1
    print(f"  {seen} radio pushes, {other} others in {seconds:.0f} s")
    return seen


def beep(times: int) -> None:
    for _ in range(times):
        winsound.Beep(880, 250)
        time.sleep(0.15)


def print_changes(before: dict, after: dict) -> None:
    diff = changes(before, after)
    print("CHANGED" if diff else "NOTHING CHANGED in the radio blocks or the inputs")
    for (block, path, prop), old, new in diff:
        print(f"  {block}{list(path)} {prop}: {old!r} -> {new!r}")


def main(argv: list) -> int:
    if not argv or argv[0] not in ("look", "pair", "unpair"):
        print(__doc__)
        return 2
    _desk.service()
    before = state()
    print("BEFORE")
    show_radio(before)
    radio_path = tuple(t.address_of(RADIO, "radioPair"))
    if argv[0] == "look":
        seconds = float(argv[1]) if len(argv) > 1 else 20.0
        beep(1)
        listen(seconds)
        beep(2)
        print_changes(before, state())
        return 0
    if argv[0] == "unpair":
        t.write_at(RADIO, "radioUnpair", "str", argv[1])
        print(f"WROTE radioUnpair = {argv[1]!r}")
        listen(8.0)
        print_changes(before, state())
        return 0
    value = int(argv[1])
    seconds = float(argv[2]) if len(argv) > 2 else 40.0
    start = before[("RADIO", radio_path, "radioPair")]
    t.write_at(RADIO, "radioPair", "int", value)
    print(f"WROTE radioPair = {value} (it read {start})")
    beep(1)
    listen(seconds)
    beep(2)
    after = state()
    print_changes(before, after)
    paired = after.get(("RADIO", radio_path, "radioPaired"))
    connected = any(v for (block, _p, prop), v in after.items()
                    if block == "RADIOTX" and prop == "txConnected")
    if (after.get(("RADIO", radio_path, "radioPair")) == value != start
            and paired == before.get(("RADIO", radio_path, "radioPaired")) and not connected):
        t.write_at(RADIO, "radioPair", "int", int(start))
        time.sleep(0.8)
        back = state().get(("RADIO", radio_path, "radioPair"))
        print(f"NOTHING PAIRED: radioPair written back to {start}, reads {back}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
