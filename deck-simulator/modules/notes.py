"""Names what a card does that the sims don't play.

The sims have no card for rituals, Treasure, cost reducers, lands that make
two or more mana, extra land drops, cards back from the graveyard, cards put
into play for free, or spells that lower their own cost, and they
charge all land ramp and card draw the same few prices. not_modeled says what a
card does and what it's played as instead, shown next to the card in
decklist.html and the report, so you know where your deck is faster than the
sims show, or slower (Note.too_cheap says which).

Typical use:

    note = notes.not_modeled(card, kind)
    note.text        # "" if the sims play it as it works
"""

import re
from collections.abc import Callable
from typing import NamedTuple

from modules import (
    cardsort,
    cardtext,
    deckbuilding,
    draw_cards,
    keywords,
    land_cards,
    luck,
    ramp_cards,
    scryfall,
    sim_cards,
    stages,
    wording,
)

Card = scryfall.Card


# Mana the sims have no card for. They play these as what classify_card
# says (a plain spell, or a land that makes one mana), so a deck full of them
# is faster in real games than the sims show.
COST_REDUCER = re.compile(
    r"\bspells?\b[^.]*\bcosts? (?:\{[^}]+\})+ less to cast"
)


# A sentence about what the card itself costs, not other spells.
OWN_COST = re.compile(r"^\s*this\b|\bthis spell costs\b")


# Tokens someone else gets: "Its controller creates two Treasure tokens" (An
# Offer You Can't Refuse), "Target opponent creates". Not "that player", who
# can be you.
THEIR_TOKENS = re.compile(
    r"\b(?:its controller|opponent) (?:may )?"
    r"creates? [^.\n]*"
)


TREASURE = re.compile(r"\bcreates? [^.]*\btreasure tokens?\b")


MANA_TOKENS = re.compile(
    r"\bcreates? [^.]*"
    rf"\b({keywords.one_of(keywords.Does.MANA_TOKEN)}) tokens?\b"
)


LANDER = re.compile(r"\bcreate \w+ lander tokens?")


LANDCYCLING = re.compile(
    r"\b(?:basic )?(?:land|plains|island|swamp|mountain|forest|desert)"
    r"cycling\b"
)


ONE_SHOT_TYPES = ("Instant", "Sorcery")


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
        note = _at_a_stage(card, kind)
    elif needs := _needs(card, kind, note):
        note = note._replace(does=_but_only(note.does, needs))
    note = _with_price(note, card, kind)
    if turns := cardtext.turns_late(card):
        late = f"comes {wording.plural(turns, 'turn')} after you pay for it"
        note = _with_catch(note, kind, late, _played_as(kind))
    if life := cardtext.life_paid(card):
        note = _with_catch(
            note, kind, f"takes {life} life for part of its cost", LIFE_IS_FREE
        )
    return note


def _but_only(does: str, when: str) -> str:
    """Adds when a card does something: "makes Treasure, but only if ..."."""
    if does.endswith(UNPLAYED):
        return f"{does.removesuffix(UNPLAYED)}, but only {when}{UNPLAYED}"
    return f"{does}, but only {when}"


# A sentence, with what's said after it about when you can use it.
_SENTENCE_END = re.compile(r"(?<=\.)\s+(?!Activate\b)|\n")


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

    parts = _SENTENCE_END.split(text)
    sure = [part for part in parts if not stages.condition(part)]
    for part in ["", *parts]:
        needs = stages.condition(part)
        if part and not needs:
            continue
        with_it = alone | {"oracle_text": "\n".join([*sure, part])}
        if does(with_it) == (rest or note.does):
            return needs
    return ""


def _at_a_stage(card: Card, kind: str) -> Note:
    """Says what more a card does once it reaches a stage (see stages).

    So does a creature whose spell waits until it's prepared: Tam, Observant
    Sequencer draws a card for each land you play.

    Args:
        card: The card, which does nothing from the start that isn't played.
        kind: The kind the sims play it as.
    """
    if card.get("layout") == "prepare" and kind == "spell":
        prepared = cardtext.halves(card)[-1]
        # One that enters prepared is counted as its spell.
        if cardsort.classify_card(prepared)["kind"] in cardsort.DRAW:
            does = _but_only(f"draws cards{UNPLAYED}", "once it's prepared")
            return Note(does, _played_as(kind))
    start, later = stages.split(card["oracle_text"])
    # A deck that can't feed its draw has it as a plain spell (Caretaker's
    # Talent, with no tokens): that's no news of a later stage.
    draws_first = cardsort.classify_card(card)["kind"] in cardsort.DRAW
    for stage in later:
        then = card | {"oracle_text": f"{start}\n{stage.text}"}
        note = _on_time(then, kind)
        draws = cardsort.classify_card(then)["kind"] in cardsort.DRAW
        if not note.does and kind == "spell" and draws and not draws_first:
            note = Note(f"draws cards{UNPLAYED}", _played_as(kind))
        if note.does:
            return note._replace(does=_but_only(note.does, stage.when))
    return Note()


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
        price = Note(_for_less(card), note.played_as)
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
    does = gets_cards(card, kind) or _discount(card, kind)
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
    found = finds_card(card, kind)
    more = gets_besides(card, kind)
    # These say already that it's a land it finds.
    if not found or more in (LANDCYCLES, FINDS_LANDS):
        return more
    return f"{found.removesuffix(UNPLAYED)}, and {more}" if more else found


def gets_besides(card: Card, kind: str) -> str:
    """Names what a card gets you other than a card it finds, or ""."""
    return (
        left_out(card, kind)
        or _new_hand(card, kind)
        or (_becomes_land(card) if kind == "spell" else "")
    )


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
    if not does and plays_free_cards(card):
        does = FREE_CARDS
    # Card draw is counted already, and its land comes in place of a card the
    # sims count (Risen Reef).
    if kind != "spell":
        return does or _more_cards(text)
    does = does or _with_luck(text, _plays_found_land) or _more_cards(text)
    draws = _minus_draw(text)
    if does and draws:
        # Said once, for both.
        return f"{does.removesuffix(UNPLAYED)}, and {draws}"
    return does or draws


def _is_engine(card: Card) -> bool:
    """Says whether a card would be a draw engine if it made no mana."""
    sort = draw_cards.sort_draw(
        draw_cards.draw_text(cardtext.text_of(card)),
        cardtext.front_face(card)["type_line"],
        cardtext.card_mana_value(card),
        {},
    )
    return sort is not None and sort["kind"] == "engine"


# Ends a note that would read as praise without it.
UNPLAYED = ", which the sims don't play"
# Mana that also draws (Helga, Skittish Seer), some for a price (Magnifying
# Glass).
DRAWS_TOO = f"can draw cards too{UNPLAYED}"


# Cards you play that someone else owns, from their library, hand or graveyard:
# "exile the top card of each opponent's library. Until end of turn, you may
# cast spells from among those exiled cards" (Stolen Strategy). What takes them
# and what lets you play them can be two abilities (Nightveil Specter).
THEIR_CARDS = (
    r"\b(?:(?:opponent's|opponents'|player's|players'|their|owner's) "
    r"(?:libraries|(?:library|hand|graveyard)s?)|each graveyard)\b"
)
STEALS = re.compile(
    # "You may look at and play those cards" (Outrageous Robbery).
    rf"{THEIR_CARDS}(?s:.)*\byou may (?:look at and )?(?:play|cast) "
    r"(?!this\b|the copy\b)"
    r"(?![^.]*\bcards? you own\b)"
    r"[^.]*\b(?:exiled?|those|them|it|that|the chosen)\b"
    # From "a graveyard" too (Havengul Lich).
    rf"|\byou may (?:play|cast) [^.]*(?:{THEIR_CARDS}|\bin a graveyard\b"
    r"|\bfrom a graveyard\b)"
    # Draugr Necromancer, and Hostage Taker, which takes one from play.
    r"|\byou may (?:play|cast) [^.]*\byour opponents own\b"
    r"|\bexile (?:all creatures|(?:another )?target (?:creature|artifact"
    r"|nonland permanent))\b[^\n]*\byou may (?:play|cast) that card "
    # Hurl Through Hell.
    r"(?:for as long as|and you may spend mana)\b"
)


# "You may play lands and cast spells from the top of your library" (Bolas's
# Citadel), "you may play the top card of your library" (The Lunar Whale), "you
# may cast an instant or sorcery spell from your graveyard" (Kess, Dissident
# Mage): cards you get without drawing them. Not a card that casts only itself
# again, or a second copy of a spell, which a Commander deck can't have
# (Harness the Storm).
PLAYS_FROM = re.compile(
    # Fblthp, Lost on the Range plots them, to cast later for nothing.
    r"\byou may (?:play|cast|plot) "
    r"(?:(?!this\b|it\b|[^.\n]*\bwith the same name as that spell\b)[^.]*"
    r"\bfrom (?:the top of |among cards in )?|the top card of )"
    r"your (library|graveyard)\b"
    # Grolnok, the Omnivore's milled cards, and Coram's in any graveyard.
    r"|\byou may (?:play|cast|play lands? and cast) [^.\n]*\bfrom among cards "
    r"(?:you own in exile|in graveyards)\b"
    # One card there, named first: Radiant Scrollwielder's "exile an instant or
    # sorcery card at random from your graveyard. You may cast it this turn",
    # Kaervek's "exile up to one target black card from your graveyard and
    # copy it. You may cast the copy". Not "this card", which casts only itself.
    r"|(?<!\bthis )\bcards?\b[^.\n]*\b(?:from|in) (?:your|a) graveyard\b"
    r"[^\n]*\byou may (?:play|cast) "
    r"(?:it|(?:that|the exiled) card|(?:any number of )?the cop(?:y|ies))\b"
)
# One ability exiles cards from your library, and another lets you play "cards
# exiled with this", some only if an opponent lost life (Theater of Horrors).
PLAYS_EXILED = re.compile(
    r"\bexile [^.\n]*\bof your library\b(?s:.)*"
    r"\byou may (?:play|cast|look at)\b[^.\n]*\bexiled with this\b"
    # Rona, Disciple of Gix says it the other way round.
    r"|\byou may (?:play|cast)\b[^.\n]*\bexiled with this\b(?s:.)*"
    r"\bexile [^.\n]*\bof your library\b"
)
# Each draw becomes two: "If you would draw a card except the first one you
# draw in each of your draw steps, draw two cards instead" (Teferi's Ageless
# Insight).
DRAWS_DOUBLE = re.compile(
    r"\b(?:if|the first time) you would draw [^.]*"
    r"\bdraw (?:two|three|four|twice|that many)\b"
    # Two cards to play this turn in place of one (Eruth, Tormented Prophet).
    r"|\bif you would draw a card, exile the top (?:two|three) cards of your "
    r"library instead\. you may play (?:those|them)\b"
)
# Lets you cast cards in your graveyard with a keyword: "each nonland card in
# your graveyard has escape" (Underworld Breach), "target instant or sorcery
# card in your graveyard gains flashback" (Snapcaster Mage), "each instant and
# sorcery card in your graveyard that's exactly two colors has jump-start"
# (Niv-Mizzet, Supreme).
CASTS_AGAIN = re.compile(
    r"\bcards? in your graveyard(?: that's [^.]*?)? (?:has|have|gains?) "
    # In quotes when it has a cost of its own (The Grim Captain's Locker).
    r'"?'
    rf"{keywords.one_of(keywords.Does.FROM_GRAVEYARD)}\b"
)
# Casts itself again for nothing. The rest is in reminder text, so the keyword
# is a line's all.
CASTS_ITSELF = re.compile(
    rf"^{keywords.one_of(keywords.Does.CASTS_ITSELF)}$", re.M
)


EXILED_CARDS = f"can play cards it exiles from your library{UNPLAYED}"
LIBRARY_CARDS = f"can play cards from the top of your library{UNPLAYED}"
GRAVEYARD_CARDS = f"can play cards from your graveyard{UNPLAYED}"


def _more_cards(text: str) -> str:
    """Names the cards some rules text gets you without drawing them, or ""."""
    if STEALS.search(text):
        return f"can play other players' cards{UNPLAYED}"
    if found := PLAYS_FROM.search(text):
        return LIBRARY_CARDS if found[1] == "library" else GRAVEYARD_CARDS
    if CASTS_AGAIN.search(text):
        return GRAVEYARD_CARDS
    if PLAYS_EXILED.search(text):
        return EXILED_CARDS
    if DRAWS_DOUBLE.search(text):
        return f"draws more each time you draw{UNPLAYED}"
    # Whispering Madness's new hand has a note of its own.
    if CASTS_ITSELF.search(text) and not draw_cards.trades_hand(text):
        return f"can be cast again for free{UNPLAYED}"
    return ""


# A planeswalker's ability that takes loyalty: "\u22122: Target player draws two
# cards" (Will Kenrith). One that adds some is a draw engine.
MINUS_ABILITY = re.compile(r"^\u2212\w+: (.*)", re.M)


# "Empower Jace 5" puts five loyalty on a Jace token, whose "−3: Draw a card"
# takes three. "Empower Jace 2" is enough only for a card that repeats it.
MAKES_JACE = re.compile(
    # "This" on a card that's a Jace too (Jace, Reality Sculptor).
    r"\bempower (?:jace|this) (?:x|[3-9])\b"
    r"|\bwhenever [^\n]*\bempower (?:jace|this) \d"
)


def _minus_draw(text: str) -> str:
    """Says if a planeswalker draws with a minus ability, or "".

    It's the card itself, or the Jace token it makes.
    """
    if MAKES_JACE.search(text):
        return f"makes a Jace that can draw cards{UNPLAYED}"
    if not any(map(draw_cards.gets_you_cards, MINUS_ABILITY.findall(text))):
        return ""
    return f"draws with a minus ability{UNPLAYED}"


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


# "You don't lose unspent green mana as steps and phases end" (Omnath, Locus of
# Mana), "If you would lose unspent mana, that mana becomes colorless instead"
# (Kruphix, God of Horizons). For one turn, it's no more to spend later (The
# Last Agni Kai).
KEEPS_MANA = re.compile(
    r"(?<!until end of turn, )\b(?:you|players) (?:don't|would) lose unspent\b"
)


def _kept_mana(text: str) -> str:
    """Names mana you can save up: the sims lose what a turn leaves unused."""
    if KEEPS_MANA.search(text):
        return "keeps the mana you don't spend, which the sims lose"
    return ""


def _gets_you(text: str, front_type: str) -> str:
    """Names the mana or cards some rules text gets you, or ""."""
    return (
        _one_shot_mana(text, front_type)
        or _other_mana(text)
        or _land_mana(text)
        or _kept_mana(text)
        or _graveyard(text)
    )


def _becomes_land(card: Card) -> str:
    """Says if a card that isn't a land can turn into one (Dowsing Dagger)."""
    if card.get("layout") not in cardtext.FRONT_FACE_ONLY:
        return ""
    if not any("Land" in face["type_line"] for face in card["faces"][1:]):
        return ""
    return "can turn into a land, which the sims don't play"


def _new_hand(card: Card, kind: str) -> str:
    """Says if a plain spell trades your hand for a new one, or ""."""
    if kind != "spell" or not draw_cards.trades_hand(cardtext.text_of(card)):
        return ""
    return f"throws away your hand to draw a new one{UNPLAYED}"


# "Look at the top four cards of your library. You may reveal an artifact card
# from among them and put it into your hand" (Casey Jones, Jury-Rig Justiciar):
# not card draw, since there may be none.
# "Mill five cards" looks through them too (Transwarp Hub), and so does looking
# at "that many cards from the top" (Garruk's Harbinger).
_LOOKS_THROUGH = (
    r"\b(?:(?:look at|reveal) the top [^.\n]*\bcards of your library"
    r"|(?:look at|reveal) that many cards from the top of your library"
    r"|mill (?:a card|(?:\w+|that many) cards)"
    # Sanar, Innovative First-Year.
    r"|reveal cards from the top of your library until you reveal x"
    r")\b[^\n]*?"
)
# "From among them", "from among the milled cards", "from among the cards
# milled this way" (Cache Grab), or just "milled this way" (Leyline Dowser).
_OF_THOSE = (
    r"(?:from among (?:them|(?:the|those)(?: milled| revealed)? cards"
    r"(?: (?:milled|revealed) this way)?)|(?:milled|revealed) this way)"
)
MAY_FIND_CARD = re.compile(
    rf"{_LOOKS_THROUGH}"
    # Terra, Magical Adept takes "up to one enchantment card".
    r"\b(?:reveal|put|choose) (?:up to )?"
    r"((?:an?|one) [^.\n]*?\bcard\b[^.\n]*?) "
    rf"{_OF_THOSE}\b"
    r"[^\n]*?\binto your hand\b"
    # To cast instead: Durnan of the Yawning Portal's "exile a creature card
    # from among them. ... you may cast it".
    rf"|{_LOOKS_THROUGH}"
    rf"\bexile (an? [^.\n]*?\bcard\b[^.\n]*?) {_OF_THOSE}\b"
    r"[^\n]*?\byou may (?:play|cast) (?:it|(?:that|the exiled) cards?)\b",
    re.I,
)
# The same for all of a kind, or as many as you like: Goblin Ringleader's "put
# all Goblin cards revealed this way into your hand", Lead the Stampede's
# "reveal any number of creature cards from among them".
MAY_FIND_SOME = re.compile(
    rf"{_LOOKS_THROUGH}"
    r"\b(?:reveal|put) (?:all|any number of|up to \w+) "
    # Rip, Spawn Hunter's have to have "different powers".
    r"([^.\n]*?\bcards)(?: of the chosen type| with different \w+)?"
    rf" {_OF_THOSE}\b"
    r"[^\n]*?\binto your hand\b",
    re.I,
)
# "Choose a card name. ... reveal cards from the top of your library until you
# reveal a card with the chosen name. Put that card into your hand" (Demonic
# Consultation): the card you want, as from Demonic Tutor.
FINDS_NAMED = re.compile(
    # Or a land, which is sure to come too (Hermit Druid).
    r"\buntil you reveal (?:(a (?:basic )?land card)"
    r"|(a card) with (?:the chosen|that) name)\b"
    r"[^\n]*?\bput that card into your hand\b",
    re.I,
)
# "Search your library for three cards and reveal them. Target opponent chooses
# one. Put that card into your hand" (Intuition, Gifts Ungiven).
THEY_PICK = re.compile(
    r"\bsearch your library for [^.\n]*\bcards\b[^\n]*?\bopponent chooses\b"
    r"[^\n]*?\binto your hand\b",
    re.I,
)


# "Search your library for an artifact card, reveal it, put it into your hand"
# (Fabricate). Not on top of your library (Mystical Tutor): that card comes in
# place of your next draw. Nor one "with the same name as that card" or "cards
# named Squadron Hawk": a Commander deck has one of each. A list has commas of
# its own: "a snow permanent card, a legendary card, or a Saga card" (Search
# for Glory). So can a name: "a card named Liliana, Death Wielder" (Liliana's
# Influence). Conflux finds one of each color, and shows them in a sentence of
# its own: "and a green card. Reveal those cards, put them into your hand".
SHOWN_AFTER = re.compile(
    r"\. reveal (?:those cards|that card), (?=put (?:them|it)\b)"
    # Demonic Bargain: "search your library for a card. Put that card into".
    r"|(?<=\bcard)\. (?=put that card into your hand\b)",
    re.I,
)
# What else it finds on a condition: Aang's Journey finds a basic land card,
# and a Shrine card only "if this spell was kicked", and Tithe a second Plains.
FINDS_INSTEAD = re.compile(
    r"\. if [^.\n]*, (?:instead|you may) search your library for [^.,\n]*"
    r"(?=\. reveal (?:those cards|that card),)",
    re.I,
)
FINDS_CARD = re.compile(
    # A Room "that doesn't have the same name as a Room you control" (Central
    # Elevator) is any other one.
    r"\bsearch your library for (?![^.\n]*"
    r"(?:(?<!\bdoesn't have the )\bsame name|\bcards named)\b)"
    r"((?:an?|up to \w+|two|three) [^.\n]*?\bcards?\b"
    r"(?:[^,.\n]* named [^.\n]*?(?=(?:,| and) (?:reveal|put)\b)|[^,.\n]*?)"
    r"(?:(?:,(?: (?:and/or|and|or))?| and) an? [^,.\n]*?\bcards?\b)*)"
    r"(?:,| and)"
    r"[^.\n]*?\bput (?:it|them|that card|those cards) into your hand\b",
    re.I,
)


# A card it sets aside first, or shows you: Beseech the Mirror's "for a card,
# exile it face down ... Put the exiled card into your hand", a Saga's "put a
# card exiled with this Saga into its owner's hand" (Roads Go Ever, Ever On)
# and Scholar of New Horizons' "for a Plains card and reveal it. ... put it
# into your hand".
FINDS_FIRST = re.compile(
    r"\bsearch your library for "
    r"((?:an?|up to \w+|any number of) [^.,\n]*?\bcards?\b)"
    r"(?:, exile (?:it|them)\b| and reveal (?:it|that card)\.)(?s:.)*?"
    r"\bput (?:it|the exiled card|a card [^.\n]*\bexiled with this[^.\n]*)"
    r" into (?:your|its owner's) hand\b",
    re.I,
)


# "Search your library for two cards. Put one into your hand and the other into
# your graveyard" (Final Parting), or one at random (Signal the Clans).
FINDS_ONE_OF = re.compile(
    r"\bsearch your library for (?:up to )?((?:two|three) [^.\n]*?\bcards)\b"
    r"(?: and reveal them)?\.[^\n]*?"
    r"\bput (?:one|that card) into your hand\b",
    re.I,
)


def in_short(does: str) -> str:
    """Returns the first thing a card's note says it does, to count alike.

    What it does comes first, then its price: "makes Treasure, and costs 4"
    (Big Score). "Finds you an instant card" and "may find you a land card" are
    both finding a card.

    Args:
        does: A Note's "does".
    """
    first, _, _ = does.partition(", and ")
    if re.match(r"(?:may )?finds? you\b", first):
        return f"finds you a card{UNPLAYED}"
    return first


# Finds a creature card like one of yours, which a Commander deck can't have
# two of (Doubling Chant). Clarion Ultimatum's "that permanent" can be a basic
# land.
FINDS_SAME_CREATURE = re.compile(
    r"\bsearch your library for a creature card with the same name as\b"
)


def _finds_itself(card: Card, found: str) -> bool:
    """Tells whether a card finds only copies of itself your deck can't have.

    Not Tiamat's "Dragon cards not named Tiamat".
    """
    return (
        f"card named {card['name']}" in found
        and deckbuilding.copies_allowed(card) == 1
    )


# "For each card type, you may put a card of that type" (Atraxa, Grand Unifier),
# "For each color pair, choose a card that's exactly those colors" (Niv-Mizzet
# Reborn), "For each of those colors, ... a card of that color" (Sanar).
_FOR_EACH = re.compile(
    # "Among other spells you've cast this turn": Hurkyl, Master Wizard.
    r"\bfor each (?:card |of those )?(type|color pair|color)s?\b[^,.\n]*,",
    re.I,
)
_OF_THAT = re.compile(r"\b(?:of that|that's exactly those) (?:type|color)s?$")


def _of_each(cards: str, text: str) -> str:
    """Says what "a card of that type" means, away from the rest of its text."""
    each = _FOR_EACH.search(text)
    return _OF_THAT.sub(f"of each {each[1]}", cards) if each else cards


def finds_card(card: Card, kind: str) -> str:
    """Says if a plain spell finds, or may find, another card, or ""."""
    if kind != "spell":
        return ""
    # As it's printed, for its capitals: "an Equipment card". What it finds at
    # a later stage, _at_a_stage reads (Cool but Rude).
    start, _ = stages.split(card["oracle_text"])
    # Cleave's brackets are only for its other cost: "a [basic land] card" (Dig
    # Up).
    start = re.sub(r"[\[\]]", "", start)
    text = SHOWN_AFTER.sub(
        ", reveal those cards, ",
        FINDS_INSTEAD.sub("", cardtext.library_only(start)),
    )
    for sentence in cardtext.sentences(text):
        found = FINDS_CARD.search(sentence)
        # With no opponents, Land Tax finds nothing in the sims either.
        if (
            found
            and "opponent" not in stages.condition(sentence)
            and not _finds_itself(card, found[1])
        ):
            return f"finds you {found[1]}{UNPLAYED}"
    if THEY_PICK.search(text):
        return f"finds you cards an opponent picks from{UNPLAYED}"
    if found := FINDS_ONE_OF.search(text):
        return f"finds you one of {found[1]}{UNPLAYED}"
    if found := FINDS_FIRST.search(text) or FINDS_NAMED.search(text):
        return f"finds you {next(filter(None, found.groups()))}{UNPLAYED}"
    if found := MAY_FIND_CARD.search(text) or MAY_FIND_SOME.search(text):
        cards = _of_each(next(filter(None, found.groups())), text)
        return f"may find you {cards}{UNPLAYED}"
    return ""


def _discount(card: Card, kind: str) -> str:
    """Says how a card can cost less than the sims pay for it, or "".

    They pay a plain spell's full cost. Card draw has one low price whatever
    it costs, so only a keyword takes off more than that.
    """
    discount = _for_less(card) if kind == "spell" else keyword_discount(card)
    return f"{discount}, which the sims don't play" if discount else ""


def _draw_note(card: Card, kind: str) -> Note:
    """Says when card draw costs more than the sims charge, or needs luck.

    A draw engine that needs luck is in a list of its own (draw_needs.guesses).
    """
    text = cardtext.text_of(card)
    if kind == "engine":
        when = pays_to_draw(text, "each time") or _counts_up_to_draw(text)
    elif draw_cards.only_by_luck(text):
        when = "with luck"
    else:
        when = _condition(
            card,
            lambda says: draw_cards.you_draw(cardtext.spell_out(says.lower())),
        ) or pays_to_draw(text, "more")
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


# "If it was a token, draw a card": what "it" is, the card says before that.
# Not "if you do", which is up to you.
# Or last: "Draw a card if that creature has a +1/+1 counter on it".
# Nor does the creature a spell is cast on always die: "When that creature dies
# this turn, you draw a card" (A Good Day to Die).
THEN_ONLY = re.compile(
    r"(?:^|, |\bdraw (?:a card|\w+ cards) )"
    rf"(if (?!you do\b|able\b)[^,.\n]*{stages.MORE_OF_A_LIST}"
    r"|when (?:that creature|it) dies (?:[^,.\n]* )?this turn)",
    re.I,
)


def _condition(card: Card, does: Callable[[str], bool]) -> str:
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
    # What a card does over several sentences is one only once it's spelled out:
    # Strongbox Raider's "if you attacked this turn, exile the top two cards of
    # your library. Choose one of them. ... you may play that card."
    printed = filter(does, cardtext.sentences(card["oracle_text"]))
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


def _counts_up_to_draw(text: str) -> str:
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
        Such as "for 4 mana each time", "after you pay 4 mana" or "for 3
        energy each time".
    """
    if energy := _energy_to_draw(text):
        return f"for {energy} energy {often}"

    def price(cost: str) -> int:
        """Returns the mana in an ability's cost."""
        symbols = "".join(MANA_SYMBOL.findall(cost)).upper()
        return cardtext.mana_to_pay(symbols)

    def for_clue(does: str) -> int:
        """Returns the mana a Clue takes, if that's the only draw here."""
        without = does.replace(keywords.CLUE, "")
        if without == does or draw_cards.gets_you_cards(without):
            return 0
        return price(keywords.CLUE)

    costs = []
    # What a die's table does is what the roll above it pays for (Arcane
    # Investigator).
    text = re.sub(rf"\n(?={cardtext.TABLE_ROW})", " ", text, flags=re.M)
    # A card's other half has a cost of its own (Stormshriek Feral).
    for ability in re.split(r"\n| // ", text):
        if not draw_cards.gets_you_cards(ability):
            continue
        paid = [
            (price(cost) + for_clue(effect), draw_cards.crowns_you(effect))
            for cost, effect in _paid_abilities(ability)
            if draw_cards.gets_you_cards(effect)
        ]
        if not paid and (clue := for_clue(ability)):
            paid = [(clue, False)]
        if not paid:
            return ""
        costs += paid
    # An {X} alone counts as 0: you choose how much.
    if not costs:
        return ""
    least, lasts = min(costs)
    if lasts:
        return f"after you pay {least or 'X'} mana"
    return f"for {least or 'X'} mana {often}"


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
    most = "up to " if own_discount(card).startswith(COSTS_LESS) else ""
    return Note(f"costs {most}{cost}", sim_card.played_as, too_cheap=True)


def _cost_as(card: Card, kind: str) -> int:
    """Returns what a card costs as the kind the sims play it as.

    That's the cost of the half that is one: 3 for Fertile Footsteps, which
    finds a land, not the 7 of Beanstalk Giant on the same card, and 5 for
    Ghost-Spider, who keeps drawing, not the 2 of Gwen Stacy. A prepare
    card's spell can't be cast without its creature.
    """
    halves = [] if card.get("layout") == "prepare" else cardtext.halves(card)
    costs = [
        cardtext.card_mana_value(half)
        for half in halves
        if cardsort.classify_card(half)["kind"] == kind
    ]
    return min(costs, default=cardtext.card_mana_value(card))


# A land that costs you a land to play: the Lairs' "When this land enters,
# sacrifice it unless you return a non-Lair land you control to its owner's
# hand", Heart of Yavimaya's "If this land would enter, sacrifice a Forest
# instead". (A bounce land's two mana pays for the land it returns.)
COSTS_A_LAND = re.compile(
    r"\bwhen this land enters, [^.]*\breturn [^.]*\blands? you control to"
    r"|\bif this land would enter, sacrifice\b"
)


# Amulet of Vigor, Spelunking, Gond Gate. Lands that enter tapped cost their
# mana that turn in the sims.
UNTAPS_LANDS = re.compile(
    r"\bwhenever a permanent you control enters tapped, untap it"
    r"|\b(?:(?:lands|gates) you control|other permanents) enter untapped"
)


def _land_note(card: Card) -> Note:
    """Says how a land differs from the 1 untapped mana the sims give it.

    It makes more mana, or none until it has what it needs (Temple of the
    False God, Skycloud Expanse), takes back a land you have, plays a card
    for free (Spinerock Knoll), has others enter untapped (Gond Gate), or
    finds a land only for mana (Bant Panorama's "{1}, {T}, Sacrifice this
    land: Search your library", Thawing Glaciers), which free_land_search
    doesn't count as a fetch.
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
    if mana.most >= 2:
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
    ):
        return Note(
            "land that finds another land for mana", "a land that doesn't fetch"
        )
    if plays_free_cards(card):
        return Note(FREE_CARDS, "a plain land")
    if UNTAPS_LANDS.search(text):
        return Note(
            f"land that has others enter untapped{UNPLAYED}", "a plain land"
        )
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
            _condition(card, lambda says: "onto the battlefield" in says)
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


LANDCYCLES = "can be cycled for a land"


def _one_shot_mana(text: str, front_type: str) -> str:
    """Names mana the sims can't spend: rituals, Treasure, cost reducers."""
    if any(
        word in front_type for word in ONE_SHOT_TYPES
    ) and cardtext.mana_made(text):
        return "makes one-shot mana (a ritual)"
    text = THEIR_TOKENS.sub("", text)
    if TREASURE.search(text):
        return "makes Treasure"
    if token := MANA_TOKENS.search(text):
        return f"makes {token[1].title()} tokens for mana"
    if LANDCYCLING.search(text):
        return LANDCYCLES
    if makes_cheaper(text):
        return "makes spells cheaper"
    return ""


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
        for sentence in cardtext.sentences(text)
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


def _for_less(card: Card) -> str:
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


# Lands from the graveyard: back onto the battlefield (Splendid Reclamation),
# to your hand (Life from the Loam) or played from there (Crucible of Worlds).
LANDS_BACK = re.compile(
    r"\breturns? [^.]*\bland cards?\b[^.]*\bfrom (?:your|their) graveyard"
    # Hazezon, Shaper of Sand plays only "Desert lands".
    r"|\bplay (?:a land|(?:\w+ )?lands)(?: cards?)? from your graveyard"
)


FINDS_LANDS = "finds lands in a way the sims don't play"
# A land named first and put into play after: "Reveal cards ... until you
# reveal a land card. Put that card onto the battlefield tapped" (The
# Regalia), "If it's a land card, you may put it onto the battlefield"
# (Thrasios, Triton Hero). "Puts all land cards revealed this way onto the
# battlefield" (Clear the Land) is everyone, you included.
LAND_THEN_PLAYED = re.compile(
    r"\b(?:reveal|exile)s? an? (?:basic )?land card\. "
    r"(?:if you do, )?(?:you may )?put (?:that card|it) onto the battlefield"
    # Omenpath Journey exiles five of them first, and has one a turn.
    r"|\bsearch your library for [^.]*\bland cards?\b[^.]*, exile them\b"
    r"(?s:.)*\bexiled with this\b[^.]*\bput it onto the battlefield"
    r"|\beach player reveals [^.]*\bputs all land cards revealed this way onto "
    r"the battlefield"
    r"|\bif (?:it's|that card is) an? (?:basic )?land(?: card)?, "
    r"(?:you may )?put (?:it|that card) onto the battlefield"
    # Galadriel of Lothl\u00f3rien.
    r"|\bif a land card is revealed this way, put it onto the battlefield"
)


def _plays_found_land(text: str) -> str:
    """Says if some rules text puts a land it comes across into play."""
    found = LAND_THEN_PLAYED.search(text)
    if found and not cardtext.someone_else(text, found.start()):
        return FINDS_LANDS
    return ""


UNTAPS_ONE_LAND = re.compile(r"\buntap target land\b")


def _land_mana(text: str) -> str:
    """Names mana from lands the sims don't play: found, untapped, extra."""
    # Lands found some other way: Sword of the Animist on each attack,
    # Knight of the White Orchid when behind. Land ramp the sims play already
    # (Rampant Growth) was sorted as such before this. Sword of Hearth and Home
    # finds one, then says "Put both cards onto the battlefield"; Elemental
    # Teachings has an opponent choose first.
    if re.search(
        rf"search your library for [^.\n]*{LAND_CARD.pattern}"
        r"(?:[^.\n]*\.(?: an opponent chooses [^.\n]*\.)? put\b)?"
        r"[^.\n]*onto the battlefield",
        text,
    ):
        return FINDS_LANDS
    # Everyone finds some, you too: New Frontiers, Veteran Explorer.
    if re.search(
        r"\b(?:each (?:player|friend)|target players)\b[^.\n]*"
        rf"\bsearch(?:es)? their library for [^.\n]*{LAND_CARD.pattern}"
        r"[^.\n]*\bonto the battlefield",
        text,
    ):
        return FINDS_LANDS
    # Wakeroot Elemental pays five mana to untap one land, and make it a 5/5.
    text = "\n".join(
        line
        for line in text.split("\n")
        if not (UNTAPS_ONE_LAND.search(line) and _sink(line))
    )
    # Garruk Wildspeaker's "+1: Untap two target lands" is two mana a turn.
    # Frantic Search's "Untap up to three lands" pays for itself.
    if re.search(
        r"\buntap (?:up to )?(?:"
        + cardtext.COUNT
        + r" )?target (?:basic |snow )?(?:lands?|forests?|plains|"
        r"islands?|swamps?|mountains?)\b|\buntap all lands you control\b"
        rf"|\buntap up to {cardtext.COUNT} lands?\b",
        text,
    ):
        return "makes mana by untapping lands"
    # Kiora's Follower's "{T}: Untap another target permanent", again and
    # again. Not Twiddle or Captain of the Mists, which spend the mana they
    # make, nor what another player untaps (Curse of Inertia).
    if re.search(
        # Ral Zarek's "+1: Tap target permanent, then untap another", too.
        r"(?:^[^:{\n]*\{t\}[^:{\n]*:|^\+\d+:|\bwhenever|\bat the )"
        r"(?:(?!\bplayer may\b)[^.\n])*\buntap (?:up to )?(?:"
        + cardtext.COUNT
        + r" )?(?:other )?target (?:(?:artifact|creature|enchantment|nonland"
        r"|snow|tapped)(?:, or |, | or | ))*"
        r"(?:permanents?|lands?|forests?|plains|islands?|swamps?|mountains?"
        r"|gates?)\b"
        # Early Harvest, Llanowar Druid, Awakening.
        r"|\buntaps? all (?:[a-z]+ (?:and )?)*?"
        r"(?:lands|forests|plains|islands|swamps|mountains)\b",
        text,
        re.M,
    ):
        return "makes mana by untapping lands"
    # More land drops (Azusa, Burgeoning, Sakura-Tribe Scout) and Lander
    # tokens (a basic land later, for {2}).
    if re.search(
        r"\bplay an additional land"
        r"|\bplay (?:two|three|any number of) additional lands"
        r"|put a (?:basic )?land card from your hand onto the battlefield",
        text,
    ):
        return "plays extra lands, which the sims don't"
    if LANDER.search(text):
        return "makes Lander tokens (a land later)"
    # Overlord of the Hauntwoods' Everywhere, Jyoti's Forest Dryads.
    if re.search(r"\bcreates? [^.\n]*\bland (?:creature )?tokens?\b", text):
        return "makes land tokens"
    if UNTAPS_LANDS.search(text):
        return "untaps lands that enter tapped, which the sims don't"
    for sentence in cardtext.sentences(text):
        found = re.search(
            r"\bput (?:any number of|up to \w+|\w+) land cards?"
            r"[^.]* onto the battlefield",
            sentence,
        )
        if found and not cardtext.someone_else(sentence, found.start()):
            return FINDS_LANDS
    if LANDS_BACK.search(text):
        return "gets lands back from your graveyard, which the sims don't play"
    return ""


# "Return target creature card from your graveyard to the battlefield"
# (Dread Return; Trash for Treasure's is an artifact card), "each player puts
# a creature card from their graveyard onto the battlefield" (Exhume), "return
# the top creature card of your graveyard to the battlefield" (Shallow Grave).
CARD_BACK = re.compile(
    r"\b(?:puts?|returns?)\b[^.]*\bcards?\b[^.]*\b(?:from|in|of|put into)\b"
    r"[^.]*\bgraveyards?\b[^.]*\b(?:onto|to) the battlefield"
    # Bruna, Light of Alabaster and Faith's Reward say it the other way round,
    # and so does Thrilling Encore about everyone's graveyards.
    r"|\b(?:put on|return )to the battlefield [^.\n]*\bcards?\b[^.\n]*"
    r"\b(?:from|in) (?:your|all|your opponents') graveyards?\b"
    # So does a card that plays what you mill: Colossal Grave-Reaver, Disa the
    # Restless. Not one that watches only for itself (Narcomoeba).
    r"|(?<!\bthis )\bcards? (?:is|are) put into your graveyard from [^.,\n]*, "
    r"(?:you may )?put (?:it|them|one of them) onto the battlefield"
)
# The Auras that enchant a card in a graveyard (Animate Dead), and the spells
# that name the cards first and put them into play after (Living Death,
# Breach the Multiverse), or have you choose them first (Continue?, Goblin
# Welder).
CARD_BACK_LATER = re.compile(
    r"\benchant creature card in a graveyard"
    # Scrap Mastery does it with artifacts.
    r"|\b(?:creature (?:or planeswalker )?|artifact )cards? (?:from|in) "
    r"[^.]*\bgraveyards?\b"
    r"(?s:.)*\bputs? (?:all|those|that) cards?\b[^.]* onto the battlefield"
    # Whatever it asks for in between: Victimize's "Sacrifice a creature. If
    # you do, return the chosen cards to the battlefield tapped".
    r"|\bchooses? [^.\n]*\bcards? in [^.\n]*\bgraveyards?\b[^.\n]*\."
    r"[^\n]*\breturns? (?:it|them|(?:that|the \w+) cards?|those cards)"
    r"(?: from your graveyard| and [^.\n]*)? to the battlefield"
    # Or a token that's a copy of one: The Scarab God, Feldon of the Third
    # Path; Foggy Swamp Visions takes them from any graveyards. Back from the
    # Brink has you pay for the card.
    r"|(?<!\bthis )\bcards? from (?:(?:your|a) graveyard|graveyards)\b"
    r"(?! and pay)[^\n]*"
    r"\btoken that's a copy of (?:it\b|(?:that|the exiled) card\b)"
    r"|\btoken that's a copy of [^.\n]*\bcard in (?:your|a) graveyard\b"
)
# What only brings back small cards (Sun Titan) saves you little mana, and
# Jailbreak's goes to an opponent. Nor is it about a card that brings back
# only itself, or others of a name, which a Commander deck can't have.
NOT_FOR_YOU = re.compile(
    r"\b(?:mana value|power) [0-3] or less"
    r"|\beach other player\b|\bunder their control\b"
    r"|\bthis card from\b|\bcards? named this\b"
    r"|\ball cards with the same name\b"
)
# Entomb and Buried Alive set those up.
TO_GRAVEYARD = re.compile(
    r"\bsearch your library for [^.]*\bput (?:it|them|that card|those cards) "
    r"into your graveyard"
)
FREE_CARDS = "can get cards into play for free, which the sims don't play"
CARDS_BACK = "brings cards back from the graveyard, which the sims don't play"


def _graveyard(text: str) -> str:
    """Names reanimation: Griselbrand for Animate Dead's 2 mana.

    The sims pay full price for every card. Lands that come back are mana,
    which has a note of its own (see _land_mana).
    """
    if CARD_BACK_LATER.search(text) or any(
        CARD_BACK.search(sentence)
        and not NOT_FOR_YOU.search(sentence)
        and not _only_lands(sentence)
        for sentence in cardtext.sentences(text)
    ):
        return CARDS_BACK
    if TO_GRAVEYARD.search(text):
        return (
            "puts cards you choose into your graveyard, which the sims don't "
            "use"
        )
    return ""


# "Enchanted permanent is a colorless land with "{T}: Add {C}" and loses all
# other card types and abilities" (Imprisoned in the Moon): it's removal, and
# the mana goes to whoever has the permanent, seldom you.
TAKES_ABILITIES = re.compile(
    r"^.*\b(?:enchanted|target) [^\n]*\bloses all\b[^.\n]*\babilities\b.*$",
    re.M,
)


def _other_mana(text: str) -> str:
    """Names any other mana a card makes that the sims don't play."""
    text = TAKES_ABILITIES.sub("", text)
    # Any other mana: an ability (Lotus Petal, Lion's Eye Diamond, a Spirit
    # Guide from your hand) or a trigger (Carpet of Flowers). Not a filter
    # or a land that taps for another color: no more mana than before.
    if not ramp_cards.only_fixes_colors(text) and re.search(
        # "Adds" too: Gauntlet of Power's "its controller adds an additional
        # one mana", Tangleroot's "that player adds {G}".
        r"\badds? (?:\{|(?:"
        + cardtext.COUNT
        + r" )?(?:mana\b|\{)|an amount of|an additional"
        # Avatar Roku's "add six {R}"; Sakiko's "add that much {G}".
        r"|(?:twice )?that much (?:mana\b|\{))"
        # Your creatures tap for mana too: Ashaya, Life and Limb.
        r"|\bare (?:[^.\n]* )?forest lands in addition to\b"
        # Doubling Cube.
        r"|\bdouble the amount of [^.\n]*\bmana\b"
        # Nyxbloom Ancient: "it produces three times as much of that mana
        # instead".
        r"|\bproduces? (?:twice|\w+ times) as much\b",
        text,
    ):
        return "makes mana in a way the sims don't play"
    return ""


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


# A cheaper one counts too if mana is all it asks for, so you can use it again
# and again, and what it does lasts: a token, a counter, damage, or a card out
# of your library or a graveyard (Sliver Queen, Scion of the Ur-Dragon). Not
# "regenerate this", which you seldom need twice, nor one with its own time to
# use it (Hakim, Loreweaver).
ONLY_MANA = re.compile(rf"(?:{MANA_SYMBOL.pattern}|\s)+")
LASTS = re.compile(
    r"\bcreates?\b|\bputs? [^.]*\bcounters? [^.]*\bon\b"
    r"|\bdeals? \S+ damage\b|\byour library\b|\bmills?\b|\bgraveyards?\b"
)
AT_ITS_TIME = re.compile(
    r"\bactivate (?:this ability )?only (?!as a sorcery\b)|\bonly once\b"
)


def _again_and_again(cost: str, effect: str) -> bool:
    """Tells whether an ability is worth using as often as you have mana."""
    return bool(
        ONLY_MANA.fullmatch(cost)
        and LASTS.search(effect)
        and not AT_ITS_TIME.search(effect)
    )


def _paid_abilities(text: str) -> list[tuple[str, str]]:
    """Returns the abilities a text lets you pay mana for: (cost, effect)."""
    return [
        (cost, effect)
        for cost, effect in PAID_ABILITY.findall(text) + MAY_PAY.findall(text)
        if MANA_SYMBOL.search(cost)
    ]


def sink_mana(card: Card) -> int:
    """Returns what a commander's priciest such ability costs, or 0.

    One you can put any amount into (Marath's {X}, or Sliver Queen's {2} again
    and again) counts as SINK_COST, the least that's worth calling one.
    """
    return max(_sink_costs(cardtext.text_of(card)), default=0)


def mana_sink(card: Card) -> str:
    """Names a commander's abilities that use up a lot of mana, or "".

    Captain Benjamin Sisko's "{2}{W}{U}{B}{R}{G}, {T}: Exile the top five
    cards" is where his deck's late mana goes. The sims never pay for it, so
    they see mana with nothing to spend it on.

    Returns:
        Words such as "an ability that costs 7 mana", "abilities that cost up
        to 5 mana" (Kenrith) or, with {X} in the cost, "an ability that costs
        as much mana as you like". Sliver Queen has "an ability you can use
        again and again".
    """
    return _sink(cardtext.text_of(card))


# Cards an ability finds in your library, and one it has you keep.
FROM_LIBRARY = re.compile(r"\byour library\b|(?:^|[.,] )mill\b")
TO_HAND = re.compile(r"\bput [^.]*\binto your hand\b")


def sink_gets_cards(card: Card) -> bool:
    """Tells whether such an ability also gets you cards to play.

    It draws them, or takes or plays them from your library or graveyard:
    Captain Benjamin Sisko casts spells from among the top five cards. Not
    one that trades a card for a card (The Locust God).
    """
    return any(
        draw_cards.gets_you_cards(draw_cards.draw_text(effect))
        or FROM_GRAVEYARD.search(effect)
        or (
            FROM_LIBRARY.search(effect)
            and (
                FREE_SPELLS.search(effect)
                or TO_HAND.search(effect)
                or any(map(_into_play, cardtext.sentences(effect)))
            )
        )
        for _, effect in _sinks(cardtext.text_of(card))
    )


def _sink_costs(text: str) -> list[int]:
    """Returns what the abilities that use up a lot of mana cost."""
    return [
        max(cardtext.cost_value(symbols), SINK_COST)
        for symbols, _ in _sinks(text)
    ]


def _sinks(text: str) -> list[tuple[str, str]]:
    """Returns the abilities that use up a lot of mana: (symbols, effect)."""
    found = []
    # What you may pay as something happens (Inalla, Archmage Ritualist) you
    # pay once each time.
    any_time = PAID_ABILITY.findall(text)
    for cost, effect in _paid_abilities(text):
        # One that makes mana doesn't spend it for good.
        if MAKES_MANA.search(effect) or ELSEWHERE.search(f"{cost}: {effect}"):
            continue
        symbols = "".join(MANA_SYMBOL.findall(cost)).upper()
        if (
            "{X}" in symbols
            or cardtext.cost_value(symbols) >= SINK_COST
            or ((cost, effect) in any_time and _again_and_again(cost, effect))
        ):
            found.append((symbols, effect))
    return found


def _sink(text: str) -> str:
    """Says the same for the abilities in some rules text (see mana_sink)."""
    symbols = [symbols for symbols, _ in _sinks(text)]
    if any("{X}" in cost for cost in symbols):
        return "an ability that costs as much mana as you like"
    if not symbols:
        return ""
    if all(cardtext.cost_value(cost) < SINK_COST for cost in symbols):
        return "an ability you can use again and again"
    big = _sink_costs(text)
    if len(big) == 1:
        return f"an ability that costs {big[0]} mana"
    return f"abilities that cost up to {max(big)} mana"


# A commander that makes your graveyard a second hand: Muldrotha and Karador
# cast from it, Lier gives its cards flashback, Meren takes cards back. Not a
# card that brings back only itself, or that counts or watches for spells
# "cast from your graveyard"; lands have a note of their own (LANDS_BACK).
FROM_GRAVEYARD = re.compile(
    r"(?<!whenever you )\b(?:play|cast)\b"
    r"(?! (?:this|it|him|her|them|from|lands from)\b)"
    r"[^.]*\bfrom (?:among (?:the )?cards in )?your graveyard"
    rf"|{CASTS_AGAIN.pattern}"
    r"|\breturns? (?!this\b)[^.:]*(?<!\bland )\bcards? (?!named this\b)"
    r"[^.:]*\bfrom your graveyard to (?:your hand|the battlefield)"
)


# A card that plays others for you: Pantlaza's discover, cascade (Maelstrom
# Wanderer's own, or The First Sliver's gift), Etali's "you may cast any number
# of spells ... without paying their mana costs", or for something other than
# mana (Rooftop Storm's {0}). Weftwalking says it the other way round: your
# first spell "may be cast without paying its mana cost". Not one that
# watches for cascade (The First Doctor) or that casts only itself (Once Upon a
# Time's "if this spell is the first spell you've cast this game, you may cast
# it").
FREE_SPELLS = re.compile(
    r"(?<!\bthis game, )\byou may (?:cast|play) (?!this\b)[^.]*"
    r"\b(?:without|rather than) paying (?:its|their) mana costs?\b"
    r"|\bspells? [^.]*\b(?:may|can) be cast without paying\b"
    r"|\byou may pay (?:\{0\}|\w+ \{e\}) rather than pay the mana cost for\b"
    # Dream Halls has you discard a card instead, and Marshland Bloodcaster
    # pay life.
    r"|(?:^|[.:] )rather than pay the mana cost (?:for a|of the next) spell\b"
    # Told to, not allowed to: "cast the copies if able" (Spelltwine).
    r"|(?:^|[.:] )cast (?:the cop(?:y|ies)|any number of cards)\b[^.\n]*"
    r"\bwithout paying\b"
    # A card of yours that becomes plotted is cast later for nothing (Kellan
    # Joins Up, Lilah, Undefeated Slickshot).
    r"|\bexile (?:a nonland card|that spell) [^.]*\. if you do, it becomes "
    r"plotted\b"
    # Your spells are cast a second time (Cast Through Time, Narset
    # Transcendent).
    r"|\b(?:spells you [^.]*\bhave|(?:it|that spell) gains) rebound\b"
    # A spell with ripple casts copies of itself for nothing (Thrumming Stone).
    r"|\bspells you cast have ripple\b"
    # "If you cast a spell this way, you cast it without paying" (Brilliant
    # Ultimatum).
    r"|\byou cast it without paying its mana cost\b"
    # You're one of "any player" (Aluren), "each player" (Guff Rewrites
    # History) and the player whose turn it is (Omen Machine).
    r"|(?<!of )\b(?:any|each|the) player (?:may )?casts? [^.\n]*"
    r"\bwithout paying (?:its|their) mana costs?\b"
    # And of "each player" here (Hypergenesis, Show and Tell).
    r"|\beach player (?:may )?puts? [^.]*\b(?:creature|permanent)\b[^.]*"
    r"\bcards? from their hand onto the battlefield"
)


# Kaalia's "you may put an Angel, Demon, or Dragon creature card from your hand
# onto the battlefield", Gishath's "put any number of Dinosaur creature cards
# from among them onto the battlefield". What a card says another player does
# ("that player puts that card onto the battlefield") isn't for you.
INTO_PLAY = re.compile(
    r"\bput (?:[^.]*\bcards?|it|them)\b[^.]*\bonto the battlefield\b"
)


# Not what comes from a graveyard (see FROM_GRAVEYARD), what goes to an
# opponent or back to its owner, something small, which saves little mana, or
# another copy of a card, which a Commander deck can't have.
NOT_INTO_PLAY = re.compile(
    # Zara, Renegade Recruiter's creature is yours, "attacking that player or
    # a planeswalker they control".
    r"\bgraveyards?\b|\bthis card\b"
    r"|(?<!\bplaneswalker )\bthey control\b|\btheir hand\b"
    # Boldwyr Heavyweights has your opponents find a creature.
    r"|\bopponents? (?:may )?search(?:es)? their library\b"
    r"|\bunder (?:their|its|the)\b"
    # Guidelight Pathmaker: "if its mana value is 2 or less".
    r"|\b(?:mana value|power) (?:is )?[0-3] or less"
    r"|\bcards? named this\b|\b(?:with|has) the same name\b"
)


# Where the cards you don't put into play go: "put that card onto the
# battlefield and put all other cards revealed this way into your graveyard"
# (Gamekeeper).
REST_TO_GRAVEYARD = re.compile(
    r"\band (?:put )?(?:the rest|all other cards revealed this way) into your "
    r"graveyard\b"
)


# Green Sun's Zenith isn't free: it finds a creature that costs the X you pay.
FINDS_FOR_X = re.compile(
    r"\bsearch your library for [^.]*\bmana value x or less\b"
)


# Lands put into play are ramp, which has notes of its own (see _land_mana).
LAND_CARD = re.compile(
    r"\b(?:land|plains|island|swamp|mountain|forest|gate|cave|desert) cards?\b"
)
OTHER_CARD = re.compile(
    r"\b(?:nonland|creature|permanent|artifact) cards?\b"
    # Braids, Conjurer Adept's "an artifact, creature, or land card".
    r"|\b(?:artifact|creature)(?:, \w+)*,? (?:and/or|and|or) land cards?\b"
)


def _only_lands(text: str) -> bool:
    """Says whether the cards some rules text is about are all lands."""
    return bool(LAND_CARD.search(text)) and not OTHER_CARD.search(text)


def _into_play(sentence: str) -> bool:
    """Says whether a sentence has you put a card into play that isn't a land.

    Not what someone else puts there: the owner of a permanent hit by Chaos
    Warp ("they put it onto the battlefield").
    """
    sentence = REST_TO_GRAVEYARD.sub("", sentence)
    found = INTO_PLAY.search(sentence)
    return (
        found is not None
        and not cardtext.someone_else(sentence, found.start())
        and not NOT_INTO_PLAY.search(sentence)
        and not _only_lands(sentence)
    )


# Words that mean a free card for you whatever else a line says: Walk with the
# Ancestors returns a card from your graveyard, then discovers. A card of yours
# that gains suspend is cast later for nothing (Jhoira of the Ghitu, The Tenth
# Doctor), and it isn't a spell you counter (Delay) or a creature you exile.
ALWAYS_FREE = re.compile(
    r"\bdiscover (?:x|\d+)\b|(?<!you )(?<!with )\bcascade\b"
    r"|\b(?:nonland card|card from your hand|exile (?:that card|the spell you "
    r"cast) with)\b[^\n]*\bgains? suspend\b"
    # Polymorph and Indomitable Creativity, on a small creature of your own.
    r"|\btarget (?:artifact|creature|permanent)s?\b"
    r"(?! an opponent| controlled by)[^\n]*"
    r"\breveals cards from the top of their library until "
    r"(?!they reveal a land)[^\n]*"
    r"\bonto the battlefield\b"
)


def plays_free_cards(card: Card) -> bool:
    """Says whether a card gets others into play without their cost.

    Sneak Attack, Lurking Predators and any card with cascade do. An ability
    that takes a lot of mana (Mayael the Anima) doesn't count: it isn't free,
    and for a commander mana_sink's note is about it already.
    """
    text = cardtext.text_of(card)
    pays_x = "{X}" in (cardtext.front_face(card)["mana_cost"] or "")
    for line in text.split("\n"):
        if _sink(line):
            continue
        if ALWAYS_FREE.search(line):
            return True
        if FROM_GRAVEYARD.search(line):
            continue
        if FREE_SPELLS.search(line):
            return True
        if (
            "card" not in line
            or _only_lands(line)
            or _only_lands(text)
            or (pays_x and FINDS_FOR_X.search(line))
            or FINDS_SAME_CREATURE.search(line)
        ):
            continue
        if any(map(_into_play, cardtext.sentences(line))):
            return True
    return False
