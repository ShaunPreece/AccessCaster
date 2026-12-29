"""
AccessCaster - the main mix clip warning, the window's one background meter: a switch under
Announcements that says "Main mix clipping" when the desk's main recording stream reaches full
scale. Fixed thresholds, no stream to choose. Its words go through speech.say, so they follow the
announcer, recordings included. The metering itself is meters.py.

IT HOLDS A RECORDING STREAM OPEN ON THE DESK, and on Windows RODE's ASIO driver cannot open the desk
while any program holds its main input or output: it reports no inputs and no outputs. So the
warning takes the main mix and nothing else, and waits while the desk sends its channels separately,
which is how a DAW records it over ASIO.
"""

from __future__ import annotations

import threading

import diagnostics
import meters
import settings_file
import speech

# Where a clip warning fires, as a 0..1 peak: TRUE FULL SCALE. Do not lower it to catch more: this
# desk's compressor and limiter park peaks just under full scale, so -1 dB is where normal processed
# speech lives, and a warning there fires on every sentence.
CLIP_AT = 1.0


# A SUPERVISOR KEEPS IT RUNNING: the endpoint goes away whenever the desk does (a USB drop, Transfer
# Mode), the watcher's thread then ends, and the next pass opens it again.
_CLIP_RETRY_S = 10.0
_clip_watcher = None
_clip_lock = threading.Lock()
_clip_wake = threading.Event()
_clip_quit = threading.Event()
_clip_supervisor = None


def clip_warning_on() -> bool:
    return bool(settings_file.load().get("clip_warning", False))


MULTITRACK_PAUSE = ("It is paused while the desk sends each channel separately, because the main "
                    "mix is not an audio input of its own then.")


def _inputs(found: dict) -> list:
    return [s for s in found.get("streams") or [] if s.get("flow") == meters.RECORDING]


def _main_mix_stream(found: dict):
    """The desk's main mix recording endpoint, or None. Where roles come from names, the first
    recording endpoint with no role stands in when none is named the main mix; where they come from
    the hardware, nothing else is taken for it. One known to be something else never is."""
    inputs = _inputs(found)
    main = [s for s in inputs if s.get("role") == "main"]
    if _multitrack(found) and not main:
        return None
    if not main and not meters.ROLES_FROM_HARDWARE:
        main = [s for s in inputs if not s.get("role")]
    return (main or [None])[0]


def _multitrack(found: dict) -> bool:
    return any(s.get("role") == "multitrack" for s in _inputs(found))


def _clip_start() -> str:
    """Open the watcher on the main mix. Returns "" once it runs, else why it could not."""
    global _clip_watcher
    found = meters.desk_streams()
    if not found["ok"]:
        return found["reason"] or "The desk's audio is not available."
    stream = _main_mix_stream(found)
    if stream is None:
        return (MULTITRACK_PAUSE if _multitrack(found)
                else "The desk is offering no main mix recording stream.")
    w = meters.Watcher(stream["id"], speech.say, clip_at=CLIP_AT,
                       warn_silence=False, clip_sound=False, label="Main mix")
    if not w.start():
        return w.error or "The meter could not start."
    with _clip_lock:
        quitting = _clip_quit.is_set()      # the exit came while the meter was opening
        if not quitting:
            _clip_watcher = w
    if quitting:
        w.stop()
    return ""


def _clip_stop() -> None:
    global _clip_watcher
    with _clip_lock:
        w, _clip_watcher = _clip_watcher, None
    if w is not None:
        w.stop()


def _clip_supervise() -> None:
    """Keep the watcher matching the setting, retrying every `_CLIP_RETRY_S` while the desk's
    audio is away. A failure is logged once until it changes."""
    said = ""
    while not _clip_quit.is_set():
        with _clip_lock:
            running = bool(_clip_watcher and _clip_watcher.running)
        if clip_warning_on():
            if not running:
                why = _clip_start()
                if why and why != said:
                    diagnostics.event("meters.clip_watch", "could not start", reason=why)
                said = why
        elif running:
            _clip_stop()
        _clip_wake.wait(_CLIP_RETRY_S)
        _clip_wake.clear()


def start_clip_warning() -> None:
    """Start the supervisor. It opens nothing while the setting is off."""
    global _clip_supervisor
    if _clip_supervisor is None:
        _clip_supervisor = threading.Thread(target=_clip_supervise, daemon=True,
                                            name="clip-warning")
        _clip_supervisor.start()


def stop_clip_warning() -> None:
    """Stop the supervisor and close the meter, for the app's exit. The supervisor is joined
    first, so a meter it is still opening is closed too."""
    global _clip_supervisor
    _clip_quit.set()
    _clip_wake.set()
    t, _clip_supervisor = _clip_supervisor, None
    if t is not None:
        t.join(timeout=2.0)
    _clip_stop()


def action_set_clip_warning(on: bool) -> dict:
    """Turn the main mix clip warning on or off."""
    on = bool(on)
    settings_file.update(clip_warning=on)
    _clip_wake.set()
    if not on:
        return {"ok": True, "clip_warning": False, "message": "Clipping will not be announced."}
    found = meters.desk_streams()
    later = ""
    if not found["ok"]:
        later = f" It starts once the desk's audio is available: {found['reason']}"
    elif _multitrack(found) and _main_mix_stream(found) is None:
        later = f" {MULTITRACK_PAUSE}"
    return {"ok": True, "clip_warning": True,
            "message": "The main mix will be announced when it clips." + later}
