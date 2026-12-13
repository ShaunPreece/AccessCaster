#!/bin/sh
# Install AccessCaster for this user, from the folder this script is in.
#
#     sh install.sh            install, or reinstall over an installed copy
#     sh install.sh --update   what the running app starts to update itself (install.py says how)
#
# The app runs on the system's own Python, wxPython, PyGObject and GTK, so the screen reader meets
# the same GTK it meets everywhere else. This script installs none of them: it checks for each and,
# when one is missing, names the packages to install and stops before anything is changed. The
# install itself is install.py, beside this script, which needs nothing more than Python.
set -u

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P) || exit 1

if [ -x /usr/bin/python3 ]; then
    python=/usr/bin/python3
else
    python=$(command -v python3 2>/dev/null) || python=""
fi

# One word per thing missing. Written for any Python 3, so an old one still reports itself rather
# than failing to parse.
missing=""
if [ -n "$python" ]; then
    missing=$("$python" -I - <<'EOF'
import ctypes
import sys

if sys.version_info < (3, 12):
    print("python")
    sys.exit()
for module, word in (("wx", "wx"), ("cryptography.hazmat.primitives.asymmetric.ed25519",
                                    "cryptography")):
    try:
        __import__(module)
    except Exception:
        print(word)
# hidapi with the hidraw backend: PyPI's `hidraw` module, or a distribution's `hid` that is not
# linked to libusb (the app's linux.hid_access applies the same rule).
try:
    import hidraw  # noqa: F401
except Exception:
    try:
        import hid  # noqa: F401
        with open("/proc/self/maps", encoding="utf-8", errors="replace") as maps:
            if any("libhidapi-libusb" in line or "/libusb-1" in line for line in maps):
                print("hidraw")
    except Exception:
        print("hidraw")
try:
    import gi
except Exception:
    print("gi")
else:
    for namespace, version, word in (("Gtk", "3.0", "gtk"), ("Atk", "1.0", "atk")):
        try:
            gi.require_version(namespace, version)
            __import__("gi.repository." + namespace)
        except Exception:
            print(word)
for library, word in (("libpulse.so.0", "libpulse"), ("libpulse-simple.so.0", "libpulse")):
    try:
        ctypes.CDLL(library)
    except OSError:
        print(word)
EOF
) || missing="python"
else
    missing="python"
fi

if [ -n "$missing" ]; then
    arch=""
    if [ -r /etc/os-release ]; then
        # shellcheck disable=SC1091
        ids=$(. /etc/os-release && printf '%s %s' "${ID:-}" "${ID_LIKE:-}")
        case " $ids " in *" arch "*) arch=yes ;; esac
    fi
    packages=""
    names=""
    for word in $missing; do
        case $word in
            python) package=python; name="Python 3.12 or newer" ;;
            wx) package=python-wxpython; name="wxPython" ;;
            gi) package=python-gobject; name="PyGObject" ;;
            gtk) package=gtk3; name="GTK 3" ;;
            atk) package=at-spi2-core; name="ATK" ;;
            cryptography) package=python-cryptography; name="the cryptography module" ;;
            hidraw) package=python-hidapi; name="the hidraw module from hidapi" ;;
            libpulse) package=libpulse; name="libpulse" ;;
            *) continue ;;
        esac
        case " $packages " in *" $package "*) continue ;; esac
        packages="$packages $package"
        names="$names, $name"
    done
    echo "AccessCaster needs software this system does not have yet: ${names#, }."
    if [ -n "$arch" ]; then
        echo "Install it with this command, then run this script again:"
        echo "    sudo pacman -S --needed$packages"
    else
        echo "Install it with your system's package manager, then run this script again."
    fi
    echo "Nothing has been changed."
    exit 1
fi

exec "$python" -I "$here/install.py" "$@"
