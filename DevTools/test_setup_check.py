"""Setup check (Project/setup_check.py), offline: each check against a synthetic Pro II dump, both
the mistake it is for and the ordinary settings next to it that must not be reported; this
computer's side against stand-in audio devices; and ignoring, filed under the desk's serial.

Run: python DevTools/test_setup_check.py
"""
from __future__ import annotations

import sys

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import channels
import device_page
import devices
import fake_model
import meters
import network
import recorder
import settings_file
import setup_check
import soundpad
import speech
import speech_engine
import virtual_devices
from _testkit import check, check_in, check_true, patched
from desk_labels import CUSTOM, MAIN_MIX, MIX_MINUS

devices.force_device(devices.PRO2)
MATRIX = devices.PRO2.matrix
MIC1, MIC2, USB1, CHAT_SRC = 0, 1, 7, 8
HP1, MONITOR, REC, CHAT = 0, 4, 5, 8
ON_FADERS = [MIC1, MIC2, USB1, CHAT_SRC]


class Desk:
    """A desk as a factory reset leaves it, with two mics, USB 1 and Chat on faders that are up.
    A test changes what it is about."""

    def __init__(self):
        self.strips = [{"channelInputSource": code, "channelOutputMute": False,
                        "channelCueEnable": False, "channelWirelessMute": False,
                        "channelBypassProcessing": False} for code in ON_FADERS]
        self.inputs = [{"inputMicrophoneType": 4, "inputPower": 0, "inputMicrophoneGain": 40,
                        "inputType": 0} for _code in range(30)]
        self.modes = [0] * 13
        for out in MATRIX.outputs:
            self.modes[out["index"]] = out["default_mode"]
        self.cells = {}                 # (output, source): (muted, linked, level)
        self.anchor = 0.8
        self.output = {"outputMonAutoMute": True, "outputMonMute": False,
                       "outputMonFixed": False, "outputMonLevel": 0.5}
        self.master = {"masterDelayOn": False, "masterDelaySeconds": 0.0}
        self.network = {"wiredConnected": True, "wifiIpAddress": ""}
        self.hosting = False
        self.tx = []

    def blob(self):
        rows = []
        for i in range(MATRIX.cell_count):
            source, output = divmod(i, MATRIX.row_stride)
            muted, linked, level = self.cells.get((output, source), (False, True, self.anchor))
            rows += [("mixDisabled", muted), ("mixLink", linked),
                     ("mixLevelWithAnchor", f"{level:g}|{self.anchor:g}")]
        kids = ([fake_model.node("CHANNEL", strip) for strip in self.strips]
                + [fake_model.node("INPUTSOURCE", props) for props in self.inputs]
                + [fake_model.node("MIXMINUSES", [("outputMixMinus", m) for m in self.modes]),
                   fake_model.node(MATRIX.block, rows),
                   fake_model.node("OUTPUT", self.output),
                   fake_model.node("MASTERCHANNEL", self.master),
                   fake_model.node("NETWORK", self.network),
                   fake_model.node("SIPCALLING", {"sipCallHostingEnabled": self.hosting}),
                   fake_model.node("WIRELESS", [("txConnected", t) for t in self.tx])])
        return fake_model.node("Rodecaster", (), kids)

    def problems(self, **state):
        blob = self.blob()
        overview = device_page.overview_of(blob)
        overview.update(state)
        found, self.unchecked = setup_check.desk_problems(blob, overview)
        return found

    def ids(self, **state):
        return [p["id"] for p in self.problems(**state)]


def desk(**changes):
    made = Desk()
    for name, value in changes.items():
        setattr(made, name, value)
    return made


with patched((channels, {"usb_expanded": lambda: False}), (soundpad, {
        "pool_health": lambda _b: {"missing": []}, "pad_positions": lambda _b: [],
        "latched_pads": lambda _b: []})):
    # ---- a desk with nothing wrong --------------------------------------------------------------
    d = desk()
    check("a factory desk has no problems", d.ids(), [])
    check("and every check ran", d.unchecked, [])
    d = desk(anchor=0.0)
    check("a fader at zero is not a problem", d.ids(), [])

    # ---- cannot be heard ------------------------------------------------------------------------
    for kind in (3, 7, 8):
        d = desk()
        d.inputs[MIC1].update(inputMicrophoneType=kind)
        check(f"a condenser ({channels.MIC_TYPE[kind]}) without 48V", d.ids(), ["phantom:Mic1"])
    d.inputs[MIC1]["inputPower"] = 1
    check("with 48V it is fine", d.ids(), [])
    d = desk()
    d.inputs[MIC1]["inputPower"] = 1
    check("a dynamic mic with 48V is harmless", d.ids(), [])
    d = desk()
    d.inputs[2]["inputMicrophoneType"] = 3
    check("a condenser on no fader is not in use", d.ids(), [])
    d = desk()
    d.inputs[MIC1]["inputMicrophoneType"] = 3
    d.strips[0]["channelOutputMute"] = True
    check("nor is a muted one", d.ids(), [])

    d = desk(tx=[True])
    d.strips[1]["channelWirelessMute"] = True
    check("a wireless mic muted at the mic", d.ids(), ["wireless:Mic2"])
    d.tx = [False]
    check("its mute left behind once the transmitter has gone", d.ids(), [])

    d = desk()
    d.strips[2]["channelCueEnable"] = True
    check("a solo left on", d.ids(), ["solo"])

    d = desk()
    d.modes[HP1] = CUSTOM
    for code in ON_FADERS[:-1]:
        d.cells[HP1, code] = (True, False, 0.0)
    check("a custom mix with one channel left in is a choice", d.ids(), [])
    d.cells.update({(HP1, code): (True, False, 0.0) for code in range(30)})
    check("one with every channel muted plays nothing", d.ids(), ["silent-output:Headphone1"])

    # ---- heard where it should not be -----------------------------------------------------------
    d = desk()
    d.modes[HP1] = CUSTOM
    d.cells[HP1, MIC1] = (False, False, 0.5)
    check("a level set by hand is a choice", d.ids(), [])
    d.strips[0]["channelOutputMute"] = True
    found = d.problems()
    check("until its channel is muted and it plays on", [p["id"] for p in found],
          ["past-mute:Mic1"])
    check_in("and the output is named", "Headphone 1 still hears it", found[0]["text"])
    d.modes[HP1] = MAIN_MIX
    check("the desk keeps the level when the output leaves Custom, where it does nothing",
          d.ids(), [])

    d = desk()
    d.modes[CHAT] = MAIN_MIX
    check("Chat on Main Mix sends callers their own voice", d.ids(), ["echo:Chat"])
    d.modes[CHAT] = CUSTOM
    check("so does Custom with its own source left in", d.ids(), ["echo:Chat"])
    d.cells[CHAT, CHAT_SRC] = (True, False, 0.0)
    check("muting it there is the cure", d.ids(), [])
    d.modes[CHAT] = MIX_MINUS
    check("and so is Mix Minus", d.ids(), [])
    d = desk()
    d.modes[6] = MAIN_MIX
    check("an output whose own source is on no fader echoes nothing", d.ids(), [])

    # ---- sounds wrong ---------------------------------------------------------------------------
    d = desk()
    d.output["outputMonAutoMute"] = False
    check("speakers left on with a mic live", d.ids(), ["auto-mute"])
    d.anchor = 0.0
    check("no mic up, nothing to pick up", d.ids(), [])
    d.anchor = 0.8
    d.output["outputMonMute"] = True
    check("nor with the speakers muted", d.ids(), [])
    d.output.update(outputMonMute=False, outputMonLevel=0.0)
    check("nor turned down", d.ids(), [])
    d.output["outputMonFixed"] = True
    check("a fixed output ignores its level", d.ids(), ["auto-mute"])

    d = desk()
    d.strips[1]["channelBypassProcessing"] = True
    check("a mic with its processing off", d.ids(), ["processing:Mic2"])
    d = desk()
    d.strips[2]["channelBypassProcessing"] = True
    check("USB 1 has it off from the factory", d.ids(), [])

    d = desk(master={"masterDelayOn": True, "masterDelaySeconds": 0.25})
    check_in("output delay says how late", "0.25 seconds late", d.problems()[0]["text"])
    d.master["masterDelaySeconds"] = 0.0
    check("on but at nothing, it does nothing", d.ids(), [])

    check("a pad left on is named", desk().ids(pads_engaged=[
        {"grid": 15, "name": "Robot", "state": "is switched on"}]), ["pad:Robot"])
    with patched((soundpad, {"pool_health": lambda _b: {"missing": [3]},
                             "pad_positions": lambda _b: [(0, 3, 2, "Robot"), (1, 4, 2, "Deep")]})):
        found = desk().problems()
        check("an effect pad with nothing behind it", [p["id"] for p in found], ["empty-effects"])
        check_in("names that pad alone", "changes nothing: Robot.", found[0]["text"])

    # ---- recording and calls --------------------------------------------------------------------
    check("a paused recording", desk().ids(recording={"state": recorder.PAUSED}), ["paused"])
    check("a running one is not a problem", desk().ids(recording={"state": recorder.RECORDING}), [])
    check("a nearly full card", desk().ids(storage_low=[
        {"label": "Memory card", "free_pct": 4, "free_mb": 90}]), ["storage:Memory card"])
    d = desk(hosting=True, network={"wiredConnected": False, "wifiIpAddress": ""})
    check("CallMe on with the desk offline", d.ids(), ["callme"])
    d.hosting = False
    check("offline alone is not a problem", d.ids(), [])

    # ---- one failing check takes no other with it -----------------------------------------------
    def broken(_blob):
        raise ValueError("no transmitters")
    with patched((network, {"wireless_mics": broken})):
        d = desk()
        d.strips[2]["channelCueEnable"] = True
        check("the rest still run", d.ids(), ["solo"])
        check("and the page says which did not", d.unchecked,
              ["Not checked: wireless, because of an error."])

    # ---- every problem can be acted on ----------------------------------------------------------
    d = desk(hosting=True, network={"wiredConnected": False, "wifiIpAddress": ""},
             master={"masterDelayOn": True, "masterDelaySeconds": 1.0})
    d.inputs[MIC1]["inputMicrophoneType"] = 3
    d.strips[1]["channelBypassProcessing"] = True
    d.strips[2]["channelCueEnable"] = True
    d.output["outputMonAutoMute"] = False
    d.modes[CHAT] = MAIN_MIX
    found = d.problems()
    check("several at once are all listed", len(found), 7)
    check_true("each says what to do and which page does it",
               all(p["fix"].endswith(".") and p["text"].endswith(".") and len(p["go"]) == 3
                   for p in found))
    check("and no two share an id", len({p["id"] for p in found}), len(found))

    # ---- this computer --------------------------------------------------------------------------
    def computer(levels=(), blob=None, streams=None):
        blob = blob or desk().blob()
        heard = streams or {"ok": True, "remote": False, "streams": [
            {"id": i, "flow": flow} for i, (flow, _got) in enumerate(levels)]}
        with patched((meters, {"desk_streams": lambda: heard, "endpoint_volume": lambda i: {
                "ok": True, "name": "Main Stereo", "muted": False, "fixed": False, "db": 0.0,
                **levels[i][1]}})):
            return setup_check.computer_problems(blob, device_page.overview_of(blob))

    def ids_of(reply):
        return [p["id"] for p in reply[0]]

    connected = virtual_devices.DriverStatus(installed=False, running=False, enabled=False,
                                             connected=False)
    speech.enabled.clear()
    with patched((virtual_devices, {"read_status": lambda: connected, "NEEDS_DRIVER": True,
                                    "SEES_BINDING": True})):
        rec = meters.RECORDING
        check("the desk's Chat input as Windows leaves it", ids_of(computer([(rec, {"db": -1.08})])),
              [])
        check("boosted", ids_of(computer([(rec, {"db": 7.7})])), ["computer-level:Main Stereo"])
        check("turned down", ids_of(computer([(rec, {"db": -20.0})])),
              ["computer-level:Main Stereo"])
        check("muted", ids_of(computer([(rec, {"muted": True})])), ["computer-mute:Main Stereo"])
        for state in ({"db": 7.7}, {"db": -20.0}, {"muted": True}):
            problem = computer([(rec, state)])[0][0]
            check("it opens with the device, and what to do names it too",
                  (problem["text"].startswith("Main Stereo "), "Main Stereo" in problem["fix"]),
                  (True, True))
        check("a level the computer cannot change", ids_of(computer(
            [(rec, {"db": 9.0, "fixed": True})])), [])
        check("what the computer plays to the desk is the user's volume", ids_of(computer(
            [(meters.PLAYBACK, {"db": -30.0, "muted": True})])), [])
        check_in("Remote Desktop is said, not passed over", "Remote Desktop", computer(
            streams={"ok": False, "remote": True, "streams": []})[1][0])
        check("Standard needs no driver", ids_of(computer()), [])
        with patched((channels, {"usb_expanded": lambda: True})):
            check("Expanded does", ids_of(computer()), ["driver"])
            connected = virtual_devices.DriverStatus(installed=True, running=True, enabled=True,
                                                     connected=True)
            check("and has it", ids_of(computer()), [])

        # The announcer's voice in the recording.
        speech.enabled.set()
        try:
            with patched((setup_check, {"record_mutes_announcer": lambda: False}),
                         (speech, {"chosen_output": ""}), (speech_engine, {"SCREEN_READER": False}),
                         (meters, {"default_output": lambda: "Speakers (RODECaster Pro II)"})):
                check("announcements through the desk are recorded", ids_of(computer()),
                      ["announcements"])
                d = desk()
                d.strips[2]["channelOutputMute"] = True
                check("not with USB 1 muted", ids_of(computer(blob=d.blob())), [])
                d = desk()
                d.modes[REC] = CUSTOM
                d.cells[REC, USB1] = (True, False, 0.0)
                check("nor left out of the recording's mix", ids_of(computer(blob=d.blob())), [])
                with patched((speech, {"chosen_output": "Speakers (Realtek)"})):
                    check("nor on another output", ids_of(computer()), [])
                with patched((setup_check, {"record_mutes_announcer": lambda: True})):
                    check("nor when a recording silences them", ids_of(computer()), [])
        finally:
            speech.enabled.clear()

    # ---- one reply for the page -----------------------------------------------------------------
    asked = []
    blob = desk(modes=[0] * 13).blob()
    with patched((device_page, {"read_desk": lambda fresh: (blob, None)}),
                 (setup_check, {"computer_problems": lambda *_a: asked.append(1) or ([], ["Note."]),
                                "ignored": lambda: ["solo"]})):
        first = setup_check.run()
        again = setup_check.run(fresh=False, computer=first["computer"])
        check("a re-build does not ask this computer again", (len(asked), again["unchecked"]),
              (1, ["Note."]))
        check("the ignored ids come with it", again["ignored"], ["solo"])
    with patched((device_page, {"read_desk": lambda fresh: (None, {"ok": False, "message": "No."})})):
        reply = setup_check.run()
        check("no desk is its reason and no problems", (reply["ok"], reply["overview"]["message"],
                                                        reply["problems"]), (False, "No.", []))

# ---- ignoring -----------------------------------------------------------------------------------
STORE: dict = {}
serial = "A"
with patched((settings_file, {"load": lambda: dict(STORE), "update": STORE.update}),
             (device_page, {"hardware_id": lambda: serial})):
    setup_check.action_ignore("solo")
    check("ignored once however often it is asked", setup_check.action_ignore("solo")["ignored"],
          ["solo"])
    serial = "B"
    check("another desk ignores nothing", setup_check.ignored(), [])
    setup_check.action_ignore("delay")
    setup_check.action_bring_back()
    check("bringing back is for one desk", (STORE[setup_check.IGNORED_KEY]), {"A": ["solo"], "B": []})

sys.exit(_testkit.finish())
