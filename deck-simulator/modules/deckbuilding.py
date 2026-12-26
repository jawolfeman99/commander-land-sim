"""Checks the deck-building rules: colors, copies and cards never legal.

deck_rules reads the Rulebreakers' rules ("X cards of any color identity",
"one color of your choice", "no maximum deck size"), and outside_colors
lists the cards outside your commander's colors, by those rules.
duplicates checks the one-copy rule; not_legal and unreleased flag cards
that can't be played (acorn, Alchemy and playtest cards, previews).

set_aside takes out what a list holds beside its deck: Attractions and other
cards that have a pile of their own.

Typical use:

    parsed, aside = deckbuilding.set_aside(parsed, cards)
    rules = deckbuilding.deck_rules(commander_cards)
"""

import datetime
import re
from collections.abc import Iterable, Mapping
from typing import Any

from modules import cardtext, deckfile, scryfall

Card = scryfall.Card


# The card types that are never shuffled into a deck. Attractions,
# Contraptions and stickers have a pile of their own, and so do the cards of
# Planechase, Archenemy and Vanguard. (A conspiracy is one too, and banned.)
OWN_PILE = frozenset(
    (
        "Attraction",
        "Contraption",
        "Stickers",
        "Plane",
        "Phenomenon",
        "Scheme",
        "Vanguard",
        "Dungeon",
    )
)


def set_aside(
    parsed: deckfile.ParsedList, cards: Mapping[str, Card]
) -> tuple[deckfile.ParsedList, list[str]]:
    """Takes the cards that have a pile of their own out of a list.

    Args:
        parsed: The list as deckfile read it.
        cards: {name as listed: card}.

    Returns:
        (the list without them, their names).
    """

    def has_own_pile(name: str) -> bool:
        types = cards[name]["type_line"].split() if name in cards else []
        return not OWN_PILE.isdisjoint(types)

    blocks = [
        [(count, name) for count, name in block if not has_own_pile(name)]
        for block in parsed["blocks"]
    ]
    kept = parsed.copy()
    kept["blocks"] = [block for block in blocks if block]
    aside = [
        name
        for block in parsed["blocks"]
        for _, name in block
        if has_own_pile(name)
    ]
    return kept, aside


# Commanders that change the deck-building rules (the Rulebreakers, so far).
# Each sentence that mentions "a deck with this commander", "is your
# commander" or "deck size" is read piece by piece; a piece no pattern
# explains makes the rule "unknown", and then the color check is skipped
# instead of guessing.
DECK_RULE_SENTENCE = re.compile(
    r"[^.]*\b(?:a deck with this commander|is your commander|deck size)\b"
    r"[^.]*"
)


ANY_COLOR_CARDS = re.compile(
    r"can have ((?:[\w-]+ )+?)cards"
    r"(?: with mana value (\d+) or (greater|less))? of any color identity"
)


# Clara Oswald, Faceless One, The Prismatic Piper: "If ~ is your commander,
# choose a color before the game begins": the chosen color joins the
# commander's color identity (Comprehensive Rules 903.4f), so every card may
# have one more color of your choice.
CHOSEN_COLOR = re.compile(r"choose a color before the game begins")


# A keyword or ability word before a dash: "Impossible Girl — If ..." The
# rule after it is read; "Companion — ..." is Yorion's or Lurrus's condition
# for being a companion, which says nothing about a commander's deck.
ABILITY_WORD = re.compile(r"^\s*((?:[\w']+ ){0,3}[\w']+) \u2014 ")


EXTRA_COLOR = re.compile(
    r"the color identity of ((?:[\w-]+ )+?)cards in your deck can include "
    rf"({cardtext.COUNT}) colors? of your choice not in your commander's "
    r"color identity"
)


FILLER = {
    "rulebreaker",
    "a",
    "deck",
    "with",
    "this",
    "commander",
    "can",
    "have",
    "and",
    "your",
    "if",
    "is",
    "the",
    "—",
    "-",
    "deck's",
    "also",
}


def card_kinds(words: str) -> list[list[str]]:
    """Splits a list of card types into groups.

    "artifact creature and equipment" becomes [["artifact", "creature"],
    ["equipment"]]: a card fits if every word of one group is in its type
    line (see fits).
    """
    return [
        group.split()
        for group in re.split(r"\s*(?:,|\band\b|\bor\b)\s*", words.strip())
        if group
    ]


def fits(card: Card, kinds: list[list[str]]) -> bool:
    """Tells whether a card's front type line matches one group of kinds."""
    type_line = card["type_line"].split(" // ")[0].lower()
    type_words = set(re.findall(r"[\w-]+", type_line))
    singular = {word[:-1] for word in type_words if word.endswith("s")}
    return any(
        all(
            word in type_words
            or word in singular
            or word.rstrip("s") in type_words
            for word in group
        )
        for group in kinds
    )


def deck_rules(commander_cards: Iterable[Card]) -> dict[str, Any]:
    """Reads what the commander(s) change about deck building.

    Args:
        commander_cards: The commander(s).

    Returns:
        A dict with these keys:
            any_lands: Lands of any color are legal.
            any_basics: Basic lands of any color are legal.
            any_color: [(kinds, mana value or None, at least)] for cards of
                any color identity.
            extra_color: [(kinds, how many)] extra colors of your choice.
            no_max_size: The deck has no maximum size.
            said: The rules read, in plain language.
            unknown: Sentences this code can't read.
    """
    rules: dict[str, Any] = {
        "any_lands": False,
        "any_basics": False,
        "any_color": [],
        "extra_color": [],
        "no_max_size": False,
        "said": [],
        "unknown": [],
    }
    for card in commander_cards:
        text = (
            card["oracle_text"]
            .lower()
            .replace(card["name"].lower(), "this commander")
        )
        for sentence in DECK_RULE_SENTENCE.findall(text):
            if "can be your commander" in sentence and "deck" not in sentence:
                continue
            ability_word = ABILITY_WORD.match(sentence)
            if ability_word and ability_word.group(1) == "companion":
                continue
            _read_rule(card, sentence, rules)
    return rules


def _read_rule(card: Card, sentence: str, rules: dict[str, Any]) -> None:
    """Adds what one deck-building sentence allows to rules (see deck_rules).

    Each part read is cut from the sentence; words left over that aren't
    FILLER make the sentence unknown.
    """
    name = card["name"]
    rest = ABILITY_WORD.sub(" ", sentence)
    rest = _read_land_rules(name, rest, rules)
    rest = _read_any_color(card, rest, rules)
    rest = _read_extra_color(card, rest, rules)
    if CHOSEN_COLOR.search(rest):
        # Every card fits the empty group of kinds (see fits).
        rules["extra_color"].append(([[]], 1))
        rules["said"].append(
            f"{name}: you choose a color before the game, and it joins your "
            f"commander's colors"
        )
        rest = CHOSEN_COLOR.sub(" ", rest)
    if "has no maximum deck size" in rest:
        rules["no_max_size"] = True
        rules["said"].append(f"{name}: no maximum deck size")
        rest = rest.replace("has no maximum deck size", " ")
    leftover = [
        word for word in re.findall(r"[\w'—-]+", rest) if word not in FILLER
    ]
    if leftover:
        rules["unknown"].append(f"{name}: {sentence.strip()}")


def _read_land_rules(name: str, rest: str, rules: dict[str, Any]) -> str:
    """Reads "any land cards" and "any basic land cards"; returns the rest."""
    if re.search(r"can have any land cards", rest):
        rules["any_lands"] = True
        rules["said"].append(f"{name}: lands of any color are legal")
        rest = re.sub(r"can have any land cards", " ", rest)
    if re.search(r"(?:can have )?any basic land cards", rest):
        rules["any_basics"] = True
        rules["said"].append(f"{name}: basic lands of any color are legal")
        rest = re.sub(r"(?:can have )?any basic land cards", " ", rest)
    return rest


def _printed_kinds(match: re.Match[str], card: Card) -> str:
    """Returns the card types a rule names, with the card's own capitals.

    Args:
        match: Where the rule was found. Its first group is the types.
        card: The commander, whose text the rule is in.
    """
    start = match.start(1) - match.start()
    printed = cardtext.as_printed(match[0], card)
    return printed[start : start + len(match[1])].strip()


def _read_any_color(card: Card, rest: str, rules: dict[str, Any]) -> str:
    """Reads cards of any color identity; returns the rest."""
    for match in ANY_COLOR_CARDS.finditer(rest):
        kinds = card_kinds(match.group(1))
        mana_value = int(match.group(2)) if match.group(2) else None
        at_least = match.group(3) != "less"
        rules["any_color"].append((kinds, mana_value, at_least))
        limit = (
            f" with mana value {mana_value} or {match.group(3)}"
            if mana_value is not None
            else ""
        )
        rules["said"].append(
            f"{card['name']}: {_printed_kinds(match, card)} cards{limit} "
            f"of any color are legal"
        )
    return ANY_COLOR_CARDS.sub(" ", rest)


def _read_extra_color(card: Card, rest: str, rules: dict[str, Any]) -> str:
    """Reads extra colors of your choice; returns the rest.

    A count this code can't read is left in, so the sentence is unknown.
    """
    for match in EXTRA_COLOR.finditer(rest):
        how_many = cardtext.number(match.group(2))
        if how_many is None:
            continue  # not a count: left for "unknown" below
        rules["extra_color"].append((card_kinds(match.group(1)), how_many))
        more = f"{match.group(2)} more color" + ("s" if how_many > 1 else "")
        rules["said"].append(
            f"{card['name']}: {_printed_kinds(match, card)} cards may have "
            f"{more} of your choice"
        )
    return EXTRA_COLOR.sub(
        lambda match: (
            " "
            if cardtext.number(match.group(2)) is not None
            else match.group(0)
        ),
        rest,
    )


# Cards exempt from the one-copy rule say so: "A deck can have any number of
# cards named Relentless Rats." / "...up to seven cards named Seven Dwarves."
COPIES_ALLOWED = re.compile(
    r"a deck can have (any number|up to ("
    + cardtext.COUNT
    + r")) (?:of )?cards named"
)


def copies_allowed(card: Card) -> int | None:
    """Returns how many copies of a card a deck may hold.

    1 for most cards, None for no limit (basic lands, Relentless Rats), or
    the card's own number (Seven Dwarves).
    """
    if "basic" in card.get("type_line", "").lower():
        return None
    found = COPIES_ALLOWED.search(card.get("oracle_text", "").lower())
    if not found:
        return 1
    if found.group(1) == "any number":
        return None
    return cardtext.number(found.group(2)) or 1


def unreleased(
    names: Iterable[str], cards: dict[str, Card], today: str | None = None
) -> list[list[str]]:
    """Finds previewed cards whose set isn't out yet.

    Such a card (The Darkhold before April 9, 2027) is not legal until its
    release day. A card that's legal already is never one, even when the
    printing Scryfall sends is a reprint from an unreleased set (Forest in
    a set coming out next year).

    Args:
        names: Card names as listed.
        cards: {name as listed: card}.
        today: The date as YYYY-MM-DD; today's date if not given.

    Returns:
        [[what to call it, release date]], sorted by name.
    """
    today = today or datetime.date.today().isoformat()
    found = {
        cardtext.shown_name(cards[name]["name"], name): cards[name][
            "released_at"
        ]
        for name in names
        if name in cards
        and cards[name].get("commander_legal") == "not_legal"
        and (cards[name].get("released_at") or "") > today
    }
    return [[name, found[name]] for name in sorted(found)]


def not_legal(
    names: Iterable[str], cards: dict[str, Card], today: str | None = None
) -> list[str]:
    """Finds cards that are never legal in Commander (not banned).

    Un-set acorn cards, Alchemy cards made for MTG Arena and playtest cards.
    Scryfall's per-card legality says so; unlike the banned list it doesn't
    change, so the cached card is good enough. Unreleased cards are left out
    (see unreleased).

    Returns:
        What to call them, sorted.
    """
    names = list(names)
    upcoming = {name for name, _ in unreleased(names, cards, today)}
    never = {
        cardtext.shown_name(cards[name]["name"], name)
        for name in names
        if name in cards and cards[name].get("commander_legal") == "not_legal"
    }
    return sorted(never - upcoming)


def commander_copies(name: str, parsed: deckfile.ParsedList | None) -> int:
    """Counts a commander's copies: itself, and any listed again in the 99.

    Under a Commander header the commander isn't in the blocks; found from a
    block of its own (or named with --commander), one listing is it.
    """
    if parsed is None:
        return 1
    listed = sum(
        quantity
        for block in parsed["blocks"]
        for quantity, listed_name in block
        if listed_name == name
    )
    if name in (parsed.get("commander") or []):
        return listed + 1
    return max(listed, 1)


def duplicates(
    entries: Iterable[cardtext.Entry],
    cards: dict[str, Card],
    commander: Iterable[str] = (),
    parsed: deckfile.ParsedList | None = None,
) -> list[tuple[str, int, int]]:
    """Finds cards listed more often than the one-copy rule allows.

    However they were spelled or split across lines. A commander listed again
    in the 99 counts as a second copy.

    Args:
        entries: The deck as build() sorted it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed.
        parsed: The list, to see the commander's own lines, which build()
            leaves out of entries.

    Returns:
        [(what to call it, copies, copies allowed)], sorted by name.
    """
    totals: dict[str, int] = {}
    card_of: dict[str, Card] = {}
    called: dict[str, str] = {}
    for entry in entries:
        real = entry["name"]
        totals[real] = totals.get(real, 0) + entry["qty"]
        card_of[real] = cards[entry["listed_as"]]
        # Listed under both its names, it's called by both.
        if called.get(real, real) == real:
            called[real] = cardtext.called(entry)
    for name in commander:
        if name not in cards:
            continue
        real = cards[name]["name"]
        totals[real] = totals.get(real, 0) + commander_copies(name, parsed)
        card_of[real] = cards[name]
    found = []
    for name, copies in sorted(totals.items()):
        allowed = copies_allowed(card_of[name])
        if allowed is not None and copies > allowed:
            found.append((called.get(name, name), copies, allowed))
    return sorted(found)


def outside_colors(
    entries: list[cardtext.Entry],
    cards: dict[str, Card],
    commander: Iterable[str],
    rules: dict[str, Any] | None = None,
) -> list[str]:
    """Finds cards whose color identity isn't the commander's.

    After any rule the commander adds (see deck_rules). A rule that can't be
    read gives no warnings at all: better none than a wrong one.

    Args:
        entries: The deck as build() sorted it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed.
        rules: The commander's deck rules, if already read.

    Returns:
        What to call the cards outside the colors.
    """
    if any(name not in cards for name in commander):
        return []
    rules = rules or deck_rules([cards[name] for name in commander])
    if rules["unknown"]:
        return []
    return [
        cardtext.called(entry)
        for entry in _outside(entries, cards, commander, rules)
    ]


def colors_let_in(
    entries: list[cardtext.Entry],
    cards: dict[str, Card],
    commander: Iterable[str],
) -> set[str]:
    """Returns the colors of a deck's cards that only a commander's rule allows.

    Maular, the Next Evolution is green, but its deck can have creatures of
    any color that cost 7 or more, and needs the mana to cast them.

    Args:
        entries: The deck as build() sorted it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed.
    """
    leaders = [cards[name] for name in commander if name in cards]
    rules = deck_rules(leaders)
    if not (rules["any_color"] or rules["extra_color"]):
        return set()
    outside = _outside(entries, cards, commander, rules)
    return {
        color
        for entry in entries
        if entry["kind"] != "land" and entry not in outside
        for color in entry["card_colors"]
    }


def _outside(
    entries: list[cardtext.Entry],
    cards: dict[str, Card],
    commander: Iterable[str],
    rules: dict[str, Any],
) -> list[cardtext.Entry]:
    """Finds the cards outside_colors names, by rules that could be read."""
    allowed = {
        color
        for name in commander
        if name in cards
        for color in cards[name].get("color_identity", [])
    }

    def exempt(entry: cardtext.Entry) -> bool:
        card = cards[entry["listed_as"]]
        front = card["type_line"].split(" // ")[0]
        if rules["any_lands"] and "Land" in front:
            return True
        if rules["any_basics"] and front.startswith("Basic Land"):
            return True
        for kinds, mana_value, at_least in rules["any_color"]:
            if fits(card, kinds) and (
                mana_value is None
                or (
                    cardtext.full_value(card) >= mana_value
                    if at_least
                    else cardtext.full_value(card) <= mana_value
                )
            ):
                return True
        return False

    outside = [
        entry
        for entry in entries
        if not set(entry["card_colors"]) <= allowed and not exempt(entry)
    ]
    # "One color of your choice" for some kinds of cards (Tolabow): choose
    # the extra color(s) most of those cards need, as the deck's builder
    # would have.
    for kinds, how_many in rules["extra_color"]:
        candidates = [
            entry for entry in outside if fits(cards[entry["listed_as"]], kinds)
        ]
        need: dict[str, int] = {}
        for entry in candidates:
            for color in set(entry["card_colors"]) - allowed:
                need[color] = need.get(color, 0) + entry["qty"]
        chosen = set(
            sorted(need, key=lambda color: (-need[color], color))[:how_many]
        )
        outside = [
            entry
            for entry in outside
            if not (
                entry in candidates
                and set(entry["card_colors"]) <= allowed | chosen
            )
        ]
    return outside
