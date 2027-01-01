"""Checks a deck against Commander's deck-building rules, in plain words.

Its size, its commander, banned and never-legal cards, colors and copies.
Each problem says what's wrong and how to fix it. The screen, report.txt and
the top of report.html all show the same list, so an illegal deck can't look
legal on one of them.

Typical use:

    checked = rule_check.check(parsed, cards, commander, entries, rules, legal)
    if checked.illegal:
        ...  # "101 cards, 1 too many ..."
"""

import datetime
from typing import Any, NamedTuple

from modules import (
    classify,
    commanders,
    deckbuilding,
    deckfile,
    legality,
    scryfall,
    wording,
)

Card = scryfall.Card
DECK_SIZE = deckfile.STANDARD_DECK_SIZE
# What to say when there's nothing wrong.
PASSES = (
    "Follows Commander's deck-building rules: {size} cards, all in "
    "colors your commander allows, no extra copies and none banned."
)


class Problem(NamedTuple):
    """Something wrong with a deck.

    Attributes:
        text: What's wrong, as a sentence.
        fix: What to do about it, as a sentence.
        illegal: Whether it breaks a rule. If not, it's something that keeps
            these checks or the sims from seeing the whole deck.
        out: What to call the cards that have to come out to fix it.
    """

    text: str
    fix: str
    illegal: bool = True
    out: list[str] | None = None


class RuleCheck(NamedTuple):
    """What check() found.

    Attributes:
        size: Cards in the deck, the commander counted, a companion not.
        extra: How many cards too many; below 0, how many short. 0 if the
            size is right or your commander changes the rule.
        not_found: How many of the cards Scryfall doesn't know.
        problems: What's wrong, broken rules first.
        when: When it was checked.
        banned_list: The day the banned list is from, or None if there was
            none to check against.
    """

    size: int
    extra: int
    not_found: int
    problems: list[Problem]
    when: datetime.datetime
    banned_list: datetime.date | None

    @property
    def illegal(self) -> list[Problem]:
        """The problems that break a rule."""
        return [problem for problem in self.problems if problem.illegal]

    @property
    def unsure(self) -> list[Problem]:
        """The other problems."""
        return [problem for problem in self.problems if not problem.illegal]

    @property
    def must_go(self) -> set[str]:
        """What to call each card that can't stay in the deck."""
        return {name for problem in self.illegal for name in problem.out or []}


def time_words(when: datetime.datetime) -> str:
    """Returns a time such as "December 22, 2026 at 10:50 AM"."""
    half = "AM" if when.hour < 12 else "PM"
    return (
        f"{legality.long_date(when.date())} at "
        f"{when.hour % 12 or 12}:{when:%M} {half}"
    )


def verdict(checked: RuleCheck) -> str:
    """Says in a few words whether the deck was legal when it was checked."""
    if checked.illegal:
        return "not legal in Commander"
    if checked.unsure or not checked.banned_list:
        return "no broken rules found, but not everything could be checked"
    return "legal in Commander"


def basis(checked: RuleCheck) -> str:
    """Says what the verdict goes by, and that it won't hold forever."""
    source = (
        f"banned list from {legality.long_date(checked.banned_list)}"
        if checked.banned_list
        else "no banned list saved yet, so bans weren't checked"
    )
    return (
        f"({source}). Rules and bans change, so check the deck again before "
        "you count on this."
    )


def check(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    commander: list[str],
    entries: list[classify.Entry],
    rules: dict[str, Any],
    legal: legality.Result | None,
    offline: bool = False,
    banned_list: datetime.date | None = None,
    when: datetime.datetime | None = None,
) -> RuleCheck:
    """Checks a deck against the deck-building rules.

    Args:
        parsed: The list as deckfile read it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed.
        entries: The deck as classify.build sorted it.
        rules: The commander's own rules (deckbuilding.deck_rules).
        legal: legality.check's result, or None without the lists.
        offline: Whether cards were looked up with --offline.
        banned_list: The day the banned list is from, or None without one.
        when: When the deck is checked; now if not given.
    """
    when = when or datetime.datetime.now().astimezone()
    names = [*deckfile.all_names(parsed), *commander]
    companion = commanders.find_companion(parsed, cards, commander)
    others = [
        (quantity, name)
        for block in parsed["blocks"]
        for quantity, name in block
        if name not in commander and name not in companion
    ]
    size = sum(quantity for quantity, _ in others) + sum(
        deckbuilding.commander_copies(name, parsed) for name in commander
    )
    extra = _extra(size, bool(commander), rules)
    problems = [
        *_size_problems(
            f"{size} cards" + ("" if commander else " and no commander"),
            extra,
            bool(parsed.get("arena")),
        ),
        *_commander_problems(commander, cards, size),
        *_banned_problems(legal),
        *_color_problems(entries, cards, commander, rules),
        *_copy_problems(entries, cards, commander, parsed),
        *_card_problems(names, cards, offline, when.date().isoformat()),
    ]
    return RuleCheck(
        size,
        extra,
        sum(quantity for quantity, name in others if name not in cards),
        # Broken rules first; sorted() keeps the order otherwise.
        sorted(problems, key=lambda problem: not problem.illegal),
        when,
        banned_list,
    )


def _extra(size: int, has_commander: bool, rules: dict[str, Any]) -> int:
    """Returns how many cards too many a deck has, or short (below 0)."""
    if rules["unknown"]:
        return 0
    extra = size - DECK_SIZE
    if not has_commander and extra < 0:
        # 99 cards and no commander: only the commander isn't listed.
        extra += 1
    return 0 if rules["no_max_size"] and extra > 0 else extra


def _size_problems(listed: str, extra: int, arena: bool) -> list[Problem]:
    """Says when a deck is too big or too small.

    Args:
        listed: What the list holds: "97 cards", "80 cards and no commander".
        extra: How many cards too many, or short (below 0).
        arena: Whether it's an MTG Arena export.
    """
    if not extra:
        return []
    if extra > 0:
        return [
            Problem(
                f"{listed}, {extra} too many: a Commander deck is exactly "
                f"{DECK_SIZE}, your commander included.",
                f"Cut {wording.plural(extra, 'card')}.",
            )
        ]
    if arena:
        return [
            Problem(
                f"{listed}, {-extra} short of {DECK_SIZE}. MTG Arena "
                "exports leave out cards that aren't on Arena (often the "
                "commander too).",
                "Export as text or MTGO for the whole deck.",
                illegal=False,
            )
        ]
    return [
        Problem(
            f"{listed}, {-extra} short: a Commander deck is exactly "
            f"{DECK_SIZE}, your commander included.",
            f"Add {wording.plural(-extra, 'card')}.",
        )
    ]


def _commander_problems(
    commander: list[str], cards: dict[str, Card], size: int
) -> list[Problem]:
    """Says when there's no commander, or it can't be one."""
    if not commander:
        shuffled = (
            ", and yours may be shuffled into the library"
            if size >= DECK_SIZE
            else ""
        )
        return [
            Problem(
                "No commander found: the sims assume one that costs "
                f"{classify.TYPICAL_COMMANDER} mana{shuffled}.",
                'Put it under a "Commander" line in the list, or name it with '
                "--commander.",
                illegal=False,
            )
        ]
    problem = commanders.commander_problem(
        [cards[name] for name in commander if name in cards]
    )
    if not problem:
        return []
    text = problem.text[0].upper() + problem.text[1:] + "."
    if not problem.sure:
        return [Problem(text, "Read both cards to be sure.", illegal=False)]
    return [
        Problem(
            text,
            "Choose a commander that can lead a deck, or mark the right card "
            "as your commander.",
        )
    ]


def _banned_problems(legal: legality.Result | None) -> list[Problem]:
    """Names the banned cards."""
    if not legal:
        return []
    problems = []
    if legal["banned"]:
        problems.append(
            Problem(
                f"Banned in Commander: {'; '.join(legal['banned'])}.",
                f"Take {_them(legal['banned'])} out.",
                out=legal["banned"],
            )
        )
    problems += [
        Problem(
            f"{name} is banned as a companion in Commander (since "
            f"{legality.COMPANION_BAN_DATE}).",
            "It's legal in your 99 or as your commander, just not as your "
            "companion.",
        )
        for name in legal["banned_companion"]
    ]
    return problems


def _color_problems(
    entries: list[classify.Entry],
    cards: dict[str, Card],
    commander: list[str],
    rules: dict[str, Any],
) -> list[Problem]:
    """Names the cards outside the commander's colors."""
    if not commander:
        return []
    if rules["unknown"]:
        # A new Rulebreaker-style card this code can't read yet: say so and
        # skip the checks it could change, rather than give wrong warnings.
        said = "; ".join(f'"{line}"' for line in rules["unknown"])
        return [
            Problem(
                "Your commander changes the deck-building rules in a way "
                f"this tool can't read yet: {said}.",
                "Check your deck's colors and size yourself.",
                illegal=False,
            )
        ]
    outside = deckbuilding.outside_colors(entries, cards, commander, rules)
    if not outside:
        return []
    return [
        Problem(
            f"Outside your commander's colors: {'; '.join(outside)}.",
            f"Swap {_them(outside)} for cards in your colors.",
            out=outside,
        )
    ]


def _copy_problems(
    entries: list[classify.Entry],
    cards: dict[str, Card],
    commander: list[str],
    parsed: deckfile.ParsedList,
) -> list[Problem]:
    """Names cards past the one-copy rule (or the count a card allows)."""
    return [
        Problem(
            f"{copies} copies of {name}.",
            f"Cut {copies - allowed}: "
            + (
                "Commander decks allow one of each card (basic lands aside)."
                if allowed == 1
                else f"its text allows up to {allowed}."
            ),
        )
        for name, copies, allowed in deckbuilding.duplicates(
            entries, cards, commander, parsed
        )
    ]


def _card_problems(
    names: list[str], cards: dict[str, Card], offline: bool, today: str
) -> list[Problem]:
    """Names cards that are never legal, not out yet or not found."""
    problems = []
    never = deckbuilding.not_legal(names, cards, today)
    if never:
        problems.append(
            Problem(
                "Not Commander cards at all (Un-set acorn, Alchemy or "
                f"playtest cards): {'; '.join(never)}.",
                f"Swap {_them(never)} out.",
                out=never,
            )
        )
    unknown = sorted({name for name in names if name not in cards})
    if unknown:
        problems.append(
            Problem(
                (
                    "Not saved on this computer"
                    if offline
                    else "Not found on Scryfall"
                )
                + f", so left out of everything below: {'; '.join(unknown)}.",
                "Check again without --offline."
                if offline
                else "Check the spelling.",
                illegal=False,
            )
        )
    problems += [
        Problem(
            f"{name} isn't out until {release}, so it isn't legal yet.",
            "It should be once its set comes out.",
            illegal=False,
        )
        for name, release in deckbuilding.unreleased(names, cards, today)
    ]
    return problems


def _them(names: list[str]) -> str:
    """Returns "it" for one card and "them" for more."""
    return "it" if len(names) == 1 else "them"
