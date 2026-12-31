#!/usr/bin/env python3
"""
Checks that colorsim.play with no colors plays exactly the same games as
../curve/curve.py's play (same shuffles, same land searches, same results),
with and without tapped lands and fetchlands.

    python3 check_same.py            # 20,000 games per deck
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "curve"))
import curve  # noqa: E402
import colorsim  # noqa: E402

KEYS = ("lands", "mana", "spent", "wasted", "drawn", "gas", "discards", "missed",
        "empty", "cast", "idle", "dead", "land_draws", "cmdr_turn", "thinned")


def check(games=20000, fit="biggest", **deck_kw):
    rm, dm = curve.ramp_mix(deck_kw.get("ramp", 8)), curve.draw_mix(deck_kw.get("draw", 10))
    base = curve.build_deck(deck_kw.get("lands", 36), rm, dm,
                            curve.curve_for(deck_kw["avg"], deck_kw.get("lands", 36), rm, dm)
                            if "avg" in deck_kw else None,
                            tapped=deck_kw.get("tapped", 0), fetches=deck_kw.get("fetches", 0))
    plain = colorsim.plain_deck(base)
    cmdr = deck_kw.get("commander", 4)
    r1, r2 = random.Random(5), random.Random(5)
    s1, s2 = random.Random(9), random.Random(9)
    for g in range(games):
        h, lib, _ = curve.mulligan(base, r1)
        a = curve.play(h, lib, cmdr, search_rng=s1, fit=fit)
        h, lib, _ = colorsim.mulligan(plain, r2, 0)
        b = colorsim.play(h, lib, cmdr, cmdr_colors="", deck_colors="*", search_rng=s2,
                          fit=fit)
        for k in KEYS:
            if a[k] != b[k]:
                sys.exit(f"game {g}: {k} differs\n{a[k]}\n{b[k]}")
    print(f"same: {games:,} games, {deck_kw or 'base deck'}"
          + (", best fit" if fit == "best" else ""))


if __name__ == "__main__":
    check()
    check(ramp=16, draw=20, commander=6)
    check(lands=32, avg=2.6, ramp=4, draw=4, commander=2)
    # Tapped lands and fetchlands (added for the website): same games as
    # curve.py's smart tapped land rule and fetchlands.
    check(tapped=10)
    check(fetches=8, ramp=12)
    check(tapped=6, fetches=6, lands=38, commander=5)
    # Episode 12's casting rule (added for the website).
    check(fit="best")
    check(fit="best", avg=3.8, ramp=14, draw=16, commander=6)
    check(fit="best", tapped=6, fetches=4, avg=3.0)
