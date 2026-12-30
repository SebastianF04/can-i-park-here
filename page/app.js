// The screen: the form, the answer and the map. The rules are in check.js.

import {
  HYDRANT_FEET, blockLength, curbPoint, holiday, hydrantsNear, label, nearestSpot, project,
  sideName, signsAt, spotAtHouse, stateOf, suggest, ticketsOn, tilesAround, tilesOf,
  verdict,
} from "./check.js";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const FARTHEST_CLICK = 150; // feet from a street
const WORST_LOCATION = 100; // meters
const SCHOOL_FEET = 500;
const STREET_ZOOM = 16;
const MOST_SCHOOLS = 3;
const MOST_REASONS = 6;
const HYDRANT_COLOR = "#b8112b";
const INK = "#1d2023";

// What each kind of sign means for a driver.
const MEANING = {
  stopping: ["No stopping", "You can't stop here, not even to unload."],
  standing: ["No standing", "You can stop only to let people in or out. You can't unload packages."],
  parking: ["No parking", "You can stop to load or unload packages, or to let people in or out."],
  cleaning: ["Street cleaning", "You can't leave the vehicle here. A quick stop to load or unload is not parking, but the sweeper needs the space."],
  bus: ["Bus stop", "Keep this space free for buses."],
  truck: ["Loading only", "Only for vehicles that are loading or unloading. Read who can use it."],
  commercial: ["Commercial vehicles", "Only vehicles with commercial plates can park here, and they pay the meter."],
  reserved: ["Reserved", "Only for the vehicles named on the sign."],
  permitted: ["Only at these times", "You can park here only at the times on the sign."],
  limit: ["Time limit", "You can park here, but only for this many hours."],
  meter: ["Meter", "Pay the meter. The first number is the most hours you can stay."],
};
// The ticket each kind of sign can bring, by its name in reasons.py.
const TICKET = {
  stopping: "No stopping sign", standing: "No standing sign", parking: "No parking sign",
  cleaning: "Street cleaning", bus: "Bus stop", truck: "Trucks loading only",
  commercial: "Commercial vehicles only", reserved: "Authorized vehicles only",
  permitted: "No parking sign", limit: "Past the time limit",
  meter: "Meter not paid, or no receipt",
};

// Tickets for a rule that must be on a sign.
const SIGN_TICKETS = ["No stopping sign", "No standing sign", "No parking sign", "Street cleaning", "Bus stop"];

const $ = (id) => document.getElementById(id);
const tiles = new Map();
let city, index, map, drawing;
let spot = null; // { block, side, along, title }
let around = null; // the blocks, hydrants and schools close to the spot
let matches = [];
let picked = -1;
let ownTime = false; // whether the person chose the time
let latest = 0; // so that a slow answer never replaces a newer one

// --- Data ---

async function read(path) {
  const reply = await fetch(`data/${path}`);
  if (!reply.ok) throw new Error(`${path}: ${reply.status}`);
  return reply.json();
}

function readTile(name) {
  if (!city.tiles.has(name)) return { blocks: [], hydrants: [], schools: [] };
  if (!tiles.has(name)) {
    const tile = read(`tiles/${name}.json`);
    tiles.set(name, tile);
    tile.catch(() => tiles.delete(name)); // try again next time
  }
  return tiles.get(name);
}

async function readAround(point) {
  const parts = await Promise.all(tilesAround(point).map(readTile));
  const all = (key) => parts.flatMap((part) => part[key]);
  return { blocks: all("blocks"), hydrants: all("hydrants"), schools: all("schools") };
}

// --- Choosing a spot ---

async function show(find) {
  const turn = ++latest;
  closeMatches();
  say("Looking...");
  try {
    const found = await find();
    if (turn !== latest) return;
    if (!found.spot) return fail(found.problem);
    ({ spot, around } = found);
    if (!ownTime) $("time").value = newYorkNow(); // the page can be open all day
    say("");
    drawAnswer();
    drawMap();
    if (isPhone()) {
      document.activeElement.blur(); // closes the keyboard, which would cover the answer
      $("result").scrollIntoView({ behavior: "smooth" });
    }
  } catch {
    if (turn === latest) fail("The data did not load. Check your internet and try again.");
  }
}

const showAddress = (match) => show(async () => {
  const parts = await Promise.all(tilesOf(match.entry, match.house).map(readTile));
  const found = spotAtHouse(parts.flatMap((part) => part.blocks), match.entry, match.house);
  if (!found) return { problem: "I can't find that house number on this street." };
  const near = await readAround(curbPoint(found.block, found.side, found.along));
  $("address").value = label(match);
  return { spot: { ...found, title: label(match) }, around: near };
});

const showPoint = (point) => show(async () => {
  const near = await readAround(point);
  const found = nearestSpot(near.blocks, point);
  if (!found || found.distance > FARTHEST_CLICK) {
    return { problem: "There is no street in New York City close to that point." };
  }
  $("address").value = "";
  return { spot: { ...found, title: found.block.street }, around: near };
});

const isPhone = () => matchMedia("(max-width: 899px)").matches;

function say(text) {
  $("message").textContent = text;
}

// An old answer under a new problem would look like the answer to the new question.
function fail(text) {
  latest += 1;
  spot = null;
  drawing.clearLayers();
  $("result").hidden = true;
  $("start").hidden = false;
  say(text);
  if (isPhone()) $("form").scrollIntoView({ behavior: "smooth" });
}

// --- Time ---

// The clock in New York, also if the phone is set to another time zone.
function newYorkNow() {
  const text = new Date().toLocaleString("sv-SE", { timeZone: "America/New_York" });
  return text.slice(0, 16).replace(" ", "T");
}

function chosenTime() {
  const text = $("time").value || newYorkNow();
  const [date, clock] = text.split("T");
  const [year, month, day] = date.split("-").map(Number);
  const [hour, minute] = clock.split(":").map(Number);
  const weekday = (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7;
  return { weekday, month, hour, minutes: hour * 60 + minute, holiday: holiday(month, day, weekday) };
}

function clock(minutes) {
  const hour = Math.floor(minutes / 60) % 24;
  const minute = minutes % 60;
  if (!minute && !hour) return "midnight";
  if (!minute && hour === 12) return "noon";
  const rest = minute ? `:${String(minute).padStart(2, "0")}` : "";
  return `${hour % 12 || 12}${rest} ${hour < 12 ? "AM" : "PM"}`;
}

// --- The answer ---

function el(tag, options = {}, ...children) {
  const { className, ...rest } = options;
  const node = document.createElement(tag);
  if (className) node.className = className;
  for (const [name, value] of Object.entries(rest)) node.setAttribute(name, value);
  node.append(...children.filter((child) => child !== null));
  return node;
}

// Our positions are not exact, so neither are the distances we show.
const about = (feet) => `about ${Math.max(5, feet < 50 ? Math.round(feet / 5) * 5 : Math.round(feet / 10) * 10)} feet`;
const count = (number, word) => `${number.toLocaleString("en-US")} ${word}${number === 1 ? "" : "s"}`;

function fine(reasonName) {
  const reason = city.reasons.find((r) => r.name === reasonName);
  return reason ? `$${reason.fine[spot.block.cheap ? 1 : 0]}` : "";
}

function drawAnswer() {
  const when = chosenTime();
  const signs = signsAt(spot, city.signs).map((sign) => ({ ...sign, ...stateOf(sign, when) }));
  const order = ["now", "unknown", "later", "over", "no", "holiday"];
  signs.sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state) || a.feet - b.feet);
  const [hydrant] = hydrantsNear(spot, around.hydrants);
  const tickets = ticketsOn(spot.block, when.weekday);
  $("start").hidden = true;
  $("result").hidden = false;
  $("result").replaceChildren(
    answerBox(verdict(signs, hydrant ? hydrant.feet : null, when.minutes), when),
    signSection(signs, tickets),
    checkSection(signs, hydrant, tickets),
    ticketSection(tickets, when),
  );
}

function answerBox({ level, title }, when) {
  const [from, to] = spot.block.ends;
  const between = from && to && from !== to ? `, between ${from} and ${to}` : "";
  return el("div", { className: `answer ${level}` },
    el("h2", {}, title),
    el("p", {}, `${spot.title}, ${DAYS[when.weekday]} at ${clock(when.minutes)}`),
    el("p", {}, `${sideWord()} side of ${spot.block.street}${between}. Not the right place? Pick it on the map.`),
    when.holiday ? el("p", {}, `This is a city holiday (${when.holiday}): meters are off, and so are signs that do not count all seven days.`) : null);
}

function sideWord() {
  const name = sideName(spot.block, spot.side);
  return name[0].toUpperCase() + name.slice(1);
}

function signSection(signs, tickets) {
  const section = el("section", {}, el("h2", {}, `Signs on the ${sideWord().toLowerCase()} side`));
  if (!signs.length) {
    const number = SIGN_TICKETS.reduce((sum, name) => sum + written(tickets, name), 0);
    section.append(el("p", {}, number
      ? `The city's list has none for this spot. But drivers got ${count(number, "ticket")} for signs on this block in a year, so look for one.`
      : "The city's list has none for this spot. Look around before you park."));
    return section;
  }
  const close = signs.filter((sign) => sign.close);
  const others = signs.filter((sign) => !sign.close);
  if (close.length) section.append(el("ul", { className: "signs" }, ...close.map(signItem)));
  if (others.length) {
    section.append(el("h3", {}, "Further along this side"),
      el("p", {}, "These may not reach your spot. Look at their arrows."),
      el("ul", { className: "signs" }, ...others.map(signItem)));
  }
  return section;
}

function signItem(sign) {
  const [name, meaning] = MEANING[sign.kind];
  const green = ["meter", "commercial", "limit"].includes(sign.kind) ? " meter" : "";
  const price = fine(TICKET[sign.kind]);
  return el("li", { className: "sign" },
    plate(sign, green),
    el("div", {},
      el("span", { className: `tag ${sign.state}${green}` }, stateText(sign)),
      el("h4", {}, sign.kind === "meter" ? `${name}, ${price} if you don't pay` : `${name}, ${price} ticket`),
      el("p", {}, `${meaning} The sign is ${about(sign.feet)} away.`)));
}

function stateText({ state, until, from, ended, school }) {
  const end = school ? ", if school is open" : "";
  switch (state) {
    case "now": return (until ? `Now, until ${clock(until)}` : "Now") + end;
    case "later": return `Starts at ${clock(from)}`;
    case "over": return `Ended at ${clock(ended)}`;
    case "no": return "Not today";
    case "holiday": return "Off for the holiday";
    default: return "Read the hours on the sign";
  }
}

function plate(sign, green) {
  const big = sign.text.match(/^(NO (?:PARKING|STANDING|STOPPING)|BUS STOP|PARKING PERMITTED|\d HMP|\d HOUR PARKING|TRUCK LOADING ONLY)/)?.[0];
  const rest = big ? sign.text.slice(big.length).trim() : sign.text;
  return el("div", { className: `plate${green}` }, big ? el("b", {}, big) : null, rest);
}

// How many tickets this block got for a reason.
function written(tickets, name) {
  const reason = city.reasons.findIndex((r) => r.name === name);
  return tickets.reasons.find(([r]) => r === reason)?.[1] ?? 0;
}

function checkSection(signs, hydrant, tickets) {
  const row = (name, ...text) => el("li", {}, el("h3", {}, name), el("div", {}, ...text));
  const driveways = count(written(tickets, "Blocking a driveway"), "ticket");
  const byBus = written(tickets, "Double parking, seen by a bus camera");
  const doubles = count(written(tickets, "Double parking") + byBus, "ticket");
  const bus = byBus ? `, or ${fine("Double parking, seen by a bus camera")} from a camera on a bus` : "";
  return el("section", {},
    el("h2", {}, "Before you leave the car"),
    el("ul", { className: "checks" },
      row("Hydrant", ...hydrantText(hydrant)),
      row("School", schoolText(signs)),
      row("Driveway", `The city has no map of driveways, so look for one. ${driveways} on this block in a year (${fine("Blocking a driveway")}).`),
      row("Double parking", `${doubles} on this block in a year (${fine("Double parking")}${bus}).`)));
}

function hydrantText(hydrant) {
  if (!hydrant) return ["None in the city's list on this side of the block."];
  const law = `${HYDRANT_FEET} feet from it (${fine("Fire hydrant")}).`;
  const away = `${about(hydrant.feet).replace("a", "A")} away on this side.`;
  if (hydrant.feet >= HYDRANT_FEET) return [`${away} Stay ${law}`];
  return [el("span", { className: "bad" }, away), ` You must stay ${law}`];
}

function schoolText(signs) {
  const here = curbPoint(spot.block, spot.side, spot.along);
  const near = around.schools
    .map(([lon, lat, name]) => ({ name, feet: project([lon, lat], { line: [here, here] }).distance }))
    .filter((school) => school.feet < SCHOOL_FEET)
    .sort((a, b) => a.feet - b.feet);
  const names = [...new Set(near.map((school) => school.name))].slice(0, MOST_SCHOOLS);
  const sign = signs.some((s) => s.text.includes("SCHOOL"))
    ? "There is a sign for school days on this side. " : "";
  if (!names.length) return `${sign}No school within ${SCHOOL_FEET} feet.`;
  return `${sign}Close to ${names.join(", ")}.`;
}

// --- Tickets ---

function ticketSection(tickets, when) {
  const day = DAYS[when.weekday];
  const section = el("section", {}, el("h2", {}, "Tickets on this block"));
  if (!tickets.total) {
    section.append(el("p", {}, "No parking tickets in the last year of data. That does not make it legal."));
    return section;
  }
  const next = clock(((when.hour + 1) % 24) * 60);
  section.append(
    el("p", {}, `${count(tickets.total, "ticket")} in a year. On ${day}s between ${clock(when.hour * 60)} and ${next}: ${tickets.hours[when.hour].toLocaleString("en-US")}.`),
    chart(tickets.hours, when.hour, day),
    reasonTable(tickets.reasons));
  return section;
}

const SVG = "http://www.w3.org/2000/svg";
function svg(tag, attributes, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

function chart(hours, chosen, day) {
  const width = $("result").clientWidth;
  const [height, bottom, top] = [160, 24, 22];
  const step = width / 24;
  const most = Math.max(...hours, 1);
  const base = height - bottom;
  const tip = el("div", { className: "tip", hidden: "" });
  const bars = hours.map((number, hour) => {
    const tall = (number / most) * (base - top);
    const [x, w, r] = [hour * step + 1.5, step - 3, Math.min(4, tall)];
    const text = `${count(number, "ticket")}, ${clock(hour * 60)} to ${clock(((hour + 1) % 24) * 60)}`;
    const bar = svg("g", { class: hour === chosen ? "chosen" : "", tabindex: -1 },
      svg("rect", { x: hour * step, y: 0, width: step, height: base, fill: "transparent" }),
      svg("path", { class: "bar", d: number
        ? `M${x} ${base}v${r - tall}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}v${tall - r}z` : "" }));
    const open = () => {
      tip.textContent = text;
      tip.hidden = false;
      tip.style.left = `${Math.min(76, Math.max(24, ((hour + 0.5) / 24) * 100))}%`;
    };
    bar.addEventListener("pointerenter", open);
    bar.addEventListener("pointerdown", open);
    bar.addEventListener("pointerleave", () => { tip.hidden = true; });
    return bar;
  });
  const marks = [[0, "12 AM"], [6, "6 AM"], [12, "12 PM"], [18, "6 PM"]].map(([hour, text]) =>
    svg("text", { x: hour * step, y: height - 4 }, text));
  const peak = hours.indexOf(most);
  const summary = peak < 0 ? `No tickets on ${day}s.`
    : `Tickets on ${day}s by hour. The most, ${most}, are between ${clock(peak * 60)} and ${clock(((peak + 1) % 24) * 60)}.`;
  const values = [...new Set([peak, chosen])].filter((hour) => hours[hour]).map((hour) =>
    svg("text", {
      class: "value", "text-anchor": "middle", x: (hour + 0.5) * step,
      y: base - (hours[hour] / most) * (base - top) - 5,
    }, String(hours[hour])));
  // Two labels next to each other would touch. The text above has the chosen hour already.
  if (values.length === 2 && Math.abs(peak - chosen) < 3) values.pop();
  return el("div", { className: "chart" },
    el("h3", {}, `${day}s, hour by hour`), tip,
    svg("svg", { width, height, role: "img", "aria-label": summary },
      ...bars, svg("path", { d: `M0 ${base + 0.5}H${width}`, stroke: "#868c93" }), ...marks, ...values));
}

function reasonTable(reasons) {
  const row = ([reason, number]) => el("tr", {},
    el("td", {}, city.reasons[reason].name),
    el("td", {}, number.toLocaleString("en-US")),
    el("td", {}, fine(city.reasons[reason].name)));
  const table = (rows) => el("table", {},
    el("thead", {}, el("tr", {}, el("th", {}, "Reason"), el("th", {}, "In a year"), el("th", {}, "Fine"))),
    el("tbody", {}, ...rows.map(row)));
  const box = el("div", {}, table(reasons.slice(0, MOST_REASONS)));
  const others = reasons.slice(MOST_REASONS);
  if (others.length) box.append(el("details", {}, el("summary", {}, `${others.length} more`), table(others)));
  return box;
}

// --- The map ---

const flip = ([lon, lat]) => [lat, lon]; // Leaflet wants the latitude first

function startMap() {
  map = L.map("map", { center: [40.735, -73.95], zoom: 12, maxZoom: 20, zoomSnap: 0.5 });
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 20, maxNativeZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>',
  }).addTo(map);
  map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank">Leaflet</a>');
  drawing = L.layerGroup().addTo(map);
  map.on("click", ({ latlng }) => {
    if (map.getZoom() < STREET_ZOOM) return map.setView(latlng, STREET_ZOOM + 1); // too far to hit a street
    showPoint([latlng.lng, latlng.lat]);
  });
}

function drawMap() {
  drawing.clearLayers();
  const { block, side, along } = spot;
  const length = blockLength(block);
  const curb = (from, to) => {
    const steps = Math.max(1, Math.ceil((to - from) / 20));
    return Array.from({ length: steps + 1 }, (_, i) =>
      flip(curbPoint(block, side, from + ((to - from) * i) / steps)));
  };
  L.polyline(curb(0, length), { color: INK, weight: 6, opacity: 0.75, interactive: false }).addTo(drawing);
  for (const hydrant of hydrantsNear(spot, around.hydrants)) {
    L.polyline(curb(Math.max(0, hydrant.along - HYDRANT_FEET), Math.min(length, hydrant.along + HYDRANT_FEET)),
      { color: HYDRANT_COLOR, weight: 10, lineCap: "butt", interactive: false }).addTo(drawing);
  }
  for (const [lon, lat] of around.hydrants) {
    L.circleMarker([lat, lon], { radius: 5, color: "#fff", weight: 2, fillColor: HYDRANT_COLOR, fillOpacity: 1 })
      .bindTooltip("Hydrant").addTo(drawing);
  }
  const here = flip(curbPoint(block, side, along));
  L.marker(here, { icon: L.divIcon({ className: "pin", html: "P", iconSize: [32, 32] }), keyboard: false, interactive: false })
    .addTo(drawing);
  map.setView(here, Math.max(map.getZoom(), 18));
}

// --- The form ---

function closeMatches() {
  matches = [];
  picked = -1;
  $("matches").hidden = true;
  $("address").setAttribute("aria-expanded", "false");
  $("address").removeAttribute("aria-activedescendant");
}

function drawMatches() {
  $("matches").replaceChildren(...matches.map((match, i) => {
    const item = el("li", { id: `match-${i}`, role: "option", "aria-selected": String(i === picked) }, label(match));
    item.addEventListener("pointerdown", (event) => event.preventDefault()); // keep the focus
    item.addEventListener("click", () => showAddress(match));
    return item;
  }));
  $("matches").hidden = !matches.length;
  $("address").setAttribute("aria-expanded", String(matches.length > 0));
  if (picked >= 0) $("address").setAttribute("aria-activedescendant", `match-${picked}`);
  else $("address").removeAttribute("aria-activedescendant");
}

function startForm() {
  $("time").value = newYorkNow();
  $("time").addEventListener("change", () => {
    ownTime = $("time").value !== "";
    if (spot) drawAnswer();
  });
  $("address").addEventListener("input", () => {
    matches = suggest($("address").value, index);
    picked = -1;
    drawMatches();
  });
  $("address").addEventListener("blur", closeMatches);
  $("address").addEventListener("keydown", (event) => {
    if (event.key === "Escape") return closeMatches();
    const move = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!move || !matches.length) return;
    event.preventDefault();
    picked = (picked + move + matches.length) % matches.length;
    drawMatches();
  });
  $("form").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = $("address").value;
    if (!text.trim()) return fail("Type an address first, like 695 Park Ave.");
    if (picked >= 0) return showAddress(matches[picked]);
    const found = suggest(text, index);
    const exact = found.filter((match) => match.exact);
    if (exact.length === 1 || found.length === 1) return showAddress(exact[0] ?? found[0]);
    fail(found.length ? "Which one do you mean?"
      : "I can't find that address in New York City. Type a house number and a street, like 695 Park Ave.");
    matches = found;
    drawMatches();
  });
  let width = innerWidth;
  addEventListener("resize", () => {
    if (spot && innerWidth !== width) drawAnswer(); // the chart has the width of the page
    width = innerWidth;
  });
  $("here").addEventListener("click", () => {
    if (!navigator.geolocation) return say("This browser can't share your location.");
    say("Waiting for your location...");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => (coords.accuracy > WORST_LOCATION
        ? say("Your location is not exact enough. Type an address or pick a street on the map.")
        : showPoint([coords.longitude, coords.latitude])),
      () => say("I didn't get your location. Type an address or pick a street on the map."),
      { enableHighAccuracy: true, timeout: 15000 });
  });
}

async function start() {
  try {
    startMap();
    [city, index] = await Promise.all([read("city.json"), read("streets.json")]);
  } catch {
    return say("The data did not load. Check your internet and load the page again.");
  }
  city.tiles = new Set(city.tiles);
  const month = (date) => new Date(`${date}T12:00Z`)
    .toLocaleString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
  $("period").textContent = `, with tickets from ${month(city.from)} to ${month(city.to)}`;
  startForm();
}

start();
