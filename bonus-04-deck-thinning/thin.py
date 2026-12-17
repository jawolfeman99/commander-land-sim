#!/usr/bin/env python3
"""
Do fetchlands thin your deck?

A viewer question, asked twice: once on the land count video ("cracking a
fetchland pulls lands out of your deck, how does that change the land
math?") and once on the ramp video ("what does pulling lands out with
Cultivate or a fetch do to your chances of drawing a spell?").

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py). Same table rules as
every earlier video: London mulligan, first mulligan free, everyone draws on
turn 1. Games run 12 turns.

New here: some of your lands can be fetchlands. A fetch is played first when
you have one and cracked right away: a basic leaves your library and comes
in untapped. Rampant Growth and Cultivate (and Kodama's Reach, which plays
the same) already took their lands from your library in the earlier videos.
--no-ramp-thin is a what-if where those lands come from outside the game,
so you can see what the thinning part alone is worth.

Every deck is played with the same shuffles, so a fetch deck and the same
deck with basics see the same cards in the same order.

    python3 thin.py deck --fetches 10 --compare     # 10 fetches next to 10 basics
    python3 thin.py deck --cult 6 --compare-thin    # 6 Cultivates, with and without the thinning
    python3 thin.py odds --lands 36 --turn 6        # your next draw, before and after thinning

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (CULT, DORK, GROWTH, ROCK, SOL, TURNS, Tally,  # noqa: E402
                   avg_mv, build_deck, draw_mix, mulligan, play, ramp_mix)


def ramp_custom(sol=1, rocks=0, dorks=0, growth=0, cult=0):
    return {SOL: sol, ROCK: rocks, DORK: dorks, GROWTH: growth, CULT: cult}


class ThinTally(Tally):
    """The curve tally plus: lands drawn, lands thinned, land drops on time,
    and the share of each turn's draws that were lands."""

    def game(self, r, mulls):
        super().game(r, mulls)
        a = self.add
        a("thinned", r["thinned"])
        a("cmdr_by_t4", r["cmdr_turn"] <= 4)
        for T in (4, 6, 8, 10, 12):
            a(f"land_draws_t1_t{T}", r["land_draws"][T - 1])
            a(f"spell_draws_t1_t{T}", r["drawn"][T - 1] - r["land_draws"][T - 1])
        a("missed_t1_t4", r["missed"][3])
        a("missed_t1_t8", r["missed"][7])
        for t in range(1, self.turns + 1):
            a(f"lands_ok_t{t}", r["lands"][t - 1] >= t)
            prev_d = r["drawn"][t - 2] if t > 1 else 0
            prev_l = r["land_draws"][t - 2] if t > 1 else 0
            a(f"draws_t{t}", r["drawn"][t - 1] - prev_d)
            a(f"ldraws_t{t}", r["land_draws"][t - 1] - prev_l)

    def result(self):
        r = super().result()
        for t in range(1, self.turns + 1):
            d = r.pop(f"draws_t{t}")
            r[f"land_share_t{t}"] = r.pop(f"ldraws_t{t}") / d if d else 0
        return r


def deck_test(fetches=0, lands=36, ramp=8, draw=10, commander=4, ramp_thins=True,
              games=20000, seed=1, turns=TURNS, search="random", curve=None,
              cmdr_ability=None):
    """Whole games with the mulligan rule. fetches: how many of the lands are
    fetchlands. ramp: a count (the earlier videos' typical mix) or a dict of
    kinds. Same seed, same shuffles for every deck of the same size.
    search: "random" takes a random basic when you search (you shuffle after),
    "next" takes the next basic in the library as the earlier videos did.
    curve: {mana value: count} for the other spells (default: a typical curve).
    cmdr_ability: what your commander does once cast (see curve.play)."""
    rm = ramp if isinstance(ramp, dict) else ramp_mix(ramp)
    deck = build_deck(lands, rm, draw_mix(draw), curve, fetches=fetches)
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if search == "random" else None
    t = ThinTally(turns, commander)
    for _ in range(games):
        h, lib, m = mulligan(deck, rng)
        t.game(play(h, lib, commander, turns, ramp_thins=ramp_thins, search_rng=srng,
                    cmdr_ability=cmdr_ability), m)
    r = t.result()
    r.update({"fetches": fetches, "lands": lands, "draw": draw, "commander": commander,
              "ramp_thins": ramp_thins, "search": search, "deck_avg": round(avg_mv(deck), 3),
              "ramp": sum(rm.values()), **{f"n_{k}": rm.get(k, 0) for k in rm}})
    return r


def next_draw_odds(lands=36, turn=6, thinned=1):
    """Exact odds your draw on a given turn is a land, averaged over every
    way the game can go before it (you saw 7 cards plus one a turn), with and
    without some basics already pulled out of the library."""
    seen = 7 + turn - 1
    left = 99 - seen
    lands_left = lands * left / 99          # what's left on average
    before = lands_left / left
    after = (lands_left - thinned) / (left - thinned)
    return before, after


ROWS = [("Lands pulled from your library", "thinned", "{:.2f}"),
        ("Lands drawn, turns 1-6", "land_draws_t1_t6", "{:.2f}"),
        ("Lands drawn, turns 1-12", "land_draws_t1_t12", "{:.2f}"),
        ("Spells drawn, turns 1-12", "spell_draws_t1_t12", "{:.2f}"),
        ("Missed land drops, turns 1-4", "missed_t1_t4", "{:.3f}"),
        ("Missed land drops, turns 1-8", "missed_t1_t8", "{:.3f}"),
        ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.2f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.2f}"),
        ("Mana on spells, turns 1-12", "spent_t1_t12", "{:.2f}"),
        ("Spells cast, turns 1-12", "cast_t1_t12", "{:.2f}")]


def table(cols):
    """cols: list of (heading, result)."""
    print(f"{'':34}" + "".join(f"{h:>13}" for h, _ in cols)
          + (f"{'Change':>10}" if len(cols) == 2 else ""))
    for label, key, fmt in ROWS:
        vals = [r[key] for _, r in cols]
        line = f"{label:34}" + "".join(f"{fmt.format(v):>13}" for v in vals)
        if len(cols) == 2:
            d = vals[0] - vals[1]
            line += f"{('{:+.1%}' if '%' in fmt else '{:+.2f}').format(d):>10}"
        print(line)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--fetches", type=int, default=0, help="how many of your lands are fetchlands")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--ramp", type=int, default=8, help="ramp in the typical mix (default 8)")
    for k, h in (("rocks", "2-mana rocks"), ("dorks", "1-mana dorks"),
                 ("growth", "Rampant Growth"), ("cult", "Cultivate / Kodama's Reach")):
        d.add_argument(f"--{k}", type=int, default=None, help=h + " (sets the ramp yourself, plus Sol Ring)")
    d.add_argument("--no-ramp-thin", action="store_true",
                   help="what-if: land ramp makes its lands instead of taking them from your library")
    d.add_argument("--compare", action="store_true",
                   help="also play the same deck with basics instead of fetches")
    d.add_argument("--compare-thin", action="store_true",
                   help="also play the same deck with land ramp that doesn't thin")
    d.add_argument("--draw", type=int, default=10)
    d.add_argument("--commander", type=int, default=4)
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    o = sub.add_parser("odds", help="your next draw, before and after thinning")
    o.add_argument("--lands", type=int, default=36)
    o.add_argument("--turn", type=int, default=6)
    o.add_argument("--thinned", type=int, default=1, help="basics already pulled out")
    a = ap.parse_args()
    if a.mode == "odds":
        b, f = next_draw_odds(a.lands, a.turn, a.thinned)
        print(f"{a.lands} lands, your turn {a.turn} draw.")
        print(f"  Chance it's a land, nothing thinned:      {b:.1%}")
        print(f"  Chance it's a land, {a.thinned} land(s) thinned:   {f:.1%}")
        print(f"  Change: {100 * (f - b):+.2f} percentage points")
        sys.exit()
    own = any(getattr(a, k) is not None for k in ("rocks", "dorks", "growth", "cult"))
    ramp = (ramp_custom(1, a.rocks or 0, a.dorks or 0, a.growth or 0, a.cult or 0)
            if own else a.ramp)
    kw = dict(lands=a.lands, ramp=ramp, draw=a.draw, commander=a.commander,
              games=a.games, seed=a.seed)
    r = deck_test(a.fetches, ramp_thins=not a.no_ramp_thin, **kw)
    cols = [("This deck", r)]
    if a.compare:
        cols.append(("Basics", deck_test(0, ramp_thins=not a.no_ramp_thin, **kw)))
    elif a.compare_thin:
        cols.append(("No thinning", deck_test(a.fetches, ramp_thins=False, **kw)))
    if a.json:
        print(json.dumps({h: c for h, c in cols}, indent=2))
        sys.exit()
    print(f"Deck: {a.lands} lands ({a.fetches} fetchlands), {r['ramp']} ramp "
          f"(Rampant Growth {r.get('n_growth', 0)}, Cultivate {r.get('n_cultivate', 0)}), "
          f"{a.draw} draw, average mana value {r['deck_avg']:.2f}, {a.commander}-mana commander.")
    print(f"{a.games:,} games, {TURNS} turns."
          + ("" if r["ramp_thins"] else " Land ramp doesn't thin (what-if).") + "\n")
    table(cols)
