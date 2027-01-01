"""Sorts ramp: Sol Ring, mana rocks, mana creatures and land ramp.

classify_card (cardsort) asks these rules after the land rules. A card is
ramp if it makes mana that lasts (not a ritual, and not a filter that only
fixes colors) and costs at most RAMP_COST, or if it puts a land onto the
battlefield (Rampant Growth, Cultivate). tap_mana reads the most mana a
card's {T} abilities make, for the notes and a commander's own mana.

Typical use:

    ramp_cards.tap_mana(text).most            # 2 for Sol Ring
"""

import re
from typing import NamedTuple

from modules import card_types, cardtext, draw_cards, scryfall, stages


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
        rf"sacrifice (an?|any number of|{cardtext.COUNT}) (?:\w+ )?lands?\b",
        text,
    )
    if not found:
        return 0
    if found.group(1) == "any number of":
        return 99
    return cardtext.number(found.group(1)) or 1


# "If this spell was kicked, instead search your library for two basic land
# cards" (Grow from the Ashes): more lands, for more mana or once your graveyard
# is full. The sims play the card at its printed cost, for what that gets.
_FINDS_MORE = re.compile(
    r"\bif [^.\n]*, instead search your library for [^.\n]*"
)


def lands_searched(text: str) -> int:
    """Counts the lands one library search finds (Cultivate: 2)."""
    text = _FINDS_MORE.sub("", text)
    return max(
        cardtext.counts(
            rf"search your library for (?:up to )?({cardtext.COUNT}) "
            rf"(?:basic )?"
            rf"(?:land|forest|plains|island|swamp|mountain)",
            text,
        ),
        default=1,
    )


def mana_in(cost: str) -> int:
    """Counts the mana in a cost: "{2}{g}, {t}" is 3.

    A Phyrexian symbol ({g/p}) is paid with life, so it isn't any.
    """
    return sum(
        int(symbol) if symbol.isdigit() else 1
        for symbol in re.findall(r"\{([0-9]+|[wubrgcs](?:/[wubrg2])?)\}", cost)
    )


def is_filter(ability: str) -> bool:
    """Tells whether a mana ability only changes the mana's color.

    It spends as much as it makes ("{2}, {T}: Add one mana of any color":
    Celestial Prism) or gives lands another color: all of yours (Joiner Adept),
    for a turn (Divergent Growth) or only one (Abundant Growth). Not one that
    makes more as the game goes on ("{2}, {T}: Add {B} for each Swamp you
    control", Magus of the Coffers).
    """
    cost, _, effect = ability.partition(":")
    made = cardtext.mana_made(effect)
    if re.search(r"\badd [^.]*\bfor each\b", effect):
        return False
    return bool(made and mana_in(cost) >= made) or bool(
        re.search(
            r'\b(?:lands\b[^"]*\b(?:have|gain)|enchanted land has) "', ability
        )
    )


def only_fixes_colors(text: str) -> bool:
    """Tells whether every ability that adds mana is a filter.

    Not when it gives lands more than the one mana they make (Tectonic Split).
    """
    adding = [
        ability
        for ability in cardtext.abilities(text)
        if re.search(r"\badd\b", ability)
    ]
    return bool(adding) and all(
        is_filter(ability)
        and (cardtext.mana_made(ability) <= 1 or mana_in(ability.split(":")[0]))
        for ability in adding
    )


def mana_waits_for(text: str) -> str:
    """Says what a card needs before it makes any mana, or "" if nothing.

    Temple of the False God: "if you control five or more lands". Skycloud
    Expanse's "{1}, {T}: Add {W}{U}" needs mana from another card. Urza's Mine
    makes {C} from the start, and only its extra mana needs something.
    """
    needs = []
    for ability in cardtext.abilities(text):
        if not cardtext.MANA_ABILITY.search(ability):
            continue
        if "activate only if" in ability:
            needs.append(mana_needs(ability))
        elif mana_in(ability.split(":")[0]):
            needs.append("with mana from another card")
        else:
            return ""
    return needs[0] if needs else ""


# Mana that isn't there on your turns: only once it has died (Old-Growth
# Troll's "When this creature dies ... Enchanted Forest has '{T}: Add {G}{G}'"),
# or only in between them (Hydro-Man, Fluid Felon; Lavinia, Foil to
# Conspiracy).
_NOT_ON_YOUR_TURN = re.compile(
    r"^when this (?:\w+ )?dies\b"
    r"|^at the beginning of your end step,(?s:.)*\buntil your next turn, [^.]*"
    r"\bgains\b"
    r"|\bactivate only during an opponent's turn\b"
)


# "{T}, Remove a charge counter from this artifact: Add one mana".
_SPENDS_COUNTER = re.compile(r"\bremove an? ([^ :\n]+) counter from this\b")


def _saves_mana(ability: str, text: str) -> bool:
    """Tells whether a mana ability only gives back mana you paid before.

    Jeweled Amulet's "{1}, {T}: Put a charge counter on this artifact" pays for
    the one mana its counter makes.

    Args:
        ability: The mana ability.
        text: The card's whole text, which says how it gets its counters.
    """
    spends = _SPENDS_COUNTER.search(ability)
    if not spends:
        return False
    return any(
        f"put a {spends[1]} counter on this" in effect
        and mana_in(cost) >= cardtext.mana_made(ability)
        for cost, _, effect in (
            other.partition(":") for other in cardtext.abilities(text)
        )
    )


# Mana for few things: only Elementals (Flamebraider), only costs with {X}
# (Rosheen Meanderer), only artifacts (Hydraulic Helper), or nothing in your
# hand (Heartwood Crafter).
_FOR_FEW_THINGS = re.compile(
    r"spend this mana only "
    r"(?!to cast (?:a )?creature spells?\b(?! with no abilities))"
    r"|can't be spent to cast (?:spells from your hand|a nonartifact spell)"
)


def lasting_mana(text: str) -> bool:
    """Tells whether a {T} mana ability can be used every turn on most spells.

    Not when it sacrifices something (Generator Servant, Orcish Lumberjack: a
    one-shot burst; Mana Vault, which doesn't untap), or makes mana for few
    things (Flamebraider: Elementals only). Creature-only mana
    (Somberwald Sage) still counts: most of a deck's spells can use it. Not
    Jasmine Boreal of the Seven's, for creatures with no abilities.
    """
    for ability in cardtext.abilities(text):
        if not cardtext.MANA_ABILITY.search(ability):
            continue
        if _NOT_ON_YOUR_TURN.search(ability):
            continue
        cost = ability.split(":")[0]
        if "sacrifice" in cost or "exile this" in cost:  # Ether: one burst
            continue
        # A filter: "{2}, {T}: Add one mana" (Celestial Prism, Mana Cylix,
        # Fire Sprites) spends as much as it makes; lands that tap for any
        # color (Joiner Adept, Toxicrene) make no more mana than before. Mana
        # that can't be counted ("add {G} for each", Nyx Lotus) isn't one.
        if is_filter(ability) or _saves_mana(ability, text):
            continue
        if "doesn't untap during your untap step" in text:
            continue  # Mana Vault, Grim Monolith: one burst
        if _FOR_FEW_THINGS.search(ability):
            continue
        return True
    return False


# 'Frogs you control have "{T}: Add {G} or {U}."' (Clement, the Worrywort),
# 'Each creature you control with a counter on it has "{T}: Add {G}."' (Rishkar,
# Peema Renegade, who puts one on himself).
_GIVES_MANA = re.compile(
    rf"(?:\bEach )?(?P<other>\b[Oo]ther )?(?P<types>{card_types.TYPES}) "
    r"you control (?:with a counter on it )?(?:have|has) "
    r'(?:\w+ and )?"\{T\}: Add[^\n]*'
)


def own_mana(card: scryfall.Card) -> scryfall.Card:
    """Returns a card without a mana ability that only other cards get.

    Jaheira, Friend of the Forest gives your tokens one, and is no token.
    Clement, the Worrywort gives Frogs one and is a Frog, so he has it too.
    """

    def kept(gives: re.Match[str]) -> str:
        itself = not gives["other"] and card_types.is_type(
            gives["types"],
            cardtext.front_face(card)["type_line"],
            card.get("colors") or [],
        )
        return gives[0] if itself else ""

    return card | {"oracle_text": _GIVES_MANA.sub(kept, card["oracle_text"])}


# The priciest card counted as each kind of ramp; dearer ones are plain
# spells. "sol" is a rock this cheap that makes two or more mana; a mana
# creature past DORK_COST (up to RAMP_COST) is counted as a rock.
SOL_COST = 1


DORK_COST = 2


RAMP_COST = 4


# Your hand gets the land, unless something happened first (Caravan Vigil).
_INTO_PLAY_INSTEAD = re.compile(
    r"\bonto the battlefield instead of putting it into your hand if\b"
)


def sort_ramp(
    text: str, front_type: str, mana_value: int, result: cardtext.Sorted
) -> cardtext.Sorted | None:
    """Sorts a mana rock, mana creature or land ramp; None if it isn't one."""
    is_creature = "Creature" in front_type
    is_artifact = "Artifact" in front_type
    is_permanent = any(
        card_type in front_type for card_type in cardtext.PERMANENT
    )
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
    sure_mana = cardtext.mana_made(
        "\n".join(line for line in text.split("\n") if not mana_needs(line))
    )
    if taps_for_mana and is_artifact and not is_creature:
        if mana_value <= SOL_COST and sure_mana >= 2:
            return dict(
                result,
                kind="sol",
                why=f"{SOL_COST}-mana rock that makes two or more",
            )
        if mana_value <= RAMP_COST:
            return dict(result, kind="rock", why="mana rock")
    if taps_for_mana and is_creature and mana_value <= DORK_COST:
        return dict(result, kind="dork", why="mana creature")
    if taps_for_mana and is_creature and mana_value <= RAMP_COST:
        return dict(
            result,
            kind="rock",
            why=f"{DORK_COST + 1}- or {RAMP_COST}-mana mana creature (counted "
            "like a rock)",
        )
    if re.search(
        r"enchant (land|forest|plains|island|swamp|mountain)", text
    ) and re.search(r"adds? an additional|additional \{", text):
        return dict(result, kind="dork", why="land aura that adds mana")
    # Land ramp: cheap, and not a swap (Crop Rotation sacrifices a land to
    # cast).
    if (
        is_instant_or_sorcery
        and cardtext.LAND_SEARCH.search(text)
        and "onto the battlefield" in text
        and mana_value <= RAMP_COST
        and lands_searched(text) > lands_sacrificed(text)
        and not _INTO_PLAY_INSTEAD.search(text)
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
        # Lessons from Life draws three: that's what you play it for.
        and draw_cards.cards_drawn(text) < 2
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
        for ability in cardtext.abilities(text)
        if cardtext.LAND_SEARCH.search(ability)
        and "onto the battlefield" in ability
        and (
            draw_cards.ARRIVING.search(ability)
            # The one it finds as it enters; the sims don't attack.
            or re.search(r"\bwhenever this \w+ enters or attacks\b", ability)
            or re.match(r"i(?:, ii)? \u2014", ability)
            or re.match(r"sacrifice this[^:]*:", ability)
        )
    ]
    # The Naked Time sacrifices a land in its last chapter.
    kept = not re.search(r"^[iv]+ \u2014 sacrifice a land\b", text, re.M)
    if is_permanent and mana_value <= RAMP_COST and fetching and kept:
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


# The sentences of a mana ability that say what it needs before it makes that
# much: "Activate only if you control three or more artifacts" (Mox Opal), "As
# long as this creature is renowned, it has" (Honored Hierarch), "If you control
# four or more creatures, add {G}{G} instead" (Leafkin Druid). Not Altar of the
# Pantheon's "If you control a God, you gain 1 life".
NEEDS_FIRST = re.compile(r"^activate only |^as long as |, add .* instead$")


# What a mana ability has you tap besides the card itself: Springleaf Drum's
# "{T}, Tap an untapped creature you control: Add one mana of any color".
TAPS_ANOTHER = re.compile(r"^[^:]*\{t\}[^:]*\b(tap [^,:]* you control)\b[^:]*:")


# "Add one mana of any color among legendary creatures and planeswalkers you
# control" (Mox Amber): none until you have one.
COLOR_AMONG = re.compile(
    r"\badd one mana of any color among ([^.]*) you control"
)


# Weather Maker's "{T}, Remove two charge counters from this artifact: Add
# {C}{C}": not every turn. Any number of them is up to you.
SPENDS_COUNTERS = re.compile(
    rf"^[^:]*\bremove ((?!an?\b|x\b|any\b|one or\b){cardtext.COUNT} [^ :]+ "
    r"counters) from this\b[^:]*:"
)


# What else you give up for a mana ability, more than you can each turn:
# Conversion Apparatus's "{T}, Pay {E}{E}{E}", Thornvault Forager's "{T},
# Forage", Oasis Ritualist's "{T}, Exert this creature", Bog Witch's "{T},
# Discard a card".
GIVES_UP = re.compile(
    r"^[^:]*\{t\}, (pay \{e\}(?:\{e\})+|forage|exert this creature"
    r"|collect evidence \w+|discard a card):"
)


def mana_needs(line: str) -> str:
    """Returns what a mana ability needs first, or "" if nothing.

    Args:
        line: The ability, from a card's text.

    Returns:
        Such as "if you control three or more artifacts".
    """
    if taps := TAPS_ANOTHER.search(line):
        return "if you " + re.sub(r"\bx\b", "X", taps[1])
    if among := COLOR_AMONG.search(line):
        return "if you control " + among[1].replace(" and ", " or ")
    if gives_up := GIVES_UP.search(line):
        energy = gives_up[1].count("{e}")
        return "if you " + (f"pay {energy} energy" if energy else gives_up[1])
    if spends := SPENDS_COUNTERS.search(line):
        return f"with {spends[1]}"
    needs = [
        stages.condition(sentence)
        for sentence in cardtext.sentences(line)
        if NEEDS_FIRST.search(sentence)
    ]
    return next(filter(None, needs), "")


# More mana for having certain cards out: "If you control an Urza's Mine and
# an Urza's Tower, add {C}{C} instead", "If you control creatures named Mine
# Worker and Power Plant Worker, add {C}{C}{C} instead".
_BONUS = re.compile(
    r" ?\bIf you control (?:\w+ named (?P<names>[^,.\n]+)"
    rf"|an? (?P<types>{card_types.TYPES}(?: and an? {card_types.TYPES})*)),"
    r" add [^.\n]* instead\."
)


def _plays(deck: cardtext.DeckCards, wanted: str, named: bool) -> bool:
    """Tells whether a deck has a card of this name, or of this type."""
    return any(
        wanted == card["name"]
        if named
        else card_types.is_type(
            wanted, card["type_line"], card.get("colors") or []
        )
        for card, _ in deck.cards
    )


def within_reach(
    card: scryfall.Card, deck: cardtext.DeckCards
) -> scryfall.Card:
    """Returns a card without the extra mana its deck can never make.

    Urza's Tower makes three with Urza's Mine and Urza's Power Plant, and one
    in a deck without them.

    Args:
        card: The card.
        deck: The deck it's in.
    """

    def kept(bonus: re.Match[str]) -> str:
        names, types = bonus.group("names", "types")
        needs = re.split(r" and (?:an? )?", names or types)
        return (
            bonus.group(0)
            if all(_plays(deck, need, named=bool(names)) for need in needs)
            else ""
        )

    return card | {"oracle_text": _BONUS.sub(kept, card["oracle_text"])}


class TapMana(NamedTuple):
    """The mana a card's {T} abilities make.

    Attributes:
        most: The most from one "{T}: Add" ability, less the mana in its cost.
        needs: What that one needs first (see mana_needs), or "".
        grows: Whether any "{T}: Add" ability adds "for each" something.
        for_few: The most from one that's only for few things (Eldrazi
            Temple's {C}{C} for Eldrazi), or 0.
    """

    most: int
    needs: str
    grows: bool
    for_few: int


# Market Festival's "Whenever enchanted land is tapped for mana, its controller
# adds an additional two mana in any combination of colors".
_AURA_ADDS = re.compile(
    r"\benchanted \w+ is tapped for mana, [^.\n]*"
    r"\badds? an additional ([^.\n]*)"
)


def tap_mana(text: str) -> TapMana:
    """Reads how much mana a card's {T} abilities make, or a land's Aura adds.

    A filter land's "{1}, {T}: Add {W}{U}" nets 1 mana, like any land, and
    Knotvine Mystic's "{1}, {T}: Add {R}{G}{W}" nets 2. Mana for few things
    (Elfhame Druid's {G}{G}, only for kicked spells) is counted apart.
    """
    most, needs, grows, for_few = 0, "", False, 0
    for line in text.split("\n"):
        cost, colon, effect = line.partition(":")
        made = cardtext.mana_made(effect) - mana_in(cost)
        if _FOR_FEW_THINGS.search(line):
            for_few = max(for_few, made if "{t}" in cost else 0)
            continue
        if added := _AURA_ADDS.search(line):
            most = max(most, cardtext.mana_made(f"add {added[1]}"))
            grows = grows or "for each" in added[1]
        if not colon or "{t}" not in cost:
            continue
        # Any mana symbol, hybrid too: Flooded Grove's "{G/U}, {T}: Add {G}{G}"
        # nets one mana, like any land. Not a Phyrexian one, paid with life.
        is_filter = re.search(r"\{[0-9wubrgcsx](?:/[wubrg2])?\}", cost)
        # "For each" counts even with a cost: Cabal Coffers' {2} buys far
        # more. "For each color among permanents you control, add one mana"
        # only without one: Bloom Tender, not Tarnation Vista, whose {1} takes
        # most of it back.
        # "For each", "equal to", "where X is": more mana as the board grows
        # (Gaea's Cradle, Nykthos, Selvala, Heart of the Wilds).
        # So does "Tap X untapped tokens you control: Add X mana" (Hazel of the
        # Rootbloom).
        grows = grows or bool(
            re.search(
                r"\badd [^.]*\b(?:for each|equal to|where x is)\b", effect
            )
            # And Haruspex's "Remove X +1/+1 counters from this creature".
            or re.search(r"\b(?:tap|remove) x\b[^:]*:[^.]*\badd x\b", line)
        )
        if not is_filter:
            grows = grows or bool(
                re.search(r"\bfor each color among [^.]*, add\b", effect)
            )
        if "{x}" not in cost:
            first = mana_needs(line)
            if made > most or (made == most and not first):
                most, needs = made, first
    return TapMana(most, needs, grows, for_few)
