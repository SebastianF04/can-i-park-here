"""Tests for read_times. All of these signs are real.

They go from easy to hard. Run them with: pytest tests/test_times.py
"""

import pytest

from parking.times import EVERY_DAY, Times, read_times

MON, TUE, WED, THU, FRI, SAT, SUN = EVERY_DAY


def at(hour, minute=0):
    return hour * 60 + minute


SIGNS = {
    # 1. All the time
    "NO PARKING ANYTIME": [Times()],
    # 2. One day, then more days
    "NO PARKING THURSDAY 8AM-9AM": [Times((THU,), at(8), at(9))],
    "NO PARKING MONDAY THURSDAY 11:30AM-1PM": [Times((MON, THU), at(11, 30), at(13))],
    "NO PARKING TUESDAY THURSDAY SATURDAY 8:30AM-9AM": [Times((TUE, THU, SAT), at(8, 30), at(9))],
    "NO PARKING TUESDAY FRIDAY 11AM-12:30PM": [Times((TUE, FRI), at(11), at(12, 30))],
    # 3. From one day to another
    "NO PARKING MONDAY-FRIDAY 8AM-6PM": [Times((MON, TUE, WED, THU, FRI), at(8), at(18))],
    "NO STANDING SUNDAY-THURSDAY 7PM-MIDNIGHT": [Times((MON, TUE, WED, THU, SUN), at(19), at(24))],
    # 4. Every day, or all days but one
    "NO PARKING 7AM-7PM ALL DAYS": [Times(EVERY_DAY, at(7), at(19))],
    "2 HMP 9AM-7PM EXCEPT SUNDAY": [Times((MON, TUE, WED, THU, FRI, SAT), at(9), at(19))],
    # 5. Noon and midnight. Midnight at the end is the end of the day: 24 hours.
    "NO STANDING NOON-6PM ALL DAYS": [Times(EVERY_DAY, at(12), at(18))],
    "NO PARKING TUESDAY FRIDAY MIDNIGHT-3AM": [Times((TUE, FRI), at(0), at(3))],
    "2 HMP 8AM-MIDNIGHT EXCEPT SUNDAY": [Times((MON, TUE, WED, THU, FRI, SAT), at(8), at(24))],
    # 6. Past midnight. The end is smaller than the start.
    "NO STANDING 10PM-5AM ALL DAYS": [Times(EVERY_DAY, at(22), at(5))],
    # 7. School days
    "NO STANDING SCHOOL DAYS 7AM-4PM": [Times(EVERY_DAY, at(7), at(16), school_days=True)],
    # 8. Two times on the same days
    "NO STANDING 7AM-10AM 4PM-7PM EXCEPT SUNDAY": [
        Times((MON, TUE, WED, THU, FRI, SAT), at(7), at(10)),
        Times((MON, TUE, WED, THU, FRI, SAT), at(16), at(19)),
    ],
    # 9. Different times on different days
    "2 HMP MONDAY-FRIDAY 4PM-7PM SATURDAY 9AM-7PM": [
        Times((MON, TUE, WED, THU, FRI), at(16), at(19)),
        Times((SAT,), at(9), at(19)),
    ],
    # 10. No days and no hours: the sign counts all the time
    "BUS STOP NO STANDING": [Times()],
    "NO STANDING FIRE ZONE": [Times()],
}

# 11. When we are not sure, we say so. Here a guess would be wrong.
NOT_SURE = [
    "FARMERS MARKET ONLY JUNE 1 - NOV 30 THURSDAY 6AM-6PM",  # only in some months
    "NO PARKING SATURDAY SUNDAY HOLIDAYS",  # we do not know the holidays
    "NO PARKING 9:30-11AM TUES & FRI",  # short names, and AM is missing after 9:30
    "AMBULANCE AMBULETTE ONLY MONDAY-FRIDAY 8 AM-8PM",  # a space in the middle of a time
    "2 HMP MONDAY-FRIDAY 6PM-10PM STAURDAY 9AM-10PM",  # a spelling mistake
    "TRUCK LOADING ONLY MONDAY-FRIDAY 7AM-6PM OTHER TIMES NO STANDING",  # always forbidden
    "TRUCK LOADING ONLY SATURDAY & SUNDAY 7AM-2PM 2PM-7AM ALL DAYS",  # which days, which hours?
]


@pytest.mark.parametrize("text", SIGNS)
def test_sign(text):
    assert read_times(text) == SIGNS[text]


@pytest.mark.parametrize("text", NOT_SURE)
def test_says_so_when_not_sure(text):
    """A wrong answer is worse than no answer."""
    assert read_times(text) is None
