"""Turns the sims' numbers into plain-language verdicts for report.html.

Each sim's row carries the numbers behind its answer (sim_rows.Details).
One function per sim reads them and says, in
words a new player can follow, what they mean for this deck and whether
anything is worth changing. A difference counts only when it's bigger than
its margin of error (or, for a single run with no margin, than a small
amount); otherwise the verdict is "too close to call".

Typical use:

    for finding in advice.findings(rows, profile):
        print(finding["status"], finding["title"], finding["text"])
"""

from collections.abc import Callable
from typing import TypedDict

from modules import sim_rows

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
# Less mana than this shows as 0.0.
SMALLEST_SHOWN = 0.05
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
# Lands of the wrong color costing this much mana by turn 8 make better lands
# the thing to try. In the colors video, two colors lose 0.9 on basics and one
# Command Tower; three lose 2.3, or 1.0 with 12 lands that make two colors.
FIX_LANDS = 1.0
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


# A row's margin of error, or "" with none.
Margin = float | str


# Reads every sim's details (its own are there) and its margin of error.
Verdict = Callable[[sim_rows.AllDetails, Margin], Finding]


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


def _finding(status: str, title: str, text: str) -> Finding:
    """Returns a Finding."""
    return {"status": status, "title": title, "text": text}


def _mana(value: float) -> str:
    """Formats mana spent, like 26.3."""
    return f"{value:.1f}"


def _your_deck(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """How much your deck gets done next to the benchmark deck."""
    whole = details["your-deck"]
    yours, typical = whole["yours"], whole["typical"]
    difference = yours["spent_t1_t8"] - typical["spent_t1_t8"]
    spent = (
        f"{_mana(yours['spent_t1_t8'])} mana on spells in your first 8 "
        f"turns, next to {_mana(typical['spent_t1_t8'])} for the benchmark deck"
    )
    commander = (
        f" Your commander comes down on turn {yours['cmdr_turn']:.1f} on "
        f"average (benchmark: {typical['cmdr_turn']:.1f})."
    )
    if not is_clear(difference, margin, SMALL_MANA):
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


def _land_sweep(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """Whether a few more or fewer lands would help."""
    sweep = details["land-sweep"]
    lands, best, cost = sweep["lands"], sweep["best"], sweep["cost"]
    by_lands = sweep["by_lands"]
    gain = by_lands[best]["spent_t1_t8"] - by_lands[lands]["spent_t1_t8"]
    if best == lands or not is_clear(gain, margin, SMALL_MANA):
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


def _best_change(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """The one card swap that helps most, if any clearly does."""
    swaps = details["best-change"]["swaps"]
    smallest = details["best-change"]["smallest_gain"]
    best = swaps[0] if swaps else None
    if (
        best is None
        or best["t8"] < smallest
        or not is_clear(best["t8"], margin, SMALL_MANA)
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


def _ramp(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """What your ramp is worth, next to half as much."""
    ramp = details["ramp"]
    count, yours, half = ramp["ramp"], ramp["yours"], ramp["with_half"]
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
        f"Next to half as many ({ramp['half']}), your {count} ramp cards "
        f"mean {abs(gain):.1f} {more} mana spent on spells by turn 8, and "
        f"{commander}."
    )
    clear = is_clear(gain, margin, SMALL_MANA)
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


def _card_draw(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """How often you run out of cards, with and without your draw."""
    draw = details["card-draw"]
    with_draw, no_draw = draw["with_draw"], draw["no_draw"]
    saved = no_draw["empty_t8"] - with_draw["empty_t8"]
    text = (
        f"Your {draw['draw']} draw cards keep your hand from running "
        f"out by turn 8 in {saved * 100:.0f} more games out of 100 than "
        "with none."
    )
    whole = details.get("your-deck")
    if whole:
        yours, typical = whole["yours"], whole["typical"]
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


def _tapped(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """What your tapped lands cost early on."""
    tapped = details["tapped"]
    cost = (
        tapped["all_untapped"]["spent_t1_t6"]
        - tapped["with_tapped"]["spent_t1_t6"]
    )
    text = (
        f"Your {tapped['tapped']} lands that enter tapped cost you "
        f"{cost:.1f} mana over your first 6 turns, next to the same deck "
        "with all lands untapped."
    )
    if is_clear(cost, margin, SMALL_MANA):
        return _finding(
            LOOK,
            "Your tapped lands slow you down a little",
            text + " Swapping a few for lands that enter untapped helps.",
        )
    return _finding(GOOD, "Your tapped lands barely matter", text)


def _fixing(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """What your lands' colors cost, next to lands that make every color."""
    fixing = details["colors"]
    yours, perfect = fixing["yours"], fixing["perfect"]
    cost = perfect["spent_t1_t8"] - yours["spent_t1_t8"]
    later = yours["cmdr_turn"] - perfect["cmdr_turn"]
    colors = len(fixing["colors"])
    text = (
        "Next to the same deck with lands that all make every color, yours "
        + (
            f"spends {_mana(cost)} less mana on spells by turn 8"
            if cost >= SMALLEST_SHOWN
            else "spends as much mana on spells by turn 8"
        )
        + (
            ", and both your commanders are out "
            if fixing["pair"]
            else ", and your commander comes down "
        )
        + (f"{later:.1f} turns later" if later >= SOONER else "just as soon")
        + f". You can make {'both' if colors == 2 else f'all {colors}'} of "
        f"your colors by turn 4 in {fixing['colors_by_turn'][4]:.0%} of games."
    )
    if not is_clear(cost, margin, SMALL_MANA):
        return _finding(GOOD, "Your lands make your colors well enough", text)
    if cost < FIX_LANDS:
        return _finding(
            LOOK,
            "Your lands hold your colors back a little",
            text + " A few more lands that make two or more of your colors, "
            "in place of ones that make only one, would help a little.",
        )
    return _finding(
        TRY,
        "Play more lands that make two or more of your colors",
        text + " Lands like Command Tower or Breeding Pool, in place of ones "
        "that make only one color, close the gap. Start with the color the "
        "chart below shows short of lands.",
    )


def _commander(details: sim_rows.AllDetails, margin: Margin) -> Finding:
    """When your commander comes down."""
    commander = details["bonus-01"]
    cost, by_turn = commander["commander"], commander["by_turn"]
    text = (
        f"Your {cost}-mana commander comes down on turn "
        f"{commander['turn']:.1f} on average"
    )
    # The sim tracks a few turns (3 to 6); a cheaper commander is judged by
    # the first of them, a pricier one by its average turn.
    turn = min((turn for turn in by_turn if turn >= cost), default=None)
    if turn is None:
        late = commander["turn"] > cost + LATE_TURNS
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


HAND_NAMES: dict[sim_rows.HandFolder, str] = {
    "two-land-hand": "2 lands and a mana rock",
    "slow-hand": "3 lands and nothing to cast before turn 4",
    "solring": "1 land and Sol Ring",
    "five-lands": "5 lands and 2 spells",
    "missing-color": "3 lands of one color, none of your other",
}


def hand_name(folder: sim_rows.HandFolder, details: sim_rows.AllDetails) -> str:
    """Names a hand sim's opening hand in words."""
    if folder == "missing-color":
        hand = details["missing-color"]
        main = COLOR_NAMES.get(hand["main"], "one color")
        missing = " or ".join(
            COLOR_NAMES.get(color, color) for color in hand["missing"]
        )
        return f"3 {main} lands, no {missing}"
    return HAND_NAMES[folder]


def keep_or_mulligan(hand: sim_rows.HandDetails, margin: Margin) -> str:
    """Returns "Keep", "Mulligan" or "Either" for a hand sim's answer."""
    difference = hand["keep"] - hand["mulligan"]
    if not is_clear(difference, margin, SMALL_MANA):
        return "Either"
    return "Keep" if difference > 0 else "Mulligan"


def _hand(folder: sim_rows.HandFolder) -> Verdict:
    """Returns the verdict function for one hand sim."""

    def verdict(details: sim_rows.AllDetails, margin: Margin) -> Finding:
        hand = details[folder]
        call = keep_or_mulligan(hand, margin)
        name = hand_name(folder, details)
        numbers = (
            f"Keeping it, you spend {_mana(hand['keep'])} mana by turn 8; "
            f"after a mulligan, {_mana(hand['mulligan'])}."
        )
        if call == "Either":
            return _finding(CLOSE, f"{name}: keep or mulligan", numbers)
        return _finding(GOOD, f"{name}: {call.lower()}", numbers)

    return verdict


VERDICTS: dict[str, Verdict] = {
    "your-deck": _your_deck,
    "land-sweep": _land_sweep,
    "best-change": _best_change,
    "ramp": _ramp,
    "card-draw": _card_draw,
    "tapped": _tapped,
    "colors": _fixing,
    "bonus-01": _commander,
    **{folder: _hand(folder) for folder in HAND_NAMES},
}


def verdict(folder: str, rows: sim_rows.Rows) -> Finding | None:
    """Returns one sim's verdict, or None if it has none or didn't run."""
    row = rows.get(folder)
    function = VERDICTS.get(folder)
    if row is None or function is None or not row["details"]:
        return None
    return function(sim_rows.details_of(rows), row["margin"])


def findings(rows: sim_rows.Rows, folders: list[str]) -> list[Finding]:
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
