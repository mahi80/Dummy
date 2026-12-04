from __future__ import annotations


class SotError(Exception):
    """A business or availability error raised by a system of truth."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.status = status
