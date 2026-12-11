"""The native window's App settings and Help (Project/native/app_settings_section.py,
shortcuts_page.py and help_section.py), offline: each shortcut listed with what it does and its
keys, the selection kept across a write and moved to a neighbour on a delete, the pad keys switch
partly ticked, the restore question counting what is lost, the voices and outputs offered from what
Windows reports, the Windows level shown only for a stream that has one, the after-update report
waiting for the window to come to the front and its support dialog, and the help split into
topics read from help.txt with the running version. Nothing is shown and nothing touches a
desk.

Run: python DevTools/test_native_app_settings.py
"""
from __future__ import annotations

import sys

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _a11y
import _testkit
import shortcuts
import wx
from _native_fakes import FakeFrame
from _testkit import check, check_in, check_true, patched
from native import app_settings_section, help_section, shortcuts_page
from version import __version__
from wording import OS_NAME

app = wx.App()


MODIFIERS = [{"id": "ctrl", "label": "Ctrl"}, {"id": "alt", "label": "Alt"},
             {"id": "win", "label": "Windows"}, {"id": "shift", "label": "Shift"}]


def row(id_, label, key, enabled=True, problem=""):
    return {"id": id_, "command": label.lower(), "label": label, "key": key, "mods": [],
            "enabled": enabled, "speak": True, "combo": f"Ctrl+Alt+{key}", "problem": problem}


def state(rows, pad_set="none", enabled=True):
    return {"ok": True, "enabled": enabled, "shortcuts": rows, "mods": ["ctrl", "alt"],
            "default_mods": ["ctrl", "alt"], "modifiers": MODIFIERS, "keys": ["A", "B", "C"],
            "pad_set": pad_set, "default_count": 5, "default_pad_count": 12}


# ---- what each shortcut is called ------------------------------------------------------------
check("a shortcut is what it does and its keys", shortcuts_page.item_text(row("1", "Record", "R")),
      "Record, Ctrl+Alt+R")
check("one switched off says so", shortcuts_page.item_text(row("1", "Record", "R", enabled=False)),
      "Record, off")
check("one Windows refused says why",
      shortcuts_page.item_text(row("1", "Record", "R", problem="in use")),
      "Record, Ctrl+Alt+R, not working: in use")
check("the keys held are joined with and", shortcuts_page.mods_text(
    state([]), ["ctrl", "alt", "shift"]), "Ctrl, Alt and Shift")
check("the restore question counts what is lost", shortcuts_page.restore_text(
    state([row("1", "Record", "R")])),
      "This replaces your 1 shortcut with the 5 standard ones and the 12 SMART pad keys, all on "
      "Ctrl and Alt. Anything you have added or changed is lost.")
check("Add offers the first key nothing switched on uses",
      shortcuts_page.first_free_key(state([row("1", "Record", "A"),
                                           row("2", "Mute", "B", enabled=False)])), "B")

# ---- the shortcuts page ----------------------------------------------------------------------
frame = FakeFrame()
section = type("S", (), {"frame": frame})()
page = shortcuts_page.ShortcutsPage(section)
check("before a read Add refuses", (page._on_add(None), frame.said[-1])[1],
      "The shortcuts have not been read yet.")
rows = [row("1", "Record", "A"), row("2", "Mute", "B"), row("3", "Solo", "C")]
page.show(state(rows, pad_set="some"))
check("every shortcut is listed",
      [page.list.GetString(i) for i in range(page.list.GetCount())],
      ["Record, Ctrl+Alt+A", "Mute, Ctrl+Alt+B", "Solo, Ctrl+Alt+C"])
check("the pad keys switch is partly ticked when some are bound",
      page.pad_set.Get3StateValue(), wx.CHK_UNDETERMINED)
check("the keys button names the keys held", page.mods.GetLabel(),
      "Change the keys to hold, now Ctrl and Alt")
page.list.SetSelection(1)
page.show(state(rows + [row("4", "Bank up", "D")]))
check("the selection survives a write", page._chosen()["id"], "2")
page.show(state(rows, enabled=False))
check_in("shortcuts off is in the list's description", "none of these combinations is in use",
         page.list_acc.description)

deleted = []
said_before = len(frame.said)
sync = (shortcuts_page, {"call": lambda _o, fn, *a, done=None: done(fn(*a)),
                         "confirm": lambda *a: True})
with patched(sync, (shortcuts, {"action_delete": lambda id_: (
        deleted.append(id_), {"ok": True, "state": state([r for r in rows if r["id"] != id_])})[1]}),
        (wx, {"CallLater": lambda ms, fn, *a: fn(*a)})):
    page.show(state(rows))
    page.list.SetSelection(1)
    page._delete()
check("Delete deletes the shortcut chosen", deleted, ["2"])
check("and the next one is chosen", page._chosen()["id"], "3")
check("a delete that worked says nothing more", len(frame.said), said_before)
with patched(sync, (shortcuts, {"action_delete": lambda id_: {
        "ok": True, "state": state([r for r in rows if r["id"] != id_])}}),
        (wx, {"CallLater": lambda ms, fn, *a: fn(*a)})):
    page.show(state(rows))
    page.list.SetSelection(2)
    page._delete()
check("deleting the last one chooses the one before", page._chosen()["id"], "2")
page.show(state([]))
check("an empty list says how to start", page.list.GetString(0), shortcuts_page.EMPTY)
check("and Enter on it refuses", (page._edit(), frame.said[-1])[1],
      "You have no shortcuts yet. Add one first.")

# ---- announcements ---------------------------------------------------------------------------
frame = FakeFrame()
section = type("S", (), {"frame": frame})()
announcements = app_settings_section.AnnouncementsPage(section)
check("before a read a switch refuses", announcements._unread(),
      "The announcement settings have not been read yet.")
announcements.show({"on": True, "levels": False, "mute_tones": False, "clip_warning": True,
                    "record_feedback": "tone", "custom_names_only": True, "remember": False,
                    "volume": 60, "voice": "Zira",
                    "output": "", "voices": ["David", "Zira"], "outputs": []})
check("each switch shows its setting", [s.box.GetValue() for s in announcements.switches],
      [True, False, False, True, True, False])
check("recording's sound is a choice of three, showing the setting",
      (announcements.record_feedback.control.GetCount(),
       announcements.record_feedback.control.GetStringSelection()), (3, "Play a tone"))
check("the voices are the system's own, after the default",
      [announcements.voice.control.GetString(i)
       for i in range(announcements.voice.control.GetCount())],
      [f"{OS_NAME} default voice", "David", "Zira"])
check("the chosen voice is selected", announcements.voice.control.GetSelection(), 2)
check("no outputs refuses a choice and says why", announcements._no_choice("outputs"),
      f"{OS_NAME} reported no outputs to this computer, so there is nothing to choose.")
check("the volume is read in percent", announcements.volume._value_words(), "60 percent")

# ---- the report after an update --------------------------------------------------------------
class InactiveFrame(wx.Frame):
    """A window that has not yet come to the front."""

    def __init__(self):
        super().__init__(None)
        self.host = wx.Panel(self)
        self.host.SetSizer(wx.BoxSizer(wx.VERTICAL))
        self.active = False
        self.said = []

    def IsActive(self):
        return self.active

    def say(self, text, recent=False):
        self.said.append(text)


def run_timers(ms):
    wx.CallLater(ms, app.ExitMainLoop)
    app.MainLoop()


FAILED = "The update did not install, and AccessCaster is still on version 9.9.8."
waiting = [{"kind": "failed", "text": FAILED}]
opened = []
reports = (app_settings_section.app_updates,
           {"report_waiting": lambda: bool(waiting), "take_report": lambda: waiting.pop()})
inactive = InactiveFrame()
updates = app_settings_section.UpdatesPage(type("S", (), {"frame": inactive})())
with patched(reports, (app_settings_section, {
        "call": lambda _o, fn, *a, done=None: done(fn(*a)),
        "updated": lambda _parent, line, _say: opened.append(line)})):
    updates.take_report()
    check("the report waits while the window is not in front", (len(waiting), inactive.said),
          (1, []))
    inactive.active = True
    inactive.ProcessEvent(wx.ActivateEvent(wx.wxEVT_ACTIVATE, True))
    check("coming to the front takes it", len(waiting), 0)
    check("but says a failure only once the screen reader has read the window", inactive.said, [])
    run_timers(app_settings_section.AFTER_FOCUS_MS + 150)
    check("then says it", inactive.said, [FAILED])
    inactive.ProcessEvent(wx.ActivateEvent(wx.wxEVT_ACTIVATE, True))
    run_timers(app_settings_section.AFTER_FOCUS_MS + 150)
    check("and only once", len(inactive.said), 1)

    waiting.append({"kind": "updated", "text": "AccessCaster is now version 9.9.9."})
    updates.take_report()
    run_timers(150)
    check("an update that took opens its dialog instead of saying a line",
          (opened, inactive.said[1:]), (["AccessCaster is now version 9.9.9."], []))
inactive.Destroy()

# ---- the dialog after an update ---------------------------------------------------------------
from native import update_dialogs  # noqa: E402

shown, browsed, said = [], [], []


def show_modal(dialog):
    texts = [w.GetLabel() for w in dialog.GetChildren() if isinstance(w, wx.StaticText)]
    buttons = [w for w in dialog.GetChildren() if isinstance(w, wx.Button)]
    shown.append({"title": dialog.GetTitle(), "texts": texts,
                  "buttons": [b.GetLabel() for b in buttons],
                  "default": dialog.GetDefaultItem().GetLabel(),
                  "escape": dialog.GetEscapeId()})
    return answer[0]


answer = [update_dialogs.SUPPORT]
with patched((update_dialogs.TextDialog, {"ShowModal": show_modal}),
             (update_dialogs, {"open_support_page": lambda: browsed.append(1)})):
    update_dialogs.updated(None, "AccessCaster is now version 9.9.9.", said.append)
    got = shown[0]
    check("it is titled for the update", got["title"], "AccessCaster updated")
    check("it says the version first", got["texts"][0], "AccessCaster is now version 9.9.9.")
    check_true("then asks for support, signed", got["texts"][-1] == "Shaun."
               # Joined at whitespace: `Wrap` breaks a label where the platform's font makes it
               # wide, so the line breaks fall differently on each system.
               and any("If not, enjoy the update all the same." in " ".join(t.split())
                       for t in got["texts"]))
    check("its buttons", got["buttons"], ["Support this project", "Close"])
    check("it lands on Support", got["default"], "Support this project")
    check("Escape closes it", got["escape"], update_dialogs.CLOSE)
    check("Support opens the support page", browsed, [1])
    answer[0] = update_dialogs.CLOSE
    update_dialogs.updated(None, "AccessCaster is now version 9.9.9.", said.append)
    check("Close opens nothing", (browsed, said), ([1], []))

# ---- what the window asks as it comes to the front --------------------------------------------
from native import frame as frame_module  # noqa: E402

asks = []
window = type("W", (), {"check_updates": lambda self: asks.append("update"),
                        "install_firmware": lambda self: asks.append("firmware")})()
pending = {"update": True, "firmware": True}
dialog_open = [True]
with patched((frame_module, {"modal_dialogs": lambda: [object()] if dialog_open[0] else []}),
             (frame_module.app_updates, {"take_request": lambda: pending.pop("update", False)}),
             (frame_module.firmware_auto, {"take_ask": lambda: pending.pop("firmware", False)})):
    frame_module.MainFrame.ask_waiting(window)
    check("nothing is asked over another dialog", (asks, len(pending)), ([], 2))
    dialog_open[0] = False
    frame_module.MainFrame.ask_waiting(window)
    check("the app's own update first, on its own", asks, ["update"])
    frame_module.MainFrame.ask_waiting(window)
    check("the firmware the next time the window is in front", asks, ["update", "firmware"])
    frame_module.MainFrame.ask_waiting(window)
    check("and each only once", asks, ["update", "firmware"])

# ---- help ------------------------------------------------------------------------------------
topics = help_section.topics()
keys = [key for key, _title, _text in topics]
check("About comes first", topics[0][1], "About")
check_true("with the version running", topics[0][2].startswith(f"Version {__version__}."))
check_true("each named by its heading",
           any(title.startswith("Channels and Processing") for _k, title, _t in topics))
check("a key drops its shortcut", "channels-and-processing" in keys, True)
check_in("Troubleshooting keeps its parts in its text",
         "My desk has stopped responding",
         dict((key, text) for key, _title, text in topics)["troubleshooting"])
check_true("a term reads with its description",
           any("The landmark: The touchscreen." in text for _k, _t, text in topics))
check_true("no list item keeps its dash", not any(line.startswith("- ")
                                                  for _k, _t, text in topics
                                                  for line in text.splitlines()))
check_true("no topic is empty", all(text for _k, _t, text in topics))
check_true("no heading line reaches the text", not any(line.startswith("#")
                                                       for _k, _t, text in topics
                                                       for line in text.splitlines()))
for system, other in (("Windows", "Mac"), ("Mac", "Windows")):
    marked = help_section.topics(system=system)
    every_line = [line for _k, title, text in marked for line in [title, *text.splitlines()]]
    check_true(f"{system}'s help keeps no mark", not any(help_section._MARK.match(line)
                                                         for line in every_line))
    check("and has every topic, once", [key for key, _t, _x in marked], keys)
mac = dict((key, text) for key, _title, text in help_section.topics(system="Mac"))
windows = dict((key, text) for key, _title, text in help_section.topics(system="Windows"))
check_true("a Mac line reaches only the Mac", "Option, Shift and Command" in mac["app-settings"]
           and "Option, Shift and Command" not in windows["app-settings"])
check_true("a Windows line reaches only Windows", "Windows and B" in windows["getting-around-the-app"]
           and "Windows and B" not in mac["getting-around-the-app"])

_a11y.check_windows("App settings")
sys.exit(_testkit.finish())
