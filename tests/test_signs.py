"""Tests for reading what a sign is about and where it stands."""

import csv
from collections import Counter

import pytest
from test_streets import streets  # noqa: F401  the same small neighbourhood

from parking.signs import kind_of, read_signs, words


@pytest.mark.parametrize(
    "text, kind",
    [
        ("NO PARKING (SANITATION BROOM SYMBOL) MONDAY THURSDAY 7AM-8:30AM <->", "cleaning"),
        ("NO PARKING MONDAY-FRIDAY 8AM-6PM", "parking"),
        ("PARKING PERMITTED TUESDAY 8AM-6PM ONLY", "permitted"),
        ("2 HOUR PARKING 8AM-4PM MONDAY-FRIDAY", "limit"),
        ("NO STANDING ANYTIME --> (SUPERSEDES SP-1044BA)", "standing"),
        ("NO STOPPING ANYTIME", "stopping"),
        ("BUS STOP SIGN (BUS & HANDICAP SYMBOLS) NO STANDING W/ SINGLE ARROW", "bus"),
        ("TRUCK (SYMBOL) TRUCK LOADING ONLY MONDAY-FRIDAY 8AM-6PM", "truck"),
        ("3 HMP COMMERCIAL VEHICLES ONLY 7AM-7PM EXCEPT SUNDAY", "commercial"),
        ("2 HMP 9AM-7PM EXCEPT SUNDAY", "meter"),
        ("STAR (SYMBOL) AVO DEPT OF EDUCATION SCHOOL DAYS 7AM-4PM", "reserved"),
        ("LOCAL MTA BUS ROUTE PANEL (TEXT TO BE MODIFIED AS REQUESTED)", ""),
        ("PAY-BY-CELL LOCATOR NUMBER", ""),
        ("BACK IN ANGLE PARKING ONLY", ""),
    ],
)
def test_kind_of_sign(text, kind):
    assert kind_of(text) == kind


def test_only_the_words_a_driver_sees():
    text = "NO PARKING (SANITATION BROOM SYMBOL) TUESDAY 8AM-9AM <-> (SUPERSEDES R7-45R)"
    assert words(text) == "NO PARKING TUESDAY 8AM-9AM"
    assert words("NO PARKING W/ (MOON & STARS SYMBOLS) 3AM-6AM -->") == "NO PARKING 3AM-6AM"
    text = "NO STANDING (SINGLE ARROW) HANDICAP BUS STOP W/4 ROUTES +(15X12) REVISED 2/14/94"
    assert words(text) == "NO STANDING HANDICAP BUS STOP"
    assert words("BUS STOP SIGN (BUS & HANDICAP SYMBOLS) NO STANDING") == "BUS STOP NO STANDING"
    assert words("TAXI (SYMBOL) TAXI STAND <->") == "TAXI STAND"
    assert words("TRUCK (SYMBOL) TRUCK LOADING ONLY 7AM-7PM -->") == "TRUCK LOADING ONLY 7AM-7PM"


def place(tmp_path, streets, *more, **changes):  # noqa: F811
    """Reads one sign with these changes, and one more for each dictionary in ``more``."""
    row = {
        "borough": "Manhattan", "on_street": "1 STREET", "from_street": "A AVENUE",
        "to_street": "CONCOURSE AVENUE", "side_of_street": "S",
        "sign_description": "NO STANDING ANYTIME <->", "distance_from_intersection": "620",
        "arrow_direction": "", "sign_x_coord": "", "sign_y_coord": "",
    }  # fmt: skip
    row.update(changes)
    path = tmp_path / "signs.csv"
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, row)
        writer.writeheader()
        writer.writerows([row, *(row | other for other in more)])
    lost = Counter()
    return list(read_signs(path, streets, lost)), lost


def test_position_on_the_wrong_side_of_the_street(tmp_path, streets):  # noqa: F811
    """The city's positions are often on the wrong side. The letter decides."""
    [sign], _ = place(tmp_path, streets, sign_x_coord="620", sign_y_coord="9")
    assert (sign.block.id, sign.side, sign.along, sign.arrow) == ("1st-bc", "right", 120, 2)


def test_sign_without_a_position_is_found_by_walking_from_the_corner(tmp_path, streets):  # noqa: F811
    [sign], _ = place(tmp_path, streets)
    assert (sign.block.id, sign.along) == ("1st-bc", 120)
    other_way = {"from_street": "CONCOURSE AVENUE", "to_street": "A AVENUE"}
    [sign], _ = place(tmp_path, streets, **other_way)
    assert (sign.block.id, sign.along) == ("1st-ab", 380)


def test_many_signs_with_one_position(tmp_path, streets):  # noqa: F811
    """If their distances differ, the position is wrong and we walk."""
    corner = {"sign_x_coord": "0", "sign_y_coord": "0"}
    other = {"distance_from_intersection": "40"}
    signs, _ = place(tmp_path, streets, other, **corner)
    assert [(sign.block.id, sign.along) for sign in signs] == [("1st-bc", 120), ("1st-ab", 40)]
    [sign], _ = place(tmp_path, streets, **corner)
    assert (sign.block.id, sign.along) == ("1st-ab", 0)


def test_arrow_points_along_the_block(tmp_path, streets):  # noqa: F811
    text = "NO STANDING ANYTIME -->"
    for direction, arrow in ("East", 1), ("West", -1), ("", 0):
        [sign], _ = place(tmp_path, streets, sign_description=text, arrow_direction=direction)
        assert sign.arrow == arrow


def test_written_distance_that_is_longer_than_the_street(tmp_path, streets):  # noqa: F811
    [sign], _ = place(tmp_path, streets, distance_from_intersection="1030")
    assert (sign.block.id, sign.along) == ("1st-bc", 500)
    signs, lost = place(tmp_path, streets, distance_from_intersection="1400")
    assert (signs, lost) == ([], Counter(standing=1))


def test_signs_that_cannot_be_placed_are_counted(tmp_path, streets):  # noqa: F811
    signs, lost = place(tmp_path, streets, on_street="NO NAME STREET")
    assert (signs, lost) == ([], Counter(standing=1))
