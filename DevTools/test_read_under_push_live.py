"""LIVE TEST: the model read must survive the desk pushing at it.

WHAT IT PROVES, each of these a fault the read path is capable of:

  1. A read taken WHILE A PAD PLAYS returns in the same time as a quiet one. A push that extends
     the quiet deadline instead runs the read to its `max_reads` ceiling: 172 s measured.
  2. That read is not CONTAMINATED. Same length as a quiet read, and the same tree structure block
     for block and property for property. Push frames appended into the blob give 264180 and
     139485 byte reads against a 136170 baseline.
  3. The push filter never fires on real dump content. Every frame of a quiet dump is re-offered to
     `rcp_read._push_record_len` and none may be called a push - a false positive would silently
     punch 255 bytes out of the middle of the model.
  4. The read is bounded by the dump's DECLARED LENGTH, not by silence (`_last_read`).
  5. The filter recognises REAL pushes off the wire, not just dump content it must leave alone. A
     filter is two claims and this is the other one.
  6. A QUIET-DETECTION LOOP CANNOT ESCAPE. After the burst ends, frames go on arriving for as long
     as the pad plays, so "stop when the line goes quiet" has nothing to stop on. This is why the
     read is bounded by length rather than by a bigger timeout.

WHY A HEALTHY READ SKIPS ZERO PUSHES, which looks like the test missing its target and is not:
the dump burst is atomic and the length bound closes the handle the moment the last dump byte
lands, so the pushes queueing up behind it are never even read. Checks 5 and 6 are what exercise
the filter; a nonzero skip count in the runs is a bonus, not the proof.

VALUES ARE ALLOWED TO DIFFER and the test says so explicitly: `padProgress`, `padActive` and the
meters are properties INSIDE the model, so a dump taken while a pad plays legitimately carries
different numbers. Structure is the thing contamination changes, so structure is what is asserted.

Needs the pad to be reachable over MIDI, which means `systemMidiControl` on - the test turns it on
and puts it back. Without `--pad` it plays the first Toggle sound pad, moving the desk to that
pad's bank and back: only a sound pad pushes progress, so pad 1 of a bank that starts with a voice
effect never counts as playing. Nothing else is written. No one has to be at the desk.

Usage:
    python DevTools/test_read_under_push_live.py
    python DevTools/test_read_under_push_live.py --pad 3 --runs 5   (pad 3 of the current bank)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
import devices
import midi_out
import model_tree
import pad_shortcuts
import rcp_read
import soundpad
from _desk import push_handle
from _testkit import check_true

SLOW_S = 3.0        # a healthy dump is well under a second; one run to its ceiling takes minutes
TAIL_S = 2.0        # how long to watch the line AFTER the burst, for check 6


def drain(dev) -> None:
    """Read the handle empty.

    LOAD-BEARING BEFORE EVERY PRESS. Windows queues the pushes that arrived while nobody was
    reading, so without it a press that STOPS a latched pad is "confirmed playing" off frames from
    before it, and the demonstration below runs on a silent desk and passes.
    """
    while dev.read(rcp_read.BULK_LEN, timeout_ms=1):
        pass


def progress_count(dev, secs: float) -> int:
    """How many `padProgress` / `padActive` pushes arrive on `dev` in `secs`.

    A COUNT, NOT A YES/NO, and that distinction is the whole reliability of this test. A pad that
    is STOPPING emits a last padProgress and a padActive, so "did one arrive?" says playing for a
    press that stopped it. A pad that is PLAYING pushes at about 20 a second, so the two states are
    far apart on a count and adjacent on a boolean.
    """
    n, until = 0, time.monotonic() + secs
    while time.monotonic() < until:
        chunk = dev.read(rcp_read.BULK_LEN, timeout_ms=rcp_read.READ_TIMEOUT_MS)
        if not chunk:
            continue
        b = bytes(chunk)
        ln = rcp_read._push_record_len(b)
        if ln and model_tree.parse_record(b[5:5 + ln])[1] in ("padProgress", "padActive"):
            n += 1
    return n


PLAYING_MIN = 5     # ~16 expected in 0.8 s at 20 pushes a second; a stop emits one or two


def start_playing(dev, pad: int, tries: int = 3) -> bool:
    """Get the pad actually PLAYING, confirmed off the push stream, and say so if it will not.

    A LATCHING PAD starts on one press and STOPS on the next, so "press it and assume" tests a
    quiet desk half the time. Press, then require a sustained push RATE; too few means that press
    was a stop, so press again.
    """
    for _ in range(tries):
        drain(dev)
        midi_out.play_pad(pad)
        if progress_count(dev, 0.8) >= PLAYING_MIN:
            return True
    return False


def stop_playing(dev, pad: int, tries: int = 3) -> bool:
    """The other half of the latch: press until the pushes stop, so the test leaves the desk as it
    found it rather than with a music bed running."""
    for _ in range(tries):
        drain(dev)
        if progress_count(dev, 0.5) < PLAYING_MIN:
            return True
        midi_out.play_pad(pad)
    drain(dev)
    return progress_count(dev, 0.5) < PLAYING_MIN


def structure(blob: bytes):
    """(block, property, kind) for every property in dump order. Values excluded on purpose."""
    root, _, _ = model_tree.parse(blob)
    return [(n.name, p, k) for n in model_tree.walk(root) for p, _, k in n.props]


def timed_read():
    t0 = time.monotonic()
    blob = rcp_read.read_model_raw()
    return blob, time.monotonic() - t0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pad", type=int, help="pad to play, 1-based, in the current bank "
                                            "(default: the first Toggle sound pad, on its bank)")
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()

    print("QUIET BASELINE")
    quiet, quiet_s = timed_read()
    quiet_struct = structure(quiet)
    stats = dict(rcp_read._last_read)
    print(f"  {len(quiet)} bytes in {quiet_s:.2f} s, {len(quiet_struct)} properties, "
          f"{stats['frames']} frames, declared {stats['declared']}")
    check_true("bounded by the declared length, not by silence",
               stats["bounded_by"] == "length", f"({stats['bounded_by']})")
    check_true("declared length accounts for the blob",
               len(quiet) >= 4 + stats["declared"] > len(quiet) - 255)

    print("\nTHE PUSH FILTER ON REAL DUMP CONTENT (every frame of the quiet dump)")
    misread = [i for i in range(0, len(quiet), 255)
               if rcp_read._push_record_len(b"\x04" + quiet[i:i + 255]) is not None]
    check_true("no dump frame is mistaken for a push", not misread,
               f"({len(misread)} of {len(quiet) // 255} misread: {misread[:5]})")

    print("\nREADS WHILE A PAD IS PLAYING")
    was_bank = None
    if args.pad is None:
        pads = pad_shortcuts.refresh_pads()
        sound = next((i for i in sorted(pads) if pads[i][2] == soundpad.PAD_TYPE_SOUND
                      and pads[i][3] == soundpad.PLAY_MODE_TOGGLE), None)
        if sound is None:
            print("  no Toggle sound pad on this desk: pass --pad for a sound pad on this bank")
            return 1
        per_bank = devices.get_active_device().pad.pads_per_bank
        bank, args.pad = divmod(sound, per_bank)
        args.pad += 1
        was_bank = pad_shortcuts.current_bank()
        print(f"  playing {pads[sound][1]!r}, bank {bank + 1} pad {args.pad}")
        if was_bank != bank:
            soundpad.select_bank(bank)
            time.sleep(0.5)
    with midi_out.midi_enabled() as was_on:
        print(f"  systemMidiControl was {'ON' if was_on else 'OFF'}")
        # Every block below presses a latching pad, so the stop runs however they end: a pad
        # left latched keeps a music bed playing through the desk.
        try:
            with push_handle("read under push: watch") as watch:
                for run in range(args.runs):
                    playing = start_playing(watch, args.pad)
                    blob, secs = timed_read()
                    stats = dict(rcp_read._last_read)
                    got = structure(blob)
                    diffs = sum(1 for a, b in zip(blob, quiet) if a != b)
                    print(f"\n  RUN {run + 1}: {len(blob)} bytes in {secs:.2f} s, "
                          f"{stats['pushes_skipped']} pushes skipped, {diffs} bytes differ")
                    check_true(f"run {run + 1} pad confirmed playing", playing)
                    check_true(f"run {run + 1} finished promptly", secs < SLOW_S,
                               f"({secs:.2f} s)")
                    check_true(f"run {run + 1} same length as the quiet read",
                               len(blob) == len(quiet), f"({len(blob)} vs {len(quiet)})")
                    check_true(f"run {run + 1} same tree structure", got == quiet_struct,
                               "" if got == quiet_struct else
                               f"({len(got)} properties vs {len(quiet_struct)})")
                    check_true(f"run {run + 1} bounded by length",
                               stats["bounded_by"] == "length", f"({stats['bounded_by']})")

            print("\nREAL PUSHES OFF THE WIRE, AND THE TAIL A QUIET-DETECTION LOOP FACES")
            tail_checks(args.pad)

            print("\nA QUIET-DETECTION LOOP WITH NO PUSH FILTER, RUN ON PURPOSE")
            old_loop_check(args.pad, len(quiet))
        finally:
            print("\nPUTTING THE DESK BACK")
            try:
                with push_handle("read under push: put back") as watch:
                    check_true("the pad is stopped again", stop_playing(watch, args.pad))
            finally:
                midi_out.close()
                if was_bank is not None:
                    soundpad.select_bank(was_bank)

    return _testkit.finish()


def tail_checks(pad: int) -> None:
    """Checks 5 and 6, on one raw handle held open across the whole burst and past its end.

    Holding the handle is the point: `read_model_raw` closes as soon as the declared length is in,
    so it never sees the tail. The tail is where the pushes are, and where a quiet-detection loop
    runs on to its 4000-read ceiling.
    """
    burst, tail = [], []
    with push_handle("read under push: tail") as dev:
        check_true("pad confirmed playing", start_playing(dev, pad))
        dev.write(rcp_read.TRIGGER)
        need, got = None, 0
        t0 = time.monotonic()
        while time.monotonic() - t0 < TAIL_S + 4:
            chunk = dev.read(rcp_read.BULK_LEN, timeout_ms=rcp_read.READ_TIMEOUT_MS)
            done = need is not None and got >= need
            if not chunk:
                if done:
                    break        # burst finished and the line went quiet: no tail to see
                continue
            b = bytes(chunk)
            (tail if done else burst).append(b)
            if not done and rcp_read._push_record_len(b) is None:
                got += len(b) - 1
                if need is None:
                    declared = int.from_bytes(b[1:5], "little")
                    need = (4 + declared if declared >= rcp_read.MODEL_MIN_DECLARED else None)
            if done and time.monotonic() - t0 > TAIL_S + 1:
                break

    pushes = [b for b in tail if rcp_read._push_record_len(b) is not None]
    check_true("frames keep arriving after the burst, so silence was never coming",
               len(tail) > 0, f"({len(tail)} frames in the tail)")
    check_true("every tail frame is recognised as a push", len(pushes) == len(tail),
               f"({len(pushes)} of {len(tail)})")
    names = {model_tree.parse_record(b[5:5 + rcp_read._push_record_len(b)])[1] for b in pushes}
    print(f"    pushed properties: {sorted(names)}")


OLD_LOOP_CEILING = 700     # the real ceiling is 4000 reads / 240 s; 700 shows the fault in seconds


def old_loop_check(pad: int, healthy_bytes: int) -> None:
    """Run a quiet-detection loop with no push filter, and show it does not stop and does not come
    back clean.

    This keeps the two faults demonstrated. Without it the push filter has no visible reason and
    the length bound "just works", so taking one of them out looks like a simplification. The
    ceiling is cut from 4000 reads to 700 so the demonstration costs seconds instead of the 172 s a
    full run takes.

    Read-only: the same trigger the app sends, and one MIDI note. Nothing is written to the model.
    """
    buf = bytearray()
    playing = False
    with push_handle("read under push: old loop") as dev:
        playing = start_playing(dev, pad)
        dev.write(rcp_read.TRIGGER)
        t0 = time.monotonic()
        deadline = t0 + 1.5
        reads = 0
        while time.monotonic() < deadline and reads < OLD_LOOP_CEILING:
            chunk = dev.read(rcp_read.BULK_LEN, timeout_ms=rcp_read.READ_TIMEOUT_MS)
            reads += 1
            if not chunk:
                continue
            b = bytes(chunk)
            if b and b[0] == 0x04:
                buf.extend(b[1:])
                deadline = time.monotonic() + rcp_read.QUIET_S
        secs = time.monotonic() - t0

    print(f"  the quiet-detection loop: {len(buf)} bytes in {secs:.1f} s, {reads} reads")
    check_true("pad confirmed playing", playing)
    check_true("the quiet-detection loop ran to its ceiling rather than finishing",
               reads >= OLD_LOOP_CEILING, f"({reads} reads, ceiling {OLD_LOOP_CEILING})")
    check_true("the quiet-detection loop's blob is contaminated, not merely late",
               len(buf) > healthy_bytes, f"({len(buf)} bytes vs a healthy {healthy_bytes})")


if __name__ == "__main__":
    raise SystemExit(main())
