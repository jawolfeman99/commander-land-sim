"""Changes to a deck: what comes out, what goes in, and how to say it.

The one-card swaps, the plan and "Room to play with" all play your deck with a
few cards swapped. A Step is one such swap: two lands out and two draw spells
in, say. changes() turns steps into the deck to play; the rest puts them in
words, from a table's "two lands for draw engines" to the plan's own advice,
with the names of your cards.

Typical use:

    step = {"cut": {"what": "land"}, "add": "draw2", "count": 2}
    changed = card_changes.changes(run, sim, [step])
    card_changes.cut_words(step["cut"], 2, entries)   # two basic lands (...)
"""

import collections
from collections.abc import Collection
from typing import Any, Literal, TypedDict

from modules import (
    cardtext,
    classify,
    health,
    land_cards,
    sim_cards,
    sim_run,
    whole_deck,
    wording,
)

# A spell this expensive or more is one a cheap spell can replace.
PRICEY = 5
# A spell this cheap or less is one a big spell can replace.
CHEAP = 3
# What the plain spells a change puts in cost: a cheap one for a land or a
# pricey spell, and a big one.
SPELL_COSTS = {"spell": 2, "big": 6}


class _CutWhat(TypedDict):
    """What every cut says."""

    what: Literal["land", "tapped", "spell", "ramp"]


class Cut(_CutWhat, total=False):
    """The cards a plan takes out.

    Attributes:
        what: The kind of card.
        cost: A spell's mana value.
        kind: A ramp card's kind (curve.py's: "rock", "dork", ...).
    """

    cost: int
    kind: str


# What a plan puts in: an untapped land, a cheap or a big spell (SPELL_COSTS),
# or a ramp or draw kind of curve.py.
AddKind = Literal[
    "lands", "spell", "big", "rock", "dork", "growth", "draw2", "engine"
]


class Step(TypedDict):
    """One change of a plan: count cards of cut out, as many of add in."""

    cut: Cut
    add: AddKind
    count: int


# Lands counted as basic when a plan cuts a land.
BASICS = {
    "plains",
    "island",
    "swamp",
    "mountain",
    "forest",
    "wastes",
    "snow-covered plains",
    "snow-covered island",
    "snow-covered swamp",
    "snow-covered mountain",
    "snow-covered forest",
}
# Cards a plan may suggest adding, by kind and color ("" for colorless),
# from the most-played ones that aren't Game Changers. Cards already in the
# deck are left out. tests/check.py plan sorts each one, so a card that does
# something else can't be suggested. Green and white have hardly any cards
# that draw exactly two, so theirs draw three or more. A kind is only tried in
# a deck with a card here in its colors (fits_colors): 1-mana mana creatures
# are all green, and no cheap colorless card draws two.
EXAMPLES: dict[AddKind, dict[str, list[str]]] = {
    "draw2": {
        "B": ["Night's Whisper", "Sign in Blood"],
        "U": ["Deep Analysis", "Stock Up"],
        "R": ["Big Score", "Unexpected Windfall"],
        "G": ["Harmonize", "Return of the Wildspeaker"],
        "W": ["Secret Rendezvous", "Cut a Deal"],
    },
    "engine": {
        "B": ["Phyrexian Arena", "Black Market Connections"],
        "U": ["Bident of Thassa", "Kindred Discovery"],
        "R": ["Professional Face-Breaker", "Laelia, the Blade Reforged"],
        "G": ["Guardian Project", "Beast Whisperer"],
        "W": ["Welcoming Vampire", "Mangara, the Diplomat"],
        "": ["Skullclamp", "Vanquisher's Banner"],
    },
    "rock": {"": ["Arcane Signet", "Fellwar Stone", "Mind Stone"]},
    "dork": {"G": ["Llanowar Elves", "Elvish Mystic", "Birds of Paradise"]},
    "growth": {"G": ["Rampant Growth", "Nature's Lore", "Three Visits"]},
}


def spell_part(cost: int) -> health.Part:
    """Returns which part of the deck a spell of this cost is."""
    return "big" if cost >= PRICEY else cost


# The part of the deck each card added is.
ADD_PARTS: dict[AddKind, health.Part] = {
    "lands": "lands",
    "rock": "ramp",
    "dork": "ramp",
    "growth": "ramp",
    "draw2": "draw",
    "engine": "draw",
    "spell": spell_part(SPELL_COSTS["spell"]),
    "big": spell_part(SPELL_COSTS["big"]),
}


def moves(steps: list[Step]) -> collections.Counter[health.Part]:
    """Counts the cards some changes add to each part, or cut (below 0)."""
    moved: collections.Counter[health.Part] = collections.Counter()
    for step in steps:
        cut = step["cut"]
        gone: health.Part = "lands"
        if cut["what"] == "ramp":
            gone = "ramp"
        elif cut["what"] == "spell":
            gone = spell_part(cut["cost"])
        moved[gone] -= step["count"]
        moved[ADD_PARTS[step["add"]]] += step["count"]
    return moved


def _priced(cost: int, name: str) -> tuple[str, str]:
    """Names one card of a cost, and several: "a 2-mana rock"."""
    return f"a {cost}-mana {name}", f"{cost}-mana {name}s"


# What each kind added is, in words, for one card and for several.
ADD_WORDS: dict[AddKind, tuple[str, str]] = {
    "lands": ("an untapped land", "untapped lands"),
    "rock": _priced(sim_cards.CARDS["rock"].cost, "rock"),
    "dork": _priced(sim_cards.CARDS["dork"].cost, "mana creature"),
    "growth": _priced(sim_cards.CARDS["growth"].cost, "land ramp spell"),
    "draw2": ("a card that draws 2 or more", "cards that draw 2 or more"),
    "engine": (
        "a draw engine (a card that draws every turn)",
        "draw engines (cards that draw every turn)",
    ),
    "spell": _priced(SPELL_COSTS["spell"], "spell"),
    "big": (
        f"a bigger spell (about {SPELL_COSTS['big']} mana)",
        f"bigger spells (about {SPELL_COSTS['big']} mana each)",
    ),
}
# Each ramp kind a plan may cut, for one card and for several.
RAMP_NAMES = {
    "rock": ("mana rock", "mana rocks"),
    "dork": ("mana creature", "mana creatures"),
    "growth": ("land ramp spell", "land ramp spells"),
    "cultivate": ("Cultivate-style spell", "Cultivate-style spells"),
}
# The rocks of a deck whose pricier mana creatures are played as rocks.
BIG_CREATURES = (
    "mana rock or pricier mana creature",
    "mana rocks and pricier mana creatures",
)
# The most card names listed for a cut.
SHOWN_NAMES = 6


def plain_lands(deck: classify.Profile) -> int:
    """Counts the lands a swap may cut: untapped ones that don't fetch.

    The engine deals the tapped lands and the untapped fetches as groups of
    their own, so a deck needs at least as many lands as both.
    """
    return deck["lands"] - deck["tapped"] - deck["untapped_fetches"]


def needs_mana(deck: classify.Profile) -> bool:
    """Tells whether a deck needs its lands and ramp, even if its spells don't.

    Its commander has an ability to spend mana on. Captain Benjamin Sisko's
    deck was told to cut four lands because the mana for his ability counted
    as wasted.
    """
    return "commander_sink" in deck


def fits_colors(add: AddKind, deck: classify.Profile) -> bool:
    """Tells whether a deck's colors have cards of a kind to add.

    EXAMPLES says which colors do. Every deck can add the kinds that aren't in
    it: lands and plain spells.
    """
    by_color = EXAMPLES.get(add)
    if by_color is None or "" in by_color:
        return True
    colors = classify.new_card_colors(deck)
    if not colors and not deck.get("commander_known"):
        # No commander was found, so its colors could be any: it's only sure
        # to have what every color has.
        return by_color.keys() >= set(land_cards.WUBRG)
    return any(color in by_color for color in colors)


def common_costs(curve: dict[int, int]) -> list[int]:
    """Returns what a deck's spells cost, its most common cost first.

    On a tie the cheaper one goes first.

    Args:
        curve: The deck's other spells, {mana value: count}.
    """
    spells = {cost: count for cost, count in curve.items() if count}
    return sorted(spells, key=lambda cost: (-spells[cost], cost))


def cost_words(cost: int) -> str:
    """Says what spells of a curve cost: "3", "1 or less" or "8 or more".

    The sims play a 10-mana spell as one that costs 8, and a free one as one
    that costs 1 (classify.curve_cost).
    """
    if cost == classify.CURVE_BOTTOM:
        return f"{cost} or less"
    return f"{cost} or more" if cost == classify.CURVE_TOP else str(cost)


def spells_of(cost: int) -> tuple[str, str]:
    """Names one spell of a cost, and several: "3-mana spell(s)"."""
    if cost == classify.CURVE_TOP:
        words = cost_words(cost)
        return f"spell that costs {words}", f"spells that cost {words}"
    return f"{cost}-mana spell", f"{cost}-mana spells"


def part_words(part: health.Part) -> str:
    """Names a part of the deck: "ramp", "3-mana spells"."""
    if isinstance(part, int):
        return spells_of(part)[1]
    return {"draw": "card draw", "big": "big spells"}.get(part, part)


def opposite(
    moved: health.Moves, asked: health.Moves, ending: str = "s"
) -> str:
    """Says how a change goes against some advice: "cuts lands", or "".

    Args:
        moved: What the change adds and cuts.
        asked: What the advice does.
        ending: The verb's ending: none for several changes.
    """
    for part, change in asked.items():
        if change * moved.get(part, 0) < 0:
            verb = "cut" if change > 0 else "add"
            return f"{verb}{ending} {part_words(part)}"
    return ""


def cheap_costs(curve: dict[int, int]) -> list[int]:
    """Returns the costs up to CHEAP, the deck's most common first."""
    return [cost for cost in common_costs(curve) if cost <= CHEAP]


def pricey_costs(curve: dict[int, int]) -> list[int]:
    """Returns the costs from PRICEY up, the priciest first."""
    pricey = [cost for cost in common_costs(curve) if cost >= PRICEY]
    return sorted(pricey, reverse=True)


def changes(
    run: sim_run.SimRun, sim: sim_run.SimModule, steps: list[Step]
) -> whole_deck.Changes | None:
    """Returns the deck with these steps made, or None if it can't be.

    Args:
        run: The run.
        sim: The curve engine.
        steps: The swaps to make.
    """
    deck = run.deck
    lands, tapped = deck["lands"], deck["tapped"]
    curve = dict(deck["curve"])
    ramp, draw = run.ramp_counts(sim), run.draw_counts(sim)
    for step in steps:
        cut, add, count = step["cut"], step["add"], step["count"]
        if cut["what"] == "tapped":
            # A tapped land swapped for an untapped one.
            tapped -= count
            continue
        if cut["what"] == "land":
            lands -= count
        elif cut["what"] == "ramp":
            ramp[cut["kind"]] -= count
        else:
            curve[cut["cost"]] = curve.get(cut["cost"], 0) - count
        if add == "lands":
            lands += count
        elif add in SPELL_COSTS:
            cost = SPELL_COSTS[add]
            curve[cost] = curve.get(cost, 0) + count
        elif add in ramp:
            ramp[add] += count
        else:
            draw[add] += count
    # What's left of each group a step can cut from.
    plain = plain_lands({**deck, "lands": lands, "tapped": tapped})
    if min([*curve.values(), *ramp.values(), tapped, plain]) < 0:
        return None
    return {
        "lands": lands,
        "tapped": tapped,
        "curve": curve,
        "ramp": ramp,
        "draw": draw,
    }


def adds_back(add: AddKind, cut: Cut) -> bool:
    """Tells whether what one step adds is what another cuts.

    Lands for a cut land, say, or 2-mana spells for a cut 2-mana spell.
    """
    if cut["what"] == "land":
        return add == "lands"
    if cut["what"] == "ramp":
        return add == cut["kind"]
    return cut["what"] == "spell" and SPELL_COSTS.get(add) == cut["cost"]


def steps_name(steps: list[Step]) -> str:
    """Names a plan in a sim's answer: "cut 2 rock for lands and ..."."""
    return " and ".join(
        f"cut {step['count']} {_cut_name(step)} for {step['add']}"
        for step in steps
    )


def _cut_name(step: Step) -> str:
    """Names what a step cuts: "land", "rock", "3-mana spells"."""
    cut = step["cut"]
    if cut["what"] == "spell":
        return spells_of(cut["cost"])[step["count"] > 1]
    if cut["what"] == "ramp":
        return str(cut["kind"])
    return "tapped land" if cut["what"] == "tapped" else "land"


def _names(
    entries: list[dict[str, Any]], most: int | None = SHOWN_NAMES
) -> str:
    """Joins card names: "A, B and C", with "and N more" past most."""
    names: list[str] = sorted({cardtext.called(entry) for entry in entries})
    if not names:
        return ""
    shown = names[:most]
    rest = len(names) - len(shown)
    if rest > 0:
        return f"{wording.join_names(shown)} and {rest} more"
    return wording.join_names(shown, last=" and ")


def _choose(count: int, of: list[dict[str, Any]]) -> str:
    """Words for cutting count cards from a list: all named when it's exact."""
    if len(of) == count:
        return _names(of)
    return f"{wording.count_word(count)} of {_names(of)}"


def _apart(
    entries: list[classify.Entry],
) -> tuple[list[classify.Entry], list[classify.Entry]]:
    """Splits cards into those to cut first, and ones to spare if you can.

    Kheru Goldkeeper's Treasure, Icetill Explorer's extra lands, Palladium
    Myr's second mana and Animate Dead's or Howlpack Piper's 8-mana creature do
    what the plan is after, though the sims don't count it. A note about what
    a card costs you (Dismember's life) doesn't make it one to spare. Neither
    do the sims count what your commander does with a card (commander_wants).

    Returns:
        (the plain ones, the ones to spare).
    """
    helpers = [entry for entry in entries if worth_sparing(entry)]
    return [entry for entry in entries if entry not in helpers], helpers


def worth_sparing(entry: classify.Entry) -> bool:
    """Says whether a card does more for the deck than the sims count."""
    return bool(
        entry.get("wanted")
        or (entry.get("not_modeled") and not entry.get("too_cheap"))
    )


def _spare_none(entry: classify.Entry) -> classify.Entry:
    """Returns a card without what makes it one to spare (see _apart)."""
    return {
        key: value
        for key, value in entry.items()
        if key not in ("wanted", "not_modeled")
    }


def _keep(helpers: list[classify.Entry]) -> str:
    """Returns the end of a cut that says which cards to spare, or ""."""
    wanted: dict[str, list[classify.Entry]] = {}
    others = []
    for entry in helpers:
        if why := entry.get("wanted"):
            wanted.setdefault(why, []).append(entry)
        else:
            others.append(entry)
    words = "".join(
        f"; keep {_names(cards)} for {why}" for why, cards in wanted.items()
    )
    if others:
        does = "they do more or cost"
        if len(others) == 1:
            does = "it does more or costs"
        words += (
            f"; keep {_names(others, None)} {'too, ' if wanted else ''}if you "
            f"can, since {does} less than the sims count"
        )
    return words


def _all_go(cards: list[classify.Entry]) -> str:
    """Returns the end of a cut that leaves you no choice, or "".

    Scion of the Ur-Dragon's plan cut Animate Dead with no word of what it
    does for that deck.
    """
    _, helpers = _apart(cards)
    if not helpers:
        return ""
    be, them = ("is", "it") if len(helpers) == 1 else ("are", "them")
    return (
        f"; {_names(helpers, None)} {be} worth more here than the sims count, "
        f"so losing {them} costs you more than the numbers show"
    )


def cut_words(
    cut: Cut, count: int, entries: list[Any], must_go: Collection[str] = ()
) -> str:
    """Says which of the deck's cards a plan cuts.

    Args:
        cut: The plan's cut (see questions/plan.py's moves).
        count: How many cards are cut.
        entries: Every card's sorting (classify.build), for the names.
        must_go: What to call the cards that break a rule
            (rule_check.RuleCheck.must_go): a banned Hymn of the Wilds isn't
            one to spare, whatever it does.

    Returns:
        The words, such as "two of Chromatic Lantern, Fellwar Stone ..." or
        "a basic land (Forest)".
    """
    entries = [
        _spare_none(entry) if cardtext.called(entry) in must_go else entry
        for entry in entries
    ]
    what = cut["what"]
    lands = [entry for entry in entries if entry.get("kind") == "land"]
    if what == "land":
        basics = [e for e in lands if e["name"].lower() in BASICS]
        if basics:
            lands_cut = (
                "a basic land"
                if count == 1
                else f"{wording.count_word(count)} basic lands"
            )
            # Four basics is a lot from a deck with seven.
            have = sum(int(e.get("qty") or 1) for e in basics)
            if have > count > 1:
                lands_cut = (
                    f"{wording.count_word(count)} of your {have} basic lands"
                )
            return f"{lands_cut} ({_names(basics)})"
        untapped = [
            e for e in lands if not e.get("tapped") and not e.get("fetch")
        ] or [e for e in lands if not e.get("tapped")]
        return (
            f"{wording.count_word(count)} of your untapped lands "
            f"({_names(untapped)})"
        )
    if what == "tapped":
        tapped = [e for e in lands if e.get("tapped")]
        # Fetches help colors; cut the plain tapped lands first.
        plain = [e for e in tapped if not e.get("fetch")] or tapped
        return f"{_choose(count, plain)} (lands that enter tapped)"
    if what == "ramp":
        ramp = [e for e in entries if e.get("kind") == cut["kind"]]
        kind = RAMP_NAMES.get(cut["kind"], ("ramp card", "ramp cards"))
        # The sims play a mana creature that costs 3 or more as a rock (Kami
        # of Whispered Hopes).
        if cut["kind"] == "rock" and any(
            "creature" in str(e.get("why")) for e in ramp
        ):
            kind = BIG_CREATURES
        # Sol Ring is a mana rock too, but a plan never cuts it.
        kept = [e for e in entries if e.get("kind") == "sol"]
        besides = (
            f" besides {_names(kept)}" if kept and cut["kind"] == "rock" else ""
        )
        if len(ramp) <= count:
            return f"{_names(ramp)} (all your {kind[1]}{besides})" + _all_go(
                ramp
            )
        top = max(int(e.get("mv") or 0) for e in ramp)
        priciest = [e for e in ramp if int(e.get("mv") or 0) == top]
        if len(priciest) == count and not any(map(worth_sparing, priciest)):
            return f"{_names(priciest)} (your priciest {kind[count > 1]})"
        plain, helpers = _apart(ramp)
        if len(priciest) == len(ramp) or len(plain) < count:
            return _least_missed(
                f"{wording.count_word(count)} of your "
                f"{wording.count_word(len(ramp))} {kind[1]}{besides}",
                count,
                ramp,
            )
        by_cost = sorted(
            plain, key=lambda e: (-int(e.get("mv") or 0), cardtext.called(e))
        )
        return (
            f"{wording.count_word(count)} of your {kind[1]}, the priciest "
            "first: "
            + ", ".join(cardtext.called(e) for e in by_cost[:SHOWN_NAMES])
            + (" and more" if len(by_cost) > SHOWN_NAMES else "")
            + _keep(helpers)
        )
    spells = [
        entry
        for entry in entries
        if entry.get("kind") == "spell"
        and classify.curve_cost(entry) == cut["cost"]
    ]
    cost = cost_words(cut["cost"])
    if len(spells) <= count:
        return (
            f"{_names(spells)} (your spell{'s' if count > 1 else ''} that "
            f"cost{'' if count > 1 else 's'} {cost})"
        ) + _all_go(spells)
    return _least_missed(
        f"{wording.count_word(count)} of your "
        f"{wording.count_word(len(spells))} spells that cost {cost}",
        count,
        spells,
    )


def _least_missed(some: str, count: int, cards: list[classify.Entry]) -> str:
    """Says which of some cards to cut when they all cost about the same.

    Args:
        some: How many of what: "two of your five mana rocks".
        count: How many, fewer than there are.
        cards: All there are.
    """
    plain, helpers = _apart(cards)
    if not plain:
        return (
            f"{some}, the ones you'd miss least, since all of them are worth "
            f"more here than the sims count ({_names(helpers)})"
        )
    short = count - len(plain)
    if short > 0:
        # Not enough of the others: some of the helpers have to go too.
        return (
            f"{some}: {_names(plain)} first, then the "
            f"{wording.count_word(short)} you'd miss least of the rest, which "
            f"are worth more here than the sims count ({_names(helpers)})"
        )
    keep = _keep(helpers)
    if not short:
        return f"{some}, {_names(plain)} first{keep}"
    return f"{some}, the ones you like least ({_names(plain)}){keep}"


def add_words(add: AddKind, count: int, colors: str, have: set[str]) -> str:
    """Says what a plan adds, with example cards in the deck's colors.

    Args:
        add: The kind added (see questions/plan.py's moves).
        count: How many.
        colors: The deck's colors, such as "WUG".
        have: The deck's card names, lowercased, so examples are new.

    Returns:
        The words, such as "two draw engines (cards that draw every turn),
        like Phyrexian Arena or Guardian Project".
    """
    one, many = ADD_WORDS[add]
    words = one if count == 1 else f"{wording.count_word(count)} {many}"
    by_color = EXAMPLES.get(add, {})
    examples = [
        name
        for color in [*colors, ""]
        for name in by_color.get(color, [])
        if name.lower() not in have
    ][:3]
    if not examples:
        return words
    if len(examples) == 1:
        return f"{words}, like {examples[0]}"
    return f"{words}, like {', '.join(examples[:-1])} or {examples[-1]}"


def short_steps(steps: list[Step]) -> str:
    """Says a plan briefly: "two lands for 2-mana rocks, and one ..."."""
    return ", and ".join(_short_step(step) for step in steps)


def short_swaps(steps: list[Step]) -> str:
    """Says swaps for one kind of card briefly, naming that kind once.

    Args:
        steps: The swaps, which all add the same kind.

    Returns:
        Such as "one 7-mana spell and three 6-mana spells for 2-mana spells".
    """
    parts = [_short_step(step).split(" for ")[0] for step in steps]
    total = sum(step["count"] for step in steps)
    new = ADD_WORDS[steps[0]["add"]]
    return f"{wording.join_words(parts)} for {new[total > 1]}"


def _short_step(step: Step) -> str:
    """Says one step of a plan briefly: "two lands for 2-mana rocks"."""
    count, cut, add = step["count"], step["cut"], step["add"]
    # Whether there's one card or several picks the word for it.
    many = count > 1
    if cut["what"] == "tapped":
        gone, new = ("tapped land", "tapped lands"), ADD_WORDS["lands"]
    else:
        new = ADD_WORDS[add]
        gone = {
            "land": ("land", "lands"),
            "ramp": RAMP_NAMES.get(
                cut.get("kind", ""), ("ramp card", "ramp cards")
            ),
            "spell": spells_of(cut.get("cost", 0)),
        }[cut["what"]]
    return f"{wording.count_word(count)} {gone[many]} for {new[many]}"
