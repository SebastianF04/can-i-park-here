"""Download the city's data from NYC Open Data into the ``data`` folder.

Files that are already there are not downloaded again, so an interrupted
download can simply be started again.
"""

from __future__ import annotations

import http.client
import shutil
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

SITE = "https://data.cityofnewyork.us/resource"
ATTEMPTS = 4
AT_ONCE = 4

# Twelve months. The city adds tickets with a delay. Cameras on buses are the slowest: on
# December 30, 2026 their last ticket was from September 24.
FIRST_DAY = date(2025, 11, 1)
LAST_DAY = date(2026, 10, 31)

# Tickets are split into fiscal years that start on July 1. A ticket is filed under
# the year in which it was processed, so one day can be in both files.
TICKETS = {
    "9mwx-gamw": (FIRST_DAY, date(2026, 6, 30)),
    "pvqr-7yc4": (date(2026, 3, 1), LAST_DAY),
}
# Licence plates are left out on purpose. Nothing here needs them.
TICKET_COLUMNS = (
    "issue_date,violation_code,violation_time,violation_county,street_code1,"
    "house_number,street_name,intersecting_street"
)
# Camera tickets for driving: speeding, red lights and bus lanes.
NOT_PARKING = "'36','7','5','12'"

OTHER_FILES = {
    "streets.csv": (
        "inkn-q76z",
        "physicalid,b5sc,boroughcode,l_low_hn,l_high_hn,r_low_hn,r_high_hn,rw_type,"
        "streetwidth,full_street_name,stname_label,the_geom",
        "",
    ),
    "signs.csv": (
        "nfid-uabd",
        "borough,on_street,from_street,to_street,side_of_street,sign_description,"
        "distance_from_intersection,arrow_direction,sign_x_coord,sign_y_coord",
        "record_type='Current'",
    ),
    "codes.csv": ("ncbg-6agr", "code,manhattan_96th_st_below,all_other_areas", ""),
    "hydrants.csv": ("5bgh-vtsn", "latitude,longitude", ""),
    "schools.csv": ("ji82-xba5", "facname,latitude,longitude", "facgroup='SCHOOLS (K-12)'"),
}


def download_all(folder: Path) -> None:
    (folder / "tickets").mkdir(parents=True, exist_ok=True)
    jobs = [
        (folder / name, url(dataset, columns, where))
        for name, (dataset, columns, where) in OTHER_FILES.items()
    ]
    for dataset, (first, last) in TICKETS.items():
        for start, end in weeks(first, last):
            where = (
                f"violation_code not in({NOT_PARKING}) and issue_date between '{start}' and '{end}'"
            )
            path = folder / "tickets" / f"{dataset}-{start}.csv"
            jobs.append((path, url(dataset, TICKET_COLUMNS, where)))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for path in pool.map(lambda job: download(*job), jobs):
            print(f"{path.name}  {path.stat().st_size / 1e6:.1f} MB", flush=True)


def weeks(first: date, last: date) -> list[tuple[date, date]]:
    """Split a period into weeks, because a request for a whole year is too large."""
    result = []
    while first <= last:
        end = min(first + timedelta(days=6), last)
        result.append((first, end))
        first = end + timedelta(days=1)
    return result


def url(dataset: str, columns: str, where: str) -> str:
    query = {"$select": columns, "$limit": "2000000"}
    if where:
        query["$where"] = where
    return f"{SITE}/{dataset}.csv?{urllib.parse.urlencode(query)}"


def download(path: Path, address: str) -> Path:
    if path.exists():
        return path
    unfinished = path.with_suffix(".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with (
                urllib.request.urlopen(address, timeout=120) as reply,
                unfinished.open("wb") as file,
            ):
                shutil.copyfileobj(reply, file)
            break
        except (OSError, http.client.HTTPException):
            if attempt == ATTEMPTS:
                raise
            time.sleep(5 * attempt)
    unfinished.rename(path)  # only finished downloads get their real name
    return path
