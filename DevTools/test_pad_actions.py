"""Offline test of `pad_actions._pad_write` and every pad action built on it. NO DEVICE, no HID writes.

WHY THIS EXISTS. Seventeen pad actions share one helper, `pad_actions._pad_write`, and they are the most
numerous action family in the app. Without this file none of them is called by any offline suite,
which leaves a change to the helper resting on "it reads correctly".

WHAT IT PINS, and each is a decision that could be silently undone:
  * the RANGE check comes first, so a bad pad number is the complaint you get even when the value
    is bad too. The pad number is the more basic mistake and naming the other one would send you
    looking in the wrong place;
  * `invalid` is checked BEFORE the lock, so nothing takes the device lock to discover a value was
    wrong. A test that only checked the message would pass while the lock was being taken;
  * a crash becomes a SENTENCE, never an exception out of an action. A traceback reaching the HTTP
    layer is a dialog that never closes for a screen-reader user;
  * `plain_value_error` surfaces soundpad's own text. soundpad raises ValueError with a finished,
    user-facing sentence (a polluted effect pool, an unknown effect); wrapping it in "Could not
    assign the voice effect:" buries the part that says what to do about it;
  * every action still REFUSES an out-of-range pad. That is the guard standing between the browser
    and a write to a pad position the device does not have;
  * every action that edits the pad grid outside `_pad_write` still marks the shortcut layer's pad
    map stale, or a shortcut plays the old pad until the map's timer runs out.

Run: python DevTools/test_pad_actions.py
"""
from __future__ import annotations

import _bootstrap  # noqa: F401  (puts Project/ on the path; import FIRST)
import _testkit
import devices
import pad_actions
import pad_shortcuts
import soundpad
from _testkit import as_device, check, check_in, patched

TOO_HIGH = pad_actions.max_user_pads() + 1

print("_pad_write itself")
# A work() that would BLOW UP if it ever ran. Every refusal below must come back without it firing.
def _never():
    raise AssertionError("work() ran when the call should have been refused before the lock")


check_in("an out-of-range pad is refused by number",
         "out of range", pad_actions._pad_write(TOO_HIGH, "Could not", _never)["message"])
check_in("pad 0 is refused too (grids are 1-based)",
         "out of range", pad_actions._pad_write(0, "Could not", _never)["message"])
check_in("`invalid` refuses before the lock, with its own words",
         "not a mode", pad_actions._pad_write(1, "Could not", _never, invalid="not a mode")["message"])

# THE ORDER, and it is the point of the check: both are wrong, and the PAD NUMBER is what you hear.
both_wrong = pad_actions._pad_write(TOO_HIGH, "Could not", _never, invalid="not a mode")
check_in("with a bad pad AND a bad value, the PAD is the complaint",
         "out of range", both_wrong["message"])
check("and the value complaint is not also tacked on",
      "not a mode" in both_wrong["message"], False)

crash = pad_actions._pad_write(1, "Could not change the thing",
                          lambda: (_ for _ in ()).throw(RuntimeError("the desk went away")))
check("a crash comes back as ok False, not as an exception", crash["ok"], False)
check_in("and it is a sentence naming what failed", "could not change the thing", crash["message"])
check_in("with the cause kept, so it is diagnosable", "the desk went away", crash["message"])

wrapped = pad_actions._pad_write(1, "Could not assign it",
                            lambda: (_ for _ in ()).throw(ValueError("the pool is dirty")))
check_in("a ValueError is WRAPPED by default", "could not assign it", wrapped["message"])
plain = pad_actions._pad_write(1, "Could not assign it",
                          lambda: (_ for _ in ()).throw(ValueError("the pool is dirty")),
                          plain_value_error=True)
check("plain_value_error surfaces soundpad's own sentence, unwrapped",
      plain["message"], "the pool is dirty")

good = pad_actions._pad_write(1, "Could not", lambda: {"ok": True, "message": "done"})
check("and a clean run returns what work() returned", good, {"ok": True, "message": "done"})

print("\nevery pad action refuses an out-of-range pad")
# The whole family, by the signature each takes. None of these may reach the device.
CALLS = [
    ("action_set_replay", lambda g: pad_actions.action_set_replay(g, True)),
    ("action_set_pad_gain", lambda g: pad_actions.action_set_pad_gain(g, 0.0)),
    ("action_set_pad_name", lambda g: pad_actions.action_set_pad_name(g, "Name")),
    ("action_set_pad_loop", lambda g: pad_actions.action_set_pad_loop(g, True)),
    ("action_set_play_mode", lambda g: pad_actions.action_set_play_mode(g, 0)),
    ("action_set_mixer_trigger", lambda g: pad_actions.action_set_mixer_trigger(g, 0)),
    ("action_set_fx_input", lambda g: pad_actions.action_set_fx_input(g, 0)),
    ("action_set_fx_trigger", lambda g: pad_actions.action_set_fx_trigger(g, 0)),
    ("action_set_pad_trigger", lambda g: pad_actions.action_set_pad_trigger(g, "control", 1)),
    ("action_set_pad_envelope", lambda g: pad_actions.action_set_pad_envelope(g, "start", 0.0)),
    ("action_set_pad_fade", lambda g: pad_actions.action_set_pad_fade(g, "fade_in", 1.0)),
    ("action_set_pad_flag", lambda g: pad_actions.action_set_pad_flag(g, "excludeHost", True)),
    ("action_set_back_channel", lambda g: pad_actions.action_set_back_channel(g, "x", True)),
    ("action_set_pad_colour", lambda g: pad_actions.action_set_pad_colour(g, 1)),
    ("action_clear_pad", lambda g: pad_actions.action_clear_pad(g)),
    ("action_export_pad", lambda g: pad_actions.action_export_pad(g)),
    ("action_assign_fx", lambda g: pad_actions.action_assign_fx(g, "megaphone")),
    ("action_create_special_pad", lambda g: pad_actions.action_create_special_pad(g, "trigger")),
    ("action_add_sound", lambda g: pad_actions.action_add_sound(g, "a.wav", b"RIFF")),
]
for name, call in CALLS:
    res = call(TOO_HIGH)
    check_in(f"{name} refuses pad {TOO_HIGH}", "out of range", res.get("message"))

print("\nthe per-action value checks, all of which must land before the lock")
check_in("a play mode outside 0-2 is named, with the three options spelled out",
         "0 (toggle), 1 (hold) or 2 (one shot)",
         pad_actions.action_set_play_mode(1, 99)["message"])
# 0 IS MOMENTARY AND 1 IS LATCHING, on a real latching pad. The expectation comes from the desk,
# not from the code under test, or the check only repeats the code's own belief.
check_in("a mixer trigger outside 0-1 says which two it may be",
         "0 (Momentary) or 1 (Latching)",
         pad_actions.action_set_mixer_trigger(1, 7)["message"])
check_in("a voice-effect trigger outside 0-1 says which two it may be",
         "0 (Momentary) or 1 (Latching)",
         pad_actions.action_set_fx_trigger(1, 7)["message"])
check_in("a ducking depth off the list is refused before the desk is touched",
         "not one of the ducking depths", pad_actions.action_set_ducking_depth(-7)["message"])
check_in("a mic the desk does not have is refused",
         "no such mic", pad_actions.action_set_fx_input(1, 9)["message"])
check_in("an empty pad name asks for one rather than writing a blank",
         "enter a name", pad_actions.action_set_pad_name(1, "   ")["message"])
check_in("an unknown MIDI trigger field is refused BY NAME, and lists the real ones",
         "unknown midi trigger setting",
         pad_actions.action_set_pad_trigger(1, "nonsense", 1)["message"])
known = {f["key"]: f for f in soundpad.TRIGGER_EDIT}
a_field = next(iter(known))
spec = known[a_field]
check_in(f"a {a_field} outside its range says what the range is",
         "must be between", pad_actions.action_set_pad_trigger(1, a_field, spec["max"] + 1)["message"])
# A SILENT NO-OP ON A PAD MAPPING IS THE WORST OUTCOME: nothing about the desk would look wrong
# afterwards, so an unknown field has to be refused rather than ignored.
check("an unknown field is a refusal, not a quiet success",
      pad_actions.action_set_pad_trigger(1, "nonsense", 1)["ok"], False)

print("\nand the range guard is device-aware, not a hardcoded 56")
for _dev, _want in ((devices.PRO2, 56), (devices.DUO, 42)):
    with as_device(_dev):
        check(f"{_dev.name}: _max_user_pads is its PadSpec's", pad_actions.max_user_pads(),
              _dev.pad.max_user_pads)
        check(f"{_dev.name}: which is {_want}", pad_actions.max_user_pads(), _want)

print("\nthe grid edits outside _pad_write mark the shortcut pad map stale")


class _Job:
    def tick(self, _message):
        pass


EDITS = [
    ("action_add_sound", lambda: pad_actions.action_add_sound(1, "a.wav", b"RIFF")),
    ("action_clear_all_pads", pad_actions.action_clear_all_pads),
    ("action_restore_factory_fx", pad_actions.action_restore_factory_fx),
    ("action_preview_start", lambda: pad_actions.action_preview_start({}, 0, 1)),
    ("action_preview_stop", lambda: pad_actions.action_preview_stop(1)),
]
done = {"ok": False, "message": "stub"}
for name, call in EDITS:
    marked = []
    with patched((pad_shortcuts, {"pads_stale": lambda m=marked: m.append(True)}),
                 (soundpad, {"create_sound": lambda *_a, **_k: done,
                             "clear_all_pads": lambda: dict(done),
                             "tidy_unused_pad_audio": lambda **_k: {},
                             "restore_factory_fx_pads": lambda **_k: done,
                             "preview_start": lambda *_a, **_k: done,
                             "preview_stop": lambda *_a: done}),
                 (pad_actions.restore_job, {"start": lambda work, **_k: work(_Job())})):
        call()
    check(f"{name} marks the pad map stale", bool(marked), True)

print()
print("the factory voice-effect restore creates through the safe create (T3-244)")
safe_calls = []


def fake_safe(idx, name, recipe, colour=8, active=True):
    safe_calls.append((name, active))
    return {"ok": True, "health": {"clean": True}, "objects_for_pad": 1}


with as_device(devices.PRO2), patched(
        (soundpad, {"safe_assign_fx_recipe": fake_safe,
                    "assign_create_fx_recipe": lambda *_a, **_k: safe_calls.append("bypass"),
                    "_position_of": lambda idx: (None, None, None),
                    "unlatch_all": lambda blob=None: [],
                    "create_mixer": lambda grid, mode: {"created": True},
                    "pool_health": lambda *_a, **_k: {"clean": True},
                    "_health_message": lambda health: ""}),
        (soundpad.time, {"sleep": lambda _s: None})):
    res = soundpad.restore_factory_fx_pads(live=True)
check("every factory voice effect goes through the safe create, at rest",
      sorted(safe_calls), sorted((nm, False) for nm, _grid in soundpad.factory_fx_names()))
check("and the restore reports success", res["ok"], True)

with as_device(devices.PRO2), patched(
        (soundpad, {"safe_assign_fx_recipe": lambda *_a, **_k: {
                        "ok": False, "health": {"clean": False}, "objects_for_pad": 2},
                    "_position_of": lambda idx: (None, None, None),
                    "unlatch_all": lambda blob=None: [],
                    "create_mixer": lambda grid, mode: {"created": True},
                    "pool_health": lambda *_a, **_k: {"clean": False},
                    "_health_message": lambda health: "Pad pool needs a rebuild."}),
        (soundpad.time, {"sleep": lambda _s: None})):
    res = soundpad.restore_factory_fx_pads(live=True)
check("a create that leaves the pool unclean is a failure", res["ok"], False)

print()
print("a create the desk does not take is a failure, said with a reason (T3-255, T3-259)")
NOT_TAKEN = {"ok": False, "health": {"clean": True, "effects_idx": []}, "objects_for_pad": 0}
stopped = []
with as_device(devices.PRO2), patched(
        (soundpad, {"safe_assign_fx_recipe": lambda *_a, **_k: dict(NOT_TAKEN),
                    "_position_of": lambda idx: (None, None, None),
                    "find_empty_grid": lambda *_a, **_k: 4,
                    "preview_stop": lambda grid: stopped.append(grid),
                    "pool_health": lambda *_a, **_k: {"clean": True, "missing": [3],
                                                      "effects_idx": []},
                    "pad_nodes": lambda blob=None: [soundpad.Pad(
                        0, 3, soundpad.PAD_TYPE_VOICE_FX, "Megaphone", {"padColourIndex": 2})]}),
        (soundpad.rr, {"read_model_stable": lambda **_k: b""}),
        (soundpad.time, {"sleep": lambda _s: None})):
    assigned = soundpad.assign_fx_to_grid(4, "Megaphone")
    preview = soundpad.preview_start({})
    healed = soundpad.heal_fx_pool()
    try:
        soundpad.restore_one("Megaphone", live=True)
        raised = ""
    except RuntimeError as exc:
        raised = str(exc)
check("Assign effect says it failed", (assigned["ok"], assigned["message"]),
      (False, "Could not assign voice effect Megaphone to pad 4. "
               "The desk did not create the effect."))
check("live preview says it failed, and clears its scratch pad",
      (preview["ok"], stopped), (False, [4]))
check("the heal reports the pad failed, not rebuilt",
      (healed["healed"], [f["error"] for f in healed["failed"]]),
      ([], ["The desk did not create the effect."]))
check("the factory restore gives the reason", raised, "The desk did not create the effect.")

print()
print("clear_all_pads stops at a pad the desk will not clear (T3-245)")
cleared_at = []
with as_device(devices.PRO2), patched(
        (soundpad, {"pad_positions": lambda blob=None: [(0, 4, soundpad.PAD_TYPE_SOUND, "Applause")],
                    "clear_pad": lambda pos, debug=False: cleared_at.append(pos),
                    "clean_pool": lambda *_a, **_k: None,
                    "pool_health": lambda *_a, **_k: {"clean": True},
                    "_health_message": lambda health: ""}),
        (soundpad.time, {"sleep": lambda _s: None})):
    res = soundpad.clear_all_pads()
check("one attempt, not 96", cleared_at, [0])
check("the reply is a failure", res["ok"], False)
check("nothing is counted as cleared", res["cleared"], 0)
check_in("and the stuck pad is named", "pad 5, bank 1, Applause, did not clear", res["message"])

print()
raise SystemExit(_testkit.finish())
