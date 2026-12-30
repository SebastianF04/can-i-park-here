"""The city's streets, split into blocks, and ways to find a block.

Tickets and signs describe a place in words, like "120 E 99th St" or "25ft E/of
5th Ave". This module turns those words into a block on the map.

All positions are in feet (x to the east, y to the north), because the parking
rules are in feet too.
"""

from __future__ import annotations

import csv
import heapq
import itertools
import math
import re
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from pyproj import Transformer

Point = tuple[float, float]

# Between latitude/longitude and the city's own map grid, which is in feet.
TO_FEET = Transformer.from_crs("EPSG:4326", "EPSG:2263", always_xy=True)
TO_DEGREES = Transformer.from_crs("EPSG:2263", "EPSG:4326", always_xy=True)

ORDINARY_STREET = "1"
HIGHWAY_OR_BRIDGE = ("2", "3")
MAX_NUMBER_GAP = 30  # how far a house number may be outside the numbers of a block
LONGEST_WALK = 4000  # feet
CELL = 500  # feet, for finding what is close by
QUEENS = "4"

SHORT_FORMS = {
    "AVENUE": "AVE", "AV": "AVE", "BEACH": "BCH", "BOULEVARD": "BLVD", "CIRCLE": "CIR",
    "CONCOURSE": "CONC", "COURT": "CT", "DRIVE": "DR", "EAST": "E", "EXPRESSWAY": "EXPY",
    "EXPWY": "EXPY", "HEIGHTS": "HTS", "HIGHWAY": "HWY", "LANE": "LN", "MT": "MOUNT",
    "NORTH": "N", "PARKWAY": "PKWY", "PKY": "PKWY", "PLACE": "PL", "PLAZA": "PLZ", "ROAD": "RD",
    "SAINT": "ST", "SOUTH": "S", "SOUTHWEST": "SW", "SQUARE": "SQ", "STREET": "ST",
    "TERRACE": "TER", "TURNPIKE": "TPKE", "VILLAGE": "VLG", "WEST": "W",
    "FIRST": "1", "SECOND": "2", "THIRD": "3", "FOURTH": "4", "FIFTH": "5", "SIXTH": "6",
    "SEVENTH": "7", "EIGHTH": "8", "NINTH": "9", "TENTH": "10", "ELEVENTH": "11",
    "TWELFTH": "12",
}  # fmt: skip
LONG_FORMS = {"BCH": "Beach", "CONC": "Concourse", "HTS": "Heights", "VLG": "Village"}
SMALL_WORDS = {"OF", "THE", "AND"}
WHAT_PEOPLE_SAY = {"AVE OF THE AMERICAS": "6th Ave", "AVENUE OF THE AMERICAS": "6th Ave"}

# Streets that people, signs and tickets call something else: borough, that name, official
# name. Tickets have room for 20 letters, and sometimes the rest of the name is lost.
OTHER_NAMES = [
    ("1", "6 AVE", "AVENUE OF THE AMERICAS"),
    ("1", "AVENUE OF THE AMERIC", "AVENUE OF THE AMERICAS"),
    ("1", "ADAM CLAYTON POWELL", "ADAM CLAYTON POWELL JR BLVD"),
    ("1", "ADAM C POWELL BLVD", "ADAM CLAYTON POWELL JR BLVD"),
    ("1", "ADAM C POWELL JR BLVD", "ADAM CLAYTON POWELL JR BLVD"),
    ("1", "ADAM CLAYTON POWELL BLVD", "ADAM CLAYTON POWELL JR BLVD"),
    ("1", "FRED DOUGLASS BLVD", "FREDERICK DOUGLASS BLVD"),
    ("1", "FREDERICK DOUGLASS B", "FREDERICK DOUGLASS BLVD"),
    ("1", "MALCOLM X BLVD", "LENOX AVE"),
    ("1", "W 110 ST", "CATHEDRAL PKWY"),
    ("1", "ROBERT F WAGNER PL", "R F WAGNER SR PL"),
    ("3", "FLATBUSH AVE EXTEN", "FLATBUSH AVE EXTENSION"),
    ("3", "KOSCIUSKO ST", "KOSCIUSZKO ST"),
    ("3", "SCHAEFFER ST", "SCHAEFER ST"),
    ("5", "FR CAPODANNO BLVD", "FATHER CAPODANNO BLVD"),
    *(("4", f"B {number} ST", f"BEACH {number} ST") for number in range(1, 220)),
]
DIRECTIONS = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}  # east, north
ORDINAL = re.compile(r"\b(\d+)(?:ST|ND|RD|TH)\b")


@cache
def plain_name(name: str) -> str:
    """One spelling for every street: "East 68th Street" and "E  68 ST" both give "E68ST".

    There are no spaces because the city writes both "MACDONOUGH" and "MAC DONOUGH".
    """
    name = re.sub(r"[^A-Z0-9 ]", "", name.upper().replace("-", " "))
    name = ORDINAL.sub(r"\1", name)
    return "".join(SHORT_FORMS.get(word, word) for word in name.split())


def nice_name(name: str) -> str:
    """The name of a street as we show it: "E  68 ST" gives "E 68th St"."""
    if name in WHAT_PEOPLE_SAY:
        return WHAT_PEOPLE_SAY[name]
    words = []
    for word in name.split():
        if word.isdigit():
            number = int(word)
            ending = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
            words.append(f"{number}{'th' if number % 100 in (11, 12, 13) else ending}")
        elif word in SMALL_WORDS and words:
            words.append(word.lower())
        else:
            words.append(LONG_FORMS.get(word, word.capitalize()))
    return " ".join(words)


def house_number(text: str) -> int | None:
    """ "120" gives 120. In Queens "135-18" gives 135018. None if there is no number."""
    match = re.match(r"(\d+)(?:-(\d+))?", text.strip())
    if not match:
        return None
    first, second = match.groups()
    return int(first) * 1000 + int(second) if second else int(first)


def house_numbers(text: str, borough: str) -> list[int]:
    """All numbers that this can mean, the most likely one first.

    In Queens people leave out the dash, or write one that the city does not have: "6139"
    can be 61-39, and "18-21" can be 1821. In other boroughs "46-48" or "355-7" is a building
    with two numbers, so the first one is right too.
    """
    match = re.match(r"(\d+)(?:-(\d+))?", text.strip())
    if not match:
        return []
    number = house_number(text)
    first, second = match.groups()
    if second and borough == QUEENS:
        return [number, int(first + second)]
    if second:
        two_numbers = int(second) > int(first) or len(second) < len(first)
        return [number, int(first)] if two_numbers else [number]
    if borough == QUEENS and number >= 1000:
        return [number, number // 100 * 1000 + number % 100]
    return [number]


@dataclass(eq=False)
class Block:
    """One street between two corners."""

    id: str
    borough: str  # 1 Manhattan, 2 Bronx, 3 Brooklyn, 4 Queens, 5 Staten Island
    street: str
    names: frozenset[str]
    code: str  # the city's number for the street
    left: tuple[int, int] | None  # lowest and highest house number on this side
    right: tuple[int, int] | None
    points: list[Point]
    width: float

    @property
    def numbers(self) -> list[tuple[int, int]]:
        return [side for side in (self.left, self.right) if side]

    @property
    def length(self) -> float:
        return sum(math.dist(a, b) for a, b in zip(self.points, self.points[1:]))

    @property
    def corners(self) -> set[Point]:
        return {corner(self.points[0]), corner(self.points[-1])}

    def number_gap(self, house: int) -> float:
        """0 if this house number belongs to the block, otherwise how far off it is."""
        gaps = [
            max(low - house, house - high, 0)
            for low, high in self.numbers
            if low % 2 == house % 2  # odd and even numbers are on opposite sides
        ]
        return min(gaps, default=math.inf)

    def distance(self, point: Point) -> float:
        return min(distance_to_line(point, a, b)[0] for a, b in zip(self.points, self.points[1:]))

    def along(self, point: Point) -> float:
        """How many feet from the start of the block the point is."""
        best, result, walked = math.inf, 0.0, 0.0
        for a, b in zip(self.points, self.points[1:]):
            distance, along = distance_to_line(point, a, b)
            if distance < best:
                best, result = distance, walked + along
            walked += math.dist(a, b)
        return result

    def heads(self, direction: str) -> bool:
        """Whether the block runs in this direction (N, S, E or W) from start to end."""
        (x1, y1), (x2, y2) = self.points[0], self.points[-1]
        east, north = DIRECTIONS[direction]
        return (x2 - x1) * east + (y2 - y1) * north > 0

    def side(self, direction: str) -> str:
        """Which side, "left" or "right", is the N, S, E or W side of the street."""
        (x1, y1), (x2, y2) = self.points[0], self.points[-1]
        east, north = DIRECTIONS[direction]
        return "left" if (y1 - y2) * east + (x2 - x1) * north > 0 else "right"


class StreetMap:
    def __init__(self, blocks: Iterable[Block]) -> None:
        self.blocks = list(blocks)
        self.by_code: dict[str, list[Block]] = defaultdict(list)
        self.codes_by_name: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.by_corner: dict[Point, list[Block]] = defaultdict(list)
        self.by_cell: dict[tuple[int, int], set[Block]] = defaultdict(set)
        for block in self.blocks:
            self.by_code[block.code].append(block)
            for name in block.names:
                self.codes_by_name[block.borough, name].add(block.code)
            for end in (block.points[0], block.points[-1]):
                self.by_corner[corner(end)].append(block)
            for x, y in block.points:
                self.by_cell[int(x // CELL), int(y // CELL)].add(block)
        for borough, other, official in OTHER_NAMES:
            codes = self.codes_by_name.get((borough, plain_name(official)))
            if codes:
                self.codes_by_name[borough, plain_name(other)] |= codes

    def codes(self, borough: str, name: str) -> set[str]:
        return self.codes_by_name.get((borough, plain_name(name)), set())

    def at_house(self, codes: Collection[str], numbers: list[int]) -> Block | None:
        """The block of a street with this house number, which can have several readings."""
        blocks = [block for code in codes for block in self.by_code.get(code, ())]
        blocks.sort(key=lambda block: len(block.numbers))  # service roads first, see on_side
        gap, best = math.inf, None
        for number in numbers:
            for block in blocks:
                if block.number_gap(number) < gap:
                    gap, best = block.number_gap(number), block
        return best if gap <= MAX_NUMBER_GAP else None

    def crossing(self, codes: Collection[str], name: str) -> set[str]:
        """The streets that meet a street and whose name starts with ``name``.

        Tickets have little room, so names are often cut off: "MERRICK BO" is Merrick
        Blvd. If the whole name does not fit, we try it without its last word.
        """
        others = {
            other
            for code in codes
            for block in self.by_code.get(code, ())
            for end in (block.points[0], block.points[-1])
            for other in self.by_corner[corner(end)]
            if other.code not in codes
        }
        for start in plain_name(name), plain_name(name.strip().rpartition(" ")[0]):
            found = {o.code for o in others if any(n.startswith(start) for n in o.names)}
            if start and found:
                return found
        return set()

    def beside_corner(
        self,
        codes: Collection[str],
        cross_codes: Collection[str],
        direction: str,
        *,
        side: str = "",
    ) -> Block | None:
        """The block of a street that leaves a corner in a direction: N, S, E or W.

        On a divided avenue ``side`` picks the half, as in ``nearest``.
        """
        east, north = DIRECTIONS[direction]

        def reach(block: Block) -> float:
            """How far the block goes in this direction from the corner."""
            (x1, y1), (x2, y2) = block.points[0], block.points[-1]
            way = (x2 - x1) * east + (y2 - y1) * north
            away = -math.inf
            if self._crosses(block.points[0], cross_codes):
                away = way
            if self._crosses(block.points[-1], cross_codes):
                away = max(away, -way)
            return away

        # A wide avenue can be two lines on the map with a short piece of the cross
        # street in between. That piece ends at the avenue on both sides, so skip it.
        blocks = [
            block
            for code in codes
            for block in self.by_code.get(code, ())
            if self._crosses(block.points[0], cross_codes)
            != self._crosses(block.points[-1], cross_codes)
        ]
        blocks = [block for block in blocks if reach(block) > 0]
        return max(on_side(blocks, side), key=reach, default=None)

    def _crosses(self, point: Point, codes: Collection[str]) -> bool:
        return any(block.code in codes for block in self.by_corner[corner(point)])

    def between(
        self, codes: Collection[str], from_codes: Collection[str], to_codes: Collection[str]
    ) -> list[tuple[Block, bool]]:
        """The blocks of a street from one cross street to another.

        Each block comes with whether we walk it from its start to its end. This is
        the shortest way (Dijkstra's algorithm), and empty if there is none.
        """
        if not from_codes or not to_codes:
            return []
        starts = {
            corner(end)
            for code in codes
            for block in self.by_code.get(code, ())
            for end in (block.points[0], block.points[-1])
            if self._crosses(end, from_codes)
        }
        # Blocks cannot be compared, so a counter decides between two ways of the same length.
        number = itertools.count()
        queue: list = [(0.0, next(number), start, []) for start in starts]
        seen = set()
        while queue:
            walked, _, here, way = heapq.heappop(queue)
            if way and self._crosses(here, to_codes):
                return way
            if here in seen:
                continue
            seen.add(here)
            for block in self.by_corner[here]:
                total = walked + block.length
                if block.code in codes and total <= LONGEST_WALK:
                    forward = corner(block.points[0]) == here
                    there = corner(block.points[-1] if forward else block.points[0])
                    entry = (total, next(number), there, [*way, (block, forward)])
                    heapq.heappush(queue, entry)
        return []

    def nearest(
        self, point: Point, *, limit: float, codes: Collection[str] | None = None, side: str = ""
    ) -> Block | None:
        """The closest block within ``limit`` feet, if given only on these streets.

        A divided avenue is two lines on the map, each with house numbers on its outer
        side. With ``side`` (N, S, E or W) we take the line that has that side. The two
        lines have no corner in common, so a block that touches the closest one is not
        its other half but the next block.
        """
        column, row = int(point[0] // CELL), int(point[1] // CELL)
        close = {
            block
            for c in range(column - 1, column + 2)
            for r in range(row - 1, row + 2)
            for block in self.by_cell.get((c, r), ())
            if codes is None or block.code in codes
        }
        close = [block for block in close if block.distance(point) <= limit]
        close.sort(key=lambda block: block.distance(point))
        if not close:
            return None
        closest = close[0]
        halves = [block for block in close if not block.corners & closest.corners]
        return on_side([closest, *halves], side)[0]

    def ends(self, block: Block) -> list[str]:
        """The names of the streets at both ends of a block."""
        names = []
        for end in (block.points[0], block.points[-1]):
            others = {b.street for b in self.by_corner[corner(end)] if b.code != block.code}
            names.append(min(others, default=""))
        return names


def on_side(blocks: list[Block], side: str) -> list[Block]:
    """The blocks with house numbers on this side, or all of them if there are none.

    A boulevard can have a main road with numbers on both sides, and service roads with the
    same numbers on one side only. People park along the service road, so it goes first.
    """
    if side not in DIRECTIONS:
        return blocks
    found = [block for block in blocks if getattr(block, block.side(side))]
    return [block for block in found if len(block.numbers) == 1] or found or blocks


def corner(point: Point) -> Point:
    """Streets that meet end at the same point, apart from rounding."""
    return round(point[0]), round(point[1])


def distance_to_line(point: Point, a: Point, b: Point) -> tuple[float, float]:
    """How far a point is from a line, and how far along the line that is."""
    (px, py), (ax, ay), (bx, by) = point, a, b
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    share = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / length**2)) if length else 0
    return math.hypot(px - ax - share * dx, py - ay - share * dy), share * length


def is_street(row: dict[str, str]) -> bool:
    """Whether people can park here, so not on a path, a ramp or a ferry route.

    Some bridges are also streets with houses, like W 52nd St where it goes over the train
    tracks.
    """
    houses = house_number(row["l_high_hn"]) or house_number(row["r_high_hn"])
    kind = row["rw_type"]
    return kind == ORDINARY_STREET or (kind in HIGHWAY_OR_BRIDGE and bool(houses))


def read_streets(path: Path) -> StreetMap:
    rows = []
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if is_street(row) and row["the_geom"] and row["b5sc"]:
                # A line can have several parts, but each part starts where the last one ends.
                line = re.findall(r"(-?[\d.]+) (-?[\d.]+)", row["the_geom"])
                rows.append((row, [(float(lon), float(lat)) for lon, lat in line]))
    # Converting all points at once is much faster than one by one.
    lons, lats = zip(*(point for _, points in rows for point in points))
    feet = iter(zip(*TO_FEET.transform(lons, lats)))
    blocks = [_block(row, [next(feet) for _ in points]) for row, points in rows]
    guess_first_numbers(blocks)
    return StreetMap(blocks)


def _block(row: dict[str, str], points: list[Point]) -> Block:
    def numbers(side: str, other: str) -> tuple[int, int] | None:
        low, high = house_number(row[f"{side}_low_hn"]), house_number(row[f"{side}_high_hn"])
        if high and not low:
            # The city does not know where the numbers start. The other side of the street
            # starts at about the same number, but one side is odd and the other is even.
            start = house_number(row[f"{other}_low_hn"])
            low = min(start - start % 2 + high % 2, high) if start else 0
        return (low, high) if high else None

    return Block(
        id=row["physicalid"],
        borough=row["boroughcode"],
        street=row["full_street_name"],
        names=frozenset(plain_name(row[key]) for key in ("full_street_name", "stname_label")),
        code=row["b5sc"],
        left=numbers("l", "r"),
        right=numbers("r", "l"),
        points=points,
        width=float(row["streetwidth"] or 30),
    )


def guess_first_numbers(blocks: list[Block]) -> None:
    """Where the city has no first number on either side, start at the hundred.

    The numbers of a block usually start at a new hundred, so one that ends at 498 starts at
    400. But they cannot start before the end of the block that comes before it.
    """
    by_code = defaultdict(list)
    for block in blocks:
        by_code[block.code].append(block)
    for block in blocks:
        for side in "left", "right":
            low, high = getattr(block, side) or (1, 1)
            if low:
                continue
            ends = [end for other in by_code[block.code] for _, end in other.numbers]
            before = max((end for end in ends if end < high and end % 2 == high % 2), default=0)
            low = max(high - high % 100 + high % 2, before + 2)
            setattr(block, side, (min(low, high), high))
