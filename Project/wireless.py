"""
AccessCaster - RODE wireless transmitters on the desk's own receivers: what is paired to each
Wireless source, its battery and signal, and pairing one with no touchscreen.

WHAT THE DESK PUBLISHES (a Pro II, firmware 1.7.7, measured with an Interview PRO):

  RADIO                    radioPair (int, -1 at rest), radioPaired, radioUnpair (str)
  RADIO > RADIOTX[0..1]    one per transmitter slot: txDeviceSN, txDeviceType, txConnected,
                           txBatteryLevel, txRssi, txSignalQuality, txGainAssist, txPad, txRecord,
                           txRemoteMute
  INPUTSOURCE[19], [20]    the two Wireless sources (`inputType` 3). `inputWirelessSN` holds the
                           serial of the transmitter paired to that source, "" for none.

A SOURCE AND A SLOT ARE JOINED BY THE SERIAL. The first transmitter paired, to Wireless 1, took
RADIOTX[0]; nothing says a second one paired to Wireless 2 takes RADIOTX[1] rather than the next
free slot, so a source's transmitter is found by matching `inputWirelessSN` to `txDeviceSN`.

PAIRING IS ONE WRITE: `radioPair` = the source's code (19 for Wireless 1). It is what RODE's app
holds on the desk while its "Pair New Device" is searching, read off the desk during that search.
The desk then listens for about ten seconds and puts `radioPair` back to -1 by itself, paired or
not. A transmitter that is switched on and has its power button pressed once inside that window
pairs: `inputWirelessSN` and `txDeviceSN` take its serial and `txConnected` reads True. ANY value
opens the window (0, 1, 2, 3, 6 and 20 all did, and nothing paired on them), so the window opening
is not evidence the value was right.

THE SOURCE WAS ON A FADER when it paired, as RODE's own flow has it ("select Wireless on the
channel, then pair"), so that is asked for first. Whether it pairs off-fader has not been tried.

A PAIRING OUTLIVES THE TRANSMITTER GOING OFF: the serial stays on both nodes and `txConnected`
reads False.

UNPAIRING IS A REQUEST IN `radioUnpair`, a string on RADIO that reads "" at rest. Watched while
RODE's app unpaired a transmitter: the desk pushed `txDeviceSN` "" and `txDeviceType` -1 for the slot
and `radioUnpair` "" in the same instant, and `inputWirelessSN` on the source read "" afterwards. A
push of "" for a property that already read "" means the app had written something there and the
desk consumed it. WHAT IT WROTE WAS NOT SEEN: the desk does not echo a computer's own write, and
it was gone before a dump could be taken. `action_unpair` writes the transmitter's serial, the one
string that names what to unpair, and answers from what the desk holds afterwards. THE SERIAL IS
RIGHT: a transmitter was unpaired with it from the app's window, three times, and paired again.

NOT BUILT, because it has not been watched on the wire:
  * GainAssist, the pad and the transmitter's own recording. `txGainAssist` read 0 on Auto and 22
    on Off; Dynamic was not read, and whether a write to it reaches the transmitter is not known.
"""
from __future__ import annotations

import contextlib
import time

import desk_access
import devices
import diagnostics
import rcp_hid
import rcp_read
import rcp_transfer

RADIO = ("RADIO", 0)
# How long the desk listens after `radioPair` is written. Measured at 10.1 s with the source on a
# fader; the read comes a little after, so the desk has put its own state in order.
PAIR_WINDOW_S = 11.5
PAIR_SETTLE_S = 1.5
# How long one unpair request is given. RODE's app's unpair was pushed back in the same instant;
# from this app the first request for a transmitter that had just been switched off did nothing
# and the same request again did it, so the request is sent a second time before giving up.
UNPAIR_WAIT_S = 3.0
UNPAIR_TRIES = 2

# txDeviceType, by what was paired when it was read. Only the one is measured.
DEVICE_TYPES = {3: "Interview PRO"}
# txGainAssist, by what RODE's app showed when it was read.
GAIN_ASSIST = {0: "Auto", 22: "Off"}


def sources(dev=None) -> tuple:
    """The Wireless sources of this desk, as its channel entries, in order. Empty on a desk whose
    wireless receivers have not been measured."""
    dev = dev or devices.get_active_device()
    if "wireless_pair" not in dev.caps:
        return ()
    return tuple(c for c in dev.ui_channels if c["name"].startswith("Wireless"))


def _tx_key(slot: int) -> tuple:
    return RADIO + ("RADIOTX", int(slot))


def transmitters(blob: bytes) -> list:
    """One record per transmitter slot the desk publishes, read on each slot's own node."""
    book = rcp_read.layout_of(blob)
    count = book.count(*RADIO, "RADIOTX") if book is not None else 0
    out = []
    for slot in range(count):
        def tx(name, slot=slot):
            return rcp_read.keyed_value(blob, _tx_key(slot), name)
        kind = tx("txDeviceType")
        assist = tx("txGainAssist")
        out.append({
            "index": slot,
            "serial": str(tx("txDeviceSN") or ""),
            "connected": bool(tx("txConnected")),
            "battery_pct": tx("txBatteryLevel"),
            "charging": bool(tx("txChargingState")),
            "rssi": tx("txRssi"),
            "signal": tx("txSignalQuality"),
            "device": DEVICE_TYPES.get(kind, ""),
            "device_type": kind,
            "gain_assist": GAIN_ASSIST.get(assist, ""),
            "gain_assist_raw": assist,
            "muted": bool(tx("txRemoteMute")),
        })
    return out


def status(blob: bytes, dev=None) -> list:
    """One record per Wireless source: which fader it is on, and the transmitter paired to it.

    `serial` "" means nothing is paired to that source. `transmitter` is the slot record whose
    serial matches, or None when the desk holds a serial for the source and no slot carries it."""
    dev = dev or devices.get_active_device()
    vec = list(rcp_read.strip_values(blob, "channelInputSource"))[:dev.fader.count]
    slots = transmitters(blob)
    out = []
    for ch in sources(dev):
        serial = str(rcp_read.keyed_value(blob, dev.input_key(ch), "inputWirelessSN") or "")
        out.append({
            "name": ch["name"], "label": ch["label"], "code": ch["source_code"],
            "fader": vec.index(ch["source_code"]) if ch["source_code"] in vec else None,
            "serial": serial, "paired": bool(serial),
            "transmitter": next((t for t in slots if serial and t["serial"] == serial), None),
        })
    return out


def source_words(rec: dict) -> str:
    """One Wireless source as a sentence for someone listening."""
    where = (f"on fader {rec['fader'] + 1}" if rec.get("fader") is not None else "not on a fader")
    label = rec["label"]
    if not rec.get("paired"):
        return f"{label}, {where}: no transmitter paired."
    tx = rec.get("transmitter")
    if tx is None:
        return f"{label}, {where}: a transmitter is paired, and the desk reports nothing about it."
    name = tx.get("device") or "a transmitter"
    if not tx.get("connected"):
        return (f"{label}, {where}: {name} is paired but not connected. It is switched off or "
                f"out of range.")
    said = f"{label}, {where}: {name} connected"
    if tx.get("battery_pct") is not None:
        said += f", battery {tx['battery_pct']} percent" + (", charging" if tx.get("charging")
                                                              else "")
    if tx.get("signal") is not None:
        said += f", signal quality {tx['signal']}"
    if tx.get("gain_assist"):
        said += f", GainAssist {tx['gain_assist']}"
    if tx.get("muted"):
        said += ", muted at the transmitter"
    return said + "."


def lines(recs: list) -> list:
    """The Wireless sources, a sentence each."""
    return [source_words(r) for r in recs]


def _gate():
    return desk_access.cap_gate("wireless_pair", lambda name:
                                f"Pairing a wireless mic from here is not enabled on the {name} "
                                f"yet: its wireless receivers have not been measured.")


def _read() -> bytes:
    with desk_access.hid_lock:
        return rcp_read.read_model_stable(fresh=True)


@contextlib.contextmanager
def _listener():
    """A handle of our own on the desk's control interface, for following its pushes while it pairs
    or unpairs. Opened BEFORE the request is written, so the first push cannot be missed."""
    dev = rcp_hid.open_handle(rcp_hid.find_control_interface(), "wireless pushes")
    try:
        dev.set_nonblocking(False)
        yield dev
    finally:
        rcp_hid.close_handle(dev, "wireless pushes")


def _await(dev, seconds: float, done) -> tuple:
    """Follow the desk's pushes for up to `seconds`. `done(name, value)` says what a push means:
    a word ends the wait, None goes on. Returns (that word or "timeout", seconds waited).

    THE DESK IS ONLY LISTENED TO, NEVER ASKED: a pairing was first made from software with nothing
    but a listener open, and a model dump while it pairs has not been tried."""
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        frame = dev.read(rcp_read.BULK_LEN, timeout_ms=300)
        got = rcp_read.parse_push(bytes(frame)) if frame else None
        if got is None:
            continue
        word = done(got[1], got[2])
        if word:
            return word, time.monotonic() - start
    return "timeout", time.monotonic() - start


def _pair_push(name, value):
    """A transmitter has answered, or the desk has closed its window."""
    if (name in ("inputWirelessSN", "txDeviceSN") and value) or (name == "txConnected" and value is True):
        return "answered"
    return "closed" if name == "radioPair" and value == -1 else None


def _unpair_push(name, value):
    """The desk has let a transmitter go."""
    return "gone" if name in ("inputWirelessSN", "txDeviceSN") and value == "" else None


def action_pair(name: str) -> dict:
    """Pair a transmitter to the Wireless source `name` ("Wireless1").

    Opens the desk's pairing window and answers AS SOON AS THE DESK SAYS a transmitter has
    answered, or that its window has closed (about ten seconds), whichever comes first. The reply
    is then what the desk holds: a serial on the source is the only evidence of a pairing."""
    gate = _gate()
    if gate is not None:
        return gate
    dev = devices.get_active_device()
    ch = next((c for c in sources(dev) if c["name"] == name), None)
    if ch is None:
        return {"ok": False, "message": f"{name} is not a wireless source on this desk."}
    label = ch["label"]
    try:
        rec = next(r for r in status(_read(), dev) if r["name"] == name)
        if rec["paired"]:
            return {"ok": False, "wireless": rec,
                    "message": f"{label} already has a transmitter paired. "
                               + source_words(rec)}
        if rec["fader"] is None:
            return {"ok": False, "wireless": rec,
                    "message": f"Put {label} on a fader first, on the Faders page, then pair. "
                               f"The desk pairs a transmitter to a wireless channel that is on "
                               f"a fader."}
        with _listener() as pushes:
            with desk_access.hid_lock:
                rcp_transfer.write_at(RADIO, "radioPair", "int", int(ch["source_code"]))
            heard, waited = _await(pushes, PAIR_WINDOW_S, _pair_push)
        diagnostics.event("wireless.pair", heard, source=name, seconds=round(waited, 2))
        rec = next(r for r in status(_read(), dev) if r["name"] == name)
        if not rec["paired"] and heard == "answered":
            # The serial reaches the source a moment after the first push about the transmitter.
            time.sleep(PAIR_SETTLE_S)
            rec = next(r for r in status(_read(), dev) if r["name"] == name)
    except Exception as exc:
        diagnostics.event("wireless.pair_failed", str(exc), source=name)
        return {"ok": False, "message": f"Could not pair on {label}: {exc}"}
    if rec["paired"]:
        return {"ok": True, "wireless": rec, "message": "Paired. " + source_words(rec)}
    return {"ok": False, "wireless": rec,
            "message": f"No transmitter answered on {label}. The desk listens for about ten "
                       f"seconds. Check that the transmitter is switched on and charged, start "
                       f"pairing again, and press its power button once, briefly, while the desk "
                       f"is listening. A transmitter that is already paired to another receiver, "
                       f"or is on old firmware, may not answer."}


def action_unpair(name: str) -> dict:
    """Unpair the transmitter paired to the Wireless source `name`, by its serial.

    The reply is what the desk holds afterwards: no serial on the source is the only evidence."""
    gate = _gate()
    if gate is not None:
        return gate
    dev = devices.get_active_device()
    ch = next((c for c in sources(dev) if c["name"] == name), None)
    if ch is None:
        return {"ok": False, "message": f"{name} is not a wireless source on this desk."}
    label = ch["label"]
    try:
        rec = next(r for r in status(_read(), dev) if r["name"] == name)
        if not rec["paired"]:
            return {"ok": False, "wireless": rec,
                    "message": f"{label} has no transmitter paired, so there is nothing to unpair."}
        serial = rec["serial"]
        for attempt in range(1, UNPAIR_TRIES + 1):
            with _listener() as pushes:
                with desk_access.hid_lock:
                    rcp_transfer.write_at(RADIO, "radioUnpair", "str", serial)
                heard, waited = _await(pushes, UNPAIR_WAIT_S, _unpair_push)
            diagnostics.event("wireless.unpair", heard, source=name, attempt=attempt,
                              seconds=round(waited, 2))
            rec = next(r for r in status(_read(), dev) if r["name"] == name)
            if not rec["paired"]:
                break
    except Exception as exc:
        diagnostics.event("wireless.unpair_failed", str(exc), source=name)
        return {"ok": False, "message": f"Could not unpair on {label}: {exc}"}
    if not rec["paired"]:
        return {"ok": True, "wireless": rec,
                "message": f"Unpaired. {label} has no transmitter now."}
    return {"ok": False, "wireless": rec,
            "message": f"The desk did not unpair the transmitter on {label}. It is still paired; "
                       f"it can be unpaired on the desk's touchscreen or in RODE's app."}
