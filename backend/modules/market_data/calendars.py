"""Venue calendars. Early closes are not modelled (documented limitation)."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import holidays

NY = ZoneInfo("America/New_York")
KNOWN = ("24x7", "24x5", "us_equity", "none")


@lru_cache(maxsize=64)
def _nyse(year: int) -> frozenset[object]:
    return frozenset(holidays.NYSE(years=year))


def is_open(calendar: str, moment: datetime) -> bool | None:
    """None when the venue's hours are not known."""
    if calendar == "24x7":
        return True
    local = moment.astimezone(NY)
    if calendar == "24x5":  # Sunday 17:00 to Friday 17:00 New York
        weekday, clock = local.weekday(), local.time()
        if weekday == 5:
            return False
        if weekday == 6:
            return clock >= time(17)
        return not (weekday == 4 and clock >= time(17))
    if calendar == "us_equity":
        if local.weekday() >= 5 or local.date() in _nyse(local.year):
            return False
        return time(9, 30) <= local.time() < time(16)
    return None


def next_open(calendar: str, moment: datetime) -> datetime | None:
    if is_open(calendar, moment) is not False:
        return None
    cursor = moment.replace(second=0, microsecond=0) + timedelta(minutes=1)
    cursor += timedelta(minutes=-cursor.minute % 30)
    for _ in range(48 * 14):
        if is_open(calendar, cursor):
            return cursor
        cursor += timedelta(minutes=30)
    return None


def bar_expected(calendar: str, start: datetime, seconds: int) -> bool:
    """Whether a venue would normally produce a bar starting at ``start``."""
    if calendar == "24x7":
        return True
    if seconds >= 86400:
        day = start.date()
        if day.weekday() >= 5:
            return False
        return calendar != "us_equity" or day not in _nyse(day.year)
    return bool(is_open(calendar, start))


def bars_per_year(calendar: str, seconds: int) -> float:
    if calendar == "24x7":
        return 365 * 86400 / seconds
    if calendar == "24x5":
        return 260 * 86400 / seconds
    return 252.0 if seconds >= 86400 else 252 * 6.5 * 3600 / seconds
