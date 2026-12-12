"""Keeping AccessCaster itself up to date: the background check, the notice, the decision, the
download and the hand-off to the installer.

THE RULE THE WHOLE FEATURE IS BUILT ON: checking is automatic, installing never is. An app that
rearranges itself unannounced is worst for a screen-reader user, who finds out by walking into the
change.

The index format, the signature check, the version comparison, the download and every sentence
belong to the `selfupdate` package. This module owns WHEN to ask, WHO is told, and the job the
window follows. It never imports the window: the window shows what `state()` and `job()` hand it.

WHEN IT CHECKS: once as the app starts (with one retry for a connection not up yet at sign-in),
and whenever the user asks, by F12, the Updates page or the tray menu. Nothing checks while the app
runs in the tray.

WHO IS TOLD WHAT:
  - The start-up check that finds a version asks in the WINDOW, with the decision dialog: at once
    if the window is in front, otherwise the next time it comes to the front (`ask_in_window`,
    installed by `tray.py`). A dialog is never opened over another program: Windows keeps a
    background app's window behind, and one that did come forward would take a keystroke meant
    for something else. Every other automatic outcome is silent.
  - A check the user asked for answers in the window, where it was asked.
  - The decision and the download are the window's, in its two update dialogs. The first launch
    after an update says how it went, there too.

HOW THE INSTALL ENDS. Download, then `ready`, and NOTHING HAPPENS until the window says `proceed`:
the progress dialog takes its controls away and gives the closing sentence time to be heard first,
because said after the installer starts it is cut off mid-word. A dialog that never says it
(closed, or gone) leaves the verified installer on disk and installs nothing, after
`PROCEED_WITHIN_S`.
"""
from __future__ import annotations

import datetime
import os
import shutil
import subprocess
import sys
import threading
import time

import paths
import settings_file
from selfupdate import check as checks
from selfupdate import checker, downloader, phrases, restart, signing
from selfupdate.versions import UpdateVersion
from version import __version__

# settings.json keys.
_AT_START_KEY = "app_update_at_start"
# The schedule a settings file from an older version carries instead of `_AT_START_KEY`, in days,
# where 0 was "only when I ask". Read for that file's first start and never written.
_DAYS_KEY = "app_update_days"
_LAST_CHECKED_KEY = "app_update_last_checked"
_SKIPPED_KEY = "app_update_skipped"
# "<version>|<installer path>", written just before the installer starts and read by the next
# launch, which is the only process that can say whether the install took.
_INSTALLING_KEY = "app_update_installing"

# How long after a start-up check that could not reach the server before the one retry. Started at
# sign-in, the app can come up before the network does.
RETRY_S = 60

# How long the window has, once the download is ready, to say `proceed`. Generous: it waits for a
# long sentence to be read first. Past it the dialog is taken to be gone.
PROCEED_WITHIN_S = 120

# An install and restart takes well under this. Past it, with this process still running, the
# installer has not closed it, so the install has not happened. Whole minutes: the sentence says it.
NOT_BACK_WITHIN_S = 180

# /VERYSILENT rather than /SILENT: under /SILENT Setup's progress window takes focus on its Cancel
# button, JAWS reads nothing from its bar, and a Space pressed into the wait cancels the install.
# /SUPPRESSMSGBOXES is deliberately NOT given: a Setup message box still shows under /VERYSILENT,
# and an error the user can read and answer beats one that is swallowed. /RESTARTAPPLICATIONS
# brings back the process `restart.register` registered; /NORESTART because nothing here justifies
# rebooting the machine.
INSTALLER_ARGS = ["/VERYSILENT", "/RESTARTAPPLICATIONS", "/NORESTART"]

# Detached, so the installer outlives the process that started it: Restart Manager is about to
# close this one.
_DETACHED = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP

# Said after the shared `phrases.settings_status`, because the firmware check is this app's alone.
FIRMWARE_TOO = (" The same setting has the connected desk checked for new firmware once each time "
                "AccessCaster starts.")

# Job stages, as the window reads them.
DOWNLOADING = "downloading"
CHECKING = "checking"
READY = "ready"
INSTALLING_STAGE = "installing"
FAILED = "failed"
CANCELLED = "cancelled"
_ACTIVE = (DOWNLOADING, CHECKING, READY)

# Installed by tray.py. `open_window()` shows and raises the window; `ask_in_window()` asks a
# waiting decision only if the window is already in front. Either way the window finds
# `_open_request` set and opens the decision. Both are None in a DevTools run, where there is no
# window: a found version is then only logged.
open_window = None
ask_in_window = None

_lock = threading.Lock()
# A check or a download is in flight. COVERS THE NETWORK CALL ONLY, never the decision: held across
# the dialog, Install would find it set and do nothing at all.
_busy = False
# The version the last check found and the user has not acted on, so the key and the tray item open
# the decision without going back to the network.
_offer = None
_job = None
# The window is to open the decision the next time it is in front.
_open_request = False
# What the last update did, from the far side of its restart: {"kind": "updated" | "failed", "text"}.
_report = None
_started = False


def running_version():
    """The version actually running, or None for a build whose own version cannot be read, which
    stops every check: offering an update on the strength of "we do not know what this is" would be
    the one way this feature could talk somebody into replacing a working app."""
    return UpdateVersion.parse(__version__)


def updates_dir() -> str:
    return paths.data_path("updates")


def _setting(key, default=None):
    return settings_file.load().get(key, default)


class _Job:
    """One download and hand-off. `cancel` is what the downloader asks after every block."""

    def __init__(self, offer):
        self.offer = offer
        self.stage = DOWNLOADING
        self.message = phrases.DOWNLOADING
        self.installer = None
        self.cancel = threading.Event()

    def payload(self) -> dict:
        return {"stage": self.stage, "message": self.message, "version": str(self.offer.version),
                "not_back": phrases.not_back(self.offer.version, NOT_BACK_WITHIN_S // 60)}


class _Watcher(downloader.Watcher):
    def __init__(self, job):
        self.job = job

    def downloading(self):
        with _lock:
            self.job.stage, self.job.message = DOWNLOADING, phrases.DOWNLOADING

    def checking(self):
        checker.log("checking the download")
        with _lock:
            self.job.stage, self.job.message = CHECKING, phrases.CHECKING_STAGE

    def cancelled(self):
        return self.job.cancel.is_set()


def _later(seconds, fn, *args) -> None:
    """Run `fn` once after `seconds`, on a daemon thread: a pending timer must not hold the process
    open when the app quits."""
    timer = threading.Timer(seconds, fn, args=args)
    timer.daemon = True
    timer.start()


# ---- start-up -----------------------------------------------------------------------------------

def start() -> None:
    """Report what the last update did, then make the start-up check. Called once, from
    `service.start`."""
    global _started
    if _started:
        return
    _started = True
    _read_outcome()
    if checks_at_start() and _auto_check_allowed():
        threading.Thread(target=_check_at_start, daemon=True, name="update-check").start()


def _check_at_start() -> None:
    """The start-up check, and its one retry when the server could not be reached. A version found
    is asked in the window (`_ask`)."""
    for wait in (0, RETRY_S):
        time.sleep(wait)
        result = _run_check()
        if result is None:
            # A check the user asked for is already running, and answers for itself.
            return
        if result.verdict != checks.COULD_NOT_CHECK:
            break
    if result.offer is not None:
        checker.log(f"version {result.offer.version} is available")
        _ask()


def _ask() -> None:
    """Have the window open the decision as soon as it is in front."""
    global _open_request
    with _lock:
        _open_request = True
    if ask_in_window is not None:
        ask_in_window()


def checks_at_start() -> bool:
    """Whether AccessCaster checks for a new version as it starts. The desk's firmware check
    (`firmware_auto`) follows the same setting, so one switch covers both. On by default."""
    settings = settings_file.load()
    if _AT_START_KEY in settings:
        return bool(settings[_AT_START_KEY])
    return str(settings.get(_DAYS_KEY, 1)) != "0"


def set_at_start(on: bool) -> dict:
    settings_file.update(**{_AT_START_KEY: bool(on)})
    return {"ok": True, **_settings_payload()}


def _auto_check_allowed() -> bool:
    """A dev run is not the user's installed copy, and an update started from one would replace
    the installed app from a process that is not it. Check for updates now still works there, which
    is how a published build gets tested. No key, no check: logged rather than silent, because "no
    release has happened" and "this build cannot check" look identical from outside."""
    if not getattr(sys, "frozen", False):
        return False
    if not signing.is_configured():
        checker.log("no public key is built in, so no check was made")
        return False
    return True


# ---- the check ----------------------------------------------------------------------------------

def _run_check():
    """One check, guarded so two never overlap: None when another is already running."""
    global _busy, _offer
    with _lock:
        if _busy:
            return None
        _busy = True
    try:
        result = checker.run(running_version(), _setting(_SKIPPED_KEY))
        if result.verdict != checks.COULD_NOT_CHECK:
            settings_file.update(**{_LAST_CHECKED_KEY: time.time()})
        with _lock:
            _offer = result.offer
        return result
    finally:
        with _lock:
            _busy = False


def check_now() -> dict:
    """Check for updates now, from the window: its button and F12. Opens the decision straight from
    a held offer rather than asking the network an answer it already has. A skipped version is
    offered like any other here: the skip silences the automatic check only."""
    global _offer
    if not signing.is_configured():
        return {"ok": False, "message": phrases.CANNOT_CHECK}
    with _lock:
        if _job is not None and _job.stage in _ACTIVE:
            return {"ok": False, "message": phrases.ALREADY_CHECKING}
    held = _decision_payload()
    if held is not None:
        return {"ok": True, "offer": held}
    result = _run_check()
    if result is None:
        return {"ok": False, "message": phrases.ALREADY_CHECKING}
    running = running_version()
    if result.verdict in (checks.AVAILABLE, checks.SKIPPED):
        with _lock:
            _offer = result.index
        return {"ok": True, "offer": _decision_payload()}
    if result.verdict == checks.UP_TO_DATE and running is not None:
        return {"ok": True, "message": phrases.up_to_date(running)}
    return {"ok": False, "message": phrases.COULD_NOT_CHECK}


def held_version():
    """The version waiting to be offered, or None. The tray's menu label reads it."""
    with _lock:
        return _offer.version if _offer is not None else None


def request_decision() -> None:
    """Open the window and check there: the tray menu's update item. A version already held opens
    the decision without going back to the network (`check_now`)."""
    global _open_request
    with _lock:
        _open_request = True
    if open_window is not None:
        open_window()


def take_request() -> bool:
    """True once per request; the window asks as it opens."""
    global _open_request
    with _lock:
        asked, _open_request = _open_request, False
    return asked


def _decision_payload():
    with _lock:
        offer = _offer
    running = running_version()
    if offer is None or running is None:
        return None
    return {"version": str(offer.version),
            "title": phrases.confirm_title(offer.version),
            "summary": phrases.confirm_summary(running, offer, datetime.date.today()),
            "notes": offer.notes,
            "after": phrases.CONFIRM_AFTER,
            # The progress dialog's first line, in place before it opens.
            "downloading": phrases.DOWNLOADING}


# ---- the decision -------------------------------------------------------------------------------

def skip(version: str) -> dict:
    """ONE EXACT VERSION, not "nothing newer than this": the next release is a new decision."""
    global _offer
    turned_down = UpdateVersion.parse(version)
    if turned_down is None:
        return {"ok": False, "message": phrases.OFFER_CHANGED}
    settings_file.update(**{_SKIPPED_KEY: str(turned_down)})
    with _lock:
        if _offer is not None and _offer.version == turned_down:
            _offer = None
    return {"ok": True, "message": phrases.skipped(turned_down)}


# ---- the download -------------------------------------------------------------------------------

def install(version: str) -> dict:
    """Start downloading the held offer. `version` is the one the decision showed, so an
    offer replaced in between cannot be installed under the old one's notes."""
    global _busy, _job
    with _lock:
        offer = _offer
        if offer is None or str(offer.version) != version:
            return {"ok": False, "message": phrases.OFFER_CHANGED}
        if _busy or (_job is not None and _job.stage in _ACTIVE):
            return {"ok": False, "message": phrases.ALREADY_CHECKING}
        _busy = True
        job = _job = _Job(offer)
    checker.log(f"downloading {offer.version} from {offer.url}")

    def work():
        global _busy
        outcome, path = downloader.download(offer, updates_dir(), watcher=_Watcher(job))
        with _lock:
            _busy = False
        _downloaded(job, outcome, path)

    threading.Thread(target=work, daemon=True, name="update-download").start()
    return {"ok": True, "job": job.payload()}


def _downloaded(job: _Job, outcome: str, path) -> None:
    if outcome == downloader.READY:
        with _lock:
            job.installer = path
            if job.cancel.is_set():
                job.stage, job.message = CANCELLED, phrases.CANCELLED_DOWNLOAD
                return
            job.stage, job.message = READY, phrases.READY_STAGE
        checker.log(f"{path} is ready to run")
        _later(PROCEED_WITHIN_S, _proceed_timed_out, job)
        return
    if outcome == downloader.CANCELLED:
        with _lock:
            job.stage, job.message = CANCELLED, phrases.CANCELLED_DOWNLOAD
        return
    # A complete file that hashes wrong is the one case the signing scheme exists to catch, and
    # calling it a network problem would hide it.
    sentence = (phrases.WRONG_CHECKSUM if outcome == downloader.WRONG_CHECKSUM
                else phrases.COULD_NOT_DOWNLOAD)
    _forget_the_offer()
    with _lock:
        job.stage, job.message = FAILED, sentence


def _forget_the_offer() -> None:
    """After a download that went wrong, throw away the held offer. A held offer opens the decision
    without re-reading the index, so keeping one after a failure asks for the same URL on every
    press, and a republished index could never reach a running app."""
    global _offer
    with _lock:
        _offer = None


def job() -> dict:
    """The download's progress, for the progress dialog to poll."""
    with _lock:
        return {"ok": True, "job": _job.payload() if _job is not None else None}


def cancel() -> dict:
    """Cancel while there is still something to cancel: the download, the check of it, or the
    pause before the hand-off. A verified installer is kept, so the next attempt skips the
    download. Too late once the installer is running."""
    with _lock:
        job = _job
        if job is None or job.stage not in _ACTIVE:
            return {"ok": False}
        job.cancel.set()
        if job.stage == READY:
            job.stage, job.message = CANCELLED, phrases.CANCELLED_DOWNLOAD
    checker.log("the update was cancelled")
    return {"ok": True}


def _proceed_timed_out(job: _Job) -> None:
    with _lock:
        if job.stage != READY:
            return
        job.stage, job.message = CANCELLED, phrases.CANCELLED_DOWNLOAD
    checker.log("the window did not ask to install, so nothing was installed")


# ---- the hand-off -------------------------------------------------------------------------------

def proceed() -> dict:
    """The dialog has taken its controls away and the closing sentence has been read: start the
    installer and leave it to close the app.

    THE APP DOES NOT EXIT ITSELF HERE. The installer's Restart Manager asks it to close, and
    /RESTARTAPPLICATIONS brings back the process registered in `restart`. Exiting first would leave
    Restart Manager nothing to restart, so the app would install and never come back."""
    with _lock:
        job = _job
        if job is None or job.stage != READY or job.cancel.is_set():
            return {"ok": False, "job": job.payload() if job is not None else None}
        job.stage = INSTALLING_STAGE
    installer = job.installer
    # Recorded BEFORE the installer starts, because this process will be gone before it finishes.
    settings_file.update(**{_INSTALLING_KEY: f"{job.offer.version}|{installer}"})
    restart.register()
    try:
        subprocess.Popen([installer] + INSTALLER_ARGS, cwd=os.path.dirname(installer),
                         creationflags=_DETACHED, close_fds=True)
    except OSError as exc:
        checker.log(f"could not start {installer}: {exc}")
        settings_file.update(**{_INSTALLING_KEY: ""})
        restart.unregister()
        _forget_the_offer()
        with _lock:
            job.stage = FAILED
            job.message = phrases.update_did_not_take(running_version(), installer)
        return {"ok": False, "job": job.payload()}
    checker.log(f"started {installer}")
    return {"ok": True, "job": job.payload()}


# ---- the report from the other side of the restart ----------------------------------------------

def _read_outcome() -> None:
    """On the first launch after this app started an installer, work out whether it took. Clears
    the record as it reads it, so one failed update does not announce itself on every launch."""
    global _report
    record = _setting(_INSTALLING_KEY) or ""
    if not record:
        return
    settings_file.update(**{_INSTALLING_KEY: ""})
    wanted_text, _, installer = record.partition("|")
    wanted = UpdateVersion.parse(wanted_text)
    running = running_version()
    if wanted is None or running is None:
        return
    if running < wanted:
        checker.log(f"restarted still on {running}, wanted {wanted}")
        _report = {"kind": "failed",
                   "text": phrases.update_did_not_take(running, installer or updates_dir())}
    else:
        # A skip is forgotten once an update has landed: the version turned down is behind us.
        settings_file.update(**{_SKIPPED_KEY: ""})
        checker.log(f"updated to {running}")
        _report = {"kind": "updated", "version": str(running),
                   "text": phrases.just_updated(running)}
        _discard_downloads()


def report_waiting() -> bool:
    """Whether a report is waiting, without taking it, so the window asks to take one only when
    there is one."""
    with _lock:
        return _report is not None


def take_report():
    """The report, once. The window takes it the first time it is in front after the restart."""
    global _report
    with _lock:
        report, _report = _report, None
    return report


def _discard_downloads() -> None:
    """Throw away the downloaded installer, on the first launch after an update CONFIRMED to have
    landed and on no other path. Every other one has to keep it, because a failed install tells the
    user to run the file by hand."""
    folder = updates_dir()
    shutil.rmtree(folder, ignore_errors=True)
    if os.path.isdir(folder):
        # Setup can still hold the file open seconds after restarting us. The next download
        # replaces it, and the launch after that update clears it.
        checker.log(f"could not remove {folder}")


# ---- what the window reads ----------------------------------------------------------------------

def _settings_payload() -> dict:
    at_start = checks_at_start()
    try:
        stamp = float(_setting(_LAST_CHECKED_KEY) or 0)
    except (TypeError, ValueError):
        stamp = 0
    last = datetime.date.fromtimestamp(stamp) if stamp > 0 else None
    return {"at_start": at_start,
            "hint": phrases.settings_status(at_start, last, _setting(_SKIPPED_KEY) or "",
                                            datetime.date.today())
            + (FIRMWARE_TOO if at_start else "")}


def state() -> dict:
    """Everything the window needs: the settings, any offer waiting, and the job in flight."""
    with _lock:
        current = _job.payload() if _job is not None else None
    return {"ok": True, "running": __version__, "settings": _settings_payload(),
            "offer": _decision_payload(), "job": current, "checking": phrases.CHECKING,
            "report_waiting": report_waiting()}
