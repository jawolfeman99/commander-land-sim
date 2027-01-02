"""Reads the command zone: who can be your commander, and with whom.

can_command follows Scryfall's is:commander (legendary creatures, cards
that say they can be your commander, legendary Vehicles and Spacecraft).
pairings reads how a card pairs (Partner, Partner with, Friends forever,
Choose a Background, Doctor's companion, or a new pairing read from its
reminder text), and commander_problem says why cards can't share the
command zone. find_commander and find_companion pick them out of a list.

Typical use:

    commanders.commander_problem([first, second])  # None if they can
"""

import itertools
import re
from collections.abc import Iterable, Sequence
from typing import NamedTuple

from modules import cardtext, deckfile, scryfall

Card = scryfall.Card


# One commander, or a pair (partners, a Background, Doctor's companion).
MAX_COMMANDERS = 2


def is_meld_result(card: Card) -> bool:
    """Tells whether a card is what two others meld into (Brisela).

    It only exists on the battlefield: no mana cost, never in the command
    zone.
    """
    return (
        card.get("layout") == "meld"
        and not card.get("mana_cost")
        and "Creature" in card["type_line"]
    )


def can_command(card: Card) -> bool:
    """Tells whether a card can be a commander.

    A legendary creature, a legendary Vehicle or Spacecraft with power and
    toughness, or a card that says it can be your commander. Only the front
    face counts: Westvale Abbey becomes a legendary creature, but it starts
    the game as a land, so it can't be a commander.
    """
    front = cardtext.front_face(card)
    type_line, text = front["type_line"], front["oracle_text"]
    # Grist, the Hunger Tide: "As long as Grist isn't on the battlefield, it's
    # a 1/1 Insect creature in addition to its other types": a legendary
    # creature in the command zone.
    off_battlefield_creature = bool(
        re.search(r"isn't on the battlefield, it's an? [^.]*\bcreature\b", text)
    )
    # Since Edge of Eternities (2025): a legendary Vehicle or Spacecraft with
    # a printed power and toughness (Esika's Chariot, Starship Enterprise).
    power = front.get("power") or card.get("power")
    vehicle = (
        bool(re.search(r"\b(?:Vehicle|Spacecraft)\b", type_line))
        and power is not None
    )
    if is_meld_result(card):
        return False
    return (
        "Legendary" in type_line
        and ("Creature" in type_line or off_battlefield_creature or vehicle)
    ) or "can be your commander" in text


# Pairing abilities whose partner the card's text doesn't name (Comprehensive
# Rules 702.124): the other commander must be a legendary card of this card
# type with these subtypes ("exact": and no others). The other card's role
# name marks it in pairings. A new "Choose a ..." ability needs no entry: its
# reminder text names the subtype ("You can have a Background as a second
# commander").
TYPE_PAIRINGS: dict[str, tuple[str, tuple[str, ...], bool, str]] = {
    "chooses background": ("Enchantment", ("Background",), False, "background"),
    # "if the other is the Doctor": a Time Lord Doctor creature with no other
    # creature types (not Star Trek's doctors).
    "doctor's companion": (
        "Creature",
        ("Time", "Lord", "Doctor"),
        True,
        "doctor",
    ),
}


# A pairing whose reminder text this code can't read.
UNKNOWN_PAIRING = "unknown pairing"


def fits_type(
    card: Card, card_type: str, subtypes: Sequence[str], exact: bool
) -> bool:
    """Tells whether a card is a legendary card of a type with subtypes.

    Args:
        card: The card.
        card_type: A card type it must have ("Creature"), or "" for any.
        subtypes: Subtypes it must have, one word each.
        exact: It may have no other subtypes.
    """
    types, _, subs = cardtext.front_face(card)["type_line"].partition("\u2014")
    words, sub_words = types.split(), subs.split()
    if "Legendary" not in words or (card_type and card_type not in words):
        return False
    if exact:
        return sorted(sub_words) == sorted(subtypes)
    return all(word in sub_words for word in subtypes)


def read_pairing(line: str, reminder: str) -> tuple[str, ...] | None:
    """Reads one line of a card's text as a pairing ability, or None.

    Args:
        line: The line without its reminder text ("Choose a Background").
        reminder: Its reminder text, without parentheses.
    """
    lower = line.lower().rstrip(".")
    partner_with = re.match(r"partner with (.+?)\.?$", line, re.IGNORECASE)
    group = re.match(r"partner\s*[\u2014-]\s*(.+?)\.?$", line, re.IGNORECASE)
    if partner_with:
        return ("partner with", partner_with.group(1))
    if group:
        return ("partner group", group.group(1).lower())
    if lower in ("partner", "friends forever", "doctor's companion"):
        return (lower,)
    # Volo, Itinerant Scholar prints "Choose a Background" with no reminder
    # text: a known ability is read without one.
    chooses = re.match(r"choose an? (.+)$", lower)
    if chooses and (
        f"chooses {chooses.group(1)}" in TYPE_PAIRINGS
        or re.search(r"as a second commander", reminder, re.IGNORECASE)
    ):
        return (f"chooses {chooses.group(1)}",)
    if re.search(
        r"two commanders if both have this ability", reminder, re.IGNORECASE
    ):
        return (lower,)
    if re.search(r"\b(?:two|second) commanders?\b", reminder, re.IGNORECASE):
        return (UNKNOWN_PAIRING, line)
    return None


def pairings(card: Card) -> list[tuple[str, ...]]:
    """Returns every way a card may share the command zone.

    Amy Pond is a Doctor's companion and has Partner with Rory Williams;
    Faceless One chooses a Background and is one. A new "Choose a ..." or
    "if both have this ability" pairing is read from its reminder text; one
    whose reminder text can't be read is ("unknown pairing", its line).

    Returns:
        Tuples: ("partner",), ("partner with", name), ("partner group",
        group), ("friends forever",), ("chooses background",), ("doctor's
        companion",), a new ability's name, ("unknown pairing", line), then
        the roles of TYPE_PAIRINGS the card fits: ("background",) or
        ("doctor",).
    """
    found: list[tuple[str, ...]] = []
    for raw_line in cardtext.front_face(card)["oracle_text"].split("\n"):
        reminder = " ".join(re.findall(r"\(([^)]*)\)", raw_line))
        line = re.sub(r"\s*\([^)]*\)", "", raw_line).strip()
        ability = read_pairing(line, reminder)
        if ability:
            found.append(ability)
    for card_type, subtypes, exact, role in TYPE_PAIRINGS.values():
        if fits_type(card, card_type, subtypes, exact):
            found.append((role,))
    return found


def lets_join(card: Card, ability: tuple[str, ...], other: Card) -> bool:
    """Tells whether one of a card's pairing abilities lets another join it.

    Args:
        card: The card with the ability.
        ability: One of pairings(card).
        other: The other commander.
    """
    name = ability[0]
    # Secret Lair's reversible printings are named "Okaun, Eye of Chaos //
    # Okaun, Eye of Chaos"; Partner with names one face.
    if name == "partner with":
        return ability[1] == other["name"].split(" // ")[0] and (
            "partner with",
            card["name"].split(" // ")[0],
        ) in pairings(other)
    if name in TYPE_PAIRINGS:
        card_type, subtypes, exact, _ = TYPE_PAIRINGS[name]
        return fits_type(other, card_type, subtypes, exact)
    if name.startswith("chooses "):
        subtype = name.removeprefix("chooses ")
        return fits_type(other, "", subtype.title().split(), False)
    # A role ("background") is what another card chooses, not an ability:
    # two Backgrounds can't lead together.
    roles = {role for *_, role in TYPE_PAIRINGS.values()}
    if name == UNKNOWN_PAIRING or name in roles:
        return False
    # Partner, Friends forever, Partner-group (the same group) and any "if
    # both have this ability": the other has the same one.
    return ability in pairings(other)


def chosen_by_other(card: Card, commander_cards: Sequence[Card]) -> bool:
    """Tells whether another commander chooses this card ("Choose a ...").

    Such a card may lead without being a creature, as a Background does.
    """
    return any(
        lets_join(other, ability, card)
        for other in commander_cards
        if other is not card
        for ability in pairings(other)
        if ability[0] in TYPE_PAIRINGS or ability[0].startswith("chooses ")
    )


class Problem(NamedTuple):
    """Why cards can't be your commander(s).

    Attributes:
        text: The reason, without a capital or a full stop.
        sure: False if this code can't tell, so they may be fine.
    """

    text: str
    sure: bool = True


def commander_problem(commander_cards: Sequence[Card]) -> Problem | None:
    """Says why these can't be the commander(s) as listed; None if they can.

    Checks each card can lead (front face only) and that two commanders have
    a pairing ability that matches.
    """
    for card in commander_cards:
        if is_meld_result(card):
            return Problem(
                f"{card['name']} can't be a commander: it's a meld result, "
                f"which only exists on the battlefield once two cards meld"
            )
        if (
            not can_command(card)
            and not is_background(card)
            and not chosen_by_other(card, commander_cards)
        ):
            front_type = cardtext.front_face(card)["type_line"]
            front = front_type.split(" \u2014")[0].lower()
            return Problem(
                f"{card['name']} can't be a commander: its front face is a "
                f"{front}, not a legendary creature (or a legendary Vehicle or "
                f"Spacecraft with power and toughness)"
            )
    if len(commander_cards) > MAX_COMMANDERS:
        return Problem("a deck has at most two commanders")
    if len(commander_cards) < MAX_COMMANDERS:
        if commander_cards and is_background(commander_cards[0]):
            return Problem(
                f"{commander_cards[0]['name']} is a Background: it needs a "
                f'commander that says "Choose a Background"'
            )
        return None
    first, second = commander_cards
    for card, other in ((first, second), (second, first)):
        if any(lets_join(card, ability, other) for ability in pairings(card)):
            return None
    for card in commander_cards:
        for ability in pairings(card):
            if ability[0] == UNKNOWN_PAIRING:
                return Problem(
                    f"can't check that {first['name']} and {second['name']} "
                    f"can be commanders together: {card['name']}'s "
                    f'"{ability[1]}" pairs commanders in a way this code '
                    f"can't read",
                    sure=False,
                )
    return Problem(
        f"{first['name']} and {second['name']} can't be commanders together: "
        f"two commanders need Partner, Partner with each other, Friends "
        f"forever, the same Partner\u2014group, a creature that chooses a "
        f"Background with a Background, or a Doctor with a Doctor's companion"
    )


def is_background(card: Card) -> bool:
    """Tells whether a card is a Background (it joins a commander)."""
    return "Background" in card["type_line"]


def is_companion(card: Card) -> bool:
    """Tells whether a card is a companion ("Companion — ...").

    A companion starts the game outside the deck.
    """
    return bool(
        re.search(
            r"^companion\b",
            card["oracle_text"],
            re.IGNORECASE | re.MULTILINE,
        )
    )


def can_lead(block_cards: Sequence[Card]) -> bool:
    """Tells whether these one or two cards can be the commander(s).

    A Background is only a commander next to a creature that says "choose a
    background".
    """
    if not block_cards or len(block_cards) > MAX_COMMANDERS:
        return False
    for card in block_cards:
        partner = [other for other in block_cards if other is not card]
        if can_command(card):
            continue
        if (
            is_background(card)
            and partner
            and "choose a background" in partner[0]["oracle_text"].lower()
        ):
            continue
        return False
    return True


def find_commander(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    named: list[str] | None = None,
) -> list[str]:
    """Finds the commander(s) of a list.

    In order: named (--commander), a Commander header, a block of one or two
    legendary cards set apart by blank lines (the last such block, since
    Moxfield puts the commander at the end), or see listed_first_or_last.

    Returns:
        The commander name(s) as listed, or [] if none was found.
    """
    if named:
        return named
    if parsed["commander"]:
        return parsed["commander"]
    blocks = parsed["blocks"]
    if len(blocks) < 2:
        return listed_first_or_last(parsed, cards)
    candidates = [
        [name for _, name in block]
        for block in reversed(blocks)
        if sum(quantity for quantity, _ in block) <= MAX_COMMANDERS
        and all(name in cards for _, name in block)
        and can_lead([cards[name] for _, name in block])
    ]
    # A companion in a block of its own after the commander's (Lurrus after
    # Teysa) is the companion; it's the commander only if it's the sole
    # choice.
    if (
        len(candidates) > 1
        and len(candidates[0]) == 1
        and is_companion(cards[candidates[0][0]])
    ):
        return candidates[1]
    return candidates[0] if candidates else listed_first_or_last(parsed, cards)


def listed_first_or_last(
    parsed: deckfile.ParsedList, cards: dict[str, Card]
) -> list[str]:
    """Finds a commander on a list's first or last line, not set apart.

    Moxfield's export with set codes puts the commander on the first line
    ("1 Ms. Bumbleflower (BLC) 3", then the 99 in A-Z order). It's taken as
    the commander only if the list is exactly 100 cards, the rest are in
    alphabetical order and it isn't, it can be a commander, and every other
    card fits its colors. The same for the last line. Sets
    parsed["commander_from"] so the report can say it was a guess.

    Returns:
        [the commander's name], or [] if neither line qualifies.
    """
    entries = [
        (quantity, name)
        for block in parsed["blocks"]
        for quantity, name in block
    ]
    total = sum(quantity for quantity, _ in entries)
    if total != deckfile.STANDARD_DECK_SIZE or len(entries) < 3:
        return []

    def in_order(names: list[str]) -> bool:
        keys = [name.lower() for name in names]
        return sum(a > b for a, b in itertools.pairwise(keys)) <= 1

    names = [name for _, name in entries]
    for position, name, rest in (
        ("first", names[0], names[1:]),
        ("last", names[-1], names[:-1]),
    ):
        out_of_place = (
            name.lower() > rest[0].lower()
            if position == "first"
            else name.lower() < rest[-1].lower()
        )
        if not (
            out_of_place
            and in_order(rest)
            and name in cards
            and can_command(cards[name])
        ):
            continue
        identity = set(cards[name]["color_identity"])
        if all(
            set(cards[other]["color_identity"]) <= identity
            for other in rest
            if other in cards
        ):
            parsed["commander_from"] = position
            return [name]
    return []


def library(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    commander: Iterable[str],
) -> list[tuple[int, str]]:
    """Returns the lines of a list that you shuffle up: how many, and a name.

    Not the commanders or the companion, which wait outside.
    """
    outside = {*commander, *find_companion(parsed, cards, commander)}
    return [
        (quantity, name)
        for block in parsed["blocks"]
        for quantity, name in block
        if name not in outside
    ]


def find_companion(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    commander: Iterable[str],
) -> list[str]:
    """Finds the companion(s), which sit outside the deck.

    From a Companion header, or a block of one companion card set apart that
    isn't the commander.
    """
    commander = list(commander)
    named = list(parsed.get("companion") or [])
    if len(parsed["blocks"]) > 1:
        for block in parsed["blocks"]:
            if len(block) == 1 and block[0][0] == 1:
                name = block[0][1]
                if (
                    name not in commander
                    and name in cards
                    and is_companion(cards[name])
                ):
                    named.append(name)
    return named
