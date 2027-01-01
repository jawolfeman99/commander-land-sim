#!/usr/bin/env python3
"""Checks made-up decks, and finds reports that contradict themselves.

A report is wrong if it says "4 of 5 healthy" beside two red signs, or shows a
table of a deck next to itself. No single deck shows every such mistake, so
this makes many up, checks each one as analyze.py does and reads its pages:

    python tests/made_up_decks.py              # 60 decks (about a minute)
    python tests/made_up_decks.py --decks 500  # a longer look
    python tests/made_up_decks.py --every-card # from every card in the game
    python tests/made_up_decks.py --only 37 --keep there   # one, kept to read

A deck is a real commander (or two) with cards in its colors, drawn from the
test decks' (cards.json, so no internet is needed), and any mix of lands, ramp
and spells: some are sensible, some flooded with lands or short of them. Each
is full of something (THEMES): Sagas, lands that enter tapped, two commanders.
Deck 37 is always the same deck. They play few games, so their numbers jump
around and more of the report's sentences come up.

What it looks for is in PROBLEMS, one function each. A mistake you spot in a
report by eye belongs there, so it's looked for from then on.
"""

import argparse
import collections
import concurrent.futures
import contextlib
import dataclasses
import functools
import html
import io
import itertools
import os
import random
import re
import sys
import tempfile
import traceback
from collections.abc import Callable
from typing import NamedTuple
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(HERE))
import analyze  # noqa: E402
from modules import (  # noqa: E402
    advice,
    card_changes,
    cardsort,
    cardtext,
    commanders,
    console,
    deck_results,
    health,
    html_report,
    legality,
    mana_sinks,
    options,
    questions,
    result_pages,
    results,
    rule_check,
    scryfall,
    staging,
)
from modules.questions import (  # noqa: E402
    colors,
    curve_shape,
    land_sweep,
    plan,
    trade_offs,
    your_deck,
)
from tests import every_card  # noqa: E402
from tests.checks import report, support  # noqa: E402

# Few, in enough batches to say what's luck.
GAMES, BATCHES = 80, 4
# How many of its 99 cards a deck may have of each kind, at least and at most.
LANDS = (26, 46)
RAMP = (0, 16)
DRAW = (0, 18)
# How often a deck isn't quite 100 cards, or has a card that can't be found.
WRONG_SIZE = 0.1
MISSPELLED = 0.1
BASICS = {
    "W": "Plains",
    "U": "Island",
    "B": "Swamp",
    "R": "Mountain",
    "G": "Forest",
}
Cards = dict[str, scryfall.Card]


@dataclasses.dataclass
class Checked:
    """One made-up deck's check, as its reader sees it.

    Attributes:
        found: What the check found.
        pages: Each page's HTML, by its file's name.
        text: report.txt.
        again: The pages drawn again from what was saved.
        leaders: Its commanders' cards, by name as listed.
    """

    found: deck_results.DeckResults
    pages: dict[str, str]
    text: str
    again: dict[str, str]
    leaders: Cards

    @property
    def report(self) -> str:
        """report.html."""
        return self.pages[result_pages.REPORT]


class Theme(NamedTuple):
    """What a made-up deck is full of, past its mix of kinds.

    Attributes:
        name: What to call it.
        types: Matches the type lines of its cards, or "" for any.
        text: Matches their text, or "" for any.
        pair: Whether it needs two commanders.
        wants_mana: Whether its commander has an ability that uses up a lot
            of mana, as Captain Benjamin Sisko's does.
    """

    name: str
    types: str = ""
    text: str = ""
    pair: bool = False
    wants_mana: bool = False

    def has(self, card: scryfall.Card) -> bool:
        """Says whether a card is one of the theme's."""
        words = [
            card["oracle_text"],
            *(f["oracle_text"] for f in card["faces"]),
        ]
        return bool(self.types or self.text) and bool(
            re.search(self.types, card["type_line"])
            and re.search(self.text, "\n".join(map(str, words)))
        )


# Decks go through these in turn, so any run this long has one of each. A kind
# of card that the reports got wrong once belongs here.
THEMES = [
    Theme("anything"),
    Theme("two commanders", pair=True),
    Theme("Sagas", types=r"\bSaga\b"),
    Theme("the monarch", text=r"\bmonarch\b|\bthe initiative\b"),
    Theme(
        "lands for some creatures",
        types=r"\bLand\b",
        text=r"\bchosen type\b|\bSpend this mana only\b",
    ),
    Theme("tapped lands", types=r"\bLand\b", text=r"\benters tapped\b"),
    Theme("planeswalkers", types=r"\bPlaneswalker\b"),
    Theme("Vehicles", types=r"\bVehicle\b"),
    Theme("two sides", types=r"//"),
    Theme("X spells", text=r"\bX is\b|\bX (?:cards|damage|target)\b"),
    Theme("free spells", text=r"\bwithout paying\b"),
    Theme("rooms and cases", types=r"\b(?:Room|Case|Class)\b"),
    Theme("tokens that make mana", text=r"\b(?:Treasure|Powerstone|Lander)\b"),
    Theme("cards from your graveyard", text=r"\bfrom your graveyard\b"),
    Theme("a commander that wants mana", wants_mana=True),
]
# How much of a theme's cards in its colors a deck plays, at least.
THEME_SHARE = 0.3
# How many of the cards given are looked through for one deck: enough for any
# mix, and few enough to sort in a moment.
LOOKED_THROUGH = 2500


def make_deck(cards: Cards, number: int) -> str:
    """Makes up a deck: its list, one card per line.

    Args:
        cards: The cards to draw from.
        number: Which deck; the same number is always the same deck.
    """
    rng = random.Random(number)
    theme = THEMES[number % len(THEMES)]
    leaders = _leaders(cards, rng, theme)
    colors = {c for name in leaders for c in cards[name]["color_identity"]}
    able = [
        name
        for name in sorted(cards)
        if name not in leaders
        and "Basic" not in cards[name]["type_line"]
        and not set(cards[name]["color_identity"]) - colors
    ]
    share = rng.uniform(THEME_SHARE, 1)
    themed = [
        name for name in able if theme.has(cards[name]) and rng.random() < share
    ]
    rest = sorted(set(able) - set(themed))
    kinds = _by_kind(
        cards,
        rng.sample(themed, min(len(themed), rule_check.DECK_SIZE))
        + rng.sample(rest, min(len(rest), LOOKED_THROUGH)),
    )
    size = rule_check.DECK_SIZE - len(leaders)
    if rng.random() < WRONG_SIZE:
        size += rng.choice((-3, -1, 1, 4))
    lands = rng.randint(*LANDS)
    chosen = []
    # The theme's cards come first in each kind.
    for group, (least, most) in (("ramp", RAMP), ("draw", DRAW)):
        chosen += kinds[group][: rng.randint(least, most)]
    special = kinds["land"][: rng.randint(0, lands)]
    chosen += special
    chosen += kinds[""][: size - lands - len(chosen) + len(special)]
    if rng.random() < MISSPELLED:
        chosen.append("Sol Rnig")
    basics = [BASICS[color] for color in sorted(colors)] or ["Wastes"]
    fill = collections.Counter(
        rng.choice(basics) for _ in range(size - len(chosen))
    )
    return "\n".join(
        [
            "Commander",
            *(f"1 {name}" for name in leaders),
            "",
            "Deck",
            *(f"1 {name}" for name in chosen),
            *(f"{count} {name}" for name, count in fill.items()),
        ]
    )


def _by_kind(cards: Cards, names: list[str]) -> dict[str, list[str]]:
    """Groups cards by what a deck has a number of: "" is any other spell."""
    kinds: dict[str, list[str]] = {"land": [], "ramp": [], "draw": [], "": []}
    for name in names:
        kind = cardsort.classify_card(cards[name])["kind"]
        group = (
            "land"
            if kind == "land"
            else "ramp"
            if kind in cardsort.RAMP
            else "draw"
            if kind in cardsort.DRAW
            else ""
        )
        kinds[group].append(name)
    return kinds


def _leaders(cards: Cards, rng: random.Random, theme: Theme) -> list[str]:
    """Picks a commander, or two that go together.

    Args:
        cards: The cards to pick from.
        rng: Picks them.
        theme: Whether there must be two, or one that wants mana.
    """
    able = [
        name
        for name in sorted(cards)
        if commanders.can_command(cards[name])
        and (not theme.wants_mana or mana_sinks.sink_mana(cards[name]))
    ]
    paired = [name for name in able if commanders.pairings(cards[name])]
    pool = paired if theme.pair else able
    for first in rng.sample(pool, max(len(paired), 1)):
        partners = [
            name
            for name in (paired if commanders.pairings(cards[first]) else [])
            if name != first
            and not commanders.commander_problem([cards[first], cards[name]])
        ]
        if partners:
            return [first, rng.choice(partners)]
        if not theme.pair:
            return [first]
    raise LookupError("no two of these cards can be commanders together")


def check_deck(cards: Cards, number: int, folder: str) -> Checked:
    """Checks a made-up deck as analyze.py does, into a folder."""
    source = os.path.join(folder, f"made_up_{number}.txt")
    results.write_text(source, make_deck(cards, number))
    args = options.read(
        None,
        [
            source,
            "--offline",
            "--workers=1",
            f"--games={GAMES}",
            f"--batches={BATCHES}",
        ],
    )
    out = os.path.join(folder, "results")
    lists: legality.Lists = support.read_json(support.LISTS)

    def look_up(names: list[str], **_: object) -> Cards:
        """Finds cards in the test decks', not on Scryfall."""
        return {name: cards[name] for name in names if name in cards}

    with (
        mock.patch.object(scryfall, "lookup", look_up),
        mock.patch.object(legality, "load_lists", lambda **_: lists),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        analyze.check_deck(staging.Deck(source, folder, out), args)
        found = results.load(out)
    pages = {}
    for name in (result_pages.REPORT, result_pages.DECKLIST, result_pages.SIMS):
        with open(os.path.join(out, name), encoding="utf-8") as page:
            pages[name] = page.read()
    with open(
        os.path.join(out, result_pages.TEXT_FILE), encoding="utf-8"
    ) as text:
        printed = text.read()
    again = {
        result_pages.REPORT: html_report.build(found),
        result_pages.DECKLIST: result_pages.decklist_page(found),
        result_pages.SIMS: result_pages.sims_page(found),
    }
    leaders = {name: cards[name] for name in found.commander}
    return Checked(found, pages, printed, again, leaders)


def broken_pages(deck: Checked) -> list[str]:
    """Finds tags left open, links to nothing and numbers that aren't."""
    found = []
    for name, source in deck.pages.items():
        page = report.Page(source)
        ids = {values.get("id") for _, values in page.tags}
        found += [f"{name}: {problem}" for problem in page.problems]
        found += [
            f"{name}: a link to {values['href']}, which isn't there"
            for _, values in page.tags
            if values.get("href", "").startswith("#")
            and values["href"][1:] not in ids
        ]
        found += [
            f"{name}: says {word!r}"
            for word in re.findall(r"\b(?:nan|inf)\b|: None\b", page.text)
        ]
        if source != deck.again[name]:
            found.append(f"{name}: drawn again from data/, it's different")
    return found


def sims_that_failed(deck: Checked) -> list[str]:
    """Finds sims that stopped with an error."""
    return [
        f"{row['folder']}: {row['answer']}"
        for row in deck.found.rows or []
        if row.get("error")
    ]


# A vital sign's color when it isn't held against the deck: it's healthy, or
# off on purpose.
FINE = ("good", "try")
# The top box, and each vital sign's: its color, and its words or its name.
ANSWER = re.compile(r'<div class="answer (\w+)"><strong>([^<]*)</strong>')
SIGN = re.compile(
    r'<div class="finding sign (\w+)"><span class="badge">[^<]*</span>'
    r'<span class="title">([^<]*)'
)


def answer_and_signs(deck: Checked) -> list[str]:
    """Checks the box at the top agrees with the vital signs under it."""
    signs = [(css, name.lower()) for css, name in SIGN.findall(deck.report)]
    answer = ANSWER.search(deck.report)
    if not answer or len(signs) != len(health.SIGNS):
        return [f"no answer box, or {len(signs)} vital signs"]
    color, title = answer.groups()
    fine = sum(css in FINE for css, _ in signs)
    good = sum(css == "good" for css, _ in signs)
    red = [name for css, name in signs if css == "work"]
    found = []
    fix_colors = colors.to_fix(deck.found.by_folder)
    if (fine == len(signs) and not fix_colors) != (color == "good"):
        found.append(
            f"a {color} box over {fine} fine signs; colors: {fix_colors!r}"
        )
    if color == "work" and good > len(red):
        found.append(f"a red box over {good} healthy signs, {len(red)} red")
    if deck.report.count("Next step: ") != 1:
        found.append("not one next step")
    for css, name in signs:
        [sign] = [each for each in health.SIGNS if each.name.lower() == name]
        if (css not in FINE) != (sign.bad in title):
            found.append(f"{title!r}, but {name} is {css}")
    return found


# A topic's verdict that can't be good news while this sign isn't healthy.
TOPIC_SIGN: dict[str, health.SignKey] = {
    "land-sweep": "stuck_t4",
    "card-draw": "empty_t8",
    "bonus-01": "cmdr_turn",
}


def verdicts_and_signs(deck: Checked) -> list[str]:
    """Finds a topic that's called good while its vital sign is off."""
    rows = deck.found.by_folder
    signs = your_deck.vital_signs(rows)
    found = []
    for folder, key in TOPIC_SIGN.items():
        verdict = questions.QUESTIONS[folder].verdict_in(rows)
        if verdict and verdict["status"] == advice.GOOD and signs[key].off:
            found.append(
                f"{verdict['title']!r}, but {signs[key].sign.name} is "
                f"{signs[key].yours.label.color}"
            )
    return found


def tables(source: str) -> list[list[list[str]]]:
    """Reads a page's tables: each one's lines, the head first."""
    return [
        [
            [re.sub(r"<[^>]*>", "", cell) for cell in cells]
            for cells in (
                re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", line, re.S)
                for line in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)
            )
        ]
        for table in re.findall(r"<table[^>]*>(.*?)</table>", source, re.S)
    ]


# Tables whose columns may well match, by a column of theirs: with no ramp, your
# mana is your land drops, turn by turn; and lands can cost you no colors.
SAME_IS_NEWS = {"Every land drop so far", "If every land made every color"}
# A column of fewer numbers than this can match another by chance.
FEWEST = 4


def same_columns(deck: Checked) -> list[str]:
    """Finds tables that set a deck beside itself."""
    found = []
    for name, source in deck.pages.items():
        for head, *lines in tables(source):
            if SAME_IS_NEWS.intersection(head):
                continue
            columns = list(zip(*lines, strict=True))[1:]
            if len(lines) >= FEWEST and len(set(columns)) == 1 < len(columns):
                found.append(f"{name}: the same numbers under {head[1:]}")
    return found


def one_number(deck: Checked) -> list[str]:
    """Finds a vital sign of your deck that's written two ways."""
    said = collections.defaultdict(set)
    for source in deck.pages.values():
        for head, *lines in tables(source):
            for column, title in enumerate(head):
                if title in ("Your deck now", "Benchmark deck"):
                    for line in lines:
                        number = re.sub(r"[^\d.%]", "", line[column])
                        said[title, line[0]].add(number)
    return [
        f"{label} of {title!r} is {sorted(numbers)}"
        for (title, label), numbers in said.items()
        # The same number with another decimal is still the same.
        if ":" in label and len({_rounded(number) for number in numbers}) > 1
    ]


def _rounded(number: str) -> float:
    """Reads a number from a table, to the fewest decimals it's shown with."""
    return round(float(number.rstrip("%") or 0))


def the_plan(deck: Checked) -> list[str]:
    """Finds a plan that can't be made, or that makes a sign worse."""
    rows = deck.found.by_folder
    best = plan.recommended(rows)
    details = plan.QUESTION.details_in(rows)
    if not best or not details:
        return []
    order = curve_shape.STATUSES
    signs = health.compare(
        [details["yours"], best["result"]], details["standard"]
    )
    worse = [
        seen.sign.name
        for seen in signs
        if order.index(seen.readings[1].status)
        > order.index(seen.readings[0].status) + 1
    ]
    return [f"the plan turns {name} from green to red" for name in worse]


def land_advice(deck: Checked) -> list[str]:
    """Finds land advice that goes against the plan or a sign, unsaid."""
    rows = deck.found.by_folder
    best = plan.recommended(rows)
    sweep = questions.QUESTIONS["land-sweep"].verdict_in(rows)
    tried = sweep and re.match(
        r"Try (\d+) lands instead of (\d+)", sweep["title"]
    )
    if not best or not sweep:
        return []
    change = plan.planned(rows)["lands"]
    if not tried:
        against = change < 0 or "room to swap" in sweep["text"]
        if change and against and "The plan" not in sweep["text"]:
            return [f"{sweep['title']!r}, but the plan's lands: {change:+}"]
        return []
    clash = change * (int(tried[1]) - int(tried[2])) < 0
    if clash and "The plan" not in sweep["text"]:
        return [f"{tried[0]!r}, but the plan changes lands by {change:+}"]
    details = land_sweep.QUESTION.details_in(rows)
    planned = plan.QUESTION.details_in(rows)
    if not details or not planned:
        return []
    listed = any(
        card_changes.moves(other["steps"])["lands"]
        * (int(tried[1]) - int(tried[2]))
        < 0
        for other in plan.as_good(planned, best)
    )
    if listed and "the plan" not in sweep["text"].lower():
        return [f"{tried[0]!r}, but another plan listed does the opposite"]
    signs = health.compare(
        [planned["yours"], details["by_lands"][details["best"]]],
        planned["standard"],
    )
    return [
        f"{tried[0]!r}, but not that it turns {seen.sign.name} red"
        for seen in signs
        if seen.readings[1].status == health.WORK
        and seen.readings[0].status != health.WORK
        # A number can change color without getting worse, when luck can move
        # it less.
        and seen.readings[1].value > seen.readings[0].value
        and seen.sign.worse not in sweep["text"]
    ]


def cheap_lands(deck: Checked) -> list[str]:
    """Finds more lands said to cost little that make a sign worse."""
    rows = deck.found.by_folder
    sweep = questions.QUESTIONS["land-sweep"].verdict_in(rows)
    details = land_sweep.QUESTION.details_in(rows)
    planned = plan.QUESTION.details_in(rows)
    if not sweep or not details or not planned:
        return []
    tried = re.search(r"more lands? \((\d+)\)", sweep["text"])
    if not tried or "More lands cost you little" not in sweep["text"]:
        return []
    worse = trade_offs.trade_words(
        planned["yours"],
        details["by_lands"][int(tried[1])],
        planned["standard"],
    )[1]
    return [f"{tried[1]} lands cost little, but: {each}" for each in worse]


# What one part of the health section can ask for, and its opposite.
OPPOSITES = (
    ("land or two more", "fewer lands,"),
    ("fewer lands,", "cheap ramp"),
    ("cheap ramp", "less ramp"),
    ("cheap spells", "bigger spells"),
)


def health_advice(deck: Checked) -> list[str]:
    """Finds two vital signs that ask for opposite things."""
    signs = your_deck.vital_signs(deck.found.by_folder).values()
    fixes = [f"{seen.fix}," for seen in signs if seen.off]
    return [
        f"{one!r} and {other!r}"
        for one in fixes
        for other in fixes
        for asks, opposite in OPPOSITES
        if asks in one and opposite in other
    ]


# What a piece of advice can have you play more or less of, and the words that
# ask for it. Every sentence of advice in the report is read with these, so a
# new one is compared with all the rest from the day it's written.
MORE, LESS = 1, -1
ASKS: list[tuple[str, int, str]] = [
    ("lands", MORE, r"\ba land or two more\b|\bcut [^.:]* for a land\b"),
    (
        "lands",
        LESS,
        r"\bcut a land\b|\bfewer lands(?! that)\b|\broom to swap a land\b"
        r"|\ba land or two fewer\b",
    ),
    (
        "ramp",
        MORE,
        r"\b(?:more )?cheap ramp\b|\bcut [^.:]* for a \d-mana "
        r"(?:rock|mana creature)\b|\byou have no ramp\b|\bmore ramp(?! than)\b",
    ),
    (
        "ramp",
        LESS,
        r"\bless ramp\b|\blook at your ramp first\b"
        r"|\bmore ramp than your deck can use\b",
    ),
    (
        "card draw",
        MORE,
        r"\bmore card draw\b|\bcut [^.:]* for a draw[ -]",
    ),
    ("card draw", LESS, r"\bless card draw\b|\bcut a draw\b"),
    (
        "big spells",
        MORE,
        r"\bbigger spells\b|\bmore (?:[5-7]-mana spells|spells that cost 8)\b",
    ),
    ("big spells", LESS, r"\bcut your priciest\b"),
    ("cheap spells", MORE, r"\bmore cheap spells\b|\bmore [12]-mana spells?\b"),
    (
        "cheap spells",
        LESS,
        r"\bcut (?:a|\d+ of your) [12]-(?:mana|drop)",
    ),
    ("tapped lands", LESS, r"\bfewer lands that enter tapped\b"),
]
TRY_LANDS = re.compile(r"\bTry (\d+) lands? instead of (\d+)")
# What the plan's parts of the deck are called there, and which costs a spell
# in "more cheap spells (1-2 mana)" has.
PARTS: dict[health.Part, str] = {
    "lands": "lands",
    "ramp": "ramp",
    "draw": "card draw",
    "big": "big spells",
}
CHEAP = (1, 2)
# Words that own up to going against the plan or a vital sign.
SAYS_SO = re.compile(
    r"\b(?:The plan (?:still |adds |cuts |swaps |makes other changes)"
    r"|under the plan"
    r"|one of your vital signs|your land count|the best single swap"
    r"|if the plan finds one)",
    re.I,
)


def asks_for(words: str) -> set[tuple[str, int]]:
    """Reads what some advice asks for: {("lands", MORE)}, or nothing."""
    asked = {
        (what, change)
        for what, change, pattern in ASKS
        if re.search(pattern, words, re.I)
    }
    if tried := TRY_LANDS.search(words):
        asked.add(("lands", MORE if int(tried[1]) > int(tried[2]) else LESS))
    return asked


def _plan_asks(deck: Checked) -> set[tuple[str, int]]:
    """Reads what the plan asks for, both what it adds and what it cuts."""
    moved = plan.planned(deck.found.by_folder)
    asked = {
        (PARTS[part], MORE if moved[part] > 0 else LESS)
        for part in PARTS
        if moved[part]
    }
    cheap = sum(moved[cost] for cost in CHEAP)
    if cheap:
        asked.add(("cheap spells", MORE if cheap > 0 else LESS))
    return asked


def all_advice(deck: Checked) -> dict[str, tuple[str, set[tuple[str, int]]]]:
    """Reads all a report's advice: each piece's words and what it asks for."""
    rows = deck.found.by_folder
    pieces = {}
    for folder, each in questions.QUESTIONS.items():
        verdict = each.verdict_in(rows)
        if verdict:
            words = f"{verdict['title']}. {verdict['text']}"
            # What your deck is like isn't what it should be.
            words = re.sub(r"\bIt has .*? to spend your mana on\.", "", words)
            pieces[folder] = (words, asks_for(words))
    for seen in your_deck.vital_signs(rows).values():
        if seen.off:
            pieces[seen.sign.name] = (seen.fix, asks_for(seen.fix))
    pieces["the plan"] = ("", _plan_asks(deck))
    return pieces


def conflicting_advice(deck: Checked) -> list[str]:
    """Finds two pieces of advice that ask for opposite things, unsaid."""
    return [
        f"{one!r} asks for {'more' if change == MORE else 'fewer or less'} "
        f"{what}, and {other!r} the opposite"
        for (one, (words, asked)), (other, (others, against)) in (
            itertools.combinations(all_advice(deck).items(), 2)
        )
        for what, change in sorted(asked)
        if (what, -change) in against
        and not SAYS_SO.search(words)
        and not SAYS_SO.search(others)
    ]


def ramp_advice(deck: Checked) -> list[str]:
    """Finds ramp advice that goes against the plan, or the deck's room."""
    rows = deck.found.by_folder
    ramp = questions.QUESTIONS["ramp"].verdict_in(rows)
    details = trade_offs.QUESTION.details_in(rows)
    if not ramp or not details:
        return []
    # On balance: a plan can swap some ramp for cheaper ramp.
    if (
        plan.planned(rows)["ramp"] < 0
        and ramp["status"] == advice.GOOD
        and "The plan" not in ramp["text"]
    ):
        return [f"{ramp['title']!r}, but the plan cuts some"]
    room = trade_offs.roomiest(details["yours"], details["standard"])
    if not room or "ramp" not in room.sign.afford:
        return []
    too_much = "more ramp than your deck can use" in ramp["title"]
    return [f"can afford more ramp, but {ramp['title']!r}"] * too_much


def tapped_advice(deck: Checked) -> list[str]:
    """Finds tapped lands that barely matter in a plan that swaps some."""
    rows = deck.found.by_folder
    best = plan.recommended(rows)
    tapped = questions.QUESTIONS["tapped"].verdict_in(rows)
    if not best or not tapped or tapped["status"] != advice.GOOD:
        return []
    swaps = any(step["cut"]["what"] == "tapped" for step in best["steps"])
    if swaps and "The plan" not in tapped["text"]:
        return [f"{tapped['title']!r}, but the plan swaps some"]
    return []


def the_counts(deck: Checked) -> list[str]:
    """Checks the kinds of card add up to the deck."""
    counted = re.search(
        r"(\d+) (?:cards: your (?:2 )?(commanders?), |in the same mix: )"
        r"(.*?)\.",
        report.Page(deck.report).text,
    )
    if not counted:
        return ["no line counting the cards"]
    cards, leaders, kinds = counted.groups()
    total = sum(map(int, re.findall(r"\d+", kinds)))
    total += len(deck.found.commander) if leaders else 0
    if total != int(cards):
        return [f"{counted[0]!r} adds up to {total}"]
    return []


# A cut of the plan's, up to what replaces it.
CUT = re.compile(r"\bCut (.*?)\. In (?:its|their) place, add\b")
WORTH_MORE = "worth more here than the sims count"
WANTED = re.compile(
    r"\bfor ([^;]*?), whose text names \u201c([^\u201d]*)\u201d"
)


def _names_card(text: str, entry: cardtext.Entry) -> bool:
    """Says whether some words name a card."""
    name = re.escape(cardtext.called(entry))
    return bool(re.search(rf"(?<!\w){name}(?!\w)", text))


def cards_to_cut(deck: Checked) -> list[str]:
    """Finds a plan that spares a banned card, or cuts a good one unsaid."""
    found = []
    banned = deck.found.legal["banned"] if deck.found.legal else []
    for cut in CUT.findall(report.Page(deck.report).text):
        gone, _, kept = cut.partition("; keep ")
        found += [
            f"says to keep {name}, which is banned"
            for name in banned
            if name in kept
        ]
        if WORTH_MORE not in cut:
            found += [
                f"cuts {entry['name']}, and not that it's worth more"
                for entry in deck.found.entries
                if entry["kind"] != "land"
                and card_changes.worth_sparing(entry)
                and cardtext.called(entry) not in deck.found.checked.must_go
                and _names_card(gone, entry)
            ]
        reasons = {
            (name, words.lower().rstrip("s"))
            for name, words in WANTED.findall(kept)
        }
        if len(reasons) < len(WANTED.findall(kept)):
            found.append(f"gives one reason to keep cards twice: {kept!r}")
    return found


# What some advice says a change is worth, the line of its table that shows
# it, and how far off a number there can be from its decimals alone.
WORTH = (
    (
        r"\bspends? (\d+\.\d) (?:more|less) mana on spells by turn 8\b",
        "Mana spent, turns 1-8",
        0.01,
    ),
    (
        r"\b(?:comes (?:out|down)|are out) (\d+\.\d) turns (?:sooner|later)\b",
        "Commander cast on turn (average)",
        0.06,
    ),
)


# The best swap's gains, whose table has them as "+0.56".
BEST_SWAP = re.compile(
    r"Best single swap: (.*?)\. It spends (\d+\.\d) more mana on spells by "
    r"turn 8 and (\d+\.\d) (?:more|less) by turn 12\."
)
ROUNDED = 0.051
# A land count's gain, with the two numbers it's from.
MORE_MANA = re.compile(
    r"spend (\d+\.\d) more mana on spells by turn 8 "
    r"\((\d+\.\d) instead of (\d+\.\d)\)"
)


def differences(deck: Checked) -> list[str]:
    """Finds "0.1 less mana" above a table that doesn't show that."""
    found = []
    # Each sim's part of report.txt: its heading ends in "[land-sweep]".
    parts = re.split(r"^.*\[([\w-]+)\]$", deck.text, flags=re.M)
    for folder, part in zip(parts[1::2], parts[2::2], strict=True):
        words = " ".join(part.split())
        for pattern, label, loose in WORTH:
            line = re.search(rf"^ *{re.escape(label)}(.*)$", part, re.M)
            if not line:
                continue
            shown = [float(n) for n in re.findall(r"\d+\.\d+", line[1])]
            found += [
                f"{folder} says {said}, over a table of {shown}"
                for said in re.findall(pattern, words)
                if not any(
                    abs(abs(one - other) - float(said)) <= loose
                    for one, other in itertools.combinations(shown, 2)
                )
            ]
    text = " ".join(deck.text.split())
    found += [
        f"says {said} more mana, from {less} to {more}"
        for said, more, less in MORE_MANA.findall(text)
        if f"{float(more) - float(less):.1f}" != said
    ]
    if best := BEST_SWAP.search(text):
        swap, *gains = best.groups()
        # Text wraps a long row; the page doesn't.
        rows = [row for table in tables(deck.report) for row in table]
        [shown_as] = {
            tuple(row[1:3])
            for row in rows
            if row and row[0].lower() == swap.lower()
        }
        found += [
            f"{swap} says {said}, over {number}"
            for said, number in zip(gains, shown_as, strict=True)
            if abs(abs(float(number)) - float(said)) > ROUNDED
        ]
    return found


THATS_WHY = re.compile(r"That's why your hand runs out (more|less) often")
# The two ways to say how much of its cards a deck's mana pays for.
PAYS_FOR = re.compile(
    r"covers (\d+)% of it\. The benchmark deck's mana covers (\d+)%\. $"
    r"|pay for (\d+)% of what [^(]* cost \(the benchmark deck: (\d+)%\)[^.]*"
    r"\. $"
)


def reasons_why(deck: Checked) -> list[str]:
    """Finds a "that's why" after nothing that explains it."""
    found = []
    for source in deck.pages.values():
        text = " ".join(report.Page(source).text.split())
        for why in THATS_WHY.finditer(text):
            before = text[: why.start()]
            # Mana that pays for more of your cards empties your hand.
            leaves = "less" if why[1] == "more" else "more"
            paid = PAYS_FOR.search(before)
            if paid:
                yours, benchmark = (int(part) for part in paid.groups() if part)
                right = (yours > benchmark) == (why[1] == "more")
            else:
                right = before.endswith(
                    f"which leaves you {leaves} to spend your mana on. "
                )
            if not right:
                found.append(f"{before[-120:]!r}, then {why[0]!r}")
    return found


def _listed(names: str, count: int) -> list[str]:
    """Splits a list of cards: "Opt, Ponder" or "Opt; Tergrid, God ..."."""
    if count == 1:
        return [names]
    return names.split("; " if "; " in names else ", ")


def named_cards(deck: Checked) -> list[str]:
    """Finds a count beside another number of names, or a card in two lists."""
    found = []
    copies: collections.Counter[str] = collections.Counter()
    for entry in deck.found.entries:
        copies[cardtext.called(entry)] += entry["qty"]
    for count, names in re.findall(
        r"\b(\d+) makes? none of them \((.*?)\)\. ",
        report.Page(deck.report).text,
    ):
        # A name with a comma of its own can't be told from two.
        lands = [name for name in copies if name in names]
        if sum(copies[name] for name in lands) < int(count):
            found.append(f"{count} lands, and names {names!r}")
    seen: dict[str, str] = {}
    for title, count, lines in re.findall(
        r"^  ([A-Z][\w ]+) \((\d+)\): (.*(?:\n    .*)*)", deck.text, re.M
    ):
        names = [
            re.sub(r" \((?:tapped|fetch|tapped, fetch)\)$|^\d+x? ", "", name)
            for name in _listed(" ".join(lines.split()), int(count))
        ]
        if len(names) > int(count):
            found.append(f"{title} ({count}) names {len(names)}")
        for name in names:
            # Twice in one list is a deck with two of a card.
            if seen.get(name, title) != title:
                found.append(f"{name} is in {seen[name]} and {title}")
            seen[name] = title
    return found


def commander_costs(deck: Checked) -> list[str]:
    """Finds two commanders' costs in another order than their names."""
    costs = re.search(r"\(cost (\d+) and (\d+),", " ".join(deck.text.split()))
    names = deck.found.profile.get("commander_names", [])
    if not costs or len(names) != len(costs.groups()):
        return []
    real = {
        str(card["name"]): int(card["cmc"]) for card in deck.leaders.values()
    }
    in_order = [real.get(name) for name in names]
    said = [int(cost) for cost in costs.groups()]
    if said != in_order and said == in_order[::-1]:
        return [f"{' and '.join(names)} cost {in_order}, and it says {said}"]
    return []


def commander_names(deck: Checked) -> list[str]:
    """Finds a commander the page's title doesn't call what the list does."""
    title = "".join(re.findall(r"<h1[^>]*>(.*?)</h1>", deck.report, re.S))
    title = html.unescape(title)
    return [
        f"{name} isn't in the title, {title!r}"
        for name in deck.found.commander
        # A list can have one slash where Scryfall has two.
        if re.split(r" //? ", name)[0] not in title
    ]


def notes(deck: Checked) -> list[str]:
    """Finds a card's note that says twice what the sims don't do."""
    return [
        f"{entry['name']}: {entry['not_modeled']!r}"
        for entry in deck.found.entries
        if str(entry.get("not_modeled")).count("the sims don't") > 1
    ]


METER = re.compile(
    r'<line class="axis" x1="([\d.]+)"[^>]*><title>Benchmark deck: ([^<]*)'
    r'</title>.*?<circle [^>]*cx="([\d.]+)"[^>]*><title>Your deck: ([^<]*)<',
    re.S,
)


def meters(deck: Checked) -> list[str]:
    """Finds a dot beside the benchmark's line though both read the same."""
    return [
        f"both read {yours}, but they're at {line} and {dot}"
        for source in deck.pages.values()
        for line, benchmark, dot, yours in METER.findall(source)
        if yours == benchmark and line != dot
    ]


# Slips in the wording that any deck's numbers can bring out.
SLIPS = {
    "one of many": r"\b(?<![\d.,-])1 "
    r"(?:cards|lands|games|turns|spells|mulligans)\b",
    "a word twice": r"\b(but only|which|and|the|of|to|is) \1\b",
    # Not the dots of a card's own name: Welcome to . . . // Jurassic Park.
    "stray punctuation": r"(?<!\.) [,;.](?!\s\.)(?:\s|$)"
    r"|,,|(?<!\.)\.\.(?!\.)|;\.|,\.",
    "less than nothing more": r"-\d+(?:\.\d+)? (?:more|less|fewer)\b",
    "a gap left open": r"\{\}|\(\)",
    "a change that isn't one": r"\((?:turn )?(\d[\d.]*%?) to \1[,)]",
}


def slips(deck: Checked) -> list[str]:
    """Finds slips in the wording: "1 cards", "the the", ", ."."""
    texts = {
        name: report.Page(source).text for name, source in deck.pages.items()
    }
    texts[result_pages.TEXT_FILE] = deck.text
    return [
        f"{name}: {label}: ...{text[max(0, at.start() - 40) : at.end() + 20]!r}"
        for name, text in texts.items()
        for label, pattern in SLIPS.items()
        for at in re.finditer(pattern, text)
    ]


def text_and_page(deck: Checked) -> list[str]:
    """Finds advice that report.txt words differently from the pages."""
    text = " ".join(deck.text.split())
    rows = deck.found.by_folder
    return [
        f"report.txt doesn't say {verdict['text'][-80:]!r}"
        for each in questions.QUESTIONS.values()
        if (verdict := each.verdict_in(rows))
        and " ".join(f"{verdict['title']}. {verdict['text']}".split())
        not in text
    ]


PROBLEMS: list[Callable[[Checked], list[str]]] = [
    broken_pages,
    sims_that_failed,
    answer_and_signs,
    verdicts_and_signs,
    same_columns,
    one_number,
    the_plan,
    land_advice,
    cheap_lands,
    health_advice,
    conflicting_advice,
    ramp_advice,
    tapped_advice,
    the_counts,
    cards_to_cut,
    differences,
    reasons_why,
    named_cards,
    commander_costs,
    commander_names,
    notes,
    meters,
    text_and_page,
    slips,
]


@functools.cache
def _cards(every: bool) -> Cards:
    """Reads the cards to draw from, once for each process."""
    if every:
        with contextlib.redirect_stdout(io.StringIO()):
            return every_card.load_cards()
    cards: Cards = support.read_json(support.CARDS)
    return cards


def read_deck(number: int, keep: str = "", every: bool = False) -> list[str]:
    """Checks one made-up deck and returns what's wrong with its report.

    Args:
        number: Which deck.
        keep: The folder to leave its report in, or "" to delete it.
        every: Whether it draws from every card in the game.
    """
    try:
        with tempfile.TemporaryDirectory() as folder:
            deck = check_deck(_cards(every), number, keep or folder)
        return [
            f"{find.__name__}: {problem}"
            for find in PROBLEMS
            for problem in find(deck)
        ]
    # A check that stops counts against its deck: the others still run.
    except (Exception, SystemExit):
        return [f"stopped: {traceback.format_exc(limit=-3)}"]


def main() -> None:
    """Checks the decks; exits with 1 if a report is wrong."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--decks", type=int, default=60)
    parser.add_argument(
        "--from",
        dest="first",
        type=int,
        default=1,
        help="the first deck's number",
    )
    parser.add_argument("--only", type=int, help="check just this deck")
    parser.add_argument(
        "--every-card",
        action="store_true",
        help="draw from every card in the game (downloaded once)",
    )
    parser.add_argument(
        "--keep", default="", help="with --only: the folder to leave it in"
    )
    parser.add_argument("--workers", type=int)
    args = parser.parse_args()
    if args.every_card:
        # Downloaded here, not by every process at once.
        every_card.load_cards()
    if args.only is not None:
        if args.keep:
            os.makedirs(args.keep, exist_ok=True)
        wrong = {args.only: read_deck(args.only, args.keep, args.every_card)}
    else:
        numbers = range(args.first, args.first + args.decks)
        check = functools.partial(read_deck, every=args.every_card)
        with concurrent.futures.ProcessPoolExecutor(args.workers) as pool:
            wrong = dict(zip(numbers, pool.map(check, numbers), strict=True))
    for number, problems in wrong.items():
        for problem in problems:
            theme = THEMES[number % len(THEMES)].name
            print(f"FAIL deck {number} ({theme}): {problem}")
    right = sum(not problems for problems in wrong.values())
    print(f"made-up decks: {right} of {len(wrong)} reports hold together")
    if right < len(wrong):
        sys.exit(1)


if __name__ == "__main__":
    main()
