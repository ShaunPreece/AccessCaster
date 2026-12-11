"""Linux's MIDI output (Project/linux/midi_out.py, through Project/midi_out.py), offline: the desk's
port found from a fake `/proc/asound` tree, UMP and input-only devices left out, the device file
opened write-only, shared and non-blocking, the exact bytes of a pad press and release, the
refusal when no desk port exists or another program holds it, and a close that never raises.

NOTHING REACHES A MIDI PORT. The module's `/proc/asound` and `/dev/snd` are pointed at a temporary
tree whose "device" is a regular file, and the facade's own write guard is lifted only around the
sends made to that file.

Skipped off Linux.

Run:  python DevTools/test_linux_midi.py
"""
from __future__ import annotations

import errno
import os
import sys
import tempfile

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)

if sys.platform != "linux":
    print("Linux only: skipped.")
    sys.exit(0)

import _testkit  # noqa: E402
import midi_out  # noqa: E402
import write_guard  # noqa: E402
from _testkit import check, check_in, patched  # noqa: E402
from linux import midi_out as linux_midi  # noqa: E402


def _open_sound_files(root: str = "/dev/snd") -> list:
    found = []
    for fd in os.listdir("/proc/self/fd"):
        try:
            target = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue
        if target.startswith(root):
            found.append(target)
    return found


check("importing midi_out opens nothing", (midi_out._handle, _open_sound_files()), (None, []))

DESK = ("RODECaster Pro II\n\nType: Legacy\nOutput 0\n  Tx bytes     : 0\n"
        "Input 0\n  Rx bytes     : 0\n")
SYNTH = "USB Synth\n\nOutput 0\n  Tx bytes     : 12\nOutput 1\n  Tx bytes     : 0\n"
UMP = "RODECaster UMP\n\nType: UMP\nOutput 0\n  Tx bytes     : 0\n"
KEYS = "Keyboard\n\nType: Legacy\nInput 0\n  Rx bytes     : 0\n"


def tree(root, files):
    """A fake `/proc/asound` and `/dev/snd` under `root`: `files` maps "card<C>/midi<D>" to its
    text, and every port gets a regular file for its device."""
    proc, dev = os.path.join(root, "proc"), os.path.join(root, "dev")
    os.makedirs(dev, exist_ok=True)
    for where, text in files.items():
        path = os.path.join(proc, where)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        card, device = where.replace("card", "").split("/midi")
        open(os.path.join(dev, f"midiC{card}D{device}"), "wb").close()
    os.makedirs(os.path.join(proc, "card9"), exist_ok=True)       # a card with no MIDI
    return proc, dev


with tempfile.TemporaryDirectory(prefix="accesscaster-midi-") as root:
    proc, dev = tree(root, {"card1/midi0": UMP, "card2/midi0": KEYS, "card3/midi0": DESK,
                            "card0/midi1": SYNTH})
    with patched((linux_midi, {"PROC_ROOT": proc, "DEV_ROOT": dev})):
        check("every byte output is listed by its kernel name, in card order",
              linux_midi.ports(), ["USB Synth", "RODECaster Pro II"])
        check("the desk is found by the facade's name", midi_out.find_port(), (3, 0))
        check("an exact name wins", linux_midi.find("USB Synth"), (0, 1))
        check("a UMP device is not offered", linux_midi.find("RODECaster UMP"), None)
        check("nor an input with no output", linux_midi.find("Keyboard"), None)
        check("an absent name is None", linux_midi.find("Nothing here"), None)

        opens = []
        real_open = os.open

        def recording_open(path, flags, *rest):
            opens.append((path, flags))
            return real_open(path, flags, *rest)

        with patched((os, {"open": recording_open})):
            handle = linux_midi.open_port(linux_midi.DESK_PORT)
            check("opening the port opens the desk's device file once, to check it, and holds "
                  "nothing", (handle, [p for p, _f in opens], _open_sound_files(dev)),
                  (os.path.join(dev, "midiC3D0"), [os.path.join(dev, "midiC3D0")], []))
            linux_midi.send(handle, 0xB0, 35, 127)
        check("a send opens it again, write-only, shared, non-blocking and not inherited",
              opens[1:], [(os.path.join(dev, "midiC3D0"),
                           os.O_WRONLY | os.O_APPEND | os.O_NONBLOCK | os.O_CLOEXEC)])
        check("and closes it after the message", _open_sound_files(dev), [])
        linux_midi.close_port(handle)
        linux_midi.close_port(handle)
        with open(os.path.join(dev, "midiC3D0"), "rb") as fh:
            check("a send is the message's three bytes", fh.read(), b"\xb0\x23\x7f")
        check("and a second close does not raise", True, True)

        try:
            midi_out.press_pad(1)
            refused = ""
        except RuntimeError as exc:
            refused = str(exc)
        check_in("the facade still refuses a send in a test", "REFUSING TO PLAY A PAD", refused)

        open(os.path.join(dev, "midiC3D0"), "wb").close()
        with patched((write_guard, {"_REFUSING": False}), (midi_out, {"time": type(
                "T", (), {"sleep": staticmethod(lambda _s: None)})})):
            midi_out.play_pad(1)
            midi_out.press_pad(8)
            midi_out.release_pad(8)
            midi_out.close()
        with open(os.path.join(dev, "midiC3D0"), "rb") as fh:
            check("pad 1 is press then release on channel 1, pad 8 on channel 8", fh.read(),
                  b"\xb0\x23\x7f\xb0\x23\x00\xb7\x23\x7f\xb7\x23\x00")
        check("and the facade's handle is closed", midi_out._handle, None)

        def busy(path, flags, *rest):
            raise OSError(errno.EBUSY, os.strerror(errno.EBUSY), path)

        def denied(path, flags, *rest):
            raise OSError(errno.EACCES, os.strerror(errno.EACCES), path)

        for opener, want in ((busy, "another program is holding the desk's MIDI port"),
                             (denied, "this user is not allowed to open the desk's MIDI port")):
            with patched((os, {"open": opener})):
                try:
                    linux_midi.open_port(linux_midi.DESK_PORT)
                    message = ""
                except RuntimeError as exc:
                    message = str(exc)
            check_in(f"a refused open says why: {want}", want, message)

        with patched((os, {"write": lambda _fd, data: 2})):
            try:
                linux_midi.send(os.path.join(dev, "midiC3D0"), 0xB0, 35, 127)
                short = ""
            except OSError as exc:
                short = str(exc)
        check("a short write is an OSError, so the facade reopens and retries", short,
              "the desk's MIDI port took 2 of 3 bytes")

    proc, dev = tree(os.path.join(root, "nodesk"), {"card0/midi0": SYNTH})
    with patched((linux_midi, {"PROC_ROOT": proc, "DEV_ROOT": dev})):
        check("with no desk attached it is not found", midi_out.find_port(), None)
        try:
            linux_midi.open_port(linux_midi.DESK_PORT)
            message = ""
        except RuntimeError as exc:
            message = str(exc)
        check("and the open is refused, saying so", message,
              "Linux is not offering the desk's 'RODECaster' MIDI port. Check the desk is "
              "connected to this computer by USB")

check("no sound device was opened", _open_sound_files(), [])

sys.exit(_testkit.finish())
