#!/usr/bin/env python3
"""
How many lands, and how much fixing, do you need in 2, 3, 4 or 5 colors?

Monte Carlo goldfish sim for a 99-card Commander deck in one to five colors.
It uses the mana curve episode's deck and play rules (../curve/curve.py) with
the colored mana from the missing color episode (../missing-color/colorsim.py).
Same table rules as every earlier video: London mulligan, first mulligan
free, everyone draws on turn 1. Games run 12 turns.

What this file adds is the mana base and the pips:

  - Basics split evenly between your colors.
  - "Tower" lands make every color, untapped (Command Tower, Exotic Orchard).
  - Duals make two of your colors. Untapped ones (shocklands, painlands) or
    tapped ones (Guildgates, gain lands). They spread over the color pairs
    so every color gets the same number.
  - Spells: 10% need two colors (a random pair of yours), the rest need one.
    How many pips a one-color spell needs is the pip profile:
        single   every one-color spell needs one pip (2G, 4U)
        normal   a quarter of those costing 3+ need two (3GG), as in ep 10
        CC       half of those costing 2+ need two (1GG, 3UU)
        CCC      half of those costing 2 need two, half of those costing
                 3+ need three (GGG, 2UUU)
  - Ramp is green, draw is blue (mono-color: both your color). Rocks cost
    generic mana; Sol Ring makes colorless, the other rocks make any of your
    colors (Arcane Signet, Fellwar Stone).
  - Your commander needs one pip of each of its colors.

    python3 fixing.py deck --colors GUR                    # 3 colors, basics + 1 tower
    python3 fixing.py deck --colors GUR --duals 9          # 9 untapped duals
    python3 fixing.py deck --colors GUR --tapped-duals 6   # 6 tapped duals
    python3 fixing.py deck --colors WUBRG --commander 9 --ramp 16   # Ur-Dragon
    python3 fixing.py deck --colors GU --pips CCC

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
from curve import (CULT, DORK, DRAWS, GROWTH, LAND, ROCK, SOL, SPELL,  # noqa: E402
                   TAPLAND, Tally, avg_mv, build_deck, curve_for, draw_mix, ramp_mix)
from colorsim import (FETCH, TURNS, drop_colors, even_split, fit_gold,  # noqa: E402
                      is_land, mulligan, pair_order, pay_plan, play)

PIPS = ("single", "normal", "CC", "CCC")


def weighted_split(k, colors, weights):
    """k cards spread over colors by weight (largest remainder)."""
    raw = [k * w / sum(weights) for w in weights]
    got = [int(x) for x in raw]
    for i in sorted(range(len(raw)), key=lambda i: got[i] - raw[i])[:k - sum(got)]:
        got[i] += 1
    return [col for col, g in zip(colors, got) for _ in range(g)]


def color_deck(deck, colors="GUR", tower=1, duals=0, tapped_duals=0, pips="normal",
               gold=0.1, ramp_color=None, draw_color=None, seed=0, fetches=0,
               more_tapped=0, cap_pips=False, colorless=0,
               land_list=None, split=None, no_color=None, gold_fits=False):
    """Give curve.build_deck's 99 cards a mana base and pips (see the top of
    the file).

    Added for the web page (off by default, so episode 11's decks don't change):
    fetches      lands that are fetchlands. They come out of the basics.
    more_tapped  lands that enter tapped besides the tapped duals: tower lands
                 first, then basics, one color after another.
    cap_pips     a two-color card that costs 1 needs one pip, not two. Without
                 it such a card can't exist in Magic, and playing one taps
                 nearly all your mana. Episode 11's decks have none at 36
                 lands and 8 ramp, and one or two at some other counts.
    colorless    lands that only make colorless mana, untapped (War Room,
                 Reliquary Tower). They come out of the basics.

    land_list and split (added for the deck simulator, off by default, as in
    ../missing-color/colorsim.py) describe a real deck: land_list is the
    colors each land makes, one string per land ("GU" for a dual, "" for
    Rogue's Passage), in place of tower, duals, tapped_duals and basics;
    split is the weight of each color among the one-color spells (default
    even). no_color is the share of the cards that need no color, by kind
    (default none): see colorsim.drop_colors. gold_fits: only spells that
    cost two or more are gold (see colorsim.fit_gold), where cap_pips turns a
    cheaper gold card into a one-color one."""
    n = len(colors)
    if pips not in PIPS:
        raise ValueError(f"pips must be one of {PIPS}")
    ramp_color = ramp_color or ("G" if "G" in colors else colors[0])
    draw_color = draw_color or ("U" if "U" in colors else colors[-1])
    rng = random.Random(seed)
    lands = [c for c in deck if c[0] == LAND]
    if n == 1:
        tower, duals, tapped_duals = 0, 0, 0
    if tower + duals + tapped_duals + fetches + colorless > len(lands):
        raise ValueError("more fixing lands than lands")
    order = pair_order(colors)
    out = [(LAND, 0, colors)] * tower
    have = {c: tower for c in colors}
    for i in range(duals):
        p = order[i % len(order)]
        out.append((LAND, 0, p))
    for i in range(tapped_duals):
        # Tapped duals start where the untapped ones stopped, so a deck with
        # both covers the pairs evenly.
        p = order[(duals + i) % len(order)]
        out.append((TAPLAND, 0, p))
    for c in out:
        for col in c[2]:
            if c[2] != colors:
                have[col] += 1
    basics = even_split(len(lands) - len(out) - fetches - colorless, colors, have)
    if more_tapped > tower + len(basics):
        raise ValueError("more tapped lands than lands that can be tapped")
    out += [(LAND, 0, col) for col in basics]
    # The tower lands sit at the front, the basics at the back. even_split
    # deals the last basics out in turns, so taking them from the end keeps
    # the tapped ones spread over the colors.
    spots = list(range(tower)) + list(range(len(out) - 1, len(out) - 1 - len(basics), -1))
    for i in spots[:more_tapped]:
        out[i] = (TAPLAND, 0, out[i][2])
    out += [(FETCH, 0, "")] * fetches + [(LAND, 0, "")] * colorless
    if land_list is not None:
        if len(land_list) != len(lands):
            raise ValueError(f"land_list has {len(land_list)} lands, the deck {len(lands)}")
        out = [(LAND, 0, made) for made in land_list]

    spells = [c for c in deck if c[0] == SPELL]
    ngold = round(gold * len(spells)) if n > 1 else 0
    one = [colors[i % n] for i in range(len(spells) - ngold)]
    if split is not None:
        one = weighted_split(len(one), colors, split)
    labels = ["".join(sorted(rng.sample(colors, 2), key=colors.index))
              for _ in range(ngold)] + one
    rng.shuffle(labels)
    if gold_fits:
        labels = fit_gold(spells, labels, rng)

    def double(min_mv, share, times):
        idx = [i for i, (c, lab) in enumerate(zip(spells, labels))
               if len(lab) == 1 and c[1] >= min_mv and c[1] >= times]
        for i in rng.sample(idx, round(share * len(idx))):
            labels[i] = labels[i] * times

    if pips == "normal":
        double(3, 0.25, 2)
    elif pips == "CC":
        double(2, 0.5, 2)
    elif pips == "CCC":
        idx2 = [i for i, (c, lab) in enumerate(zip(spells, labels)) if len(lab) == 1 and c[1] == 2]
        for i in rng.sample(idx2, round(0.5 * len(idx2))):
            labels[i] = labels[i] * 2
        double(3, 0.5, 3)
    if cap_pips:
        labels = [lab[:c[1]] for c, lab in zip(spells, labels)]
    for c, lab in zip(spells, labels):
        out.append((SPELL, c[1], lab))
    for c in deck:
        if c[0] in (SOL, ROCK):
            out.append((c[0], c[1], ""))
        elif c[0] in (DORK, GROWTH, CULT):
            out.append((c[0], c[1], ramp_color))
        elif c[0] in DRAWS:
            out.append((c[0], c[1], draw_color))
    if len(out) != len(deck):
        raise ValueError("lost a card")
    return drop_colors(out, no_color, rng)


def make_deck(lands=36, ramp=8, draw=10, avg=None, rocks_for_lands=0, curve=None, **color_kw):
    """rocks_for_lands: cut that many basics for that many more 2-mana rocks
    (Arcane Signet), on top of the ramp. Added for the deck simulator: ramp
    and draw can be a dict of kinds ({ROCK: 5, SOL: 1}) in place of a count,
    and curve is the other spells ({mana value: count}) in place of avg."""
    rm = dict(ramp) if isinstance(ramp, dict) else ramp_mix(ramp)
    dm = draw if isinstance(draw, dict) else draw_mix(draw)
    rm[ROCK] = rm.get(ROCK, 0) + rocks_for_lands
    lands -= rocks_for_lands
    if avg is not None:
        curve = curve_for(avg, lands, rm, dm)
    return color_deck(build_deck(lands, rm, dm, curve), **color_kw)


class ColorTally(Tally):
    """The curve episode's tally plus color stats."""

    def __init__(self, turns, cmdr_turn, colors):
        super().__init__(turns, cmdr_turn)
        self.colors = colors
        self.green = "G" if "G" in colors else colors[0]

    def game(self, r, mulls):
        super().game(r, mulls)
        a = self.add
        for T in range(3, 11):
            a(f"cmdr_by_t{T}", r["cmdr_turn"] <= T)
        a("colors_turn", r["colors_turn"])
        for T in (2, 3, 4, 5, 6, 8):
            a(f"colors_by_t{T}", r["colors_turn"] <= T)
        for T in (3, 4, 5, 6, 8):
            a(f"color_stuck_t{T}", r["stuck"][T - 1])
        for T in (3, 4, 5):
            a(f"spent_t1_t{T}", r["spent"][T - 1])
        # Could you cast a 1G spell (Rampant Growth) on turn 2, and a 2-mana
        # spell of each of your colors on turn 2 and 3?
        p2, p3 = list(r["pool"][1]), list(r["pool"][2])
        a("green_t2", pay_plan(p2, self.green, 1) is not None)
        a("each_t2", sum(pay_plan(p2, c, 1) is not None for c in self.colors) / len(self.colors))
        a("each_t3", sum(pay_plan(p3, c, 2) is not None for c in self.colors) / len(self.colors))
        a("each2_t4", sum(pay_plan(list(r["pool"][3]), c * 2, 2) is not None
                          for c in self.colors) / len(self.colors))


def deck_test(colors="GUR", lands=36, ramp=8, draw=10, avg=None, commander=5,
              cmdr_colors=None, games=20000, seed=1, turns=TURNS, rocks_for_lands=0,
              partner=None, **color_kw):
    """Whole games with the mulligan rule. cmdr_colors: your commander's
    pips (default one of each color). partner (added for the deck
    simulator): a second commander, (its mana value, its pips); see
    colorsim.play. ramp, draw and color_kw's curve: see make_deck."""
    rng = random.Random(seed)
    search = random.Random(seed + 7919)
    deck = make_deck(lands, ramp, draw, avg, rocks_for_lands, colors=colors, **color_kw)
    cmdr_colors = colors if cmdr_colors is None else cmdr_colors
    if len(cmdr_colors) > commander:
        raise ValueError("commander needs more pips than its mana value")
    t = ColorTally(turns, commander, colors)
    for _ in range(games):
        h, lib, m = mulligan(deck, rng, 0)
        t.game(play(h, lib, commander, cmdr_colors=cmdr_colors, deck_colors=colors,
                    turns=turns, search_rng=search, partner=partner), m)
    r = t.result()
    ramp, draw = (sum(n.values()) if isinstance(n, dict) else n for n in (ramp, draw))
    land_cards = [c for c in deck if is_land(c)]
    r.update({"colors": colors, "lands": lands, "ramp": ramp + rocks_for_lands,
              "rocks_for_lands": rocks_for_lands, "draw": draw, "commander": commander,
              "avg": round(avg_mv([c[:2] for c in deck]), 3),
              "tower": color_kw.get("tower", 1) if len(colors) > 1 else 0,
              "duals": color_kw.get("duals", 0) if len(colors) > 1 else 0,
              "tapped_duals": sum(c[0] == TAPLAND for c in land_cards),
              "pips": color_kw.get("pips", "normal")})
    return r


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Commander out by turn 5", "cmdr_by_t5", "{:.1%}"),
        ("Commander out by turn 7", "cmdr_by_t7", "{:.1%}"),
        ("Every color by turn 3", "colors_by_t3", "{:.1%}"),
        ("Every color by turn 5", "colors_by_t5", "{:.1%}"),
        ("Could cast a 1G spell on turn 2", "green_t2", "{:.1%}"),
        ("Cards stuck (wrong color), T5", "color_stuck_t5", "{:.2f}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--colors", default="GUR", help="your colors, e.g. GU, GUR, WUBRG")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--tower", type=int, default=1,
                   help="lands that make every color, untapped (default 1: Command Tower)")
    d.add_argument("--duals", type=int, default=0, help="untapped lands making two colors")
    d.add_argument("--tapped-duals", type=int, default=0, help="tapped lands making two colors")
    d.add_argument("--pips", default="normal", choices=PIPS)
    d.add_argument("--ramp", type=int, default=8)
    d.add_argument("--rocks-for-lands", type=int, default=0,
                   help="cut this many basics for this many more Arcane Signets")
    d.add_argument("--draw", type=int, default=10)
    d.add_argument("--avg", type=float, default=None)
    d.add_argument("--commander", type=int, default=5)
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = deck_test(a.colors, a.lands, a.ramp, a.draw, a.avg, a.commander, games=a.games,
                  seed=a.seed, rocks_for_lands=a.rocks_for_lands, tower=a.tower,
                  duals=a.duals, tapped_duals=a.tapped_duals, pips=a.pips)
    if a.json:
        print(json.dumps(r, indent=2))
        sys.exit()
    print(f"Deck: {a.colors}, {a.lands} lands ({r['tower']} make every color, {a.duals} untapped "
          f"duals, {a.tapped_duals} tapped duals), {r['ramp']} ramp, {a.draw} draw, "
          f"average mana value {r['avg']:.2f}, pips {a.pips}, {a.commander}-mana commander. "
          f"{a.games:,} games.\n")
    for label, key, fmt in ROWS:
        print(f"{label:34}{fmt.format(r[key]):>8}")
