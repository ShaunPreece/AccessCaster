"""Linux's `hid_access`: the kernel's hidraw driver gives every open handle on a device its own
copy of each report, so the handles share the desk already.

`binding()` is the hidapi module to use, which must reach the desk through hidraw. hidapi's libusb
backend claims the desk's USB interface for one handle instead, so a binding built on it is refused.
The PyPI build of cython-hidapi puts the hidraw backend in a module of its own, `hidraw`, and links
its `hid` module to libusb; a distribution's build (Arch's python-hidapi) links `hid` itself to
libhidapi-hidraw. Which one `hid` is shows in the libraries the process has mapped once it is
imported.
"""


def share_devices() -> None:
    pass


def _libusb_mapped() -> bool:
    try:
        with open("/proc/self/maps", encoding="utf-8", errors="replace") as fh:
            return any("libhidapi-libusb" in line or "/libusb-1" in line for line in fh)
    except OSError:
        return False


def binding():
    try:
        import hidraw
        return hidraw
    except ImportError:
        pass
    import hid
    if _libusb_mapped():
        raise ImportError("hidapi's hid module here uses libusb, which takes the desk's USB "
                          "interface from the system; install a build with the hidraw backend, "
                          "such as the distribution's python-hidapi")
    return hid
