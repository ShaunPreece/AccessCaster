"""AccessCaster - Device > Setup check: settings that are probably mistakes, each with what it costs
and where to change it, and which of them the user has chosen to ignore on this desk.

ONLY WHAT IS VERY LIKELY A MISTAKE IS A PROBLEM. A list that names every unusual setting is one
nobody reads, and most unusual settings are deliberate. So a fader at zero, a dynamic mic with
phantom power on and an output on another mix are not here: the last is in the desk state beneath
the list (`device_page.overview_of`), worded as a difference. A desk straight from a factory reset
has no problems.

A problem is a dict: `id`, which names the check and what it is about, and is what an ignore is
filed under; `text`, what is wrong and what it costs; `fix`, what to do; and `go`, the
(route, page key, page name) in the window that changes it, or None where the computer does.

Nothing here writes to the desk or opens an audio stream: a desk input held open stops RODE's ASIO
driver from opening the desk.
"""
from __future__ import annotations

import channels
import desk_labels
import device_page
import devices
import diagnostics
import meters
import mute_solo
import network
import rcp_read
import rcp_transfer
import recorder
import settings_file
import soundpad
import speech
import speech_engine
import virtual_devices
import wording
from announcer import record_mutes_announcer
from wording import OS_NAME

# {desk serial: [problem ids]}
IGNORED_KEY = "setup_check_ignored"

# The mic types that need 48V to make any sound: Condenser, NT1 and NT1-A.
CONDENSERS = frozenset((3, 7, 8))
RECORDING_OUTPUT = "REC"

# What the page shows that `device_page.SUMMARY_PROPS` does not name and no event of the window's
# desk state reports, for following the desk.
PROPS = frozenset((
    "inputMicrophoneType", "padActive", "txConnected", "outputMonAutoMute", "outputMonMute",
    "outputMonFixed", "masterDelayOn", "masterDelaySeconds", "sipCallHostingEnabled",
    "wifiIpAddress", "wiredConnected"))

MIXES = ("routing", "mixes", "Output mixes")
LEVELS = ("routing", "levels", "Levels")
MASTER = ("routing", "master", "Master Mix")

ENDPOINT_FIX = {
    "Windows": "In Windows' Sound settings, open the properties of {name} and set its level to "
               "about 55 percent, which leaves the desk's sound as it is.",
    "macOS": "In Audio MIDI Setup, choose {name} and set its input level to 0 dB."}


def _problem(check, about, text, fix, go=None):
    return {"id": f"{check}:{about}" if about else check, "text": text, "fix": fix, "go": go}


class _Desk:
    """One dump, read once for every check. `recs` is every channel shown, by source code."""

    def __init__(self, blob, state):
        self.blob = blob
        self.state = state               # `device_page.overview_of`'s reply
        self.dev = devices.get_active_device()
        self.expanded = channels.usb_expanded()
        self.vec = rcp_read.strip_values(blob, "channelInputSource")
        by_name = {rec["name"]: rec for rec in channels.read_channels(blob)}
        self.recs = {ch["source_code"]: by_name[ch["name"]]
                     for ch in self.dev.shown_channels(self.expanded, self.vec)
                     if ch["name"] in by_name}
        self.labels = self.dev.fader.labels_for(self.expanded)
        self.mix = rcp_read.read_matrix_state(blob)
        self.levels = rcp_read.read_matrix_levels(blob)
        self.routed = bool(self.mix.get("ok") and self.levels.get("ok"))

    def name(self, code):
        return self.labels.get(code) or self.recs[code]["label"]

    def page(self, code):
        return "channels", self.recs[code]["name"], self.name(code)

    def live(self, mics=False):
        """(source code, record) of every channel on a fader and not muted; `mics` for only them."""
        return [(code, rec) for code, rec in self.recs.items()
                if rec["on_fader"] and not rec["muted"] and (rec["kind"] == "mic" or not mics)]

    def value(self, key, name):
        return rcp_read.keyed_value(self.blob, key, name)

    def fader(self, code):
        """The channel's fader, 0 to 1, or None where the grid could not be read."""
        if not self.routed:
            return None
        return (self.levels["levels"].get(0, {}).get(code) or {}).get("anchor")

    def output(self, key):
        return next((o for o in self.dev.matrix.outputs if o["key"] == key), None)

    def sends(self, out, code):
        """Whether the output's own mix lets the source through, fader and mute aside."""
        o = out["index"]
        mode = self.mix["modes"].get(o)
        if mode != desk_labels.CUSTOM:
            own = next((s["index"] for s in self.dev.matrix.all_sources
                        if s["key"] == out["key"]), None)
            return mode == desk_labels.MAIN_MIX or code != own
        if self.mix["excluded"].get(o, {}).get(code):
            return False
        cell = self.levels["levels"].get(o, {}).get(code) or {}
        return cell.get("linked") is not False or (cell.get("level") or 0) > 0


# ---- a channel or the user cannot be heard ----------------------------------------------------

def _phantom(desk):
    return [_problem("phantom", rec["name"],
                     f"{desk.name(code)} is set to a condenser mic, but 48V phantom power is off, "
                     "so the mic will be silent.",
                     "Turn on 48V phantom power for it, or choose the mic you really have under "
                     "Mic type.", desk.page(code))
            for code, rec in desk.live(mics=True)
            if rec.get("mic_type") in CONDENSERS and rec.get("phantom") is False]


def _wireless(desk):
    # The mute stays set on the channel after its transmitter goes, when it silences nothing.
    if not network.wireless_mics(desk.blob)["any_connected"]:
        return []
    return [_problem("wireless", rec["name"],
                     f"The wireless mic on {desk.name(code)} is muted at the mic itself, so "
                     "nothing comes through although its channel is on.",
                     f"Turn off Mute the wireless mic on {desk.name(code)}.", desk.page(code))
            for code, rec in desk.live(mics=True) if rec.get("wireless_muted")]


def _solo(desk):
    names = [item["label"] for item in desk.state.get("soloed") or []]
    if not names:
        return []
    return [_problem("solo", "", f"Listen is on for {wording.join_and(names)}, so your headphones "
                     "leave out every other channel, and AccessCaster's announcements are paused.",
                     "Press Clear every solo on any channel's page.", desk.page(next(iter(desk.recs)))
                     if desk.recs else None)]


def _silent_output(desk):
    if not desk.routed:
        return []
    return [_problem("silent-output", out["key"],
                     f"{out['label']} has every channel muted in its mix, so nothing comes out of it.",
                     f"Unmute the channels you want in {out['label']}, or set it back to "
                     f"{desk_labels.OUTPUT_MODE_LABEL[out['default_mode']]}.", MIXES)
            for out in desk.dev.matrix.outputs
            if desk.mix["modes"].get(out["index"]) == desk_labels.CUSTOM and desk.recs
            and not any(desk.sends(out, code) for code in desk.recs)]


# ---- somebody hears what they should not ------------------------------------------------------

def _muted_but_heard(desk):
    if not desk.routed:
        return []
    found = []
    for code, rec in desk.recs.items():
        still = (mute_solo.outputs_past_mute(desk.levels, desk.mix, (code,))
                 if rec["on_fader"] and rec["muted"] else [])
        if still:
            found.append(_problem(
                "past-mute", rec["name"],
                f"{desk.name(code)} is muted, but {wording.join_and(still)} still "
                f"{'hears' if len(still) == 1 else 'hear'} it, because its level there is set by "
                "hand.", f"Turn on Link to its fader for {desk.name(code)} in that output, or mute "
                "it there.", MIXES))
    return found


def _hears_itself(desk):
    """The outputs a caller listens to, which are the ones the desk leaves on Mix Minus. USB 1 can
    use it too, but is the feed to the computer, and carries everything on purpose."""
    if not desk.routed:
        return []
    own = {s["key"]: s["index"] for s in desk.dev.matrix.all_sources}
    found = []
    for out in desk.dev.matrix.outputs:
        code = own.get(out["key"])
        if (out["default_mode"] == desk_labels.MIX_MINUS and code in desk.recs
                and desk.recs[code]["on_fader"] and desk.sends(out, code)):
            found.append(_problem(
                "echo", out["key"],
                f"{out['label']} sends {desk.name(code)} its own sound back, so anyone on a call "
                "there hears themselves a moment late.",
                f"Set {out['label']} to Mix Minus, or in Custom mute {desk.name(code)} back into "
                "itself.", MIXES))
    return found


# ---- something sounds wrong -------------------------------------------------------------------

def _pads(desk):
    return [_problem("pad", pad["name"], f"Pad {pad['grid']}, {pad['name']}, {pad['state']}.",
                     "Press that pad on the desk to switch it off.", ("pads", "pads", "Pads"))
            for pad in desk.state.get("pads_engaged") or []]


def _empty_effects(desk):
    missing = set(soundpad.pool_health(desk.blob).get("missing") or ())
    names = [name for _pos, idx, _type, name in soundpad.pad_positions(desk.blob) if idx in missing]
    if not names:
        return []
    return [_problem("empty-effects", "",
                     f"{wording.count(len(names), 'voice effect pad')} "
                     f"{'has' if len(names) == 1 else 'have'} no effect behind "
                     f"{'it' if len(names) == 1 else 'them'}, so pressing "
                     f"{'it' if len(names) == 1 else 'them'} changes nothing: "
                     f"{wording.join_and(names)}.",
                     "Use Restore the factory voice effects, Censor and Ducking.",
                     ("pads", "maint", "Pad maintenance"))]


def _auto_mute(desk):
    out = rcp_transfer.OUTPUT
    speakers = (desk.value(out, "outputMonFixed") is True
                or (desk.state.get("monitor_percent") or 0) > 0)
    if (desk.value(out, "outputMonAutoMute") is not False or desk.value(out, "outputMonMute")
            or not speakers):
        return []
    up = [desk.name(code) for code, _rec in desk.live(mics=True) if (desk.fader(code) or 0) > 0]
    if not up:
        return []
    return [_problem("auto-mute", "", f"The monitor speakers stay on while {wording.join_and(up)} "
                     f"{'is' if len(up) == 1 else 'are'} live, so a mic can pick them up and howl.",
                     "Turn on Monitor auto-mute, unless you have no speakers plugged in.", LEVELS)]


def _processing(desk):
    return [_problem("processing", rec["name"], f"Worth checking: processing is switched off for "
                     f"{desk.name(code)}, so its equaliser, compressor and noise gate do nothing.",
                     f"Turn on processing for {desk.name(code)}.", desk.page(code))
            for code, rec in desk.live(mics=True) if rec.get("processing_on") is False]


def _delay(desk):
    seconds = desk.value(rcp_transfer.MASTER, "masterDelaySeconds") or 0
    if desk.value(rcp_transfer.MASTER, "masterDelayOn") is not True or seconds <= 0:
        return []
    return [_problem("delay", "", f"Worth checking: output delay is on, so the outputs are "
                     f"{seconds:.2f} seconds late. It is for matching sound to video.",
                     "Turn off output delay unless you are using it.", MASTER)]


# ---- recording, calls and the computer --------------------------------------------------------

def _recording(desk):
    found = []
    if (desk.state.get("recording") or {}).get("state") == recorder.PAUSED:
        found.append(_problem("paused", "", "A recording is paused, so nothing is being recorded.",
                              "Carry on or stop the recording.",
                              ("recording", "recorder", "Recorder")))
    for volume in desk.state.get("storage_low") or []:
        found.append(_problem(
            "storage", volume["label"], f"{volume['label']} is nearly full: "
            f"{volume['free_pct']} percent left, about {volume['free_mb']} MB.",
            "Delete recordings you no longer need, or use another card or drive.",
            ("recording", "recordings", "Recordings")))
    return found


def _callme(desk):
    net = desk.state.get("network") or {}
    if net.get("online") is not False or not net.get("callme_hosting"):
        return []
    return [_problem("callme", "", "Incoming CallMe calls are on, but the desk is offline, so "
                     "guests cannot reach it.", "Join a wifi network or plug in a network cable.",
                     ("status", "network", "Wireless connections"))]


DESK_CHECKS = (_phantom, _wireless, _solo, _silent_output, _muted_but_heard, _hears_itself, _pads,
               _empty_effects, _auto_mute, _processing, _delay, _recording, _callme)


def desk_problems(blob, state) -> tuple:
    """(problems, sentences for what could not be checked) from one dump and its
    `device_page.overview_of`."""
    try:
        desk = _Desk(blob, state)
    except Exception as exc:
        diagnostics.event("setup_check.unread", f"{type(exc).__name__}: {exc}")
        return [], ["Not checked: the channels, because they could not be read."]
    found, unchecked = [], []
    if not desk.routed:
        unchecked.append("Not checked: the output mixes, because they could not be read.")
    for check in DESK_CHECKS:
        found += _guarded(check, unchecked, desk)
    return found, unchecked


def _guarded(check, unchecked, *args) -> list:
    """One check's problems. A check that fails is reported and takes no other with it."""
    try:
        return check(*args)
    except Exception as exc:
        name = check.__name__.strip("_").replace("_", " ")
        diagnostics.event("setup_check.failed", f"{name}: {type(exc).__name__}: {exc}")
        unchecked.append(f"Not checked: {name}, because of an error.")
        return []


def _announcements(blob, state):
    """AccessCaster's own voice going through the desk into a recording. Nothing to report while a
    recording switches announcements off, or where the screen reader speaks them."""
    if speech_engine.SCREEN_READER or not speech.enabled.is_set() or record_mutes_announcer():
        return []
    if not meters.plays_to_desk(speech.chosen_output):
        return []
    desk = _Desk(blob, state)
    source = next((s["index"] for s in desk.dev.matrix.all_sources if s["key"] == "USB1"), None)
    out = desk.output(RECORDING_OUTPUT)
    # With USB 1 split into four, which of them carries the voice is the driver's to say.
    if (desk.expanded or out is None or not desk.routed
            or source not in dict(desk.live()) or not desk.fader(source)
            or not desk.sends(out, source)):
        return []
    return [_problem("announcements", "", "AccessCaster's announcements play through the desk, and "
                     "keep playing while you record, so they will be in your recordings.",
                     "Choose another output for announcements, or turn on Silence other "
                     "announcements while recording, on the Recorder page.",
                     ("settings", "speak", "Announcements"))]


def _computer_levels(streams):
    """The desk's inputs on this computer. The desk has several with much the same name, so each
    problem opens with the input's name and what to do repeats it."""
    found = []
    for stream in streams:
        got = meters.endpoint_volume(stream["id"])
        if stream["flow"] != meters.RECORDING or not got.get("ok"):
            continue
        name = got["name"]
        level_fix = ENDPOINT_FIX.get(OS_NAME, "").format(name=name)
        if got["muted"]:
            found.append(_problem("computer-mute", name, f"{name} is muted in {OS_NAME}, so programs "
                                  "on this computer hear nothing from it.",
                                  f"Unmute {name} in the sound settings of {OS_NAME}."))
        elif not got["fixed"] and got["db"] > meters.BOOSTED_DB:
            found.append(_problem("computer-level", name, f"{name} has {got['db']:.0f} dB added by "
                                  f"{OS_NAME}, so it can distort in your programs while the desk "
                                  "sounds fine.", level_fix))
        elif not got["fixed"] and got["db"] < meters.LOWERED_DB:
            found.append(_problem("computer-level", name, f"{name} has {-got['db']:.0f} dB taken off "
                                  f"by {OS_NAME}, so programs on this computer hear it too quietly.",
                                  level_fix))
    return found


def _driver():
    status = virtual_devices.read_status()
    if (not virtual_devices.NEEDS_DRIVER or not channels.usb_expanded()
            or (status.installed and status.running and status.enabled
                and (status.connected or not virtual_devices.SEES_BINDING))):
        return []
    return [_problem("driver", "", "USB 1 input is set to Expanded, but its extra inputs cannot "
                     f"work on this computer. {status.phrase()}",
                     "Install or start the driver, or set USB 1 input back to Standard.", MASTER)]


def computer_problems(blob, state) -> tuple:
    """`desk_problems` for this computer's side. It lists the audio devices, so it is for a page
    being opened rather than for every push."""
    unchecked: list = []
    found = _guarded(_announcements, unchecked, blob, state) + _guarded(_driver, unchecked)
    heard = meters.desk_streams()
    if heard["ok"]:
        found += _guarded(_computer_levels, unchecked, heard["streams"])
    elif heard["remote"]:
        unchecked.append(f"Not checked: the desk's levels in {OS_NAME}, which cannot be read over "
                         "Remote Desktop.")
    else:
        unchecked.append(f"Not checked: the desk's levels in {OS_NAME}, because {OS_NAME} lists no "
                         "sound inputs from the desk.")
    return found, unchecked


def _effects(blob) -> list:
    """The echo and reverb left on per channel, in words: no problem, but they explain a sound."""
    found = []
    for rec in channels.read_channels(blob):
        on = [name for name in ("echo", "reverb") if (rec.get("effects") or {}).get(name)]
        if on and rec["on_fader"]:
            found.append(f"{wording.join_and(on)} on {rec['label']}")
    return found


def run(fresh: bool = True, computer=None) -> dict:
    """The page in one reply: `overview` (the desk's state, or why it could not be read),
    `problems`, `unchecked`, `ignored` (the ids ignored on this desk) and `computer`, which a
    re-build after a push hands back so that this computer is not asked again."""
    blob, refusal = device_page.read_desk(fresh)
    if refusal:
        return {"ok": False, "overview": refusal, "problems": [], "unchecked": [], "ignored": [],
                "computer": computer}
    state = device_page.overview_of(blob)
    problems, unchecked = desk_problems(blob, state)
    try:
        state["effects"] = _effects(blob)
    except Exception as exc:
        diagnostics.event("setup_check.effects_unread", f"{type(exc).__name__}: {exc}")
    if computer is None:
        computer = computer_problems(blob, state)
    return {"ok": True, "overview": state, "problems": problems + computer[0],
            "unchecked": unchecked + computer[1], "ignored": ignored(), "computer": computer}


# ---- what the user ignores --------------------------------------------------------------------

def _all_ignored() -> dict:
    saved = settings_file.load().get(IGNORED_KEY)
    return dict(saved) if isinstance(saved, dict) else {}


def ignored() -> list:
    ids = _all_ignored().get(device_page.hardware_id())
    return list(ids) if isinstance(ids, list) else []


def _save(ids) -> dict:
    everything = _all_ignored()
    everything[device_page.hardware_id()] = ids
    settings_file.update(**{IGNORED_KEY: everything})
    return {"ok": True, "ignored": ids}


def action_ignore(problem_id: str) -> dict:
    """Leave this problem out of the list on this desk until `action_bring_back`."""
    ids = ignored()
    return _save(ids if problem_id in ids else ids + [problem_id])


def action_bring_back() -> dict:
    return _save([])
