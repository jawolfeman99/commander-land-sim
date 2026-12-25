#!/usr/bin/env python3
"""
Are Moxes and rituals worth a land slot?

A viewer question on the land count video. Moxes and rituals make more mana
than they cost. So how do they compare with 2-mana rocks, and can you cut
lands for them?

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py). Same table rules as
every earlier video: London mulligan, first mulligan free, everyone draws on
turn 1. Games run 12 turns. Land searches take a random basic.

The fast mana (all of it in curve.py):
  mox      0 mana, makes 1 every turn, no drawback (Mox Opal once it's on)
  chrome   Chrome Mox: exile a nonland card from your hand
  diamond  Mox Diamond: discard a land
  amber    Mox Amber: only makes mana while your commander is out
  petal    Lotus Petal: 0 mana for 1, once
  ritual   Dark Ritual: 1 mana for 3, once
  song     Seething Song: 3 mana for 5, once
and for comparison
  rock     a 2-mana rock (Arcane Signet)
  land     a basic
  spell    whatever spell the deck would run instead

Lands you cut and cards you add trade places in the same deck, so every deck
with the same number of slots gets the same shuffles.

    python3 fastmana.py deck --cut-lands 4 --add chrome diamond amber mox
    python3 fastmana.py deck --cut-lands 0 --add ritual ritual     # in spell slots
    python3 fastmana.py hand --lands 2 --cards chrome              # keep or mulligan?

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (AMBER, CHROME, COST, DIAMOND, LAND, LANDS, MOX, MOXES,  # noqa: E402
                   PETAL, RITUAL, RITUALS, ROCK, SONG, SPELL, TURNS, Tally, avg_mv,
                   bottom_cards, build_deck, count, draw_mix, keep_rule, play, ramp_mix)

FAST = MOXES + RITUALS
KINDS = FAST + (ROCK,)
PLAY = dict(chrome_until=4, diamond_spare=1, ritual_policy="commander")


def as_kept(hand, mox_as):
    """The hand the keep rule sees. A Mox counts like a 2-mana rock (two lands
    and a Mox is a keep), or like a land, or like nothing (mox_as)."""
    if mox_as == "nothing":
        return hand
    card = (LAND, 0) if mox_as == "land" else (ROCK, COST[ROCK])
    return [card if c[0] in MOXES else c for c in hand]


def mulligan(deck, rng, mox_as="rock", mulls=0):
    """The curve episode's London mulligan. Rituals never help you keep."""
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - 1)
        if to_bottom >= 4 or keep_rule(as_kept(hand, mox_as), mulls, to_bottom):
            kept = bottom_cards(hand, to_bottom)
            rest = list(hand)
            for c in kept:
                rest.remove(c)
            return kept, lib + rest, mulls
        mulls += 1


class FastTally(Tally):
    """The curve tally plus early commanders and how the fast mana got used."""

    def game(self, r, mulls):
        super().game(r, mulls)
        a = self.add
        for t in (2, 3, 4, 5, 6):
            a(f"cmdr_by_t{t}", r["cmdr_turn"] <= t)
        for t in (5, 6, 7, 8):
            a(f"cmdr_back_by_t{t}", r["cmdr_back_turn"] <= t)
        a("cmdr_back_turn", r["cmdr_back_turn"])
        a("mox_played", r["mox_played"])
        a("rituals_cast", r["rituals_cast"])
        for t in range(1, self.turns + 1):
            a(f"mana_t{t}", r["mana"][t - 1])


def make_deck(cut_lands=0, add=None, cut_rocks=0, lands=36, ramp=8, draw=10, curve=None):
    """The deck with cut_lands fewer lands and the cards in add ({kind:
    copies}) on top. Added cards that aren't covered by cut lands take spell
    slots. They sit where the cut lands were, so shuffles line up. cut_rocks
    takes that many 2-mana rocks out of the ramp as well."""
    cards = [(k, COST[k]) for k, n in (add or {}).items() for _ in range(n)]
    left = lands - cut_lands
    mix = ramp_mix(ramp)
    if cut_rocks > mix[ROCK]:
        raise ValueError(f"only {mix[ROCK]} rocks in the ramp")
    mix[ROCK] -= cut_rocks
    deck = build_deck(left, {MOX: len(cards), **mix}, draw_mix(draw), curve)
    deck[left:left + len(cards)] = cards
    return deck


def deck_test(cut_lands=0, add=None, cut_rocks=0, lands=36, ramp=8, draw=10, commander=4, curve=None,
              mox_as="rock", games=20000, seed=1, turns=TURNS, **how):
    """Whole games with the mulligan rule. how: play() options for the fast
    mana (chrome_until, diamond_spare, ritual_policy, cmdr_removed)."""
    deck = make_deck(cut_lands, add, cut_rocks, lands, ramp, draw, curve)
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003)
    how = {**PLAY, **how}
    t = FastTally(turns, commander)
    for _ in range(games):
        h, lib, m = mulligan(deck, rng, mox_as)
        t.game(play(h, lib, commander, turns, search_rng=srng, **how), m)
    r = t.result()
    r.update({"lands": lands - cut_lands, "added": sum((add or {}).values()),
              "cut_rocks": cut_rocks,
              "commander": commander, "mox_as": mox_as, "deck_avg": round(avg_mv(deck), 3), **how})
    return r


def deal(deck, rng, lands, cards):
    """A seven with exactly this many lands and these cards. The rest are
    random nonland cards from the deck."""
    pool = list(deck)
    rng.shuffle(pool)
    hand = []
    for c in [(LAND, 0)] * lands + list(cards):
        pool.remove(c)
        hand.append(c)
    for _ in range(7 - len(hand)):
        hand.append(pool.pop(next(i for i, c in enumerate(pool) if c[0] not in LANDS)))
    rng.shuffle(pool)          # taking cards off the top left it land-heavy
    return hand, pool


def hand_test(lands=2, cards=(), deck_lands=36, ramp=8, draw=10, commander=4,
              already_mulled=False, games=20000, seed=1, turns=TURNS, **how):
    """Keep this hand or mulligan it? cards: the nonland cards you name. They
    replace random spells of the deck, both ways."""
    add = {k: cards.count(k) for k in dict.fromkeys(cards)}
    deck = make_deck(0, add, 0, deck_lands, ramp, draw)
    how = {**PLAY, **how}
    keep, mull = FastTally(turns, commander), FastTally(turns, commander)
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003)
    for _ in range(games):
        h, lib = deal(deck, rng, lands, [(k, COST[k]) for k in cards])
        keep.game(play(h, lib, commander, turns, search_rng=srng, **how), 0)
        h, lib, m = mulligan(deck, rng, mulls=2 if already_mulled else 1)
        mull.game(play(h, lib, commander, turns, search_rng=srng, **how), m)
    return {"lands": lands, "cards": list(cards), "deck_lands": deck_lands, "games": games,
            "commander": commander, "already_mulled": already_mulled,
            "keep": keep.result(), "mulligan": mull.result()}


DECK_ROWS = [("Commander out by turn 2", "cmdr_by_t2", "{:.1%}"),
             ("Commander out by turn 3", "cmdr_by_t3", "{:.1%}"),
             ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
             ("Commander cast on turn", "cmdr_turn", "{:.2f}"),
             ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}"),
             ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
             ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
             ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
             ("Spells cast, turns 1-10", "cast_t1_t10", "{:.1f}"),
             ("Empty hand, end of turn 8", "empty_t8", "{:.1%}"),
             ("Mulligans", "mulls", "{:.2f}")]
BACK_ROW = ("Commander back by turn 6", "cmdr_back_by_t6", "{:.1%}")


def table(cols, rows):
    print(f"{'':32}" + "".join(f"{h:>14}" for h, _ in cols))
    for label, key, fmt in rows:
        print(f"{label:32}" + "".join(f"{fmt.format(r[key]):>14}" for _, r in cols))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="your deck with and without the fast mana")
    d.add_argument("--add", nargs="+", choices=KINDS, required=True, metavar="CARD",
                   help="cards to add: " + ", ".join(KINDS))
    d.add_argument("--cut-lands", type=int, default=0,
                   help="lands you cut for them (default 0: they take spell slots)")
    d.add_argument("--removed", action="store_true",
                   help="an opponent removes your commander once, right after you cast it")
    h = sub.add_parser("hand", help="keep or mulligan one opening seven")
    h.add_argument("--lands", type=int, default=2, help="lands in the hand (default 2)")
    h.add_argument("--cards", nargs="*", default=[], choices=KINDS, metavar="CARD",
                   help="named cards in the hand. The rest are random nonland cards")
    h.add_argument("--already-mulled", action="store_true",
                   help="free mulligan used: mulliganing goes to 6 cards")
    for p in (d, h):
        p.add_argument("--deck-lands", type=int, default=36,
                       help="lands in the deck before any cuts (default 36)")
        p.add_argument("--ramp", type=int, default=8)
        p.add_argument("--draw", type=int, default=10)
        p.add_argument("--commander", type=int, default=4, help="commander's mana value")
        p.add_argument("--games", type=int, default=20000)
        p.add_argument("--seed", type=int, default=1)
        p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    kw = dict(ramp=a.ramp, draw=a.draw, commander=a.commander, games=a.games, seed=a.seed)
    if a.mode == "deck":
        add = {k: a.add.count(k) for k in dict.fromkeys(a.add)}
        kw.update(lands=a.deck_lands, cmdr_removed=a.removed)
        cols = [("Before", deck_test(**kw)),
                ("With them", deck_test(a.cut_lands, add, **kw))]
        if a.cut_lands:
            cols.append(("Just the cut", deck_test(a.cut_lands, **kw)))
        if a.json:
            print(json.dumps(dict(cols), indent=2))
            sys.exit()
        print(f"Deck: {a.deck_lands} lands, {a.ramp} ramp, {a.draw} draw, {a.commander}-mana "
              f"commander. Cut {a.cut_lands} lands, add {' '.join(a.add)}. {a.games:,} games.\n")
        table(cols, DECK_ROWS + ([BACK_ROW] if a.removed else []))
        sys.exit()
    r = hand_test(a.lands, a.cards, a.deck_lands, already_mulled=a.already_mulled, **kw)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    print(f"Hand: {a.lands} lands + {' '.join(a.cards + ['random'])}. {a.games:,} games each way."
          + (" Free mulligan used." if a.already_mulled else "") + "\n")
    table([("Keep", r["keep"]), ("Mulligan", r["mulligan"])], DECK_ROWS)
    diff = r["keep"]["spent_t1_t8"] - r["mulligan"]["spent_t1_t8"]
    verdict = "KEEP" if diff > 0.3 else "MULLIGAN" if diff < -0.3 else "COIN FLIP"
    print(f"\nVerdict: {verdict} (mana on spells turns 1-8, {diff:+.1f} for keeping)")
