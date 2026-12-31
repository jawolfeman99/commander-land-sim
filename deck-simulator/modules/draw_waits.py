"""Says what a card needs before it draws: a condition, counters or mana.

The sims play a draw engine from the turn after you cast it. Waterbender
Ascension waits for four counters first, and others ask for mana each time;
the notes say so (see notes.py).

Typical use:

    draw_waits.pays_to_draw(card)     # "" if it draws for nothing more
"""

import re
from collections.abc import Callable

from modules import (
    cardtext,
    draw_cards,
    keywords,
    mana_sinks,
    scryfall,
    stages,
    wording,
)

Card = scryfall.Card


# "If it was a token, draw a card": what "it" is, the card says before that.
# Not "if you do", which is up to you, nor "if you didn't put a card into your
# hand this way", when you get one either way (Adventure Awaits).
# Or last: "Draw a card if that creature has a +1/+1 counter on it".
# Nor does the creature a spell is cast on always die: "When that creature dies
# this turn, you draw a card" (A Good Day to Die).
THEN_ONLY = re.compile(
    r"(?:^|, |\bdraw (?:a card|\w+ cards) )"
    r"(if (?!you do\b|able\b|you didn't put a card into your hand\b)"
    rf"[^,.\n]*{stages.MORE_OF_A_LIST}"
    r"|when (?:that creature|it) dies (?:[^,.\n]* )?this turn)",
    re.I,
)


# Whatever they choose, you get cards: "Target opponent may choose to put those
# cards into your hand. If they don't, ... draw five cards" (Covenant of Minds),
# "If that cost wasn't paid, you draw X cards" (Ingenious Mastery).
EITHER_WAY = re.compile(
    r"\bmay (?:choose to |have you )put [^.\n]* into your hand\. "
    r"if [^,.\n]*(?:n't|\bno player does),"
    r"|\bif that cost wasn't paid, you draw\b",
    re.I,
)


def condition(card: Card, does: Callable[[str], bool]) -> str:
    """Returns what a card needs before it does something, or "".

    Args:
        card: The card.
        does: Tells whether one of its sentences does that.

    Returns:
        Such as "if an opponent controls more lands than you" (Knight of the
        White Orchid), or "sometimes (if it was a token)" for one that means
        little without the rest of the card (Sunpearl Kirin). "" if any part
        of the card does that whatever happens.
    """
    printed_text = cardtext.without_reminders(card["oracle_text"])
    if EITHER_WAY.search(printed_text):
        return ""
    # What a card does over several sentences is one only once it's spelled out:
    # Strongbox Raider's "if you attacked this turn, exile the top two cards of
    # your library. Choose one of them. ... you may play that card."
    # "If it was kicked, look at the top three cards of your library. Put one of
    # them into your hand" (Vineshaper Prodigy) is one thing it does.
    joined = re.sub(
        r"(\blook at the top [^.\n]*)\. (?=put )",
        r"\1, ",
        printed_text,
        flags=re.I,
    )
    printed = (
        sentence
        for sentence in filter(does, cardtext.sentences(joined))
        # More cards in place of the first ones (Teachings of the Archaics).
        if "cards instead if" not in sentence
    )
    spelled_out = (
        cardtext.as_printed(sentence, card)
        for sentence in filter(does, cardtext.sentences(cardtext.text_of(card)))
    )
    needs = []
    for sentence in list(printed) or spelled_out:
        if stated := stages.condition(sentence):
            needs.append(stated)
        elif found := THEN_ONLY.search(sentence):
            needs.append(f"sometimes ({found[1][0].lower()}{found[1][1:]})")
        else:
            return ""
    return needs[0] if needs else ""


# "Then if it has four or more quest counters on it, draw a card" (Waterbender
# Ascension). One counter is there from the start (Ingenious Prodigy).
COUNTERS_FIRST = re.compile(
    rf"\bif (?:it|this) has ((?!one\b){cardtext.COUNT}) or more "
    r"((?:[\w+/-]+ )?counters) on it\b"
)


def counts_up_to_draw(text: str) -> str:
    """Says how many counters a card needs before it draws at all, or "".

    Args:
        text: The card's text, as cardtext.text_of gives it.

    Returns:
        Such as "once it has four quest counters".
    """
    needs = [
        COUNTERS_FIRST.search(sentence)
        for sentence in cardtext.sentences(text)
        if draw_cards.gets_you_cards(sentence)
    ]
    if not needs or not needs[0] or not all(needs):
        return ""
    return f"once it has {needs[0][1]} {needs[0][2]}"


# "{T}, Pay {E}{E}{E}: Draw a card" (Dr. Madison Li), "Pay fifty {E}"
# (Aetherflux Conduit).
PAYS_ENERGY = re.compile(
    rf"\bpay (?:((?:\{{e\}})+)|({cardtext.COUNT}) \{{e\}})"
)


def _energy_to_draw(text: str) -> int:
    """Returns the energy a card's cheapest draw takes, 0 if one takes none."""
    costs = [
        PAYS_ENERGY.search(ability)
        for ability in text.split("\n")
        if draw_cards.gets_you_cards(ability)
    ]
    # An {X} is up to you.
    return min(
        (
            (cost[1] or "").count("{e}")
            or (0 if cost[2] == "x" else cardtext.number(cost[2]) or 0)
            if cost
            else 0
            for cost in costs
        ),
        default=0,
    )


# An ability you pay for that gives a creature the draw: The Pride of Hull
# Clade's "{2}{U}{U}: Until end of turn, target creature you control ... gains
# 'Whenever this creature deals combat damage to a player, draw cards ...'".
_GIVES_DRAW = re.compile(
    rf'([^:"\n]*{mana_sinks.MANA_SYMBOL.pattern}[^:"\n]*): '
    r'[^"\n]*\bgains?\b[^"\n]*"[^"\n]*"'
)


def pays_to_draw(text: str, often: str) -> str:
    """Says what a card's draws cost, or "" if any is free.

    Spectral Sailor's "{3}{U}: Draw a card" takes 4 mana a turn that the sims
    spend on your other cards, a Clue takes 2, and Floodhound's "{3}, {T}:
    Investigate" 5. Denethor, Stone Seer's 4 make you the monarch, who draws
    every turn after that for nothing.

    Args:
        text: The card's text, as cardtext.text_of gives it.
        often: What to say after the price: "each time" or "more".

    Returns:
        Such as "for 4 mana each time", "for 3 mana plus X each time" (Azor,
        the Lawbringer), "after you pay 4 mana" or "for 3 energy each time".
    """
    if energy := _energy_to_draw(text):
        return f"for {energy} energy {often}"

    def price(cost: str) -> int:
        """Returns the mana in an ability's cost, with an {X} as 0."""
        symbols = "".join(mana_sinks.MANA_SYMBOL.findall(cost)).upper()
        return cardtext.mana_to_pay(symbols)

    def in_words(mana: int, takes_x: int) -> str:
        """Says a price, with the {X}s it takes: you choose how much."""
        # Folio of Fancies draws X for {X}{X}.
        times = {0: "", 1: "", 2: "twice "}.get(
            takes_x, f"{wording.count_word(takes_x)} times "
        )
        much = f"{times}X"
        if not mana:
            return f"{much} mana"
        return f"{mana} mana{f' plus {much}' if takes_x else ''}"

    def for_clue(does: str) -> int:
        """Returns the mana a Clue takes, if that's the only draw here."""
        without = does.replace(keywords.CLUE, "")
        if without == does or draw_cards.gets_you_cards(without):
            return 0
        return price(keywords.CLUE)

    costs = []
    # What a die's table does is what the roll above it pays for (Arcane
    # Investigator), and a choice what the line above it does (Hylda of the Icy
    # Crown). A card's other half has a cost of its own (Stormshriek Feral).
    for ability in [
        each.replace("\n", " ") for each in cardtext.abilities(text)
    ]:
        if not draw_cards.gets_you_cards(ability):
            continue
        # Puca's Eye draws a card for free only as it enters.
        arrives = draw_cards.ARRIVING.match(ability)
        if (
            often == "each time"
            and arrives
            # Not "when this enters and at the beginning of your upkeep".
            and ability[arrives.end()] == ","
        ):
            continue
        # Raving Visionary's {U} only swaps a card, and its {2}{U} draws one.
        if not draw_cards.gets_you_cards(draw_cards.draw_text(ability)):
            continue
        paid = [
            (
                price(cost) + for_clue(effect),
                cost.count("{x}"),
                draw_cards.crowns_you(effect),
            )
            for cost, effect in mana_sinks.paid_abilities(ability)
            if draw_cards.gets_you_cards(effect)
        ]
        if not paid and (gives := _GIVES_DRAW.match(ability)):
            for_good = "until end of turn" not in ability
            paid = [(price(gives[1]), gives[1].count("{x}"), for_good)]
        if not paid and (clue := for_clue(ability)):
            paid = [(clue, 0, False)]
        if not paid:
            return ""
        costs += paid
    if not costs:
        return ""
    least, takes_x, lasts = min(costs)
    if lasts:
        return f"after you pay {in_words(least, takes_x)}"
    return f"for {in_words(least, takes_x)} {often}"
