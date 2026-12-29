"""Offline: the event that cuts a clip off (`win.wave_player.Signal`). Nothing is played.

A cue loop closes its Signal when the sound device fails, and `stop` may arrive after that. Windows
reuses a closed handle's number, so a call made then would act on somebody else's object.

Usage: python DevTools/test_win_wave_player.py
"""
from __future__ import annotations

import sys

import _bootstrap  # noqa: F401
import _testkit
from _testkit import check, patched
from win import wave_player

calls: list = []


class _Kernel32:
    def CreateEventW(self, *_a):
        return 0x44

    def SetEvent(self, handle):
        calls.append(("set", handle))

    def ResetEvent(self, handle):
        calls.append(("clear", handle))

    def CloseHandle(self, handle):
        calls.append(("close", handle))


with patched((wave_player, {"_kernel32": _Kernel32()})):
    signal = wave_player.Signal()
    signal.set()
    signal.clear()
    signal.close()
    check("an open signal is set, cleared and closed", calls,
          [("set", 0x44), ("clear", 0x44), ("close", 0x44)])
    calls.clear()
    signal.set()
    signal.clear()
    signal.close()
    check("a closed one reaches Windows with nothing", calls, [])

sys.exit(_testkit.finish())
