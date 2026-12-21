"""Turns the sims' numbers into plain-language verdicts for report.html.

Each sim's row (run_sims.SimRun.add_row) carries the numbers behind its
answer in row["details"]. One function per sim reads them and says, in
words a new player can follow, what they mean for this deck and whether
anything is worth changing. A difference counts only when it's bigger than
its margin of error (or, for a single run with no margin, than a small
amount); otherwise the verdict is "too close to call".

Typical use:

    for finding in advice.findings(rows, profile):
        print(finding["status"], finding["title"], finding["text"])
"""

from collections.abc import Callable
from typing import Any, TypedDict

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
# Running out of cards: an empty hand by turn 8 in more games than the
# benchmark deck by this much is worth a look.
MORE_EMPTY = 0.05
# Turns sooner the commander must come out for the ramp verdict to say so.
SOONER = 0.05
# Your commander on curve: cast by the turn its cost says in at least this
# share of games looks good.
ON_CURVE = 0.6
# A commander costing more than the sim tracks is late when its average
# turn is this much past its cost.
LATE_TURNS = 0.5
COLOR_NAMES = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}


class Finding(TypedDict):
    """One verdict: a status, a short title and the explanation."""

    status: str
    title: str
    text: str


Rows = dict[str, dict[str, Any]]


def is_clear(difference: float, margin: object, small: float) -> bool:
    """Says whether a difference is real and big enough to matter.

    Args:
        difference: The difference measured.
        margin: Its 95% margin of error, or "" with no margin.
        small: The smallest difference worth acting on.
    """
    if abs(difference) < small:
        return False
    if isinstance(margin, (int, float)) and not isinstance(margin, bool):
        return abs(difference) > margin
    return True


def _number(value: float) -> str:
    """Formats a key number with no "-0.00"."""
    text = f"{value:.2f}"
    return "0.00" if text == "-0.00" else text


def how_sure(row: dict[str, Any]) -> str:
    """Returns a sentence on how sure a row's key number is."""
    value, margin = row.get("value"), row.get("margin")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return ""
    # The page calls the sims' "typical deck" the benchmark deck.
    label = str(row.get("value_label") or "the key number").replace(
        "typical deck", "benchmark deck"
    )
    if isinstance(margin, (int, float)) and not isinstance(margin, bool):
        games = row.get("games")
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


def _finding(status: str, title: str, text: str) -> Finding:
    """Returns a Finding."""
    return {"status": status, "title": title, "text": text}


def _mana(value: float) -> str:
    """Formats mana spent, like 26.3."""
    return f"{value:.1f}"


def _your_deck(row: dict[str, Any], rows: Rows) -> Finding:
    """How much your deck gets done next to the benchmark deck."""
    yours, typical = row["details"]["yours"], row["details"]["typical"]
    difference = yours["spent_t1_t8"] - typical["spent_t1_t8"]
    spent = (
        f"{_mana(yours['spent_t1_t8'])} mana on spells in your first 8 "
        f"turns, next to {_mana(typical['spent_t1_t8'])} for the benchmark deck"
    )
    commander = (
        f" Your commander comes down on turn {yours['cmdr_turn']:.1f} on "
        f"average (benchmark: {typical['cmdr_turn']:.1f})."
    )
    if not is_clear(difference, row.get("margin"), SMALL_MANA):
        return _finding(
            GOOD,
            "Your deck keeps pace with the benchmark deck",
            f"It spends {spent}: about the same.{commander}",
        )
    if difference > 0:
        return _finding(
            GOOD,
            "Your deck gets more done early than the benchmark deck",
            f"It spends {spent}.{commander}",
        )
    return _finding(
        LOOK,
        "Your deck gets less done early than the benchmark deck",
        f"It spends {spent}. A spell counts its cost, so a deck of cheaper "
        "spells spends less even when it casts as many: if your hand often "
        "runs out (see the empty-hand chart), more card draw helps; if "
        "not, the lands, ramp and swap results below show what does."
        f"{commander}",
    )


def _land_sweep(row: dict[str, Any], rows: Rows) -> Finding:
    """Whether a few more or fewer lands would help."""
    details = row["details"]
    lands, best, cost = details["lands"], details["best"], details["cost"]
    by_lands = details["by_lands"]
    gain = by_lands[best]["spent_t1_t8"] - by_lands[lands]["spent_t1_t8"]
    if best == lands or not is_clear(gain, row.get("margin"), SMALL_MANA):
        return _finding(
            GOOD,
            f"Your land count ({lands}) looks right",
            "Playing up to 3 lands more or fewer barely changes how much "
            "you get to cast in your first 8 turns.",
        )
    change = best - lands
    swap = (
        f"cut {change} of your {cost}-mana spells for {change} more "
        f"land{'s' if change > 1 else ''}"
        if change > 0
        else f"cut {-change} land{'s' if change < -1 else ''} for "
        f"{-change} more {cost}-mana spell{'s' if change < -1 else ''}"
    )
    return _finding(
        TRY,
        f"Try {best} lands instead of {lands}",
        f"That is, {swap}. You'd spend {gain:.1f} more mana on spells by "
        f"turn 8 ({_mana(by_lands[best]['spent_t1_t8'])} instead of "
        f"{_mana(by_lands[lands]['spent_t1_t8'])}).",
    )


def _best_change(row: dict[str, Any], rows: Rows) -> Finding:
    """The one card swap that helps most, if any clearly does."""
    swaps = row["details"]["swaps"]
    smallest = row["details"]["smallest_gain"]
    best = swaps[0] if swaps else None
    if (
        best is None
        or best["t8"] < smallest
        or not is_clear(best["t8"], row.get("margin"), SMALL_MANA)
    ):
        return _finding(
            GOOD,
            "No single card swap clearly helps",
            f"Of the {len(swaps)} one-card swaps tried (a land, mana rock, "
            "mana creature, land ramp or card draw in, a land or a spell "
            "out), none spends clearly more mana by turn 8. Your mix of "
            "lands, ramp and draw is balanced.",
        )
    return _finding(
        TRY,
        f"Best single swap: {best['swap']}",
        f"It spends {best['t8']:.1f} more mana on spells by turn 8 and "
        f"{best['t12']:.1f} more by turn 12. Picking the best of "
        f"{len(swaps)} swaps adds a little luck, so treat a small gain as "
        "a hint.",
    )


def _ramp(row: dict[str, Any], rows: Rows) -> Finding:
    """What your ramp is worth, next to half as much."""
    details = row["details"]
    count, yours, half = details["ramp"], details["yours"], details["with_half"]
    if not count:
        return _finding(
            LOOK,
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
        if sooner >= SOONER
        else "don't bring your commander out any sooner"
    )
    text = (
        f"Next to half as many ({details['half']}), your {count} ramp cards "
        f"mean {abs(gain):.1f} {more} mana spent on spells by turn 8, and "
        f"{commander}."
    )
    clear = is_clear(gain, row.get("margin"), SMALL_MANA)
    if clear and gain > 0:
        return _finding(GOOD, "Your ramp pulls its weight", text)
    if clear:
        return _finding(
            LOOK,
            "You may have more ramp than your deck can use",
            text + " Each ramp card takes the place of a spell, and the "
            "extra mana only helps if you have spells to spend it on. "
            "Trying a few of your ramp cards as card draw or spells may "
            "help, more so with a cheap commander.",
        )
    return _finding(
        LOOK,
        "Your ramp makes little difference",
        text + " Cheaper ramp (1-2 mana) usually helps more.",
    )


def _card_draw(row: dict[str, Any], rows: Rows) -> Finding:
    """How often you run out of cards, with and without your draw."""
    details = row["details"]
    with_draw, no_draw = details["with_draw"], details["no_draw"]
    saved = no_draw["empty_t8"] - with_draw["empty_t8"]
    text = (
        f"Your {details['draw']} draw cards keep your hand from running "
        f"out by turn 8 in {saved * 100:.0f} more games out of 100 than "
        "with none."
    )
    whole = rows.get("your-deck", {}).get("details", {})
    yours, typical = whole.get("yours"), whole.get("typical")
    if yours and typical:
        text = (
            f"Your hand is empty by turn 8 in {yours['empty_t8']:.0%} of "
            f"games (the benchmark deck: {typical['empty_t8']:.0%}). " + text
        )
        if yours["empty_t8"] > typical["empty_t8"] + MORE_EMPTY:
            return _finding(
                LOOK,
                "You run out of cards more than the benchmark deck",
                text + " More card draw, or a few more spells in place of "
                "lands or ramp, keeps your hand full.",
            )
    return _finding(GOOD, "Your card draw keeps your hand going", text)


def _tapped(row: dict[str, Any], rows: Rows) -> Finding | None:
    """What your tapped lands cost early on."""
    details = row["details"]
    if not details:
        return None
    cost = (
        details["all_untapped"]["spent_t1_t6"]
        - details["with_tapped"]["spent_t1_t6"]
    )
    text = (
        f"Your {details['tapped']} lands that enter tapped cost you "
        f"{cost:.1f} mana over your first 6 turns, next to the same deck "
        "with all lands untapped."
    )
    if is_clear(cost, row.get("margin"), SMALL_MANA):
        return _finding(
            LOOK,
            "Your tapped lands slow you down a little",
            text + " Swapping a few for lands that enter untapped helps.",
        )
    return _finding(GOOD, "Your tapped lands barely matter", text)


def _commander(row: dict[str, Any], rows: Rows) -> Finding:
    """When your commander comes down."""
    details = row["details"]
    cost, by_turn = details["commander"], details["by_turn"]
    text = (
        f"Your {cost}-mana commander comes down on turn "
        f"{details['turn']:.1f} on average"
    )
    # The sim tracks a few turns (3 to 6); a cheaper commander is judged by
    # the first of them, a pricier one by its average turn.
    turn = min((turn for turn in by_turn if turn >= cost), default=None)
    if turn is None:
        late = details["turn"] > cost + LATE_TURNS
        if late:
            return _finding(
                LOOK,
                "Your commander often comes down late",
                text + f", later than turn {cost}. More ramp gets it out "
                "sooner.",
            )
        return _finding(
            GOOD, "Your commander usually comes down on time", text + "."
        )
    on_time = by_turn[turn]
    text += f", and by turn {turn} in {on_time:.0%} of games."
    if on_time >= ON_CURVE:
        return _finding(GOOD, "Your commander usually comes down on time", text)
    return _finding(
        LOOK,
        "Your commander often comes down late",
        text + " More cheap ramp gets it out sooner.",
    )


HAND_NAMES = {
    "two-land-hand": "2 lands and a mana rock",
    "slow-hand": "3 lands and nothing to cast before turn 4",
    "solring": "1 land and Sol Ring",
    "five-lands": "5 lands and 2 spells",
    "missing-color": "3 lands of one color, none of your other",
}


def hand_name(folder: str, row: dict[str, Any]) -> str:
    """Names a hand sim's opening hand in words."""
    if folder == "missing-color" and row["details"]:
        main = COLOR_NAMES.get(row["details"]["main"], "one color")
        missing = " or ".join(
            COLOR_NAMES.get(color, color) for color in row["details"]["missing"]
        )
        return f"3 {main} lands, no {missing}"
    return HAND_NAMES[folder]


def keep_or_mulligan(row: dict[str, Any]) -> str:
    """Returns "Keep", "Mulligan" or "Either" for a hand sim's row."""
    details = row["details"]
    difference = details["keep"] - details["mulligan"]
    if not is_clear(difference, row.get("margin"), SMALL_MANA):
        return "Either"
    return "Keep" if difference > 0 else "Mulligan"


def _hand(folder: str) -> Callable[[dict[str, Any], Rows], Finding]:
    """Returns the verdict function for one hand sim."""

    def verdict(row: dict[str, Any], rows: Rows) -> Finding:
        details = row["details"]
        call = keep_or_mulligan(row)
        name = hand_name(folder, row)
        numbers = (
            f"Keeping it, you spend {_mana(details['keep'])} mana by turn 8; "
            f"after a mulligan, {_mana(details['mulligan'])}."
        )
        if call == "Either":
            return _finding(CLOSE, f"{name}: keep or mulligan", numbers)
        return _finding(GOOD, f"{name}: {call.lower()}", numbers)

    return verdict


VERDICTS: dict[str, Callable[[dict[str, Any], Rows], Finding | None]] = {
    "your-deck": _your_deck,
    "land-sweep": _land_sweep,
    "best-change": _best_change,
    "ramp": _ramp,
    "card-draw": _card_draw,
    "tapped": _tapped,
    "bonus-01": _commander,
    **{folder: _hand(folder) for folder in HAND_NAMES},
}


def verdict(folder: str, rows: Rows) -> Finding | None:
    """Returns one sim's verdict, or None if it has none or didn't run."""
    row = rows.get(folder)
    function = VERDICTS.get(folder)
    if row is None or function is None or not row.get("details"):
        return None
    return function(row, rows)


def findings(rows: Rows, folders: list[str]) -> list[Finding]:
    """Returns the verdicts for the "What to try" list, most useful first.

    Args:
        rows: The sims' rows by folder.
        folders: The sims to include, in their report order.
    """
    found = [
        finding
        for finding in (verdict(folder, rows) for folder in folders)
        if finding is not None
    ]
    return sorted(found, key=lambda item: STATUS_ORDER.index(item["status"]))
