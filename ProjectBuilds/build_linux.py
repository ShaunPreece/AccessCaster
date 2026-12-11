"""Build AccessCaster's Linux release: ProjectBuilds/Output/AccessCaster-<version>-linux.tar.gz.

    python ProjectBuilds/build_linux.py

The tarball is what a Linux user installs and what the update check downloads
(`selfupdate.downloader.file_name_for`). It holds one folder, AccessCaster-<version>-linux:

    install.sh, install.py, uninstall.sh   the installer (ProjectBuilds/linux/)
    app/                                    the app's own files: Project/ as git lists it, and the
                                            factory JSON files flat beside them, as the frozen
                                            builds bundle them (`paths.resource_path`)
    icons/<n>.png                           the menu icon at each size Project/assets/icon.ico holds

No Python runtime and no third-party packages: the app runs on the system's own (install.sh).
Project/ is read with `git ls-files`, tracked files and untracked ones git does not ignore, so
nothing private or generated is packed. Build from a clean checkout of the release commit: the
files are taken from the working tree as they are.

THE SAME FILES MAKE THE SAME BYTES. Every entry has a fixed time, owner and mode, in sorted order,
and gzip stores no time or name, so the SHA-256 printed at the end identifies the contents.
Needs only Python and git: every image in icon.ico is a PNG, copied out as it is.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import os
import re
import struct
import subprocess
import sys
import tarfile

BUILDS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BUILDS)
PROJECT = os.path.join(ROOT, "Project")
ASSETS = os.path.join(ROOT, "ProjectAssets")
INSTALLER = os.path.join(BUILDS, "linux")
OUTPUT = os.path.join(BUILDS, "Output")

FACTORY_FILES = ("mic_presets.json", "fx_recipes.json")
INSTALLER_FILES = ("install.sh", "install.py", "uninstall.sh")
EXECUTABLE = ("install.sh", "uninstall.sh")
_PNG = b"\x89PNG\r\n\x1a\n"


def version() -> str:
    with open(os.path.join(PROJECT, "version.py"), encoding="utf-8") as file:
        found = re.search(r'^__version__\s*=\s*"([^"]+)"', file.read(), re.M)
    if found is None:
        raise SystemExit("build_linux.py: could not read __version__ from Project/version.py")
    return found.group(1)


def project_files() -> list[str]:
    """Project/'s files relative to it, as git lists them, that exist in the working tree."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "Project"],
        cwd=ROOT, check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    files = set()
    for name in listed:
        if not name or "__pycache__" in name.split("/") or name.endswith(".pyc"):
            continue
        if os.path.isfile(os.path.join(ROOT, name)):
            files.add(os.path.relpath(name, "Project"))
    if "tray.py" not in files:
        raise SystemExit("build_linux.py: git listed no Project/tray.py")
    return sorted(files)


def icon_pngs(path: str) -> dict[int, bytes]:
    """{size: PNG bytes} for each image in an .ico, refusing one that is not a square PNG."""
    with open(path, "rb") as file:
        data = file.read()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or kind != 1:
        raise SystemExit(f"build_linux.py: {path} is not an icon file")
    images = {}
    for i in range(count):
        _w, _h, _colours, _r, _planes, _bits, size, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + 16 * i)
        png = data[offset:offset + size]
        if not png.startswith(_PNG):
            raise SystemExit(f"build_linux.py: image {i} in {path} is not a PNG; regenerate the "
                             "icon with gen_icon.py")
        width, height = struct.unpack_from(">II", png, 16)
        if width != height:
            raise SystemExit(f"build_linux.py: image {i} in {path} is not square")
        images[width] = png
    return images


def entry(name: str, data: bytes, executable: bool = False) -> tuple[tarfile.TarInfo, bytes]:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o755 if executable else 0o644
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info, data


def read(path: str) -> bytes:
    with open(path, "rb") as file:
        return file.read()


def build() -> str:
    release = version()
    top = f"AccessCaster-{release}-linux"
    entries = []
    for name in INSTALLER_FILES:
        entries.append(entry(f"{top}/{name}", read(os.path.join(INSTALLER, name)),
                             name in EXECUTABLE))
    for name in project_files():
        entries.append(entry(f"{top}/app/{name}", read(os.path.join(PROJECT, name))))
    for name in FACTORY_FILES:
        entries.append(entry(f"{top}/app/{name}", read(os.path.join(ASSETS, name))))
    for size, png in icon_pngs(os.path.join(PROJECT, "assets", "icon.ico")).items():
        entries.append(entry(f"{top}/icons/{size}.png", png))
    entries.sort(key=lambda pair: pair[0].name)

    os.makedirs(OUTPUT, exist_ok=True)
    target = os.path.join(OUTPUT, f"{top}.tar.gz")
    partial = target + ".partial"
    with open(partial, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for info, data in entries:
                    tar.addfile(info, io.BytesIO(data))
    os.replace(partial, target)
    return target


def main() -> int:
    target = build()
    digest = hashlib.sha256(read(target)).hexdigest()
    print(f"Built {target}")
    print(f"SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
