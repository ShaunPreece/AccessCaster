"""Can the unit's own PLAYER be driven from software? Load a file, press play, watch it move.

Playing a recording back without the touchscreen needs the desk's own player. The PLAYER block
holds a file path, a state, a speed and a PROGRESS figure, and the progress makes this testable
with nobody listening: if the desk is playing, `playerProgress` and `playerCurrentPositionTime`
climb. Both are live values, so they arrive only as PUSHES and read 0 in a model dump for ever;
the play window watches pushes, never the dump.

SELECTOR: PLAYER = 0x04, a confirmed selector: a read-back-checked write lands in the PLAYER block
with no stray.

WHAT IT PLAYS. With no card or drive in the unit there are no recordings, so this uses one of the
factory SMART pad WAVs on the unit's own internal storage instead. That is a fair test of the
transport: same player, same file path field, a real file on a mounted volume.

RESTORE. `playerState` goes back to 0 and the path back to what it was, in a `finally`. The run fails
when either does not come back, a property's occurrence count moved, or nothing played.

    python DevTools/test_player_live.py --list
    python DevTools/test_player_live.py --play
"""
from __future__ import annotations

import argparse
import time

import _bootstrap  # noqa: F401
import _testkit
import rcp_read
import rcp_transfer as _t
from _desk import count_changes, push_handle, pushes, stray_counts
from _testkit import check, check_true

PLAYER = ("PLAYER", 0)
FIELDS = ("playerState", "playerFilePath", "playerProgress", "playerCurrentPositionTime",
          "playerFileSize", "playerSpeed")


def read() -> tuple[dict, bytes]:
    blob = rcp_read.read_model_stable(fresh=True)
    out = {}
    for p in FIELDS:
        hits = rcp_read.find_all(blob, p)
        out[p] = hits[0][0] if hits else None
    return out, blob


def show(tag: str, v: dict) -> None:
    print(f"  {tag:<10} state={v['playerState']!r} progress={v['playerProgress']!r} "
          f"pos={v['playerCurrentPositionTime']!r} size={v['playerFileSize']!r} "
          f"path={v['playerFilePath']!r}")


def candidates(blob: bytes) -> list:
    """Something to play: a recording if there is one, otherwise a factory pad WAV."""
    recs = [v for v, k in rcp_read.find_all(blob, "recordingContent") if k == "str"]
    paths = [str(r).split("|")[2] for r in recs if len(str(r).split("|")) > 2]
    if paths:
        return paths
    return [p for p, k in rcp_read.find_all(blob, "padFilePath") if k == "str" and p]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="show what is playable and stop")
    ap.add_argument("--play", action="store_true", help="load a file and press play")
    ap.add_argument("--state", type=int, default=2, help="the value to write to playerState (2 plays)")
    ap.add_argument("--seconds", type=float, default=4.0, help="how long to watch it")
    args = ap.parse_args()

    before, blob0 = read()
    show("BEFORE", before)
    files = candidates(blob0)
    print(f"\n{len(files)} playable file(s); first few:")
    for f in files[:5]:
        print("   ", f)
    if args.list or not args.play:
        return 0
    if not files:
        print("nothing to play.")
        return 1

    target = files[0]
    print(f"\nLOADING {target}")
    try:
        _t.write_at(PLAYER, "playerFilePath", "str", target)
        time.sleep(1.2)
        loaded, _ = read()
        show("LOADED", loaded)
        # A file size the unit filled in ITSELF is the first real signal: it means the path was
        # accepted and the file opened, before a single sample is played.
        print(f"  the desk "
              f"{'DID' if loaded['playerFileSize'] else 'did NOT'} report a file size back")

        print(f"\nPLAY (playerState = {args.state})")
        live: dict[str, set] = {"playerProgress": set(), "playerCurrentPositionTime": set()}
        with push_handle("player test") as dev:
            _t.write_at(PLAYER, "playerState", "int", args.state)
            for at, path, name, value in pushes(dev, args.seconds):
                if name.startswith("player"):
                    print(f"  +{at:5.1f}s {path} {name} = {value!r}", flush=True)
                    if name in live:
                        live[name].add(repr(value))
        print()
        check_true("the progress moved, so the desk was playing",
                   any(len(values) > 1 for values in live.values()))
    finally:
        print("\nrestoring...")
        _t.write_at(PLAYER, "playerState", "int", 0)
        time.sleep(1.0)
        _t.write_at(PLAYER, "playerFilePath", "str", str(before["playerFilePath"] or ""))
        time.sleep(1.0)
        after, blob2 = read()
        show("AFTER", after)
        check("the player is stopped", after["playerState"], 0)
        check("the path is back", after["playerFilePath"] or "", before["playerFilePath"] or "")
        check("no stray: no property's occurrence count moved",
              count_changes(stray_counts(blob0), stray_counts(blob2)), ([], [], []))
    return _testkit.finish()


if __name__ == "__main__":
    raise SystemExit(main())
