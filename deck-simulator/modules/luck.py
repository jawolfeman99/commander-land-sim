"""Works out the ways a card that depends on luck can turn out.

"Flip a coin. If you win the flip, draw three cards" is two cards in one: the
one that draws and the one that doesn't. outcomes() takes a card's text apart
like that, so the other rules can read each way it can go: card draw counts
what a spell draws on average (draw_cards), and the notes say what a card does
only sometimes (notes, draw_needs).

    a coin flip      "If you win the flip, ..." (Winter Sky)
    a die            "Roll a d20" and its table (Contact Other Plane)
    a clash          "Clash with an opponent. If you win, ..."
    a guess          "If they guessed wrong, ..." (The Toymaker's Trap)
    a random choice  "Choose one at random" (Cult of Skaro)
    your top card    "Reveal the top card of your library. If it's a creature
                     card, ..." (Domri Rade)

Votes and bids aren't luck: players choose them.

Typical use:

    luck.outcomes(text)                        # [Outcome(0.5, "..."), ...]
    luck.average(text, draw_cards.cards_drawn) # 0.5 for Winter Sky
"""

import re
from collections.abc import Callable
from typing import NamedTuple

from modules import cardtext


class Outcome(NamedTuple):
    """One way a card can turn out.

    Attributes:
        chance: How likely it is, or None if the card alone doesn't say (it
            depends on the deck, or on an opponent).
        text: What the card says then.
    """

    chance: float | None
    text: str


# What happens if a flip is won or lost, to the end of the sentence. A trigger
# ("Whenever you win a coin flip, ...") goes to the end of its line.
_WON = re.compile(
    r"\bif you win (?:the flip|all the flips)\b[^.\n]*\.?"
    r"|\bfor each flip you win\b[^.\n]*\.?"
    r"|\bwhenever (?:you|a player) wins? a coin flip\b[^\n]*"
)
_LOST = re.compile(
    r"\bif you lose the flip\b[^.\n]*\.?|\bfor each flip you lose\b[^.\n]*\.?"
)
# "Flip a coin until you lose a flip ... If you win three or more flips, draw
# nine cards" (Fiery Gambit).
_STREAK = re.compile(
    rf"\bif you win ({cardtext.COUNT}) or more flips\b[^.\n]*\.?"
)
_DIE = re.compile(r"\brolls? [^.\n]*?(?:\bd(\d+)\b|\b(\w+)-sided\b)")
# A row of a die's table: "1\u20149 | Draw two cards.", "20 | ...", "15+ | ...".
_ROW = re.compile(cardtext.TABLE_ROW + r"([^\n]*)", re.M)
_AT_RANDOM = re.compile(r"\bchoose one at random\b[^\n]*((?:\n\u2022[^\n]*)+)")
# What happens only if something else goes your way, with no chance to read
# off the card.
_MAYBE = re.compile(
    r"\bif (?:any of those results|the result|you rolled)\b[^.\n]*\.?"
    r"|\bwhenever you roll a [^,\n]*(?:result|\d|higher),[^\n]*"
    r"|\bwhenever you (?:clash and win|win a clash)\b[^\n]*"
    r"|\bif [^,.\n]*\bguess(?:ed|es)? wrong,[^.\n]*\.?"
    r"|\bif that opponent reveals exactly\b[^.\n]*\.?"
)
_CLASH_WON = re.compile(r"(?<=\. )if you win,[^.\n]*\.?")
_TOP_CARD = re.compile(r"\btop (?:card|two cards)\b|\bmills?\b")
_IF_TOP_CARD = re.compile(
    r"\bif (?:it's an? |that card (?:is|has) "
    r"|(?:the player mills )?(?:an?|at least one) [^,.\n]*\bcards? "
    r"[^,.\n]*\bthis way)"
    r"[^,.\n]*,[^.\n]*\.?"
)


def outcomes(text: str) -> list[Outcome]:
    """Returns every way some rules text can turn out.

    Args:
        text: Rules text in lowercase: a card's (cardtext.text_of) or one
            ability's.

    Returns:
        One Outcome with the text as it is, if there's no luck in it.
    """
    for read in (_table, _streak, _at_random, _flip, _maybe):
        if found := read(text):
            return found
    return [Outcome(1.0, text)]


def average(text: str, count: Callable[[str], int]) -> float | None:
    """Returns what a count comes to on average, over every outcome.

    Args:
        text: Rules text in lowercase.
        count: Counts something in it, such as the cards it draws.

    Returns:
        The average, or None if the chances aren't on the card.
    """
    total = 0.0
    for chance, turned_out in outcomes(text):
        if chance is None:
            return None
        total += chance * count(turned_out)
    return total


def _table(text: str) -> list[Outcome]:
    """Reads a die's table: one outcome for each row."""
    die, rows = _DIE.search(text), list(_ROW.finditer(text))
    if not die or not rows:
        return []
    sides = cardtext.number(die.group(1) or die.group(2))
    if not sides:
        return []
    rest = _ROW.sub("", text)
    found = []
    for row in rows:
        low, high, open_end, effect = row.groups()
        first, last = int(low), int(high or low)
        if open_end == "+":
            last = sides
        elif open_end:
            first = 1
        chance = max(min(last, sides) - first + 1, 0) / sides
        found.append(Outcome(chance, f"{rest}\n{effect}"))
    return found


def _streak(text: str) -> list[Outcome]:
    """Reads flips that go on until you lose one: an outcome for each count."""
    needed = [
        cardtext.number(match.group(1)) or 1 for match in _STREAK.finditer(text)
    ]
    if not needed:
        return []

    def after(wins: int) -> str:
        return _STREAK.sub(
            lambda match: (
                match.group(0)
                if (cardtext.number(match.group(1)) or 1) <= wins
                else ""
            ),
            text,
        )

    most = max(needed)
    return [
        *(Outcome(0.5 ** (wins + 1), after(wins)) for wins in range(most)),
        Outcome(0.5**most, after(most)),
    ]


def _at_random(text: str) -> list[Outcome]:
    """Reads "choose one at random": an outcome for each choice."""
    found = _AT_RANDOM.search(text)
    if not found:
        return []
    choices = found.group(1).strip().split("\n")
    start, end = text[: found.start(1)], text[found.end(1) :]
    return [
        Outcome(1 / len(choices), f"{start}\n{choice}{end}")
        for choice in choices
    ]


def _flip(text: str) -> list[Outcome]:
    """Reads one coin flip: won, or lost."""
    if not _WON.search(text) and not _LOST.search(text):
        return []
    return [Outcome(0.5, _LOST.sub("", text)), Outcome(0.5, _WON.sub("", text))]


def _maybe(text: str) -> list[Outcome]:
    """Reads what depends on a clash, a guess, a result or your top card."""
    lucky = [_MAYBE]
    if re.search(r"\bclash\b", text):
        lucky.append(_CLASH_WON)
    if _TOP_CARD.search(text):
        lucky.append(_IF_TOP_CARD)
    without = text
    for pattern in lucky:
        without = pattern.sub("", without)
    if without == text:
        return []
    return [Outcome(None, text), Outcome(None, without)]
