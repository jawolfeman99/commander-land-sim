"""Finds the pairs of "Partner with" cards in a deck, for the sims to play.

"Partner with Frodo, Adventurous Hobbit (When this creature enters, target
player may put Frodo into their hand from their library, then shuffle.)" is a
card in your hand, if Frodo is still in your library. The engine plays just
that (partners= in curve.py): cast either one and the other leaves your
library for your hand.

The engine finds a pair by its plain spells, so a ramp or card draw half (a
draw engine, say) can be found but doesn't look for the other, and a pair with
no plain spell isn't played. Nor is a card whose partner isn't in the deck.

Typical use:

    partners.mark(entries, cards)                # sets entry["partner"]
    partners.pairs(entries)                      # [(entry, entry), ...]
    partners.brought_by(commander, deck)         # "Frodo, ..." or ""
    partners.words(len(profile["partners"]))     # for the report
"""

from collections.abc import Mapping

from modules import cardtext, commanders, scryfall, wording


def _partner_of(card: scryfall.Card) -> str:
    """Returns the name after a card's "Partner with", or ""."""
    names = [
        pairing[1]
        for pairing in commanders.pairings(card)
        if pairing[0] == "partner with"
    ]
    return names[0] if names else ""


def _first_name(name: str) -> str:
    """Returns the name of a card's first face, the one a partner names."""
    return name.split(" // ", maxsplit=1)[0]


def mark(
    entries: list[cardtext.Entry], cards: Mapping[str, scryfall.Card]
) -> None:
    """Marks the cards whose partner is in the deck too.

    Args:
        entries: The deck's cards. A marked one gets "partner", the other's
            name, and says so in "why".
        cards: {name as listed: card}.
    """
    in_deck = {_first_name(entry["name"]) for entry in entries}
    for entry in entries:
        partner = _partner_of(cards[entry["listed_as"]])
        if partner in in_deck:
            entry["partner"] = partner
            entry["why"] += f"; partner of {partner}"


def pairs(
    entries: list[cardtext.Entry],
) -> list[tuple[cardtext.Entry, cardtext.Entry]]:
    """Returns the deck's pairs of partners that the engine can play."""
    marked = {
        _first_name(entry["name"]): entry
        for entry in entries
        if entry.get("partner")
    }
    return [
        (entry, marked[entry["partner"]])
        for name, entry in marked.items()
        # Each pair once, by the first name of the two.
        if name < entry["partner"]
        and "spell" in (entry["kind"], marked[entry["partner"]]["kind"])
    ]


def brought_by(
    commander: scryfall.Card, deck: cardtext.DeckCards | None
) -> str:
    """Returns the partner a commander brings from your library, or "".

    Not one that's in the command zone with it.
    """
    partner = _partner_of(commander)
    if not partner or not deck:
        return ""
    leaders = {_first_name(card["name"]) for card in deck.commanders}
    library = {_first_name(card["name"]) for card, _ in deck.cards} - leaders
    return partner if partner in library else ""


def words(count: int) -> str:
    """Says how the sims play this many pairs, or "" for none."""
    if not count:
        return ""
    return (
        f"Your deck has {wording.plural(count, 'pair')} of partners "
        '("Partner with"). The sims play them: cast one, and the other comes '
        "to your hand from your library."
    )
