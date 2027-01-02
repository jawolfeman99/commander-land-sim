"""Banned cards and Game Changers, and what they say about a deck's bracket.

Both lists change a few times a year, so they aren't written into this code:
they come from Scryfall searches (the same ones you'd type on scryfall.com),
saved in cache/card_lists.json with the date they were fetched and fetched
again once they are a day old. Without internet the saved copy is used and
its date is shown.

    banned:commander              cards banned in Commander
    is:gamechanger f:commander    the Game Changers list

What Scryfall can't search for is written here, with its source, and needs a
hand update when Wizards changes it: the "Permanent Fast Mana" Game Changers,
how many Game Changers each bracket allows, and cards banned only as a
companion (Scryfall lists those as legal, since they are, in the deck).

Typical use:

    lists = legality.load_lists()
    result = legality.check(card_names, lists)
    for line in legality.describe(result, lists["fetched"]):
        print(line)
"""

import datetime
import os
from collections.abc import Iterable, Mapping
from typing import Any, TypedDict

import modules
from modules import safe_write, scryfall, wording

# {"fetched": ISO time, "banned": [names], "game_changers": [names]}
Lists = dict[str, Any]

LISTS = os.path.join(modules.CACHE, "card_lists.json")
QUERIES = {
    "banned": "banned:commander",
    "game_changers": "is:gamechanger f:commander",
}
MAX_AGE = datetime.timedelta(days=1)
# Game Changers named in a bracket note; more are "all listed above".
NAMED_CHANGERS = 6

# Commander Brackets Beta Update, December 14, 2026 (magic.wizards.com/en/
# news/announcements/commander-brackets-beta-update-december-14-2026).
# Wizards changes the brackets a few times a year: past RULES_AGE, a report
# says these may be out of date (rules_note). When they change, update the
# date, FAST_MANA, BRACKET_LIMITS and BRACKET_NAMES.
RULES_DATE = datetime.date(2026, 12, 14)
RULES_AGE = datetime.timedelta(days=180)
FAST_MANA = {
    "Ancient Tomb",
    "Chrome Mox",
    "Gaea's Cradle",
    "Gemstone Caverns",
    "Grim Monolith",
    "Lion's Eye Diamond",
    "Mana Vault",
    "Mishra's Workshop",
    "Mox Amber",
    "Mox Diamond",
    "Mox Opal",
    "Serra's Sanctum",
}
# Banned as a companion only: legal in the 99 and as your commander.
# Commander Banned and Restricted, February 9, 2026 (magic.wizards.com/en/
# news/announcements/commander-banned-and-restricted-february-9-2026):
# Lutri's companion condition (no two nonland cards with the same name) is
# free in a singleton format, so every blue-red deck would get it for nothing.
BANNED_AS_COMPANION = {"Lutri, the Spellchaser"}
COMPANION_BAN_DATE = "February 9, 2026"
# bracket: (most Game Changers, most of them Permanent Fast Mana);
# None means no limit.
BRACKET_LIMITS: dict[int, tuple[int | None, int | None]] = {
    1: (0, 0),
    2: (0, 0),
    3: (3, 0),
    4: (6, 3),
    5: (None, None),
}
BRACKET_NAMES = {
    1: "Exhibition",
    2: "Battlecruiser",
    3: "Clash",
    4: "High-Power",
    5: "Unlimited",
}


class Result(TypedDict):
    """What the lists say about a deck (check).

    Attributes:
        banned: Banned cards in the deck.
        banned_companion: Companions banned as a companion only.
        game_changers: Game Changers in the deck.
        fast_mana: The Game Changers that are Permanent Fast Mana.
        both: Cards on both lists, which happens for a day or so after an
            unban while Scryfall updates. They are counted as Game Changers
            (an unbanned card usually moves onto that list).
        bracket: The lowest bracket the Game Changers allow.
        reasons: For each bracket below it, which cards rule it out (see
            why_not).
    """

    banned: list[str]
    banned_companion: list[str]
    game_changers: list[str]
    fast_mana: list[str]
    both: list[str]
    bracket: int
    reasons: list[str]


def long_date(day: datetime.date) -> str:
    """Returns a date in words, such as "December 14, 2026"."""
    return f"{day:%B} {day.day}, {day.year}"


def rules_note(today: datetime.date | None = None) -> str:
    """Says so when the bracket rules written here may be out of date.

    Args:
        today: The date to go by (today's if not given).

    Returns:
        A sentence for the report, or "" while the rules are recent.
    """
    if (today or datetime.date.today()) - RULES_DATE <= RULES_AGE:
        return ""
    return (
        f"The bracket rules used here are from {long_date(RULES_DATE)}, and "
        'Wizards changes them a few times a year. Look up "Commander '
        "Brackets\" on magic.wizards.com to see if they're still right."
    )


def fetched_day(fetched: str) -> datetime.date:
    """Returns the saved UTC time as your own calendar date."""
    return datetime.datetime.fromisoformat(fetched).astimezone().date()


def local_date(fetched: str) -> str:
    """Returns the saved UTC time as your own date, such as 2026-12-14."""
    return fetched_day(fetched).isoformat()


class _Saved(TypedDict):
    """What the saved lists must hold to be used."""

    fetched: str
    banned: list[str]
    game_changers: list[str]


def _saved_lists() -> tuple[Lists | None, datetime.timedelta]:
    """Returns the saved lists, or None, and how long ago they were fetched.

    Without a date that can be read, in UTC, they're fetched again.
    """
    never = None, datetime.timedelta.max
    saved: Lists | None = safe_write.read_json(LISTS, None, _Saved)
    if not saved:
        return never
    try:
        when = datetime.datetime.fromisoformat(saved["fetched"])
    except ValueError:
        return never
    if when.tzinfo is None:
        return never
    return saved, datetime.datetime.now(datetime.timezone.utc) - when


def search_names(query: str) -> list[str]:
    """Returns every card name a Scryfall search finds, sorted."""
    return sorted(card["name"] for card in scryfall.search(query))


def load_lists(
    offline: bool = False, refresh: bool = False, log: scryfall.Log = print
) -> Lists | None:
    """Returns the banned and Game Changer lists, fetching them once a day.

    Args:
        offline: Use the saved copy, however old.
        refresh: Fetch the lists even if the saved copy is new.
        log: Where changes since the last fetch, or a failed fetch, are
            written.

    Returns:
        {"fetched": ISO time, "banned": [...], "game_changers": [...]}, or
        None when there is no saved copy and no internet.
    """
    saved, age = _saved_lists()
    # Lists from the future were saved while the computer's clock was wrong.
    recent = datetime.timedelta(0) <= age < MAX_AGE
    if offline or (recent and not refresh):
        return saved
    try:
        fresh: Lists = {
            key: search_names(query) for key, query in QUERIES.items()
        }
    except OSError as error:  # no internet, Scryfall down
        fallback = (
            "using the copy from " + local_date(saved["fetched"])
            if saved
            else "skipping them"
        )
        log(
            f"Couldn't update the banned and Game Changer lists ({error}); "
            + fallback
        )
        return saved
    now = datetime.datetime.now(datetime.timezone.utc)
    fresh["fetched"] = now.isoformat(timespec="seconds")
    safe_write.json_file(LISTS, fresh, indent=1)
    if saved:
        _log_changes(saved, fresh, log)
    return fresh


def _log_changes(saved: Lists, fresh: Lists, log: scryfall.Log) -> None:
    """Says which cards joined or left each list since the saved copy."""
    for key, label in (
        ("banned", "banned list"),
        ("game_changers", "Game Changers"),
    ):
        added = sorted(set(fresh[key]) - set(saved[key]))
        removed = sorted(set(saved[key]) - set(fresh[key]))
        if added or removed:
            log(
                f"The {label} changed since {local_date(saved['fetched'])}:"
                + (f" added {', '.join(added)}." if added else "")
                + (f" removed {', '.join(removed)}." if removed else "")
            )


def check(
    names: Iterable[str],
    lists: Lists,
    companions: Iterable[str] = (),
    called: Mapping[str, str] | None = None,
) -> Result:
    """Checks a deck against the banned and Game Changer lists.

    Args:
        names: Scryfall names of every card in the deck, commander included.
        lists: The lists from load_lists().
        companions: Scryfall names of the companion(s) outside the deck. A
            banned card is banned there too, and BANNED_AS_COMPANION cards
            only there.
        called: {Scryfall name: what to call it} for cards the deck's list
            has under another name (cardtext.shown_name).

    Returns:
        What's banned, what's a Game Changer, and the bracket.
    """
    called = called or {}
    banned_list = set(lists["banned"])
    changer_list = set(lists["game_changers"])
    companion_set = set(companions)
    banned_companion = sorted(
        name for name in companion_set if name in BANNED_AS_COMPANION
    )
    deck = sorted(set(names) | companion_set)
    both = [
        name for name in deck if name in banned_list and name in changer_list
    ]
    banned = [
        name
        for name in deck
        if name in banned_list and name not in changer_list
    ]
    changers = [name for name in deck if name in changer_list]
    fast = [name for name in changers if name in FAST_MANA]
    bracket = min(
        level
        for level, (most, most_fast) in BRACKET_LIMITS.items()
        if most is None
        or most_fast is None
        or (len(changers) <= most and len(fast) <= most_fast)
    )
    banned, banned_companion, changers, fast, both = (
        [called.get(name, name) for name in found]
        for found in (banned, banned_companion, changers, fast, both)
    )
    return {
        "banned": banned,
        "banned_companion": banned_companion,
        "game_changers": changers,
        "fast_mana": fast,
        "both": both,
        "bracket": bracket,
        "reasons": why_not(changers, fast, bracket),
    }


def why_not(changers: list[str], fast: list[str], bracket: int) -> list[str]:
    """Names the cards that rule out each bracket below the deck's.

    Brackets with the same limits (1 and 2) share a line.

    Args:
        changers: The deck's Game Changers.
        fast: Those that are Permanent Fast Mana.
        bracket: The lowest bracket the deck fits.

    Returns:
        One line per bracket below it, highest first, such as "Not Bracket
        3: Ancient Tomb is Permanent Fast Mana, which it doesn't allow."
    """
    lines = []
    level = bracket - 1
    while level >= 1:
        most, most_fast = BRACKET_LIMITS[level]
        low = level
        while low > 1 and BRACKET_LIMITS[low - 1] == (most, most_fast):
            low -= 1
        which = (
            f"Bracket {level}" if low == level else f"Brackets {low}-{level}"
        )
        problems = _bracket_problems(
            changers, fast, most, most_fast, one=low == level
        )
        if problems:
            lines.append(f"Not {which}: " + "; ".join(problems) + ".")
        level = low - 1
    return lines


def _bracket_problems(
    changers: list[str],
    fast: list[str],
    most: int | None,
    most_fast: int | None,
    one: bool,
) -> list[str]:
    """Says how the deck breaks one bracket's (or a pair's) limits."""
    it, allows, dont = ("it", "allows", "doesn't")
    if not one:
        it, allows, dont = ("they", "allow", "don't")
    # A long list is already on the Game Changers line just above.
    named = (
        wording.join_names(changers)
        if len(changers) <= NAMED_CHANGERS
        else "all listed above"
    )
    have = f"you have {len(changers)} ({named})"
    if most == 0:
        return [f"{it} {allows} no Game Changers; {have}"]
    problems = []
    if most is not None and len(changers) > most:
        problems.append(f"{it} {allows} {most} Game Changers; {have}")
    if most_fast is not None and len(fast) > most_fast:
        cards = wording.join_names(fast)
        if most_fast == 0:
            verb = "is" if len(fast) == 1 else "are"
            problems.append(
                f"{cards} {verb} Permanent Fast Mana, which {it} {dont} allow"
            )
        else:
            problems.append(
                f"{it} {allows} {most_fast} Permanent Fast Mana; you have "
                f"{len(fast)} ({cards})"
            )
    return problems


def describe(
    result: Result,
    fetched: str | None = None,
    today: datetime.date | None = None,
) -> list[str]:
    """Returns the Game Changers and bracket as lines for analyze.py.

    Banned cards are listed with the deck's other problems (rule_check).

    Args:
        result: What check() found.
        fetched: When the lists were fetched (ISO time).
        today: The date to go by (see rules_note).
    """
    lines = []
    if result["both"]:
        lines.append(
            f"Note: Scryfall lists {', '.join(result['both'])} as both banned "
            f"and a Game Changer, which usually means a recent unban it "
            f"hasn't finished updating. Counted as Game Changers."
        )
    changers = result["game_changers"]
    level = result["bracket"]
    if changers:
        fast = ""
        if result["fast_mana"]:
            fast = f", {len(result['fast_mana'])} of them Permanent Fast Mana"
        lines.append(
            f"Game Changers ({len(changers)}{fast}): {', '.join(changers)}."
        )
    else:
        lines.append("No Game Changers.")
    source = (
        f"; lists from Scryfall, {local_date(fetched)}." if fetched else "."
    )
    lines.append(
        f"By Game Changers alone this deck fits Bracket {level} "
        f"({BRACKET_NAMES[level]}) or higher (bracket rules of "
        f"{long_date(RULES_DATE)}; "
        f"combos, extra turns and land denial aren't checked)" + source
    )
    lines += ["  " + reason for reason in result["reasons"]]
    if note := rules_note(today):
        lines.append(f"Note: {note}")
    return lines
