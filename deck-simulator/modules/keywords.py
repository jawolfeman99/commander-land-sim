r"""Says what each keyword and token means to the sims, in one table.

The sorter drops the reminder text in parentheses, so a keyword that says what
it does only there ("Investigate", "Warp {1}{U}") means nothing to it until
it's in KEYWORDS. The same goes for a token a card makes ("Create a Junk
token"). The rules that read keywords (cardtext, notes) take theirs from here.

A new set's keyword is one new line. python tests/new_keywords.py names the
ones that need it: those whose reminder text mentions something the sims
count. Pick what it Does:

    Keyword("warp", Does.SECOND_PRICE)

One that is card draw or mana in other words says so in words the sorter
knows, with the pattern to find it:

    Keyword(
        "junk token",
        Does.READ_AS,
        pattern=r"\bcreate a junk token\b",
        meaning="draw a card",
    )

And one the sims leave alone says why, so nobody has to wonder again:

    Keyword("dredge", Does.NOTHING, why="It replaces a draw you had.")

Typical use:

    keywords.named(keywords.Does.SECOND_PRICE)   # ("bestow", "blitz", ...)
"""

import enum
import re
from typing import NamedTuple


class Does(enum.Enum):
    """What the sorter makes of a keyword."""

    # The card costs less than its mana value: "Convoke".
    LOWERS_COST = enum.auto()
    # The card can be cast for another price: "Warp {1}{U}".
    SECOND_PRICE = enum.auto()
    # You cast the card, or get it back, from your graveyard: "Flashback". For
    # the cards that give it to others.
    FROM_GRAVEYARD = enum.auto()
    # The spell is cast again for nothing: "Rebound".
    CASTS_ITSELF = enum.auto()
    # Its ability works once, however long the card stays: "Exhaust".
    WORKS_ONCE = enum.auto()
    # A token that taps or is spent for mana.
    MANA_TOKEN = enum.auto()
    # Card draw, mana or anything else the sorter knows in other words.
    READ_AS = enum.auto()
    # A rule in another module reads it: why says which.
    OWN_RULE = enum.auto()
    # Nothing the sims count, or not on purpose: why says.
    NOTHING = enum.auto()


class Keyword(NamedTuple):
    """A keyword, keyword action or token.

    Attributes:
        name: Its name in lowercase, as Scryfall lists it. A token's is
            "junk token".
        does: What the sorter makes of it.
        pattern: For READ_AS: the regular expression that finds it in a card's
            text, which is in lowercase.
        meaning: For READ_AS: what the sorter reads there instead.
        why: For OWN_RULE, which rule. For NOTHING, why nothing.
    """

    name: str
    does: Does
    pattern: str = ""
    meaning: str = ""
    why: str = ""


# A Clue (Tireless Tracker's investigate) is a card for {2}.
CLUE = "draw a card for {2}"

KEYWORDS = (
    Keyword("affinity", Does.LOWERS_COST),
    Keyword("convoke", Does.LOWERS_COST),
    Keyword("improvise", Does.LOWERS_COST),
    Keyword("delve", Does.LOWERS_COST),
    # Less a creature's mana value, sacrificed for it (Elder Deep-Fiend).
    Keyword("emerge", Does.LOWERS_COST),
    Keyword("offering", Does.LOWERS_COST),
    Keyword("undaunted", Does.LOWERS_COST),
    Keyword("bestow", Does.SECOND_PRICE),
    Keyword("blitz", Does.SECOND_PRICE),
    Keyword("cleave", Does.SECOND_PRICE),
    Keyword("dash", Does.SECOND_PRICE),
    Keyword("evoke", Does.SECOND_PRICE),
    Keyword("freerunning", Does.SECOND_PRICE),
    Keyword("impending", Does.SECOND_PRICE),
    Keyword("miracle", Does.SECOND_PRICE),
    Keyword("more than meets the eye", Does.SECOND_PRICE),
    Keyword("mutate", Does.SECOND_PRICE),
    # Not cast, but in play for that price all the same.
    Keyword("ninjutsu", Does.SECOND_PRICE),
    Keyword("overload", Does.SECOND_PRICE),
    Keyword("plot", Does.SECOND_PRICE),
    Keyword("prowl", Does.SECOND_PRICE),
    Keyword("sneak", Does.SECOND_PRICE),
    Keyword("spectacle", Does.SECOND_PRICE),
    Keyword("surge", Does.SECOND_PRICE),
    # For a card with no mana cost, cardtext.SUSPEND makes it the only price.
    Keyword("suspend", Does.SECOND_PRICE),
    Keyword("warp", Does.SECOND_PRICE),
    Keyword("web-slinging", Does.SECOND_PRICE),
    Keyword("flashback", Does.FROM_GRAVEYARD),
    Keyword("escape", Does.FROM_GRAVEYARD),
    Keyword("unearth", Does.FROM_GRAVEYARD),
    Keyword("retrace", Does.FROM_GRAVEYARD),
    Keyword("jump-start", Does.FROM_GRAVEYARD),
    Keyword("disturb", Does.FROM_GRAVEYARD),
    Keyword("encore", Does.FROM_GRAVEYARD),
    Keyword("embalm", Does.FROM_GRAVEYARD),
    Keyword("harmonize", Does.FROM_GRAVEYARD),
    Keyword("mayhem", Does.FROM_GRAVEYARD),
    Keyword("beam me up", Does.FROM_GRAVEYARD),
    # Next turn (Staggershock).
    Keyword("rebound", Does.CASTS_ITSELF),
    # Each time a creature of yours connects (Stolen Identity).
    Keyword("cipher", Does.CASTS_ITSELF),
    # Every turn (Echocasting Symposium).
    Keyword("paradigm", Does.CASTS_ITSELF),
    # A power-up says so only in its reminder text (Bold Biochemist).
    Keyword("exhaust", Does.WORKS_ONCE),
    Keyword("power-up", Does.WORKS_ONCE),
    # Spent once.
    Keyword("gold token", Does.MANA_TOKEN),
    Keyword("black lotus token", Does.MANA_TOKEN),
    # Stays (Konstrari Improviser).
    Keyword("heartwood token", Does.MANA_TOKEN),
    # These two stay, but make mana only for artifacts (Vibranium Mining Mech).
    Keyword("powerstone token", Does.MANA_TOKEN),
    Keyword("vibranium token", Does.MANA_TOKEN),
    # Death Is Irrelevant's "assimilate target creature card from a graveyard":
    # not a creature someone controls, which you take over.
    Keyword(
        "assimilate",
        Does.READ_AS,
        pattern=r"\bassimilate ([^.\n]*\bcard\b[^.\n]*)",
        meaning=r"put \1 onto the battlefield under your control",
    ),
    Keyword(
        "investigate",
        Does.READ_AS,
        pattern=r"\binvestigates?\b",
        meaning=CLUE,
    ),
    # Investigating in other words (Forecasting Fortune Teller), or one of a
    # list you choose from (Transmutation Font). One made with a Treasure is
    # about the mana.
    Keyword(
        "clue token",
        Does.READ_AS,
        pattern=r"\bcreates? (?:your choice of )?(?:an? \w+ token, )*"
        r"a clue token\b(?![^.\n]*\btreasure\b)",
        meaning=CLUE,
    ),
    # A Clue that also scries (Niko Aris).
    Keyword(
        "shard token",
        Does.READ_AS,
        pattern=r"\bcreates? (?:an?|\w+) shard tokens?\b",
        meaning=CLUE,
    ),
    # A land of its own (Mutable Explorer).
    Keyword(
        "mutavault token",
        Does.READ_AS,
        pattern=r"\bcreate a tapped mutavault token\b",
        meaning="search your library for a land card, put it onto the "
        "battlefield tapped",
    ),
    # Firebending N: "Whenever this creature attacks, add N {R}" (Tundra Tank).
    Keyword(
        "firebending",
        Does.READ_AS,
        pattern=r"\bfirebending (\d+|x)\b",
        meaning=r"whenever this creature attacks, add \1 mana",
    ),
    # "{T}, Sacrifice this token: Exile the top card of your library. You may
    # play that card this turn": impulse draw for later.
    Keyword(
        "junk token",
        Does.READ_AS,
        pattern=r"\bcreate (?:a|an|one) junk token\b",
        meaning="draw a card",
    ),
    # The monarch draws each end step. Éomer, King of Rohan's "target player
    # becomes the monarch" is you.
    Keyword(
        "the monarch",
        Does.READ_AS,
        pattern=r"\b(?:you become|target player becomes) the monarch\b",
        meaning="you become the monarch. "
        "at the beginning of your end step, draw a card",
    ),
    # Taking it ventures into the Undercity, and so does each upkeep you have
    # it. Its first room finds a basic land; the ones after that vary.
    Keyword(
        "the initiative",
        Does.READ_AS,
        pattern=r"\byou take the initiative\b",
        meaning="you take the initiative. search your library for a basic land "
        "card, reveal it, put it into your hand",
    ),
    Keyword("aftermath", Does.OWN_RULE, why="draw_cards.AFTERMATH"),
    Keyword("cascade", Does.OWN_RULE, why="free_cards.ALWAYS_FREE"),
    Keyword("discover", Does.OWN_RULE, why="free_cards.ALWAYS_FREE"),
    Keyword("empower jace", Does.OWN_RULE, why="extra_cards.MAKES_JACE"),
    Keyword("landcycling", Does.OWN_RULE, why="extra_mana.LANDCYCLING"),
    Keyword("plainscycling", Does.OWN_RULE, why="extra_mana.LANDCYCLING"),
    Keyword("swampcycling", Does.OWN_RULE, why="extra_mana.LANDCYCLING"),
    Keyword("mountaincycling", Does.OWN_RULE, why="extra_mana.LANDCYCLING"),
    Keyword("forestcycling", Does.OWN_RULE, why="extra_mana.LANDCYCLING"),
    Keyword("lander token", Does.OWN_RULE, why="extra_mana.LANDER"),
    Keyword("treasure", Does.OWN_RULE, why="extra_mana.TREASURE"),
    Keyword("treasure token", Does.OWN_RULE, why="extra_mana.TREASURE"),
    Keyword("waterbend", Does.OWN_RULE, why="cardtext.FORCED_COST"),
    Keyword("prepared", Does.OWN_RULE, why="cardsort.classify_card"),
    Keyword(
        "airbend",
        Does.NOTHING,
        why="It's removal, or saves a creature you've paid for already.",
    ),
    Keyword("awaken", Does.NOTHING, why="It costs more, for a bigger spell."),
    Keyword(
        "blood token",
        Does.NOTHING,
        why="It swaps a card in your hand for another.",
    ),
    Keyword(
        "companion",
        Does.NOTHING,
        why="It's one card from outside your deck, which isn't in the list.",
    ),
    Keyword(
        "connive",
        Does.NOTHING,
        why="It swaps a card in your hand for another.",
    ),
    Keyword("cycling", Does.NOTHING, why="It swaps the card for another."),
    Keyword(
        "wizardcycling", Does.NOTHING, why="It swaps the card for another."
    ),
    Keyword("buyback", Does.NOTHING, why="You pay more to keep the same card."),
    Keyword(
        "explore",
        Does.NOTHING,
        why="It gets you a card only if the top one is a land.",
    ),
    Keyword(
        "disguise",
        Does.NOTHING,
        why="Face down it costs 3, and then turning it up costs more.",
    ),
    Keyword("dredge", Does.NOTHING, why="It replaces a draw you had."),
    Keyword(
        "foretell",
        Does.NOTHING,
        why="It splits the cost over two turns, and saves 1 mana at most.",
    ),
    Keyword("fuse", Does.NOTHING, why="It's both halves for both costs."),
    Keyword("gift", Does.NOTHING, why="It's an opponent who draws."),
    Keyword(
        "learn",
        Does.NOTHING,
        why="It swaps a card in your hand, or gets a Lesson you don't have.",
    ),
    Keyword(
        "madness",
        Does.NOTHING,
        why="It needs another card to discard it.",
    ),
    Keyword(
        "megamorph",
        Does.NOTHING,
        why="Face down it costs 3, and then turning it up costs more.",
    ),
    Keyword(
        "morph",
        Does.NOTHING,
        why="Face down it costs 3, and then turning it up costs more.",
    ),
    Keyword(
        "ravenous",
        Does.NOTHING,
        why="It draws when X is 5, and the sims play X as 3.",
    ),
    Keyword(
        "read ahead",
        Does.NOTHING,
        why="Its reminder only mentions your draw step.",
    ),
    Keyword(
        "recover",
        Does.NOTHING,
        why="It takes a creature dying, and mana each time.",
    ),
    Keyword(
        "recruit",
        Does.NOTHING,
        why="It swaps a card in your hand for another.",
    ),
    Keyword(
        "ripple",
        Does.NOTHING,
        why="It finds cards with the same name, and you play one of each.",
    ),
    Keyword("transmute", Does.NOTHING, why="It swaps the card for another."),
    Keyword(
        "venture into the dungeon",
        Does.NOTHING,
        why="What you get depends on the dungeon and the rooms you pick.",
    ),
)

# What cardtext.spell_out puts in place of each READ_AS keyword.
SPELLED_OUT = [
    (keyword.pattern, keyword.meaning)
    for keyword in KEYWORDS
    if keyword.does is Does.READ_AS
]


def in_other_words(text: str) -> str:
    """Puts what each READ_AS keyword means in its place.

    Args:
        text: Rules text, in lowercase or as it's printed.
    """
    for pattern, meaning in SPELLED_OUT:
        text = re.sub(pattern, meaning, text, flags=re.I)
    return text


def named(*does: Does) -> tuple[str, ...]:
    """Returns the names of the keywords that do one of some things."""
    return tuple(keyword.name for keyword in KEYWORDS if keyword.does in does)


def one_of(*does: Does) -> str:
    """Returns a pattern for one of those names: "(?:bestow|blitz|...)".

    A token is named by its own word alone: "gold" for a Gold token.
    """
    words = (name.removesuffix(" token") for name in named(*does))
    return f"(?:{'|'.join(words)})"
