"""Offline checks for linux.hid_access.binding: hidapi through hidraw, never libusb. No device.

    python DevTools/test_linux_hid.py
"""
import sys

import _bootstrap  # noqa: F401  (puts Project/ on sys.path)
import _testkit
from _testkit import check, check_true, patched

if not sys.platform.startswith("linux"):
    print("Linux only: skipped.")
    sys.exit(0)

import contextlib  # noqa: E402
import types  # noqa: E402

from linux import hid_access  # noqa: E402


@contextlib.contextmanager
def modules(**entries):
    """`sys.modules` with `entries` in place, as the import machinery reads it."""
    saved = {name: sys.modules.get(name, KeyError) for name in entries}
    sys.modules.update(entries)
    try:
        yield
    finally:
        for name, was in saved.items():
            if was is KeyError:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = was

fake_hidraw = types.ModuleType("hidraw")
fake_hid = types.ModuleType("hid")

print("BINDING: the hidraw backend, whichever module carries it")
with modules(hidraw=fake_hidraw, hid=fake_hid):
    check_true("PyPI's own hidraw module is taken first", hid_access.binding() is fake_hidraw)
with modules(hidraw=None, hid=fake_hid), patched((hid_access,
                                                  {"_libusb_mapped": lambda: False})):
    check_true("a distribution's hid on libhidapi-hidraw is taken",
               hid_access.binding() is fake_hid)
with modules(hidraw=None, hid=fake_hid), patched((hid_access,
                                                  {"_libusb_mapped": lambda: True})):
    try:
        hid_access.binding()
        refused = ""
    except ImportError as exc:
        refused = str(exc)
    check("a hid on libusb is refused, saying why", refused.startswith(
        "hidapi's hid module here uses libusb"), True)

sys.exit(_testkit.finish())
