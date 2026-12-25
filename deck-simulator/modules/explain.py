"""Explains how the sorter reads one card, to find why it's sorted wrong.

The sorter reads a card's text with rules (classify.SORTER). When a deck
shows a card in the wrong place, this prints everything that went into it:
the text as the rules see it, the kind and the rule that decided, what the
sims can't play, a land's colors, what a commander does, and the sorter's
patterns that match the text. analyze.py --explain prints it:

    python analyze.py --explain "Thrill of Possibility"

Typical use:

    for line in explain.card_lines(card):
        print(line)
"""

import re

from modules import (
    abilities,
    cardsort,
    cardtext,
    classify,
    commanders,
    deckbuilding,
    draw_needs,
    land_cards,
    notes,
    scryfall,
    stages,
)

# Words that look like what the sims count. A plain spell whose text has one
# of them is where misreads hide, so the explanation points it out.
LOOKS_LIKE = {
    "card draw": r"\bdraws?\b",
    # Not from your graveyard: a card you'd had already.
    "a card put into your hand": r"\bputs? (?![^.\n]*\bgraveyard to\b)"
    r"[^.\n]*\binto your hand\b",
    "mana": r"\badds? (?:\{|(?:\w+ )?mana\b)",
    "a land search": r"\bsearch your library for [^.]*\bland",
    "exiling cards you may play": r"\bexile the top\b",
    "Treasure": r"\btreasure\b",
    "an extra land each turn": r"\badditional land\b",
    "a land put into play": r"\blands?\b[^.]*\bonto the battlefield\b",
    "free or cheaper spells": r"\bwithout paying\b|\bless to cast\b"
    r"|\brather than pay\b",
    # Not "you may cast this card", nor "as though they had flash".
    "playing cards from elsewhere": r"\byou may (?:play|cast) (?!this\b)"
    r"(?![^.]*\bas though (?:it|they) had\b)",
}


def looks_counted(kind: str, text: str) -> list[str]:
    """Names what a plain spell's text mentions that the sims count.

    Args:
        kind: The card's kind.
        text: Its text as cardtext.text_of gives it.

    Returns:
        The labels in LOOKS_LIKE; none for a card that isn't a plain spell.
    """
    if kind != "spell":
        return []
    return [
        label
        for label, pattern in LOOKS_LIKE.items()
        if re.search(pattern, text)
    ]


def patterns_matching(text: str) -> list[str]:
    """Names the sorter's named patterns that match a card's text.

    A pattern can match without deciding (a later rule can overrule it), so
    this is a trail to follow in the sorter's modules, not the verdict.

    Args:
        text: The card's text as cardtext.text_of gives it.

    Returns:
        The patterns' names (IMPULSE, MANA_ABILITY, ...), sorted.
    """
    return sorted(
        name
        for module in classify.SORTER
        for name, value in vars(module).items()
        if isinstance(value, re.Pattern) and value.search(text)
    )


def sorted_as(result: classify.Sorted) -> str:
    """Says a card's kind, with a land's flags: "land tapped fetch"."""
    flags = [flag for flag in ("tapped", "fetch") if result.get(flag)]
    return " ".join([result["kind"], *flags])


def card_lines(card: scryfall.Card) -> list[str]:
    """Explains how the sorter reads one card.

    Args:
        card: The card as scryfall.lookup gives it.

    Returns:
        Lines for people, the first naming the card.
    """
    result = cardsort.classify_card(card)
    kind = result["kind"]
    text = cardtext.text_of(card)
    lines = [
        f"{card['name']}: {card['type_line']}, costs "
        f"{cardtext.card_mana_value(card)} mana",
        "  Its text as the sorter reads it (lowercase, its own name as "
        '"this", reminder text dropped, keyword actions spelled out):',
        *(
            [f"    {line}" for line in text.split("\n") if line.strip()]
            or ["    (no rules text)"]
        ),
        *(
            f"  Left out, as it comes only {stage.when}: "
            + stage.text.replace("\n", " / ")
            for stage in stages.split(card["oracle_text"])[1]
        ),
        f"  Sorted as: {sorted_as(result)} ({result['why']})",
    ]
    if kind == "engine":
        lines += _draw_need_lines(card)
    if unsure := draw_needs.depends_on(card, kind):
        lines.append(f"  What it draws depends on {unsure}: a guess")
    note = notes.not_modeled(card, kind).text
    lines.append(f"  What the sims don't play: {note or 'nothing'}")
    if kind == "land":
        colors = land_cards.land_colors(card)
        finds = ", or what it finds in your deck"
        lines.append(
            f"  Colors it makes: {colors or 'colorless only'}"
            + (finds if land_cards.land_flags(card)[1] else "")
        )
        if limit := land_cards.limited_mana(card):
            lines.append(
                f"  Only to cast {limit.casts}: if that's fewer than half of "
                "a deck's cards with a color, it counts as "
                f"{limit.otherwise or 'colorless only'}"
            )
    lines += _hints(kind, text)
    lines += _commander_lines(card)
    lines += _legality_lines(card)
    matching = patterns_matching(text)
    lines.append(
        "  Sorter patterns its text matches: "
        + (", ".join(matching) if matching else "none")
    )
    lines.append(
        "  If this is wrong, sort it yourself when you check your deck: "
        f'--as "{card["name"]}=KIND" (kinds: {", ".join(cardsort.KINDS)})'
    )
    return lines


def _draw_need_lines(card: scryfall.Card) -> list[str]:
    """Says what a draw engine waits for."""
    needs, unfed = draw_needs.needs(card)
    return [
        f"  It draws when {need.words}: "
        + (
            "a guess, since your opponents can do that too,"
            if need.anyone
            else sorted_as(unfed)
        )
        + " in a deck where "
        f"fewer than 1 card in {draw_needs.CARDS_PER_FEEDER} does that (one "
        f"that keeps doing it counts as {draw_needs.REPEATS}). As your "
        "commander it draws each turn if 1 card in "
        f"{draw_needs.CARDS_PER_COMMANDER_FEEDER} does"
        for need in needs
    ]


def _hints(kind: str, text: str) -> list[str]:
    """Points out a plain spell whose text looks like something counted."""
    return [
        f"  Its text mentions {label}, but no rule counted it: a misread, or "
        "on purpose (once, only in combat, or at a cost)"
        for label in looks_counted(kind, text)
    ]


def _commander_lines(card: scryfall.Card) -> list[str]:
    """Says what a card does as a commander, if it can be one."""
    if not commanders.can_command(card):
        return []
    lines = ["  As a commander:"]
    problem = commanders.commander_problem([card])
    lines.append(
        f"    command zone: {problem.text if problem else 'fine on its own'}"
    )
    pairs = [
        " ".join(part for part in ability if part)
        for ability in commanders.pairings(card)
    ]
    if pairs:
        lines.append(f"    pairs with: {'; '.join(pairs)}")
    ability, found = abilities.commander_ability([card])
    lines.append(f"    ability the sims play: {ability or 'none'}")
    lines += [f"    {note.text}" for note in found]
    rules = deckbuilding.deck_rules([card])
    lines += [f"    deck-building rule: {said}" for said in rules["said"]]
    lines += [f"    rule it can't read: {line}" for line in rules["unknown"]]
    return lines


def _legality_lines(card: scryfall.Card) -> list[str]:
    """Says if a card is never legal or not out yet (bans aren't checked)."""
    name = card["name"]
    upcoming = deckbuilding.unreleased([name], {name: card})
    if upcoming:
        return [f"  Not out yet: legal from {upcoming[0][1]}"]
    if deckbuilding.not_legal([name], {name: card}):
        return ["  Never legal in Commander (Un-set, Alchemy or playtest)"]
    return []
