#!/usr/bin/env python3
"""
One land and a Sol Ring: keep or mulligan?

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py) and the slow hand
episode's keep-vs-mulligan test (../slow-hand/slowhand.py). Same table rules
as every earlier video: London mulligan, first mulligan free, everyone draws
on turn 1. Games run 12 turns.

You are dealt a specific opening seven and the sim plays it out twice, many
times over: once kept, once after taking the mulligan.

New here:
  --colors   a simple color rule. Sol Ring makes colorless mana; lands, other
             rocks and mana dorks make colored mana. Your commander needs
             --pips colored mana (default 2) and every other spell needs one.
             Rocks and Sol Ring need none.
  Two more stats: how often you have a second land by turn 2 and turn 3.

    python3 solring.py hand                         # 1 land + Sol Ring + 5 random
    python3 solring.py hand --colors                # ... with the color rule
    python3 solring.py hand --cards sol rock        # 1 land + Sol + a 2-mana rock
    python3 solring.py hand --lands 2               # 2 lands + Sol Ring
    python3 solring.py hand --no-sol                # 1 land, no Sol Ring
    python3 solring.py hand --already-mulled        # free mulligan used up

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
sys.path.insert(0, os.path.join(HERE, "..", "slow-hand"))
from curve import TURNS, avg_mv, play  # noqa: E402
from slowhand import SlowTally, deal, make_deck, mulligan, parse_card  # noqa: E402


class SolTally(SlowTally):
    """The slow hand tally plus: a second land by turn 2 / turn 3, and the
    commander out by turn 3."""

    def game(self, r, mulls):
        super().game(r, mulls)
        self.add("land2_t2", r["lands"][1] >= 2)
        self.add("land2_t3", r["lands"][2] >= 2)
        self.add("land3_t4", r["lands"][3] >= 3)
        self.add("cmdr_by_t3", r["cmdr_turn"] <= 3)
        self.add("one_land_t4", r["lands"][3] <= 1)


def hand_test(lands=1, cards=None, deck_lands=36, ramp=8, draw=10, avg=None,
              commander=4, games=20000, seed=1, already_mulled=False,
              colors=False, pips=2, turns=TURNS, random_search=False, cmdr_ability=None):
    """Keep this hand, or mulligan it? Same seed, same deck, both ways.
    cards: the nonland cards you name (default: just Sol Ring). The rest of
    the seven are random nonland cards from the deck.
    cmdr_ability: what your commander does once cast (see curve.play)."""
    if cards is None:
        cards = [parse_card("sol")]
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if random_search else None
    deck = make_deck(deck_lands, ramp, draw, avg)
    keep, mull = SolTally(turns, commander), SolTally(turns, commander)
    start = 2 if already_mulled else 1
    for _ in range(games):
        h, lib = deal(deck, rng, lands, cards, pick=lambda c: True)
        keep.game(play(h, lib, commander, turns, colors=colors, cmdr_pips=pips,
                       search_rng=srng, cmdr_ability=cmdr_ability), 0)
        h, lib, m = mulligan(deck, rng, start)
        mull.game(play(h, lib, commander, turns, colors=colors, cmdr_pips=pips,
                       search_rng=srng, cmdr_ability=cmdr_ability), m)
    return {"deck_avg": round(avg_mv(deck), 3), "deck_lands": deck_lands,
            "ramp": ramp, "draw": draw, "commander": commander,
            "already_mulled": already_mulled, "colors": colors, "pips": pips,
            "games": games, "keep": keep.result(), "mulligan": mull.result()}


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Commander out by turn 3", "cmdr_by_t3", "{:.1%}"),
        ("Second land by turn 2", "land2_t2", "{:.1%}"),
        ("Second land by turn 3", "land2_t3", "{:.1%}"),
        ("Third land by turn 4", "land3_t4", "{:.1%}"),
        ("Still on one land, turn 4", "one_land_t4", "{:.1%}"),
        ("Nothing cast on turns 2 and 3", "idle_t2_t3", "{:.1%}"),
        ("Mana on spells, turns 1-4", "spent_t4", "{:.1f}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Mana on spells, turns 1-12", "spent_t1_t12", "{:.1f}"),
        ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    h = sub.add_parser("hand", help="keep or mulligan one opening seven")
    h.add_argument("--lands", type=int, default=1, help="lands in the hand (default 1)")
    h.add_argument("--cards", nargs="*", default=None,
                   help="nonland cards you name (default: sol). Mana values, or sol, rock, "
                        "dork, growth, cultivate, cantrip, draw2, draw3, engine, value")
    h.add_argument("--no-sol", action="store_true", help="name no cards: all random")
    h.add_argument("--already-mulled", action="store_true",
                   help="free mulligan used: mulliganing goes to 6 cards")
    h.add_argument("--colors", action="store_true",
                   help="Sol Ring makes colorless; commander needs --pips colored, spells need 1")
    h.add_argument("--pips", type=int, default=2, help="colored mana your commander needs")
    h.add_argument("--deck-lands", type=int, default=36)
    h.add_argument("--ramp", type=int, default=8)
    h.add_argument("--draw", type=int, default=10)
    h.add_argument("--avg", type=float, default=None)
    h.add_argument("--commander", type=int, default=4)
    h.add_argument("--games", type=int, default=20000)
    h.add_argument("--seed", type=int, default=1)
    h.add_argument("--json", action="store_true")
    h.add_argument("--random-search", action="store_true",
                   help="land searches take a random basic (off by default to match the video)")
    a = ap.parse_args()
    if a.no_sol:
        cards = []
    elif a.cards:
        cards = [parse_card(t) for t in a.cards]
    else:
        cards = None
    r = hand_test(a.lands, cards, a.deck_lands, a.ramp, a.draw, a.avg, a.commander,
                  a.games, a.seed, a.already_mulled, a.colors, a.pips,
                  random_search=a.random_search)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    k, m = r["keep"], r["mulligan"]
    named = ["sol"] if cards is None else (a.cards or [])
    print(f"Hand: {a.lands} land{'s' if a.lands != 1 else ''} + "
          + " ".join(named + ["random"]))
    print(f"Deck: {a.deck_lands} lands, {a.ramp} ramp, {a.draw} draw, average mana value "
          f"{r['deck_avg']:.2f}, {a.commander}-mana commander. {a.games:,} games each way."
          + (" Free mulligan used." if a.already_mulled else "")
          + (f" Colors on: commander needs {a.pips} colored." if a.colors else ""))
    print(f"\n{'':32}{'Keep':>8}{'Mulligan':>10}")
    for label, key, fmt in ROWS:
        print(f"{label:32}{fmt.format(k[key]):>8}{fmt.format(m[key]):>10}")
    d = k["spent_t1_t8"] - m["spent_t1_t8"]
    verdict = "KEEP" if d > 0.3 else "MULLIGAN" if d < -0.3 else "COIN FLIP"
    print(f"\nVerdict: {verdict} (mana on spells turns 1-8, {d:+.1f} for keeping)")
