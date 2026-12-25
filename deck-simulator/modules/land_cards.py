"""Sorts lands: which ones the sims play, tapped or not, and their colors.

classify_card (cardsort) asks these rules first. A land the sims play taps
for mana or fetches a land (Evolving Wilds); its flags say whether it
enters tapped and whether it fetches. land_colors reads the colors a land
can make, for the sims with real colors. What depends on the rest of the deck
comes after: fetch_colors gives a fetch land the colors of the lands it can
find there, and limit_colors takes back the ones that can't pay for most of
the deck.

Typical use:

    land_cards.land_colors(card)              # "UG" for Breeding Pool
"""

import math
import re
from collections.abc import Iterable
from typing import NamedTuple

from modules import card_types, cardtext, scryfall

Card = scryfall.Card

# Why a card like Bala Ged Recovery (a spell, or a land that enters tapped) is
# sorted as a land; its entry's "why" starts with it.
SPELL_LAND = "spell // land, counted as a land"


def free_land_search(text: str) -> bool:
    """Tells whether a land finds another land for no mana.

    Evolving Wilds, Misty Rainforest and Brokers Hideout do. Urza's Cave or
    Myriad Landscape ({2} or {3} to search) are a later mana sink, not a fetch
    the turn you play it.
    """
    for line in text.split("\n"):
        search = cardtext.LAND_SEARCH.search(line)
        if not search:
            continue
        before = line[: search.start()]
        if ":" not in before:
            # A trigger as it enters ("When this land enters, ..."), not
            # when it's destroyed (Flagstones of Trokair: an untapped Plains).
            if "enters" in before:
                return True
            continue
        cost = before[: before.index(":")]
        # Free unless the cost has a mana symbol other than {T}.
        return not re.search(r"\{(?!t\})[^}]+\}", cost)
    return False


# How often a land's condition holds depends on the deck, so build decides (see
# tap_by_the_deck): "This land enters tapped unless you control two or more
# basic lands" (Prairie Stream, the Eclipsed lands).
NEEDS_BASICS = re.compile(
    r"enters (?:the battlefield )?tapped unless you control two or more "
    r"basic lands"
)
# The same for a type of card, in play or in your hand: "unless you control an
# Island or a Mountain" (Sulfur Falls), "you may reveal an Elemental card from
# your hand. If you don't, this land enters tapped" (Flamekin Village).
NEEDS_TYPE = re.compile(
    rf"\b(?:(may reveal)|enters tapped unless you control) "
    rf"(an? ({card_types.TYPES})(?: card(?= from your hand))?)(?= from|\.)"
)
# Turn 4, the middle of the turns 2 to 6 when a tapped land costs you most:
# you've seen 11 cards, and have about 7 in hand, since you play one a turn.
SEEN = {"in play": 11, "in hand": 7}


def land_flags(card: Card) -> tuple[bool, bool, str]:
    """Reads whether a land enters tapped and whether it fetches.

    Returns:
        (tapped, fetch, why): why is the rule that decided, in words.
    """
    text = cardtext.text_of(card)
    fetch = free_land_search(text)
    tapped = False
    why = "untapped land"
    for sentence in cardtext.sentences(text):
        if "onto the battlefield tapped" in sentence and not fetch:
            continue  # a land it finds later, for mana
        if (
            "enters tapped" in sentence
            or "enters the battlefield tapped" in sentence
            or "onto the battlefield tapped" in sentence
        ):
            # "If you control two or more other lands, this land enters
            # tapped" (Hall of Storm Giants) is a condition too.
            if (
                "unless" in sentence
                or "if you don't" in sentence
                or "if you do not" in sentence
                or sentence.startswith("if ")
            ):
                why = "enters tapped only if a condition fails "
                why += "(counted untapped)"
                continue
            if sentence.startswith(
                ("creatures", "permanents", "artifacts", "lands your opp")
            ):
                continue
            tapped = True
            why = (
                "enters tapped"
                if "onto the battlefield" not in sentence
                else "fetches a land tapped"
            )
    if fetch and not tapped:
        why = "fetchland"
    return tapped, fetch, why


def sort_land(
    card: Card, front_type: str, text: str, result: cardtext.Sorted
) -> cardtext.Sorted | None:
    """Sorts a land (or a spell // land); None for any other card.

    A land that makes no mana (Glacial Chasm) is sorted as a plain spell.
    """
    type_line = card["type_line"]
    is_land = "Land" in front_type
    two_sided = ""
    if (
        not is_land
        and card.get("layout") == "modal_dfc"
        and "Land" in type_line.split(" // ")[-1]
    ):
        is_land = True
        two_sided = SPELL_LAND
    if is_land and not (
        cardtext.MANA_ABILITY.search(text)
        or free_land_search(text)
        or cardtext.LAND_SEARCH.search(text)
        or re.search(
            r"\b(?:plains|island|swamp|mountain|forest)\b", type_line.lower()
        )
        or "add" in text
        or "as a copy of" in text  # Vesuva copies a land
        # Multiversal Passage becomes the basic land type you choose.
        or "choose a basic land type" in text
    ):
        # The Tabernacle at Pendrell Vale, Glacial Chasm: a land that makes no
        # mana doesn't do a land's job, so it isn't counted as one.
        return dict(
            result, why="land that makes no mana (not counted as a land)"
        )
    if is_land:
        tapped, fetch, why = land_flags(card)
        return dict(
            result,
            kind="land",
            tapped=tapped,
            fetch=fetch,
            why=two_sided or why,
        )
    return None


def spell_lands(entries: list[cardtext.Entry]) -> list[cardtext.Entry]:
    """Returns the lands that are a spell on their other side."""
    return [
        entry
        for entry in entries
        if entry.get("why", "").startswith(SPELL_LAND)
    ]


def tap_by_the_deck(
    entries: list[cardtext.Entry],
    cards: dict[str, Card],
    deck: cardtext.DeckCards,
    overridden: set[str],
) -> None:
    """Counts a land as tapped if your deck has few of the cards it needs.

    It's counted untapped only if it enters that way more often than not on
    turns 2 to 6. An override ("land" with --as) is left alone.

    Args:
        entries: The deck's entries, as build makes them; changed in place.
        cards: {name as listed: card}.
        deck: The whole deck.
        overridden: Names as listed that an override sorted.
    """
    lands = [entry for entry in entries if entry["kind"] == "land"]
    total = sum(entry["qty"] for entry in lands)
    basics = sum(
        entry["qty"]
        for entry in lands
        if "basic" in cards[entry["listed_as"]]["type_line"].lower()
    )
    for entry in lands:
        if entry["tapped"] or entry["listed_as"] in overridden:
            continue
        card = cards[entry["listed_as"]]
        # Two basics by then are likely only once more than half your lands
        # are: about one time in ten with 7 of 36, 45% with 18.
        if NEEDS_BASICS.search(cardtext.text_of(card)):
            few = (
                ""
                if basics * 2 > total
                else (
                    "you control two basic lands, and only "
                    f"{basics} of your {total} lands are basics"
                )
            )
        else:
            few = _few_of_type(card, deck)
        if few:
            entry["tapped"] = True
            entry["why"] = f"enters tapped unless {few} (counted tapped)"


def _few_of_type(card: Card, deck: cardtext.DeckCards) -> str:
    """Says what type of card a land needs, if the deck has too few, or "".

    Returns:
        Such as "you reveal an Elemental card, and your deck has only 2".
    """
    needs = NEEDS_TYPE.search(cardtext.front_face(card)["oracle_text"])
    if not needs:
        return ""
    has = sum(
        quantity
        for other, quantity in deck.cards
        if other is not card
        and card_types.is_type(
            needs[3],
            cardtext.front_face(other)["type_line"],
            other.get("colors") or [],
        )
    )
    seen = SEEN["in hand" if needs[1] else "in play"]
    without = math.comb(deck.size - has, seen)
    if has and without * 2 <= math.comb(deck.size, seen):
        return ""
    return (
        f"you {'reveal' if needs[1] else 'control'} {needs[2]}, and your deck "
        f"has {f'only {has}' if has else 'none'}"
    )


WUBRG = "WUBRG"


BASIC_TYPES = {
    "plains": "W",
    "island": "U",
    "swamp": "B",
    "mountain": "R",
    "forest": "G",
}


# Gemstone Caverns makes colors only with the counter it gets in your opening
# hand: "If Gemstone Caverns has a luck counter on it, instead add one mana of
# any color."
_WITH_COUNTER = re.compile(
    r"\bif [^.\n]* has an? [^.\n]*\bcounter on it, instead add [^.\n]*", re.I
)
# Up to ", put": Krosan Verge finds "a forest card and a plains card".
_SEARCH = re.compile(
    r"search your library for ([^.]*?)\bcards?\b(?:(?!, put)[^.])*"
)


def _in_order(colors: set[str]) -> str:
    """Writes some colors in WUBRG order."""
    return "".join(color for color in WUBRG if color in colors)


def _type_colors(text: str) -> set[str]:
    """Returns the colors of the basic land types some text names."""
    return {
        color
        for land_type, color in BASIC_TYPES.items()
        if land_type in text.lower()
    }


def _colors_added(text: str, colors: Iterable[str]) -> set[str]:
    """Returns which colors the mana abilities in some rules text add.

    Args:
        text: Rules text as printed.
        colors: The colors to look for; "one mana of any color" is them all.
    """
    adds = " ".join(re.findall(r"\badd ([^.\n]*)", text, re.I))
    return {
        color for color in colors if "color" in adds or f"{{{color}}}" in adds
    }


def _own_colors(card: Card) -> set[str]:
    """Returns the colors a land makes itself, without fetching another."""
    card = cardtext.playable_face(card)
    made = set(card.get("produced_mana") or []) & set(WUBRG)
    if _WITH_COUNTER.search(card["oracle_text"]):
        made = _colors_added(_WITH_COUNTER.sub("", card["oracle_text"]), made)
    if "choose a basic land type" in cardtext.text_of(card):
        made |= set(WUBRG)  # Thran Portal: the type you pick
    return made | _type_colors(card["type_line"])


def land_colors(card: Card, leaders: Iterable[Card] = ()) -> str:
    """Returns the colors a land can make, in WUBRG order.

    From Scryfall's produced_mana (Command Tower makes all five), its basic
    land types (a Breeding Pool is a Forest Island), or for a land that
    fetches, what it names (Evolving Wilds: any basic, so every color). In a
    deck, that's what it can find there (see fetch_colors). "" if only
    colorless.

    Args:
        card: The land.
        leaders: The deck's commanders: Command Tower makes only their colors,
            whatever else a rule of theirs lets into the deck.
    """
    made = _own_colors(card)
    identity = {color for one in leaders for color in one["color_identity"]}
    if identity and "commander's color identity" in card["oracle_text"]:
        made &= identity
    search = _SEARCH.search(cardtext.text_of(cardtext.playable_face(card)))
    if search:
        any_land = set(WUBRG) if "land" in search[1] else set()
        made |= _type_colors(search[0]) or any_land
    return _in_order(made)


def _can_find(search: re.Match[str], card: Card) -> bool:
    """Tells whether a search (_SEARCH's match) can find a card.

    It goes by the card's front: a spell with a land on its back isn't a land
    in your library.
    """
    type_line = cardtext.front_face(card)["type_line"].lower()
    if "land" not in type_line:
        return False
    if "basic" in search[1] and "basic" not in type_line:
        return False
    named = [name for name in BASIC_TYPES if name in search[0]]
    if named:
        return any(name in type_line for name in named)
    return "land" in search[1]


def fetch_colors(entries: list[cardtext.Entry], cards: dict[str, Card]) -> None:
    """Gives lands that fetch the colors of the lands they can find.

    Arid Mesa finds "a Mountain or Plains card": in a black and red deck with
    Badlands, a Swamp Mountain, that's black too. Evolving Wilds finds only
    the basics the deck has.

    Args:
        entries: The deck's entries, with the colors its lands make; changed
            in place.
        cards: {name as listed: card}.
    """
    lands = [entry for entry in entries if entry["kind"] == "land"]
    for entry in lands:
        card = cards[entry["listed_as"]]
        search = _SEARCH.search(cardtext.text_of(cardtext.playable_face(card)))
        if not search:
            continue
        made = _own_colors(card)
        for land in lands:
            if _can_find(search, cards[land["listed_as"]]):
                made |= _own_colors(cards[land["listed_as"]])
        entry["makes"] = _in_order(made)


# Mana that only some spells can use, as it's printed: "Add one mana of any
# color. Spend this mana only to cast a Pilot or Vehicle spell" (Mech Hangar).
_ONLY_TO_CAST = re.compile(
    r"\badd ([^.\n]*)\.[^\n]*?\bspend this mana only to cast ([^.\n]*)", re.I
)
_SPELLS = re.compile(rf"\b({card_types.TYPES}) spells?\b")
_CHOSEN = "chosen type"


class LimitedMana(NamedTuple):
    """A land's colors that can pay for only some spells.

    Attributes:
        casts: What they can cast, as printed: "a Pilot or Vehicle spell".
        otherwise: The colors it makes for any spell, often none.
    """

    casts: str
    otherwise: str


def limited_mana(card: Card) -> LimitedMana | None:
    """Reads whether some of a land's colors can pay for only some spells.

    Args:
        card: Scryfall's data for the land.

    Returns:
        The limit, or None if there is none, or if it isn't a type of card
        (Throne of Makindi's kicked spells).
    """
    text = card["oracle_text"]
    limit = _ONLY_TO_CAST.search(text)
    if not limit or not (_CHOSEN in limit[2] or _SPELLS.search(limit[2])):
        return None
    colors = land_colors(card)
    otherwise = _in_order(_colors_added(text.replace(limit[0], ""), colors))
    return LimitedMana(limit[2], otherwise) if otherwise != colors else None


def _castable(casts: str, spells: list[tuple[Card, int]]) -> int:
    """Counts the spells that limited mana can cast.

    Args:
        casts: What it's for: "a creature spell of the chosen type". You
            choose your most common creature type.
        spells: The deck's spells, and how many of each.

    Returns:
        How many it can cast.
    """

    def count(types: str) -> int:
        return sum(
            quantity
            for card, quantity in spells
            if card_types.is_type(
                types,
                cardtext.front_face(card)["type_line"],
                card.get("colors") or [],
            )
        )

    if _CHOSEN not in casts:
        return count(" or ".join(_SPELLS.findall(casts)))
    lines = [cardtext.front_face(card)["type_line"] for card, _ in spells]
    creature_types = {
        word
        for line in lines
        if "Creature" in line
        for word in line.partition("\u2014")[2].split()
    }
    return max(map(count, creature_types), default=0)


def limit_colors(
    entries: list[cardtext.Entry],
    cards: dict[str, Card],
    deck: cardtext.DeckCards,
    overridden: set[str],
) -> None:
    """Counts a land's colors only if they can pay for most of the deck.

    Mech Hangar makes any color, but only for Pilots and Vehicles. The sims'
    lands make their colors for every card, so it counts as making them if at
    least half of the deck's cards with a color can use them. If not, it
    counts as what's left: a land that makes colorless mana. An override
    ("land" with --as) is left alone.

    Args:
        entries: The deck's entries, with the colors its lands make; changed
            in place.
        cards: {name as listed: card}.
        deck: The whole deck.
        overridden: Names as listed that an override sorted.
    """
    spells = [(card, qty) for card, qty in deck.cards if cardtext.pips(card)]
    total = sum(quantity for _, quantity in spells)
    for entry in entries:
        if entry["kind"] != "land" or entry["listed_as"] in overridden:
            continue
        limit = limited_mana(cards[entry["listed_as"]])
        castable = _castable(limit.casts, spells) if limit else total
        if limit and castable * 2 < total:
            entry["makes"] = limit.otherwise
            entry["limited"] = f"{castable} of your {total} cards with a color"
            entry["why"] += (
                f"; its colored mana casts only {entry['limited']} (not "
                "counted)"
            )
