#!/usr/bin/env python3
"""
Commander land-count simulator.

Monte Carlo sim of a 99-card Commander library (commander sits in the command
zone). Shuffles, mulligans with the London mulligan (first mulligan free in
multiplayer), then plays out turns 1-10 goldfish style: draw, play a land,
cast mana rocks and cheap draw spells with spare mana.

Card types in the library:
  land   - one land drop per turn
  rock   - 2-mana rock that taps for 1 right away (Arcane Signet, Mind Stone...)
  draw   - 2-mana "draw 2" spell (Night's Whisper, Sign in Blood...)
  other  - every other nonland card (only counted, never cast)

Quick use, for one deck:
    python3 landsim.py --lands 37 --rocks 8 --draw 3
Options: --games, --no-free-mull, --skip-first-draw, --seed, --json

Requires only the Python standard library.
"""
import argparse
import json
import random

LAND, ROCK, DRAW, OTHER = 0, 1, 2, 3
TURNS = 10
LIB_SIZE = 99


def build_deck(lands, rocks=0, draw=0):
    other = LIB_SIZE - lands - rocks - draw
    if other < 0:
        raise ValueError("lands + rocks + draw is more than 99")
    return [LAND] * lands + [ROCK] * rocks + [DRAW] * draw + [OTHER] * other


def keep_hand(hand, cards_to_bottom):
    """Mulligan policy. Looser the more cards you'd go down.
    Counts the seven cards you see, before you choose what to bottom:
    7 cards kept: 3-5 lands, or 2 lands plus a rock.
    6 cards kept: 2-6 lands (a sixth land goes to the bottom).
    5 or fewer:   keep anything with at least 1 land.
    """
    lands = hand.count(LAND)
    rocks = hand.count(ROCK)
    if cards_to_bottom == 0:
        return 3 <= lands <= 5 or (lands == 2 and rocks >= 1)
    if cards_to_bottom == 1:
        return 2 <= lands <= 6  # a sixth land just goes to the bottom
    return lands >= 1


def bottom_cards(hand, k):
    """Put k cards on the bottom: trim lands down to 4, then 'other' spells,
    then draw spells, then rocks."""
    hand = list(hand)
    bottomed = []
    for _ in range(k):
        if hand.count(LAND) > 4:
            pick = LAND
        else:
            pick = next((t for t in (OTHER, DRAW, ROCK, LAND) if t in hand))
        hand.remove(pick)
        bottomed.append(pick)
    return hand, bottomed


def mulligan(deck, rng, free_mull=True):
    """London mulligan. Returns (hand, library, mulligans_taken)."""
    mulls = 0
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - (1 if free_mull and mulls > 0 else 0))
        if to_bottom >= 4 or keep_hand(hand, to_bottom):
            hand, bottomed = bottom_cards(hand, to_bottom)
            return hand, lib + bottomed, mulls
        mulls += 1


def play_game(deck, rng, free_mull=True, skip_first_draw=False, draw_n=2):
    hand, lib, mulls = mulligan(deck, rng, free_mull)
    lands_bf = 0
    rocks_bf = 0
    nonland_seen = sum(1 for c in hand if c != LAND)
    mana = [0] * TURNS            # mana available after the land drop
    lands_played = [0] * TURNS    # land count on battlefield at end of turn
    spells_seen = [0] * TURNS     # nonland cards seen by end of turn
    pos = 0

    def draw(n):
        nonlocal pos, nonland_seen
        for _ in range(n):
            if pos < len(lib):
                c = lib[pos]
                pos += 1
                hand.append(c)
                if c != LAND:
                    nonland_seen += 1

    for t in range(TURNS):
        if not (t == 0 and skip_first_draw):
            draw(1)
        played_land = False
        if LAND in hand:
            hand.remove(LAND)
            lands_bf += 1
            played_land = True
        avail = lands_bf + rocks_bf
        mana[t] = avail
        # Spend spare mana: rocks first (net cost 1), then draw spells.
        while avail >= 2 and ROCK in hand:
            hand.remove(ROCK)
            rocks_bf += 1
            avail -= 1
        while avail >= 2 and DRAW in hand:
            hand.remove(DRAW)
            avail -= 2
            draw(draw_n)
            if not played_land and LAND in hand:
                hand.remove(LAND)
                lands_bf += 1
                avail += 1
                played_land = True
        lands_played[t] = lands_bf
        spells_seen[t] = nonland_seen
    return mana, lands_played, spells_seen, mulls


def simulate(lands, rocks=0, draw=0, games=20000, free_mull=True,
             skip_first_draw=False, seed=1):
    rng = random.Random(seed)
    deck = build_deck(lands, rocks, draw)
    on_curve = [0] * TURNS        # mana >= turn number
    all_drops = [0] * TURNS       # hit every land drop through this turn
    seen_sum = [0] * TURNS        # nonland cards seen (your 'gas')
    mana_sum = [0] * TURNS
    mull_count = 0
    for _ in range(games):
        mana, lp, seen, mulls = play_game(
            deck, rng, free_mull, skip_first_draw)
        for t in range(TURNS):
            if mana[t] >= t + 1:
                on_curve[t] += 1
            if lp[t] >= t + 1:
                all_drops[t] += 1
            seen_sum[t] += seen[t]
            mana_sum[t] += mana[t]
        mull_count += mulls > 0
    g = float(games)
    return {
        "lands": lands, "rocks": rocks, "draw": draw, "games": games,
        "free_mulligan": free_mull, "skip_first_draw": skip_first_draw,
        "p_on_curve": [x / g for x in on_curve],
        "p_all_land_drops": [x / g for x in all_drops],
        "avg_spells_seen": [x / g for x in seen_sum],
        "avg_mana": [x / g for x in mana_sum],
        "p_mulligan": mull_count / g,
    }


def print_report(r):
    print(f"\n{r['lands']} lands, {r['rocks']} rocks, {r['draw']} draw spells "
          f"({r['games']:,} games, free mulligan: {r['free_mulligan']}, "
          f"skip first draw: {r['skip_first_draw']})")
    print(f"Mulliganed at least once: {r['p_mulligan']:.1%}")
    print(f"{'Turn':>4} {'Mana>=turn':>11} {'All land drops':>15} "
          f"{'Avg mana':>9} {'Spells seen':>12}")
    for t in range(TURNS):
        print(f"{t+1:>4} {r['p_on_curve'][t]:>11.1%} "
              f"{r['p_all_land_drops'][t]:>15.1%} {r['avg_mana'][t]:>9.2f} "
              f"{r['avg_spells_seen'][t]:>12.1f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lands", type=int, default=37)
    ap.add_argument("--rocks", type=int, default=0)
    ap.add_argument("--draw", type=int, default=0)
    ap.add_argument("--games", type=int, default=20000)
    ap.add_argument("--no-free-mull", action="store_true")
    ap.add_argument("--skip-first-draw", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    res = simulate(a.lands, a.rocks, a.draw, a.games, not a.no_free_mull,
                   a.skip_first_draw, a.seed)
    print(json.dumps(res, indent=2) if a.json else "", end="")
    if not a.json:
        print_report(res)
