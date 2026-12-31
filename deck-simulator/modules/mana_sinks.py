"""Reads the abilities you pay mana for, and which can use up spare mana.

A commander with somewhere to put spare mana (Captain Benjamin Sisko) wants
more lands than the sims can tell, so the report doesn't call them a waste.

Typical use:

    mana_sinks.sink_mana(card)        # the mana its ability can use up
    mana_sinks.mana_sink(card)        # that, in words
"""

import re

from modules import (
    cardtext,
    scryfall,
)

Card = scryfall.Card


# An ability you pay for: its cost (before the colon, with a mana symbol in
# it) and what it does. Also one inside quotes, given to other permanents.
PAID_ABILITY = re.compile(r'(?:^|")([^:"\n]*): ([^"\n]*)', re.M)


# "Whenever this attacks, you may pay {8}. If you do, ..." (Lorthos). Not what
# a spell can cost instead: Jodah, Archmage Eternal's "you may pay
# {W}{U}{B}{R}{G} rather than pay the mana cost for spells you cast".
MAY_PAY = re.compile(
    r"\byou may pay ((?:\{[^}]+\})+)(?!\{| rather than\b)([^\n]*)"
)


# One mana symbol of a cost, lowercase: not {t} (tap) or {e} (energy).
MANA_SYMBOL = re.compile(r"\{(?:\d+|[wubrgcsx])(?:/[wubrgcp])*\}")


# Abilities you use before the commander is out, or after it's gone: Derevi's
# "Put this onto the battlefield from the command zone", swampcycling's
# "Discard this card".
ELSEWHERE = re.compile(
    r"\b(?:cast|exile|play|put|return|reveal) this(?: card)?\b[^.,:]*"
    r"\bfrom (?:your |the )?(?:graveyard|hand|command zone|exile)\b"
    r"|\bdiscard this\b"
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


def paid_abilities(text: str) -> list[tuple[str, str]]:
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
    return sink(cardtext.text_of(card))


def _sink_costs(text: str) -> list[int]:
    """Returns what the abilities that use up a lot of mana cost."""
    return [
        max(cardtext.cost_value(symbols), SINK_COST)
        for symbols, _ in sinks(text)
    ]


def sinks(text: str) -> list[tuple[str, str]]:
    """Returns the abilities that use up a lot of mana: (symbols, effect)."""
    found = []
    # What you may pay as something happens (Inalla, Archmage Ritualist) you
    # pay once each time.
    any_time = PAID_ABILITY.findall(text)
    for cost, effect in paid_abilities(text):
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


def sink(text: str) -> str:
    """Says the same for the abilities in some rules text (see mana_sink)."""
    symbols = [symbols for symbols, _ in sinks(text)]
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
