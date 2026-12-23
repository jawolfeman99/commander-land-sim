"""Reads what your commanders do once they're cast, in the sims' terms.

commander_ability sorts each commander like any card (a draw engine draws a
card a turn, a mana creature adds its mana, a creature that draws when it
enters draws once) and reads what two commanders do only together
(pair_ability: a Background's gift, Pako and Haldan's exile-and-cast).
curve.play and the engines built on it take the answer as cmdr_ability.
What a commander does that the sims don't play is said in the notes that come
with it, so the report can warn that its plan may be off.

Its answer has a named shape (CommanderAbility), so mypy checks every
place that builds or reads it.

Typical use:

    ability, found = abilities.commander_ability(commander_cards)
    ability.get("draws", 0)                   # 1 for a draw engine
"""

import re
from collections.abc import Iterable
from typing import NamedTuple, TypedDict, cast

from modules import cardsort, cardtext, commanders, notes, ramp_cards, scryfall

Card = scryfall.Card


class Ability(TypedDict, total=False):
    """What one commander adds once it's cast; only the keys that apply.

    Attributes:
        draws: Extra cards drawn each turn, from the next turn on (a draw
            engine, Selvala, Explorer Returned's parley).
        mana: Mana added each turn, from the next turn on (a mana creature).
        cast_draw: Cards drawn once, when it's cast.
    """

    draws: int
    mana: int
    cast_draw: int


class Partner(Ability):
    """The cheaper of two commanders: its cost, and its own ability.

    Attributes:
        cost: Its mana value; it's cast on its own.
    """

    cost: int


class CommanderAbility(Ability, total=False):
    """What your commanders do, as the engines read it (cmdr_ability).

    One commander's ability is the dict's own keys; with two, those are the
    costlier one's (curve.play's commander= is its cost).

    Attributes:
        partner: The other commander of a pair.
        together: What the two do only once both are out.
    """

    partner: Partner
    together: Ability


class Note(NamedTuple):
    """A line about what a commander does, for the report.

    Attributes:
        text: What it says, starting with the commander's name.
        missed: Whether it's about mana or cards the sims miss, so what they
            say about your lands, ramp and draw may be off.
    """

    text: str
    missed: bool = False


def commander_ability(
    commander_cards: Iterable[Card],
) -> tuple[CommanderAbility, list[Note]]:
    """Reads what your commander does once it's cast, in the sims' terms.

    The commander is sorted like any card: a draw engine (Selvala, Explorer
    Returned's parley) draws a card a turn, a mana creature (Selvala, Heart
    of the Wilds) adds its mana from the next turn, a creature that draws
    when it enters draws once. Anything else isn't counted.

    Two commanders are cast one at a time. The costlier one's ability is
    the dict's own; the other's is under "partner", with its "cost"; what
    they do only together (a Background's gift to your commander, Pako and
    Haldan's exile-and-cast) is under "together". curve.play reads it all.

    Returns:
        ({"draws": extra cards each turn, "mana": mana each turn,
        "cast_draw": cards drawn when cast}, with only the keys that apply,
        and for a pair "partner" and "together"; notes saying what was
        counted and what wasn't).
    """
    cards = cast_order(commander_cards)
    if not cards:
        return {}, []
    if len(cards) < 2:
        own, found = card_ability(cards[0])
        return as_answer(own), found + _unplayed(cards, found)
    costlier, cheaper = cards[0], cards[1]
    # Said with the commander first and its Background second.
    first, second = (
        (cheaper, costlier)
        if commanders.is_background(costlier)
        else (costlier, cheaper)
    )
    first_own, found = _own_ability(first)
    together, together_notes = pair_ability(first, second)
    second_own, second_notes = _own_ability(second)
    found += second_notes
    costlier_own, cheaper_own = (
        (first_own, second_own)
        if first is costlier
        else (second_own, first_own)
    )
    # The costlier one is cast at the deck's commander cost (curve.play's
    # commander=), the other at its own.
    ability = as_answer(dict(costlier_own))
    partner: Partner = {**cheaper_own, "cost": int(cheaper["cmc"])}
    ability["partner"] = partner
    if together:
        ability["together"] = together
    unplayed = _unplayed([first, second], found + together_notes)
    found.append(
        Note(
            f"{first['name']} and {second['name']} are cast one at a time "
            f'({int(first["cmc"])} and {int(second["cmc"])} mana); "commander '
            'on turn" is the turn both are out'
        )
    )
    return ability, found + together_notes + unplayed


# Lines of rules text that are only keywords, however they're punctuated:
# "Ward\u2014Pay 3 life."
KEYWORD_LINE = re.compile(r"(?:ward|partner|companion|protection)\b")


def _unplayed(cards: list[Card], found: list[Note]) -> list[Note]:
    """Says which commanders have an ability that none of the notes is about.

    Krenko, Mob Boss's Goblins and Purphoros's damage change no mana or
    cards, so the sims cast them and that's all.
    """
    return [
        Note(
            f"{card['name']}'s ability isn't played: once it's cast, it does "
            "nothing in the sims"
        )
        for card in cards
        if not any(
            card["name"] in note.text.replace(f"(given to {card['name']})", "")
            for note in found
        )
        and any(
            ("." in line or ":" in line) and not KEYWORD_LINE.match(line)
            for line in cardtext.text_of(cardtext.playable_face(card)).split(
                "\n"
            )
        )
    ]


def cast_order(commander_cards: Iterable[Card]) -> list[Card]:
    """Puts commanders in the order the sims cast them: costlier first.

    At the same cost a commander comes before its Background. The first is
    cast at the deck's commander cost (curve.play's commander=), the second
    is cmdr_ability["partner"].
    """
    return sorted(
        commander_cards,
        key=lambda card: (-int(card["cmc"]), commanders.is_background(card)),
    )


def _own_ability(card: Card) -> tuple[Ability, list[Note]]:
    """Reads one of two commanders' own ability; a Background has none.

    A Background's text is what it gives your commander, which
    pair_ability reads as the commander's.
    """
    if commanders.is_background(card):
        return {}, []
    return card_ability(card)


def as_answer(own: Ability | dict[str, object]) -> CommanderAbility:
    """Takes one commander's ability as the answer's own keys.

    An Ability is a CommanderAbility without the pair's keys, but mypy
    can't widen a TypedDict to one with more optional keys, so this says so
    once, here.
    """
    return cast(CommanderAbility, own)


def card_ability(card: Card) -> tuple[Ability, list[Note]]:
    """Reads what one commander does once it's cast (see commander_ability).

    Returns:
        (its ability, the notes saying what was counted and what wasn't).
    """
    ability: Ability = {}
    found: list[Note] = []
    kind = cardsort.classify_card(card)["kind"]
    name = card["name"]
    draw_lines = [
        line
        for line in cardtext.text_of(cardtext.playable_face(card)).split("\n")
        if "draw" in line
    ]
    if (
        kind in ("engine", "value")
        and draw_lines
        and all(
            re.search(r"\{[0-9wubrgcx]\}", line.partition(":")[0])
            and ":" in line
            for line in draw_lines
        )
    ):
        # Kenrith's "{4}{U}: Target player draws a card": the sims would
        # have to spend mana on it, so it isn't a free card a turn.
        found.append(
            Note(
                f"{name}'s draw costs mana each time, so it isn't counted",
                missed=True,
            )
        )
    elif kind == "engine":
        ability["draws"] = ability.get("draws", 0) + 1
        found.append(
            Note(f"{name} draws an extra card each turn after it's cast")
        )
    elif kind == "value":
        ability["cast_draw"] = ability.get("cast_draw", 0) + 1
        found.append(Note(f"{name} draws a card when it's cast"))
    elif kind in ("sol", "rock", "dork") and re.search(
        r'\bha(?:ve|s) "\{t\}: add',
        cardtext.text_of(cardtext.playable_face(card)),
    ):
        # Jaheira: 'Tokens you control have "{T}: Add {G}."'
        found.append(
            Note(
                f"{name} gives a mana ability to other permanents; not counted",
                missed=True,
            )
        )
    elif kind in ("sol", "rock", "dork"):
        most, grows = ramp_cards.tap_mana(
            cardtext.text_of(cardtext.playable_face(card))
        )
        # Mana that grows with the board (Helga's "X, where X is its
        # power") starts at 1.
        mana = 2 if kind == "sol" else 1 if grows else max(1, most)
        ability["mana"] = ability.get("mana", 0) + mana
        found.append(
            Note(
                f"{name} adds {mana} mana each turn after it's cast"
                + (" (it can make more as the game goes on)" if grows else "")
            )
        )
    elif kind in ("growth", "cultivate"):
        found.append(
            Note(
                f"{name}'s land ramp isn't counted (the sims have no land "
                f"ramp for a commander)",
                missed=True,
            )
        )
    note = _commander_note(card, kind)
    if note:
        found.append(Note(f"{name} {note}", missed=True))
    if FROM_GRAVEYARD.search(cardtext.text_of(cardtext.playable_face(card))):
        found.append(
            Note(
                f"{name} gets cards back from your graveyard, which the sims "
                "don't play (you'll run out of cards less often than they "
                "show)",
                missed=True,
            )
        )
    if plays_free_cards(card):
        found.append(
            Note(
                f"{name} can get cards into play for free, which the sims "
                "don't play (your deck gets more done than they show)",
                missed=True,
            )
        )
    sink = mana_sink(card)
    if sink:
        found.append(
            Note(
                f"{name} has {sink}, which the sims never use: they count "
                f"{SINK_UNUSED}, so a plan that cuts lands "
                "or ramp, or adds bigger spells, may be wrong for your deck",
                missed=True,
            )
        )
    discount = notes.own_discount(card)
    if discount:
        # Witherbloom, the Balancer's affinity: often far less than 8.
        found.append(
            Note(
                f"{name} can cost less than its mana value "
                f"({discount.lower()}), which the sims don't play: they cast "
                "it at full cost, so it comes down later than in real games",
                missed=True,
            )
        )
    return ability, found


# An ability you pay for: its cost (before the colon, with a mana symbol in
# it) and what it does. Also one inside quotes, given to other permanents.
PAID_ABILITY = re.compile(r'(?:^|")([^:"\n]*): ([^"\n]*)', re.M)


# "Whenever this attacks, you may pay {8}. If you do, ..." (Lorthos).
MAY_PAY = re.compile(r"\byou may pay ((?:\{[^}]+\})+)([^\n]*)")


# One mana symbol of a cost, lowercase: not {t} (tap) or {e} (energy).
MANA_SYMBOL = re.compile(r"\{(?:\d+|[wubrgcsx])(?:/[wubrgcp])*\}")


# Abilities you use before the commander is out, or after it's gone: Derevi's
# "Put this onto the battlefield from the command zone".
ELSEWHERE = re.compile(
    r"\bthis(?: card)?\b[^.]*\bfrom (?:your |the )?"
    r"(?:graveyard|hand|command zone|exile)\b|\bdiscard this\b"
)


# Mana made with mana ("{1}, {t}: add {w}{u}") is no way to spend it.
MAKES_MANA = re.compile(
    r"\badds? (?:\{|" + cardtext.COUNT + r" mana\b|an amount of)"
)


# How much mana an ability has to cost to count as somewhere to spend it. A
# Dragon's "{B}: +1/+0" changes little about how many lands you want.
SINK_COST = 3
# What the sims make of that mana, in the note about it. The report looks for
# these words to warn about bigger spells too.
SINK_UNUSED = "mana you'd spend on it as unused"


def _paid_abilities(text: str) -> list[tuple[str, str]]:
    """Returns the abilities a text lets you pay mana for: (cost, effect)."""
    return [
        (cost, effect)
        for cost, effect in PAID_ABILITY.findall(text) + MAY_PAY.findall(text)
        if MANA_SYMBOL.search(cost)
    ]


def mana_sink(card: Card) -> str:
    """Names a commander's abilities that use up a lot of mana, or "".

    Captain Benjamin Sisko's "{2}{W}{U}{B}{R}{G}, {T}: Exile the top five
    cards" is where his deck's late mana goes. The sims never pay for it, so
    they see mana with nothing to spend it on.

    Returns:
        Words such as "an ability that costs 7 mana", "abilities that cost up
        to 5 mana" (Kenrith) or, with {X} in the cost, "an ability that costs
        as much mana as you like".
    """
    text = cardtext.text_of(cardtext.playable_face(card))
    costs = [
        cost
        for cost, effect in _paid_abilities(text)
        if not MAKES_MANA.search(effect)
        and not ELSEWHERE.search(f"{cost}: {effect}")
    ]
    symbols = ["".join(MANA_SYMBOL.findall(cost)).upper() for cost in costs]
    if any("{X}" in cost for cost in symbols):
        return "an ability that costs as much mana as you like"
    big = [
        value
        for value in map(cardtext.cost_value, symbols)
        if value >= SINK_COST
    ]
    if not big:
        return ""
    if len(big) == 1:
        return f"an ability that costs {big[0]} mana"
    return f"abilities that cost up to {max(big)} mana"


# What a Background gives your commander: 'Commander creatures you own have
# "When this creature enters or leaves the battlefield, draw a card."'
GRANTED = re.compile(r"\bcommander creatures you own (?:get|have)\b[^\n]*")


# One partner exiles cards that the other lets you play (Pako, Arcane
# Retriever and Haldan, Avid Arcanist).
EXILES_TOP = re.compile(
    r"\bexile the top (?:card|" + cardtext.COUNT + r" cards) of (?:your|each "
    r"player's|each opponent's|target (?:player|opponent)'s) librar(?:y|ies)"
)


PLAYS_EXILED = re.compile(
    r"\byou may (?:play|cast) [^.]*\bfrom among (?:the )?cards (?:you "
    r"exiled|exiled with)"
)


def pair_ability(main: Card, other: Card) -> tuple[Ability, list[Note]]:
    """Reads what two commanders do only once both are out.

    A Background gives its abilities to your commander (Candlekeep Sage's
    card when it enters, Folk Hero's card a turn), read here as the
    commander's own. A partner that exiles cards the other lets you play
    (Pako's "whenever this attacks, exile the top card of each player's
    library", Haldan's "you may ... cast noncreature spells from among cards
    you exiled") draws a card each time.

    Returns:
        (the ability, the notes saying what was counted and what wasn't).
    """
    for background, commander in ((other, main), (main, other)):
        granted = GRANTED.search(
            cardtext.text_of(cardtext.playable_face(background))
        )
        if commanders.is_background(background) and granted:
            gift = re.findall(r'"([^"]+)"', granted.group(0))
            card: Card = dict(
                commander,
                name=background["name"],
                oracle_text="\n".join(gift),
                card_faces=None,
                faces=None,
                keywords=[],
            )
            ability, found = card_ability(card)
            giver = f"{background['name']} (given to {commander['name']})"
            return ability, [
                note._replace(
                    text=note.text.replace(background["name"], giver, 1)
                )
                for note in found
            ]
    for exiler, player in ((main, other), (other, main)):
        exile_line = next(
            (
                line
                for line in cardtext.text_of(
                    cardtext.playable_face(exiler)
                ).split("\n")
                if EXILES_TOP.search(line)
            ),
            "",
        )
        if exile_line and PLAYS_EXILED.search(
            cardtext.text_of(cardtext.playable_face(player))
        ):
            each_turn = re.match(r"(?:whenever|at the beginning)", exile_line)
            what = "an extra card each turn" if each_turn else "a card once"
            counted: Ability = {"draws": 1} if each_turn else {"cast_draw": 1}
            return (
                counted,
                [
                    Note(
                        f"{exiler['name']} exiles cards that {player['name']} "
                        f"lets you play: counted as {what} once both are out"
                    )
                ],
            )
    return {}, []


# A commander that makes your graveyard a second hand: Muldrotha and Karador
# cast from it, Lier gives its cards flashback, Meren takes cards back. Not a
# card that brings back only itself, or that counts or watches for spells
# "cast from your graveyard"; lands have a note of their own
# (notes.LANDS_BACK).
FROM_GRAVEYARD = re.compile(
    r"(?<!whenever you )\b(?:play|cast)\b(?! (?:this|it|from|lands from)\b)"
    r"[^.]*\bfrom (?:among (?:the )?cards in )?your graveyard"
    r"|\bcards? in your graveyard (?:has|have|gains?) "
    r"(?:flashback|escape|unearth|retrace|jump-start|disturb)\b"
    r"|\breturns? (?!this\b)[^.:]*(?<!\bland )\bcards? (?!named this\b)"
    r"[^.:]*\bfrom your graveyard to (?:your hand|the battlefield)"
)


# A commander that plays your cards for you: Pantlaza's discover, cascade
# (Maelstrom Wanderer's own, or The First Sliver's gift), Etali's "you may
# cast any number of spells ... without paying their mana costs". Not one that
# watches for cascade (The First Doctor) or that casts only itself.
FREE_SPELLS = re.compile(
    r"\bdiscover (?:x|\d+)\b|(?<!you )(?<!with )\bcascade\b"
    r"|\byou may (?:cast|play) (?!this\b)[^.]*"
    r"\bwithout paying (?:its|their) mana costs?\b"
)


# Kaalia's "you may put an Angel, Demon, or Dragon creature card from your hand
# onto the battlefield", Gishath's "put any number of Dinosaur creature cards
# from among them onto the battlefield".
INTO_PLAY = re.compile(
    r"(?<!player may )(?<!opponent may )(?<!they may )"
    r"\bputs? (?:[^.]*\bcards?|it|them)\b[^.]*\bonto the battlefield\b"
)


# Not what comes from a graveyard (see FROM_GRAVEYARD), what goes to an
# opponent, or something small, which saves little mana.
NOT_INTO_PLAY = re.compile(
    r"\bgraveyards?\b|\bthis card\b|\bthe(?:y control|ir hand)\b"
    r"|\b(?:mana value|power) [0-3] or less"
)


# Lands put into play are ramp, which has notes of its own (notes.py).
LAND_CARD = re.compile(
    r"\b(?:land|plains|island|swamp|mountain|forest|gate) cards?\b"
)
OTHER_CARD = re.compile(r"\b(?:nonland|creature|permanent|artifact) cards?\b")


def plays_free_cards(card: Card) -> bool:
    """Says whether a commander gets cards into play without their cost.

    An ability that takes a lot of mana (Mayael the Anima) doesn't count:
    mana_sink's note is about it already.
    """
    text = cardtext.text_of(cardtext.playable_face(card))
    sink = mana_sink(card)
    for line in text.split("\n"):
        if FROM_GRAVEYARD.search(line) or (sink and _paid_abilities(line)):
            continue
        if FREE_SPELLS.search(line):
            return True
        if "card" not in line or (
            LAND_CARD.search(line) and not OTHER_CARD.search(line)
        ):
            continue
        if any(
            INTO_PLAY.search(sentence) and not NOT_INTO_PLAY.search(sentence)
            for sentence in line.split(".")
        ):
            return True
    return False


def _commander_note(card: Card, kind: str) -> str:
    """Says what a commander does that the sims don't play, or "".

    The Ur-Dragon's eminence makes your spells cheaper; Vivi Ornitier and
    Kinnan make mana the sims have no card for. A rock's cost, the mana it
    adds and its own discount (affinity) are said by commander_ability, so
    those notes are left out.
    """
    text = cardtext.text_of(cardtext.playable_face(card))
    if notes.makes_cheaper(text):
        return (
            "makes your spells cheaper, which the sims don't play (your deck "
            "is faster than they show)"
        )
    note = notes.not_modeled(card, kind).split(", played ")[0]
    if note.startswith(notes.BRINGS_BACK) and FROM_GRAVEYARD.search(text):
        # card_ability says it already.
        return ""
    if not note or note.startswith(("costs ", "makes more mana", "can cost")):
        return ""
    if "the sims" in note:
        return f"{note} (your deck is faster than they show)"
    return (
        f"{note}, which the sims don't play (your deck is faster than they "
        "show)"
    )
