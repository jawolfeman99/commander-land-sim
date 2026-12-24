"""bonus-04: do your land-fetching lands thin the deck enough to matter?

The deck thinning video's question: your deck plays next to the same deck with
no fetches. Each one takes a land out of your library, so you draw a little
more often into spells. The value is how many more spells you draw by turn 8.
"""

from typing import TypedDict

from modules import deck_results, question, sim_run, sim_tables, wording


class Details(TypedDict):
    """Spells drawn by turn 8, with your fetch lands and without."""

    fetches: int
    with_fetches: float
    no_fetches: float


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its fetches, and with none."""
    deck = run.deck
    if not deck["fetches"]:
        return question.Answer(
            "you have no lands that fetch a land: nothing to measure"
        )
    sim = run.load("bonus-04-deck-thinning", "thin")
    settings = run.deck_settings() | {
        "ramp": run.ramp_counts(sim),
        "draw": deck["draw"],
    }
    # This video's sim always searches at random, so it doesn't ask.
    del settings["random_search"]
    with_fetches = sim.deck_test(
        fetches=min(deck["fetches"], deck["lands"]), **settings
    )
    no_fetches = sim.deck_test(fetches=0, **settings)
    return question.Answer(
        f"spells drawn T1-8 {with_fetches['spell_draws_t1_t8']:.2f} vs "
        f"{no_fetches['spell_draws_t1_t8']:.2f} without them",
        value=with_fetches["spell_draws_t1_t8"]
        - no_fetches["spell_draws_t1_t8"],
        value_label="spells drawn T1-8, with your fetch lands minus without",
        details=Details(
            fetches=deck["fetches"],
            with_fetches=with_fetches["spell_draws_t1_t8"],
            no_fetches=no_fetches["spell_draws_t1_t8"],
        ),
        question=f"{wording.verb(deck['fetches'], 'do').title()} your "
        f"{wording.plural(deck['fetches'], 'land-fetching land')} thin the "
        "deck enough to matter?",
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Spells drawn with your fetch lands and without."""
    return [
        sim_tables.Table(
            ["", f"With your {details['fetches']}", "Without them"],
            [
                [
                    "Spells drawn, turns 1-8",
                    f"{details['with_fetches']:.2f}",
                    f"{details['no_fetches']:.2f}",
                ]
            ],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """What thinning is worth, in words."""
    del found
    count = details["fetches"]
    return [
        f"<p>Your {wording.plural(count, 'land')} that "
        f"{wording.verb(count, 'fetch')} another land "
        f"{wording.verb(count, 'take')} a land out of your library, so you "
        "draw a little more often into spells: "
        f"{details['with_fetches']:.2f} spells drawn in your first 8 turns, "
        f"next to {details['no_fetches']:.2f} without. That's tiny; play "
        "fetch lands for their colors, not the thinning.</p>",
    ]


QUESTION = question.Question(
    folder="bonus-04",
    text="Do your land-fetching lands thin the deck enough to matter?",
    topic="Lands and colors",
    shape=Details,
    ask=_ask,
    tables=_tables,
    heading="Ramp and card draw",
    title="Fetch lands",
    section=_section,
)
