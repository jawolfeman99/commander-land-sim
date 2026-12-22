"""two-land-hand: two lands and a rock, keep or mulligan?

The two-land hand video's question. Its sim is an early one: all your ramp
counts as 2-mana rocks, and there's no commander.
"""

from modules import classify, hands, question, sim_run


def _ask(run: sim_run.SimRun) -> question.Answer[hands.StuckHandDetails]:
    """Keeps two lands and a rock, or mulligans it."""
    deck = run.deck
    sim = run.load("two-land-hand", "twoland")
    result = sim.hand_test(
        lands=2,
        rocks=1,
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


def _needs_ramp(deck: classify.Profile) -> str:
    """Says why the hand can't be dealt: it has a mana rock."""
    if deck["ramp"]:
        return ""
    return "the hand needs a mana rock and your deck has no ramp"


QUESTION = hands.hand_question(
    folder="two-land-hand",
    text="Two lands and a rock: keep or mulligan?",
    hand=(2, 5),
    name=lambda details: "2 lands and a mana rock",
    shape=hands.StuckHandDetails,
    ask=_ask,
    tables=hands.stuck_tables,
    needs=_needs_ramp,
)
