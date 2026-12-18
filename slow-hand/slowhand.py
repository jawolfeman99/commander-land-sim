#!/usr/bin/env python3
"""
Three lands, nothing to cast before turn 4: keep or mulligan?

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py): lands, ramp, draw
and a spell curve, commander as soon as you can afford it, biggest spell
that fits. Same table rules as every earlier video: London mulligan, first
mulligan free, everyone draws on turn 1. Games run 12 turns.

New here: you are dealt a specific opening seven and the sim plays it out
twice, many times over: once kept, once after taking the mulligan.

A "slow" hand is three lands and four cards that all cost 4 or more, so
nothing in it can be cast on turns 1-3 (ramp and draw cards that cost 3 or
less count as plays, so they are never in a slow hand).

    python3 slowhand.py hand                       # 3 lands + 4 random 4+ cards
    python3 slowhand.py hand --cards 4 5 6 7       # 3 lands + exactly these spells
    python3 slowhand.py hand --cards 4 4 draw3 6   # draw3 = a 4-mana draw-three
    python3 slowhand.py hand --any                 # 3 lands + 4 random cards
    python3 slowhand.py hand --already-mulled      # free mulligan used up

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "curve"))
from curve import (COST, LAND, SPELL, TURNS, Tally,  # noqa: E402
                   avg_mv, build_deck, curve_for, draw_mix, keep_rule,
                   bottom_cards, play, ramp_mix)

SLOW_MIN = 4          # every nonland card in a slow hand costs at least this


class SlowTally(Tally):
    """The curve episode's tally plus one stat: you did nothing at all (no
    spell, commander, ramp or draw) on turns 2 and 3."""

    def game(self, r, mulls):
        super().game(r, mulls)
        self.add("idle_t2_t3", r["idle"][1] and r["idle"][2])


def is_slow(card):
    return card[0] != LAND and card[1] >= SLOW_MIN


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


def deal(deck, rng, lands=3, cards=None, pick=is_slow, size=7):
    """Deal `lands` lands plus either exactly `cards`, or random nonland
    cards from the deck that pass `pick`. Returns (hand, shuffled library)."""
    pool = list(deck)
    hand = []

    def take(pred, k):
        idx = [i for i, c in enumerate(pool) if pred(c)]
        if len(idx) < k:
            raise ValueError("the deck doesn't have those cards")
        for i in sorted(rng.sample(idx, k), reverse=True):
            hand.append(pool.pop(i))

    take(lambda c: c[0] == LAND, lands)
    if cards is not None:
        for c in cards:
            if c not in pool:
                # Not in this deck (an 8-drop in a deck topping out at 7):
                # it replaces a random spell, so the deck stays 99 cards.
                i = rng.choice([i for i, x in enumerate(pool) if x[0] == SPELL])
                pool[i] = c
            take(lambda x, c=c: x == c, 1)
    take(lambda c: c[0] != LAND and pick(c), size - len(hand))
    rng.shuffle(pool)
    return hand, pool


def make_deck(lands=36, ramp=8, draw=10, avg=None):
    rm, dm = ramp_mix(ramp), draw_mix(draw)
    curve = curve_for(avg, lands, rm, dm) if avg is not None else None
    return build_deck(lands, rm, dm, curve)


def hand_test(lands=3, cards=None, any_cards=False, deck_lands=36, ramp=8,
              draw=10, avg=None, commander=4, games=20000, seed=1,
              already_mulled=False, turns=TURNS, random_search=False, cmdr_ability=None):
    """Keep this hand, or mulligan it? Same seed, same deck, both ways.
    cmdr_ability: what your commander does once cast (see curve.play)."""
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if random_search else None
    deck = make_deck(deck_lands, ramp, draw, avg)
    pick = (lambda c: True) if any_cards else is_slow
    keep, mull = SlowTally(turns, commander), SlowTally(turns, commander)
    start = 2 if already_mulled else 1
    for _ in range(games):
        h, lib = deal(deck, rng, lands, cards, pick)
        keep.game(play(h, lib, commander, turns, search_rng=srng, cmdr_ability=cmdr_ability), 0)
        h, lib, m = mulligan(deck, rng, start)
        mull.game(play(h, lib, commander, turns, search_rng=srng, cmdr_ability=cmdr_ability), m)
    return {"deck_avg": round(avg_mv(deck), 3), "deck_lands": deck_lands,
            "ramp": ramp, "draw": draw, "commander": commander,
            "already_mulled": already_mulled, "games": games,
            "keep": keep.result(), "mulligan": mull.result()}


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Nothing cast on turns 2 and 3", "idle_t2_t3", "{:.1%}"),
        ("No spell cast, turns 1-4", "no_spell_t1_t4", "{:.1%}"),
        ("Mana on spells, turns 1-4", "spent_t4", "{:.1f}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Mana on spells, turns 1-12", "spent_t1_t12", "{:.1f}"),
        ("Stuck on 2 lands, turn 4", "stuck_t4", "{:.1%}"),
        ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    h = sub.add_parser("hand", help="keep or mulligan one opening seven")
    h.add_argument("--lands", type=int, default=3, help="lands in the hand (default 3)")
    h.add_argument("--cards", nargs="*", default=None,
                   help="nonland cards you name (mana values, or draw3, engine, rock...). "
                        "The rest are random 4+ cards")
    h.add_argument("--any", action="store_true",
                   help="fill the hand with random cards of any cost instead of 4+ only")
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
    h.add_argument("--random-search", action="store_true",
                   help="land searches take a random basic (off by default to match the video)")
    a = ap.parse_args()
    cards = [parse_card(t) for t in a.cards] if a.cards else None
    r = hand_test(a.lands, cards, a.any, a.deck_lands, a.ramp, a.draw, a.avg,
                  a.commander, a.games, a.seed, a.already_mulled,
                  random_search=a.random_search)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    k, m = r["keep"], r["mulligan"]
    named = a.cards or []
    parts = named + (["random"] if len(named) < 7 - a.lands else [])
    print(f"Hand: {a.lands} lands + " + " ".join(parts)
          + ("" if len(parts) == len(named) else
             (" (" + ("rest " if named else "") + ("any cost" if a.any else "4+ mana only") + ")")))
    print(f"Deck: {a.deck_lands} lands, {a.ramp} ramp, {a.draw} draw, average mana value "
          f"{r['deck_avg']:.2f}, {a.commander}-mana commander. {a.games:,} games each way."
          + (" Free mulligan used." if a.already_mulled else ""))
    print(f"\n{'':32}{'Keep':>8}{'Mulligan':>10}")
    for label, key, fmt in ROWS:
        print(f"{label:32}{fmt.format(k[key]):>8}{fmt.format(m[key]):>10}")
    d = k["spent_t1_t8"] - m["spent_t1_t8"]
    verdict = "KEEP" if d > 0.3 else "MULLIGAN" if d < -0.3 else "COIN FLIP"
    print(f"\nVerdict: {verdict} (mana on spells turns 1-8, {d:+.1f} for keeping)")
