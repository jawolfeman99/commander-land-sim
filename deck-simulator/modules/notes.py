"""Names what a card does that the sims don't play.

The sims have no card for rituals, Treasure, cost reducers, lands that make
two or more mana, extra land drops, lands and creatures from the graveyard,
or spells that lower their own cost, and they charge every draw card the same
few prices. not_modeled says what a card does and what it's played as instead,
shown next to the card in decklist.html and the report, so you know where your
deck is faster than the sims show, or slower (flatters says which).

Typical use:

    notes.not_modeled(card, kind)   # "" if the sims play it as it works
"""

import re

from modules import cardsort, cardtext, land_cards, ramp_cards, scryfall

Card = scryfall.Card


# Mana the sims have no card for. They play these as what classify_card
# says (a plain spell, or a land that makes one mana), so a deck full of them
# is faster in real games than the sims show.
COST_REDUCER = re.compile(
    r"\bspells?\b[^.]*\bcosts? (?:\{[^}]+\})+ less to cast"
)


# A sentence about what the card itself costs, not other spells.
OWN_COST = re.compile(r"^\s*this\b|\bthis spell costs\b")


GIVES_DISCOUNT = re.compile(
    r"\bspells you cast have (?:affinity|convoke|improvise)\b"
    r"|\bpay \w+ life rather than pay that mana\b"
)


TREASURE = re.compile(r"\bcreates? [^.]*\btreasure tokens?\b")


# Gold is spent once; Powerstone and Vibranium (Vibranium Mining Mech) stay
# but make mana only for artifacts.
MANA_TOKENS = re.compile(
    r"\bcreates? [^.]*\b(?:gold|powerstone|vibranium) tokens?\b"
)


LANDCYCLING = re.compile(
    r"\b(?:basic )?(?:land|plains|island|swamp|mountain|forest|desert)"
    r"cycling\b"
)


ONE_SHOT_TYPES = ("Instant", "Sorcery")


PLAYED_AS = {"spell": "a plain spell", "land": "1 mana"}


# The sims' ramp: (mana value, mana it adds, how it's described).
SIM_RAMP = {
    "sol": (1, 2, "Sol Ring"),
    "rock": (2, 1, "a 2-mana rock that adds 1"),
    "dork": (1, 1, "a 1-mana creature that adds 1"),
}


# The sims' card draw: (mana value, how it's described).
SIM_DRAW = {
    "cantrip": (1, "a 1-mana spell that draws a card"),
    "draw2": (2, "a 2-mana spell that draws two"),
    "draw3": (4, "a 4-mana spell that draws three"),
    "engine": (3, "a 3-mana card that draws an extra card every turn"),
    "value": (2, "a 2-mana creature that draws a card"),
}


# "costs 3 and adds 1, played as a 2-mana rock that adds 1".
PRICES = re.compile(
    r"^costs (\d+)(?: and adds (\d+))?, "
    r"played as a (\d+)-mana [^.]*?(?:adds (\d+))?$"
)


def flatters(note: str) -> bool:
    """Says whether the sims play a card as better than it is.

    Args:
        note: What not_modeled said about it.

    Returns:
        Whether they charge less than it costs, for no less mana than it
        makes. Every other note is about something they leave out.
    """
    prices = PRICES.match(note)
    if not prices:
        return False
    cost, adds, sim_cost, sim_adds = (int(n or 0) for n in prices.groups())
    return cost > sim_cost and adds <= sim_adds


def not_modeled(card: Card, kind: str) -> str:
    """Says why the sims can't play a card the way it works.

    Args:
        card: The card.
        kind: Its kind, from classify_card or an override.

    Returns:
        What the card does and what it's played as, or "" if the sims play
        it as it works.
    """
    card = cardtext.playable_face(card)
    text = cardtext.text_of(card)
    front_type = (
        card["faces"][0]["type_line"]
        if card.get("faces")
        else card["type_line"]
    )
    if kind == "land":
        return _land_note(text)
    if kind in cardsort.RAMP:
        return _ramp_note(card, kind, text)
    played_as = PLAYED_AS.get(kind, "card draw only")
    # The sims pay a plain spell's full cost. Card draw has one low price
    # whatever it costs, so only a keyword takes off more than that.
    discount = own_discount(card) if kind == "spell" else keyword_discount(card)
    return (
        _one_shot_note(text, front_type, played_as)
        or _land_mana_note(text, kind, played_as)
        or _other_mana_note(text, played_as)
        or _graveyard_note(text, played_as)
        or (
            f"{discount}, which the sims don't play, played as {played_as}"
            if discount
            else _draw_note(card, kind)
        )
    )


def _draw_note(card: Card, kind: str) -> str:
    """Says when a draw card costs more than the sims charge for it.

    Archon of Cruelty costs 8, but every draw engine is a 3-mana card to
    them.
    """
    cost = cardtext.card_mana_value(card)
    sim_cost, label = SIM_DRAW.get(kind, (cost, ""))
    return f"costs {cost}, played as {label}" if cost > sim_cost else ""


# A land that costs you a land to play: the Lairs' "When this land enters,
# sacrifice it unless you return a non-Lair land you control to its owner's
# hand", Heart of Yavimaya's "If this land would enter, sacrifice a Forest
# instead". (A bounce land's two mana pays for the land it returns.)
COSTS_A_LAND = re.compile(
    r"\bwhen this land enters, [^.]*\breturn [^.]*\blands? you control to"
    r"|\bif this land would enter, sacrifice\b"
)


def _land_note(text: str) -> str:
    """Says how a land differs from the 1 untapped mana the sims give it.

    It makes more mana, takes back a land you have, or finds a land only for
    mana (Bant Panorama's "{1}, {T}, Sacrifice this land: Search your
    library", Thawing Glaciers), which free_land_search doesn't count as a
    fetch.
    """
    most, grows = ramp_cards.tap_mana(text)
    if grows:
        return "land that makes more mana as the game goes on, played as 1 mana"
    if most >= 2:
        return "land that makes 2 or more mana, played as 1 mana"
    if COSTS_A_LAND.search(text):
        return (
            "land that takes one of your lands back as it enters, played as "
            "a land of its own"
        )
    if (
        cardtext.LAND_SEARCH.search(text)
        and "onto the battlefield" in text
        and not land_cards.free_land_search(text)
    ):
        return (
            "land that finds another land for mana, played as a land that "
            "doesn't fetch"
        )
    return ""


def _ramp_note(card: Card, kind: str, text: str) -> str:
    """Says how a rock or mana creature differs from the sims' version.

    Land ramp, and a card with multikicker (Everflowing Chalice, whose cost
    and mana grow together), are played as they work.
    """
    if kind not in SIM_RAMP or "multikicker" in text:
        return ""
    if ramp_cards.tap_mana(text)[1]:
        return (
            "makes more mana as the game goes on, "
            f"played as {SIM_RAMP[kind][2]}"
        )
    cost, adds, label = SIM_RAMP[kind]
    real_cost, real_adds = (
        cardtext.card_mana_value(card),
        max(ramp_cards.tap_mana(text)[0], 1),
    )
    if (real_cost, real_adds) != (cost, adds):
        return f"costs {real_cost} and adds {real_adds}, played as {label}"
    return ""


def _one_shot_note(text: str, front_type: str, played_as: str) -> str:
    """Names mana the sims can't spend: rituals, Treasure, cost reducers."""
    if any(
        word in front_type for word in ONE_SHOT_TYPES
    ) and cardtext.mana_made(text):
        return f"one-shot mana (a ritual), played as {played_as}"
    if TREASURE.search(text):
        return f"makes Treasure, played as {played_as}"
    if MANA_TOKENS.search(text):
        return (
            "makes mana tokens (Gold, Powerstone, Vibranium), "
            f"played as {played_as}"
        )
    if LANDCYCLING.search(text):
        return f"can be cycled for a land, played as {played_as}"
    if makes_cheaper(text):
        return f"makes spells cheaper, played as {played_as}"
    return ""


def makes_cheaper(text: str) -> bool:
    """Says whether a card's text makes other spells cost less.

    "This spell costs {1} less" (Embercleave), or "If ..., this spell costs
    {6} less" (Avatar of Might), is just its own cost (see own_discount).
    Spells that gain affinity, convoke or improvise (Witherbloom, the
    Balancer; Fallaji Wayfarer) and life paid for mana (K'rrik, Son of
    Yawgmoth) count.
    """
    return bool(GIVES_DISCOUNT.search(text)) or any(
        COST_REDUCER.search(sentence)
        for sentence in re.split(r"[.\n]", text)
        if not OWN_COST.search(sentence)
    )


# Keywords that let a card cost less than its mana value, which the sims
# don't play.
DISCOUNTS = ("Affinity", "Convoke", "Improvise", "Delve")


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


COSTS_LESS = "can cost less than its mana value"


def keyword_discount(card: Card) -> str:
    """Says which keyword lets a card cost less than its mana value, or "".

    Returns:
        Such as "can cost less than its mana value (affinity)".
    """
    keywords = set(
        cardtext.playable_face(card).get("keywords")
        or card.get("keywords")
        or []
    )
    return next(
        (
            f"{COSTS_LESS} ({word.lower()})"
            for word in DISCOUNTS
            if word in keywords
        ),
        "",
    )


def own_discount(card: Card) -> str:
    """Says how a card can cost less than its mana value, or "".

    Returns:
        keyword_discount's words, or "can cost less than its mana value" for
        a card whose text says so (see LOWERS_ITS_COST).
    """
    keyword = keyword_discount(card)
    if keyword:
        return keyword
    face = cardtext.playable_face(card)
    # A spell with {X} in its cost is played at X = 0, so it never costs less.
    if "{X}" in (face.get("mana_cost") or ""):
        return ""
    # Extus's other side, Awaken the Blood Avatar, is another spell.
    front = cardtext.text_of(face).split(" // ")[0]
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


# Lands from the graveyard: back onto the battlefield (Splendid Reclamation),
# to your hand (Life from the Loam) or played from there (Crucible of Worlds).
LANDS_BACK = re.compile(
    r"\breturns? [^.]*\bland cards?\b[^.]*\bfrom (?:your|their) graveyard"
    r"|\bplay (?:a land|lands)(?: cards?)? from your graveyard"
)


def _land_mana_note(text: str, kind: str, played_as: str) -> str:
    """Names mana from lands the sims don't play: found, untapped, extra."""
    # Lands found some other way: Sword of the Animist on each attack,
    # Knight of the White Orchid when behind. Land ramp the sims play already
    # (Rampant Growth) was sorted as such before this.
    if kind not in ("growth", "cultivate", "land") and re.search(
        r"search your library for "
        r"[^.]*\bland cards?\b[^.]*onto the battlefield",
        text,
    ):
        return (
            f"finds lands in a way the sims don't play, played as {played_as}"
        )
    # Garruk Wildspeaker's "+1: Untap two target lands" is two mana a turn.
    if re.search(
        r"\buntap (?:up to )?(?:"
        + cardtext.COUNT
        + r" )?target (?:basic )?(?:lands?|forests?|plains|"
        r"islands?|swamps?|mountains?)\b|\buntap all lands you control\b",
        text,
    ):
        return f"makes mana by untapping lands, played as {played_as}"
    # More land drops (Azusa, Burgeoning, Sakura-Tribe Scout) and Lander
    # tokens (a basic land later, for {2}).
    if re.search(
        r"\bplay an additional land"
        r"|\bplay (?:two|three|any number of) additional lands"
        r"|put a land card from your hand onto the battlefield",
        text,
    ):
        return f"plays extra lands, which the sims don't, played as {played_as}"
    if re.search(r"\bcreate (?:a|an|one|two|\w+) lander tokens?", text):
        return f"makes Lander tokens (a land later), played as {played_as}"
    if kind not in ("growth", "cultivate") and any(
        re.search(
            r"\bput (?:a|that|those|all|up to \w+|\w+) land cards?"
            r"[^.]* onto the battlefield",
            sentence,
        )
        and not cardtext.SOMEONE_ELSE.search(sentence.split("put")[0][-30:])
        for sentence in re.split(r"[.\n]", text)
    ):
        return (
            f"finds lands in a way the sims don't play, played as {played_as}"
        )
    if LANDS_BACK.search(text):
        return (
            "gets lands back from your graveyard, which the sims don't play, "
            f"played as {played_as}"
        )
    return ""


# "Return target creature card from your graveyard to the battlefield"
# (Dread Return), "each player puts a creature card from their graveyard onto
# the battlefield" (Exhume).
CREATURE_BACK = re.compile(
    r"\b(?:puts?|returns?)\b[^.]*\b(?:creature|permanent)\b[^.]*\bcards?\b"
    r"[^.]*\bgraveyards?\b[^.]*\b(?:onto|to) the battlefield"
)
# The Auras that enchant a card in a graveyard (Animate Dead), and the spells
# that name the cards first and put them into play after (Living Death,
# Breach the Multiverse).
CREATURE_BACK_LATER = re.compile(
    r"\benchant creature card in a graveyard"
    r"|\bcreature (?:or planeswalker )?cards? (?:from|in) [^.]*\bgraveyards?\b"
    r"(?s:.)*\bputs? (?:all|those|that) cards?\b[^.]* onto the battlefield"
)
# What only brings back small creatures (Sun Titan) saves you little mana, and
# Jailbreak's goes to an opponent.
NOT_FOR_YOU = re.compile(
    r"\b(?:mana value|power) [0-3] or less|\bnoncreature\b"
    r"|\beach other player\b|\bunder their control\b"
)
# Entomb and Buried Alive set those up.
TO_GRAVEYARD = re.compile(
    r"\bsearch your library for [^.]*\bput (?:it|them|that card|those cards) "
    r"into your graveyard"
)
BRINGS_BACK = "brings creatures back from the graveyard"


def _graveyard_note(text: str, played_as: str) -> str:
    """Names reanimation: Griselbrand for Animate Dead's 2 mana.

    The sims pay full price for every creature.
    """
    sentences = re.split(r"[.\n]", text)
    if CREATURE_BACK_LATER.search(text) or any(
        CREATURE_BACK.search(sentence) and not NOT_FOR_YOU.search(sentence)
        for sentence in sentences
    ):
        return (
            f"{BRINGS_BACK}, which the sims don't play, played as {played_as}"
        )
    if TO_GRAVEYARD.search(text):
        return (
            "puts cards you choose into your graveyard, which the sims don't "
            f"use, played as {played_as}"
        )
    return ""


def _other_mana_note(text: str, played_as: str) -> str:
    """Names any other mana a card makes that the sims don't play."""
    # Any other mana: an ability (Lotus Petal, Lion's Eye Diamond, a Spirit
    # Guide from your hand) or a trigger (Carpet of Flowers). Not a filter
    # or a land that taps for another color: no more mana than before.
    if not ramp_cards.only_fixes_colors(text) and re.search(
        # "Adds" too: Gauntlet of Power's "its controller adds an additional
        # one mana", Tangleroot's "that player adds {G}".
        r"\badds? (?:\{|(?:"
        + cardtext.COUNT
        + r" )?mana\b|an amount of|an additional"
        r"|one mana)",
        text,
    ):
        return f"makes mana in a way the sims don't play, played as {played_as}"
    return ""
