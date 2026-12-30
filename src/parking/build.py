"""Turn the downloaded files into the small files that the web page reads.

The city is cut into tiles of about 1,400 by 1,400 feet. There is one file for each
tile, so the page only loads what is close to you.
"""

from __future__ import annotations

import csv
import json
import math
import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

from . import download
from .reasons import REASONS
from .signs import Sign, read_signs
from .streets import (
    OTHER_NAMES,
    SHORT_FORMS,
    TO_DEGREES,
    Block,
    StreetMap,
    house_numbers,
    nice_name,
    plain_name,
    read_streets,
)
from .times import read_times

TILE = (0.005, 0.004)  # degrees of longitude and latitude
PAGE = Path(__file__).parents[2] / "page"

# The same borough is written in many ways on tickets.
COUNTIES = {
    "1": ("NY", "MN", "MAN", "NEW Y", "NEWY"),
    "2": ("BX", "BRONX"),
    "3": ("K", "BK", "KINGS", "KING"),
    "4": ("Q", "QN", "QNS", "QUEEN"),
    "5": ("R", "ST", "RICH"),
}

NAME_LENGTH = 20  # longer street names are cut off, or go on in the next column
BUS_CAMERA = re.compile(r"([NSEW])B (.+?) @ ?(.+)")
SIDE_OF = re.compile(r"([NSEW])/S of (.+?) ?\d+' ?([NSEW])/O (.+)", re.IGNORECASE)
CORNER = re.compile(r"(?:\d+ ?)?ft ([NSEW])/of (.+)", re.IGNORECASE)
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}
RIGHT_HAND = {"N": "E", "E": "S", "S": "W", "W": "N"}  # the side where a bus stops

Signs = dict[Block, list[Sign]]

READ_TICKETS = """
CREATE TABLE raw (
    issue_date, code, time, county, street_code, house, street, cross_street
);
CREATE TABLE boroughs (county TEXT PRIMARY KEY, borough TEXT);
CREATE TABLE reasons (code INTEGER PRIMARY KEY, reason INTEGER);
"""

# Throws away tickets about the vehicle, and tickets without a real time.
# "10ft W/of 6th Ave" and "25ft W/of 6th Ave" are on the same block, so the number of feet
# goes too. That leaves far fewer different places to look up.
CLEAN_TICKETS = """
CREATE TABLE tickets AS
SELECT
    coalesce(borough, '') AS borough, street_code, house, street, reason,
    CASE
        WHEN cross_street GLOB '[0-9]*ft [NSEW]/of *'
        THEN substr(cross_street, instr(cross_street, 'ft '))
        ELSE cross_street
    END AS cross_street,
    (strftime('%w', issue_date) + 6) % 7 AS weekday,  -- Monday is 0
    substr(time, 1, 2) % 12 + (upper(substr(time, 5, 1)) = 'P') * 12 AS hour
FROM raw
JOIN reasons ON reasons.code = CAST(raw.code AS INTEGER)
LEFT JOIN boroughs ON boroughs.county = upper(raw.county)
WHERE time GLOB '[01][0-9][0-5][0-9][AaPp]';

CREATE TABLE places AS
SELECT DISTINCT borough, street_code, house, street, cross_street, NULL AS block FROM tickets;
"""

COUNT_TICKETS = """
SELECT block, reason, weekday * 24 + hour AS hour_of_week, COUNT(*)
FROM tickets
JOIN places USING (borough, street_code, house, street, cross_street)
WHERE block IS NOT NULL
GROUP BY block, reason, hour_of_week
"""


def build(data: Path, site: Path) -> None:
    streets = read_streets(data / "streets.csv")
    print(f"{len(streets.blocks):,} blocks", flush=True)
    lost: Counter = Counter()
    signs: Signs = defaultdict(list)
    for sign in read_signs(data / "signs.csv", streets, lost):
        signs[sign.block].append(sign)
    placed = sum(map(len, signs.values()))
    print(f"{placed:,} signs placed, {lost.total():,} could not be placed", flush=True)
    tickets = count_tickets(data, streets, signs)

    shutil.copytree(PAGE, site, dirs_exist_ok=True)
    shutil.rmtree(site / "data" / "tiles", ignore_errors=True)
    (site / "data" / "tiles").mkdir(parents=True)

    texts: dict[tuple[str, str], int] = {}
    tiles: dict[str, dict[str, list]] = defaultdict(
        lambda: {"blocks": [], "hydrants": [], "schools": []}
    )
    below_96th = is_below_96th(streets)
    on_map = 0
    for block in streets.blocks:
        line = [
            [round(lon, 6), round(lat, 6)]
            for lon, lat in zip(*TO_DEGREES.transform(*zip(*block.points)))
        ]
        middle = line[len(line) // 2] if len(line) > 2 else [sum(c) / 2 for c in zip(*line)]
        tile = tile_of(*middle)
        on_map += sum(tickets.get(block.id, [])[2::3])
        tiles[tile]["blocks"].append(
            {
                "street": nice_name(block.street),
                "code": block.code,
                "ends": [nice_name(name) for name in streets.ends(block)],
                "line": line,
                "width": round(block.width),
                "left": block.left,
                "right": block.right,
                "cheap": not below_96th(block),
                "signs": [
                    [
                        texts.setdefault((sign.kind, sign.text), len(texts)),
                        sign.side,
                        round(sign.along),
                        sign.arrow,
                    ]
                    for sign in sorted(signs[block], key=lambda sign: sign.along)
                ],
                "tickets": tickets.get(block.id, []),
            }
        )
    for lon, lat, _ in places(data / "hydrants.csv"):
        tiles[tile_of(lon, lat)]["hydrants"].append([round(lon, 6), round(lat, 6)])
    for lon, lat, row in places(data / "schools.csv"):
        name = row["facname"].title().removesuffix(", The")
        tiles[tile_of(lon, lat)]["schools"].append([round(lon, 6), round(lat, 6), name])

    for name, tile in tiles.items():
        write(site / "data" / "tiles" / f"{name}.json", tile)
    write(site / "data" / "city.json", city(data, texts, sorted(tiles)))
    write(site / "data" / "streets.json", street_index(streets, tiles))
    print(f"{on_map:,} tickets on the map, {len(tiles):,} tiles", flush=True)


def count_tickets(data: Path, streets: StreetMap, signs: Signs) -> dict[str, list[int]]:
    """For each block: reason, hour of the week, number of tickets, reason, hour, ..."""
    path = data / "tickets.db"
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript(READ_TICKETS)
    db.executemany(
        "INSERT INTO boroughs VALUES (?, ?)",
        [(county, borough) for borough, counties in COUNTIES.items() for county in counties],
    )
    db.executemany(
        "INSERT INTO reasons VALUES (?, ?)",
        [(code, number) for number, codes in enumerate(REASONS.values()) for code in codes],
    )
    for file in sorted((data / "tickets").glob("*.csv")):
        db.executemany("INSERT INTO raw VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows(file))
    total = db.execute("SELECT COUNT(*) FROM raw").fetchone()[0]
    print(f"{total:,} tickets", flush=True)

    db.executescript(CLEAN_TICKETS)
    found = []
    for number, *place in db.execute("SELECT rowid, * FROM places"):
        block = find_block(streets, signs, *place[:5])
        if block:
            found.append((block.id, number))
    db.executemany("UPDATE places SET block = ? WHERE rowid = ?", found)
    db.commit()

    counts: dict[str, list[int]] = defaultdict(list)
    for block_id, *numbers in db.execute(COUNT_TICKETS):
        counts[block_id] += numbers
    db.close()
    return counts


def find_block(
    streets: StreetMap,
    signs: Signs,
    borough: str,
    street_code: str,
    house: str,
    street: str,
    cross_street: str,
) -> Block | None:
    """The block of a ticket. There are four ways to write a place:

    - 120 | E 99th St
    - N | E 99th St | 120ft W/of Park Ave
    - S/S of WEST 129 STRE | ET 70' W/O ST NICHOL
    - EB Archer Ave @ Merr | ick Blvd   (a camera on a bus that goes east)
    """
    text = street.ljust(NAME_LENGTH) + cross_street
    if bus := BUS_CAMERA.match(text):
        direction, street, cross = bus.groups()
        found = {}
        for number in COUNTIES:
            codes = streets.codes(number, street)
            crossing = cross_codes(streets, codes, cross)
            if block := bus_stop_block(streets, signs, codes, crossing, direction):
                found[number] = block
        # These tickets often have no borough or the wrong one. That is fine if only one
        # borough has this corner.
        only = next(iter(found.values())) if len(found) == 1 else None
        return found.get(borough, only)

    if side_of := SIDE_OF.match(text):
        house, street, direction, cross = side_of.groups()
    elif corner := CORNER.match(cross_street):
        direction, cross = corner.groups()
    else:
        direction = cross = ""

    # A ticket has the name of the street and the city's number for it. If they do not agree
    # the name is right, so the number is only for names that we do not know.
    numbers = house_numbers(house, borough)
    code = f"{borough}{int(street_code):05d}" if street_code.isdigit() else ""
    # A long name goes on in the next column: "SPRINGFIELD BOULEVAR" + "D".
    named = streets.codes(borough, street) or streets.codes(borough, text)
    for codes in named, {code}:
        if numbers:
            block = streets.at_house(codes, numbers)
        elif direction:
            crossing = cross_codes(streets, codes, cross)
            block = streets.beside_corner(codes, crossing, direction.upper(), side=house.strip())
        else:
            return None
        if block:
            return block
    return None


def cross_codes(streets: StreetMap, codes: set[str], name: str) -> set[str]:
    # A space can get lost between the two columns: "W" + "157th St", "E 123rd" + "St".
    name = re.sub(r"(?<=[A-Z])(?=\d)|(?<=\d(?:st|nd|rd|th))(?=[A-Z])", " ", name)
    borough = min(codes, default=" ")[0]
    return streets.codes(borough, name) or streets.crossing(codes, name)


def bus_stop_block(
    streets: StreetMap, signs: Signs, codes: set[str], crossing: set[str], direction: str
) -> Block | None:
    """The block of a bus stop at a corner.

    The stop can be before or after the corner. The bus stop signs tell us which: we take
    the block with the closest sign on the right side of the street.
    """
    best, best_feet = None, math.inf
    for way in OPPOSITE[direction], direction:
        block = streets.beside_corner(codes, crossing, way, side=RIGHT_HAND[direction])
        if not block:
            continue
        feet = [
            sign.along if block.heads(way) else block.length - sign.along
            for sign in signs.get(block, ())
            if sign.kind == "bus" and sign.side == block.side(RIGHT_HAND[direction])
        ]
        if best is None or min(feet, default=math.inf) < best_feet:
            best, best_feet = block, min(feet, default=math.inf)
    return best


def is_below_96th(streets: StreetMap):
    """A test for whether a block is in Manhattan below 96th Street, where fines are higher."""
    # Manhattan is turned 29 degrees, so "below" is measured along the avenues.
    ends = [
        x * 0.485 + y * 0.875
        for name in ("E 96 ST", "W 96 ST")
        for code in streets.codes("1", name)
        for block in streets.by_code[code]
        for x, y in block.points
    ]
    line = max(ends)
    return lambda block: (
        block.borough == "1" and all(x * 0.485 + y * 0.875 <= line for x, y in block.points)
    )


def city(data: Path, texts: dict[tuple[str, str], int], tiles: list[str]) -> dict:
    """What the page needs for every address: the words on signs, and the fines."""
    fines = {}
    for row in rows_with_names(data / "codes.csv"):
        fines[int(row["code"])] = [
            int(row["manhattan_96th_st_below"] or 0),
            int(row["all_other_areas"] or 0),
        ]
    return {
        "from": str(download.FIRST_DAY),
        "to": str(download.LAST_DAY),
        "tiles": tiles,
        "reasons": [
            {"name": name, "fine": max(fines.get(code, [0, 0]) for code in codes)}
            for name, codes in REASONS.items()
        ],
        "signs": [
            {"kind": kind, "text": text, "times": times_for_page(text)} for kind, text in texts
        ],
    }


def times_for_page(text: str) -> list[dict] | None:
    times = read_times(text)
    if times is None:
        return None
    return [
        {"days": t.days, "start": t.start, "end": t.end, "school": t.school_days} for t in times
    ]


def street_index(streets: StreetMap, tiles: dict[str, dict[str, list]]) -> dict:
    """All street names, and in which tiles their house numbers are.

    Parts of one street can have different names: 7th Ave is Adam Clayton Powell Jr Blvd in
    Harlem. Each part has its own entry, and "also" has the names of the other parts, because
    people still say 7th Ave there.
    """
    ranges: dict[tuple[str, str], dict[str, list[int]]] = defaultdict(dict)
    for tile_name, tile in tiles.items():
        for block in tile["blocks"]:
            for side in block["left"], block["right"]:
                if side:
                    found = ranges[block["code"], block["street"]]
                    low, high = found.get(tile_name, side)
                    found[tile_name] = [min(low, side[0]), max(high, side[1])]
    names: dict[tuple[str, str], set[str]] = defaultdict(set)
    for block in streets.blocks:
        names[block.code, nice_name(block.street)] |= block.names
    for borough, other, official in OTHER_NAMES:
        for (code, _), plain in names.items():
            if code[0] == borough and plain_name(official) in plain:
                plain.add(plain_name(other))
    whole: dict[str, set[str]] = defaultdict(set)
    for (code, _), plain in names.items():
        whole[code] |= plain
    return {
        "shortForms": SHORT_FORMS,
        "streets": [
            {
                "name": name,
                "borough": int(code[0]),
                "code": code,
                "plain": sorted(names[code, name]),
                "also": sorted(whole[code] - names[code, name]),
                "tiles": [[tile, *numbers] for tile, numbers in ranges[code, name].items()],
            }
            for code, name in sorted(ranges)
        ],
    }


def tile_of(lon: float, lat: float) -> str:
    return f"{int(lon // TILE[0])}_{int(lat // TILE[1])}"


def places(path: Path) -> Iterator[tuple[float, float, dict[str, str]]]:
    for row in rows_with_names(path):
        if row["longitude"] and row["latitude"]:
            yield float(row["longitude"]), float(row["latitude"]), row


def rows(path: Path) -> Iterator[list[str]]:
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        next(reader)  # the names of the columns
        yield from reader


def rows_with_names(path: Path) -> Iterator[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        yield from csv.DictReader(file)


def write(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content, separators=(",", ":")), encoding="utf-8")
