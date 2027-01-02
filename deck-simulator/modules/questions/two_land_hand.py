"""two-land-hand: two lands and a rock, keep or mulligan?

The two-land hand video's question. Its sim is an early one: all your ramp
counts as 2-mana rocks, and there's no commander.
"""

from modules import classify, deckfile, hands, question, sim_run

# The hand: its lands, its mana rock and its other spells.
LANDS, ROCKS, SPELLS = 2, 1, 4


def _ask(run: sim_run.SimRun) -> question.Answer[hands.StuckHandDetails]:
    """Keeps two lands and a rock, or mulligans it."""
    deck = run.deck
    sim = run.load("two-land-hand", "twoland")
    result = sim.hand_test(
        lands=LANDS,
        rocks=ROCKS,
        deck_lands=deck["lands"],
        deck_rocks=deck["ramp"],
        deck_draw=deck["draw"],
        games=run.games,
    )
    keep, mulligan = result["keep"], result["mulligan"]
    return question.Answer(
        f"keep: mana spent T1-8 {keep['mana_spent_t1_t8']:.1f}, stuck on 2 "
        f"lands T4 {keep['p_stuck_on_2_t4']:.0%}; mulligan: "
        f"{mulligan['mana_spent_t1_t8']:.1f}, "
        f"{mulligan['p_stuck_on_2_t4']:.0%}",
        value=keep["mana_spent_t1_t8"] - mulligan["mana_spent_t1_t8"],
        value_label=hands.VALUE_LABEL,
        details=hands.StuckHandDetails(
            keep=keep["mana_spent_t1_t8"],
            mulligan=mulligan["mana_spent_t1_t8"],
            stuck_t4=(keep["p_stuck_on_2_t4"], mulligan["p_stuck_on_2_t4"]),
        ),
    )


def _needs_cards(deck: classify.Profile) -> str:
    """Says why the hand can't be dealt: too little ramp, or too much."""
    if deck["ramp"] < ROCKS:
        return "the hand needs a mana rock and your deck has no ramp"
    # The sim fills its library with these, however many the deck lists.
    spells = deckfile.SIM_LIBRARY - deck["lands"] - deck["ramp"] - deck["draw"]
    if spells < SPELLS:
        return (
            f"the hand needs {SPELLS} spells that aren't ramp or draw and "
            f"your deck has {spells}"
        )
    return ""


QUESTION = hands.hand_question(
    folder="two-land-hand",
    text="Two lands and a rock: keep or mulligan?",
    hand=(LANDS, ROCKS + SPELLS),
    name=lambda details: "2 lands and a mana rock",
    shape=hands.StuckHandDetails,
    ask=_ask,
    tables=hands.stuck_tables,
    needs=_needs_cards,
)
