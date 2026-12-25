"""ramp: is your ramp right for your commander?

The ramp video's question: your deck plays next to the same deck with half
its ramp, more of its other spells in their place. The half that's left keeps
the Sol Ring, which nobody cuts first: without it, most of what your ramp
seemed to be worth would be that one card. The value is how much more mana your
deck spends by turn 8 with all of it. The video's sim only knows its typical
card draw and no tapped lands, so your deck plays on the curve engine, as it
does everywhere else.
"""

from typing import Any, TypedDict

from modules import (
    advice,
    cardsort,
    classify,
    deck_results,
    health,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import plan, your_deck


class Details(TypedDict):
    """Your ramp next to half as much.

    Attributes:
        ramp: Your ramp cards.
        half: How many the other deck plays.
        yours: How your deck plays.
        with_half: How it plays with half.
        sol_kept: Whether that half has the Sol Ring.
        pair: Whether your deck has two commanders; the turn is then the one
            both are out by. Results saved before October 2026 don't say.
    """

    ramp: int
    half: int
    yours: sim_rows.GameStats
    with_half: sim_rows.GameStats
    sol_kept: bool
    pair: bool


def halved(ramp: dict[Any, int], sol: Any) -> dict[Any, int]:
    """Returns half of a deck's ramp: its Sol Ring, then a share of the rest.

    Args:
        ramp: The deck's ramp, {the engine's kind: count}.
        sol: The engine's kind for Sol Ring.
    """
    half = sum(ramp.values()) // 2
    kept = min(ramp[sol], half)
    rest = {kind: count for kind, count in ramp.items() if kind != sol}
    return {sol: kept} | classify.share_out(rest, half - kept)


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its ramp, and with half of it."""
    deck = run.deck
    sim = run.load("curve", "curve")
    half_ramp = halved(run.ramp_counts(sim), sim.SOL)
    yours = whole_deck.play(run, sim)
    half = whole_deck.play(run, sim, {"ramp": half_ramp})
    return question.Answer(
        f"{deck['ramp']} ramp: commander turn {yours['cmdr_turn']:.2f}, mana "
        f"spent T1-8 {yours['spent_t1_t8']:.1f}, T1-10 "
        f"{yours['spent_t1_t10']:.1f}. Half the ramp: "
        f"{half['cmdr_turn']:.2f}, {half['spent_t1_t8']:.1f}, "
        f"{half['spent_t1_t10']:.1f}",
        # Half of none is none, so there's nothing to compare.
        value=yours["spent_t1_t8"] - half["spent_t1_t8"]
        if deck["ramp"]
        else "",
        value_label="mana spent T1-8, your ramp minus half of it",
        details=Details(
            ramp=deck["ramp"],
            half=sum(half_ramp.values()),
            yours=yours,
            with_half=half,
            sol_kept=half_ramp[sim.SOL] > 0,
            pair=classify.is_pair(deck),
        ),
        question=f"Is {deck['ramp']} ramp right for "
        + (
            f"commanders costing {classify.costs_text(deck)}?"
            if classify.is_pair(deck)
            else f"a {deck['commander']}-mana commander?"
        ),
    )


def _needs_more(rows: sim_rows.Rows) -> bool:
    """Tells whether the rest of the report asks for more ramp.

    The plan does if it adds some, and so does a commander that comes down
    late, unless the plan cuts ramp all the same.
    """
    best = plan.recommended(rows)
    steps = best["steps"] if best else []
    if any(step["add"] in cardsort.RAMP for step in steps):
        return True
    timing = your_deck.vital_signs(rows).get("cmdr_turn")
    cuts_ramp = any(step["cut"]["what"] == "ramp" for step in steps)
    return bool(timing and timing.off) and not cuts_ramp


def _planned(rows: sim_rows.Rows) -> str:
    """Says that the plan cuts ramp all the same, or ""."""
    best = plan.recommended(rows)
    cut = sum(
        step["count"]
        for step in (best["steps"] if best else [])
        if step["cut"]["what"] == "ramp"
    )
    if not cut:
        return ""
    return (
        f" The plan still cuts {wording.plural(cut, 'ramp card')}, to help "
        "another vital sign."
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """What your ramp is worth, next to half as much.

    It never says to cut ramp when the rest of the report asks for more.
    """
    count, yours, half = details["ramp"], details["yours"], details["with_half"]
    if not count:
        return advice.finding(
            advice.LOOK,
            "You have no ramp",
            "Ramp (Sol Ring, mana rocks and the like) gives you extra mana "
            "early. Most Commander decks play 8-10 pieces.",
        )
    gain = yours["spent_t1_t8"] - half["spent_t1_t8"]
    sooner = half["cmdr_turn"] - yours["cmdr_turn"]
    # Half of one card is none.
    left = "none"
    if details["half"]:
        kept = ", Sol Ring included" if details["sol_kept"] else ""
        left = f"half as many ({details['half']}{kept})"
    amount = f"{abs(gain):.1f}"
    more = "more" if gain >= 0 else "less"
    mana = "about as much" if amount == "0.0" else f"{amount} {more}"
    pair = details.get("pair", False)
    turns = f"{sooner:.1f} turns sooner"
    commander = (
        wording.your_commander(pair, f"comes out {turns}", f"are out {turns}")
        if sooner >= advice.SOONER
        else wording.your_commander(
            pair, "doesn't come out any sooner", "are out no sooner"
        )
    )
    text = (
        f"With your {wording.plural(count, 'ramp card')} instead of {left}, "
        f"you spend {mana} mana on spells by turn 8, and {commander}."
    )
    clear = advice.is_clear(gain, margin, advice.SMALL_MANA)
    if clear and gain > 0:
        return advice.finding(
            advice.GOOD, "Your ramp pulls its weight", text + _planned(rows)
        )
    if not clear and sooner >= advice.SMALL_TURNS:
        return advice.finding(
            advice.GOOD,
            f"Your ramp gets your commander{'s' if pair else ''} out sooner",
            text + _planned(rows),
        )
    if _needs_more(rows):
        return advice.finding(
            advice.LOOK,
            "Your deck could use more cheap ramp",
            f"{text} Your deck gets going slowly, though, and "
            f"{health.sign_for('cmdr_turn').fix} is what usually helps, so "
            "add some rather than cut any.",
        )
    if clear:
        return advice.finding(
            advice.LOOK,
            "You may have more ramp than your deck can use",
            text + " Each ramp card takes the place of a spell, and the "
            "extra mana only helps if you have spells to spend it on. "
            "Playing card draw or spells instead of some of it may help, more "
            "so with a cheap commander.",
        )
    return advice.finding(
        advice.LOOK,
        "Your ramp makes little difference",
        text + " If you want room for something else, look at your ramp first.",
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your ramp next to half of it."""
    return [
        sim_tables.compare(
            [
                f"Your {details['ramp']} ramp",
                f"Only {details['half'] or 'none'}",
            ],
            [details["yours"], details["with_half"]],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """Warns that this may be off, if the sims miss what a commander does.

    Having no ramp is a fact, whatever the commander does.
    """
    if not found.missed or not details["ramp"]:
        return []
    return [
        f'<p class="note">This may be off too: {deck_results.INEXACT} '
        '(see <a href="#checks">Card checks</a>).</p>'
    ]


QUESTION = question.Question(
    folder="ramp",
    text="Is your ramp right for your commander?",
    topic="Ramp and card draw",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="ramp",
    heading="Ramp and card draw",
    title="Ramp",
    section=_section,
)
