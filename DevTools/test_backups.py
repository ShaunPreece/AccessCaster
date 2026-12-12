"""Offline checks on the Backups page's rename and delete.

THE RULES THIS PINS:
  * rename and delete reach the backup by its NAME from `read_backups`, which is what the page
    sends, not by its list key, which `profiles.safe_name` refuses;
  * the as-found backup is refused on the first delete and deleted with `force`;
  * a delete that cannot read the desk deletes nothing, rather than the profile without its show;
  * a backup pairs only with the export it made: an export at the same snapshot index on a new or
    erased drive is not its copy, so it is neither listed with it nor deleted with it.

No device: the profile store is a temporary folder and the desk's shows are made up.

    python DevTools/test_backups.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

import _bootstrap  # noqa: F401
import _testkit
import backups
import devices
import profile_actions
import profiles
import rcp_read
import recorder
import shows
from _testkit import check, patched

# An export's `showLastModification`: epoch milliseconds.
OLD_STAMP = 1_788_007_875_000


def page_name(entry: dict) -> str:
    """What the Backups page sends for a list entry (`native/backups_section.py`)."""
    return entry["key"] if entry["kind"] == "unit" else entry["name"]


def write_profile(folder: str, name: str, prof: dict) -> None:
    os.makedirs(os.path.join(folder, name))
    with open(os.path.join(folder, name, "profile.json"), "w", encoding="utf-8") as f:
        json.dump(prof, f)


def rename_and_delete(folder: str) -> None:
    """Rename and delete through the page's own names, in a profile store at `folder`."""
    write_profile(folder, "Tuesday", {"saved_at": "now"})
    write_profile(folder, "As found", {"saved_at": "now", profiles.BASELINE_KEY: True})
    entries = {e["name"]: e for e in backups.read_backups()["backups"]}
    check("both profiles are listed", sorted(entries), ["As found", "Tuesday"])

    res = profile_actions.rename_profile(page_name(entries["Tuesday"]), "Wednesday")
    check("rename by the page's name succeeds", res.get("ok"), True)
    entries = {e["name"]: e for e in backups.read_backups()["backups"]}
    check("the renamed profile is listed under its new name", "Wednesday" in entries, True)

    res = backups.action_delete_backup(page_name(entries["Wednesday"]))
    check("delete by the page's name succeeds", res.get("ok"), True)

    res = backups.action_delete_backup(page_name(entries["As found"]))
    check("the as-found backup is refused without force", res.get("ok"), False)
    check("the refusal arms the second press", bool(res.get("baseline")), True)
    res = backups.action_delete_backup(page_name(entries["As found"]), True)
    check("the as-found backup is deleted with force", res.get("ok"), True)
    check("the store is empty", backups.read_backups()["backups"], [])


print("RENAME AND DELETE TAKE WHAT THE PAGE SENDS")
tmp = tempfile.mkdtemp(prefix="ac_backups_test_")
try:
    with patched((profiles, {"PROFILES_DIR": tmp}),
                 (devices, {"get_active_device": lambda: SimpleNamespace(caps=set())})):
        rename_and_delete(tmp)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


def unreadable_desk():
    raise OSError("the desk did not answer")


print("\nA DELETE THAT CANNOT READ THE DESK DELETES NOTHING")
tmp = tempfile.mkdtemp(prefix="ac_backups_test_")
try:
    with patched((profiles, {"PROFILES_DIR": tmp}),
                 (devices, {"get_active_device": lambda: SimpleNamespace(caps={"shows"})}),
                 (rcp_read, {"read_model": unreadable_desk})):
        write_profile(tmp, "Paired", {"saved_at": "now",
                                      profiles.SHOW_KEY: {"snapshot": 4, "stamp": OLD_STAMP}})
        res = backups.action_delete_backup("Paired")
        check("the delete is refused", res.get("ok"), False)
        check("and the profile is still there",
              [e["name"] for e in backups.read_backups()["backups"]], ["Paired"])
finally:
    shutil.rmtree(tmp, ignore_errors=True)


def desk_with(on_drive):
    """Patches for a desk whose drive holds `on_drive` (shows as `shows.read_shows` gives them)."""
    return ((devices, {"get_active_device": lambda: SimpleNamespace(caps={"shows"})}),
            (rcp_read, {"read_model": lambda: b""}),
            (shows, {"read_shows": lambda _blob: list(on_drive)}),
            (recorder, {"read_volumes": lambda _blob: [], "destination": lambda _v: None}))


print("\nA BACKUP PAIRS ONLY WITH THE EXPORT IT MADE, NOT ONE AT THE SAME INDEX ON A NEW DRIVE")
tmp = tempfile.mkdtemp(prefix="ac_backups_test_")
deleted_shows = []
try:
    new_export = {"snapshot": 1, "stamp": OLD_STAMP + 86_400_000, "name": "Default Show"}
    with patched((profiles, {"PROFILES_DIR": tmp}), *desk_with([new_export]),
                 (backups, {"_delete_show_then_profile":
                            lambda snap, name: deleted_shows.append(snap) or {"ok": True}})):
        write_profile(tmp, "Old", {"saved_at": "then",
                                   profiles.SHOW_KEY: {"snapshot": 1, "stamp": OLD_STAMP}})
        write_profile(tmp, "Older", {"saved_at": "then", profiles.SHOW_KEY: {"snapshot": 1}})
        entries = {e["name"]: e for e in backups.read_backups()["backups"]}
        check("the old backups are this computer's copy only",
              [entries["Old"]["kind"], entries["Older"]["kind"]], ["profile", "profile"])
        check("and the new export is listed on its own",
              [e["key"] for e in entries.values() if e["kind"] == "unit"], ["show:1"])
        res = backups.action_delete_backup("Old")
        check("deleting the old backup deletes its profile", res.get("ok"), True)
        check("and leaves the new export alone", deleted_shows, [])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nA BACKUP STILL PAIRS WITH ITS OWN EXPORT")
tmp = tempfile.mkdtemp(prefix="ac_backups_test_")
deleted_shows = []
try:
    own_export = {"snapshot": 3, "stamp": OLD_STAMP, "name": "Default Show"}
    with patched((profiles, {"PROFILES_DIR": tmp}), *desk_with([own_export]),
                 (backups, {"_delete_show_then_profile":
                            lambda snap, name: deleted_shows.append(snap) or {"ok": True}})):
        write_profile(tmp, "Mine", {"saved_at": "now",
                                    profiles.SHOW_KEY: {"snapshot": 3, "stamp": OLD_STAMP}})
        entry = backups.read_backups()["backups"]
        check("it is listed once, as paired", [(e["name"], e["kind"]) for e in entry],
              [("Mine", "paired")])
        backups.action_delete_backup("Mine")
        check("and its delete takes the desk's copy too", deleted_shows, [3])
finally:
    shutil.rmtree(tmp, ignore_errors=True)


sys.exit(_testkit.finish())
