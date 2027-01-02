"""The types a card's text names: is this card "an Aura or Vehicle"?

Cards say what they work with in types: "Whenever a Vehicle you control
enters", "Spend this mana only to cast an instant or sorcery spell". TYPES
finds those words as they're printed, and fits tells whether a card is one of
them.

Typical use:

    card_types.fits("Aura, Equipment, or Vehicle", card, card)
    card_types.is_type("Aura, Equipment, or Vehicle", "Artifact Creature", [])
"""

import re
from collections.abc import Iterable

from modules import cardtext, scryfall

# The keyword of a card that is every creature type. Its type line doesn't say.
CHANGELING = "changeling"
COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
# A type as a card prints it: card types in lowercase, the rest capitalized,
# and what else a card can be ("historic", or the "prepared" of Codie, Ravenous
# Codex, which its type line doesn't say: see fits).
_TYPE = (
    r"(?:(?:non)?(?:artifact|battle|creature|enchantment|instant|land"
    r"|legendary|planeswalker|sorcery|token)s?|(?:non-)?[A-Z][\w'-]+"
    rf"|{'|'.join(COLORS)}|colorless|historic|multicolored|permanent"
    r"|prepared)"
)
# "And" too: "instant and sorcery spells you cast" are each one or the other.
_BETWEEN = r"(?:,? (?:or|and|and/or) |, )(?:an? )?"
# "Vehicle", "artifact creature", "Aura, Equipment, or Vehicle".
TYPES = rf"{_TYPE}(?: {_TYPE})*(?:{_BETWEEN}{_TYPE}(?: {_TYPE})*)*"

# What the rules of the game (205.3) call an artifact, enchantment, land, spell
# or battle type, not a creature type: a changeling is an Elf, but no Vehicle.
# The unfed check fails if a tested card has another.
NOT_CREATURE_TYPES = {
    # Artifacts, and tokens that are.
    "attraction", "blood", "bobblehead", "book", "clue", "communicator",
    "contraption", "equipment", "food", "fortification", "gold", "incubator",
    "infinity", "junk", "lander", "map", "mutagen", "powerstone", "spacecraft",
    "stone", "treasure", "vehicle",
    # Enchantments.
    "aura", "background", "cartouche", "case", "class", "curse", "plan",
    "role", "room", "rune", "saga", "shrine",
    # Lands.
    "cave", "desert", "forest", "gate", "island", "lair", "locus", "mine",
    "mountain", "plains", "planet", "power-plant", "sphere", "swamp", "tower",
    "town", "urza's",
    # Instants, sorceries and battles.
    "adventure", "arcane", "lesson", "omen", "siege", "trap",
}  # fmt: skip


def each_of(types: str) -> list[str]:
    """Splits types into the ones it lists: "Aura", "Equipment", "Vehicle"."""
    return re.split(_BETWEEN, types)


def _is_kind(word: str, kinds: Iterable[str]) -> bool:
    """Tells whether a word is one of some types, or several of it: "Elves"."""
    return any(
        word
        in (
            kind,
            f"{kind}s",
            f"{kind}es",
            f"{kind[:-1]}ies",
            f"{kind[:-1]}ves",
        )
        for kind in kinds
    )


def _is_word(printed: str, type_line: str, colors: list[str]) -> bool:
    """Tells whether a card is one word of a type: "Elves", "nonland"."""
    word = printed.lower()
    if word.startswith("non"):
        return not _is_word(printed[3:].lstrip("-"), type_line, colors)
    if word in COLORS:
        return COLORS[word] in colors
    if word in ("colorless", "multicolored"):
        return len(colors) > 1 if word == "multicolored" else not colors
    types = type_line.lower().split()
    if word == "permanent":
        return not cardtext.is_instant_or_sorcery(type_line)
    if word == "historic":
        return bool({"legendary", "artifact", "saga"} & set(types))
    if _is_kind(word, types):
        return True
    # A changeling is every creature type. Those have a capital.
    return (
        CHANGELING in types
        and printed != word
        and not _is_kind(word, NOT_CREATURE_TYPES)
    )


def is_type(types: str, type_line: str, colors: list[str]) -> bool:
    """Tells whether a card is one of the types: "Elf or artifact creature"."""
    return not types or any(
        all(_is_word(word, type_line, colors) for word in each.split())
        for each in each_of(types)
    )


def fits(types: str, card: scryfall.Card, face: scryfall.Card) -> bool:
    """Tells whether a face of a card is one of the types.

    Args:
        types: The types, as printed: "an Elf or artifact creature".
        card: The card.
        face: One of its faces, or the card itself for all of it.
    """
    type_line = face["type_line"]
    # A card with a prepared spell on it, as an Adventure's type line says.
    if card.get("layout") == "prepare":
        type_line += " prepared"
    if CHANGELING.capitalize() in (card.get("keywords") or []):
        type_line += f" {CHANGELING}"
    return is_type(types, type_line, card.get("colors") or [])
