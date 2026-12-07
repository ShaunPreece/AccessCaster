"""A run of pairing windows for a RODE wireless transmitter, with tones a person can follow by ear.

Each window writes `radioPair` = <source code> (19 is Wireless 1 on a Pro II: what RODE's app
writes for "Pair New Device") and listens until the desk ends it, about ten seconds.

    "Press now"            a window opens: short-press the transmitter's power button
    "Hold three seconds"   half way (after window 3 of 6): hold the power button three seconds,
                           then go on short-pressing at each "Press now"
    three rising tones     a transmitter is paired or connected; the run stops
    "Not paired"           the run is over and nothing paired

The words are spoken on Windows' default voice through `_desk.say`.

Writes: radioPair on RADIO. Quit AccessCaster first.

Run: python DevTools/probe_radio_pair_series.py [source code] [windows]
"""
from __future__ import annotations

import sys
import time
import winsound

import _bootstrap  # noqa: F401
import _desk
import rcp_transfer as t
import probe_radio_pair as p

WINDOW_S = 12.0


def paired(st: dict) -> bool:
    return any((prop == "radioPaired" and v) or (prop == "txConnected" and v)
               or (prop in ("txDeviceSN", "inputWirelessSN", "rxRadioId") and v)
               for (_block, _path, prop), v in st.items())


def main(argv: list) -> int:
    code = int(argv[0]) if argv else 19
    windows = int(argv[1]) if len(argv) > 1 else 6
    _desk.service()
    before = p.state()
    for n in range(1, windows + 1):
        if n == windows // 2 + 1:
            _desk.say("Hold three seconds", wait=True)
            print("HALF WAY: hold three seconds")
            time.sleep(5.0)
        print(f"WINDOW {n}: radioPair = {code}")
        t.write_at(p.RADIO, "radioPair", "int", code)
        _desk.say(f"Press now. Window {n}")
        p.listen(WINDOW_S)
        after = p.state()
        if paired(after):
            for hz in (660, 880, 1100):
                winsound.Beep(hz, 200)
            p.print_changes(before, after)
            return 0
    _desk.say("Not paired", wait=True)
    p.print_changes(before, p.state())
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
