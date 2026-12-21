"""Sorts each card into the kinds the earlier sims play with.

The sort reads each card's Scryfall text:

    lands       land (untapped), with "tapped" and "fetch" flags
    ramp        sol, rock, dork, growth (Rampant Growth), cultivate
    draw        cantrip, draw2, draw3, engine (repeatable draw), value (a
                creature that draws when it enters)
    spell       everything else, by mana value

These are plain text rules, so they get some cards wrong. Every card's kind
and the rule that picked it go into classification.csv; to fix one, add a
line to an overrides file:

    Brokers Hideout = land tapped fetch
    Smothering Tithe = rock
    Esper Sentinel = spell

and pass it with --overrides. Kinds: land, sol, rock, dork, growth,
cultivate, cantrip, draw2, draw3, engine, value, spell. Land flags: tapped,
fetch.

The module also reads what the sims need about the deck as a whole: the
commander's own ability (commander_ability), what can share the command zone
(commander_problem), deck-building rules from Rulebreaker commanders
(deck_rules), the one-copy rule (duplicates) and mana the sims can't play
(not_modeled).

Typical use:

    result = classify.classify_card(card)      # card from scryfall.lookup
    result["kind"], result["why"]              # "rock", "mana rock"
"""

import datetime
import itertools
import re
from collections.abc import Iterable, Sequence
from typing import Any

from modules import deckfile, scryfall

Card = scryfall.Card
# classify_card's answer: {"kind", "tapped", "fetch", "why"}.
Sorted = dict[str, Any]
# One line of the deck as build() sorts it: classify_card's answer plus
# "name" (Scryfall's), "listed_as" (as in the list), "qty", "mv",
# "card_colors", "not_modeled" and, for lands, "makes" (land_colors).
Entry = dict[str, Any]
# The deck as counts of each kind, what the sims read (see profile).
Profile = dict[str, Any]

KINDS = (
    "land",
    "sol",
    "rock",
    "dork",
    "growth",
    "cultivate",
    "cantrip",
    "draw2",
    "draw3",
    "engine",
    "value",
    "spell",
)
RAMP = ("sol", "rock", "dork", "growth", "cultivate")
DRAW = ("cantrip", "draw2", "draw3", "engine", "value")
PERMANENT = ("Artifact", "Creature", "Enchantment", "Planeswalker", "Battle")

# "{T}: Add ...", also after "Choose a color." (Selvala, Eager Trailblazer).
# Not after other sentences: Selvala, Explorer Returned's mana depends on what
# a reveal turns up, and she's sorted by her sure thing, the draw.
# Also mana for a player you choose, yourself included: Victory Chimes' "{T}:
# A player of your choice adds {C}", Spectral Searchlight's "{T}: Choose a
# player. That player adds one mana".
MANA_ABILITY = re.compile(
    r"\{t\}(?:, [^:\n]*)?:(?: choose a (?:color|player)[^.\n]*\.)?[^\n.]*"
    r"\b(?:add|(?:a player of your choice|that player) adds)\b"
)
# The top card of your library put into your hand: a draw in all but name
# (Necropotence, Ad Nauseam, Dark Confidant).
TOP_TO_HAND = re.compile(
    r"top card of your library[^.]*\.?[^.]*\binto your hand"
    # Teferi, Temporal Archmage: "Look at the top two cards of your
    # library. Put one of them into your hand and the other on the bottom"
    r"|top \w+ cards of your library\. "
    r"put (?:one|a card) of them into your hand"
    # Coiling Oracle: "Reveal the top card of your library. If it's a land
    # card, put it onto the battlefield. Otherwise, put that card into your
    # hand." Either way you get a card.
    r"|top card of your library\. if it's a land card,[^.]*\. [^.]*"
    r"\binto your hand"
)
# An ability you can use again and again: "cost: effect", where the cost is
# mana, tapping, life or the like (Griselbrand's "Pay 7 life: Draw seven
# cards"), tapping your creatures (Kumena's "Tap three untapped Merfolk you
# control:") or a planeswalker's plus or zero ability (Ob Nixilis
# Reignited's "+1: You draw a card", Vraska, Betrayal's Sting's "0: You draw
# a card").
ACTIVATED = re.compile(
    r"^[^:\n\"]*(?:\{[^}]+\}|\bpay\b|\bremove\b|\bexile\b|\bdiscard\b"
    r"|\bsacrifice\b|\btap [^:\n\"]*\buntapped\b|^\+\d+|^0)[^:\n\"]*:"
)
LAND_SEARCH = re.compile(
    r"search your library for "
    r"[^.]*\b(lands?|forest|plains|island|swamp|mountain)\b"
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
        if not (
            yours
            and SOMEONE_ELSE.search(
                text[max(0, match.start() - 30) : match.start()]
            )
        )
    ]
    return [value for value in found if value is not None]


def cards_drawn(text: str) -> int:
    """The most cards one "draw N cards" in text draws (0 if none)."""
    return max(
        counts(
            rf"\bdraws? (?:up to )?({COUNT}) (?:additional )?cards?\b",
            text,
            yours=True,
        ),
        default=0,
    )


# Cards a split into piles keeps: Fact or Fiction's five cards in two piles
# give you about two.
PILE_KEPT = 2


def cards_kept(text: str) -> int:
    """The most cards one "put N of them into your hand" keeps (0 if none).

    A pile put into your hand (Fact or Fiction) keeps PILE_KEPT.
    """
    piles = [PILE_KEPT] if "put one pile into your hand" in text else []
    return max(
        counts(rf"\bput ({COUNT}) of them into your hand", text) + piles,
        default=0,
    )


def lands_sacrificed(text: str) -> int:
    """Counts the lands a spell sacrifices to find lands.

    Crop Rotation sacrifices 1, Planar Engineering 2 (for four: still ramp),
    Scapeshift "any number" (counted as all it finds: no gain).

    Args:
        text: Rules text, as text_of gives it.

    Returns:
        How many lands it sacrifices (99 for "any number"), or 0.
    """
    found = re.search(
        rf"sacrifice (an?|any number of|{COUNT}) (?:\w+ )?lands?\b", text
    )
    if not found:
        return 0
    if found.group(1) == "any number of":
        return 99
    return number(found.group(1)) or 1


def lands_searched(text: str) -> int:
    """Counts the lands one library search finds (Cultivate: 2)."""
    return max(
        counts(
            rf"search your library for (?:up to )?({COUNT}) (?:basic )?"
            rf"(?:land|forest|plains|island|swamp|mountain)",
            text,
        ),
        default=1,
    )


def mana_made(text: str) -> int:
    """The most mana one "add ..." makes: {C}{C} is 2, "add three mana" is 3."""
    most = 0
    for clause in re.findall(r"\badd ([^.]*)", text):
        leading = re.match(r"(?:\{[wubrgc]\})+", clause)
        symbols = (
            len(re.findall(r"\{[wubrgc]\}", leading.group(0))) if leading else 0
        )
        amounts = counts(rf"^({COUNT}) mana\b", clause)
        most = max(most, symbols, *amounts)
    return most


YOU_DRAW_WORDS = r"(?:\b(?:you|target player|each player) draws|\bdraw) "
YOU_DRAW_FIXED = re.compile(
    YOU_DRAW_WORDS + r"(?:a card|cards|that many|an additional)"
)


def net_draw(words: str, drawn: int | None, discarded: int | None) -> str:
    """Rewrites looting that draws two or more beyond its discards.

    "Draw three cards, then discard a card" becomes "draw 2 cards"; anything
    else is returned as written.

    Args:
        words: The matched text.
        drawn: Cards it draws.
        discarded: Cards it discards.

    Returns:
        The text the draw rules read.
    """
    if drawn is None or discarded is None or drawn - discarded < 2:
        return words
    return f"draw {drawn - discarded} cards"


def put_back(drawn: int | None, returned: int | None) -> str:
    """Rewrites a draw that puts cards back as the cards it keeps.

    "Draw three cards, then put two back" becomes "draw a card"; keeping
    nothing becomes "look at cards" (no draw).

    Args:
        drawn: Cards it draws.
        returned: Cards it puts back.

    Returns:
        The text the draw rules read.
    """
    kept = (drawn or 0) - (returned or 0)
    if kept < 1:
        return "look at cards"
    if kept == 1:
        return "draw a card"
    return f"draw {kept} cards"


def you_draw(text: str) -> bool:
    """Tells whether the text has you (or a player you choose) draw.

    "Draw a card", "draw cards equal to" and "draw 67 cards" all count;
    "draw those cards" isn't a count.
    """
    return bool(
        any(
            not SOMEONE_ELSE.search(
                text[max(0, match.start() - 30) : match.start()]
            )
            for match in YOU_DRAW_FIXED.finditer(text)
        )
        or counts(
            YOU_DRAW_WORDS + rf"(?:up to )?({COUNT}) (?:additional )?cards?\b",
            text,
            yours=True,
        )
    )


def text_of(card: Card) -> str:
    """Returns a card's rules text as the sorting rules read it.

    Lowercase, with the card's own name as "this", the reminder text in
    parentheses dropped (Dredge's "if you would draw a card" isn't card draw)
    and keyword actions spelled out (see spell_out).
    """
    text = re.sub(r"\s*\([^)]*\)", "", card["oracle_text"])
    # Matched as written (capitalized, whole words) so a card named "Hundred"
    # keeps the "one hundred" in its text.
    for raw_part in [card["name"], *card["name"].split(" // ")]:
        name_part = raw_part.strip()
        if name_part:
            text = re.sub(rf"\b{re.escape(name_part)}\b", "this", text)
            # "Kaya" for "Kaya, Geist Hunter".
            short_name = name_part.split(",")[0]
            if len(short_name) > 3:
                text = re.sub(rf"\b{re.escape(short_name)}\b", "this", text)
    return spell_out(text.lower())


# Keyword actions whose card draw is only in their reminder text, which
# text_of drops: say it out loud so the draw rules see it. A Clue (Tireless
# Tracker's investigate) is a card for {2}; the monarch draws each end step.
SPELLED_OUT = [
    (r"\binvestigates?\b", "draw a card"),
    # Firebending N: "Whenever this creature attacks, add N {R}" (Tundra
    # Tank), mana that lives only in the reminder text.
    (
        r"\bfirebending (\d+|x)\b",
        r"whenever this creature attacks, add \1 mana",
    ),
    # A Junk token: "{T}, Sacrifice this token: Exile the top card of your
    # library. You may play that card this turn", impulse draw for later.
    (r"\bcreate (?:a|an|one) junk token\b", "draw a card"),
    (
        # Éomer, King of Rohan's "target player becomes the monarch": you.
        r"\b(?:you become|target player becomes) the monarch\b",
        "you become the monarch. "
        "at the beginning of your end step, draw a card",
    ),
]


# Impulse draw, red's card draw: "Exile the top two cards of your library.
# Until the end of your next turn, you may play those cards" (Light Up the
# Stage, Outpost Siege, Laelia). A goldfish plays them like drawn cards. Only
# your own library: "each opponent's library" is stealing, not drawing.
# Also with a choice in between (Jaya, Fiery Negotiator: "Exile the top two
# cards of your library. Choose one of them. You may play that card this
# turn") or a count from the game (Dream Pillager: "exile that many cards").
IMPULSE = re.compile(
    r"\bexile the top (card|(that many|" + COUNT + r") cards) of your library"
    r"(?: face down)?\.\s*(choose one of them\.\s*)?"
    r"[^.]*?\byou may (?:play|cast) "
    r"(one of (?:them|those cards)|that card|those cards|them|it|"
    r"cards exiled this way)[^.]*"
)


def impulse_as_draw(match: re.Match[str]) -> str:
    """Rewrites one IMPULSE match as the draw it amounts to."""
    if (
        match.group(1) == "card"
        or match.group(3)
        or match.group(4).startswith("one of")
    ):
        return "draw a card"
    if match.group(2) == "that many":
        return "draw that many cards"
    return f"draw {match.group(2)} cards"


def spell_out(text: str) -> str:
    """Spells out keyword actions and impulse draw as plain card draw."""
    for pattern, meaning in SPELLED_OUT:
        text = re.sub(pattern, meaning, text)
    text = IMPULSE.sub(impulse_as_draw, text)
    # "At the beginning of each player's draw step, that player draws an
    # additional card" (Howling Mine): "that player" is everyone, you included.
    return re.sub(
        r"(each player's [^.]*?)\bthat player draws\b",
        r"\1each player draws",
        text,
    )


def sentences(text: str) -> list[str]:
    """Splits rules text at periods and line breaks."""
    return [
        sentence.strip()
        for sentence in re.split(r"[.\n]", text)
        if sentence.strip()
    ]


def free_land_search(text: str) -> bool:
    """Tells whether a land finds another land for no mana.

    Evolving Wilds, Misty Rainforest and Brokers Hideout do. Urza's Cave or
    Myriad Landscape ({2} or {3} to search) are a later mana sink, not a fetch
    the turn you play it.
    """
    for line in text.split("\n"):
        search = LAND_SEARCH.search(line)
        if not search:
            continue
        before = line[: search.start()]
        if ":" not in before:
            # A trigger as it enters ("When this land enters, ..."), not
            # when it's destroyed (Flagstones of Trokair: an untapped Plains).
            if "enters" in before:
                return True
            continue
        cost = before[: before.index(":")]
        # Free unless the cost has a mana symbol other than {T}.
        return not re.search(r"\{(?!t\})[^}]+\}", cost)
    return False


def abilities(text: str) -> list[str]:
    """Splits rules text into abilities, one per line.

    A modal card's bullet choices stay with the line that offers them (Black
    Market Connections).
    """
    result: list[str] = []
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("\u2022") and result:
            result[-1] += "\n" + line
        else:
            result.append(line)
    return result


def mana_in(cost: str) -> int:
    """Mana symbols in a cost: "{2}{g}, {t}" is 3."""
    return sum(
        int(symbol) if symbol.isdigit() else 1
        for symbol in re.findall(r"\{([0-9]+|[wubrgcs](?:/[wubrgp2])?)\}", cost)
    )


def is_filter(ability: str) -> bool:
    """Tells whether a mana ability only changes the mana's color.

    It spends as much as it makes ("{2}, {T}: Add one mana of any color":
    Celestial Prism) or gives lands another color (Joiner Adept).
    """
    cost, _, effect = ability.partition(":")
    made = mana_made(effect)
    return bool(made and mana_in(cost) >= made) or bool(
        re.search(r'\blands\b[^"]*\bhave "', ability)
    )


def only_fixes_colors(text: str) -> bool:
    """Tells whether every ability that adds mana is a filter."""
    adding = [
        ability for ability in abilities(text) if re.search(r"\badd\b", ability)
    ]
    return bool(adding) and all(is_filter(ability) for ability in adding)


def lasting_mana(text: str) -> bool:
    """Tells whether a {T} mana ability can be used every turn on most spells.

    Not when it sacrifices something (Generator Servant, Orcish Lumberjack: a
    one-shot burst; Mana Vault, which doesn't untap), or makes mana for one
    kind of spell (Flamebraider: Elementals only; Heartwood Crafter: not from
    your hand). Creature-only mana (Somberwald Sage) still counts: most of a
    deck's spells can use it.
    """
    for ability in abilities(text):
        if not MANA_ABILITY.search(ability):
            continue
        cost = ability.split(":")[0]
        if "sacrifice" in cost or "exile this" in cost:  # Ether: one burst
            continue
        # A filter: "{2}, {T}: Add one mana" (Celestial Prism, Mana Cylix,
        # Fire Sprites) spends as much as it makes; lands that tap for any
        # color (Joiner Adept, Toxicrene) make no more mana than before. Mana
        # that can't be counted ("add {G} for each", Nyx Lotus) isn't one.
        if is_filter(ability):
            continue
        if "doesn't untap during your untap step" in text:
            continue  # Mana Vault, Grim Monolith: one burst
        if re.search(
            r"spend this mana only to "
            r"(?:cast (?!(?:a )?creature spells?)|activate)|"
            r"can't be spent to cast spells from your hand",
            ability,
        ):
            continue
        return True
    return False


# "This land enters tapped unless you control two or more basic lands"
# (Prairie Stream, the Eclipsed lands): how often that holds depends on the
# deck, so build decides (see tap_for_few_basics).
NEEDS_BASICS = re.compile(
    r"enters (?:the battlefield )?tapped unless you control two or more "
    r"basic lands"
)


def land_flags(card: Card) -> tuple[bool, bool, str]:
    """Reads whether a land enters tapped and whether it fetches.

    Returns:
        (tapped, fetch, why): why is the rule that decided, in words.
    """
    text = text_of(card)
    fetch = free_land_search(text)
    tapped = False
    why = "untapped land"
    for sentence in sentences(text):
        if "onto the battlefield tapped" in sentence and not fetch:
            continue  # a land it finds later, for mana
        if (
            "enters tapped" in sentence
            or "enters the battlefield tapped" in sentence
            or "onto the battlefield tapped" in sentence
        ):
            # "If you control two or more other lands, this land enters
            # tapped" (Hall of Storm Giants) is a condition too.
            if (
                "unless" in sentence
                or "if you don't" in sentence
                or "if you do not" in sentence
                or sentence.startswith("if ")
            ):
                why = "enters tapped only if a condition fails "
                why += "(counted untapped)"
                continue
            if sentence.startswith(
                ("creatures", "permanents", "artifacts", "lands your opp")
            ):
                continue
            tapped = True
            why = (
                "enters tapped"
                if "onto the battlefield" not in sentence
                else "fetches a land tapped"
            )
    if fetch and not tapped:
        why = "fetchland"
    return tapped, fetch, why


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


# An X spell (Walking Ballista, Endless One) is cast for about 3 more.
X_CAST = 3
# The priciest card counted as each kind of ramp; dearer ones are plain
# spells. "sol" is a rock this cheap that makes two or more mana; a mana
# creature past DORK_COST (up to RAMP_COST) is counted as a rock.
SOL_COST = 1
DORK_COST = 2
RAMP_COST = 4
# A spell drawing one card counts as a cantrip only this cheap.
CANTRIP_COST = 2
# One commander, or a pair (partners, a Background, Doctor's companion).
MAX_COMMANDERS = 2


def card_mana_value(card: Card) -> int:
    """Returns what you pay to cast a card.

    A split card (Fire // Ice) is cast one half at a time, but Scryfall adds
    both halves together (4): the cheaper half (2) is used. An X in the cost
    counts as X_CAST in all: Scryfall counts it as 0, and the sims would cast
    a Hangarback Walker for free.
    """
    if card.get("layout") == "split" and card.get("faces"):
        halves = [
            cost_value(face["mana_cost"])
            for face in card["faces"]
            if face["mana_cost"]
        ]
        if halves:
            return min(halves)
    front_cost = (
        card["faces"][0]["mana_cost"]
        if card.get("faces")
        else card["mana_cost"]
    )
    if "{X}" in (front_cost or ""):
        return int(card["cmc"]) + X_CAST
    return int(card["cmc"])


# Cards that turn into their back face during the game are played as the
# front face: Treasure Map is a 1-mana artifact, not the land it becomes.
FRONT_FACE_ONLY = ("transform", "flip", "meld")


def playable_face(card: Card) -> Card:
    """The card as it's cast: front face only for transforming cards."""
    if card.get("layout") not in FRONT_FACE_ONLY or not card.get("faces"):
        return card
    front = card["faces"][0]
    return dict(
        card, type_line=front["type_line"], oracle_text=front["oracle_text"]
    )


def two_halves(card: Card) -> Sorted:
    """Sorts a creature that comes with a one-shot spell, each half alone.

    An Adventure (Beanstalk Giant // Fertile Footsteps) or a prepare card
    (Studious First-Year // Rampant Growth). The creature's kind wins if it
    has one; otherwise the spell's. A prepare card's spell counts only if the
    creature "enters prepared": one that waits for a trigger (three creatures
    died this turn) may never cast it.
    """
    creature_face, spell_face = card["faces"]

    def half(face: Card, mana_value: float) -> Card:
        return dict(
            card,
            layout="normal",
            faces=[],
            type_line=face["type_line"],
            oracle_text=face["oracle_text"],
            mana_cost=face["mana_cost"],
            cmc=mana_value,
            power=face.get("power"),
        )

    creature = classify_card(half(creature_face, card["cmc"]))
    if creature["kind"] != "spell":
        return creature
    if card["layout"] == "prepare" and "enters prepared" not in text_of(
        half(creature_face, 0)
    ):
        return creature
    spell = classify_card(half(spell_face, cost_value(spell_face["mana_cost"])))
    if spell["kind"] == "spell":
        return creature
    how = "Adventure" if card["layout"] == "adventure" else "prepared"
    return dict(spell, why=f"its {how} spell: {spell['why']}")


def classify_card(card: Card) -> Sorted:
    """Sorts one card into the sims' kinds.

    Args:
        card: The card's data, as scryfall.lookup gives it.

    Returns:
        {"kind": one of KINDS, "tapped": bool, "fetch": bool (for lands),
        "why": the rule that decided, in words}.
    """
    if (
        card.get("layout") in ("adventure", "prepare")
        and len(card.get("faces") or []) == 2
    ):
        return two_halves(card)
    card = playable_face(card)
    type_line = card["type_line"]
    front_type = (
        card["faces"][0]["type_line"] if card.get("faces") else type_line
    )
    mana_value = card_mana_value(card)
    text = text_of(card)
    result: Sorted = {
        "kind": "spell",
        "tapped": False,
        "fetch": False,
        "why": "other spell",
    }

    land = _sort_land(card, front_type, text, result)
    if land is not None:
        return land
    if "playing for ante" in text:
        return dict(result, why="ante card (only in games played for ante)")
    return (
        _sort_ramp(text, front_type, mana_value, result)
        or _sort_draw(_draw_text(text), front_type, mana_value, result)
        or result
    )


def _sort_land(
    card: Card, front_type: str, text: str, result: Sorted
) -> Sorted | None:
    """Sorts a land (or a spell // land); None for any other card.

    A land that makes no mana (Glacial Chasm) is sorted as a plain spell.
    """
    type_line = card["type_line"]
    is_land = "Land" in front_type
    if (
        not is_land
        and card.get("layout") == "modal_dfc"
        and "Land" in type_line.split(" // ")[-1]
    ):
        is_land = True
        result["why"] = "spell // land, counted as a land"
    if is_land and not (
        MANA_ABILITY.search(text)
        or free_land_search(text)
        or LAND_SEARCH.search(text)
        or re.search(
            r"\b(?:plains|island|swamp|mountain|forest)\b", type_line.lower()
        )
        or "add" in text
        or "as a copy of" in text  # Vesuva copies a land
        # Multiversal Passage becomes the basic land type you choose.
        or "choose a basic land type" in text
    ):
        # The Tabernacle at Pendrell Vale, Glacial Chasm: a land that makes no
        # mana doesn't do a land's job, so it isn't counted as one.
        return dict(
            result, why="land that makes no mana (not counted as a land)"
        )
    if is_land:
        tapped, fetch, why = land_flags(card)
        result.update(kind="land", tapped=tapped, fetch=fetch)
        if result["why"] == "other spell":
            result["why"] = why
        return result
    return None


def _sort_ramp(
    text: str, front_type: str, mana_value: int, result: Sorted
) -> Sorted | None:
    """Sorts a mana rock, mana creature or land ramp; None if it isn't one."""
    is_creature = "Creature" in front_type
    is_artifact = "Artifact" in front_type
    is_permanent = any(card_type in front_type for card_type in PERMANENT)
    taps_for_mana = lasting_mana(text)
    is_instant_or_sorcery = "Instant" in front_type or "Sorcery" in front_type

    # Ramp. Not when it returns your lands as it enters (Khalni Gem: two
    # lands back to your hand pay for its mana); a Borderpost's alternative
    # cost or Sutina's attack trigger is a choice.
    if re.search(
        r"\bwhen this [^.]*\benters, return [^.]*\blands? you control to", text
    ):
        return None
    # A Sol Ring makes its two mana from the start, not once a condition
    # holds (Pyramid of the Pantheon: three paid activations first).
    sure_mana = mana_made(re.sub(r"[^\n]*\bactivate only if[^\n]*", "", text))
    if taps_for_mana and is_artifact and not is_creature:
        if mana_value <= SOL_COST and sure_mana >= 2:
            return dict(
                result, kind="sol", why="1-mana rock that makes two or more"
            )
        if mana_value <= RAMP_COST:
            return dict(result, kind="rock", why="mana rock")
    if taps_for_mana and is_creature and mana_value <= DORK_COST:
        return dict(result, kind="dork", why="mana creature")
    if taps_for_mana and is_creature and mana_value <= RAMP_COST:
        return dict(
            result,
            kind="rock",
            why="3- or 4-mana mana creature (counted like a rock)",
        )
    if re.search(
        r"enchant (land|forest|plains|island|swamp|mountain)", text
    ) and re.search(r"adds? an additional|additional \{", text):
        return dict(result, kind="dork", why="land aura that adds mana")
    # Land ramp: cheap, and not a swap (Crop Rotation sacrifices a land to
    # cast).
    if (
        is_instant_or_sorcery
        and LAND_SEARCH.search(text)
        and "onto the battlefield" in text
        and mana_value <= RAMP_COST
        and lands_searched(text) > lands_sacrificed(text)
        and not re.search(r"return [^.]*lands? you control", text)
    ):
        # Lands gained, not found: Harrow sacrifices one of its two.
        if lands_searched(text) - lands_sacrificed(text) >= 2:
            return dict(
                result, kind="cultivate", why="land ramp, two lands or more"
            )
        return dict(result, kind="growth", why="land ramp")
    if (
        is_instant_or_sorcery
        and mana_value <= RAMP_COST
        and "put a land card from your hand onto the battlefield" in text
    ):
        return dict(
            result,
            kind="growth",
            why="land ramp (an extra land from your hand)",
        )
    # A permanent that fetches a land when it enters, when you cast it, when
    # you sacrifice it, or in a Saga's first chapter (Sakura-Tribe Elder, Wood
    # Elves, Sowing Mycospawn, The Weatherseed Treaty); not a later trigger
    # (Kodama of the West Tree).
    fetching = [
        ability
        for ability in abilities(text)
        if LAND_SEARCH.search(ability)
        and "onto the battlefield" in ability
        and (
            re.match(r"when this (?:\w+ )?enters", ability)
            or re.match(r"when you cast this", ability)
            or re.match(r"i(?:, ii)? \u2014", ability)
            or re.match(r"sacrifice this[^:]*:", ability)
        )
    ]
    if is_permanent and mana_value <= RAMP_COST and fetching:
        if lands_searched(fetching[0]) - lands_sacrificed(fetching[0]) >= 2:
            return dict(
                result,
                kind="cultivate",
                why="land ramp, two lands or more (a permanent)",
            )
        return dict(
            result,
            kind="growth",
            why="land ramp (a permanent that fetches a land)",
        )
    return None


def _draw_text(text: str) -> str:
    """Rewrites a card's text so the draw rules see only real card draw.

    Returns:
        The text with looting, conditions and put-backs netted out.
    """
    # Draw. Looting (draw then discard) and one-shot "sacrifice: draw" don't
    # count, and neither does drawing as a trigger's condition ("Whenever you
    # draw a card, each opponent mills two": Psychic Corrosion).
    # The trigger word stays: Faerie Mastermind's "Whenever an opponent draws
    # their second card each turn, you draw a card" still draws every turn.
    # "The next time you would draw a card this turn, ... instead" (Words of
    # Wind, Mangara's Tome) replaces a draw; it doesn't add one.
    text = re.sub(
        r"\b(whenever|when|if|each time|the next time)\b([^,.\n]*),",
        lambda clause: (
            clause.group(1)
            + re.sub(r"\bdraws?\b", "[draw]", clause.group(2))
            + ","
        ),
        text,
    )
    # Drawing more than you discard is still card draw: Focus the Mind's
    # "draw three cards, then discard a card" nets two.
    # Rummaging is looting too: "you may discard a card. If you do, draw a
    # card" (Artist's Talent, Veronica) is one sentence for the check below.
    text = re.sub(
        r"\b(discard [^.\n]*)\. (if you do, (?:you )?draw)", r"\1, \2", text
    )
    # Others discarding isn't looting: Syphon Mind's "Each other player
    # discards a card. You draw a card for each card discarded this way"
    # draws one for each opponent.
    text = re.sub(
        r"\b(each (?:other player|opponent) discards [^.\n]*\. "
        r"you draw a card for each) card discarded this way",
        r"\1 opponent",
        text,
    )
    text = re.sub(
        rf"\bdraw ({COUNT}) cards?, then discard ({COUNT}) cards?",
        lambda m: net_draw(m.group(0), number(m.group(1)), number(m.group(2))),
        text,
    )
    # Putting cards back is the same: Brainstorm's "draw three cards, then put
    # two cards from your hand on top of your library" nets one, Aminatou's
    # "draw a card, then put a card from your hand on top" nets none.
    text = re.sub(
        rf"\bdraw ({COUNT}) cards?, then put ({COUNT}) cards? from your hand "
        rf"on (?:top|the bottom) of your library",
        lambda m: put_back(number(m.group(1)), number(m.group(2))),
        text,
    )
    # A "sacrifice this: draw" ability is read whole, not by sentence:
    # Chromatic Sphere's "{1}, {T}, Sacrifice this artifact: Add one mana of
    # any color. Draw a card." draws once. Unless it makes you the monarch,
    # a draw every turn (Denethor, Stone Seer).
    text = re.sub(
        r"[^\n]*\bsacrifice (?:this|it)\b[^:\n]*:(?![^\n]*\bthe monarch\b)"
        r"[^\n]*\bdraw[^\n]*",
        "",
        text,
    )
    return "".join(
        sentence
        for sentence in re.split(r"(?<=[.\n])", text)
        if not ("discard" in sentence and "draw" in sentence)
    )


def _sort_draw(
    text: str, front_type: str, mana_value: int, result: Sorted
) -> Sorted | None:
    """Sorts a draw spell or a permanent that draws; None if it doesn't.

    Args:
        text: The card's text as _draw_text rewrote it.
        front_type: The front face's type line.
        mana_value: The card's mana value.
        result: The base result to fill in.
    """
    is_creature = "Creature" in front_type
    is_permanent = any(card_type in front_type for card_type in PERMANENT)
    is_instant_or_sorcery = "Instant" in front_type or "Sorcery" in front_type
    if is_instant_or_sorcery:
        # A draw inside quotes is an ability the spell hands to a creature for
        # a turn (Unnatural Moonrise), not a draw from casting it.
        text = re.sub(r'"[^"]*"', "", text)
        # "Draw a card for each creature you control" (Collective Unconscious)
        # is counted like "draw X cards".
        if (
            cards_drawn(text) >= 3
            or any(
                not SOMEONE_ELSE.search(
                    text[max(0, match.start() - 30) : match.start()]
                )
                for match in re.finditer(
                    r"\bdraws? (?:cards equal to|a card for each)", text
                )
            )
            or (
                TOP_TO_HAND.search(text)
                and "repeat this process any number of times" in text
            )
        ):
            return dict(result, kind="draw3", why="draws three or more")
        if cards_drawn(text) == 2:
            return dict(result, kind="draw2", why="draws two")
        if cards_kept(text) >= 3:
            return dict(
                result,
                kind="draw3",
                why="puts three or more cards into your hand",
            )
        if cards_kept(text) == 2:
            return dict(
                result, kind="draw2", why="puts two cards into your hand"
            )
        if (
            you_draw(text) or TOP_TO_HAND.search(text)
        ) and mana_value <= CANTRIP_COST:
            return dict(
                result, kind="cantrip", why="cheap spell that draws a card"
            )
    if is_permanent:
        # Read ability by ability: the trigger and the draw must be the same
        # ability (The Master of Lake-town's "whenever" doesn't draw).
        draw_abilities = [
            ability
            for ability in abilities(text)
            if you_draw(ability) or TOP_TO_HAND.search(ability)
        ]
        if any(
            re.search(r"\bwhenever\b|\bat the beginning of\b", ability)
            or ACTIVATED.match(ability)
            for ability in draw_abilities
        ):
            return dict(result, kind="engine", why="draws more than once")
        entering = [
            ability
            for ability in draw_abilities
            if re.search(r"when (this|it)( \w+)? enters", ability)
        ]
        if is_creature and entering:
            return dict(
                result, kind="value", why="creature that draws when it enters"
            )
        # A noncreature permanent that draws as it enters is a draw spell that
        # stays around (Demonic Lore, Greed's Gambit).
        drawn = max((cards_drawn(ability) for ability in entering), default=0)
        if drawn >= 3:
            return dict(
                result, kind="draw3", why="draws three or more as it enters"
            )
        if drawn == 2:
            return dict(result, kind="draw2", why="draws two as it enters")
        if drawn == 1 and mana_value <= CANTRIP_COST:
            return dict(
                result,
                kind="cantrip",
                why="cheap permanent that draws a card as it enters",
            )
    return None


def apply_override(entry: Sorted, spec: str) -> None:
    """Replaces a card's sorting with an override such as "land tapped".

    Args:
        entry: The card's sorting, changed in place.
        spec: The kind, then any land flags ("tapped", "fetch") and, for a
            card whose cost the sims should read differently, a mana value
            ("spell 6" for Exsanguinate cast for 4).

    Raises:
        SystemExit: The kind isn't one of KINDS.
    """
    words = spec.lower().replace(",", " ").split()
    if not words or words[0] not in KINDS:
        raise SystemExit(
            f"Override {spec!r}: kind must be one of {', '.join(KINDS)}"
        )
    entry.update(
        kind=words[0],
        tapped="tapped" in words,
        fetch="fetch" in words,
        why="override",
    )
    # One or two plain digits: no card costs 100, and "²" isn't a number.
    values = [
        word
        for word in words[1:]
        if word.isascii() and word.isdigit() and len(word) <= 2
    ]
    if values:
        entry["mv"] = int(values[0])


def read_overrides(path: str | None) -> dict[str, str]:
    """Reads an overrides file of "Card name = kind flags" lines.

    Args:
        path: The file, or None for no overrides. "#" starts a comment.

    Returns:
        {lowercase card name: "kind flags"}.
    """
    overrides: dict[str, str] = {}
    if not path:
        return overrides
    with open(path, encoding="utf-8-sig") as overrides_file:
        for raw_line in overrides_file:
            line = raw_line.split("#")[0].strip()
            if "=" in line:
                name, spec = line.rsplit("=", 1)
                overrides[name.strip().lower()] = spec.strip()
    return overrides


def can_command(card: Card) -> bool:
    """Tells whether a card can be a commander.

    A legendary creature, a legendary Vehicle or Spacecraft with power and
    toughness, or a card that says it can be your commander. Only the front
    face counts: Westvale Abbey becomes a legendary creature, but it starts
    the game as a land, so it can't be a commander.
    """
    type_line = (
        card["faces"][0]["type_line"]
        if card.get("faces")
        else card["type_line"]
    )
    text = (
        card["faces"][0]["oracle_text"]
        if card.get("faces")
        else card["oracle_text"]
    )
    # Grist, the Hunger Tide: "As long as Grist isn't on the battlefield, it's
    # a 1/1 Insect creature in addition to its other types": a legendary
    # creature in the command zone.
    off_battlefield_creature = bool(
        re.search(r"isn't on the battlefield, it's an? [^.]*\bcreature\b", text)
    )
    # Since Edge of Eternities (2025): a legendary Vehicle or Spacecraft with
    # a printed power and toughness (Esika's Chariot, Starship Enterprise).
    power = (
        card["faces"][0].get("power")
        if card.get("faces") and card["faces"][0].get("power")
        else card.get("power")
    )
    vehicle = (
        bool(re.search(r"\b(?:Vehicle|Spacecraft)\b", type_line))
        and power is not None
    )
    # A meld result (Brisela, Titania, Gaea Incarnate) only exists on the
    # battlefield: no mana cost, never in the command zone.
    if (
        card.get("layout") == "meld"
        and not card.get("mana_cost")
        and "Creature" in type_line
    ):
        return False
    return (
        "Legendary" in type_line
        and ("Creature" in type_line or off_battlefield_creature or vehicle)
    ) or "can be your commander" in text


# Pairing abilities whose partner the card's text doesn't name (Comprehensive
# Rules 702.124): the other commander must be a legendary card of this card
# type with these subtypes ("exact": and no others). The other card's role
# name marks it in pairings. A new "Choose a ..." ability needs no entry: its
# reminder text names the subtype ("You can have a Background as a second
# commander").
TYPE_PAIRINGS: dict[str, tuple[str, tuple[str, ...], bool, str]] = {
    "chooses background": ("Enchantment", ("Background",), False, "background"),
    # "if the other is the Doctor": a Time Lord Doctor creature with no other
    # creature types (not Star Trek's doctors).
    "doctor's companion": (
        "Creature",
        ("Time", "Lord", "Doctor"),
        True,
        "doctor",
    ),
}
# A pairing whose reminder text this code can't read.
UNKNOWN_PAIRING = "unknown pairing"


def front_face(card: Card) -> Card:
    """Returns the face a card is in the command zone with (its front)."""
    return card["faces"][0] if card.get("faces") else card


def fits_type(
    card: Card, card_type: str, subtypes: Sequence[str], exact: bool
) -> bool:
    """Tells whether a card is a legendary card of a type with subtypes.

    Args:
        card: The card.
        card_type: A card type it must have ("Creature"), or "" for any.
        subtypes: Subtypes it must have, one word each.
        exact: It may have no other subtypes.
    """
    types, _, subs = front_face(card)["type_line"].partition("\u2014")
    words, sub_words = types.split(), subs.split()
    if "Legendary" not in words or (card_type and card_type not in words):
        return False
    if exact:
        return sorted(sub_words) == sorted(subtypes)
    return all(word in sub_words for word in subtypes)


def read_pairing(line: str, reminder: str) -> tuple[str, ...] | None:
    """Reads one line of a card's text as a pairing ability, or None.

    Args:
        line: The line without its reminder text ("Choose a Background").
        reminder: Its reminder text, without parentheses.
    """
    lower = line.lower().rstrip(".")
    partner_with = re.match(r"partner with (.+?)\.?$", line, re.IGNORECASE)
    group = re.match(r"partner\s*[\u2014-]\s*(.+?)\.?$", line, re.IGNORECASE)
    if partner_with:
        return ("partner with", partner_with.group(1))
    if group:
        return ("partner group", group.group(1).lower())
    if lower in ("partner", "friends forever", "doctor's companion"):
        return (lower,)
    # Volo, Itinerant Scholar prints "Choose a Background" with no reminder
    # text: a known ability is read without one.
    chooses = re.match(r"choose an? (.+)$", lower)
    if chooses and (
        f"chooses {chooses.group(1)}" in TYPE_PAIRINGS
        or re.search(r"as a second commander", reminder, re.IGNORECASE)
    ):
        return (f"chooses {chooses.group(1)}",)
    if re.search(
        r"two commanders if both have this ability", reminder, re.IGNORECASE
    ):
        return (lower,)
    if re.search(r"\b(?:two|second) commanders?\b", reminder, re.IGNORECASE):
        return (UNKNOWN_PAIRING, line)
    return None


def pairings(card: Card) -> list[tuple[str, ...]]:
    """Returns every way a card may share the command zone.

    Amy Pond is a Doctor's companion and has Partner with Rory Williams;
    Faceless One chooses a Background and is one. A new "Choose a ..." or
    "if both have this ability" pairing is read from its reminder text; one
    whose reminder text can't be read is ("unknown pairing", its line).

    Returns:
        Tuples: ("partner",), ("partner with", name), ("partner group",
        group), ("friends forever",), ("chooses background",), ("doctor's
        companion",), a new ability's name, ("unknown pairing", line), then
        the roles of TYPE_PAIRINGS the card fits: ("background",) or
        ("doctor",).
    """
    found: list[tuple[str, ...]] = []
    for raw_line in front_face(card)["oracle_text"].split("\n"):
        reminder = " ".join(re.findall(r"\(([^)]*)\)", raw_line))
        line = re.sub(r"\s*\([^)]*\)", "", raw_line).strip()
        ability = read_pairing(line, reminder)
        if ability:
            found.append(ability)
    for card_type, subtypes, exact, role in TYPE_PAIRINGS.values():
        if fits_type(card, card_type, subtypes, exact):
            found.append((role,))
    return found


def lets_join(card: Card, ability: tuple[str, ...], other: Card) -> bool:
    """Tells whether one of a card's pairing abilities lets another join it.

    Args:
        card: The card with the ability.
        ability: One of pairings(card).
        other: The other commander.
    """
    name = ability[0]
    # Secret Lair's reversible printings are named "Okaun, Eye of Chaos //
    # Okaun, Eye of Chaos"; Partner with names one face.
    if name == "partner with":
        return ability[1] == other["name"].split(" // ")[0] and (
            "partner with",
            card["name"].split(" // ")[0],
        ) in pairings(other)
    if name in TYPE_PAIRINGS:
        card_type, subtypes, exact, _ = TYPE_PAIRINGS[name]
        return fits_type(other, card_type, subtypes, exact)
    if name.startswith("chooses "):
        subtype = name.removeprefix("chooses ")
        return fits_type(other, "", subtype.title().split(), False)
    # A role ("background") is what another card chooses, not an ability:
    # two Backgrounds can't lead together.
    roles = {role for *_, role in TYPE_PAIRINGS.values()}
    if name == UNKNOWN_PAIRING or name in roles:
        return False
    # Partner, Friends forever, Partner-group (the same group) and any "if
    # both have this ability": the other has the same one.
    return ability in pairings(other)


def chosen_by_other(card: Card, commander_cards: Sequence[Card]) -> bool:
    """Tells whether another commander chooses this card ("Choose a ...").

    Such a card may lead without being a creature, as a Background does.
    """
    return any(
        lets_join(other, ability, card)
        for other in commander_cards
        if other is not card
        for ability in pairings(other)
        if ability[0] in TYPE_PAIRINGS or ability[0].startswith("chooses ")
    )


def commander_problem(commander_cards: Sequence[Card]) -> str:
    """Says why these can't be the commander(s) as listed, or "" if they can.

    Checks each card can lead (front face only) and that two commanders have
    a pairing ability that matches.
    """
    for card in commander_cards:
        if (
            card.get("layout") == "meld"
            and not card.get("mana_cost")
            and "Creature" in card["type_line"]
        ):
            return (
                f"{card['name']} can't be a commander: it's a meld result, "
                f"which only exists on the battlefield once two cards meld"
            )
        if (
            not can_command(card)
            and not is_background(card)
            and not chosen_by_other(card, commander_cards)
        ):
            front = (
                card["faces"][0]["type_line"]
                if card.get("faces")
                else card["type_line"]
            )
            front = front.split(" \u2014")[0].lower()
            return (
                f"{card['name']} can't be a commander: its front face is a "
                f"{front}, not a legendary creature (or a legendary Vehicle or "
                f"Spacecraft with power and toughness)"
            )
    if len(commander_cards) > MAX_COMMANDERS:
        return "a deck has at most two commanders"
    if len(commander_cards) < MAX_COMMANDERS:
        if commander_cards and is_background(commander_cards[0]):
            return (
                f"{commander_cards[0]['name']} is a Background: it needs a "
                f'commander that says "Choose a Background"'
            )
        return ""
    first, second = commander_cards
    for card, other in ((first, second), (second, first)):
        if any(lets_join(card, ability, other) for ability in pairings(card)):
            return ""
    for card in commander_cards:
        for ability in pairings(card):
            if ability[0] == UNKNOWN_PAIRING:
                return (
                    f"can't check that {first['name']} and {second['name']} "
                    f"can be commanders together: {card['name']}'s "
                    f'"{ability[1]}" pairs commanders in a way this code '
                    f"can't read"
                )
    return (
        f"{first['name']} and {second['name']} can't be commanders together: "
        f"two commanders need Partner, Partner with each other, Friends "
        f"forever, the same Partner\u2014group, a creature that chooses a "
        f"Background with a Background, or a Doctor with a Doctor's companion"
    )


def is_background(card: Card) -> bool:
    """Tells whether a card is a Background (it joins a commander)."""
    return "Background" in card["type_line"]


def is_companion(card: Card) -> bool:
    """Tells whether a card is a companion ("Companion — ...").

    A companion starts the game outside the deck.
    """
    return bool(
        re.search(
            r"^companion\b",
            card["oracle_text"],
            re.IGNORECASE | re.MULTILINE,
        )
    )


def can_lead(block_cards: Sequence[Card]) -> bool:
    """Tells whether these one or two cards can be the commander(s).

    A Background is only a commander next to a creature that says "choose a
    background".
    """
    if not block_cards or len(block_cards) > MAX_COMMANDERS:
        return False
    for card in block_cards:
        partner = [other for other in block_cards if other is not card]
        if can_command(card):
            continue
        if (
            is_background(card)
            and partner
            and "choose a background" in partner[0]["oracle_text"].lower()
        ):
            continue
        return False
    return True


# Commanders that change the deck-building rules (the Rulebreakers, so far).
# Each sentence that mentions "a deck with this commander", "is your
# commander" or "deck size" is read piece by piece; a piece no pattern
# explains makes the rule "unknown", and then the color check is skipped
# instead of guessing.
DECK_RULE_SENTENCE = re.compile(
    r"[^.]*\b(?:a deck with this commander|is your commander|deck size)\b"
    r"[^.]*"
)
ANY_COLOR_CARDS = re.compile(
    r"can have ((?:[\w-]+ )+?)cards"
    r"(?: with mana value (\d+) or (greater|less))? of any color identity"
)
# Clara Oswald, Faceless One, The Prismatic Piper: "If ~ is your commander,
# choose a color before the game begins": the chosen color joins the
# commander's color identity (Comprehensive Rules 903.4f), so every card may
# have one more color of your choice.
CHOSEN_COLOR = re.compile(r"choose a color before the game begins")
# A keyword or ability word before a dash: "Impossible Girl — If ..." The
# rule after it is read; "Companion — ..." is Yorion's or Lurrus's condition
# for being a companion, which says nothing about a commander's deck.
ABILITY_WORD = re.compile(r"^\s*((?:[\w']+ ){0,3}[\w']+) \u2014 ")
EXTRA_COLOR = re.compile(
    r"the color identity of ((?:[\w-]+ )+?)cards in your deck can include "
    rf"({COUNT}) colors? of your choice not in your commander's color identity"
)
FILLER = {
    "rulebreaker",
    "a",
    "deck",
    "with",
    "this",
    "commander",
    "can",
    "have",
    "and",
    "your",
    "if",
    "is",
    "the",
    "—",
    "-",
    "deck's",
    "also",
}


def card_kinds(words: str) -> list[list[str]]:
    """Splits a list of card types into groups.

    "artifact creature and equipment" becomes [["artifact", "creature"],
    ["equipment"]]: a card fits if every word of one group is in its type
    line (see fits).
    """
    return [
        group.split()
        for group in re.split(r"\s*(?:,|\band\b|\bor\b)\s*", words.strip())
        if group
    ]


def fits(card: Card, kinds: list[list[str]]) -> bool:
    """Tells whether a card's front type line matches one group of kinds."""
    type_line = card["type_line"].split(" // ")[0].lower()
    type_words = set(re.findall(r"[\w-]+", type_line))
    singular = {word[:-1] for word in type_words if word.endswith("s")}
    return any(
        all(
            word in type_words
            or word in singular
            or word.rstrip("s") in type_words
            for word in group
        )
        for group in kinds
    )


def deck_rules(commander_cards: Iterable[Card]) -> dict[str, Any]:
    """Reads what the commander(s) change about deck building.

    Args:
        commander_cards: The commander(s).

    Returns:
        A dict with these keys:
            any_lands: Lands of any color are legal.
            any_basics: Basic lands of any color are legal.
            any_color: [(kinds, mana value or None, at least)] for cards of
                any color identity.
            extra_color: [(kinds, how many)] extra colors of your choice.
            no_max_size: The deck has no maximum size.
            said: The rules read, in plain language.
            unknown: Sentences this code can't read.
    """
    rules: dict[str, Any] = {
        "any_lands": False,
        "any_basics": False,
        "any_color": [],
        "extra_color": [],
        "no_max_size": False,
        "said": [],
        "unknown": [],
    }
    for card in commander_cards:
        text = (
            card["oracle_text"]
            .lower()
            .replace(card["name"].lower(), "this commander")
        )
        for sentence in DECK_RULE_SENTENCE.findall(text):
            if "can be your commander" in sentence and "deck" not in sentence:
                continue
            ability_word = ABILITY_WORD.match(sentence)
            if ability_word and ability_word.group(1) == "companion":
                continue
            _read_rule(card["name"], sentence, rules)
    return rules


def _read_rule(name: str, sentence: str, rules: dict[str, Any]) -> None:
    """Adds what one deck-building sentence allows to rules (see deck_rules).

    Each part read is cut from the sentence; words left over that aren't
    FILLER make the sentence unknown.
    """
    rest = ABILITY_WORD.sub(" ", sentence)
    rest = _read_land_rules(name, rest, rules)
    rest = _read_any_color(name, rest, rules)
    rest = _read_extra_color(name, rest, rules)
    if CHOSEN_COLOR.search(rest):
        # Every card fits the empty group of kinds (see fits).
        rules["extra_color"].append(([[]], 1))
        rules["said"].append(
            f"{name}: you choose a color before the game, and it joins your "
            f"commander's colors"
        )
        rest = CHOSEN_COLOR.sub(" ", rest)
    if "has no maximum deck size" in rest:
        rules["no_max_size"] = True
        rules["said"].append(f"{name}: no maximum deck size")
        rest = rest.replace("has no maximum deck size", " ")
    leftover = [
        word for word in re.findall(r"[\w'—-]+", rest) if word not in FILLER
    ]
    if leftover:
        rules["unknown"].append(f"{name}: {sentence.strip()}")


def _read_land_rules(name: str, rest: str, rules: dict[str, Any]) -> str:
    """Reads "any land cards" and "any basic land cards"; returns the rest."""
    if re.search(r"can have any land cards", rest):
        rules["any_lands"] = True
        rules["said"].append(f"{name}: lands of any color are legal")
        rest = re.sub(r"can have any land cards", " ", rest)
    if re.search(r"(?:can have )?any basic land cards", rest):
        rules["any_basics"] = True
        rules["said"].append(f"{name}: basic lands of any color are legal")
        rest = re.sub(r"(?:can have )?any basic land cards", " ", rest)
    return rest


def _read_any_color(name: str, rest: str, rules: dict[str, Any]) -> str:
    """Reads cards of any color identity; returns the rest."""
    for match in ANY_COLOR_CARDS.finditer(rest):
        kinds = card_kinds(match.group(1))
        mana_value = int(match.group(2)) if match.group(2) else None
        at_least = match.group(3) != "less"
        rules["any_color"].append((kinds, mana_value, at_least))
        limit = (
            f" with mana value {mana_value} or {match.group(3)}"
            if mana_value is not None
            else ""
        )
        rules["said"].append(
            f"{name}: {match.group(1).strip()} cards{limit} "
            f"of any color are legal"
        )
    return ANY_COLOR_CARDS.sub(" ", rest)


def _read_extra_color(name: str, rest: str, rules: dict[str, Any]) -> str:
    """Reads extra colors of your choice; returns the rest.

    A count this code can't read is left in, so the sentence is unknown.
    """
    for match in EXTRA_COLOR.finditer(rest):
        how_many = number(match.group(2))
        if how_many is None:
            continue  # not a count: left for "unknown" below
        rules["extra_color"].append((card_kinds(match.group(1)), how_many))
        more = f"{match.group(2)} more color" + ("s" if how_many > 1 else "")
        rules["said"].append(
            f"{name}: {match.group(1).strip()} cards may have "
            f"{more} of your choice"
        )
    return EXTRA_COLOR.sub(
        lambda match: (
            " " if number(match.group(2)) is not None else match.group(0)
        ),
        rest,
    )


# Mana the sims have no card for. They play these as what classify_card
# says (a plain spell, or a land that makes one mana), so a deck full of them
# is faster in real games than the sims show.
COST_REDUCER = re.compile(
    r"\bspells?\b[^.]*\bcosts? (?:\{[^}]+\})+ less to cast"
)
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


def tap_mana(text: str) -> tuple[int, bool]:
    """Reads how much mana a card's {T} abilities make.

    A filter land's "{1}, {T}: Add {W}{U}" nets 1 mana, like any land, so it
    doesn't count.

    Returns:
        (the most mana from one "{T}: Add" ability with no mana in its cost,
        whether any "{T}: Add" ability adds "for each" something).
    """
    most, grows = 0, False
    for line in text.split("\n"):
        cost, colon, effect = line.partition(":")
        if not colon or "{t}" not in cost:
            continue
        # "For each" counts even with a cost: Cabal Coffers' {2} buys far
        # more.
        # "For each", "equal to", "where X is": more mana as the board grows
        # (Gaea's Cradle, Nykthos, Selvala, Heart of the Wilds).
        grows = grows or bool(
            re.search(
                r"\badd [^.]*\b(?:for each|equal to|where x is)\b", effect
            )
        )
        # Any mana symbol, hybrid too: Flooded Grove's "{G/U}, {T}: Add {G}{G}"
        # nets one mana, like any land.
        if not re.search(r"\{[0-9wubrgcsx](?:/[wubrgp2])?\}", cost):
            most = max(most, mana_made(effect))
    return most, grows


def not_modeled(card: Card, kind: str) -> str:
    """Says why the sims can't play a card the way it works.

    Args:
        card: The card.
        kind: Its kind, from classify_card or an override.

    Returns:
        What the card does and what it's played as, or "" if the sims play
        it as it works.
    """
    card = playable_face(card)
    text = text_of(card)
    front_type = (
        card["faces"][0]["type_line"]
        if card.get("faces")
        else card["type_line"]
    )
    if kind == "land":
        return _land_note(text)
    if kind in RAMP:
        return _ramp_note(card, kind, text)
    played_as = PLAYED_AS.get(kind, "card draw only")
    discount = own_discount(card)
    return (
        _one_shot_note(text, front_type, played_as)
        or _land_mana_note(text, kind, played_as)
        or _other_mana_note(text, played_as)
        or (
            f"can cost less than its mana value ({discount.lower()}), "
            f"played at its full cost as {played_as}"
            if discount
            else ""
        )
    )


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
    most, grows = tap_mana(text)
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
        LAND_SEARCH.search(text)
        and "onto the battlefield" in text
        and not free_land_search(text)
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
    if tap_mana(text)[1]:
        return (
            "makes more mana as the game goes on, "
            f"played as {SIM_RAMP[kind][2]}"
        )
    cost, adds, label = SIM_RAMP[kind]
    real_cost, real_adds = card_mana_value(card), max(tap_mana(text)[0], 1)
    if (real_cost, real_adds) != (cost, adds):
        return f"costs {real_cost} and adds {real_adds}, played as {label}"
    return ""


def _one_shot_note(text: str, front_type: str, played_as: str) -> str:
    """Names mana the sims can't spend: rituals, Treasure, cost reducers."""
    if any(word in front_type for word in ONE_SHOT_TYPES) and mana_made(text):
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

    "This spell costs {1} less" (Embercleave) is just its own cost, which
    the sims already use (see own_discount). Spells that gain affinity,
    convoke or improvise (Witherbloom, the Balancer; Fallaji Wayfarer) and
    life paid for mana (K'rrik, Son of Yawgmoth) count.
    """
    return bool(GIVES_DISCOUNT.search(text)) or any(
        COST_REDUCER.search(sentence)
        for sentence in re.split(r"[.\n]", text)
        if not sentence.strip().startswith("this")
    )


# Keywords that let a card cost less than its mana value, which the sims
# always pay in full.
DISCOUNTS = ("Affinity", "Convoke", "Improvise", "Delve")


def own_discount(card: Card) -> str:
    """Names the keyword that lets a card cost less than its mana value."""
    keywords = set(
        playable_face(card).get("keywords") or card.get("keywords") or []
    )
    return next((word for word in DISCOUNTS if word in keywords), "")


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
        + COUNT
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
        and not SOMEONE_ELSE.search(sentence.split("put")[0][-30:])
        for sentence in re.split(r"[.\n]", text)
    ):
        return (
            f"finds lands in a way the sims don't play, played as {played_as}"
        )
    return ""


def _other_mana_note(text: str, played_as: str) -> str:
    """Names any other mana a card makes that the sims don't play."""
    # Any other mana: an ability (Lotus Petal, Lion's Eye Diamond, a Spirit
    # Guide from your hand) or a trigger (Carpet of Flowers). Not a filter
    # or a land that taps for another color: no more mana than before.
    if not only_fixes_colors(text) and re.search(
        # "Adds" too: Gauntlet of Power's "its controller adds an additional
        # one mana", Tangleroot's "that player adds {G}".
        r"\badds? (?:\{|(?:" + COUNT + r" )?mana\b|an amount of|an additional"
        r"|one mana)",
        text,
    ):
        return f"makes mana in a way the sims don't play, played as {played_as}"
    return ""


# Cards exempt from the one-copy rule say so: "A deck can have any number of
# cards named Relentless Rats." / "...up to seven cards named Seven Dwarves."
COPIES_ALLOWED = re.compile(
    r"a deck can have (any number|up to (" + COUNT + r")) (?:of )?cards named"
)


def copies_allowed(card: Card) -> int | None:
    """Returns how many copies of a card a deck may hold.

    1 for most cards, None for no limit (basic lands, Relentless Rats), or
    the card's own number (Seven Dwarves).
    """
    if "basic" in card.get("type_line", "").lower():
        return None
    found = COPIES_ALLOWED.search(card.get("oracle_text", "").lower())
    if not found:
        return 1
    if found.group(1) == "any number":
        return None
    return number(found.group(2)) or 1


def unreleased(
    names: Iterable[str], cards: dict[str, Card], today: str | None = None
) -> list[list[str]]:
    """Finds previewed cards whose set isn't out yet.

    Such a card (The Darkhold before April 9, 2027) is not legal until its
    release day. A card that's legal already is never one, even when the
    printing Scryfall sends is a reprint from an unreleased set (Forest in
    a set coming out next year).

    Args:
        names: Card names as listed.
        cards: {name as listed: card}.
        today: The date as YYYY-MM-DD; today's date if not given.

    Returns:
        [[Scryfall name, release date]], sorted by name.
    """
    today = today or datetime.date.today().isoformat()
    found = {
        cards[name]["name"]: cards[name]["released_at"]
        for name in names
        if name in cards
        and cards[name].get("commander_legal") == "not_legal"
        and (cards[name].get("released_at") or "") > today
    }
    return [[name, found[name]] for name in sorted(found)]


def not_legal(
    names: Iterable[str], cards: dict[str, Card], today: str | None = None
) -> list[str]:
    """Finds cards that are never legal in Commander (not banned).

    Un-set acorn cards, Alchemy cards made for MTG Arena and playtest cards.
    Scryfall's per-card legality says so; unlike the banned list it doesn't
    change, so the cached card is good enough. Unreleased cards are left out
    (see unreleased).

    Returns:
        Their Scryfall names, sorted.
    """
    names = list(names)
    upcoming = {name for name, _ in unreleased(names, cards, today)}
    return sorted(
        {
            cards[name]["name"]
            for name in names
            if name in cards
            and cards[name].get("commander_legal") == "not_legal"
            and cards[name]["name"] not in upcoming
        }
    )


def duplicates(
    entries: Iterable[Entry],
    cards: dict[str, Card],
    commander: Iterable[str] = (),
    parsed: deckfile.ParsedList | None = None,
) -> list[tuple[str, int, int]]:
    """Finds cards listed more often than the one-copy rule allows.

    However they were spelled or split across lines. A commander listed again
    in the 99 counts as a second copy.

    Args:
        entries: The deck as build() sorted it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed.
        parsed: The list, to see the commander's own lines, which build()
            leaves out of entries.

    Returns:
        [(name, copies, copies allowed)], sorted by name.
    """
    totals: dict[str, int] = {}
    card_of: dict[str, Card] = {}
    for entry in entries:
        totals[entry["name"]] = totals.get(entry["name"], 0) + entry["qty"]
        card_of[entry["name"]] = cards[entry["listed_as"]]
    for name in commander:
        if name not in cards:
            continue
        listed = sum(
            quantity
            for block in (parsed["blocks"] if parsed else [])
            for quantity, listed_name in block
            if listed_name == name
        )
        # Under a Commander header the commander isn't in the blocks; found
        # from a block of its own (or named with --commander), one listing is
        # it.
        from_header = bool(parsed and name in (parsed.get("commander") or []))
        real = cards[name]["name"]
        totals[real] = totals.get(real, 0) + (
            listed + 1 if from_header else max(listed, 1)
        )
        card_of[real] = cards[name]
    found = []
    for name, copies in sorted(totals.items()):
        allowed = copies_allowed(card_of[name])
        if allowed is not None and copies > allowed:
            found.append((name, copies, allowed))
    return found


def outside_colors(
    entries: list[Entry],
    cards: dict[str, Card],
    commander: Iterable[str],
    rules: dict[str, Any] | None = None,
) -> list[str]:
    """Finds cards whose color identity isn't the commander's.

    After any rule the commander adds (see deck_rules). A rule that can't be
    read gives no warnings at all: better none than a wrong one.

    Args:
        entries: The deck as build() sorted it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed.
        rules: The commander's deck rules, if already read.

    Returns:
        The Scryfall names of the cards outside the colors.
    """
    allowed: set[str] = set()
    for name in commander:
        if name not in cards:
            return []
        allowed |= set(cards[name].get("color_identity", []))
    rules = rules or deck_rules([cards[name] for name in commander])
    if rules["unknown"]:
        return []

    def exempt(entry: Entry) -> bool:
        card = cards[entry["listed_as"]]
        front = card["type_line"].split(" // ")[0]
        if rules["any_lands"] and "Land" in front:
            return True
        if rules["any_basics"] and front.startswith("Basic Land"):
            return True
        for kinds, mana_value, at_least in rules["any_color"]:
            if fits(card, kinds) and (
                mana_value is None
                or (
                    entry["mv"] >= mana_value
                    if at_least
                    else entry["mv"] <= mana_value
                )
            ):
                return True
        return False

    outside = [
        entry
        for entry in entries
        if not set(entry["card_colors"]) <= allowed and not exempt(entry)
    ]
    # "One color of your choice" for some kinds of cards (Tolabow): choose
    # the extra color(s) most of those cards need, as the deck's builder
    # would have.
    for kinds, how_many in rules["extra_color"]:
        candidates = [
            entry for entry in outside if fits(cards[entry["listed_as"]], kinds)
        ]
        need: dict[str, int] = {}
        for entry in candidates:
            for color in set(entry["card_colors"]) - allowed:
                need[color] = need.get(color, 0) + entry["qty"]
        chosen = set(
            sorted(need, key=lambda color: (-need[color], color))[:how_many]
        )
        outside = [
            entry
            for entry in outside
            if not (
                entry in candidates
                and set(entry["card_colors"]) <= allowed | chosen
            )
        ]
    return [entry["name"] for entry in outside]


def find_commander(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    named: list[str] | None = None,
) -> list[str]:
    """Finds the commander(s) of a list.

    In order: named (--commander), a Commander header, a block of one or two
    legendary cards set apart by blank lines (the last such block, since
    Moxfield puts the commander at the end), or see listed_first_or_last.

    Returns:
        The commander name(s) as listed, or [] if none was found.
    """
    if named:
        return named
    if parsed["commander"]:
        return parsed["commander"]
    blocks = parsed["blocks"]
    if len(blocks) < 2:
        return listed_first_or_last(parsed, cards)
    candidates = [
        [name for _, name in block]
        for block in reversed(blocks)
        if sum(quantity for quantity, _ in block) <= MAX_COMMANDERS
        and all(name in cards for _, name in block)
        and can_lead([cards[name] for _, name in block])
    ]
    # A companion in a block of its own after the commander's (Lurrus after
    # Teysa) is the companion; it's the commander only if it's the sole
    # choice.
    if (
        len(candidates) > 1
        and len(candidates[0]) == 1
        and is_companion(cards[candidates[0][0]])
    ):
        return candidates[1]
    return candidates[0] if candidates else listed_first_or_last(parsed, cards)


def listed_first_or_last(
    parsed: deckfile.ParsedList, cards: dict[str, Card]
) -> list[str]:
    """Finds a commander on a list's first or last line, not set apart.

    Moxfield's export with set codes puts the commander on the first line
    ("1 Ms. Bumbleflower (BLC) 3", then the 99 in A-Z order). It's taken as
    the commander only if the list is exactly 100 cards, the rest are in
    alphabetical order and it isn't, it can be a commander, and every other
    card fits its colors. The same for the last line. Sets
    parsed["commander_from"] so the report can say it was a guess.

    Returns:
        [the commander's name], or [] if neither line qualifies.
    """
    entries = [
        (quantity, name)
        for block in parsed["blocks"]
        for quantity, name in block
    ]
    total = sum(quantity for quantity, _ in entries)
    if total != deckfile.STANDARD_DECK_SIZE or len(entries) < 3:
        return []

    def in_order(names: list[str]) -> bool:
        keys = [name.lower() for name in names]
        return sum(a > b for a, b in itertools.pairwise(keys)) <= 1

    names = [name for _, name in entries]
    for position, name, rest in (
        ("first", names[0], names[1:]),
        ("last", names[-1], names[:-1]),
    ):
        out_of_place = (
            name.lower() > rest[0].lower()
            if position == "first"
            else name.lower() < rest[-1].lower()
        )
        if not (
            out_of_place
            and in_order(rest)
            and name in cards
            and can_command(cards[name])
        ):
            continue
        identity = set(cards[name]["color_identity"])
        if all(
            set(cards[other]["color_identity"]) <= identity
            for other in rest
            if other in cards
        ):
            parsed["commander_from"] = position
            return [name]
    return []


def find_companion(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    commander: Iterable[str],
) -> list[str]:
    """Finds the companion(s), which sit outside the deck.

    From a Companion header, or a block of one companion card set apart that
    isn't the commander.
    """
    commander = list(commander)
    named = list(parsed.get("companion") or [])
    if len(parsed["blocks"]) > 1:
        for block in parsed["blocks"]:
            if len(block) == 1 and block[0][0] == 1:
                name = block[0][1]
                if (
                    name not in commander
                    and name in cards
                    and is_companion(cards[name])
                ):
                    named.append(name)
    return named


def build(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    commander: list[str],
    overrides: dict[str, str] | None = None,
) -> tuple[list[Entry], Profile]:
    """Sorts the 99 (or 98) and counts them up.

    Args:
        parsed: The list as deckfile read it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed; left out of the deck.
        overrides: From read_overrides.

    Returns:
        (one entry per line of the deck, the deck's profile).
    """
    overrides = overrides or {}
    entries = []
    overridden: set[str] = set()
    companion = find_companion(parsed, cards, commander)
    for block in parsed["blocks"]:
        for quantity, name in block:
            if name in commander or name in companion or name not in cards:
                continue
            card = cards[name]
            entry: Entry = {
                "name": card["name"],
                "listed_as": name,
                "qty": quantity,
                "mv": card_mana_value(card),
                "card_colors": card.get("color_identity", []),
            }
            entry.update(classify_card(card))
            spec = overrides.get(name.lower()) or overrides.get(
                card["name"].lower()
            )
            if spec:
                apply_override(entry, spec)
                overridden.add(name)
            entry["not_modeled"] = not_modeled(card, entry["kind"])
            if entry["kind"] == "land":
                entry["makes"] = land_colors(card)
            entries.append(entry)
    tap_for_few_basics(entries, cards, overridden)
    return entries, profile(
        entries, [cards[name] for name in commander if name in cards]
    )


def tap_for_few_basics(
    entries: list[Entry], cards: dict[str, Card], overridden: set[str]
) -> None:
    """Counts the lands that need two basic lands as tapped, if basics are few.

    A land that "enters tapped unless you control two or more basic lands"
    enters untapped more often than not on turns 2 to 6 only once more than
    half a deck's lands are basics: about one time in ten with 7 basics in
    36 lands, 45% with 18. So below that it's counted tapped, like a land
    that always enters tapped. An override ("land" with --as) is left alone.

    Args:
        entries: The deck's entries, as build makes them; changed in place.
        cards: {name as listed: card}.
        overridden: Names as listed that an override sorted.
    """
    lands = [entry for entry in entries if entry["kind"] == "land"]
    total = sum(entry["qty"] for entry in lands)
    basics = sum(
        entry["qty"]
        for entry in lands
        if "basic" in cards[entry["listed_as"]]["type_line"].lower()
    )
    if basics * 2 > total:
        return
    for entry in lands:
        card = cards[entry["listed_as"]]
        if (
            entry["listed_as"] not in overridden
            and not entry["tapped"]
            and NEEDS_BASICS.search(text_of(playable_face(card)))
        ):
            entry["tapped"] = True
            entry["why"] = (
                "enters tapped unless you control two basic lands, and "
                f"only {basics} of your {total} lands are basics "
                "(counted tapped)"
            )


WUBRG = "WUBRG"
BASIC_TYPES = {
    "plains": "W",
    "island": "U",
    "swamp": "B",
    "mountain": "R",
    "forest": "G",
}


def land_colors(card: Card) -> str:
    """Returns the colors a land can make, in WUBRG order.

    From Scryfall's produced_mana (Command Tower makes all five), its basic
    land types (a Breeding Pool is a Forest Island), or for a land that
    fetches, what it can find (Evolving Wilds: any basic, so every color).
    "" if only colorless.
    """
    card = playable_face(card)
    made = set(card.get("produced_mana") or []) & set(WUBRG)
    type_line = card["type_line"].lower()
    made |= {
        color
        for land_type, color in BASIC_TYPES.items()
        if land_type in type_line
    }
    if "choose a basic land type" in text_of(card):
        made |= set(WUBRG)  # Thran Portal: the type you pick
    # Up to ", put": Krosan Verge finds "a forest card and a plains card".
    search = re.search(
        r"search your library for ([^.]*?)\bcards?\b(?:(?!, put)[^.])*",
        text_of(card),
    )
    if search:
        found = search.group(0)
        named = {
            color
            for land_type, color in BASIC_TYPES.items()
            if land_type in found
        }
        made |= named or (set(WUBRG) if "land" in search.group(1) else set())
    return "".join(color for color in WUBRG if color in made)


def commander_ability(
    commanders: Iterable[Card],
) -> tuple[dict[str, Any], list[str]]:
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
        and for a pair "partner" and "together"; a line per commander saying
        what was counted).
    """
    cards = sorted(commanders, key=lambda card: -int(card["cmc"]))
    if len(cards) < 2:
        return card_ability(cards[0]) if cards else ({}, [])
    main, other = cards[0], cards[1]
    if is_background(main):
        main, other = other, main
    own, lines = card_ability(main)
    ability: dict[str, Any] = dict(own)
    together, together_lines = pair_ability(main, other)
    if is_background(other):
        partner: dict[str, Any] = {}
    else:
        partner, partner_lines = card_ability(other)
        lines += partner_lines
    partner["cost"] = int(other["cmc"])
    ability["partner"] = partner
    if together:
        ability["together"] = together
    lines.append(
        f"{main['name']} and {other['name']} are cast one at a time "
        f'({int(main["cmc"])} and {int(other["cmc"])} mana); "commander on '
        'turn" is the turn both are out'
    )
    return ability, lines + together_lines


def card_ability(card: Card) -> tuple[dict[str, int], list[str]]:
    """Reads what one commander does once it's cast (see commander_ability).

    Returns:
        (its ability, the lines saying what was counted).
    """
    ability: dict[str, int] = {}
    lines: list[str] = []
    kind = classify_card(card)["kind"]
    name = card["name"]
    draw_lines = [
        line
        for line in text_of(playable_face(card)).split("\n")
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
        lines.append(f"{name}'s draw costs mana each time, so it isn't counted")
    elif kind == "engine":
        ability["draws"] = ability.get("draws", 0) + 1
        lines.append(f"{name} draws an extra card each turn after it's cast")
    elif kind == "value":
        ability["cast_draw"] = ability.get("cast_draw", 0) + 1
        lines.append(f"{name} draws a card when it's cast")
    elif kind in ("sol", "rock", "dork") and re.search(
        r'\bha(?:ve|s) "\{t\}: add', text_of(playable_face(card))
    ):
        # Jaheira: 'Tokens you control have "{T}: Add {G}."'
        lines.append(
            f"{name} gives a mana ability to other permanents; not counted"
        )
    elif kind in ("sol", "rock", "dork"):
        most, grows = tap_mana(text_of(playable_face(card)))
        # Mana that grows with the board (Helga's "X, where X is its
        # power") starts at 1.
        mana = 2 if kind == "sol" else 1 if grows else max(1, most)
        ability["mana"] = ability.get("mana", 0) + mana
        lines.append(
            f"{name} adds {mana} mana each turn after it's cast"
            + (" (it can make more as the game goes on)" if grows else "")
        )
    elif kind in ("growth", "cultivate"):
        lines.append(
            f"{name}'s land ramp isn't counted (the sims have no land ramp "
            f"for a commander)"
        )
    note = _commander_note(card, kind)
    if note:
        lines.append(f"{name} {note}")
    discount = own_discount(card)
    if discount:
        # Witherbloom, the Balancer's affinity: often far less than 8.
        lines.append(
            f"{name} can cost less than its mana value "
            f"({discount.lower()}), which the sims don't play: they cast "
            "it at full cost, so it comes down later than in real games"
        )
    return ability, lines


# What a Background gives your commander: 'Commander creatures you own have
# "When this creature enters or leaves the battlefield, draw a card."'
GRANTED = re.compile(r"\bcommander creatures you own (?:get|have)\b[^\n]*")
# One partner exiles cards that the other lets you play (Pako, Arcane
# Retriever and Haldan, Avid Arcanist).
EXILES_TOP = re.compile(
    r"\bexile the top (?:card|" + COUNT + r" cards) of (?:your|each "
    r"player's|each opponent's|target (?:player|opponent)'s) librar(?:y|ies)"
)
PLAYS_EXILED = re.compile(
    r"\byou may (?:play|cast) [^.]*\bfrom among (?:the )?cards (?:you "
    r"exiled|exiled with)"
)


def pair_ability(main: Card, other: Card) -> tuple[dict[str, int], list[str]]:
    """Reads what two commanders do only once both are out.

    A Background gives its abilities to your commander (Candlekeep Sage's
    card when it enters, Folk Hero's card a turn), read here as the
    commander's own. A partner that exiles cards the other lets you play
    (Pako's "whenever this attacks, exile the top card of each player's
    library", Haldan's "you may ... cast noncreature spells from among cards
    you exiled") draws a card each time.

    Returns:
        (the ability, the lines saying what was counted).
    """
    for background, commander in ((other, main), (main, other)):
        granted = GRANTED.search(text_of(playable_face(background)))
        if is_background(background) and granted:
            gift = re.findall(r'"([^"]+)"', granted.group(0))
            card: Card = dict(
                commander,
                name=background["name"],
                oracle_text="\n".join(gift),
                card_faces=None,
                faces=None,
                keywords=[],
            )
            ability, lines = card_ability(card)
            lines = [
                line.replace(
                    background["name"],
                    f"{background['name']} (given to {commander['name']})",
                    1,
                )
                for line in lines
            ]
            return ability, lines
    for exiler, player in ((main, other), (other, main)):
        exile_line = next(
            (
                line
                for line in text_of(playable_face(exiler)).split("\n")
                if EXILES_TOP.search(line)
            ),
            "",
        )
        if exile_line and PLAYS_EXILED.search(text_of(playable_face(player))):
            each_turn = re.match(r"(?:whenever|at the beginning)", exile_line)
            what = "an extra card each turn" if each_turn else "a card once"
            return (
                {"draws": 1} if each_turn else {"cast_draw": 1},
                [
                    f"{exiler['name']} exiles cards that {player['name']} "
                    f"lets you play: counted as {what} once both are out"
                ],
            )
    return {}, []


def _commander_note(card: Card, kind: str) -> str:
    """Says what a commander does that the sims don't play, or "".

    The Ur-Dragon's eminence makes your spells cheaper; Vivi Ornitier and
    Kinnan make mana the sims have no card for. A rock's cost, the mana it
    adds and its own discount (affinity) are said by commander_ability, so
    those notes are left out.
    """
    text = text_of(playable_face(card))
    if makes_cheaper(text):
        return (
            "makes your spells cheaper, which the sims don't play (your deck "
            "is faster than they show)"
        )
    note = not_modeled(card, kind).split(", played ")[0]
    if not note or note.startswith(("costs ", "makes more mana", "can cost")):
        return ""
    if "the sims" in note:
        return f"{note} (your deck is faster than they show)"
    return (
        f"{note}, which the sims don't play (your deck is faster than they "
        "show)"
    )


# Spells costing this or more share the curve's top bucket, as in the curve
# video; a commander whose cost is unknown costs the videos' typical 4.
CURVE_TOP = 8
TYPICAL_COMMANDER = 4


def spell_curve(entries: list[Entry]) -> dict[int, int]:
    """Counts the plain spells by mana value: {mana value: count}.

    Free spells count as 1, and CURVE_TOP or more as CURVE_TOP.
    """
    curve: dict[int, int] = {}
    for entry in entries:
        if entry["kind"] == "spell":
            mana_value = min(CURVE_TOP, max(1, entry["mv"]))
            curve[mana_value] = curve.get(mana_value, 0) + entry["qty"]
    return curve


def lands_by_color(lands: list[Entry], colors: str) -> dict[str, int]:
    """Counts lands by the deck colors they make: {"GU": 6, "G": 15, "": 1}.

    Args:
        lands: The deck's land entries.
        colors: The deck's colors, such as "GU".
    """
    counts: dict[str, int] = {}
    for entry in lands:
        key = "".join(
            color for color in entry.get("makes", "") if color in colors
        )
        counts[key] = counts.get(key, 0) + entry["qty"]
    return counts


def profile(entries: list[Entry], commanders: list[Card]) -> Profile:
    """Counts the deck by kind: what run_sims.run_all reads.

    Args:
        entries: The deck as build() sorted it.
        commanders: The commander card(s).

    Returns:
        Counts of each kind ("lands", "rocks", "draw2"...), the spell curve
        ({mana value: count}), the commander's cost and ability, the deck's
        colors and how many lands make each of them.
    """

    def count(kind: str) -> int:
        return sum(entry["qty"] for entry in entries if entry["kind"] == kind)

    lands = [entry for entry in entries if entry["kind"] == "land"]
    nonland_values = [
        entry["mv"]
        for entry in entries
        if entry["kind"] != "land"
        for _ in range(entry["qty"])
    ]
    commander_cost = max(
        (int(card["cmc"]) for card in commanders), default=None
    )
    colored_pips = max(
        (
            len(re.findall(r"\{[WUBRG](?:/[WUBRGP])?\}", card["mana_cost"]))
            for card in commanders
        ),
        default=1,
    )
    deck: Profile = {
        "cards": sum(entry["qty"] for entry in entries),
        "lands": sum(entry["qty"] for entry in lands),
        "tapped": sum(entry["qty"] for entry in lands if entry["tapped"]),
        "fetches": sum(entry["qty"] for entry in lands if entry["fetch"]),
        "sol": count("sol"),
        "rocks": count("rock"),
        "dorks": count("dork"),
        "growth": count("growth"),
        "cult": count("cultivate"),
        "cantrip": count("cantrip"),
        "draw2": count("draw2"),
        "draw3": count("draw3"),
        "engine": count("engine"),
        "value": count("value"),
        "avg": sum(nonland_values) / len(nonland_values)
        if nonland_values
        else 0.0,
        "curve": spell_curve(entries),
        "commander": (
            commander_cost if commander_cost is not None else TYPICAL_COMMANDER
        ),
        "commander_known": commander_cost is not None,
        "commander_names": [card["name"] for card in commanders],
        "commander_costs": sorted(int(card["cmc"]) for card in commanders),
        "pips": max(1, colored_pips),
    }
    deck["commander_ability"], deck["commander_ability_notes"] = (
        commander_ability(commanders)
    )
    # Your colors (the commander's color identity) and how many lands make
    # which of them: {"GU": 6, "G": 15, "U": 14, "": 1}. For the missing
    # color sim.
    deck["colors"] = "".join(
        color
        for color in WUBRG
        if any(color in card["color_identity"] for card in commanders)
    )
    deck["land_colors"] = lands_by_color(lands, deck["colors"])
    deck["ramp"] = sum(
        deck[kind] for kind in ("sol", "rocks", "dorks", "growth", "cult")
    )
    deck["draw"] = sum(
        deck[kind] for kind in ("cantrip", "draw2", "draw3", "engine", "value")
    )
    return deck


def costs_text(deck: Profile) -> str:
    """Says what the commander costs: "5", or "3 and 5" for two."""
    costs = deck.get("commander_costs") or [deck["commander"]]
    return " and ".join(str(cost) for cost in costs)


def is_pair(deck: Profile) -> bool:
    """Tells whether the deck has two commanders (partners, a Background)."""
    return len(deck.get("commander_costs") or []) > 1


MIN_CARDS = 60  # fewer than this isn't a Commander deck to simulate


def fit_to(deck: Profile, size: int = deckfile.SIM_LIBRARY) -> Profile:
    """Scales a deck to a number of cards, keeping each kind's share.

    Shrunk for decks bigger than the sims' 99-card library (Whtz, the
    Bibliophile's 200+), grown for short lists (a 90-card list plays like 99
    cards in the same mix). Counts are rounded so they still add up to size.
    One card over or under is left alone: the sims cope with it, and it's
    usually a commander left in the list or a partner pair. Lists under
    MIN_CARDS are left alone too; analyze.py doesn't simulate them.

    Args:
        deck: The deck's profile.
        size: Cards to scale to.

    Returns:
        The scaled profile, with "fitted_from" set to the old count, or the
        same profile if it's left alone.
    """
    if size - 1 <= deck["cards"] <= size + 1 or deck["cards"] < MIN_CARDS:
        return deck
    groups: dict[Any, int] = {
        kind: deck[kind]
        for kind in (
            "lands",
            "sol",
            "rocks",
            "dorks",
            "growth",
            "cult",
            "cantrip",
            "draw2",
            "draw3",
            "engine",
            "value",
        )
    }
    groups.update(
        {
            ("curve", mana_value): count
            for mana_value, count in deck["curve"].items()
        }
    )
    exact = {key: count * size / deck["cards"] for key, count in groups.items()}
    fitted = {key: int(share) for key, share in exact.items()}
    # The largest remainders round up.
    by_remainder = sorted(exact, key=lambda key: fitted[key] - exact[key])
    for key in by_remainder[: size - sum(fitted.values())]:
        fitted[key] += 1
    small: Profile = dict(
        deck,
        cards=size,
        fitted_from=deck["cards"],
        curve={
            key[1]: count
            for key, count in fitted.items()
            if isinstance(key, tuple) and count
        },
        **{
            key: count
            for key, count in fitted.items()
            if not isinstance(key, tuple)
        },
    )
    for flag in ("tapped", "fetches"):
        small[flag] = min(
            small["lands"],
            round(deck[flag] * small["lands"] / deck["lands"])
            if deck["lands"]
            else 0,
        )
    small["ramp"] = sum(
        small[kind] for kind in ("sol", "rocks", "dorks", "growth", "cult")
    )
    small["draw"] = sum(
        small[kind] for kind in ("cantrip", "draw2", "draw3", "engine", "value")
    )
    return small
