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


DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]

# Words on real signs that this program does not understand: short names, months, spelling
# mistakes, and "OTHER TIMES NO STANDING". A sign with one of them is not read at all.
STRANGE = [
    "MON", "TUE", "TUES", "WED", "THU", "THURS", "FRI", "SAT", "SUN", "MON-FRI", "FRI-SUN",
    "SUN-THURS", "MODAY", "THURDAY", "THURSDA", "STAURDAY", "SUDNAY", "-FRIDAY", "DAY",
    "PRESIDENTMONDAY-FRIDAY", "LABORMONDAY-FRIDAY", "EDUCATIONMONDAY-FRIDAY",
    "EVENT", "TIMES", "HOLIDAYS", "INCLUDING", "EXEPT", "EXCPT", "THRU", "TO", "-",
    "JUNE-AUG", "JUNE-AUGUST", "JUNE–NOVEMBER", "JULY-AUGUST", "MAY-JULY", "MAY-SEPTEMBER",
    "MAY-OCTOBER", "APRIL-OCTOBER", "APRIL-DECEMBER", "APRIL–DECEMBER", "MARCH-NOVEMBER",
]  # fmt: skip


def minutes(clock):
    """Minutes after midnight: "9:30AM" gives 570."""
    if clock == "NOON":
        return 720
    if clock == "MIDNIGHT":
        return 0
    period = clock[-2:]  # the last 2 characters AM or PM
    time_part = clock[:-2]  # everything besides the last 2 characters
    if ":" in time_part:
        parts = time_part.split(":")
        hours = int(parts[0])
        mins = int(parts[1])
    else:
        hours = int(time_part)
        mins = 0
    if period == "AM" and hours == 12:
        hours = 0
    elif period == "PM" and hours != 12:
        hours += 12

    return hours * 60 + mins


def is_time(word):
    if word == "MIDNIGHT" or word == "NOON":
        return True
    if word[-2:] == "PM" or word[-2:] == "AM":
        return word[0].isdigit()  # some signs say "8 AM-8PM", so a word can be just "AM"
    return False


def hours_on(sign):
    """All hours on a sign: "7AM-10AM 4PM-7PM" gives [(420, 600), (960, 1140)]."""
    found = []
    for word in sign.split():
        parts = word.split("-")
        if len(parts) == 2 and is_time(parts[0]) and is_time(parts[1]):
            start = minutes(parts[0])
            end = minutes(parts[1])
            if end == 0:
                end = 1440
            found.append((start, end))
    return found


def days_on(sign):
    """The days when a sign counts: "EXCEPT SUNDAY" gives [0, 1, 2, 3, 4, 5]."""
    found = []
    for word in sign.split():
        if word in DAYS:
            found.append(DAYS.index(word))
        parts = word.split("-")
        if len(parts) == 2 and parts[0] in DAYS and parts[1] in DAYS:
            first = DAYS.index(parts[0])
            last = DAYS.index(parts[1])
            if last < first:  # SUNDAY-THURSDAY goes on in the next week
                last = last + 7
            for day in range(first, last + 1):
                found.append(day % 7)
    if "EXCEPT" in sign:
        others = []
        for day in range(7):
            if day not in found:
                others.append(day)
        return others
    if found == []:
        return [0, 1, 2, 3, 4, 5, 6]
    return found


def has_digit(word):
    for letter in word:
        if letter.isdigit():
            return True
    return False


def not_sure(sign):
    """Whether a sign has a strange word, or a number that is not part of the hours."""
    for word in sign.split()[1:]:  # the first word can be a limit, like the 2 in "2 HMP"
        if word in STRANGE:
            return True
        if has_digit(word) and hours_on(word) == []:
            return True
    # "SATURDAY 7AM-2PM 2PM-7AM ALL DAYS" has two rules that are hard to take apart
    if "ALL DAYS" in sign or "ANYTIME" in sign:
        return days_on(sign) != [0, 1, 2, 3, 4, 5, 6]
    return False


def read_times(sign: str) -> list[Times] | None:
    """The times on a sign, or None if we cannot read them.

    "NO PARKING MONDAY THURSDAY 8AM-9:30AM"  gives  [Times((0, 3), 480, 570)]

    None is always a safe answer. The page then shows the words of the sign and asks
    the driver to read the hours. A wrong answer is not safe: it can cost someone $115.
    """
    if not_sure(sign):
        return None
    # A sign can have two rules: "MONDAY-FRIDAY 6PM-MIDNIGHT SATURDAY 8AM-MIDNIGHT". Then cut
    # it at the day where the second rule starts, and read each part.
    words = sign.split()
    for i in range(1, len(words)):
        before = " ".join(words[:i])
        after = " ".join(words[i:])
        is_day = words[i].split("-")[0] in DAYS
        if is_day and hours_on(before) != [] and hours_on(after) != []:
            return read_times(before) + read_times(after)
    days = tuple(sorted(days_on(sign)))
    school = "SCHOOL DAYS" in sign
    result = []
    for start, end in hours_on(sign):
        result.append(Times(days, start, end, school))
    if result == []:
        result.append(Times(days, 0, 1440, school))
    return result
