"""AccessCaster - small helpers for sentences that are spoken as well as shown.

Everything the app says passes through a screen reader or the announcer, so counts, lists and
lengths are written as a person says them: "2 minutes 5 seconds", never "2:05"; "Mic 1, Mic 2 and
Chat", never "Mic 1 + Mic 2 + Chat".
"""
from __future__ import annotations

import datetime
import sys

# The operating system by the name its users know it by, for a sentence about what it did.
OS_NAME = {"win32": "Windows", "darwin": "macOS", "linux": "Linux"}.get(sys.platform, sys.platform)
# Where the system keeps an app's icon while its window is closed, for a sentence.
TRAY = {"win32": "the system tray", "darwin": "the menu bar",
        "linux": "the background"}.get(sys.platform, "the system tray")
# The keys that switch between open apps.
APP_SWITCHER = {"win32": "Alt+Tab", "darwin": "Command+Tab"}.get(sys.platform, "Alt+Tab")
# The keys that open the focused control's context menu.
MENU_KEY = {"win32": "the Applications key",
            "darwin": "VoiceOver, Shift and M"}.get(sys.platform, "the Applications key")


def percent(level) -> int:
    """A 0 to 1 level as the whole percent spoken."""
    return max(0, min(100, int(round(float(level) * 100))))


# A CHANNEL level (a fader, a virtual fader, a channel's level in an output mix) passes its signal
# unchanged anywhere from 66 to 74 percent: the desk's curve is flat at 0 dB across that band, so
# every value in it is said as unity (desk_labels.channel_level_words). Monitor and headphone levels
# are other scales and never say unity.
UNITY_PERCENT = range(66, 75)


def plural(n: int, word: str, many: str | None = None) -> str:
    """`word` or its plural for a count of `n`, without the number: plural(2, "pad") is "pads".

    `many` is the plural when it is not simply `word` + "s" (plural(n, "entry", "entries")), and
    also serves verbs that agree with a count (plural(n, "was", "were"))."""
    if n == 1:
        return word
    return many if many is not None else word + "s"


def count(n: int, word: str, many: str | None = None) -> str:
    """The number and the word together: count(3, "mic") is "3 mics"."""
    return f"{n} {plural(n, word, many)}"


def join_and(items) -> str:
    """A spoken list: "A", "A and B", "A, B and C". Empty gives ""."""
    items = list(items)
    if len(items) <= 1:
        return items[0] if items else ""
    return ", ".join(items[:-1]) + " and " + items[-1]


def join_or(items) -> str:
    """A spoken choice: "A", "A or B", "A, B or C". Empty gives ""."""
    items = list(items)
    if len(items) <= 1:
        return items[0] if items else ""
    return ", ".join(items[:-1]) + " or " + items[-1]


def describe_duration(seconds) -> str:
    """A length said the way a person says it. Never "0:07.3": a screen reader reads punctuation
    and a decimal, and neither carries meaning here. The smaller unit is dropped when it is zero,
    and seconds are dropped altogether once the length passes an hour."""
    if seconds is None:
        return "length unknown"
    seconds = int(round(seconds))
    if seconds < 60:
        return count(seconds, "second")
    mins, secs = divmod(seconds, 60)
    if mins < 60:
        return count(mins, "minute") + (f" {count(secs, 'second')}" if secs else "")
    hours, mins = divmod(mins, 60)
    return count(hours, "hour") + (f" {count(mins, 'minute')}" if mins else "")


def spoken_date(d: datetime.date, year: bool = True) -> str:
    """A date as a person says it: "3rd October 2026", or "3rd October" without the year. Never
    all digits, which a screen reader reads aloud as the wrong date in half the world."""
    n = d.day
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix} {d.strftime('%B')}" + (f" {d.year}" if year else "")


def spoken_datetime(t: datetime.datetime) -> str:
    """A date and time as a person says it: "3rd October 2026 at 14:03"."""
    return spoken_date(t.date()) + t.strftime(" at %H:%M")
