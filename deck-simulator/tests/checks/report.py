"""Checks report.html and its charts, from made-up rows and played ones."""

import contextlib
import dataclasses
import datetime
import html.parser
import io
import re
from collections.abc import Callable
from typing import Any
from unittest import mock

from modules import (
    advice,
    card_changes,
    cardsort,
    charts,
    classify,
    deck_results,
    decklist,
    draw_needs,
    hands,
    health,
    html_report,
    legality,
    question,
    questions,
    result_pages,
    rule_check,
    run_sims,
    sim_rows,
    sim_run,
    sim_tables,
    text_report,
    wording,
)
from modules.questions import (
    best_change,
    bonus_01,
    colors,
    curve_shape,
    land_sweep,
    plan,
    ramp,
    trade_offs,
    your_deck,
)
from tests.checks import sims, support

# When the made-up decks were checked, and the banned list's date.
CHECKED = (
    datetime.datetime(2026, 12, 22, 10, 50),
    datetime.date(2026, 12, 21),
)
# What a made-up deck of 34 lands spends by turn 8, with that many or more.
LANDS_SPEND = {34: 23.0, 35: 23.4, 36: 23.8, 37: 24.2}
# HTML tags with no closing tag.
VOID = {"br", "hr", "img", "input", "link", "meta"}
# Text that breaks a page if it isn't escaped.
ODD = "<b>&\"'"
# The numbers in an SVG that place a mark, across and down.
ACROSS = {"x", "x1", "x2", "cx"}
DOWN = {"y", "y1", "y2", "cy"}
# How much of a chart's text is left of its place, by its text-anchor.
ANCHORS = {"start": 0.0, "middle": 0.5, "end": 1.0}
# The average width of a letter in the charts' 12-pixel text (Segoe UI's).
LETTER = 5.4


class Page(html.parser.HTMLParser):
    """Reads a page or an SVG, noting what's wrong with it.

    Attributes:
        problems: Tags left open or closed out of order, and marks or words
            that don't fit in their chart.
        tags: Every tag, with its attributes.
        text: The words on it, tooltips included.
    """

    def __init__(self, source: str) -> None:
        """Reads it all.

        Args:
            source: The HTML or SVG.
        """
        super().__init__()
        self.problems: list[str] = []
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.text = ""
        self._open: list[str] = []
        self._size = (0.0, 0.0)
        self.feed(source)
        self.close()
        if self._open:
            self.problems.append(f"never closed: {self._open}")

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Notes a tag, and where it puts a mark."""
        values = {name: value or "" for name, value in attrs}
        self.tags.append((tag, values))
        if tag not in VOID:
            self._open.append(tag)
        if tag == "svg":
            width, height = values["viewbox"].split()[2:]
            self._size = float(width), float(height)
        if "svg" in self._open:
            self._check_place(tag, values)

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Notes a tag that closes itself, as an SVG's marks do."""
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self._open.pop()

    def handle_endtag(self, tag: str) -> None:
        """Checks that the tag closed is the last one opened."""
        if not self._open or self._open[-1] != tag:
            self.problems.append(f"</{tag}> inside {self._open[-3:]}")
        else:
            self._open.pop()

    def handle_data(self, data: str) -> None:
        """Collects the words, and checks a chart's fit inside it."""
        self.text += data
        if self._open[-1:] == ["text"]:
            self._check_words(data, self.tags[-1][1])

    def _check_place(self, tag: str, values: dict[str, str]) -> None:
        """Checks that a mark is inside its chart."""
        width, height = self._size
        points = [(float(values[n]), width) for n in ACROSS & values.keys()]
        points += [(float(values[n]), height) for n in DOWN & values.keys()]
        for x, y in re.findall(r"(-?[\d.]+),(-?[\d.]+)", values.get("d", "")):
            points += [(float(x), width), (float(y), height)]
        if any(not 0 <= place <= most for place, most in points):
            self.problems.append(f"<{tag}> outside its chart: {values}")

    def _check_words(self, words: str, values: dict[str, str]) -> None:
        """Checks that a chart's words aren't cut off at its sides."""
        # Words up the side (the axis's label) are turned; their place isn't
        # their left edge.
        if "transform" in values:
            return
        width = LETTER * len(words)
        left = float(values["x"]) - width * ANCHORS.get(
            values.get("text-anchor", "start"), 0
        )
        if left < 0 or left + width > self._size[0]:
            self.problems.append(f"cut off at the side: {words!r}")

    def count(self, tag: str, css: str = "") -> int:
        """Counts a tag, or only those with this class."""
        return sum(
            1
            for name, values in self.tags
            if name == tag
            and (not css or css in values.get("class", "").split())
        )


def one_place(value: float) -> str:
    """Formats a chart's number as the report does."""
    return f"{value:.1f}"


def check_charts() -> int:
    """Checks the report's charts: every mark there, in place and named.

    Each chart is drawn from plain numbers and from awkward ones (none, all
    zero, a loss, tiny, huge), and must be well-formed, keep every mark
    inside its frame, show each number and escape its labels.
    """
    checks: list[tuple[str, bool]] = []
    # What each chart draws for a list of numbers.
    draw: dict[str, Callable[[list[float]], str]] = {
        "bars": lambda values: charts.bars(
            ODD, [ODD] * len(values), values, one_place,
            caption=ODD, y_label=ODD,
        ),
        "grouped bars": lambda values: charts.grouped_bars(
            ODD, [ODD] * len(values), [(ODD, values), ("Other", values)],
            one_place, caption=ODD, y_label=ODD,
        ),
        "swaps": lambda values: charts.swaps(
            ODD, [ODD] * len(values), values, one_place
        ),
        "lines": lambda values: charts.lines(
            ODD, [ODD] * len(values), [(ODD, values), ("Other", values)],
            one_place, caption=ODD, y_label=ODD,
        ),
    }  # fmt: skip
    samples: dict[str, list[float]] = {
        "plain numbers": [3.0, 1.5, 2.0],
        "one number": [2.0],
        "all zero": [0.0, 0.0],
        "tiny": [0.004, 0.001],
        "huge": [12345.6, 99999.9],
        "no numbers": [],
        "a loss": [2.0, -1.0],
    }
    for chart, function in draw.items():
        for label, values in samples.items():
            # A line's numbers only go up from zero, and there's always one.
            if chart == "lines" and label in ("no numbers", "a loss"):
                continue
            page = Page(function(values))
            checks.append(
                (
                    f"{chart}, {label}: {page.problems[:1]}",
                    not page.problems
                    and page.count("b") == 0
                    and all(one_place(value) in page.text for value in values),
                )
            )
    checks += _chart_marks()
    for low, high, axis in (
        (0.0, 26.3, (0.0, 30.0, 10.0)),
        (0.0, 1.0, (0.0, 1.0, 0.25)),
        (-1.0, 2.0, (-1.0, 2.0, 1.0)),
        (20.0, 40.0, (0.0, 40.0, 10.0)),
        (0.0, 0.0, (0.0, 0.25, 0.25)),
    ):
        got = charts._scale(low, high)
        checks.append((f"axis for {low} to {high}: {got}", got == axis))
    return support.tally("charts", checks)


def _chart_marks() -> list[tuple[str, bool]]:
    """Checks which marks each chart draws, and where."""
    bars = Page(
        charts.bars("Lands", ["35", "36", "37"], [1, 3, 2], str, highlight=1)
    )
    heights = [
        re.findall(r"[\d.]+", values["d"])
        for tag, values in bars.tags
        if tag == "path"
    ]
    # A bar's path starts at its foot; the first number after V is its top.
    tall = [float(numbers[1]) - float(numbers[2]) for numbers in heights]
    lines = Page(
        charts.lines(
            "Mana",
            ["1", "2", "3"],
            [("You", [1.0, 2.0, 3.0]), ("Them", [1.0, 2.0, 3.0])],
            one_place,
        )
    )
    # The two lines end on the same number: their labels mustn't overlap.
    ends = [
        float(values["y"])
        for tag, values in lines.tags
        if tag == "text" and values["class"] == "value"
    ]
    swaps = Page(charts.swaps("Swaps", ["up", "down"], [2.0, -1.0], one_place))
    sides = [
        (float(values["x"]), float(values["width"]))
        for tag, values in swaps.tags
        if tag == "rect"
    ]
    # Every swap best-change can name, in a deck with an 8-mana spell.
    pricey = support.deck_profile(curve={3: 20, 8: 1})
    wordy = [
        f"cut {gone} for {label}"
        for gone, _ in best_change.cuts(sim_run.new_run(pricey, 100))
        for label, _ in best_change.ADDS
    ]
    long_swaps = Page(
        charts.swaps("Swaps", wordy, [-1.0] * len(wordy), one_place)
    )
    zones = [(0.0, 1.0, "z-good"), (1.0, 2.0, "z-look"), (2.0, 3.0, "z-work")]
    meters = [
        Page(charts.meter("Sign", zones, yours, 0.5, one_place))
        for yours in (0.5, 2.5, 99.0, -99.0)
    ]
    # Turns 1.94 and 1.92 both read 1.9 (Captain Benjamin Sisko's commander).
    level = Page(charts.meter("Sign", zones, 1.94, 1.92, one_place))
    [dot] = [v["cx"] for tag, v in level.tags if tag == "circle"]
    ticks = [v["x1"] for tag, v in level.tags if tag == "line"]
    dots = [
        float(values["cx"])
        for meter in meters
        for tag, values in meter.tags
        if tag == "circle"
    ]
    # Your deck, the benchmark, then others: one far off the scale.
    scale = Page(
        charts.dots(
            "Scale",
            [
                ("Your deck", 1.2),
                ("Benchmark deck", 1.0),
                (ODD, 2.9),
                ("Just left of it", 0.95),
            ],
            one_place,
            ("Big: runs out of mana", "Fast: runs out of cards"),
            (0.5, 1.5),
        )
    )
    places = [
        float(values["cx"]) for tag, values in scale.tags if tag == "circle"
    ]
    number_sides = [
        values["text-anchor"]
        for tag, values in scale.tags
        if tag == "text" and values["class"].startswith("value")
    ]
    table = Page(
        charts.number_table(
            sim_tables.Table(["Turn", ODD], [["1", ODD], ["2", "x"]], note=ODD)
        )
    )
    return [
        (f"numbers that read the same are level: {dot}, {ticks}", dot in ticks),
        (
            "bars: only your deck's is highlighted",
            (bars.count("path", "s1"), bars.count("path", "muted")) == (1, 2),
        ),
        ("bars: taller for more", tall[0] < tall[2] < tall[1]),
        (
            "lines: a dot for each number, and a legend",
            lines.count("circle") == 6 and lines.count("text", "legend") == 2,
        ),
        ("lines: the end labels keep apart", abs(ends[0] - ends[1]) >= 15),
        (
            "swaps: a gain goes right of a loss",
            sides[0][0] >= sides[1][0] + sides[1][1],
        ),
        (
            f"swaps: long names fit: {long_swaps.problems[:1]}",
            not long_swaps.problems,
        ),
        (
            "swaps: a gain is your deck's color",
            (swaps.count("rect", "s1"), swaps.count("rect", "muted")) == (1, 1),
        ),
        (
            "meter: says where green ends and red starts",
            all(
                "green to 1.0" in meter.text and "red past 2.0" in meter.text
                for meter in meters
            ),
        ),
        (
            "meter: worse is further right, and off the track is at its end",
            dots[3] < dots[0] < dots[1] < dots[2]
            and not any(meter.problems for meter in meters),
        ),
        (
            f"scale: more is further right, all inside: {scale.problems}",
            places[1] < places[0] < places[2] and not scale.problems,
        ),
        (
            "scale: only your deck is highlighted",
            (scale.count("circle", "s1"), scale.count("circle", "mark"))
            == (1, 3),
        ),
        (
            f"scale: the line crosses no number: {number_sides}",
            # Your deck's name, then each row's number.
            number_sides == ["end", "start", "start", "start", "end"],
        ),
        (
            "table: a cell for each number, escaped",
            table.count("td") == 4
            and table.count("b") == 0
            and not table.problems,
        ),
    ]


def sim_row(
    folder: str, details: Any, margin: float | str = ""
) -> sim_rows.Row:
    """Returns a made-up sim row, as run_sims.run_all gives it."""
    return {
        "folder": folder,
        "question": f"the {folder} question",
        "answer": f"the {folder} answer",
        "value": "",
        "value_label": "",
        "margin": margin,
        "games": "",
        "details": details,
    }


def plan_row(worth: float) -> sim_rows.Row:
    """Returns a made-up plan row: a deck that runs out of cards."""
    benchmark = support.game_stats(0.2)
    yours, after = benchmark.copy(), benchmark.copy()
    yours["empty_t8"], after["empty_t8"] = 0.7, 0.3
    steps: list[card_changes.Step] = [
        {"cut": {"what": "land"}, "add": "draw2", "count": 2},
        {"cut": {"what": "tapped"}, "add": "lands", "count": 2},
    ]
    return sim_row(
        "plan",
        plan.Details(
            standard=benchmark,
            yours=yours,
            shortfall=4.0,
            worth=worth,
            most_cards=4,
            tried=10,
            plans=[
                {"steps": steps, "cards": 4, "shortfall": 1.0, "result": after}
            ],
        ),
    )


def _one_run(sweep: sim_rows.Row) -> sim_rows.Row:
    """Returns the land counts' row without its batches.

    A made-up deck beside it has none to compare them with.
    """
    by_lands = {
        lands: stats | {"by_batch": {}}
        for lands, stats in sweep["details"]["by_lands"].items()
    }
    details = sweep["details"] | {"by_lands": by_lands}
    alone: sim_rows.Row = sweep | {"details": details}
    return alone


def plan_rows(played: list[sim_rows.Row], worth: float) -> list[sim_rows.Row]:
    """Returns the played rows with plan_row's plan, and the deck it's for."""
    planned = plan_row(worth)
    details = {row["folder"]: row["details"] for row in played}["your-deck"]
    made = planned["details"]
    single_run: sim_rows.GameStats = {"by_batch": {}}
    whole = details | {
        "yours": details["yours"] | made["yours"] | single_run,
        "typical": details["typical"] | made["standard"] | single_run,
    }
    return [
        planned
        if row["folder"] == "plan"
        else row | {"details": whole}
        if row["folder"] == "your-deck"
        else _one_run(row)
        if row["folder"] == "land-sweep"
        else row
        for row in played
    ]


def colors_details(
    cost: float = 0.0,
    colorless: int = 0,
    limited: int = 0,
    spent: float = 20.0,
) -> colors.Details:
    """Returns a deck whose lands' colors cost this much of the mana spent."""
    yours, perfect = support.game_stats(spent), support.game_stats(spent)
    perfect["spent_t1_t8"] += cost
    return colors.Details(
        colors="GU",
        lands=36,
        every=1,
        colorless=colorless,
        limited=limited,
        lands_by_color={"G": 18, "U": 19},
        cards_by_color={"G": 30, "U": 30},
        pair=False,
        yours=yours,
        perfect=perfect,
        stuck_t5=(0.2, 0.0),
        colors_by_turn=dict.fromkeys((2, 3, 4, 5, 6), 0.9),
    )


def colors_verdict(
    cost: float,
    margin: float,
    colorless: int = 0,
    limited: int = 0,
    spent: float = 20.0,
) -> str:
    """Returns the verdict on lands whose colors cost this much mana."""
    details = colors_details(cost, colorless, limited, spent)
    row = sim_row("colors", details, margin)
    finding = colors.QUESTION.verdict_in({"colors": row})
    return f"{finding['status']}: {finding['text']}" if finding else ""


def swap_words(gain: float, later: float = 0.3, *others: sim_rows.Row) -> str:
    """Returns what's said of a best single swap: a land for a rock.

    Args:
        gain: The mana it gains by turn 8.
        later: The mana it gains by turn 12.
        *others: The other sims' rows.
    """
    details = best_change.Details(
        yours=26.0,
        smallest_gain=best_change.SMALLEST_GAIN,
        swaps=[{
            "swap": "cut a Forest for a 2-mana rock",
            "step": {"cut": {"what": "land"}, "add": "rock", "count": 1},
            "t8": gain,
            "t12": later,
        }],
    )  # fmt: skip
    row = sim_row("best-change", details, 0.1)
    finding = best_change.QUESTION.verdict_in(
        {each["folder"]: each for each in (row, *others)}
    )
    return f"{finding['title']}. {finding['text']}" if finding else ""


def shape_words(
    gains: dict[int, float],
    slow: float = 0.0,
    faster: dict[int, float] | None = None,
    emptier: dict[int, float] | None = None,
    plan_steps: list[card_changes.Step] | None = None,
) -> str:
    """Returns what curve-shape says of a made-up deck.

    Args:
        gains: The mana more spells of each cost gain by turn 8.
        slow: How many more early turns with nothing cast than the benchmark
            deck your deck has.
        faster: How many of those more spells of a cost take away.
        emptier: How much more often they leave your hand empty.
        plan_steps: The plan's changes, or none for no plan.
    """
    benchmark = support.game_stats(0.2)
    yours = benchmark | {"idle_t2_t4": 0.2 + slow, "spent_t1_t8": 20.0}
    details = curve_shape.Details(
        standard=benchmark,
        yours=yours,
        more=curve_shape.MORE,
        by_cost={
            cost: yours
            | {
                "spent_t1_t8": 20.0 + gain,
                "idle_t2_t4": yours["idle_t2_t4"] - (faster or {}).get(cost, 0),
                "empty_t8": 0.2 + (emptier or {}).get(cost, 0),
            }
            for cost, gain in gains.items()
        },
    )
    rows = [sim_row("curve-shape", details, 0.1)]
    if plan_steps:
        planned = plan.Details(
            standard=benchmark,
            yours=yours,
            shortfall=2.0,
            worth=0.3,
            most_cards=4,
            tried=1,
            plans=[
                {
                    "steps": plan_steps,
                    "cards": 4,
                    "shortfall": 0.0,
                    "result": benchmark,
                }
            ],
        )
        rows.append(sim_row("plan", planned))
    said = curve_shape.QUESTION.verdict_in({row["folder"]: row for row in rows})
    return f"{said['status']}: {said['title']}. {said['text']}" if said else ""


def check_curve_shape() -> int:
    """Checks the curves curve-shape plays, and which cost it picks.

    Four spells of a cost go in and four others come out, each cost giving up
    its share. A slow deck is told what speeds it up, another what spends more
    mana, and neither if that makes a vital sign worse.
    """
    usual = {1: 7, 2: 22, 3: 11, 4: 7, 5: 2, 6: 2, 7: 1, 8: 1}
    curves = {cost: curve_shape.with_more(usual, cost) for cost in range(1, 9)}
    steps: dict[str, list[card_changes.Step]] = {
        "cuts big": [{"cut": {"what": "spell", "cost": 7}, "add": "spell",
                      "count": 4}],
        "adds big": [{"cut": {"what": "land"}, "add": "big", "count": 4}],
        "adds draw": [{"cut": {"what": "land"}, "add": "draw2", "count": 4}],
        "cuts 2s": [{"cut": {"what": "spell", "cost": 2}, "add": "lands",
                     "count": 4}],
    }  # fmt: skip
    big = {2: 0.0, 5: 0.84, 6: 0.9, 7: 0.7}
    cases = [
        ("the best cost, and one about as good", shape_words(big),
         ["look: More 6-mana spells would put more mana to use",
          "(20.0 to 20.9)", "Four more 5-mana spells would do"], ["7-mana"]),
        ("a small gain isn't one", shape_words({2: 0.0, 6: 0.4}),
         ["good: No mana cost stands out"], []),
        ("nor is a cost that empties your hand",
         shape_words({4: 0.6, 6: 0.9}, emptier={6: 0.2}),
         ["look: More 4-mana spells"], ["6-mana"]),
        ("a slow start comes first",
         shape_words(big, slow=0.04, faster={2: 0.025}),
         ["look: More 2-mana spells would speed up your start",
          "fewer early turns with nothing cast"], ["6-mana"]),
        ("a slow deck isn't slowed down more",
         shape_words({6: 0.9}, slow=0.04, faster={6: -0.015}),
         ["good: No mana cost stands out"], []),
        ("a plan the other way", shape_words(big, plan_steps=steps["cuts big"]),
         ["The plan cuts big spells instead", "by the mana you spend"], []),
        ("a plan the other way, for a faster start",
         shape_words({2: 0.0}, 0.04, {2: 0.025}, plan_steps=steps["cuts 2s"]),
         ["The plan cuts 2-mana spells instead", "by how fast you start"],
         ["the mana you spend"]),
        ("a plan that agrees", shape_words(big, plan_steps=steps["adds big"]),
         ["The plan adds big spells too."], []),
        ("a plan that does something else",
         shape_words(big, plan_steps=steps["adds draw"]),
         ["The plan makes other changes"], []),
        ("nothing stands out, but the plan adds some",
         shape_words({6: 0.1}, plan_steps=steps["adds big"]),
         ["The plan still adds big spells"], []),
    ]  # fmt: skip
    checks = [
        (
            f"{cost}: four more of it, four fewer others, none below 0",
            changed is not None
            and changed[cost] == usual[cost] + curve_shape.MORE
            and sum(changed.values()) == sum(usual.values())
            and min(changed.values()) >= 0,
        )
        for cost, changed in curves.items()
    ]
    checks += [
        (
            f"each cost gives up its share: {curves[6]}",
            curves[6] == {1: 6, 2: 20, 3: 10, 4: 7, 5: 2, 7: 1, 8: 1, 6: 6},
        ),
        (
            "a deck of one cost can add any other",
            curve_shape.with_more({3: 9}, 3) is None
            and curve_shape.with_more({3: 9}, 5) == {3: 5, 5: 4},
        ),
        (
            "too few spells to swap: skipped",
            curve_shape.QUESTION.cannot_run(support.deck_profile(curve={3: 3}))
            != "",
        ),
    ]
    checks += [
        (
            f"{label}: {said}",
            all(words in said for words in wanted)
            and not any(words in said for words in unwanted),
        )
        for label, said, wanted, unwanted in cases
    ]
    return support.tally("curve shape", checks)


# A deck's cards for the made-up reports, one with a name to escape.
ENTRIES: list[classify.Entry] = [
    {"name": f"{ODD} Name", "qty": 1, "mv": 4, "kind": "other"},
    {"name": "Forest", "kind": "land", "mv": 0, "makes": "G"},
    {"name": "Rogue's Passage", "kind": "land", "mv": 0, "makes": ""},
    {
        "name": "Mech Hangar",
        "kind": "land",
        "mv": 0,
        "makes": "",
        "limited": "13 of your 50 cards with a color",
    },
]


def found_with(
    rows: list[sim_rows.Row] | None, **changes: Any
) -> deck_results.DeckResults:
    """Returns what a check of a made-up deck found, if its sims gave these.

    Args:
        rows: The sims' rows, or None if they were skipped.
        **changes: The deck's profile entries to change.
    """
    return deck_results.DeckResults(
        source="deck.txt",
        short_name="deck",
        commander=[ODD],
        listing=decklist.Decklist([]),
        entries=ENTRIES,
        profile=support.deck_profile(
            **{"commander_names": [f"{ODD} Name"], "colors": "GU"} | changes
        ),
        checked=rule_check.RuleCheck(100, 0, 0, [], *CHECKED),
        legal=legality.check([ODD], {"banned": [ODD], "game_changers": []}),
        rows=rows,
    )


def build(rows: list[sim_rows.Row] | None, **changes: Any) -> str:
    """Builds the report of a made-up deck (see found_with)."""
    return html_report.build(found_with(rows, **changes))


def check_report() -> int:
    """Checks report.html builds from any rows, with the right verdicts.

    The page must be well-formed with the sims skipped, with every sim's row
    empty (it couldn't run), with one --sims pick and with every sim played;
    a card name is escaped; and a hand's verdict follows its numbers and
    margin.
    """
    empty = [sim_row(folder, None) for folder in run_sims.SIMS]
    played = list(sims.played_rows().values())
    hand = hands.StuckHandDetails(keep=30.0, mulligan=28.0, stuck_t4=(0.1, 0.1))
    checks: list[tuple[str, bool]] = []
    cases: list[tuple[str, list[sim_rows.Row] | None]] = [
        ("sims skipped", None),
        ("every sim empty", empty),
        ("one hand sim", [sim_row("two-land-hand", hand)]),
        ("every sim played", played),
    ]
    cases += [(f"only {row['folder']} played", [row]) for row in played]
    for label, rows in cases:
        try:
            source = build(rows)
        except Exception as error:
            checks.append((f"builds with {label}: {error!r}", False))
            continue
        page = Page(source)
        ids = {values.get("id") for _, values in page.tags}
        links = {
            values["href"][1:]
            for _, values in page.tags
            if values.get("href", "").startswith("#")
        }
        checks += [
            (f"well-formed with {label}: {page.problems}", not page.problems),
            (
                f"no script or raw name with {label}",
                page.count("script") == 0 and f"{ODD} Name" not in source,
            ),
            (f"links lead somewhere with {label}", links <= ids),
            (
                f"no missing number with {label}",
                not re.search(r"\b(nan|None|inf)\b", page.text),
            ),
        ]
    # A list whose only land was Maze of Ith got a page with no reason.
    no_lands = "(your deck has no lands that make mana)"
    checks += [
        ("no lands: says why", no_lands in Page(build(empty, lands=0)).text),
        ("--no-sims: says no why", "deck, so" in Page(build(None)).text),
    ]
    checks += _played_page(build(played), played)
    checks += _plan_warnings(played)
    checks += _too_cheap(played)
    checks += _commander_notes(played)
    checks += _early_turns()
    checks += _key_numbers()
    checks += _guesses(played)
    checks += _undersold(played)
    checks += _bracket_reason(played)
    checks += _problem_boxes(played)
    checks += _other_pages(played)
    checks += _same_tables(played)
    checks += _widest_signs()
    checks += _answer_box(played)
    checks += _one_answer(played)
    checks += _too_few_lands()
    checks += _draw_words()
    checks += _land_count(played)
    checks += _land_clash()
    checks += _swap_clash()
    checks += _ramp_clash()
    checks += _out_of_cards(played)
    checks += _spare_lands()
    checks += _refilled_hand(played)
    checks += _other_plans()
    checks += _small_shortfall()
    checks += _within_luck()
    checks += _enough_lands()
    checks += _commander_note(played)
    checks += _names_apart()
    checks += _partner_words()
    checks += _one_or_more(played)
    checks += _new_question(played)
    plan_page, no_plan_page = (build([plan_row(worth)]) for worth in (0.3, 9.0))
    checks += [
        ("the plan names a basic land", "basic lands (Forest)" in plan_page),
        ("a sign that's off needs work", "Needs work" in plan_page),
        ("a plan that helps little isn't made",
         'id="plan"' not in no_plan_page or "Forest)" not in no_plan_page),
        ("a clear gain keeps", hands.keep_or_mulligan(hand, 0.4) == "Keep"),
        ("a gain inside its margin is too close",
         hands.keep_or_mulligan(hand, 2.5) == "Either"),
        ("a tiny gain is close", hands.keep_or_mulligan(
            hands.HandDetails(keep=30.0, mulligan=29.9), "") == "Either"),
        ("a clear loss is a mulligan", hands.keep_or_mulligan(
            hands.HandDetails(keep=20.0, mulligan=29.9), 0.5)
         == "Mulligan"),
        *_hand_marks(),
        ("the priciest spell can cost more than 8",
         "your priciest spell (8 or more mana)" in
         [gone for gone, _ in best_change.cuts(sim_run.new_run(
             support.deck_profile(curve={3: 20, 8: 1}), 100))]),
        ("other costs are said as they are",
         [card_changes.spells_of(3), card_changes.cost_words(7)]
         == [("3-mana spell", "3-mana spells"), "7"]),
        ("free spells aren't said to cost 1",
         card_changes.cost_words(1) == "1 or less"),
        ("colors that cost little are good enough",
         colors_verdict(0.2, 0.1).startswith(advice.GOOD)),
        # "0.1 less mana" stood over a table with 26.3 in both columns.
        ("words agree with the table's rounded numbers",
         "spends as much mana" in colors_verdict(0.06, 0.1, spent=26.28)
         and "0.1 less mana" in colors_verdict(0.02, 0.1, spent=26.34)),
        ("colors that cost some are worth a look",
         colors_verdict(0.7, 0.1).startswith(advice.LOOK)),
        ("colors that cost a lot need better lands",
         colors_verdict(2.0, 0.1).startswith(advice.TRY)),
        # Sonic the Hedgehog's Rogue's Passage and four more.
        ("lands that make none of your colors go first",
         all("Swap out the five that make none of them first" in
             colors_verdict(cost, 0.1, 5) for cost in (0.7, 2.0))),
        ("with none of those, ones that make one color",
         "Swap out ones that make only one" in colors_verdict(0.7, 0.1)),
        # The Ur-Dragon's deck was told to swap out Cavern of Souls first.
        ("not lands that make them for some cards",
         "Swap out ones that make only one" in
             colors_verdict(2.0, 0.1, 4, 4)
         and "Swap out the two that" in colors_verdict(2.0, 0.1, 6, 4)),
        ("the colors section names both kinds",
         "4 make none of them (Rogue&#x27;s Passage). 1 makes colors for only "
         "some of your cards, so it isn&#x27;t counted as making them (Mech "
         "Hangar: 13 of your 50 cards with a color). A color with"
         in build([sim_row("colors", colors_details(colorless=5, limited=1))])),
        ("a cost inside its margin isn't one",
         colors_verdict(2.0, 2.5).startswith(advice.GOOD)),
        ("a clear swap is named", "2-mana rock" in swap_words(2.0)),
        # The land count and the plan may still find a change that helps.
        ("no clear swap doesn't mean nothing helps",
         "changing several at once can still help" in swap_words(0.2)
         and "balanced" not in swap_words(0.2)),
        # Sonic's best swap was +0.31 +/- 0.02, and none was "clearly" more.
        ("a small gain is called small",
         "helps much" in swap_words(0.31) and
         f"even {advice.SMALL_MANA} more mana by turn 8" in swap_words(0.31)),
        ("no verdict for an empty row", not any(
            asked.verdict_in({row["folder"]: row for row in empty})
            for asked in questions.QUESTIONS.values())),
    ]  # fmt: skip
    return support.tally("report", checks)


def _tables_after_lines(source: str) -> bool:
    """Says whether each line chart's section has a table of its numbers."""
    sections = re.split(r"<h2|<h3>Card draw", source)
    return all(
        'class="numbers"' in section
        for section in sections
        if "<polyline" in section
    )


def _problem_boxes(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks an illegal deck can't look legal at the top of the page."""
    red, amber = "This deck isn't legal in Commander", "Check your list"
    legal = legality.check([], {"banned": [], "game_changers": []})
    rows = [plan_row(0.5) if row["folder"] == "plan" else row for row in played]

    def page_of(checked: rule_check.RuleCheck, **changes: Any) -> Page:
        """Builds the page of a deck with these problems."""
        found = found_with(rows, **changes)
        found.checked, found.legal = checked, legal
        return Page(html_report.build(found))

    over = page_of(
        rule_check.RuleCheck(
            101, 1, 1,
            [
                rule_check.Problem(f"101 cards {ODD}", "Cut 1 card."),
                rule_check.Problem("Not found: Typo.", "Check it.", False),
            ],
            *CHECKED,
        ),
        cards=99,
    )  # fmt: skip
    short = page_of(rule_check.RuleCheck(97, -3, 0, [], *CHECKED))
    fine = page_of(rule_check.RuleCheck(100, 0, 0, [], *CHECKED))
    scaled = page_of(
        rule_check.RuleCheck(121, 21, 0, [], *CHECKED), fitted_from=120
    )
    return [
        (f"problem boxes: {over.problems}", not over.problems),
        ("an illegal deck is said first",
         -1 < over.text.find(red) < over.text.find("Next step")),
        ("with what's wrong and the fix",
         f"101 cards {ODD} Cut 1 card." in over.text),
        ("a list to check has its own box",
         over.text.find(red) < over.text.find(amber)),
        ("the count has the commander and what wasn't found in it",
         "101 cards: your commander, 36 lands" in over.text
         and "1 not found" in over.text),
        ("the plan starts with the cut",
         "First, cut 1 card" in over.text
         and "The change below swaps" in over.text),
        ("or with what to add", "First, add 3 cards" in short.text),
        ("a legal deck has neither box, and says it's legal",
         red not in fine.text and amber not in fine.text
         and "Legal in Commander" in fine.text
         and "First, " not in fine.text),
        ("the page says when it was checked, against which banned list",
         "Checked December 22, 2026 at 10:50 AM: legal in Commander (banned "
         "list from December 21, 2026). Rules and bans change" in fine.text),
        ("and that an illegal deck wasn't legal then",
         "10:50 AM: not legal in Commander (banned" in over.text),
        ("before anything else about the deck",
         -1 < over.text.find("10:50 AM") < over.text.find(red)),
        ("a scaled deck says both counts",
         "121 cards, your commander included. The sims play 99"
         in scaled.text),
    ]  # fmt: skip


def _commander_notes(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks what a commander does isn't listed as something the sims miss.

    Miles "Tails" Prower's card a turn was, under "a deck with many of them
    plays better than its numbers here". It was in the numbers already.
    """
    draws = f"{ODD} Fox draws an extra card each turn after it's cast"
    source = build(played, commander_ability_notes=[draws])
    page = Page(source).text
    title, missed = "Your commander in the sims", "What the sims can't see"
    listed = page.find(title)
    return [
        ("a commander's notes have their own heading",
         -1 < listed < page.find(draws) and draws not in source),
        ("and aren't among what the sims miss",
         missed not in page[listed : page.find(draws)]),
        ("no heading without a note", title not in Page(build(played)).text),
    ]  # fmt: skip


def _early_turns() -> list[tuple[str, bool]]:
    """Checks the tables count early turns as the health check does.

    "No spell cast by turn 4" left out ramp, card draw and the commander: it
    said Tails' deck cast nothing in 14% of games.
    """
    stats = support.game_stats(0.021)
    lines = dict(sim_tables.compare(["Yours"], [stats]).lines)
    other = support.game_stats(0.5)
    return [
        # A deck with no ramp had a table of "Your 0 ramp" and "Only none".
        ("the same games twice make no table",
         not sim_tables.compare(["0 ramp", "None"], [stats, stats]).lines),
        ("and different ones do",
         bool(sim_tables.compare(["1 ramp", "None"], [stats, other]).lines)),
        ("turns with nothing cast are the Fast start's",
         lines.get(health.sign_for("idle_t2_t4").measure) == "2.1%"),
        ("and nothing else counts them",
         not any("spell cast" in name for name in lines)),
    ]  # fmt: skip


def _key_numbers() -> list[tuple[str, bool]]:
    """Checks a key number is written with the decimals its margin needs.

    Tails' empty hands were "very likely between 0.09 and 0.09".
    """
    checks = []
    for value, margin, percent, says in (
        (0.0909, 0.0035, True, ("9.1%", "0.4%", "8.7%", "9.4%")),
        (0.9985, 0.0021, True, ("99.9%", "0.2%", "99.6%", "100.0%")),
        (-0.42, 0.0312, False, ("-0.42", "0.03", "-0.45", "-0.39")),
        (-0.001, 0.05, False, ("0.00", "0.05", "-0.05", "0.05")),
        # What fetch lands do to your draws.
        (0.0243, 0.003, False, ("0.024", "0.003", "0.021", "0.027")),
        (3.0, 0.0, False, ("3.00", "0.00", "3.00", "3.00")),
        (3.0, "", False, ("3.00", "", "3.00", "3.00")),
    ):
        row = sim_row("card-draw", None, margin)
        row["value"], row["value_label"] = value, "mana spent T1-8"
        key = sim_tables.key_number(row, percent)
        wrote = key and (key.value, key.margin, key.low, key.high)
        checks.append((f"{value} ({margin}) is {says}: {wrote}", wrote == says))
    key = sim_tables.KeyNumber(
        "chance of it", "9.1%", "0.4%", "8.7%", "9.4%", "40,000 games"
    )
    return [
        *checks,
        ("the page says how sure it is",
         key.how_sure() == "How sure: chance of it came out 9.1% over 40,000 "
         "games, give or take 0.4%, so the real number is very likely between "
         "8.7% and 9.4%."),
        ("the tables say it in short",
         key.note() == "Chance of it: 9.1%, give or take 0.4% (40,000 games)"),
    ]  # fmt: skip


def _too_cheap(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks the report says which cards the sims charge too little for."""
    engine: classify.Entry = {
        "name": f"{ODD} Archon", "kind": "engine", "mv": 8, "qty": 1,
        "why": "draws more than once",
        "not_modeled": "costs 8, played as a 3-mana card that draws an extra "
        "card every turn", "too_cheap": True,
    }  # fmt: skip
    found = found_with(played)
    found.entries = [*ENTRIES, engine]
    source = html_report.build(found)
    title = "What the sims make better than it is"
    said = "Archon costs more than the sims charge for card draw"
    page, plain = Page(source), Page(build(played)).text
    return [
        (f"too cheap: {page.problems}", not page.problems),
        ("a pricey draw card is listed", title in page.text),
        ("the card draw section names it", said in page.text),
        ("neither without one", title not in plain and said not in plain),
    ]


def _guesses(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks every page says which cards' draw is a guess, and why.

    Rhystic Study counted as a card every turn, and nothing said that it
    depends on the other players.
    """
    study: classify.Entry = {
        "name": f"{ODD} Study", "listed_as": ODD, "kind": "engine", "mv": 3,
        "qty": 1, "why": "keeps drawing", "waits_on": "your opponents",
    }  # fmt: skip
    # As results saved before this were: the entry doesn't say.
    older = {key: study[key] for key in study if key != "waits_on"}

    def pages(entry: classify.Entry) -> dict[str, str]:
        """Returns the words of each page about a deck with this card."""
        found = found_with(played)
        found.entries = [entry]
        line = decklist.Line(1, ODD, f"{ODD} Study", 3, entry)
        found.listing = decklist.Decklist(
            [decklist.Group("Enchantments", [line])]
        )
        printed = text_report.Tee()
        with contextlib.redirect_stdout(io.StringIO()):
            text_report.log_sorting(
                found.profile, found.entries, False, printed
            )
        return {
            "report": Page(html_report.build(found)).text,
            "decklist": Page(result_pages.decklist_page(found)).text,
            "text": " ".join(" ".join(printed.lines).split()),
        }

    now, before = pages(study), pages(older)
    note = "depends on your opponents"
    return [
        *(
            (f"the {name} says a draw is a guess", note in now[name])
            for name in now
        ),
        *(
            (f"the {name} says nothing without one", note not in before[name])
            for name in before
        ),
        (
            "the report and the text say what that means",
            draw_needs.GUESS in now["report"]
            and draw_needs.GUESS in now["text"],
        ),
    ]


def _bracket_reason(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks the page says why fast mana puts a deck in a higher bracket."""

    def page(names: list[str]) -> str:
        """Returns the words of a report on a deck with these cards."""
        found = found_with(plan_rows(played, 0.5))
        lists = {"banned": [], "game_changers": names}
        found.legal = legality.check(names, lists)
        return Page(html_report.build(found)).text

    fast, slow = page(["Cyclonic Rift", "Mox Amber"]), page(["Cyclonic Rift"])
    return [
        (
            "fast mana is why it's a higher bracket",
            "deck fits is 4. Not Bracket 3: Mox Amber is Permanent Fast Mana, "
            "which it doesn't allow." in fast,
        ),
        ("without it, the count says why", "Not Bracket" not in slow),
    ]


def _undersold(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks a deck full of cards the sims undersell says so up front.

    38 of Knuckles the Echidna's 67 spells make Treasure, and its report only
    listed them far down the page.
    """
    treasure: classify.Entry = {
        "name": "Big Score", "kind": "spell", "mv": 4, "qty": 1,
        "not_modeled": "makes Treasure, played as a plain spell",
        "does": "makes Treasure",
    }  # fmt: skip
    ritual = treasure | {
        "not_modeled": "one-shot mana, played as a plain spell",
        "does": "one-shot mana",
    }
    priced = treasure | {"does": "makes Treasure, and costs 4"}
    dear = treasure | {"does": "costs 8", "too_cheap": True}
    plain = treasure | {"not_modeled": "", "does": ""}
    forest = plain | {"kind": "land", "makes": "G"}
    rows = plan_rows(played, 0.5)

    def page(entries: list[classify.Entry]) -> str:
        """Returns the words of a report on a deck of these cards."""
        found = dataclasses.replace(found_with(rows), entries=entries)
        return Page(html_report.build(found)).text

    many = page([treasure, priced, ritual, dear] + [plain] * 6 + [forest] * 9)
    few = page([treasure] * 2 + [dear] * 3 + [plain] * 5)
    # Every tutor names another card, and they're all finding one: a deck of
    # them had "Most often: ... (1 of them)".
    tutors = [
        treasure | {"does": f"{finds}, which the sims don't play"}
        for finds in ("finds you an instant card", "may find you a Gate card")
    ]
    finders = page([treasure, *tutors] + [plain] * 7)
    # Two that cost less, one of them on a condition (Gandalf of the Secret
    # Fire's deck had "Most often: ... (2 of them)" of 18 kinds).
    cheaper = [
        treasure | {"does": f"costs less{when}, which the sims don't play"}
        for when in ("", ", but only if you control a commander")
    ]
    sometimes = page([treasure, *cheaper] + [plain] * 7)
    mixed = page(
        [treasure | {"does": f"does thing {number}"} for number in range(5)]
        + [plain] * 5
    )
    said = (
        "3 of your 10 spells do more than the sims count. Most often: "
        "\u201cmakes Treasure\u201d (2 of them)."
    )
    return [
        (
            "it's said before the advice",
            -1
            < many.find("The sims can't play all your deck does")
            < many.find(said)
            < many.find("What to do next"),
        ),
        (
            f"and by the mana budget: {many.count(said)} in all",
            many.count(said) == 2,
        ),
        ("a deck with few of them has no warning", "spells do" not in few),
        (
            "tutors count together",
            "\u201cfinds you a card\u201d (2 of them)" in finders,
        ),
        (
            "so do cards that do it on a condition",
            "\u201ccosts less\u201d (2 of them)" in sometimes,
        ),
        (
            "nothing is most common when each does its own",
            "5 of your 10 spells do more than the sims count." in mixed
            and "Most often" not in mixed,
        ),
    ]


def _plan_warnings(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks the warning about what the sims miss of a commander."""
    rows = plan_rows(played, 0.5)
    note = f"{ODD} Name has an ability that costs 7 mana"
    warned = build(
        rows, commander_missed=[note], commander_ability_notes=[note]
    )
    page = Page(warned)
    title = "The sims can't play all your commander does"
    big = "you may want fewer bigger spells"
    better = "you're better off than this shows"
    return [
        ("no warning for a commander the sims play", title not in build(rows)),
        (f"a warning when they miss some of it: {page.problems}",
         title in page.text and not page.problems),
        ("it says why", note in page.text and note not in warned),
        ("it comes before the plan's steps",
         page.text.index(title) < page.text.index("You gain:")),
        ("the ramp section says it too", "This may be off too" in page.text),
        ("a commander that uses spare mana wants fewer big spells",
         big in build(rows, commander_sink=7) and big not in warned),
        ("and is better off than its mana budget shows",
         better in build(rows, commander_sink=7)
         and better not in warned),
        # The colors section asks for those too, so basics alone go against it.
        ("a deck of two colors is offered untapped lands of both",
         "untapped, like ones that make two or more of your colors, or basic "
         "lands." in build(rows)),
        ("a deck of one color is offered basic lands",
         "untapped, like basic lands." in build(rows, colors="G")),
    ]  # fmt: skip


# A web address with a quote in it, to escape.
ADDRESS = 'https://www.moxfield.com/decks/a"b'


def _other_pages(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks the decklist and sims pages, and the links between them."""
    entry: classify.Entry = {
        "kind": "rock", "why": f"makes {ODD}", "qty": 1,
        "not_modeled": "costs 3",
    }  # fmt: skip
    deck = decklist.Decklist(
        [
            decklist.Group(
                "Artifacts", [decklist.Line(1, ODD, f"{ODD} Name", 2, entry)]
            ),
            decklist.Group(
                "Creatures", [decklist.Line(1, "Henzie", 'Henzie "Toolbox"')]
            ),
            decklist.Group(
                decklist.NOT_FOUND,
                [decklist.Line(1, "Typo", "Typo", found=False)],
            ),
        ],
        name=ODD,
        url=ADDRESS,
    )
    skipped = sim_row("missing-color", None)
    found, only_skipped = found_with(played), found_with([skipped])
    found.listing = only_skipped.listing = deck
    pages = {
        "decklist": result_pages.decklist_page(found),
        "sims": result_pages.sims_page(found),
        "skipped sim": result_pages.sims_page(only_skipped),
    }
    checks = []
    for label, source in pages.items():
        page = Page(source)
        checks += [
            (f"{label} page: {page.problems}", not page.problems),
            (f"{label} page escapes names", ODD not in source),
        ]
    sims_text = Page(pages["sims"]).text
    links = {values.get("href") for _, values in Page(pages["decklist"]).tags}
    unsafe = result_pages.files_bar("report.html", "javascript:alert(1)")
    return [
        *checks,
        (
            "both pages say when the deck was checked",
            all(
                "Checked December 22, 2026 at 10:50 AM"
                in Page(pages[name]).text
                for name in ("decklist", "sims")
            ),
        ),
        (
            "the decklist page says how a card counts",
            "costs 3" in Page(pages["decklist"]).text,
        ),
        (
            f"links to the other files: {links}",
            {"report.html", "sims.html", "decklist.txt", ADDRESS} <= links,
        ),
        (
            "a card links to Scryfall, its quotes left out",
            "https://scryfall.com/search?q=%21%22Henzie+Toolbox%22"
            "+-is%3Aprepare" in links,
        ),
        (
            "a card links both by type and by kind, one not found doesn't",
            Page(pages["decklist"]).count("a", "card") == 3,
        ),
        ("only web addresses are links", "javascript" not in unsafe),
        (
            "no link to sims that weren't played",
            "sims.html" not in result_pages.files_bar("x", sims=False),
        ),
        (
            "every sim's question is on the sims page",
            all(
                sim_tables.plain(row["question"]) in sims_text for row in played
            ),
        ),
        (
            "every played sim has a table that fits",
            all(
                (tables := asked.tables_in(found.by_folder))
                and all(
                    len(line) <= text_report.WIDTH
                    for table in tables
                    for line in text_report.table_text(table)
                )
                for asked in questions.QUESTIONS.values()
            ),
        ),
        (
            "a skipped sim says why",
            "missing-color answer"
            in text_report.sim_text(
                questions.QUESTIONS["missing-color"], only_skipped.by_folder
            ),
        ),
    ]


def _same_tables(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks the report's tables are the sims page's own.

    A question lays its numbers out once: laid out again for the report, they
    came with other names and decimals.
    """

    def tables(source: str) -> set[str]:
        """Returns every table on a page, or in a part of one."""
        return set(re.findall(r"<table>.*?</table>", source, re.DOTALL))

    def yours(source: str) -> list[list[str]]:
        """Returns a table's lines, up to your deck's number."""
        lines = re.findall(r"<tr>(.*?)</tr>", source)
        return [re.findall(r"<td.*?>(.*?)</td>", line)[:2] for line in lines]

    # The best plan is worth making here, whatever two batches say.
    played = [
        row | {"details": row["details"] | {"worth": 0.0}}
        if row["folder"] == "plan"
        else row
        for row in played
    ]
    found = found_with(played)
    report = html_report.build(found)
    boxes = result_pages.sims_page(found).split('<div class="sim">')
    box_of = {
        row["folder"]: next(
            box for box in boxes if sim_tables.plain(row["question"]) in box
        )
        for row in played
    }
    [plan] = tables(report.split('<h2 id="plan"')[1].split("<h2")[0])
    return [
        *(
            (
                f"{folder}'s table is the same on both pages",
                bool(tables(box_of[folder]) & tables(report)),
            )
            for folder in (
                "your-deck", "land-sweep", "best-change", "trade-offs",
                "curve-shape",
                "colors", "landsim",
            )
        ),
        ("the plan's numbers are the same on both pages",
         yours(plan) in map(yours, tables(box_of["plan"]))),
    ]  # fmt: skip


def _widest_signs() -> list[tuple[str, bool]]:
    """Checks the vital signs fit in report.txt with their longest numbers.

    Those are of five decks, each a hair past green: "10.201" next to 10.2.
    A cell a letter too long once stopped a whole run there.
    """
    benchmark, slow = support.game_stats(10.0), support.game_stats(10.0)
    for sign in health.SIGNS:
        benchmark[sign.key] = 0.1 if sign.percent else 10.0
        slow[sign.key] = benchmark[sign.key] + sign.healthy + 0.00101
    table = sim_tables.signs([("Benchmark deck", slow)] * 5, benchmark)
    lines = text_report.table_text(table)
    names = " ".join(line[4:24].strip() for line in lines)
    too_wide = sim_tables.Table(["A name", *"BCDEF"], [["1", *["x" * 30] * 5]])
    return [
        ("the longest vital signs fit",
         max(map(len, lines)) <= text_report.WIDTH),
        ("and leave room for their names",
         all(f"{sign.name}: " in names for sign in health.SIGNS)),
        ("and stay on one line each",
         all(any(cell in line for line in lines) for *_, cell in table.lines)),
        ("a table too wide to fit is still written",
         "A name" in text_report.table_text(too_wide)[0]),
    ]  # fmt: skip


def _with_off(played: list[sim_rows.Row], *off: str) -> sim_rows.Rows:
    """Returns the rows with only these vital signs off, and far off."""
    rows = {row["folder"]: row for row in played}
    details = rows["your-deck"]["details"]
    signs = {
        sign.key: details["typical"][sign.key]
        + (2 * sign.watch if sign.key in off else 0.0)
        for sign in health.SIGNS
    }
    yours = details["yours"] | signs | {"by_batch": {}}
    typical = details["typical"] | {"by_batch": {}}
    played_whole = details | {"yours": yours, "typical": typical}
    off_rows = {"your-deck": rows["your-deck"] | {"details": played_whole}}
    # The same games by land count, which are compared with these.
    if sweep := rows.get("land-sweep"):
        off_rows["land-sweep"] = _one_run(sweep)
    return rows | off_rows


def _answer_box(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks the box at the top is as red as the deck, not its worst sign.

    A deck with 4 of 5 vital signs healthy had a red box, as if it was bad.
    """
    keys = [sign.key for sign in health.SIGNS]
    checks = []
    for off, css in enumerate(("good", "look", "look", "work", "work", "work")):
        bad = [sign.bad for sign in health.SIGNS[:off]]
        says = (
            f"Your deck {health.SIGNS[off].good}, but "
            if 0 < off < len(keys)
            else "Your deck "
        ) + (wording.join_words(bad) or "runs smoothly")
        page = build([_with_off(played, *keys[:off])["your-deck"]])
        box = page.partition('<div class="answer ')[2].partition("</div>")[0]
        checks.append(
            (
                f"{off} need work: {box[:80]}",
                box.startswith(f'{css}"') and f"{html.escape(says)}." in box,
            )
        )
    # The vital signs leave colors out: Karn, Gilded Guardian's report said
    # what's left is a matter of taste, and then to change the lands.
    for off, says in ((0, "runs smoothly"), (1, health.SIGNS[0].bad)):
        rows = _with_off(played, *keys[:off])
        rows["colors"] = _short_of_colors(rows["colors"])
        page = build([rows["your-deck"], rows["colors"]])
        box = page.partition('<div class="answer ')[2].partition("</div>")[0]
        checks.append(
            (
                f"{off} off and colors to fix: {box[:120]}",
                box.startswith('look"')
                and says in box
                and "Its lands don't make your colors well enough." in box
                and "Play more lands that make two" in box,
            )
        )
    return checks


def _short_of_colors(row: sim_rows.Row) -> sim_rows.Row:
    """Returns the colors row of a deck whose lands cost it too much mana."""
    details = row["details"]
    spent = details["perfect"]["spent_t1_t8"] - 2 * colors.FIX_LANDS
    yours = details["yours"] | {"spent_t1_t8": spent}
    short: sim_rows.Row = row | {
        "details": details | {"yours": yours},
        "margin": 0.0,
    }
    return short


def _one_answer(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks a topic never calls fine what the health check calls off.

    Knuckles the Echidna's report opened with too few lands, then said its
    land count "looks right" and "Nothing stands out to change".
    """
    checks = []
    for key, folder in (
        ("stuck_t4", "land-sweep"),
        ("cmdr_turn", "bonus-01"),
        ("empty_t8", "card-draw"),
    ):
        verdict = questions.QUESTIONS[folder].verdict_in(_with_off(played, key))
        assert verdict is not None
        checks.append(
            (
                f"{key} is off, so {folder} says so: {verdict['title']}",
                verdict["status"] in (advice.TRY, advice.LOOK),
            )
        )
    # Fast start has no topic of its own.
    for off, wanted in ((), True), (("idle_t2_t4",), False):
        rows = _with_off(played, *off)
        page = build([rows["your-deck"], rows["card-draw"]])
        checks.append(
            (
                f"with {off or 'nothing'} off, nothing to change: {wanted}",
                ("Nothing stands out to change" in page) == wanted,
            )
        )
    # All five signs can be healthy in a deck that spends less mana.
    for behind in (0.0, 2 * advice.SMALL_MANA):
        rows = _with_off(played)
        details = rows["your-deck"]["details"]
        spent = details["typical"]["spent_t1_t8"] - behind
        details["yours"]["spent_t1_t8"] = spent
        sure = rows["your-deck"] | {"margin": 0.0}
        page = build([sure, rows["card-draw"]])
        checks.append(
            (
                f"{behind} mana behind, so it doesn't set up as well",
                ("sets up about as well" in page) == (not behind),
            )
        )
    return checks


def _names_apart() -> list[tuple[str, bool]]:
    """Checks names with a comma of their own are told apart in a list.

    A report said "Ancient Silver Dragon, Vilis, Broker of Blood: costs 8".
    """
    return [
        (
            f"{names} joined as {joined!r}",
            wording.join_names(names, last) == joined,
        )
        for names, last, joined in (
            (["Opt", "Ponder"], "", "Opt, Ponder"),
            (["Opt", "Vilis, Broker of Blood"], "",
             "Opt; Vilis, Broker of Blood"),
            (["Opt", "Ponder", "Shock"], " and ", "Opt, Ponder and Shock"),
            (["Vilis, Broker of Blood"], " and ", "Vilis, Broker of Blood"),
            ([], "", ""),
        )
    ]  # fmt: skip


def _commander_note(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks why the health check has another turn for the commander.

    Amy Rose's report said turn 3.8, and that the health check's turn 4.0 was
    from leaving colors out. That can only make it sooner: it was her 12
    tapped lands, which the health check counts.
    """
    checks = []
    for tapped, colored, says, not_says in (
        (12, True, "the 12 that enter tapped as untapped", "leaves them out"),
        (1, True, "the 1 that enters tapped as untapped", "leaves them out"),
        (0, True, "The health check leaves them out", "tapped"),
        (12, False, "your 12 lands that enter tapped", "leaves"),
        (0, False, "", "tapped"),
    ):
        rows = {row["folder"]: row for row in played}
        details = rows["bonus-01"]["details"]
        details = details | {
            "colors": "GU" if colored else "",
            "tapped": tapped,
        }
        timed = rows["bonus-01"] | {"details": details}
        found = found_with([rows["your-deck"], timed], tapped=tapped)
        note = bonus_01.QUESTION.counts_in(found.by_folder)
        # Fortnite's knights had it in report.html alone: report.txt said
        # turn 5.5 and turn 5.2, and not why.
        everywhere = (
            Page(html_report.build(found)).text,
            Page(result_pages.sims_page(found)).text,
            " ".join(
                text_report.sim_text(bonus_01.QUESTION, found.by_folder).split()
            ),
        )
        checks.append(
            (
                f"{tapped} tapped, colors {colored}: {note[:300]}",
                says in note
                and not_says not in note
                and all(note in " ".join(page.split()) for page in everywhere),
            )
        )
    # Both said turn 1.0 for Nick Fury, and "so it says turn 1.0".
    whole = your_deck.QUESTION.details_in(rows)
    assert whole is not None
    details = rows["bonus-01"]["details"] | {
        "colors": "GU",
        "tapped": 2,
        "turn": whole["yours"]["cmdr_turn"],
    }
    note = bonus_01.QUESTION.counts_in(
        rows | {"bonus-01": rows["bonus-01"] | {"details": details}}
    )
    checks.append(
        (f"the same turn: {note}", "health check" not in note and note != "")
    )
    return checks


def _one_or_more(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks the verbs go with a count of one, and with more.

    Polycule's report said "Your 1 land that fetch another land take a land".
    """
    rows = {row["folder"]: row for row in played}
    thinning = questions.QUESTIONS["bonus-04"].section
    slowed = questions.QUESTIONS["tapped"].verdict
    assert thinning is not None
    assert slowed is not None
    checks = []
    for count, fetching, entering in (
        (1, "Your 1 land that fetches another land takes",
         "Your 1 land that enters tapped costs you"),
        (2, "Your 2 lands that fetch another land take",
         "Your 2 lands that enter tapped cost you"),
    ):  # fmt: skip
        fetches = rows["bonus-04"]["details"] | {"fetches": count}
        said = thinning(fetches, found_with(played))[0]
        checks.append((f"{count}: {said}", fetching in said))
        slow = rows["tapped"]["details"] | {"tapped": count}
        said = slowed(slow, rows["tapped"]["margin"], rows)["text"]
        checks.append((f"{count}: {said}", entering in said))
    # The Wandering Minstrel's report said to swap its tapped lands.
    helped = rows["tapped"]["details"] | {"untaps": "The Wandering Piper"}
    said = slowed(helped, rows["tapped"]["margin"], rows)["text"]
    checks.append(
        (
            f"a commander that untaps them: {said}",
            "That's without The Wandering Piper" in said
            and "Swapping" not in said,
        )
    )
    # A plan swapped two tapped lands that "barely matter", with no word on it.
    free = rows["tapped"]["details"] | {
        "with_tapped": rows["tapped"]["details"]["all_untapped"]
    }
    alone = {"tapped": rows["tapped"]}
    for label, plans, wanted in (
        ("a plan that swaps", {"plan": plan_row(0.5)}, True),
        ("no plan", {}, False),
    ):
        said = slowed(free, rows["tapped"]["margin"], alone | plans)["text"]
        checks.append(
            (f"{label}: {said}", ("still swaps two of them" in said) == wanted)
        )
    checks += [
        (f"1 and {count}: {verb}", wording.verb(count, "do") == verb)
        for count, verb in ((1, "does"), (0, "do"), (2, "do"))
    ]
    return checks


def _partner_words() -> list[tuple[str, bool]]:
    """Checks both reports say that pairs of partners are played."""
    checks = []
    for pairs in (0, 2):
        found = found_with(None, partners=[(3, 4)] * pairs)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            text_report.log_sorting(found.profile, [], False, text_report.Tee())
        checks += [
            (
                f"{pairs} pairs: {name}",
                ("2 pairs of partners" in said) == bool(pairs),
            )
            for name, said in (
                ("page", html_report.build(found)),
                ("text", " ".join(printed.getvalue().split())),
            )
        ]
    return checks


def _hand_marks() -> list[tuple[str, bool]]:
    """Checks a hand to mulligan isn't marked "Looks good"."""
    checks = []
    for keep, status in (
        (30.0, advice.GOOD),
        (20.0, advice.TRY),
        (25.0, advice.CLOSE),
    ):
        hand = hands.StuckHandDetails(
            keep=keep, mulligan=25.0, stuck_t4=(0.1, 0.1)
        )
        finding = questions.QUESTIONS["two-land-hand"].verdict_in(
            {"two-land-hand": sim_row("two-land-hand", hand, 0.5)}
        )
        checks.append(
            (
                f"{finding and finding['title']} is marked {status}",
                finding is not None and finding["status"] == status,
            )
        )
    return checks


def _draw_words() -> list[tuple[str, bool]]:
    """Checks what's said of draw cards that save many games, few or none.

    Captain Rex Nebula's report said his 2 kept the hand going in "-2 more
    games out of 100".
    """

    def said(count: int, saved: float) -> str:
        """Returns the verdict on draw that saves this share of games."""
        with_draw, no_draw = support.game_stats(0.3), support.game_stats(0.3)
        no_draw["empty_t8"] += saved
        row = sim_row(
            "card-draw",
            {"draw": count, "with_draw": with_draw, "no_draw": no_draw},
        )
        found = questions.QUESTIONS["card-draw"].verdict_in({"card-draw": row})
        return f"{found['title']}: {found['text']}" if found else ""

    lasts = "Your hand lasts, with or without your card draw: "
    return [
        (f"{count} draw cards that save {saved:.0%}: {got}", got == words)
        for count, saved, words in (
            (
                10,
                0.2,
                "Your card draw keeps your hand going: Your 10 draw cards "
                "keep your hand from running out by turn 8 in 20 more games "
                "out of 100 than with none.",
            ),
            (
                2,
                -0.02,
                lasts + "Your 2 draw cards make little difference to how "
                "often your hand runs out by turn 8.",
            ),
            (
                8,
                -0.05,
                lasts + "With more of your other spells in place of your 8 "
                "draw cards, your hand would run out by turn 8 in 5 fewer "
                "games out of 100.",
            ),
            (
                1,
                0.0,
                lasts + "Your 1 draw card makes little difference to how "
                "often your hand runs out by turn 8.",
            ),
            (0, 0.0, lasts + "Your deck has no card draw."),
        )
        for got in (said(count, saved),)
    ]


def _too_few_lands() -> list[tuple[str, bool]]:
    """Checks what a deck stuck on 2 lands too often is told about lands.

    These are Knuckles the Echidna's: 32 lands, stuck in 4.7% of games, and
    green up to 3.6%.
    """
    stuck = {31: 0.055, 32: 0.047, 33: 0.040, 34: 0.034, 35: 0.029}
    benchmark = support.game_stats(0.016)

    def verdict(best: int, spent: float, unused: float = 0.0) -> advice.Finding:
        """Returns the verdict if this land count spends this much mana.

        Each land after the 32nd leaves this much more mana unused.
        """
        by_lands = {
            lands: support.game_stats(26.6)
            | {"stuck_t4": share, "wasted_t1_t8": unused * max(lands - 32, 0)}
            for lands, share in stuck.items()
        }
        by_lands[best]["spent_t1_t8"] = spent
        rows = [
            sim_row(
                "your-deck",
                {
                    "yours": by_lands[32],
                    "typical": benchmark,
                    "typical_deck": {},
                },
            ),
            sim_row(
                "land-sweep",
                {"lands": 32, "best": best, "cost": 3, "by_lands": by_lands},
                0.1,
            ),
        ]
        found = questions.QUESTIONS["land-sweep"].verdict_in(
            {row["folder"]: row for row in rows}
        )
        assert found is not None
        return found

    # Sonic's 35 lands: "more cost you little", next to a table where they
    # left more mana unused and emptied the hand more often.
    costly = verdict(35, 27.0, unused=1.0)["text"]
    near, fewer, more = verdict(35, 27.0), verdict(31, 28.0), verdict(35, 28.0)
    return [
        (
            f"it names the fewest lands that are enough: {near['text']}",
            "4.7% of games. Benchmark deck: 1.6%. With 2 more lands (34) it's "
            "3.4%."
            in near["text"]
            and near["status"] == advice.LOOK,
        ),
        (
            f"it says what they cost, or that it's little: {costly}",
            "What you'd give up: more mana left unused" in costly
            and "cost you little" not in costly
            and "More lands cost you little" in near["text"]
            and "give up" not in near["text"],
        ),
        (
            f"it never says to cut lands: {fewer['text']}",
            fewer["title"] == near["title"]
            and "31 lands would spend more mana, but get you stuck even more"
            in fewer["text"],
        ),
        (
            f"more lands that spend more mana are worth a try: {more['title']}",
            more["title"] == "Try 35 lands instead of 32",
        ),
        (
            f"the last count tried isn't called the best there is: {more}",
            "the most the sims tried, so even more may do better"
            in more["text"],
        ),
        (
            f"one with more on both sides is: {verdict(34, 28.0)['text']}",
            "the sims tried" not in verdict(34, 28.0)["text"],
        ),
    ]


def _enough_lands() -> list[tuple[str, bool]]:
    """Checks the land count to try is the smallest change worth making.

    Shadow the Hedgehog's 25 lands were told to be 36, for 0.4 more mana than
    28 gave, and not that his hand would run out more often.
    """
    spent = {24: 21.6, 25: 21.8, 26: 22.0, 27: 22.2, 28: 22.4, 29: 22.6}
    by_lands = {
        lands: support.game_stats(0.2)
        | {"spent_t1_t8": mana, "empty_t8": 0.5 + lands / 100}
        for lands, mana in spent.items()
    }
    best = land_sweep.best_count(by_lands, 25)
    fewer = land_sweep.best_count(by_lands, 29)
    flat = land_sweep.best_count({24: by_lands[24], 25: by_lands[25]}, 24)
    details = {"lands": 25, "best": best, "cost": 1, "by_lands": by_lands}
    whole = {
        "yours": by_lands[25],
        "typical": support.game_stats(0.4),
        "typical_deck": {},
    }
    rows = [sim_row("your-deck", whole), sim_row("land-sweep", details, 0.1)]
    verdict = questions.QUESTIONS["land-sweep"].verdict_in(
        {row["folder"]: row for row in rows}
    )
    assert verdict is not None
    return [
        (f"25 lands: {best} are enough", best == 28),
        (f"29 lands spend the most already: {fewer}", fewer == 29),
        (f"with no clear gain it's the most: {flat}", flat == 25),
        (
            f"what more lands cost is said: {verdict['text']}",
            "What you'd give up: your hand runs out more often (75% to 78%"
            in verdict["text"],
        ),
    ]


def _other_plans() -> list[tuple[str, bool]]:
    """Checks a plan that's clearly worse isn't said to work about as well."""
    row = plan_row(0.3)
    best = row["details"]["plans"][0]
    row["details"]["plans"] += [
        best | {"shortfall": best["shortfall"] + more, "steps": [step]}
        for more, step in zip((0.2, 0.4), best["steps"], strict=True)
    ]
    close, worse = (
        card_changes.short_steps(each["steps"])
        for each in row["details"]["plans"][1:]
    )
    said = Page(build([row])).text.partition("work about as well")[2]
    return [
        (
            f"{close}, not {worse}: {said[:80]}",
            close in said and worse not in said,
        )
    ]


def _small_shortfall() -> list[tuple[str, bool]]:
    """Checks a deck just past green is told what makes every sign healthy.

    A Sonic deck's hand was empty in 50% of games, 2 points past green. A
    2-card swap fixed it, and the report said that no change helped enough.
    """
    row = plan_row(0.3)
    details = row["details"]
    best = details["plans"][0]
    little = details["worth"] / 2
    checks = []
    for before, after, wanted in (
        (little, 0.0, True),
        (little, little / 2, False),
        (0.0, 0.0, False),
    ):
        tried = details | {
            "shortfall": before,
            "plans": [best | {"shortfall": after}],
        }
        found = plan.recommended({"plan": row | {"details": tried}})
        checks.append(
            (
                f"{before} off, {after} with the plan: {wanted}",
                (found is not None) == wanted,
            )
        )
    return checks


def _refilled_hand(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks a commander that can refill an empty hand is said to.

    Captain Benjamin Sisko's report said that his deck runs out of cards, and
    not that his ability plays more of them.
    """
    said = "Your commander has an ability that gets you more cards"

    def page(empty: float, spare: bool, **changes: Any) -> str:
        """Returns the words of a report with this many empty hands."""
        rows = {row["folder"]: row for row in played}
        folder = your_deck.QUESTION.folder
        details = rows[folder]["details"]
        yours = details["yours"] | {"empty_t8": empty}
        if spare:
            yours["spare"] = {
                "mana": 7, "by_turn": [turn / 100 for turn in range(1, 13)],
            }  # fmt: skip
        details = details | {"yours": yours}
        rows[folder] = rows[folder] | {"details": details}
        return Page(build([*rows.values()], **changes)).text

    refills = {"commander_sink": 7, "commander_sink_draws": True}
    often = "You've had 7 mana to spare for it by turn 8 in "
    return [
        ("a commander that refills your hand is said to, and how often",
         said in page(0.9, True, **refills)
         and often in page(0.9, True, **refills)),
        ("without how often in results from before it was counted",
         said in page(0.9, False, **refills)
         and often not in page(0.9, False, **refills)),
        ("not if your hand isn't empty too often",
         said not in page(0.0, True, **refills)),
        ("nor for one whose ability gets no cards",
         said not in page(0.9, True, commander_sink=7)),
    ]  # fmt: skip


def _spare_lands() -> list[tuple[str, bool]]:
    """Checks a deck is told to spare only the lands it can.

    A Sonic deck of 34 lands, stuck on 2 in 3.7% of games, was told it had
    room to swap one or two, and one fewer took that to 4.6%, past green.
    """
    checks = []
    for shares, wanted in (
        ((0.054, 0.046, 0.034), "with 33 you'd be stuck on 2 lands on turn 4"),
        ((0.046, 0.034, 0.030), "room to swap a land for something"),
        ((0.034, 0.030, 0.026), "room to swap a land or two for something"),
    ):
        by_lands = {
            lands: support.game_stats(26.6) | {"stuck_t4": share}
            for lands, share in zip((32, 33, 34), shares, strict=True)
        }
        whole = {
            "yours": by_lands[34],
            "typical": support.game_stats(0.016),
            "typical_deck": {},
        }
        details = {"lands": 34, "best": 34, "cost": 4, "by_lands": by_lands}
        rows = [sim_row("your-deck", whole), sim_row("land-sweep", details)]
        verdict = questions.QUESTIONS["land-sweep"].verdict_in(
            {row["folder"]: row for row in rows}
        )
        assert verdict is not None
        checks.append(
            (f"{shares}: {verdict['text']}", wanted in verdict["text"])
        )
    return checks


def _within_luck() -> list[tuple[str, bool]]:
    """Checks a land count just past green by luck isn't called unhealthy.

    A Sonic deck of 37 lands was told not to play 36, stuck in 3.7% of games,
    beside a plan that showed the same 3.7% as healthy.
    """
    checks = []
    for shares in ((0.037, 0.037), (0.017, 0.057)):
        by_lands = {
            lands: support.game_stats(0.016) | {"by_batch": {"stuck_t4": each}}
            for lands, each in ((36, [*shares]), (37, [0.033, 0.033]))
        }
        by_lands[36]["stuck_t4"] = 0.037
        typical = support.game_stats(0.016) | {
            "by_batch": {"stuck_t4": [0.016, 0.016]}
        }
        whole = {"yours": by_lands[37], "typical": typical, "typical_deck": {}}
        details = {"lands": 37, "best": 37, "cost": 2, "by_lands": by_lands}
        rows = [sim_row("your-deck", whole), sim_row("land-sweep", details)]
        verdict = questions.QUESTIONS["land-sweep"].verdict_in(
            {row["folder"]: row for row in rows}
        )
        assert verdict is not None
        checks.append(
            (
                f"36 lands stuck in {shares} of games: {verdict['text']}",
                ("Don't go lower" in verdict["text"]) == (len({*shares}) == 1),
            )
        )
    return checks


def _out_of_cards(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks a deck that runs out of cards gets one piece of advice.

    A Sonic deck with 1 ramp card was told to add some, and beside that to
    play more spells "in place of lands or ramp".
    """
    rows = {row["folder"]: row for row in plan_rows(played, 0.3)}
    verdict = questions.QUESTIONS["card-draw"].verdict_in(rows)
    assert verdict is not None
    signs = your_deck.vital_signs(rows)
    helps = signs["empty_t8"].fix
    return [
        (
            f"the health section's advice: {verdict['text']}",
            helps != ""
            and helps in verdict["text"]
            and "ramp" not in verdict["text"],
        )
    ]


def _land_count(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks what a deck with enough lands is told about them.

    Tovolar, Dire Overlord's report said 38 lands "looks right" and then to
    cut two, and never that three of them are spells too.
    """
    by_lands = {lands: support.game_stats(26.6) for lands in (37, 38, 39)}
    details = {"lands": 38, "best": 38, "cost": 2, "by_lands": by_lands}
    rows = [
        row if row["folder"] != "land-sweep" else sim_row("land-sweep", details)
        for row in _with_off(played).values()
    ]
    verdict = questions.QUESTIONS["land-sweep"].verdict_in(
        {row["folder"]: row for row in rows if row["folder"] == "land-sweep"}
    )
    assert verdict is not None
    card = support.read_json(support.CARDS)["Bala Ged Recovery"]
    entry = cardsort.classify_card(card) | {
        "name": card["name"],
        "qty": 1,
        "mv": 3,
    }

    def page(*more: classify.Entry) -> str:
        """Returns the words of a report on a deck with these lands too."""
        found = dataclasses.replace(found_with(rows), entries=[*ENTRIES, *more])
        return Page(html_report.build(found)).text

    said = "of your lands is a spell on the other side"
    return [
        (
            f"a plan may still swap a land: {verdict['text']}",
            verdict["status"] == advice.GOOD
            and "room to swap a land or two" in verdict["text"],
        ),
        ("a spell on a land's other side is named", said in page(entry)),
        ("no other land is", said not in page()),
    ]


def _swap_clash() -> list[tuple[str, bool]]:
    """Checks a best single swap that other advice goes against says so.

    A made-up deck was told to cut a spell for a land, beside a plan that cut
    two lands; another, beside "Try 29 lands instead of 31".
    """
    cuts_ramp = plan_row(0.3)
    cuts_ramp["details"]["plans"][0]["steps"] = [
        {"cut": {"what": "ramp", "kind": "rock"}, "add": "engine", "count": 2}
    ]
    by_lands = {
        lands: support.game_stats(spent) for lands, spent in LANDS_SPEND.items()
    }
    more_lands = sim_row(
        "land-sweep", {"lands": 34, "best": 37, "cost": 1, "by_lands": by_lands}
    )
    planned = swap_words(2.0, 0.3, cuts_ramp)
    lands = swap_words(2.0, 0.3, more_lands)
    return [
        (
            f"a plan that cuts what the swap adds is named: {planned}",
            "The plan cuts ramp instead" in planned,
        ),
        (
            f"so is a land count that adds what it cuts: {lands}",
            "your land count adds lands instead" in lands,
        ),
        ("with neither, nothing is", "instead" not in swap_words(2.0)),
        (
            "less mana later isn't minus more",
            "and 0.8 less by turn 12" in swap_words(2.0, -0.8),
        ),
    ]


def _ramp_clash() -> list[tuple[str, bool]]:
    """Checks a late commander and the ramp advice ask for the same.

    A made-up deck was told that cheap ramp gets its commander out sooner, and
    to look at its ramp first for room; another, beside a plan that cut four.
    """
    stats = support.game_stats(5.0)
    timed = sim_row(
        "bonus-01",
        bonus_01.Details(
            colors="",
            commander=4,
            costs=[4],
            tapped=0,
            turn=6.0,
            perfect_turn=6.0,
            by_turn={3: 0.0, 4: 0.2, 5: 0.4, 6: 0.6},
        ),
    )
    halved = sim_row(
        "ramp",
        ramp.Details(
            ramp=6,
            half=3,
            yours=stats,
            with_half=stats,
            sol_kept=True,
            pair=False,
        ),
    )
    cuts_ramp = plan_row(0.3)
    cuts_ramp["details"]["plans"][0]["steps"] = [
        {"cut": {"what": "ramp", "kind": "rock"}, "add": "engine", "count": 4}
    ]
    unplanned = {"bonus-01": timed, "ramp": halved}
    found = ramp.QUESTION.verdict_in(unplanned)
    late = bonus_01.QUESTION.verdict_in(unplanned | {"plan": cuts_ramp})
    # A made-up deck with a 10-mana commander left a lot of its mana unused.
    unused = plan_row(0.3)
    unused["details"]["plans"] = []
    unused["details"]["yours"] = stats | {
        "wasted_t1_t8": stats["wasted_t1_t8"] + 5
    }
    unused["details"]["standard"] = stats
    spare = bonus_01.QUESTION.verdict_in(unplanned | {"plan": unused})
    assert spare is not None
    # One with no ramp at all was told to play less.
    unused["details"]["no_ramp"] = True
    rampless = {"plan": unused}
    none_to_cut = bonus_01.QUESTION.verdict_in(unplanned | rampless)
    assert none_to_cut is not None
    unused_mana = your_deck.vital_signs(rampless)["wasted_t1_t8"].fix
    # Another was stuck on 2 lands, which cheap ramp helps.
    stuck = stats.copy()
    stuck["stuck_t4"] += 1
    whole = sim_row("your-deck", {"yours": stuck, "typical": stats})
    short = ramp.QUESTION.verdict_in({"ramp": halved, "your-deck": whole})
    assert short is not None
    assert found is not None
    assert late is not None
    return [
        (
            f"a late commander asks for ramp: {found['title']}",
            found["title"] == "Your deck could use more cheap ramp",
        ),
        (
            f"so does a deck short of lands: {short['title']}",
            short["title"] == found["title"],
        ),
        (
            f"a plan that cuts it is named: {late['text']}",
            "The plan still cuts 4 ramp cards" in late["text"],
        ),
        (
            f"so is a vital sign that asks for less: {spare['text']}",
            "More cheap ramp" in spare["text"]
            and "usually asks for less ramp instead" in spare["text"],
        ),
        (
            f"no deck without ramp is told to cut some: {unused_mana}",
            "fewer lands" in unused_mana
            and "less ramp" not in unused_mana + none_to_cut["text"],
        ),
    ]


def _land_clash() -> list[tuple[str, bool]]:
    """Checks land advice that goes against the plan says why.

    A deck of 34 lands was told to try 37, beside a plan that cut two.
    """
    by_lands = {
        lands: support.game_stats(spent) for lands, spent in LANDS_SPEND.items()
    }
    details = {"lands": 34, "best": 37, "cost": 1, "by_lands": by_lands}
    said = {}
    for add, cut in (("draw2", "land"), ("lands", "spell")):
        planned = plan_row(0.3)
        planned["details"]["plans"][0]["steps"] = [
            {"cut": {"what": cut, "cost": 3}, "add": add, "count": 2}
        ]
        rows = [planned, sim_row("land-sweep", details)]
        said[cut] = questions.QUESTIONS["land-sweep"].verdict_in(
            {row["folder"]: row for row in rows}
        )
    # The Ur-Dragon's was told to cut 2-mana spells for lands, beside a plan
    # that added four.
    cheaper = plan_row(0.3)
    cheaper["details"]["plans"][0]["steps"] = [
        {"cut": {"what": "spell", "cost": 7}, "add": "spell", "count": 4}
    ]
    spells = questions.QUESTIONS["land-sweep"].verdict_in(
        {
            "plan": cheaper,
            "land-sweep": sim_row("land-sweep", details | {"cost": 2}),
        }
    )
    assert spells is not None
    # Tiamat's was told to try 41 instead of 38, and that a plan with two fewer
    # works about as well.
    first = planned["details"]["plans"][0]
    fewer = first | {
        "steps": [{"cut": {"what": "land"}, "add": "draw2", "count": 2}]
    }
    planned["details"]["plans"] = [first, fewer]
    listed = questions.QUESTIONS["land-sweep"].verdict_in(
        {row["folder"]: row for row in rows}
    )
    assert listed is not None
    # A deck of 37 lands was told "don't go lower", beside a plan that cut two.
    enough = details | {"best": 34}
    rows = [plan_row(0.3), sim_row("land-sweep", enough)]
    works = questions.QUESTIONS["land-sweep"].verdict_in(
        {row["folder"]: row for row in rows}
    )
    assert works is not None
    return [
        (
            f"a plan that cuts lands is named: {works['text']}",
            "The plan cuts 2 lands to help another" in works["text"]
            and "Don't go lower" not in works["text"],
        ),
        (
            "a plan that cuts lands is named beside advice to add some",
            said["land"] is not None
            and said["land"]["title"].startswith("Try 37 lands")
            and "The plan cuts lands instead" in said["land"]["text"],
        ),
        (
            f"so is one that adds the spells it cuts: {spells['text']}",
            "The plan adds 2-mana spells instead" in spells["text"],
        ),
        (
            f"another plan listed that cuts some is too: {listed['text']}",
            "other changes listed under the plan cut lands" in listed["text"],
        ),
        (
            "one that adds them too isn't",
            said["spell"] is not None
            and "The plan" not in said["spell"]["text"],
        ),
    ]


def _new_question(played: list[sim_rows.Row]) -> list[tuple[str, bool]]:
    """Checks a question no page knows of still gets its place on each.

    That's what lets a new one be a file and a line in the list. The pages'
    own orders must only name questions there are.
    """
    asked: question.Question[dict[str, float]] = question.Question(
        folder="new-one",
        text="What's new?",
        topic="A new topic",
        shape=dict,
        ask=lambda run: question.Answer("played"),
        tables=lambda details: [
            sim_tables.Table(["", "Yours"], [["New number", "3"]])
        ],
        verdict=lambda details, margin, rows: advice.finding(
            advice.TRY, "Try the new thing", "It helps."
        ),
        about="the new thing",
        heading="A new heading",
        section=lambda details, found: ["<p>A new chart</p>"],
    )
    row = sim_row("new-one", {"number": 3.0})
    with mock.patch.dict(questions.QUESTIONS, {"new-one": asked}):
        found = found_with([*played, row])
        report = html_report.build(found)
        sims_page = Page(result_pages.sims_page(found)).text
        printed = text_report.sim_text(asked, found.by_folder)
    real = questions.QUESTIONS.values()
    return [
        (
            "a new question has a section, with its verdict and chart",
            "<h2>A new heading</h2></summary>" in report
            and 'id="verdict-new-one"' in report
            and "<p>A new chart</p>" in report,
        ),
        (
            "and a line in the findings, linked to it",
            'href="#verdict-new-one">A new heading' in report,
        ),
        (
            "and its topic, question and table on the sims page",
            sims_page.find("A new topic")
            < sims_page.find("the new-one question")
            < sims_page.find("Try the new thing")
            < sims_page.find("New number"),
        ),
        (
            "and its verdict and table in report.txt",
            "Try the new thing. It helps." in printed
            and "New number" in printed,
        ),
        (
            "the pages' own orders only name questions there are",
            questions.QUESTIONS.keys() >= set(result_pages.SHOWN_FIRST)
            and {each.folder for each in real if each.about}
            >= set(html_report.FINDINGS),
        ),
        (
            "what your lands cost you is in the section on lands",
            all(
                questions.QUESTIONS[folder].heading == "Lands"
                for folder in ("tapped", "bonus-04")
            ),
        ),
    ]


def _played_page(
    source: str, rows: list[sim_rows.Row]
) -> list[tuple[str, bool]]:
    """Checks a report of every sim: each section, chart and answer."""
    page = Page(source)
    meters = page.count("rect", "z-good")
    details = trade_offs.QUESTION.details_in(
        {row["folder"]: row for row in rows}
    )
    return [
        (f"the section {heading!r}", f">{heading}</h2>" in source)
        for heading in (
            "Room to play with",
            "Fast or big?",
            "Your deck",
            "How your games go",
            "Lands",
            "Your colors",
            "Your commander",
            "One-card swaps",
            "Your curve",
            "Ramp and card draw",
        )
    ] + [
        (f"a meter for each vital sign: {meters}", meters == len(health.SIGNS)),
        (
            "the page goes from the answer to why, what to do and the details",
            re.findall("<h2[^>]*>([^<]*)</h2>\n", source)
            == ["Why", "What to do next", "The details"],
        ),
        (
            "every detail is folded up",
            page.count("details", "topic")
            == source.count("<summary><h2>")
            == source.count("<h2") - 3,
        ),
        (
            "each vital sign says what its number counts",
            all(
                sign.says.split("{}")[0].strip() in page.text
                for sign in health.SIGNS
            ),
        ),
        (
            "the average cost is near the top, before the sims",
            0
            < source.find("mana</strong> on average")
            < source.index('id="health"'),
        ),
        (
            "the empty hand's meter links to why",
            source.count('<a href="#budget">Why?</a>') == 1,
        ),
        (
            "each way to push the deck says what it gives up",
            source.count("<strong>Worse:</strong>")
            == source.count("<strong>Better:</strong>")
            == len(details["ways"] if details else []),
        ),
        (
            "every line chart has a table of its numbers",
            _tables_after_lines(source),
        ),
    ]
