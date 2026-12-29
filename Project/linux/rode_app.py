"""Linux's `rode_app` process lookup: RODE make no app for Linux, so none of theirs is ever running
and the desk model is never second-guessed for one."""
from __future__ import annotations

PROCESS = "RODECaster App"


def running(process: str) -> bool:
    return False
