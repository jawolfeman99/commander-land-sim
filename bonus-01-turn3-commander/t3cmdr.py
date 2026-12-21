#!/usr/bin/env python3
"""
Can you cast a 5-drop commander on turn 3?

A viewer question from the land count video. Monte Carlo goldfish sim for a
99-card Commander library, built on the mana curve episode's deck and play
rules (../curve/curve.py) with the Sol Ring episode's color rule turned on:
Sol Ring makes colorless mana, lands, other rocks and mana dorks make colored
mana, and your commander needs two colored mana. Same table rules as every
earlier video: London mulligan, first mulligan free, everyone draws on turn 1.

A 5-drop on turn 3 needs two extra mana by turn 3, on top of three land
drops. In this model only two things do that: Sol Ring on turn 1 or 2, or a
1-mana dork on turn 1 followed by another ramp card on turn 2.

    python3 t3cmdr.py deck                          # typical deck, 5-mana commander
    python3 t3cmdr.py deck --ramp 14                # more ramp, typical mix
    python3 t3cmdr.py deck --dorks 10 --rocks 3     # choose the ramp yourself
    python3 t3cmdr.py deck --dorks 10 --hunt        # mulligan hands with no turn 3 start
    python3 t3cmdr.py lands --deck-lands 37         # chance of hitting each land drop

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (CULT, DORK, GROWTH, LAND, RAMP, ROCK, SOL, SPELL, TURNS,  # noqa: E402
                   avg_mv, bottom_cards, build_deck, count, draw_mix, keep_rule,
                   play, ramp_mix)


def ramp_custom(sol=1, dorks=0, rocks=0, growth=0, cult=0):
    return {SOL: sol, DORK: dorks, ROCK: rocks, GROWTH: growth, CULT: cult}


def fast_start(hand):
    """Hand has a turn 3 start for a 5-drop: Sol Ring, or a 1-mana dork plus
    another ramp card, and at least two lands."""
    if count(hand, LAND) < 2:
        return False
    if count(hand, SOL):
        return True
    return count(hand, DORK) >= 1 and count(hand, *RAMP) >= 2


def mulligan(deck, rng, hunt=False):
    """The usual mulligan rule. hunt=True also spends the free mulligan on any
    first seven with no turn 3 start (the second seven is kept on the usual
    rule, so you only hunt once)."""
    mulls = 0
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - 1)
        ok = to_bottom >= 4 or keep_rule(hand, mulls, to_bottom)
        if ok and hunt and mulls == 0 and not fast_start(hand):
            ok = False
        if ok:
            kept = bottom_cards(hand, to_bottom)
            rest = list(hand)
            for c in kept:
                rest.remove(c)
            return kept, lib + rest, mulls
        mulls += 1


class T3Tally:
    def __init__(self, turns):
        self.n = 0
        self.s = {}
        self.turns = turns

    def add(self, k, v):
        self.s[k] = self.s.get(k, 0) + v

    def game(self, r, mulls, hand):
        self.n += 1
        a = self.add
        ct = r["cmdr_turn"]
        a("cmdr_turn", ct)
        for t in (3, 4, 5, 6):
            a(f"cmdr_by_t{t}", ct <= t)
        a("fast_hand", fast_start(hand))
        a("mulls", mulls)
        for t in range(1, 7):
            a(f"lands_ok_t{t}", r["lands"][t - 1] >= t)       # land drop on time
            a(f"mana_ok_t{t}", r["mana"][t - 1] >= t)         # lands + rocks + dorks
        for T in (6, 8, 10, 12):
            if T <= self.turns:
                a(f"spent_t1_t{T}", r["spent"][T - 1])
                a(f"cast_t1_t{T}", r["cast"][T - 1])
        a("no_spell_t1_t4", r["cast"][3] == 0)

    def result(self):
        return {"games": self.n, **{k: v / self.n for k, v in self.s.items()}}


def deck_test(lands=36, ramp=None, draw=10, commander=5, games=20000, seed=1,
              hunt=False, pips=2, colors=True, turns=TURNS, curve=None,
              random_search=False, cmdr_ability=None):
    """ramp: a count (the earlier videos' typical mix) or a dict of kinds.
    curve: {mana value: count} for the other spells (default: a typical curve).
    cmdr_ability (added for analyze.py): see curve.play; with two commanders,
    the turn both are out."""
    rm = ramp_mix(ramp if ramp is not None else 8) if not isinstance(ramp, dict) else ramp
    deck = build_deck(lands, rm, draw_mix(draw), curve)
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if random_search else None
    t = T3Tally(turns)
    for _ in range(games):
        h, lib, m = mulligan(deck, rng, hunt)
        t.game(play(h, lib, commander, turns, colors=colors, cmdr_pips=pips,
                    search_rng=srng, cmdr_ability=cmdr_ability), m, h)
    r = t.result()
    r.update({"lands": lands, "commander": commander, "hunt": hunt,
              "avg": round(avg_mv(deck), 3), "draw": draw,
              **{f"n_{k}": rm.get(k, 0) for k in RAMP}, "ramp": sum(rm.values())})
    return r


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Commander out by turn 3", "cmdr_by_t3", "{:.1%}"),
        ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
        ("Commander out by turn 5", "cmdr_by_t5", "{:.1%}"),
        ("Kept a hand with a turn 3 start", "fast_hand", "{:.1%}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Spells cast, turns 1-10", "cast_t1_t10", "{:.1f}"),
        ("Average mulligans", "mulls", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="how often your commander comes down on turn 3")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--ramp", type=int, default=8, help="ramp in the typical mix (default 8)")
    for k, h in (("dorks", "1-mana dorks"), ("rocks", "2-mana rocks"),
                 ("growth", "Rampant Growth"), ("cult", "Cultivate")):
        d.add_argument(f"--{k}", type=int, default=None, help=h + " (sets the ramp yourself)")
    d.add_argument("--no-sol", action="store_true", help="no Sol Ring (with your own ramp)")
    d.add_argument("--hunt", action="store_true",
                   help="use the free mulligan on hands with no turn 3 start")
    d.add_argument("--draw", type=int, default=10)
    d.add_argument("--commander", type=int, default=5)
    d.add_argument("--pips", type=int, default=2)
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    d.add_argument("--random-search", action="store_true",
                   help="land searches take a random basic (off by default to match the video)")
    l = sub.add_parser("lands", help="chance of hitting each land drop on time")
    l.add_argument("--deck-lands", type=int, default=36)
    l.add_argument("--ramp", type=int, default=8)
    l.add_argument("--games", type=int, default=20000)
    l.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    if a.mode == "lands":
        r = deck_test(a.deck_lands, a.ramp, games=a.games, seed=a.seed, commander=4)
        print(f"{a.deck_lands} lands, {a.ramp} ramp. {a.games:,} games.\n")
        print(f"{'Turn':6}{'Land drop on time':>20}{'Mana on time':>16}")
        for t in range(1, 7):
            print(f"{t:<6}{r[f'lands_ok_t{t}']:>20.1%}{r[f'mana_ok_t{t}']:>16.1%}")
        sys.exit()
    own = any(getattr(a, k) is not None for k in ("dorks", "rocks", "growth", "cult"))
    ramp = (ramp_custom(0 if a.no_sol else 1, a.dorks or 0, a.rocks or 0, a.growth or 0,
                        a.cult or 0) if own else a.ramp)
    r = deck_test(a.lands, ramp, a.draw, a.commander, a.games, a.seed, a.hunt, a.pips,
                  random_search=a.random_search)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    print(f"Deck: {a.lands} lands, {r['ramp']} ramp (Sol Ring {r['n_sol']}, dorks {r['n_dork']}, "
          f"rocks {r['n_rock']}, Rampant Growth {r['n_growth']}, Cultivate {r['n_cultivate']}), "
          f"{a.draw} draw, average mana value {r['avg']:.2f}, {a.commander}-mana commander."
          f" {a.games:,} games." + (" Hunting turn 3 hands." if a.hunt else ""))
    print()
    for label, key, fmt in ROWS:
        print(f"{label:34}{fmt.format(r[key]):>8}")
