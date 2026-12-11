"""Linux's `midi_out` ports: the kernel's raw MIDI devices (ALSA rawmidi), with no package.

A port is one raw MIDI device with an output, named as the kernel names it: the first line of
`/proc/asound/card<C>/midi<D>`, which is the desk's product name ("RODECaster Pro II"), followed by
an "Output <n>" section for each output it has. Its id is (card, device), and it is written at
`/dev/snd/midiC<C>D<D>`. A device whose file says "Type: UMP" takes MIDI 2.0 packets rather than
bytes, so it is not offered.

A handle is the device file's path. Each `send` opens it, writes the message's three bytes and closes
it again, so the output is held only for the moment of a message: another program that wants the
port, a music program subscribing to the desk through the ALSA sequencer above all, opens it in the
exclusive mode, which fails as busy while anything else holds it. Opening a device file costs
microseconds, so a pad shortcut is no slower for it. The file is opened write-only with O_NONBLOCK
and O_APPEND:
  - O_APPEND is the kernel's shared mode for a raw MIDI output: a second program may hold the same
    output open while it is in that mode too, and each write goes out whole or not at all, so two
    programs never interleave the bytes of their messages. A program that opens the output in the
    ordinary exclusive mode (the ALSA sequencer, once something subscribes to the desk's port, or
    `amidi`) cannot share it: the open made second fails as busy, whichever of the two it is.
  - O_NONBLOCK, because the kernel refuses O_APPEND without it, and so a full output fails at once
    as OSError rather than holding a pad shortcut up.
"""
from __future__ import annotations

import errno
import glob
import os
import re

DESK_PORT = "RODECaster"

PROC_ROOT = "/proc/asound"
DEV_ROOT = "/dev/snd"

_PORT_FILE = re.compile(r"card(\d+)/midi(\d+)$")


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _outputs():
    """(card, device, name) for every raw MIDI device with a byte-stream output, in card order."""
    found = []
    for path in glob.glob(os.path.join(PROC_ROOT, "card[0-9]*", "midi[0-9]*")):
        match = _PORT_FILE.search(path.replace(os.sep, "/"))
        if not match:
            continue
        lines = _read(path).splitlines()
        if not lines or not lines[0].strip():
            continue
        if any(line.strip() == "Type: UMP" for line in lines):
            continue
        if not any(line.startswith("Output ") for line in lines):
            continue
        found.append((int(match.group(1)), int(match.group(2)), lines[0].strip()))
    return sorted(found)


def ports() -> list:
    return [name for _card, _device, name in _outputs()]


def find(name: str):
    """(card, device) of the output named `name`, or failing that the first whose name contains
    it, since the kernel names the port after the product, such as "RODECaster Pro II"."""
    found = _outputs()
    exact = next(((card, device) for card, device, own in found if own == name), None)
    return exact or next(((card, device) for card, device, own in found if name in own), None)


def device_path(port) -> str:
    card, device = port
    return os.path.join(DEV_ROOT, f"midiC{card}D{device}")


def _open(path: str) -> int:
    return os.open(path, os.O_WRONLY | os.O_APPEND | os.O_NONBLOCK | os.O_CLOEXEC)


def open_port(name: str):
    """The port's path, once it has opened, so a port that cannot be used says why now."""
    port = find(name)
    if port is None:
        raise RuntimeError(f"Linux is not offering the desk's {name!r} MIDI port. Check the desk "
                           f"is connected to this computer by USB")
    path = device_path(port)
    try:
        os.close(_open(path))
    except OSError as exc:
        if exc.errno == errno.EBUSY:
            raise RuntimeError("another program is holding the desk's MIDI port. Close it, or "
                               "disconnect it from the desk, and try again") from None
        if exc.errno == errno.EACCES:
            raise RuntimeError(f"this user is not allowed to open the desk's MIDI port, "
                               f"{path}") from None
        raise RuntimeError(f"could not open the desk's MIDI port ({exc.strerror})") from None
    return path


def send(handle, status: int, data1: int, data2: int) -> None:
    fd = _open(handle)
    try:
        written = os.write(fd, bytes((status, data1, data2)))
    finally:
        os.close(fd)
    if written != 3:
        raise OSError(f"the desk's MIDI port took {written} of 3 bytes")


def close_port(handle) -> None:
    """Nothing is held between messages."""
