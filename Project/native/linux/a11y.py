"""Linux's `a11y`, through the ATK objects GTK serves to AT-SPI for each control. wx implements
wx.Accessible on Windows only.

A description is the object's ATK description, which a screen reader reads after the control.
Nothing else of a native control is changed, so it still reads as the native checkbox or list it
is. ATK gives a value in words only through AtkValue, which a native control's object implements
for itself with no text, so `describe` refuses a value rather than dropping it unheard.

A slider is `native.slider.SystemSlider`, a GtkScale. Its value in words is AtkValue's text:
every GtkScale's object is made a `_WordsScale`, which answers from the words its slider
registered, and GTK reports each change of value itself, so `changed` adds nothing.

A screen reader on Linux does not name a control from the text before it, as Windows does, so
`follow_labels` gives each control that label (`native.labels`) whenever a window or page is
shown. A show reaches the app's handler when the window's own handlers let it pass, as they all
do. `relabel` names one control again after its label changes.
"""
import gi
import wx

from native.linux import atk

gi.require_version("Gtk", "3.0")
gi.require_version("Atk", "1.0")
from gi.repository import Atk, Gtk  # noqa: E402

# A GtkScale's address: the words its slider gives for its value.
_words = {}


class _WordsScale(Gtk.ScaleAccessible, Atk.Value):
    def do_get_value_and_text(self):
        scale = self.get_widget()
        words = _words.get(hash(scale)) if scale is not None else None
        return (scale.get_value() if scale is not None else 0.0), (words() if words else None)


# Before any window exists, so every GtkScale's object is made from it.
Gtk.Scale.set_accessible_type(_WordsScale.__gtype__)


class _Description:
    def __init__(self, window, description):
        self._window = window
        self.description = description

    @property
    def description(self):
        return self._description

    @description.setter
    def description(self, text):
        self._description = text or ""
        atk.set_description(self._window, self._description)

    def changed(self):
        pass


def describe(window, description="", value=None):
    if value is not None:
        raise ValueError("A native GTK control cannot be given a value in words")
    return _Description(window, description)


def slider(window, words, description=""):
    address = int(window.GetGtkWidget())
    _words[address] = words
    window.Bind(wx.EVT_WINDOW_DESTROY, lambda event: (_words.pop(address, None), event.Skip()))
    atk.set_name(window, window.GetLabel())
    return _Description(window, description)


def follow_labels(app):
    app.Bind(wx.EVT_SHOW, _shown)


def relabel(window, text):
    atk.set_name(window, text)


def _shown(event):
    event.Skip()
    window = event.GetEventObject()
    if event.IsShown() and isinstance(window, wx.Window):
        _name_inside(window)


def _name_inside(window):
    from native import labels
    for child in window.GetChildren():
        if isinstance(child, labels.NAMED_BY_LABEL):
            text = labels.label_before(child)
            if text:
                atk.set_name(child, text)
        elif not isinstance(child, labels.SELF_NAMED):
            _name_inside(child)
