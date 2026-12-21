"""The deck's vital signs, and the plan that improves them most.

A goldfish game can't say whether a deck wins, but it can say whether it
sets up smoothly. Five vital signs measure that, each one a thing that goes
wrong in real games: nothing to cast early, too few lands, a late
commander, an empty hand, and mana with nothing to spend it on. Each is
judged against the benchmark deck (the videos' typical deck: 36 lands, 8
ramp, 10 card draw) with your commander, played on the same shuffles, since
what's normal depends on the commander: one that draws a card each turn
keeps any deck's hand fuller.

A vital sign is healthy when it's no worse than the benchmark deck's by
more than its HEALTHY margin, needs a look up to its WATCH margin, and
needs work past that. run_sims's plan sim tries changes to the deck and
keeps the one that closes the most of its shortfall (shortfall()); this
module also names the real cards a plan cuts and gives examples of what to
add.

Typical use:

    status = health.status(sign, yours[sign.key], benchmark[sign.key])
    words = health.cut_words(cut, 2, entries)
"""

import dataclasses
from typing import Any

# A vital sign's status, each shown with its icon and word.
HEALTHY, WATCH, WORK = "healthy", "watch", "work"
STATUS_LABELS = {
    HEALTHY: ("\u2713", "Healthy"),
    WATCH: ("!", "Worth a look"),
    WORK: ("\u2715", "Needs work"),
}


@dataclasses.dataclass(frozen=True)
class Sign:
    """One vital sign: a number from curve.deck_test where lower is better.

    Attributes:
        key: Its key in deck_test's results (run_sims adds idle_t2_t4).
        name: What it's called on the page.
        question: What it measures, as a question a new player would ask.
        healthy: How much worse than the benchmark deck is still healthy.
        watch: How much worse needs a look; past this, it needs work.
        percent: Whether it's a share of games (shown as a percentage).
        unit: What it counts, when it isn't a share of games.
        fix: What usually helps when it's off.
    """

    key: str
    name: str
    question: str
    healthy: float
    watch: float
    percent: bool
    unit: str
    fix: str


# The margins come from what the sims show moves them: going from 6 to 14
# card draw cuts the empty-hand chance by about 7 points, 32 to 40 lands
# moves stuck-on-2 by about 2 points, and turns with nothing cast move a few
# points between a cheap curve and a pricey one.
SIGNS = [
    Sign(
        "idle_t2_t4",
        "Fast start",
        "In how many of your turns 2, 3 and 4 do you cast nothing at all "
        "(no spell, ramp, card draw or commander)?",
        0.02,
        0.05,
        True,
        "",
        "more cheap spells (1-2 mana), or fewer lands that enter tapped",
    ),
    Sign(
        "stuck_t4",
        "Enough lands",
        "How often are you stuck on 2 lands on turn 4?",
        0.02,
        0.05,
        True,
        "",
        "a land or two more, or cheap ramp",
    ),
    Sign(
        "cmdr_turn",
        "Commander on time",
        "On what turn does your commander come down, on average?",
        0.2,
        0.5,
        False,
        "turn",
        "more cheap ramp (Sol Ring, 2-mana rocks, Llanowar Elves)",
    ),
    Sign(
        "empty_t8",
        "Cards to play",
        "How often is your hand empty by turn 8?",
        0.05,
        0.15,
        True,
        "",
        "more card draw, or spells in place of a little ramp",
    ),
    Sign(
        "wasted_t1_t8",
        "Mana put to use",
        "How much mana goes unused in your first 8 turns, with nothing to "
        "spend it on?",
        1.0,
        2.5,
        False,
        "mana",
        "more card draw, or fewer lands or ramp",
    ),
]
SIGN_KEYS = [sign.key for sign in SIGNS]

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
# common ones that aren't Game Changers. Cards already in the deck are
# left out.
EXAMPLES = {
    "draw2": {
        "B": ["Night's Whisper", "Sign in Blood"],
        "U": ["Divination", "Think Twice"],
        "R": ["Big Score", "Unexpected Windfall"],
        "G": ["Harmonize", "Return of the Wildspeaker"],
        "W": ["Secret Rendezvous", "Generous Gift"],
        "": ["Mind Stone"],
    },
    "engine": {
        "B": ["Phyrexian Arena", "Dark Prophecy"],
        "U": ["Bident of Thassa", "Kindred Discovery"],
        "R": ["Valakut Exploration", "Outpost Siege"],
        "G": ["Guardian Project", "Beast Whisperer"],
        "W": ["Welcoming Vampire", "Mangara, the Diplomat"],
        "": ["Mind's Eye", "Skullclamp"],
    },
    "rock": {"": ["Arcane Signet", "Fellwar Stone", "Mind Stone"]},
    "dork": {"G": ["Llanowar Elves", "Elvish Mystic", "Birds of Paradise"]},
    "growth": {"G": ["Rampant Growth", "Nature's Lore", "Three Visits"]},
}
# What each kind added is, in words, for one card and for several.
ADD_WORDS = {
    "lands": ("an untapped land", "untapped lands"),
    "rock": ("a 2-mana rock", "2-mana rocks"),
    "dork": ("a 1-mana mana creature", "1-mana mana creatures"),
    "growth": (
        "a 2-mana land ramp spell",
        "2-mana land ramp spells",
    ),
    "draw2": ("a card that draws 2", "cards that draw 2"),
    "engine": (
        "a draw engine (a card that draws every turn)",
        "draw engines (cards that draw every turn)",
    ),
    "spell": ("a 2-mana spell", "2-mana spells"),
}
# Each ramp kind a plan may cut, for one card and for several.
RAMP_NAMES = {
    "rock": ("mana rock", "mana rocks"),
    "dork": ("mana creature", "mana creatures"),
    "growth": ("land ramp spell", "land ramp spells"),
    "cultivate": ("Cultivate-style spell", "Cultivate-style spells"),
}
# The most card names listed for a cut.
SHOWN_NAMES = 6


def status(sign: Sign, yours: float, benchmark: float) -> str:
    """Says whether a vital sign is healthy, worth a look or needs work."""
    worse = yours - benchmark
    if worse <= sign.healthy:
        return HEALTHY
    return WATCH if worse <= sign.watch else WORK


def shortfall(result: dict[str, Any], benchmark: dict[str, Any]) -> float:
    """Returns how far a deck falls short of healthy, over every sign.

    Each sign counts how far it is past its healthy margin, in units of its
    watch margin's width, so a sign that just needs work counts about 1.
    A healthy deck's shortfall is 0.
    """
    total = 0.0
    for sign in SIGNS:
        worse = result[sign.key] - benchmark[sign.key] - sign.healthy
        if worse > 0:
            total += worse / (sign.watch - sign.healthy)
    return total


def show(sign: Sign, value: float) -> str:
    """Formats a vital sign's value: "71%", "turn 3.5" or "10.8 mana"."""
    if sign.percent:
        return f"{value:.0%}"
    if sign.unit == "turn":
        return f"turn {value:.1f}"
    return f"{value:.1f} {sign.unit}"


def _names(entries: list[dict[str, Any]], count: int) -> str:
    """Joins card names: "A, B and C", with "and N more" past SHOWN_NAMES."""
    names: list[str] = sorted({str(entry["name"]) for entry in entries})
    if not names:
        return ""
    shown, rest = names[:SHOWN_NAMES], len(names) - SHOWN_NAMES
    if rest > 0:
        return ", ".join(shown) + f" and {rest} more"
    if len(shown) == 1:
        return shown[0]
    return ", ".join(shown[:-1]) + " and " + shown[-1]


def _choose(count: int, of: list[dict[str, Any]]) -> str:
    """Words for cutting count cards from a list: all named when it's exact."""
    if len(of) == count:
        return _names(of, count)
    return f"{count} of {_names(of, count)}"


def cut_words(cut: dict[str, Any], count: int, entries: list[Any]) -> str:
    """Says which of the deck's cards a plan cuts.

    Args:
        cut: The plan's cut (run_sims._plan_moves): its "what" ("land",
            "tapped", "spell" or "ramp") and "cost" or "kind".
        count: How many cards are cut.
        entries: Every card's sorting (classify.build), for the names.

    Returns:
        The words, such as "2 of Chromatic Lantern, Fellwar Stone ..." or
        "a basic land (Forest)".
    """
    what = cut["what"]
    lands = [entry for entry in entries if entry.get("kind") == "land"]
    if what == "land":
        basics = [e for e in lands if e["name"].lower() in BASICS]
        if basics:
            kinds = _names(basics, len(basics))
            return (
                f"{'a basic land' if count == 1 else f'{count} basic lands'}"
                f" ({kinds})"
            )
        untapped = [
            e for e in lands if not e.get("tapped") and not e.get("fetch")
        ] or [e for e in lands if not e.get("tapped")]
        return f"{count} of your untapped lands ({_names(untapped, count)})"
    if what == "tapped":
        tapped = [e for e in lands if e.get("tapped")]
        # Fetches help colors; cut the plain tapped lands first.
        plain = [e for e in tapped if not e.get("fetch")] or tapped
        return f"{_choose(count, plain)} (lands that enter tapped)"
    if what == "ramp":
        ramp = [e for e in entries if e.get("kind") == cut["kind"]]
        kind = RAMP_NAMES.get(cut["kind"], ("ramp card", "ramp cards"))
        if len(ramp) <= count:
            return f"{_names(ramp, count)} (all your {kind[1]})"
        top = max(int(e.get("mv") or 0) for e in ramp)
        priciest = [e for e in ramp if int(e.get("mv") or 0) == top]
        if len(priciest) == count:
            return f"{_names(priciest, count)} (your priciest {kind[0]})"
        if all(int(e.get("mv") or 0) == top for e in ramp):
            return (
                f"{count} of your {len(ramp)} {kind[1]}, the ones you like "
                f"least ({_names(ramp, count)})"
            )
        by_cost = sorted(
            ramp, key=lambda e: (-int(e.get("mv") or 0), e["name"])
        )
        return (
            f"{count} of your {kind[1]}, the priciest first: "
            + ", ".join(str(e["name"]) for e in by_cost[:SHOWN_NAMES])
            + (" and more" if len(by_cost) > SHOWN_NAMES else "")
        )
    spells = [
        entry
        for entry in entries
        if entry.get("kind") == "spell"
        and int(entry.get("mv") or 0) == cut["cost"]
    ]
    label = f"{cut['cost']}-mana spell{'s' if count > 1 else ''}"
    if len(spells) <= count:
        return f"{_names(spells, count)} (your {label})"
    return (
        f"{'one' if count == 1 else count} of your {len(spells)} "
        f"{cut['cost']}-mana spells, the ones you like least "
        f"({_names(spells, count)})"
    )


def add_words(add: str, count: int, colors: str, have: set[str]) -> str:
    """Says what a plan adds, with example cards in the deck's colors.

    Args:
        add: The kind added (run_sims._plan_moves).
        count: How many.
        colors: The deck's colors, such as "WUG".
        have: The deck's card names, lowercased, so examples are new.

    Returns:
        The words, such as "2 draw engines (cards that draw every turn),
        like Phyrexian Arena or Guardian Project".
    """
    one, many = ADD_WORDS[add]
    words = one if count == 1 else f"{count} {many}"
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
