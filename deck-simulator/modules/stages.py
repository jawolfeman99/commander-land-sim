"""Reads when a card does what it says: from the start, or only later.

Some cards do more once they reach a stage: max speed, a Class's level 2, a
solved Case, a Spacecraft with enough counters. That comes late or not at all,
so the sims count only what a card does from the start, and its note says at
which stage it does more.

No mechanic is listed here by name. A stage is known by how it's printed, and a
named ability by its reminder text: "Max speed is 4" says how far you've come,
while "Activate each exhaust ability only once" is about using it. A condition
in words ("as long as you control an artifact") isn't a stage, as you may meet
it from the start: condition reads those, to be quoted.

Typical use:

    start, later = stages.split(card["oracle_text"])
    later[0].when           # "at max speed"
    stages.condition("Activate only if you control a God.")
"""

import re
from typing import NamedTuple

from modules import wording

# "Max speed \u2014 {T}: Add {R}{R}": a name, then what it does.
_NAMED = re.compile(r"^([A-Z][^:{\n\u2014.\"]*) \u2014 (.*)")
# A sign for a name: The Soul Stone's "\u221e \u2014 At the beginning of your
# upkeep". Its reminder text says when: "Once harnessed, its \u221e ability
# is active."
_SIGNED = re.compile(r"^(\W) \u2014 (.*)")
# A Class's "{1}{G}: Level 2", with what level 2 does on the lines below.
_BOUGHT = re.compile(r"^\{[^:\n]*\}: ([A-Z][a-z]+ \d+)$")
# A creature that levels up: "LEVEL 1-4", "LEVEL 5+", then the lines below.
_BAND = re.compile(r"^([A-Z]+ \d+)(?:-\d+|\+)$")
# A Spacecraft's "12+ | Flying". A die's table has rows like it.
_COUNTED = re.compile(r"^(\d+)\+ \| (.*)")
# What it counts, in its reminder text: "Put charge counters equal to".
_COUNTERS = re.compile(r"\([^)]*\bput (\w+ counters) equal to\b", re.I)


# The rest of "a Fish, Octopus, Otter, Seal, Serpent, or Whale", after its
# first.
MORE_OF_A_LIST = r"(?:(?:, [\w-]+)+, or [\w-]+)?"


# Stages that some cards name without the reminder text that says so
# (Howlsquad Heavy). Every other card with that name has it.
UNEXPLAINED = ("Max speed",)
# What has to hold, in a card's own words: "as long as you control a Wizard",
# "during an opponent's turn". Not one that needs the words before it to make
# sense ("if you do", "if it's a land card", "if you can't", "if the player
# does", "if you paid life this way"), or that's about another choice ("if
# able") or what happens in place of something ("if you would create a Clue"),
# or that only keeps an ability to once a turn ("if you haven't added mana with
# this ability this turn").
# Your own turn comes around every time ("during each of your turns", "each
# player's turn"), you do tap things for mana ("if you tap a permanent for
# mana"), and what you reveal is up to you (Signal the Clans). "If it had seven
# or more verse counters on it" makes sense alone: it's the card that says so
# (Lost Isle Calling).
_NEEDS = (
    r"((?:if|as long as|during)"
    r"(?! (?:able|you (?:do|don't|tap|reveal)|(?:a player|no one) does)\b"
    r"| (?!it ha[sd] \w+ or more [^,.\n]*\bcounters on it\b)"
    r"(?:it|that|they|those|he|she|its|his|her)\b|(?<=\bif) the\b"
    # Hotshot Investigators' "if you controlled it".
    r"| you control(?:led)? (?:it|them),"
    r"|(?<=\bduring) (?:(?:each of )?your turns?\b(?! and\b)"
    r"|each player's turn\b))"
    r"(?![^,.\n]*\b(?:this way|with this ability|can't|don't|would)\b)"
    rf" [^,.\n]*{MORE_OF_A_LIST})"
)
_CONDITION = re.compile(
    rf"(?:^|\u2014 |, |\bthen |\bactivate only |\bto cast ){_NEEDS}", re.I
)
# "When this creature enters, draw a card if a creature died this turn"
# (Gravelighter): at the end, it's for all the sentence does. Not "draw two
# cards, then draw another card if" (Tevesh Szat), or "add {B}{B}{B}{B}{B}
# instead if" (Cabal Ritual), which do something without it.
_CONDITION_LAST = re.compile(
    r"^(?:(?:when(?:ever)?|at) [^,.\n]*, )?(?!if\b|when|at\b)"
    rf"(?:(?!\b(?:then|instead|and)\b)[^,.\n])* (?=if\b){_NEEDS}[.)]*$",
    re.I,
)


_ALWAYS_SO = re.compile(
    r"\bduring your main phase$"
    # Goblin Welder's targets, with no opponent to take one away.
    r"|\bstill legal as\b",
    re.I,
)


class Stage(NamedTuple):
    """What a card does only once it reaches a stage.

    Attributes:
        when: The stage: "at max speed", "at level 2", "once solved".
        text: What it does then.
    """

    when: str
    text: str


def _named(name: str, text: str) -> str:
    """Says when a named ability works, if its name is a stage, or ""."""
    label = re.escape(name)
    explained = re.search(rf"\([^)]*\b{label} is \d", text, re.I)
    if explained or name in UNEXPLAINED:
        return f"at {name.lower()}"
    # A Case has a line "To solve", then one named "Solved".
    goals = re.findall(r"^To (\w+) \u2014", text, re.M)
    if any(name.lower().startswith(goal.lower()) for goal in goals):
        return f"once {name.lower()}"
    return ""


class _Opens(NamedTuple):
    """A line that opens a stage.

    Attributes:
        stage: The stage, with what the line itself says it does.
        goes_on: Whether the lines below belong to it, up to the next stage.
    """

    stage: Stage
    goes_on: bool


def _opens(line: str, text: str) -> _Opens | None:
    """Reads a line that opens a stage, or None.

    Args:
        line: One line of a card's text.
        text: All of it.
    """
    if level := _BOUGHT.match(line) or _BAND.match(line):
        return _Opens(Stage(f"at {level[1].lower()}", ""), goes_on=True)
    counters = _COUNTERS.search(text)
    if counters and (counted := _COUNTED.match(line)):
        when = f"with {counted[1]} or more {counters[1]}"
        return _Opens(Stage(when, counted[2]), goes_on=True)
    if signed := _SIGNED.match(line):
        opens = re.search(
            rf"\((once \w+), its {re.escape(signed[1])} ability is active\b",
            text,
            re.I,
        )
        if opens:
            when = opens[1].lower()
            return _Opens(Stage(when, signed[2]), goes_on=False)
    named = _NAMED.match(line)
    if named and (when := _named(named[1], text)):
        return _Opens(Stage(when, named[2]), goes_on=False)
    return None


def condition(words: str) -> str:
    """Returns the condition some rules text states, or "".

    Args:
        words: One sentence or ability of a card.

    Returns:
        Such as "if you control three or more artifacts".
    """
    found = _CONDITION.search(words) or _CONDITION_LAST.search(words)
    # The sims cast everything in your main phase (Emergency Powers).
    if found and _ALWAYS_SO.search(found[1]):
        return ""
    return wording.uncapitalized(found[1]) if found else ""


def split(text: str) -> tuple[str, list[Stage]]:
    """Splits rules text into its start and its later stages.

    Args:
        text: The card's full text as printed, with its reminder text.

    Returns:
        (what the card does from the start, its stages in order).
    """
    start: list[str] = []
    later: list[Stage] = []
    in_stage = goes_on = False
    for line in text.split("\n"):
        if opened := _opens(line, text):
            later.append(opened.stage)
            in_stage, goes_on = True, opened.goes_on
        elif in_stage and (goes_on or line.startswith("\u2022")):
            when, does = later[-1]
            later[-1] = Stage(when, f"{does}\n{line}".strip())
        else:
            in_stage = False
            start.append(line)
    return "\n".join(start), later
