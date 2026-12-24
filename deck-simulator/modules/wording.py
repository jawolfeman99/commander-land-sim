"""Small words the reports share: plurals, verbs, lists and counts.

Typical use:

    wording.plural(2, "land")                   # 2 lands
    wording.verb(1, "enter")                    # enters
    wording.join_words(["ramp", "lands"])       # ramp and lands
    wording.count_word(2)                       # two
    wording.without_accents("Éomer")            # Eomer
"""

import unicodedata

# Small counts are written as words: "two 2-mana rocks", not "2 2-mana rocks".
COUNT_WORDS = [
    "no", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten",
]  # fmt: skip


def plural(count: int, word: str) -> str:
    """Returns "1 land" or "36 lands"."""
    return f"{count} {word}{'' if count == 1 else 's'}"


def verb(count: int, word: str) -> str:
    """Returns a verb to go with a count: 1 land "enters", 2 lands "enter"."""
    if count != 1:
        return word
    # "Does", "fetches" and "passes", but "takes".
    return f"{word}es" if word.endswith(("o", "h", "s")) else f"{word}s"


def join_words(words: list[str]) -> str:
    """Joins words: "A", "A and B", "A, B and C"."""
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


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
