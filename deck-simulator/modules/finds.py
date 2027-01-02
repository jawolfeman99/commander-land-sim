"""Says which cards a card finds you in your library.

A card that finds one isn't card draw, since the sims can't tell what you'd
take: Demonic Tutor, or Stoneforge Mystic's Equipment. A note says so instead
(see notes.py).

Typical use:

    finds.finds_card(card)        # "finds an Equipment card, ..." or ""
"""

import re

from modules import (
    cardsort,
    cardtext,
    deckbuilding,
    keywords,
    scryfall,
    stages,
    wording,
)

Card = scryfall.Card

# Starts a note about a card that it always finds.
SURE = "finds you "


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


# Not "the rest into your hand": what it has you choose from among those goes
# somewhere else (Genesis Ultimatum).
_TO_HAND = r"[^\n]*?(?<!\bthe rest )\binto your hand\b"


MAY_FIND_CARD = re.compile(
    rf"{_LOOKS_THROUGH}"
    # Terra, Magical Adept takes "up to one enchantment card".
    r"\b(?:reveal|put|choose) (?:up to )?"
    r"((?:an?|one) [^.\n]*?\bcard\b[^.\n]*?) "
    rf"{_OF_THOSE}\b"
    rf"{_TO_HAND}"
    # To cast instead: Durnan of the Yawning Portal's "exile a creature card
    # from among them. ... you may cast it".
    rf"|{_LOOKS_THROUGH}"
    rf"\bexile (an? [^.\n]*?\bcard\b[^.\n]*?) {_OF_THOSE}\b"
    # For nothing is a free card (free_cards.FREE_SPELLS).
    r"[^\n]*?\byou may (?:play|cast) (?:it|(?:that|the exiled) cards?)\b"
    r"(?! without paying\b)"
    # Or cast from where they are: Chiss-Goria's "exile the top five cards of
    # your library. You may cast an artifact spell from among them this turn".
    r"|\bexile the top [^.\n]*\bcards of your library\b[^\n]*?"
    r"\byou may cast (an? [^.\n]*?\bspell\b[^.\n]*?) "
    r"from among (?:them|those (?:exiled )?cards)\b"
    r"(?![^.\n]*\bwithout paying\b)"
    # Or set aside, to cast if it's the right kind: Vivien, Champion of the
    # Wilds' "exile one face down ... you may cast it if it's a creature
    # spell".
    rf"|{_LOOKS_THROUGH}\bexile one (?:of them )?face down\b"
    r"[^\n]*?\byou may cast it if it's (an? [^.\n]*?\bspell)\b",
    re.I,
)


# The same for all of a kind, or as many as you like: Goblin Ringleader's "put
# all Goblin cards revealed this way into your hand", Lead the Stampede's
# "reveal any number of creature cards from among them".
MAY_FIND_SOME = re.compile(
    rf"{_LOOKS_THROUGH}"
    r"\b(?:reveal|put) (?:all|any number of|up to \w+) "
    # Rip, Spawn Hunter's have to have "different powers", and Knight-Errant of
    # Eos's "mana value X or less".
    r"([^.\n]*?\bcards(?: with mana value \w+ or less)?)"
    r"(?: of the chosen type| with different \w+)?"
    rf" {_OF_THOSE}\b"
    rf"{_TO_HAND}",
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
# into your hand". Or you play it from there: Hoarding Broodlord, Evolving
# Door.
FINDS_FIRST = re.compile(
    r"\bsearch your library for "
    r"((?:an?|up to \w+|any number of) [^.,\n]*?\bcards?\b)"
    r"(?:, exile (?:it|them)\b| that's exactly [^.,\n]*\. exile that card\b"
    r"| and reveal (?:it|that card)\.)(?s:.)*?"
    r"(?:\bput (?:it|the exiled card|a card [^.\n]*\bexiled with this[^.\n]*)"
    r" into (?:your|its owner's) hand\b"
    r"|\bfor as long as that card remains exiled, you may (?:play|cast) it\b"
    r"|\byou may (?:play|cast) the exiled card\b)",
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
    both finding a card. When it does that is left out: Deflecting Swat costs
    less "only if you control a commander", and Blasphemous Act costs less too.

    Args:
        does: A Note's "does".
    """
    first, _, _ = does.partition(", and ")
    first, _, _ = wording.without_unplayed(first).partition(", but only ")
    if re.match(r"(?:may )?finds? you\b", first):
        return f"{SURE}a card"
    return first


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


# Everyone finds one, you too: Jungle Wayfinder's "each player may search their
# library for a basic land card, reveal it, put it into their hand".
_EVERYONE_FINDS = re.compile(
    r"\beach player may search their library for ([^.\n]*) into their hand\b",
    re.I,
)


# You can be the player who mills: Grub's Command's "target player mills five
# cards, then puts each Goblin card milled this way into their hand".
_TARGET_MILLS = re.compile(
    r"\btarget player mills ([^.\n]*), then puts each ([^.\n]*\bcard) "
    r"milled this way into their hand\b",
    re.I,
)


def finds_card(card: Card, kind: str) -> str:
    """Says if a card finds, or may find, another card, or "".

    Only for one played as a plain spell or for its mana (Kolvori, God of
    Kinship): what draws, or finds a land, has got you a card already.
    """
    if kind != "spell" and kind not in cardsort.MANA_RAMP:
        return ""
    # As it's printed, for its capitals: "an Equipment card". What it finds at
    # a later stage, _at_a_stage reads (Cool but Rude).
    start, _ = stages.split(card["oracle_text"])
    # Cleave's brackets are only for its other cost: "a [basic land] card" (Dig
    # Up).
    start = re.sub(r"[\[\]]", "", start)
    start = _EVERYONE_FINDS.sub(
        r"search your library for \1 into your hand", start
    )
    start = _TARGET_MILLS.sub(
        r"mill \1, then put all \2s milled this way into your hand", start
    )
    text = SHOWN_AFTER.sub(
        ", reveal those cards, ",
        FINDS_INSTEAD.sub(
            "", cardtext.library_only(keywords.in_other_words(start))
        ),
    )
    for sentence in cardtext.sentences(text):
        found = FINDS_CARD.search(sentence)
        # With no opponents, Land Tax finds nothing in the sims either.
        if (
            found
            and "opponent" not in stages.condition(sentence)
            and not _finds_itself(card, found[1])
        ):
            return f"{SURE}{found[1]}{wording.UNPLAYED}"
    if THEY_PICK.search(text):
        return f"{SURE}cards an opponent picks from{wording.UNPLAYED}"
    if found := FINDS_ONE_OF.search(text):
        return f"{SURE}one of {found[1]}{wording.UNPLAYED}"
    if found := FINDS_FIRST.search(text) or FINDS_NAMED.search(text):
        return f"{SURE}{next(filter(None, found.groups()))}{wording.UNPLAYED}"
    if found := MAY_FIND_CARD.search(text) or MAY_FIND_SOME.search(text):
        cards = _of_each(next(filter(None, found.groups())), text)
        return f"may find you {cards}{wording.UNPLAYED}"
    return ""
