"""Small words the reports share: plurals, verbs, lists and counts.

Typical use:

    wording.plural(2, "land")                   # 2 lands
    wording.verb(1, "enter")                    # enters
    wording.join_words(["ramp", "lands"])       # ramp and lands
    wording.count_word(2)                       # two
    wording.without_accents("Éomer")            # Eomer
"""

import os
import re
import unicodedata

# Ends a note that would read as praise without it.
UNPLAYED = ", which the sims don't play"
# Also "plays extra lands, which the sims don't".
_UNPLAYED_END = re.compile(r", which the sims don't(?: play)?$")

# Small counts are written as words: "two 2-mana rocks", not "2 2-mana rocks".
COUNT_WORDS = [
    "no", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten",
]  # fmt: skip


def plural(count: int, word: str) -> str:
    """Returns "1 land" or "36 lands"."""
    return f"{count} {word}{'' if count == 1 else 's'}"


def capitalized(text: str) -> str:
    """Writes a text's first letter as a capital, and leaves the rest."""
    return text[:1].upper() + text[1:]


def uncapitalized(text: str) -> str:
    """Writes a text's first letter small, to go inside a sentence."""
    return text[:1].lower() + text[1:]


def verb(count: int, word: str) -> str:
    """Returns a verb to go with a count: 1 land "enters", 2 lands "enter"."""
    if count != 1:
        return word
    # "Does", "fetches" and "passes", but "takes".
    return f"{word}es" if word.endswith(("o", "h", "s")) else f"{word}s"


def join_words(words: list[str], last: str = "and") -> str:
    """Joins words: "A", "A and B", "A, B and C".

    Args:
        words: The words, in order.
        last: What goes before the last one: "or".
    """
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + f" {last} {words[-1]}"


def your_commander(pair: bool, one: str, both: str) -> str:
    """Says what your commander does, or that both of yours have.

    A pair's turn is the turn both are out, so it's never one commander's.

    Args:
        pair: Whether the deck has two commanders.
        one: What's said of one: "comes down on turn 4".
        both: What's said of two: "are out on turn 4".
    """
    return f"both your commanders {both}" if pair else f"your commander {one}"


def join_names(names: list[str], last: str = "") -> str:
    """Joins card names: "Opt, Ponder", but "Ponder; Tergrid, God of Fright".

    A name with a comma of its own needs more than a comma around it.

    Args:
        names: The names, in order.
        last: What goes before the last one instead: " and ".
    """
    mark = "; " if any("," in name for name in names) else ", "
    if last and len(names) > 1:
        return mark.join(names[:-1]) + last + names[-1]
    return mark.join(names)


def without_unplayed(text: str) -> str:
    """Takes "which the sims don't play" off the end of a note."""
    return _UNPLAYED_END.sub("", text)


def count_word(count: int) -> str:
    """Writes a count as a word up to ten, and as a number past it."""
    return COUNT_WORDS[count] if count < len(COUNT_WORDS) else str(count)


def without_accents(text: str) -> str:
    """Writes text in plain letters: "Eomer", "Aether Vial"."""
    plain = text.replace("\u00c6", "Ae").replace("\u00e6", "ae")
    return "".join(
        letter
        for letter in unicodedata.normalize("NFKD", plain)
        if not unicodedata.combining(letter)
    )


def without_home(text: str) -> str:
    """Writes your home folder in any path as "~", as terminals do.

    Its own path has the name you use on the computer, and the files this
    goes in are made to be shared.
    """
    parts = [
        part for part in re.split(r"[\\/]", os.path.expanduser("~")) if part
    ]
    if not parts:
        return text
    # Typed either way on Windows, in any case, and doubled inside JSON.
    home = r"[\\/]+".join(map(re.escape, parts))
    return re.sub(rf"[\\/]*{home}(?![\w.-])", "~", text, flags=re.IGNORECASE)
