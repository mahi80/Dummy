"""Rupee formatting with Indian digit grouping (1,00,000)."""

from __future__ import annotations


def group(amount: float) -> str:
    whole = int(round(amount))
    head, tail = divmod(abs(whole), 1000)
    text = f"{tail:03d}" if head else str(tail)
    while head:
        head, part = divmod(head, 100)
        text = (f"{part:02d}," if head else f"{part},") + text
    return ("-" if whole < 0 else "") + text


def inr(amount: float | None) -> str:
    return "n/a" if amount is None else "₹" + group(amount)
