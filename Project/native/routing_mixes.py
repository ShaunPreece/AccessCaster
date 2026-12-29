"""Routing's Output mixes page: which output to look at, the mix type it carries and, on a Custom
mix, each source's place in that sub-mix. Then the mix presets and the reset of every output.

A source in a Custom sub-mix is in one of the three states of the desk's link button: muted, linked
to its fader, or unlinked at a level of its own. The page shows one source at a time, chosen from a
list. Its state is two check boxes rather than a list of three, because a list applies each state
arrowed past, and passing through muted or a relink clears the source's level.
"""
import wx
import wx.lib.scrolledpanel as scrolled

import output_mixes
import paths
from desk_labels import CUSTOM, MIX_MINUS
from native import a11y
from native.calls import call
from native.controls import AppliedChoice, Slider, Switch, channel_level_words, set_choices
from native.dialogs import DeletePresetDialog, FormDialog, NameDialog, confirm
from native.pages import dip, gap, group, labelled, page_body, select

TITLE = "Output mixes"
READ_ONLY = "Changing output mixes is not enabled on this device yet."


class OutputMixesPage(scrolled.ScrolledPanel):
    def __init__(self, section, model, previous=None):
        super().__init__(section.frame.host)
        self.Hide()
        self.section = section
        self.frame = section.frame
        self.model = model
        self.outputs = model["outputs"]
        self.read_only = model["read_only"]
        self._busy = False
        self._schemes = []
        sizer, parent = page_body(self)

        self.output = labelled(parent, sizer, "Output to configure", lambda p: wx.Choice(
            p, choices=[o["label"] for o in self.outputs]))
        self.output.SetSelection(previous.output.GetSelection() if previous else 0)
        self.output.Bind(wx.EVT_CHOICE, lambda _e: self._show_output())

        self.mode = labelled(parent, sizer, "Mix type for this output", lambda p: wx.Choice(p))
        self.mode_applied = AppliedChoice(self.mode)
        self.mode_acc = a11y.describe(self.mode)
        # Applied by the button, never by the list: arrowing a closed list fires a change per item,
        # and each would change what the output's listener hears.
        apply_mode = wx.Button(parent, label="Confirm mix type change")
        apply_mode.Bind(wx.EVT_BUTTON, self._on_apply_mode)
        sizer.Add(apply_mode, 0, wx.ALL, gap(6))

        self.sources_sizer, sources = group(parent, sizer, "Sources")
        self.sources_box = sources
        self.sources = _SourceEditor(self, sources, self.sources_sizer, model["sources"],
                                     previous.sources if previous else None)

        self._build_schemes(parent, sizer)
        self._build_reset(parent, sizer)
        self._show_output()
        self.SetupScrolling(scroll_x=False)
        self.read_schemes()

    # ---- the output shown ------------------------------------------------------------------

    @property
    def current(self):
        return self.outputs[max(self.output.GetSelection(), 0)]

    @property
    def matrix(self):
        return self.section.desk.matrix

    def _mode(self):
        """The current output's mode as the desk last reported it, or None."""
        if not self.matrix.get("ok"):
            return None
        return self.matrix["modes"].get(self.current["index"])

    @property
    def output_index(self):
        return self._output_index

    def excluded(self, source):
        excluded = (self.matrix.get("excluded") or {}).get(self.current["index"]) or {}
        return excluded.get(source)

    def cell(self, source, output=None):
        """The source's level, link and offset in `output`, by default the shown one, or {} when
        unread."""
        mix = self.section.desk.levels.get("mix") or {}
        if not mix.get("ok"):
            return {}
        output = self._output_index if output is None else output
        return ((mix.get("levels") or {}).get(output) or {}).get(source) or {}

    def refused(self):
        return READ_ONLY if self.read_only else None

    def _show_output(self):
        """Put the chosen output on every control: its mix, and its sources' names and states."""
        out = self.current
        self._output_index = out["index"]
        self.sources_box.SetLabel(f"Sources in {out['label']}")
        self._show_mode(retarget=True)

    def _show_mode(self, force=False, retarget=False):
        out = self.current
        mode = self._mode()
        self.mode_applied.show([value for value, _label in out["modes"]], mode,
                               labels=[label for _value, label in out["modes"]],
                               context=out["key"], force=force)
        label = dict(out["modes"]).get(mode)
        if mode is None:
            self.mode_acc.description = (self.matrix.get("reason")
                                         or "The desk's current mix could not be read.")
        elif mode == MIX_MINUS:
            self.mode_acc.description = f"{label}: every source except this output's own."
        elif mode == CUSTOM:
            self.mode_acc.description = f"{label}: each source muted, linked or at its own level."
        else:
            self.mode_acc.description = f"{label}: every source."
        # The sources are shown only on a Custom mix. On any other the desk ignores the
        # cross-points it has stored, so they would describe a mix the output does not carry.
        # The editor then hides what its source's state has no use for, after the group has
        # shown everything.
        custom = mode == CUSTOM
        if custom != self.sources_sizer.GetStaticBox().IsShown():
            focus = wx.Window.FindFocus()
            if not custom and focus is not None and self.sources_box.IsDescendant(focus):
                self.mode.SetFocus()
            self.sources_sizer.ShowItems(custom)
            self.sources_box.Show(custom)
            self.relayout()
        if custom:
            self.sources.show(retarget=retarget)

    def show(self):
        """Put the desk state's mixes on every control, and read the presets again."""
        self._show_mode()
        self.read_schemes()

    def show_outputs(self, outputs):
        """A push changed the mode or mix of `outputs`."""
        if self.current["index"] in outputs:
            self._show_mode()

    def show_levels(self):
        """The desk's levels, links or offsets changed."""
        if self._mode() == CUSTOM:
            self.sources.show()

    def relayout(self):
        self.Layout()
        self.SetupScrolling(scroll_x=False, scrollToTop=False)

    # ---- writes ----------------------------------------------------------------------------

    def _refused(self):
        """A sentence when the matrix cannot be written now, or None."""
        if self.read_only:
            return READ_ONLY
        if self._busy:
            return "Still changing the output mixes. Wait for that to finish."
        return None

    def _on_apply_mode(self, event):
        source = event.GetEventObject()
        refusal = self._refused()
        index = self.mode.GetSelection()
        if refusal or index == wx.NOT_FOUND:
            self.frame.say(refusal or "Choose a mix type first.")
            return
        out = self.current
        mode = out["modes"][index][0]
        if mode == self._mode():
            self.frame.say(f"{out['label']} is already on {out['modes'][index][1]}.")
            return

        def applied(reply):
            self.frame.reply(source, reply)
            if reply.get("ok"):
                # Leaving or entering Custom moves the output's cross-points too.
                self.section.desk.refresh()
            else:
                self._show_mode(force=True)
        call(self, output_mixes.action_set_output_mode, out["index"], mode, done=applied)

    def _run(self, source, busy_text, fn, *args):
        """A write that takes several seconds (a mix preset, the reset): spoken as it starts and as
        it ends, and the mixes read again after it."""
        self._busy = True
        self.frame.say(busy_text)

        def done(reply):
            self._busy = False
            self.frame.reply(source, reply)
            self.section.desk.refresh()
        call(self, fn, *args, done=done)

    # ---- mix presets -----------------------------------------------------------------------

    def _build_schemes(self, parent, sizer):
        self.scheme = labelled(parent, sizer, "Mix preset", lambda p: wx.Choice(p))
        a11y.describe(self.scheme, "Output mixes only, never channels, processing or pads.")
        self.scheme.Bind(wx.EVT_CHOICE, lambda _e: self._show_scheme())
        apply = wx.Button(parent, label="Apply preset")
        apply.Bind(wx.EVT_BUTTON, self._on_apply_scheme)
        # The selected preset's description is read on the button that acts on it rather than on
        # the list, so arrowing the list reads only the names.
        self.apply_acc = a11y.describe(apply)
        save = wx.Button(parent, label="Save as a preset...")
        save.Bind(wx.EVT_BUTTON, self._on_save_scheme)
        delete = wx.Button(parent, label="Delete a preset...")
        delete.Bind(wx.EVT_BUTTON, self._on_delete_scheme)
        for button in (apply, save, delete):
            sizer.Add(button, 0, wx.ALL, gap(6))

    def read_schemes(self, prefer=None):
        """Read the preset list (files, not the desk). `prefer` is a saved preset's name to choose
        once it is there."""
        def read(reply):
            if reply.get("ok"):
                self._fill_schemes(reply, prefer)
        call(self, output_mixes.read_routing_schemes, done=read)

    def _fill_schemes(self, data, prefer):
        chosen = self._scheme()
        schemes = [{"builtin": True, "name": b["id"], "label": b["name"],
                    "text": _scheme_text(b["name"], b.get("scope")),
                    "description": b["description"], "destructive": b["destructive"]}
                   for b in data.get("builtins") or []]
        schemes += [{"builtin": False, "name": s["name"], "label": s["name"],
                     "text": _scheme_text(s["name"], s.get("scope")),
                     "description": s.get("description") or "", "destructive": False}
                    for s in data.get("saved") or []]
        self._schemes = schemes
        set_choices(self.scheme, [s["text"] for s in schemes])
        keys = [(s["builtin"], s["name"]) for s in schemes]
        want = (False, prefer) if prefer else (
            (chosen["builtin"], chosen["name"]) if chosen else None)
        select(self.scheme, keys.index(want) if want in keys else (0 if keys else wx.NOT_FOUND))
        self._show_scheme()

    def _scheme(self):
        index = self.scheme.GetSelection()
        return self._schemes[index] if 0 <= index < len(self._schemes) else None

    def _show_scheme(self):
        scheme = self._scheme()
        self.apply_acc.description = (scheme["description"] if scheme
                                      else "No mix presets on this device.")

    def _on_apply_scheme(self, event):
        source = event.GetEventObject()
        scheme = self._scheme()
        refusal = self._refused()
        if refusal or scheme is None:
            self.frame.say(refusal or "There is no mix preset to apply.")
            return
        if scheme["destructive"] and not confirm(
                self, f"Apply {scheme['label']}?",
                f"{scheme['description']}\n\nIt is reversible by setting the mixes again, by "
                "applying another preset, or by restoring a saved profile.", "Apply preset"):
            self.frame.say("Cancelled. The output mixes were not changed.")
            return
        self._run(source, f"Applying {scheme['label']}, please wait.",
                  output_mixes.action_apply_routing_scheme, scheme["name"], scheme["builtin"])

    def _on_save_scheme(self, event):
        source = event.GetEventObject()
        if self.read_only:
            self.frame.say(READ_ONLY)
            return
        own = [s["name"] for s in self._schemes if not s["builtin"]]
        with SavePresetDialog(self, self.current, own) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return
            reply = dialog.result
        self.frame.reply(source, reply)
        self.read_schemes(prefer=reply.get("name"))

    def _on_delete_scheme(self, event):
        source = event.GetEventObject()
        own = [s for s in self._schemes if not s["builtin"]]
        if not own:
            self.frame.say("There are no presets of your own to delete.")
            return
        with DeletePresetDialog(self, [s["name"] for s in own],
                                [s["text"] for s in own]) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return
            name = dialog.chosen()

        def deleted(reply):
            self.frame.reply(source, reply)
            if reply.get("ok"):
                self.read_schemes()
        call(self, output_mixes.action_delete_routing_scheme, name, done=deleted)

    # ---- reset -----------------------------------------------------------------------------

    def _build_reset(self, parent, sizer):
        reset = wx.Button(parent, label="Reset all output mixes")
        a11y.describe(reset, "Headphones, monitor, recording and USB 1 go back to Main Mix; "
                             "Bluetooth, Chat, USB 2 and CallMe to Mix Minus, all following the "
                             "faders. Wipes any custom mix.")
        reset.Bind(wx.EVT_BUTTON, self._on_reset)
        sizer.Add(reset, 0, wx.ALL, gap(6))

    def _on_reset(self, event):
        source = event.GetEventObject()
        refusal = self._refused()
        if refusal:
            self.frame.say(refusal)
            return
        if not confirm(self, "Reset all output mixes?",
                        "This puts every output back to its normal mix and every source back in "
                        "each output, following the faders. Any custom mixes you have set are "
                        "wiped, including Chat with only your mic.\n\nIt is reversible by setting "
                        "them again, or by restoring a saved profile.", "Reset outputs"):
            self.frame.say("Cancelled. The output mixes were not changed.")
            return
        self._run(source, "Resetting every output mix, please wait.",
                  output_mixes.action_reset_all_outputs)


def _scheme_text(name, scope):
    """A preset's name in the list, tagged with its scope unless it writes every output."""
    return name if not scope or scope == "every output" else f"{name}, {scope}"


class SavePresetDialog(FormDialog):
    """A name for the new preset, and whether it holds every output's mix or only `output`'s. One
    output's preset leaves every other output alone when applied, so it is the kind that is safe
    mid-show. Save runs here, asking first before it replaces one of `existing`, so a name the
    save refuses leaves the dialog open on it."""

    def __init__(self, parent, output, existing):
        super().__init__(parent, "Save the mixes as a preset", "Save", "Preset not saved")
        self._output = output
        self._existing = existing
        self.sizer.Add(wx.StaticText(self, label="Name"), 0, wx.LEFT | wx.TOP, gap(10))
        self.name_box = wx.TextCtrl(self, size=dip(self, 300))
        self.name_box.SetMaxLength(NameDialog.MAX_NAME)
        a11y.describe(self.name_box, NameDialog.RULE)
        self.sizer.Add(self.name_box, 0, wx.ALL, gap(10))
        self.scope = wx.RadioBox(self, label="What to save",
                                 choices=["Every output's mix", f"Only the {output['label']} mix"],
                                 style=wx.RA_SPECIFY_ROWS)
        self.sizer.Add(self.scope, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, gap(10))
        self.finish_layout()

    def request(self):
        name = self.name_box.GetValue().strip()
        if not paths.safe_name(name):
            self.name_box.SetFocus()
            return NameDialog.RULE if name else "Type a name for the preset first."
        one_output = self.scope.GetSelection() == 1
        if name in self._existing and not confirm(
                self, f"Replace the mix preset {name}?",
                "A saved preset of that name already exists. Saving replaces it with "
                + (f"the {self._output['label']} mix" if one_output else "the desk's mixes")
                + " as it is now.", "Replace preset"):
            self.name_box.SetFocus()
            return None
        only = self._output["key"] if one_output else ""
        return lambda: output_mixes.action_save_routing_scheme(name, only)


class _SourceEditor:
    """The shown Custom sub-mix, one source at a time. A list of the sources, each item saying its
    state, then the chosen source's Mute, its Link to its fader and its level in this output.
    Linked, the level is the fader's plus an offset, and moving the slider sets that offset, which
    the source keeps as the fader moves, as on the desk's own screen; unlinked, the level is its
    own. While the source is muted only the mute is shown, and while its link is unread the slider
    is not.

    An item's words leave out anything that moves with a fader (a linked level), so a push does not
    rewrite the list under the focus."""

    def __init__(self, page, parent, sizer, sources, previous=None):
        self.page = page
        self.sources = sources
        self._index = sources[0]["index"] if sources else None
        self._moved = None               # (output, source) the slider last moved for
        self.list = labelled(parent, sizer, "Source", lambda p: wx.Choice(
            p, choices=[s["label"] for s in sources]))
        select(self.list, self._same_source(previous))
        self.list.Bind(wx.EVT_CHOICE, lambda _e: self.show(retarget=True))
        self.mute = Switch(
            page, parent, sizer, "Mute",
            send=lambda on: output_mixes.action_set_cross_point(page.output_index,
                                                                 self._index, on),
            current=lambda: page.excluded(self._index), remember=lambda _on: None,
            guard=page.refused, accepted=self._reread)
        self.link = Switch(
            page, parent, sizer, "Link to its fader",
            send=lambda on: output_mixes.action_set_cross_point_link(page.output_index,
                                                                      self._index, on),
            current=lambda: page.cell(self._index).get("linked"), remember=lambda _on: None,
            guard=page.refused, accepted=self._reread)
        self.level = Slider(page, parent, sizer, "Level", 0, 100, self._send, self._percent,
                            lambda _value: None, words=channel_level_words)
        # Bound after the Slider's own handler, so it runs first: a write still waiting when
        # another source is chosen goes to the source it was moved for.
        self.level.slider.Bind(wx.EVT_SLIDER, self._on_slider)

    def _same_source(self, previous):
        """Where `previous`'s chosen source is in this list, which linking or unlinking a pair
        rearranges: a mic now in a pair is found at the pair, and a pair now apart at its lower
        mic."""
        if previous is None or not previous.sources:
            return 0
        carried = set(previous.sources[max(previous.list.GetSelection(), 0)]["carries"])
        return next((n for n, s in enumerate(self.sources) if carried & set(s["carries"])), 0)

    def _reread(self, _reply):
        """A link request is a record, not a property write, so what it does to mixLink and the
        level never reaches the desk model as sent: only a read shows it."""
        self.page.section.desk.refresh()

    def _on_slider(self, event):
        self._moved = (self.page.output_index, self._index)
        event.Skip()

    def _percent(self):
        level = self.page.cell(self._index).get("level")
        return None if level is None else max(0, min(100, round(level * 100)))

    def _send(self, pct):
        """On a worker thread: by the link state and fader position last read, an offset or a
        level of its own."""
        output, source = self._moved
        cell = self.page.cell(source, output)
        if cell.get("linked") and cell.get("anchor") is not None:
            return output_mixes.action_set_linked_level(output, source, pct, cell["anchor"])
        if cell.get("linked") is False:
            return output_mixes.action_set_cross_point_level(output, source, pct)
        return {"ok": False, "message": "This source's link could not be read. Press F5."}

    def _name(self, source):
        out = self.page.current
        return (f"{source['label']} back into itself" if source["key"] == out["key"]
                else source["label"])

    def _item(self, source):
        """A source as the list says it: its name and its state in this output."""
        name = self._name(source)
        if self.page.excluded(source["index"]) is True:
            return f"{name}, muted"
        cell = self.page.cell(source["index"])
        if cell.get("linked"):
            offset = round((cell.get("offset") or 0) * 100)
            return (f"{name}, linked, {output_mixes.offset_words(offset)}" if offset
                    else f"{name}, linked")
        if cell.get("linked") is False and cell.get("level") is not None:
            return f"{name}, own level {max(0, round(cell['level'] * 100))} percent"
        return name

    def show(self, retarget=False):
        """Put the shown output's sources on the list and the chosen one on its controls.
        `retarget` when the choice of source or output has just changed, so the slider shows the
        new one's level at once rather than waiting out the last move."""
        for n, source in enumerate(self.sources):
            text = self._item(source)
            if self.list.GetString(n) != text:
                self.list.SetString(n, text)
        if not self.sources:
            return
        source = self.sources[max(self.list.GetSelection(), 0)]
        self._index = source["index"]
        name = self._name(source)
        for box, label in ((self.mute.box, f"Mute {name}"),
                           (self.link.box, f"Link {name} to its fader")):
            if box.GetLabel() != label:
                box.SetLabel(label)
        self.level.set_label(f"{name} level")
        self.mute.show()
        self.link.show()
        if retarget:
            self.level.retarget()
        else:
            self.level.show()
        cell = self.page.cell(self._index)
        muted = self.page.excluded(self._index) is True
        linked = None if muted else cell.get("linked")
        if linked:
            offset = round((cell.get("offset") or 0) * 100)
            self.level.acc.description = f"Linked: {output_mixes.offset_words(offset)}."
        elif linked is False:
            self.level.acc.description = "Own level: stays put when its fader moves."
        self._show_only(link=not muted, level=linked is not None)

    def _show_only(self, link, level):
        """Hide what the source's state has no use for, moving the focus off it first."""
        changed = False
        for window, shown in ((self.link.box, link), (self.level.slider, level)):
            if window.IsShown() == shown:
                continue
            changed = True
            if not shown and wx.Window.FindFocus() is window:
                self.mute.box.SetFocus()
            if window is self.link.box:
                window.Show(shown)
            else:
                self.level.set_shown(shown)
        if changed:
            self.page.relayout()


