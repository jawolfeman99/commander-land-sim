#!/usr/bin/env python3
"""
Is your curve too high?

Monte Carlo goldfish sim for a 99-card Commander library, built on the card
draw episode's sim (same cards, same play rules). New here: you set the
deck's average mana value and the sim builds the spell curve to match.
Same table rules as the earlier videos: London mulligan, first mulligan
free, everyone draws on turn 1. Games run 12 turns.

Average mana value ("--avg") is what deckbuilding sites show: the average
over the nonland cards in the 99 (ramp and draw included, commander and
lands left out). The "other spells" curve is the earlier videos' typical
curve, tilted toward cheap or expensive cards until the average matches.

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
count, ramp and draw cards don't). Also: spells cast (real spells, not your
commander), and how often you cast no real spell in turns 1-4 (a slow start).

    python3 curve.py deck --avg 3.0
    python3 curve.py deck --avg 3.6 --lands 38 --ramp 10
    python3 curve.py deck --avg 3.4 --turns 8

Requires only the Python standard library.
"""
import argparse
import json
import random

LAND, SPELL = "land", "spell"
TAPLAND = "tapland"   # a land that enters tapped (added for the tapped lands episode)
FETCH = "fetch"       # a fetchland that finds a basic, untapped (added for bonus video 4)
LANDS = (LAND, TAPLAND, FETCH)
# Modal double-faced cards, a spell on the front and a land on the back
# (added for bonus video 3). Card is (kind, mana value of the spell side).
MDFC = "mdfc"         # land side can come in untapped (Shatterskull Smashing: pay 3 life)
MDFC_T = "mdfc_t"     # land side always enters tapped (Bala Ged Recovery)
MDFCS = (MDFC, MDFC_T)
# Fast mana (added for bonus video 2). Moxes cost nothing and stay on the table.
MOX = "mox"           # no drawback, on right away (Mox Opal in a full artifact deck)
CHROME = "chrome"     # Chrome Mox: exile a nonland card from your hand
DIAMOND = "diamond"   # Mox Diamond: discard a land
AMBER = "amber"       # Mox Amber: only makes mana while your commander is out
MOXES = (MOX, CHROME, DIAMOND, AMBER)
# Rituals make mana once. RITUAL_MANA is what you get back for the card's cost.
PETAL = "petal"       # Lotus Petal, 0 mana for 1
RITUAL = "ritual"     # Dark Ritual, 1 mana for 3
SONG = "song"         # Seething Song, 3 mana for 5
RITUALS = (PETAL, RITUAL, SONG)
RITUAL_MANA = {PETAL: 1, RITUAL: 3, SONG: 5}
SOL, ROCK, DORK, GROWTH, CULT = "sol", "rock", "dork", "growth", "cultivate"
CANTRIP, DRAW2, DRAW3, ENGINE, VALUE = "cantrip", "draw2", "draw3", "engine", "value"
RAMP = (SOL, DORK, ROCK, GROWTH, CULT)          # cast in this order
DRAWS = (CANTRIP, DRAW2, DRAW3, ENGINE, VALUE)
DRAW_SPELLS = (CANTRIP, DRAW2, DRAW3)            # one-shot draw, cast like this
COST = {SOL: 1, DORK: 1, ROCK: 2, GROWTH: 2, CULT: 3,
        CANTRIP: 1, DRAW2: 2, DRAW3: 4, ENGINE: 3, VALUE: 2,
        MOX: 0, CHROME: 0, DIAMOND: 0, AMBER: 0, PETAL: 0, RITUAL: 1, SONG: 3}
CARDS = {CANTRIP: 1, DRAW2: 2, DRAW3: 3, VALUE: 1}
TURNS = 12
RAMP_FIRST_UNTIL = 4
HAND_LIMIT = 7

DEFAULT_CURVE = {1: 5, 2: 11, 3: 12, 4: 10, 5: 7, 6: 5, 7: 4}
# Shape used when tilting toward a target average. 8 is "8 or more".
SHAPE = {1: 5, 2: 11, 3: 12, 4: 10, 5: 7, 6: 5, 7: 3, 8: 1}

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


def build_deck(lands=36, ramp=None, draw=None, curve=None, tapped=0, fetches=0,
               mdfcs=0, mdfc_mv=3, mdfc_tapped=True, partners=()):
    """99 cards: lands, ramp, draw, and other spells filling the rest on a
    typical curve. tapped: how many of the lands enter the battlefield tapped.
    fetches: how many of the lands are fetchlands (the rest are basics).
    mdfcs (bonus video 3): spell/land cards on top of the lands, with a spell
    side of mana value mdfc_mv. They take spell slots: the other spells fill
    what's left. mdfc_tapped: the land side always enters tapped.
    partners (added for analyze.py): pairs of cards that find each other
    ("Partner with"), each card given by its mana value, or by its kind if
    it's ramp or draw: [(3, 6), (2, ENGINE)]. A spell with a partner has a
    third part, for play: the pair's number, or its partner's kind."""
    if tapped + fetches > lands:
        raise ValueError("more tapped lands and fetchlands than lands")
    deck = ([(LAND, 0)] * (lands - tapped - fetches) + [(TAPLAND, 0)] * tapped
            + [(FETCH, 0)] * fetches)
    for k, n in list((ramp or {}).items()) + list((draw or {}).items()):
        deck += [(k, COST[k])] * n
    deck += [(MDFC_T if mdfc_tapped else MDFC, mdfc_mv)] * mdfcs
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
    for pair, (a, b) in enumerate(partners):
        for mine, other in ((a, b), (b, a)):
            if (SPELL, mine) in spells:
                spells[spells.index((SPELL, mine))] = (
                    SPELL, mine, other if other in COST else pair)
    return deck + spells


def tilt(k, n):
    """n spells on SHAPE tilted by exp(k * mv), rounded to whole cards."""
    import math
    w = {mv: SHAPE[mv] * math.exp(k * mv) for mv in SHAPE}
    tot = sum(w.values())
    raw = {mv: n * w[mv] / tot for mv in w}
    out = {mv: int(raw[mv]) for mv in raw}
    left = n - sum(out.values())
    for mv in sorted(raw, key=lambda m: raw[m] - out[m], reverse=True)[:left]:
        out[mv] += 1
    return out


def curve_for(avg, lands=36, ramp=None, draw=None, mdfcs=0, mdfc_mv=3):
    """Spell curve that puts the deck's nonland average mana value at avg.
    MDFCs (added for the web page) count as nonland cards with their spell
    side's mana value."""
    fixed = [(k, n) for k, n in list((ramp or {}).items()) + list((draw or {}).items())]
    nfix = sum(n for _, n in fixed) + mdfcs
    mvfix = sum(COST[k] * n for k, n in fixed) + mdfcs * mdfc_mv
    nspell = 99 - lands - nfix
    want = avg * (99 - lands) - mvfix          # total MV the spells must have
    lo, hi = -4.0, 4.0
    for _ in range(60):
        mid = (lo + hi) / 2
        c = tilt(mid, nspell)
        if sum(mv * x for mv, x in c.items()) < want:
            lo = mid
        else:
            hi = mid
    best = min((tilt(x, nspell) for x in (lo, hi)),
               key=lambda c: abs(sum(mv * x for mv, x in c.items()) - want))
    # Rounding can leave the average a little off: nudge single cards up or
    # down one mana value (from the fullest slot) until it's as close as it gets.
    # A gap of exactly half a mana value can't get closer (one step just flips
    # its sign), so stop there too; "< 0.5" looped forever on e.g. --avg 3.5
    # with 36 lands.
    while True:
        gap = want - sum(mv * x for mv, x in best.items())
        if abs(gap) <= 0.5:
            break
        step = 1 if gap > 0 else -1
        ok = [mv for mv in best if best[mv] and 1 <= mv + step <= 8]
        if not ok:
            break
        mv = max(ok, key=lambda m: best[m])
        best[mv] -= 1
        best[mv + step] += 1
    return {mv: x for mv, x in best.items() if x}


def avg_mv(deck):
    nl = [c[1] for c in deck if c[0] not in LANDS]
    return sum(nl) / len(nl)


# ---------------------------------------------------------------- mulligans

def count(hand, *kinds):
    return sum(1 for c in hand if c[0] in kinds)


CHEAP_HELP = RAMP + (CANTRIP, DRAW2, VALUE)


def keep_rule(hand, mulls, to_bottom):
    """First seven: 3-5 lands, or 2 lands plus ramp or a cheap draw card.
    Second seven (after the free mulligan): 2-5 lands. Six: 2-6. Smaller:
    anything with a land. Tapped lands count as lands."""
    lands = count(hand, *LANDS)
    if mulls == 0:
        return 3 <= lands <= 5 or (lands == 2 and count(hand, *CHEAP_HELP) > 0)
    if to_bottom == 0:
        return 2 <= lands <= 5
    if to_bottom == 1:
        return 2 <= lands <= 6
    return lands >= 1


def spare_land(hand):
    """The land you'd rather lose: tapped first, then a basic, then a fetch."""
    for k in (TAPLAND, LAND, FETCH):
        if (k, 0) in hand:
            return (k, 0)
    return None


def bottom_cards(hand, k):
    hand = list(hand)
    for _ in range(k):
        if count(hand, *LANDS) > 4:
            pick = spare_land(hand)
        else:
            spells = [c for c in hand if c[0] == SPELL]
            others = [c for c in hand if c[0] not in LANDS]
            if spells:
                pick = max(spells, key=lambda c: c[1])
            elif others:
                pick = max(others, key=lambda c: c[1])
            else:
                pick = spare_land(hand)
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

def best_first(fits, mana):
    """The most expensive card that is part of a combination using as much of
    your mana as possible. fits: cards you can afford, most expensive first."""
    def sums(cards):
        # Bit n is set if some of these cards cost exactly n mana together.
        bits = 1
        for c in cards:
            bits |= bits << c[1]
        return bits
    top = (sums(fits) & ((2 << mana) - 1)).bit_length() - 1
    for i, c in enumerate(fits):
        if sums(fits[i + 1:]) >> (top - c[1]) & 1:
            return c
    return fits[0]


def play(hand, lib, commander=4, turns=TURNS, engine_early=True, colors=False,
         cmdr_pips=2, tap_policy="smart", ramp_thins=True, search_rng=None,
         cmdr_ability=None, mdfc_land_until=99, mdfc_smart=True,
         exact_lookahead=False, chrome_until=4, diamond_spare=1,
         ritual_policy="commander", cmdr_removed=False, fit="biggest",
         cmdr_mana=0, cmdr_draw=0, cmdr_cast_draw=0, removed_after=0):
    """One goldfish game. colors=True (added for the Sol Ring episode) adds a
    simple color rule: Sol Ring makes colorless mana, everything else makes
    colored mana. Your commander needs cmdr_pips colored mana, every other
    spell needs one (rocks and Sol Ring need none). Off by default, so the
    earlier videos' numbers don't change.

    Tapped lands (added for the tapped lands episode) only matter if the deck
    has some (build_deck(..., tapped=N)). When you hold both kinds of land,
    tap_policy picks which one to play:
      smart         play out the turn both ways and play the tapped land
                    unless the untapped one lets you spend more mana this turn
      tapped_first  always play the tapped land first (get it out of the way)
      untapped_first always play the untapped land first (save the tapped one)

    Fetchlands (added for bonus video 4) only matter if the deck has some
    (build_deck(..., fetches=N)). A fetch is played first when you have one
    and cracked right away: a basic leaves your library and comes in untapped.
    ramp_thins=False is a what-if for the same video: Rampant Growth and
    Cultivate make their lands out of thin air instead of taking them from
    your library, so you can see what the thinning alone is worth.

    search_rng (also bonus video 4): when you search your library you shuffle
    it, so the basic you take is a random one. Give a random.Random here and
    the sim takes a random basic. Without it the sim takes the next basic in
    the library, as the earlier videos did (that slightly overstates what
    thinning does to your next few draws).

    MDFCs (added for bonus video 3) only matter if the deck has some
    (build_deck(..., mdfcs=N)). When you have no other land to play, you play
    an MDFC as a land while you have fewer than mdfc_land_until lands out.
    You only cast one as a spell once your lands out plus the real lands in
    your hand reach mdfc_land_until, so you don't spend a land drop you
    still need. With several in hand, the one with the biggest spell side
    becomes the land. mdfc_smart: a tapped MDFC is also a tapped land for
    tap_policy, so the smart policy plays it as your land (keeping a basic
    in hand) on a turn where that costs you no mana. Needs you to still want
    lands (fewer than mdfc_land_until out).

    cmdr_ability (added for analyze.py): what your commander does once it's
    out, as a dict: "draws" extra cards each turn and "mana" each turn (both
    from your next turn on, like a draw engine or a mana creature), and
    "cast_draw" cards drawn when it's cast. Left out, the commander does
    nothing once cast, as in the videos. Two commanders (partners, or a
    commander and its Background): commander is the costlier one and
    cmdr_ability["partner"] the other, {"cost": its mana value, plus its own
    "draws", "mana", "cast_draw"}; cmdr_ability["together"] is what they do
    once both are out. Each is cast on its own, the costlier first when both
    fit, and the commander's turn is the turn both are out.

    exact_lookahead (added with the random land search): the smart tapped
    land rule plays the turn both ways, and a random land search in the
    first try moves search_rng along. True saves and restores it, so both
    tries see the same search. Off by default because bonus video 3's
    numbers were made without it.

    Moxes and rituals (added for bonus video 2) only matter if the deck has
    some (put them in build_deck's ramp dict, e.g. {CHROME: 1, RITUAL: 4}).
    Moxes are played as soon as you can. Chrome Mox exiles the most expensive
    spell in your hand, and only through turn chrome_until (later on the card
    is worth more than the mana). Mox Diamond discards a land once you have
    diamond_spare lands in hand besides the one you play this turn. Mox Amber
    makes mana from the moment your commander is out.
    Rituals are cast when they get your commander out this turn. Otherwise you
    cast one when it lets you spend all of its extra mana on spells this turn:
    ritual_policy "commander" holds them until your commander is out, "asap"
    doesn't wait (and will also power out a draw engine).

    cmdr_removed (also bonus video 2): an opponent removes your commander once,
    right after the turn you first cast it. It costs 2 more the second time.
    cmdr_turn is still the first cast, cmdr_back_turn is the second.

    fit (added for episode 12) picks which spell to cast next:
      biggest  the most expensive one you can afford (all earlier videos)
      best     look at every combination of spells in your hand and go for the
               one that uses the most mana this turn. With 6 mana and a 5, a
               4 and a 2 in hand that's the 4 and the 2. If there's a tie it
               casts the most expensive card first.

    What your commander does (added for bonus video 9). All 0 by default: a
    commander that only costs mana, as in every earlier video.
      cmdr_mana       extra mana every turn, starting the turn after you cast
                      it (it has to untap first, like a mana dork)
      cmdr_draw       extra cards every turn, starting the turn after you
                      cast it (like a draw engine)
      cmdr_cast_draw  cards you draw whenever you cast a real spell with your
                      commander out, from the turn you cast it
    removed_after: with cmdr_removed, how many turns after the first cast the
    removal comes. 0 is right away, before a cmdr_mana or cmdr_draw commander
    has done anything.
    out["cmdr_paid"] is the part of "spent" that went into your commander.

    Not modeled together, so asking for both is an error: cmdr_removed with
    cmdr_ability, and two commanders with Moxes or rituals."""
    hand = list(hand)
    lib = list(lib)
    st = dict(pos=0, lands=0, rocks=0, dorks_ready=0, dorks_new=0, engines=0,
              engines_new=0, cmdr=None, spent=0, other=0, wasted=0, drawn=0,
              discards=0, missed=0, played=False, avail=0, t=0, cast=0,
              sol=0, cavail=0, tapped=0, amber=0, first=None, back=None, cmdr_paid=0)
    out = {k: [] for k in ("lands", "mana", "spent", "wasted", "drawn", "gas",
                           "discards", "missed", "empty", "cast", "idle", "dead",
                           "land_draws", "need", "had", "cmdr_paid")}
    st["land_draws"] = 0
    st["main"] = st["partner"] = None
    partner = (cmdr_ability or {}).get("partner")
    # What your commander and every card you've drawn cost (added for
    # analyze.py's mana budget).
    st["need"] = (sum(c[1] for c in hand) + commander
                  + (partner["cost"] if partner else 0))
    st["thinned"] = 0
    st["mdfc_land"] = 0
    st["mdfc_spell"] = 0
    st["mox_played"] = 0
    st["rituals_cast"] = 0
    fast = any(c[0] in MOXES or c[0] in RITUALS for c in hand + lib)
    if cmdr_removed and cmdr_ability:
        raise ValueError("cmdr_removed doesn't work with cmdr_ability")
    if fast and partner:
        raise ValueError("two commanders don't work with Moxes or rituals")

    def draw(n):
        for _ in range(n):
            if st["pos"] < len(lib):
                hand.append(lib[st["pos"]])
                st["land_draws"] += lib[st["pos"]][0] in LANDS
                st["need"] += lib[st["pos"]][1]
                st["pos"] += 1
                st["drawn"] += 1

    def find_partner(pair):
        """Put a spell's partner (build_deck's partners) into your hand."""
        for i in range(st["pos"], len(lib)):
            if (lib[i][0] == pair if pair in COST else lib[i][2:] == (pair,)):
                hand.append(lib.pop(i))
                st["need"] += hand[-1][1]
                st["drawn"] += 1
                return

    def fetch_land(thin=True):
        """Take a basic from the library (Rampant Growth, Cultivate, a
        fetchland). thin=False: the basic comes from outside the game."""
        if not thin:
            return True
        if search_rng is not None:
            basics = [i for i in range(st["pos"], len(lib)) if lib[i] == (LAND, 0)]
            if not basics:
                return False
            lib.pop(search_rng.choice(basics))
            st["thinned"] += 1
            return True
        for i in range(st["pos"], len(lib)):
            if lib[i] == (LAND, 0):
                lib.pop(i)
                st["thinned"] += 1
                return True
        return False

    def land_drop(kind=None):
        if st["played"]:
            return
        asked = kind
        if kind is None:
            # Mid-turn (after drawing): the untapped land if you have one.
            kind = LAND if (LAND, 0) in hand or (FETCH, 0) in hand else TAPLAND
        if kind == LAND and (FETCH, 0) in hand:
            kind = FETCH                      # untapped too, and thins
        if (kind, 0) not in hand:
            mdfc_drop(tapped_only=asked == TAPLAND)
            return
        hand.remove((kind, 0))
        st["played"] = True
        if kind == FETCH and not fetch_land():
            return                            # no basic left to find
        st["lands"] += 1
        if kind in (LAND, FETCH):
            st["avail"] += 1
            st["cavail"] += 1
        else:
            st["tapped"] += 1

    def mdfc_drop(tapped_only=False):
        # No other land to play: an MDFC, if you still want lands.
        if st["lands"] >= mdfc_land_until:
            return
        ms = [c for c in hand if c[0] in ((MDFC_T,) if tapped_only else MDFCS)]
        if not ms:
            return
        c = max(ms, key=lambda c: (c[1], c[0] == MDFC))
        hand.remove(c)
        st["played"] = True
        st["lands"] += 1
        st["mdfc_land"] += 1
        if c[0] == MDFC:
            st["avail"] += 1
            st["cavail"] += 1
        else:
            st["tapped"] += 1

    def mdfc_castable():
        return st["lands"] + count(hand, *LANDS) >= mdfc_land_until

    def pips(card):
        if not colors or card[0] in (SOL, ROCK):
            return 0
        return 1

    def can_pay(cost, need):
        return st["avail"] >= cost and st["cavail"] >= need

    def spend(cost, need):
        # Colored mana pays the colored part; colorless (Sol Ring) goes first
        # on the rest.
        colorless = min(cost - need, st["avail"] - st["cavail"])
        st["cavail"] -= cost - colorless
        st["avail"] -= cost

    def pay(card):
        hand.remove(card)
        spend(card[1], pips(card))

    def use_ability(ability):
        if ability:
            st["engines_new"] += ability.get("draws", 0)
            st["dorks_new"] += ability.get("mana", 0)
            if ability.get("cast_draw"):
                draw(ability["cast_draw"])
                land_drop()

    def try_pair(need):
        # Two commanders (added for analyze.py): each is cast on its own.
        for key, cost, ability in (("main", commander, cmdr_ability),
                                   ("partner", partner["cost"], partner)):
            if st[key] is None and can_pay(cost, need):
                spend(cost, need)
                st["spent"] += cost
                st["cmdr_paid"] += cost
                st[key] = st["t"]
                use_ability(ability)
                if st["main"] is not None and st["partner"] is not None:
                    st["cmdr"] = st["first"] = st["t"]
                    use_ability(cmdr_ability.get("together"))
                return True
        return False

    def cmdr_cost():
        return commander if st["first"] is None else commander + 2

    def try_commander():
        need = cmdr_pips if colors else 0
        if partner:
            return try_pair(need)
        cost = cmdr_cost()
        if st["cmdr"] is None and can_pay(cost, need):
            spend(cost, need)
            st["spent"] += cost
            st["cmdr_paid"] += cost
            st["cmdr"] = st["t"]
            if st["first"] is None:
                st["first"] = st["t"]
            else:
                st["back"] = st["t"]
            st["avail"] += st["amber"]        # Mox Amber wakes up
            st["cavail"] += st["amber"]
            if cmdr_ability:
                st["engines_new"] += cmdr_ability.get("draws", 0)
                st["dorks_new"] += cmdr_ability.get("mana", 0)
                if cmdr_ability.get("cast_draw"):
                    draw(cmdr_ability["cast_draw"])
                    land_drop()
            return True
        return False

    def mox_mana():
        st["avail"] += 1
        st["cavail"] += 1

    def try_mox():
        """Play a Mox if you can pay its price. They cost no mana."""
        for k in (MOX, AMBER, DIAMOND, CHROME):
            c = (k, 0)
            if c not in hand:
                continue
            if k == AMBER:
                st["amber"] += 1
                if st["cmdr"] is not None:
                    mox_mana()
            else:
                if k == DIAMOND:
                    if count(hand, *LANDS) < max(1, diamond_spare + (not st["played"])):
                        continue
                    hand.remove(spare_land(hand))
                elif k == CHROME:
                    # Exile a colored card: a spell if you have one, or else
                    # draw or green ramp. Never a rock or another Mox.
                    if st["t"] > chrome_until:
                        continue
                    pitch = ([x for x in hand if x[0] == SPELL]
                             or [x for x in hand if x[0] in DRAWS + (DORK, GROWTH, CULT)])
                    if not pitch:
                        continue
                    hand.remove(max(pitch, key=lambda x: x[1]))
                st["rocks"] += 1
                mox_mana()
            hand.remove(c)
            st["mox_played"] += 1
            return True
        return False

    def ritual_chain(enough):
        """The fewest rituals from your hand, cheapest first, that get you to
        a point where enough(mana, colored mana, mana gained) is true."""
        have = sorted((c for c in hand if c[0] in RITUALS), key=lambda c: c[1])
        for n in range(1, len(have) + 1):
            for start in range(len(have) - n + 1):
                a, ca, chain = st["avail"], st["cavail"], []
                for c in have[start:start + n]:
                    if a < c[1] or (colors and ca < min(c[1], 1)):
                        break
                    colorless = min(c[1] - min(c[1], 1), a - ca)
                    a += RITUAL_MANA[c[0]] - c[1]
                    ca += RITUAL_MANA[c[0]] - (c[1] - colorless)
                    chain.append(c)
                else:
                    if enough(a, ca, a - st["avail"]):
                        return chain
        return []

    def cast_rituals(chain):
        for c in chain:
            pay(c)
            st["avail"] += RITUAL_MANA[c[0]]
            st["cavail"] += RITUAL_MANA[c[0]]
            st["other"] += c[1]
            st["rituals_cast"] += 1

    def try_ritual_commander():
        if st["cmdr"] is not None:
            return False
        need = cmdr_pips if colors else 0
        chain = ritual_chain(lambda a, ca, gain: a >= cmdr_cost() and ca >= need)
        if not chain:
            return False
        sol = (SOL, COST[SOL])
        if sol in hand and can_pay(1, 0):     # Sol Ring first, it may be enough
            return False
        cast_rituals(chain)
        return try_commander()

    def spells_for(mana):
        """Mana spent if you keep casting the biggest spell that fits."""
        left = mana
        for c in sorted((c for c in hand if c[0] in (SPELL, VALUE)), key=lambda c: -c[1]):
            if c[1] <= left:
                left -= c[1]
        return mana - left

    def try_ritual_spell():
        if st["cmdr"] is None and ritual_policy == "commander":
            return False
        now = spells_for(st["avail"])
        chain = ritual_chain(lambda a, ca, gain: spells_for(a) - now >= gain)
        if chain:
            cast_rituals(chain)
            while try_spell():
                pass
            return True
        eng = (ENGINE, COST[ENGINE])
        if ritual_policy == "asap" and eng in hand and st["avail"] < COST[ENGINE]:
            chain = ritual_chain(lambda a, ca, gain: a >= COST[ENGINE])
            if chain:
                cast_rituals(chain)
                return try_engine()
        return False

    def try_ramp():
        for k in RAMP:
            c = (k, COST[k])
            if c in hand and can_pay(c[1], pips(c)):
                pay(c)
                st["other"] += c[1]
                if k == SOL:
                    st["rocks"] += 2
                    st["sol"] += 1
                    st["avail"] += 2
                elif k == ROCK:
                    st["rocks"] += 1
                    st["avail"] += 1
                    st["cavail"] += 1
                elif k == DORK:
                    st["dorks_new"] += 1
                else:
                    if fetch_land(ramp_thins):
                        st["lands"] += 1          # enters tapped
                    if k == CULT and fetch_land(ramp_thins):
                        hand.append((LAND, 0))
                        land_drop()
                return True
        return False

    def try_engine():
        c = (ENGINE, COST[ENGINE])
        if c in hand and can_pay(c[1], pips(c)):
            pay(c)
            st["other"] += c[1]
            st["engines_new"] += 1
            return True
        return False

    def castable_spells():
        fits = [c for c in hand if c[0] in (SPELL, VALUE) and can_pay(c[1], pips(c))]
        if any(c[0] in MDFCS for c in hand) and mdfc_castable():
            fits += [c for c in hand if c[0] in MDFCS and can_pay(c[1], pips(c))]
        return fits

    def try_draw_spell():
        # Cheapest one-shot draw that fits... unless a bigger one fits and
        # there's nothing else to do; keep it simple: the most cards that fit.
        fits = [c for c in hand if c[0] in DRAW_SPELLS and can_pay(c[1], pips(c))]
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
        fits.sort(key=lambda c: (c[1], c[0] == VALUE or len(c) > 2), reverse=True)
        c = fits[0]
        if fit == "best" and len(fits) > 1 and c[1] < st["avail"]:
            c = best_first(fits, st["avail"])
        pay(c)
        st["spent"] += c[1]
        st["cast"] += 1
        st["mdfc_spell"] += c[0] in MDFCS
        if c[0] == VALUE:
            draw(1)
            land_drop()
        for pair in c[2:]:
            find_partner(pair)
        if cmdr_cast_draw and st["cmdr"] is not None:
            draw(cmdr_cast_draw)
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
        cmdr_on = st["cmdr"] is not None      # out since an earlier turn
        draw(1 + st["engines"] + (cmdr_draw if cmdr_on else 0))
        extra = cmdr_mana if cmdr_on else 0
        st["avail"] = st["lands"] + st["rocks"] + st["dorks_ready"] + extra
        if st["cmdr"] is not None:
            st["avail"] += st["amber"]
        st["cavail"] = st["avail"] - 2 * st["sol"]
        before = st["spent"] + st["other"]
        early = t <= RAMP_FIRST_UNTIL

        def main_phase():
            while True:
                if fast and try_mox():
                    continue
                if try_commander():
                    continue
                if fast and try_ritual_commander():
                    continue
                if early and (try_ramp() or (engine_early and try_engine())):
                    continue
                if need_cards() and try_draw_spell():
                    continue
                if fast and try_ritual_spell():
                    continue
                if try_spell():
                    continue
                if try_draw_spell():
                    continue
                if (not early and try_ramp()) or try_engine():
                    continue
                break

        def run_turn(kind):
            land_drop(kind)
            # Mana you have this turn before casting anything (tapped land
            # not counted).
            st["mana_now"] = (st["lands"] - st["tapped"] + st["rocks"] + st["dorks_ready"] + extra
                              + (st["amber"] if st["cmdr"] is not None else 0))
            main_phase()
            return st["spent"] + st["other"]

        tap_option = (TAPLAND, 0) in hand or (
            mdfc_smart and st["lands"] < mdfc_land_until
            and any(c[0] == MDFC_T for c in hand))
        both = ((LAND, 0) in hand or (FETCH, 0) in hand) and tap_option
        if not both or tap_policy == "untapped_first":
            run_turn(None)
        elif tap_policy == "tapped_first":
            run_turn(TAPLAND)
        else:
            # Smart: try the untapped land, then the tapped one, and keep the
            # tapped one unless it costs you mana this turn. The only
            # randomness inside a turn is a random land search; with
            # exact_lookahead its state is saved too, so the look ahead is
            # exact.
            exact = exact_lookahead and search_rng is not None
            snap = (list(hand), list(lib), dict(st),
                    search_rng.getstate() if exact else None)

            def restore():
                hand[:] = snap[0]
                lib[:] = snap[1]
                st.clear()
                st.update(snap[2])
                if snap[3] is not None:
                    search_rng.setstate(snap[3])
            got_untapped = run_turn(LAND)
            restore()
            if run_turn(TAPLAND) < got_untapped:
                restore()
                run_turn(LAND)
        if (cmdr_removed and st["first"] is not None and st["back"] is None
                and t == st["first"] + removed_after):
            st["cmdr"] = None
        if not st["played"]:
            st["missed"] += 1
        mana_now = st["mana_now"]
        st["tapped"] = 0
        out["idle"].append(st["spent"] + st["other"] == before and st["t"] >= 2)
        out["dead"].append(len([c for c in hand if c[0] in (SPELL, VALUE)
                                and c[1] > mana_now + 1]))
        st["wasted"] += st["avail"]
        nonland = [c for c in hand if c[0] not in LANDS]
        out["empty"].append(len(nonland) == 0)
        while len(hand) > HAND_LIMIT:
            if count(hand, *LANDS) > 2:
                hand.remove(spare_land(hand))
            else:
                nl = [c for c in hand if c[0] not in LANDS]
                hand.remove(max(nl, key=lambda c: c[1]) if nl else spare_land(hand))
            st["discards"] += 1
        out["lands"].append(st["lands"])
        out["mana"].append(mana_now)
        out["spent"].append(st["spent"])
        out["wasted"].append(st["wasted"])
        out["need"].append(st["need"])
        out["had"].append(st["spent"] + st["other"] + st["wasted"])
        out["drawn"].append(st["drawn"])
        out["gas"].append(len([c for c in hand if c[0] not in LANDS]))
        out["discards"].append(st["discards"])
        out["missed"].append(st["missed"])
        out["cast"].append(st["cast"])
        out["land_draws"].append(st["land_draws"])
        out["cmdr_paid"].append(st["cmdr_paid"])
    out["thinned"] = st["thinned"]
    out["mdfc_land"] = st["mdfc_land"]
    out["mdfc_spell"] = st["mdfc_spell"]
    out["mox_played"] = st["mox_played"]
    out["rituals_cast"] = st["rituals_cast"]
    out["cmdr_turn"] = st["first"] or turns + 1
    out["cmdr_back_turn"] = st["back"] or turns + 1
    return out



class Tally:
    def __init__(self, turns, cmdr_turn=4):
        self.cmdr_turn = cmdr_turn
        self.n = 0
        self.s = {}
        self.turns = turns

    def add(self, key, v):
        self.s[key] = self.s.get(key, 0) + v

    def game(self, r, mulls):
        self.n += 1
        a = self.add
        a("cmdr_turn", r["cmdr_turn"])
        a("cmdr_on_time", r["cmdr_turn"] <= self.cmdr_turn)
        a("mulls", mulls)
        a("stuck_t4", r["lands"][3] <= 2)
        a("missed_t1_t6", r["missed"][5])
        a("no_spell_t1_t4", r["cast"][3] == 0)
        a("cast_t1_t4", r["cast"][3])
        for T in (6, 8, 10, 12):
            if T <= self.turns:
                a(f"spent_t1_t{T}", r["spent"][T - 1])
                a(f"wasted_t1_t{T}", r["wasted"][T - 1])
                a(f"discards_t1_t{T}", r["discards"][T - 1])
                a(f"drawn_t1_t{T}", r["drawn"][T - 1])
                a(f"cast_t1_t{T}", r["cast"][T - 1])
        for t in range(self.turns):
            a(f"spent_t{t + 1}", r["spent"][t])
            a(f"gas_t{t + 1}", r["gas"][t])
            a(f"empty_t{t + 1}", r["empty"][t])
            a(f"idle_t{t + 1}", r["idle"][t])
            a(f"dead_t{t + 1}", r["dead"][t])
            a(f"wasted_t{t + 1}", r["wasted"][t] - (r["wasted"][t - 1] if t else 0))

    def budget(self, r):
        """Adds one game's mana budget (deck_test's mana_budget)."""
        for t in range(self.turns):
            self.add(f"need_t{t + 1}", r["need"][t])
            self.add(f"had_t{t + 1}", r["had"][t])

    def spare(self, r, mana):
        """Adds whether this much mana has gone unused on one turn, by each
        turn, with your commander out since an earlier one (deck_test's
        spare)."""
        had = False
        for t in range(self.turns):
            unused = r["wasted"][t] - (r["wasted"][t - 1] if t else 0)
            had = had or (r["cmdr_turn"] <= t and unused >= mana)
            self.add(f"spare_t{t + 1}", had)

    def result(self):
        n = float(self.n)
        return {"games": self.n, **{k: v / n for k, v in self.s.items()}}


HAND_FILTERS = {
    "engine": lambda h: count(h, ENGINE) > 0,
}


def deck_test(lands=36, ramp=None, draw=None, commander=4, games=20000,
              seed=1, turns=TURNS, engine_early=True, hand=None, avg=None,
              curve=None, random_search=False, cmdr_ability=None, tapped=0,
              fetches=0, mana_budget=False, partners=(), spare=0):
    """Whole games with the mulligan rule. avg: target nonland average mana
    value (builds the spell curve). curve: give the spell curve yourself
    instead. engine_early=False holds draw engines until your other spells
    are cast. hand: optional name from HAND_FILTERS; only games whose kept
    hand passes it count. random_search: land searches take a random basic,
    not the next one (own random stream, so the shuffles don't change).
    cmdr_ability: what your commander does once cast (see play). tapped,
    fetches: how many of the lands enter tapped or are fetchlands (see
    build_deck; added for analyze.py's whole-deck check, default none).
    mana_budget (added for analyze.py): also count, by each turn, what your
    commander and the cards you've drawn cost (need_t1, ...) and all the mana
    you've had, spent or not (had_t1, ...). The games don't change.
    partners: pairs of cards that find each other (see build_deck).
    spare (added for analyze.py): also count, by each turn, the chance you've
    had a turn with this much mana unused and your commander already out
    (spare_t1, ...), for one with an ability to spend it on. The games don't
    change."""
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if random_search else None
    if avg is not None:
        curve = curve_for(avg, lands, ramp, draw)
    deck = build_deck(lands, ramp, draw, curve, tapped=tapped, fetches=fetches,
                      partners=partners)
    t = Tally(turns, commander)
    keep = HAND_FILTERS[hand] if hand else None
    while t.n < games:
        h, lib, m = mulligan(deck, rng)
        if keep and not keep(h):
            continue
        r = play(h, lib, commander, turns, engine_early, search_rng=srng,
                 cmdr_ability=cmdr_ability, exact_lookahead=True)
        t.game(r, m)
        if mana_budget:
            t.budget(r)
        if spare:
            t.spare(r, spare)
    r = t.result()
    r.update({"lands": lands, "commander": commander, "turns": turns,
              "avg": round(avg_mv(deck), 3), "target": avg})
    r["curve"] = " ".join(f"{mv}:{sum(1 for c in deck if c[:2] == (SPELL, mv))}"
                          for mv in range(1, 9))
    r["ramp"] = sum((ramp or {}).values())
    r.update({k: (draw or {}).get(k, 0) for k in DRAWS})
    r["draw"] = sum((draw or {}).values())
    return r


def show(r):
    print(f"Deck: average mana value {r['avg']:.2f} (other spells by MV: {r['curve']}).")
    print(f"      {r['lands']} lands, {r['ramp']} ramp, {r['draw']} draw "
          f"(cantrips {r[CANTRIP]}, draw-twos {r[DRAW2]}, draw-threes {r[DRAW3]}, "
          f"engines {r[ENGINE]}, value creatures {r[VALUE]}). "
          f"{r['games']:,} games, {r['turns']} turns.\n")
    rows = [("Commander (MV %d) cast on turn" % r["commander"], "cmdr_turn", "{:.2f}")]
    for T in (6, 8, 10, 12):
        if T <= r["turns"]:
            rows.append((f"Spells cast, turns 1-{T}", f"cast_t1_t{T}", "{:.1f}"))
    for T in (6, 8, 10, 12):
        if T <= r["turns"]:
            rows.append((f"Mana on spells, turns 1-{T}", f"spent_t1_t{T}", "{:.1f}"))
    T = r["turns"]
    rows += [(f"Empty hand at end of turn {T}", f"empty_t{T}", "{:.1%}"),
             (f"Cards drawn, turns 1-{T}", f"drawn_t1_t{T}", "{:.1f}"),
             (f"Mana left unused, turns 1-{T}", f"wasted_t1_t{T}", "{:.1f}"),
             (f"Cards discarded to hand size", f"discards_t1_t{T}", "{:.2f}"),
             ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}"),
             ("No spell cast in turns 1-4", "no_spell_t1_t4", "{:.1%}"),
             ("Average mulligans", "mulls", "{:.2f}")]
    for label, key, fmt in rows:
        print(f"{label:34}{fmt.format(r[key]):>8}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--avg", type=float, default=None,
                   help="average mana value of your nonland cards (default: the typical curve)")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--ramp", type=int, default=8, help="ramp cards in a typical mix (default 8)")
    d.add_argument("--draw", type=int, default=10,
                   help="draw cards in a typical mix (default 10, ignored if you set the counts below)")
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
    own = any(getattr(a, k) for k in DRAWS)
    dm = {k: getattr(a, k) for k in DRAWS} if own else draw_mix(a.draw)
    r = deck_test(a.lands, ramp_mix(a.ramp), dm, a.commander, a.games, a.seed, a.turns,
                  avg=a.avg, random_search=a.random_search)
    print(json.dumps(r, indent=2) if a.json else "", end="")
    if not a.json:
        show(r)
