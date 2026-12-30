"""Read the days and hours from the words on a parking sign."""

from __future__ import annotations

from dataclasses import dataclass

EVERY_DAY = (0, 1, 2, 3, 4, 5, 6)  # Monday is 0 and Sunday is 6, like in Python's datetime
DAY = 24 * 60


@dataclass(frozen=True)
class Times:
    """When a sign counts, for example Monday to Friday from 8 AM to 6 PM."""

    days: tuple[int, ...] = EVERY_DAY
    start: int = 0  # minutes after midnight, so 8 AM is 480
    end: int = DAY  # may be smaller than start: 10PM-5AM ends the next morning
    school_days: bool = False


def read_times(text: str) -> list[Times] | None:
    """The times on a sign, or None if we cannot read them.

    "NO PARKING MONDAY THURSDAY 8AM-9:30AM"  gives  [Times((0, 3), 480, 570)]

    None is always a safe answer. The page then shows the words of the sign and asks
    the driver to read the hours. A wrong answer is not safe: it can cost someone $115.
    """
    return None  # to do: see tests/test_times.py
