"""What the desk's settings are called: the words the window shows and the announcer speaks.

Pure data, importing nothing that touches the desk, so the window and the announcer both name a
setting from one table. A table here is ALSO the spec the window builds its controls from,
so a label changed here changes the control and the spoken change together.
"""
from __future__ import annotations

import channels
import wording

# Channel-processing controls exposed in the UI. Every parameter is a normalised 0..1 float on the
# device, the position along the knob's travel; a slider runs 0 to 100 along that same travel and
# speaks the real value (`processing_words`). The property name drives it (see
# channels.set_channel_processing / PROCESSING_PROPS). Grouped the way the RODE app's per-channel
# processing panel groups them.
PROCESSING_CONTROLS = [
    # Each band is gain, then frequency, then WIDTH (Q), so the three controls for one band sit
    # together rather than the six-then-three arrangement the property list would suggest. "Width"
    # is the label, with Q in brackets: Q is the engineer's word and width is what it does, and a
    # screen-reader user arrowing a slider needs the second one first. Q is a control at all only
    # because it is independently writable (see channels.PROCESSING_PROPS).
    {"group": "Equaliser", "controls": [
        {"prop": "eqLowGain", "label": "Low gain"},
        {"prop": "eqLowShelf", "label": "Low frequency"},
        {"prop": "eqLowQ", "label": "Low width (Q)"},
        {"prop": "eqMidGain", "label": "Mid gain"},
        {"prop": "eqMidBell", "label": "Mid frequency"},
        {"prop": "eqMidQ", "label": "Mid width (Q)"},
        {"prop": "eqHighGain", "label": "High gain"},
        {"prop": "eqHighBell", "label": "High frequency"},
        {"prop": "eqHighQ", "label": "High width (Q)"},
    ]},
    {"group": "High-pass filter", "controls": [
        {"prop": "hpfFrequency", "label": "Frequency"},
        {"prop": "hpfSlope", "label": "Slope"},
    ]},
    {"group": "Compressor", "controls": [
        {"prop": "compressorThreshold", "label": "Threshold"},
        {"prop": "compressorRatio", "label": "Ratio"},
        {"prop": "compressorAttack", "label": "Attack"},
        {"prop": "compressorRelease", "label": "Release"},
        {"prop": "compressorGain", "label": "Makeup gain"},
    ]},
    {"group": "Noise gate", "controls": [
        {"prop": "noiseGateThreshold", "label": "Threshold"},
        {"prop": "noiseGateAttack", "label": "Attack"},
        {"prop": "noiseGateHold", "label": "Hold"},
        {"prop": "noiseGateRelease", "label": "Release"},
        {"prop": "noiseGateRange", "label": "Range"},
        {"prop": "noiseGateHysteresis", "label": "Hysteresis"},
    ]},
    {"group": "De-esser", "controls": [
        {"prop": "deesserThreshold", "label": "Threshold"},
        {"prop": "deesserRatio", "label": "Ratio"},
        {"prop": "deesserAttack", "label": "Attack"},
        {"prop": "deesserRelease", "label": "Release"},
        {"prop": "deesserGain", "label": "Gain"},
        {"prop": "deesserFrequency", "label": "Frequency"},
    ]},
    {"group": "Tone shaping", "controls": [
        {"prop": "channelDepth", "label": "Depth"},
        {"prop": "channelSparkle", "label": "Sparkle"},
        {"prop": "channelPunch", "label": "Punch"},
        {"prop": "aphexBBDrive", "label": "Big bottom (bass)"},
        {"prop": "aphexAEMix", "label": "Aural exciter (air)"},
    ]},
    # A mono channel gets channelPan; a stereo one gets the two legs instead (see devices.Channel
    # .stereo), so "stereo" says which kind of channel a control is for.
    {"group": "Pan", "controls": [
        {"prop": "channelPan", "label": "Pan", "pan": True, "stereo": False},
        {"prop": "channelPanL", "label": "Left side position", "pan": True, "stereo": True},
        {"prop": "channelPanR", "label": "Right side position", "pan": True, "stereo": True},
    ]},
]
# A parameter as it is spoken: "Threshold" alone could be the compressor's, the gate's or the
# de-esser's, so the group goes in front wherever the label does not already name its module.
PROCESSING_SPOKEN = {c["prop"]: (c["label"] if g["group"] in ("Pan", "Tone shaping")
                                 else f"{g['group']} {c['label'].lower()}")
                     for g in PROCESSING_CONTROLS for c in g["controls"]}
# The two Aphex tune knobs a preset moves, which have no control of their own.
PROCESSING_SPOKEN.update({"aphexBBTune": "Big bottom tune", "aphexAETune": "Aural exciter tune"})
PAN_PROPS = frozenset(c["prop"] for g in PROCESSING_CONTROLS for c in g["controls"]
                      if c.get("pan"))

# Each processing knob's real range and curve: (low, high, curve, unit). The engine's own range
# table (rc_audio_mixer) holds the same lows, highs and defaults, and lists the "log" knobs
# separately; RODE's app displays exactly these values at every knob position read. A position x
# from 0 to 1 is:
#   "linear"  low + (high - low) * x
#   "square"  low + (high - low) * x squared, so the bottom of the travel is finer
#   "log"     low * (high / low) ** x
# A knob with no entry is spoken as a percent: the gate's range, whose unit RODE's app shows
# inconsistently and the engine's table does not give, and Depth, Sparkle and Punch, which are
# macros with no unit.
PROCESSING_UNITS = {
    "eqLowGain": (-12, 12, "linear", "dB"),
    "eqMidGain": (-12, 12, "linear", "dB"),
    "eqHighGain": (-12, 12, "linear", "dB"),
    "eqLowShelf": (20, 200, "square", "Hz"),
    "eqMidBell": (200, 2000, "square", "Hz"),
    "eqHighBell": (2000, 12000, "square", "Hz"),
    # RODE's app has no Q control, so Q's curve is the engine's range with the factory defaults
    # (0.3, 0.5, 0.3), which land on it exactly.
    "eqLowQ": (0.1, 10, "linear", "Q"),
    "eqMidQ": (0.1, 10, "linear", "Q"),
    "eqHighQ": (0.1, 10, "linear", "Q"),
    "hpfFrequency": (20, 200, "square", "Hz"),
    "hpfSlope": (6, 24, "linear", "dB/oct"),
    "compressorThreshold": (-60, 0, "linear", "dB"),
    "compressorRatio": (1.5, 4.5, "square", "ratio"),
    "compressorAttack": (0.1, 10, "log", "ms"),
    "compressorRelease": (5, 200, "log", "ms"),
    "compressorGain": (0, 9, "linear", "dB"),
    "noiseGateThreshold": (-60, 0, "linear", "dB"),
    "noiseGateAttack": (0.1, 1000, "log", "ms"),
    "noiseGateHold": (50, 2000, "log", "ms"),
    "noiseGateRelease": (50, 2000, "log", "ms"),
    "noiseGateHysteresis": (0, 100, "linear", "%"),
    "deesserThreshold": (-60, 0, "linear", "dB"),
    "deesserRatio": (1, 10, "square", "ratio"),
    "deesserAttack": (0.1, 10, "log", "ms"),
    "deesserRelease": (50, 2000, "log", "ms"),
    "deesserGain": (0, 9, "linear", "dB"),
    "deesserFrequency": (1000, 8000, "log", "Hz"),
    "aphexBBDrive": (0, 100, "linear", "%"),
    "aphexAEMix": (0, 100, "linear", "%"),
    "aphexBBTune": (60, 312, "square", "Hz"),
    "aphexAETune": (600, 5000, "square", "Hz"),
}

# How a value with a real unit is spoken, chosen on App settings, Announcements: its real value, its
# percent along the control's travel (the desk's own encoder's view), or both in either order. Set
# by `app_settings_actions`, read by `value_words`.
VALUE_SPEECH = {"units": "Real units", "percent": "Percent",
                "units_percent": "Real units then percent",
                "percent_units": "Percent then real units"}
value_speech = "units"


def value_words(real: str, position: float) -> str:
    """THE one place the speech setting is applied: `real` is the value in words with its unit,
    `position` how far along its control's travel it is, 0 to 1. Both are the one value, so
    they are joined by "or", a word rather than a comma: a screen reader set to speak punctuation
    says "comma"."""
    percent = f"{wording.percent(position)} percent"
    return {"units": real, "percent": percent, "units_percent": f"{real} or {percent}",
            "percent_units": f"{percent} or {real}"}.get(value_speech, real)


# A CHANNEL LEVEL'S GAIN: the 0 to 1 level of a fader, a virtual fader or a channel's level in an
# output mix, against decibels (RODECASTER_PROTOCOL 6.1). The curve is piecewise linear between
# these points, flat at 0 dB across the unity band, and 0 is off.
CHANNEL_LEVEL_DB = (
    (0.01, -59.0), (0.05, -54.0), (0.10, -48.0), (0.15, -36.0), (0.20, -24.0), (0.25, -21.0),
    (0.30, -18.0), (0.35, -15.0), (0.40, -12.0), (0.45, -9.0), (0.50, -6.0), (0.55, -4.5),
    (0.60, -3.0), (0.61, -2.5), (0.62, -2.0), (0.63, -1.5), (0.64, -1.0), (0.65, -0.5),
    (0.66, 0.0), (0.74, 0.0), (0.75, 0.25), (0.76, 0.5), (0.77, 0.75), (0.78, 1.0),
    (0.79, 1.25), (0.80, 1.5), (0.85, 2.25), (0.90, 3.0), (0.95, 4.5), (1.00, 6.0),
)


def channel_level_db(level: float) -> float | None:
    """A channel level's gain in dB, or None for 0, which is off."""
    x = max(0.0, min(1.0, round(float(level), 2)))
    if x <= 0:
        return None
    if x <= CHANNEL_LEVEL_DB[0][0]:
        return CHANNEL_LEVEL_DB[0][1]
    for (x0, y0), (x1, y1) in zip(CHANNEL_LEVEL_DB, CHANNEL_LEVEL_DB[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return CHANNEL_LEVEL_DB[-1][1]


def channel_level_words(level: float) -> str:
    """A channel level in words, by the speech setting: "unity" across the unity band whatever the
    setting, "fully down" at 0, otherwise its decibels and/or its percent."""
    if wording.percent(level) in wording.UNITY_PERCENT:
        return "unity"
    db = channel_level_db(level)
    if db is None:
        return value_words("fully down", 0.0)
    return value_words(unit_words(round(db, 1 if abs(db) < 10 else 0), "dB"), level)


def range_words(real: str, value: float, lo: float, hi: float) -> str:
    """`value_words` for a value on a control running from `lo` to `hi`."""
    return value_words(real, (value - lo) / (hi - lo) if hi > lo else 0.0)


def processing_value(prop: str, position: float) -> float:
    """A knob's real value at `position` (0 to 1 along its travel). Only for a knob in
    PROCESSING_UNITS."""
    low, high, curve, _unit = PROCESSING_UNITS[prop]
    x = max(0.0, min(1.0, float(position)))
    if curve == "log":
        return low * (high / low) ** x
    return low + (high - low) * (x * x if curve == "square" else x)


def _number(value: float, places: int | None = None) -> str:
    """A number as spoken: `places` decimals, or by default as many as its size needs (2 below
    10, 1 below 100, none above), with trailing zeros dropped and never "-0"."""
    if places is None:
        size = abs(value)
        places = 2 if size < 10 else 1 if size < 100 else 0
    text = f"{value:.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def unit_words(value: float, unit: str) -> str:
    """A real value with its unit in words, as a screen reader should say it: "-20 decibels",
    "3.2 to 1", "1.68 kilohertz"."""
    if unit == "dB":
        return f"{_number(value, 1)} decibels"
    if unit == "dB/oct":
        return f"{_number(value, 1)} decibels per octave"
    if unit == "ratio":
        return f"{_number(value, 1)} to 1"
    if unit == "%":
        return f"{_number(value, 0)} percent"
    if unit == "ms":
        return f"{_number(value)} milliseconds"
    if unit == "Hz":
        return (f"{_number(value / 1000)} kilohertz" if value >= 1000
                else f"{_number(value)} hertz")
    return _number(value)


def processing_words(prop: str, position: float) -> str:
    """THE one place a processing knob's value is turned into words, for the window, its replies
    and the spoken changes alike. `position` is the desk's 0 to 1."""
    if prop in PAN_PROPS:
        return pan_words(wording.percent(position))
    unit = PROCESSING_UNITS.get(prop, (None,) * 4)[3]
    if unit is None or unit == "%":
        return f"{wording.percent(position)} percent"
    return value_words(unit_words(processing_value(prop, position), unit), position)

# Module on/off toggles shown in the UI, with screen-reader labels. `prop` is the key of the
# module's state in a channel record's `modules`, which is not always `key` + "On" (pan's is
# channelPanOn).
PROCESSING_MODULES = [
    {"key": key, "label": label, "prop": channels.PROCESSING_MODULE_ON[key]}
    for key, label in (("hpf", "High-pass filter"), ("eq", "Equaliser"),
                       ("compressor", "Compressor"), ("noiseGate", "Noise gate"),
                       ("deesser", "De-esser"), ("aphex", "Aphex exciter"), ("pan", "Pan"))
]
MODULE_TOGGLE_LABEL = {m["key"]: m["label"].lower() for m in PROCESSING_MODULES}
# Every module switch by its property, the equaliser's three bands included.
MODULE_LABEL_BY_PROP = dict(
    {m["prop"]: m["label"] for m in PROCESSING_MODULES},
    eqHighOn="Equaliser high band", eqMidOn="Equaliser mid band", eqLowOn="Equaliser low band")

# Echo and reverb parameters in the order shown, with the words after the effect's name.
EFFECT_PARAMS = {
    "echo": [("echoMix", "level"), ("echoLowCut", "low cut"), ("echoHighCut", "high cut"),
             ("echoDelay", "delay"), ("echoDecay", "decay")],
    "reverb": [("reverbMix", "level"), ("reverbModel", "size"), ("reverbLowCut", "low cut"),
               ("reverbHighCut", "high cut")],
}
EFFECT_SPOKEN = {prop: f"{effect} {words}"
                 for effect, params in EFFECT_PARAMS.items() for prop, words in params}

# An output's mix types, as outputMixMinus holds them.
MAIN_MIX, MIX_MINUS, CUSTOM = 0, 1, 2
OUTPUT_MODE_LABEL = {MAIN_MIX: "Main Mix", MIX_MINUS: "Mix Minus", CUSTOM: "Custom"}

# Switches on the OUTPUT and MASTER blocks, by property.
OUTPUT_SWITCH_LABEL = {
    "outputMonAutoMute": "Monitor auto-mute",
    "outputBTAutoMute": "Bluetooth auto-mute",
    "outputMultiBypass": "Processing on the tracks sent to this computer",
    "masterCompellorOn": "Master Compellor",
    "masterDelayOn": "Master delay",
}

UNIT_SETTINGS = [
    {"prop": "outputPrefader", "label": "Listen mode", "kind": "choice",
     "choices": [[1, "Pre-fader listen"], [0, "After-fader listen"]],
     "detail": "Pre-fader hears a soloed channel whatever its fader is doing; after-fader hears "
               "it as the fader has it."},
    {"prop": "outputMonFixed", "label": "Fixed output level on the monitor output", "kind": "bool",
     "detail": "The monitor output sends a fixed level and ignores the monitor knob, for "
               "speakers with their own volume."},
    {"prop": "systemRecButtonSetting", "label": "What the record button does when pressed",
     "kind": "choice", "choices": [[0, "Press to pause"], [1, "Press to stop"]],
     "detail": "Press and hold is unaffected."},
    {"prop": "systemHapticSetting", "label": "Haptic feedback", "kind": "choice",
     "choices": [[0, "Off"], [1, "On press and hold"], [2, "Always on"]],
     "detail": "Whether the desk buzzes when you touch a control."},
    {"prop": "metering", "label": "Meter style", "kind": "choice",
     "choices": [[0, "Default"], [1, "Broadcast"]],
     "detail": "How the desk's screen draws its meters. Nothing you can hear."},
    {"prop": "screenBrightness", "label": "Screen brightness", "kind": "int",
     "min": 0, "max": 255, "step": 5,
     "detail": "0 to 255."},
    {"prop": "autoBrightness", "label": "Adjust screen brightness automatically", "kind": "bool",
     "detail": "The desk sets its screen brightness from the room's light, overriding the "
               "setting above."},
    {"prop": "screenDimAfterSeconds", "label": "Dim the screen after", "kind": "choice",
     "choices": [[0, "Never"], [30, "30 seconds"], [60, "1 minute"], [120, "2 minutes"],
                 [300, "5 minutes"], [600, "10 minutes"], [1800, "30 minutes"]],
     "detail": "With nothing touched."},
    {"prop": "activeButtonsBrightness", "label": "Button brightness when lit", "kind": "int",
     "min": 0, "max": 255, "step": 5,
     "detail": "0 to 255."},
    {"prop": "inactiveButtonsBrightness", "label": "Button brightness when not lit", "kind": "int",
     "min": 0, "max": 255, "step": 5,
     "detail": "0 to 255. Turn it down to darken the desk and keep lit buttons lit."},
    # ---- THE CLOCK. ------------------------------------------------------------------------------
    # The timezone and daylight saving are NOT offered: both store a write and leave the clock
    # alone, because the touchscreen applies them. See device_page.UNIT_SETTINGS_NOT_ON_PAGE.
    {"prop": "systemDateTime24h", "label": "24-hour clock", "kind": "bool",
     "detail": "Otherwise 12-hour with am and pm."},
    {"prop": "systemDateTimeOnHome", "label": "Show the clock on the desk's home screen",
     "kind": "bool",
     "detail": "Nothing you can hear; for a sighted co-host."},
    # ---- THE LOCKOUTS. ---------------------------------------------------------------------------
    # They are last on the page on purpose: they are the ones that can make a working desk feel
    # broken, so the wording has to say exactly what goes quiet and that this app can always undo
    # it.
    {"prop": "disableAllPhysicalButtons", "label": "Lock the desk's physical buttons", "kind": "bool",
     "detail": "The faders and touchscreen still work, and this app can switch it back off."},
    {"prop": "disableAllHeadphoneOutputs", "label": "Silence every headphone output", "kind": "bool",
     "detail": "Mixes, recording and streaming carry on. Switch it off here to get them back."},
    {"prop": "disableAllLineoutOutputs", "label": "Silence every line output", "kind": "bool",
     "detail": "Usually your studio speakers. Recording and USB are unaffected."},
]
UNIT_SETTING_BY_PROP = {s["prop"]: s for s in UNIT_SETTINGS}


def unit_setting_words(spec: dict, value) -> str:
    """A unit setting's value as the Device page names it: the choice's own words, on or off, or
    the number."""
    if spec["kind"] == "choice":
        return next((c[1] for c in spec["choices"] if int(c[0]) == int(value)), str(value))
    if spec["kind"] == "bool":
        return "on" if value else "off"
    return str(value)


def pan_offset_words(offset) -> str:
    """A pan offset, -100 to 100 with 0 the centre, in words: a bare percentage gives no
    direction. Every pan the app speaks is worded here."""
    if offset == 0:
        return "centre"
    if offset <= -100:
        return "hard left"
    if offset >= 100:
        return "hard right"
    return f"{-offset} percent left" if offset < 0 else f"{offset} percent right"


def pan_words(value) -> str:
    """A pan position, 0 to 100 with 50 the centre, in words."""
    return pan_offset_words(round((value - 50) * 2))
