"""Linux's `meters`: PipeWire, through its PulseAudio server and libpulse (`linux.pulse`).

An endpoint is a sink (playback) or a source (recording), and its id is the direction and the node
name. Node names carry a slot number that changes with the desk's USB mode, so nothing stores one;
callers find the endpoint again each time.

A PEAK COMES FROM A PEAK-DETECT RECORD STREAM. The server reduces the audio to each channel's
absolute peak, `PEAK_RATE` times a second, and only those peaks reach the app. A source's stream
starts the source, which a suspended source needs before it reads anything, so `wake_failed` is
never set here: a stream that cannot start raises instead. A sink is read through its monitor,
passively, so the meter never keeps the sink running by itself; a monitor reads before the sink's
volume, an input after its own, as `meters.reading_scale` expects.

`peak()` is the largest peak since the previous call, so no peak between two polls is missed.
WASAPI's peak on Windows is the last device period's alone.

A STREAM ONLY EVER METERS ITS OWN TARGET. WirePlumber sends a stream whose target is missing to the
default source, so the reader compares the source it was connected to with the one it asked for,
and refuses a stand-in. A stream whose node goes away is killed rather than moved
(`PA_STREAM_DONT_MOVE`), and `peak()` then raises.

The `role` of an endpoint comes from the desk's ALSA PCM and its UCM device, never from a
description, which a user can rename: PCM 0, the desk's "Chat" USB interface, is the Chat return,
and its UCM device is "Microphone"; PCM 1's "Main" device is the main mix. Anything else, including
a mode whose sources do not carry those properties, has no role.
"""
from __future__ import annotations

import diagnostics
from linux import pulse

PLAYBACK, RECORDING = "playback", "recording"     # as `meters` names them

# 20 peaks a second, one per Watcher poll. The stream asks for one frame of latency, 1/PEAK_RATE
# seconds, which must stay above the graph's quantum (1024 frames at 48 kHz, about 21 ms): a rate
# above about 46 would re-clock the whole graph, everything else playing included, while it runs.
PEAK_RATE = 20

# The most a level may be raised: libpulse's `PA_VOLUME_UI_MAX`, the top of a desktop's slider.
UI_MAX_DB = 11.0

# The desk's inputs by (ALSA PCM device, UCM device description).
_ROLES = {("0", "Microphone"): "chat", ("1", "Main"): "main"}


def remote_session() -> bool:
    return False


def _parse(endpoint_id: str):
    flow, _, node = endpoint_id.partition(":")
    if flow not in (PLAYBACK, RECORDING) or not node:
        raise OSError(f"{endpoint_id!r} is not an audio endpoint of this computer.")
    return flow, node


def _role(node) -> str:
    # `meters` imports this module, so its name test is taken when a list is made.
    from meters import is_desk_endpoint
    props = node.props
    if node.flow != RECORDING or not is_desk_endpoint(props.get("alsa.card_name", "")):
        return ""
    return _ROLES.get((props.get("alsa.device"), props.get("device.profile.description")), "")


def list_endpoints() -> list:
    out = []
    try:
        with pulse.Connection() as conn:
            nodes = conn.nodes()
        for node in nodes:
            out.append({"id": f"{node.flow}:{node.name}", "name": node.description,
                        "flow": node.flow, "state": node.state, "active": True,
                        "role": _role(node)})
    except Exception as exc:
        diagnostics.event("meters.enumerate_failed", str(exc))
        return []
    return out


class EndpointReader:
    """One endpoint held open for polling, on a connection of its own that only the thread that
    made it drives."""

    def __init__(self, endpoint_id: str):
        self._flow, self._node = _parse(endpoint_id)
        self._conn = self._stream = None
        self._conn = pulse.Connection()
        try:
            node = self._conn.info(self._flow, self._node)
            self.name = node.description
            self.is_capture = self._flow == RECORDING
            self.wake_failed = False
            target = self._node if self.is_capture else node.monitor_source
            self._stream = self._conn.peak_stream(target, node.channels, node.channel_map,
                                                  PEAK_RATE, passive=not self.is_capture)
            if self._stream.device_name() != target:
                raise OSError(f"{self.name} is not available to meter: the system connected "
                              f"another device in its place.")
        except Exception:
            self.close()
            raise

    def level(self):
        node = self._conn.info(self._flow, self._node)
        return node.volume_db, node.muted

    def peak(self) -> float:
        self._conn.pump()
        if not self._stream.alive():
            raise OSError(f"{self.name} is no longer available.")
        return min(1.0, self._stream.take())

    def close(self):
        stream, self._stream = self._stream, None
        conn, self._conn = self._conn, None
        try:
            if stream is not None:
                stream.close()
        finally:
            if conn is not None:
                conn.close()


def read_level(endpoint_id: str) -> dict:
    flow, node = _parse(endpoint_id)
    with pulse.Connection() as conn:
        found = conn.info(flow, node)
    return {"name": found.description, "db": found.volume_db,
            "range": (float("-inf"), UI_MAX_DB, 0.0), "muted": found.muted}


def write_mute(endpoint_id: str, muted: bool) -> bool:
    flow, node = _parse(endpoint_id)
    with pulse.Connection() as conn:
        conn.set_mute(flow, node, bool(muted))
        return conn.info(flow, node).muted


def write_level(endpoint_id: str, db: float) -> float:
    flow, node = _parse(endpoint_id)
    with pulse.Connection() as conn:
        conn.set_volume_db(flow, node, float(db))
        return conn.info(flow, node).volume_db
