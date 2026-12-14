#!/usr/bin/env python3
"""
Runs the Sisko list through every earlier folder's sim.

The earlier sims don't read card names: they play a deck made of lands,
ramp, draw and a spell curve. This script counts those in decklist.txt, then
asks each folder the question it was built for, with this deck's numbers.

    python3 other_sims.py                 # 20,000 games per run
    python3 other_sims.py --games 3000    # quick look

Writes data/other_sims.csv. Only needs the Python standard library.
"""
import argparse
import csv
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import sisko as S  # noqa: E402

# How the earlier sims' card kinds map onto this list.
SOL = ["Sol Ring"]
ROCKS = ["Arcane Signet", "S.H.I.E.L.D. Spy Satellite", "Ornithopter of Paradise",
         "Commander's Sphere", "Chromatic Lantern"]   # 3-mana rocks counted as 2-mana ones
DORKS = ["Birds of Paradise", "Xenobotanist"]
GROWTH = ["Farseek", "Nature's Lore", "Three Visits"]
ENGINES = ["Black Market Connections", "Seven of Nine", "Welcoming Vampire",
           "Captain Janeway, Endgame"]
DRAW2 = ["Witherbloom Charm"]
DRAW3 = ["Jeska's Will"]


def load(folder, mod):
    path = os.path.join(ROOT, folder, mod + ".py")
    sys.path.insert(0, os.path.join(ROOT, folder))
    spec = importlib.util.spec_from_file_location(mod, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[mod] = m
    spec.loader.exec_module(m)
    return m


def profile(deck):
    n = lambda names: sum(deck.count(x) for x in names)  # noqa: E731
    lands = [c for c in deck if S.is_land(c)]
    tapped = [c for c in lands if S.LAND_INFO[c][1]]
    fixed = set(SOL + ROCKS + DORKS + GROWTH + ENGINES + DRAW2 + DRAW3)
    curve = {}
    for c in deck:
        if not S.is_land(c) and c not in fixed:
            mv = min(8, max(1, S.MV[c]))
            curve[mv] = curve.get(mv, 0) + 1
    nonland = [S.MV[c] for c in deck if not S.is_land(c)]
    return {
        "lands": len(lands), "tapped": len(tapped),
        "fetches": sum(1 for c in lands if c in S.SAC_LAND),
        "sol": n(SOL), "rocks": n(ROCKS), "dorks": n(DORKS), "growth": n(GROWTH),
        "ramp": n(SOL + ROCKS + DORKS + GROWTH),
        "engine": n(ENGINES), "draw2": n(DRAW2), "draw3": n(DRAW3),
        "draw": n(ENGINES + DRAW2 + DRAW3),
        "avg": sum(nonland) / len(nonland), "curve": curve, "commander": S.MV[S.COMMANDER],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=20000)
    ap.add_argument("--list", default=os.path.join(HERE, "decklist.txt"))
    a = ap.parse_args()
    g = a.games
    p = profile(S.read_list(a.list))
    print(f"Your list as the earlier sims see it: {p['lands']} lands ({p['tapped']} enter tapped, "
          f"{p['fetches']} fetch a basic), {p['ramp']} ramp (Sol Ring, {p['rocks']} rocks, "
          f"{p['dorks']} dorks, {p['growth']} land ramp), {p['draw']} draw, nonland average "
          f"mana value {p['avg']:.2f}, commander mana value {p['commander']}. {g:,} games per run.\n")
    rows = []

    def out(folder, question, answer, value=""):
        rows.append({"folder": folder, "question": question, "answer": answer, "value": value})
        print(f"[{folder}] {question}\n    {answer}")

    curve = load("curve", "curve")
    ramp = {curve.SOL: p["sol"], curve.ROCK: p["rocks"], curve.DORK: p["dorks"],
            curve.GROWTH: p["growth"], curve.CULT: 0}
    draw = {curve.ENGINE: p["engine"], curve.DRAW2: p["draw2"], curve.DRAW3: p["draw3"],
            curve.CANTRIP: 0, curve.VALUE: 0}
    cmd = p["commander"]

    # Root: land count.
    m = load(".", "landsim")
    r = m.simulate(p["lands"], rocks=p["rocks"], draw=p["draw2"], games=g)
    out("landsim", "How often is your mana at least the turn number?",
        "  ".join(f"T{t}: {r['p_on_curve'][t - 1]:.0%}" for t in (2, 3, 4, 5, 6))
        + f"; every land drop through T4: {r['p_all_land_drops'][3]:.0%}",
        r["p_on_curve"][3])

    # Two-land hand.
    m = load("two-land-hand", "twoland")
    r = m.hand_test(lands=2, rocks=1, deck_lands=p["lands"], deck_rocks=p["ramp"],
                    deck_draw=p["draw"], games=g)
    k, mu = r["keep"], r["mulligan"]
    out("two-land-hand", "Two lands and a rock: keep or mulligan?",
        f"keep: mana spent T1-8 {k['mana_spent_t1_t8']:.1f}, stuck on 2 lands T4 "
        f"{k['p_stuck_on_2_t4']:.0%}; mulligan: {mu['mana_spent_t1_t8']:.1f}, "
        f"{mu['p_stuck_on_2_t4']:.0%}", k["mana_spent_t1_t8"] - mu["mana_spent_t1_t8"])

    # Ramp: how much, for a 2-drop commander.
    m = load("ramp", "ramp")
    rmp = {m.SOL: p["sol"], m.ROCK: p["rocks"], m.DORK: p["dorks"], m.GROWTH: p["growth"],
           m.CULT: 0}
    res = {}
    for kind, rr in (("yours", rmp), ("half", {k: v // 2 for k, v in rmp.items()})):
        res[kind] = m.deck_test(lands=p["lands"], ramp=rr, draw=p["draw"], commander=cmd,
                                games=g, random_search=True)
    y, h = res["yours"], res["half"]
    out("ramp", f"Is {p['ramp']} ramp right for a {cmd}-mana commander?",
        f"{p['ramp']} ramp: 5 mana on T4 {y['p_5_mana_t4']:.0%}, mana spent T1-8 "
        f"{y['spent_t1_t8']:.1f}, T1-10 {y['spent_t1_t10']:.1f}. Half the ramp: "
        f"{h['p_5_mana_t4']:.0%}, {h['spent_t1_t8']:.1f}, {h['spent_t1_t10']:.1f}",
        y["spent_t1_t8"] - h["spent_t1_t8"])

    # Card draw.
    m = load("card-draw", "draw")
    dr = {m.ENGINE: p["engine"], m.DRAW2: p["draw2"], m.DRAW3: p["draw3"],
          m.CANTRIP: 0, m.VALUE: 0}
    rmp = {m.SOL: p["sol"], m.ROCK: p["rocks"], m.DORK: p["dorks"], m.GROWTH: p["growth"],
           m.CULT: 0}
    a_ = m.deck_test(lands=p["lands"], ramp=rmp, draw=dr, commander=cmd, games=g)
    b_ = m.deck_test(lands=p["lands"], ramp=rmp, draw={k: 0 for k in dr}, commander=cmd, games=g)
    out("card-draw", f"What are your {p['draw']} draw cards worth?",
        f"empty hand by T8: {a_['empty_t8']:.0%} (with no draw: {b_['empty_t8']:.0%}); "
        f"mana spent T1-10 {a_['spent_t1_t10']:.1f} vs {b_['spent_t1_t10']:.1f}",
        a_["empty_t8"])

    # Curve and land count.
    res = {}
    for L in (p["lands"], p["lands"] - 1, p["lands"] + 1):
        c = dict(p["curve"])
        if L < p["lands"]:
            c[3] = c.get(3, 0) + 1          # the cut land becomes a 3-drop
        elif L > p["lands"]:
            c[max(c)] -= 1                  # the new land replaces your priciest spell
        res[L] = curve.deck_test(lands=L, ramp=ramp, draw=draw, commander=cmd, games=g,
                                 curve=c)
    base = res[p["lands"]]
    out("curve", f"Your curve (average {p['avg']:.2f}): one land more or less?",
        "  ".join(f"{L} lands: spent T1-8 {res[L]['spent_t1_t8']:.1f}, missed drops T1-6 "
                  f"{res[L]['missed_t1_t6']:.2f}, empty hand T10 {res[L]['empty_t10']:.0%};"
                  for L in sorted(res)), base["spent_t1_t8"])

    # Slow hand.
    m = load("slow-hand", "slowhand")
    r = m.hand_test(lands=3, cards=[m.parse_card(x) for x in ("4", "5", "6", "7")],
                    deck_lands=p["lands"], ramp=p["ramp"], draw=p["draw"], avg=p["avg"],
                    commander=cmd, games=g)
    out("slow-hand", "Three lands and nothing to cast before turn 4: keep?",
        f"keep: spent T1-8 {r['keep']['spent_t1_t8']:.1f}; mulligan: "
        f"{r['mulligan']['spent_t1_t8']:.1f}",
        r["keep"]["spent_t1_t8"] - r["mulligan"]["spent_t1_t8"])

    # Sol Ring, one land, with colors on (Sisko needs one white).
    m = load("solring", "solring")
    r = m.hand_test(lands=1, deck_lands=p["lands"], ramp=p["ramp"], draw=p["draw"], avg=p["avg"],
                    commander=cmd, games=g, colors=True, pips=1)
    out("solring", "One land and Sol Ring: keep?",
        f"keep: spent T1-8 {r['keep']['spent_t1_t8']:.1f}, stuck T4 {r['keep']['stuck_t4']:.0%}; "
        f"mulligan: {r['mulligan']['spent_t1_t8']:.1f}, {r['mulligan']['stuck_t4']:.0%}",
        r["keep"]["spent_t1_t8"] - r["mulligan"]["spent_t1_t8"])

    # Tapped lands.
    m = load("tapped", "tapped")
    ta = m.deck_test(tapped=p["tapped"], lands=p["lands"], ramp=p["ramp"], draw=p["draw"],
                     avg=p["avg"], commander=cmd, games=g)
    tb = m.deck_test(tapped=0, lands=p["lands"], ramp=p["ramp"], draw=p["draw"],
                     avg=p["avg"], commander=cmd, games=g)
    out("tapped", f"What do your {p['tapped']} tapped lands cost?",
        f"mana spent T1-6 {ta['spent_t1_t6']:.1f} vs {tb['spent_t1_t6']:.1f} all untapped; "
        f"commander turn {ta['cmdr_turn']:.2f} vs {tb['cmdr_turn']:.2f}",
        ta["spent_t1_t6"] - tb["spent_t1_t6"])

    # Five lands.
    m = load("five-lands", "fivelands")
    r = m.hand_test(lands=5, deck_lands=p["lands"], ramp=p["ramp"], draw=p["draw"], avg=p["avg"],
                    commander=cmd, games=g)
    out("five-lands", "Five lands and two spells: keep?",
        f"keep: spent T1-8 {r['keep']['spent_t1_t8']:.1f}; mulligan: "
        f"{r['mulligan']['spent_t1_t8']:.1f}",
        r["keep"]["spent_t1_t8"] - r["mulligan"]["spent_t1_t8"])

    # Turn-3 commander, asked about Sisko's 7-mana, five-color ability instead.
    m = load("bonus-01-turn3-commander", "t3cmdr")
    rc = m.ramp_custom(sol=p["sol"], dorks=p["dorks"], rocks=p["rocks"], growth=p["growth"])
    r = m.deck_test(lands=p["lands"], ramp=rc, draw=p["draw"], commander=7, pips=5,
                    colors=True, games=g)
    out("bonus-01", "When can you pay 7 mana with all five colors (Sisko's ability)?",
        "  ".join(f"by T{t}: {r[f'cmdr_by_t{t}']:.0%}" for t in (4, 5, 6))
        + f"; average turn {r['cmdr_turn']:.2f}", r["cmdr_by_t5"])

    # Deck thinning: your three Capenna lands fetch a basic.
    m = load("bonus-04-deck-thinning", "thin")
    rc = m.ramp_custom(sol=p["sol"], rocks=p["rocks"], dorks=p["dorks"], growth=p["growth"])
    fa = m.deck_test(fetches=p["fetches"], lands=p["lands"], ramp=rc, draw=p["draw"],
                     commander=cmd, games=g)
    fb = m.deck_test(fetches=0, lands=p["lands"], ramp=rc, draw=p["draw"], commander=cmd, games=g)
    out("bonus-04", f"Do your {p['fetches']} basic-fetching lands thin the deck enough to matter?",
        f"spells drawn T1-8 {fa['spell_draws_t1_t8']:.2f} vs {fb['spell_draws_t1_t8']:.2f} "
        f"without them", fa["spell_draws_t1_t8"] - fb["spell_draws_t1_t8"])

    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    with open(os.path.join(HERE, "data", "other_sims.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("\nwrote data/other_sims.csv")


if __name__ == "__main__":
    main()
