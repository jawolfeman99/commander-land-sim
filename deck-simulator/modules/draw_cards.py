"""Sorts card draw: cantrips, draw spells, draw engines and value creatures.

classify_card (cardsort) asks these rules after the ramp rules. draw_text
first rewrites the text so only real card draw is left (looting, drawing as
a trigger's condition, put-backs and "sacrifice this: draw" are netted out);
then sort_draw counts what's left: a spell that draws two or three, a
permanent that keeps drawing (an engine), a creature that draws when it
enters (value).

Typical use:

    draw_cards.cards_drawn("draw two cards.")  # 2
"""

import re

from modules import cardtext

# The top card of your library put into your hand: a draw in all but name
# (Necropotence, Ad Nauseam, Dark Confidant).
TOP_TO_HAND = re.compile(
    r"top card of your library[^.]*\.?[^.]*\binto your hand"
    # Teferi, Temporal Archmage: "Look at the top two cards of your
    # library. Put one of them into your hand and the other on the bottom"
    r"|top \w+ cards of your library\. "
    r"put (?:one|a card) of them into your hand"
    # Coiling Oracle: "Reveal the top card of your library. If it's a land
    # card, put it onto the battlefield. Otherwise, put that card into your
    # hand." Either way you get a card.
    r"|top card of your library\. if it's a land card,[^.]*\. [^.]*"
    r"\binto your hand"
)


# An ability you can use again and again: "cost: effect", where the cost is
# mana, tapping, life or the like (Griselbrand's "Pay 7 life: Draw seven
# cards"), tapping your creatures (Kumena's "Tap three untapped Merfolk you
# control:") or a planeswalker's plus or zero ability (Ob Nixilis
# Reignited's "+1: You draw a card", Vraska, Betrayal's Sting's "0: You draw
# a card").
ACTIVATED = re.compile(
    r"^[^:\n\"]*(?:\{[^}]+\}|\bpay\b|\bremove\b|\bexile\b|\bdiscard\b"
    r"|\bsacrifice\b|\btap [^:\n\"]*\buntapped\b|^\+\d+|^0)[^:\n\"]*:"
)


def cards_drawn(text: str) -> int:
    """The most cards one "draw N cards" in text draws (0 if none)."""
    return max(
        cardtext.counts(
            rf"\bdraws? (?:up to )?({cardtext.COUNT}) (?:additional )?cards?\b",
            text,
            yours=True,
        ),
        default=0,
    )


# Cards a split into piles keeps: Fact or Fiction's five cards in two piles
# give you about two.
PILE_KEPT = 2


def cards_kept(text: str) -> int:
    """The most cards one "put N of them into your hand" keeps (0 if none).

    A pile put into your hand (Fact or Fiction) keeps PILE_KEPT.
    """
    piles = [PILE_KEPT] if "put one pile into your hand" in text else []
    return max(
        cardtext.counts(
            rf"\bput ({cardtext.COUNT}) of them into your hand", text
        )
        + piles,
        default=0,
    )


YOU_DRAW_WORDS = r"(?:\b(?:you|target player|each player) draws|\bdraw) "


YOU_DRAW_FIXED = re.compile(
    YOU_DRAW_WORDS + r"(?:a card|cards|that many|an additional)"
)


def net_draw(words: str, drawn: int | None, discarded: int | None) -> str:
    """Rewrites drawing more than you discard as the cards you're ahead.

    "Draw three cards, then discard a card" becomes "draw 2 cards". Looting,
    which discards as many as it draws or more, is returned as written.

    Args:
        words: The matched text.
        drawn: Cards it draws.
        discarded: Cards it discards.

    Returns:
        The text the draw rules read.
    """
    if drawn is None or discarded is None or drawn <= discarded:
        return words
    ahead = drawn - discarded
    return "draw a card" if ahead == 1 else f"draw {ahead} cards"


def paid_draw(words: str, drawn: int | None, discarded: int | None) -> str:
    """Rewrites a discard you may make for more cards as the cards it draws.

    "Discard a card. If you do, draw two cards" (Bitter Reunion) becomes "draw
    2 cards", as if the discard were part of the cost (Thrill of Possibility):
    the sims have no card worth less than a draw. Trading one card for one is
    returned as written.

    Args:
        words: The matched text.
        drawn: Cards it draws.
        discarded: Cards it discards.

    Returns:
        The text the draw rules read.
    """
    if drawn is None or discarded is None or drawn <= discarded:
        return words
    return f"draw {drawn} cards"


def put_back(drawn: int | None, returned: int | None) -> str:
    """Rewrites a draw that puts cards back as the cards it keeps.

    "Draw three cards, then put two back" becomes "draw a card"; keeping
    nothing becomes "look at cards" (no draw).

    Args:
        drawn: Cards it draws.
        returned: Cards it puts back.

    Returns:
        The text the draw rules read.
    """
    kept = (drawn or 0) - (returned or 0)
    if kept < 1:
        return "look at cards"
    if kept == 1:
        return "draw a card"
    return f"draw {kept} cards"


def you_draw(text: str) -> bool:
    """Tells whether the text has you (or a player you choose) draw.

    "Draw a card", "draw cards equal to" and "draw 67 cards" all count;
    "draw those cards" isn't a count.
    """
    return bool(
        any(
            not cardtext.someone_else(text, match.start())
            for match in YOU_DRAW_FIXED.finditer(text)
        )
        or cardtext.counts(
            YOU_DRAW_WORDS
            + rf"(?:up to )?({cardtext.COUNT}) (?:additional )?cards?\b",
            text,
            yours=True,
        )
    )


# A spell drawing one card counts as a cantrip only this cheap.
CANTRIP_COST = 2


# A Spree choice costs more than the card's mana value: Three Steps Ahead's
# "+ {2} \u2014 Draw two cards, then discard a card" is no 1-mana cantrip.
EXTRA_COST = re.compile(r"^\+ \{[^\n]*", re.M)


# A Saga's chapter happens once. What it starts is over that turn: "Whenever
# a Berserker attacks this turn, you draw a card" (The Bloodsky Massacre). All
# but the monarch's draw every turn (Oath of Eorl).
CHAPTER = re.compile(r"^[ivx]+(?:, [ivx]+)* \u2014(?![^\n]*\bthe monarch\b)")


def draw_text(text: str) -> str:
    """Rewrites a card's text so the draw rules see only real card draw.

    Returns:
        The text with looting, conditions and put-backs netted out.
    """
    # Draw. Looting (draw then discard) and one-shot "sacrifice: draw" don't
    # count, and neither does drawing as a trigger's condition ("Whenever you
    # draw a card, each opponent mills two": Psychic Corrosion).
    # The trigger word stays: Faerie Mastermind's "Whenever an opponent draws
    # their second card each turn, you draw a card" still draws every turn.
    # "The next time you would draw a card this turn, ... instead" (Words of
    # Wind, Mangara's Tome) replaces a draw; it doesn't add one.
    text = re.sub(
        r"\b(whenever|when|if|each time|the next time)\b([^,.\n]*),",
        lambda clause: (
            clause.group(1)
            + re.sub(r"\bdraws?\b", "[draw]", clause.group(2))
            + ","
        ),
        text,
    )
    # A Commander deck has one copy, so "draw cards equal to the number of
    # cards named Frantic Inventory in your graveyard" draws none.
    text = re.sub(
        r",? then draw cards equal to the number of cards named this in "
        r"[^.\n]*",
        "",
        text,
    )
    # A discard that pays for more cards. "Discard a card or sacrifice a land.
    # If you do, draw two cards" (Highway Robbery) is one too.
    text = re.sub(
        rf"\bdiscard ({cardtext.COUNT}) cards?(?: or [^.\n]*)?\. "
        rf"if you do, (?:you )?draw ({cardtext.COUNT}) cards?",
        lambda m: paid_draw(
            m.group(0), cardtext.number(m.group(2)), cardtext.number(m.group(1))
        ),
        text,
    )
    # Drawing more than you discard is still card draw: Focus the Mind's
    # "draw three cards, then discard a card" nets two.
    # Rummaging is looting too: "you may discard a card. If you do, draw a
    # card" (Artist's Talent, Veronica) is one sentence for the check below.
    text = re.sub(
        r"\b(discard [^.\n]*)\. (if you do, (?:you )?draw)", r"\1, \2", text
    )
    # So is "you may draw a card. If you do, discard a card" (Smuggler's
    # Copter), read as "draw a card, then discard a card".
    text = re.sub(
        rf"\b(draw {cardtext.COUNT} cards?)\. if you do, (discard)",
        r"\1, then \2",
        text,
    )
    # Others discarding isn't looting: Syphon Mind's "Each other player
    # discards a card. You draw a card for each card discarded this way"
    # draws one for each opponent.
    text = re.sub(
        r"\b(each (?:other player|opponent) discards [^.\n]*\. "
        r"you draw a card for each) card discarded this way",
        r"\1 opponent",
        text,
    )
    text = re.sub(
        rf"\bdraw ({cardtext.COUNT}) cards?, "
        rf"then discard ({cardtext.COUNT}) cards?",
        lambda m: net_draw(
            m.group(0), cardtext.number(m.group(1)), cardtext.number(m.group(2))
        ),
        text,
    )
    # Putting cards back is the same: Brainstorm's "draw three cards, then put
    # two cards from your hand on top of your library" nets one, Aminatou's
    # "draw a card, then put a card from your hand on top" nets none.
    text = re.sub(
        rf"\bdraw ({cardtext.COUNT}) cards?, "
        rf"then put ({cardtext.COUNT}) cards? from your hand "
        rf"on (?:top|the bottom) of your library",
        lambda m: put_back(
            cardtext.number(m.group(1)), cardtext.number(m.group(2))
        ),
        text,
    )
    # A "sacrifice this: draw" ability is read whole, not by sentence:
    # Chromatic Sphere's "{1}, {T}, Sacrifice this artifact: Add one mana of
    # any color. Draw a card." draws once, and so do Relic of Progenitus's
    # "Exile this artifact:" and a channel's "Discard this card:". Unless it
    # makes you the monarch, a draw every turn (Denethor, Stone Seer).
    text = re.sub(
        r"[^\n]*\b(?:sacrifice|exile|discard) (?:this|it)\b[^:\n]*:"
        r"(?![^\n]*\bthe monarch\b)[^\n]*\bdraw[^\n]*",
        "",
        text,
    )
    return "".join(
        sentence
        for sentence in re.split(r"(?<=[.\n])", text)
        if not ("discard" in sentence and "draw" in sentence)
    )


def sort_draw(
    text: str, front_type: str, mana_value: int, result: cardtext.Sorted
) -> cardtext.Sorted | None:
    """Sorts a draw spell or a permanent that draws; None if it doesn't.

    Args:
        text: The card's text as _draw_text rewrote it.
        front_type: The front face's type line.
        mana_value: The card's mana value.
        result: The base result to fill in.
    """
    is_creature = "Creature" in front_type
    is_permanent = any(
        card_type in front_type for card_type in cardtext.PERMANENT
    )
    is_instant_or_sorcery = "Instant" in front_type or "Sorcery" in front_type
    if is_instant_or_sorcery:
        # A draw inside quotes is an ability the spell hands to a creature for
        # a turn (Unnatural Moonrise), not a draw from casting it.
        text = re.sub(r'"[^"]*"', "", text)
        # "Draw a card for each creature you control" (Collective Unconscious)
        # is counted like "draw X cards".
        if (
            cards_drawn(text) >= 3
            or any(
                not cardtext.someone_else(text, match.start())
                for match in re.finditer(
                    r"\bdraws? (?:cards equal to|a card for each)", text
                )
            )
            or (
                TOP_TO_HAND.search(text)
                and "repeat this process any number of times" in text
            )
        ):
            return dict(result, kind="draw3", why="draws three or more")
        if cards_drawn(text) == 2:
            return dict(result, kind="draw2", why="draws two")
        if cards_kept(text) >= 3:
            return dict(
                result,
                kind="draw3",
                why="puts three or more cards into your hand",
            )
        if cards_kept(text) == 2:
            return dict(
                result, kind="draw2", why="puts two cards into your hand"
            )
        cheap = EXTRA_COST.sub("", text)
        if (
            you_draw(cheap) or TOP_TO_HAND.search(cheap)
        ) and mana_value <= CANTRIP_COST:
            return dict(
                result, kind="cantrip", why="cheap spell that draws a card"
            )
    if is_permanent:
        # Read ability by ability: the trigger and the draw must be the same
        # ability (The Master of Lake-town's "whenever" doesn't draw).
        draw_abilities = [
            ability
            for ability in cardtext.abilities(text)
            if you_draw(ability) or TOP_TO_HAND.search(ability)
        ]
        if any(
            re.search(r"\bwhenever\b|\bat the beginning of\b", ability)
            or ACTIVATED.match(ability)
            for ability in draw_abilities
            if not CHAPTER.match(ability)
        ):
            return dict(result, kind="engine", why="draws more than once")
        entering = [
            ability
            for ability in draw_abilities
            if re.search(r"when (this|it)( \w+)? enters", ability)
        ]
        if is_creature and entering:
            return dict(
                result, kind="value", why="creature that draws when it enters"
            )
        # A noncreature permanent that draws as it enters is a draw spell that
        # stays around (Demonic Lore, Greed's Gambit).
        drawn = max((cards_drawn(ability) for ability in entering), default=0)
        if drawn >= 3:
            return dict(
                result, kind="draw3", why="draws three or more as it enters"
            )
        if drawn == 2:
            return dict(result, kind="draw2", why="draws two as it enters")
        if drawn == 1 and mana_value <= CANTRIP_COST:
            return dict(
                result,
                kind="cantrip",
                why="cheap permanent that draws a card as it enters",
            )
    return None
