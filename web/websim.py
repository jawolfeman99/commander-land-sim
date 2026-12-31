#!/usr/bin/env python3
"""
The Python behind the web page's "Test a deck" tab, and hands with MDFCs,
Moxes or rituals on its "Test a hand" tab.

The page (web/sim.js) plays the exact same games as this script, so you can
check any number it shows:

    python3 web/websim.py deck --lands 36 --ramp 8 --draw 10 --commander 4
    python3 web/websim.py deck --tapped 8 --fetches 4
    python3 web/websim.py deck --colors GUR --duals 1 --two-color 9 --tapped 4 --commander 5
    python3 web/websim.py deck --colors GUR --pips CC
    python3 web/websim.py deck --curve 6 9 6 0 9 8 7 0
    python3 web/websim.py deck --colors GUR --colorless 4
    python3 web/websim.py deck --lands 32 --mdfcs 4 --mdfc-mv 3
    python3 web/websim.py deck --lands 34 --fast chrome ritual
    python3 web/websim.py hand --lands 2 --cards ritual

It uses the videos' code, nothing new:
  - No colors: curve/curve.py (the mana curve video), with tapped lands from
    the tapped lands video and fetchlands from the deck thinning video.
  - Colors: the mana base and pips from colors/fixing.py (the lands in 2 to 5
    colors video), played by missing-color/colorsim.py.
  - A curve by mana value: curve-shape/shape.py (the curve shape video), with
    its casting rule: each turn, cast the combination of spells that uses the
    most mana (--fit best). Without a curve you cast the biggest spell that
    fits, as in the earlier videos (--fit biggest).
  - MDFCs: bonus-03-mdfc/mdfc.py. You play one as a land when you have no
    other land and fewer than six out, and it counts as a land when you decide
    to keep a hand. Colors off only.
  - Moxes and rituals: bonus-02-fast-mana/fastmana.py. A Mox counts like a
    2-mana rock when you decide to keep a hand. Colors off only.
So these give the same numbers as the videos' own scripts:

    websim.py deck --curve 6 9 6 0 9 8 7 0      = shape.py deck --curve 6 9 6 0 9 8 7 0
    websim.py deck --colors GUR --duals 1 --two-color 9 --tapped 3 --commander 5
        = fixing.py deck --colors GUR --tower 1 --duals 6 --tapped-duals 3
    websim.py deck --lands 32 --mdfcs 4         = mdfc.py deck --lands 32 --mdfcs 4
    websim.py deck --lands 34 --fast chrome ritual
        = fastmana.py deck --cut-lands 2 --add chrome ritual
    websim.py hand --lands 2 --cards ritual     = fastmana.py hand --lands 2 --cards ritual

(A few of the color video's decks have a two-color card that costs 1 and needs
two mana. Here it needs one, so those decks come out up to about 0.1 mana
apart. See cap_pips in fixing.py.)

Land search takes a random basic, as in the hand videos. Same table rules as
every video: London mulligan, first mulligan free, everyone draws on turn 1,
12 turns of goldfish.

Other hands on the "Test a hand" tab use five-lands/fivelands.py (no colors)
and missing-color/missingcolor.py (colors) directly.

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
sys.path.insert(0, os.path.join(HERE, "..", "colors"))
sys.path.insert(0, os.path.join(HERE, "..", "five-lands"))
import curve  # noqa: E402
import colorsim  # noqa: E402
import fixing  # noqa: E402
from fivelands import FloodTally, parse_card  # noqa: E402
from missingcolor import ColorTally  # noqa: E402

# Random(seed + this) picks land searches: 7919 in the hand and color videos,
# 1000 in the curve shape video, 1,000,003 in the MDFC and fast mana videos.
SEARCH_SEED = {"biggest": 7919, "best": 1000}
EXTRAS_SEED = 1_000_003

FAST = curve.MOXES + curve.RITUALS      # also the order they sit in the deck
MDFC_LAND_UNTIL = 6                     # as in the MDFC video


def fast_counts(cards):
    """["ritual", "chrome", "ritual"] -> {"chrome": 1, "ritual": 2}, in FAST's order."""
    return {k: list(cards).count(k) for k in FAST if k in cards}


def plain_deck(lands=36, ramp=8, draw=10, avg=None, by_cost=None, tapped=0, fetches=0,
               mdfcs=0, mdfc_mv=3, mdfc_tapped=True, fast=None):
    """The 99 without colors. MDFCs and fast mana ({kind: copies}) are on top
    of the lands and take spell slots. The fast mana sits right behind the
    lands, as in fastmana.py, so the shuffles line up."""
    rm, dm, fast = curve.ramp_mix(ramp), curve.draw_mix(draw), dict(fast or {})
    n = sum(fast.values())
    if by_cost:
        slots = 99 - lands - ramp - draw - mdfcs - n
        if len(by_cost) != 8 or min(by_cost) < 0 or sum(by_cost) != slots:
            raise ValueError(f"the curve needs eight numbers that add up to {slots}")
        cv = {mv: k for mv, k in enumerate(by_cost, 1) if k}
    else:
        cv = curve.curve_for(avg, lands, {**rm, **fast}, dm, mdfcs, mdfc_mv) if avg is not None else None
    deck = curve.build_deck(lands, {curve.MOX: n, **rm}, dm, cv, tapped=tapped, fetches=fetches,
                            mdfcs=mdfcs, mdfc_mv=mdfc_mv, mdfc_tapped=mdfc_tapped)
    deck[lands:lands + n] = [(k, curve.COST[k]) for k in fast for _ in range(fast[k])]
    return deck


def as_kept(hand):
    """The hand the keep rule sees: an MDFC is a land, a Mox is a 2-mana rock."""
    return [(curve.LAND, 0) if c[0] in curve.MDFCS else
            (curve.ROCK, curve.COST[curve.ROCK]) if c[0] in curve.MOXES else c for c in hand]


def mulligan(deck, rng, mulls=0):
    """curve.mulligan with as_kept. mulls: mulligans already taken."""
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - 1)
        if to_bottom >= 4 or curve.keep_rule(as_kept(hand), mulls, to_bottom):
            kept = curve.bottom_cards(hand, to_bottom)
            rest = list(hand)
            for c in kept:
                rest.remove(c)
            return kept, lib + rest, mulls
        mulls += 1


def add_extras(t, r):
    """How the MDFCs, Moxes and rituals got used."""
    for k in ("mdfc_land", "mdfc_spell", "mox_played", "rituals_cast"):
        t.add(k, r[k])


def deck_test(lands=36, ramp=8, draw=10, avg=None, commander=4, tapped=0, fetches=0,
              colors="", duals=0, two_color=0, pips="normal", by_cost=None, fit=None,
              games=20000, seed=1, turns=curve.TURNS, colorless=0, mdfcs=0, mdfc_mv=3,
              mdfc_tapped=True, fast=()):
    """duals: lands that make all your colors. two_color: lands that make two of
    them. colorless: lands that make none. tapped: how many lands enter tapped
    (two-color ones first, then the ones that make all your colors, then
    basics). by_cost: eight numbers, how many spells cost 1, 2, ... 7 and 8+
    (instead of avg). mdfcs: spell/land cards on top of the lands. fast: Moxes
    and rituals, like ["chrome", "ritual", "ritual"]."""
    extras = bool(mdfcs or fast)
    if colors and extras:
        raise ValueError("MDFCs, Moxes and rituals only work with colors off")
    fit = fit or ("best" if by_cost else "biggest")
    rng = random.Random(seed)
    search = random.Random(seed + (EXTRAS_SEED if extras and fit == "biggest" else SEARCH_SEED[fit]))
    if colors:
        two_tapped = min(tapped, two_color) if len(colors) > 1 else 0
        deck = fixing.color_deck(plain_deck(lands, ramp, draw, avg, by_cost), colors=colors,
                                 tower=duals, duals=two_color - two_tapped,
                                 tapped_duals=two_tapped, more_tapped=tapped - two_tapped,
                                 fetches=fetches, pips=pips, cap_pips=True, colorless=colorless)
        t = ColorTally(turns, commander)
        for _ in range(games):
            h, lib, m = colorsim.mulligan(deck, rng, 0)
            t.game(colorsim.play(h, lib, commander, cmdr_colors=colors, deck_colors=colors,
                                 turns=turns, search_rng=search, fit=fit), m)
        plain = [c[:2] for c in deck]
    else:
        deck = plain_deck(lands, ramp, draw, avg, by_cost, tapped, fetches, mdfcs, mdfc_mv,
                          mdfc_tapped, fast_counts(fast))
        t = curve.Tally(turns, commander)
        for _ in range(games):
            h, lib, m = mulligan(deck, rng)
            r = curve.play(h, lib, commander, turns, search_rng=search, fit=fit,
                           mdfc_land_until=MDFC_LAND_UNTIL)
            t.game(r, m)
            if extras:
                add_extras(t, r)
        plain = deck
    r = t.result()
    r.update({"lands": lands, "ramp": ramp, "draw": draw, "commander": commander,
              "tapped": tapped, "fetches": fetches, "colors": colors, "duals": duals,
              "two_color": two_color, "colorless": colorless, "pips": pips, "fit": fit,
              "mdfcs": mdfcs, "avg": round(curve.avg_mv(plain), 3)})
    return r


def deal(deck, rng, lands, cards):
    """fastmana.py's deal: a seven with exactly this many lands and these cards,
    the rest random nonland cards (never an MDFC, since that's a land too). A
    card the deck doesn't have replaces a random spell."""
    pool = list(deck)
    rng.shuffle(pool)
    hand = []
    for c in [(curve.LAND, 0)] * lands + list(cards):
        if c not in pool:
            pool[next(i for i, x in enumerate(pool) if x[0] == curve.SPELL)] = c
        pool.remove(c)
        hand.append(c)
    not_random = curve.LANDS + curve.MDFCS
    for _ in range(7 - len(hand)):
        hand.append(pool.pop(next(i for i, c in enumerate(pool) if c[0] not in not_random)))
    rng.shuffle(pool)
    return hand, pool


def hand_test(lands=2, cards=(), deck_lands=36, ramp=8, draw=10, avg=None, commander=4,
              mdfcs=0, mdfc_mv=3, mdfc_tapped=True, fast=(), already_mulled=False,
              games=20000, seed=1, turns=curve.TURNS):
    """Keep this hand or mulligan it? cards: names (ritual, chrome, rock, mdfc)
    or mana values. The deck always has at least the MDFCs, Moxes and rituals
    that are in the hand, both ways."""
    cards, fast = list(cards), fast_counts(fast)
    have = fast_counts(cards)
    fast = {k: max(fast.get(k, 0), have.get(k, 0)) for k in FAST if k in fast or k in have}
    mdfcs = max(mdfcs, cards.count("mdfc"))
    named = [(curve.MDFC_T if mdfc_tapped else curve.MDFC, mdfc_mv) if c == "mdfc" else parse_card(c)
             for c in cards]
    deck = plain_deck(deck_lands, ramp, draw, avg, None, 0, 0, mdfcs, mdfc_mv, mdfc_tapped, fast)
    keep, mull = FloodTally(turns, commander), FloodTally(turns, commander)
    rng, search = random.Random(seed), random.Random(seed + EXTRAS_SEED)
    for _ in range(games):
        h, lib = deal(deck, rng, lands, named)
        r = curve.play(h, lib, commander, turns, search_rng=search, mdfc_land_until=MDFC_LAND_UNTIL)
        keep.game(r, 0)
        add_extras(keep, r)
        h, lib, m = mulligan(deck, rng, 2 if already_mulled else 1)
        r = curve.play(h, lib, commander, turns, search_rng=search, mdfc_land_until=MDFC_LAND_UNTIL)
        mull.game(r, m)
        add_extras(mull, r)
    return {"deck_avg": round(curve.avg_mv(deck), 3), "deck_lands": deck_lands, "ramp": ramp,
            "draw": draw, "commander": commander, "mdfcs": mdfcs, "fast": sum(fast.values()),
            "already_mulled": already_mulled, "games": games,
            "keep": keep.result(), "mulligan": mull.result()}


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
EXTRA_ROWS = [("MDFCs played as lands", "mdfc_land", "{:.2f}"),
              ("MDFCs cast as spells", "mdfc_spell", "{:.2f}"),
              ("Moxes played", "mox_played", "{:.2f}"),
              ("Rituals cast", "rituals_cast", "{:.2f}")]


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
    d.add_argument("--two-color", type=int, default=0,
                   help="with --colors: lands that make two of your colors")
    d.add_argument("--pips", choices=fixing.PIPS, default="normal",
                   help="with --colors: how many colored pips your spells need (see colors/fixing.py)")
    d.add_argument("--curve", type=int, nargs=8, default=None,
                   metavar=("N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"),
                   help="how many spells cost 1, 2, 3, 4, 5, 6, 7 and 8+ (instead of --avg)")
    d.add_argument("--fit", choices=("biggest", "best"), default=None,
                   help="which spells to cast (default: best with --curve, biggest without)")
    d.add_argument("--colorless", type=int, default=0,
                   help="with --colors: lands that only make colorless mana")
    h = sub.add_parser("hand", help="keep or mulligan a hand with MDFCs, Moxes or rituals")
    h.add_argument("--lands", type=int, default=2, help="lands in the hand")
    h.add_argument("--cards", nargs="*", default=[], metavar="CARD",
                   help="cards you name: mdfc, " + ", ".join(FAST) + ", rock, sol, draw2... or "
                        "mana values. The rest are random nonland cards")
    h.add_argument("--already-mulled", action="store_true",
                   help="free mulligan used: mulliganing goes to 6 cards")
    h.add_argument("--deck-lands", type=int, default=36)
    h.add_argument("--ramp", type=int, default=8)
    h.add_argument("--draw", type=int, default=10)
    h.add_argument("--avg", type=float, default=None)
    h.add_argument("--commander", type=int, default=4)
    for p in (d, h):
        p.add_argument("--mdfcs", type=int, default=0,
                       help="spell/land cards in the deck, on top of the lands")
        p.add_argument("--mdfc-mv", type=int, default=3, help="mana value of their spell side")
        p.add_argument("--mdfc-untapped", action="store_true",
                       help="their land side can enter untapped")
        p.add_argument("--fast", nargs="*", default=[], choices=FAST, metavar="CARD",
                       help="Moxes and rituals in the deck: " + ", ".join(FAST))
        p.add_argument("--games", type=int, default=20000)
        p.add_argument("--seed", type=int, default=1)
        p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    extra = dict(mdfcs=a.mdfcs, mdfc_mv=a.mdfc_mv, mdfc_tapped=not a.mdfc_untapped, fast=a.fast)
    if a.mode == "hand":
        try:
            r = hand_test(a.lands, a.cards, a.deck_lands, a.ramp, a.draw, a.avg, a.commander,
                          already_mulled=a.already_mulled, games=a.games, seed=a.seed, **extra)
        except ValueError as e:
            ap.error(str(e))
        if a.json:
            print(json.dumps(r, indent=2))
            sys.exit()
        k, m = r["keep"], r["mulligan"]
        print(f"Hand: {a.lands} lands + {' '.join(a.cards + ['random'])}. "
              f"{a.games:,} games each way.\n\n{'':34}{'Keep':>8}{'Mulligan':>10}")
        for label, key, fmt in ROWS + EXTRA_ROWS:
            print(f"{label:34}{fmt.format(k[key]):>8}{fmt.format(m[key]):>10}")
        diff = k["spent_t1_t8"] - m["spent_t1_t8"]
        verdict = "KEEP" if diff > 0.3 else "MULLIGAN" if diff < -0.3 else "COIN FLIP"
        print(f"\nVerdict: {verdict} (mana on spells turns 1-8, {diff:+.1f} for keeping)")
        sys.exit()
    try:
        r = deck_test(a.lands, a.ramp, a.draw, a.avg, a.commander, a.tapped, a.fetches,
                      a.colors.upper(), a.duals, a.two_color, a.pips, a.curve, a.fit,
                      a.games, a.seed, colorless=a.colorless, **extra)
    except ValueError as e:
        ap.error(str(e))
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    more = ([f"{a.mdfcs} MDFCs"] if a.mdfcs else []) + a.fast
    print(f"Deck: {a.lands} lands ({a.tapped} tapped, {a.fetches} fetchlands"
          + (f", {a.duals} make all of {r['colors']}, {a.two_color} make two of them, "
             f"{a.colorless} make colorless" if r["colors"] else "") + f"), {a.ramp} ramp, "
          f"{a.draw} draw, " + "".join(x + ", " for x in more) + f"average mana value {r['avg']:.2f}, {a.commander}-mana commander. "
          f"{a.games:,} games.\n")
    for label, key, fmt in ROWS + (COLOR_ROWS if r["colors"] else []) \
            + (EXTRA_ROWS if more else []):
        print(f"{label:34}{fmt.format(r[key]):>8}")
