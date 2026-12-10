"""Linux's `autostart`: an XDG autostart entry, which the desktop starts when this user signs in.

    $XDG_CONFIG_HOME/autostart/AccessCaster.desktop   (~/.config when the variable is unset)
      Exec=<the app's executable> --startup

GNOME, KDE and the other desktops that follow the XDG Autostart specification read it, and their
own startup settings list it, where it can be switched off too. An entry switched off there
(`Hidden=true`, or GNOME's `X-GNOME-Autostart-enabled=false`) starts nothing, so it reads as none.

The command is the entry's Exec value exactly as written in the file, so what `current` reads back
compares equal to what `command_for` made. Writing the file does not start anything: the desktop
reads it at the next sign-in.
"""
from __future__ import annotations

import os
import re

FILE_NAME = "AccessCaster.desktop"
_GROUP = "[Desktop Entry]"

# An argument made only of these needs no quotes in an Exec value. Anything else is quoted, which
# the Desktop Entry specification allows for any argument.
_PLAIN = re.compile(r"[A-Za-z0-9_./+,:@-]+")


def _entry_path() -> str:
    """Read at each call, so a change of XDG_CONFIG_HOME is followed. A relative value is invalid
    under the Base Directory specification and is ignored."""
    base = os.environ.get("XDG_CONFIG_HOME", "")
    if not os.path.isabs(base):
        base = os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "autostart", FILE_NAME)


def _exec_argument(arg: str) -> str:
    """One argument as an Exec value holds it. Quoting escapes `"`, `` ` ``, `$` and a backslash
    with a backslash; the value as a whole then escapes every backslash again, because the file's
    string escapes are undone before the quoting is read. A literal % is %% either way."""
    arg = arg.replace("%", "%%")
    if _PLAIN.fullmatch(arg):
        return arg
    quoted = re.sub(r'(["`$\\])', r"\\\1", arg)
    return '"' + quoted.replace("\\", "\\\\") + '"'


def command_for(exe: str, flag: str) -> str:
    return " ".join(_exec_argument(arg) for arg in (exe, flag))


def _entry() -> dict | None:
    """The keys of the file's Desktop Entry group, or None when there is no readable file."""
    try:
        with open(_entry_path(), encoding="utf-8") as file:
            lines = file.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    keys, inside = {}, False
    for line in lines:
        text = line.strip()
        if text.startswith("["):
            inside = text == _GROUP
        elif inside and "=" in text and not text.startswith("#"):
            key, _, value = text.partition("=")
            keys[key.strip()] = value.strip()
    return keys


def current() -> str | None:
    keys = _entry()
    if not keys or not keys.get("Exec"):
        return None
    if keys.get("Hidden", "").lower() == "true":
        return None
    if keys.get("X-GNOME-Autostart-enabled", "").lower() == "false":
        return None
    return keys["Exec"]


def install(command: str) -> None:
    if "\n" in command or "\r" in command:
        raise ValueError("a startup command cannot span lines")
    entry = "\n".join([
        _GROUP,
        "Type=Application",
        "Name=AccessCaster",
        f"Exec={command}",
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
        "",
    ])
    path = _entry_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    partial = path + ".partial"
    with open(partial, "w", encoding="utf-8") as file:
        file.write(entry)
    os.replace(partial, path)


def remove() -> None:
    try:
        os.remove(_entry_path())
    except FileNotFoundError:
        pass
