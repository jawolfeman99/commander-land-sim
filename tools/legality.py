"""
Banned cards and Game Changers for Commander, and what they say about a
deck's bracket.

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
"""
import datetime
import json
import os
import urllib.parse

try:
    from . import scryfall
except ImportError:                        # run from inside tools/
    import scryfall

HERE = os.path.dirname(os.path.abspath(__file__))
LISTS = os.path.join(HERE, "card_lists.json")
QUERIES = {"banned": "banned:commander", "game_changers": "is:gamechanger f:commander"}
MAX_AGE = datetime.timedelta(days=1)

# Commander Brackets Beta Update, December 14, 2026 (magic.wizards.com/en/news/
# announcements/commander-brackets-beta-update-december-14-2026).
RULES_DATE = "December 14, 2026"
FAST_MANA = {
    "Ancient Tomb", "Chrome Mox", "Gaea's Cradle", "Gemstone Caverns", "Grim Monolith",
    "Lion's Eye Diamond", "Mana Vault", "Mishra's Workshop", "Mox Amber", "Mox Diamond",
    "Mox Opal", "Serra's Sanctum",
}
# Banned as a companion only: legal in the 99 and as your commander. Commander
# Banned and Restricted, February 9, 2026 (magic.wizards.com/en/news/
# announcements/commander-banned-and-restricted-february-9-2026): Lutri's
# companion condition (no two nonland cards with the same name) is free in a
# singleton format, so every blue-red deck would get it for nothing.
BANNED_AS_COMPANION = {"Lutri, the Spellchaser"}
COMPANION_BAN_DATE = "February 9, 2026"
# bracket: (most Game Changers, most of them Permanent Fast Mana); None = no limit
BRACKET_LIMITS = {1: (0, 0), 2: (0, 0), 3: (3, 0), 4: (6, 3), 5: (None, None)}
BRACKET_NAMES = {1: "Exhibition", 2: "Battlecruiser", 3: "Clash", 4: "High-Power",
                 5: "Unlimited"}


def local_date(fetched):
    """The saved UTC time as your own calendar date."""
    return datetime.datetime.fromisoformat(fetched).astimezone().date().isoformat()


def search_names(query):
    """Every card name a Scryfall search returns (all pages)."""
    names = []
    url = f"{scryfall.API}/cards/search?unique=cards&order=name&q={urllib.parse.quote(query)}"
    while url:
        response = scryfall._get(url)
        if not response:
            break
        names += [card["name"] for card in response["data"]]
        url = response.get("next_page")
    return sorted(names)


def load_lists(offline=False, refresh=False, log=print):
    """{"fetched": ISO date, "banned": [...], "game_changers": [...]}, or None
    when there is no saved copy and no internet."""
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
        fresh = {key: search_names(query) for key, query in QUERIES.items()}
    except OSError as error:                       # no internet, Scryfall down
        log(f"Couldn't update the banned and Game Changer lists ({error}); "
            + ("using the copy from " + local_date(saved["fetched"]) if saved else "skipping them"))
        return saved
    fresh["fetched"] = now.isoformat(timespec="seconds")
    with open(LISTS, "w", encoding="utf-8", newline="\n") as lists_file:
        json.dump(fresh, lists_file, indent=1, ensure_ascii=False)
        lists_file.write("\n")
    if saved:
        for key, label in (("banned", "banned list"), ("game_changers", "Game Changers")):
            added = sorted(set(fresh[key]) - set(saved[key]))
            removed = sorted(set(saved[key]) - set(fresh[key]))
            if added or removed:
                log(f"The {label} changed since {local_date(saved['fetched'])}:"
                    + (f" added {', '.join(added)}." if added else "")
                    + (f" removed {', '.join(removed)}." if removed else ""))
    return fresh


def check(names, lists, companions=()):
    """names: Scryfall names of every card in the deck, commander included.
    companions: Scryfall names of the companion(s) outside the deck; a banned
    card is banned there too, and BANNED_AS_COMPANION cards only there.
    Returns {"banned", "banned_companion", "game_changers", "fast_mana",
    "both", "bracket", "reasons"}:
    "both" are cards on both lists, which happens for a day or so after an
    unban while Scryfall updates; they are counted as Game Changers (an
    unbanned card usually moves onto that list). "bracket" is the lowest
    bracket the Game Changers allow; "reasons" says, for each bracket below
    it, which cards rule it out (see why_not)."""
    banned_list, changer_list = set(lists["banned"]), set(lists["game_changers"])
    banned_companion = sorted(name for name in set(companions) if name in BANNED_AS_COMPANION)
    names = sorted(set(names) | set(companions))
    both = [name for name in names if name in banned_list and name in changer_list]
    banned = [name for name in names if name in banned_list and name not in changer_list]
    changers = [name for name in names if name in changer_list]
    fast = [name for name in changers if name in FAST_MANA]
    bracket = min(level for level, (most, most_fast) in BRACKET_LIMITS.items()
                  if most is None or (len(changers) <= most and len(fast) <= most_fast))
    return {"banned": banned, "banned_companion": banned_companion, "game_changers": changers,
            "fast_mana": fast, "both": both, "bracket": bracket,
            "reasons": why_not(changers, fast, bracket)}


def why_not(changers, fast, bracket):
    """For each bracket below `bracket`, highest first, the cards that rule it
    out: "Not Bracket 3: Ancient Tomb is Permanent Fast Mana, which Bracket 3
    doesn't allow." Brackets with the same limits (1 and 2) share a line."""
    lines, level = [], bracket - 1
    while level >= 1:
        most, most_fast = BRACKET_LIMITS[level]
        low = level
        while low > 1 and BRACKET_LIMITS[low - 1] == (most, most_fast):
            low -= 1
        which = f"Bracket {level}" if low == level else f"Brackets {low}-{level}"
        it, allows = ("it", "allows") if low == level else ("they", "allow")
        # A long list is already on the Game Changers line just above.
        named = ", ".join(changers) if len(changers) <= 6 else "all listed above"
        problems = []
        if most == 0:
            problems.append(f"{it} {allows} no Game Changers; you have {len(changers)} ({named})")
        else:
            if len(changers) > most:
                problems.append(f"{it} {allows} {most} Game Changers; you have {len(changers)} "
                                f"({named})")
            if len(fast) > most_fast:
                cards = ", ".join(fast)
                if most_fast == 0:
                    problems.append(f"{cards} {'is' if len(fast) == 1 else 'are'} Permanent "
                                    f"Fast Mana, which {it} {'doesn' if it == 'it' else 'don'}'t "
                                    f"allow")
                else:
                    problems.append(f"{it} {allows} {most_fast} Permanent Fast Mana; you have "
                                    f"{len(fast)} ({cards})")
        if problems:
            lines.append(f"Not {which}: " + "; ".join(problems) + ".")
        level = low - 1
    return lines


def describe(result, fetched=None):
    """Plain-language lines for analyze.py."""
    lines = []
    if result["banned"]:
        lines.append(f"Warning: banned in Commander: {', '.join(result['banned'])}.")
    for name in result.get("banned_companion", []):
        lines.append(f"Warning: {name} is banned as a companion in Commander (since "
                     f"{COMPANION_BAN_DATE}). It's legal in your 99 or as your commander, "
                     f"just not as your companion.")
    if result["both"]:
        lines.append(f"Note: Scryfall lists {', '.join(result['both'])} as both banned and a "
                     f"Game Changer, which usually means a recent unban it hasn't finished "
                     f"updating. Counted as Game Changers.")
    changers = result["game_changers"]
    level = result["bracket"]
    if changers:
        fast = f", {len(result['fast_mana'])} of them Permanent Fast Mana" \
            if result["fast_mana"] else ""
        lines.append(f"Game Changers ({len(changers)}{fast}): {', '.join(changers)}.")
    else:
        lines.append("No Game Changers.")
    lines.append(
        f"By Game Changers alone this deck fits Bracket {level} ({BRACKET_NAMES[level]}) or "
        f"higher (bracket rules of {RULES_DATE}; combos, extra turns and land denial "
        f"aren't checked)" + (f"; lists from Scryfall, {local_date(fetched)}." if fetched else "."))
    lines += ["  " + reason for reason in result.get("reasons", [])]
    return lines
