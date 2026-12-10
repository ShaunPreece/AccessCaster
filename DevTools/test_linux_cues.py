"""Linux's cues (Project/linux/wave_player.py, and the screen-reader branch of Project/speech.py),
offline: the player's stream, chunking, a cut-off honoured only after `min_ms`, the idle close, a
failing device closed and opened afresh; and in `speech`, a cue played at the tone volume, the
words when the player has failed, every phrase reaching the screen reader at volume 0, a loop,
and the tone volume's own confirmation; and on the Announcements page, the voice and output
choosers hidden and the volume named for the tones.

NOTHING IS PLAYED. The player is handed a fake libpulse-simple, the real library is made
unloadable for the whole run, and `speech` is handed a fake player and a fake screen reader.

Skipped off Linux.

Run:  python DevTools/test_linux_cues.py
"""
from __future__ import annotations

import os
import sys
import time
import wave

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)

if sys.platform != "linux":
    print("Linux only: skipped.")
    sys.exit(0)

import _testkit  # noqa: E402
import diagnostics  # noqa: E402
import midi_out  # noqa: E402
import settings_file  # noqa: E402
import speech  # noqa: E402
import speech_engine  # noqa: E402
import tones  # noqa: E402
import wave_player  # noqa: E402
from _testkit import check, check_in, check_true, patched  # noqa: E402
from linux import wave_player as linux_player  # noqa: E402


def _maps() -> str:
    with open("/proc/self/maps", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _open_sound_files() -> list:
    found = []
    for fd in os.listdir("/proc/self/fd"):
        try:
            target = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue
        if target.startswith("/dev/snd"):
            found.append(target)
    return found


check("importing speech, wave_player and midi_out loads no audio library",
      (linux_player._loaded, "libpulse-simple" in _maps(), bool(midi_out and wave_player)),
      (None, False, True))
check("and opens no sound device", _open_sound_files(), [])
check("speech hands phrases to the screen reader here", speech_engine.SCREEN_READER, True)

# The real library can never be reached, whatever a check below gets wrong.
linux_player.LIBRARY = "/nonexistent/libpulse-simple-test-guard.so"


class FakeSimple:
    """libpulse-simple's five calls, recorded. Each write moves `clock` on by the chunk's length."""

    def __init__(self, clock):
        self.clock = clock
        self.calls = []
        self.opened = []
        self.writes = []
        self.fail_new = 0
        self.fail_write_at = None
        self._next = 100

    def pa_simple_new(self, server, name, direction, dev, stream_name, spec, channel_map, attr,
                      error):
        spec, attr = spec._obj, attr._obj
        self.opened.append({"server": server, "name": name, "dir": direction, "dev": dev,
                            "stream": stream_name, "format": spec.format, "rate": spec.rate,
                            "channels": spec.channels, "map": channel_map,
                            "attr": (attr.maxlength, attr.tlength, attr.prebuf, attr.minreq,
                                     attr.fragsize)})
        if self.fail_new:
            error._obj.value = self.fail_new
            return None
        self._next += 1
        self.calls.append(("new", self._next))
        return self._next

    def pa_simple_write(self, stream, data, size, error):
        if self.fail_write_at is not None and len(self.writes) == self.fail_write_at:
            error._obj.value = 6
            return -1
        self.writes.append(bytes(data))
        self.clock.now += size / 2 / 22050
        self.calls.append(("write", stream, size))
        return 0

    def pa_simple_drain(self, stream, error):
        self.calls.append(("drain", stream))
        return 0

    def pa_simple_flush(self, stream, error):
        self.calls.append(("flush", stream))
        return 0

    def pa_simple_free(self, stream):
        self.calls.append(("free", stream))

    def pa_strerror(self, code):
        return {6: b"Connection terminated", 7: b"Connection refused"}.get(code, b"Unknown")

    def names(self):
        return [call[0] for call in self.calls]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


RATE = tones.SAMPLE_RATE
CHUNK = RATE * linux_player.CHUNK_MS // 1000 * 2
pcm = bytes(range(256)) * 18   # 4608 bytes: 5 whole chunks and a bit

# ---- the player --------------------------------------------------------------------------------
clock = Clock()
lib = FakeSimple(clock)
fake_time = type("T", (), {"monotonic": clock.monotonic})
with patched((linux_player, {"_loaded": lib, "time": fake_time})):
    player = linux_player.Player(RATE)
    check("an empty clip opens nothing", (player.play(b""), lib.calls), (True, []))
    check("a clip plays to the end", player.play(pcm), True)
    opened = lib.opened[0]
    check("one playback stream on the default output, named for the app",
          (opened["server"], opened["name"], opened["dir"], opened["dev"], opened["stream"]),
          (None, b"AccessCaster", 1, None, b"Announcer cues"))
    check("16-bit mono at the cue rate",
          (opened["format"], opened["rate"], opened["channels"], opened["map"]),
          (3 if sys.byteorder == "little" else 4, RATE, 1, None))
    check("a buffer of BUFFER_MS, the rest the server's choice", opened["attr"],
          (0xFFFFFFFF, RATE * linux_player.BUFFER_MS // 1000 * 2, 0xFFFFFFFF, 0xFFFFFFFF,
           0xFFFFFFFF))
    check("written in chunks of CHUNK_MS", [len(w) for w in lib.writes],
          [CHUNK] * (len(pcm) // CHUNK) + [len(pcm) % CHUNK])
    check("the chunks are the clip", b"".join(lib.writes), pcm)
    check("then drained", lib.names()[-1], "drain")
    check("and held open", player.is_open, True)

    lib.calls.clear()
    lib.writes.clear()
    player.play(pcm, "alsa_output.other")
    check("the next clip uses the stream already open", "new" in lib.names(), False)

    lib.calls.clear()
    lib.writes.clear()
    cut = linux_player.Signal()
    cut.set()
    check("a cut-off before min_ms waits for it",
          player.play(pcm, cancel=cut, min_ms=50), False)
    check("the clip plays at least min_ms, then is flushed",
          (len(lib.writes), lib.names()[-1]), (3, "flush"))
    check("no drain after a cut-off", "drain" in lib.names(), False)
    check("and the stream stays open for the next clip", player.is_open, True)

    lib.calls.clear()
    lib.writes.clear()
    check("a cut-off with no min_ms writes nothing",
          (player.play(pcm, cancel=cut), lib.writes), (False, []))
    cut.clear()
    check("a signal not set lets the clip finish", player.play(pcm, cancel=cut), True)

    clock.now += linux_player.CLOSE_AFTER_S - 1
    player.idle()
    check("idle keeps the stream until CLOSE_AFTER_S", player.is_open, True)
    clock.now += 1
    player.idle()
    check("then closes it", (player.is_open, lib.names()[-1]), (False, "free"))

    lib.calls.clear()
    lib.writes.clear()
    player.play(pcm, "alsa_output.other")
    check("a closed player opens the device it is given", lib.opened[-1]["dev"],
          b"alsa_output.other")

    lib.calls.clear()
    lib.writes.clear()
    lib.fail_write_at = 1
    try:
        player.play(pcm)
        failure = None
    except OSError as exc:
        failure = str(exc)
    check("a failing device raises OSError with the server's words", failure,
          "The sound device stopped playing: Connection terminated.")
    check("and is closed", (player.is_open, lib.names()[-1]), (False, "free"))
    lib.fail_write_at = None
    lib.calls.clear()
    check("so the next clip opens afresh", (player.play(pcm), lib.names()[0]), (True, "new"))
    player.close()

    lib.fail_new = 7
    try:
        linux_player.Player(RATE).play(pcm)
        failure = None
    except OSError as exc:
        failure = str(exc)
    check("a device that will not open raises OSError", failure,
          "The sound device would not open: Connection refused.")

with patched((linux_player, {"_loaded": None})):
    try:
        linux_player.library()
        failure = None
    except OSError as exc:
        failure = str(exc)
    check_in("a missing library says which", "libpulse-simple, is not installed", failure)

# ---- speech, where the screen reader speaks ---------------------------------------------------


class FakePlayer:
    """`wave_player.Player`, recorded. `fail` makes the next play raise."""

    plays = []
    closes = 0
    fail = False

    def __init__(self, sample_rate):
        self.sample_rate = sample_rate
        self.is_open = False

    def play(self, pcm, device=None, cancel=None, min_ms=0):
        if FakePlayer.fail:
            FakePlayer.fail = False
            raise OSError("The sound device would not open: Connection refused.")
        FakePlayer.plays.append({"pcm": pcm, "device": device, "cancel": cancel})
        if cancel is not None:
            time.sleep(0.005)
            return not cancel.is_set()
        return True

    def idle(self):
        pass

    def close(self):
        FakePlayer.closes += 1


def wav_samples(path):
    with wave.open(path, "rb") as w:
        return w.readframes(w.getnframes())


announced, events, said = [], [], []


def announce(text):
    announced.append(text)


def wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)
    return predicate()


speech.enabled.set()
with patched((speech, {"SILENT": False, "volume": 100, "_cue_fault_at": None}),
             (wave_player, {"Player": FakePlayer}),
             (speech_engine, {"announce": announce}),
             (diagnostics, {"event": lambda *a, **k: events.append(a)})):
    muted = wav_samples(tones.tone_path("muted"))
    check("a cue is queued", speech.tone_and_wait("muted"), True)
    check("and played whole, at full volume, on the default output",
          [(p["pcm"] == muted, p["device"], p["cancel"]) for p in FakePlayer.plays],
          [(True, None, None)])
    check("and not handed to the screen reader", announced, [])

    FakePlayer.plays.clear()
    speech.volume = 50
    speech.tone_and_wait("unmuted")
    check("a cue plays at the tone volume",
          FakePlayer.plays[0]["pcm"],
          speech._scaled(wav_samples(tones.tone_path("unmuted")), 50))

    speech.volume = 0
    FakePlayer.plays.clear()
    speech.say_and_wait("Mic 1 muted.")
    check("at volume 0 a phrase still reaches the screen reader", announced, ["Mic 1 muted."])
    check("and a cue is refused, so the caller speaks its words instead",
          (speech.tone_and_wait("muted"), speech.tone("muted"), speech.start_loop("ring")),
          (False, False, None))
    check("and nothing is played", FakePlayer.plays, [])

    speech.volume = 100
    FakePlayer.fail = True
    closes = FakePlayer.closes
    check("a cue is queued while the player is not known to fail", speech.tone_and_wait("done"),
          True)
    check("the failure is logged", [e[0] for e in events].count("announcer.speech_failed"), 1)
    check("and the player closed", FakePlayer.closes, closes + 1)
    check("so the next cue is refused, and its caller speaks the words",
          (speech.tone("muted"), speech.tone_and_wait("failed")), (False, False))
    check("a loop is refused too", speech.start_loop("working"), None)
    speech._cue_fault_at = time.monotonic() - speech._CUE_RETRY_S
    FakePlayer.plays.clear()
    check("after _CUE_RETRY_S the player is tried again",
          (speech.tone_and_wait("muted"), len(FakePlayer.plays)), (True, 1))

    FakePlayer.plays.clear()
    announced.clear()
    loop = speech.start_loop("working")
    check_true("a loop starts", loop is not None)
    check_true("and repeats", wait_for(lambda: len(FakePlayer.plays) >= 3))
    loop.stop()
    time.sleep(0.05)
    played = len(FakePlayer.plays)
    time.sleep(0.05)
    check("until it is stopped", len(FakePlayer.plays), played)
    working = wav_samples(tones.tone_path("working"))
    check("each pass on the default output, with its own cut-off signal",
          {(p["pcm"] == working, p["device"], p["cancel"] is not None)
           for p in FakePlayer.plays}, {(True, None, True)})

    with patched((settings_file, {"update": lambda **_k: None}),
                 (speech, {"say": said.append})):
        reply = speech.action_set_announce_volume(40)
        check("the tone volume confirms in its own words",
              (reply["ok"], reply["volume"], reply["message"], said),
              (True, 40, "Tone volume 40 percent.", ["Tone volume 40 percent."]))
        said.clear()
        reply = speech.action_set_announce_volume(0)
        check("and is still spoken at 0, since the screen reader is not silenced",
              (reply["message"], said), ("Tones are silenced.", ["Tones are silenced."]))
    speech.stop()
    check_true("the speech thread ends and closes its player",
               wait_for(lambda: speech._thread is None or not speech._thread.is_alive()))

check("nothing reached a sound device", _open_sound_files(), [])
check("and the real library was never loaded", "libpulse-simple" in _maps(), False)

# ---- the Announcements page, where the screen reader speaks ------------------------------------
import wx  # noqa: E402
from _native_fakes import FakeFrame  # noqa: E402
from native import app_settings_section  # noqa: E402

app = wx.App()
page = app_settings_section.AnnouncementsPage(type("S", (), {"frame": FakeFrame()})())
page.show({"on": True, "levels": False, "mute_tones": True, "clip_warning": False,
           "record_feedback": "tone", "remember": False, "volume": 40, "voice": "",
           "output": "", "voices": [], "outputs": []})


def every_child(window):
    for child in window.GetChildren():
        yield child
        yield from every_child(child)


labels = {c.GetLabel(): c for c in every_child(page) if isinstance(c, wx.StaticText)}
buttons = [c for c in every_child(page) if isinstance(c, wx.Button)]
check("the voice and output choosers are hidden, with their labels",
      (page.voice.control.IsShown(), page.output.control.IsShown(),
       labels["Announcement voice"].IsShown(), labels["Where announcements play"].IsShown()),
      (False, False, False, False))
check("and so is the button that refreshes them",
      [b.IsShown() for b in buttons if b.GetLabel() == "Refresh voices and outputs"], [False])
check("the volume is the tones'", (page.volume.slider.IsShown(), "Tone volume" in labels,
                                   "Announcement volume" in labels), (True, True, False))
check("and says what it leaves alone", page.volume.acc.description,
      "AccessCaster's own tones only, such as the mute and recording tones. Your screen reader, "
      "Linux and the desk are not affected.")
check("its value is read in percent", page.volume._value_words(), "40 percent")

sys.exit(_testkit.finish())
