#!/usr/bin/env node
/*
 * Checks that the web page's sim (sim.js) plays the same games as the
 * Python: same deck, same seed, same numbers.
 *   - Test a deck:  web/websim.py (curve/curve.py, missing-color/colorsim.py)
 *   - Test a hand:  five-lands/fivelands.py, and missing-color/missingcolor.py
 *                   for hands with colors
 *
 *     node web/check_against_python.js          # from the repo's top folder
 *
 * Needs Node and Python 3. Exits with an error if any number differs.
 */
"use strict";
const { execFileSync } = require("child_process");
const path = require("path");
const sim = require("./sim.js");

const WEBSIM = path.join(__dirname, "websim.py");

function compare(py, js, prefix, diffs) {
  for (const k of Object.keys(py)) {
    const a = py[k], b = js[k];
    if (Array.isArray(a)) {
      a.forEach((x, i) => { if (Math.abs(x - b[i]) > 1e-9) diffs.push(`${prefix}${k}[${i}]: python ${x}, js ${b[i]}`); });
    } else if (typeof a === "number") {
      if (!(Math.abs(a - b) < 1e-9)) diffs.push(`${prefix}${k}: python ${a}, js ${b}`);
    } else if (a !== null && typeof a === "object") {
      compare(a, b || {}, prefix + k + ".", diffs);
    } else if (a !== b) diffs.push(`${prefix}${k}: python ${a}, js ${b}`);
  }
  return diffs;
}

const decks = [
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: 3.0 },
  { lands: 37, ramp: 10, draw: 10, commander: 5, avg: 3.6 },
  { lands: 33, ramp: 14, draw: 12, commander: 3, avg: 2.4 },
  { lands: 40, ramp: 4, draw: 4, commander: 7, avg: 4.2 },
  { lands: 30, ramp: 0, draw: 0, commander: 2, avg: null },
  { lands: 38, ramp: 24, draw: 24, commander: 6, avg: 2.9 },
  { lands: 35, ramp: 9, draw: 7, commander: 5, avg: 3.85 },
  // tapped lands and fetchlands, no colors
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, tapped: 8 },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, fetches: 6 },
  { lands: 38, ramp: 12, draw: 10, commander: 5, avg: 3.4, tapped: 6, fetches: 4 },
  // colors
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "G" },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "GU", duals: 6 },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "GU", duals: 0, tapped: 4 },
  { lands: 37, ramp: 10, draw: 10, commander: 4, avg: 3.2, colors: "WUB", duals: 8, tapped: 6, fetches: 3 },
  { lands: 38, ramp: 10, draw: 10, commander: 5, avg: null, colors: "WUBRG", duals: 10, tapped: 6, fetches: 4 },
];
const GAMES = 2000;

let bad = 0;
for (const d of decks) {
  const args = [WEBSIM, "deck", "--json", "--games", String(GAMES), "--seed", "1",
    "--lands", String(d.lands), "--ramp", String(d.ramp), "--draw", String(d.draw),
    "--commander", String(d.commander), "--tapped", String(d.tapped || 0),
    "--fetches", String(d.fetches || 0), "--duals", String(d.duals || 0)];
  if (d.colors) args.push("--colors", d.colors);
  if (d.avg != null) args.push("--avg", String(d.avg));
  const py = JSON.parse(execFileSync("python3", args, { encoding: "utf8" }));
  const js = sim.deckTest(Object.assign({ games: GAMES, seed: 1 }, d));
  const diffs = compare(py, js, "", []);
  const label = JSON.stringify(d);
  if (diffs.length) {
    bad++;
    console.log(`DIFFERENT ${label}\n  ` + diffs.slice(0, 10).join("\n  "));
  } else {
    console.log(`same      ${label}  (${Object.keys(py).length} numbers, commander turn ${js.cmdr_turn.toFixed(3)})`);
  }
}
// Test a hand: five-lands/fivelands.py's hand_test, kept and mulliganed.
const FIVE = path.join(__dirname, "..", "five-lands", "fivelands.py");
const hands = [
  { handLands: 5, cards: [] },
  { handLands: 2, cards: ["2", "3"] },
  { handLands: 1, cards: ["sol", "2", "3"], alreadyMulled: true },
  { handLands: 3, cards: ["4", "5", "6", "7"], lands: 38, avg: 3.4, commander: 5 },
  { handLands: 2, cards: ["rock", "growth", "cultivate", "draw2", "engine"], ramp: 12 },
  { handLands: 4, cards: ["cantrip", "draw3", "value"], draw: 0, ramp: 0 },
  { handLands: 0, cards: ["dork", "sol", "1", "2", "8", "9", "draw2"] },
  { handLands: 7, cards: [], lands: 33, commander: 2 },
];
const HAND_GAMES = 1500;
for (const h of hands) {
  const d = Object.assign({ lands: 36, ramp: 8, draw: 10, commander: 4, avg: null,
    alreadyMulled: false, games: HAND_GAMES, seed: 1 }, h);
  const args = [FIVE, "hand", "--json", "--games", String(d.games), "--seed", "1",
    "--lands", String(d.handLands), "--deck-lands", String(d.lands), "--ramp", String(d.ramp),
    "--draw", String(d.draw), "--commander", String(d.commander)];
  if (d.cards.length) args.push("--cards", ...d.cards);
  if (d.avg != null) args.push("--avg", String(d.avg));
  if (d.alreadyMulled) args.push("--already-mulled");
  const py = JSON.parse(execFileSync("python3", args, { encoding: "utf8" }));
  const js = sim.handTest(d);
  const diffs = [];
  for (const side of ["keep", "mulligan"]) {
    for (const k of Object.keys(py[side])) {
      if (Math.abs(py[side][k] - js[side][k]) > 1e-9) diffs.push(`${side}.${k}: python ${py[side][k]}, js ${js[side][k]}`);
    }
  }
  if (Math.abs(py.deck_avg - js.deck_avg) > 1e-9) diffs.push(`deck_avg ${py.deck_avg} vs ${js.deck_avg}`);
  const label = `hand ${d.handLands} lands + ${d.cards.join(" ") || "random"}` + (d.alreadyMulled ? " (mulled)" : "");
  if (diffs.length) {
    bad++;
    console.log(`DIFFERENT ${label}\n  ` + diffs.slice(0, 10).join("\n  "));
  } else {
    console.log(`same      ${label}  (${2 * Object.keys(py.keep).length} numbers, keep ${js.keep.spent_t1_t8.toFixed(2)} vs mull ${js.mulligan.spent_t1_t8.toFixed(2)})`);
  }
}

// Test a hand with colors: missing-color/missingcolor.py's hand_test.
const MISSING = path.join(__dirname, "..", "missing-color", "missingcolor.py");
const colorHands = [
  { handColors: ["G", "G", "G"], cards: [] },
  { handColors: ["G", "G", "G"], cards: ["on", "on", "off", "off"] },
  { handColors: ["U", "U", "U"], cards: ["rock"], alreadyMulled: true },
  { handColors: ["G", "GU", "U"], cards: ["2G", "4UU"], duals: 3 },
  { handColors: ["G", "G"], cards: ["growth", "sol"], colors: "GUB", duals: 8, commander: 5 },
  { handColors: ["W", "W", "W", "W"], cards: ["off"], colors: "WUBRG", duals: 10, lands: 38 },
];
const COLOR_GAMES = 1000;
for (const h of colorHands) {
  const d = Object.assign({ lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "GU",
    duals: 6, alreadyMulled: false, games: COLOR_GAMES, seed: 1 }, h);
  const args = [MISSING, "hand", "--json", "--games", String(d.games), "--seed", "1",
    "--lands", ...d.handColors, "--deck-lands", String(d.lands), "--ramp", String(d.ramp),
    "--draw", String(d.draw), "--commander", String(d.commander), "--colors", d.colors,
    "--duals", String(d.duals)];
  if (d.cards.length) args.push("--cards", ...d.cards);
  if (d.avg != null) args.push("--avg", String(d.avg));
  if (d.alreadyMulled) args.push("--already-mulled");
  const py = JSON.parse(execFileSync("python3", args, { encoding: "utf8" }));
  const js = sim.colorHandTest(d);
  const diffs = compare(py, js, "", []);
  const label = `${d.colors} hand ${d.handColors.join(" ")} + ${d.cards.join(" ") || "random"}` + (d.alreadyMulled ? " (mulled)" : "");
  if (diffs.length) {
    bad++;
    console.log(`DIFFERENT ${label}\n  ` + diffs.slice(0, 10).join("\n  "));
  } else {
    console.log(`same      ${label}  (keep ${js.keep.spent_t1_t8.toFixed(2)} vs mull ${js.mulligan.spent_t1_t8.toFixed(2)})`);
  }
}

const total = decks.length + hands.length + colorHands.length;
if (bad) {
  console.log(`\n${bad} of ${total} tests differ.`);
  process.exit(1);
}
console.log(`\nAll ${decks.length} decks, ${hands.length} hands and ${colorHands.length} color hands match the Python sims exactly.`);
