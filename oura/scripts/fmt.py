"""Number formatting shared by the renderer and the insights layer.

Aggregation keeps raw units (seconds, bpm, °C); these helpers are the only
place that turns them into the strings a report prints. Unknown or missing
values always render as an em dash, never as ``None`` or a traceback.
"""
from __future__ import annotations

from typing import Optional


def _seconds(value: object) -> Optional[int]:
    try:
        total = int(round(float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return total if total >= 0 else None


def fmt_duration(seconds: object) -> str:
    """Seconds to a human-readable Chinese duration. Aggregation keeps seconds."""
    total = _seconds(seconds)
    if total is None:
        return "—"
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours and minutes:
        return "%d 小时 %d 分" % (hours, minutes)
    if hours:
        return "%d 小时" % hours
    return "%d 分" % minutes


def fmt_duration_short(seconds: object) -> str:
    """Compact ``7h34m`` form for dense tables and one-line verdicts."""
    total = _seconds(seconds)
    if total is None:
        return "—"
    hours, remainder = divmod(total, 3600)
    minutes = remainder // 60
    if hours and minutes:
        return "%dh%02dm" % (hours, minutes)
    if hours:
        return "%dh" % hours
    return "%dm" % minutes


def fmt_number(value: object, digits: int = 0) -> str:
    """Fixed-decimal number without a trailing ``.0`` when digits is zero."""
    if value is None:
        return "—"
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if digits <= 0:
        return "%d" % int(round(number))
    return ("%." + str(digits) + "f") % number


def fmt_signed(value: object, digits: int = 0) -> str:
    """Number with an explicit sign: ``+3``, ``-2.5``, ``0``."""
    if value is None:
        return "—"
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    text = fmt_number(abs(number), digits)
    if number > 0:
        return "+" + text
    if number < 0:
        return "-" + text
    return text


def fmt_percent(value: object, digits: int = 0) -> str:
    if value is None:
        return "—"
    return fmt_number(value, digits) + "%"
