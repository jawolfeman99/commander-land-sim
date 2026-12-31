#!/usr/bin/env python3
"""
Checks the lands-in-2-to-5-colors video against a rerun where a two-color card
that costs 1 needs one pip instead of two. (A 1-mana card with two pips can't
exist in Magic, and the published sim tapped nearly all your mana for it.)

    python3 run_experiments.py --cap-pips --out data_cap_pips --only 1_lands_by_colors.csv
    python3 run_experiments.py --cap-pips --out data_cap_pips --only 7_ur_dragon.csv
    python3 compare_cap_pips.py               # the tables in one_mana_card_check.md

Reads data/ (published) and data_cap_pips/ (corrected). Only those two files
hold decks with such a card; this script rebuilds every deck to confirm it.
Same shuffles in both runs.
"""
import csv
import os

from fixing import SPELL, make_deck

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ("1_lands_by_colors.csv", "2_duals.csv", "3_towers.csv", "4_pips.csv",
         "5_tapped_duals.csv", "6_rocks_for_lands.csv", "7_ur_dragon.csv")
RERUN = ("1_lands_by_colors.csv", "7_ur_dragon.csv")


def read(folder, name):
    with open(os.path.join(HERE, folder, name)) as f:
        return list(csv.DictReader(f))


def bad_cards(r):
    """How many 1-mana cards with two pips the published deck in row r holds."""
    rocks = int(r["rocks_for_lands"])
    deck = make_deck(int(r["lands"]), int(r["ramp"]) - rocks, int(r["draw"]), None, rocks,
                     colors=r["colors"], tower=int(r["tower"]), duals=int(r["duals"]),
                     tapped_duals=int(r["tapped_duals"]), pips=r["pips"])
    return sum(c[0] == SPELL and len(c[2]) > c[1] for c in deck)


def val(rows, key, **match):
    for r in rows:
        if all(r[k] == str(v) for k, v in match.items()):
            return float(r[key])
    raise KeyError(match)


def numbers(folder):
    """Every number the script says or a chart shows that comes from the two
    rerun files, keyed by a short name."""
    lands, urd = read(folder, RERUN[0]), read(folder, RERUN[1])
    n = {}
    for c in range(1, 6):
        for key, lab, form in (("spent_t1_t8", "mana on spells T1-8", "{:.1f}"),
                               ("cmdr_by_t5", "commander by T5", "{:.0%}"),
                               ("colors_by_t3", "every color by T3", "{:.0%}")):
            n[f"{c} color{'' if c == 1 else 's'}, 36 lands: {lab}"] = form.format(val(lands, key, n_colors=c, lands=36))
    for c in range(1, 6):
        ys = {L: val(lands, "spent_t1_t8", n_colors=c, lands=L) for L in range(33, 43)}
        best = max(ys, key=ys.get)
        n[f"{c} color{'' if c == 1 else 's'}: best land count (gold dot)"] = str(best)
        n[f"{c} color{'' if c == 1 else 's'}: best count vs 36 lands"] = f"{ys[best] - ys[36]:+.2f}"
        n[f"{c} color{'' if c == 1 else 's'}: best minus worst, 33 to 42 lands"] = f"{ys[best] - min(ys.values()):.2f}"
    n["5 colors, 36 to 39 lands"] = "{:+.2f}".format(
        val(lands, "spent_t1_t8", n_colors=5, lands=39)
        - val(lands, "spent_t1_t8", n_colors=5, lands=36))
    for name, lab in (("budget", "basics"), ("some", "some fixing"), ("lots", "lots of fixing")):
        for ramp in range(8, 25, 2):
            v = val(urd, "cmdr_by_t7", tag=f"9-drop, {name} fixing, {ramp} ramp, 36 lands")
            n[f"Ur-Dragon, {lab}, {ramp} ramp: out by T7"] = f"{v:.0%}"
    v = val(urd, "cmdr_by_t7", tag="9-drop, budget fixing, 18 ramp, 38 lands")
    n["Ur-Dragon, basics, 18 ramp, 38 lands: out by T7"] = f"{v:.0%}"
    spent = {k: val(urd, "spent_t1_t8", tag=f"9-drop, {k} fixing, 18 ramp, 36 lands")
             for k in ("budget", "lots")}
    n["Ur-Dragon, basics, 18 ramp: mana on spells T1-8"] = f"{spent['budget']:.1f}"
    n["Ur-Dragon, lots of fixing, 18 ramp: mana on spells T1-8"] = f"{spent['lots']:.1f}"
    n["Ur-Dragon, 18 ramp: lots of fixing vs basics"] = f"{spent['lots'] - spent['budget']:+.2f}"
    return n


def main():
    print("| File | Decks | Decks with a bad card |")
    print("|---|---|---|")
    for name in FILES:
        rows = read("data", name)
        bad = [bad_cards(r) for r in rows]
        print(f"| {name} | {len(rows)} | {sum(b > 0 for b in bad)} |")
        if name not in RERUN:
            assert not any(bad), f"{name} needs a rerun too"
            continue
        for r, new, b in zip(rows, read("data_cap_pips", name), bad):
            assert r["tag"] == new["tag"]
            assert b or r == new, f"{r['tag']} has no bad card but changed"
    pub, fix = numbers("data"), numbers("data_cap_pips")
    print("\n| Number in the video or its charts | Published | Corrected |")
    print("|---|---|---|")
    for k in pub:
        print(f"| {k} | {pub[k]} | {fix[k]}{'' if pub[k] == fix[k] else ' *'} |")
    print("\n`*` = differs at the precision shown.\n")
    print("Largest change in any deck, per measure (corrected minus published):\n")
    for name in RERUN:
        pairs = list(zip(read("data", name), read("data_cap_pips", name)))
        for key in ("spent_t1_t6", "spent_t1_t8", "spent_t1_t10", "cmdr_turn", "cmdr_by_t7"):
            d, tag = max(((float(b[key]) - float(a[key]), a["tag"]) for a, b in pairs),
                         key=lambda x: abs(x[0]))
            print(f"- {name} {key}: {d:+.4f} ({tag})")


if __name__ == "__main__":
    main()
