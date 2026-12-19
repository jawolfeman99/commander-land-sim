#!/usr/bin/env python3
"""
The Python behind the web page's "Test a deck" tab.

The page (web/sim.js) plays the exact same games as this script, so you can
check any number it shows:

    python3 web/websim.py deck --lands 36 --ramp 8 --draw 10 --commander 4
    python3 web/websim.py deck --tapped 8 --fetches 4
    python3 web/websim.py deck --colors WUB --duals 10 --tapped 6 --commander 5

It uses the videos' code, nothing new:
  - No colors: curve/curve.py (the mana curve video), with tapped lands from
    the tapped lands video and fetchlands from the deck thinning video.
  - Colors: missing-color/colorsim.py (the missing color video), which also
    handles tapped lands and fetchlands.
Land search takes a random basic, as in the hand videos. Same table rules as
every video: London mulligan, first mulligan free, everyone draws on turn 1,
12 turns of goldfish.

The "Test a hand" tab uses five-lands/fivelands.py (no colors) and
missing-color/missingcolor.py (colors) directly.

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
sys.path.insert(0, os.path.join(HERE, "..", "missing-color"))
import curve  # noqa: E402
import colorsim  # noqa: E402
from missingcolor import ColorTally  # noqa: E402

SEARCH_SEED = 7919      # same as the hand videos: Random(seed + 7919) picks land searches


def deck_test(lands=36, ramp=8, draw=10, avg=None, commander=4, tapped=0, fetches=0,
              colors="", duals=0, games=20000, seed=1, turns=curve.TURNS):
    rm, dm = curve.ramp_mix(ramp), curve.draw_mix(draw)
    cv = curve.curve_for(avg, lands, rm, dm) if avg is not None else None
    rng = random.Random(seed)
    search = random.Random(seed + SEARCH_SEED)
    if colors:
        deck = colorsim.color_deck(curve.build_deck(lands, rm, dm, cv), colors=colors,
                                   duals=duals, tapped=tapped, fetches=fetches)
        t = ColorTally(turns, commander)
        for _ in range(games):
            h, lib, m = colorsim.mulligan(deck, rng, 0)
            t.game(colorsim.play(h, lib, commander, cmdr_colors=colors, deck_colors=colors,
                                 turns=turns, search_rng=search), m)
        plain = [c[:2] for c in deck]
    else:
        deck = curve.build_deck(lands, rm, dm, cv, tapped=tapped, fetches=fetches)
        t = curve.Tally(turns, commander)
        for _ in range(games):
            h, lib, m = curve.mulligan(deck, rng)
            t.game(curve.play(h, lib, commander, turns, search_rng=search), m)
        plain = deck
    r = t.result()
    r.update({"lands": lands, "ramp": ramp, "draw": draw, "commander": commander,
              "tapped": tapped, "fetches": fetches, "colors": colors, "duals": duals,
              "avg": round(curve.avg_mv(plain), 3)})
    return r


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Commander out on curve", "cmdr_on_time", "{:.1%}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Spells cast, turns 1-8", "cast_t1_t8", "{:.1f}"),
        ("No spell cast in turns 1-4", "no_spell_t1_t4", "{:.1%}"),
        ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}"),
        ("Mulligans per game", "mulls", "{:.2f}")]
COLOR_ROWS = [("All your colors by turn 3", "colors_by_t3", "{:.1%}"),
              ("All your colors by turn 4", "colors_by_t4", "{:.1%}"),
              ("Cards stuck (wrong colors), T4", "color_stuck_t4", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--ramp", type=int, default=8)
    d.add_argument("--draw", type=int, default=10)
    d.add_argument("--avg", type=float, default=None,
                   help="average mana value of your nonland cards (default: the typical curve)")
    d.add_argument("--commander", type=int, default=4)
    d.add_argument("--tapped", type=int, default=0, help="lands that enter tapped")
    d.add_argument("--fetches", type=int, default=0, help="lands that are fetchlands")
    d.add_argument("--colors", default="", help="your colors, like GU or WUBRG (default: no colors)")
    d.add_argument("--duals", type=int, default=0,
                   help="with --colors: lands that make all your colors")
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = deck_test(a.lands, a.ramp, a.draw, a.avg, a.commander, a.tapped, a.fetches,
                  a.colors.upper(), a.duals, a.games, a.seed)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    print(f"Deck: {a.lands} lands ({a.tapped} tapped, {a.fetches} fetchlands"
          + (f", {a.duals} make all of {r['colors']}" if r["colors"] else "") + f"), {a.ramp} ramp, "
          f"{a.draw} draw, average mana value {r['avg']:.2f}, {a.commander}-mana commander. "
          f"{a.games:,} games.\n")
    for label, key, fmt in ROWS + (COLOR_ROWS if r["colors"] else []):
        print(f"{label:34}{fmt.format(r[key]):>8}")
