"""Sorts lands: which ones the sims play, tapped or not, and their colors.

classify_card (cardsort) asks these rules first. A land the sims play taps
for mana or fetches a land (Evolving Wilds); its flags say whether it
enters tapped and whether it fetches. land_colors reads the colors a land
can make, for the sims with real colors, and limit_colors takes back the ones
that can't pay for most of the deck.

Typical use:

    land_cards.land_colors(card)              # "UG" for Breeding Pool
"""

import re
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


# "This land enters tapped unless you control two or more basic lands"
# (Prairie Stream, the Eclipsed lands): how often that holds depends on the
# deck, so build decides (see tap_for_few_basics).
NEEDS_BASICS = re.compile(
    r"enters (?:the battlefield )?tapped unless you control two or more "
    r"basic lands"
)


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


def tap_for_few_basics(
    entries: list[cardtext.Entry], cards: dict[str, Card], overridden: set[str]
) -> None:
    """Counts the lands that need two basic lands as tapped, if basics are few.

    A land that "enters tapped unless you control two or more basic lands"
    enters untapped more often than not on turns 2 to 6 only once more than
    half a deck's lands are basics: about one time in ten with 7 basics in
    36 lands, 45% with 18. So below that it's counted tapped, like a land
    that always enters tapped. An override ("land" with --as) is left alone.

    Args:
        entries: The deck's entries, as build makes them; changed in place.
        cards: {name as listed: card}.
        overridden: Names as listed that an override sorted.
    """
    lands = [entry for entry in entries if entry["kind"] == "land"]
    total = sum(entry["qty"] for entry in lands)
    basics = sum(
        entry["qty"]
        for entry in lands
        if "basic" in cards[entry["listed_as"]]["type_line"].lower()
    )
    if basics * 2 > total:
        return
    for entry in lands:
        card = cards[entry["listed_as"]]
        if (
            entry["listed_as"] not in overridden
            and not entry["tapped"]
            and NEEDS_BASICS.search(cardtext.text_of(card))
        ):
            entry["tapped"] = True
            entry["why"] = (
                "enters tapped unless you control two basic lands, and "
                f"only {basics} of your {total} lands are basics "
                "(counted tapped)"
            )


WUBRG = "WUBRG"


BASIC_TYPES = {
    "plains": "W",
    "island": "U",
    "swamp": "B",
    "mountain": "R",
    "forest": "G",
}


def land_colors(card: Card) -> str:
    """Returns the colors a land can make, in WUBRG order.

    From Scryfall's produced_mana (Command Tower makes all five), its basic
    land types (a Breeding Pool is a Forest Island), or for a land that
    fetches, what it can find (Evolving Wilds: any basic, so every color).
    "" if only colorless.
    """
    card = cardtext.playable_face(card)
    made = set(card.get("produced_mana") or []) & set(WUBRG)
    type_line = card["type_line"].lower()
    made |= {
        color
        for land_type, color in BASIC_TYPES.items()
        if land_type in type_line
    }
    if "choose a basic land type" in cardtext.text_of(card):
        made |= set(WUBRG)  # Thran Portal: the type you pick
    # Up to ", put": Krosan Verge finds "a forest card and a plains card".
    search = re.search(
        r"search your library for ([^.]*?)\bcards?\b(?:(?!, put)[^.])*",
        cardtext.text_of(card),
    )
    if search:
        found = search.group(0)
        named = {
            color
            for land_type, color in BASIC_TYPES.items()
            if land_type in found
        }
        made |= named or (set(WUBRG) if "land" in search.group(1) else set())
    return "".join(color for color in WUBRG if color in made)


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
    others = " ".join(
        re.findall(r"\badd ([^.\n]*)", text.replace(limit[0], ""), re.I)
    )
    colors = land_colors(card)
    otherwise = "".join(
        color
        for color in colors
        if "color" in others or f"{{{color}}}" in others
    )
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
            entry["limited"] = (
                f"its colored mana casts only {castable} of your {total} "
                "cards with a color"
            )
            entry["why"] += f"; {entry['limited']} (not counted)"
