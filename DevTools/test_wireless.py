"""Offline checks for the desk's wireless receivers: what is paired to each Wireless source, the
sentences that say so, and pairing. No device needed: every desk here is a fixture's skeleton with
the values an Interview PRO left on a Pro II.

Run: python DevTools/test_wireless.py
"""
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


def pair(reads, name="Wireless1", dev=pro2):
    """`action_pair` against a desk that answers each model read with the next of `reads`, the last
    repeating. Returns (reply, records written, seconds slept)."""
    sent, queue, slept = [], list(reads), []

    def read(**_k):
        return queue.pop(0) if len(queue) > 1 else queue[0]
    with as_device(dev), on_layout(lf.PRO2_177_PID0092), patched(
            (wireless.rcp_read, {"read_model_stable": read}),
            (wireless.rcp_transfer, {"send_record": sent.append}),
            (wireless.time, {"sleep": slept.append})):
        return wireless.action_pair(name), sent, slept


print("\nPAIRING: one write, then what the desk holds once its window has closed")
reply, sent, slept = pair([desk(LAYOUT), desk(LAYOUT, paired=True, connected=True)])
check_true("a transmitter that answers is paired", reply["ok"], reply["message"])
check("one record is written", len(sent), 1)
path, prop, value = decode_record(sent[0])[:3]
check("radioPair on RADIO, set to the source's code", (prop, value), ("radioPair", 19))
check("at the node the desk publishes RADIO on", list(path),
      rcp_transfer_path := list(lf.load(lf.PRO2_177_PID0092).path(wireless.RADIO, "radioPair")))
check_true("the desk is left alone for its whole window", slept[0] >= 10.0, str(slept))
check_in("the reply names the transmitter and its battery", "Interview PRO connected, battery 11",
         reply["message"])

reply, sent, slept = pair([desk(LAYOUT)])
check("nobody answering is a refusal", reply["ok"], False)
check_in("that says what to try", "press its power button once", reply["message"])
check("after one more look", len(slept), 2)
check("the window was opened once", len(sent), 1)

reply, sent, _slept = pair([desk()])
check("a source that is on no fader is not paired", (reply["ok"], sent), (False, []))
check_in("and the Faders page is named", "Put Wireless 1 on a fader first", reply["message"])

reply, sent, _slept = pair([desk(LAYOUT, paired=True, connected=False)])
check("a source that has a transmitter is left alone", (reply["ok"], sent), (False, []))
check_in("with what it has", "already has a transmitter paired", reply["message"])

reply, sent, _slept = pair([desk(LAYOUT)], name="Mic1")
check("a channel that is no wireless source is refused", (reply["ok"], sent), (False, []))
reply, sent, _slept = pair([desk(LAYOUT)], dev=devices.DUO)
check("a desk whose receivers are unmeasured refuses by name", (reply["ok"], sent), (False, []))
check_in("the Duo", "RODECaster Duo", reply["message"])



def unpair(reads, name="Wireless1", dev=pro2):
    """`action_unpair` against a desk that answers each model read with the next of `reads`."""
    sent, queue = [], list(reads)

    def read(**_k):
        return queue.pop(0) if len(queue) > 1 else queue[0]
    with as_device(dev), on_layout(lf.PRO2_177_PID0092), patched(
            (wireless.rcp_read, {"read_model_stable": read}),
            (wireless.rcp_transfer, {"send_record": sent.append}),
            (wireless.time, {"sleep": lambda _s: None})):
        return wireless.action_unpair(name), sent


print("\nUNPAIRING: the transmitter's serial as the request, then what the desk holds")
reply, sent = unpair([desk(LAYOUT, paired=True, connected=False), desk(LAYOUT)])
check_true("a desk that lets go is unpaired, with the transmitter off too", reply["ok"],
           reply["message"])
check("one record is written", len(sent), 1)
path, prop, value = decode_record(sent[0])[:3]
check("radioUnpair on RADIO, carrying the serial of that source's transmitter", (prop, value),
      ("radioUnpair", SERIAL))
check("at RADIO's own node", list(path),
      list(lf.load(lf.PRO2_177_PID0092).path(wireless.RADIO, "radioUnpair")))
check_in("the reply says the source is free", "Wireless 1 has no transmitter now", reply["message"])

reply, sent = unpair([desk(LAYOUT, paired=True, connected=True)])
check("a desk that keeps the transmitter is not called unpaired", reply["ok"], False)
check_in("and says where it can be done", "touchscreen or in RODE's app", reply["message"])
check("the request went out once", len(sent), 1)

reply, sent = unpair([desk(LAYOUT)])
check("nothing paired, nothing sent", (reply["ok"], sent), (False, []))
reply, sent = unpair([desk(LAYOUT, paired=True)], dev=devices.DUO)
check("a desk whose receivers are unmeasured refuses to unpair too", (reply["ok"], sent),
      (False, []))

raise SystemExit(_testkit.finish())
