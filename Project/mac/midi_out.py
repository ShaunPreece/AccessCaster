"""macOS's `midi_out`, on CoreMIDI.

A port is a CoreMIDI destination, found by its endpoint name or, failing that, by a display name
that contains it, which CoreMIDI builds from the device's name and the endpoint's. The desk's port
carries no name of its own here, so CoreMIDI names it after the device ("RODECaster Pro II"), not
"MIDI function" as Windows does. A handle is an output port of this app's one MIDI client, with the destination it
sends to. The client lives as long as the process.

A MESSAGE SENT JUST AFTER CoreMIDI's SERVER STARTS IS LOST. The server runs only while some
client exists, and the first CoreMIDI call of any kind after an idle spell starts it, taking 0.7 to
1.7 s instead of about 0.015 s. Every path here makes the client before anything else, so the start
always lands in `MIDIClientCreate`. A press sent up to 0.2 s after a slow create plays
nothing, with no error from `MIDISend` and no change on the destination to wait for; one sent 1 s
after always plays. So a slow create is followed by `_SERVER_SETTLE_S` before the client is
handed out, and `prepare` makes the client early so the app's first press never pays it.

A MIDIPacketList is packed to 4 bytes, so a packet's 64-bit timestamp starts 4 bytes in, straight
after the list's count; a timestamp of 0 means now.
"""
from __future__ import annotations

import ctypes
import struct
import threading
import time

from mac import cf

_MIDI = ctypes.CDLL("/System/Library/Frameworks/CoreMIDI.framework/CoreMIDI")
_MIDI.MIDIGetNumberOfDestinations.restype = ctypes.c_ulong
_MIDI.MIDIGetDestination.argtypes = [ctypes.c_ulong]
_MIDI.MIDIGetDestination.restype = ctypes.c_uint32
_MIDI.MIDIObjectGetStringProperty.argtypes = [ctypes.c_uint32, ctypes.c_void_p,
                                              ctypes.POINTER(ctypes.c_void_p)]
_MIDI.MIDIObjectGetStringProperty.restype = ctypes.c_int32
_MIDI.MIDIClientCreate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.POINTER(ctypes.c_uint32)]
_MIDI.MIDIClientCreate.restype = ctypes.c_int32
_MIDI.MIDIOutputPortCreate.argtypes = [ctypes.c_uint32, ctypes.c_void_p,
                                       ctypes.POINTER(ctypes.c_uint32)]
_MIDI.MIDIOutputPortCreate.restype = ctypes.c_int32
_MIDI.MIDISend.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_char_p]
_MIDI.MIDISend.restype = ctypes.c_int32
_MIDI.MIDIPortDispose.argtypes = [ctypes.c_uint32]
_MIDI.MIDIPortDispose.restype = ctypes.c_int32

_NAME = ctypes.c_void_p.in_dll(_MIDI, "kMIDIPropertyName")
_DISPLAY_NAME = ctypes.c_void_p.in_dll(_MIDI, "kMIDIPropertyDisplayName")

DESK_PORT = "RODECaster"

# A create slower than this started the server; a create against a running one is about 0.015 s.
_SERVER_STARTED_S = 0.2
_SERVER_SETTLE_S = 1.0

_client = ctypes.c_uint32(0)
_client_lock = threading.Lock()


def _property(endpoint: int, key) -> str:
    ref = ctypes.c_void_p()
    if _MIDI.MIDIObjectGetStringProperty(endpoint, key, ctypes.byref(ref)):
        return ""
    try:
        return cf.text(ref)
    finally:
        cf.release(ref)


def _destinations():
    _client_ref()       # first, so a server start is timed and settled there
    for index in range(_MIDI.MIDIGetNumberOfDestinations()):
        endpoint = _MIDI.MIDIGetDestination(index)
        if endpoint:
            yield endpoint, _property(endpoint, _NAME), _property(endpoint, _DISPLAY_NAME)


def ports() -> list:
    return [display or name for _endpoint, name, display in _destinations()]


def find(name: str):
    found = list(_destinations())
    exact = next((e for e, own, _display in found if own == name), None)
    return exact or next((e for e, _own, display in found if name in display), None)


def _client_ref() -> int:
    with _client_lock:
        if not _client.value:
            label = cf.cfstring("AccessCaster")
            started = time.monotonic()
            try:
                status = _MIDI.MIDIClientCreate(label, None, None, ctypes.byref(_client))
            finally:
                cf.release(label)
            if status:
                raise RuntimeError(f"macOS would not let AccessCaster use MIDI (error {status})")
            if time.monotonic() - started > _SERVER_STARTED_S:
                time.sleep(_SERVER_SETTLE_S)
        return _client.value


def prepare() -> None:
    _client_ref()


def open_port(name: str):
    destination = find(name)
    if destination is None:
        raise RuntimeError(f"macOS is not offering the desk's {name!r} MIDI port")
    port = ctypes.c_uint32(0)
    label = cf.cfstring("AccessCaster pads")
    try:
        status = _MIDI.MIDIOutputPortCreate(_client_ref(), label, ctypes.byref(port))
    finally:
        cf.release(label)
    if status:
        raise RuntimeError(f"could not open the desk's MIDI port (error {status})")
    return port.value, destination


def send(handle, status: int, data1: int, data2: int) -> None:
    port, destination = handle
    packets = struct.pack("<IQH3B", 1, 0, 3, status, data1, data2)
    result = _MIDI.MIDISend(port, destination, packets)
    if result:
        raise OSError(f"MIDISend returned {result}")


def close_port(handle) -> None:
    _MIDI.MIDIPortDispose(handle[0])
