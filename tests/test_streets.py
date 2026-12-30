"""Tests for finding a block, on a small made-up neighbourhood.

        A Ave     B Ave     C Ave
    2 St  +---------+---------+
          |         |         |
    1 St  +---------+---------+

Blocks are 500 feet long. 1 St has odd numbers on the north side and even on the south.
"""

import csv
import math

import pytest

from parking.streets import (
    Block,
    StreetMap,
    distance_to_line,
    guess_first_numbers,
    house_number,
    house_numbers,
    nice_name,
    plain_name,
    read_streets,
)


def block(id, street, code, start, end, left=None, right=None, borough="1"):
    names = frozenset([plain_name(street)])
    return Block(id, borough, street, names, f"{borough}{code}", left, right, [start, end], 30)


@pytest.fixture
def streets():
    return StreetMap(
        [
            block("1st-ab", "1 ST", "00001", (0, 0), (500, 0), (1, 99), (2, 98)),
            block("1st-bc", "1 ST", "00001", (500, 0), (1000, 0), (101, 199), (100, 198)),
            block("2st-ab", "2 ST", "00002", (0, 500), (500, 500), (1, 99), (2, 98)),
            block("2st-bc", "2 ST", "00002", (500, 500), (1000, 500), (101, 199), (100, 198)),
            block("a", "A AVE", "00010", (0, 0), (0, 500), (1, 49), (2, 48)),
            block("b", "B AVE", "00011", (500, 0), (500, 500), (1, 49), (2, 48)),
            block("c", "CONCOURSE AVE", "00012", (1000, 0), (1000, 500), (1, 49), (2, 48)),
        ]
    )


@pytest.mark.parametrize(
    "one, other",
    [
        ("East 68th Street", "E  68 ST"),
        ("Third Avenue", "3 AVE"),
        ("MACDONOUGH STREET", "MAC DONOUGH ST"),
        ("Grand Concourse", "GRAND CONC"),
        ("Saint Nicholas Av", "ST NICHOLAS AVE"),
        ("BEACH   12 STREET", "BCH 12 ST"),
    ],
)
def test_one_spelling_for_every_street(one, other):
    assert plain_name(one) == plain_name(other)


def test_names_for_people():
    assert nice_name("E   68 ST") == "E 68th St"
    assert nice_name("W  112 ST") == "W 112th St"
    assert nice_name("AVE OF THE AMERICAS") == "6th Ave"
    assert nice_name("AVENUE OF THE FINEST") == "Avenue of the Finest"
    assert [nice_name(f"{n} AVE")[:4].strip() for n in (1, 2, 3, 11, 21)] == [
        "1st", "2nd", "3rd", "11th", "21st",
    ]  # fmt: skip


def test_house_numbers():
    assert house_number("120") == 120
    assert house_number("61-39") == 61039
    assert house_number("12A") == 12
    assert house_number("N") is None


def test_block_of_a_house(streets):
    assert streets.at_house({"100001"}, [55]).id == "1st-ab"
    assert streets.at_house({"100001"}, [150]).id == "1st-bc"
    assert streets.at_house({"100001"}, [900]) is None
    assert streets.at_house({"100001"}, [46048, 46]).id == "1st-ab"


def test_a_house_number_can_mean_more_than_one_number():
    assert house_numbers("120", "1") == [120]
    assert house_numbers("N", "1") == []
    assert house_numbers("6139", "1") == [6139]
    assert house_numbers("46-48", "1") == [46048, 46]
    assert house_numbers("355-7", "1") == [355007, 355]
    assert house_numbers("61-39", "1") == [61039]
    assert house_numbers("61-39", "4") == [61039, 6139]
    assert house_numbers("6139", "4") == [6139, 61039]


def test_queens_number_without_its_dash():
    queens = block("q", "71 AVE", "00001", (0, 0), (9, 0), (61001, 61099), None, borough="4")
    assert StreetMap([queens]).at_house({"400001"}, house_numbers("6139", "4")) is queens
    # 14-41 can also be read as 140-41, but then it is what the person wrote that counts.
    far = block("f", "31 RD", "00001", (0, 0), (9, 0), (139023, 141099), None, borough="4")
    near = block("n", "31 RD", "00001", (9, 0), (18, 0), (14001, 20099), None, borough="4")
    assert StreetMap([far, near]).at_house({"400001"}, house_numbers("14-41", "4")) is near


@pytest.mark.parametrize("direction, expected", [("E", "1st-bc"), ("W", "1st-ab"), ("N", None)])
def test_block_beside_a_corner(streets, direction, expected):
    found = streets.beside_corner({"100001"}, {"100011"}, direction)
    assert (found and found.id) == expected


def test_cross_street_that_was_cut_off(streets):
    assert streets.crossing({"100001"}, "Conc") == {"100012"}
    assert streets.crossing({"100001"}, "Broad") == set()


def test_walks_from_one_corner_to_another(streets):
    way = streets.between({"100001"}, {"100012"}, {"100010"})
    assert [(b.id, forward) for b, forward in way] == [("1st-bc", False), ("1st-ab", False)]
    assert streets.between({"100001"}, {"100012"}, set()) == []


def test_walks_the_shortest_way():
    """The long way has fewer blocks, so counting blocks would give the wrong answer."""
    one = block("one", "1 ST", "00001", (0, 0), (50, 0))
    two = block("two", "1 ST", "00001", (50, 0), (100, 0))
    around = block("around", "1 ST", "00001", (0, 0), (100, 0))
    around.points.insert(1, (50, 400))
    a = block("a", "A AVE", "00010", (0, 0), (0, 500))
    b = block("b", "B AVE", "00011", (100, 0), (100, 500))
    way = StreetMap([one, two, around, a, b]).between({"100001"}, {"100010"}, {"100011"})
    assert [block.id for block, _ in way] == ["one", "two"]


def test_sides_of_a_street(streets):
    first = streets.by_code["100001"][0]  # goes east, so north is on the left
    assert (first.side("N"), first.side("S")) == ("left", "right")
    assert first.heads("E") and not first.heads("W")


def test_divided_avenue_uses_the_half_with_houses_on_that_side():
    west = block("west", "PARK AVE", "00001", (0, 0), (0, 500), (2, 98), None)
    east = block("east", "PARK AVE", "00001", (60, 0), (60, 500), None, (1, 99))
    avenue = StreetMap([west, east])
    # The position is closer to the west half, but the sign is on the east side.
    assert avenue.nearest((20, 250), limit=100, side="E") is east
    assert avenue.nearest((20, 250), limit=100) is west


def test_service_road_goes_before_the_main_road():
    main = block("main", "EASTERN PKWY", "00001", (0, 0), (0, 500), (2, 98), (1, 99))
    service = block("service", "EASTERN PKWY", "00001", (60, 0), (60, 500), None, (1, 99))
    parkway = StreetMap([main, service])
    assert parkway.nearest((20, 250), limit=100, side="E") is service
    assert parkway.nearest((20, 250), limit=100, side="W") is main
    assert parkway.at_house({"100001"}, [51]) is service
    assert parkway.at_house({"100001"}, [50]) is main


def test_next_block_is_not_the_other_half_of_an_avenue():
    park = block("park", "PARK AVE", "00001", (0, 0), (0, 500), (2, 98), None)
    houses = block("next", "PARK AVE", "00001", (0, 500), (0, 900), (100, 198), (101, 199))
    # Along the park there are no house numbers on the east side.
    assert StreetMap([park, houses]).nearest((5, 480), limit=100, side="E") is park


def read(tmp_path, **changes):
    """Reads an ordinary street, and the same street with these changes."""
    row = {
        "physicalid": "1", "boroughcode": "1", "b5sc": "100001", "rw_type": "1",
        "full_street_name": "W  49 ST", "stname_label": "W 49 ST", "streetwidth": "30",
        "the_geom": "MULTILINESTRING ((-74 40.7, -74 40.701), (-74 40.701, -74 40.702))",
        "l_low_hn": "300", "l_high_hn": "398", "r_low_hn": "301", "r_high_hn": "399",
    }  # fmt: skip
    row.update(changes)
    path = tmp_path / "streets.csv"
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, row)
        writer.writeheader()
        writer.writerow(row | {"physicalid": "0", "rw_type": "1"})
        writer.writerow(row)
    blocks = {block.id: block for block in read_streets(path).blocks}
    return blocks.get("1")


def test_reads_all_parts_of_a_line(tmp_path):
    assert round(read(tmp_path).length) == 729  # 0.002 degrees


def test_house_numbers_that_start_at_0(tmp_path):
    """0 means that the city does not know the lowest number."""
    assert read(tmp_path, l_low_hn="0").left == (300, 398)
    assert read(tmp_path, r_low_hn="0").right == (301, 399)
    assert read(tmp_path, l_low_hn="0", r_low_hn="0").left == (300, 398)
    assert read(tmp_path, l_low_hn="0", r_low_hn="0").right == (301, 399)
    assert read(tmp_path, l_low_hn="0", l_high_hn="0").left is None


def test_first_numbers_start_after_the_block_before():
    before = block("before", "1 AVE", "00001", (0, 0), (0, 9), (401, 449), (400, 448))
    after = block("after", "1 AVE", "00001", (0, 9), (0, 18), (0, 499), (0, 90))
    guess_first_numbers([before, after])
    assert (after.left, after.right) == ((451, 499), (2, 90))


def test_a_bridge_with_houses_is_a_street(tmp_path):
    assert read(tmp_path, rw_type="3")
    assert read(tmp_path, rw_type="3", l_high_hn="", r_high_hn="0") is None
    assert read(tmp_path, l_high_hn="", r_high_hn="0")
    assert read(tmp_path, rw_type="9") is None


def test_distance_along_a_bent_block():
    bent = Block("x", "1", "X", frozenset("X"), "1", None, None, [(0, 0), (100, 0), (100, 50)], 30)
    assert bent.length == 150
    assert bent.along((95, 25)) == 125
    assert distance_to_line((3, 4), (0, 0), (0, 0)) == (5, 0)
    assert math.isclose(bent.distance((50, 10)), 10)
