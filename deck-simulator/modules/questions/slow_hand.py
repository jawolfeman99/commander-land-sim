"""slow-hand: three lands and nothing to cast before turn 4, keep?

The slow hand video's question: three lands with a 4, 5, 6 and 7-mana spell.
"""

from modules import classify, hands, question, sim_run

# What the hand's four spells cost, as in the video.
SPELLS = (4, 5, 6, 7)


def _ask(run: sim_run.SimRun) -> question.Answer[hands.HandDetails]:
    """Keeps three lands and four pricey spells, or mulligans them."""
    sim = run.load("slow-hand", "slowhand")
    hand = [sim.parse_card(str(cost)) for cost in SPELLS]
    result = sim.hand_test(
        lands=3, cards=hand, random_search=True, **run.mix_settings()
    )
    return hands.spent_answer(result)


def _needs_pricey_spells(deck: classify.Profile) -> str:
    """Says why the hand can't be dealt: its spells all cost 4 or more."""
    pricey = sum(
        count for cost, count in deck["curve"].items() if cost >= min(SPELLS)
    )
    if pricey >= len(SPELLS):
        return ""
    return (
        f"the hand needs {len(SPELLS)} spells that cost {min(SPELLS)} or more "
        f"and your deck has {pricey}"
    )


QUESTION = hands.hand_question(
    folder="slow-hand",
    text="Three lands and nothing to cast before turn 4: keep?",
    hand=(3, len(SPELLS)),
    name=lambda details: "3 lands and nothing to cast before turn 4",
    shape=hands.HandDetails,
    ask=_ask,
    tables=hands.hand_tables,
    needs=_needs_pricey_spells,
)
