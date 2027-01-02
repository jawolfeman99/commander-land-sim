"""Checks what's written down about the sorter: reasons, keywords, judgments.

Those are what --explain says of a card, the keywords the sorter knows, why a
card that looks misread is right, and the cards sorted a way on purpose.
"""

import contextlib
import importlib.util
import io
import json
import os
import re
import tempfile
import types
from unittest import mock

from modules import (
    abilities,
    cardsort,
    cardtext,
    classify,
    discounts,
    explain,
    keywords,
    notes,
    scryfall,
)
from tests import card_rows, every_card, misreads, new_keywords
from tests.checks import deck_needs, support

# Made-up cards and what analyze.py --explain must say about each:
# (name, type line, mana value, rules text, colors it makes, lines it must
# have, each the start of a line once stripped).
EXPLAIN_CASES = [
    (
        "Draw Two",
        "Instant",
        2,
        "Draw two cards.",
        [],
        ["Sorted as: draw2", "What the sims don't play: nothing"],
    ),
    # What was set aside for a later stage is shown.
    (
        "Late Rock",
        "Artifact",
        2,
        "Start your engines!\nMax speed \u2014 {T}: Add {R}{R}.",
        ["R"],
        [
            "Left out, as it comes only at max speed: {T}: Add {R}{R}.",
            "Sorted as: spell",
        ],
    ),
    # A one-shot draw in combat isn't counted, and --explain points at it.
    (
        "Combat Insight",
        "Instant",
        3,
        "Whenever target creature deals combat damage to a player this turn, "
        "draw that many cards.",
        [],
        ["Sorted as: spell", "Its text mentions card draw"],
    ),
    # One your opponents feed too, whatever deck it's in.
    (
        "Niv",
        "Creature \u2014 Dragon",
        3,
        "Whenever a player casts an instant or sorcery spell, draw a card.",
        [],
        [
            "Sorted as: engine",
            "It draws when a player casts an instant or sorcery spell: a "
            "guess, since your opponents can do that too, in a deck where "
            "fewer than 1 card in 10 does that",
        ],
    ),
    # A draw engine in the right deck only.
    (
        "Tails",
        "Creature \u2014 Fox",
        3,
        deck_needs.VEHICLE_DRAW,
        [],
        [
            "Sorted as: engine",
            "It draws when a Vehicle you control enters: spell in a deck "
            "where fewer than 1 card in 10 does that",
            "What the sims don't play: nothing",
        ],
    ),
    (
        "Coastal Raider",
        "Creature \u2014 Human Pirate",
        3,
        "Whenever this creature deals combat damage to a player, draw a card.",
        [],
        ["Sorted as: engine", "What it draws depends on combat"],
    ),
    (
        "Slow Grove",
        "Land",
        0,
        "This land enters tapped.\n{T}: Add {G}.",
        ["G"],
        ["Sorted as: land tapped", "Colors it makes: G"],
    ),
    (
        "Hangar",
        "Land",
        0,
        deck_needs.HANGAR,
        ["C", "U"],
        [
            "Colors it makes: U",
            "Only to cast a Pilot or Vehicle spell: if that's fewer than half "
            "of a deck's cards with a color, it counts as colorless only",
        ],
    ),
    (
        "Lone Partner",
        "Legendary Creature \u2014 Elf",
        3,
        "Partner\nAt the beginning of your upkeep, draw a card.",
        [],
        ["As a commander:", "pairs with: partner", "ability the sims play:"],
    ),
]


# How a card's kind and note look next to Scryfall's tags: (case, its kind,
# whether it has no note, its tags, whether that looks wrong).
MISREAD_CASES: list[tuple[str, str, bool, set[str], bool]] = [
    ("ramp with no note", "spell", True, {"ramp"}, True),
    ("ramp with a note", "spell", False, {"ramp"}, False),
    ("draw nobody tagged", "draw2", True, set(), True),
    ("draw", "draw2", True, {"card-advantage"}, False),
    ("one draw counted every turn", "engine", True, {"card-advantage"}, True),
    (
        "draw every turn",
        "engine",
        True,
        {"card-advantage", "repeatable-draw"},
        False,
    ),
    ("ramp nobody tagged", "rock", True, set(), True),
    ("a plain spell", "spell", True, set(), False),
]


def _uses(module: types.ModuleType) -> list[types.ModuleType]:
    """Returns the simulator's modules that one imports."""
    return [
        value
        for value in vars(module).values()
        if isinstance(value, types.ModuleType)
        and value.__name__.startswith("modules.")
    ]


def _check_sorter(results: support.Results) -> None:
    """Checks classify.SORTER has every module that reads a card, in order.

    Luck and the commander's card types were left out, so --explain never named
    their patterns and no coverage card was picked for them.
    """
    used = [classify]
    for module in used:
        used += [each for each in _uses(module) if each not in used]
    for module in used[1:]:
        if cardtext in _uses(module) and module not in classify.SORTER:
            results.fail(f"{module.__name__} isn't in classify.SORTER")
    for place, module in enumerate(classify.SORTER):
        for each in _uses(module):
            if each in classify.SORTER[place:]:
                results.fail(
                    f"SORTER has {module.__name__} before {each.__name__}, "
                    "which it uses"
                )


def check_explain() -> int:
    """Checks what --explain says about made-up cards."""
    results = support.Results("explain")
    _check_sorter(results)
    for name, type_line, mana_value, text, colors, wanted in EXPLAIN_CASES:
        card = support.made_up_card(name, type_line, mana_value, text)
        card["produced_mana"] = colors
        lines = [line.strip() for line in explain.card_lines(card)]
        missing = [
            want
            for want in wanted
            if not any(line.startswith(want) for line in lines)
        ]
        if missing:
            results.fail(f"{name!r}: no line starting {missing}")
    # Bloomvine Regent's Omen was called "its Adventure spell".
    for layout, type_line, called in (
        ("adventure", "Sorcery \u2014 Omen", "Omen"),
        ("adventure", "Sorcery \u2014 Adventure", "Adventure"),
        ("prepare", "Sorcery", "prepared"),
    ):
        halves = [
            support.made_up_card(
                "Regent", "Creature", 5, "This creature enters prepared."
            ),
            support.made_up_card("Claim", type_line, 3, "Draw two cards."),
        ]
        whole = support.made_up_card("Regent // Claim", "Creature", 5, "")
        why = cardsort.classify_card(
            whole | {"layout": layout, "faces": halves}
        )["why"]
        if not why.startswith(f"its {called} spell: "):
            results.fail(f"a {called} spell: sorted as {why!r}")
    _check_prepared(results)
    # Research // Development: one card for 5 mana, not for the 2 of Research.
    halves = [
        support.made_up_card(name, "Instant", cost, text)
        | {"mana_cost": f"{{{cost}}}"}
        for name, cost, text in (
            ("Research", 2, "You gain 4 life."),
            ("Development", 5, "Draw a card."),
        )
    ]
    split = support.made_up_card(
        "Research // Development",
        "Instant",
        7,
        " // ".join(half["oracle_text"] for half in halves),
    )
    kind = cardsort.classify_card(split | {"layout": "split", "faces": halves})
    if kind["kind"] != "spell":
        results.fail(f"a split card's costly half: sorted as {kind['kind']}")
    return results.finish(len(EXPLAIN_CASES) + 6)


def _check_prepared(results: support.Results) -> None:
    """Checks the note for a creature whose spell draws once it's prepared.

    Tam, Observant Sequencer // Deep Sight had none.
    """
    for spell, expected in (
        (
            "You draw a card and gain 1 life.",
            "draws cards, but only once it's prepared, which the sims don't "
            "play, played as a plain spell",
        ),
        ("Destroy target creature.", ""),
    ):
        halves = [
            support.made_up_card(
                "Tam",
                "Creature",
                4,
                "Whenever a land you control enters, Tam becomes prepared.",
            ),
            support.made_up_card("Sight", "Sorcery", 2, spell),
        ]
        whole = support.made_up_card("Tam // Sight", "Creature", 4, "")
        card = whole | {"layout": "prepare", "faces": halves}
        kind = cardsort.classify_card(card)["kind"]
        got = notes.not_modeled(card, kind).text
        if (kind, got) != ("spell", expected):
            results.fail(f"prepared for {spell!r}: {kind}, note {got!r}")


LEGEND = "Legendary Creature \u2014 Human Druid"
# A commander's text, a kind it has in a deck, and whether its two readings
# disagree then.
READING_CASES = [
    # Jaheira, Friend of the Forest was a mana rock in a deck.
    ('Tokens you control have "{T}: Add {G}."', "rock", True),
    ('Tokens you control have "{T}: Add {G}."', "spell", False),
    ("{T}: Add {G}.", "rock", False),
    ("Whenever you cast a spell, draw a card.", "spell", True),
    ("Whenever you cast a spell, draw a card.", "engine", False),
    # Only a deck counts a draw you pay for each time.
    ("{4}{U}: Draw a card.", "engine", False),
    (
        "At the beginning of your upkeep, return target creature card from "
        "your graveyard to your hand.",
        "spell",
        True,
    ),
]


# A card's text, and whether one of its abilities, read alone, does something
# that the card's note doesn't say.
UNSAID_CASES = [
    # Oracle of Mul Daya's note says both.
    (
        "You may play an additional land on each of your turns.\nYou may play "
        "lands from the top of your library.",
        False,
    ),
    # "That card" is the land from the line before (Caravan Vigil), which only
    # a person can tell.
    (
        "When this creature enters, search your library for a basic land card, "
        "reveal it, put it into your hand, then shuffle.\nMorbid \u2014 You "
        "may put that card onto the battlefield instead of putting it into "
        "your hand if a creature died this turn.",
        True,
    ),
    # One way to make mana is enough to say.
    (
        "You don't lose unspent red mana as steps and phases end.\nWhenever "
        "you cast an instant or sorcery spell, add {R}.",
        False,
    ),
]


# Lines that count for a card in your hand or graveyard, or for another card's
# commander. Each looks out of place in a commander's text unless the rules for
# one (abilities._once_cast) leave it out.
PLACE_CASES = [
    # White Tiger, Amulet Keeper's card comes from the graveyard.
    "{3}{G}, Exile this card from your graveyard: You may put a land card from "
    "your hand onto the battlefield.",
    # Ith, High Arcanist's suspend has no reminder text.
    "Suspend 4\u2014{W}",
    # Nakia, Wakandan Operative.
    "Whenever your commander enters, you become the monarch.",
]


# The rule a reason goes by: "(mana_sinks.sink)".
RULE_NAMED = re.compile(r"\((\w+)\.(\w+)\)")


def _is_rule(module: str, name: str) -> bool:
    """Tells whether a module of the simulator defines a function or constant.

    Not one it only imports, from where it has moved to.
    """
    spec = importlib.util.find_spec(f"modules.{module}")
    if spec is None or spec.origin is None:
        return False
    with open(spec.origin, encoding="utf-8") as source:
        return bool(
            re.search(rf"^(?:def )?{name}\b(?: =|:|\()", source.read(), re.M)
        )


# The day the tags were saved (None: never), the day the cards were, and
# whether the tags have to be downloaded again.
TAG_DAYS = [
    (None, "2026-12-20", True),
    # The banned cards came with the newer cards, and looked untagged.
    ("2026-12-24", "2027-01-01", True),
    ("2027-01-01", "2027-01-01", False),
    ("2027-01-02", "2027-01-01", False),
]


def _check_tag_days(results: support.Results) -> int:
    """Checks that tags older than the cards are downloaded again.

    Returns:
        How many cases it checked.
    """
    for tags_day, cards_day, expected in TAG_DAYS:
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(
                misreads, "SAVED_TAGS", os.path.join(folder, "tags.json")
            ),
            mock.patch.object(
                every_card, "read_saved", return_value=({}, cards_day, 0)
            ),
            mock.patch.object(scryfall, "search", return_value=[]) as search,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            if tags_day:
                with open(misreads.SAVED_TAGS, "w", encoding="utf-8") as out:
                    json.dump({"date": tags_day, "tags": {}}, out)
            misreads.load_tags()
        if search.called != expected:
            results.fail(
                f"tags of {tags_day} for cards of {cards_day}: downloaded "
                f"again is {search.called}"
            )
    return len(TAG_DAYS)


def check_misreads() -> int:
    """Checks each popular card that looks misread has a reason it's right.

    So a rule that stops matching one says so here, and not in a deck's
    report. Goes by the cards' own text: Scryfall's tags aren't saved. A rule
    that a reason names has to be where it says.
    """
    listed = misreads.read_list()
    popular = support.read_json(support.POPULAR)
    results = support.Results("misreads")
    for name, looks in misreads.find(popular).items():
        if not listed.get(name, ("", ""))[1]:
            results.fail(
                f"{name} looks misread: {looks}. Fix the rule, or say in "
                "misreads.tsv why it's right"
            )
    for case, kind, silent, tags, expected in MISREAD_CASES:
        found = misreads.against_tags(kind, silent, tags)
        if bool(found) != expected:
            results.fail(f"{case}: {found}")
    for text, kind, expected in READING_CASES:
        card = support.made_up_card("Leader", LEGEND, 3, text)
        found = misreads.two_readings(card, kind, silent=True)
        if bool(found) != expected:
            results.fail(f"{text!r} as {kind}: {found}")
    for text, expected in UNSAID_CASES:
        card = support.made_up_card("Leader", LEGEND, 3, text)
        found = misreads.unsaid(card, "spell")
        if bool(found) != expected:
            results.fail(f"{text!r}: {found}")
    for text in PLACE_CASES:
        card = support.made_up_card("Leader", LEGEND, 3, text)
        # One with no cost at all can only be suspended.
        card["mana_cost"] = "{3}"
        found = misreads.out_of_place(card)
        with mock.patch.object(abilities, "_once_cast", lambda card: card):
            misread = misreads.out_of_place(card)
        if found or not misread:
            results.fail(f"{text!r}: {found}, and misread {misread}")
    rules = {
        rule for _, why in listed.values() for rule in RULE_NAMED.findall(why)
    }
    for module, name in sorted(rules):
        if not _is_rule(module, name):
            results.fail(
                f"misreads.tsv names {module}.{name}, which isn't there"
            )
    return results.finish(
        len(popular)
        + len(MISREAD_CASES)
        + len(READING_CASES)
        + len(UNSAID_CASES)
        + len(PLACE_CASES)
        + len(rules)
        + _check_tag_days(results)
    )


# Made-up cards with a keyword or token no set has, the same words on two cards:
# (its keywords, its text, whether new_keywords.untaught should name it).
KEYWORD_CASES = [
    (["Overbook"], "Overbook (Draw a card, then draw a card.)", "overbook"),
    # It's the last thing named that a reminder explains.
    (
        ["Landfall", "Overbook"],
        "Landfall \u2014 Whenever a land you control enters, overbook. (Draw "
        "two cards.)",
        "overbook",
    ),
    (
        [],
        "Create X Library Card tokens. (They're artifacts with "
        '"{T}, Sacrifice this token: Draw a card.")',
        "library card token",
    ),
    (["Overbook"], "Overbook (You may cast this for {1}.)", "overbook"),
    # Nothing the sims count, a keyword they know, and nothing explained.
    (["Overbook"], "Overbook (It can't be blocked.)", ""),
    (["Investigate"], "Investigate. (Create a Clue token. Draw.)", ""),
    (["Overbook"], "Overbook\nDraw a card.", ""),
    ([], "Create a Human token. (It's a creature.)", ""),
]


def check_keywords() -> int:
    """Checks the test cards' keywords are in keywords.py, with a reason."""
    results = support.Results("keywords")
    cards = [
        card
        for path in (support.CARDS, support.POPULAR, support.COVERAGE)
        for card in support.read_json(path).values()
    ]
    for name, what in new_keywords.untaught(cards).items():
        results.fail(f"{name} isn't in keywords.py: {what}")
    for has, text, wanted in KEYWORD_CASES:
        pair = [
            support.made_up_card(name, "Sorcery", 2, text) | {"keywords": has}
            for name in ("One", "Other")
        ]
        found = list(new_keywords.untaught(pair))
        if found != [wanted] * bool(wanted):
            results.fail(f"{text!r}: found {found}, not {wanted!r}")
        if new_keywords.untaught(pair[:1]):
            results.fail(f"{text!r}: found on one card alone")
    sorter = {
        module.__name__.split(".")[-1]: module for module in classify.SORTER
    }
    for keyword in keywords.KEYWORDS:
        does = keyword.does
        read_as = does is keywords.Does.READ_AS
        explained = does in (keywords.Does.OWN_RULE, keywords.Does.NOTHING)
        if bool(keyword.pattern and keyword.meaning) != read_as:
            results.fail(f"{keyword.name}: only READ_AS has a pattern")
        if bool(keyword.why) != explained:
            results.fail(f"{keyword.name}: why is for OWN_RULE and NOTHING")
        if does is keywords.Does.OWN_RULE:
            module, _, rule = keyword.why.partition(".")
            if not hasattr(sorter.get(module), rule):
                results.fail(f"{keyword.name}: there's no {keyword.why}")
    if len({keyword.name for keyword in keywords.KEYWORDS}) != len(
        keywords.KEYWORDS
    ):
        results.fail("a keyword is in KEYWORDS twice")
    return results.finish(len(KEYWORD_CASES) + len(keywords.KEYWORDS) + 1)


def check_second_prices() -> int:
    """Checks that keywords.py has each second price the cards explain."""
    results = support.Results("second-prices")
    second_prices = keywords.named(keywords.Does.SECOND_PRICE)
    cards = support.read_json(support.POPULAR) | support.read_json(
        support.COVERAGE
    )
    for name, card in cards.items():
        text = cardtext.front_face(card)["oracle_text"]
        named = discounts.SECOND_PRICE.search(text)
        if named and named[1].lower() not in second_prices:
            results.fail(
                f"{name}: {named[1]} isn't a SECOND_PRICE in keywords.py"
            )
    # Greater Gargadon costs 10, or {R}. Its reminder text doesn't name the
    # price, and with no mana cost Suspend would be the only one.
    gargadon = support.made_up_card(
        "Gargadon", "Creature — Beast", 10, "Suspend 10—{R}"
    ) | {"mana_cost": "{9}{R}"}
    said = notes.not_modeled(gargadon, "spell").does
    if not said.startswith("can be cast for 1 mana (suspend)"):
        results.fail(f"a 10-mana card with Suspend for {{R}}: {said!r}")
    return results.finish(len(cards) + 1)


def check_pinned_check() -> int:
    """Checks every_card.py's weekly rewording check on made-up cards.

    A card reworded the same way passes, one whose new wording sorts
    differently fails, and so does a pinned card that's gone.

    Returns:
        1 if the check got any of them wrong, else 0.
    """
    land = support.made_up_card(
        "Grove", "Land", 0, "This land enters tapped.\n{T}: Add {G}."
    )
    land["produced_mana"] = ["G"]
    value = support.made_up_card(
        "Scout",
        "Creature \u2014 Elf",
        3,
        "When this creature enters the battlefield, draw a card.",
    )
    gone = support.made_up_card("Old Name", "Instant", 1, "Draw a card.")
    fresh = {
        "Grove": dict(land, oracle_text="{T}: Add {G}."),
        "Scout": dict(
            value, oracle_text="When this creature enters, draw a card."
        ),
    }
    pinned = {
        name: every_card.pinned_copy(card)
        for name, card in (
            ("Grove", land),
            ("Scout", value),
            ("Old Name", gone),
        )
    }
    saved_pinned = every_card.PINNED
    summary = os.environ.pop("GITHUB_STEP_SUMMARY", None)
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "pinned.json")
        with open(path, "w", encoding="utf-8") as saved:
            json.dump(pinned, saved)
        every_card.PINNED = (path,)
        try:
            with contextlib.redirect_stdout(out):
                failed = every_card.pinned_check(
                    {
                        name: every_card.pinned_copy(card)
                        for name, card in fresh.items()
                    }
                )
        finally:
            every_card.PINNED = saved_pinned
            if summary is not None:
                os.environ["GITHUB_STEP_SUMMARY"] = summary
    report = out.getvalue()
    expected = [
        "Grove (pinned.json): land tapped G -> land G",
        "Not in the download",
        "Old Name (pinned.json)",
        "sorted the same (1)",
        "Scout (pinned.json)",
        "1 sorted differently, 1 reworded the same way, 1 gone",
    ]
    missing = [part for part in expected if part not in report]
    if failed != 1 or missing:
        print(f"FAIL pinned check: exit {failed}, missing {missing}")
        print(report)
        return 1
    print("pinned check: a rewording, a move and a gone card all caught")
    return 0


def check_judgments() -> int:
    """Checks the cards sorted a certain way on purpose (judgments.tsv).

    A card that sorts differently fails with the reason it was decided, so
    a rule fix can't quietly undo a judgment call.

    Returns:
        How many failed.
    """
    cards: dict[str, scryfall.Card] = {}
    for path in every_card.PINNED:
        cards.update(support.read_json(path))
    judgments = support.read_judgments()
    results = support.Results("judgments")
    for fields in judgments:
        if len(fields) != 4:
            results.fail(f"not 4 tab-separated columns: {fields}")
            continue
        name, decided, note, why = fields
        if name not in cards:
            results.fail(
                f"{name!r}: no card data; run python "
                "tests/every_card.py --save-judged"
            )
            continue
        row = card_rows.card_row(cards[name])
        got_note = row.split("\t")[1]
        wrong = []
        if card_rows.short(row) != decided:
            wrong.append(f"sorts as {card_rows.short(row)}, not {decided}")
        if note == "none" and got_note:
            wrong.append(f"has a note ({got_note})")
        elif note not in ("", "none") and not got_note.startswith(note):
            wrong.append(f"note is {got_note or 'none'!r}, not {note!r}...")
        if wrong:
            results.fail(
                f"{name!r}: {'; '.join(wrong)}. Decided on purpose: {why}"
            )
    return results.finish(len(judgments), "sorted as decided")
