"""Tests for the build: from the city's files to the files of the page."""

import csv
import json
import sqlite3
from collections import defaultdict

import pytest

from parking import build
from parking.reasons import REASONS
from parking.signs import Sign
from parking.streets import Block, StreetMap, nice_name, plain_name, read_streets

FEET = 1 / 364000  # degrees of latitude


def street(id, code, name, start, end, left=("", ""), right=("", "")):
    line = ", ".join(f"{-73.95 + x * FEET * 1.32} {40.75 + y * FEET}" for x, y in (start, end))
    return {
        "physicalid": id, "b5sc": f"1{code}", "boroughcode": "1", "rw_type": "1",
        "l_low_hn": left[0], "l_high_hn": left[1], "r_low_hn": right[0], "r_high_hn": right[1],
        "streetwidth": "30", "full_street_name": name, "stname_label": name,
        "the_geom": f"MULTILINESTRING (({line}))",
    }  # fmt: skip


def ticket(code="21", time="1108A", house="55", street="W 96th St", cross="", **changes):
    return {
        "issue_date": "2026-10-07T00:00:00.000", "violation_code": code, "violation_time": time,
        "violation_county": "NY", "street_code1": "0", "house_number": house,
        "street_name": street, "intersecting_street": cross, **changes,
    }  # fmt: skip


def save(path, rows):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)


STREETS = [
    street("96-west", "00001", "W   96 ST", (0, 0), (500, 0), ("1", "99"), ("2", "98")),
    street("96-east", "00001", "W   96 ST", (500, 0), (1000, 0), ("101", "199"), ("100", "198")),
    street("a", "00010", "AVE A", (0, 0), (0, 500), ("1", "49"), ("2", "48")),
    street("merrick", "00011", "MERRICK BLVD", (500, 0), (500, 500), ("1", "49"), ("2", "48")),
    street("c", "00012", "AVE C", (1000, 0), (1000, 500), ("1", "49"), ("2", "48")),
]


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    (folder / "tickets").mkdir(parents=True)
    save(folder / "streets.csv", STREETS)
    sign = {
        "borough": "Manhattan", "on_street": "WEST   96 STREET", "from_street": "AVENUE A",
        "to_street": "MERRICK BOULEVARD", "side_of_street": "N",
        "sign_description": "NO PARKING ANYTIME <->", "distance_from_intersection": "100",
        "arrow_direction": "", "sign_x_coord": "", "sign_y_coord": "",
    }  # fmt: skip
    save(folder / "signs.csv", [sign])
    save(folder / "hydrants.csv", [{"latitude": "40.75", "longitude": "-73.95"}])
    school = {"facname": "PS 1", "latitude": "40.75", "longitude": "-73.95"}
    save(folder / "schools.csv", [school])
    codes = [
        {"code": str(code), "manhattan_96th_st_below": "065", "all_other_areas": "060"}
        for codes in REASONS.values()
        for code in codes
    ]
    save(folder / "codes.csv", codes)
    return folder


@pytest.fixture
def streets(data):
    return read_streets(data / "streets.csv")


def find(streets, house="", street="W 96th St", cross="", code="0", borough="1", signs=None):
    found = build.find_block(streets, signs or {}, borough, code, house, street, cross)
    return found and found.id


def test_ticket_with_a_house_number(streets):
    assert find(streets, "55") == "96-west"
    assert find(streets, "150", code="1") == "96-east"
    assert find(streets, "46-48") == "96-west"  # one building with two numbers


def test_ticket_with_the_wrong_street_number(streets):
    assert find(streets, "55", code="10") == "96-west"


def test_ticket_beside_a_corner(streets):
    assert find(streets, "N", cross="25ft W/of Merrick Blvd") == "96-west"
    assert find(streets, "N", cross="25ft E/of Merrick Blvd") == "96-east"
    assert find(streets, "N", cross="25ft E/of Merr") == "96-east"


def test_long_name_goes_on_in_the_next_column():
    name = "SPRINGFIELD BLVD"
    block = Block(
        "x", "4", name, frozenset([plain_name(name)]), "400001", (1, 99), None, [(0, 0), (9, 0)], 30
    )
    place = {"street": "SPRINGFIELD BOULEVAR", "cross": "D", "borough": "4"}
    assert find(StreetMap([block]), "55", **place) == "x"


def test_ticket_in_one_sentence_that_is_cut_in_two(streets):
    assert find(streets, street="N/S of WEST 96 STREE", cross="T 70' W/O MERRICK BO") == "96-west"


def test_ticket_from_a_bus_goes_to_the_block_with_the_bus_stop(streets):
    camera = {"street": "EB W 96th St @ Merri", "cross": "ck Blvd"}
    assert find(streets, **camera) == "96-west"  # no signs: the block before the corner
    west, east = (streets.at_house({"100001"}, [house]) for house in (55, 150))
    signs = defaultdict(list)
    signs[east].append(Sign("bus", "BUS STOP", east, "right", 40, 2))
    assert find(streets, **camera, signs=signs) == "96-east"
    signs[west].append(Sign("bus", "BUS STOP", west, "right", 480, 2))
    assert find(streets, **camera, signs=signs) == "96-west"
    assert find(streets, **camera, borough="4") == "96-west"  # the wrong borough
    assert find(streets, **camera, borough="") == "96-west"
    assert find(streets, "55", borough="") is None


def test_lost_space_between_the_columns(streets):
    assert find(streets, street="NB Merrick Blvd @ W", cross="96th St") == "merrick"


def test_place_that_nobody_can_find(streets):
    assert find(streets, street="Bayside Lot") is None
    assert find(streets, "55", street="No Such St") is None


def test_counts_tickets_by_reason_and_hour(data, streets):
    tickets = [
        ticket(),
        ticket(time="1159A"),
        ticket(time="1201P"),
        ticket(time="1230A"),
        ticket(code="71"),  # an expired sticker says nothing about the place
        ticket(time=""),
        ticket(violation_county=""),
        ticket(violation_county="MN"),
    ]
    save(data / "tickets" / "week.csv", tickets)
    counts = build.count_tickets(data, streets, {})["96-west"]
    wednesday, cleaning = 2 * 24, 0
    triples = sorted(zip(counts[::3], counts[1::3], counts[2::3]))
    assert triples == [
        (cleaning, wednesday + 0, 1),
        (cleaning, wednesday + 11, 3),
        (cleaning, wednesday + 12, 1),
    ]


def test_feet_from_the_corner_do_not_make_a_new_place(data, streets):
    corners = [ticket(house="N", cross=f"{feet}ft W/of Merrick Blvd") for feet in (5, 40, 110)]
    save(data / "tickets" / "week.csv", [*corners, ticket(house="N", cross="5ft E/of Ave A")])
    counts = build.count_tickets(data, streets, {})
    assert counts == {"96-west": [0, 59, 4]}
    places = sqlite3.connect(data / "tickets.db").execute("SELECT COUNT(*) FROM places")
    assert places.fetchone() == (2,)


def test_builds_the_files_of_the_page(data, tmp_path):
    save(data / "tickets" / "week.csv", [ticket()])
    site = tmp_path / "site"
    site.mkdir()
    (site / "notes.txt").write_text("not ours")
    build.build(data, site)

    city = json.loads((site / "data" / "city.json").read_text())
    tiles = [json.loads((site / "data/tiles" / f"{t}.json").read_text()) for t in city["tiles"]]
    blocks = [block for tile in tiles for block in tile["blocks"]]
    west = next(block for block in blocks if block["left"] == [1, 99])
    assert west["street"] == "W 96th St"
    assert west["ends"] == ["Ave A", "Merrick Blvd"]
    assert west["signs"] == [[0, "left", 100, 2]]
    assert west["tickets"] == [0, 59, 1]
    assert west["cheap"] is False
    north = next(block for block in blocks if block["street"] == "Merrick Blvd")
    assert north["cheap"] is True  # it goes on above 96th St
    assert city["signs"][0]["text"] == "NO PARKING ANYTIME"
    assert city["reasons"][0] == {"name": "Street cleaning", "fine": [65, 60]}
    assert sum(len(tile["hydrants"]) for tile in tiles) == 1
    assert (site / "index.html").exists()
    assert (site / "notes.txt").exists()  # a build only replaces its own files

    streets = json.loads((site / "data" / "streets.json").read_text())
    names = {street["name"]: street for street in streets["streets"]}
    assert names["W 96th St"]["plain"] == ["W96ST"]
    assert names["W 96th St"]["tiles"][0][0] in city["tiles"]


def test_one_street_number_with_two_names():
    two = [
        Block(id, "3", name, frozenset([plain_name(name)]), "310001", (1, 99), None, [(0, 0)], 30)
        for id, name in (("x", "FULTON ST"), ("y", "CADMAN PLZ W"))
    ]
    blocks = [
        {"code": b.code, "street": nice_name(b.street), "left": b.left, "right": None} for b in two
    ]
    index = build.street_index(StreetMap(two), {"tile": {"blocks": blocks}})
    assert [(s["name"], s["plain"], s["also"]) for s in index["streets"]] == [
        ("Cadman Plz W", ["CADMANPLZW"], ["FULTONST"]),
        ("Fulton St", ["FULTONST"], ["CADMANPLZW"]),
    ]


def test_every_ticket_code_has_one_reason():
    codes = [code for codes in REASONS.values() for code in codes]
    assert len(codes) == len(set(codes))
