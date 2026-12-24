"""solring: one land and Sol Ring, keep?

The Sol Ring hand video's question: one land, Sol Ring and five other cards,
with the colored mana your spells ask for.
"""

from modules import classify, hands, question, sim_run


def _ask(run: sim_run.SimRun) -> question.Answer[hands.StuckHandDetails]:
    """Keeps one land and Sol Ring, or mulligans it."""
    sim = run.load("solring", "solring")
    result = sim.hand_test(
        lands=1,
        colors=True,
        pips=run.deck["pips"],
        random_search=True,
        **run.mix_settings(),
    )
    keep, mulligan = result["keep"], result["mulligan"]
    return question.Answer(
        f"keep: spent T1-8 {keep['spent_t1_t8']:.1f}, stuck T4 "
        f"{keep['stuck_t4']:.0%}; mulligan: {mulligan['spent_t1_t8']:.1f}, "
        f"{mulligan['stuck_t4']:.0%}",
        value=keep["spent_t1_t8"] - mulligan["spent_t1_t8"],
        value_label=hands.VALUE_LABEL,
        details=hands.StuckHandDetails(
            keep=keep["spent_t1_t8"],
            mulligan=mulligan["spent_t1_t8"],
            stuck_t4=(keep["stuck_t4"], mulligan["stuck_t4"]),
        ),
    )


def _needs_sol_ring(deck: classify.Profile) -> str:
    """Says why the hand can't be dealt: it has a Sol Ring."""
    if deck["sol"]:
        return ""
    return "the hand needs a Sol Ring and your deck has none"


QUESTION = hands.hand_question(
    folder="solring",
    text="One land and Sol Ring: keep?",
    hand=(1, 6),
    name=lambda details: "1 land and Sol Ring",
    shape=hands.StuckHandDetails,
    ask=_ask,
    tables=hands.stuck_tables,
    needs=_needs_sol_ring,
)
