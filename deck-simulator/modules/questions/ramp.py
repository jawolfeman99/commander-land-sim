"""ramp: is your ramp right for your commander?

The ramp video's question: your deck plays next to the same deck with half
its ramp, more of its other spells in their place. The value is how much more
mana it spends by turn 8 with all of it.
"""

from typing import TypedDict

from modules import (
    advice,
    classify,
    deck_results,
    question,
    sim_rows,
    sim_run,
    sim_tables,
)


class Details(TypedDict):
    """Your ramp next to half as much.

    Attributes:
        ramp: Your ramp cards.
        half: How many the other deck plays.
        yours: How your deck plays.
        with_half: How it plays with half.
    """

    ramp: int
    half: int
    yours: sim_rows.GameStats
    with_half: sim_rows.GameStats


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its ramp, and with half of it."""
    deck = run.deck
    sim = run.load("ramp", "ramp")
    ramp = run.ramp_counts(sim)
    settings = {
        "lands": deck["lands"],
        "draw": deck["draw"],
        "commander": deck["commander"],
        "games": run.games,
        "random_search": True,
        "curve": run.spell_curve,
        "cmdr_ability": run.cmdr_ability,
    }
    yours = sim.deck_test(ramp=ramp, **settings)
    half = sim.deck_test(
        ramp={kind: count // 2 for kind, count in ramp.items()}, **settings
    )
    return question.Answer(
        f"{deck['ramp']} ramp: commander turn {yours['cmdr_turn']:.2f}, 5 "
        f"mana on T4 {yours['p_5_mana_t4']:.0%}, mana spent T1-8 "
        f"{yours['spent_t1_t8']:.1f}, T1-10 {yours['spent_t1_t10']:.1f}. Half "
        f"the ramp: {half['cmdr_turn']:.2f}, {half['p_5_mana_t4']:.0%}, "
        f"{half['spent_t1_t8']:.1f}, {half['spent_t1_t10']:.1f}",
        value=yours["spent_t1_t8"] - half["spent_t1_t8"],
        value_label="mana spent T1-8, your ramp minus half of it",
        details=Details(
            ramp=deck["ramp"],
            half=sum(count // 2 for count in ramp.values()),
            yours=sim_rows.game_stats(yours),
            with_half=sim_rows.game_stats(half),
        ),
        question=f"Is {deck['ramp']} ramp right for "
        + (
            f"commanders costing {classify.costs_text(deck)}?"
            if classify.is_pair(deck)
            else f"a {deck['commander']}-mana commander?"
        ),
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """What your ramp is worth, next to half as much."""
    del rows
    count, yours, half = details["ramp"], details["yours"], details["with_half"]
    if not count:
        return advice.finding(
            advice.LOOK,
            "You have no ramp",
            "Ramp (Sol Ring, mana rocks, mana creatures, Rampant Growth) "
            "gives you extra mana early. Most Commander decks play 8-10 "
            "pieces.",
        )
    gain = yours["spent_t1_t8"] - half["spent_t1_t8"]
    sooner = half["cmdr_turn"] - yours["cmdr_turn"]
    more = "more" if gain >= 0 else "less"
    commander = (
        f"bring your commander out {sooner:.1f} turns sooner"
        if sooner >= advice.SOONER
        else "don't bring your commander out any sooner"
    )
    text = (
        f"Next to half as many ({details['half']}), your {count} ramp cards "
        f"mean {abs(gain):.1f} {more} mana spent on spells by turn 8, and "
        f"{commander}."
    )
    clear = advice.is_clear(gain, margin, advice.SMALL_MANA)
    if clear and gain > 0:
        return advice.finding(advice.GOOD, "Your ramp pulls its weight", text)
    if clear:
        return advice.finding(
            advice.LOOK,
            "You may have more ramp than your deck can use",
            text + " Each ramp card takes the place of a spell, and the "
            "extra mana only helps if you have spells to spend it on. "
            "Trying a few of your ramp cards as card draw or spells may "
            "help, more so with a cheap commander.",
        )
    return advice.finding(
        advice.LOOK,
        "Your ramp makes little difference",
        text + " Cheaper ramp (1-2 mana) usually helps more.",
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your ramp next to half of it."""
    return [
        sim_tables.compare(
            [f"Your {details['ramp']} ramp", f"Only {details['half']}"],
            [details["yours"], details["with_half"]],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """Warns that this may be off, if the sims miss what a commander does."""
    del details
    if not found.missed:
        return []
    return [
        '<p class="note">Your commander does things the sims don\'t '
        'play (see <a href="#checks">Card checks</a>), so this may '
        "be off too.</p>"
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
