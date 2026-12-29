"""Names the user gives the desk's channels, such as "Windows" for USB 1.

The desk has no property for a channel name, so a name is AccessCaster's own: it lives in
settings.json under `channel_names`, filed by the desk's USB serial and then by channel key, and
reaches the rest of the app through `named`. `devices.get_active_device` returns the device model
with every label already renamed, so each list, page and announcement names a channel the same way
without asking for it. Keys and source codes are untouched, so nothing keyed (profiles, mix
schemes, writes to the desk) ever sees a name.

A custom name never hides RODE's in a label, "Windows (USB 1)", because the desk's own screen and
RODE's app show only RODE's. The RODE half drops its own bracketed note ("USB 1 (Main Stereo)" is
"USB 1"), so a label never nests brackets. Speech can leave the RODE half out (`spoken`), which the
Announcements setting `announcer_custom_names_only` chooses.

The output that carries the same key is renamed with its channel: USB 1's output becomes
"Windows output (USB 1)", since it is the mix that goes back to the same computer.
"""
from __future__ import annotations

import re
import threading
from dataclasses import replace

import settings_file

KEY = "channel_names"
ONLY_KEY = "announcer_custom_names_only"
MAX_LENGTH = 30
_OUTPUT_SUFFIX = " output"

_lock = threading.Lock()
_names: dict | None = None      # {serial: {channel key: name}}, read on first use
_views: dict = {}               # (id(base model), names) -> the renamed model
# Whether speech leaves the RODE name out. Off by default: hearing "Windows, USB 1" the first time
# confirms which input the name is on.
only_custom = False


def _clean(raw) -> dict:
    """The stored names, keeping only well-formed entries: a hand-edited or damaged settings file
    must not put a non-string into a label."""
    out = {}
    if isinstance(raw, dict):
        for serial, names in raw.items():
            if isinstance(names, dict):
                kept = {str(k): tidy(v) for k, v in names.items()
                        if isinstance(v, str) and tidy(v)}
                if kept:
                    out[str(serial)] = kept
    return out


def tidy(name: str) -> str:
    """A name as stored: runs of whitespace made one space, trimmed."""
    return " ".join(str(name).split())


def apply_settings(changes: dict) -> None:
    """Take saved or imported names and the speech setting (`app_settings_actions.apply_settings`)."""
    global _names, only_custom
    with _lock:
        if KEY in changes:
            _names = _clean(changes[KEY])
            _views.clear()
        if ONLY_KEY in changes:
            only_custom = bool(changes[ONLY_KEY])


def action_set_only_custom(on: bool) -> dict:
    """Whether the announcer says a renamed channel by its custom name alone."""
    global only_custom
    only_custom = bool(on)
    settings_file.update(**{ONLY_KEY: only_custom})
    return {"ok": True, "custom_names_only": only_custom,
            "message": ("Renamed channels will be announced by your name for them alone."
                        if on else "Renamed channels will be announced by your name and then "
                                   "RODE's.")}


def _all() -> dict:
    global _names
    with _lock:
        if _names is None:
            _names = _clean(settings_file.load().get(KEY))
        return _names


def names_for(serial: str) -> dict:
    """{channel key: name} for the desk with USB serial `serial`; {} for none or an unknown desk."""
    return dict(_all().get(serial) or {}) if serial else {}


def set_name(serial: str, key: str, name: str) -> None:
    """Store `name` for channel `key` on desk `serial`, or clear it when `name` is empty."""
    names = names_for(serial)
    if tidy(name):
        names[key] = tidy(name)
    else:
        names.pop(key, None)
    set_all(serial, names)


def set_all(serial: str, names: dict) -> None:
    """Make `names` ({channel key: name}) the whole set for desk `serial`, as a profile restore
    does."""
    global _names
    kept = _clean({serial: names}).get(serial, {})
    with _lock:
        if _names is None:
            _names = _clean(settings_file.load().get(KEY))
        every = {s: dict(n) for s, n in _names.items()}
        if kept:
            every[serial] = kept
        else:
            every.pop(serial, None)
        _names = every
        _views.clear()
    settings_file.update(**{KEY: every})


def rode_short(label: str) -> str:
    """RODE's name without its bracketed note: "USB 1 (Main Stereo)" is "USB 1"."""
    return re.sub(r"\s*\([^()]*\)\s*$", "", label) or label


def full(name: str, rode_label: str) -> str:
    """A renamed channel's label: "Windows (USB 1)"."""
    return f"{name} ({rode_short(rode_label)})"


def _output_label(name: str, rode_label: str) -> str:
    """A renamed output's label: "Windows output (USB 1)" for RODE's "USB 1 output"."""
    return f"{name}{_OUTPUT_SUFFIX} ({rode_short(rode_label.removesuffix(_OUTPUT_SUFFIX))})"


def spoken(label: str) -> str:
    """`label` as the announcer says it: the custom name alone when the setting asks for that and
    `label` is a renamed one, otherwise `label` unchanged."""
    if not only_custom or not label.endswith(")"):
        return label
    for names in _all().values():
        for name in names.values():
            for prefix in (f"{name} (", f"{name}{_OUTPUT_SUFFIX} ("):
                if label.startswith(prefix):
                    return prefix[:-2]
    return label


def named(dev, serial: str):
    """`dev` (a `devices.DeviceModel`) with the labels of the desk `serial`'s renamed channels and
    their outputs replaced, or `dev` itself when that desk has no names. Built once per set of
    names and kept, because this runs on every `get_active_device`."""
    names = names_for(serial)
    if not names:
        return dev
    cache_key = (id(dev), tuple(sorted(names.items())))
    view = _views.get(cache_key)
    if view is None:
        view = _rename(dev, names)
        _views[cache_key] = view
    return view


def _rename(dev, names: dict):
    key_of = {c["source_code"]: c["name"] for c in dev.every_ui_channel}

    def by_key(key, label):
        return full(names[key], label) if key in names else label

    def by_code(code, label):
        return by_key(key_of.get(code), label)

    def entries(rows, field):
        return tuple(dict(r, label=by_key(r[field], r["label"])) for r in rows)

    def coded(pairs):
        return tuple((code, by_code(code, label)) for code, label in pairs)

    fader = dev.fader
    fader = replace(
        fader, assignable=coded(fader.assignable), expanded_sources=coded(fader.expanded_sources),
        expanded_relabel=coded(fader.expanded_relabel),
        stereo_pairs=tuple((code, lo, up, by_code(code, label))
                           for code, lo, up, label in fader.stereo_pairs))
    matrix = dev.matrix
    matrix = replace(
        matrix, sources=entries(matrix.sources, "key"),
        expanded_sources=entries(matrix.expanded_sources, "key"),
        expanded_relabel=coded(matrix.expanded_relabel),
        pair_sources=entries(matrix.pair_sources, "key"),
        outputs=tuple(dict(o, label=_output_label(names[o["key"]], o["label"]))
                      if o["key"] in names else o for o in matrix.outputs))
    return replace(dev, fader=fader, matrix=matrix,
                   ui_channels=entries(dev.ui_channels, "name"),
                   expanded_ui_channels=entries(dev.expanded_ui_channels, "name"))
