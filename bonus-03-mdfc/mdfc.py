#!/usr/bin/env python3
"""
Do MDFCs count as a land?

A viewer question on the land count video. Modal double-faced cards with a
spell on the front and a land on the back (Shatterskull Smashing, Bala Ged
Recovery, Emeria's Call, Fell the Profane) can be played either way. So when
you count your lands, is an MDFC a land, a spell, or something in between?

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py). Same table rules as
every earlier video: London mulligan, first mulligan free, everyone draws on
turn 1. Games run 12 turns. Land searches take a random basic.

How an MDFC is played:
  - When you have no other land for the turn, you play an MDFC as a land
    while you have fewer than --land-until lands out (default 6).
  - You only cast one as a spell once your lands out plus the real lands in
    your hand reach that number.
  - The land side enters tapped (the common kind) unless you say --untapped
    (the Zendikar Rising mythics, paying 3 life. Life isn't modelled).
  - The spell side is a real spell of --mv mana value (default 3).
  - For mulligans, MDFCs count as lands (--keep-as-spell to turn that off).

Every deck of the same size is played with the same shuffles.

    python3 mdfc.py deck --lands 33 --mdfcs 3 --compare     # 3 lands swapped for MDFCs
    python3 mdfc.py deck --lands 36 --mdfcs 4 --compare     # 4 spells swapped for MDFCs
    python3 mdfc.py deck --lands 34 --mdfcs 4 --mv 7 --untapped

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (LAND, MDFCS, TURNS, Tally, avg_mv, bottom_cards,  # noqa: E402
                   build_deck, draw_mix, keep_rule, play, ramp_mix)

LAND_UNTIL = 6


def mulligan(deck, rng, mdfc_as_land=True):
    """The curve episode's London mulligan, where an MDFC counts as a land
    when you decide to keep (mdfc_as_land) or as a spell."""
    mulls = 0
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - 1)
        seen = [(LAND, 0) if mdfc_as_land and c[0] in MDFCS else c for c in hand]
        if to_bottom >= 4 or keep_rule(seen, mulls, to_bottom):
            kept = bottom_cards(hand, to_bottom)
            rest = list(hand)
            for c in kept:
                rest.remove(c)
            return kept, lib + rest, mulls
        mulls += 1


class MdfcTally(Tally):
    """The curve tally plus land drops on time and how MDFCs got used."""

    def game(self, r, mulls):
        super().game(r, mulls)
        a = self.add
        a("mdfc_land", r["mdfc_land"])
        a("mdfc_spell", r["mdfc_spell"])
        a("cmdr_by_t4", r["cmdr_turn"] <= 4)
        a("cmdr_by_t5", r["cmdr_turn"] <= 5)
        a("missed_t1_t4", r["missed"][3])
        a("missed_t1_t8", r["missed"][7])
        a("lands_t8", r["lands"][7])
        a("lands_t12", r["lands"][11])
        for t in range(1, self.turns + 1):
            a(f"lands_ok_t{t}", r["lands"][t - 1] >= t)


def deck_test(lands=36, mdfcs=0, mv=3, tapped=True, land_until=LAND_UNTIL, ramp=8,
              draw=10, commander=4, keep_as_land=True, smart=True, games=20000, seed=1,
              turns=TURNS):
    """Whole games with the mulligan rule. lands: real lands. mdfcs: MDFCs on
    top of those, taking spell slots."""
    deck = build_deck(lands, ramp_mix(ramp), draw_mix(draw), mdfcs=mdfcs, mdfc_mv=mv,
                      mdfc_tapped=tapped)
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003)
    t = MdfcTally(turns, commander)
    for _ in range(games):
        h, lib, m = mulligan(deck, rng, keep_as_land)
        t.game(play(h, lib, commander, turns, search_rng=srng, mdfc_land_until=land_until,
                    mdfc_smart=smart), m)
    r = t.result()
    r.update({"lands": lands, "mdfcs": mdfcs, "mv": mv, "tapped": tapped,
              "land_until": land_until, "ramp": ramp, "draw": draw, "commander": commander,
              "keep_as_land": keep_as_land, "smart": smart, "deck_avg": round(avg_mv(deck), 3)})
    return r


ROWS = [("MDFCs played as lands", "mdfc_land", "{:.2f}"),
        ("MDFCs cast as spells", "mdfc_spell", "{:.2f}"),
        ("Missed land drops, turns 1-4", "missed_t1_t4", "{:.3f}"),
        ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.3f}"),
        ("Missed land drops, turns 1-8", "missed_t1_t8", "{:.3f}"),
        ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.2f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.2f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.2f}"),
        ("Spells cast, turns 1-10", "cast_t1_t10", "{:.2f}"),
        ("Empty hand, end of turn 10", "empty_t10", "{:.1%}"),
        ("Mulligans", "mulls", "{:.2f}")]


def table(cols):
    print(f"{'':34}" + "".join(f"{h:>14}" for h, _ in cols))
    for label, key, fmt in ROWS:
        print(f"{label:34}" + "".join(f"{fmt.format(r[key]):>14}" for _, r in cols))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--lands", type=int, default=36, help="real lands (default 36)")
    d.add_argument("--mdfcs", type=int, default=0, help="MDFCs, on top of the lands")
    d.add_argument("--mv", type=int, default=3, help="mana value of the spell side (default 3)")
    d.add_argument("--untapped", action="store_true", help="the land side can enter untapped")
    d.add_argument("--land-until", type=int, default=LAND_UNTIL,
                   help=f"play MDFCs as lands until you have this many lands (default {LAND_UNTIL})")
    d.add_argument("--keep-as-spell", action="store_true",
                   help="don't count MDFCs as lands when you decide to keep a hand")
    d.add_argument("--compare", action="store_true",
                   help="also play the same deck with each MDFC as a basic, and as a plain spell")
    d.add_argument("--ramp", type=int, default=8)
    d.add_argument("--draw", type=int, default=10)
    d.add_argument("--commander", type=int, default=4)
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    a = ap.parse_args()
    kw = dict(ramp=a.ramp, draw=a.draw, commander=a.commander, games=a.games, seed=a.seed)
    r = deck_test(a.lands, a.mdfcs, a.mv, not a.untapped, a.land_until,
                  keep_as_land=not a.keep_as_spell, **kw)
    cols = [("This deck", r)]
    if a.compare and a.mdfcs:
        cols.append(("As basics", deck_test(a.lands + a.mdfcs, 0, **kw)))
        cols.append(("As spells", deck_test(a.lands, 0, **kw)))
    if a.json:
        print(json.dumps({h: c for h, c in cols}, indent=2))
        sys.exit()
    print(f"Deck: {a.lands} lands + {a.mdfcs} MDFCs (spell side {a.mv} mana, land side "
          f"{'untapped' if a.untapped else 'tapped'}), {a.ramp} ramp, {a.draw} draw, "
          f"{a.commander}-mana commander. {a.games:,} games, {TURNS} turns.")
    if a.compare and a.mdfcs:
        print("As basics: each MDFC swapped for a basic. As spells: each MDFC swapped "
              "for a spell from the deck's curve.")
    print()
    table(cols)
