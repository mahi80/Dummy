"""Telling an outage from a mistake.

An outage (a lost connection, a time-out, a server that is restarting) is worth
waiting out and trying again. Anything else is a fault in the request or the
data, and trying again would only repeat it.
"""

from __future__ import annotations

# Named, not imported: the drivers these come from are optional at run time.
_OUTAGE_CLASSES = frozenset(
    {
        # psycopg and its pool
        "OperationalError",
        "PoolTimeout",
        "PoolClosed",
        # pymongo
        "AutoReconnect",
        "ConnectionFailure",
        "NetworkTimeout",
        "ServerSelectionTimeoutError",
        # httpx
        "ConnectError",
        "ConnectTimeout",
        "ReadTimeout",
        "RemoteProtocolError",
    }
)


_SETTING_PROBLEMS = ("authentication failed", "does not exist", "no pg_hba.conf entry")


def is_outage(exc: BaseException) -> bool:
    """Whether `exc` is the kind of failure that passes if it is given time."""
    if getattr(exc, "transient", False):  # a tool error that marks itself as an outage
        return True
    # A refused login or an unknown database is a setting to fix, not something to wait out.
    text = str(exc).lower()
    if str(getattr(exc, "sqlstate", None) or "")[:2] in ("28", "3D") or any(
        sign in text for sign in _SETTING_PROBLEMS
    ):
        return False
    if isinstance(exc, ConnectionError | TimeoutError):
        return True
    return any(cls.__name__ in _OUTAGE_CLASSES for cls in type(exc).__mro__)
