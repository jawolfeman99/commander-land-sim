"""Names the cards a card gets you that the sims' card draw leaves out.

Those are cards you play from somewhere other than your hand (your library,
exile, the graveyard, an opponent's cards), a planeswalker's draw that costs
loyalty, a new hand for your old one, and a whole extra turn. The notes say so
(see notes.py).

Typical use:

    extra_cards.more_cards(text)      # "" if there are none
"""

import re

from modules import (
    cardtext,
    draw_cards,
    free_cards,
    keywords,
    scryfall,
    wording,
)

Card = scryfall.Card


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
    # You're the one who exiled it (Vulcan Mind-Meld), or whose creature hit
    # them (Curse of Hospitality).
    r"|\b(?:the player who exiled it|that creature's controller) may play\b"
    # A pile everyone plays from, each in their own turn (Share the Spoils,
    # Ian Malcolm, Chaotician).
    r"|\bduring each player's turn, that player may (?:play|cast) [^.\n]*"
    r"\bfrom among (?:the )?cards [^.\n]*\bexiled with this\b"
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
    # The first place it names: Kagha, Shadow Archdruid's "from among cards in
    # your graveyard that were put there from your library this turn".
    r"(?:(?!this\b|it\b|[^.\n]*\bwith the same name as that spell\b)[^.]*?"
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
    # Primordial Mist's cards wait face down in play first.
    r"|\b(?:manifest|cloak) the top card of your library\b(?s:.)*"
    r"\bexile a face-down permanent you control\b[^.\n]*: you may play that "
    r"card\b"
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


# Casts itself again for nothing. The rest is in reminder text, so the keyword
# is a line's all.
CASTS_ITSELF = re.compile(
    rf"^{keywords.one_of(keywords.Does.CASTS_ITSELF)}$", re.M
)


EXILED_CARDS = f"can play cards it exiles from your library{wording.UNPLAYED}"


LIBRARY_CARDS = f"can play cards from the top of your library{wording.UNPLAYED}"


GRAVEYARD_CARDS = f"can play cards from your graveyard{wording.UNPLAYED}"


# Another turn is another draw, land and untap: "Take an extra turn after this
# one" (Temporal Manipulation), "target player takes two extra turns" (Time
# Stretch).
EXTRA_TURN = re.compile(
    # Not a planeswalker's last ability, which takes most of a game to reach.
    r"^(?![^\n]*\u2212\d+\]?: )(?:[^\n]*(?:[.:,] |\byou |\btarget player ))?"
    # An opponent's turn is "target opponent takes" (Eon Frolicker). "Sacrifice
    # this and take" waits until you're nearly dead (Second Chance).
    r"takes? (?:an|two) extra turns? after this one\b"
    # Then you lose (Final Fortune), unless you pay more to leave out what's in
    # square brackets (Alchemist's Gambit).
    r"(?![^\n]*\. at the beginning of that turn's end step, you lose the game)",
    re.M,
)


# The turn you skip is the one you get back (Wormfang Manta).
SKIPS_TURN = re.compile(r"\bskip your next turn\b")


def extra_turn(text: str) -> str:
    """Says if some rules text gives you another turn, or ""."""
    if not EXTRA_TURN.search(text) or SKIPS_TURN.search(text):
        return ""
    return f"gives you an extra turn{wording.UNPLAYED}"


def more_cards(text: str) -> str:
    """Names the cards some rules text gets you without drawing them, or ""."""
    if STEALS.search(text):
        return f"can play other players' cards{wording.UNPLAYED}"
    if found := PLAYS_FROM.search(text):
        return LIBRARY_CARDS if found[1] == "library" else GRAVEYARD_CARDS
    if free_cards.CASTS_AGAIN.search(text):
        return GRAVEYARD_CARDS
    if PLAYS_EXILED.search(text):
        return EXILED_CARDS
    if DRAWS_DOUBLE.search(text):
        return f"draws more each time you draw{wording.UNPLAYED}"
    # Whispering Madness's new hand has a note of its own.
    if CASTS_ITSELF.search(text) and not draw_cards.trades_hand(text):
        return f"can be cast again for free{wording.UNPLAYED}"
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


def minus_draw(text: str) -> str:
    """Says if a planeswalker draws with a minus ability, or "".

    It's the card itself, or the Jace token it makes.
    """
    if MAKES_JACE.search(text):
        return f"makes a Jace that can draw cards{wording.UNPLAYED}"
    # Kasmina, Enigmatic Mentor's draws a card, then discards one.
    if not any(
        draw_cards.gets_you_cards(draw_cards.draw_text(ability))
        for ability in MINUS_ABILITY.findall(text)
    ):
        return ""
    return f"draws with a minus ability{wording.UNPLAYED}"


def new_hand(card: Card, kind: str) -> str:
    """Says if a plain spell trades your hand for a new one, or ""."""
    if kind != "spell" or not draw_cards.trades_hand(cardtext.text_of(card)):
        return ""
    return f"throws away your hand to draw a new one{wording.UNPLAYED}"
