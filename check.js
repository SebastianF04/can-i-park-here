// The rules of the page: finding an address, and what counts at a spot and a time.
// Nothing here touches the screen, so it can be tested on its own (tests/check.test.js).

export const BOROUGHS = ["", "Manhattan", "Bronx", "Brooklyn", "Queens", "Staten Island"];
export const HYDRANT_FEET = 15; // the law: keep this far from a hydrant, on both sides
const HYDRANT_WARNING_FEET = 30; // twice as far, because our positions are not exact
const POLE_FEET = 10; // signs this close together are on the same pole
const CORNER_FEET = 30;
const MAX_NUMBER_GAP = 30; // the same number as in streets.py
const TILE = [0.005, 0.004]; // the same numbers as in build.py
const DAY = 24 * 60;
const SOON = 60; // minutes
const NIGHT = 6 * 60; // who parks at 10 PM also needs to know about a rule at 3 AM
const QUEENS = 4;

// --- Addresses ---

// One spelling for every street, the same as plain_name in streets.py.
export function plainName(name, shortForms) {
  return name.toUpperCase().replaceAll("-", " ").replace(/[^A-Z0-9 ]/g, "")
    .replace(/\b(\d+)(ST|ND|RD|TH)\b/g, "$1")
    .split(" ").map((word) => shortForms[word] ?? word).join("");
}

// All numbers that this can mean, the most likely one first: the same as house_numbers in
// streets.py. The Queens number 61-39 is 61039. People also write it as 6139, or write 18-21
// where the city has 1821. In other boroughs 46-48 or 355-7 is a building with two numbers,
// so the first one is right too.
export function houseNumbers(text, borough) {
  const [first, second] = text.split("-");
  const number = Number(first);
  if (second) {
    const withDash = number * 1000 + Number(second);
    if (borough === QUEENS) return [withDash, Number(first + second)];
    const twoNumbers = Number(second) > number || second.length < first.length;
    return twoNumbers ? [withDash, number] : [withDash];
  }
  if (borough !== QUEENS || number < 1000) return [number];
  return [number, Math.floor(number / 100) * 1000 + (number % 100)];
}

const BOROUGH_AT_END = new RegExp(
  "[ ,]+(manhattan|new york|(?:the )?bronx|brooklyn|queens|staten island)$", "i");

// "695 Park Ave, Brooklyn, NY 11216" gives the number, the street and the borough.
export function readAddress(text) {
  let rest = text.trim().replace(/[ ,]+(usa|united states)$/i, "").replace(/[ ,]+\d{5}$/, "")
    .replace(/[ ,]+(ny|n\.y\.)$/i, "")
    .replace(/(manhattan|new york|bronx|brooklyn|queens|staten island)[ ,]+new york$/i, "$1");
  let borough = 0;
  const end = rest.match(BOROUGH_AT_END);
  if (end) {
    const name = end[1].toLowerCase().replace("the ", "").replace("new york", "manhattan");
    borough = BOROUGHS.findIndex((b) => b.toLowerCase() === name);
    rest = rest.slice(0, end.index);
  }
  const [, house = "", street] = rest.split(",")[0].match(/^\s*(?:(\d+(?:-\d+)?)[a-z]?\s+)?(.*)$/i);
  // "42 st" is a street without a house number, not house 42 on "St".
  if (house && /^(st|street|ave|avenue|rd|road|pl|place|dr|drive)$/i.test(street.trim())) {
    return { house: "", street: `${house} ${street}`.trim(), borough };
  }
  return { house, street: street.trim(), borough };
}

// The streets that fit what someone typed, best first. "also" has the names of other parts
// of the same street. They only count if the part with that name does not have the house.
export function suggest(text, index, most = 6) {
  const { house, street, borough } = readAddress(text);
  const plain = plainName(street, index.shortForms);
  if (!house || !plain) return [];
  const own = [];
  const other = [];
  for (const entry of index.streets) {
    if (borough && entry.borough !== borough) continue;
    const fits = (names) => names.some((name) => name.startsWith(plain));
    const list = fits(entry.plain) ? own : fits(entry.also) ? other : null;
    if (!list || !tilesOf(entry, house).length) continue;
    list.push({
      entry,
      house,
      exact: [...entry.plain, ...entry.also].includes(plain),
      sure: tilesOf(entry, house, 0).length > 0,
    });
  }
  const codes = new Set(own.map(({ entry }) => entry.code));
  const found = [...own, ...other.filter(({ entry }) => !codes.has(entry.code))];
  found.sort((a, b) => b.exact - a.exact || b.sure - a.sure || a.entry.name.length - b.entry.name.length
    || a.entry.borough - b.entry.borough);
  return found.slice(0, most);
}

export const label = ({ entry, house }) => `${house} ${entry.name}, ${BOROUGHS[entry.borough]}`;

// Where to look for a house. Not every house is in the city's list of numbers, so a tile
// also counts if its numbers come close.
export function tilesOf(entry, house, gap = MAX_NUMBER_GAP) {
  const numbers = houseNumbers(house, entry.borough);
  return entry.tiles
    .filter(([, low, high]) => numbers.some((n) => low - gap <= n && n <= high + gap))
    .map(([name]) => name);
}

// The block, the side and the distance along it for a house number. Service roads have
// numbers on one side only and go first, because people park there: see on_side in streets.py.
export function spotAtHouse(blocks, { code, name, borough }, house) {
  const sides = (block) => Boolean(block.left) + Boolean(block.right);
  const street = blocks.filter((block) => block.code === code && block.street === name)
    .sort((a, b) => sides(a) - sides(b));
  let best = null;
  for (const number of houseNumbers(house, borough)) {
    for (const block of street) {
      for (const side of ["left", "right"]) {
        if (!block[side]) continue;
        const [low, high] = block[side];
        if (low % 2 !== number % 2) continue; // odd and even numbers are on opposite sides
        const gap = Math.max(low - number, number - high, 0);
        if (best && best.gap <= gap) continue;
        const share = high > low ? Math.min(1, Math.max(0, (number - low) / (high - low))) : 0.5;
        const length = blockLength(block);
        const room = Math.min(CORNER_FEET, length / 2); // no house stands in the crossing
        best = { block, side, gap, along: Math.min(length - room, Math.max(room, share * length)) };
      }
    }
  }
  return best && best.gap <= MAX_NUMBER_GAP ? best : null;
}

// --- Positions, in feet ---

const FEET_PER_DEGREE = 364000;
const xScale = (lat) => FEET_PER_DEGREE * Math.cos((lat * Math.PI) / 180);
const toFeet = ([lon, lat], [lon0, lat0]) =>
  [(lon - lon0) * xScale(lat0), (lat - lat0) * FEET_PER_DEGREE];

export function tileOf([lon, lat]) {
  return [Math.floor(lon / TILE[0]), Math.floor(lat / TILE[1])];
}

export function tilesAround(point) {
  const [x, y] = tileOf(point);
  return [-1, 0, 1].flatMap((dx) => [-1, 0, 1].map((dy) => `${x + dx}_${y + dy}`));
}

function pieces(block) {
  const points = block.line.map((point) => toFeet(point, block.line[0]));
  return points.slice(1).map((b, i) => {
    const a = points[i];
    return { a, b, length: Math.hypot(b[0] - a[0], b[1] - a[1]) };
  });
}

export const blockLength = (block) => pieces(block).reduce((sum, piece) => sum + piece.length, 0);

// Where a point is, seen from a block: along it, on which side, and how far from the middle.
export function project(point, block) {
  const [px, py] = toFeet(point, block.line[0]);
  let walked = 0;
  let best = { distance: Infinity };
  for (const { a, b, length } of pieces(block)) {
    const [dx, dy] = [b[0] - a[0], b[1] - a[1]];
    const share = length
      ? Math.min(1, Math.max(0, ((px - a[0]) * dx + (py - a[1]) * dy) / length ** 2)) : 0;
    const distance = Math.hypot(px - a[0] - share * dx, py - a[1] - share * dy);
    if (distance < best.distance) {
      const cross = dx * (py - a[1]) - dy * (px - a[0]);
      best = { distance, along: walked + share * length, side: cross > 0 ? "left" : "right" };
    }
    walked += length;
  }
  return best;
}

// The point on the map at the curb.
export function curbPoint(block, side, along) {
  const [lon0, lat0] = block.line[0];
  const all = pieces(block);
  let rest = along;
  for (const [i, { a, b, length }] of all.entries()) {
    if (rest <= length || i === all.length - 1) {
      const share = length ? rest / length : 0;
      const out = (side === "left" ? 1 : -1) * (block.width / 2) / (length || 1);
      const x = a[0] + share * (b[0] - a[0]) - out * (b[1] - a[1]);
      const y = a[1] + share * (b[1] - a[1]) + out * (b[0] - a[0]);
      return [lon0 + x / xScale(lat0), lat0 + y / FEET_PER_DEGREE];
    }
    rest -= length;
  }
}

export function nearestSpot(blocks, point) {
  let best = null;
  for (const block of blocks) {
    const place = project(point, block);
    if (!best || place.distance < best.distance) best = { block, ...place };
  }
  return best;
}

// N, S, E or W: which side of the street "left" or "right" is.
export function sideName(block, side) {
  const [x, y] = toFeet(block.line.at(-1), block.line[0]);
  const [east, north] = side === "left" ? [-y, x] : [y, -x];
  if (Math.abs(east) > Math.abs(north)) return east > 0 ? "east" : "west";
  return north > 0 ? "north" : "south";
}

// --- Hydrants ---

// Hydrants on the same side of the block, closest first.
export function hydrantsNear(spot, hydrants) {
  const length = blockLength(spot.block);
  return hydrants.map((point) => ({ point, ...project(point, spot.block) }))
    .filter((h) => h.side === spot.side && h.distance < spot.block.width / 2 + 25
      && h.along > 0 && h.along < length)
    .map((h) => ({ ...h, feet: Math.abs(h.along - spot.along) }))
    .sort((a, b) => a.feet - b.feet);
}

// --- Signs ---

// The signs that count at a spot. A sign counts from where it stands in the direction of
// its arrow. So for each rule we look at the closest sign on both sides of the spot, and
// keep the ones that point to us. If we do not know the arrow, the sign counts.
//
// "close" means that no other pole stands between the sign and the spot. A rule usually
// ends at the next pole, so the other signs are only a hint to look further.
export function signsAt(spot, words) {
  const signs = spot.block.signs.map(([rule, side, along, arrow]) => ({ rule, side, along, arrow }))
    .filter((sign) => sign.side === spot.side);
  const before = signs.filter((sign) => sign.along <= spot.along);
  const after = signs.filter((sign) => sign.along > spot.along);
  const from = (before.at(-1)?.along ?? 0) - POLE_FEET;
  const to = (after[0]?.along ?? Infinity) + POLE_FEET;

  const found = [];
  for (const rule of new Set(signs.map((sign) => sign.rule))) {
    // A pole can have the same sign twice, with one arrow each way.
    const last = before.filter((sign) => sign.rule === rule).at(-1);
    const next = after.find((sign) => sign.rule === rule);
    const pointing = [
      ...before.filter((sign) => sign.rule === rule && sign.arrow !== -1
        && last.along - sign.along < POLE_FEET),
      ...after.filter((sign) => sign.rule === rule && sign.arrow !== 1
        && sign.along - next.along < POLE_FEET),
    ];
    if (pointing.length) {
      found.push({
        ...words[rule],
        feet: Math.min(...pointing.map((sign) => Math.abs(sign.along - spot.along))),
        close: pointing.some((sign) => sign.along >= from && sign.along <= to),
      });
    }
  }
  return found.sort((a, b) => a.feet - b.feet);
}

// Is a sign in effect? "now", "later" (today), "over" (it was today), "no" (not today),
// "holiday" (off because of a holiday), or "unknown" if we cannot read its hours.
export function stateOf(sign, when) {
  if (!sign.times) return { state: "unknown" };
  const off = when.holiday && !countsOnHolidays(sign);
  let next = null;
  let last = null;
  for (const { days, start, end, school } of sign.times) {
    // Schools can be open in summer too, so July and August are not special.
    const counts = (weekday) => days.includes(weekday) && (!school || weekday < 5);
    const overnight = end <= start;
    if (!off && counts(when.weekday)) {
      if (when.minutes >= start && (overnight || when.minutes < end)) {
        return { state: "now", until: end - start === DAY ? 0 : end, school };
      }
      if (when.minutes < start) next = Math.min(next ?? DAY, start);
      else last = Math.max(last ?? 0, end);
    }
    // A rule that starts in the coming night, after midnight.
    if (counts((when.weekday + 1) % 7) && start + DAY - when.minutes <= NIGHT) {
      next = Math.min(next ?? Infinity, start + DAY);
    }
    // A rule that began last night, like 10PM-5AM.
    if (!off && overnight && counts((when.weekday + 6) % 7) && when.minutes < end) {
      return { state: "now", until: end, school };
    }
  }
  if (next !== null) return { state: "later", from: next };
  if (off) return { state: "holiday" };
  return last === null ? { state: "no" } : { state: "over", ended: last };
}

// On big holidays meters are off, and so are signs that do not count all seven days. But
// "parking permitted Tuesday only" forbids parking on all other days, so it counts all seven.
function countsOnHolidays(sign) {
  if (sign.kind === "permitted") return true;
  const days = new Set(sign.times.filter((time) => !time.school).flatMap((time) => time.days));
  return days.size === 7 && !["meter", "commercial"].includes(sign.kind);
}

// The city's six "major legal holidays", or "" on other days. Monday is 0.
// If a fixed date falls on a weekend, the closest weekday is a holiday too.
export function holiday(month, day, weekday) {
  const fixed = [[1, 1, "New Year's Day"], [7, 4, "Independence Day"], [12, 25, "Christmas Day"]];
  for (const [itsMonth, itsDay, name] of fixed) {
    const observed = (weekday === 0 && day === itsDay + 1) || (weekday === 4 && day === itsDay - 1);
    if (month === itsMonth && (day === itsDay || observed)) return name;
  }
  if (month === 12 && day === 31 && weekday === 4) return "New Year's Day";
  if (month === 5 && weekday === 0 && day > 24) return "Memorial Day"; // the last Monday
  if (month === 9 && weekday === 0 && day < 8) return "Labor Day"; // the first Monday
  if (month === 11 && weekday === 3 && day > 21 && day < 29) return "Thanksgiving"; // the fourth Thursday
  return "";
}

// --- Tickets ---

// The tickets of a block: by hour on one day of the week, and by reason in the whole year.
export function ticketsOn(block, weekday) {
  const hours = Array(24).fill(0);
  const reasons = new Map();
  let total = 0;
  for (let i = 0; i < block.tickets.length; i += 3) {
    const [reason, hourOfWeek, count] = block.tickets.slice(i, i + 3);
    total += count;
    reasons.set(reason, (reasons.get(reason) ?? 0) + count);
    if (Math.floor(hourOfWeek / 24) === weekday) hours[hourOfWeek % 24] += count;
  }
  return { total, hours, reasons: [...reasons].sort((a, b) => b[1] - a[1]) };
}

// --- The answer ---

const FORBIDDEN = ["stopping", "standing", "bus"];
const FOR_SOME = ["truck", "commercial", "reserved"];

// The short answer. It never says "yes": the city's list can be wrong or out of date.
export function verdict(signs, hydrantFeet, minutes) {
  const careful = (title) => ({ level: "careful", title });
  const now = signs.filter((sign) => sign.state === "now");
  const has = (kinds) => now.some((sign) => sign.close && kinds.includes(sign.kind));
  if (has(FORBIDDEN)) return { level: "no", title: "Don't park here now" };
  if (has(["cleaning"])) return { level: "no", title: "Street cleaning now" };
  if (hydrantFeet !== null && hydrantFeet < HYDRANT_FEET) {
    return { level: "no", title: "A hydrant may be too close" };
  }
  if (!signs.length) return careful("No signs in the city's list");
  // "Parking permitted Tuesday 8AM-6PM only" means no parking at all other times.
  if (signs.some((sign) => sign.state === "unknown" || sign.kind === "permitted")) {
    return careful("Read the signs first");
  }
  // The city allows this at a No Parking sign, but not at No Standing or No Stopping.
  if (has(["parking"])) return careful("Only stop to load or unload");
  if (has(FOR_SOME)) return careful("Only for some vehicles now");
  if (hydrantFeet !== null && hydrantFeet < HYDRANT_WARNING_FEET) {
    return careful("Check the hydrant distance");
  }
  if (now.some((sign) => !sign.close && sign.kind !== "meter")) {
    return careful("Check the other signs on this block");
  }
  if (signs.some((sign) => sign.close && sign.kind !== "meter" && sign.state === "later"
    && sign.from - minutes <= SOON)) {
    return careful("A rule starts within an hour");
  }
  if (has(["limit"])) return careful("Watch the time limit");
  if (has(["meter"])) return { level: "pay", title: "Pay the meter" };
  if (now.length) return careful("Look for a meter"); // there is one further along
  return { level: "clear", title: "No rule found against it" };
}
