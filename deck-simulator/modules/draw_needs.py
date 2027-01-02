"""What a draw engine waits for, and whether your deck gives it that.

The sims play a draw engine (a card that keeps drawing) as one extra card each
turn. Many only draw when something happens:

    a type of card       "Whenever a Vehicle you control enters, draw a card"
    a thing you do       "Whenever you gain life", "Whenever you face a dilemma"
    what no sim plays    combat, your opponents, life totals, your creatures
                         dying, what you sacrifice, doing something twice
                         in a turn, luck

A draw spell can depend on something too: how many it counts ("draw a card for
each creature you control").

Your deck answers the first two. This counts the cards that feed the engine,
and one with too few isn't counted as a draw engine. Nothing answers the last,
so the report names those cards and says that their count is a guess. Your
commander is held to the same, but it needs more: it's out nearly every game.

Typical use:

    need = draw_needs.need_of("Whenever you gain life, draw a card.")
    draw_needs.feeds(card, need)       # 0, 1, or REPEATS if it keeps doing it
    draw_needs.check_draws(entries, cards, deck, overridden)
    draw_needs.as_commander(card, deck).kind   # "engine", "value" or "spell"
"""

import re
from collections.abc import Callable, Iterable
from typing import NamedTuple

from modules import (
    card_types,
    cardsort,
    cardtext,
    draw_cards,
    draw_waits,
    scryfall,
    stages,
    wording,
)

# An engine needs at least one in this many of the deck's cards to feed it.
# You see 19 cards by turn 12, some before the engine is out, so with fewer it
# draws one or two: no better than a draw-two spell.
CARDS_PER_FEEDER = 10

# A card that feeds an engine turn after turn (a lifelink creature) counts as
# this many that do it once (a healing spell). Drawn at a random time, next to
# an engine cast on turn 3 at the earliest, it adds 5.1 times as many draws by
# turn 12.
REPEATS = 5

# Your commander is out nearly every game, so a card each turn has to be close
# to what it draws. Next to games where a 3 or 5-mana commander draws only as
# a card that feeds it is cast, a card each turn is as far off as a single
# card when 1 card in 4 feeds it, and further off with fewer.
CARDS_PER_COMMANDER_FEEDER = 4

# How many cards you see by turn 12, without any card draw.
CARDS_SEEN = 19

_LIMIT = re.compile(
    r"(mana value|power|toughness)(?: is)? (\d+) or (greater|less)"
)
# "A creature you control with defender" (Arcades), "with flash or haste".
_KEYWORD = re.compile(
    r"\b(?:deathtouch|defender|double strike|first strike|flash|flying|haste"
    r"|hexproof|indestructible|infect|lifelink|menace|reach|toxic|trample"
    r"|vigilance)\b"
)
# A draw that only some of the cards it waits for give: "draw a card if it
# has flying" (Miles "Tails" Prower), "if its power is 3 or greater" (Tribute
# to the World Tree).
_ONLY_IF = re.compile(r"\bdraw a card (if it(?:s| has) ([^.,\n]*))")


# An ability that works once for each card of a type: "Whenever a Vehicle you
# control enters" (Miles "Tails" Prower), "Whenever a creature you control
# dies". Not attacks and damage, which one creature can do every turn.
_ENTERS = re.compile(
    r"\b[Ww]henever [^.\n]*?\b(?:an?|another|one or more)(?: other)?"
    rf" ({card_types.TYPES}) you control(?: with ([^.,\n]*?))?"
    # Few enter "during combat" (The Blue Spirit), whatever your deck has.
    r" (?:enters?|dies?)\b(?! or\b| during combat\b)"
)
# "Whenever you cast an Aura, Equipment, or Vehicle spell" (Sram), "Whenever
# you cast a spell with mana value 5 or greater" (Up the Beanstalk), "Whenever
# a player casts an instant or sorcery spell" (Niv-Mizzet, Parun). Not "your
# second spell each turn" or "a spell that targets a creature": a card's type
# and cost don't say if it is one. "A creature spell of the chosen type" at
# least has to be a creature.
_CAST = re.compile(
    r"\b[Ww]henever [^.\n]*?\b(?:you cast|a player casts) (?:or copy )?"
    r"(?:an?|another|your first)"
    rf"(?: ({card_types.TYPES}))? spells?"
    r"(?: with ([^.,\n]*)| (?:of|that) [^.,\n]*)?(?: each turn)?,"
)
# "Whenever you sacrifice a creature" (Dina), "a permanent" (Korvold).
_SACRIFICE = re.compile(
    r"\b[Ww]henever you sacrifice (?:an?|another|one or more)(?: other)?"
    rf" ({card_types.TYPES})(?: with ([^.,\n]*))?"
)
_CARD_TRIGGERS = {"enters": _ENTERS, "cast": _CAST, "sacrifice": _SACRIFICE}


class _Thing(NamedTuple):
    """A thing you do that an ability can wait for.

    Attributes:
        waits: Finds an ability that waits for it, in lowercase.
        does: Finds an ability that does it, in lowercase, as _effects
            leaves it.
    """

    waits: re.Pattern[str]
    does: re.Pattern[str]


_THINGS = {
    "you gain life": _Thing(
        re.compile(
            r"\bwhenever you gain life\b"
            r"|\bif you(?:'ve)? gained (?:\w+ or more )?life this turn\b"
        ),
        re.compile(
            r"\b(?:you\b[^.]*\bgain|(?:target|each) player gains) "
            r"(?!control)[^.]*\blife\b|\blifelink\b|\bfood tokens?\b"
        ),
    ),
    # You face a dilemma as you choose modes, printed as a list of bullets.
    # Outpost Siege's "As this enchantment enters, choose Khans or Dragons"
    # has a list too, but those aren't modes.
    "you face a dilemma": _Thing(
        re.compile(r"\bwhenever you face a dilemma\b"),
        re.compile(
            r"^(?!as this )(?:.*\W)?choose\b.*\n\u2022|^spree\b|^tiered\b"
        ),
    ),
    # A spell's modes come first on their line; a trigger's come after what it
    # waits for (Riku of Many Paths).
    "you cast a modal spell": _Thing(
        re.compile(r"\bwhenever you cast a modal spell\b"),
        re.compile(r"^choose\b.*\n\u2022|^spree\b|^tiered\b"),
    ),
    "you discard a card": _Thing(
        re.compile(r"\bwhenever you discard\b"),
        re.compile(
            r"\bdiscard\b|\beach player\b[^.]*\bdiscards\b|cycling\b"
            r"|\bconnives?\b"
        ),
    ),
    "you win a coin flip": _Thing(
        re.compile(r"\bwhenever (?:you|a player) wins? a coin flip\b"),
        re.compile(r"\bflips? [^.]*\bcoins?\b"),
    ),
    "you roll dice": _Thing(
        re.compile(r"\bwhenever you roll\b"),
        re.compile(r"\brolls? [^.]*\b(?:d\d+|die|dice)\b"),
    ),
    "you clash": _Thing(
        re.compile(r"\bwhenever you (?:clash|win a clash)\b"),
        re.compile(r"\bclash\b"),
    ),
}


# What the report says about the card draw that depends_on something.
GUESS = (
    "The sims count each of these as a set number of cards (one extra card a "
    "turn for a card that keeps drawing). What they really draw depends on "
    "things no sim plays, so you may draw more or less"
)
# A draw that counts something, as it's printed: "draw a card for each creature
# you control", "draw cards equal to its power", "draw X cards, where X is the
# number of Vampires you control". X alone is the mana you pay, and you know
# how many opponents you have (Inspired Sphinx).
# A draw that comes once, if someone else lets you (Combustible Gearhulk).
_IF_THEY_LET_YOU = re.compile(
    r"\b(?:opponent|player) may have you draw\b", re.I
)
# The same, as one of the choices an opponent picks from (Fatal Lore).
_THEY_CHOOSE = re.compile(r"\bopponent chooses one \u2014\n((?:\u2022.*\n?)+)")
_COUNTS = re.compile(
    rf"\b[Dd]raws? ({cardtext.COUNT} cards? for each "
    r"(?!opponent\b(?! who\b))[^.,\n]+"
    r"|cards equal to (?!the number of opponents you have)[^.,\n]+"
    # "Draw X cards, then mill X cards, where X is" (Altar of the Wretched).
    r"|X cards(?:(?:, then| and) [^.,\n]*)?, where X is [^.,\n]+)"
)
# A spell's draw that comes when a creature dies: A Good Day to Die's "When that
# creature dies this turn, you draw a card".
_IF_ONE_DIES = re.compile(
    r"\b(?:when(?:ever)?|if) [^,.\n]*\bdie[sd]\b[^,.\n]*,", re.I
)
THEIR_CHOICE = "an opponent's choice"
OPPONENTS = "your opponents"
COMBAT = "combat"
# What the sims don't play, by what a triggered ability says it waits for:
# whether your creatures get through, and what anyone else does or has. No
# creature of yours dies, leaves or is sacrificed in them (Krav's "Sacrifice X
# creatures: Target player draws X cards"), and they don't count what you did
# earlier in a turn ("your second spell each turn").
_UNSEEN = {
    COMBAT: re.compile(
        # Kindred Discovery draws when "a creature you control" enters too.
        r"^(?!(?:an?|another|one or more) [^,]*\benters? or attacks?\b)"
        # It's up to your opponents whether they attack (Trouble in Pairs).
        r"(?!.*\b(?:opponents? attacks?|attacks? you)\b)"
        r".*\battack"
        r"|\bblock|\bcombat damage\b|\bis dealt\b"
        # "Deals 5 or more damage to a player" (Dragonborn Champion).
        r"|\bdeals? (?:\w+ or more )?damage\b"
    ),
    # Taii Wakeen: to a creature, by as much as its toughness. Niv-Mizzet,
    # Visionary: to an opponent.
    "dealing noncombat damage": re.compile(r"\bdeals? noncombat damage\b"),
    OPPONENTS: re.compile(
        r"\bopponents?\b|\bplayers? other than you\b|\battacks? you\b"
        r"|\banother player\b|\benchanted player\b"
        r"|\byou don't control\b|\bnot their turn\b"
        # "If you control the artifact with the greatest mana value" (Padeem):
        # of all artifacts, theirs too.
        r"|\bwith the greatest\b"
        # Shelob, Dread Weaver uses up what she took: "Put a creature card
        # exiled with this into its owner's graveyard: Draw a card."
        r"|\binto its owner's graveyard$"
    ),
    # Keranos, God of Storms draws again only for a land.
    "which card you reveal": re.compile(
        r"\byou reveal an? [^,]*\bcard this way\b"
    ),
    "life totals": re.compile(r"\blife total\b|\bor (?:less|more) life$"),
    "your creatures dying": re.compile(
        # "If a creature died this turn" (Faramir, Field Commander).
        r"(?<!enters or )\bdie[sd]?\b|\b(?:leaves?|left) the battlefield\b"
        r"|\bsacrifices? [^,]*\bcreatures?\b"
    ),
    "doing something twice in a turn": re.compile(
        r"\b(?:second|third) (?:spell|card|time)\b"
    ),
    # "Whenever one or more counters are put on this creature" (Danny Pink),
    # "whenever you put a +1/+1 counter on" (Terrasymbiosis).
    "putting counters on your cards": re.compile(
        r"\bcounters? (?:is|are) put on\b|\byou put [^,]*\bcounters? on\b"
    ),
    # Stormchaser Drake and Season of Growth: a card's kind doesn't say what
    # you point it at. Danitha, Sword of Hope draws for Equipment too, and
    # "a spell an opponent controls" is up to them.
    "what your spells target": re.compile(
        r"^(?!.*\bopponents?\b).*"
        r"\b(?:cast a spell (?:that|with)\b.*\btargets?|becomes? the target)\b"
    ),
    # Satoru, the Infiltrator: every creature the sims play is cast.
    "getting creatures into play without casting them": re.compile(
        r"\b(?:none of them were|wasn't|weren't) cast\b"
    ),
    # Combustible Gearhulk's "target opponent may have you draw three cards".
    THEIR_CHOICE: re.compile(r"^(?:may|may have you|a villainous choice)$"),
    # Cosima, God of the Voyage's voyage counters. Gwen Stacy's other side
    # uses them up: "Remove two counters from Ghost-Spider".
    "how many counters you have": re.compile(
        r"\bnumber of [\w+/-]+ counters\b|\bremove [^,\n]*\bcounters?\b"
    ),
}
# The same for a draw that only luck gives you (draw_cards.only_by_luck).
_LUCK = "luck"
# A list in what an ability waits for has commas of its own: "Whenever one or
# more Mutants, Ninjas, and/or Turtles you control ...,".
_LISTED = r"(?:(?:, [\w'-]+)+, (?:and/or|and|or) [^,\n]*)?"
# What an ability's draw depends on, in lowercase.
_DEPENDS_ON = re.compile(
    rf"(?:\bwhenever|^when) ([^,\n]*{_LISTED}),"
    r"|\bat the beginning of [^,.\n]*, if ([^,.\n]*)"
    # "If you attacked with two or more creatures this turn, draw a card."
    r"|\bif ([^,.\n]*),(?=[^.\n]*\bdraw)"
    # "Draw a card if your life total is greater than your starting life
    # total", "for each opponent who lost life this turn".
    r"|\bdraws? [^.\n]*?\b(?:if|unless|for each) ([^.\n]*)"
    r"|\bwhere x is ([^.\n]*)"
    r"|\bactivate only if ([^.\n]*)"
    # Someone else decides: "target opponent may have you draw a card".
    r"|\b(?:opponent|player) (may have you) draw\b"
    # "Target opponent may sacrifice two permanents. If they don't, you draw
    # two cards" (Rakdos, Patron of Chaos), "each opponent faces a villainous
    # choice \u2014 That player discards a card, or you draw a card". Cmdr.
    # Troi, Outgoing Empath says first what happens if they do.
    r"|\bopponent (?:whose turn it is )?(may) [^\n]*?"
    r"\. if (?:they|that player|a player) do"
    r"(?:es)?(?:n't)?,[^.\n]*\byou (?:may )?draw\b"
    r"|\bfaces (a villainous choice)\b[^.\n]*\byou draw\b"
    # What "it" is, an opponent has: "Exile target card from an opponent's
    # graveyard. If it's a creature card, draw a card" (Negative Zone Portal).
    r"|\b(opponent's [^.\n]*)\. if it's [^,.\n]*, (?:you )?(?:may )?draw\b"
    # "Each opponent draws a card. You draw a card for each card drawn this
    # way" (Struggle for Project Purity).
    r"|\b(opponent draws) [^.\n]*\. you draw [^.\n]*\bthis way\b"
    # "{2}, Sacrifice another creature: Draw a card."
    # "Remove two counters from this creature: Draw a card."
    # "Put a card an opponent owns from exile into that player's graveyard:"
    r"|^([^:\n]*\b(?:sacrifice|remove|put)\b[^:\n]*):"
)


class Need(NamedTuple):
    """What a draw ability works once for each of.

    Attributes:
        words: What it waits for, in the card's words: "a Vehicle you control
            enters", "you gain life".
        how: "enters" if it needs cards or tokens to enter (or die), "cast" if
            it needs you to cast them, "sacrifice", or a key of _THINGS.
        types: The types it needs, as printed: "Aura, Equipment, or Vehicle".
            "" if any will do.
        limit: The mana value, power, toughness or keyword it needs, or "".
        anyone: Whether your opponents can do it too: "a player casts".
    """

    words: str
    how: str
    types: str = ""
    limit: str = ""
    anyone: bool = False


def _can_check(limit: str) -> bool:
    """Tells whether _within can tell which cards are within a limit."""
    return bool(_LIMIT.search(limit) or _KEYWORD.search(limit))


def need_of(ability: str) -> Need | None:
    """Returns what an ability works once for each of, or None.

    Args:
        ability: One ability of a card, as it's printed.
    """
    # Idol of Oblivion and Bennie Bracks wait for a token to enter, too.
    ability = ability.replace(
        "if you created a token this turn",
        "whenever a token you control enters",
    )
    for thing, (waits, _) in _THINGS.items():
        if waits.search(ability.lower()):
            return Need(thing, thing)
    for how, pattern in _CARD_TRIGGERS.items():
        if found := pattern.search(ability):
            types, limit = (part or "" for part in found.groups())
            words = re.split(r"[Ww]henever ", found.group(0))[-1].rstrip(",")
            only_if = _ONLY_IF.search(ability, found.end())
            if only_if and _can_check(only_if.group(2)):
                words = f"{words}, {only_if.group(1)}"
                limit = only_if.group(2)
            limit = limit if _can_check(limit) else ""
            # "Whenever you cast a spell": all of them do.
            if not types and not limit:
                return None
            anyone = words.startswith("a player ")
            return Need(words, how, types, limit, anyone)
    return None


def _within(limit: str, sizes: dict[str, str], keywords: str) -> bool:
    """Tells whether a card is within "power 2 or less" or "flash or haste".

    A size that isn't a number (a token's power is X) gets the benefit of the
    doubt.

    Args:
        limit: The limit, as it's printed.
        sizes: The card's mana value, power and toughness.
        keywords: Its keywords, in lowercase.
    """
    if wanted := _KEYWORD.findall(limit):
        return any(word in keywords for word in wanted)
    found = _LIMIT.search(limit)
    size = sizes.get(found.group(1), "") if found else ""
    if not found or not size.isdigit():
        return True
    if found.group(3) == "greater":
        return int(size) >= int(found.group(2))
    return int(size) <= int(found.group(2))


def _is_one(card: scryfall.Card, need: Need) -> bool:
    """Tells whether a card is what an ability needs."""
    sizes = {
        "mana value": str(cardtext.full_value(card)),
        "power": str(card.get("power")),
        "toughness": str(card.get("toughness")),
    }
    keywords = " ".join(card.get("keywords") or []).lower()
    # A card with a prepared spell on it, as an Adventure's type line says.
    also = " prepared" if card.get("layout") == "prepare" else ""
    return _within(need.limit, sizes, keywords) and any(
        card_types.is_type(
            need.types, face["type_line"] + also, card.get("colors") or []
        )
        for face in card.get("faces") or [card]
        # You play a land; you don't cast it.
        if need.how != "cast" or "Land" not in face["type_line"]
    )


# Tokens printed with only a name (Treasure, Food, a Clue) are artifacts by
# the rules of the game, all but the Roles, which are Auras.
_NAMED_TOKEN = re.compile(r"\b(?!Role\b)[A-Z][\w'-]+ tokens?\b")


def _makes_one(ability: str, need: Need) -> bool:
    """Tells whether an ability, as printed, makes a token another needs."""
    # Pongify's "its controller creates" and a gift's "they create" are theirs.
    for words, more in re.findall(
        r"(?<!they )\b([Cc]reate [^.\n]*\btokens?\b)([^.\n\"]*)", ability
    ):
        type_line = f"{words} token"
        if _NAMED_TOKEN.search(words):
            type_line += " Artifact"
        elif "Role token" in words:
            type_line += " Enchantment Aura"
        size = re.search(r"(\w+)/(\w+)", words)
        power, toughness = size.groups() if size else ("", "")
        sizes = {"mana value": "0", "power": power, "toughness": toughness}
        colors = [
            card_types.COLORS[word]
            for word in words.split()
            if word in card_types.COLORS
        ]
        # "Tokens with flying and crew 3".
        if _within(need.limit, sizes, more) and card_types.is_type(
            need.types, type_line, colors
        ):
            return True
    return False


def _sacrifices(card: scryfall.Card, ability: str, need: Need) -> bool:
    """Tells whether an ability has you sacrifice what another waits for.

    You sacrifice Treasure and the like to use them, and a Saga after its
    last chapter: its reminder text says "Sacrifice after III", unless it
    turns into something else.
    """
    to_use = _NAMED_TOKEN.search(ability) or "acrifice this token" in ability
    if to_use and _makes_one(ability, need):
        return True
    return any(
        _is_one(card, need)
        if words.startswith(("this", "it", "after"))
        else "permanent" in words or card_types.is_type(need.types, words, [])
        for words in re.findall(
            r"(?<!they )(?<!player may )(?<!opponent may )"
            r"\b[Ss]acrifice (?!this token)([^.:,\n]*)",
            ability,
        )
    )


def _repeats(type_line: str, ability: str) -> bool:
    """Tells whether an ability works turn after turn.

    Args:
        type_line: The type line of the card, or of its face with the ability.
        ability: The ability, in lowercase.
    """
    if any(kind in type_line for kind in ("Instant", "Sorcery", "Saga")):
        return False
    if re.search(r"\bwhenever\b|\bat the beginning of\b", ability):
        return True
    return not re.search(
        r"\bwhen\b|\b(?:sacrifice|exile|discard) this (?!token)|cycling\b"
        r"|\bas (?:an additional cost|this)\b",
        ability,
    )


def _effects(ability: str) -> str:
    """Returns what an ability does, without what it waits for.

    "Whenever you gain life," doesn't gain any, and neither does "If you would
    gain life, you gain twice that much life instead" (Rhox Faithmender).
    """
    return re.sub(
        r"\b[Ii]f [^,.\n]*\bwould\b[^.\n]*"
        r"|\b(?:[Ww]henever|[Ww]hen|[Ii]f) [^,.\n]*,",
        "",
        ability,
    )


def _with_clues(text: str) -> str:
    """Spells out "investigate": it makes a Clue, as its reminder says."""
    return re.sub(r"\b[Ii]nvestigate\b", "create a Clue token", text)


def feeds(card: scryfall.Card, need: Need) -> int:
    """Says how well a card feeds an ability.

    Args:
        card: The card.
        need: What the ability needs, as need_of gives it.

    Returns:
        0 if it doesn't, 1 if it does once, REPEATS if it keeps doing it.
    """
    best = int(need.how in ("enters", "cast") and _is_one(card, need))
    for face in card.get("faces") or [card]:
        text = _with_clues(face["oracle_text"])
        for ability in cardtext.abilities(text):
            does = _effects(ability)
            if need.how == "enters":
                fed = _makes_one(does, need)
            elif need.how == "sacrifice":
                fed = _sacrifices(card, does, need)
            elif need.how in _THINGS:
                fed = bool(_THINGS[need.how].does.search(does.lower()))
            else:
                fed = False
            if fed and _repeats(face["type_line"], ability.lower()):
                return REPEATS
            best = max(best, int(fed))
    return best


def _draws(text: str) -> bool:
    """Tells whether part of an ability, as printed, draws cards."""
    text = cardtext.spell_out(text.lower())
    return draw_cards.you_draw(text) or bool(
        draw_cards.TOP_TO_HAND.search(text)
    )


def _unnamed(card: scryfall.Card, ability: str) -> str:
    """Returns a card's ability with "this card" for its name.

    "Whenever Gregor, Shrewd Magistrate deals": a comma that ends nothing.
    """
    for name in card["name"].split(" // "):
        ability = ability.replace(name, "this card")
    return ability


def _draw_part(card: scryfall.Card, ability: str) -> str:
    """Returns the part of a card's ability that draws cards, or "".

    Its first line, and the choices under it that draw: Hollowmurk Siege's
    Sultai draws for counters, whatever its Abzan does in combat.
    """
    ability = _unnamed(card, ability)
    # Which one you get is luck, so the others matter too (Cult of Skaro).
    if "at random" in ability and _draws(ability):
        return ability
    first, *choices = ability.split("\n")
    chosen = [choice for choice in choices if _draws(choice)]
    return "\n".join([first, *chosen]) if chosen or _draws(first) else ""


def _sorted_without(
    card: scryfall.Card, drops: Callable[[str], bool]
) -> tuple[scryfall.Card, cardtext.Sorted]:
    """Returns a card without some of its draw abilities, and its kind then.

    Args:
        card: The card.
        drops: Picks the abilities that go, by the part of them that draws.
    """

    def kept(text: str) -> str:
        return "\n".join(
            ability
            for ability in cardtext.abilities(text)
            if not ((part := _draw_part(card, ability)) and drops(part))
        )

    faces = [
        face | {"oracle_text": kept(face["oracle_text"])}
        for face in card.get("faces") or []
    ]
    text = " // ".join(face["oracle_text"] for face in faces) or kept(
        card["oracle_text"]
    )
    left = card | {"oracle_text": text, "faces": faces}
    return left, cardsort.classify_card(left)


# "{4}{U}: Target player draws a card" (Kenrith, the Returned King).
_COSTS_MANA = re.compile(r"^[^:\n]*\{[0-9wubrgcx]\}[^:\n]*:", re.I)
# A condition for all an ability does, whichever sentence draws: "{T}: Draw a
# card. Activate only if you have no cards in hand" (Fool's Tome), "At the
# beginning of your end step, if you control a creature with power 4 or greater,
# exile the top card of your library. You may play that card" (Furious Rise).
_FOR_ALL = re.compile(
    r"activate only if|at the beginning of [^,.\n]*, if\b", re.I
)


def without_paid(card: scryfall.Card) -> tuple[scryfall.Card, cardtext.Sorted]:
    """Returns a card without the draws that cost mana, and its kind then.

    Alquist Proft, Master Sleuth's "{X}{W}{U}{U}, {T}, Sacrifice a Clue: You
    draw X cards" goes, and the Clue he enters with is left.
    """
    return _sorted_without(
        card,
        lambda part: bool(_COSTS_MANA.search(cardtext.without_reminders(part))),
    )


def _only_loots(sentence: str) -> bool:
    """Tells whether a sentence, as printed, draws no more than it discards."""
    text = cardtext.spell_out(sentence.lower())
    return (
        "discard" in text
        and draw_cards.you_draw(text)
        and not draw_cards.you_draw(draw_cards.draw_text(text))
    )


def _whether(ability: str) -> list[str]:
    """Quotes the condition an ability's draw needs, in a list, or nothing.

    Betor, Kin to All draws "if creatures you control have total toughness 10
    or greater", which no sim plays and _UNSEEN has no name for. What your
    deck's cards answer ("if you gained life this turn") isn't one. Neither is
    a condition for drawing more than the card counted ("draw two cards
    instead", Zimone; but Ceta Sanctuary only loots without its second), or one
    that holds unless someone breaks it (Howling Mine's "if this artifact is
    untapped", Crown of Gondor's "if there is no monarch").
    """
    if need_of(ability):
        return []
    sentences = [
        sentence
        for sentence in cardtext.sentences(ability)
        if not _only_loots(sentence)
    ]
    loots_first = len(sentences) < len(cardtext.sentences(ability))
    # The sentence that draws, then one whose condition is for all the
    # ability does.
    for part, whole in [(each, each) for each in sentences] + [
        (each, ability) for each in sentences if _FOR_ALL.match(each)
    ]:
        stated = stages.condition(part)
        does = whole.replace(stated, "")
        if (
            re.match(r"(?:if|as long as)\b", stated)
            and _draws(does)
            and (loots_first or not re.search(r"\binstead\b", does))
            and not stated.endswith((" is untapped", " there is no monarch"))
        ):
            return [re.sub(r"^(?:if|as long as)", "whether", stated)]
    return []


# What every deck does turn after turn, so a draw for it comes every turn: "you
# cast a spell" (Moderation), "a player plays a land" (Horn of Greed), "you
# cast your first spell each turn" (Rashmi), "a creature you control of the
# chosen type enters or attacks" (Kindred Discovery).
_EVERY_TURN = re.compile(
    r"(?:you|a player) (?:casts?|plays?|draws?) (?:a|your first) "
    r"(?:card|land|spell)(?: or cast a spell)?"
    r"(?: each turn| during each of your draw steps)?"
    r"|(?:a|another) creature you control(?: of the chosen type)? enters or .*"
)
# What a triggered ability waits for, as it's printed.
_TRIGGER = re.compile(rf"\b[Ww]henever ([^,\n]*{_LISTED}),")


def _how_often(ability: str) -> list[str]:
    """Quotes what an ability's draw waits for, in a list, or nothing.

    Marchesa, Dealer of Death draws when "you commit a crime", which no sim
    plays and _UNSEEN has no name for. What your deck's cards answer ("a
    Vehicle you control enters") isn't one, and neither is what you do every
    turn.
    """
    found = _TRIGGER.search(ability)
    if need_of(ability) or not found or _EVERY_TURN.fullmatch(found[1]):
        return []
    return [f"how often {found[1]}"]


def _unseen_in(ability: str) -> list[str]:
    """Names what an ability's draw depends on that no sim plays."""
    # The Destined Thief loots in combat, and draws with a full party.
    if any(map(_only_loots, cardtext.sentences(ability))) and (
        for_more := _whether(ability)
    ):
        return for_more
    clauses = [
        clause
        for found in _DEPENDS_ON.finditer(cardtext.spell_out(ability.lower()))
        for clause in found.groups("")
    ]
    found_in = [
        name
        for name, words in _UNSEEN.items()
        if any(words.search(clause) for clause in clauses)
    ]
    by_luck = draw_cards.only_by_luck(cardtext.spell_out(ability.lower()))
    named = found_in[:1] + [_LUCK] * by_luck
    return named or _whether(ability) or _how_often(ability)


# "Sacrifice a Treasure: Draw a card" (Professional Face-Breaker).
_USES_UP = re.compile(
    rf"^[^:\n]*\b[Ss]acrifice (?:{cardtext.COUNT}|another) ([\w'-]+?)s?\b"
    r"[^:\n]*:"
)
# The same for anything else you give up: "Sacrifice another artifact: Draw a
# card" (Technodrome), "You may sacrifice another permanent. If you do, ... draw
# a card" (Vraska, Golgari Queen). A card's own sacrifice happens once.
_GIVES_UP = re.compile(
    r"^[^:\n]*\bsacrifice (?!this\b)[^:\n]*:"
    r"|\byou may sacrifice (?!this\b)[^.\n]*\. if you do\b",
    re.I,
)
_GIVEN_UP = "what you sacrifice"


def _waits_for(card: scryfall.Card, draws: str) -> list[str]:
    """Names what a card's draw depends on that no sim plays.

    A draw that uses up tokens the card makes depends on what they do:
    Professional Face-Breaker's Treasure comes from combat damage. One that uses
    up anything else depends on what you have to spare.

    Args:
        card: The card.
        draws: The part of one of its abilities that draws (_draw_part).
    """
    waits = _unseen_in(draws)
    if waits or not _GIVES_UP.search(draws):
        return waits
    used = _USES_UP.search(draws)
    made_by = [
        _unseen_in(_unnamed(card, ability))
        for ability in cardtext.abilities(_with_clues(card["oracle_text"]))
        if used
        and re.search(rf"\bcreate [^.\n]*\b{used[1]}s?\b", ability, re.I)
    ]
    # One that makes them whatever happens is enough.
    return min(made_by, key=len, default=[_GIVEN_UP])


def unseen(card: scryfall.Card) -> str:
    """Names what a draw engine waits for that no sim plays.

    Returns:
        "combat", "your opponents and life totals" or the like; "" if it also
        draws without them, for free: Faerie Mastermind's "{3}{U}: Each player
        draws a card" isn't the extra card a turn the sims play.
    """

    def unsure(ability: str) -> bool:
        """Tells whether a draw waits for something, or costs mana."""
        text = cardtext.spell_out(ability.lower())
        return bool(
            _waits_for(card, ability)
            or draw_waits.pays_to_draw(text, "each time")
        )

    _, left = _sorted_without(card, unsure)
    if left["kind"] == "engine":
        return ""
    waits = [
        name
        for ability in cardtext.abilities(card["oracle_text"])
        for name in _waits_for(card, _draw_part(card, ability))
    ]
    order = [*_UNSEEN, _LUCK]
    # A condition quoted from the card comes last.
    return " and ".join(
        sorted(
            dict.fromkeys(waits),
            key=lambda name: order.index(name) if name in order else len(order),
        )
    )


def depends_on(card: scryfall.Card, kind: str) -> str:
    """Names what makes a card's draw a guess, or "" if nothing does.

    Args:
        card: The card.
        kind: The kind the sims play it as.
    """
    if kind == "engine":
        return unseen(card)
    if kind not in cardsort.DRAW:
        return ""
    drawing = [
        sentence
        for sentence in cardtext.sentences(card["oracle_text"])
        if _draws(sentence)
    ]
    if drawing and all(map(_IF_ONE_DIES.search, drawing)):
        return "a creature dying"
    if drawing and all(map(_IF_THEY_LET_YOU.search, drawing)):
        return THEIR_CHOICE
    choices = _THEY_CHOOSE.search(card["oracle_text"])
    if choices and not all(
        _draws(choice) or "into your hand" in choice
        for choice in choices[1].splitlines()
    ):
        return THEIR_CHOICE
    # A cantrip draws the one card it's counted as.
    if kind == "cantrip":
        return ""
    if counts := _COUNTS.search(card["oracle_text"]):
        return f'how many it counts ("{counts.group(1)}")'
    # Subterfuge gives a creature "Whenever this creature deals combat damage
    # to a player, draw that many cards". Read from text_of, which knows that
    # Uro, Titan of Nature's Wrath is gone before it attacks.
    drawing = list(filter(_draws, cardtext.sentences(cardtext.text_of(card))))
    if drawing and all(COMBAT in _unseen_in(each) for each in drawing):
        return COMBAT
    return ""


def needs(card: scryfall.Card) -> tuple[list[Need], cardtext.Sorted]:
    """Returns what a draw engine needs from its deck, and its kind without.

    Nothing for one that also draws whatever you do.
    """
    _, left = _sorted_without(card, lambda each: need_of(each) is not None)
    if left["kind"] == "engine":
        return [], left
    found = [
        need
        for ability in cardtext.abilities(card["oracle_text"])
        if (need := need_of(_draw_part(card, ability)))
    ]
    return found, left


class _Fed(NamedTuple):
    """How well a deck feeds a card's draw.

    Attributes:
        times: How many cards feed it, one that keeps doing it as REPEATS.
        cards: How many cards that is.
        always: Whether you always have one that keeps feeding it: the card
            itself, or a commander.
    """

    times: int
    cards: int
    always: bool


def _fed(
    card: scryfall.Card, waits_for: list[Need], deck: cardtext.DeckCards
) -> _Fed:
    """Counts what a deck has for any of the things a card's draw needs."""

    def best(other: scryfall.Card) -> int:
        return max(feeds(other, need) for need in waits_for)

    fed_by = [
        (best(other), quantity)
        for other, quantity in deck.cards
        if other is not card
    ]
    return _Fed(
        times=sum(times * quantity for times, quantity in fed_by),
        cards=sum(quantity for times, quantity in fed_by if times),
        always=any(best(each) == REPEATS for each in (card, *deck.commanders)),
    )


def unfed(card: scryfall.Card, deck: cardtext.DeckCards) -> dict[Need, int]:
    """Finds what a draw engine needs that its deck has too little of.

    A card that keeps feeding itself is enough, and so is a commander that
    does: you always have it.

    Args:
        card: The draw engine.
        deck: The deck it's in.

    Returns:
        {need: how many cards the deck has for it}.
    """
    short = {}
    for need in needs(card)[0]:
        fed = _fed(card, [need], deck)
        if not fed.always and fed.times * CARDS_PER_FEEDER < deck.size:
            short[need] = fed.cards
    return short


class Counted(NamedTuple):
    """How the sims count a commander that keeps drawing.

    Attributes:
        kind: "engine" for a card each turn, "value" for cards once, when it's
            cast, "spell" for none.
        why: What it draws and how it's counted, to follow its name.
        guess: Whether that's a guess: what it draws depends on what no sim
            plays (see unseen), or it costs mana they don't take.
        cards: How many cards it draws when it's cast, for "value".
    """

    kind: str
    why: str
    guess: bool = False
    cards: int = 1


def as_commander(
    card: scryfall.Card, deck: cardtext.DeckCards | None = None
) -> Counted:
    """Says how the sims count a commander that draws.

    Miles "Tails" Prower draws for each flying Vehicle. With 9 cards that
    make one he draws two or three by turn 12, not one each turn.

    Args:
        card: The commander, which cardsort sorts as a draw engine or as a
            creature that draws when it enters.
        deck: Its deck. With none, it's counted as if the deck feeds it.
    """
    counted = _counted(card, deck)
    if counted.kind == "spell":
        return counted
    price = draw_waits.pays_to_draw(
        cardtext.text_of(card),
        "each time" if counted.kind == "engine" else "more",
    )
    if not price:
        return counted
    # The Clues of Alquist Proft, Master Sleuth take 2 mana each.
    return counted._replace(
        why=f"{counted.why}, but really only {price}, which the sims don't "
        "take",
        guess=True,
    )


def _counted(card: scryfall.Card, deck: cardtext.DeckCards | None) -> Counted:
    """Counts a commander's draw, as if it were free (see as_commander)."""
    if cardsort.classify_card(card)["kind"] == "value":
        text = draw_cards.draw_text(cardtext.text_of(card))
        # One for each of something (Regal Force) counts as one, a guess.
        drawn = max(1, draw_cards.arrival_draw(text))
        cards_drawn = (
            "a card" if drawn == 1 else f"{wording.count_word(drawn)} cards"
        )
        return _with_guess(
            card, "value", f"draws {cards_drawn} when it's cast"
        )._replace(cards=drawn)
    each_turn = "draws an extra card each turn after it's cast"
    waits_for = needs(card)[0]
    if deck and waits_for:
        fed = _fed(card, waits_for, deck)
        if (
            not fed.always
            and fed.times * CARDS_PER_COMMANDER_FEEDER < deck.size
        ):
            if any(need.anyone for need in waits_for):
                return _guess("engine", each_turn, OPPONENTS)
            drawn = round(fed.times * CARDS_SEEN / deck.size)
            return Counted(
                "value" if drawn else "spell",
                f"draws when {' or '.join(need.words for need in waits_for)}, "
                f"and your deck has {wording.plural(fed.cards, 'card')} for "
                "that: "
                + (
                    "too few for a card each turn, so it counts as one card "
                    "when it's cast"
                    if drawn
                    else "too few to count"
                ),
            )
    return _with_guess(card, "engine", each_turn)


def _with_guess(card: scryfall.Card, kind: str, why: str) -> Counted:
    """Counts a commander as this kind, and says if that's a guess."""
    unsure = depends_on(card, kind)
    return _guess(kind, why, unsure) if unsure else Counted(kind, why)


def _guess(kind: str, why: str, unsure: str) -> Counted:
    """Counts a commander as this kind, as a guess that depends on something."""
    why += f" (a guess: what it really draws depends on {unsure})"
    return Counted(kind, why, guess=True)


def check_draws(
    entries: list[cardtext.Entry],
    cards: dict[str, scryfall.Card],
    deck: cardtext.DeckCards,
    overridden: set[str],
) -> None:
    """Checks what the deck's card draw depends on.

    Miles "Tails" Prower draws once for each Vehicle you play, so he's a draw
    engine in a deck full of them and a plain creature in one with a single
    Vehicle. A card whose draw depends on what no sim plays stays as it is,
    and gets that as its "waits_on". Monarch cards share one draw.

    Args:
        entries: The deck's entries, as classify.build makes them; changed in
            place.
        cards: {name as listed: card}.
        deck: The whole deck.
        overridden: Names as listed that an override sorted.
    """
    for entry in entries:
        if entry["listed_as"] in overridden:
            continue
        card = cards[entry["listed_as"]]
        if entry["kind"] == "engine":
            _check(entry, card, unfed(card, deck))
        else:
            entry["waits_on"] = depends_on(card, entry["kind"])
    _share_the_crown(entries, cards, deck, overridden)


def _crowns(ability: str) -> bool:
    """Tells whether an ability makes you the monarch."""
    return draw_cards.crowns_you(cardtext.spell_out(ability.lower()))


def _without_the_crown(card: scryfall.Card) -> cardtext.Sorted | None:
    """Returns what a card is if you're the monarch already.

    None if it still draws every turn, or never made you the monarch.
    """
    if not any(map(_crowns, cardtext.abilities(card["oracle_text"]))):
        return None
    _, left = _sorted_without(card, _crowns)
    return None if left["kind"] == "engine" else left


def _share_the_crown(
    entries: list[cardtext.Entry],
    cards: dict[str, scryfall.Card],
    deck: cardtext.DeckCards,
    overridden: set[str],
) -> None:
    """Counts a deck's monarch cards as the one card a turn they draw.

    There's one monarch, so a second card that makes you the monarch draws
    nothing more. A deck keeps as many as it takes to see one in a game, the
    cheapest first, and none if its commander is one.
    """
    crowns = [
        (entry, left)
        for entry in sorted(entries, key=lambda each: each["mv"])
        if entry["kind"] == "engine"
        and entry["listed_as"] not in overridden
        and (left := _without_the_crown(cards[entry["listed_as"]]))
    ]
    leads = any(map(_without_the_crown, deck.commanders))
    enough = 0 if leads else deck.size // CARDS_SEEN
    for entry, left in crowns[enough:]:
        entry.update(left)
        entry["waits_on"] = ""
        entry["why"] = (
            "makes you the monarch, and "
            + (
                "your commander does that already"
                if leads
                else f"your deck has {len(crowns)} cards for that"
            )
            + ": there's one monarch, so more of them draw nothing more (not "
            "counted as a draw engine)"
        )


def _check(
    entry: cardtext.Entry, card: scryfall.Card, short: dict[Need, int]
) -> None:
    """Sorts a draw engine again without what its deck is short of.

    What your opponents can do too still draws, but it's a guess.
    """
    theirs = any(need.anyone for need in short)
    short = {need: count for need, count in short.items() if not need.anyone}
    left, again = _sorted_without(card, lambda each: need_of(each) in short)
    if again["kind"] == "engine":
        entry["waits_on"] = depends_on(left, "engine") or OPPONENTS * theirs
        return
    entry.update(again)
    entry["why"] = "; ".join(
        f"draws when {need.words}, and your deck has "
        f"{wording.plural(count, 'card')} for that (not counted as a draw "
        "engine)"
        for need, count in short.items()
    )


def guess_note(entry: cardtext.Entry) -> str:
    """Says why a card's draw is a guess: "depends on combat", or ""."""
    # A result saved before this was checked doesn't have it.
    waits_on = entry.get("waits_on")
    return f"depends on {waits_on}" if waits_on else ""


def guesses(entries: Iterable[cardtext.Entry]) -> dict[str, list[str]]:
    """Groups the cards whose draw is a guess: {note: names}."""
    groups: dict[str, list[str]] = {}
    for entry in entries:
        if note := guess_note(entry):
            groups.setdefault(note, []).append(cardtext.called(entry))
    return groups
