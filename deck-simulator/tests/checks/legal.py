"""Checks what's said of a deck that breaks Commander's rules."""

import datetime
from typing import Any

from modules import (
    classify,
    commanders,
    deckbuilding,
    deckfile,
    legality,
    rule_check,
    scryfall,
)
from tests.checks import support

LISTS: legality.Lists = {
    "fetched": "2026-12-22T00:00:00",
    "banned": ["Banned Card"],
    "game_changers": [],
}
ANY_SIZE = (
    "Rulebreaker \u2014 A deck with this commander has no maximum deck size."
)
NEW_RULE = (
    "Rulebreaker \u2014 If Odd Boss is your commander, your deck can't have "
    "cards named Island."
)


def _cards() -> dict[str, scryfall.Card]:
    """Returns the made-up cards the lists below hold."""
    legend = "Legendary Creature \u2014 Elf"
    made = [
        support.made_up_card(name, type_line, 2, text)
        for name, type_line, text in (
            ("Boss", legend, "Trample"),
            ("Big Boss", legend, ANY_SIZE),
            ("Odd Boss", legend, NEW_RULE),
            ("Helper", "Creature \u2014 Elf", "Trample"),
            ("Red Card", "Sorcery", "Scry 1."),
            ("Banned Card", "Sorcery", "Scry 1."),
            ("Joke Card", "Sorcery", "Scry 1."),
            ("Big Wheel", "Artifact \u2014 Attraction", "Visit \u2014 Scry 1."),
            ("Walker", "Legendary Planeswalker \u2014 Jace", "+1: Scry 1."),
            ("Forest", "Basic Land \u2014 Forest", "{T}: Add {G}."),
        )
    ]
    cards = {
        card["name"]: card
        | {"color_identity": ["G"], "commander_legal": "legal"}
        for card in made
    }
    cards["Red Card"]["color_identity"] = ["R"]
    cards["Joke Card"] |= {
        "commander_legal": "not_legal",
        "released_at": "2017-12-08",
    }
    return cards


# Made-up decks: (the list, its size, cards too many or short, how each
# problem that breaks a rule starts, how each other one does).
DECK_CASES: list[tuple[str, int, int, list[str], list[str]]] = [
    ("Commander\n1 Boss\n\nDeck\n99 Forest", 100, 0, [], []),
    (
        "Commander\n1 Boss\n\nDeck\n100 Forest",
        101,
        1,
        ["101 cards, 1 too many"],
        [],
    ),
    (
        "Commander\n1 Boss\n\nDeck\n96 Forest",
        97,
        -3,
        ["97 cards, 3 short"],
        [],
    ),
    # An Attraction isn't one of the 100: a deck with 22 of them was told to
    # cut 22 cards. A planeswalker is no plane.
    (
        "Commander\n1 Boss\n\nDeck\n98 Forest\n1 Walker\n\n"
        "Attractions\n1 Big Wheel",
        100,
        0,
        [],
        [],
    ),
    ("Commander\n1 Boss\n\nDeck\n99 Forest\n1 Big Wheel", 100, 0, [], []),
    # Moxfield's page heads its pile of stickers this way. Read as a card, it
    # made a legal deck one card too many.
    (
        "Commander\n1 Boss\n\nDeck\n99 Forest\n\nSticker Sheets\n1 Big Wheel",
        100,
        0,
        [],
        [],
    ),
    # A misspelled card still counts, so the size is right.
    (
        "Commander\n1 Boss\n\nDeck\n98 Forest\n1 Tpyo",
        100,
        0,
        [],
        ["Not found on Scryfall"],
    ),
    # Everything at once; the size comes first.
    (
        "Commander\n1 Helper\n\nDeck\n96 Forest\n1 Red Card\n1 Banned Card\n"
        "1 Joke Card\n2 Boss\n1 Tpyo",
        103,
        3,
        [
            "103 cards, 3 too many",
            "Helper can't be a commander",
            "Banned in Commander: Banned Card.",
            "Outside your commander's colors: Red Card.",
            "2 copies of Boss.",
            "Not Commander cards at all",
        ],
        ["Not found on Scryfall"],
    ),
    # The commander listed again in the 99 is a card too many.
    (
        "Commander\n1 Boss\n\nDeck\n99 Forest\n1 Boss",
        101,
        1,
        ["101 cards, 1 too many", "2 copies of Boss."],
        [],
    ),
    # No commander marked: 99 or 100 cards could both be right.
    ("99 Forest", 99, 0, [], ["No commander found"]),
    ("99 Forest\n1 Helper", 100, 0, [], ["No commander found"]),
    (
        "99 Forest\n2 Helper",
        101,
        1,
        ["101 cards and no commander, 1 too many", "2 copies of Helper."],
        ["No commander found"],
    ),
    (
        "80 Forest",
        80,
        -19,
        ["80 cards and no commander, 19 short"],
        ["No commander found"],
    ),
    # A commander that allows any number of cards, but not too few.
    ("Commander\n1 Big Boss\n\nDeck\n150 Forest", 151, 0, [], []),
    (
        "Commander\n1 Big Boss\n\nDeck\n90 Forest",
        91,
        -9,
        ["91 cards, 9 short"],
        [],
    ),
    # A rule this code can't read: no guess about colors or size.
    (
        "Commander\n1 Odd Boss\n\nDeck\n120 Forest\n1 Red Card",
        122,
        0,
        [],
        ["Your commander changes the deck-building rules"],
    ),
]


def _check(text: str, cards: dict[str, scryfall.Card]) -> rule_check.RuleCheck:
    """Checks a made-up list as analyze.py would."""
    parsed, _ = deckbuilding.set_aside(deckfile.parse(text), cards)
    commander = commanders.find_commander(parsed, cards, None)
    entries, _ = classify.build(parsed, cards, commander)
    leaders = [cards[name] for name in commander if name in cards]
    return rule_check.check(
        parsed,
        cards,
        commander,
        entries,
        deckbuilding.deck_rules(leaders),
        legality.check([entry["name"] for entry in entries], LISTS),
        banned_list=datetime.date(2026, 12, 14),
        when=datetime.datetime.fromisoformat(f"{support.TEST_DAY}T09:05"),
    )


def _check_dates(results: support.Results) -> int:
    """Checks a verdict says when it's from, and doesn't claim too much.

    Returns:
        How many cases it checked.
    """
    problem = rule_check.Problem("Off.", "Fix it.")
    unsure = problem._replace(illegal=False)
    noon = datetime.datetime(2026, 12, 22, 12, 0)
    day = datetime.date(2026, 12, 21)
    partly = "no broken rules found, but not everything could be checked"
    cases: list[
        tuple[list[rule_check.Problem], datetime.date | None, str, str]
    ] = [
        ([], day, "legal in Commander", "(banned list from December 21, 2026)"),
        ([problem, unsure], day, "not legal in Commander", "December 21"),
        ([unsure], day, partly, "December 21"),
        # Without the banned list, a clean deck may still hold a banned card.
        ([], None, partly, "bans weren't checked"),
        ([problem], None, "not legal in Commander", "bans weren't checked"),
    ]
    for problems, banned_list, verdict, basis in cases:
        checked = rule_check.RuleCheck(100, 0, 0, problems, noon, banned_list)
        got = rule_check.verdict(checked), rule_check.basis(checked)
        if got[0] != verdict or basis not in got[1]:
            results.fail(f"{problems}, {banned_list}: {got}")
    clocks = {0: "12:07 AM", 9: "9:07 AM", 12: "12:07 PM", 23: "11:07 PM"}
    for hour, clock in clocks.items():
        words = rule_check.time_words(noon.replace(hour=hour, minute=7))
        if words != f"December 22, 2026 at {clock}":
            results.fail(f"{hour}:07 is {words!r}")
    return len(cases) + len(clocks)


def check_legal() -> int:
    """Checks what's wrong with made-up decks, and how to fix it."""
    results = support.Results("legal decks")
    cards = _cards()
    for text, size, extra, illegal, unsure in DECK_CASES:
        got = _check(text, cards)
        found: list[Any] = [got.size, got.extra]
        for problems, starts in (
            (got.illegal, illegal),
            (got.unsure, unsure),
        ):
            found.append([problem.text for problem in problems])
            if len(problems) != len(starts) or not all(
                problem.text.startswith(start) and problem.fix
                for problem, start in zip(problems, starts, strict=True)
            ):
                results.fail(f"{text!r}: {found[-1]}, expected {starts}")
        if found[:2] != [size, extra]:
            results.fail(f"{text!r}: {found[:2]}, expected {[size, extra]}")
    # The last deck with everything wrong: a plan must not spare these.
    [(text, *_)] = [case for case in DECK_CASES if "Joke Card" in case[0]]
    gone = _check(text, cards).must_go
    if gone != {"Red Card", "Banned Card", "Joke Card"}:
        results.fail(f"cards that have to come out: {gone}")
    return results.finish(
        len(DECK_CASES) + 1 + _check_dates(results), "judged right"
    )
