"""Linux's level meters (Project/linux/meters.py and linux/pulse.py), offline, against a fake audio
server: listing with each input's role, a reader opened, read and closed on one thread, the refusal
of a stand-in device, a vanished node, the level range, the shape of level and mute writes, and the
role-based choice of stream in auto gain and the clip warning.

IT NEVER REACHES THE SYSTEM'S AUDIO. `linux.meters` is handed a fake `pulse`, and the real
`pulse.Connection` is replaced for the whole run by one that fails the run if anything makes it.
The real libpulse is loaded only for its pure functions (volume conversions and property lists),
which talk to no server.

Skipped off Linux.

Run:  python DevTools/test_linux_meters.py
"""
from __future__ import annotations

import ctypes
import sys
import threading
import types

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)

if sys.platform != "linux":
    print("Linux only: skipped.")
    sys.exit(0)

import _testkit  # noqa: E402
import autogain  # noqa: E402
import chat_isolation  # noqa: E402
import clip_warning  # noqa: E402
import level_check  # noqa: E402
import meters  # noqa: E402
from _testkit import check, check_true, patched  # noqa: E402
from linux import meters as linux_meters  # noqa: E402
from linux import pulse  # noqa: E402

check("importing the metering modules loads no audio library",
      (pulse._loaded, all((autogain, chat_isolation, clip_warning, level_check))), (None, True))


def _no_server(*_a, **_k):
    raise AssertionError("a test reached for the real audio server")


pulse.Connection = _no_server

CARD = "RODECaster Pro II"
DESK = "usb-R__DE_RODECaster_Pro_II-00"


def node(flow, name, description, state="suspended", channels=2, props=None,
         volume_db=0.0, muted=False, monitor_source=""):
    return types.SimpleNamespace(flow=flow, name=name, description=description, state=state,
                                 channels=channels, channel_map=f"map{channels}",
                                 volume_db=volume_db, muted=muted, monitor_source=monitor_source,
                                 props=dict(props or {}))


def desk_props(device, profile):
    return {"alsa.card_name": CARD, "alsa.device": device, "device.profile.description": profile}


R, P = linux_meters.RECORDING, linux_meters.PLAYBACK
MAIN = f"alsa_input.{DESK}.HiFi__Line6__source"
MIC = f"alsa_input.{DESK}.HiFi__Mic__source"
SYSTEM = f"alsa_output.{DESK}.HiFi__Speaker__sink"
DEFAULT = "alsa_input.usb-Game_Controller-00.mono-fallback"


def server_nodes():
    return [
        node(P, SYSTEM, "RODECaster Pro II System", state="running",
             props=desk_props("1", "System"), monitor_source=SYSTEM + ".monitor"),
        node(P, f"alsa_output.{DESK}.HiFi__Line1__sink", "RODECaster Pro II Chat",
             props=desk_props("0", "Chat")),
        node(R, MAIN, "RODECaster Pro II Main", props=desk_props("1", "Main")),
        node(R, MIC, "RODECaster Pro II Microphone", props=desk_props("0", "Microphone")),
        # A multitrack mode's "Chat" track is a track, not the Chat return.
        node(R, f"alsa_input.{DESK}.HiFi__Line9__source", "RODECaster Pro II Chat",
             props=desk_props("1", "Chat")),
        node(R, "alsa_input.usb-R__DE_RODECaster_Pro_II-01.HiFi__Mic__source",
             "RODECaster Pro II Secondary", props=desk_props("0", "Secondary")),
        node(R, DEFAULT, "Wireless Controller Mono", channels=1,
             props={"alsa.card_name": "Wireless Controller", "alsa.device": "0",
                    "device.profile.description": "Mono"}),
    ]


class Server:
    """What the fake connections see and what they were asked."""

    def __init__(self):
        self.nodes = server_nodes()
        self.calls = []
        self.threads = set()
        self.open = []                  # connections not yet closed
        self.fallback = False           # connect a stream to the default source instead
        self.peaks = []                 # delivered on the next pump
        self.kill = False               # the stream's node goes away
        self.fail_listing = False


class FakeStream:
    def __init__(self, server, target, channels, channel_map, rate, passive):
        self.server = server
        self.args = {"target": target, "channels": channels, "channel_map": channel_map,
                     "rate": rate, "passive": passive}
        self.connected = DEFAULT if server.fallback else target
        self.pending = 0.0
        self.closed = False

    def device_name(self):
        return self.connected

    def alive(self):
        return not self.closed and not self.server.kill

    def take(self):
        value, self.pending = self.pending, 0.0
        return value

    def close(self):
        self.closed = True


def fake_pulse(server):
    class Connection:
        def __init__(self):
            self._note("connect")
            self.streams = []
            server.open.append(self)

        def _note(self, *call):
            server.threads.add(threading.get_ident())
            server.calls.append(call)

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            self.close()

        def nodes(self):
            self._note("nodes")
            if server.fail_listing:
                raise OSError("Connection refused")
            return list(server.nodes)

        def info(self, flow, name):
            self._note("info", flow, name)
            found = [n for n in server.nodes if n.flow == flow and n.name == name]
            if not found:
                raise OSError("That audio device is no longer available.")
            return found[0]

        def set_mute(self, flow, name, muted):
            self._note("set_mute", flow, name, muted)
            self.info(flow, name).muted = muted

        def set_volume_db(self, flow, name, db):
            self._note("set_volume_db", flow, name, db)
            self.info(flow, name).volume_db = db

        def peak_stream(self, target, channels, channel_map, rate, passive):
            self._note("peak_stream", target)
            stream = FakeStream(server, target, channels, channel_map, rate, passive)
            self.streams.append(stream)
            return stream

        def pump(self):
            self._note("pump")
            for stream in self.streams:
                for value in server.peaks:
                    stream.pending = max(stream.pending, value)
            server.peaks = []

        def close(self):
            self._note("close")
            for stream in self.streams:
                stream.close()
            if self in server.open:
                server.open.remove(self)

    return types.SimpleNamespace(Connection=Connection)


def raises(fn, *args) -> str:
    try:
        fn(*args)
    except OSError as exc:
        return str(exc)
    return ""


print("THE PULSE LAYER'S STRUCTS, READ WITHOUT A SERVER")
lib = pulse.library()
props = lib.pa_proplist_new()
for key, value in desk_props("1", "Main").items():
    lib.pa_proplist_sets(props, key.encode(), value.encode())
info = pulse._SourceInfo(name=MAIN.encode(), description=b"RODECaster Pro II Main",
                         monitor_of_sink=pulse._INVALID_INDEX, mute=0, proplist=props, state=2)
info.sample_spec.channels = info.volume.channels = 2
lib.pa_cvolume_scale(ctypes.byref(info.volume), lib.pa_sw_volume_from_dB(-6.0))
parsed = pulse.Node(lib, R, info)
check("a source's name, description and state in words",
      (parsed.name, parsed.description, parsed.state),
      (MAIN, "RODECaster Pro II Main", "suspended"))
check("its properties, the ones a role is read from", parsed.props, desk_props("1", "Main"))
check("its level in dB, the loudest channel", round(parsed.volume_db, 3), -6.0)
check("a source that is not a monitor is listed", parsed.is_monitor, False)
info.monitor_of_sink = 3
check("a sink's monitor is not", pulse.Node(lib, R, info).is_monitor, True)
info.volume.values[0] = info.volume.values[1] = 0
check("a silent volume is a number, never minus infinity",
      pulse.Node(lib, R, info).volume_db, pulse.SILENT_DB)
lib.pa_proplist_free(props)
check("+11 dB is the top of a desktop's slider (PA_VOLUME_UI_MAX)",
      round(lib.pa_sw_volume_to_dB(lib.pa_sw_volume_from_dB(linux_meters.UI_MAX_DB)), 3), 11.0)
samples = (ctypes.c_float * 4)(0.25, -0.75, 0.5, -0.1)
check("a chunk's peak is its largest absolute sample",
      pulse.chunk_peak(ctypes.addressof(samples), ctypes.sizeof(samples)), 0.75)
check("an empty chunk peaks at nothing", pulse.chunk_peak(ctypes.addressof(samples), 0), 0.0)
check("the stream asks for one frame of latency at a rate the graph's quantum outlasts",
      linux_meters.PEAK_RATE <= 46, True)

print("\nLISTING, WITH EACH INPUT'S ROLE")
server = Server()
with patched((linux_meters, {"pulse": fake_pulse(server)})):
    listed = linux_meters.list_endpoints()
    by_id = {e["id"]: e for e in listed}
    check("every sink and source is listed once", len(listed), len(server.nodes))
    check("an id is the direction and the node name, the name is the description",
          (by_id[f"recording:{MAIN}"]["name"], by_id[f"recording:{MAIN}"]["flow"]),
          ("RODECaster Pro II Main", R))
    check("every listed node is active, whatever its state",
          all(e["active"] for e in listed), True)
    check("state is in words", by_id[f"playback:{SYSTEM}"]["state"], "running")
    check("PCM 1's Main device is the main mix", by_id[f"recording:{MAIN}"]["role"], "main")
    check("PCM 0's Microphone device is the Chat return", by_id[f"recording:{MIC}"]["role"], "chat")
    check("only one input of each role", sorted(e["role"] for e in listed if e["role"]),
          ["chat", "main"])
    check("a multitrack track named Chat is not the Chat return",
          [e["role"] for e in listed if e["name"] == "RODECaster Pro II Chat"], ["", ""])
    check("the second USB port's input has no role",
          next(e["role"] for e in listed if "Secondary" in e["name"]), "")
    check("another device's microphone has no role", by_id[f"recording:{DEFAULT}"]["role"], "")
    check("the listing connection is closed", server.open, [])
    server.nodes[3].description = "Chat return"
    check("a renamed description keeps its role",
          next(e["role"] for e in linux_meters.list_endpoints() if e["name"] == "Chat return"),
          "chat")
    server.nodes[3].props.pop("device.profile.description")
    check("an input whose properties cannot be read has no role",
          next(e["role"] for e in linux_meters.list_endpoints() if e["name"] == "Chat return"),
          "")
    events = []
    server.fail_listing = True
    with patched((linux_meters.diagnostics,
                  {"event": lambda kind, detail="", **f: events.append(kind)})):
        check("a listing that fails lists nothing", linux_meters.list_endpoints(), [])
    check("and says why in the log", events, ["meters.enumerate_failed"])

print("\nA READER, OPENED, READ AND CLOSED ON ONE THREAD")
server = Server()
with patched((linux_meters, {"pulse": fake_pulse(server)})):
    done = {}

    def on_one_thread():
        r = linux_meters.EndpointReader(f"recording:{MAIN}")
        stream = r._stream
        done["open"] = (r.name, r.is_capture, r.wake_failed, stream.args)
        server.peaks = [0.2, 0.7, 0.4]
        done["first"] = r.peak()
        done["second"] = r.peak()
        server.peaks = [1.4]
        done["boosted"] = r.peak()
        done["level"] = r.level()
        r.close()
        done["closed"] = stream.closed

    worker = threading.Thread(target=on_one_thread)
    worker.start()
    worker.join(5)
    check("it opens on the source itself, starting it, at PEAK_RATE with the source's channels",
          done["open"], ("RODECaster Pro II Main", True, False,
                         {"target": MAIN, "channels": 2, "channel_map": "map2",
                          "rate": linux_meters.PEAK_RATE, "passive": False}))
    check("a peak is the largest since the last read", done["first"], 0.7)
    check("and the next read starts again from nothing", done["second"], 0.0)
    check("a boosted peak is clamped to full scale", done["boosted"], 1.0)
    check("its level is the source's dB and mute", done["level"], (0.0, False))
    check("closing it closes its stream and its connection", (done["closed"], server.open),
          (True, []))
    check("every call was made on the reader's own thread", server.threads, {worker.ident})

    server = Server()
    linux_meters.pulse = fake_pulse(server)
    r = linux_meters.EndpointReader(f"playback:{SYSTEM}")
    check("an output is read from its monitor, passively, so it never keeps the sink running",
          (r._stream.args["target"], r._stream.args["passive"], r.is_capture),
          (SYSTEM + ".monitor", True, False))
    r.close()

    m = meters.Meter(f"recording:{MAIN}")
    check("the facade's meter opens on it with a unity ceiling", (m.volume_db, m.ceiling, m.muted),
          (0.0, 1.0, False))
    m.close()
    server.nodes[2].volume_db = pulse.SILENT_DB
    m = meters.Meter(f"recording:{MAIN}")
    check("a silent level does not turn the clip line into zero",
          meters.trusted_ceiling(m.ceiling), 1.0)
    m.close()
    server.nodes[2].volume_db = 0.0

print("\nIT METERS ITS OWN TARGET OR NOTHING")
server = Server()
with patched((linux_meters, {"pulse": fake_pulse(server)})):
    server.fallback = True
    why = raises(linux_meters.EndpointReader, f"recording:{MAIN}")
    check_true("a stream the system sent to another device is refused", why, why)
    check("and nothing is left open", server.open, [])
    server.fallback = False
    check_true("a node that is not there cannot be opened",
               raises(linux_meters.EndpointReader, "recording:alsa_input.gone"))
    check_true("nor can an id that names no direction",
               raises(linux_meters.EndpointReader, "alsa_input.gone"))
    check("and nothing is left open", server.open, [])

    r = linux_meters.EndpointReader(f"recording:{MAIN}")
    server.kill = True
    check("a reader whose node has gone raises rather than reading silence",
          raises(r.peak), "RODECaster Pro II Main is no longer available.")
    r.close()

print("\nLEVEL AND MUTE")
server = Server()
with patched((linux_meters, {"pulse": fake_pulse(server)})):
    got = linux_meters.read_level(f"recording:{MIC}")
    check("the level range runs from minus infinity to +11 dB, with no fixed step",
          got["range"], (float("-inf"), 11.0, 0.0))
    check("so the control offers -30 to +11 dB in half dB steps",
          meters._offered_range(got["range"]), (-30.0, 11.0, 0.5, False))
    check("the level and mute read", (got["name"], got["db"], got["muted"]),
          ("RODECaster Pro II Microphone", 0.0, False))
    server.calls.clear()
    check("a mute returns what reads back", linux_meters.write_mute(f"recording:{MIC}", True), True)
    check("and asks the server to mute that source by name",
          [c for c in server.calls if c[0] == "set_mute"], [("set_mute", R, MIC, True)])
    server.calls.clear()
    check("a level returns what reads back", linux_meters.write_level(f"playback:{SYSTEM}", -6),
          -6.0)
    check("and asks the server for that sink's level in dB",
          [c for c in server.calls if c[0] == "set_volume_db"],
          [("set_volume_db", P, SYSTEM, -6.0)])
    check("every write's connection is closed", server.open, [])

print("\nTHE CALLERS CHOOSE BY ROLE")
server = Server()
with patched((linux_meters, {"pulse": fake_pulse(server)}),
             (meters, {"list_endpoints": linux_meters.list_endpoints})):
    check("auto gain listens to the Chat return", autogain.chat_endpoint()["id"],
          f"recording:{MIC}")
    check("the clip warning watches the main mix",
          clip_warning._main_mix_stream(meters.desk_streams())["id"], f"recording:{MAIN}")
    for n in server.nodes:
        n.props.pop("device.profile.description", None)
    check("with no input known to be the Chat return, auto gain has none",
          autogain.chat_endpoint(), None)
    check("and the clip warning watches nothing rather than another input",
          clip_warning._main_mix_stream(meters.desk_streams()), None)
with patched((meters, {"list_endpoints": lambda: [
        {"id": "a", "name": "RODECaster Pro II Chat", "flow": R, "state": "x", "active": False,
         "role": "chat"}]})):
    check("an inactive Chat input is not chosen", autogain.chat_endpoint(), None)

sys.exit(_testkit.finish())
