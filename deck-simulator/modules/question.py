"""What a question is made of: a Question, and the Answer it gives.

Every question the sims answer about a deck has a file of its own in
questions/, with all there is to it: the numbers it saves (its details), the
games it plays to get them, its verdict in plain words, its tables and its
part of the report. The Question at the end of the file ties those together,
and the list in questions/__init__.py puts it in every check and on every
page.

A new question starts as a file like this one, named after its folder:

    class Details(TypedDict):
        tapped: float
        untapped: float

    def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
        sim = run.load("my-video", "mysim")
        settings = run.deck_settings()
        tapped = sim.deck_test(tapped=4, **settings)["spent_t1_t8"]
        untapped = sim.deck_test(tapped=0, **settings)["spent_t1_t8"]
        return question.Answer(
            f"mana spent T1-8 {tapped:.1f} vs {untapped:.1f}",
            value=tapped - untapped,
            value_label="mana spent T1-8, 4 tapped lands minus none",
            details=Details(tapped=tapped, untapped=untapped),
        )

    def _tables(details: Details) -> list[sim_tables.Table]:
        ...

    QUESTION = question.Question(
        folder="my-video",
        text="What do 4 tapped lands cost?",
        topic="Lands and colors",
        shape=Details,
        ask=_ask,
        tables=_tables,
    )

That's enough for the screen, report.txt, sims.csv, sims.json and the sims
page. A verdict and a section add it to the report's own page.
"""

import dataclasses
from collections.abc import Callable
from typing import Generic, TypeVar, cast

from modules import (
    advice,
    classify,
    deck_results,
    sim_rows,
    sim_run,
    sim_tables,
)

# A question's details: the class of its numbers.
D = TypeVar("D")


@dataclasses.dataclass(frozen=True)
class Answer(Generic[D]):
    """What a question found out about a deck.

    Attributes:
        text: The answer on one line, in words and numbers.
        value: The one number the answer turns on, or "" with none. Its
            margin of error is worked out from the batches.
        value_label: What value measures, in words.
        details: The numbers behind the answer, for the verdict, the tables
            and the charts; None if there was nothing to measure.
        question: What was asked of this deck, with its own numbers in it;
            "" for the question's own words.
    """

    text: str
    value: float | str = ""
    value_label: str = ""
    details: D | None = None
    question: str = ""


@dataclasses.dataclass(frozen=True, kw_only=True)
class Question(Generic[D]):
    """One question the sims answer about a deck.

    Attributes:
        folder: Its name in the results and for --sims: the video's folder,
            or a name of its own for the questions about your deck as it is
            ("your-deck"). Its file is named after it: your_deck.py.
        text: What it asks. An answer may ask it with the deck's own numbers
            instead (Answer.question).
        topic: The heading it's under on the sims page.
        shape: The class of its details, which sims.json is read back by.
        ask: Plays the deck and answers. It must make the same calls into
            its sim whatever their results are (see sim_run).
        tables: Lays its details out as tables. A section that has a table
            of the same numbers shows this one.
        verdict: Says in plain words what its details mean for the deck, and
            whether anything is worth changing; None if it gives no advice.
            It gets the details, the value's margin of error and every row
            so far, for one that compares with another question's.
        about: What that verdict is about, as the report's "Findings by
            topic" names it ("land count"); "" leaves it out of there.
        heading: The report's section it's in, which questions can share
            ("Ramp and card draw"); "" if it isn't in one, or html_report
            puts it on the page by hand.
        title: Its own title under a heading it shares ("Card draw").
        section: Draws what comes after its verdict there; None for the
            verdict alone.
        counts: Says what its numbers count or leave out, where another
            question's differ, so two that disagree are explained on every
            page and in report.txt; "" when there's nothing to say.
        shows_value: Whether its value says something to a reader, so the
            tables end with it.
        percent: Whether its value is a chance, shown as a percentage.
        hand: The sample hand it deals: (lands, other cards) it takes from
            the deck. None if it plays whole games.
        hand_name: Names that hand ("1 land and Sol Ring").
        needs: Says why it can't play a deck, or "" if it can, past what
            cannot_run checks for every question.
    """

    folder: str
    text: str
    topic: str
    shape: type[D]
    ask: Callable[[sim_run.SimRun], Answer[D]]
    tables: Callable[[D], list[sim_tables.Table]]
    verdict: (
        Callable[[D, advice.Margin, sim_rows.Rows], advice.Finding] | None
    ) = None
    about: str = ""
    heading: str = ""
    title: str = ""
    section: Callable[[D, deck_results.DeckResults], list[str]] | None = None
    counts: Callable[[D, sim_rows.Rows], str] | None = None
    shows_value: bool = True
    percent: bool = False
    hand: tuple[int, int] | None = None
    hand_name: Callable[[D], str] | None = None
    needs: Callable[[classify.Profile], str] | None = None

    @property
    def anchor(self) -> str:
        """The id of its verdict's box in the report, to link to."""
        return f"verdict-{self.folder}"

    def cannot_run(self, deck: classify.Profile) -> str:
        """Says why this question can't be asked of a deck, or ""."""
        lands, spells = deck["lands"], deck["cards"] - deck["lands"]
        if not lands:
            # Maze of Ith is a land, but not one the sims count.
            return "your deck has no lands that make mana"
        if not spells:
            return "your deck is all lands"
        if self.hand:
            hand_lands, hand_spells = self.hand
            if lands < hand_lands:
                return (
                    f"the hand needs {hand_lands} lands and your deck has "
                    f"{lands}"
                )
            if spells < hand_spells:
                return (
                    f"the hand needs {hand_spells} nonland cards and your "
                    f"deck has {spells}"
                )
        return self.needs(deck) if self.needs else ""

    def details_in(self, rows: sim_rows.Rows) -> D | None:
        """Returns its details, or None if it wasn't answered.

        Args:
            rows: The sims' rows by folder.
        """
        row = rows.get(self.folder)
        # Its own row holds its own class: check.py rows checks it.
        return cast(D, row["details"]) if row and row["details"] else None

    def verdict_in(self, rows: sim_rows.Rows) -> advice.Finding | None:
        """Returns its verdict, or None if it has none or wasn't answered."""
        details = self.details_in(rows)
        if details is None or self.verdict is None:
            return None
        return self.verdict(details, rows[self.folder]["margin"], rows)

    def counts_in(self, rows: sim_rows.Rows) -> str:
        """Says what its numbers count, or "" (see counts)."""
        details = self.details_in(rows)
        if details is None or self.counts is None:
            return ""
        return self.counts(details, rows)

    def tables_in(self, rows: sim_rows.Rows) -> list[sim_tables.Table]:
        """Returns its tables, or [] if it wasn't answered."""
        details = self.details_in(rows)
        if details is None:
            return []
        return [table for table in self.tables(details) if table.lines]

    def key_number_in(self, rows: sim_rows.Rows) -> sim_tables.KeyNumber | None:
        """Returns the number its answer turns on and how sure it is, if any."""
        row = rows.get(self.folder)
        return sim_tables.key_number(row, self.percent) if row else None

    def note_in(self, rows: sim_rows.Rows) -> str:
        """Says that number under the tables, or "" if it's no use there."""
        key = self.key_number_in(rows) if self.shows_value else None
        return key.note() if key else ""
