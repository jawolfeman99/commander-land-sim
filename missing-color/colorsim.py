#!/usr/bin/env python3
"""
Colored mana for the Commander goldfish sim (added for the missing color
episode, built so later videos can reuse it with three or five colors).

The mana curve episode's sim (../curve/curve.py) counts mana but mostly
ignores color. This file plays the same games with real colors:

  - Every land makes one color (a basic) or several (a dual, Command Tower).
  - Every spell has colored pips: "G" is one green, "GG" two green,
    "GU" one green and one blue. The rest of its cost is generic.
  - Your commander needs one pip of each of its colors.
  - Ramp and draw have colors too. By default ramp is your first color
    (green: Llanowar Elves, Rampant Growth, Cultivate) and draw is your last
    (blue: Night's Whisper style draw, Rhystic Study). Sol Ring and 2-mana
    rocks cost generic mana. Sol Ring makes colorless mana; the other rocks
    make any of your colors (Arcane Signet, Talismans).
  - Land search (Rampant Growth, Cultivate) takes a random basic of the color
    you're shortest on.
  - Tapped lands and fetchlands (added for the website, 2026-12-18; off by
    default, so episode 10's numbers don't change). A tapped land makes its
    colors from the next turn. Duals are made tapped first, then basics. A
    fetchland finds a basic of the color you're shortest on, untapped. When
    you hold both a tapped and an untapped land, the sim plays the turn both
    ways and plays the tapped land unless that costs you mana this turn
    (curve.py's "smart" rule).

Everything else matches curve.py's play rules: one land a turn, commander as
soon as you can pay for it, ramp and draw engines first on turns 1-4, then
the biggest spell you can pay for, again and again, discard down to seven.
When you pay, the sim matches your colored pips to your mana sources
exactly (so it never taps your only blue source for generic mana if it can
avoid it), and spends colorless mana and your most plentiful color first.

With no colors at all (every card's pips set to "") this plays exactly the
same games as curve.play (checked in check_same.py).

Cards are tuples (kind, mana value, colors). For lands, colors is what the
land makes; for everything else it is the colored pips the card needs.

Requires only the Python standard library.
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "curve"))
from curve import (CANTRIP, CARDS, COST, CULT, DORK, DRAW2, DRAW3,  # noqa: E402,F401
                   DRAW_SPELLS, DRAWS, ENGINE, FETCH, GROWTH, HAND_LIMIT, LAND, RAMP,
                   RAMP_FIRST_UNTIL, ROCK, SOL, SPELL, TAPLAND, TURNS, VALUE, build_deck,
                   curve_for, draw_mix, ramp_mix)

LANDS = (LAND, TAPLAND, FETCH)

FIX_RAMP = (ROCK, GROWTH, CULT)      # ramp that can find or make your missing color


def is_land(c):
    return c[0] in LANDS


def makes(c, deck_colors):
    """What a permanent adds to your mana: a list of sources, each a string
    of the colors it can make ("" is colorless)."""
    if c[0] in (LAND, TAPLAND):
        return [c[2]]
    if c[0] == SOL:
        return ["", ""]
    if c[0] == ROCK:
        return [deck_colors]
    if c[0] == DORK:
        return [c[2]]
    return []


# ---------------------------------------------------------------- the deck

def pair_order(colors):
    """Every pair of your colors, ordered so that the first k pairs give
    each color as even a share as they can."""
    pairs = [a + b for i, a in enumerate(colors) for b in colors[i + 1:]]
    out, count = [], {c: 0 for c in colors}
    while pairs:
        best = min(pairs, key=lambda p: (max(count[p[0]], count[p[1]]) + 1,
                                          count[p[0]] + count[p[1]], pairs.index(p)))
        pairs.remove(best)
        out.append(best)
        for c in best:
            count[c] += 1
    return out


def even_split(k, colors, weight=None):
    """k basics spread over colors as evenly as they go. weight: how many
    sources each color already has from duals (the basics top up the
    colors that have fewest)."""
    have = dict(weight or {c: 0 for c in colors})
    out = []
    for _ in range(k):
        c = min(colors, key=lambda c: (have[c], colors.index(c)))
        have[c] += 1
        out.append(c)
    return out


def color_deck(deck, colors="GU", duals=6, split=None, gold=0.1, double=0.25,
               ramp_color=None, draw_color=None, seed=0, tapped=0, fetches=0, pairs=0,
               colorless=0, land_list=None, no_color=None, gold_fits=False):
    """Give curve.build_deck's 99 cards colors.

    colors      the commander's colors, e.g. "GU"
    duals       lands that make every color (duals, Command Tower)
    split       weight of each color among basics and one-color spells
                (default even). split=(2, 1) is a deck that is mostly green
                with a blue splash.
    gold        share of the other spells that need every color
    double      share of the one-color spells costing 3 or more that need two
                pips of their color (Cultivate-style "GG" cards are rare)
    ramp_color  color of dorks, Rampant Growth and Cultivate (default: first)
    draw_color  color of the draw spells and engines (default: last)
    tapped      lands that enter tapped: duals first, then basics, one color
                after another
    fetches     lands that are fetchlands (they find a basic of the color
                you're shortest on). They come out of the basics.
    pairs       two-color duals, spread evenly over your color pairs (added
                for the web page, off by default). The basics top up the
                colors that have fewest.
    colorless   lands that only make colorless mana (added for the web page,
                off by default). They come out of the basics.
    land_list   the colors each land makes, one string per land ("GU" for a
                dual, "WG" in a four-color deck, "" for Rogue's Passage), in
                place of duals, basics, tapped and fetches (added for analyze.py, which reads
                them from a real deck). split still sets the spells' colors.
    no_color    the share of the cards that need no color, by kind (added for
                the deck simulator; see drop_colors). Default: none.
    gold_fits   only spells that cost enough are gold (added for the deck
                simulator, off by default; see fit_gold).
    """
    n = len(colors)
    split = list(split or [1] * n)
    ramp_color = ramp_color or colors[0]
    draw_color = draw_color or colors[-1]
    rng = random.Random(seed)

    def deal_out(k):
        """k colors spread by weight, largest remainder."""
        raw = [k * w / sum(split) for w in split]
        got = [int(x) for x in raw]
        for i in sorted(range(n), key=lambda i: raw[i] - got[i], reverse=True)[:k - sum(got)]:
            got[i] += 1
        out = []
        for col, g in zip(colors, got):
            out += [col] * g
        return out

    lands = [c for c in deck if c[0] == LAND]
    if land_list is not None:
        if len(land_list) != len(lands):
            raise ValueError(f"land_list has {len(land_list)} lands, the deck {len(lands)}")
        out = [(LAND, 0, made) for made in land_list]
    else:
        if duals + pairs + fetches + colorless > len(lands):
            raise ValueError("more duals and fetchlands than lands")
        if tapped > len(lands) - fetches:
            raise ValueError("more tapped lands than duals and basics")
        out = [(LAND, 0, colors)] * duals
        if pairs:
            order = pair_order(colors)
            two = [order[i % len(order)] for i in range(pairs)]
            out += [(LAND, 0, p) for p in two]
            have = {col: sum(col in p for p in two) for col in colors}
            basics = even_split(len(lands) - len(out) - fetches - colorless, colors, have)
        else:
            basics = deal_out(len(lands) - duals - fetches - colorless)
        out += [(LAND, 0, col) for col in basics]
        if tapped:
            # Duals first, then basics taking turns between the colors.
            order = list(range(duals + pairs))
            by_col = {col: [duals + pairs + i for i, b in enumerate(basics) if b == col]
                      for col in colors}
            while any(by_col.values()):
                for col in colors:
                    if by_col[col]:
                        order.append(by_col[col].pop(0))
            for i in order[:tapped]:
                out[i] = (TAPLAND, 0, out[i][2])
        out += [(FETCH, 0, "")] * fetches + [(LAND, 0, "")] * colorless
    spells = [c for c in deck if c[0] == SPELL]
    ngold = round(gold * len(spells)) if n > 1 else 0
    labels = [colors] * ngold + deal_out(len(spells) - ngold)
    rng.shuffle(labels)
    if gold_fits:
        labels = fit_gold(spells, labels, rng)
    singles = [i for i, (c, lab) in enumerate(zip(spells, labels))
               if len(lab) == 1 and c[1] >= 3]
    for i in rng.sample(singles, round(double * len(singles))):
        labels[i] = labels[i] * 2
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


def fit_gold(spells, labels, rng):
    """Give the gold cards' colors to spells that cost enough for them (added
    for the deck simulator). The videos deal them out whatever a spell costs,
    so a 1-mana spell can need two colors, which no Magic card does, and
    playing one taps nearly all your mana. Here such a spell trades colors
    with a random one-color spell that costs enough, so the deck keeps its
    share of gold cards. With none left to trade with, it needs as many of its
    colors as it costs, picked at random."""
    labels = list(labels)
    for i, (c, lab) in enumerate(zip(spells, labels)):
        if len(lab) <= c[1]:
            continue
        room = [j for j, other in enumerate(spells)
                if len(labels[j]) == 1 and other[1] >= len(lab)]
        if room:
            j = rng.choice(room)
            labels[i], labels[j] = labels[j], lab
        else:
            labels[i] = "".join(sorted(rng.sample(lab, c[1]), key=lab.index))
    return labels


def drop_colors(deck, no_color, rng):
    """Take the colored pips off some of a deck's cards (added for the deck
    simulator). In the videos every spell needs a color; a real deck has
    artifacts that need none. no_color is the share that don't of the other
    spells, the ramp that isn't a rock, and the card draw:
    {"spell": 0.5, "ramp": 0, "draw": 0.2}. Without it the deck stays as it
    is."""
    groups = {"spell": (SPELL,), "ramp": (DORK, GROWTH, CULT), "draw": DRAWS}
    deck = list(deck)
    for kinds, share in (no_color or {}).items():
        cards = [i for i, c in enumerate(deck) if c[0] in groups[kinds]]
        for i in rng.sample(cards, round(share * len(cards))):
            deck[i] = (deck[i][0], deck[i][1], "")
    return deck


def plain_deck(deck):
    """curve.build_deck's cards with no colors: same games as curve.play
    (tapped lands and fetchlands too)."""
    return [(c[0], c[1], "*" if c[0] in (LAND, TAPLAND) else "") for c in deck]


def make_deck(lands=36, ramp=8, draw=10, avg=None, **color_kw):
    """color_kw: colors, duals, split, tapped, fetches... (see color_deck)."""
    rm, dm = ramp_mix(ramp), draw_mix(draw)
    curve = curve_for(avg, lands, rm, dm) if avg is not None else None
    return color_deck(build_deck(lands, rm, dm, curve), **color_kw)


# ---------------------------------------------------------------- paying

def pay_plan(pool, need, generic, later=""):
    """Which sources in pool (a list of color strings) pay for `need` colored
    pips plus `generic`? Returns the indices to tap, or None if you can't.
    Pips are matched exactly (bipartite matching). Generic mana comes from
    colorless sources first, then one-color sources of your most plentiful
    color, duals last. later (added for the web page): pips of spells you
    still want to cast this turn. Sources get set aside for those, and the
    answer leaves them untapped."""
    ours = len(need)
    need += later
    if len(need) + generic > len(pool):
        return None
    match = {}                                # pool index -> pip index
    if need:
        have = {col: sum(col in s for s in pool) for col in set(need)}
        order = sorted(range(len(need)), key=lambda i: have[need[i]])
        cand = [sorted((j for j, s in enumerate(pool) if need[i] in s),
                       key=lambda j: len(pool[j])) for i in range(len(need))]

        def augment(i, seen):
            for j in cand[i]:
                if j in seen:
                    continue
                seen.add(j)
                if j not in match or augment(match[j], seen):
                    match[j] = i
                    return True
            return False

        for i in order:
            if not augment(i, set()):
                return None
    rest = [j for j in range(len(pool)) if j not in match]
    if len(rest) < generic:
        return None
    if generic:
        count = {}
        for j in rest:
            for col in pool[j]:
                count[col] = count.get(col, 0) + 1
        rest.sort(key=lambda j: (len(pool[j]), -sum(count[c] for c in pool[j])))
    return [j for j, i in match.items() if i < ours] + rest[:generic]


def best_first(fits, pool):
    """curve.best_first with colors: the most expensive card that is part of
    a combination using as much of your mana as possible, where your sources
    can pay for the whole combination, pips and all. fits: cards you can pay
    for one at a time, most expensive first. Returns the card and the pips of
    the rest of the combination (so you can leave the right lands untapped)."""
    # Bit n of sums[i] is set if some of the cards from i on cost n together.
    sums = [1]
    for c in reversed(fits):
        sums.append(sums[-1] | sums[-1] << c[1])
    sums.reverse()

    def find(i, left, need, generic):
        """A payable combination that costs exactly `left` more, as a list of
        cards, or None."""
        for j in range(i, len(fits)):
            c = fits[j]
            if j > i and c == fits[j - 1]:
                continue                      # same card, same answer
            if c[1] > left or not sums[j + 1] >> (left - c[1]) & 1:
                continue
            n, g = need + c[2], generic + c[1] - len(c[2])
            if c[1] == left:
                if pay_plan(pool, n, g) is not None:
                    return [c]
            else:
                more = find(j + 1, left - c[1], n, g)
                if more is not None:
                    return [c] + more
        return None

    for total in range(len(pool), 0, -1):
        if sums[0] >> total & 1:
            combo = find(0, total, "", 0)
            if combo is not None:
                return combo[0], "".join(c[2] for c in combo[1:])
    return fits[0], ""


# ---------------------------------------------------------------- one game

def play(hand, lib, commander=4, cmdr_colors="GU", deck_colors="GU", turns=TURNS,
         search_rng=None, tap_policy="smart", fit="biggest", partner=None):
    """One goldfish game with colors. Same flow as curve.play. Returns the
    same per-turn lists as curve.play plus:
      all_colors   per turn: your mana could make every one of your colors
      stuck        per turn: cards in hand you can't pay the colors for with
                   the mana you have out (even with enough mana)
      colors_turn  the first turn your mana could make every color
      pool         per turn: your untapped mana sources after your land drop
                   (added for episode 11, to ask "could you cast a 1G spell
                   on turn 2?"; it doesn't change the games)
    fit (added for the web page): which spell to cast next, as in curve.play.
    "biggest" is the most expensive one you can pay for, "best" goes for the
    combination of spells that uses the most mana this turn (episode 12's
    rule), counting only combinations your colors can pay for.

    partner (added for the deck simulator, 2026-12-21): a second commander,
    (its mana value, its colors), as with partners or a Background. Each is
    cast on its own and needs one pip of each of its own colors; commander
    and cmdr_colors are the costlier one's, cast first when both fit, and
    cmdr_turn is the turn both are out (curve.play's rule). Left out, one
    commander, as in the video."""
    hand = list(hand)
    lib = list(lib)
    perm = []           # mana sources out (strings of colors)
    pool = []           # untapped this turn
    new_dorks = []
    st = dict(pos=0, cmdr=None, spent=0, other=0, wasted=0, drawn=0, discards=0,
              missed=0, played=False, t=0, cast=0, engines=0, engines_new=0,
              land_draws=0, thinned=0, mana_now=0, lands=0, colors_turn=None)
    out = {k: [] for k in ("lands", "mana", "spent", "wasted", "drawn", "gas",
                           "discards", "missed", "empty", "cast", "idle", "dead",
                           "land_draws", "all_colors", "stuck", "pool")}
    cmdr_need = cmdr_colors
    st["main"] = st["partner"] = None

    def draw(n):
        for _ in range(n):
            if st["pos"] < len(lib):
                hand.append(lib[st["pos"]])
                st["land_draws"] += is_land(lib[st["pos"]])
                st["pos"] += 1
                st["drawn"] += 1

    def color_count(col, with_hand=False):
        n = sum(col in s for s in perm)
        if with_hand:
            n += sum(1 for c in hand if is_land(c) and col in c[2])
        return n

    def fetch_land():
        """Take a basic from the library: the color you're shortest on
        (lands out plus lands in hand), a random one of that color."""
        basics = [i for i in range(st["pos"], len(lib))
                  if lib[i][0] == LAND and len(lib[i][2]) == 1]
        if not basics:
            return None
        if len(deck_colors) > 1:
            want = sorted(deck_colors, key=lambda col: color_count(col, True))
            for col in want:
                pick = [i for i in basics if lib[i][2] == col]
                if pick:
                    basics = pick
                    break
        i = search_rng.choice(basics) if search_rng is not None else basics[0]
        st["thinned"] += 1
        return lib.pop(i)

    def colors_out():
        return set("".join(perm))

    def land_colors(c):
        # A fetchland can find any of your colors.
        return deck_colors if c[0] == FETCH else c[2]

    def land_score(c):
        """How good a land is to play now: how many cards in hand (and your
        commander) it lets you pay the colors for, then duals, then the color
        you have least of."""
        cols = land_colors(c)
        have = colors_out() | set(cols)
        wants = [x[2] for x in hand if not is_land(x)]
        if partner:
            wants += [need for key, need in (("main", cmdr_need), ("partner", partner[1]))
                      if st[key] is None]
        elif st["cmdr"] is None:
            wants.append(cmdr_need)
        ok = sum(all(p in have for p in w) for w in wants)
        return (ok, len(cols), -min(color_count(col) for col in cols) if cols else 0,
                c[0] == FETCH)

    def land_drop(tapped=None):
        """Play your best land. tapped=None: any land, but an untapped one if
        you have one (mid-turn, or a hand with no tapped lands). True or
        False: only that kind (the smart rule tries both)."""
        if st["played"]:
            return
        lands = [c for c in hand if is_land(c)]
        if tapped is None:
            untapped = [c for c in lands if c[0] != TAPLAND]
            lands = untapped or lands
        else:
            lands = [c for c in lands if (c[0] == TAPLAND) == tapped]
        if not lands:
            return
        if len(set(lands)) == 1:
            c = lands[0]
        else:
            c = max(lands, key=land_score)
        hand.remove(c)
        st["played"] = True
        if c[0] == FETCH:
            got = fetch_land()
            if got is None:
                return                        # no basic left to find
            c = got
        st["lands"] += 1
        perm.append(c[2])
        if c[0] != TAPLAND:
            pool.append(c[2])

    def can_pay(card):
        return pay_plan(pool, card[2], card[1] - len(card[2])) is not None

    def spend(cost, need, later=""):
        plan = pay_plan(pool, need, cost - len(need), later)
        for j in sorted(plan, reverse=True):
            pool.pop(j)

    def pay(card, later=""):
        hand.remove(card)
        spend(card[1], card[2], later)

    def first(kind):
        for c in hand:
            if c[0] == kind and can_pay(c):
                return c
        return None

    def try_pair():
        # Two commanders: each is cast on its own, with its own colors.
        for key, cost, need in (("main", commander, cmdr_need),
                                ("partner", partner[0], partner[1])):
            if st[key] is None and pay_plan(pool, need, cost - len(need)) is not None:
                spend(cost, need)
                st["spent"] += cost
                st[key] = st["t"]
                if st["main"] is not None and st["partner"] is not None:
                    st["cmdr"] = st["t"]
                return True
        return False

    def try_commander():
        if partner:
            return try_pair()
        if st["cmdr"] is None and pay_plan(pool, cmdr_need, commander - len(cmdr_need)) is not None:
            spend(commander, cmdr_need)
            st["spent"] += commander
            st["cmdr"] = st["t"]
            return True
        return False

    def try_ramp():
        for k in RAMP:
            c = first(k)
            if c is None:
                continue
            pay(c)
            st["other"] += c[1]
            if k in (SOL, ROCK):
                src = makes(c, deck_colors)
                perm.extend(src)
                pool.extend(src)
            elif k == DORK:
                new_dorks.append(c[2])
            else:
                got = fetch_land()
                if got is not None:
                    st["lands"] += 1          # enters tapped
                    perm.append(got[2])
                if k == CULT:
                    got = fetch_land()
                    if got is not None:
                        hand.append(got)
                        land_drop()
            return True
        return False

    def try_engine():
        c = first(ENGINE)
        if c is None:
            return False
        pay(c)
        st["other"] += c[1]
        st["engines_new"] += 1
        return True

    def castable_spells():
        return [c for c in hand if c[0] in (SPELL, VALUE) and can_pay(c)]

    def try_draw_spell():
        fits = [c for c in hand if c[0] in DRAW_SPELLS and can_pay(c)]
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
        c, later = max(fits, key=lambda c: (c[1], c[0] == VALUE)), ""
        if fit == "best" and len(fits) > 1 and c[1] < len(pool):
            fits.sort(key=lambda c: (c[1], c[0] == VALUE), reverse=True)
            c, later = best_first(fits, pool)
        pay(c, later)
        st["spent"] += c[1]
        st["cast"] += 1
        if c[0] == VALUE:
            draw(1)
            land_drop()
        return True

    def need_cards():
        return not st["played"] or not castable_spells()

    for t in range(1, turns + 1):
        st["t"] = t
        perm.extend(new_dorks)
        new_dorks.clear()
        st["engines"] += st["engines_new"]
        st["engines_new"] = 0
        st["played"] = False
        draw(1 + st["engines"])
        pool[:] = perm
        before = st["spent"] + st["other"]
        early = t <= RAMP_FIRST_UNTIL

        def run_turn(tapped):
            land_drop(tapped)
            st["mana_now"] = len(pool)
            st["pool_now"] = tuple(pool)
            while True:
                if try_commander():
                    continue
                if early and (try_ramp() or try_engine()):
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
            return st["spent"] + st["other"]

        kinds = {c[0] for c in hand if is_land(c)}
        both = TAPLAND in kinds and (LAND in kinds or FETCH in kinds)
        if not both or tap_policy == "untapped_first":
            run_turn(None)
        elif tap_policy == "tapped_first":
            run_turn(True)
        else:
            # Smart: try an untapped land, then a tapped one, and keep the
            # tapped one unless it costs you mana this turn.
            snap = (list(hand), list(lib), list(perm), list(pool), list(new_dorks), dict(st))

            def restore():
                hand[:], lib[:], perm[:], pool[:], new_dorks[:] = (list(x) for x in snap[:5])
                st.clear()
                st.update(snap[5])
            got_untapped = run_turn(False)
            restore()
            if run_turn(True) < got_untapped:
                restore()
                run_turn(False)
        if not st["played"]:
            st["missed"] += 1
        mana_now = st["mana_now"]
        out["pool"].append(st["pool_now"])
        have = colors_out()
        full = all(col in have for col in deck_colors)
        if full and st["colors_turn"] is None:
            st["colors_turn"] = t
        out["all_colors"].append(full)
        out["stuck"].append(sum(1 for c in hand if not is_land(c)
                                and not all(p in have for p in c[2])))
        out["idle"].append(st["spent"] + st["other"] == before and t >= 2)
        out["dead"].append(len([c for c in hand if c[0] in (SPELL, VALUE)
                                and c[1] > mana_now + 1]))
        st["wasted"] += len(pool)
        out["empty"].append(not any(not is_land(c) for c in hand))
        while len(hand) > HAND_LIMIT:
            lands = [c for c in hand if is_land(c)]
            if len(lands) > 2:
                # A tapped land first, then the land whose colors you have
                # the most of.
                hand.remove(max(lands, key=lambda c: (
                    c[0] == TAPLAND,
                    min(color_count(col) for col in land_colors(c)) if land_colors(c) else 99,
                    -len(land_colors(c)), c[0] != FETCH)))
            else:
                nl = [c for c in hand if not is_land(c)]
                hand.remove(max(nl, key=lambda c: c[1]) if nl else lands[0])
            st["discards"] += 1
        out["lands"].append(st["lands"])
        out["mana"].append(mana_now)
        out["spent"].append(st["spent"])
        out["wasted"].append(st["wasted"])
        out["drawn"].append(st["drawn"])
        out["gas"].append(len([c for c in hand if not is_land(c)]))
        out["discards"].append(st["discards"])
        out["missed"].append(st["missed"])
        out["cast"].append(st["cast"])
        out["land_draws"].append(st["land_draws"])
    out["thinned"] = st["thinned"]
    out["cmdr_turn"] = st["cmdr"] or turns + 1
    out["colors_turn"] = st["colors_turn"] or turns + 1
    return out


# ---------------------------------------------------------------- mulligans

CHEAP_HELP = RAMP + (CANTRIP, DRAW2, VALUE)


def keep_rule(hand, mulls, to_bottom):
    """curve.py's keep rule (it counts lands, not colors)."""
    lands = sum(is_land(c) for c in hand)
    if mulls == 0:
        return 3 <= lands <= 5 or (lands == 2 and any(c[0] in CHEAP_HELP for c in hand))
    if to_bottom == 0:
        return 2 <= lands <= 5
    if to_bottom == 1:
        return 2 <= lands <= 6
    return lands >= 1


def bottom_cards(hand, k):
    """curve.py's rule for what goes to the bottom: a land if you have more
    than four (one of your most common color), else your most expensive spell."""
    hand = list(hand)
    for _ in range(k):
        lands = [c for c in hand if is_land(c)]
        if len(lands) > 4:
            # A tapped land first, then a basic of your most common color,
            # fetchlands last.
            rank = {TAPLAND: 0, LAND: 1, FETCH: 2}
            pick = min(lands, key=lambda c: (rank[c[0]], len(c[2]),
                                             -sum(c[2] == x[2] for x in lands)))
        else:
            spells = [c for c in hand if c[0] == SPELL]
            others = [c for c in hand if not is_land(c)]
            if spells:
                pick = max(spells, key=lambda c: c[1])
            elif others:
                pick = max(others, key=lambda c: c[1])
            else:
                pick = lands[0]
        hand.remove(pick)
    return hand


def mulligan(deck, rng, mulls=1):
    """London mulligan starting from `mulls` mulligans already taken.
    mulls=0 is a fresh seven, mulls=1 the free mulligan (back to seven)."""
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
