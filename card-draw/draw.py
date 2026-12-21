#!/usr/bin/env python3
"""
How much card draw does a Commander deck need, and which kind?

Monte Carlo goldfish sim for a 99-card Commander library, built on the ramp
episode's sim. Same table rules as the earlier videos: London mulligan,
first mulligan free, everyone draws on turn 1. Games run 12 turns.

Card kinds:
  land      one land drop per turn
  ramp      the ramp episode's five kinds (Sol Ring, 2-mana rocks, 1-mana
            dorks, Rampant Growth, Cultivate), "--ramp N" picks a typical mix
  cantrip   1 mana: draw a card (Opt, Preordain)
  draw2     2 mana: draw two (Night's Whisper, Sign in Blood)
  draw3     4 mana: draw three (Harmonize)
  engine    3 mana: draw an extra card every turn from next turn on
            (Phyrexian Arena. Rhystic Study usually draws at least this much)
  value     2-mana creature that draws a card when it enters
            (Wall of Omens, Elvish Visionary). It is a draw card and a spell.
  spell N   any other nonland card with mana value N

Each turn: draw (plus one per engine), play a land, then spend mana.
  - Commander first, as soon as you can afford it.
  - Turns 1-4: ramp, then engines, before anything else.
  - Draw spells go first when you still need a land this turn or have no
    spell you can cast. Otherwise you cast spells first and draw with the
    mana that's left.
  - Spells (and value creatures): the biggest that fits, again and again.
  - End of turn: discard down to seven (extra lands first, then the most
    expensive spell).

Main measure: mana spent on your commander and real spells (value creatures
count, ramp and draw cards don't). Draw only matters if it turns into that.

    python3 draw.py deck --lands 36 --ramp 8 --draw 10
    python3 draw.py deck --lands 36 --ramp 8 --draw2 4 --engine 3 --value 3
    python3 draw.py deck --lands 36 --ramp 8 --draw 10 --turns 8

Land search (Rampant Growth, Cultivate) takes the next land down in the
library, as the video did. --random-search takes a random land instead,
as a real search and shuffle does (see the ramp folder's
random_search_check.md).

Requires only the Python standard library.
"""
import argparse
import json
import random

LAND, SPELL = "land", "spell"
SOL, ROCK, DORK, GROWTH, CULT = "sol", "rock", "dork", "growth", "cultivate"
CANTRIP, DRAW2, DRAW3, ENGINE, VALUE = "cantrip", "draw2", "draw3", "engine", "value"
RAMP = (SOL, DORK, ROCK, GROWTH, CULT)          # cast in this order
DRAWS = (CANTRIP, DRAW2, DRAW3, ENGINE, VALUE)
DRAW_SPELLS = (CANTRIP, DRAW2, DRAW3)            # one-shot draw, cast like this
COST = {SOL: 1, DORK: 1, ROCK: 2, GROWTH: 2, CULT: 3,
        CANTRIP: 1, DRAW2: 2, DRAW3: 4, ENGINE: 3, VALUE: 2}
CARDS = {CANTRIP: 1, DRAW2: 2, DRAW3: 3, VALUE: 1}
TURNS = 12
RAMP_FIRST_UNTIL = 4
HAND_LIMIT = 7

DEFAULT_CURVE = {1: 5, 2: 11, 3: 12, 4: 10, 5: 7, 6: 5, 7: 4}

RAMP_ORDER = [SOL, ROCK, GROWTH, ROCK, CULT, ROCK, GROWTH, DORK, CULT, ROCK,
              ROCK, GROWTH, CULT, ROCK, DORK, GROWTH, ROCK, CULT, ROCK, GROWTH,
              DORK, ROCK, CULT, GROWTH]

# "--draw N" adds draw in this order. 10 gives 3 draw-twos, 2 engines,
# 2 value creatures, 2 draw-threes and 1 cantrip.
DRAW_ORDER = [DRAW2, ENGINE, VALUE, DRAW2, DRAW3, VALUE, DRAW2, ENGINE, DRAW3,
              CANTRIP, VALUE, DRAW2, CANTRIP, ENGINE, DRAW3, VALUE, DRAW2,
              CANTRIP, VALUE, DRAW3, ENGINE, DRAW2, CANTRIP, VALUE]


def mix(order, kinds, n):
    if n > len(order):
        raise ValueError(f"goes up to {len(order)}")
    m = {k: 0 for k in kinds}
    for k in order[:n]:
        m[k] += 1
    return m


def ramp_mix(n):
    return mix(RAMP_ORDER, RAMP, n)


def draw_mix(n):
    return mix(DRAW_ORDER, DRAWS, n)


def build_deck(lands=36, ramp=None, draw=None, curve=None):
    """99 cards: lands, ramp, draw, and other spells filling the rest on a
    typical curve."""
    deck = [(LAND, 0)] * lands
    for k, n in list((ramp or {}).items()) + list((draw or {}).items()):
        deck += [(k, COST[k])] * n
    curve = dict(curve or DEFAULT_CURVE)
    spells = []
    for mv in sorted(curve):
        spells += [(SPELL, mv)] * curve[mv]
    need = 99 - len(deck)
    if need < 0:
        raise ValueError("more than 99 lands, ramp and draw")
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


CHEAP_HELP = RAMP + (CANTRIP, DRAW2, VALUE)


def keep_rule(hand, mulls, to_bottom):
    """First seven: 3-5 lands, or 2 lands plus ramp or a cheap draw card.
    Second seven (after the free mulligan): 2-5 lands. Six: 2-6. Smaller:
    anything with a land."""
    lands = count(hand, LAND)
    if mulls == 0:
        return 3 <= lands <= 5 or (lands == 2 and count(hand, *CHEAP_HELP) > 0)
    if to_bottom == 0:
        return 2 <= lands <= 5
    if to_bottom == 1:
        return 2 <= lands <= 6
    return lands >= 1


def bottom_cards(hand, k):
    hand = list(hand)
    for _ in range(k):
        if count(hand, LAND) > 4:
            pick = (LAND, 0)
        else:
            spells = [c for c in hand if c[0] == SPELL]
            others = [c for c in hand if c[0] != LAND]
            if spells:
                pick = max(spells, key=lambda c: c[1])
            elif others:
                pick = max(others, key=lambda c: c[1])
            else:
                pick = (LAND, 0)
        hand.remove(pick)
    return hand


def mulligan(deck, rng):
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

def play(hand, lib, commander=4, turns=TURNS, engine_early=True, search_rng=None,
         cmdr_ability=None):
    """search_rng: if given, a land search takes a random land from the
    library (a real search, then shuffle). Left out, it takes the next land
    down, which is what the published video used.

    cmdr_ability (added for analyze.py): what your commander does once it's
    out, as a dict: "draws" extra cards each turn and "mana" each turn (both
    from your next turn on, like a draw engine or a mana creature), and
    "cast_draw" cards drawn when it's cast. Left out, the commander does
    nothing once cast, as in the videos. Two commanders: see curve.play."""
    hand = list(hand)
    lib = list(lib)
    st = dict(pos=0, lands=0, rocks=0, dorks_ready=0, dorks_new=0, engines=0,
              engines_new=0, cmdr=None, spent=0, other=0, wasted=0, drawn=0,
              discards=0, missed=0, played=False, avail=0, t=0, main=None,
              partner=None)
    partner = (cmdr_ability or {}).get("partner")
    out = {k: [] for k in ("lands", "mana", "spent", "wasted", "drawn", "gas",
                           "discards", "missed", "empty")}

    def draw(n):
        for _ in range(n):
            if st["pos"] < len(lib):
                hand.append(lib[st["pos"]])
                st["pos"] += 1
                st["drawn"] += 1

    def fetch_land():
        if search_rng is not None:
            idx = [i for i in range(st["pos"], len(lib)) if lib[i][0] == LAND]
            if not idx:
                return False
            lib.pop(search_rng.choice(idx))
            return True
        for i in range(st["pos"], len(lib)):
            if lib[i][0] == LAND:
                lib.pop(i)
                return True
        return False

    def land_drop():
        if not st["played"] and (LAND, 0) in hand:
            hand.remove((LAND, 0))
            st["lands"] += 1
            st["played"] = True
            st["avail"] += 1

    def pay(card):
        hand.remove(card)
        st["avail"] -= card[1]

    def use_ability(ability):
        if ability:
            st["engines_new"] += ability.get("draws", 0)
            st["dorks_new"] += ability.get("mana", 0)
            if ability.get("cast_draw"):
                draw(ability["cast_draw"])
                land_drop()

    def try_pair():
        # Two commanders (added for analyze.py; see curve.play): each is cast
        # on its own, and the commander's turn is the turn both are out.
        for key, cost, ability in (("main", commander, cmdr_ability),
                                   ("partner", partner["cost"], partner)):
            if st[key] is None and st["avail"] >= cost:
                st["avail"] -= cost
                st["spent"] += cost
                st[key] = st["t"]
                use_ability(ability)
                if st["main"] is not None and st["partner"] is not None:
                    st["cmdr"] = st["t"]
                    use_ability(cmdr_ability.get("together"))
                return True
        return False

    def try_commander():
        if partner:
            return try_pair()
        if st["cmdr"] is None and st["avail"] >= commander:
            st["avail"] -= commander
            st["spent"] += commander
            st["cmdr"] = st["t"]
            if cmdr_ability:
                st["engines_new"] += cmdr_ability.get("draws", 0)
                st["dorks_new"] += cmdr_ability.get("mana", 0)
                if cmdr_ability.get("cast_draw"):
                    draw(cmdr_ability["cast_draw"])
                    land_drop()
            return True
        return False

    def try_ramp():
        for k in RAMP:
            c = (k, COST[k])
            if st["avail"] >= c[1] and c in hand:
                pay(c)
                st["other"] += c[1]
                if k == SOL:
                    st["rocks"] += 2
                    st["avail"] += 2
                elif k == ROCK:
                    st["rocks"] += 1
                    st["avail"] += 1
                elif k == DORK:
                    st["dorks_new"] += 1
                else:
                    if fetch_land():
                        st["lands"] += 1          # enters tapped
                    if k == CULT and fetch_land():
                        hand.append((LAND, 0))
                        land_drop()
                return True
        return False

    def try_engine():
        c = (ENGINE, COST[ENGINE])
        if st["avail"] >= c[1] and c in hand:
            pay(c)
            st["other"] += c[1]
            st["engines_new"] += 1
            return True
        return False

    def castable_spells():
        return [c for c in hand if c[0] in (SPELL, VALUE) and c[1] <= st["avail"]]

    def try_draw_spell():
        # Cheapest one-shot draw that fits... unless a bigger one fits and
        # there's nothing else to do; keep it simple: the most cards that fit.
        fits = [c for c in hand if c[0] in DRAW_SPELLS and c[1] <= st["avail"]]
        if not fits:
            return False
        c = max(fits, key=lambda c: (CARDS[c[0]], -c[1]))
        pay(c)
        st["other"] += c[1]
        draw(CARDS[c[0]])
        land_drop()
        return True

    def try_spell():
        fits = castable_spells()
        if not fits:
            return False
        c = max(fits, key=lambda c: (c[1], c[0] == VALUE))
        pay(c)
        st["spent"] += c[1]
        if c[0] == VALUE:
            draw(1)
            land_drop()
        return True

    def need_cards():
        return not st["played"] or not castable_spells()

    for t in range(1, turns + 1):
        st["t"] = t
        st["dorks_ready"] += st["dorks_new"]
        st["engines"] += st["engines_new"]
        st["dorks_new"] = st["engines_new"] = 0
        st["played"] = False
        draw(1 + st["engines"])
        st["avail"] = st["lands"] + st["rocks"] + st["dorks_ready"]
        land_drop()
        mana_now = st["lands"] + st["rocks"] + st["dorks_ready"]
        early = t <= RAMP_FIRST_UNTIL
        while True:
            if try_commander():
                continue
            if early and (try_ramp() or (engine_early and try_engine())):
                continue
            if need_cards() and try_draw_spell():
                continue
            if try_spell():
                continue
            if try_draw_spell():
                continue
            if (not early and try_ramp()) or try_engine():
                continue
            break
        if not st["played"]:
            st["missed"] += 1
        st["wasted"] += st["avail"]
        nonland = [c for c in hand if c[0] != LAND]
        out["empty"].append(len(nonland) == 0)
        while len(hand) > HAND_LIMIT:
            if count(hand, LAND) > 2:
                hand.remove((LAND, 0))
            else:
                nl = [c for c in hand if c[0] != LAND]
                hand.remove(max(nl, key=lambda c: c[1]) if nl else (LAND, 0))
            st["discards"] += 1
        out["lands"].append(st["lands"])
        out["mana"].append(mana_now)
        out["spent"].append(st["spent"])
        out["wasted"].append(st["wasted"])
        out["drawn"].append(st["drawn"])
        out["gas"].append(len([c for c in hand if c[0] != LAND]))
        out["discards"].append(st["discards"])
        out["missed"].append(st["missed"])
    out["cmdr_turn"] = st["cmdr"] or turns + 1
    return out


class Tally:
    def __init__(self, turns):
        self.n = 0
        self.s = {}
        self.turns = turns

    def add(self, key, v):
        self.s[key] = self.s.get(key, 0) + v

    def game(self, r, mulls):
        self.n += 1
        a = self.add
        a("cmdr_turn", r["cmdr_turn"])
        a("mulls", mulls)
        a("stuck_t4", r["lands"][3] <= 2)
        a("missed_t1_t6", r["missed"][5])
        for T in (6, 8, 10, 12):
            if T <= self.turns:
                a(f"spent_t1_t{T}", r["spent"][T - 1])
                a(f"wasted_t1_t{T}", r["wasted"][T - 1])
                a(f"discards_t1_t{T}", r["discards"][T - 1])
                a(f"drawn_t1_t{T}", r["drawn"][T - 1])
        for t in range(self.turns):
            a(f"spent_t{t + 1}", r["spent"][t])
            a(f"gas_t{t + 1}", r["gas"][t])
            a(f"empty_t{t + 1}", r["empty"][t])

    def result(self):
        n = float(self.n)
        return {"games": self.n, **{k: v / n for k, v in self.s.items()}}


HAND_FILTERS = {
    "engine": lambda h: count(h, ENGINE) > 0,
}


def deck_test(lands=36, ramp=None, draw=None, commander=4, games=20000,
              seed=1, turns=TURNS, engine_early=True, hand=None, curve=None,
              random_search=False, cmdr_ability=None):
    """Whole games with the mulligan rule. engine_early=False holds draw
    engines until your other spells are cast. hand: optional name from
    HAND_FILTERS; only games whose kept hand passes it count. curve:
    {mana value: count} for the other spells (default: a typical curve).
    random_search: land searches take a random land, not the next one. Uses
    its own random stream, so the shuffles match the default run.
    cmdr_ability: what your commander does once cast (see play)."""
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if random_search else None
    deck = build_deck(lands, ramp, draw, curve)
    t = Tally(turns)
    keep = HAND_FILTERS[hand] if hand else None
    while t.n < games:
        h, lib, m = mulligan(deck, rng)
        if keep and not keep(h):
            continue
        t.game(play(h, lib, commander, turns, engine_early, srng, cmdr_ability), m)
    r = t.result()
    r.update({"lands": lands, "commander": commander, "turns": turns})
    r["ramp"] = sum((ramp or {}).values())
    r.update({k: (draw or {}).get(k, 0) for k in DRAWS})
    r["draw"] = sum((draw or {}).values())
    return r


def show(r):
    print(f"Deck: {r['lands']} lands, {r['ramp']} ramp, {r['draw']} draw "
          f"(cantrips {r[CANTRIP]}, draw-twos {r[DRAW2]}, draw-threes {r[DRAW3]}, "
          f"engines {r[ENGINE]}, value creatures {r[VALUE]}). "
          f"{r['games']:,} games, {r['turns']} turns.\n")
    rows = [("Commander (MV %d) cast on turn" % r["commander"], "cmdr_turn", "{:.2f}")]
    for T in (6, 8, 10, 12):
        if T <= r["turns"]:
            rows.append((f"Mana on spells, turns 1-{T}", f"spent_t1_t{T}", "{:.1f}"))
    T = r["turns"]
    rows += [(f"Empty hand at end of turn {T}", f"empty_t{T}", "{:.1%}"),
             (f"Cards drawn, turns 1-{T}", f"drawn_t1_t{T}", "{:.1f}"),
             (f"Mana left unused, turns 1-{T}", f"wasted_t1_t{T}", "{:.1f}"),
             (f"Cards discarded to hand size", f"discards_t1_t{T}", "{:.2f}"),
             ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}"),
             ("Average mulligans", "mulls", "{:.2f}")]
    for label, key, fmt in rows:
        print(f"{label:34}{fmt.format(r[key]):>8}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--ramp", type=int, default=8, help="ramp cards in a typical mix (default 8)")
    d.add_argument("--draw", type=int, default=None,
                   help="draw cards in a typical mix (overrides the counts below)")
    for k, h in ((CANTRIP, "1-mana cantrips"), (DRAW2, "2-mana draw two"),
                 (DRAW3, "4-mana draw three"), (ENGINE, "3-mana draw engines"),
                 (VALUE, "2-mana creatures that draw a card")):
        d.add_argument(f"--{k}", type=int, default=0, help=h)
    d.add_argument("--commander", type=int, default=4, help="commander's mana value")
    d.add_argument("--turns", type=int, default=TURNS)
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    d.add_argument("--random-search", action="store_true",
                   help="land searches take a random basic (off by default to match the video)")
    a = ap.parse_args()
    dm = draw_mix(a.draw) if a.draw is not None else {k: getattr(a, k) for k in DRAWS}
    r = deck_test(a.lands, ramp_mix(a.ramp), dm, a.commander, a.games, a.seed, a.turns,
                  random_search=a.random_search)
    print(json.dumps(r, indent=2) if a.json else "", end="")
    if not a.json:
        show(r)
