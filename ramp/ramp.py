#!/usr/bin/env python3
"""
How much ramp does a Commander deck need, and can ramp replace lands?

Monte Carlo goldfish sim for a 99-card Commander library (commander in the
command zone). Same table rules as the earlier videos: London mulligan,
first mulligan free, everyone draws on turn 1.

Card kinds:
  land     one land drop per turn
  sol      Sol Ring: costs 1, taps for 2 right away
  rock     2-mana rock that taps for 1 right away (Arcane Signet, Mind Stone)
  dork     1-mana creature that taps for 1 from next turn (Llanowar Elves)
  growth   2 mana: put a basic land from your library onto the battlefield
           tapped (Rampant Growth, Farseek)
  cultivate 3 mana: one basic onto the battlefield tapped, one into your hand
           (Cultivate, Kodama's Reach)
  draw     2-mana "draw two" (Night's Whisper)
  spell N  any other nonland card with mana value N

The commander costs 4 by default and can be cast from the command zone.

Each turn: draw, play a land, then spend mana. On turns 1-4 ramp comes first
(but the commander comes before ramp once you can afford it). From turn 5 on
your other spells come first and ramp uses what's left. Draw spells go before
the other spells. Other spells: the biggest that fits, again and again.

Main measure: mana spent on things that are not ramp (commander, draw
spells, other spells), turns 1-8. Ramp only matters if it turns into that.

    python3 ramp.py deck --lands 36 --ramp 10
    python3 ramp.py deck --lands 34 --rocks 12
    python3 ramp.py deck --lands 36 --sol 1 --rocks 4 --growth 2 --cultivate 2 --dorks 1

Requires only the Python standard library.
"""
import argparse
import json
import random

LAND, SOL, ROCK, DORK, GROWTH, CULT, DRAW, SPELL = (
    "land", "sol", "rock", "dork", "growth", "cultivate", "draw", "spell")
RAMP = (SOL, DORK, ROCK, GROWTH, CULT)          # cast in this order
COST = {SOL: 1, DORK: 1, ROCK: 2, GROWTH: 2, CULT: 3, DRAW: 2}
TURNS = 10
RAMP_FIRST_UNTIL = 4

# Typical Commander curve for the other spells (mana value: count).
DEFAULT_CURVE = {1: 5, 2: 11, 3: 12, 4: 10, 5: 7, 6: 5, 7: 4}

# The order ramp gets added when you ask for "--ramp N": a typical mix.
# 10 gives Sol Ring, 4 rocks, 2 Rampant Growths, 2 Cultivates, 1 dork.
RAMP_ORDER = [SOL, ROCK, GROWTH, ROCK, CULT, ROCK, GROWTH, DORK, CULT, ROCK,
              ROCK, GROWTH, CULT, ROCK, DORK, GROWTH, ROCK, CULT, ROCK, GROWTH,
              DORK, ROCK, CULT, GROWTH]


def ramp_mix(n):
    """The first n cards of RAMP_ORDER, as a {kind: count} dict."""
    if n > len(RAMP_ORDER):
        raise ValueError(f"--ramp goes up to {len(RAMP_ORDER)}")
    mix = {k: 0 for k in RAMP}
    for k in RAMP_ORDER[:n]:
        mix[k] += 1
    return mix


def build_deck(lands=36, ramp=None, draw=3, curve=None):
    """99 cards: lands, ramp ({kind: count}), draw spells, and other spells
    filling the rest on a typical curve."""
    ramp = ramp or {}
    curve = dict(curve or DEFAULT_CURVE)
    deck = [(LAND, 0)] * lands + [(DRAW, 2)] * draw
    for k, n in ramp.items():
        deck += [(k, COST[k])] * n
    spells = []
    for mv in sorted(curve):
        spells += [(SPELL, mv)] * curve[mv]
    need = 99 - len(deck)
    if need < 0:
        raise ValueError("more than 99 lands, ramp and draw spells")
    # Shrink or grow the spell list evenly so the library is always 99.
    if need <= len(spells):
        step = len(spells) / need if need else 0
        spells = [spells[int(i * step)] for i in range(need)]
    else:
        rng = random.Random(0)
        while len(spells) < need:
            spells.append(spells[rng.randrange(len(spells))])
    return deck + spells


# ---------------------------------------------------------------- mulligans

def count(hand, *kinds):
    return sum(1 for c in hand if c[0] in kinds)


def keep_rule(hand, mulls, to_bottom):
    """Video 2's rule. First seven: 3-5 lands, or 2 lands plus a ramp piece
    or a draw spell. Second seven (after the free mulligan): 2-5 lands.
    Going to six: 2-6 lands. Smaller: anything with a land."""
    lands = count(hand, LAND)
    if mulls == 0:
        return 3 <= lands <= 5 or (lands == 2 and count(hand, DRAW, *RAMP) > 0)
    if to_bottom == 0:
        return 2 <= lands <= 5
    if to_bottom == 1:
        return 2 <= lands <= 6
    return lands >= 1


def bottom_cards(hand, k):
    """Bottom k cards: lands above 4 first, then the most expensive spell,
    then draw spells, ramp, lands."""
    hand = list(hand)
    for _ in range(k):
        if count(hand, LAND) > 4:
            pick = (LAND, 0)
        else:
            spells = [c for c in hand if c[0] == SPELL]
            if spells:
                pick = max(spells, key=lambda c: c[1])
            else:
                pick = next(c for c in hand
                            if c[0] in (DRAW, CULT, GROWTH, DORK, ROCK, SOL, LAND))
        hand.remove(pick)
    return hand


def mulligan(deck, rng):
    """London mulligan with a free first mulligan. Returns (hand, library, mulls)."""
    mulls = 0
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - 1)
        if to_bottom >= 4 or keep_rule(hand, mulls, to_bottom):
            kept = bottom_cards(hand, to_bottom)
            rest = list(hand)
            for c in kept:
                rest.remove(c)
            return kept, lib + rest, mulls
        mulls += 1


# ---------------------------------------------------------------- one game

def play(hand, lib, commander=4, search_rng=None, cmdr_ability=None):
    """Goldfish turns 1-10. Returns a dict of per-turn lists.
    search_rng: if given, Rampant Growth and Cultivate take a random land
    from the library (as a real search then shuffle does). Left out, they take
    the next land down, which is what the published video used.

    cmdr_ability (added for analyze.py): what your commander does once it's
    out, as a dict: "draws" extra cards each turn and "mana" each turn (both
    from your next turn on, like a draw engine or a mana creature), and
    "cast_draw" cards drawn when it's cast. Left out, the commander does
    nothing once cast, as in the videos. Two commanders: see curve.play."""
    partner = (cmdr_ability or {}).get("partner")
    out_turn = {"main": None, "partner": None}
    hand = list(hand)
    lib = list(lib)
    pos = 0
    lands = 0            # lands on the battlefield
    rocks = 0            # mana from rocks and Sol Ring
    dorks_ready = dorks_new = 0
    cmdr_turn = None
    cmdr_draws = 0       # extra cards a turn from your commander (cmdr_ability)
    spent = ramp_spent = wasted = 0
    seen = sum(1 for c in hand if c[0] != LAND)
    out = {k: [] for k in ("lands", "mana", "spent", "ramp_spent", "wasted",
                           "seen", "ramp_cast")}
    ramp_cast = 0

    def draw(n):
        nonlocal pos, seen
        for _ in range(n):
            if pos < len(lib):
                c = lib[pos]
                pos += 1
                hand.append(c)
                if c[0] != LAND:
                    seen += 1

    def fetch_land():
        """Take a land out of the library (the rest stays in order)."""
        nonlocal pos
        if search_rng is not None:
            idx = [i for i in range(pos, len(lib)) if lib[i][0] == LAND]
            if not idx:
                return False
            lib.pop(search_rng.choice(idx))
            return True
        for i in range(pos, len(lib)):
            if lib[i][0] == LAND:
                lib.pop(i)
                return True
        return False

    for t in range(1, TURNS + 1):
        dorks_ready += dorks_new
        dorks_new = 0
        draw(1 + cmdr_draws)
        played = False

        def land_drop():
            nonlocal lands, played
            if not played and (LAND, 0) in hand:
                hand.remove((LAND, 0))
                lands += 1
                played = True
                return 1
            return 0

        land_drop()
        avail = lands + rocks + dorks_ready
        mana_now = avail

        def use_ability(ability):
            nonlocal avail, cmdr_draws, dorks_new, mana_now
            if ability:
                cmdr_draws += ability.get("draws", 0)
                dorks_new += ability.get("mana", 0)
                if ability.get("cast_draw"):
                    draw(ability["cast_draw"])
                    got = land_drop()
                    avail += got
                    mana_now += got

        def cast_pair():
            # Two commanders (added for analyze.py; see curve.play): each is
            # cast on its own, and the commander's turn is the turn both are
            # out.
            nonlocal avail, spent, cmdr_turn
            for key, cost, ability in (("main", commander, cmdr_ability),
                                       ("partner", partner["cost"], partner)):
                if out_turn[key] is None and avail >= cost:
                    avail -= cost
                    spent += cost
                    out_turn[key] = t
                    use_ability(ability)
                    if None not in out_turn.values():
                        cmdr_turn = t
                        use_ability(cmdr_ability.get("together"))

        def cast_commander():
            nonlocal avail, spent, cmdr_turn, cmdr_draws, dorks_new, mana_now
            if partner:
                cast_pair()
                return
            if cmdr_turn is None and avail >= commander:
                avail -= commander
                spent += commander
                cmdr_turn = t
                if cmdr_ability:
                    cmdr_draws += cmdr_ability.get("draws", 0)
                    dorks_new += cmdr_ability.get("mana", 0)
                    if cmdr_ability.get("cast_draw"):
                        draw(cmdr_ability["cast_draw"])
                        got = land_drop()
                        avail += got
                        mana_now += got

        def cast_ramp():
            nonlocal avail, rocks, dorks_new, lands, ramp_spent, ramp_cast, mana_now
            cast = True
            while cast:
                cast = False
                for k in RAMP:
                    if avail >= COST[k] and (k, COST[k]) in hand:
                        hand.remove((k, COST[k]))
                        avail -= COST[k]
                        ramp_spent += COST[k]
                        ramp_cast += 1
                        if k == SOL:
                            rocks += 2
                            avail += 2
                        elif k == ROCK:
                            rocks += 1
                            avail += 1
                        elif k == DORK:
                            dorks_new += 1
                        else:
                            if fetch_land():
                                lands += 1      # enters tapped
                            if k == CULT and fetch_land():
                                hand.append((LAND, 0))
                                got = land_drop()
                                avail += got
                                mana_now += got
                        cast = True
                        break

        def cast_spells():
            nonlocal avail, spent, mana_now
            cast_commander()
            while avail >= 2 and (DRAW, 2) in hand:
                hand.remove((DRAW, 2))
                avail -= 2
                spent += 2
                draw(2)
                got = land_drop()
                avail += got
                mana_now += got
            while True:
                fits = [c for c in hand if c[0] == SPELL and c[1] <= avail]
                if not fits:
                    break
                c = max(fits, key=lambda c: c[1])
                hand.remove(c)
                avail -= c[1]
                spent += c[1]

        if t <= RAMP_FIRST_UNTIL:
            cast_commander()
            cast_ramp()
            cast_spells()
            cast_ramp()      # a land from a draw spell can open up more ramp
        else:
            cast_spells()
            cast_ramp()
            cast_spells()    # mana from a rock cast this turn
        wasted += avail
        out["lands"].append(lands)
        out["mana"].append(mana_now)
        out["spent"].append(spent)
        out["ramp_spent"].append(ramp_spent)
        out["wasted"].append(wasted)
        out["seen"].append(seen)
        out["ramp_cast"].append(ramp_cast)
    out["cmdr_turn"] = cmdr_turn or TURNS + 1
    return out


class Tally:
    def __init__(self):
        self.n = 0
        self.s = {}

    def add(self, key, v):
        self.s[key] = self.s.get(key, 0) + v

    def game(self, r, mulls):
        self.n += 1
        a = self.add
        a("cmdr_turn", r["cmdr_turn"])
        a("cmdr_by_t3", r["cmdr_turn"] <= 3)
        a("cmdr_by_t4", r["cmdr_turn"] <= 4)
        a("p_4_mana_t3", r["mana"][2] >= 4)
        a("p_5_mana_t4", r["mana"][3] >= 5)
        a("p_6_mana_t5", r["mana"][4] >= 6)
        a("stuck_t4", r["lands"][3] <= 2)
        a("spent_t1_t6", r["spent"][5])
        a("spent_t1_t8", r["spent"][7])
        a("spent_t1_t10", r["spent"][9])
        a("ramp_spent_t1_t8", r["ramp_spent"][7])
        a("wasted_t1_t8", r["wasted"][7])
        a("mana_t8", r["mana"][7])
        a("lands_t8", r["lands"][7])
        a("seen_t6", r["seen"][5])
        a("mulls", mulls)
        for t in range(TURNS):
            a(f"spent_t{t + 1}", r["spent"][t])
            a(f"mana_t{t + 1}", r["mana"][t])

    def result(self):
        n = float(self.n)
        r = {"games": self.n}
        for k, v in self.s.items():
            r[k] = v / n
        r["p_stuck_on_2_t4"] = r.pop("stuck_t4")
        return r


HAND_FILTERS = {
    "sol": lambda h: count(h, SOL) > 0,
    "no-sol": lambda h: count(h, SOL) == 0,
    "rock-only": lambda h: count(h, ROCK) > 0 and count(h, *RAMP) == count(h, ROCK),
    "no-ramp": lambda h: count(h, *RAMP) == 0,
}


def deck_test(lands=36, ramp=None, draw=3, commander=4, games=20000, seed=1,
              hand=None, random_search=False, curve=None, cmdr_ability=None):
    """Whole games with the mulligan rule. hand: optional name from
    HAND_FILTERS; only games whose kept hand passes it count
    (for example "rock-only": a 2-mana rock and no other ramp).
    random_search: land searches take a random land, not the next one.
    Uses its own random stream, so the shuffles match the default run.
    curve: {mana value: count} for the other spells (default: a typical curve).
    cmdr_ability: what your commander does once cast (see play)."""
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if random_search else None
    deck = build_deck(lands, ramp, draw, curve)
    t = Tally()
    keep = HAND_FILTERS[hand] if hand else None
    while t.n < games:
        h, lib, m = mulligan(deck, rng)
        if keep and not keep(h):
            continue
        t.game(play(h, lib, commander, srng, cmdr_ability), m)
    r = t.result()
    r.update({"lands": lands, "draw": draw, "commander": commander})
    r.update({k: (ramp or {}).get(k, 0) for k in RAMP})
    r["ramp"] = sum((ramp or {}).values())
    return r


def show(r):
    print(f"Deck: {r['lands']} lands, {r['ramp']} ramp (Sol Ring {r[SOL]}, "
          f"rocks {r[ROCK]}, dorks {r[DORK]}, Rampant Growths {r[GROWTH]}, "
          f"Cultivates {r[CULT]}), {r['draw']} draw spells. "
          f"{r['games']:,} games.\n")
    rows = [("Commander (MV %d) cast on turn" % r["commander"], "cmdr_turn", "{:.2f}"),
            ("Commander out by turn 3", "cmdr_by_t3", "{:.1%}"),
            ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
            ("5 mana on turn 4", "p_5_mana_t4", "{:.1%}"),
            ("Stuck on 2 lands, turn 4", "p_stuck_on_2_t4", "{:.1%}"),
            ("Mana spent, not on ramp, T1-6", "spent_t1_t6", "{:.1f}"),
            ("Mana spent, not on ramp, T1-8", "spent_t1_t8", "{:.1f}"),
            ("Mana spent, not on ramp, T1-10", "spent_t1_t10", "{:.1f}"),
            ("Mana left unused, T1-8", "wasted_t1_t8", "{:.1f}"),
            ("Average mulligans", "mulls", "{:.2f}")]
    for label, key, fmt in rows:
        print(f"{label:34}{fmt.format(r[key]):>8}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--ramp", type=int, default=None,
                   help="number of ramp pieces in a typical mix (overrides the counts below)")
    d.add_argument("--sol", type=int, default=0, help="Sol Ring (0 or 1)")
    d.add_argument("--rocks", type=int, default=0, help="2-mana rocks")
    d.add_argument("--dorks", type=int, default=0, help="1-mana dorks")
    d.add_argument("--growth", type=int, default=0, help="Rampant Growth effects")
    d.add_argument("--cultivate", type=int, default=0, help="Cultivate effects")
    d.add_argument("--draw", type=int, default=3)
    d.add_argument("--commander", type=int, default=4, help="commander's mana value")
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    d.add_argument("--random-search", action="store_true",
                   help="land searches take a random land (off by default to match the video)")
    a = ap.parse_args()
    mix = ramp_mix(a.ramp) if a.ramp is not None else {
        SOL: a.sol, ROCK: a.rocks, DORK: a.dorks, GROWTH: a.growth, CULT: a.cultivate}
    r = deck_test(a.lands, mix, a.draw, a.commander, a.games, a.seed,
                  random_search=a.random_search)
    print(json.dumps(r, indent=2) if a.json else "", end="")
    if not a.json:
        show(r)
