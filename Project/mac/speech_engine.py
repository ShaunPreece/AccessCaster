"""macOS's `speech_engine`, on AVSpeechSynthesizer rendering into memory.

A phrase renders in about 20 ms once the voice is warm (the first takes about 350 ms). The `say`
command costs 0.8 s a phrase however short, all of it start-up, which a fader sweep hears as lag.

THE BUFFERS ARRIVE ON THE MAIN THREAD. `writeUtterance:toBufferCallback:` delivers through the main
run loop whichever thread asks, so `render` waits on an event while wx's main loop pumps. With the
main thread busy or not yet looping, the wait runs out and the phrase is rendered by `say` instead,
so speech is late but never lost.
"""
from __future__ import annotations

import contextlib
import os
import subprocess
import tempfile
import threading
import wave

import AVFoundation as AV
from Foundation import NSLocale

import diagnostics
import wave_player
from mac import core_audio

# AVSpeechUtterance's rate, 0 (slow) to 1 (fast), 0.5 the system's default. 0.57 matches the
# Windows voice at the rate it is given there.
_RATE = 0.57
# Long enough for the first phrase on a cold voice; a warm one takes about 20 ms.
_RENDER_WAIT_S = 2.0

SAY = "/usr/bin/say"
# `say`'s words a minute for the same pace as _RATE.
_SAY_RATE = 240
_SAY_TIMEOUT_S = 20


@contextlib.contextmanager
def apartment():
    yield


def _voice_names() -> dict:
    """Each installed voice under the name the settings offer: its own name, with its language
    added where two voices share one ("Eddy (English (United Kingdom))")."""
    voices = list(AV.AVSpeechSynthesisVoice.speechVoices())
    counts: dict = {}
    for v in voices:
        counts[v.name()] = counts.get(v.name(), 0) + 1
    locale = NSLocale.currentLocale()
    named = {}
    for v in voices:
        name = v.name()
        if counts[name] > 1:
            name = f"{name} ({locale.localizedStringForLocaleIdentifier_(v.language()) or v.language()})"
        named.setdefault(name, v)
    return named


class Synth:
    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        self._synth = AV.AVSpeechSynthesizer.alloc().init()
        self._format = AV.AVAudioFormat.alloc().initWithCommonFormat_sampleRate_channels_interleaved_(
            AV.AVAudioPCMFormatInt16, float(sample_rate), 1, True)
        self._voice = None
        self._voice_name = None

    def voice_names(self) -> list:
        return list(_voice_names())

    def output_names(self) -> list:
        return [d.name for d in core_audio.devices() if d.outputs and d.name]

    def use_voice(self, name: str) -> None:
        self._voice = _voice_names().get(name) if name else None
        self._voice_name = name if self._voice is not None else None

    def output_device(self, name: str):
        uid = next((d.uid for d in core_audio.devices() if d.outputs and d.name == name), None)
        return uid or wave_player.DEFAULT_DEVICE

    def render(self, text: str) -> bytes:
        """`text` spoken into 16-bit mono PCM at the rate asked for."""
        utterance = AV.AVSpeechUtterance.speechUtteranceWithString_(text)
        utterance.setRate_(_RATE)
        if self._voice is not None:
            utterance.setVoice_(self._voice)
        buffers: list = []
        finished = threading.Event()

        def received(buffer):
            # An empty buffer marks the end of the utterance.
            if buffer.frameLength() == 0:
                finished.set()
            else:
                buffers.append(buffer)

        self._synth.writeUtterance_toBufferCallback_(utterance, received)
        if not finished.wait(_RENDER_WAIT_S):
            self._synth.stopSpeakingAtBoundary_(AV.AVSpeechBoundaryImmediate)
            diagnostics.event("speech.say_fallback",
                              f"the voice did not finish within {_RENDER_WAIT_S:g} s")
            return self._render_with_say(text)
        return b"".join(self._converted(b) for b in buffers)

    def _converted(self, buffer) -> bytes:
        """One buffer in the voice's own format (32-bit float, often 22050 Hz) as 16-bit PCM."""
        converter = AV.AVAudioConverter.alloc().initFromFormat_toFormat_(buffer.format(), self._format)
        capacity = int(buffer.frameLength() * self.sample_rate / buffer.format().sampleRate()) + 64
        out = AV.AVAudioPCMBuffer.alloc().initWithPCMFormat_frameCapacity_(self._format, capacity)
        given = False

        def supply(_packets, _status):
            nonlocal given
            if given:
                return None, AV.AVAudioConverterInputStatus_NoDataNow
            given = True
            return buffer, AV.AVAudioConverterInputStatus_HaveData

        status, error = converter.convertToBuffer_error_withInputFromBlock_(out, None, supply)
        if status == AV.AVAudioConverterOutputStatus_Error:
            raise OSError(f"speech could not be converted: {error}")
        return out.int16ChannelData()[0].as_buffer(out.frameLength()).tobytes()

    def _render_with_say(self, text: str) -> bytes:
        # `say` obeys speech commands embedded in double square brackets, so a double bracket is
        # split and the text goes in on standard input, where none of it can be read as an option.
        text = text.replace("[[", "[ [")
        with tempfile.TemporaryDirectory(prefix="AccessCaster-say-") as folder:
            out = os.path.join(folder, "phrase.wav")
            command = [SAY, "-r", str(_SAY_RATE), "--file-format=WAVE",
                       f"--data-format=LEI16@{self.sample_rate}", "-o", out, "-f", "-"]
            if self._voice_name:
                command[1:1] = ["-v", self._voice.name()]
            done = subprocess.run(command, input=text, text=True, capture_output=True,
                                  timeout=_SAY_TIMEOUT_S, check=False)
            if done.returncode:
                raise OSError(f"say could not speak: {done.stderr.strip() or done.returncode}")
            with wave.open(out, "rb") as clip:
                if clip.getnchannels() != 1 or clip.getsampwidth() != 2:
                    raise OSError("say did not render 16-bit mono")
                return clip.readframes(clip.getnframes())
