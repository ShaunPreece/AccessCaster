"""Linux's `speech_engine`: the user's screen reader, which speaks every phrase in its own voice,
at its own rate and on its own output. `announce(text)` hands a phrase to it as an AT-SPI
announcement raised from the application, heard with no window open.

There is nothing to render here, so `Synth` offers no voices and no outputs, and `render` is never
asked for (`speech.SCREEN_READER`).
"""
from __future__ import annotations

import contextlib

import wx

from native.linux import atk

SCREEN_READER = True


def apartment():
    return contextlib.nullcontext()


def announce(text: str) -> None:
    """From any thread: GTK is told on the wx thread."""
    wx.CallAfter(atk.announce, text)


class Synth:
    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate

    def voice_names(self) -> list:
        return []

    def output_names(self) -> list:
        return []

    def use_voice(self, name: str) -> None:
        pass

    def output_device(self, name: str):
        return None

    def render(self, text: str) -> bytes:
        raise RuntimeError("Linux speaks through the screen reader; nothing is rendered")
