"""AccessCaster's own update: the decision, then the download and the hand-off to the installer.

`app_updates` checks, downloads and starts the installer; these dialogs ask and follow. Every
sentence is from `selfupdate.phrases`, most of them handed over in `app_updates`' replies. Nothing
installs without Install now.

The hand-off waits for the dialog: once the download is verified, `app_updates` does nothing until
`proceed`, which is called once the dialog cannot be stopped and the closing sentence has had time
to be read, since the installer closes this app. A screen reader cannot say when it has finished,
so the wait is estimated from the sentence's length.

The installer closes this app as Windows does at shutdown, which nothing can refuse, so an update
neither starts nor hands over while the desk is part-way through a change
(`desk_access.work_in_progress`).
"""
import wx

import app_updates
import desk_access
from selfupdate import phrases
from native.calls import call
from native.dialogs import JobDialog, TextDialog, paragraphs, report
from native.help_section import open_support_page
from native.pages import dip, gap

INSTALL, SKIP, LATER = wx.ID_OK, wx.ID_NO, wx.ID_CANCEL
SUPPORT, CLOSE = wx.ID_OK, wx.ID_CLOSE

# Under the new version's line in the dialog the first launch after an update opens.
SUPPORT_TEXT = ("I build AccessCaster in my own time, and every update takes many hours of "
                "building and testing on real hardware. If you're able to support that work, it "
                "would mean a great deal. If not, enjoy the update all the same.\n\nShaun.")
POLL_MS = 400
# The closing sentence's reading time, per character: about a default speech rate, so a faster one
# is never cut off, within a floor and a ceiling.
SPEAK_MS_PER_CHAR = 60
SPEAK_MIN_MS = 3000
SPEAK_MAX_MS = 10000


def reading_ms(sentence):
    return min(SPEAK_MAX_MS, max(SPEAK_MIN_MS, len(sentence) * SPEAK_MS_PER_CHAR))


class DecisionDialog(wx.Dialog):
    """What the update is and what changed, then Install now, Skip this version or Later.
    `ShowModal` returns INSTALL, SKIP or LATER. The focus lands on what changed."""

    def __init__(self, parent, offer):
        super().__init__(parent, title=offer["title"])
        sizer = wx.BoxSizer(wx.VERTICAL)
        paragraphs(self, sizer, offer["summary"])
        sizer.Add(wx.StaticText(self, label="What changed"), 0, wx.LEFT | wx.TOP, gap(12))
        notes = wx.TextCtrl(self, value=offer["notes"], size=dip(self, 460, 200),
                            style=wx.TE_MULTILINE | wx.TE_READONLY)
        sizer.Add(notes, 0, wx.ALL, gap(12))
        paragraphs(self, sizer, offer["after"])
        row = wx.BoxSizer(wx.HORIZONTAL)
        for button_id, label in ((INSTALL, "Install now"), (SKIP, "Skip this version"),
                                 (LATER, "Later")):
            row.Add(wx.Button(self, button_id, label), 0, wx.ALL, gap(5))
        sizer.Add(row, 0, wx.ALIGN_RIGHT | wx.ALL, gap(7))
        self.SetSizerAndFit(sizer)
        self.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(event.GetId()))
        self.SetEscapeId(LATER)
        # The start-up check opens this unasked, so Enter is the answer that changes nothing.
        self.FindWindow(LATER).SetDefault()
        self.CentreOnParent()


def decide(parent, offer, say):
    """Offer the update, and act on the answer. `say` speaks a reply on the window."""
    dialog = DecisionDialog(parent, offer)
    with dialog:
        answer = dialog.ShowModal()
    if answer == SKIP:
        call(parent, app_updates.skip, offer["version"],
             done=lambda reply: say(reply.get("message") or "Done."))
    elif answer == INSTALL:
        install(parent, offer, say)


def updated(parent, first_line, say):
    """The first launch after an update: the new version, then a request for support. It lands on
    Support this project; Close and Escape leave it. `say` speaks a browser that would not open."""
    dialog = TextDialog(parent, "AccessCaster updated", f"{first_line}\n\n{SUPPORT_TEXT}",
                        [(SUPPORT, "Support this project"), (CLOSE, "Close")],
                        default=SUPPORT, escape=CLOSE)
    with dialog:
        answer = dialog.ShowModal()
    if answer == SUPPORT:
        refusal = open_support_page()
        if refusal:
            say(refusal["message"])


def install(parent, offer, say):
    """Download, check and hand over, in a dialog that can be stopped until the installer is
    about to start."""
    follower = _Follower()
    job = JobDialog(parent, "Updating AccessCaster", offer["downloading"], follower.begin,
                    stop=app_updates.cancel, stop_label="Cancel")
    follower.version = offer["version"]
    with job:
        result = job.run()
    if result is None:
        return
    if result.get("cancelled"):
        say(result["message"])
        return
    report(parent, ("Update", "Update failed"), result)


class _Follower:
    """Drives the progress dialog: starts the download, follows its stages, and hands over."""

    def __init__(self):
        self.version = ""
        self.stage = None
        self.not_back = ""

    def begin(self, dialog):
        self.dialog = dialog
        busy = desk_access.work_in_progress()
        if busy:
            dialog.finish({"ok": False, "message": f"{busy} {phrases.AFTER_DESK_WORK}"})
            return
        call(dialog, app_updates.install, self.version, done=self._started)

    def _started(self, reply):
        if not reply.get("ok"):
            self.dialog.finish({"ok": False,
                                "message": reply.get("message") or phrases.COULD_NOT_START})
            return
        self.dialog.poll(app_updates.job, self._stage, every_ms=POLL_MS)

    def _stage(self, reply):
        job = reply.get("job")
        if not job or job["stage"] == self.stage:
            return
        first = self.stage is None
        self.stage = job["stage"]
        self.not_back = job.get("not_back") or ""
        # A retry with a damaged installer on disk goes checking, downloading, checking. The first
        # downloading is the dialog's opening text, so only a return to it is said.
        if self.stage == app_updates.CHECKING or (self.stage == app_updates.DOWNLOADING
                                                  and not first):
            self.dialog.say(job["message"])
        elif self.stage == app_updates.READY:
            busy = desk_access.work_in_progress()
            if busy:
                # Cancelling keeps the verified installer, so the next attempt skips the download.
                call(self.dialog, app_updates.cancel)
                self.dialog.finish({"ok": False,
                                    "message": f"{busy} {phrases.AFTER_DESK_WORK_KEPT}"})
                return
            # Nothing can stop it from here: the installer is about to close this app.
            self.dialog.hold()
            self.dialog.say(job["message"])
            wx.CallLater(reading_ms(job["message"]), self._proceed)
        elif self.stage == app_updates.FAILED:
            self.dialog.finish({"ok": False, "message": job["message"]})
        elif self.stage == app_updates.CANCELLED:
            self.dialog.finish({"ok": True, "cancelled": True, "message": job["message"]})

    def _proceed(self):
        call(self.dialog, app_updates.proceed, done=self._handed_over)

    def _handed_over(self, reply):
        if not reply.get("ok"):
            job = reply.get("job") or {}
            self.dialog.finish({"ok": False,
                                "message": job.get("message") or phrases.COULD_NOT_START})
            return
        wx.CallLater(app_updates.NOT_BACK_WITHIN_S * 1000, lambda: self.dialog and self.dialog.finish(
            {"ok": False, "message": self.not_back}))
