"""
AccessCaster - the Channels page's app side: every processing-capable strip the desk exposes (on
the Pro II the four mics, BT, USB 1, Chat, USB 2 and the SMART pads bus), read and written.

One adaptive panel per channel, mirroring the RODE app: mic channels add gain, phantom, polarity,
mic type and effects; line channels have Level and processing. Nodes are resolved per channel from
the connected desk (`channels.proc_key`). The desk side is channels.py; the mute and solo are
mute_solo.py.
"""

from __future__ import annotations

import announcer
import channel_names
import channels
import desk_access
import devices
import diagnostics
import mic_presets
import network
import pan_link
import rcp_read
import wording
from desk_labels import (
    EFFECT_SPOKEN,
    MODULE_TOGGLE_LABEL,
    PROCESSING_CONTROLS,
    PROCESSING_MODULES,
    PROCESSING_SPOKEN,
    processing_words,
)

_PROCESSING_CONTROL_BY_PROP = {c["prop"]: c for g in PROCESSING_CONTROLS for c in g["controls"]}


def _not_a_mic(channel) -> dict | None:
    """The refusal for a name that is not a mic channel on this desk, or None."""
    if channels.is_mic_channel(channel):
        return None
    return {"ok": False, "message": f"{channel} is not a mic channel on this desk."}


def action_set_channel_name(channel: str, name: str) -> dict:
    """Give `channel` (a channel key) a name of the user's own, or "" to go back to RODE's
    (`channel_names`). Refused with no desk connected, since a name is kept for one desk, and for a
    name another channel already answers to, which would make two channels sound alike."""
    rode = devices.get_rode_device()
    entry = next((c for c in rode.every_ui_channel if c["name"] == channel), None)
    if entry is None:
        return {"ok": False, "message": f"{channel} is not a channel on this desk."}
    serial = devices.active_serial()
    if not serial:
        return {"ok": False, "message": "Connect the desk first: a channel's name is kept for "
                                        "one desk."}
    rode_name = channel_names.rode_short(entry["label"])
    name = channel_names.tidy(name)
    if name.casefold() == rode_name.casefold():
        name = ""
    if len(name) > channel_names.MAX_LENGTH:
        return {"ok": False, "message": f"A name can be up to {channel_names.MAX_LENGTH} "
                                        f"characters long."}
    names = channel_names.names_for(serial)
    if name == names.get(channel, ""):
        return {"ok": True, "name": name,
                "message": (f"{rode_name} is already called {name}." if name
                            else f"{rode_name} already has RODE's name.")}
    taken = {channel_names.rode_short(c["label"]).casefold()
             for c in rode.every_ui_channel if c["name"] != channel}
    taken |= {other.casefold() for key, other in names.items() if key != channel}
    if name.casefold() in taken:
        return {"ok": False, "message": f"Another channel is already called {name}."}
    channel_names.set_name(serial, channel, name)
    return {"ok": True, "name": name,
            "message": (f"{rode_name} is now called {name}." if name
                        else f"{rode_name} has RODE's name again.")}


def action_set_gain(channel: str, db: int) -> dict:
    refusal = _not_a_mic(channel)
    if refusal:
        return refusal
    if db < channels.GAIN_MIN_DB or db > channels.GAIN_MAX_DB:
        return {"ok": False, "message": f"Gain must be between {channels.GAIN_MIN_DB} and "
                                        f"{channels.GAIN_MAX_DB} dB."}
    with desk_access.hid_lock:
        channels.set_mic_gain(channel, db)
    announcer.mark_self_gain(channel)           # the desk echoes this; the UI already reports it
    return {"ok": True, "message": f"{channels.ui_label(channel)} gain set to {db} dB."}


def action_set_phantom(channel: str, on: bool) -> dict:
    refusal = _not_a_mic(channel)
    if refusal:
        return refusal
    with desk_access.hid_lock:
        channels.set_phantom(channel, on)
    return {"ok": True,
            "message": f"{channels.ui_label(channel)} 48V phantom power turned "
                       f"{'on' if on else 'off'}."}


def action_set_polarity(channel: str, on: bool) -> dict:
    refusal = _not_a_mic(channel)
    if refusal:
        return refusal
    with desk_access.hid_lock:
        channels.set_polarity(channel, on)
    return {"ok": True,
            "message": f"{channels.ui_label(channel)} polarity {'inverted' if on else 'normal'}."}


def _mic_processing_snapshot(channel: str) -> dict:
    """{param/module name: value} for one mic channel's strip, off one dump, as the Channels page
    shows it.

    Deliberately the SAME reader the page uses (channels.read_channels), so a before/after diff here
    can never disagree with what the user is looking at."""
    try:
        recs = channels.read_channels()
    except Exception as exc:
        diagnostics.event("device.read_failed", "processing snapshot", error=str(exc))
        return {}
    rec = next((r for r in recs if r.get("name") == channel), None)
    if rec is None:
        return {}
    out = dict(rec.get("params") or {})
    out.update(rec.get("modules") or {})
    return out


def action_set_mic_type(channel: str, type_value: int) -> dict:
    """Set a mic's voicing, AND SAY WHAT IT DID TO THE GAIN AND THE PROCESSING CHAIN.

    CHOOSING A VOICING SETS THAT VOICING'S OWN DEFAULT GAIN - the desk does it, not us (measured:
    Dynamic 45, Condenser 25, PodMic 50, Broadcaster 27, Procaster 50, NT1 30, NT1-A 31, RE20 51,
    SM7B 55; Line-in and Instrument leave it alone).
    Without the read-back below, the gain control keeps showing the OLD number and nothing is
    announced, so a screen-reader user is told the voicing changed and never learns their preamp
    moved by up to 30 dB. Costs one dump on a deliberate, rare action.

    IT ALSO REPLACES THE WHOLE PROCESSING CHAIN on a Pro II - 13 params measured (Depth, Sparkle,
    Punch, compressor threshold + gain, de-esser, gate threshold + range, all three EQ gains, both
    Aphex) - and writing the old type back does NOT undo it. A Duo mic moves the gain only. None of
    it is undone here on purpose: the voicing's own chain is what the user asked for by naming their
    microphone, and it is what the desk and the RODE app both do. What must not happen is saying
    nothing, which leaves a screen-reader user with a panel full of stale numbers and no idea their
    compressor moved. So it is COUNTED and ANNOUNCED, exactly as the gain is, and the window re-reads
    the panel on success."""
    refusal = _not_a_mic(channel)
    if refusal:
        return refusal
    # ALL THREE READS INSIDE THE LOCK, like every other read that has to line up with a write of
    # ours: the readers do not take the HID lock themselves, the caller does. The first is adopted
    # by the desk model, which is where the gain before the change comes from.
    with desk_access.hid_lock:
        proc_before = _mic_processing_snapshot(channel)
        was = channels.mic_gain_known(channel)
        channels.set_mic_type(channel, type_value)
        gain, _proc = channels.mic_gain_and_processing(channel)
        proc_after = _mic_processing_snapshot(channel)
    name = channels.MIC_TYPE.get(type_value, f"type {type_value}")
    msg = f"{channels.ui_label(channel)} input type set to {name}."
    if gain is not None and gain != was:
        msg += f" The desk moved the gain to {gain} dB for this microphone."
    moved = sorted(k for k, v in proc_after.items()
                   if k in proc_before and proc_before[k] != v)
    if moved:
        msg += (f" The desk also replaced this channel's processing with the {name} voicing: "
                f"{wording.count(len(moved), 'setting')} changed, so anything you had "
                f"set here by hand is gone.")
    return {"ok": True, "message": msg, "gain_db": gain}


def action_get_channels(percent: bool = True) -> dict:
    """Read every UI channel's full adaptive state (one model dump). Params are 0-100 percent ints,
    or with `percent` False the desk's own 0..1 floats, which `mic_presets.preset_now` can compare again
    after a pushed change (a whole percent is as coarse as its tolerance)."""
    try:
        with desk_access.hid_lock:
            # ONE DUMP FOR BOTH. The wireless-mic slots ride the same read as the channels so the
            # "Mute the wireless mic" switches can be made unavailable when the unit reports no
            # transmitter, without a second trip to the desk for a fact we already have in hand.
            blob = rcp_read.read_model_stable()
    except Exception as exc:
        return {"ok": False, "message": f"Could not read channels from the device: {exc}"}
    return channels_reply(blob, percent)


def channels_reply(blob: bytes, percent: bool) -> dict:
    """`action_get_channels`' reply from a dump already in hand; the window's full read
    (`window_state`) builds on it."""
    try:
        chans = channels.read_channels(blob)
    except Exception as exc:
        return {"ok": False, "message": f"Could not read channels from the device: {exc}"}
    # Which preset each mic strip is on. BEFORE the percent conversion below, because the comparison
    # is against the preset's own normalised 0..1 values (see mic_presets.preset_now).
    names = channel_names.names_for(devices.active_serial())
    for c in chans:
        c["custom_name"] = names.get(c["name"], "")
        if c.get("kind") == "mic":
            c["preset_now"] = mic_presets.preset_now(c["name"], c)
    if percent:
        for c in chans:
            c["params"] = {p: (round(v * 100) if v is not None else None)
                           for p, v in c["params"].items()}
    return {
        "ok": True, "channels": chans, "groups": PROCESSING_CONTROLS,
        "wireless_mics": network.wireless_mics(blob),
        "modules": PROCESSING_MODULES, "mic_types": sorted([list(kv) for kv in channels.MIC_TYPE.items()]),
        "presets": mic_presets.preset_list(),
        "pan_links": pan_link.pan_links(),
        "gain_min_db": channels.GAIN_MIN_DB, "gain_max_db": channels.GAIN_MAX_DB,
        "level_min_db": channels.LEVEL_MIN_DB, "level_max_db": channels.LEVEL_MAX_DB,
        "message": "Read all channels from the device.",
    }


def action_set_channel_level(name: str, db: int) -> dict:
    """Set a channel's Level: mics use mic gain (0-76 dB); line channels use inputDigitalGain."""
    ch = channels.ui_channel(name)
    if ch is None:
        return {"ok": False, "message": f"Unknown channel: {name}."}
    if ch["kind"] == "mic":
        return action_set_gain(name, db)
    if db < channels.LEVEL_MIN_DB or db > channels.LEVEL_MAX_DB:
        return {"ok": False, "message": f"Level must be between {channels.LEVEL_MIN_DB} and "
                                        f"{channels.LEVEL_MAX_DB} dB."}
    with desk_access.hid_lock:
        channels.set_channel_level(name, db)
    announcer.mark_self_gain(name)              # line strips push inputDigitalGain back at us
    return {"ok": True, "message": f"{ch['label']} level set to {db} dB."}


def action_set_processing_enabled(name: str, on: bool) -> dict:
    """Master per-channel processing on/off (the 'Processing' toggle)."""
    ch = channels.ui_channel(name)
    if ch is None:
        return {"ok": False, "message": f"Unknown channel: {name}."}
    if ch["kind"] == "bus":
        # Its strip takes the write and reads it back, and none of it reaches the audio.
        return {"ok": False, "message": f"{ch['label']} has no processing to switch."}
    with desk_access.hid_lock:
        channels.set_processing_enabled(name, on)
    return {"ok": True,
            "message": f"{ch['label']} processing turned {'on' if on else 'off'}."}


def action_set_channel_advanced(name: str, on: bool) -> dict:
    """Switch a channel between ADVANCED processing (the modules and their parameters) and SIMPLE
    (the three tone-shaping controls only). channelAdvancedProcessing, per fader strip.

    Worth knowing, and why the message says so: in SIMPLE mode the unit DERIVES most of the chain
    from Depth/Sparkle/Punch, so the module parameters below can be recomputed from those three. The
    RODE app clears them outright when you leave advanced mode; we do not touch them, so switching
    back and forth here is non-destructive."""
    ch = channels.ui_channel(name)
    if ch is None:
        return {"ok": False, "message": f"Unknown channel: {name}."}
    try:
        with desk_access.hid_lock:
            channels.set_channel_advanced(name, on)
    except Exception as exc:
        return {"ok": False, "message": f"Could not change the processing mode: {exc}"}
    return {"ok": True,
            "message": (f"{ch['label']} set to advanced processing; the modules and their "
                        f"parameters are in charge." if on else
                        f"{ch['label']} set to simple processing; the desk works the chain out "
                        f"from Depth, Sparkle and Punch.")}


def action_set_channel_module(name: str, module: str, on: bool) -> dict:
    """Enable/disable one processing module (hpf/eq/compressor/noiseGate/deesser/aphex/pan)."""
    ch = channels.ui_channel(name)
    if ch is None:
        return {"ok": False, "message": f"Unknown channel: {name}."}
    try:
        with desk_access.hid_lock:
            channels.set_processing_module(name, module, on)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True,
            "message": (f"{ch['label']} {MODULE_TOGGLE_LABEL.get(module, module)} turned "
                        f"{'on' if on else 'off'}.")}


def action_set_channel_effect(name: str, effect: str, on: bool) -> dict:
    """Toggle a mic channel's always-on effect (echo / reverb). Mic channels only (the app shows
    Echo/Reverb only on mics)."""
    ch = channels.ui_channel(name)
    if ch is None or ch["kind"] != "mic":
        return {"ok": False, "message": "Echo and reverb are available on mic channels only."}
    try:
        with desk_access.hid_lock:
            channels.set_channel_effect(name, effect, on)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"{ch['label']} {effect} turned {'on' if on else 'off'}."}


def action_set_channel_effect_param(name: str, param: str, value01: float) -> dict:
    """Set one channel-effect param (echo*/reverb*) on a mic channel. value01 is 0.0..1.0, written
    as a float64 on the strip's EFFECTS_PARAMETERS node."""
    ch = channels.ui_channel(name)
    if ch is None or ch["kind"] != "mic":
        return {"ok": False, "message": "Echo and reverb are available on mic channels only."}
    try:
        v = max(0.0, min(1.0, float(value01)))
        with desk_access.hid_lock:
            channels.set_channel_effect_param(name, param, v)
    except (ValueError, TypeError) as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"{ch['label']} {EFFECT_SPOKEN[param]} set to "
                                  f"{wording.percent(v)} percent."}


def action_set_channel_param(name: str, prop: str, value01: float) -> dict:
    """Set one processing parameter (0..1 normalised) on any UI channel."""
    ch = channels.ui_channel(name)
    if ch is None:
        return {"ok": False, "message": f"Unknown channel: {name}."}
    if prop not in _PROCESSING_CONTROL_BY_PROP:
        return {"ok": False, "message": f"Unknown processing control: {prop}."}
    try:
        v = max(0.0, min(1.0, float(value01)))
    except (TypeError, ValueError):
        return {"ok": False, "message": "Value must be a number from 0 to 1."}
    with desk_access.hid_lock:
        channels.set_channel_processing(name, prop, v)
    return {"ok": True,
            "message": f"{ch['label']} {PROCESSING_SPOKEN[prop].lower()} set to "
                       f"{processing_words(prop, v)}."}
