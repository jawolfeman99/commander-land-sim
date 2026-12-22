"""slow-hand: three lands and nothing to cast before turn 4, keep?

The slow hand video's question: three lands with a 4, 5, 6 and 7-mana spell.
"""

from modules import hands, question, sim_run


def _ask(run: sim_run.SimRun) -> question.Answer[hands.HandDetails]:
    """Keeps three lands and four pricey spells, or mulligans them."""
    sim = run.load("slow-hand", "slowhand")
    hand = [sim.parse_card(cost) for cost in ("4", "5", "6", "7")]
    result = sim.hand_test(
        lands=3, cards=hand, random_search=True, **run.mix_settings()
    )
    return hands.spent_answer(result)


QUESTION = hands.hand_question(
    folder="slow-hand",
    text="Three lands and nothing to cast before turn 4: keep?",
    hand=(3, 4),
    name=lambda details: "3 lands and nothing to cast before turn 4",
    shape=hands.HandDetails,
    ask=_ask,
    tables=hands.hand_tables,
)
