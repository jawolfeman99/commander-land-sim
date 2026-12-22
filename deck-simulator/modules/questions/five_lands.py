"""five-lands: five lands and two spells, keep?

The five-land hand video's question.
"""

from modules import hands, question, sim_run


def _ask(run: sim_run.SimRun) -> question.Answer[hands.HandDetails]:
    """Keeps five lands and two random spells, or mulligans them."""
    sim = run.load("five-lands", "fivelands")
    return hands.spent_answer(sim.hand_test(lands=5, **run.mix_settings()))


QUESTION = hands.hand_question(
    folder="five-lands",
    text="Five lands and two spells: keep?",
    hand=(5, 2),
    name=lambda details: "5 lands and 2 spells",
    shape=hands.HandDetails,
    ask=_ask,
    tables=hands.hand_tables,
)
