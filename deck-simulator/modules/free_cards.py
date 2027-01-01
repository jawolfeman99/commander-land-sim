"""Finds the cards that get others into play without paying for them.

That's from your library (Genesis Wave), your hand or the graveyard (Animate
Dead). The sims pay full price for every card, so a note says when one doesn't
have to (see notes.py).

Typical use:

    free_cards.plays_free_cards(card)
    free_cards.graveyard(text)        # "brings cards back ..." or ""
"""

import re

from modules import (
    cardtext,
    draw_cards,
    keywords,
    mana_sinks,
    scryfall,
)

Card = scryfall.Card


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


# Finds a creature card like one of yours, which a Commander deck can't have
# two of (Doubling Chant). Clarion Ultimatum's "that permanent" can be a basic
# land.
FINDS_SAME_CREATURE = re.compile(
    r"\bsearch your library for a creature card with the same name as\b"
)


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
    # Brink has you pay for the card. Gyrus, Waker of Corpses takes one "with
    # lesser power".
    r"|(?<!\bthis )\bcards?(?: with (?!mana value [0-3] or less)[^.\n]*?)? "
    r"from (?:(?:your|a) graveyard|graveyards)\b"
    r"(?! and pay)[^\n]*"
    r"\btoken that's a copy of (?:it\b|(?:that|the exiled) card\b)"
    r"|\btoken that's a copy of [^.\n]*\bcard in (?:your|a) graveyard\b"
    # Neyam Shai Murad's opponent chooses which.
    r"|\bchooses? [^.\n]*\bcard in your graveyard, then you put it onto the "
    r"battlefield\b"
)


# One small card for free saves you little mana (Guidelight Pathmaker's "if its
# mana value is 2 or less", Unearth), but one every turn adds up (Zur the
# Enchanter, Sun Titan), and so do many at once (Raise the Past).
_LITTLE = 3
_SMALL = re.compile(
    rf"\b(total )?(?:mana value|power) (?:is )?([0-{_LITTLE}]) or less"
)
_REPEATS = re.compile(r"\bwhenever\b|\bat the beginning of (?!the next\b)")


# "Return up to three target creature cards" (Aphetto Dredging), "return any
# number of cards" (Seasons Past), "return all cards" (Praetor's Counsel), "put
# up to two creature cards ... onto the battlefield".
_HOW_MANY = re.compile(
    r"\b(?:returns?|puts?) (?:to your hand )?(?:up to |one or )?"
    rf"(all|each|any number|{cardtext.COUNT})\b"
)


def _how_many(words: str) -> int:
    """Returns how many cards words like "return up to three cards" get you."""
    found = _HOW_MANY.search(words)
    if not found:
        return 1
    if found[1] in ("all", "each", "any number"):
        return draw_cards.MANY
    return cardtext.number(found[1]) or 1


def _saves_little(sentence: str, ability: str) -> bool:
    """Says whether what a sentence of an ability gets you is little, once."""
    small = _SMALL.search(sentence)
    if not small or _REPEATS.search(ability):
        return False
    cards = 1 if small[1] else _how_many(sentence)
    return cards * int(small[2]) <= _LITTLE


# Jailbreak's card goes to an opponent. Nor is it about a card that brings back
# only itself, or others of a name, which a Commander deck can't have.
NOT_FOR_YOU = re.compile(
    r"\beach other player\b|\bunder their control\b"
    r"|\bthis card from\b|\bcards? named this\b"
    r"|\ball cards with the same name\b"
)


# Entomb and Buried Alive set those up. Lotuslight Dancers names the cards in
# one sentence, and puts them there in the next.
TO_GRAVEYARD = re.compile(
    r"\bsearch your library for [^.]*(?:\. |\b)"
    r"put (?:it|them|that card|those cards) "
    r"into your graveyard"
)


FREE_CARDS = "can get cards into play for free, which the sims don't play"


CARDS_BACK = "brings cards back from the graveyard, which the sims don't play"


def graveyard(text: str) -> str:
    """Names reanimation: Griselbrand for Animate Dead's 2 mana.

    The sims pay full price for every card. Lands that come back are mana,
    which has a note of its own (see extra_mana.land_mana).
    """
    if CARD_BACK_LATER.search(text) or any(
        CARD_BACK.search(sentence)
        and not NOT_FOR_YOU.search(sentence)
        and not _saves_little(sentence, ability)
        and not _only_lands(sentence)
        for ability in cardtext.abilities(text)
        for sentence in cardtext.sentences(ability)
    ):
        return CARDS_BACK
    if TO_GRAVEYARD.search(text):
        return (
            "puts cards you choose into your graveyard, which the sims don't "
            "use"
        )
    return ""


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
                or _into_play(effect)
            )
        )
        for _, effect in mana_sinks.sinks(cardtext.text_of(card))
    )


# Lands and nothing else: "a land", "lands", "Desert lands" (Hazezon, Shaper of
# Sand), "Forests" (Titania, Nature's Force).
ONLY_LANDS = (
    r"(?:a land|(?:\w+ )?lands|plains|islands|swamps|mountains|forests)"
    r"(?: cards?)?"
)


# A commander that makes your graveyard a second hand: Muldrotha and Karador
# cast from it, Lier gives its cards flashback, Meren takes cards back. Not a
# card that brings back only itself, or that counts or watches for spells
# "cast from your graveyard"; lands have a note of their own
# (extra_mana.LANDS_BACK).
FROM_GRAVEYARD = re.compile(
    # Anti-Venom, Horrifying Healer's "if he was cast, return target creature
    # card" plays none.
    r"(?<!whenever you )(?<!\bwas )\b(?:play|cast)\b"
    rf"(?! (?:this|it|him|her|them|from|{ONLY_LANDS} from)\b)"
    r"[^.]*\bfrom (?:among (?:the )?cards in )?your graveyard"
    rf"|{CASTS_AGAIN.pattern}"
    r"|\breturns? (?!this\b)[^.:]*(?<!\bland )\bcards? (?!named this\b)"
    r"[^.:]*\bfrom your graveyard to (?:your hand|the battlefield)"
    # Storrev, Devkarin Lich says it the other way round, and Feather, the
    # Redeemed takes back a spell before it gets there. Not what died this
    # turn (Garna, the Bloodflame): nothing of yours dies in the sims.
    # You're each player too (Empty the Catacombs, Grave Sifter).
    r"|\beach player (?:[^.:]* )?returns [^.:]*\bcards? [^.:]*"
    r"\bfrom their graveyard to their hand"
    r"|\breturns? to your hand [^.:]*\bcards? [^.:]*\byour graveyard\b"
    r"(?![^.:]*\bthis turn\b)"
    r"|\bexile that card instead of putting it into your graveyard\b[^.]*\. "
    r"if you do, return it to your hand\b"
)


CARDS_TO_HAND = "gets cards back from your graveyard, which the sims don't play"


# One of each of many kinds: "for each color, return up to one target card of
# that color" (All Suns' Dawn), "return up to one target artifact card, up to
# one target enchantment card, up to one ..." (Reconstruct History), "then do
# the same for Vampire, Dinosaur, and Merfolk" (Grim Captain's Call).
_ONE_OF_EACH = re.compile(
    r"\bfor each color, return\b"
    rf"|\breturn(?:[^.\n]*?\bup to one target\b){{{draw_cards.MANY}}}"
    r"|\breturn [^.\n]*, then do the same for [^.,\n]*, "
)


# What makes it one card for another: using the card itself up ("Sacrifice this
# creature:" on Hana Kami, or "Exile this card from your graveyard:"), or a
# card from your hand (Tortured Existence, Holistic Wisdom).
_CARD_FOR_CARD = re.compile(
    r"\b(?:sacrifice|exile|discard) (?:this|it)\b"
    r"|(?<!whenever you )\bdiscard\b|\bexile a card from your hand\b"
)
# Nostalgic Dreams returns as many as you discard, in a line of its own.
_DISCARDS_AS_MANY = re.compile(
    r"\badditional cost to cast this spell, discard x cards\b"
)


def back_to_hand(text: str) -> str:
    """Says if a card puts you ahead with cards from your graveyard, or "".

    Palace Siege returns one every turn, and Praetor's Counsel all at once.
    Regrowth's one is a card for a card, and so is one you discard another
    for. An ability that takes a lot of mana isn't free (see mana_sinks).

    Args:
        text: The card's text, as text_of gives it.
    """
    if _DISCARDS_AS_MANY.search(text):
        return ""
    for ability in cardtext.abilities(text):
        again = (
            _REPEATS.search(ability)
            or draw_cards.ACTIVATED.match(ability)
            or _ONE_OF_EACH.search(ability)
        )
        for found in FROM_GRAVEYARD.finditer(ability):
            if (
                re.search(r"\bto (?:your|their) hand\b", found[0])
                and (again or _how_many(found[0]) >= draw_cards.MANY)
                and not _CARD_FOR_CARD.search(ability[: found.start()])
                and not mana_sinks.sink(ability)
            ):
                return CARDS_TO_HAND
    return ""


def back_into_play(text: str) -> bool:
    """Tells whether what a card gets back all goes straight into play.

    Ratchet, Field Medic's artifact does, so it's no card to cast. Meren of
    Clan Nel Toth can put hers into your hand.

    Args:
        text: The card's text, as text_of gives it.
    """
    back = [found[0] for found in FROM_GRAVEYARD.finditer(text)]
    return bool(back) and all(
        words.endswith("the battlefield") for words in back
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
    # Your commander, for a turn (Hellkite Courser).
    r"|\bput a commander [^.\n]*\bfrom the command zone onto the battlefield\b"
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
# opponent or back to its owner, or another copy of a card, which a Commander
# deck can't have.
NOT_INTO_PLAY = re.compile(
    # Zara, Renegade Recruiter's creature is yours, "attacking that player or
    # a planeswalker they control".
    r"\bgraveyards?\b|\bthis card\b"
    r"|(?<!\bplaneswalker )\bthey control\b|\btheir hand\b"
    # Boldwyr Heavyweights has your opponents find a creature.
    r"|\bopponents? (?:may )?search(?:es)? their library\b"
    r"|\bunder (?:their|its|the)\b"
    r"|\bcards? named this\b|\b(?:with|has) the same name\b"
)


# Where the cards you don't put into play go: "put that card onto the
# battlefield and put all other cards revealed this way into your graveyard"
# (Gamekeeper). Telemin Performance puts theirs away first.
REST_TO_GRAVEYARD = re.compile(
    r"\band (?:put )?(?:the rest|all other cards revealed this way) into your "
    r"graveyard\b"
    r"|\bthat player puts all [a-z]+ cards revealed this way into their "
    r"graveyard, then\b"
)


# Green Sun's Zenith isn't free: it finds a creature that costs the X you pay.
FINDS_FOR_X = re.compile(
    r"\bsearch your library for [^.]*\bmana value x or less\b"
)


# Lands put into play are ramp, which has notes of its own (see
# extra_mana.land_mana).
LAND_CARD = re.compile(
    r"\b(?:land|plains|island|swamp|mountain|forest|gate|cave|desert) cards?\b"
)


OTHER_CARD = re.compile(
    r"\b(?:nonland|creature|permanent|artifact) cards?\b"
    # Braids, Conjurer Adept's "an artifact, creature, or land card".
    r"|\b(?:artifact|creature)(?:, \w+)*,? (?:and/or|and|or) land cards?\b"
    # Eivor, Wolf-Kissed's "a Saga card and/or a land card".
    r"|\ban? (?!land\b)\w+ card and/or a land card\b"
)


def _only_lands(text: str) -> bool:
    """Says whether the cards some rules text is about are all lands."""
    return bool(LAND_CARD.search(text)) and not OTHER_CARD.search(text)


def _into_play(ability: str) -> bool:
    """Says whether an ability has you put a card into play that isn't a land.

    Not what someone else puts there: the owner of a permanent hit by Chaos
    Warp ("they put it onto the battlefield").
    """
    for sentence in cardtext.sentences(REST_TO_GRAVEYARD.sub("", ability)):
        found = INTO_PLAY.search(sentence)
        if (
            found
            and not cardtext.someone_else(sentence, found.start())
            and not NOT_INTO_PLAY.search(sentence)
            and not _saves_little(sentence, ability)
            and not _only_lands(sentence)
        ):
            return True
    return False


# Words that mean a free card for you whatever else a line says: Walk with the
# Ancestors returns a card from your graveyard, then discovers. A card of yours
# that gains suspend is cast later for nothing (Jhoira of the Ghitu, The Tenth
# Doctor), and it isn't a spell you counter (Delay) or a creature you exile.
ALWAYS_FREE = re.compile(
    r"\bdiscover (?:x|\d+)\b|(?<!you )(?<!with )\bcascade\b"
    r"|\b(?:nonland card|card from your hand|exile (?:that card|the spell you "
    r"cast) with)\b[^\n]*\bgains? suspend\b"
    # Nexus of Becoming: a token as good as the card, for the card alone.
    r"|\bexile an? [^.\n]*\bcard from your hand\. if you do, create a token "
    r"that's a copy of the exiled card\b"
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
        if mana_sinks.sink(line):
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
        if _into_play(line):
            return True
    return False
