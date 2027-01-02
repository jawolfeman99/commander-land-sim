"""Reads a card's rules text the way every sorting rule needs it.

The sorter's rules (land_cards, ramp_cards, draw_cards, notes and the rest)
read a card's text in one form: lowercase, the card's own name as "this",
reminder text dropped, and keyword actions whose draw lives only in their
reminder text spelled out (investigate, the monarch: see keywords.py; impulse
draw is read as drawing). This module puts it in that form, and reads numbers
("three", X), counts ("draw two cards"), mana values and which face of a card
is played.

It also names the shapes the sorter passes around: Sorted (one card's
sorting), Entry (one line of the deck) and DeckCards (all of it).

Typical use:

    text = cardtext.text_of(card)
    cardtext.number("three")                  # 3
"""

import functools
import re
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from modules import keywords, scryfall, stages, wording

Card = scryfall.Card


# classify_card's answer: {"kind", "tapped", "fetch", "why"}.
Sorted = dict[str, Any]


# One line of the deck as build() sorts it: classify_card's answer plus
# "name" (Scryfall's), "listed_as" (as in the list), "qty", "mv",
# "card_colors", "pips" (see pips), "not_modeled", "does" and "too_cheap" (a
# notes.Note's text, does and too_cheap), for lands "makes" (land_colors) and
# "limited" (why limit_colors took some back), for card draw "waits_on"
# (draw_needs.depends_on), for one of a pair of partners "partner" (see
# partners.py), and for one your commander's text works with "wanted" (see
# commander_wants.py).
Entry = dict[str, Any]


class DeckCards(NamedTuple):
    """A whole deck's cards, for the rules that depend on the rest of it.

    Attributes:
        cards: Every card, commanders too, and how many the deck plays.
        commanders: Its commanders.
    """

    cards: list[tuple[Card, int]]
    commanders: list[Card]

    @property
    def size(self) -> int:
        """How many cards the deck has."""
        return sum(quantity for _, quantity in self.cards)


def known(names: Iterable[str], cards: Mapping[str, Card]) -> list[Card]:
    """Returns the cards with these names, without any that weren't found.

    Args:
        names: The names as listed: the commanders'.
        cards: {name as listed: card}.
    """
    return [cards[name] for name in names if name in cards]


_PERMANENT = ("Artifact", "Creature", "Enchantment", "Planeswalker", "Battle")


def is_permanent(type_line: str) -> bool:
    """Tells whether a card stays in play once you cast it; not a land."""
    return any(kind in type_line for kind in _PERMANENT)


def is_instant_or_sorcery(type_line: str) -> bool:
    """Tells whether a card does what it does once, and is gone."""
    return "Instant" in type_line or "Sorcery" in type_line


# "{T}: Add ...", also after "Choose a color." (Selvala, Eager Trailblazer).
# Not after other sentences: Selvala, Explorer Returned's mana depends on what
# a reveal turns up, and she's sorted by her sure thing, the draw.
# Also mana for a player you choose, yourself included: Victory Chimes' "{T}:
# A player of your choice adds {C}", Spectral Searchlight's "{T}: Choose a
# player. That player adds one mana".
MANA_ABILITY = re.compile(
    r"\{t\}(?:, [^:\n]*)?:(?: choose a (?:color|player)[^.\n]*\.)?[^\n.]*"
    r"\b(?:add|(?:a player of your choice|(?:that|target) player) adds)\b"
)


LAND_SEARCH = re.compile(
    r"search your library for "
    r"[^.]*\b(lands?|forest|plains|island|swamp|mountain|gate)\b"
)


# A count in rules text: "2", "x", "seven", "twenty-one", "one hundred". Any
# such word is matched here and read by number(), so no list of counts to
# keep up to date ("draw 67 cards" works as well as "draw seven cards").
COUNT = (
    r"(?:\d+|[a-z]+(?:-[a-z]+)?(?: hundred(?: and)?(?: [a-z]+(?:-[a-z]+)?)?)?)"
)


ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]


TENS = [
    "",
    "",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
]


WORD_VALUES = dict(
    {word: value for value, word in enumerate(ONES)},
    **{word: 10 * value for value, word in enumerate(TENS) if word},
    a=1,
    an=1,
)


# "Draw X cards": counted as a big draw, like the videos' draw-threes.
X_COUNT = 3


def number(words: str) -> int | None:
    """Reads a count written in rules text.

    Args:
        words: "67", "sixty-seven", "one hundred and five" or "x".

    Returns:
        The number (X counts as X_COUNT), or None if the words aren't a count.
    """
    words = words.strip().lower()
    if words.isdigit():
        return int(words)
    if words == "x":
        return X_COUNT
    if " hundred" in words:
        hundreds, _, rest = words.partition(" hundred")
        rest = rest.replace(" and ", " ").strip()
        hundred_count = number(hundreds)
        rest_count = number(rest) if rest else 0
        if hundred_count is None or rest_count is None:
            return None
        return 100 * hundred_count + rest_count
    total = 0
    for part in words.split("-"):
        if part not in WORD_VALUES:
            return None
        total += WORD_VALUES[part]
    return total


# Who draws, when it isn't you: "its controller may draw up to two cards"
# (Arcane Denial), "each opponent draws a card".
SOMEONE_ELSE = re.compile(
    r"\b(?:opponents?|controller|owner|that player|they|those players|"
    r"defending player|each other player)(?: may)?"
    # Lost Legacy: "that player shuffles, then draws"
    r"(?: [a-z]+,? then)? *$"
)


def someone_else(text: str, place: int) -> bool:
    """Says whether the words right before a place name another player.

    "Its controller draws two cards" isn't a draw of yours.
    """
    return bool(SOMEONE_ELSE.search(text[max(0, place - 30) : place]))


def sentences(text: str) -> list[str]:
    """Splits rules text at periods and line breaks."""
    return [
        sentence.strip()
        for sentence in re.split(r"[.\n]", text)
        if sentence.strip()
    ]


def counts(pattern: str, text: str, yours: bool = False) -> list[int]:
    """Finds every count a pattern matches in rules text.

    Args:
        pattern: A regular expression with one COUNT group.
        text: Rules text, as text_of gives it.
        yours: Skip the counts someone else gets (an opponent draws).

    Returns:
        The counts, in the order found.
    """
    found = [
        number(match.group(1))
        for match in re.finditer(pattern, text)
        if not (yours and someone_else(text, match.start()))
    ]
    return [value for value in found if value is not None]


def mana_made(text: str) -> int:
    """The most mana one "add ..." makes: {C}{C} is 2, "add three mana" is 3.

    "Add seven {R}" (Irencrag Feat) is 7.
    """
    most = 0
    for clause in re.findall(r"\badd ([^.]*)", text):
        leading = re.match(r"(?:\{[wubrgc]\})+", clause)
        symbols = (
            len(re.findall(r"\{[wubrgc]\}", leading.group(0))) if leading else 0
        )
        amounts = counts(rf"^({COUNT}) (?:mana\b|\{{[wubrgc]\}})", clause)
        most = max(most, symbols, *amounts)
    return most


def shown_name(name: str, listed_as: str) -> str:
    """Returns what to call a card in the report.

    Some printings go by another name: Knuckles's Gloves is The Reaver
    Cleaver. Whoever reads the report looks for the name in their list, so it
    comes first: "Knuckles's Gloves (The Reaver Cleaver)". A list that has
    only a card's front face, or spells it its own way (Fire/Ice, Lim-Dul's
    Vault), isn't calling it something else.

    Args:
        name: Scryfall's name.
        listed_as: The name in the list.
    """
    real, listed = (
        re.sub(r"[^a-z0-9]+", "", wording.without_accents(text).lower())
        for text in (name, listed_as)
    )
    if listed in real or real in listed:
        return name
    return f"{listed_as} ({name})"


def called(entry: Entry) -> str:
    """Returns what to call a sorted card in the report (see shown_name)."""
    name = str(entry["name"])
    return shown_name(name, entry.get("listed_as", name))


# "Search your library and/or graveyard for a creature card" (Finale of
# Devastation), "search your graveyard, hand, and/or library for".
_MORE_PLACES = re.compile(
    r"\b(search your )(?:(?:graveyard|hand),? (?:and/or )?)*library\b"
    r"(?:,? (?:and/or |and )?(?:graveyard|hand|outside the game))*(?= for\b)",
    re.I,
)


def library_only(text: str) -> str:
    """Reads a search of your library and more places as one of your library.

    What it finds is most often there, so the rules read only that wording.
    """
    return _MORE_PLACES.sub(r"\1library", text)


# A planeswalker's last ability takes most of a game to reach, so it isn't what
# the card is played for: "\u22128: You get an emblem with ..." (Huatli, Radiant
# Champion). One that takes ULTIMATE loyalty or more, or makes an emblem for
# less (Saheeli, Filigree Master). Not Gideon, Ally of Zendikar's "0: You get
# an emblem", which works at once.
ULTIMATE = 6
_MINUS = re.compile(r"^\u2212(\d+|X): (.*)\n?", re.M)
# "Grandeur \u2014 Discard another card named Korlash, Heir to Blackblade:
# Search your library": a Commander deck has only one of each card.
_SECOND_COPY = re.compile(r"^Grandeur \u2014 .*\n?", re.M)


def without_unreachable(text: str) -> str:
    """Drops the abilities you never get to use.

    That's a planeswalker's that needs many turns, and one that asks for a
    second copy of its card.
    """

    def kept(ability: re.Match[str]) -> str:
        cost, does = ability.groups()
        emblem = "you get an emblem" in does.lower() and cost not in "123X"
        far = cost != "X" and int(cost) >= ULTIMATE
        return "" if emblem or far else ability[0]

    return _SECOND_COPY.sub("", _MINUS.sub(kept, text)).rstrip("\n")


def without_reminders(text: str) -> str:
    """Drops the reminder text in parentheses."""
    return re.sub(r"\s*\([^)]*\)", "", text)


# "When Donnie & April enter", "whenever Aang and Katara enter or attack": a
# card named for several is still one card, so it's read as "this enters".
SEVERAL_DO = re.compile(
    r"\b(when(?:ever)? this) (enter|attack|die|deal|become)\b"
    r"(?:( or) (attack|block|die)\b)?"
)


# A name this short isn't read as the card's: it may be a letter of a cost.
# Matched as written, a longer one (Uro, Sam, Me) hasn't been mistaken for a
# word on any card.
MIN_SHORT_NAME = 1


def _own_names(card: Card) -> list[str]:
    """Returns the names a card's text calls it by, the longest first.

    A name before its comma ("Kaya" for "Kaya, Geist Hunter"), and what a legend
    is called without its title (see _names_of_legend).
    """
    names = []
    for name in card["name"].split(" // "):
        names.append(name.strip())
        short_name = name.strip().split(",")[0]
        if len(short_name) > MIN_SHORT_NAME:
            names.append(short_name)
    return names + _names_of_legend(card)


def _names_of_legend(card: Card) -> list[str]:
    """Returns the shorter names in the text of a legend with no comma.

    "Zur" for "Zur the Enchanter", "General Kudro" for "General Kudro of
    Drannith" and "Captain Kirk" for "Captain James T. Kirk". Not a first word
    that's also its type: "Sliver" in Sliver Queen's text means every Sliver.
    """
    face = playable_face(card)
    words = card["name"].split(" // ")[0].split()
    kinds = face["type_line"].split()
    if (
        "Legendary" not in kinds
        or not {"Creature", "Planeswalker"} & set(kinds)
        or "," in card["name"].split(" // ")[0]
        or words[0] in {"The", *kinds}
    ):
        return []
    shorter = [" ".join(words[:end]) for end in range(len(words) - 1, 1, -1)]
    return [*shorter, f"{words[0]} {words[-1]}", words[0]]


def text_of(card: Card) -> str:
    """Returns a card's rules text as the sorting rules read it.

    The text it's cast with (see playable_face), in lowercase, with the
    card's own name as "this", the reminder text in parentheses dropped
    (Dredge's "if you would draw a card" isn't card draw) and keyword actions
    spelled out (see spell_out).
    """
    text = library_only(
        without_unreachable(
            without_reminders(playable_face(card)["oracle_text"])
        )
    )
    # Matched as written (capitalized, whole words) so a card named "Hundred"
    # keeps the "one hundred" in its text.
    for name in _own_names(card):
        text = re.sub(rf"\b{re.escape(name)}\b", "this", text)
    one = SEVERAL_DO.sub(
        lambda says: (
            f"{says[1]} {says[2]}s"
            + (f"{says[3]} {says[4]}s" if says[3] else "")
        ),
        text.lower(),
    )
    return spell_out(one)


def as_printed(words: str, card: Card) -> str:
    """Returns words from a card's text with the capitals it has on the card.

    text_of is in lowercase, but a note quotes "if you control a Dragon".

    Args:
        words: Some words of text_of.
        card: The card.

    Returns:
        The same words if they aren't on the card as they stand.
    """
    text = playable_face(card)["oracle_text"]
    found = re.search(re.escape(words), text, re.I)
    return words[0] + found[0][1:] if words and found else words


# Wordings the rules don't know, and what they mean in words they do. The
# keywords' are in keywords.py.
REVEAL_UNTIL = (
    r"(?<!\bnonland and )\breveal cards from the top of your library until you "
    r"reveal {}[^.\n]*\bcards?\b[^.\n]*?"
    r"(?:\. (?!if\b)[^.\n]*)??(?:\. |, then )"
    r"put (?:that card|it|the [\w-]+ cards?(?: revealed this way)?"
    r"|all cards revealed this way) into your hand[^.\n]*"
)
SPELLED_OUT = [
    # The sims cast everything in your main phase (Precognitive Perception's
    # addendum), and "instead" takes the place of the sentence before it
    # (Careful Consideration).
    (
        r"\btarget player [^.\n]*\. if you cast this spell during your main "
        r"phase, instead that player\b",
        "target player",
    ),
    (r"\bif you cast this spell during your main phase, (?!instead\b)", ""),
    # A hand for one a card bigger (Chandra, Flamecaller, each turn).
    (
        r"\b(?:discard (?:all the cards in your hand|any number of cards)"
        r"|put any number of cards from your hand on the bottom of your "
        r"library), then draw that many cards plus one\b",
        "draw a card",
    ),
    # The creatures that hit your opponents are mostly yours (Gix, Yawgmoth
    # Praetor; Edric's text just says "you").
    (
        r"(\bto one of your opponents, )its controller may ([^.\n]*)\. "
        r"if they do, they draw\b",
        r"\1you may \2. if you do, you draw",
    ),
    # You're the player you choose (Fertilid, Restorative Technique).
    (
        r"\btarget player (?:gains \d+ life, then )?searches their library "
        r"for ([^.\n]*\bland cards?\b[^.\n]*?), puts (it|them)\b",
        r"search your library for \1, put \2",
    ),
    # Telling Time's "put one of those cards into your hand", said as Impulse
    # says it.
    (
        rf"\bput ({COUNT}|a card) of those cards into your hand\b",
        r"put \1 of them into your hand",
    ),
    # Expressive Iteration gets you a second card, to play this turn.
    (
        r"\bput one of them into your hand, ([^.\n]*)\bexile one of them\. "
        r"you may play the exiled card this turn\b",
        r"put two of them into your hand, \1exile none",
    ),
    # Florian, Voldaren Scion gets the best of a few, to play this turn. The
    # number to look at stays, as it can be 0.
    (
        rf"\blook at the top {COUNT} cards of your library(, where x is "
        r"[^.\n]*)?\. exile one of (?:those cards|them) (?:face down )?and put "
        r"the rest [^.\n]*\. you may play the exiled card\b[^.\n]*",
        r"draw a card\1",
    ),
    # Cards of your library put into your hand in other words. One pile of
    # Fact or Fiction's five is about two cards, whether you take it or an
    # opponent gives you "that pile" (Steam Augury). Not cards from your
    # graveyard (Split the Spoils).
    (
        r"\b(?:(?:target opponent|they) )?(?:reveal|looks? at|exile) the top "
        r"[^\n]*?\bcards of your library\b"
        r"[^\n]*?\bput (?:one|that) pile into your hand\b",
        "draw two cards",
    ),
    # Karn, Scion of Urza and Ashiok, Wicked Manipulator get one of two.
    (
        r"\b(?:reveal|look at) the top two cards of your library\. (?:an "
        r"opponent chooses one of them\. put that card|exile one of them and "
        r"put the other) into your hand\b",
        "draw a card",
    ),
    # Murmurs from Beyond gets two of three, and Guided Passage any three.
    (
        r"\breveal the top three cards of your library\. an opponent chooses "
        r"one of them\. put that card into your graveyard and the rest into "
        r"your hand\b",
        "draw two cards",
    ),
    (
        r"\breveal the cards in your library\. an opponent chooses from among "
        r"them an? [^.\n]*, an? [^.\n]*, and an? [^.\n]*\. you put the chosen "
        r"cards into your hand\b",
        "draw three cards",
    ),
    # Stargaze's X is yours to choose, and so is what Moonlight Bargain costs.
    (
        r"\blook at twice x cards from the top of your library\. put x cards "
        r"from among them into your hand\b"
        r"|\blook at the top \w+ cards of your library\. for each card, put "
        r"that card into your graveyard unless you pay \d+ life\. then put "
        r"the rest into your hand\b",
        "draw x cards",
    ),
    # Search for Blex: as many of the five as you like, for life.
    (
        rf"\blook at the top ({COUNT}) cards of your library\. you may put any "
        r"number of them into your hand\b",
        r"draw \1 cards",
    ),
    # You keep every card Genesis Ultimatum looks at, in play or in your hand,
    # and Make Your Own Luck's, one of them to cast later for nothing.
    (
        rf"(\b(?:look at|reveal) the top ({COUNT}) cards of your library\. "
        r"(?:[^.\n]*\bonto the battlefield and"
        r"|[^.\n]*\. if you do, it becomes plotted\. put)) "
        r"the rest into your hand\b",
        r"\1 draw \2 cards",
    ),
    # The same with the pile Abstract Performance leaves you: you cast one of
    # its cards for nothing, and the rest go to your hand.
    (
        rf"(\bexile the top ({COUNT}) cards of your library in a face-up pile\b"
        r"[^\n]*\blook at the cards in the other pile\. you may cast [^.\n]*\."
        r" put) the rest into your hand\b",
        r"\1 draw \2 cards",
    ),
    # Memories Returning: you get three of five, one at a time.
    (
        r"\breveal the top five cards of your library\. put one of them into "
        r"your hand\. then choose an opponent\.[^\n]*?\bthen you put one into "
        r"your hand\.[^\n]*?\bput the other into your hand\b",
        "draw three cards",
    ),
    # Itazura, Lingering Wick, after an opponent casts one of three.
    (
        r"\byou put a card from among them that wasn't cast this way into "
        r"your hand\b",
        "draw a card",
    ),
    # Ripples of Undeath: any of the three it mills.
    (
        rf"(\bmill {COUNT} cards\.[^\n]*?)"
        r"\bput a card from among those cards into your hand\b",
        r"\1draw a card",
    ),
    # Wall of Mourning hands you the cards it set aside, one each turn.
    (
        r"(\bexile a card from the top of your library face down\b[^\n]*\n"
        r"[^\n]*)\bput a card exiled with this \w+ into its owner's hand\b",
        r"\1draw a card",
    ),
    # Phyrexian Portal.
    (
        r"\btarget opponent looks at the top \w+ cards of your library and "
        r"separates them into two face-down piles\.[^\n]*?"
        r"\bfor a card, put it into your hand\b",
        "draw a card",
    ),
    # Soulfire Eruption's targets are yours to choose too.
    (
        r"\bfor each of them, exile the top card of your library, then [^.\n]*"
        r"\. you may play the exiled cards\b",
        "draw x cards",
    ),
    # Demonlord Belzenlok.
    (
        r"\bexile cards from the top of your library until you exile a "
        r"nonland card, then put that card into your hand\b",
        "draw a card",
    ),
    # Uro, Titan of Nature's Wrath is gone before it can attack, so what it does
    # when it "enters or attacks" happens once.
    (
        r"(\bsacrifice it unless it escaped\.\n)"
        r"whenever this enters or attacks\b",
        r"\1when this enters",
    ),
    # "Draw half X cards" (Hydroid Krasis), or 2 to the power of X
    # (Mathemagics): X is yours to choose, and you pay for it (see X_COUNT).
    (r"\bdraws? half x cards\b", f"draw {X_COUNT // 2} cards"),
    (r"\bdraws? 2\u02e3 cards\b", "draw x cards"),
    # You're a player too: "Whenever a player casts a spell, that player may
    # pay {2}. If the player does, they draw a card" (Unifying Theory).
    (
        r"(\bwhenever a player [^.\n]*?, )(?:that player|they) may pay "
        r"((?:\{[^}]+\})+)\. if (?:the|that) player does, they draw\b",
        r"\1you may pay \2. if you do, you draw",
    ),
    # You're one of the others when an opponent does it (Heartwood
    # Storyteller, Zenith Chronicler), as with Rhystic Study.
    (
        r"\bwhenever a player ([^.,\n]*, )each (?:other player|of that "
        r"player's opponents) (may draw|draw)s?\b",
        r"whenever an opponent \1you \2",
    ),
    # Cards exiled face down are still yours to play, for IMPULSE (Three
    # Wishes, Intet, the Dreamer).
    (
        r"\byou may look at (?:that card|those cards) for as long as "
        r"(?:it remains|they remain) exiled\. (?=(?:until [^.,\n]*, )?you may "
        r"play (?:that card|those cards)\b)",
        "",
    ),
    # Exerting happens each time it attacks (Watchful Naga, Anep).
    (
        r"\byou may exert ([^.\n]+?) as it attacks\. when you do,",
        r"whenever \1 attacks, you may exert it. if you do,",
    ),
    *keywords.SPELLED_OUT,
    # A beginning phase is your untap, upkeep and draw steps (Shadow of the
    # Second Sun, Sphinx of the Second Sun).
    (
        r"\bthere is an additional beginning phase after this phase\b",
        "untap all lands you control and draw a card",
    ),
    # "If you would scry a number of cards, draw that many cards instead"
    # (Eligeth, Crossroads Augur) draws each time you'd scry, as Lich does
    # each time you'd gain life.
    (
        r"\bif you would (scry|gain life)(?: a number of cards)?, "
        r"draw that many cards instead\b",
        r"whenever you \1, draw that many cards",
    ),
    # Manascape Refractor taps for what your lands do.
    (
        r"\bthis (?:\w+ )?has all activated abilities of all lands on the "
        r"battlefield\b",
        "{t}: add one mana of any color",
    ),
    # Leader, Super-Genius draws each time a creature of yours connives.
    (
        r"\bif a creature you control would connive, instead you draw a card\b",
        "whenever a creature you control connives, you draw a card",
    ),
    # Flameshape's "look at the top two cards of your library and exile them
    # face down" is exiling them, for IMPULSE. Kayla's Music Box exiles one.
    (
        rf"\blook at (the top (?:card|{COUNT} cards) of your library)"
        r"(?: and|, then) exile (?:it|them) face down",
        r"exile \1 face down",
    ),
    # Hex Magic draws a second hand, and you may still play the first.
    (
        r"\bexile all (?:the )?cards from your hand, then draw that many "
        r"cards\. (?=[^.\n]*\byou may play cards exiled this way\b)",
        "draw cards equal to the number of cards in your hand. ",
    ),
    # Allure of the Unknown gives an opponent one card of six.
    (
        r"\breveal the top \w+ cards of your library\. an opponent [^.\n]*, "
        r"then you put the rest into your hand\b",
        "draw x cards",
    ),
    # Impulse draw (see IMPULSE) from your graveyard (Ark of Hunger), or that
    # skips your lands (Exploratory Mission). Not one that costs you another
    # card or energy (The Infamous Cruelclaw).
    (
        r"\b(?:mill a card|exile cards from the top of your library until you "
        r"exile an? [^.\n]*\bcard)\. you may (?:play|cast) that card "
        r"(?:this turn|for as long as|until)\b[^.\n]*",
        "draw a card",
    ),
    # "Reveal cards from the top of your library until you reveal a creature
    # card. Put that card into your hand" (Yuna's Whistle, Abundant Harvest)
    # always gets you one, unlike a look at the top four. Not a land, which is
    # a land drop, nor a card you name, which is a tutor (Demonic
    # Consultation), nor in place of a draw (Abundance's "you may instead
    # choose land or nonland and reveal").
    (
        REVEAL_UNTIL.format("an? (?!(?:[^.\\n]* )?(?:land|name)\\b)"),
        "draw a card",
    ),
    (REVEAL_UNTIL.format("(two|three|four|x) "), r"draw \1 cards"),
    # The same for lands that go onto the battlefield (Clifftop Lookout,
    # Recross the Paths): as sure as a search. Not X of them, which waits for
    # something (The Ring Goes South), or your opponents' lands.
    (
        r"(?<!\bmay )\b(reveal|exile) cards from the top of your library until "
        r"you \1 (a|two|three) (land cards?)\. put (?:that card|those land "
        r"cards) onto the battlefield( tapped)?",
        r"search your library for \2 \3, put it onto the battlefield\4",
    ),
]


# Impulse draw, red's card draw: "Exile the top two cards of your library.
# Until the end of your next turn, you may play those cards" (Light Up the
# Stage, Outpost Siege, Laelia). A goldfish plays them like drawn cards. Only
# your own library: "each opponent's library" is stealing, not drawing.
# Also with a choice in between (Jaya, Fiery Negotiator: "Exile the top two
# cards of your library. Choose one of them. You may play that card this
# turn"), a count from the game (Dream Pillager: "exile that many cards from
# the top of your library"; Witch-king, Sky Scourge: "exile the top X cards of
# your library, where X is their total power"), or something else it does first
# (Daredevil, Man Without Fear: "If that card is a Hero card, Daredevil gets
# +2/+1 until end of turn"). Bruse Tarl's "otherwise, you may cast it" leaves
# out only the lands, and Synth Eradicator's "if you don't, you may play that
# card" is yours to choose. Not one you may play only if it's of a type
# (Hidetsugu and Kairi).
IMPULSE = re.compile(
    r"\bexile (?:the top (?:(?P<single>card)|(?P<count>that many|"
    + COUNT
    + r") cards) of your library"
    r"|(?P<many>that many) cards from the top of your library"
    r"|(?:a number of )?cards from the top of your library"
    r"(?P<equal> equal to [^.]*))"
    r"(?: face down)?(?P<where>, where x is [^.]*)?\.\s*"
    r"(?P<choice>choose one(?: of them)?\.\s*)?"
    r"(?:(?![^.]*\byou may\b)[^.]*\.\s*"
    r"(?=you may\b|until\b|otherwise, you may\b)"
    r"|you may [^.]*\.\s*(?=if you don't, you may\b))?"
    r"[^.]*?\byou may (?:look at and )?(?:play|cast) "
    r"(?:(?P<one>one of (?:them|those cards))|up to (?P<few>"
    + COUNT
    + r") of (?:them|those cards)|that card|those cards|the exiled cards?|"
    r"them|it|"
    r"cards exiled this way|"
    # "Them" on Apex of Power.
    r"spells from among (?:them|(?:those|the) (?:exiled )?cards))[^.]*"
)


def impulse_as_draw(match: re.Match[str]) -> str:
    """Rewrites one IMPULSE match as the draw it amounts to.

    One you may play for nothing (Mind's Desire) still says so.
    """
    if free := re.search(r"\byou may [^.]*\bwithout paying\b[^.]*", match[0]):
        return f"{_impulse_count(match)}. {free[0]}"
    return _impulse_count(match)


def _impulse_count(match: re.Match[str]) -> str:
    """Says how many cards one IMPULSE match draws."""
    if match["single"] or match["choice"] or match["one"]:
        return "draw a card"
    if match["equal"]:
        return f"draw cards{match['equal']}"
    if match["few"]:
        return f"draw {match['few']} cards"
    count = match["count"] or match["many"]
    return f"draw {count} cards{match['where'] or ''}"


# Whoever does it draws, you included: "Whenever a creature deals combat damage
# to one of your opponents, its controller may draw a card" (Edric, Spymaster of
# Trest), "Whenever a player plays a land, that player draws a card" (Horn of
# Greed). Not "whenever an opponent casts a spell" or "whenever one or more
# creatures an opponent controls".
ANYONE_DRAWS = re.compile(
    r"(\bwhenever an? (?!opponent\b)"
    r"(?:(?!\bopponents? controls?\b|\byou don't control\b)[^.\n])*?, )"
    r"(?:(?:its|that creature's) controller"
    r"|(?:that|the) (?:attacking )?player) ((?:may )?draw)s?\b"
)


# Everyone plays the cards they exile, you too: Rocco, Street Chef's "each
# player exiles the top card of their library. Until your next end step, each
# player may play the card they exiled this way".
_EVERYONE_EXILES = re.compile(
    r"\beach player exiles the top ([^.\n]*?cards?) of their library\."
    r"([^.\n]*?)\b(?:each player|players) may play (?:the )?cards? they "
    r"exiled this way\b(?!, and they can't play)"
)


# Every rule that reads a card asks for its text again, about 20 times a card.
@functools.lru_cache(maxsize=4096)
def spell_out(text: str) -> str:
    """Spells out keyword actions and impulse draw as plain card draw."""
    for pattern, meaning in SPELLED_OUT:
        text = re.sub(pattern, meaning, text)
    text = _EVERYONE_EXILES.sub(
        r"exile the top \1 of your library.\2you may play cards exiled this "
        r"way",
        text,
    )
    text = IMPULSE.sub(impulse_as_draw, text)
    text = ANYONE_DRAWS.sub(r"\1you \2", text)
    # Parley: "each player reveals the top card of their library, then draws a
    # card" (Alexander, Ship's Fool).
    text = re.sub(
        r"\b(each player reveals [^.\n]*?), then draws\b",
        r"\1. each player draws",
        text,
    )
    # "At the beginning of each player's draw step, that player draws an
    # additional card" (Howling Mine): "that player" is everyone, you included.
    # "May draw" too (Academy Loremaster), and "that player loses 2 life and
    # draws two cards" (Seizan, Perverter of Truth).
    # So does putting a card into play (Braids, Conjurer Adept).
    text = re.sub(
        r"(each player's [^.]*?)\bthat player may put\b",
        r"\1each player may put",
        text,
    )
    return re.sub(
        r"(each player's [^.]*?)\bthat player "
        r"(?:loses \d+ life and )?(?:draws|may draw)\b",
        r"\1each player draws",
        text,
    )


# The start of a row of a die's table, in groups: "1\u20149 | ", "20 | ",
# "15+ | ", "9 or less | ".
TABLE_ROW = r"^(\d+)(?:[\u2014\u2013-](\d+)|(\+| or less))? \| "


def abilities(text: str) -> list[str]:
    """Splits rules text into abilities, one per line.

    A modal card's bullet choices stay with the line that offers them (Black
    Market Connections), and a die's table with the roll (Mathise). A
    Spacecraft's "12+ | Flying" looks like a row, but nothing is rolled. The
    two sides of a card, joined by " // ", have abilities of their own.
    """
    result: list[str] = []
    for raw_line in re.split(r"\n| // ", text):
        line = raw_line.strip()
        if not line:
            continue
        is_choice = line.startswith("\u2022")
        is_row = re.match(TABLE_ROW, line) and re.search(
            r"\brolls?\b", result[-1] if result else "", re.I
        )
        if result and (is_choice or is_row):
            result[-1] += "\n" + line
        else:
            result.append(line)
    return result


def cost_value(mana_cost: str | None) -> int:
    """Returns the mana value of a printed cost.

    {2}{U}{U} is 4, {X} is 0, {W/U} is 1, {2/W} is 2.
    """
    total = 0
    for symbol in re.findall(r"\{([^}]+)\}", mana_cost or ""):
        first = symbol.split("/")[0]
        if first.isdigit():
            total += int(first)
        elif first not in ("X", "Y", "Z"):
            total += 1
    return total


# A colored mana symbol you need a color for: {G}, hybrid ({G/U}) or {2/W},
# which is cheapest with one white. Not a Phyrexian one, paid with life.
COLORED_SYMBOL = re.compile(r"\{(?:\d+/)?([WUBRG])(?:/([WUBRG]))?\}")


# {2/W} is one white mana or two of any, and a deck that may play the card may
# make white, so it pays the one: Kin-Tree Severance ({2/W}{2/B}{2/G}) for 3.
ONE_OR_MORE_SYMBOL = re.compile(r"\{(\d+)/[WUBRG]\}")


# A Phyrexian mana symbol, {B/P} or {G/U/P}: 2 life pays for it.
PHYREXIAN_SYMBOL = re.compile(r"\{[WUBRG](?:/[WUBRG])?/P\}")
LIFE_EACH = 2


def mana_to_pay(mana_cost: str | None) -> int:
    """Returns the least mana that pays a printed cost, with life if it can.

    {1}{B/P}{B/P} (Dismember) is 1: you have 40 life, and early on it's worth
    less than the mana. {2/W}{2/B}{2/G} is 3, one of each color.
    """
    phyrexian = PHYREXIAN_SYMBOL.findall(mana_cost or "")
    either = map(int, ONE_OR_MORE_SYMBOL.findall(mana_cost or ""))
    return cost_value(mana_cost) - len(phyrexian) - sum(n - 1 for n in either)


def front_face(card: Card) -> Card:
    """Returns a card's front: its first face or half, or the card itself."""
    return card["faces"][0] if card.get("faces") else card


# "Prototype {2}{R} \u2014 3/2": Blitz Automaton costs 7, but you may cast it as
# a smaller creature for this.
PROTOTYPE = re.compile(r"^Prototype (\{[^\n\u2014]*\})", re.M)


# "Suspend 4\u2014{U}": you pay {U}, and Ancestral Vision comes 4 turns later.
SUSPEND = re.compile(r"^Suspend (\d+)\u2014(\{[^\n\u2014(]*\})", re.M)


def _suspend(card: Card) -> re.Match[str] | None:
    """Finds the Suspend of a card with no mana cost, which has to use it.

    Rift Bolt can be cast for its mana cost as well, so it isn't one.
    """
    if front_face(card)["mana_cost"]:
        return None
    return SUSPEND.search(card["oracle_text"] or "")


def turns_late(card: Card) -> int:
    """Returns how many turns after you pay for it a card comes, or 0."""
    suspend = _suspend(card)
    return int(suspend[1]) if suspend else 0


def _cost_in_text(card: Card) -> str:
    """Returns the cost that rules text has you pay, or "".

    Prototype's smaller cost gets a card into play sooner, and a card with no
    mana cost is paid for with its Suspend cost.
    """
    prototype = PROTOTYPE.search(card["oracle_text"] or "")
    if prototype:
        return prototype[1]
    suspend = _suspend(card)
    return suspend[2] if suspend else ""


def paid_cost(card: Card) -> str:
    """Returns the mana cost you pay to cast a card, such as "{2}{G}{G}".

    A card with two faces or halves is read by its first, and one with a cost
    in its rules text by that (see _cost_in_text).
    """
    return _cost_in_text(card) or front_face(card)["mana_cost"] or ""


def life_paid(card: Card) -> int:
    """Returns the life you pay in place of a card's Phyrexian mana, or 0."""
    return LIFE_EACH * len(PHYREXIAN_SYMBOL.findall(paid_cost(card)))


def _mana_saved(card: Card) -> int:
    """Returns how much less mana than its mana value a card's cost takes."""
    cost = paid_cost(card)
    return cost_value(cost) - mana_to_pay(cost)


def least_mana(card: Card) -> int:
    """Returns the least mana that casts a card for its mana cost.

    An X in it is 0, Phyrexian mana is paid with life (4 for K'rrik, Son of
    Yawgmoth, whose mana value is 7), and {2/W} with one white (5 for Reaper
    King, whose mana value is 10). This is what a commander costs.
    """
    return int(card["cmc"]) - _mana_saved(card)


def pips(card: Card) -> list[str]:
    """Returns the colors that pay for each colored symbol in a card's cost.

    ["G", "G"] for {2}{G}{G}, ["WU"] for {1}{W/U}: either color pays, and
    ["W"] for {2/W}.
    Phyrexian mana needs none (see COLORED_SYMBOL).
    """
    return ["".join(found) for found in COLORED_SYMBOL.findall(paid_cost(card))]


# An X spell (Walking Ballista, Endless One) is cast for about 3 more.
X_CAST = 3


# A choice of a Spree card, with what it costs on top of the card's own mana
# value: Three Steps Ahead's "+ {2} \u2014 Draw two cards, then discard a card".
EXTRA_COST = re.compile(r"^\+ (\{[^\n\u2014]*\})[^\n]*", re.M)


# "As an additional cost to cast this spell, waterbend {5}" (Water Whip): the
# rest of what it costs. Not one you can pay another way ("sacrifice a creature
# or pay {3}", Bayou Groff).
FORCED_COST = re.compile(
    r"^As an additional cost to cast this spell, (waterbend|pay) "
    r"((?:\{[^}]+\})+)\.",
    re.M,
)


def _added_cost(card: Card) -> int:
    """Returns the mana a card's text adds to its cost, which you have to pay.

    Spree makes you pay for at least one of the card's choices, so the cheapest
    is added: Great Train Heist costs 2.
    """
    text = card["oracle_text"] or ""
    choices = map(mana_to_pay, EXTRA_COST.findall(text))
    forced = sum(
        mana_to_pay(cost) + (X_CAST if "{X}" in cost else 0)
        for _, cost in FORCED_COST.findall(text)
    )
    return min(choices, default=0) + forced


def spree_choices(card: Card) -> list[Card]:
    """Returns a Spree card once for each of its choices, with only that one."""
    text = card["oracle_text"] or ""
    return [
        card | {"oracle_text": choice[0]}
        for choice in EXTRA_COST.finditer(text)
    ]


def card_mana_value(card: Card) -> int:
    """Returns the mana you pay to cast a card.

    A split card (Fire // Ice) is cast one half at a time, but Scryfall adds
    both halves together (4): the cheaper half (2) is used. An X in the cost
    counts as X_CAST in all: Scryfall counts it as 0, and the sims would cast
    a Hangarback Walker for free. What its text has you pay on top is added
    (see _added_cost). A cost in the rules text (Prototype, Suspend) comes
    first. Phyrexian mana is paid with life, and {2/W} with one white (see
    mana_to_pay).
    """
    if in_text := _cost_in_text(card):
        return mana_to_pay(in_text)
    if card.get("layout") == "split" and card.get("faces"):
        halves = [
            mana_to_pay(face["mana_cost"])
            for face in card["faces"]
            if face["mana_cost"]
        ]
        if halves:
            return min(halves)
    cost = least_mana(card) + _added_cost(card)
    if "{X}" in (front_face(card)["mana_cost"] or ""):
        return cost + X_CAST
    return cost


def full_value(card: Card) -> int:
    """Returns a card's mana value as rules text counts it, however it's paid.

    Dismember is a spell with mana value 3, though you cast it for 1 mana, and
    Water Whip one with mana value 2, though you cast it for 7.
    """
    return card_mana_value(card) + _mana_saved(card) - _added_cost(card)


# Cards that turn into their back face during the game are played as the
# front face: Treasure Map is a 1-mana artifact, not the land it becomes.
FRONT_FACE_ONLY = ("transform", "flip", "meld")


def halves(card: Card) -> list[Card]:
    """Returns each half you can cast as a card of its own, or [] with one.

    Fire and Ice, a creature and its Adventure, or both faces of Kolvori, God
    of Kinship // The Ringhart Crest. Not a back face the card turns into.
    """
    faces = card.get("faces") or []
    if len(faces) < 2 or card.get("layout") in FRONT_FACE_ONLY:
        return []
    return [_alone(card, face) for face in faces]


def back_side(card: Card) -> Card | None:
    """Returns what a card turns into during the game, as a card of its own.

    Brigid, Doun's Mind, for Brigid, Clachan's Heart. None for a card that
    doesn't turn into anything.
    """
    faces = card.get("faces") or []
    if len(faces) < 2 or card.get("layout") not in FRONT_FACE_ONLY:
        return None
    return _alone(card, faces[1])


def _alone(card: Card, face: Card) -> Card:
    """Returns one face of a card as a card of its own."""
    return dict(
        card,
        layout="normal",
        faces=[],
        type_line=face["type_line"],
        oracle_text=face["oracle_text"],
        mana_cost=face["mana_cost"],
        cmc=cost_value(face["mana_cost"]),
        power=face.get("power"),
    )


def playable_face(card: Card) -> Card:
    """Returns the card as it's cast.

    That's the front face only for a transforming card, and only what it does
    from the start for one with later stages (see stages.split).
    """
    if card.get("layout") not in FRONT_FACE_ONLY or not card.get("faces"):
        start, later = stages.split(card["oracle_text"])
        return card | {"oracle_text": start} if later else card
    front = front_face(card)
    return dict(
        card, type_line=front["type_line"], oracle_text=front["oracle_text"]
    )
