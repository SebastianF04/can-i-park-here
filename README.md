# Can I park here?

Type an address in New York City and a time, and see what could get you a parking ticket there: fire hydrants, parking signs, schools, and a year of real tickets on that block, hour by hour.

I deliver packages in New York, and these are the things I check every time I park.

**[Try it in your browser](https://sebastianf04.github.io/can-i-park-here/)**, with nothing to install.

![The page for an address in Manhattan](docs/page.png)

## What it does

- **Fire hydrants:** the distance to the closest one on your side of the street. You must stay 15 feet away.
- **Signs:** the parking signs that count at your spot, drawn like the real ones, with what each one means for a driver.
- **Schools:** schools close by and signs for school days.
- **Tickets:** how many tickets were written on that block, at what hour, why, and how much they cost.

It never says "yes, you can park here". Signs change and the city's lists have mistakes, so the sign on the street is always right.

## The data

Everything comes from [NYC Open Data](https://opendata.cityofnewyork.us/):

| | |
|---|---|
| Parking tickets, November 2025 to October 2026 | 10,282,726 |
| Parking signs | 441,548 |
| Fire hydrants | 109,725 |
| Street blocks | 99,757 |

A ticket has no position on a map, only words that a person typed. This is how the same kind of place can be written:

| On the ticket | What it means |
|---|---|
| `120`, `E 99th St` | House 120 |
| `N`, `E 99th St`, `120ft W/of Park Ave` | North side, 120 feet west of the corner |
| `S/S of WEST 129 STRE`, `ET 70' W/O ST NICHOL` | One sentence, cut in two after 20 letters |
| `EB Archer Ave @ Merr`, `ick Blvd` | A bus with a camera, going east |

The program reads all four and finds the block for **96%** of the 9 million tickets about where a vehicle was parked. Tickets about the vehicle itself, like an expired inspection sticker, are left out.

I checked the result against other data from the city:

- I searched for 24,000 addresses. In 97.7% of cases the block is within 150 feet of the city's own position for that address.
- Most signs have a position, but 1 in 3 is on the wrong side of the street. The program takes the side from the written N, S, E or W instead.
- 8% of the signs have no position, and another 7% share one with signs that stand far away: one point on Jamaica Avenue has 42 signs that are almost 2,000 feet apart. The program finds these by walking the written distance from the corner, and leaves out a sign if that does not work. On signs with a good position, walking gives the same block in 96% of cases, and half of those are within 4 feet.

## How it works

1. **Download** ([`download.py`](src/parking/download.py)). About 850 MB, one week of tickets at a time.
2. **Read the streets** ([`streets.py`](src/parking/streets.py)). Every street is cut into blocks. The streets and corners form a graph, and Dijkstra's algorithm walks along it to place signs.
3. **Clean and count the tickets** ([`build.py`](src/parking/build.py)). SQLite cleans the 10 million rows with SQL, Python finds the block for each of the 1.1 million different places, and SQL counts the tickets by block, reason and hour.
4. **Read the signs** ([`signs.py`](src/parking/signs.py), [`times.py`](src/parking/times.py)). There are 2,100 different texts on the signs, and the program finds the kind of rule, the days and the hours in them. A text like `NO PARKING MAY 15 - SEPT 30 SATURDAY SUNDAY & HOLIDAYS` is too hard for it. Then it says so, because a wrong answer can cost a driver $115. It reads almost 99% of the signs on the streets.
5. **Write small files.** The city is cut into 4,171 tiles. The page loads one list of all streets (350 KB compressed), and then only the tiles around you, usually less than 200 KB. So it works on a phone and needs no server.

The page is in [`page/`](page). Its rules are in [`check.js`](page/check.js): which signs count at a spot, by following their arrows, and whether they are in effect at that time.

## Run it yourself

You need Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate    # on Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m parking download
python -m parking build
python -m http.server --directory site
```

Then open http://localhost:8000. The download takes a few minutes, and so does the build. It needs about 2 GB of space.

**On a Mac:** if you see `CERTIFICATE_VERIFY_FAILED`, open the Python folder in Applications and double-click `Install Certificates.command`.

## Tests

```bash
pytest
node --test tests/check.test.js
```

The second line tests the rules of the page and needs [Node.js](https://nodejs.org).

## Limits

- Tickets show where the city writes tickets, not how likely you are to get one.
- Tickets from cameras on buses end on September 24, because the city adds them late.
- About 1% of the signs have hours that the program can't read. The page shows their words and asks you to read them.
- About 6% of the signs could not be placed on a block, and temporary signs are not in the city's list.
- The place of a house number on its block is an estimate, so distances are too.
- The city has no map of driveways. The page can only show past tickets for blocking one.
- It knows the city's six big holidays, but not the school breaks or the other days when street cleaning is suspended.
- When a rule ends is a guess: the page assumes that it stops at the next pole. Signs further along the block are listed separately.

## Credits

Data from [NYC Open Data](https://opendata.cityofnewyork.us/). Map © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, drawn with [Leaflet](https://leafletjs.com). The [Overpass](https://github.com/RedHatOfficial/Overpass) font is based on the lettering of American road signs.
