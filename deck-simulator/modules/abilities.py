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

    ability, found = abilities.commander_ability(commander_cards, deck)
    ability.get("draws", 0)                   # 1 for a draw engine
"""

import re
from collections.abc import Iterable
from typing import NamedTuple, TypedDict, cast

from modules import (
    cardsort,
    cardtext,
    commanders,
    discounts,
    draw_cards,
    draw_needs,
    extra_cards,
    extra_mana,
    finds,
    free_cards,
    mana_sinks,
    notes,
    partners,
    ramp_cards,
    scryfall,
    sim_cards,
    stages,
    wording,
)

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
        missed: Whether it's about mana or cards the sims miss or guess at,
            so what they say about your lands, ramp and draw may be off.
    """

    text: str
    missed: bool = False


def commander_ability(
    commander_cards: Iterable[Card],
    deck: cardtext.DeckCards | None = None,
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

    Args:
        commander_cards: Your commander, or both.
        deck: The deck they lead, for a commander that draws from what your
            other cards do. With none, it draws every turn.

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
        own, found = card_ability(cards[0], deck)
        said = found or _unplayed(cards[0])
        return as_answer(own), _paid_with_life(cards) + said
    costlier, cheaper = cards[0], cards[1]
    # Said with the commander first and its Background second.
    first, second = (
        (cheaper, costlier)
        if commanders.is_background(costlier)
        else (costlier, cheaper)
    )
    first_own, first_notes = _own_ability(first, deck)
    second_own, second_notes = _own_ability(second, deck)
    together, together_notes, about = pair_ability(first, second, deck)
    costlier_own, cheaper_own = (
        (first_own, second_own)
        if first is costlier
        else (second_own, first_own)
    )
    # The costlier one is cast at the deck's commander cost (curve.play's
    # commander=), the other at its own.
    ability = as_answer(dict(costlier_own))
    partner: Partner = {**cheaper_own, "cost": cardtext.least_mana(cheaper)}
    ability["partner"] = partner
    if together:
        ability["together"] = together
    both_out = Note(
        f"{first['name']} and {second['name']} are cast one at a time "
        f"({cardtext.least_mana(first)} and {cardtext.least_mana(second)} "
        'mana); "commander '
        'on turn" is the turn both are out'
    )
    found = _paid_with_life([first, second])
    found += [*first_notes, *second_notes, both_out, *together_notes]
    for card, own_notes in ((first, first_notes), (second, second_notes)):
        if not own_notes and card["name"] not in about:
            found += _unplayed(card)
    return ability, found


def _paid_with_life(cards: list[Card]) -> list[Note]:
    """Says which commanders you pay life for, in place of Phyrexian mana."""
    return [
        Note(
            f"{card['name']} is cast for {cardtext.least_mana(card)} mana and "
            f"{life} life ({cardtext.LIFE_EACH} for each Phyrexian mana symbol)"
        )
        for card in cards
        if (life := cardtext.life_paid(card))
    ]


# Lines of rules text that are only keywords, however they're punctuated:
# "Ward\u2014Pay 3 life."
KEYWORD_LINE = re.compile(r"(?:ward|partner|companion|protection)\b")


def _unplayed(card: Card) -> list[Note]:
    """Says a commander's ability isn't played, if it has one.

    It's for a commander with no other note: Krenko, Mob Boss's Goblins and
    Purphoros's damage change no mana or cards, so the sims cast them and
    that's all.
    """
    # What it does at a later stage (a Spacecraft's) is an ability too.
    if not stages.split(card["oracle_text"])[1] and not any(
        ("." in line or ":" in line) and not KEYWORD_LINE.match(line)
        for line in cardtext.text_of(card).split("\n")
    ):
        return []
    return [
        Note(
            f"{card['name']}'s ability isn't played: once it's cast, it does "
            "nothing in the sims"
        )
    ]


# A keyword for a card in your hand, printed without its reminder text (Ith,
# High Arcanist's suspend), and what happens as you use it (The Balrog of
# Moria's Treasure).
_HELD = re.compile(
    r"^[\w ]*cycling\b"
    r"|^(?:miracle|ninjutsu|plot|suspend|warp)(?: \d+)?(?: \{|\u2014)"
    r"|\bwhen you (?:cycle|discard) this\b"
)
# "Whenever your commander enters" (Nakia, Wakandan Operative) and "whenever a
# commander you control attacks" are about the card itself, if it leads.
_ITSELF = re.compile(
    r"\bWhenever (?:your commander|a commander you control)(?= (\w+))"
)
# Once it's out there's nothing to cast with that (Queen's Diamond).
_TO_CAST_IT = re.compile(r"\bspend this mana only to cast your commander\b")
# What it does as it enters only if you held it first: Iname as One's Spirit,
# and the one counter that the Myojins come with. Not what it does for another
# card that you cast from your hand.
_CAST_FROM_HAND = re.compile(
    r"^(?!whenever\b)[^.\n]*\benters\b[^.\n]*\bif you cast it from your hand\b"
)
_COMES_WITH = re.compile(r"\benters with an? (\w+ counter) on it\b")
# Haakon, Stromgald Scourge.
_ONLY_FROM_GRAVEYARD = re.compile(
    r"\bcast this card from your graveyard, but not from anywhere else\b"
)
# Phage the Untouchable.
_LOSES_UNLESS_HELD = re.compile(
    r"\benters, if you didn't cast it from your hand, you lose the game\b"
)


def _cast_from_there(card: Card) -> list[Note]:
    """Says what goes wrong as you cast a commander from the command zone."""
    text = cardtext.text_of(card)
    if _ONLY_FROM_GRAVEYARD.search(text):
        return [
            Note(
                f"{card['name']} can be cast only from your graveyard, not "
                "from the command zone, so have a way to put it there: the "
                "sims cast it all the same"
            )
        ]
    if _LOSES_UNLESS_HELD.search(text):
        return [
            Note(
                f"{card['name']} makes you lose the game when it enters, "
                "unless you cast it from your hand. Your commander is cast "
                "from the command zone, so have a way around that: the sims "
                "play on"
            )
        ]
    if any(map(_CAST_FROM_HAND.search, text.split("\n"))):
        return [
            Note(
                f"{card['name']} has an ability that works only if you cast "
                "it from your hand. Your commander is cast from the command "
                "zone, so you don't get that"
            )
        ]
    return []


def _about_itself(found: re.Match[str]) -> str:
    """Writes "whenever your commander" as the commander's own text would."""
    # It enters once, as you cast it.
    when = "When" if found[1] == "enters" else "Whenever"
    return f"{when} this creature"


def _once_cast(card: Card) -> Card:
    """Returns a commander without what only works from your hand or graveyard.

    It waits in the command zone and is cast from there, so Bebop, Warthog
    Warrior's swampcycling finds no Swamp, and you never discard Altanak, the
    Thrice-Called to get a land back. Myojin of Grim Betrayal has no counter to
    remove, as you didn't cast it from your hand. What it says of your
    commander is read as about itself.
    """

    def kept(text: str) -> str:
        never = [
            line
            for line in text.lower().split("\n")
            if _CAST_FROM_HAND.search(line)
        ]
        counters = [
            f"remove an? {found[1]} from"
            for line in never
            if (found := _COMES_WITH.search(line))
        ]
        return "\n".join(
            _ITSELF.sub(_about_itself, line)
            for line in text.split("\n")
            if line.lower() not in never
            and not any(re.match(each, line.lower()) for each in counters)
            and not _HELD.search(line.lower())
            and not _TO_CAST_IT.search(line.lower())
            and (
                not mana_sinks.ELSEWHERE.search(line.lower())
                # Commander ninjutsu works from there too.
                or "command zone" in line
            )
        )

    return card | {
        "oracle_text": kept(card["oracle_text"]),
        "faces": [
            face | {"oracle_text": kept(face["oracle_text"])}
            for face in card.get("faces") or []
        ],
    }


def cast_order(commander_cards: Iterable[Card]) -> list[Card]:
    """Puts commanders in the order the sims cast them: costlier first.

    At the same cost a commander comes before its Background. The first is
    cast at the deck's commander cost (curve.play's commander=), the second
    is cmdr_ability["partner"].
    """
    return sorted(
        commander_cards,
        key=lambda card: (
            -cardtext.least_mana(card),
            commanders.is_background(card),
        ),
    )


def _own_ability(
    card: Card, deck: cardtext.DeckCards | None
) -> tuple[Ability, list[Note]]:
    """Reads one of two commanders' own ability; a Background has none.

    A Background's text is what it gives your commander, which
    pair_ability reads as the commander's.
    """
    if commanders.is_background(card):
        return {}, []
    return card_ability(card, deck)


def as_answer(own: Ability | dict[str, object]) -> CommanderAbility:
    """Takes one commander's ability as the answer's own keys.

    An Ability is a CommanderAbility without the pair's keys, but mypy
    can't widen a TypedDict to one with more optional keys, so this says so
    once, here.
    """
    return cast(CommanderAbility, own)


def card_ability(
    card: Card, deck: cardtext.DeckCards | None
) -> tuple[Ability, list[Note]]:
    """Reads what one commander does once it's cast (see commander_ability).

    Returns:
        (its ability, the notes saying what was counted and what wasn't).
    """
    ability: Ability = {}
    found = _cast_from_there(card)
    card = _once_cast(card)
    kind = cardsort.classify_card(card)["kind"]
    name, text = card["name"], cardtext.text_of(card)
    free, unpaid = draw_needs.without_paid(card)
    if kind == "spell":
        # Blex, Vexing Pest draws nothing, but Search for Blex does.
        kind = _other_draw(card) or kind
    only_as = _only_as(card, kind)
    if kind in ("engine", "value") and unpaid["kind"] not in (
        "engine",
        "value",
    ):
        # Kenrith's "{4}{U}: Target player draws a card": the sims would
        # have to spend mana on it, so it isn't a free card a turn.
        # Denethor, Stone Seer pays once to be the monarch.
        costs = (
            "comes only after you pay mana"
            if draw_cards.crowns_you(text)
            else "costs mana each time"
        )
        found.append(
            Note(
                f"{name}'s draw {costs}, so it isn't counted",
                missed=True,
            )
        )
    elif kind in ("engine", "value"):
        counted = draw_needs.as_commander(free, deck)
        if counted.kind == "engine":
            ability["draws"] = 1
        elif counted.kind == "value":
            ability["cast_draw"] = counted.cards
        found.append(
            Note(
                f"{name} {counted.why}{only_as}",
                missed=counted.guess or bool(only_as),
            )
        )
    elif kind in cardsort.DRAW:
        # Gandalf, Goblins' Bane's Adventure, Flameshape.
        found.append(
            Note(
                f"{name} draws cards{only_as}{wording.UNPLAYED} (you'll run "
                "out of cards less often than they show)",
                missed=True,
            )
        )
    elif kind in cardsort.MANA_RAMP:
        taps = ramp_cards.tap_mana(text)
        # Mana that grows with the board (Helga's "X, where X is its
        # power") starts at 1.
        mana = 1 if taps.grows else max(1, taps.most)
        if kind == "sol":
            mana = sim_cards.CARDS[kind].adds
        ability["mana"] = ability.get("mana", 0) + mana
        found.append(
            Note(
                f"{name} adds {mana} mana each turn after it's cast"
                + (
                    " (it can make more as the game goes on)"
                    if taps.grows
                    else ""
                )
                + (f", but really only {taps.needs}" if taps.needs else "")
                + only_as,
                missed=bool(taps.needs or only_as),
            )
        )
    elif kind in cardsort.LAND_RAMP:
        found.append(
            Note(
                f"{name}'s land ramp isn't counted (the sims have no land "
                f"ramp for a commander)",
                missed=True,
            )
        )
    partner = partners.brought_by(card, deck)
    if partner:
        ability["cast_draw"] = ability.get("cast_draw", 0) + 1
        found.append(Note(f"{name} brings {partner} to your hand when cast"))
    note = _commander_note(card, kind)
    if note:
        found.append(Note(f"{name} {note}", missed=True))
    if free_cards.FROM_GRAVEYARD.search(text):
        found.append(
            Note(
                f"{name} {free_cards.CARDS_BACK} (your deck gets more done "
                "than they show)"
                if free_cards.back_into_play(text)
                else f"{name} {free_cards.CARDS_TO_HAND} (you'll run out of "
                "cards less often than they show)",
                missed=True,
            )
        )
    if free_cards.plays_free_cards(card):
        found.append(
            Note(
                f"{name} {free_cards.FREE_CARDS} (your deck gets more done "
                "than they show)",
                missed=True,
            )
        )
    said = " ".join(each.text for each in found)
    found += [
        Note(f"{name} {_shown(does, finds_it='find' in does)}", missed=True)
        for does in notes.also_gets(card, kind, said)
        if not _is_said(does, text)
    ]
    stopped = STOPS_YOU.search(text)
    if stopped:
        found.append(
            Note(
                f"{name} stops you from casting {stopped[1] or stopped[2]}, "
                "but the sims "
                "still cast them (your deck gets less done than they show, "
                "and cards like that help only before your commander is out)",
                missed=True,
            )
        )
    if LANDS_STAY_TAPPED.search(text):
        found.append(
            Note(
                f"{name} keeps your lands from untapping, but the sims untap "
                "them every turn (your deck gets less done than they show)",
                missed=True,
            )
        )
    sink = mana_sinks.mana_sink(card)
    if sink:
        found.append(
            Note(
                f"{name} has {sink}, which the sims never use. They count "
                "how often you'd have the mana for that, and the plan never "
                "cuts lands or ramp, but what you'd get for it isn't in the "
                "numbers",
                missed=True,
            )
        )
    discount = discounts.own_discount(card)
    if discount:
        # Witherbloom, the Balancer's affinity: often far less than 8.
        found.append(
            Note(
                f"{name} {discount}, which the sims don't play: they cast it "
                "at full cost, so it comes down later than in real games",
                missed=True,
            )
        )
    return ability, found


def _other_draw(card: Card) -> str:
    """Returns the kind of a commander's side that draws once, or "".

    A prepared spell has a note of its own (see notes.later_on).
    """
    if card.get("layout") == "prepare":
        return ""
    for half in cardtext.halves(card):
        kind: str = cardsort.classify_card(half)["kind"]
        if kind in cardsort.DRAW and kind not in ("engine", "value"):
            return kind
    return ""


def _only_as(card: Card, kind: str) -> str:
    """Says which side of a commander does what it counts for, or "".

    Gwen Stacy costs 2 and draws once. It's Ghost-Spider, her other side, who
    keeps drawing, and she costs 5.

    Args:
        card: The commander.
        kind: Its kind, which one of its sides has.
    """
    halves = cardtext.halves(card)
    kinds = [cardsort.classify_card(half)["kind"] for half in halves]
    if kind == "spell" or kind not in kinds or kinds[0] == kind:
        return ""
    side = kinds.index(kind)
    return (
        f", but only as {card['name'].split(' // ')[side]} "
        f"({cardtext.card_mana_value(halves[side])} mana)"
    )


# What a Background gives your commander: 'Commander creatures you own have
# "When this creature enters or leaves the battlefield, draw a card."'
GRANTED = re.compile(
    r"\bcommander creatures you own (?:get|have)\b[^\n]*", re.I
)


# Codie, Vociferous Codex and Nikya of the Old Ways, but not a spell's own "you
# can't cast this spell unless". Gaddock Teeg stops everyone.
STOPS_YOU = re.compile(
    r"^you can't cast (\w+ spells)\."
    r"|^(\w+ spells with mana value \d+ or greater) can't be cast\.",
    re.M,
)


# Hokori, Dust Drinker.
LANDS_STAY_TAPPED = re.compile(r"^lands don't untap during", re.M)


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


def pair_ability(
    main: Card, other: Card, deck: cardtext.DeckCards | None
) -> tuple[Ability, list[Note], list[str]]:
    """Reads what two commanders do only once both are out.

    A Background gives its abilities to your commander (Candlekeep Sage's
    card when it enters, Folk Hero's card a turn), read here as the
    commander's own. A partner that exiles cards the other lets you play
    (Pako's "whenever this attacks, exile the top card of each player's
    library", Haldan's "you may ... cast noncreature spells from among cards
    you exiled") draws a card each time.

    Returns:
        (the ability, the notes saying what was counted and what wasn't, the
        names of the commanders the notes are about: a gift's are about the
        Background).
    """
    for background, commander in ((other, main), (main, other)):
        # As it's printed: draw_needs reads types by their capitals.
        granted = GRANTED.search(background["oracle_text"])
        if commanders.is_background(background) and granted:
            gift = re.findall(r'"([^"]+)"', granted.group(0))
            card: Card = dict(
                commander,
                name=f"{background['name']} (given to {commander['name']})",
                oracle_text="\n".join(gift),
                card_faces=None,
                faces=None,
                keywords=[],
            )
            ability, found = card_ability(card, deck)
            return ability, found, [background["name"]] if found else []
    for exiler, player in ((main, other), (other, main)):
        exile_line = next(
            (
                line
                for line in cardtext.text_of(exiler).split("\n")
                if EXILES_TOP.search(line)
            ),
            "",
        )
        if exile_line and PLAYS_EXILED.search(cardtext.text_of(player)):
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
                [exiler["name"], player["name"]],
            )
    return {}, [], []


def _commander_note(card: Card, kind: str) -> str:
    """Says what a commander does that the sims don't play, or "".

    The Ur-Dragon's eminence makes your spells cheaper; Vivi Ornitier and
    Kinnan make mana the sims have no card for.
    """
    text = cardtext.text_of(card)
    found = finds.finds_card(card, kind)
    if discounts.makes_cheaper(text):
        # The Fifteenth Doctor finds artifacts too.
        and_finds = (
            f", and {found.removesuffix(wording.UNPLAYED)}" if found else ""
        )
        return (
            f"makes your spells cheaper{and_finds}{wording.UNPLAYED} (your "
            "deck is faster than they show)"
        )
    does = notes.gets_besides(card, kind)
    if does == free_cards.FREE_CARDS or (
        does
        in (
            free_cards.CARDS_BACK,
            free_cards.CARDS_TO_HAND,
            extra_cards.GRAVEYARD_CARDS,
        )
        and free_cards.FROM_GRAVEYARD.search(text)
    ):
        # card_ability says that already, but not what it finds.
        does = found
    else:
        # Or what it does at a later stage, or once it turns over.
        does = notes.gets_cards(card, kind) or notes.later_on(card, kind).does
    return _shown(does, finds_it=bool(found)) if does else ""


def _is_said(does: str, text: str) -> bool:
    """Tells whether a commander's notes say this in words of their own.

    Args:
        does: What one of its abilities does, as a card in the deck says it.
        text: The commander's text.
    """
    if does.startswith(extra_mana.CHEAPER_SPELLS):
        return discounts.makes_cheaper(text)
    return (
        bool(free_cards.FROM_GRAVEYARD.search(text))
        and "from your graveyard" in does
        and "lands" not in does
    )


def _shown(does: str, finds_it: bool) -> str:
    """Says what a commander does, and how that changes what the sims show.

    Args:
        does: What it does.
        finds_it: Whether that's finding you a card.
    """
    # Some of the words say already that it's the sims that don't play it.
    who = "" if "the sims" in does else ", which the sims don't play"
    # A card in hand (General Tazri's Ally) is no mana.
    shows = (
        "you'll run out of cards less often than they show"
        if finds_it
        else "your deck is faster than they show"
    )
    return f"{does}{who} ({shows})"
