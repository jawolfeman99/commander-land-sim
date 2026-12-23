"""What every verdict is made of: a status, a title and plain words.

Each question's own file reads its numbers and says, in words a new player
can follow, what they mean for this deck and whether anything is worth
changing. This is what those verdicts share. A difference counts only when
it's bigger than its margin of error and big enough to matter (half a mana,
say); otherwise it's no difference.

Typical use:

    if advice.is_clear(gain, margin, advice.SMALL_MANA):
        return advice.finding(advice.TRY, "Try 38 lands", "You'd spend ...")
"""

from typing import TypedDict

from modules import health, sim_rows

# A finding's status, best news first in the page's colors: something to
# try, something worth a look, something that looks good, too close to call.
TRY, LOOK, GOOD, CLOSE = "try", "look", "good", "close"
# Status: (icon, word), so a status is never told by color alone.
STATUS_LABELS = {
    TRY: ("\u2192", "Try this"),
    LOOK: ("!", "Worth a look"),
    GOOD: ("\u2713", "Looks good"),
    CLOSE: ("\u2248", "Too close to call"),
}
# The order findings are listed in.
STATUS_ORDER = [TRY, LOOK, GOOD, CLOSE]
# The smallest difference in mana spent worth acting on: half a mana over
# 8 turns. Smaller ones are treated as no difference, however sure.
SMALL_MANA = 0.5
# Turns sooner the commander must come out for a verdict to say so.
SOONER = 0.05
# Turns sooner that are worth having, even if you spend no more mana: as late
# as a commander can be and still be healthy.
SMALL_TURNS = health.sign_for("cmdr_turn").healthy


class Finding(TypedDict):
    """One verdict: a status, a short title and the explanation."""

    status: str
    title: str
    text: str


# A row's margin of error, or "" with none.
Margin = float | str


def finding(status: str, title: str, text: str) -> Finding:
    """Returns a Finding."""
    return {"status": status, "title": title, "text": text}


def is_clear(difference: float, margin: Margin, small: float) -> bool:
    """Says whether a difference is real and big enough to matter.

    Args:
        difference: The difference measured.
        margin: Its 95% margin of error, or "" with no margin.
        small: The smallest difference worth acting on.
    """
    if abs(difference) < small:
        return False
    if isinstance(margin, str):
        return True
    return abs(difference) > margin


def mana(value: float) -> str:
    """Formats mana spent, like 26.3."""
    return f"{value:.1f}"


def _number(value: float) -> str:
    """Formats a key number with no "-0.00"."""
    text = f"{value:.2f}"
    return "0.00" if text == "-0.00" else text


def how_sure(row: sim_rows.Row) -> str:
    """Returns a sentence on how sure a row's key number is."""
    value, margin = row["value"], row["margin"]
    if isinstance(value, str):
        return ""
    # The page calls the sims' "typical deck" the benchmark deck.
    label = (row["value_label"] or "the key number").replace(
        "typical deck", "benchmark deck"
    )
    if not isinstance(margin, str):
        games = row["games"]
        played = f" over {games:,} games" if isinstance(games, int) else ""
        return (
            f"How sure: {label} came out {_number(value)}{played}, give or "
            f"take {margin:.2f}, so the real number is very likely between "
            f"{_number(value - margin)} and {_number(value + margin)}."
        )
    return (
        f"How sure: {label} came out {_number(value)} in a single run, "
        "with no margin of error (play in batches to get one)."
    )
