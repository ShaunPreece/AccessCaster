"""Offline check: a desk on its USB 2 socket alone is reported as connected for audio only.

THE STATE IT IS ABOUT. The RODECaster has two USB sockets and this protocol works over exactly one
interface, MI_09, on the socket nearest the power inlet (USB 1). USB 2 is a device of its own
(PID 0x0026 on the Pro II): its audio works, and its control-shaped interface MI_03 answers
nothing. A second computer on USB 2 is a normal setup, so the app names the state rather than
calling it a fault, and says which socket it controls the desk over.

TWO THINGS ARE PINNED HERE, and the first is why the second is reachable. `find_control_interface`
must return None rather than falling back to MI_03, so that every caller's own "no desk" path runs
instead of a silent no-op; and the app must then tell a desk on USB 2 from no desk at all. So the
finder is NOT stubbed below: only the interface list is, and the real finder runs over it.

Offline: the interface list is stubbed, so no unit is needed and no cable has to be pulled.

    python DevTools/test_half_connected.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bootstrap  # noqa: F401
import _testkit
import device_page
import rcp_hid
from _testkit import check, patched


def iface(interface_number, product_id=0x0026, name="RODECaster Pro II"):
    return rcp_hid.RodeInterface(path=b"fake", product_id=product_id,
                                 interface_number=interface_number,
                                 usage_page=rcp_hid.CONTROL_USAGE_PAGE,
                                 usage=rcp_hid.CONTROL_USAGE, product_string=name,
                                 serial_number="")


def on_bus(ifaces):
    """Stub the HID interface list. The finder is left real on purpose."""
    rcp_hid.forget_interfaces()
    return patched((rcp_hid, {"enumerate_interfaces": lambda *a, **k: list(ifaces)}))


def raised(fn):
    try:
        fn()
    except rcp_hid.NoDesk as exc:
        return exc
    return None


print("\nNOTHING PLUGGED IN AT ALL")
with on_bus([]):
    d = device_page.read_status()
    check("reports not connected", d["connected"], False)
    check("and not audio only", d["audio_only"], None)
    check("and says to check the power", "powered on" in d["message"].lower(), True)
    check("and says WHICH socket, because a cable in the other one gives exactly this message",
          "nearest the power inlet" in d["message"].lower(), True)
    exc = raised(rcp_hid.require_control_interface)
    check("a read or write refuses with the same words", str(exc), d["message"])

print("\nUSB 2 ALONE: the audio interface is there, the control one is not")
with on_bus([iface(3)]):
    d = device_page.read_status()
    check("the finder refuses MI_03 rather than handing it out as a control interface",
          rcp_hid.find_control_interface(), None)
    check("this is NOT reported as connected", d["connected"], False)
    check("it is reported as audio only, naming the desk", d["audio_only"], "RODECaster Pro II")
    check("the message says so", "connected for audio only" in d["message"], True)
    check("and names the socket the app controls the desk over",
          "nearest the power inlet" in d["message"].lower(), True)
    check("it does not call a normal setup a fault", "plug" in d["message"].lower(), False)
    check("the interface it did find is still reported for troubleshooting",
          bool(d.get("control_interface")), True)
    exc = raised(rcp_hid.require_control_interface)
    check("a read or write refuses with the desk's name", exc.audio_only, "RODECaster Pro II")
    check("in the same words", str(exc), d["message"])

print("\nUSB 1 CONNECTED, USB 2 AS WELL")
with on_bus([iface(3), iface(9, 0x0078)]):
    check("a desk that can be controlled is not audio only", rcp_hid.audio_only_name(), None)
    check("and the finder gives MI_09", rcp_hid.find_control_interface().interface_number, 9)

print("\nTHE NAME")
with on_bus([iface(3, name="")]):
    check("a desk with no product string is still named", rcp_hid.audio_only_name(), "RODECaster")

rcp_hid.forget_interfaces()
sys.exit(_testkit.finish())
