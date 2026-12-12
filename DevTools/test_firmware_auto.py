"""Offline checks on the per-desk as-found backup and the automatic firmware check.

THE RULES THIS PINS:
  * an as-found backup belongs to the desk whose USB serial it carries; one saved without a serial
    belongs to any desk of its model, so a desk of another model is still offered its own;
  * a desk whose as-found question is open, or that is not identified, is never checked;
  * each desk is checked once while the app runs, and a check skipped for a busy desk is not
    counted, so the next look tries again;
  * a version found is asked in the window once per desk, and a new version is asked again;
  * the start-up check switched off stops the automatic check;
  * the check itself writes nothing while a job runs, while the desk is recording, or once the
    desk read is not the desk that was cleared.

No device: every desk call is stubbed.

    python DevTools/test_firmware_auto.py
"""
from __future__ import annotations

import sys
import types

import _bootstrap  # noqa: F401
import _testkit
import app_updates
import baseline
import desk_access
import desk_live
import devices
import firmware
import firmware_auto
import profiles
import rcp_read
import settings_file
from _testkit import check, check_true, patched

PRO2, DUO = 0x0037, 0x0040

print("WHOSE AS-FOUND BACKUP IS IT")


def prof(serial=None, pid=PRO2, base=True):
    out = {"baseline": base, "product_id": pid}
    if serial is not None:
        out[profiles.HARDWARE_ID_KEY] = serial
    return out


check("the desk whose serial it carries", profiles._baseline_of(prof("A"), "A", PRO2), True)
check("not another unit of the same model", profiles._baseline_of(prof("A"), "B", PRO2), False)
check("not an unidentified desk", profiles._baseline_of(prof("A"), "", PRO2), False)
check("one saved without a serial: any desk of its model",
      profiles._baseline_of(prof(), "B", PRO2), True)
check("and an unstamped model is a Pro II's", profiles._baseline_of(prof(pid=None), "B", PRO2),
      True)
check("but not a desk of another model", profiles._baseline_of(prof(), "D", DUO), False)
check("nor is an unstamped one a Duo's", profiles._baseline_of(prof(pid=None), "D", DUO), False)
check("an ordinary profile is nobody's baseline",
      profiles._baseline_of(prof("A", base=False), "A", PRO2), False)

SETTINGS: dict = {}
store = (settings_file, {"load": lambda: dict(SETTINGS), "update": SETTINGS.update})

print("\nIS THE DESK'S QUESTION SETTLED")
found = {}
with patched(store, (profiles, {"find_baseline": lambda hw, pid: found.get(hw, {})})):
    check("an unidentified desk is never offered", baseline.offer_pending("", PRO2), False)
    check("nor ever settled", baseline.settled("", PRO2), False)
    check("a new desk is offered", baseline.offer_pending("A", PRO2), True)
    check("so it is not settled", baseline.settled("A", PRO2), False)
    SETTINGS["baseline_asked"] = ["A"]
    check("once asked, it is settled", baseline.settled("A", PRO2), True)
    check("and another desk is still offered its own", baseline.offer_pending("B", PRO2), True)
    found["B"] = {"name": "As found"}
    check("a desk with a backup is settled", baseline.settled("B", PRO2), True)
    SETTINGS.clear()

print("\nTHE AUTOMATIC CHECK")
desk = types.SimpleNamespace(product_id=PRO2, name="RODECaster Pro II")
state = {"settled": False, "at_start": True, "serial": "A", "reply": {}}
asked, rung = [], []


def fake_check(serial):
    asked.append(serial)
    return state["reply"]


def offered(version):
    return {"ok": True, "message": "", "firmware_update": {"available": True, "version": version}}


def new_run():
    """The app starting again: no desk checked yet."""
    firmware_auto._checked.clear()
    asked.clear()


with patched(store,
             (desk_live, {"serial": lambda: state["serial"]}),
             (devices, {"get_active_device": lambda: desk}),
             (baseline, {"settled": lambda hw, pid: state["settled"]}),
             (app_updates, {"checks_at_start": lambda: state["at_start"]}),
             (firmware, {"check_unasked": fake_check}),
             (firmware_auto, {"ask_in_window": lambda: rung.append(1)})):
    check("an open as-found question: nothing is asked", firmware_auto.check_if_due(), None)
    check("and the desk is not touched", asked, [])

    state["settled"] = True
    state["reply"] = {"ok": False, "skipped": "the desk is recording"}
    firmware_auto.check_if_due()
    firmware_auto.check_if_due()
    check("a busy desk is asked, and asked again at the next look", asked, ["A", "A"])

    asked.clear()
    state["reply"] = offered("1.8.0")
    firmware_auto.check_if_due()
    check("a settled desk is checked", asked, ["A"])
    check("the version found rings the window", rung, [1])
    check("which asks it once", (firmware_auto.take_ask(), firmware_auto.take_ask()),
          (True, False))

    firmware_auto.check_if_due()
    check("the same desk is not checked again while the app runs", asked, ["A"])
    state["serial"] = "B"
    firmware_auto.check_if_due()
    check("another desk is", asked, ["A", "B"])
    check("and is asked about for itself", firmware_auto.take_ask(), True)
    state["serial"] = "A"

    new_run()
    firmware_auto.check_if_due()
    check("the next run checks again", asked, ["A"])
    check("but the same version is not asked again", firmware_auto.take_ask(), False)

    new_run()
    state["reply"] = offered("1.8.1")
    firmware_auto.check_if_due()
    check("a new version is", firmware_auto.take_ask(), True)

    new_run()
    state["at_start"] = False
    check("the start-up check switched off: no automatic check", firmware_auto.check_if_due(),
          None)
    check("nothing asked", asked, [])

print("\nWHAT THE CHECK ITSELF REFUSES")
rode = []
use = {"busy": None, "serial": "A", "recording": False}
with patched((desk_access, {"work_in_progress": lambda: use["busy"]}),
             (rcp_read, {"read_model_stable": lambda fresh=False: b"blob"}),
             (firmware, {"_live_use": lambda blob: (use["recording"], False),
                         "_ask_rode": lambda blob=None: rode.append(blob) or {"ok": True}}),
             (desk_live, {"serial": lambda: use["serial"]})):
    use["busy"] = "A restore is running."
    check("a running job skips it", firmware.check_unasked("A").get("skipped"),
          "A restore is running.")
    use["busy"] = None
    use["serial"] = "B"
    check_true("another desk skips it", firmware.check_unasked("A").get("skipped"))
    use["serial"] = "A"
    use["recording"] = True
    check("recording skips it", firmware.check_unasked("A").get("skipped"),
          "the desk is recording")
    check("none of those asked RODE", rode, [])
    use["recording"] = False
    firmware.check_unasked("A")
    check("a clear desk asks, reusing the read", rode, [b"blob"])

sys.exit(_testkit.finish())
