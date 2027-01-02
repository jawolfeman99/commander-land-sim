"""The types of card your commander's text works with, and which cards fit.

Captain Benjamin Sisko casts spells for free up to "the number of Officers you
control", so his Officers are worth more in his deck than the sims can tell:
to them, each is a plain spell of its cost. A plan that cuts spells of that
cost says to keep them.

A card fits if it's one of the type or makes a token that is
(draw_needs.feeds). Only a type narrower than "creature" or "permanent" counts:
nearly every deck is full of those.

Typical use:

    commander_wants.needs(card)[0].types             # "Officers"
    commander_wants.mark(entries, cards, leaders)    # entry["wanted"]
"""

import re
from collections.abc import Iterable, Mapping

from modules import card_types, cardtext, draw_needs, scryfall

# Where a card names a type it works with: "Officers you control", "Dragon
# spells you cast", "put an Angel, Demon, or Dragon creature card from your
# hand", "if another Elf entered the battlefield under your control this turn"
# (Galadriel, Elven-Queen). Not "target Wizard" alone, which may be an
# opponent's.
_CONTROLS = re.compile(
    rf"\b({card_types.TYPES}) (?:you control\b"
    r"|(?:entered|died)(?: the battlefield)? under your control\b)"
)
_PLAYS = re.compile(
    rf"\b({card_types.TYPES})(?: permanent)? (?:spell|card)s?\b"
)
# What makes those spells and cards yours.
_YOURS = re.compile(
    # "If you've cast a noncreature spell this turn" (Invisible Woman).
    r"\b(?:[Yy]ou(?:'ve)? (?:may )?|to )cast\b|\bfrom among\b"
    r"|\byour (?:hand|library|graveyard)\b"
)
# What makes them someone else's: "whenever an opponent casts a creature spell".
_THEIRS = re.compile(
    r"\b(?:opponents?|players?) (?:can't )?casts?\b|\bopponents?'"
    r"|\btheir (?:hand|library|graveyard)\b"
)
# A word that starts a sentence has a capital, as an Elf does, and so has one
# after an ability's name or cost: "Animal May-Ham \u2014 Other Spiders, Boars,
# ... you control" (Spider-Ham, Peter Porker), "{T}: Target instant or sorcery
# card in your graveyard" (Dralnu, Lich Lord).
_STARTS = re.compile(
    r"(?:^\W*|\u2014 |: )(?:All|Another|Each|Other|Target|This|You)\b"
)
# Types that say little about a card: most of a deck's spells are one.
_BROAD = {
    "creature", "land", "nonland", "nonlegendary", "nontoken", "permanent",
}  # fmt: skip


def needs(card: scryfall.Card) -> list[draw_needs.Need]:
    """Returns the types a commander's text works with.

    Args:
        card: The commander.

    Returns:
        Each as a need: "enters" for one you control, which a token can be,
        and "cast" for a spell or a card, which has to be the card itself.
        Its words are the type as the text first names it, so "planeswalker"
        and "planeswalkers" are one thing to say.
    """
    text = cardtext.without_reminders(
        cardtext.playable_face(card)["oracle_text"]
    )
    found: list[draw_needs.Need] = []
    for sentence in cardtext.sentences(text):
        said = _STARTS.sub(lambda word: word[0].lower(), sentence)
        named = [("enters", types) for types in _CONTROLS.findall(said)]
        if _YOURS.search(said) and not _THEIRS.search(said):
            named += [("cast", types) for types in _PLAYS.findall(said)]
        for how, listed in named:
            for types in _narrow(listed):
                small = _uncapped(types)
                alike = [
                    need.words
                    for need in found
                    if _same_type(need.words, small)
                ]
                found.append(draw_needs.Need([*alike, small][0], how, small))
    return [*dict.fromkeys(found)]


def _same_type(one: str, other: str) -> bool:
    """Says whether two types differ only as "Elf" and "Elves" do."""
    return len(one.split()) == len(other.split()) and (
        card_types.is_type(one, other, []) or card_types.is_type(other, one, [])
    )


def _uncapped(words: str) -> str:
    """Undoes a sentence's capital: "White", but not "Elf", a type's own."""
    small = words[0].lower() + words[1:]
    first = small.split()[0]
    return small if re.fullmatch(card_types.TYPES, first) else words


def _narrow(words: str) -> list[str]:
    """Returns the types that leave out most cards: "Elf", not "creature".

    A list of them stays whole, to be quoted. "Creatures and enchantments you
    control" (Callaphe, Beloved of the Sea) counts for the enchantments, and
    "artifact or creature" for neither, as any creature will do.
    """
    each = card_types.each_of(words)
    narrow = [
        types
        for types in each
        # "Non-Borg creatures" are nearly all of them.
        if not {
            word.removesuffix("s")
            for word in types.lower().split()
            if not word.startswith("non-")
        }
        <= _BROAD
    ]
    if narrow == each:
        return [words]
    return narrow if " and " in words else []


def mark(
    entries: Iterable[cardtext.Entry],
    cards: Mapping[str, scryfall.Card],
    leaders: Iterable[scryfall.Card],
) -> None:
    """Notes on each card that fits what a commander works with, and why.

    Args:
        entries: The deck as classify.build sorted it. One that fits gets
            "wanted": 'Captain Benjamin Sisko, whose text names "Officers"'.
        cards: {name as listed: card}.
        leaders: The commanders.
    """
    wants = [
        (need, leader["name"]) for leader in leaders for need in needs(leader)
    ]
    for entry in entries:
        card = cards[entry["listed_as"]]
        for need, name in wants:
            if draw_needs.feeds(card, need):
                entry["wanted"] = (
                    f"{name}, whose text names \u201c{need.words}\u201d"
                )
                break
