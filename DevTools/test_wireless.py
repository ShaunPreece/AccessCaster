"""Offline checks for the desk's wireless receivers: what is paired to each Wireless source, the
sentences that say so, and pairing. No device needed: every desk here is a fixture's skeleton with
the values an Interview PRO left on a Pro II.

Run: python DevTools/test_wireless.py
"""
import contextlib

import _bootstrap  # noqa: F401  (puts Project/ on the path; import FIRST)
import _testkit
import channels
import devices
import layout_fixture as lf
import rcp_transfer
import wireless
from _testkit import as_device, check, check_in, check_true, decode_record, on_layout, patched

SERIAL = "0x0000ABCD"
TX0 = wireless.RADIO + ("RADIOTX", 0)
W1 = ("INPUTSOURCE", 19)
LAYOUT = [0, 19, 6, 9, 7, 8, 1, 11, 10]


def desk(vec=None, paired=False, connected=False, battery=11, assist=22):
    values = {(rcp_transfer.channel_key(s), "channelInputSource"): c
              for s, c in enumerate((vec or [0, 1, 2, 3, 10, 11, 7, 8, 9]) + [9])}
    values[(wireless.RADIO, "radioPair")] = -1
    if paired:
        values.update({(W1, "inputWirelessSN"): SERIAL, (TX0, "txDeviceSN"): SERIAL,
                       (TX0, "txDeviceType"): 3, (TX0, "txConnected"): connected,
                       (TX0, "txBatteryLevel"): battery, (TX0, "txSignalQuality"): 67,
                       (TX0, "txRssi"): 47, (TX0, "txGainAssist"): assist})
    return lf.skeleton(lf.PRO2_177_PID0092, values)


print("THE CHANNEL TABLE: the two receivers are sources like any other")
pro2 = devices.PRO2
by_name = {c["name"]: c for c in pro2.ui_channels}
check("Wireless 1 and 2 are channels of a Pro II, by their source codes",
      [(by_name[n]["source_code"], by_name[n]["kind"], by_name[n]["stereo"])
       for n in ("Wireless1", "Wireless2")], [(19, "line", False), (20, "line", False)])
check_true("they can be put on a fader", {19, 20} <= pro2.fader.code_set)
check("and are named when a fader holds one", pro2.fader.all_labels[19], "Wireless 1")
check_true("they have matrix rows", {19, 20} <= set(pro2.matrix.all_source_indices))
check_true("inside the grid", all(13 * code + 12 < pro2.matrix.cell_count for code in (19, 20)))
check("a Duo is left as it was", [c["name"] for c in devices.DUO.ui_channels
                                  if c["name"].startswith("Wireless")], [])
check("and has nothing to pair", wireless.sources(devices.DUO), ())
with as_device(pro2):
    check_true("Wireless 1 takes a Level", "Wireless1" in channels.line_level_channels())

print("\nSTATUS: a source, its fader and its transmitter")
with as_device(pro2):
    bare = wireless.status(desk())
    check("two sources, nothing paired, neither on a fader",
          [(r["label"], r["paired"], r["fader"]) for r in bare],
          [("Wireless 1", False, None), ("Wireless 2", False, None)])
    check("said so", wireless.lines(bare),
          ["Wireless 1, not on a fader: no transmitter paired.",
           "Wireless 2, not on a fader: no transmitter paired."])
    check("two transmitter slots are read off their own nodes",
          [t["index"] for t in wireless.transmitters(desk())], [0, 1])

    live = wireless.status(desk(LAYOUT, paired=True, connected=True))
    one = live[0]
    check("the paired source is on fader 2 with its serial", (one["fader"], one["serial"]),
          (1, SERIAL))
    check("its transmitter is the slot carrying that serial",
          (one["transmitter"]["index"], one["transmitter"]["device"],
           one["transmitter"]["battery_pct"], one["transmitter"]["gain_assist"]),
          (0, "Interview PRO", 11, "Off"))
    check("in one sentence", wireless.source_words(one),
          "Wireless 1, on fader 2: Interview PRO connected, battery 11 percent, signal quality "
          "67, GainAssist Off.")
    check("the other source is still unpaired", live[1]["paired"], False)

    off = wireless.status(desk(LAYOUT, paired=True, connected=False))[0]
    check_in("a transmitter that is off stays paired, and that is said",
             "Interview PRO is paired but not connected", wireless.source_words(off))
    odd = wireless.status(desk(LAYOUT, paired=True, connected=True, assist=7))[0]
    check("a GainAssist value nobody has read is not given a name",
          (odd["transmitter"]["gain_assist"], odd["transmitter"]["gain_assist_raw"]), ("", 7))
    check_true("nor said", "GainAssist" not in wireless.source_words(odd))


def run(action, reads, heard, name="Wireless1", dev=pro2):
    """`action` against a desk that answers each model read with the next of `reads` (the last
    repeating) and whose pushes are heard as the next of `heard`. Returns (reply, records written,
    seconds slept, the order things happened in)."""
    sent, queue, slept, order, hears = [], list(reads), [], [], list(heard)

    def read(**_k):
        order.append("read")
        return queue.pop(0) if len(queue) > 1 else queue[0]

    @contextlib.contextmanager
    def listener():
        order.append("listen")
        yield None

    def await_(_dev, _seconds, _done):
        order.append("await")
        return (hears.pop(0) if len(hears) > 1 else hears[0]), 1.2

    def send(record):
        order.append("send")
        sent.append(record)
    with as_device(dev), on_layout(lf.PRO2_177_PID0092), patched(
            (wireless, {"_listener": listener, "_await": await_}),
            (wireless.rcp_read, {"read_model_stable": read}),
            (wireless.rcp_transfer, {"send_record": send}),
            (wireless.time, {"sleep": slept.append})):
        return action(name), sent, slept, order


print("\nWHAT A PUSH MEANS while the desk pairs or unpairs")
check("a serial on the source, a serial on a slot or a slot connecting is a transmitter answering",
      [wireless._pair_push("inputWirelessSN", SERIAL), wireless._pair_push("txDeviceSN", SERIAL),
       wireless._pair_push("txConnected", True)], ["answered"] * 3)
check("radioPair back at -1 is the window closing", wireless._pair_push("radioPair", -1), "closed")
check("anything else is not an answer",
      [wireless._pair_push("txRssi", 47), wireless._pair_push("txConnected", False),
       wireless._pair_push("inputWirelessSN", ""), wireless._pair_push("radioPair", 19)], [None] * 4)
check("a serial going empty is the desk letting go",
      [wireless._unpair_push("txDeviceSN", ""), wireless._unpair_push("inputWirelessSN", ""),
       wireless._unpair_push("radioUnpair", ""), wireless._unpair_push("txDeviceSN", SERIAL)],
      ["gone", "gone", None, None])


class Pushes:
    """A handle whose reads give these frames, then nothing."""

    def __init__(self, frames):
        self.frames = list(frames)

    def read(self, _length, timeout_ms=0):
        return self.frames.pop(0) if self.frames else b""


radio_path = lf.load(lf.PRO2_177_PID0092).path(wireless.RADIO)
frames = [_testkit.push(radio_path + [0], "txRssi", _testkit.v_int(47)),
          _testkit.push(radio_path + [0], "txConnected", _testkit.v_bool(True)),
          _testkit.push(radio_path, "radioPair", _testkit.v_int(-1))]
word, _waited = wireless._await(Pushes(frames), 5.0, wireless._pair_push)
check("the wait ends at the first push that means something", word, "answered")
clock = [0.0]
with patched((wireless.time, {"monotonic": lambda: clock.__setitem__(0, clock[0] + 0.3) or clock[0]})):
    word, _waited = wireless._await(Pushes([]), 2.0, wireless._pair_push)
check("and at its time when nothing does", word, "timeout")

print("\nPAIRING: one write, and the answer as soon as the desk has one")
reply, sent, slept, order = run(wireless.action_pair, [desk(LAYOUT), desk(LAYOUT, paired=True,
                                                                           connected=True)],
                                ["answered"])
check_true("a transmitter that answers is paired", reply["ok"], reply["message"])
check("one record is written", len(sent), 1)
path, prop, value = decode_record(sent[0])[:3]
check("radioPair on RADIO, set to the source's code", (prop, value), ("radioPair", 19))
check("at the node the desk publishes RADIO on", list(path),
      list(lf.load(lf.PRO2_177_PID0092).path(wireless.RADIO, "radioPair")))
check("the listener is open before the write, and the desk is not read while it pairs", order,
      ["read", "listen", "send", "await", "read"])
check("with nothing slept through once the desk has answered", slept, [])
check_in("the reply names the transmitter and its battery", "Interview PRO connected, battery 11",
         reply["message"])

reply, sent, slept, order = run(wireless.action_pair,
                                [desk(LAYOUT), desk(LAYOUT),
                                 desk(LAYOUT, paired=True, connected=True)], ["answered"])
check_true("a serial that lands a moment after the first push is waited for", reply["ok"]
           and len(slept) == 1, f"{reply['message']} {slept}")

for heard in ("closed", "timeout"):
    reply, sent, slept, _order = run(wireless.action_pair, [desk(LAYOUT)], [heard])
    check(f"{heard}: nobody answering is a refusal, with no wait added", (reply["ok"], slept),
          (False, []))
    check_in(f"{heard}: that says what to try", "press its power button once", reply["message"])
    check(f"{heard}: the window was opened once", len(sent), 1)

reply, sent, _slept, order = run(wireless.action_pair, [desk()], ["answered"])
check("a source that is on no fader is not paired", (reply["ok"], sent, order),
      (False, [], ["read"]))
check_in("and the Faders page is named", "Put Wireless 1 on a fader first", reply["message"])

reply, sent, _slept, _order = run(wireless.action_pair,
                                  [desk(LAYOUT, paired=True, connected=False)], ["answered"])
check("a source that has a transmitter is left alone", (reply["ok"], sent), (False, []))
check_in("with what it has", "already has a transmitter paired", reply["message"])

reply, sent, _slept, _order = run(wireless.action_pair, [desk(LAYOUT)], ["answered"], name="Mic1")
check("a channel that is no wireless source is refused", (reply["ok"], sent), (False, []))
reply, sent, _slept, _order = run(wireless.action_pair, [desk(LAYOUT)], ["answered"],
                                  dev=devices.DUO)
check("a desk whose receivers are unmeasured refuses by name", (reply["ok"], sent), (False, []))
check_in("the Duo", "RODECaster Duo", reply["message"])

print("\nUNPAIRING: the transmitter's serial as the request, then what the desk holds")
reply, sent, _slept, order = run(wireless.action_unpair,
                                 [desk(LAYOUT, paired=True, connected=False), desk(LAYOUT)],
                                 ["gone"])
check_true("a desk that lets go is unpaired, with the transmitter off too", reply["ok"],
           reply["message"])
check("one record is written, with the listener open first", (len(sent), order),
      (1, ["read", "listen", "send", "await", "read"]))
path, prop, value = decode_record(sent[0])[:3]
check("radioUnpair on RADIO, carrying the serial of that source's transmitter", (prop, value),
      ("radioUnpair", SERIAL))
check("at RADIO's own node", list(path),
      list(lf.load(lf.PRO2_177_PID0092).path(wireless.RADIO, "radioUnpair")))
check_in("the reply says the source is free", "Wireless 1 has no transmitter now", reply["message"])

held = desk(LAYOUT, paired=True, connected=False)
reply, sent, _slept, _order = run(wireless.action_unpair, [held, held, desk(LAYOUT)],
                                  ["timeout", "gone"])
check_true("a request the desk ignored is sent once more, and that one counts", reply["ok"]
           and len(sent) == 2, f"{reply['message']} {len(sent)}")
check("the same request both times", [decode_record(r)[2] for r in sent], [SERIAL, SERIAL])

reply, sent, _slept, _order = run(wireless.action_unpair,
                                  [desk(LAYOUT, paired=True, connected=True)], ["timeout"])
check("a desk that keeps the transmitter is not called unpaired", reply["ok"], False)
check_in("and says where it can be done", "touchscreen or in RODE's app", reply["message"])
check("after two requests, not more", len(sent), wireless.UNPAIR_TRIES)

reply, sent, _slept, _order = run(wireless.action_unpair, [desk(LAYOUT)], ["gone"])
check("nothing paired, nothing sent", (reply["ok"], sent), (False, []))
reply, sent, _slept, _order = run(wireless.action_unpair, [desk(LAYOUT, paired=True)], ["gone"],
                                  dev=devices.DUO)
check("a desk whose receivers are unmeasured refuses to unpair too", (reply["ok"], sent),
      (False, []))

raise SystemExit(_testkit.finish())
