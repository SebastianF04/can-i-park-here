// Tests for page/check.js. Run them with: node --test tests/check.test.js
// The street in these tests goes north and is 364 feet long: 0.001 degrees of latitude.

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  curbPoint, holiday, hydrantsNear, houseNumbers, nearestSpot, plainName, project, readAddress, sideName,
  signsAt, spotAtHouse, stateOf, suggest, ticketsOn, tilesOf, verdict,
} from "../page/check.js";

const shortForms = { STREET: "ST", AVENUE: "AVE", EAST: "E" };
const block = (changes = {}) => ({
  street: "Park Ave", code: "1", line: [[-74, 40.7], [-74, 40.701]], width: 40,
  left: [2, 98], right: [1, 99], signs: [], tickets: [], ...changes,
});
const near = (a, b, by = 1) => assert.ok(Math.abs(a - b) <= by, `${a} is not close to ${b}`);
const WEDNESDAY = { weekday: 2, minutes: 11 * 60 };

test("reads an address", () => {
  const read = (text) => Object.values(readAddress(text)).join("|");
  assert.equal(read("695 Park Ave, Brooklyn, NY 11216"), "695|Park Ave|3");
  assert.equal(read("61-39 Madison St queens"), "61-39|Madison St|4");
  assert.equal(read("120 E 99th St, New York, NY"), "120|E 99th St|1");
  assert.equal(read("42 st"), "|42 st|0");
  assert.equal(read("695 Park Ave, Brooklyn, New York 11216"), "695|Park Ave|3");
  assert.equal(read("120 E 99th St, New York, New York 10029"), "120|E 99th St|1");
  assert.equal(plainName("East 68th Street", shortForms), "E68ST");
});

test("suggests streets that have the house number", () => {
  const street = (name, plain, borough, low, high) =>
    ({ name, borough, code: name, plain: [plain], also: [], tiles: [["t", low, high]] });
  const index = { shortForms, streets: [
    street("Park Ave S", "PARKAVES", 1, 1, 500), street("Park Ave", "PARKAVE", 1, 1, 900),
    street("Park Ave", "PARKAVE", 3, 1, 1200), street("Park Pl", "PARKPL", 3, 1, 99),
  ] };
  const names = (text) => suggest(text, index).map((m) => `${m.entry.name} ${m.entry.borough}`);
  assert.deepEqual(names("400 park avenue"), ["Park Ave 1", "Park Ave 3", "Park Ave S 1"]);
  assert.deepEqual(names("400 park ave, brooklyn"), ["Park Ave 3"]);
  assert.deepEqual(names("5000 park ave"), []);
  assert.deepEqual(names("park ave"), []);
});

test("finds a part of a street by the name of another part", () => {
  const part = (name, plain, also, low, high) =>
    ({ name, borough: 1, code: "7", plain: [plain], also: [also], tiles: [["t", low, high]] });
  const index = { shortForms, streets: [
    part("7th Ave", "7AVE", "POWELLBLVD", 1, 899), part("Powell Blvd", "POWELLBLVD", "7AVE", 800, 2600),
  ] };
  const names = (text) => suggest(text, index).map((m) => m.entry.name);
  assert.deepEqual(names("2100 7 Ave"), ["Powell Blvd"]);
  assert.deepEqual(names("850 7 Ave"), ["7th Ave"]); // both have 850, so the typed name wins
});

test("a house number can mean more than one number", () => {
  assert.deepEqual(houseNumbers("120", 1), [120]);
  assert.deepEqual(houseNumbers("6139", 1), [6139]);
  assert.deepEqual(houseNumbers("46-48", 1), [46048, 46]);
  assert.deepEqual(houseNumbers("355-7", 1), [355007, 355]);
  assert.deepEqual(houseNumbers("61-39", 1), [61039]);
  assert.deepEqual(houseNumbers("61-39", 4), [61039, 6139]);
  assert.deepEqual(houseNumbers("6139", 4), [6139, 61039]);
});

const street = (code, name = "Park Ave") => ({ code, name });

test("finds the side and the place of a house", () => {
  const even = spotAtHouse([block()], street("1"), "50");
  assert.equal(even.side, "left");
  near(even.along, 182, 3);
  assert.equal(spotAtHouse([block()], street("1"), "51").side, "right");
  assert.equal(spotAtHouse([block()], street("1"), "1").along, 30); // not in the crossing
  assert.equal(spotAtHouse([block()], street("2"), "1"), null);
  assert.equal(spotAtHouse([block()], street("1"), "500"), null);
  // Two streets can share a number, like Fulton St and Cadman Plz W.
  assert.equal(spotAtHouse([block()], street("1", "Fulton St"), "50"), null);
  // A service road has numbers on one side only.
  const service = block({ right: null });
  assert.equal(spotAtHouse([block(), service], street("1"), "50").block, service);
});

test("a Queens number without its dash", () => {
  const queens = block({ left: null, right: [61001, 61099] });
  const old = block({ left: null, right: [1801, 1899] });
  assert.equal(spotAtHouse([old, queens], { ...street("1"), borough: 4 }, "6139").block, queens);
  assert.equal(spotAtHouse([old, queens], { ...street("1"), borough: 1 }, "6139"), null);
  // 14-41 can also be read as 140-41, but what the person typed counts first.
  const far = block({ left: null, right: [139023, 141099] });
  const typed = block({ left: null, right: [14001, 20099] });
  assert.equal(spotAtHouse([far, typed], { ...street("1"), borough: 4 }, "14-41").block, typed);
  // One tile has both kinds of number, so 6139 seems to fit there too.
  const entry = { borough: 4, tiles: [["mixed", 1801, 60099], ["right", 61001, 61099], ["far", 1, 99]] };
  assert.deepEqual(tilesOf(entry, "6139"), ["mixed", "right"]);
  assert.deepEqual(tilesOf(entry, "120"), ["far"]); // close enough to 99
});

test("knows left from right, and east from west", () => {
  assert.equal(sideName(block(), "left"), "west");
  assert.equal(sideName(block(), "right"), "east");
  const curb = curbPoint(block(), "right", 100);
  assert.ok(curb[0] > -74);
  const back = project(curb, block());
  near(back.along, 100);
  near(back.distance, 20);
  assert.equal(back.side, "right");
  assert.equal(nearestSpot([block({ line: [[-74.1, 40.7], [-74.1, 40.701]] }), block()], curb).block.line[0][0], -74);
});

test("measures the distance to a hydrant on the same side only", () => {
  const spot = { block: block(), side: "right", along: 100 };
  const hydrants = [140, 90].map((along) => curbPoint(block(), "right", along));
  hydrants.push(curbPoint(block(), "left", 100));
  assert.deepEqual(hydrantsNear(spot, hydrants).map((h) => Math.round(h.feet)), [10, 40]);
});

test("follows the arrows of the signs", () => {
  const words = [{ kind: "standing", text: "A" }, { kind: "parking", text: "B" }];
  // Rule 0 counts from 50 to 150 feet, and rule 1 after that.
  const signs = [[0, "right", 50, 1], [0, "right", 150, -1], [1, "right", 150, 1], [1, "left", 10, 2]];
  const at = (along) => signsAt({ block: block({ signs }), side: "right", along }, words).map((s) => s.text);
  assert.deepEqual(at(20), []);
  assert.deepEqual(at(100), ["A"]);
  assert.deepEqual(at(200), ["B"]);
  assert.deepEqual(signsAt({ block: block({ signs: [[0, "right", 50, 0]] }), side: "right", along: 20 }, words).length, 1);
});

test("a pole with the same sign twice, one arrow each way", () => {
  const signs = [[0, "right", 150, 1], [0, "right", 150, -1]];
  const at = (along) => signsAt({ block: block({ signs }), side: "right", along }, [{ text: "A" }]).length;
  assert.deepEqual([at(50), at(250)], [1, 1]);
});

test("knows when a sign is in effect", () => {
  const sign = (days, start, end, school = false) => ({ times: [{ days, start: start * 60, end: end * 60, school }] });
  const state = (s, when = WEDNESDAY) => stateOf(s, when).state;
  assert.equal(state({ times: null }), "unknown");
  assert.equal(state(sign([2], 11, 12)), "now");
  assert.deepEqual(stateOf(sign([2], 3, 11), WEDNESDAY), { state: "over", ended: 660 });
  assert.equal(state(sign([3], 11, 12)), "no");
  assert.deepEqual(stateOf(sign([2], 16, 19), WEDNESDAY), { state: "later", from: 960 });
  assert.deepEqual(stateOf(sign([0, 1, 2, 3, 4, 5, 6], 0, 24), WEDNESDAY), { state: "now", until: 0, school: false });
  assert.deepEqual(stateOf(sign([2], 8, 24), WEDNESDAY), { state: "now", until: 1440, school: false });
});

test("a sign can go on after midnight", () => {
  const tuesdayNight = { times: [{ days: [1], start: 22 * 60, end: 5 * 60, school: false }] };
  const at = (weekday, hour) => stateOf(tuesdayNight, { weekday, minutes: hour * 60 }).state;
  assert.equal(at(1, 23), "now");
  assert.equal(at(2, 4), "now");
  assert.equal(at(2, 5), "no");
  assert.equal(at(2, 23), "no");
});

test("a sign that starts in the coming night", () => {
  const thursday = { kind: "cleaning", times: [{ days: [3], start: 0, end: 180, school: false }] };
  assert.deepEqual(stateOf(thursday, { ...WEDNESDAY, minutes: 23 * 60 + 30 }), { state: "later", from: 1440 });
  assert.equal(stateOf(thursday, { ...WEDNESDAY, minutes: 22 * 60 }).state, "later");
  assert.equal(stateOf(thursday, { ...WEDNESDAY, minutes: 17 * 60 }).state, "no");
  // A holiday ends at midnight.
  const holidayNight = { ...WEDNESDAY, minutes: 23 * 60, holiday: "Christmas Day" };
  assert.equal(stateOf(thursday, holidayNight).state, "later");
});

test("school days can be in summer, but not in the weekend", () => {
  const school = { times: [{ days: [0, 1, 2, 3, 4, 5, 6], start: 420, end: 960, school: true }] };
  assert.equal(stateOf(school, WEDNESDAY).state, "now");
  assert.equal(stateOf(school, { ...WEDNESDAY, weekday: 5 }).state, "no");
});

test("knows the six big holidays", () => {
  assert.equal(holiday(1, 1, 4), "New Year's Day");
  assert.equal(holiday(7, 5, 0), "Independence Day"); // July 4, 2027 is a Sunday
  assert.equal(holiday(7, 5, 1), "");
  assert.equal(holiday(12, 24, 4), "Christmas Day"); // December 25, 2027 is a Saturday
  assert.equal(holiday(12, 24, 3), "");
  assert.equal(holiday(12, 31, 4), "New Year's Day"); // January 1, 2028 is a Saturday
  assert.equal(holiday(5, 31, 0), "Memorial Day");
  assert.equal(holiday(5, 24, 0), "");
  assert.equal(holiday(9, 7, 0), "Labor Day");
  assert.equal(holiday(11, 26, 3), "Thanksgiving");
  assert.equal(holiday(11, 29, 3), "");
  assert.equal(holiday(10, 7, 2), "");
});

test("only signs that count every day stay on for a holiday", () => {
  const when = { ...WEDNESDAY, holiday: "Christmas Day" };
  const sign = (days, kind = "standing", school = false) => ({ kind, times: [{ days, start: 0, end: 1440, school }] });
  const everyDay = [0, 1, 2, 3, 4, 5, 6];
  assert.equal(stateOf(sign(everyDay), when).state, "now");
  assert.equal(stateOf(sign([0, 1, 2, 3, 4]), when).state, "holiday");
  assert.equal(stateOf(sign(everyDay, "standing", true), when).state, "holiday");
  assert.equal(stateOf(sign(everyDay, "meter"), when).state, "holiday");
  assert.equal(stateOf(sign(everyDay, "limit"), when).state, "now");
  assert.equal(stateOf(sign([1], "permitted"), when).state, "no"); // no parking on the other days
});

test("a rule usually ends at the next pole", () => {
  const words = [{ text: "meter" }, { text: "bus" }];
  // Meters from 40 to 200 feet, then a bus stop. We stand at 100 feet.
  const signs = [[0, "right", 40, 2], [0, "right", 200, 2], [1, "right", 204, 2], [1, "right", 300, 2]];
  const at = (along) => signsAt({ block: block({ signs }), side: "right", along }, words)
    .map((sign) => [sign.text, sign.close]);
  assert.deepEqual(at(100), [["meter", true], ["bus", true]]); // the same pole
  assert.deepEqual(at(20), [["meter", true], ["bus", false]]);
});

test("adds up the tickets", () => {
  const tickets = [0, 2 * 24 + 11, 5, 0, 3 * 24 + 11, 2, 4, 2 * 24 + 11, 1];
  const result = ticketsOn(block({ tickets }), 2);
  assert.equal(result.total, 8);
  assert.equal(result.hours[11], 6);
  assert.deepEqual(result.reasons, [[0, 7], [4, 1]]);
});

test("gives the short answer", () => {
  const answer = (signs, feet = null) => verdict(signs, feet, 15 * 60).title;
  const at4 = (kind) => ({ kind, state: "later", from: 16 * 60, close: true });
  const now = (kind, close = true) => ({ kind, state: "now", close });
  const off = { kind: "standing", state: "no", close: true };
  assert.equal(answer([now("standing"), now("meter")], 14), "Don't park here now");
  assert.equal(answer([now("cleaning"), now("meter")]), "Street cleaning now");
  assert.equal(answer([now("meter")], 14), "A hydrant may be too close");
  assert.equal(answer([now("meter")], 20), "Check the hydrant distance");
  assert.equal(answer([]), "No signs in the city's list");
  assert.equal(answer([now("meter"), { kind: "standing", state: "unknown" }]), "Read the signs first");
  assert.equal(answer([now("parking"), now("truck")]), "Only stop to load or unload");
  assert.equal(answer([now("parking"), now("standing")]), "Don't park here now");
  assert.equal(answer([now("truck")]), "Only for some vehicles now");
  assert.equal(answer([now("meter"), now("bus", false)]), "Check the other signs on this block");
  assert.equal(answer([now("meter")]), "Pay the meter");
  assert.equal(answer([now("meter", false), off]), "Look for a meter");
  assert.equal(answer([now("limit")]), "Watch the time limit");
  assert.equal(answer([now("bus")]), "Don't park here now");
  assert.equal(answer([now("stopping")]), "Don't park here now");
  assert.equal(answer([{ kind: "permitted", state: "no", close: true }]), "Read the signs first");
  assert.equal(answer([now("meter"), at4("standing")]), "A rule starts within an hour");
  assert.equal(answer([now("limit"), { ...at4("standing"), from: 17 * 60 }]), "Watch the time limit");
  assert.equal(answer([off]), "No rule found against it");
});
