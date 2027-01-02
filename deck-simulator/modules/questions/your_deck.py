"""your-deck: how does your whole deck play, next to a typical one?

Your deck plays as it is, and the videos' typical deck (the report's benchmark
deck) plays the same shuffles with your commander. The value is how much more
mana yours spends by turn 8.

The report draws three parts from these numbers: "How your games go", "Fast or
big?" (your mana budget, from mana_budget.py) and what the benchmark deck is.
"""

import html
from typing import TypedDict

from modules import (
    advice,
    charts,
    classify,
    deck_results,
    health,
    mana_budget,
    page_shell,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import plan, trade_offs


class Details(TypedDict):
    """Your whole deck next to the typical one.

    Attributes:
        yours: How your deck plays.
        typical: How the typical deck plays.
        typical_deck: What the typical deck is made of.
        causes: What makes yours faster or bigger (mana_budget.causes).
        pair: Whether your deck has two commanders; the turn is then the one
            both are out by. Results saved before October 2026 don't say.
    """

    yours: sim_rows.GameStats
    typical: sim_rows.GameStats
    typical_deck: whole_deck.TypicalDeck
    causes: list[str]
    pair: bool


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck and the typical one."""
    sim = run.load("curve", "curve")
    yours = whole_deck.play(run, sim)
    typical = whole_deck.play_typical(run, sim)
    stats: list[tuple[str, sim_rows.StatKey, str]] = [
        ("commander on turn", "cmdr_turn", "{:.2f}"),
        ("T2-4 with nothing cast", "idle_t2_t4", "{:.1%}"),
        ("on 2 lands T4", "stuck_t4", "{:.0%}"),
        ("missed land drops T1-6", "missed_t1_t6", "{:.2f}"),
        ("mana spent T1-8", "spent_t1_t8", "{:.1f}"),
        ("T1-12", "spent_t1_t12", "{:.1f}"),
        ("mana unused T1-8", "wasted_t1_t8", "{:.1f}"),
        ("empty hand T8", "empty_t8", "{:.0%}"),
        ("mulligans", "mulls", "{:.2f}"),
    ]
    deck = whole_deck.TYPICAL
    return question.Answer(
        "yours / typical: "
        + "; ".join(
            f"{label} {spec.format(yours[key])} / {spec.format(typical[key])}"
            for label, key, spec in stats
        ),
        value=yours["spent_t1_t8"] - typical["spent_t1_t8"],
        value_label="mana spent T1-8, your deck minus the typical deck",
        details=Details(
            yours=yours,
            typical=typical,
            typical_deck=deck,
            causes=mana_budget.causes(
                run.deck, deck, mana_budget.lean(yours, typical)
            ),
            pair=classify.is_pair(run.deck),
        ),
        question=f"Your whole deck, next to the videos' typical deck "
        f"({deck['lands']} lands, {deck['ramp']} ramp, {deck['draw']} draw)",
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """How much your deck gets done next to the benchmark deck."""
    del rows
    yours, typical = details["yours"], details["typical"]
    difference = yours["spent_t1_t8"] - typical["spent_t1_t8"]
    spent = (
        f"{advice.mana(yours['spent_t1_t8'])} mana on spells in your first 8 "
        f"turns, next to {advice.mana(typical['spent_t1_t8'])} for the "
        "benchmark deck"
    )
    turn = (
        f"{yours['cmdr_turn']:.1f} on average (benchmark: "
        f"{typical['cmdr_turn']:.1f})."
    )
    comes = wording.your_commander(
        details.get("pair", False),
        f"comes down on turn {turn}",
        f"are out by turn {turn}",
    )
    commander = f" {comes[0].upper()}{comes[1:]}"
    if not advice.is_clear(difference, margin, advice.SMALL_MANA):
        return advice.finding(
            advice.GOOD,
            "Your deck keeps pace with the benchmark deck",
            f"It spends {spent}: about the same.{commander}",
        )
    if difference > 0:
        return advice.finding(
            advice.GOOD,
            "Your deck gets more done early than the benchmark deck",
            f"It spends {spent}.{commander}",
        )
    return advice.finding(
        advice.LOOK,
        "Your deck gets less done early than the benchmark deck",
        f"It spends {spent}. {_why_less(details)}{commander}",
    )


def _why_less(details: Details) -> str:
    """Says why a deck spends less mana early, and where help is looked for.

    The results it points to may all say that nothing helps much, so it doesn't
    promise that they will.

    A big deck waits for its mana; a fast one has less to spend it on, with
    its cheap spells or its many lands.
    """
    yours, typical = details["yours"], details["typical"]
    lean = mana_budget.lean(yours, typical)
    if lean in ("big", "bit big"):
        words = (
            "Your cards ask for a lot of mana: by turn "
            f"{mana_budget.TURN} you've had enough to pay for "
            f"{mana_budget.covered(yours):.0%} of what they cost (the "
            f"benchmark deck: {mana_budget.covered(typical):.0%}), so you "
            "wait longer to cast them. "
        )
        late, theirs = yours["spent_t1_t12"], typical["spent_t1_t12"]
        if late - theirs >= advice.SMALL_MANA:
            words += (
                "Later on you pull ahead, with "
                f"{advice.mana(late)} mana spent by turn 12 to its "
                f"{advice.mana(theirs)}. "
            )
        return words + (
            "The lands, ramp and swap results test what speeds it up."
        )
    words = ""
    if details["causes"]:
        words = (
            f"It has {wording.join_words(details['causes'])}, which leaves "
            "you less to spend your mana on. "
        )
    elif lean in mana_budget.FASTER:
        # Nothing about the deck stands out, but what follows needs a reason.
        words = (
            f"By turn {mana_budget.TURN} you've had enough mana to pay for "
            f"{mana_budget.covered(yours):.0%} of what your cards cost (the "
            f"benchmark deck: {mana_budget.covered(typical):.0%}), so you "
            "have less to spend it on. "
        )
    if mana_budget.runs_out_more(yours, typical):
        return (
            f"{words}{mana_budget.hand_words(yours, typical)} More card draw "
            "helps, and the lands, ramp and swap results test what else "
            "does."
        )
    return f"{words}The lands, ramp and swap results test what helps."


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your deck next to the benchmark deck, and your mana budget."""
    return [
        sim_tables.compare(
            ["Your deck", "Benchmark deck"],
            [details["yours"], details["typical"]],
        ),
        mana_budget.table(details["yours"], details["typical"]),
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """How a game goes, turn by turn, next to the benchmark deck."""
    del found
    yours, typical = details["yours"], details["typical"]
    turns = sim_rows.TURN_LABELS
    spent_yours, spent_typical = (
        yours["spent_by_turn"],
        typical["spent_by_turn"],
    )
    empty_yours, empty_typical = (
        yours["empty_by_turn"],
        typical["empty_by_turn"],
    )
    return [
        "<h3>Total mana spent on spells, turn by turn</h3>",
        charts.lines(
            "Total mana spent on spells by each turn",
            turns,
            [("Your deck", spent_yours), ("Benchmark deck", spent_typical)],
            charts.ONE_PLACE,
            y_label="Mana spent so far",
            caption="Turn",
            tick_fmt=charts.WHOLE,
        ),
        '<p class="note">Each point is all the mana you\'ve spent on '
        "spells from turn 1 up to that turn. Higher is better: you got "
        "more done.</p>",
        "<h3>Chance your hand is empty</h3>",
        charts.lines(
            "Chance your hand is empty, by turn",
            turns,
            [("Your deck", empty_yours), ("Benchmark deck", empty_typical)],
            charts.PERCENT,
            y_label="% of games, empty hand",
            caption="Turn",
            top=max(*empty_yours, *empty_typical, 0.1),
        ),
        '<p class="note">Lower is better: an empty hand means nothing '
        "left to cast but what you draw.</p>",
        charts.number_table(
            sim_tables.Table(
                [
                    "Turn",
                    "Mana spent: yours",
                    "benchmark",
                    "Empty hand: yours",
                    "benchmark",
                ],
                [
                    [
                        turn,
                        f"{spent_yours[index]:.1f}",
                        f"{spent_typical[index]:.1f}",
                        f"{empty_yours[index]:.0%}",
                        f"{empty_typical[index]:.0%}",
                    ]
                    for index, turn in enumerate(turns)
                ],
            )
        ),
    ]


def vital_signs(
    rows: sim_rows.Rows, changed: sim_rows.GameStats | None = None
) -> dict[health.SignKey, health.Comparison]:
    """Returns your deck's vital signs, or none if it wasn't played whole.

    The top of the report and every topic that touches on one read it here,
    so they can't say different things about it. The plan plays the same
    games, so its numbers do when it's asked on its own.

    Args:
        rows: Each sim's row.
        changed: How your deck plays after a change, for its signs then.
    """
    played = _played(rows)
    if not played:
        return {}
    yours, benchmark = played
    signs = health.compare(
        [changed or yours], benchmark, plan.planned(rows), plan.missing(rows)
    )
    return {seen.sign.key: seen for seen in signs}


def _played(
    rows: sim_rows.Rows,
) -> tuple[sim_rows.GameStats, sim_rows.GameStats] | None:
    """Returns how your deck and the benchmark deck play, if they did."""
    whole = QUESTION.details_in(rows)
    if whole:
        return whole["yours"], whole["typical"]
    planned = plan.QUESTION.details_in(rows)
    if planned:
        return planned["yours"], planned["standard"]
    return None


def gives_up(rows: sim_rows.Rows, changed: sim_rows.GameStats) -> str:
    """Says what a change to your deck makes worse, or "".

    Args:
        rows: Each sim's row; nothing to say if your deck wasn't played whole.
        changed: How the changed deck plays.
    """
    played = _played(rows)
    if not played:
        return ""
    yours, benchmark = played
    worse = trade_offs.trade_words(yours, changed, benchmark)[1]
    return f" What you'd give up: {'; '.join(worse)}." if worse else ""


def budget_section(found: deck_results.DeckResults) -> list[str]:
    """Returns "Fast or big?": your mana budget, and which way it leans."""
    details = QUESTION.details_in(found.by_folder)
    if not details:
        return []
    yours, benchmark = details["yours"], details["typical"]
    turn = mana_budget.TURN
    need = yours["need_by_turn"][turn - 1]
    had = yours["had_by_turn"][turn - 1]
    side = mana_budget.lean(yours, benchmark)
    leaders = "commanders" if classify.is_pair(found.profile) else "commander"
    parts = [
        "<p>A deck slows down in one of two ways: it runs out of cards, or "
        "it runs out of mana. Your <strong>mana budget</strong> shows which. "
        f"It adds up what every card you've drawn costs, plus your {leaders}, "
        "and compares that with all the mana you've had.</p>",
        f"<p><strong>{mana_budget.LEAN_WORDS[side]}.</strong> By turn {turn} "
        f"your cards need {need:.0f} mana and you've had {had:.0f}, which "
        f"covers {mana_budget.covered(yours):.0%} of it. The benchmark deck's "
        f"mana covers {mana_budget.covered(benchmark):.0%}. "
        f"{mana_budget.hand_words(yours, benchmark)}</p>",
    ]
    if details["causes"]:
        parts.append(
            f"<p>What makes it "
            f"{'fast' if side in mana_budget.FASTER else 'big'}, next to the "
            f"benchmark deck: "
            f"{html.escape(wording.join_words(details['causes']))}.</p>"
        )
    if found.undersold:
        parts.append(
            f"<p>{html.escape(found.undersold)} So in real games you can pay "
            "for more of your cards than this shows.</p>"
        )
    if found.profile.get("commander_sink"):
        parts.append(
            "<p>Your commander can use mana your cards don't need. "
            "The sims don't play that, so in real games you're better off "
            "than this shows.</p>"
        )
    trades = trade_offs.QUESTION.details_in(found.by_folder)
    decks = [
        ("Your deck", mana_budget.covered(yours)),
        ("Benchmark deck", mana_budget.covered(benchmark)),
        *(
            (
                f"With {trade_offs.WAY_NAMES[trade['way']].lower()}",
                mana_budget.covered(trade["result"]),
            )
            for trade in (trades["ways"] if trades else [])
        ),
    ]
    spells, setup, unused = mana_budget.spending(yours)
    parts += [
        charts.dots(
            f"How much of your cards' cost you can pay by turn {turn}",
            decks,
            charts.PERCENT,
            ("Big: runs out of mana", "Fast: runs out of cards"),
            mana_budget.SPAN,
        ),
        '<p class="note">How much of your cards\' cost you can pay by turn '
        f"{turn}. Neither end is better: a fast deck gets going early, then "
        "runs out of things to do; a big one has more to do late, but waits "
        "for the mana. Fast means cheap to cast here, not attacking early, "
        "which the sims can't see."
        + (
            " The last rows swap a few of your cards, as in "
            '<a href="#room">Room to play with</a>.'
            if trades
            else ""
        )
        + "</p>",
        "<h3>What your cards need, and the mana you've had</h3>",
        charts.lines(
            "Mana your cards need and mana you've had, by turn",
            sim_rows.TURN_LABELS,
            [
                ("Your cards need", yours["need_by_turn"]),
                ("Mana you've had", yours["had_by_turn"]),
            ],
            charts.WHOLE,
            y_label="Mana so far",
            caption="Turn",
        ),
        f"<p>Of your {had:.0f} mana by turn {turn}, {spells} went to "
        f"spells and your {leaders}, {setup} to ramp and card draw, and "
        f"{unused} went unused. {_catch_up_words(yours)}</p>",
        '<p class="note">Mana you don\'t spend is gone at the end of the '
        "turn, so a hand can run out well before the lines meet. Mana from "
        "rocks, mana creatures and your commander counts; one-time mana "
        "(Treasure, Dark Ritual) doesn't, since the sims don't play it.</p>",
        charts.number_table(mana_budget.table(yours, benchmark)),
    ]
    return [page_shell.topic("Fast or big?", parts, "budget")]


def _catch_up_words(yours: sim_rows.GameStats) -> str:
    """Says when your mana catches up with your cards."""
    turn = mana_budget.caught_up(yours)
    if turn is None:
        return (
            f"Even by turn {sim_rows.TURNS} your cards usually need more "
            "mana than you've had, so you'll have something left to cast."
        )
    return (
        f"By turn {turn} you've usually had enough to pay for every card "
        "you've drawn. After that, you mostly cast what you draw each turn."
    )


def benchmark_section(found: deck_results.DeckResults) -> list[str]:
    """Returns the part that says what the benchmark deck is and why."""
    details = QUESTION.details_in(found.by_folder)
    if not details:
        return []
    deck = details["typical_deck"]
    parts = [
        "<p>A number like \u201c28 mana spent by turn "
        "8\u201d means little on its own: is that good? To tell, the sims "
        "play a second deck right next to yours and compare. That second "
        "deck is the benchmark deck:</p><ul>"
        f"<li><strong>A plain, balanced deck:</strong> {deck['lands']} "
        f"lands, {deck['ramp']} ramp cards, {deck['draw']} card draw "
        "spells, and other spells costing about what most decks' do. It's "
        "close to the usual advice for a first Commander deck, and it's "
        "the deck the videos used.</li>"
        "<li><strong>With your commander:</strong> same cost, same "
        "ability, so the commander isn't what's different.</li>"
        "<li><strong>Same luck:</strong> it plays the exact same shuffles "
        "as your deck, so any gap comes from how the decks are built, not "
        "from lucky draws.</li>"
        "<li><strong>Same for everyone:</strong> it doesn't change with "
        "your cards, so it's a fixed yardstick. It isn't the best possible "
        "deck, or an average of real decks.</li></ul>"
        "<p>Beating the benchmark means your deck gets more done in the "
        "first turns; falling behind is a hint to look at the advice. "
        "Some decks fall behind on purpose (a deck of cheap spells "
        "spends less mana but casts as many), so read the verdicts, not "
        "just the numbers.</p>"
    ]
    return [page_shell.topic("What is the benchmark deck?", parts, "benchmark")]


QUESTION = question.Question(
    folder="your-deck",
    text="Your whole deck, next to the videos' typical deck",
    topic="Your whole deck",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    heading="How your games go",
    section=_section,
)
