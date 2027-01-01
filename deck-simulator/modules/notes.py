"""Names what a card does that the sims don't play.

The sims have no card for rituals, Treasure, cost reducers, lands that make
two or more mana, extra land drops, extra turns, cards back from the
graveyard, cards put into play for free, or spells that lower their own cost,
and they charge all land ramp and card draw the same few prices. not_modeled
says what a card does and what it's played as instead, shown next to the card
in decklist.html and the report, so you know where your deck is faster than the
sims show, or slower (Note.too_cheap says which).

Typical use:

    note = notes.not_modeled(card, kind)
    note.text        # "" if the sims play it as it works
"""

import re
from collections.abc import Callable, Iterator
from typing import NamedTuple

from modules import (
    cardsort,
    cardtext,
    discounts,
    draw_cards,
    draw_waits,
    extra_cards,
    extra_mana,
    finds,
    free_cards,
    land_cards,
    luck,
    mana_sinks,
    ramp_cards,
    scryfall,
    sim_cards,
    stages,
    wording,
)

Card = scryfall.Card


class Note(NamedTuple):
    """What a card does that the sims don't play.

    Attributes:
        does: What it does: "makes Treasure", "costs 8". "" if the sims play
            the card as it works.
        played_as: What they play it as instead: "a plain spell".
        too_cheap: Whether they make it better than it is: it costs more than
            they charge, or its mana needs something first. Every other note
            is about something they leave out.
    """

    does: str = ""
    played_as: str = ""
    too_cheap: bool = False

    @property
    def text(self) -> str:
        """Says it all, or "": "makes Treasure, played as a plain spell"."""
        return f"{self.does}, played as {self.played_as}" if self.does else ""


def not_modeled(card: Card, kind: str) -> Note:
    """Says why the sims can't play a card the way it works.

    Args:
        card: The card.
        kind: Its kind, from classify_card or an override.
    """
    note = _on_time(card, kind)
    if not note.does:
        note = later_on(card, kind)
    elif needs := _needs(card, kind, note):
        note = note._replace(does=_but_only(note.does, needs))
    for more in also_gets(card, kind, note.does):
        # A rock's other use counts for more than what it costs.
        note = Note(_both(note.does, more), note.played_as or _played_as(kind))
    note = _with_price(note, card, kind)
    if turns := cardtext.turns_late(card):
        late = f"comes {wording.plural(turns, 'turn')} after you pay for it"
        note = _with_catch(note, kind, late, _played_as(kind))
    if life := cardtext.life_paid(card):
        note = _with_catch(
            note, kind, f"takes {life} life for part of its cost", LIFE_IS_FREE
        )
    return note


# An ability that goes on from another one: "choose a card at random exiled with
# this enchantment and put it onto the battlefield" (Omenpath Journey), "you
# may put that card onto the battlefield instead" (Caravan Vigil). Alone, it
# says too little to tell what it does.
_GOES_ON_FROM = re.compile(
    r"\bexiled with\b|\byou may cast the exiled card\b"
    r"|\binstead (?:of putting it into your hand|search)\b",
    re.I,
)


# A sentence that points back to one before it: "Put that card onto the
# battlefield", "If it's a land card, put it ...". One that names its own card
# first doesn't: "search your library for an artifact card, put it ...". "If
# you don't put the card onto the battlefield" (Risen Reef) does, and so do "the
# copies" (Bloodthirsty Adversary) and "both cards" (Sword of Hearth and Home).
_POINTS_BACK = re.compile(
    r"^(?:(?!\bcards?\b)[^\n])*"
    r"\b(?:it|them|they|those|that|among|exiled|both|copies)\b"
    r"|^if you (?:don't|didn't)\b",
    re.I,
)


def _read_alone(text: str) -> Iterator[tuple[str, bool]]:
    """Splits rules text into what can be read on its own.

    Yields:
        (an ability, True), then each of its sentences that stands on its own,
        with False: The Belligerent makes Treasure in one, and plays cards
        from the top of your library in the next.
    """
    for ability in cardtext.abilities(cardtext.without_unreachable(text)):
        yield ability, True
        plain = cardtext.without_reminders(ability)
        # A sentence alone wouldn't say that it costs a lot of mana (Kinnan).
        if mana_sinks.sinks(plain.lower()):
            continue
        sentences = [part.strip() for part in _SENTENCE.findall(plain)]
        for sentence in sentences if len(sentences) > 1 else []:
            if not _POINTS_BACK.search(sentence):
                yield sentence, False


def also_gets(card: Card, kind: str, said: str) -> list[str]:
    """Names what else a card gets you, past the first thing its note says.

    Each ability is read on its own, and so is each sentence that can be:
    Ruthless Technomancer makes Treasure in one, and brings a creature back in
    the next.

    Args:
        card: The card.
        kind: The kind the sims play it as.
        said: What's said about it already.

    Returns:
        What each of them does, and when if it needs something. Nothing for a
        plain spell that gets you nothing as a whole: another of its lines
        says why (Wormfang Manta skips the turn it gives you).
    """
    face = cardtext.playable_face(card)
    start = str(face["oracle_text"])
    if kind == "spell" and not gets_cards(card, kind):
        start = ""
    front_type = cardtext.front_face(card)["type_line"]
    parts = [_Part("", start, front_type), *_comes_later(card, kind)]
    more: list[str] = []
    for when, ability, whole, type_line in [
        (part.when, ability, whole, part.type_line)
        for part in parts
        for ability, whole in _read_alone(part.text)
    ]:
        if _GOES_ON_FROM.search(cardtext.without_reminders(ability)):
            continue
        alone: Card = face | {
            "oracle_text": ability,
            "type_line": type_line,
            "faces": [],
            "layout": "normal",
        }
        # A rock's ability is read as if it weren't one: its mana is known.
        does = gets_cards(alone, "spell" if kind in cardsort.RAMP else kind)
        # From the start, a card that draws is sorted as one. A sentence alone
        # may only loot: "You may draw a card. If you do, discard a card".
        if not whole:
            pass
        elif when and kind == "spell" and not does and _draws(alone):
            does = DRAWS
        # Llanowar Visionary is played for her mana alone.
        elif kind in cardsort.MANA_RAMP and not does and _draws(alone):
            does = DRAWS_TOO
        if not does or _is_said(does, kind, [said, *more]):
            continue
        needs = when or _needs(alone, "spell", Note(does))
        more.append(_but_only(does, needs) if needs else does)
    return more


def _draws(card: Card) -> bool:
    """Tells whether a card, or a part of one, would count as card draw."""
    return cardsort.classify_card(card)["kind"] in cardsort.DRAW


class _Part(NamedTuple):
    """A part of a card that works from the start, or only later.

    Attributes:
        when: When it works: "at level 2". "" from the start.
        text: What it does then.
        type_line: What the card is then.
    """

    when: str
    text: str
    type_line: str


def _comes_later(card: Card, kind: str) -> list[_Part]:
    """Returns what a card does at later stages, prepared or turned over."""
    front = cardtext.front_face(card)
    only_front = card.get("layout") in cardtext.FRONT_FACE_ONLY
    _, later = stages.split((front if only_front else card)["oracle_text"])
    parts = [_Part(*stage, front["type_line"]) for stage in later]
    if card.get("layout") == "prepare":
        half = cardtext.halves(card)[-1]
        parts.append(_Part(_PREPARED, half["oracle_text"], half["type_line"]))
    if back := _turned_over(card, kind):
        parts.append(_Part(_OTHER_SIDE, back["oracle_text"], back["type_line"]))
    return parts


# When a card does what its other half says, said like a stage.
_PREPARED = "once it's prepared"
_OTHER_SIDE = "on its other side"
# What's said of a card that draws only then.
DRAWS = f"draws cards{wording.UNPLAYED}"


def _turned_over(card: Card, kind: str) -> Card | None:
    """Returns what a card turns into that its note can tell of, or None."""
    back = cardtext.back_side(card)
    # One that turns into a land says so already (see _becomes_land), and a
    # land takes a lot of mana to turn over (Balamb Garden).
    if not back or kind == "land" or "Land" in back["type_line"]:
        return None
    return back


def _is_said(does: str, kind: str, said: list[str]) -> bool:
    """Tells whether a note says what an ability does already.

    Args:
        does: What the ability does.
        kind: The kind the sims play its card as.
        said: What's said about the card already.
    """
    if any(does.removesuffix(wording.UNPLAYED) in each for each in said):
        return True
    # Growth Spiral's extra land is the one it's played as.
    if kind in cardsort.LAND_RAMP and re.search(r"\bfinds?\b|\blands\b", does):
        return True
    # One way to make mana is enough to say, and a rock's is played.
    return "mana" in does and (
        kind in cardsort.RAMP or any("mana" in each for each in said)
    )


def _but_only(does: str, when: str) -> str:
    """Adds when a card does something: "makes Treasure, but only if ..."."""
    if does.endswith(wording.UNPLAYED):
        plain = does.removesuffix(wording.UNPLAYED)
        return f"{plain}, but only {when}{wording.UNPLAYED}"
    return f"{does}, but only {when}"


# A sentence, with what's said after it about when you can use it, and with the
# space or line break that follows. What goes on from it is part of it: "if
# you've committed a crime this turn, you may sacrifice this creature. If you
# do, search your library" (Servant of the Stinger), "if you cast it, each
# player sacrifices ... Then each player returns" (Bringer of the Last Gift),
# "Copy it. You may cast the copy" (Roving Actuator).
_GOES_ON = (
    r"(?:Activate|(?:If|When) you do|Then(?! if)|Copy it|You may cast the copy)"
)
_SENTENCE = re.compile(rf"[^\n]+?(?:(?<=\.)[^\S\n]+(?!{_GOES_ON}\b)|\n|$)")


def _needs(card: Card, kind: str, note: Note) -> str:
    """Returns the condition for what a card's note says it does, or "".

    It's found by leaving out the sentences that state one: if the card still
    does the same without them, it needs none.

    Args:
        card: The card.
        kind: The kind the sims play it as.
        note: What _on_time says about it.
    """
    if " only " in note.does or "luck" in note.does:
        return ""
    # What card draw costs, it always costs.
    if kind in cardsort.DRAW and note.too_cheap:
        return ""
    # On its own, so the text left out isn't read again from its faces.
    alone: Card = cardtext.playable_face(card) | {"faces": []}
    text = cardtext.without_reminders(str(alone["oracle_text"]))
    # What it finds is said first, and the condition is for the rest.
    rest = gets_besides(card, kind)

    def does(card: Card) -> str:
        """Returns what the condition would be for."""
        return gets_besides(card, kind) if rest else _on_time(card, kind).does

    parts = _SENTENCE.findall(text)
    conditions = [stages.condition(part.strip()) for part in parts]
    for kept in [None, *(i for i, needs in enumerate(conditions) if needs)]:
        # In their places: "look at the top four cards of your library" comes
        # before "from among them" (Star Charter).
        with_it = alone | {
            "oracle_text": "".join(
                # A line left out still ends where it did.
                part
                if i == kept or not conditions[i]
                else "\n" * part.endswith("\n")
                for i, part in enumerate(parts)
            ).strip()
        }
        if does(with_it) == (rest or note.does):
            return "" if kept is None else conditions[kept]
    return ""


def later_on(card: Card, kind: str) -> Note:
    """Says what more a card does once it reaches a stage (see stages).

    So does a creature whose spell waits until it's prepared: Tam, Observant
    Sequencer draws a card for each land you play. And a card that turns over:
    Brigid, Doun's Mind makes mana, on the back of Brigid, Clachan's Heart.

    Args:
        card: The card, which does nothing from the start that isn't played.
        kind: The kind the sims play it as.
    """
    if card.get("layout") == "prepare" and kind == "spell":
        prepared = cardtext.halves(card)[-1]
        # One that enters prepared is counted as its spell.
        if _draws(prepared):
            return Note(_but_only(DRAWS, _PREPARED), _played_as(kind))
    start, later = stages.split(card["oracle_text"])
    # A deck that can't feed its draw has it as a plain spell (Caretaker's
    # Talent, with no tokens): that's no news of a later stage.
    draws_first = _draws(card)
    from_the_start = _on_time(card, kind)
    for stage in later:
        then = card | {"oracle_text": f"{start}\n{stage.text}"}
        note = _on_time(then, kind)
        draws = _draws(then)
        new = note != from_the_start
        if kind == "spell" and draws and not draws_first:
            # Hearthhull, the Worldseed plays another land then, too.
            does = _both(DRAWS, note.does * new)
            note, new = Note(does, _played_as(kind)), True
        if note.does and new:
            return note._replace(does=_but_only(note.does, stage.when))
    return _on_other_side(card, kind)


def _on_other_side(card: Card, kind: str) -> Note:
    """Says what a card does once it turns over that the sims don't play.

    Args:
        card: The card, whose front does nothing that isn't played.
        kind: The kind the sims play it as.
    """
    back = _turned_over(card, kind)
    if not back:
        return Note()
    does = gets_cards(back, "spell")
    if not does and kind == "spell" and _draws(back):
        does = DRAWS
    if not does:
        return Note()
    return Note(_but_only(does, _OTHER_SIDE), _played_as(kind))


# What the sims play a card with Phyrexian mana as: they don't count life.
LIFE_IS_FREE = "if the life were free"


def _with_catch(note: Note, kind: str, catch: str, played_as: str) -> Note:
    """Adds something that makes a card worse than the sims play it.

    Args:
        note: What's said about the card already, if anything.
        kind: The kind the sims play it as.
        catch: What makes it worse.
        played_as: What they play it as, if nothing is said about that yet.
    """
    return Note(
        f"{note.does}, and {catch}" if note.does else catch,
        note.played_as or played_as,
        # What a spell leaves out still makes your deck faster.
        too_cheap=kind != "spell" or not note.does,
    )


def _with_price(note: Note, card: Card, kind: str) -> Note:
    """Adds a card's price to a note on what else it does, if it matters.

    That's how it can cost less (Cavern-Hoard Dragon, which also makes
    Treasure), or what card draw costs if the sims charge less. What a card
    does besides drawing still counts for more, so it stays with the cards
    that make your deck faster. Not added to a discount, which says already
    that the cost isn't the whole story.

    Args:
        note: What's said about the card already.
        card: The card.
        kind: The kind the sims play it as.
    """
    if not gets_cards(card, kind):
        return note
    if kind in cardsort.DRAW:
        price = _draw_note(card, kind)
    else:
        price = Note(discounts.for_less(card), note.played_as)
    if not price.does:
        return note
    return note._replace(
        does=f"{note.does}, and {price.does}", played_as=price.played_as
    )


def _played_as(kind: str) -> str:
    """Says what the sims play a card of this kind as."""
    return (
        "a plain spell" if kind == "spell" else sim_cards.CARDS[kind].played_as
    )


def _on_time(card: Card, kind: str) -> Note:
    """Says the same for a card that comes as soon as you pay for it."""
    if kind == "land":
        return _land_note(card)
    if kind in cardsort.RAMP:
        note = _ramp_note(card, kind)
        if not (draws := left_out(card, kind)):
            return note
        # What it draws counts for more than what it costs.
        return Note(
            f"{note.does}, and {draws}" if note.does else draws,
            _played_as(kind),
        )
    price = _draw_note(card, kind) if kind in cardsort.DRAW else Note()
    does = gets_cards(card, kind) or discounts.lowered_price(card, kind)
    # A land that comes late, if at all, matters least.
    if not does and not price.does:
        does = _becomes_land(card)
    if not does:
        return price
    return Note(does, "a plain spell" if kind == "spell" else "card draw only")


def gets_cards(card: Card, kind: str) -> str:
    """Names what a card gets you that the sims don't, or "".

    What it finds you comes first, so a condition said at the end is only for
    the rest: "finds you a card, and can get cards into play for free, but
    only if this spell was bargained" (Beseech the Mirror).
    """
    found = finds.finds_card(card, kind)
    more = gets_besides(card, kind)
    # These say already that it's a land it finds.
    if more.startswith((extra_mana.LANDCYCLES, extra_mana.FINDS_LANDS)):
        return more
    return _both(found, more)


def _both(first: str, second: str) -> str:
    """Joins two things a card does, either of which may be ""."""
    if not first or not second:
        return first or second
    if (
        first.startswith(finds.SURE)
        and second.startswith(finds.SURE)
        and ", but only " not in first + second
    ):
        second = second.removeprefix(finds.SURE)
        return f"{first.removesuffix(wording.UNPLAYED)} or {second}"
    # That the sims don't play them is said once: at the end, or already with
    # "makes mana in a way the sims don't play" (Elven Chorus).
    first = first.removesuffix(wording.UNPLAYED)
    if "the sims don't" in first:
        second = wording.without_unplayed(second)
    return f"{first}, and {second}"


def gets_besides(card: Card, kind: str) -> str:
    """Names what a card gets you other than a card it finds, or ""."""
    # Time Spiral untaps your lands, and has you draw a new hand.
    does = _both(left_out(card, kind), extra_cards.new_hand(card, kind))
    return does or (_becomes_land(card) if kind == "spell" else "")


def left_out(card: Card, kind: str) -> str:
    """Names the mana or cards a card gets you that the sims don't.

    Args:
        card: The card.
        kind: Its kind.

    Returns:
        What it does, such as "makes Treasure", or "". For ramp, only that it
        draws too: the sims do play its mana, and a land's.
    """
    if kind in cardsort.MANA_RAMP and _is_engine(card):
        return DRAWS_TOO
    if kind == "land" or kind in cardsort.RAMP:
        return ""
    text = cardtext.text_of(card)
    front_type = cardtext.front_face(card)["type_line"]
    does = _with_luck(text, lambda way: _gets_you(way, front_type))
    if not does and free_cards.plays_free_cards(card):
        does = free_cards.FREE_CARDS
    # It comes last: the mana depends on which rocks you have out.
    rocks = _with_luck(text, extra_mana.rock_mana)
    # Card draw is counted already, and its land comes in place of a card the
    # sims count (Risen Reef).
    back = _with_luck(text, free_cards.back_to_hand)
    if kind != "spell":
        return does or extra_cards.more_cards(text) or rocks or back
    does = (
        does
        or _with_luck(text, extra_mana.plays_found_land)
        or extra_cards.more_cards(text)
        or rocks
        or back
    )
    return _both(does, extra_cards.minus_draw(text))


def _is_engine(card: Card) -> bool:
    """Says whether a card would be a draw engine if it made no mana."""
    sort = draw_cards.sort_draw(
        draw_cards.draw_text(cardtext.text_of(card)),
        cardtext.front_face(card)["type_line"],
        cardtext.card_mana_value(card),
        {},
    )
    return sort is not None and sort["kind"] == "engine"


# Mana that also draws (Helga, Skittish Seer), some for a price (Magnifying
# Glass).
DRAWS_TOO = f"can draw cards too{wording.UNPLAYED}"


# Starts a note about what a card does only when luck is with you.
SOMETIMES = "sometimes (by luck) "


def _with_luck(text: str, names: Callable[[str], str]) -> str:
    """Names what some rules text gets you, and says if that takes luck.

    Args:
        text: Rules text in lowercase.
        names: Names what a text gets you, or "".
    """
    does = names(text)
    if not does or all(names(way.text) for way in luck.outcomes(text)):
        return does
    return SOMETIMES + does


def _gets_you(text: str, front_type: str) -> str:
    """Names the mana or cards some rules text gets you, or ""."""
    return (
        extra_mana.one_shot_mana(text, front_type)
        or extra_mana.other_mana(text)
        or extra_mana.land_mana(text)
        or extra_mana.kept_mana(text)
        or free_cards.graveyard(text)
        or extra_cards.extra_turn(text)
    )


def _becomes_land(card: Card) -> str:
    """Says if a card that isn't a land can turn into one (Dowsing Dagger)."""
    if card.get("layout") not in cardtext.FRONT_FACE_ONLY:
        return ""
    if not any("Land" in face["type_line"] for face in card["faces"][1:]):
        return ""
    return "can turn into a land, which the sims don't play"


def _draw_note(card: Card, kind: str) -> Note:
    """Says when card draw costs more than the sims charge, or needs luck.

    A draw engine that needs luck is in a list of its own (draw_needs.guesses).
    """
    text = cardtext.text_of(card)
    if kind == "engine":
        when = draw_waits.pays_to_draw(
            text, "each time"
        ) or draw_waits.counts_up_to_draw(text)
    elif draw_cards.only_by_luck(text):
        when = "with luck"
    else:
        # Funnel-Web Recluse makes a Clue, but only if a creature died.
        needs = draw_waits.condition(
            card,
            lambda says: draw_cards.gets_you_cards(
                cardtext.spell_out(says.lower())
            ),
        )
        price = draw_waits.pays_to_draw(text, "more")
        when = ", and ".join(filter(None, [needs, price]))
    note = _price_note(card, kind)
    if when:
        return _only_when(note, kind, "draws", when)
    drawn = draw_cards.arrival_draw(draw_cards.draw_text(text))
    if kind != "value" or drawn < 2:
        return note
    # The sims' creature draws one: Mulldrifter's two are worth more.
    draws = f"draws {wording.count_word(drawn)}"
    return note._replace(
        does=f"{note.does} and {draws}" if note.does else draws,
        played_as=sim_cards.CARDS[kind].played_as,
    )


def _only_when(price: Note, kind: str, does: str, when: str) -> Note:
    """Adds to a card's price note that it works only some of the time.

    Args:
        price: Its price note.
        kind: The kind the sims play it as.
        does: What it does then.
        when: When that is: "with luck", "if an opponent controls more lands
            than you". "" if it does that every time.
    """
    if not when:
        return price
    says = " and ".join(filter(None, [price.does, f"{does} only {when}"]))
    return Note(says, sim_cards.CARDS[kind].played_as, too_cheap=True)


def _price_note(card: Card, kind: str) -> Note:
    """Says when a card costs more than the sims charge for it.

    Archon of Cruelty costs 8, but every draw engine is a 3-mana card to
    them. The Great Henge costs up to 9, and seldom that much.

    Args:
        card: The card.
        kind: The kind they play it as.
    """
    sim_card = sim_cards.CARDS[kind]
    cost = _cost_as(card, kind)
    if cost <= sim_card.cost:
        return Note()
    most = (
        "up to "
        if discounts.own_discount(card).startswith(discounts.COSTS_LESS)
        else ""
    )
    return Note(f"costs {most}{cost}", sim_card.played_as, too_cheap=True)


def _cost_as(card: Card, kind: str) -> int:
    """Returns what a card costs as the kind the sims play it as.

    That's the cost of the half that is one: 3 for Fertile Footsteps, which
    finds a land, not the 7 of Beanstalk Giant on the same card, and 5 for
    Ghost-Spider, who keeps drawing, not the 2 of Gwen Stacy. For a Spree card
    that's its choice that does it: 4 for Metamorphic Blast's two cards. A
    prepare card's spell can't be cast without its creature, so you pay for
    both: 5 for Landscape Painter's two cards.
    """
    halves = cardtext.halves(card) or cardtext.spree_choices(card)
    costs = [
        cardtext.card_mana_value(half)
        for half in halves
        if cardsort.classify_card(half)["kind"] == kind
    ]
    cost = min(costs, default=cardtext.card_mana_value(card))
    if card.get("layout") != "prepare" or not halves:
        return cost
    creature, spell = halves
    alone = cardsort.classify_card(creature)["kind"] == kind
    paid = cardtext.card_mana_value(creature)
    return paid if alone else paid + cardtext.card_mana_value(spell)


# A land that costs you a land to play: the Lairs' "When this land enters,
# sacrifice it unless you return a non-Lair land you control to its owner's
# hand", Heart of Yavimaya's "If this land would enter, sacrifice a Forest
# instead". (A bounce land's two mana pays for the land it returns.)
COSTS_A_LAND = re.compile(
    r"\bwhen this land enters, [^.]*\breturn [^.]*\blands? you control to"
    r"|\bif this land would enter, sacrifice\b"
)


def _land_note(card: Card) -> Note:
    """Says how a land differs from the 1 untapped mana the sims give it.

    It makes more mana, or none until it has what it needs (Temple of the
    False God, Skycloud Expanse), takes back a land you have, plays a card
    for free (Spinerock Knoll), has others enter untapped (Gond Gate), plays
    another from your hand (Terrain Generator), brings a card back (Emeria, the
    Sky Ruin), or finds a land only for mana (Bant Panorama's "{1}, {T},
    Sacrifice this land: Search your library", Thawing Glaciers), which
    free_land_search doesn't count as a fetch.
    """
    text = cardtext.text_of(card)
    mana = ramp_cards.tap_mana(text)
    if mana.grows:
        return Note("land that makes more mana as the game goes on", "1 mana")
    if waits_for := ramp_cards.mana_waits_for(text):
        return Note(
            "land that makes mana, but only "
            + cardtext.as_printed(waits_for, card),
            "1 mana from the start",
            too_cheap=True,
        )
    if max(mana.most, mana.for_few) >= 2:
        return Note("land that makes 2 or more mana", "1 mana")
    if COSTS_A_LAND.search(text):
        return Note(
            "land that takes one of your lands back as it enters",
            "a land of its own",
        )
    if (
        cardtext.LAND_SEARCH.search(text)
        and "onto the battlefield" in text
        and not land_cards.free_land_search(text)
        # Field of Ruin finds everyone one.
    ) or extra_mana.EVERYONE_FINDS_LANDS.search(text):
        return Note(
            "land that finds another land for mana", "a land that doesn't fetch"
        )
    if extra_mana.LAND_FROM_HAND.search(text):
        return Note(f"land that {extra_mana.EXTRA_LANDS}", "a plain land")
    if free_cards.plays_free_cards(card):
        return Note(free_cards.FREE_CARDS, "a plain land")
    if extra_mana.UNTAPS_LANDS.search(text):
        return Note(
            f"land that has others enter untapped{wording.UNPLAYED}",
            "a plain land",
        )
    if back := free_cards.graveyard(text) or free_cards.back_to_hand(text):
        return Note(f"land that {back}", "a plain land")
    return Note()


def _ramp_note(card: Card, kind: str) -> Note:
    """Says how a ramp card differs from the sims' version.

    Land ramp only by its price. Explosive Vegetation puts both its lands into
    play and the sims' Cultivate only one, but it's still the slower card: by
    turn 8 it lets you spend less mana, for the turn it comes later.

    A card with multikicker (Everflowing Chalice, whose cost and mana grow
    together) is played as it works.
    """
    text = cardtext.text_of(card)
    if kind in cardsort.LAND_RAMP:
        lands = [
            "onto the battlefield" in way.text for way in luck.outcomes(text)
        ]
        sure = all(lands) or not any(lands)
        return _only_when(
            _price_note(card, kind),
            kind,
            "puts a land into play",
            draw_waits.condition(
                card, lambda says: "onto the battlefield" in says
            )
            if sure
            else "with luck",
        )
    if "multikicker" in text:
        return Note()
    sim_card = sim_cards.CARDS[kind]
    mana = ramp_cards.tap_mana(text)
    if mana.grows:
        return Note("makes more mana as the game goes on", sim_card.played_as)
    cost, adds = _cost_as(card, kind), max(mana.most, 1)
    if (cost, adds) == (sim_card.cost, sim_card.adds) and not mana.needs:
        return Note()
    return Note(
        f"costs {cost} and adds {adds}"
        + (
            f", but only {cardtext.as_printed(mana.needs, card)}"
            if mana.needs
            else ""
        ),
        sim_card.played_as,
        too_cheap=cost >= sim_card.cost and adds <= sim_card.adds,
    )
