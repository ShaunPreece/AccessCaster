"""Controls that write the desk: a switch, a slider, a list and a number box, each holding its own
write path.

Each takes `current()`, what the desk last reported (None when it did not report), and
`remember(value)`, called when a write is accepted, so the caller's record stays the desk's state.
`accepted(reply)`, if given, is called after it with the accepted write's reply, for a write whose
reply carries more than the value.
A refusal is spoken and puts the control back to `current()`. A success is spoken only while the
control still has the focus (`frame.reply`).
"""
import time

import wx

import desk_labels
from desk_labels import range_words
from native import a11y
from native.calls import LatestWins, call
from native.pages import dip, gap, labelled
from native.slider import SliderCtrl


def record_field(record, *path):
    """`current` and `remember` for the value at `path` in the dict `record()` returns. A record
    not read yet (None), or a part it lacks, reads as None and remembers nothing."""
    def holder():
        held = record()
        for part in path[:-1]:
            held = held.get(part) if isinstance(held, dict) else None
        return held if isinstance(held, dict) else None

    def current():
        held = holder()
        return None if held is None else held.get(path[-1])

    def remember(value):
        held = holder()
        if held is not None:
            held[path[-1]] = value
    return current, remember


class Switch:
    """A checkbox. `send(on)` runs on a worker thread and returns an action's reply, which is
    spoken. `guard()`, if given, returns a sentence to refuse with before anything is sent.
    `working(on)`, if given, returns a sentence spoken as the write goes out, for one that takes
    seconds."""

    # THE STATE FIRST. The screen reader says "checked" from the checkbox's own state change, and
    # a reply that returns sooner than this is queued ahead of it, so the consequence is heard
    # before the state it follows from. A setting kept in this app's own file returns at once; a
    # desk write takes long enough not to need the wait.
    REPLY_AFTER_S = 0.3

    def __init__(self, page, parent, sizer, label, send, current, remember, description="",
                 guard=None, accepted=None, working=None):
        self.page = page
        self._working = working
        self._accepted = accepted
        self._pressed_at = 0.0
        self.box = wx.CheckBox(parent, label=label)
        self.acc = a11y.describe(self.box, description)
        self._send = send
        self._current = current
        self._remember = remember
        self._guard = guard
        self.box.Bind(wx.EVT_CHECKBOX, self._on_box)
        sizer.Add(self.box, 0, wx.ALL, gap(6))

    def show(self):
        on = self._current() is True
        if self.box.GetValue() != on:
            self.box.SetValue(on)

    def _on_box(self, _event):
        on = self.box.GetValue()
        refusal = self._guard() if self._guard else None
        if refusal:
            self.box.SetValue(not on)
            self.page.frame.say(refusal)
            return
        if self._working:
            self.page.frame.say(self._working(on))
        self._pressed_at = time.monotonic()
        call(self.page, self._send, on, done=lambda reply: self._returned(on, reply))

    def _returned(self, on, reply):
        wait_ms = int((self.REPLY_AFTER_S - (time.monotonic() - self._pressed_at)) * 1000)
        if wait_ms > 0:
            wx.CallLater(wait_ms, self._speak, reply)
        else:
            self._speak(reply)
        if reply.get("ok"):
            self._remember(on)
            if self._accepted:
                self._accepted(reply)
        else:
            self.show()

    def _speak(self, reply):
        if self.box:                 # the page may have gone in the wait
            self.page.frame.reply(self.box, reply)


class Slider:
    """A labelled slider from `lo` to `hi`. `words(value)` is its value as the screen reader reads
    it. With `real_unit`, those words carry a unit, and the speech setting (`desk_labels.value_words`)
    decides whether the percent along the slider's travel is said instead or as well. `send(value)`
    goes through `LatestWins`. Only a refusal is spoken: the screen reader has already read the new
    value, so a success would repeat it. A value the desk did not report shows at `unread` and reads
    "not read yet" until it is moved."""

    HANDS_OFF_S = 2.0      # long enough for the desk's echo of the last write to have arrived
    # While a slider keeps moving (an arrow key held), its newest value still goes out this often.
    # Only sliders: a list sending every item arrowed past would apply each one.
    MAX_WAIT_MS = 300
    # A value the desk pushes onto the FOCUSED slider waits until the pushes have stopped this long,
    # then lands once: the screen reader reads every value set on it, so an encoder turned from 55
    # to 70 would otherwise be counted out step by step, long after the knob has stopped.
    FOCUSED_SETTLE_MS = 400

    def __init__(self, page, parent, sizer, label, lo, hi, send, current, remember, words,
                 unread=None, accepted=None, real_unit=False):
        self.page = page
        self._accepted = accepted
        self._range = (lo, hi) if real_unit else None
        self.slider = labelled(parent, sizer, label,
                               lambda p: SliderCtrl(p, label, lo, hi, self._value_words))
        self._current = current
        self._remember = remember
        self._words = words
        self._unread = lo if unread is None else unread
        self.acc = self.slider.acc
        self._writer = LatestWins(page, send, self._done, max_wait_ms=self.MAX_WAIT_MS)
        self._moved_at = 0.0
        self._landing = None
        self.slider.Bind(wx.EVT_SLIDER, self._on_slider)

    def show(self):
        # Left alone while it is being moved: the desk pushes back each value written, and an
        # older one arriving would pull the slider back under the user's hand.
        if time.monotonic() - self._moved_at < self.HANDS_OFF_S:
            return
        if wx.Window.FindFocus() is self.slider:
            if self._landing is not None and self._landing.IsRunning():
                self._landing.Start(self.FOCUSED_SETTLE_MS)
            else:
                self._landing = wx.CallLater(self.FOCUSED_SETTLE_MS, self._land)
            return
        self._land()

    def retarget(self):
        """The slider now stands for something else (another source, another output): show its
        value at once, without waiting out the last move."""
        self._moved_at = 0.0
        self._land()

    def _land(self):
        if not self.slider or time.monotonic() - self._moved_at < self.HANDS_OFF_S:
            return
        value = self._current()
        value = self._unread if value is None else value
        if self.slider.GetValue() != value:
            self.slider.SetValue(value)

    def set_shown(self, shown):
        """Show or hide the slider with its label."""
        self.slider.GetContainingSizer().ShowItems(shown)

    def set_label(self, label):
        """Rename the slider, through the label that names it."""
        text = self.slider.GetContainingSizer().GetItem(0).GetWindow()
        if text.GetLabel() != label:
            text.SetLabel(label)
            self.slider.SetLabel(label)
            a11y.relabel(self.slider, label)

    def _on_slider(self, _event):
        self._moved_at = time.monotonic()
        self._writer.change(self.slider.GetValue())

    def _value_words(self):
        value = self.slider.GetValue()
        if self._current() is None and value == self._unread:
            return "not read yet"
        words = self._words(value)
        return range_words(words, value, *self._range) if self._range else words

    def _done(self, value, reply):
        if reply.get("ok"):
            self._remember(value)
            if self._accepted:
                self._accepted(reply)
            return
        self.page.frame.say(reply.get("message") or "Could not make that change.")
        if self._current() is not None:
            self.slider.SetValue(self._current())


class _Field:
    """What `Choice` and `Number` share. Arrowing either fires a change per step, so the writes go
    through `LatestWins`, which sends only the newest value once the control has been still for
    `DELAY_MS`; the reply is spoken once it has settled. `guard()` refuses before anything is
    sent."""

    DELAY_MS = 400     # longer than the gap between arrow presses, so arrowing through writes once

    def __init__(self, page, control, send, current, remember, description, guard, accepted):
        self.page = page
        self.control = control
        self._current = current
        self._remember = remember
        self._guard = guard
        self._accepted = accepted
        self.acc = a11y.describe(control, description)
        self._writer = LatestWins(page, send, self._done, settled=self._settled,
                                  delay_ms=self.DELAY_MS)

    def show(self):
        self._put(self._current())

    def _on_change(self, _event):
        refusal = self._guard() if self._guard else None
        if refusal:
            self.show()
            self.page.frame.say(refusal)
            return
        self._writer.change(self._get())

    def _done(self, value, reply):
        if reply.get("ok"):
            self._remember(value)
            if self._accepted:
                self._accepted(reply)
            return
        self.page.frame.say(reply.get("message") or "Could not make that change.")
        self.show()

    def _settled(self, _value, reply):
        if reply.get("ok"):
            self.page.frame.reply(self.control, reply, recent=True)


class Choice(_Field):
    """A list whose choice writes, for a value that replaces nothing (a pad's colour). A value
    whose write replaces something is applied by a button instead (PROJECT_GUIDE part 2). `items`
    is (value, label) pairs."""

    def __init__(self, page, parent, sizer, label, items, send, current, remember,
                 description="", guard=None, accepted=None):
        self._values = [value for value, _label in items]
        choice = labelled(parent, sizer, label, lambda p: wx.Choice(p))
        set_choices(choice, [text for _value, text in items])
        super().__init__(page, choice, send, current, remember, description, guard, accepted)
        choice.Bind(wx.EVT_CHOICE, self._on_change)

    def set_items(self, items):
        """Replace the (value, label) pairs; `show` then puts the current value back on them."""
        self._values = [value for value, _label in items]
        set_choices(self.control, [text for _value, text in items])

    def _get(self):
        return self._values[self.control.GetSelection()]

    def _put(self, value):
        index = self._values.index(value) if value in self._values else wx.NOT_FOUND
        if self.control.GetSelection() != index:
            self.control.SetSelection(index)


class Number(_Field):
    """A number box whose value writes, for a number the user knows rather than feels their way to
    (a MIDI control number): typing takes the digits, and the arrows still step by one. A typed
    value is sent on Enter or on leaving the box."""

    def __init__(self, page, parent, sizer, label, lo, hi, send, current, remember,
                 description="", guard=None, accepted=None):
        spin = labelled(parent, sizer, label, lambda p: wx.SpinCtrl(
            p, min=lo, max=hi, size=dip(p, 90), style=wx.SP_ARROW_KEYS | wx.TE_PROCESS_ENTER))
        super().__init__(page, spin, send, current, remember, description, guard, accepted)
        spin.Bind(wx.EVT_SPINCTRL, self._on_change)

    def _get(self):
        return self.control.GetValue()

    def _put(self, value):
        if value is not None and self.control.GetValue() != value:
            self.control.SetValue(value)


def percent_words(value):
    """A slider's value in words, for one that runs 0 to 100."""
    return f"{value} percent"


def channel_level_words(value):
    """A channel level slider's value (0 to 100) in words: unity, decibels or percent, as the
    speech setting chooses."""
    return desk_labels.channel_level_words(value / 100)


def set_choices(choice, labels) -> bool:
    """Replace a wx.Choice's items only when they differ: replacing them under the focus makes the
    screen reader read the list again. True when they were replaced, which clears the selection."""
    if [choice.GetString(i) for i in range(choice.GetCount())] == labels:
        return False
    choice.Set(labels)
    return True


class AppliedChoice:
    """A list whose choice takes effect only on its Apply button. It shows the desk's value, but
    moves the selection only when that value, or what the list is showing, changes: the page
    redraws for every push (a co-host's fader), and a choice made but not yet applied must
    survive that."""

    def __init__(self, choice):
        self.choice = choice
        self._values = []
        self._shown = None           # (context, value) last put on the list

    def show(self, values, current, labels=None, context=None, force=False):
        """`values` are the items' values in list order and `current` the desk's. `labels` replaces
        the items when they differ. `context` names what the list is for (an output, a fader), so
        moving to another selects its value. `force` selects the desk's value whatever is chosen,
        as after an Apply the desk refused."""
        replaced = labels is not None and set_choices(self.choice, labels)
        self._values = list(values)
        if force or replaced or (context, current) != self._shown:
            self._shown = (context, current)
            self.choice.SetSelection(self._values.index(current) if current in self._values
                                     else wx.NOT_FOUND)
