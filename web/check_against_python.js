#!/usr/bin/env node
/*
 * Checks that the web page's sim (sim.js) plays the same games as the
 * Python: same deck, same seed, same numbers.
 *   - Test a deck:  web/websim.py (curve/curve.py, colors/fixing.py played by
 *                   missing-color/colorsim.py), and the episode scripts
 *                   curve-shape/shape.py, colors/fixing.py, bonus-03-mdfc/mdfc.py
 *                   and bonus-02-fast-mana/fastmana.py themselves
 *   - Test a hand:  five-lands/fivelands.py, and missing-color/missingcolor.py
 *                   for hands with colors, web/websim.py and fastmana.py for
 *                   hands with MDFCs, Moxes and rituals
 *
 *     node web/check_against_python.js          # from the repo's top folder
 *
 * Needs Node and Python 3. Exits with an error if any number differs.
 */
"use strict";
const { execFile } = require("child_process");
const os = require("os");
const path = require("path");
const sim = require("./sim.js");

const WEBSIM = path.join(__dirname, "websim.py");

// Runs a Python script and reads its JSON. As many at a time as you have cores.
const waiting = [];
let running = 0;
function next() {
  while (waiting.length && running < Math.max(1, os.cpus().length)) {
    const { args, resolve, reject } = waiting.shift();
    running++;
    execFile("python3", args, { encoding: "utf8", maxBuffer: 1 << 26 }, (err, stdout) => {
      running--;
      next();
      if (err) reject(err); else resolve(JSON.parse(stdout));
    });
  }
}
function python(args) {
  return new Promise((resolve, reject) => { waiting.push({ args, resolve, reject }); next(); });
}

// The options for MDFCs, Moxes and rituals.
function extras(d) {
  const out = [];
  if (d.mdfcs) out.push("--mdfcs", String(d.mdfcs));
  if (d.mdfcMv) out.push("--mdfc-mv", String(d.mdfcMv));
  if (d.mdfcUntapped) out.push("--mdfc-untapped");
  if (d.fast) out.push("--fast", ...Object.keys(d.fast).flatMap((k) => new Array(d.fast[k]).fill(k)));
  return out;
}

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
  // two-color duals and pips
  { lands: 36, ramp: 8, draw: 10, commander: 5, avg: null, colors: "GUR", duals: 1, twoColor: 9 },
  { lands: 36, ramp: 8, draw: 10, commander: 5, avg: null, colors: "GUR", duals: 1, twoColor: 9, tapped: 4, pips: "CC" },
  { lands: 37, ramp: 10, draw: 9, commander: 4, avg: 3.3, colors: "GURW", duals: 2, twoColor: 7, tapped: 11, fetches: 3, pips: "single" },
  { lands: 38, ramp: 16, draw: 10, commander: 9, avg: null, colors: "WUBRG", duals: 3, twoColor: 14, tapped: 5, pips: "CCC" },
  { lands: 36, ramp: 8, draw: 10, commander: 3, avg: null, colors: "RB", duals: 1, twoColor: 6, tapped: 3, pips: "CCC" },
  { lands: 35, ramp: 6, draw: 8, commander: 4, avg: null, colors: "R", tapped: 4, pips: "CCC" },
  // a curve by mana value, cast with the curve shape video's rule
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, byCost: [6, 9, 6, 0, 9, 8, 7, 0] },
  { lands: 38, ramp: 14, draw: 12, commander: 6, avg: null, byCost: [2, 4, 6, 8, 6, 2, 4, 3] },
  { lands: 36, ramp: 8, draw: 10, commander: 5, avg: null, byCost: [15, 0, 0, 0, 0, 0, 0, 30] },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, byCost: [6, 9, 6, 0, 9, 8, 7, 0], tapped: 6, fetches: 4 },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, byCost: [6, 9, 6, 0, 9, 8, 7, 0], fit: "biggest" },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: 3.2, fit: "best" },
  // and both together
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, byCost: [6, 9, 6, 0, 9, 8, 7, 0], colors: "GUR", duals: 1, twoColor: 9, tapped: 3 },
  { lands: 37, ramp: 10, draw: 12, commander: 5, avg: null, byCost: [8, 10, 9, 6, 4, 2, 1, 0], colors: "WUBRG", duals: 4, twoColor: 10, tapped: 6, fetches: 4, pips: "CCC" },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "G", fit: "best", pips: "CC" },
  // colorless lands
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "GUR", duals: 1, twoColor: 6, colorless: 4 },
  { lands: 37, ramp: 10, draw: 10, commander: 5, avg: 3.2, colors: "GURW", duals: 2, twoColor: 8, tapped: 12, fetches: 4, colorless: 6, pips: "CC" },
  { lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "B", colorless: 8, pips: "CCC", byCost: [6, 9, 6, 0, 9, 8, 7, 0] },
  // MDFCs
  { lands: 32, ramp: 8, draw: 10, commander: 4, avg: null, mdfcs: 4 },
  { lands: 28, ramp: 10, draw: 10, commander: 5, avg: 3.3, mdfcs: 10, mdfcMv: 5, mdfcUntapped: true, tapped: 6, fetches: 3 },
  { lands: 30, ramp: 8, draw: 10, commander: 4, avg: null, mdfcs: 8, mdfcMv: 7, tapped: 8, byCost: [6, 9, 6, 0, 9, 7, 6, 0] },
  // Moxes and rituals
  { lands: 32, ramp: 8, draw: 10, commander: 4, avg: null, fast: { mox: 1, chrome: 1, diamond: 1, amber: 1 } },
  { lands: 33, ramp: 8, draw: 10, commander: 6, avg: 2.8, fast: { petal: 1, ritual: 4, song: 2 }, tapped: 5, fetches: 4 },
  { lands: 30, ramp: 14, draw: 12, commander: 3, avg: null, fast: { diamond: 6, amber: 6, ritual: 6 }, fit: "best" },
  // everything at once
  { lands: 31, ramp: 9, draw: 11, commander: 5, avg: null, mdfcs: 5, mdfcMv: 2, tapped: 4, fetches: 5, byCost: [5, 6, 6, 5, 5, 4, 2, 2],
    fast: { mox: 1, chrome: 2, amber: 1, petal: 1, ritual: 2, song: 1 } },
];
const GAMES = 2000;

(async () => {
let bad = 0;
const deckRuns = decks.map((d) => {
  const args = [WEBSIM, "deck", "--json", "--games", String(GAMES), "--seed", "1",
    "--lands", String(d.lands), "--ramp", String(d.ramp), "--draw", String(d.draw),
    "--commander", String(d.commander), "--tapped", String(d.tapped || 0),
    "--fetches", String(d.fetches || 0), "--duals", String(d.duals || 0)];
  if (d.colors) args.push("--colors", d.colors);
  if (d.avg != null) args.push("--avg", String(d.avg));
  if (d.twoColor) args.push("--two-color", String(d.twoColor));
  if (d.pips) args.push("--pips", d.pips);
  if (d.byCost) args.push("--curve", ...d.byCost.map(String));
  if (d.fit) args.push("--fit", d.fit);
  if (d.colorless) args.push("--colorless", String(d.colorless));
  args.push(...extras(d));
  return python(args);
});
for (const [i, d] of decks.entries()) {
  const py = await deckRuns[i];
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

// The episodes' own scripts, for decks they can play: same numbers again.
const episode = (dir, file, args) =>
  python([path.join(__dirname, "..", dir, file), ...args, "--json", "--games", String(GAMES), "--seed", "1"]);
function report(label, diffs) {
  if (diffs.length) { bad++; console.log(`DIFFERENT ${label}\n  ` + diffs.slice(0, 10).join("\n  ")); }
  else console.log(`same      ${label}`);
}
const shapes = [[4, [6, 9, 6, 0, 9, 8, 7, 0]], [6, [5, 11, 12, 9, 5, 2, 1, 0]]];
for (const [commander, byCost] of shapes) {
  const [a] = await episode("curve-shape", "shape.py", ["deck", "--curve", ...byCost.map(String), "--commander", String(commander)]);
  const b = sim.deckTest({ lands: 36, ramp: 8, draw: 10, commander, byCost, games: GAMES, seed: 1 });
  const want = { cmdr_turn: a.cmdr_turn, no_spell_t1_t4: a.slow, avg: a.deck_avg };
  for (const T of [6, 8, 10, 12]) {
    want["spent_t1_t" + T] = a["spent_" + T]; want["cast_t1_t" + T] = a["cast_" + T]; want["wasted_t1_t" + T] = a["unused_" + T];
  }
  report(`shape.py ${byCost.join(" ")}, ${commander}-mana commander`, compare(want, b, "", []));
}
const bases = [["GU", 8, 0, "normal"], ["GUR", 6, 3, "normal"], ["GURW", 0, 12, "CC"], ["WUBRG", 12, 0, "CCC"]];
for (const [colors, duals, tapped, pips] of bases) {
  const a = await episode("colors", "fixing.py", ["deck", "--colors", colors, "--duals", String(duals), "--tapped-duals", String(tapped), "--pips", pips]);
  const b = sim.deckTest({ lands: 36, ramp: 8, draw: 10, commander: 5, colors, duals: 1, twoColor: duals + tapped, tapped, pips, games: GAMES, seed: 1 });
  const want = {};
  for (const k of Object.keys(a)) if (/^(spent|cast|cmdr|colors_by|missed|mulls|avg|wasted|drawn)/.test(k) && b[k] != null) want[k] = a[k];
  report(`fixing.py ${colors}, ${duals} duals, ${tapped} tapped duals, ${pips} (${Object.keys(want).length} numbers)`, compare(want, b, "", []));
}

const mdfcs = [[32, 4, 3, false], [30, 6, 7, true]];
for (const [lands, n, mv, untapped] of mdfcs) {
  const a = (await episode("bonus-03-mdfc", "mdfc.py", ["deck", "--lands", String(lands), "--mdfcs", String(n), "--mv", String(mv)]
    .concat(untapped ? ["--untapped"] : [])))["This deck"];
  const b = sim.deckTest({ lands, ramp: 8, draw: 10, commander: 4, mdfcs: n, mdfcMv: mv, mdfcUntapped: untapped, games: GAMES, seed: 1 });
  const want = {};
  for (const k of Object.keys(a)) if (/^(spent|cast|cmdr|mdfc_|missed_t1_t6|mulls|empty|wasted)/.test(k)) want[k] = a[k];
  report(`mdfc.py ${lands} lands + ${n} MDFCs (${Object.keys(want).length} numbers)`, compare(want, b, "", []));
}
const packages = [[4, { chrome: 1, diamond: 1, amber: 1, mox: 1 }], [2, { petal: 1, ritual: 2, song: 1 }]];
for (const [cut, fast] of packages) {
  // same order as the page's deck
  const add = sim.FAST.flatMap((k) => new Array(fast[k] || 0).fill(k));
  const a = (await episode("bonus-02-fast-mana", "fastmana.py", ["deck", "--cut-lands", String(cut), "--add", ...add]))["With them"];
  const b = sim.deckTest({ lands: 36 - cut, ramp: 8, draw: 10, commander: 4, fast, games: GAMES, seed: 1 });
  const want = {};
  for (const k of Object.keys(a)) if (/^(spent|cast|cmdr_turn|mox_played|rituals|missed|mulls|empty|wasted)/.test(k)) want[k] = a[k];
  report(`fastmana.py ${add.join(" ")} for ${cut} lands (${Object.keys(want).length} numbers)`, compare(want, b, "", []));
}

// Hands with MDFCs, Moxes or rituals: websim.py, and fastmana.py for its own.
const fastHands = [
  { handLands: 2, cards: ["ritual"], episode: true },
  { handLands: 1, cards: ["mox"], alreadyMulled: true, episode: true },
  { handLands: 2, cards: ["mdfc", "chrome", "3"], fast: { ritual: 2 } },
  { handLands: 1, cards: ["mdfc", "mdfc", "rock"], mdfcs: 6, mdfcMv: 4, mdfcUntapped: true, lands: 31, avg: 3.1 },
  { handLands: 3, cards: ["song", "petal", "9"], mdfcs: 3, commander: 6 },
];
for (const h of fastHands) {
  const d = Object.assign({ lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, games: 1500, seed: 1 }, h);
  const args = ["hand", "--json", "--lands", String(d.handLands), "--cards", ...d.cards, "--deck-lands", String(d.lands),
    "--commander", String(d.commander), "--games", String(d.games), "--seed", "1"].concat(d.alreadyMulled ? ["--already-mulled"] : []);
  const js = sim.fullHandTest(d), label = `hand ${d.handLands} lands + ${d.cards.join(" ")}`;
  const a = await python([WEBSIM, ...args, ...(d.avg != null ? ["--avg", String(d.avg)] : []), ...extras(d)]);
  report(`${label}  (keep ${js.keep.spent_t1_t8.toFixed(2)} vs mull ${js.mulligan.spent_t1_t8.toFixed(2)})`, compare(a, js, "", []));
  if (!h.episode) continue;
  const f = await python([path.join(__dirname, "..", "bonus-02-fast-mana", "fastmana.py"), ...args]), want = {};
  for (const side of ["keep", "mulligan"]) {
    want[side] = {};
    for (const k of Object.keys(f[side])) if (/^(spent|cast|cmdr_turn|mox|rituals|missed|mulls|empty)/.test(k)) want[side][k] = f[side][k];
  }
  report(`${label}, fastmana.py`, compare(want, js, "", []));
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
const handDeck = (h) => Object.assign({ lands: 36, ramp: 8, draw: 10, commander: 4, avg: null,
    alreadyMulled: false, games: HAND_GAMES, seed: 1 }, h);
const handRuns = hands.map((h) => {
  const d = handDeck(h);
  const args = [FIVE, "hand", "--json", "--games", String(d.games), "--seed", "1",
    "--lands", String(d.handLands), "--deck-lands", String(d.lands), "--ramp", String(d.ramp),
    "--draw", String(d.draw), "--commander", String(d.commander)];
  if (d.cards.length) args.push("--cards", ...d.cards);
  if (d.avg != null) args.push("--avg", String(d.avg));
  if (d.alreadyMulled) args.push("--already-mulled");
  return python(args);
});
for (const [i, h] of hands.entries()) {
  const d = handDeck(h), py = await handRuns[i];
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
  { handColors: ["G", "GR", "RU"], cards: ["on"], colors: "GRU", duals: 1, twoColor: 9, commander: 5 },
  { handColors: ["WU", "WU"], cards: ["rock", "off"], colors: "WUBRG", duals: 3, twoColor: 14, lands: 38, commander: 5 },
  { handColors: ["G", "C", "U"], cards: ["on"], duals: 4, colorless: 5 },
  { handColors: ["G", "GR"], cards: [], colors: "GRU", duals: 1, twoColor: 6, colorless: 3 },
];
const COLOR_GAMES = 1000;
const colorDeck = (h) => Object.assign({ lands: 36, ramp: 8, draw: 10, commander: 4, avg: null, colors: "GU",
    duals: 6, alreadyMulled: false, games: COLOR_GAMES, seed: 1 }, h);
const colorRuns = colorHands.map((h) => {
  const d = colorDeck(h);
  const args = [MISSING, "hand", "--json", "--games", String(d.games), "--seed", "1",
    "--lands", ...d.handColors, "--deck-lands", String(d.lands), "--ramp", String(d.ramp),
    "--draw", String(d.draw), "--commander", String(d.commander), "--colors", d.colors,
    "--duals", String(d.duals), "--pairs", String(d.twoColor || 0), "--colorless", String(d.colorless || 0)];
  if (d.cards.length) args.push("--cards", ...d.cards);
  if (d.avg != null) args.push("--avg", String(d.avg));
  if (d.alreadyMulled) args.push("--already-mulled");
  return python(args);
});
for (const [i, h] of colorHands.entries()) {
  const d = colorDeck(h), py = await colorRuns[i];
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

const episodes = shapes.length + bases.length + mdfcs.length + packages.length;
const total = decks.length + episodes + fastHands.length + hands.length + colorHands.length;
if (bad) {
  console.log(`\n${bad} of ${total} tests differ.`);
  process.exit(1);
}
console.log(`\nAll ${decks.length} decks, ${episodes} episode decks, ${hands.length + fastHands.length} hands and ${colorHands.length} color hands match the Python sims exactly.`);
})().catch((err) => { console.error(err.message); process.exit(1); });
