"""Work out what each parking sign says and where it stands."""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .streets import Block, StreetMap

BOROUGHS = {"Manhattan": "1", "Bronx": "2", "Brooklyn": "3", "Queens": "4", "Staten Island": "5"}
COMPASS = {"North": "N", "South": "S", "East": "E", "West": "W"}
NEAR_STREET = 100  # feet
SAME_PLACE = 25  # feet
TOO_FAR = 50  # feet past the end of the way

# The first rule that matches decides, so the order matters.
KINDS = [
    # Signs that do not say whether you can park: maps, bus timetables and so on.
    ("", r"(?<!GENERIC )PANEL|LOCATOR|INFORMATION|SCOOTER|DAY - DAY|NOT (AVAILABLE|IN EFFECT)"),
    ("cleaning", r"BROOM"),
    ("bus", r"BUS STOP|HANDICAP BUS|BUS LAYOVER"),
    ("stopping", r"NO STOPPING"),
    ("truck", r"TRUCK LOADING|LOADING ONLY"),
    ("standing", r"NO STANDING"),
    ("parking", r"NO PARKING|NIGHT REGULATION"),
    ("commercial", r"COMMERCIAL VEHICLES ONLY"),
    ("permitted", r"PARKING PERMITTED"),
    ("reserved", r"AVO\b|AUTHORIZED|ONLY\b(?<!PARKING ONLY)|TAXI|HOTEL|PERMIT"),
    ("meter", r"\bHMP\b|\bHOUR METERED PARKING"),
    ("limit", r"\bHOUR PARKING"),
]
NOT_ON_THE_SIGN = re.compile(
    r"\((SUPERSEDE|REVISED|REPLACE|SEE |USE |TO BE).*|\bSUPERSEDE.*"  # notes for the sign shop
    r"|<-*>|-+>|<-+|\(?W?/? ?(SINGLE|DOUBLE) ARROW\)?"
    r"|\bW/ ?\d ROUTES.*|(?<=BUS STOP) SIGN\b"
    r"|^(BUS|CROSS|TAXI|ELECTRIC VEHICLE)(?= *\(SYMBOL\))"  # the name of a picture
    r"|\([^)]*SYMBOLS?\)|\(GENERIC PANEL\)|MOON & STARS|\bSTAR\b|TRUCK(?= *\(SYMBOL\))"
)


@dataclass
class Sign:
    kind: str
    text: str
    block: Block
    side: str  # left or right
    along: float  # feet from the start of the block
    arrow: int  # 1 points to the end of the block, -1 to the start, 2 both ways, 0 not known


def kind_of(description: str) -> str:
    """What sort of rule a sign gives, or "" if it is not about parking."""
    for kind, pattern in KINDS:
        if re.search(pattern, description):
            return kind
    return ""


def words(description: str) -> str:
    """The words a driver sees, without the city's own notes."""
    return " ".join(word for word in NOT_ON_THE_SIGN.sub(" ", description).split() if word != "W/")


def read_signs(path: Path, streets: StreetMap, lost: Counter) -> Iterator[Sign]:
    """All signs about parking. ``lost`` counts the ones that we could not place."""
    with path.open(encoding="utf-8", newline="") as file:
        rows = [row for row in csv.DictReader(file) if kind_of(row["sign_description"])]
    piles = find_piles(rows)
    for row in rows:
        kind = kind_of(row["sign_description"])
        place = find_place(row, streets, trust_position=pile_of(row) not in piles)
        if not place:
            lost[kind] += 1
            continue
        block, along = place
        side = block.side(row["side_of_street"])
        arrow = _arrow(row, block)
        yield Sign(kind, words(row["sign_description"]), block, side, along, arrow)


def pile_of(row: dict[str, str]) -> tuple[str, ...]:
    columns = ("sign_x_coord", "sign_y_coord", "on_street", "from_street", "side_of_street")
    return tuple(row[column] for column in columns)


def find_piles(rows: list[dict[str, str]]) -> set[tuple[str, ...]]:
    """Positions that cannot be right.

    Sometimes the city gives many signs one position, but writes a different distance from
    the corner for each. One point on Jamaica Ave has 42 signs that are almost 2,000 feet apart.
    """
    first: dict[tuple[str, ...], float] = {}
    piles = set()
    for row in rows:
        feet = float(row["distance_from_intersection"] or 0)
        if abs(first.setdefault(pile_of(row), feet) - feet) > SAME_PLACE:
            piles.add(pile_of(row))
    return piles


def find_place(
    row: dict[str, str], streets: StreetMap, *, trust_position: bool = True
) -> tuple[Block, float] | None:
    """The block of a sign, and how many feet from the start of the block it stands."""
    borough, side = BOROUGHS.get(row["borough"], ""), row["side_of_street"]
    if side not in ("N", "S", "E", "W"):
        return None
    codes = streets.codes(borough, row["on_street"])
    if not trust_position:
        return walk_to(row, streets, codes, side)
    if row["sign_x_coord"]:
        # The position tells us the block but not the side: most positions are close to
        # the middle of the street, and 1 in 3 is on the wrong side of it.
        point = float(row["sign_x_coord"]), float(row["sign_y_coord"])
        block = streets.nearest(point, limit=NEAR_STREET, codes=codes, side=side)
        if block:
            return block, block.along(point)
    return walk_to(row, streets, codes, side)


def walk_to(
    row: dict[str, str], streets: StreetMap, codes: set[str], side: str
) -> tuple[Block, float] | None:
    """Find a sign without a position: walk the given distance from the corner."""
    borough = BOROUGHS[row["borough"]]
    way = streets.between(
        codes, streets.codes(borough, row["from_street"]), streets.codes(borough, row["to_street"])
    )
    left_to_walk = float(row["distance_from_intersection"] or 0)
    for block, forward in way:
        room = TOO_FAR if block is way[-1][0] else 0
        if left_to_walk <= block.length + room:
            walked = min(left_to_walk, block.length)
            return block, walked if forward else block.length - walked
        left_to_walk -= block.length
    return None


def _arrow(row: dict[str, str], block: Block) -> int:
    if re.search(r"<-+>|DOUBLE ARROW", row["sign_description"]):
        return 2
    direction = COMPASS.get(row["arrow_direction"])
    if not direction:
        return 0
    return 1 if block.heads(direction) else -1
