"""Says when a card costs less than its mana value, or makes others cost less.

The sims charge every card its full mana value. Blasphemous Act, Leylines in
your opening hand and Goblin Electromancer all do better than that, and a note
says so (see notes.py).

Typical use:

    discounts.own_discount(card)      # what makes this card cheaper, or ""
    discounts.makes_cheaper(text)     # whether it makes your others cheaper
"""

import re

from modules import (
    cardtext,
    keywords,
    scryfall,
)

Card = scryfall.Card


# Mana the sims have no card for. They play these as what classify_card
# says (a plain spell, or a land that makes one mana), so a deck full of them
# is faster in real games than the sims show.
COST_REDUCER = re.compile(
    # An opponent's spells are no help to you (Accursed Witch).
    r"\bspells?\b(?! your opponents cast\b)[^.]*"
    r"\bcosts? (?:\{[^}]+\})+ less to cast"
)


# A sentence about what the card itself costs, not other spells.
OWN_COST = re.compile(r"^\s*this\b|\bthis spell costs\b")


def lowered_price(card: Card, kind: str) -> str:
    """Says how a card can cost less than the sims pay for it, or "".

    They pay a plain spell's full cost. Card draw has one low price whatever
    it costs, so only a keyword takes off more than that. Not one that only
    helps with what a card costs on top (Water Whip).
    """
    if kind == "spell":
        discount = for_less(card)
    elif cardtext.FORCED_COST.search(card["oracle_text"] or ""):
        discount = ""
    else:
        discount = keyword_discount(card)
    return f"{discount}, which the sims don't play" if discount else ""


# The keywords that get a card out for less when another gives it one:
# "Assassin spells you cast have freerunning {B}{B}" (Ezio Auditore da
# Firenze), "nonland cards in your hand have miracle {0}" (Molecule Man).
CHEAPER = (
    keywords.Does.LOWERS_COST,
    keywords.Does.SECOND_PRICE,
)


GIVES_DISCOUNT = re.compile(
    r"\b(?:spells? you cast\b[^.\n]*|cards? in your hand) (?:has|have|gains?) "
    rf"{keywords.one_of(*CHEAPER)}\b"
    r"|\bpay \w+ life rather than pay that mana\b"
    # Jodah, Archmage Eternal's five colors, for any spell.
    r"|\brather than pay the mana cost for spells you cast\b",
    re.I,
)


# What happens once: a Saga's chapter, or as a card enters or leaves.
_ONCE = re.compile(r"^(?:[iv, ]+ \u2014|when )")


def _for_one_turn(ability: str) -> bool:
    """Tells whether an ability's discount is small, and for one turn only.

    Armor Wars' "II \u2014 Artifact spells you cast this turn cost {1} less".
    Goblin Maskmaker's comes each time it attacks, and Mutated Cultist's "for
    each counter removed this way" can be a lot.
    """
    return bool(
        _ONCE.search(ability)
        and "this turn cost" in ability
        and "for each" not in ability
    )


def makes_cheaper(text: str) -> bool:
    """Says whether a card's text makes other spells cost less.

    "This spell costs {1} less" (Embercleave), or "If ..., this spell costs
    {6} less" (Avatar of Might), is just its own cost (see own_discount).
    Spells that gain a cheaper way to be cast (Witherbloom, the Balancer's
    affinity; Ezio Auditore da Firenze's freerunning) and life paid for mana
    (K'rrik, Son of Yawgmoth) count.
    """
    return bool(GIVES_DISCOUNT.search(text)) or any(
        COST_REDUCER.search(sentence)
        for ability in cardtext.abilities(text)
        if not _for_one_turn(ability)
        for sentence in cardtext.sentences(ability)
        if not OWN_COST.search(sentence)
    )


# "This spell costs {X} less to cast, where X is the total power of creatures
# you control" (Ghalta, Primal Hunger), "{1} less to cast for each attacking
# creature" (Embercleave), "{6} less to cast if ..." (Avatar of Might). Not
# what a flashback costs ("less to cast this way").
LOWERS_ITS_COST = re.compile(
    r"\bthis spell costs ((?:\{[^}]+\})+) less to cast(?! this way)"
    r"( for each\b)?"
)


# A discount that doesn't grow has to be at least this much to say so: Price
# of Fame's {2} less, only for some targets, changes little.
BIG_DISCOUNT = 3


# "You may exile a blue card from your hand rather than pay this spell's mana
# cost" (Force of Will), "if you control a commander, you may cast this spell
# without paying its mana cost" (Fierce Guardianship).
OTHER_COST = re.compile(
    r"\brather than pay this spell's mana cost\b"
    r"|\bcast this spell without paying its mana cost\b"
)


COSTS_LESS = "can cost less than its mana value"


def keyword_discount(card: Card) -> str:
    """Says which keyword lets a card cost less than its mana value, or "".

    Returns:
        Such as "can cost less than its mana value (affinity)".
    """
    has = {word.lower() for word in card.get("keywords") or []}
    # Waterbending mostly helps pay for abilities, and sometimes for the card.
    extra = cardtext.FORCED_COST.search(card["oracle_text"] or "")
    if extra and extra[1] in has:
        return f"{COSTS_LESS} ({extra[1]})"
    return next(
        (
            f"{COSTS_LESS} ({word})"
            for word in keywords.named(keywords.Does.LOWERS_COST)
            if word in has
        ),
        "",
    )


# A keyword that gives a card a second price, in its reminder text: "You may
# cast this card from your hand for its warp cost". Not one for later, from
# the graveyard (flashback).
SECOND_PRICE = re.compile(
    r"\([^)]*\bcast this\b(?![^.)]*\bgraveyard\b)[^.)]* for its (\w+) cost\b"
)


# The one that puts a card into play without casting it.
NOT_CAST = "ninjutsu"


def _second_price(card: Card) -> str:
    """Says for how little a keyword lets you cast a card, or "".

    Returns:
        Such as "can be cast for 1 mana (warp)", if that's less than its cost.
    """
    text = cardtext.front_face(card)["oracle_text"]
    explained = SECOND_PRICE.search(text)
    # Some cards leave their reminder text out (Quantum Riddler, Solitude), or
    # don't name it there ("You may cast this card converted for {2}{R}",
    # Slicer, Hired Muscle).
    price_word = (
        explained[1]
        if explained
        else keywords.one_of(keywords.Does.SECOND_PRICE)
    )
    # "Warp {1}{U}", "Impending 4\u2014{1}{B}", or with no mana at all:
    # "Evoke\u2014Exile a white card from your hand".
    price = re.search(
        rf"^({price_word})(?: \d+)?(?: (?=\{{)|\u2014)([^(\n]+)",
        text,
        re.M | re.I,
    )
    # What {X} buys at that price depends on how much you put into it.
    if not price or "{X}" in price[2]:
        return ""
    mana = cardtext.mana_to_pay(price[2])
    if mana >= cardtext.card_mana_value(card):
        return ""
    word = price[1].lower()
    comes = "put into play" if word == NOT_CAST else "cast"
    return f"can be {comes} for {mana or 'no'} mana ({word})"


# The Leylines, and Quicksilver, Brash Blur's "begin the game with him".
STARTS_IN_PLAY = re.compile(
    r"\bin your opening hand, you may begin the game with \w+ on the "
    r"battlefield\b"
)


def for_less(card: Card) -> str:
    """Says how a card from your deck can cost less, or nothing, or "".

    A commander is never in your opening hand, so own_discount leaves that out.
    """
    if STARTS_IN_PLAY.search(cardtext.text_of(card)):
        return (
            "can start in play for free, but only if it's in your opening hand"
        )
    return own_discount(card)


def own_discount(card: Card) -> str:
    """Says how a card can cost less than its mana value, or "".

    Returns:
        keyword_discount's words, or "can cost less than its mana value" for
        a card whose text says so (see LOWERS_ITS_COST and OTHER_COST).
    """
    keyword = keyword_discount(card) or _second_price(card)
    if keyword:
        return keyword
    # Extus's other side, Awaken the Blood Avatar, is another spell.
    front = cardtext.text_of(card).split(" // ")[0]
    if OTHER_COST.search(front):
        return COSTS_LESS
    lowers = LOWERS_ITS_COST.search(front)
    if not lowers:
        return ""
    amount, for_each = lowers.groups()
    if (
        for_each
        or "{x}" in amount
        or cardtext.cost_value(amount) >= BIG_DISCOUNT
    ):
        return COSTS_LESS
    return ""
