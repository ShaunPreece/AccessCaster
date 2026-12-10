"""Linux's `wave_player`, on the PulseAudio simple API (`libpulse-simple.so.0`) through ctypes.
PipeWire serves the PulseAudio protocol through pipewire-pulse, so it adds nothing to install.

A device is a sink's node name, or None for the default output, the one the screen reader speaks
on. "Open" is one playback stream, which is what the system lists as AccessCaster while it lasts.
The simple API takes no property list, so the stream carries the application's name but not the
`application.id` that `linux.pulse` gives the meters. The library is loaded on the first open,
never at import.

Every call into the simple API blocks, so a clip is written in chunks of CHUNK_MS into a stream
whose buffer holds BUFFER_MS: each write waits for room, which keeps the writer about BUFFER_MS
ahead of what is heard, and a cut-off between chunks discards what is buffered with
`pa_simple_flush`. The last BUFFER_MS of a clip is played out with `pa_simple_drain`, which no
signal interrupts.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import POINTER, Structure, byref, c_char_p, c_int, c_uint8, c_uint32, c_void_p

CLOSE_AFTER_S = 15
DEFAULT_DEVICE = None

APP_NAME = "AccessCaster"
STREAM_NAME = "Announcer cues"
LIBRARY = "libpulse-simple.so.0"

CHUNK_MS = 20
BUFFER_MS = 80

_STREAM_PLAYBACK = 1
_SAMPLE_S16NE = 3 if sys.byteorder == "little" else 4     # PA_SAMPLE_S16LE or ..BE
_DEFAULT = 0xFFFFFFFF                                       # (uint32_t) -1: the server's choice


class _SampleSpec(Structure):
    _fields_ = [("format", c_int), ("rate", c_uint32), ("channels", c_uint8)]


class _BufferAttr(Structure):
    _fields_ = [("maxlength", c_uint32), ("tlength", c_uint32), ("prebuf", c_uint32),
                ("minreq", c_uint32), ("fragsize", c_uint32)]


_PROTOTYPES = {
    "pa_simple_new": (c_void_p, [c_char_p, c_char_p, c_int, c_char_p, c_char_p,
                                 POINTER(_SampleSpec), c_void_p, POINTER(_BufferAttr),
                                 POINTER(c_int)]),
    "pa_simple_write": (c_int, [c_void_p, c_void_p, ctypes.c_size_t, POINTER(c_int)]),
    "pa_simple_drain": (c_int, [c_void_p, POINTER(c_int)]),
    "pa_simple_flush": (c_int, [c_void_p, POINTER(c_int)]),
    "pa_simple_free": (None, [c_void_p]),
    "pa_strerror": (c_char_p, [c_int]),
}

_loaded = None
_load_lock = threading.Lock()


def library():
    """libpulse-simple with its prototypes declared, loaded once. Raises OSError when it is
    missing."""
    global _loaded
    with _load_lock:
        if _loaded is None:
            try:
                lib = ctypes.CDLL(LIBRARY)
            except OSError as exc:
                raise OSError("The PulseAudio client library, libpulse-simple, is not installed, "
                              "so AccessCaster's tones cannot play.") from exc
            for name, (restype, argtypes) in _PROTOTYPES.items():
                func = getattr(lib, name)
                func.restype, func.argtypes = restype, argtypes
            _loaded = lib
        return _loaded


class Signal:
    def __init__(self):
        self._event = threading.Event()

    def set(self):
        self._event.set()

    def clear(self):
        self._event.clear()

    def close(self):
        pass

    def is_set(self):
        return self._event.is_set()


class Player:
    """Plays one clip at a time, on the calling thread."""

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        self._chunk = sample_rate * CHUNK_MS // 1000 * 2
        self._lib = None
        self._stream = None
        self._last_played = 0.0

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    def play(self, pcm: bytes, device=DEFAULT_DEVICE, cancel: Signal | None = None,
             min_ms: int = 0) -> bool:
        if not pcm:
            return True
        self._open(device)
        cut_from = time.monotonic() + min_ms / 1000
        try:
            for start in range(0, len(pcm), self._chunk):
                if cancel is not None and cancel.is_set() and time.monotonic() >= cut_from:
                    self._call("pa_simple_flush", "The sound device would not stop")
                    self._last_played = time.monotonic()
                    return False
                part = pcm[start:start + self._chunk]
                self._call("pa_simple_write", "The sound device stopped playing", part,
                           len(part))
            self._call("pa_simple_drain", "The sound device stopped playing")
        except OSError:
            self.close()
            raise
        self._last_played = time.monotonic()
        return True

    def idle(self) -> None:
        """Close the stream if it has been quiet for CLOSE_AFTER_S."""
        if self._stream is not None and time.monotonic() - self._last_played >= CLOSE_AFTER_S:
            self.close()

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream:
            self._lib.pa_simple_free(stream)

    def _open(self, device) -> None:
        if self._stream is not None:
            return
        lib = self._lib = library()
        spec = _SampleSpec(_SAMPLE_S16NE, self.sample_rate, 1)
        buffered = self.sample_rate * BUFFER_MS // 1000 * 2
        attr = _BufferAttr(_DEFAULT, buffered, _DEFAULT, _DEFAULT, _DEFAULT)
        error = c_int(0)
        stream = lib.pa_simple_new(None, APP_NAME.encode(), _STREAM_PLAYBACK,
                                   device.encode() if device else None, STREAM_NAME.encode(),
                                   byref(spec), None, byref(attr), byref(error))
        if not stream:
            raise OSError(f"The sound device would not open: {self._words(error.value)}.")
        self._stream = stream
        self._last_played = time.monotonic()

    def _call(self, name: str, what: str, *args) -> None:
        error = c_int(0)
        if getattr(self._lib, name)(self._stream, *args, byref(error)) < 0:
            raise OSError(f"{what}: {self._words(error.value)}.")

    def _words(self, code: int) -> str:
        return (self._lib.pa_strerror(code) or b"unknown error").decode("utf-8", "replace")
