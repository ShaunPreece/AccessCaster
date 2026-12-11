"""Linux's `announce.Notifier`: ATK's announcement signal, which reaches AT-SPI screen readers as
object:announcement and is spoken whichever window is in front.

ATK's announcement has no priority, so `recent` changes nothing: each line waits behind what the
screen reader is reading. It is raised on the wx thread, as GTK requires, whichever thread says it.
"""
import wx

from native.linux import atk


class Notifier:
    def __init__(self, window, name):
        self.window = window
        self.name = name
        self.closed = False

    def say(self, text, recent=False):
        if self.closed or not text:
            return None
        if wx.IsMainThread():
            self._emit(text)
        else:
            wx.CallAfter(self._emit, text)
        return None

    def _emit(self, text):
        if not self.closed:
            atk.announce(text, self.window)

    def close(self):
        self.closed = True
