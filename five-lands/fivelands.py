#!/usr/bin/env python3
"""
Five lands in your opening hand: keep or mulligan?

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py): lands, ramp, draw
and a spell curve, commander as soon as you can afford it, biggest spell
that fits. Same table rules as every earlier video: London mulligan, first
mulligan free, everyone draws on turn 1. Games run 12 turns.

New here: you are dealt a specific opening seven (by default five lands and
two random nonland cards) and the sim plays it out twice, many times over:
once kept, once after taking the mulligan.

Land search (Rampant Growth, Cultivate) takes a random basic from your
library, as it does in a real game (curve.py's search_rng). The earlier
videos took the next basic, which flattered land ramp a little late in the
game.

    python3 fivelands.py hand                        # 5 lands + 2 random cards
    python3 fivelands.py hand --cards 2 3            # 5 lands + a 2-drop and a 3-drop
    python3 fivelands.py hand --cards draw2 rock     # draw2, rock, draw3, engine, sol...
    python3 fivelands.py hand --lands 6              # 6 lands + 1 random card
    python3 fivelands.py hand --already-mulled       # free mulligan used up

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "curve"))
from curve import (COST, LAND, SPELL, TURNS, Tally,  # noqa: E402
                   avg_mv, bottom_cards, build_deck, curve_for, draw_mix,
                   keep_rule, play, ramp_mix)


class FloodTally(Tally):
    """The curve episode's tally plus a few flood stats."""

    def game(self, r, mulls):
        super().game(r, mulls)
        a = self.add
        a("cmdr_by_t4", r["cmdr_turn"] <= 4)
        a("cmdr_by_t5", r["cmdr_turn"] <= 5)
        # Turns 2-8 where you had nothing left to cast and did nothing.
        # (Empty hand by turn, empty_tN, is already in the curve tally.)
        a("idle_t2_t8", sum(r["idle"][1:8]))
        for T in (3, 4, 5):
            a(f"spent_t1_t{T}", r["spent"][T - 1])


def mulligan(deck, rng, mulls=1):
    """London mulligan starting from `mulls` mulligans already taken, with the
    curve episode's keep rule. mulls=1 is the free one (back to seven)."""
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - 1)
        if to_bottom >= 4 or keep_rule(hand, mulls, to_bottom):
            kept = bottom_cards(hand, to_bottom)
            rest = list(hand)
            for c in kept:
                rest.remove(c)
            return kept, lib + rest, mulls
        mulls += 1


def parse_card(tok):
    if tok.isdigit():
        return (SPELL, int(tok))
    if tok in COST:
        return (tok, COST[tok])
    raise ValueError(f"unknown card {tok!r}: use a mana value or one of {sorted(COST)}")


def deal(deck, rng, lands=5, cards=None, size=7):
    """Deal `lands` lands plus exactly `cards`, then random nonland cards
    up to `size`. Returns (hand, shuffled library)."""
    pool = list(deck)
    hand = []

    def take(pred, k):
        idx = [i for i, c in enumerate(pool) if pred(c)]
        if len(idx) < k:
            raise ValueError("the deck doesn't have those cards")
        for i in sorted(rng.sample(idx, k), reverse=True):
            hand.append(pool.pop(i))

    take(lambda c: c[0] == LAND, lands)
    for c in cards or []:
        if c not in pool:
            # Not in this deck: it replaces a random spell, so the deck
            # stays 99 cards.
            i = rng.choice([i for i, x in enumerate(pool) if x[0] == SPELL])
            pool[i] = c
        take(lambda x, c=c: x == c, 1)
    take(lambda c: c[0] != LAND, size - len(hand))
    rng.shuffle(pool)
    return hand, pool


def make_deck(lands=36, ramp=8, draw=10, avg=None):
    rm, dm = ramp_mix(ramp), draw_mix(draw)
    curve = curve_for(avg, lands, rm, dm) if avg is not None else None
    return build_deck(lands, rm, dm, curve)


def hand_test(lands=5, cards=None, deck_lands=36, ramp=8, draw=10, avg=None,
              commander=4, games=20000, seed=1, already_mulled=False,
              turns=TURNS, cmdr_ability=None):
    """Keep this hand, or mulligan it? Same seed, same deck, both ways.
    cmdr_ability: what your commander does once cast (see curve.play)."""
    rng = random.Random(seed)
    search = random.Random(seed + 7919)     # which basic a land search finds
    deck = make_deck(deck_lands, ramp, draw, avg)
    keep, mull = FloodTally(turns, commander), FloodTally(turns, commander)
    start = 2 if already_mulled else 1
    for _ in range(games):
        h, lib = deal(deck, rng, lands, cards)
        keep.game(play(h, lib, commander, turns, search_rng=search, cmdr_ability=cmdr_ability), 0)
        h, lib, m = mulligan(deck, rng, start)
        mull.game(play(h, lib, commander, turns, search_rng=search, cmdr_ability=cmdr_ability), m)
    return {"deck_avg": round(avg_mv(deck), 3), "deck_lands": deck_lands,
            "ramp": ramp, "draw": draw, "commander": commander,
            "already_mulled": already_mulled, "games": games,
            "keep": keep.result(), "mulligan": mull.result()}


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
        ("Mana on spells, turns 1-4", "spent_t1_t4", "{:.1f}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Mana on spells, turns 1-12", "spent_t1_t12", "{:.1f}"),
        ("Spells cast, turns 1-8", "cast_t1_t8", "{:.1f}"),
        ("Turns 2-8 with nothing cast", "idle_t2_t8", "{:.2f}"),
        ("Empty hand, end of turn 6", "empty_t6", "{:.1%}"),
        ("Empty hand, end of turn 8", "empty_t8", "{:.1%}"),
        ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    h = sub.add_parser("hand", help="keep or mulligan one opening seven")
    h.add_argument("--lands", type=int, default=5, help="lands in the hand (default 5)")
    h.add_argument("--cards", nargs="*", default=None,
                   help="nonland cards you name (mana values, or draw2, rock, sol...). "
                        "The rest are random nonland cards from the deck")
    h.add_argument("--already-mulled", action="store_true",
                   help="free mulligan used: mulliganing goes to 6 cards")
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
    r = hand_test(a.lands, cards, a.deck_lands, a.ramp, a.draw, a.avg,
                  a.commander, a.games, a.seed, a.already_mulled)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    k, m = r["keep"], r["mulligan"]
    named = a.cards or []
    rest = 7 - a.lands - len(named)
    print(f"Hand: {a.lands} lands" + "".join(f" + {c}" for c in named)
          + (f" + {rest} random" if rest > 0 else ""))
    print(f"Deck: {a.deck_lands} lands, {a.ramp} ramp, {a.draw} draw, average mana value "
          f"{r['deck_avg']:.2f}, {a.commander}-mana commander. {a.games:,} games each way."
          + (" Free mulligan used." if a.already_mulled else ""))
    print(f"\n{'':32}{'Keep':>8}{'Mulligan':>10}")
    for label, key, fmt in ROWS:
        print(f"{label:32}{fmt.format(k[key]):>8}{fmt.format(m[key]):>10}")
    d = k["spent_t1_t8"] - m["spent_t1_t8"]
    verdict = "KEEP" if d > 0.3 else "MULLIGAN" if d < -0.3 else "COIN FLIP"
    print(f"\nVerdict: {verdict} (mana on spells turns 1-8, {d:+.1f} for keeping)")
