"""Linux's `virtual_devices`: there is no RODE driver here, and the half that follows the system's
devices does nothing yet.

The desk's separate outputs and inputs (System, Chat, Game, Music, Virtual A and Virtual B; the
Microphone and Main inputs) come from the system's ALSA UCM profile for the RODECaster Pro II,
`USB-Audio/RODE/` in alsa-ucm-conf, which splits the desk's USB channels into named devices with
no driver of RODE's. So no driver is needed (`NEEDS_DRIVER`) or reported, there is no service and
no binding to see (`SEES_BINDING`), and the endpoint half returns empty results, as macOS's does.
"""
import threading

NEEDS_DRIVER = False
SEES_BINDING = False


def driver_state() -> dict:
    return {"installed": False}


def service_state() -> dict:
    return {}


def sync_endpoints(status, expect_connected, move_default: bool, parked: str) -> dict:
    return {}


def park_default():
    return None


def hold_default(endpoint_id: str) -> bool:
    return False


def default_to_system(timeout_s: float) -> str:
    return ""


def virtual_endpoint_counts() -> tuple:
    return 0, 0


def watch_endpoints(on_change, stop: threading.Event) -> None:
    stop.wait()
