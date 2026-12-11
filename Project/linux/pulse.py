"""The PulseAudio client library (`libpulse.so.0`) through ctypes: as much of it as `linux.meters`
needs. PipeWire serves the PulseAudio protocol through pipewire-pulse, which depends on this
library, so it adds nothing to install.

A `Connection` owns a plain `pa_mainloop` and its context, and only its owner's thread drives it.
So every callback runs on that thread, inside a libpulse call made from Python, and no thread of
the library's own ever calls into Python. Every wait has a deadline. The library is loaded on the
first `Connection`, never at import.

`introspect.h` only ever appends fields to its info structs, and they are only ever read through
the library's pointer, so `_SinkInfo` and `_SourceInfo` declare the leading fields this needs.
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import (POINTER, Structure, byref, c_char_p, c_double, c_float, c_int, c_size_t,
                    c_uint8, c_uint32, c_uint64, c_void_p)

from linux import APP_ID

APP_NAME = "AccessCaster"
LIBRARY = "libpulse.so.0"

# The longest any one exchange with the server may take before it counts as failed.
TIMEOUT_S = 3.0
# The most `pump` dispatches in one call, so a flood of events cannot hold the caller.
PUMP_PASSES = 32

PLAYBACK, RECORDING = "playback", "recording"     # as `meters` names them

_CHANNELS_MAX = 32
_INVALID_INDEX = 0xFFFFFFFF
_SAMPLE_FLOAT32NE = 5 if sys.byteorder == "little" else 6     # PA_SAMPLE_FLOAT32LE or ..BE
_CONTEXT_NOAUTOSPAWN = 0x0001
_CONTEXT_READY, _CONTEXT_FAILED, _CONTEXT_TERMINATED = 4, 5, 6
_STREAM_CREATING, _STREAM_READY = 1, 2
_OPERATION_RUNNING = 0
_STREAM_DONT_MOVE = 0x0200
_STREAM_PEAK_DETECT = 0x0800
_STREAM_ADJUST_LATENCY = 0x2000
_STREAM_DONT_INHIBIT_AUTO_SUSPEND = 0x8000
_STATE_WORDS = {0: "running", 1: "idle", 2: "suspended"}

# The node properties `linux.meters` reads to tell which of the desk's inputs a source is.
PROPS = ("alsa.card_name", "alsa.device", "device.profile.description")


class _SampleSpec(Structure):
    _fields_ = [("format", c_int), ("rate", c_uint32), ("channels", c_uint8)]


class ChannelMap(Structure):
    _fields_ = [("channels", c_uint8), ("map", c_int * _CHANNELS_MAX)]


class _CVolume(Structure):
    _fields_ = [("channels", c_uint8), ("values", c_uint32 * _CHANNELS_MAX)]


class _BufferAttr(Structure):
    _fields_ = [("maxlength", c_uint32), ("tlength", c_uint32), ("prebuf", c_uint32),
                ("minreq", c_uint32), ("fragsize", c_uint32)]


_COMMON = [("name", c_char_p), ("index", c_uint32), ("description", c_char_p),
           ("sample_spec", _SampleSpec), ("channel_map", ChannelMap),
           ("owner_module", c_uint32), ("volume", _CVolume), ("mute", c_int)]
_TAIL = [("latency", c_uint64), ("driver", c_char_p), ("flags", c_int), ("proplist", c_void_p),
         ("configured_latency", c_uint64), ("base_volume", c_uint32), ("state", c_int)]


class _SinkInfo(Structure):
    _fields_ = _COMMON + [("monitor_source", c_uint32), ("monitor_source_name", c_char_p)] + _TAIL


class _SourceInfo(Structure):
    _fields_ = _COMMON + [("monitor_of_sink", c_uint32), ("monitor_of_sink_name", c_char_p)] + _TAIL


_SINK_INFO_CB = ctypes.CFUNCTYPE(None, c_void_p, POINTER(_SinkInfo), c_int, c_void_p)
_SOURCE_INFO_CB = ctypes.CFUNCTYPE(None, c_void_p, POINTER(_SourceInfo), c_int, c_void_p)
_SUCCESS_CB = ctypes.CFUNCTYPE(None, c_void_p, c_int, c_void_p)
_REQUEST_CB = ctypes.CFUNCTYPE(None, c_void_p, c_size_t, c_void_p)

_PROTOTYPES = {
    "pa_get_library_version": (c_char_p, []),
    "pa_strerror": (c_char_p, [c_int]),
    "pa_mainloop_new": (c_void_p, []),
    "pa_mainloop_free": (None, [c_void_p]),
    "pa_mainloop_get_api": (c_void_p, [c_void_p]),
    "pa_mainloop_prepare": (c_int, [c_void_p, c_int]),
    "pa_mainloop_poll": (c_int, [c_void_p]),
    "pa_mainloop_dispatch": (c_int, [c_void_p]),
    "pa_mainloop_iterate": (c_int, [c_void_p, c_int, c_void_p]),
    "pa_proplist_new": (c_void_p, []),
    "pa_proplist_free": (None, [c_void_p]),
    "pa_proplist_sets": (c_int, [c_void_p, c_char_p, c_char_p]),
    "pa_proplist_gets": (c_char_p, [c_void_p, c_char_p]),
    "pa_context_new_with_proplist": (c_void_p, [c_void_p, c_char_p, c_void_p]),
    "pa_context_connect": (c_int, [c_void_p, c_char_p, c_int, c_void_p]),
    "pa_context_disconnect": (None, [c_void_p]),
    "pa_context_unref": (None, [c_void_p]),
    "pa_context_get_state": (c_int, [c_void_p]),
    "pa_context_errno": (c_int, [c_void_p]),
    "pa_context_get_sink_info_list": (c_void_p, [c_void_p, _SINK_INFO_CB, c_void_p]),
    "pa_context_get_source_info_list": (c_void_p, [c_void_p, _SOURCE_INFO_CB, c_void_p]),
    "pa_context_get_sink_info_by_name": (c_void_p, [c_void_p, c_char_p, _SINK_INFO_CB, c_void_p]),
    "pa_context_get_source_info_by_name": (c_void_p, [c_void_p, c_char_p, _SOURCE_INFO_CB,
                                                      c_void_p]),
    "pa_context_set_sink_volume_by_name": (c_void_p, [c_void_p, c_char_p, POINTER(_CVolume),
                                                      _SUCCESS_CB, c_void_p]),
    "pa_context_set_source_volume_by_name": (c_void_p, [c_void_p, c_char_p, POINTER(_CVolume),
                                                        _SUCCESS_CB, c_void_p]),
    "pa_context_set_sink_mute_by_name": (c_void_p, [c_void_p, c_char_p, c_int, _SUCCESS_CB,
                                                    c_void_p]),
    "pa_context_set_source_mute_by_name": (c_void_p, [c_void_p, c_char_p, c_int, _SUCCESS_CB,
                                                      c_void_p]),
    "pa_operation_get_state": (c_int, [c_void_p]),
    "pa_operation_cancel": (None, [c_void_p]),
    "pa_operation_unref": (None, [c_void_p]),
    "pa_stream_new_with_proplist": (c_void_p, [c_void_p, c_char_p, POINTER(_SampleSpec),
                                               POINTER(ChannelMap), c_void_p]),
    "pa_stream_connect_record": (c_int, [c_void_p, c_char_p, POINTER(_BufferAttr), c_int]),
    "pa_stream_set_read_callback": (None, [c_void_p, _REQUEST_CB, c_void_p]),
    "pa_stream_get_state": (c_int, [c_void_p]),
    "pa_stream_get_device_name": (c_char_p, [c_void_p]),
    "pa_stream_readable_size": (c_size_t, [c_void_p]),
    "pa_stream_peek": (c_int, [c_void_p, POINTER(c_void_p), POINTER(c_size_t)]),
    "pa_stream_drop": (c_int, [c_void_p]),
    "pa_stream_disconnect": (c_int, [c_void_p]),
    "pa_stream_unref": (None, [c_void_p]),
    "pa_cvolume_max": (c_uint32, [POINTER(_CVolume)]),
    "pa_cvolume_scale": (POINTER(_CVolume), [POINTER(_CVolume), c_uint32]),
    "pa_sw_volume_to_dB": (c_double, [c_uint32]),
    "pa_sw_volume_from_dB": (c_uint32, [c_double]),
}

_loaded = None


def library():
    """libpulse with its prototypes declared, loaded once. Raises OSError when it is missing."""
    global _loaded
    if _loaded is None:
        try:
            lib = ctypes.CDLL(LIBRARY)
        except OSError as exc:
            raise OSError("The PulseAudio client library, libpulse, is not installed, so the "
                          "level meters cannot reach the system's audio.") from exc
        for name, (restype, argtypes) in _PROTOTYPES.items():
            func = getattr(lib, name)
            func.restype, func.argtypes = restype, argtypes
        _loaded = lib
    return _loaded


def _text(raw) -> str:
    return raw.decode("utf-8", "replace") if raw else ""


# The finite floor libpulse itself uses for minus infinity where the platform has none
# (`PA_DECIBEL_MININFTY` in `volume.h`).
SILENT_DB = -200.0


def volume_db(lib, volume: _CVolume) -> float:
    """The loudest channel's software volume in dB. A silent volume is libpulse's minus infinity,
    reported as `SILENT_DB`, so a level can always be spoken and compared as a number."""
    return max(SILENT_DB, float(lib.pa_sw_volume_to_dB(lib.pa_cvolume_max(byref(volume)))))


class Node:
    """One sink or source as listed, copied out of the library's struct before the callback
    returns, since the struct is freed after it."""

    def __init__(self, lib, flow: str, info):
        self.flow = flow
        self.name = _text(info.name)
        self.description = _text(info.description)
        self.state = _STATE_WORDS.get(info.state, f"unknown ({info.state})")
        self.channels = int(info.sample_spec.channels)
        self.channel_map = ChannelMap.from_buffer_copy(info.channel_map)
        self.volume = _CVolume.from_buffer_copy(info.volume)
        self.volume_db = volume_db(lib, info.volume)
        self.muted = bool(info.mute)
        self.monitor_source = (_text(info.monitor_source_name) if flow == PLAYBACK else "")
        self.is_monitor = flow == RECORDING and info.monitor_of_sink != _INVALID_INDEX
        self.props = {}
        if info.proplist:
            for key in PROPS:
                value = lib.pa_proplist_gets(info.proplist, key.encode())
                if value is not None:
                    self.props[key] = _text(value)


def chunk_peak(address: int, nbytes: int) -> float:
    """The largest absolute float32 sample in `nbytes` at `address`."""
    count = nbytes // 4
    if not count:
        return 0.0
    return max(abs(v) for v in (c_float * count).from_address(address))


class PeakStream:
    """A peak-detect record stream on one source: the server reduces the audio to each channel's
    absolute peak, `rate` times a second, and only those peaks reach the app. Made through
    `Connection.peak_stream`, and dispatched by that connection's `pump`."""

    def __init__(self, conn: "Connection", target: str, channels: int, channel_map: ChannelMap,
                 rate: int, passive: bool):
        lib = self._lib = conn._lib
        self._conn = conn
        self._s = None
        self._pending = 0.0
        self.fault = ""
        spec = _SampleSpec(_SAMPLE_FLOAT32NE, rate, channels)
        props = _proplist(lib, {"node.dont-fallback": "true"})
        try:
            self._s = lib.pa_stream_new_with_proplist(conn._ctx, b"Level meter", byref(spec),
                                                      byref(channel_map), props)
        finally:
            lib.pa_proplist_free(props)
        if not self._s:
            raise conn.error("Could not make a level meter stream")
        self._on_read = _REQUEST_CB(self._readable)      # kept: the library holds only a pointer
        try:
            self._connect(target, channels, passive)
        except Exception:
            self.close()
            raise

    def _connect(self, target: str, channels: int, passive: bool) -> None:
        lib, conn = self._lib, self._conn
        lib.pa_stream_set_read_callback(self._s, self._on_read, None)
        # One frame per fragment, so a peak arrives as soon as it is made; at this rate the latency
        # that asks for stays longer than the graph's quantum, so the graph is not re-clocked.
        attr = _BufferAttr(0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 4 * channels)
        flags = _STREAM_PEAK_DETECT | _STREAM_ADJUST_LATENCY | _STREAM_DONT_MOVE
        if passive:
            flags |= _STREAM_DONT_INHIBIT_AUTO_SUSPEND
        if lib.pa_stream_connect_record(self._s, target.encode(), byref(attr), flags) < 0:
            raise conn.error("Could not start the level meter")
        conn.wait(lambda: lib.pa_stream_get_state(self._s) != _STREAM_CREATING)
        if lib.pa_stream_get_state(self._s) != _STREAM_READY:
            raise conn.error("Could not start the level meter")

    def _readable(self, _stream, _nbytes, _user):
        # Runs inside the connection's mainloop; an exception must not escape into C.
        try:
            lib, s = self._lib, self._s
            data, size = c_void_p(), c_size_t()
            for _ in range(PUMP_PASSES):
                if lib.pa_stream_peek(s, byref(data), byref(size)) < 0 or not size.value:
                    break
                if data.value:                                   # NULL with a length is a hole
                    self._pending = max(self._pending, chunk_peak(data.value, size.value))
                lib.pa_stream_drop(s)
        except Exception as exc:
            self.fault = str(exc)

    def device_name(self) -> str:
        """The source the server actually connected the stream to."""
        return _text(self._lib.pa_stream_get_device_name(self._s))

    def alive(self) -> bool:
        return (not self.fault and self._s is not None
                and self._lib.pa_stream_get_state(self._s) == _STREAM_READY)

    def take(self) -> float:
        """The largest peak since the last call, and start again from nothing."""
        value, self._pending = self._pending, 0.0
        return value

    def close(self) -> None:
        s, self._s = self._s, None
        if s:
            self._lib.pa_stream_set_read_callback(s, _REQUEST_CB(), None)
            self._lib.pa_stream_disconnect(s)
            self._lib.pa_stream_unref(s)


def _proplist(lib, values: dict):
    props = lib.pa_proplist_new()
    for key, value in values.items():
        lib.pa_proplist_sets(props, key.encode(), value.encode())
    return props


class Connection:
    """One connection to the audio server, with its own mainloop. Raises OSError when the server
    cannot be reached; never starts one (`PA_CONTEXT_NOAUTOSPAWN`)."""

    def __init__(self):
        lib = self._lib = library()
        self._loop = self._ctx = None
        self._streams = []
        self._loop = lib.pa_mainloop_new()
        if not self._loop:
            raise OSError("Could not start talking to the system's audio.")
        try:
            props = _proplist(lib, {"application.name": APP_NAME, "application.id": APP_ID})
            try:
                self._ctx = lib.pa_context_new_with_proplist(lib.pa_mainloop_get_api(self._loop),
                                                             APP_NAME.encode(), props)
            finally:
                lib.pa_proplist_free(props)
            if not self._ctx:
                raise OSError("Could not start talking to the system's audio.")
            if lib.pa_context_connect(self._ctx, None, _CONTEXT_NOAUTOSPAWN, None) < 0:
                raise self.error("Could not reach the system's audio")
            self.wait(lambda: lib.pa_context_get_state(self._ctx) == _CONTEXT_READY)
        except Exception:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def error(self, what: str) -> OSError:
        lib = self._lib
        return OSError(f"{what}: {_text(lib.pa_strerror(lib.pa_context_errno(self._ctx)))}.")

    def _check(self) -> None:
        if self._lib.pa_context_get_state(self._ctx) in (_CONTEXT_FAILED, _CONTEXT_TERMINATED):
            raise self.error("The connection to the system's audio failed")

    def wait(self, done) -> None:
        """Run the mainloop until `done()` is true. Raises when the connection fails, or after
        `TIMEOUT_S`."""
        lib = self._lib
        deadline = time.monotonic() + TIMEOUT_S
        while True:
            self._check()
            if done():
                return
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("The system's audio did not answer in time.")
            if (lib.pa_mainloop_prepare(self._loop, int(left * 1_000_000)) < 0
                    or lib.pa_mainloop_poll(self._loop) < 0
                    or lib.pa_mainloop_dispatch(self._loop) < 0):
                raise self.error("The connection to the system's audio failed")

    def pump(self) -> None:
        """Dispatch whatever has arrived, without waiting. Raises once the connection has failed."""
        for _ in range(PUMP_PASSES):
            if self._lib.pa_mainloop_iterate(self._loop, 0, None) <= 0:
                break
        self._check()

    def _run(self, op) -> None:
        lib = self._lib
        if not op:
            raise self.error("The system's audio refused the request")
        try:
            self.wait(lambda: lib.pa_operation_get_state(op) != _OPERATION_RUNNING)
        finally:
            if lib.pa_operation_get_state(op) == _OPERATION_RUNNING:
                lib.pa_operation_cancel(op)
            lib.pa_operation_unref(op)

    def nodes(self) -> list:
        """Every sink and every source that is not a sink's monitor, as `Node`s."""
        lib, found = self._lib, []

        def collect(flow):
            def callback(_ctx, info, eol, _user):
                if eol == 0 and info:
                    try:
                        found.append(Node(lib, flow, info.contents))
                    except Exception:
                        pass                     # one unreadable node is left out, not the list
            return callback

        sinks, sources = _SINK_INFO_CB(collect(PLAYBACK)), _SOURCE_INFO_CB(collect(RECORDING))
        self._run(lib.pa_context_get_sink_info_list(self._ctx, sinks, None))
        self._run(lib.pa_context_get_source_info_list(self._ctx, sources, None))
        return [n for n in found if not n.is_monitor]

    def info(self, flow: str, name: str) -> Node:
        """One sink or source by its node name. Raises OSError when it is not there."""
        lib, found = self._lib, []

        def callback(_ctx, info, eol, _user):
            if eol == 0 and info:
                try:
                    found.append(Node(lib, flow, info.contents))
                except Exception:
                    pass

        if flow == PLAYBACK:
            cb = _SINK_INFO_CB(callback)
            op = lib.pa_context_get_sink_info_by_name(self._ctx, name.encode(), cb, None)
        else:
            cb = _SOURCE_INFO_CB(callback)
            op = lib.pa_context_get_source_info_by_name(self._ctx, name.encode(), cb, None)
        self._run(op)
        if not found:
            raise OSError("That audio device is no longer available.")
        return found[0]

    def _set(self, op, done: list) -> None:
        self._run(op)
        if not done or not done[0]:
            raise self.error("The system's audio refused the change")

    def set_mute(self, flow: str, name: str, muted: bool) -> None:
        lib, done = self._lib, []
        cb = _SUCCESS_CB(lambda _ctx, ok, _user: done.append(ok))
        setter = (lib.pa_context_set_sink_mute_by_name if flow == PLAYBACK
                  else lib.pa_context_set_source_mute_by_name)
        self._set(setter(self._ctx, name.encode(), 1 if muted else 0, cb, None), done)

    def set_volume_db(self, flow: str, name: str, db: float) -> None:
        """Set the loudest channel to `db`, keeping the balance between channels, as the level
        is read (`volume_db`)."""
        lib, done = self._lib, []
        volume = self.info(flow, name).volume
        lib.pa_cvolume_scale(byref(volume), lib.pa_sw_volume_from_dB(float(db)))
        cb = _SUCCESS_CB(lambda _ctx, ok, _user: done.append(ok))
        setter = (lib.pa_context_set_sink_volume_by_name if flow == PLAYBACK
                  else lib.pa_context_set_source_volume_by_name)
        self._set(setter(self._ctx, name.encode(), byref(volume), cb, None), done)

    def peak_stream(self, target: str, channels: int, channel_map: ChannelMap, rate: int,
                    passive: bool) -> PeakStream:
        """A `PeakStream` on the source `target`. `passive` leaves the source free to suspend, for a
        sink's monitor; otherwise the stream starts the source."""
        stream = PeakStream(self, target, channels, channel_map, rate, passive)
        self._streams.append(stream)
        return stream

    def close(self) -> None:
        lib = self._lib
        for stream in self._streams:
            stream.close()
        self._streams = []
        ctx, self._ctx = self._ctx, None
        if ctx:
            lib.pa_context_disconnect(ctx)
            lib.pa_context_unref(ctx)
        loop, self._loop = self._loop, None
        if loop:
            lib.pa_mainloop_free(loop)
