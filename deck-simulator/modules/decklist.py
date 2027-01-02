"""Groups a deck by card type, the way deck sites show it.

Commander first, then planeswalkers, creatures, sorceries, instants,
artifacts, enchantments, battles and lands, each from cheap to expensive.
The same groups make decklist.txt, which reads back in as the same deck, and
the decklist page (result_pages.decklist_page).

Typical use:

    deck = decklist.build(parsed, cards, commander, companion, entries)
    text = decklist.as_text(deck)
"""

import dataclasses

from modules import cardtext, classify, deckfile, scryfall

# Card types and their headings, in the order they're listed.
TYPE_ORDER = (
    ("Planeswalker", "Planeswalkers"),
    ("Creature", "Creatures"),
    ("Sorcery", "Sorceries"),
    ("Instant", "Instants"),
    ("Artifact", "Artifacts"),
    ("Enchantment", "Enchantments"),
    ("Battle", "Battles"),
    ("Land", "Lands"),
)
# A card with more than one type goes under the first of these it has: an
# artifact land is a land, an artifact creature a creature.
TYPE_FIRST = (
    "Land",
    "Planeswalker",
    "Creature",
    "Battle",
    "Sorcery",
    "Instant",
    "Artifact",
    "Enchantment",
)
COMMANDER, COMMANDERS, COMPANION = "Commander", "Commanders", "Companion"
OTHER, NOT_FOUND = "Other cards", "Not found"


@dataclasses.dataclass(frozen=True)
class Line:
    """One card of the deck.

    Attributes:
        count: How many copies.
        listed_as: Its name as the list has it.
        name: Its full name.
        mana_value: Its mana value.
        entry: How the sims count it (classify.build), or None for a
            commander, a companion or a card that wasn't found.
        found: Whether Scryfall knows the card.
    """

    count: int
    listed_as: str
    name: str
    mana_value: int = 0
    entry: classify.Entry | None = None
    found: bool = True

    @property
    def called(self) -> str:
        """Returns what to call the card in the report."""
        return cardtext.shown_name(self.name, self.listed_as)


@dataclasses.dataclass(frozen=True)
class Group:
    """The cards under one heading."""

    title: str
    lines: list[Line]

    @property
    def count(self) -> int:
        """Returns how many cards it holds, copies included."""
        return sum(line.count for line in self.lines)


@dataclasses.dataclass(frozen=True)
class Decklist:
    """A deck in groups.

    Attributes:
        groups: The groups that hold a card, in order.
        name: The deck's own name, or "".
        url: Its page on a deck site, or "".
    """

    groups: list[Group]
    name: str = ""
    url: str = ""

    @property
    def count(self) -> int:
        """Returns how many cards the deck has, commander included."""
        return sum(
            group.count for group in self.groups if group.title != COMPANION
        )


def heading(card: scryfall.Card) -> str:
    """Returns the heading a card goes under, by its front face's type."""
    front = cardtext.front_face(card)["type_line"]
    types = front.split("\u2014")[0].split()
    headings = dict(TYPE_ORDER)
    return next((headings[kind] for kind in TYPE_FIRST if kind in types), OTHER)


def build(
    parsed: deckfile.ParsedList,
    cards: dict[str, scryfall.Card],
    commander: list[str],
    companion: list[str],
    entries: list[classify.Entry],
) -> Decklist:
    """Groups a deck's cards.

    Args:
        parsed: The list as deckfile read it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed.
        companion: The companion(s) as listed.
        entries: Every card's sorting (classify.build).
    """
    sorting = {entry["listed_as"]: entry for entry in entries}

    def line(count: int, name: str) -> Line:
        """Looks a card up."""
        card = cards.get(name)
        if card is None:
            return Line(count, name, name, found=False)
        return Line(
            count,
            name,
            card["name"],
            int(cardtext.card_mana_value(card)),
            sorting.get(name),
        )

    leads = COMMANDERS if len(commander) > 1 else COMMANDER
    held: dict[str, list[Line]] = {
        leads: [line(1, name) for name in commander],
        COMPANION: [line(1, name) for name in dict.fromkeys(companion)],
    }
    for block in parsed["blocks"]:
        for count, name in block:
            if name in commander or name in companion:
                continue
            title = heading(cards[name]) if name in cards else NOT_FOUND
            held.setdefault(title, []).append(line(count, name))
    order = [leads, COMPANION, *dict(TYPE_ORDER).values(), OTHER, NOT_FOUND]
    groups = [Group(title, held[title]) for title in order if held.get(title)]
    for group in groups[bool(commander) :]:
        group.lines.sort(
            key=lambda card: (card.mana_value, card.called.lower())
        )
    return Decklist(groups, parsed.get("name", ""), parsed.get("url", ""))


def as_text(deck: Decklist) -> str:
    """Writes the deck as a plain list that deck readers take.

    The headings are comments ("// Creatures (28)"), which this tool's reader
    skips, but for the commander's and companion's, which it needs.
    """
    top = [f"//NAME: {deck.name}"] if deck.name else []
    top += [f"// {deck.url}"] if deck.url else []
    top.append(f"// {deck.count} cards, by card type")
    parts = ["\n".join(top)]
    for group in deck.groups:
        marked = group.title in (COMMANDER, COMMANDERS, COMPANION)
        title = group.title if marked else f"// {group.title} ({group.count})"
        parts.append(
            "\n".join(
                [title]
                + [f"{line.count} {line.listed_as}" for line in group.lines]
            )
        )
    return "\n\n".join(parts) + "\n"
