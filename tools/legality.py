"""Banned cards and Game Changers, and what they say about a deck's bracket.

Both lists change a few times a year, so they aren't written into this code:
they come from Scryfall searches (the same ones you'd type on scryfall.com),
saved in tools/card_lists.json with the date they were fetched and fetched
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
import json
import os
from collections.abc import Iterable
from typing import Any

from tools import scryfall

# {"fetched": ISO time, "banned": [names], "game_changers": [names]}
Lists = dict[str, Any]

HERE = os.path.dirname(os.path.abspath(__file__))
LISTS = os.path.join(HERE, "card_lists.json")
QUERIES = {
    "banned": "banned:commander",
    "game_changers": "is:gamechanger f:commander",
}
MAX_AGE = datetime.timedelta(days=1)

# Commander Brackets Beta Update, December 14, 2026 (magic.wizards.com/en/
# news/announcements/commander-brackets-beta-update-december-14-2026).
RULES_DATE = "December 14, 2026"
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


def local_date(fetched: str) -> str:
    """Returns the saved UTC time as your own calendar date."""
    when = datetime.datetime.fromisoformat(fetched)
    return when.astimezone().date().isoformat()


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
    saved = None
    if os.path.exists(LISTS):
        with open(LISTS, encoding="utf-8") as lists_file:
            saved = json.load(lists_file)
    now = datetime.datetime.now(datetime.timezone.utc)
    if saved and not refresh:
        age = now - datetime.datetime.fromisoformat(saved["fetched"])
        if age < MAX_AGE or offline:
            return saved
    if offline:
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
    fresh["fetched"] = now.isoformat(timespec="seconds")
    with open(LISTS, "w", encoding="utf-8", newline="\n") as lists_file:
        json.dump(fresh, lists_file, indent=1, ensure_ascii=False)
        lists_file.write("\n")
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
    names: Iterable[str], lists: Lists, companions: Iterable[str] = ()
) -> dict[str, Any]:
    """Checks a deck against the banned and Game Changer lists.

    Args:
        names: Scryfall names of every card in the deck, commander included.
        lists: The lists from load_lists().
        companions: Scryfall names of the companion(s) outside the deck. A
            banned card is banned there too, and BANNED_AS_COMPANION cards
            only there.

    Returns:
        A dict with these keys:
            banned: Banned cards in the deck.
            banned_companion: Companions banned as a companion only.
            game_changers: Game Changers in the deck.
            fast_mana: The Game Changers that are Permanent Fast Mana.
            both: Cards on both lists, which happens for a day or so after an
                unban while Scryfall updates. They are counted as Game
                Changers (an unbanned card usually moves onto that list).
            bracket: The lowest bracket the Game Changers allow.
            reasons: For each bracket below it, which cards rule it out (see
                why_not).
    """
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
    named = ", ".join(changers) if len(changers) <= 6 else "all listed above"
    have = f"you have {len(changers)} ({named})"
    if most == 0:
        return [f"{it} {allows} no Game Changers; {have}"]
    problems = []
    if most is not None and len(changers) > most:
        problems.append(f"{it} {allows} {most} Game Changers; {have}")
    if most_fast is not None and len(fast) > most_fast:
        cards = ", ".join(fast)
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


def describe(result: dict[str, Any], fetched: str | None = None) -> list[str]:
    """Returns check()'s result as plain-language lines for analyze.py."""
    lines = []
    if result["banned"]:
        lines.append(
            f"Warning: banned in Commander: {', '.join(result['banned'])}."
        )
    lines += [
        f"Warning: {name} is banned as a companion in Commander (since "
        f"{COMPANION_BAN_DATE}). It's legal in your 99 or as your commander, "
        f"just not as your companion."
        for name in result.get("banned_companion", [])
    ]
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
        f"({BRACKET_NAMES[level]}) or higher (bracket rules of {RULES_DATE}; "
        f"combos, extra turns and land denial aren't checked)" + source
    )
    lines += ["  " + reason for reason in result.get("reasons", [])]
    return lines
