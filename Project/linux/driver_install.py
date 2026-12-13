"""Linux's `driver_install`: there is nothing to install. RODE make no Virtual Devices driver for
Linux, and none is needed: the system's own ALSA UCM profile for the RODECaster Pro II names the
desk's USB channels as devices (`linux/virtual_devices`).

`ZIP_URL` is empty because there is no archive, so an install refuses before anything reaches the
network, and `signature` and `launch` refuse as well.
"""
from __future__ import annotations

from typing import NamedTuple

ZIP_URL = ""
INSTALLER_SUFFIX = ""

_NOTHING = ("RODE make no driver for Linux, and none is needed: Linux sets up the desk's audio "
            "devices itself")


class Signature(NamedTuple):
    valid: bool
    report: str
    organisation: str
    subject: str


def signature(path: str) -> Signature:
    raise OSError(_NOTHING)


def launch(path: str) -> None:
    raise OSError(_NOTHING)
