"""Linux's `instance.claim`: the same exclusive `flock` on a file in /tmp as macOS's, which is
plain POSIX (`mac/instance.py` says how it works)."""
from mac.instance import claim

__all__ = ["claim"]
