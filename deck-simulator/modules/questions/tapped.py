"""tapped: what do your tapped lands cost?

The tapped lands video's question: your deck plays next to the same deck with
every land untapped. The value is the mana your tapped lands cost over the
first 6 turns. The video's sim only knows its typical mix of ramp and draw, so
your deck plays on the curve engine, as it does everywhere else.
"""

from typing import TypedDict

from modules import (
    advice,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import plan


class Details(TypedDict):
    """Your tapped lands (how many) next to all untapped."""

    tapped: int
    with_tapped: sim_rows.GameStats
    all_untapped: sim_rows.GameStats


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its tapped lands, and with none."""
    deck = run.deck
    if not deck["tapped"]:
        return question.Answer(
            "none of your lands enter tapped: nothing to measure"
        )
    sim = run.load("curve", "curve")
    with_tapped = whole_deck.play(run, sim)
    all_untapped = whole_deck.play(run, sim, {"tapped": 0})
    return question.Answer(
        f"mana spent T1-6 {with_tapped['spent_t1_t6']:.1f} vs "
        f"{all_untapped['spent_t1_t6']:.1f} all untapped; commander turn "
        f"{with_tapped['cmdr_turn']:.2f} vs {all_untapped['cmdr_turn']:.2f}",
        value=with_tapped["spent_t1_t6"] - all_untapped["spent_t1_t6"],
        value_label="mana spent T1-6, your lands minus all untapped",
        details=Details(
            tapped=deck["tapped"],
            with_tapped=with_tapped,
            all_untapped=all_untapped,
        ),
        question=f"What {wording.verb(deck['tapped'], 'do')} your "
        f"{wording.plural(deck['tapped'], 'tapped land')} cost?",
    )


def _planned(rows: sim_rows.Rows) -> str:
    """Says that the plan swaps tapped lands that cost little, or ""."""
    best = plan.recommended(rows)
    swapped = sum(
        step["count"]
        for step in (best["steps"] if best else [])
        if step["cut"]["what"] == "tapped"
    )
    if not swapped:
        return ""
    return (
        f" The plan still swaps {wording.count_word(swapped)} of them: it goes "
        "by your vital signs, and this by the mana you spend."
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """What your tapped lands cost early on."""
    cost = (
        details["all_untapped"]["spent_t1_t6"]
        - details["with_tapped"]["spent_t1_t6"]
    )
    count = details["tapped"]
    text = (
        f"Your {wording.plural(count, 'land')} that "
        f"{wording.verb(count, 'enter')} tapped {wording.verb(count, 'cost')} "
        "you "
        f"{cost:.1f} mana over your first 6 turns, next to the same deck "
        "with all lands untapped."
    )
    if advice.is_clear(cost, margin, advice.SMALL_MANA):
        return advice.finding(
            advice.LOOK,
            "Your tapped lands slow you down a little",
            text + " Swapping a few for lands that enter untapped helps.",
        )
    return advice.finding(
        advice.GOOD, "Your tapped lands barely matter", text + _planned(rows)
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your tapped lands next to none."""
    return [
        sim_tables.compare(
            [f"Your {details['tapped']} tapped lands", "All untapped"],
            [details["with_tapped"], details["all_untapped"]],
        )
    ]


QUESTION = question.Question(
    folder="tapped",
    text="What do your tapped lands cost?",
    topic="Lands and colors",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="tapped lands",
    heading="Ramp and card draw",
    title="Tapped lands",
)
