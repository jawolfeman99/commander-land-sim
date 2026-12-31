#!/usr/bin/env python3
"""
Your hand is missing a color: keep or mulligan?

Monte Carlo goldfish sim for a 99-card two-color Commander deck. It uses the
mana curve episode's deck and play rules (../curve/curve.py) with real
colored mana added (colorsim.py in this folder). Same table rules as every
earlier video: London mulligan, first mulligan free, everyone draws on
turn 1. Games run 12 turns.

You are dealt a specific opening seven and the sim plays it out twice, many
times over: once kept, once after taking the mulligan.

The default deck is green-blue (Simic): 36 lands (15 Forest, 15 Island,
6 that make both), 8 ramp, 10 draw, the typical curve (average 3.2) and a
4-mana commander that costs one green and one blue. Ramp is green, draw is
blue. The default hand is three Forests and four random nonland cards. The
random cards never include something that would fix the missing color by
itself (a 2-mana rock, Rampant Growth, Cultivate): name those with --cards.

    python3 missingcolor.py hand                       # 3 Forest + 4 random
    python3 missingcolor.py hand --lands U U U         # 3 Island + 4 random
    python3 missingcolor.py hand --lands G G G G       # 4 Forest + 3 random
    python3 missingcolor.py hand --cards on on off off # 2 cards you can cast, 2 you can't
    python3 missingcolor.py hand --cards rock          # ... with an Arcane Signet
    python3 missingcolor.py hand --cards growth        # ... with Rampant Growth
    python3 missingcolor.py hand --cards 2G 3U         # a green 2-drop and a blue 3-drop
    python3 missingcolor.py hand --duals 0             # deck has no lands that make both
    python3 missingcolor.py hand --already-mulled      # free mulligan used up

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "curve"))
from curve import Tally, avg_mv  # noqa: E402
from colorsim import (COST, FIX_RAMP, SPELL, TURNS, is_land, make_deck,  # noqa: E402
                      mulligan, play)


class ColorTally(Tally):
    """The curve episode's tally plus color stats."""

    def game(self, r, mulls):
        super().game(r, mulls)
        a = self.add
        a("cmdr_by_t4", r["cmdr_turn"] <= 4)
        a("cmdr_by_t5", r["cmdr_turn"] <= 5)
        a("cmdr_by_t6", r["cmdr_turn"] <= 6)
        a("colors_turn", r["colors_turn"])
        for T in (1, 2, 3, 4, 5, 6, 8):
            a(f"colors_by_t{T}", r["colors_turn"] <= T)
        for T in (2, 3, 4, 6):
            # "color_stuck", not "stuck": curve.Tally already uses stuck_t4 for
            # "2 lands or fewer on turn 4", and the two used to add up.
            a(f"color_stuck_t{T}", r["stuck"][T - 1])
        a("idle_t2_t8", sum(r["idle"][1:8]))
        for T in (3, 4, 5):
            a(f"spent_t1_t{T}", r["spent"][T - 1])


def parse_card(tok):
    """A card you name: on, off, rock, sol, growth, cultivate, draw2, engine...
    or a mana value with its pips, like 2G, 4UU or 3GU."""
    if tok in ("on", "off"):
        return tok
    if tok in COST:
        return tok
    m = re.fullmatch(r"(\d+)([WUBRG]*)", tok)
    if m:
        return (SPELL, int(m.group(1)), m.group(2))
    raise ValueError(f"unknown card {tok!r}")


def deal(deck, rng, lands=("G", "G", "G"), cards=None, size=7):
    """Deal the lands you name, the cards you name, then random nonland cards
    (no fixers) up to `size`. Returns (hand, shuffled library)."""
    pool = list(deck)
    hand = []
    have = set("".join(lands))

    def castable(c):
        return all(p in have for p in c[2])

    def take(pred, what):
        idx = [i for i, c in enumerate(pool) if pred(c)]
        if not idx:
            raise ValueError(f"the deck has no {what} left")
        hand.append(pool.pop(rng.choice(idx)))

    for col in lands:
        take(lambda c, col=col: is_land(c) and c[2] == col, f"{col} land")
    fill = lambda c: not is_land(c) and c[0] not in FIX_RAMP  # noqa: E731
    for tok in cards or []:
        if tok == "on":
            take(lambda c: fill(c) and castable(c), "card you can cast")
        elif tok == "off":
            take(lambda c: fill(c) and not castable(c), "card you can't cast")
        elif isinstance(tok, str):
            take(lambda c, k=tok: c[0] == k, tok)
        else:
            if tok not in pool:
                # Not in this deck: it replaces a random spell, so the deck
                # stays 99 cards.
                pool[rng.choice([i for i, x in enumerate(pool) if x[0] == SPELL])] = tok
            take(lambda c, x=tok: c == x, str(tok))
    while len(hand) < size:
        take(fill, "nonland card")
    rng.shuffle(pool)
    return hand, pool


def hand_test(lands=("G", "G", "G"), cards=None, deck_lands=36, ramp=8, draw=10,
              avg=None, commander=4, colors="GU", duals=6, split=None,
              games=20000, seed=1, already_mulled=False, turns=TURNS,
              cmdr_colors=None, partner=None, **color_kw):
    """Keep this hand, or mulligan it? Same seed, same deck, both ways.

    cmdr_colors and partner (added for the deck simulator): your
    commander's own colors (left out: every deck color) and a second
    commander, (its mana value, its colors); see colorsim.play."""
    lands = ["" if col == "C" else col for col in lands]     # C: a colorless land
    rng = random.Random(seed)
    search = random.Random(seed + 7919)     # which basic a land search finds
    deck = make_deck(deck_lands, ramp, draw, avg, colors=colors, duals=duals,
                     split=split, **color_kw)
    keep, mull = ColorTally(turns, commander), ColorTally(turns, commander)
    start = 2 if already_mulled else 1
    kw = dict(cmdr_colors=colors if cmdr_colors is None else cmdr_colors,
              deck_colors=colors, turns=turns, search_rng=search, partner=partner)
    for _ in range(games):
        h, lib = deal(deck, rng, lands, cards)
        keep.game(play(h, lib, commander, **kw), 0)
        h, lib, m = mulligan(deck, rng, start)
        mull.game(play(h, lib, commander, **kw), m)
    return {"deck_avg": round(avg_mv([c[:2] for c in deck]), 3), "deck_lands": deck_lands,
            "ramp": ramp, "draw": draw, "commander": commander, "colors": colors,
            "duals": duals, "pairs": color_kw.get("pairs", 0),
            "colorless": color_kw.get("colorless", 0), "already_mulled": already_mulled, "games": games,
            "keep": keep.result(), "mulligan": mull.result()}


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
        ("Commander out by turn 6", "cmdr_by_t6", "{:.1%}"),
        ("Both colors by turn 3", "colors_by_t3", "{:.1%}"),
        ("Both colors by turn 4", "colors_by_t4", "{:.1%}"),
        ("Both colors by turn 6", "colors_by_t6", "{:.1%}"),
        ("Cards stuck (wrong color), T4", "color_stuck_t4", "{:.2f}"),
        ("Mana on spells, turns 1-4", "spent_t1_t4", "{:.1f}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Mana on spells, turns 1-12", "spent_t1_t12", "{:.1f}"),
        ("Spells cast, turns 1-8", "cast_t1_t8", "{:.1f}"),
        ("Turns 2-8 with nothing cast", "idle_t2_t8", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    h = sub.add_parser("hand", help="keep or mulligan one opening seven")
    h.add_argument("--lands", nargs="*", default=["G", "G", "G"],
                   help="the lands in your hand by color: G G G is three Forests, "
                        "GU a land that makes both, C a land that only makes colorless "
                        "(default G G G)")
    h.add_argument("--cards", nargs="*", default=None,
                   help="nonland cards you name: on (a random card you can cast with "
                        "these lands), off (one you can't), rock, sol, growth, cultivate, "
                        "draw2, engine..., or a mana value with pips like 2G or 4UU. "
                        "The rest are random nonland cards (never a rock or land search)")
    h.add_argument("--already-mulled", action="store_true",
                   help="free mulligan used: mulliganing goes to 6 cards")
    h.add_argument("--colors", default="GU", help="the deck's colors (default GU)")
    h.add_argument("--duals", type=int, default=6,
                   help="lands in the deck that make every color (default 6)")
    h.add_argument("--pairs", type=int, default=0,
                   help="lands in the deck that make two of your colors (default 0)")
    h.add_argument("--colorless", type=int, default=0,
                   help="lands in the deck that only make colorless mana (default 0)")
    h.add_argument("--split", type=float, nargs="+", default=None,
                   help="weight of each color, e.g. 2 1 for a deck that's mostly the "
                        "first color (default even)")
    h.add_argument("--deck-lands", type=int, default=36)
    h.add_argument("--ramp", type=int, default=8)
    h.add_argument("--draw", type=int, default=10)
    h.add_argument("--avg", type=float, default=None,
                   help="deck's average nonland mana value (default: the typical curve)")
    h.add_argument("--commander", type=int, default=4)
    h.add_argument("--games", type=int, default=20000)
    h.add_argument("--seed", type=int, default=1)
    h.add_argument("--json", action="store_true")
    a = ap.parse_args()
    cards = [parse_card(t) for t in a.cards] if a.cards else None
    r = hand_test(a.lands, cards, a.deck_lands, a.ramp, a.draw, a.avg, a.commander,
                  a.colors, a.duals, a.split, a.games, a.seed, a.already_mulled,
                  pairs=a.pairs, colorless=a.colorless)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    k, m = r["keep"], r["mulligan"]
    named = a.cards or []
    rest = 7 - len(a.lands) - len(named)
    print("Hand: " + " ".join(a.lands) + "".join(f" + {c}" for c in named)
          + (f" + {rest} random" if rest > 0 else ""))
    print(f"Deck: {a.colors}, {a.deck_lands} lands ({a.duals} make every color"
          + (f", {a.pairs} make two" if a.pairs else "")
          + (f", {a.colorless} make colorless" if a.colorless else "") + f"), {a.ramp} ramp, "
          f"{a.draw} draw, average mana value {r['deck_avg']:.2f}, {a.commander}-mana commander. "
          f"{a.games:,} games each way." + (" Free mulligan used." if a.already_mulled else ""))
    print(f"\n{'':32}{'Keep':>8}{'Mulligan':>10}")
    for label, key, fmt in ROWS:
        print(f"{label:32}{fmt.format(k[key]):>8}{fmt.format(m[key]):>10}")
    d = k["spent_t1_t8"] - m["spent_t1_t8"]
    verdict = "KEEP" if d > 0.3 else "MULLIGAN" if d < -0.3 else "COIN FLIP"
    print(f"\nVerdict: {verdict} (mana on spells turns 1-8, {d:+.1f} for keeping)")
