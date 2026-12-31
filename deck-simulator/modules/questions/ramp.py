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
from modules.questions import (
    best_change,
    bonus_01,
    land_sweep,
    plan,
    your_deck,
)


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


# Why ramp can make a deck spend less mana.
TAKES_A_SPELL = (
    " Each ramp card takes the place of a spell, and the extra mana only helps "
    "if you have spells to spend it on."
)


def _wants_speed(rows: sim_rows.Rows) -> bool:
    """Tells whether your commander is late, or one ramp card would help."""
    signs = your_deck.vital_signs(rows)
    return (
        ("cmdr_turn" in signs and _calls_for_ramp(signs["cmdr_turn"]))
        or bonus_01.comes_late(rows)
        or best_change.advised(rows)["ramp"] > 0
    )


def _calls_for_ramp(seen: health.Comparison) -> bool:
    """Tells whether more ramp would help a vital sign."""
    return any(remedy.undone_by({"ramp": -1}) for remedy in seen.remedies)


def _needs_more(rows: sim_rows.Rows) -> bool:
    """Tells whether the rest of the report asks for more ramp.

    The plan does if it adds some, and so do the best single swap, a commander
    that comes down late and a vital sign that ramp helps, unless the plan cuts
    ramp all the same.
    """
    planned = plan.planned(rows)["ramp"]
    if planned:
        return planned > 0
    signs = your_deck.vital_signs(rows).values()
    return _wants_speed(rows) or any(map(_calls_for_ramp, signs))


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """What your ramp is worth, next to half as much.

    It never says to cut ramp when the rest of the report asks for more. Nor
    does it ask for more when the games show it leaves you less to cast, unless
    the plan adds some: Muldrotha's deck of 1- and 2-mana cards ran out of them
    in 84 games out of 100, and was told to add ramp. When ramp makes little
    difference and the plan passed it over, only a late commander or a tested
    swap asks for more: Codie's deck was short of lands, and each ramp card
    tried left it with less mana spent.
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
    shown = advice.mana_gap(yours["spent_t1_t8"], half["spent_t1_t8"])
    more = "more" if shown > 0 else "less"
    mana = f"{advice.mana(abs(shown))} {more}" if shown else "about as much"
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
            advice.GOOD,
            "Your ramp pulls its weight",
            text + plan.cuts_ramp(rows),
        )
    if not clear and sooner >= advice.SMALL_TURNS:
        return advice.finding(
            advice.GOOD,
            f"Your ramp gets your commander{'s' if pair else ''} out sooner",
            text + plan.cuts_ramp(rows),
        )
    extra, words = health.spare_change(half, yours)
    if extra > 0:
        return advice.finding(
            advice.GOOD,
            "Your ramp pays for your commander's ability",
            f"{text} It more often gives you {words}.",
        )
    needs_more = _needs_more(rows)
    # The plan is played with more ramp too, and picks what helps most.
    passed_over = plan.QUESTION.folder in rows and not _wants_speed(rows)
    if (
        needs_more
        and plan.planned(rows)["ramp"] <= 0
        and (clear or passed_over)
    ):
        if sooner >= advice.SMALL_TURNS:
            return advice.finding(
                advice.LOOK,
                f"Your ramp is there for your commander{'s' if pair else ''}",
                f"{text}{TAKES_A_SPELL} So keep what you have, and look "
                "elsewhere for what slows you down.",
            )
        return advice.finding(
            advice.LOOK,
            "Ramp isn't what your deck is short of",
            f"{text}{TAKES_A_SPELL} Your deck gets going slowly for another "
            "reason.",
        )
    if needs_more:
        return advice.finding(
            advice.LOOK,
            "Your deck could use more cheap ramp",
            f"{text} Your deck gets going slowly, though, and "
            f"{health.sign_for('cmdr_turn').fix} is what usually helps, so "
            "add some rather than cut any."
            # The best swap can add ramp to a deck that leaves mana unused.
            + plan.other_way(rows, {"ramp": 1}, "how fast your deck starts"),
        )
    if clear:
        return advice.finding(
            advice.LOOK,
            "You may have more ramp than your deck can use",
            f"{text}{TAKES_A_SPELL} Playing card draw or spells instead of "
            "some of it may help, more so with a cheap commander.",
        )
    # A deck told to play more lands isn't one to cut mana from.
    short_of_lands = land_sweep.advised(rows)["lands"] > 0
    return advice.finding(
        advice.LOOK,
        "Your ramp makes little difference",
        f"{text} It's more lands that help your deck."
        if short_of_lands
        else f"{text} If you want room for something else, look at your ramp "
        "first.",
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
