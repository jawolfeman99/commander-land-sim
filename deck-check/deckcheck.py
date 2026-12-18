#!/usr/bin/env python3
"""Checks your own Commander deck: sorts its cards and plays it out.

Reads a plain text deck list, the kind Moxfield, Archidekt and most deck
sites export ("1 Sol Ring (TRC) 499"). Card types, costs and rules text come
from Scryfall (https://scryfall.com) and are kept in card_cache.json next to
this file, so each card is looked up once. The games use the mana curve
episode's engine (../curve/curve.py) with a random land search.

    python3 deckcheck.py mydeck.txt
    python3 deckcheck.py mydeck.txt --sweep
    python3 deckcheck.py mydeck.txt --as "Welcoming Vampire=value"
    python3 deckcheck.py mydeck.txt --as "Exsanguinate=spell 6"
    python3 deckcheck.py mydeck.txt --sort-only

How cards are sorted (the sim only knows these kinds):
  land / tapland / fetch   lands; tapped if they always enter tapped
  sol, rock, dork          mana rocks and creatures that tap for mana
  growth, cultivate        spells that put a land from your library onto
                           the battlefield
  cantrip, draw2, draw3    one-shot draw spells
  engine, value            permanents that keep drawing / creatures that draw
  spell N                  everything else, at its mana value

The rules read each card's text, and they miss things: Treasure makers,
cards that draw on a condition, mana from tokens. The report lists every card
it rounded or counted as a plain spell but looks like it might do more. Fix
any card with --as "Name=kind" (or a file of such lines with --overrides).

../analyze.py does more (every sim, bans, colors); this is the earlier,
curve-only check.

Requires only the Python standard library (and an internet connection the
first time each card is looked up).
"""

import argparse
import collections
import contextlib
import json
import os
import random
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
import curve  # noqa: E402

# A card as listed: (name, set code or None, collector number or None).
Listed = tuple[str, str | None, str | None]
# A card's Scryfall data, slimmed to what the sorter reads.
Card = dict[str, Any]
# One sorted card: name, real_name, kind, mv, note, flags.
Row = dict[str, Any]
# A card fixed by hand: (name, kind, mana value or None).
Override = tuple[str, str, int | None]
# A deck in the sim's terms: lands, tapped, fetches, ramp, draw, curve.
Parts = tuple[
    int, int, int, dict[str, int], dict[str, int], collections.Counter[int]
]

CACHE = os.path.join(HERE, "card_cache.json")
API = "https://api.scryfall.com"
HEADERS = {
    "User-Agent": "commander-land-sim-deckcheck/1.0",
    "Accept": "application/json",
}
LAND, TAPLAND, FETCH, SPELL = "land", "tapland", "fetch", "spell"
LAND_KINDS = (LAND, TAPLAND, FETCH)
KINDS = (*LAND_KINDS, *curve.RAMP, *curve.DRAWS, SPELL)
SECTIONS_SKIP = ("sideboard", "maybeboard", "considering", "tokens")


# ------------------------------------------------------------ reading the list

# Longer than any card line can be: skipped, which keeps LINE fast.
MAX_LINE = 1000
# More copies than a deck can hold; a bigger count is read as this.
MAX_COPIES = 999
# "2x Sol Ring (TRC) 499 *F*": count, name, then an optional set code,
# collector number and foil tags.
LINE = re.compile(
    r"^(\d+)x?\s+(.+?)(?:\s+\(([A-Za-z0-9]+)\)\s*([^\s*]+)?)?"
    r"(?:\s+\*[A-Z]+\*)*\s*$"
)


def read_list(path: str) -> tuple[list[Listed], list[Listed]]:
    """Reads a deck list.

    The commander is a "Commander" section, or else a first block of one or
    two cards followed by a blank line (how Moxfield exports). Sideboard,
    maybeboard and token sections are skipped.

    Returns:
        (commanders, library), one entry per copy.
    """
    blocks: list[list[Listed]] = []
    block: list[Listed] = []
    section = "deck"
    named: dict[str, list[Listed]] = {}
    with open(path, encoding="utf-8-sig") as list_file:
        for raw_line in list_file:
            line = raw_line.strip()
            if len(line) > MAX_LINE:
                continue
            if not line or line.startswith(("//", "#")):
                if block:
                    blocks.append(block)
                    block = []
                continue
            match = LINE.match(line)
            if not match:
                # A section header ("Sideboard:").
                if block:
                    blocks.append(block)
                    block = []
                section = line.rstrip(":").strip().lower()
                continue
            if section.startswith(SECTIONS_SKIP):
                continue
            digits, name = match.group(1), match.group(2).strip()
            count = MAX_COPIES if len(digits) > 3 else int(digits)
            set_code, number = match.group(3), match.group(4)
            entry = [(name, set_code.lower() if set_code else None, number)]
            if section.startswith("commander"):
                named.setdefault("commander", []).extend(entry * count)
            else:
                block.extend(entry * count)
    if block:
        blocks.append(block)
    if "commander" in named:
        return named["commander"], [card for b in blocks for card in b]
    if len(blocks) > 1 and len(blocks[0]) <= 2:
        return blocks[0], [card for b in blocks[1:] for card in b]
    return [], [card for b in blocks for card in b]


# ------------------------------------------------------------ card data


def get_json(url: str, body: object = None) -> Any:
    """Fetches one Scryfall API page (a POST with JSON if body is given).

    Raises:
        ValueError: url isn't on Scryfall's https API.
        urllib.error.HTTPError: Scryfall answers with an error (404: no such
            card).
    """
    if not url.startswith(API + "/"):
        raise ValueError(f"not a Scryfall API address: {url!r}")
    data = json.dumps(body).encode() if body is not None else None
    headers = dict(HEADERS)
    if data:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)  # noqa: S310
    with urllib.request.urlopen(  # noqa: S310 (checked above)
        request, timeout=30
    ) as response:
        page = json.load(response)
    time.sleep(0.1)  # Scryfall asks for 50-100 ms between requests
    return page


def slim(card: dict[str, Any]) -> Card:
    """Keeps what the sorter reads; double-faced cards by their front."""
    faces = card.get("card_faces") or []
    front = (faces or [{}])[0]
    return {
        "name": card["name"],
        "cmc": card.get("cmc", 0),
        "mana_cost": card.get("mana_cost") or front.get("mana_cost", ""),
        "type_line": front.get("type_line") or card.get("type_line", ""),
        "back_type": faces[-1].get("type_line", "") if len(faces) > 1 else "",
        "oracle_text": card.get("oracle_text") or front.get("oracle_text", ""),
    }


def lookup(entries: list[Listed], offline: bool = False) -> dict[str, Card]:
    """Looks up every distinct card.

    The cache first, then Scryfall by name, then by set and collector number
    (for cards printed under another name, like Secret Lair or Universes
    Within printings). Stops with a message for a card it can't find.

    Returns:
        {name as listed: card data}.
    """
    cache = {}
    if os.path.exists(CACHE):
        try:
            with open(CACHE, encoding="utf-8") as cache_file:
                cache = json.load(cache_file)
        except json.JSONDecodeError:
            # Cut short by a crash in an older version: set it aside.
            os.replace(CACHE, CACHE + ".broken")
    wanted: dict[str, tuple[str | None, str | None]] = {}
    for name, set_code, number in entries:
        wanted.setdefault(name, (set_code, number))
    missing = [name for name in wanted if name.lower() not in cache]
    if missing and offline:
        sys.exit(
            "not in card_cache.json (run once without --offline): "
            + ", ".join(missing)
        )
    not_found = []
    for start in range(0, len(missing), 75):
        chunk = missing[start : start + 75]
        response = get_json(
            API + "/cards/collection",
            {"identifiers": [{"name": n.split(" // ")[0]} for n in chunk]},
        )
        by_name = {}
        for card in response.get("data", []):
            by_name[card["name"].lower()] = card
            by_name[card["name"].split(" // ")[0].lower()] = card
        for name in chunk:
            front = name.split(" // ")[0].lower()
            if front in by_name:
                cache[name.lower()] = slim(by_name[front])
            else:
                not_found.append(name)
    for name in not_found:
        set_code, number = wanted[name]
        card = None
        if set_code and number:
            try:
                card = get_json(
                    f"{API}/cards/{set_code}/{urllib.parse.quote(number)}"
                )
            except urllib.error.HTTPError:
                card = None
        if card is None:
            sys.exit(
                f"couldn't find '{name}' on Scryfall. Check the spelling, or "
                f"add its set and collector number: 1 {name} (SET) 123"
            )
        cache[name.lower()] = dict(slim(card), listed_as=name)
    if missing:
        save_cache(cache)
    return {name: cache[name.lower()] for name in wanted}


def save_cache(cache: dict[str, Card]) -> None:
    """Writes card_cache.json all at once, so a crash can't leave it broken.

    The cache goes to a temporary file first, which then replaces the old
    one in a single step.
    """
    handle, temporary = tempfile.mkstemp(dir=HERE, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as cache_file:
            json.dump(cache, cache_file, indent=1, sort_keys=True)
        os.replace(temporary, CACHE)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temporary)
        raise


# ------------------------------------------------------------ sorting

MANA_TAP = re.compile(r"\{T\}(?:, [^:\n]*)?: Add ", re.IGNORECASE)
SEARCH_LAND = re.compile(
    r"search your library for (?:up to \w+ )?(?:a |an |two |\w+ )?"
    r"(?:basic )?(?:land|forest|plains|island|swamp|mountain)[^.]*"
    r"onto the battlefield",
    re.IGNORECASE,
)
LOOT = re.compile(
    r"draw (?:a|one) card,? then discard|discard (?:a|one) card,? then draw",
    re.IGNORECASE,
)
IMPULSE = re.compile(
    r"exile the top (two|three|four) cards of your library\. "
    r"(?:until end of turn, )?you may play",
    re.IGNORECASE,
)
# Wordings that suggest a plain spell might do more: (pattern, what it does).
HINTS = [
    (re.compile(r"treasure|gold token", re.IGNORECASE), "makes Treasure/Gold"),
    (
        re.compile(
            r"add \{|add one mana|adds? (?:one|two|three)? ?mana", re.IGNORECASE
        ),
        "makes mana",
    ),
    (
        re.compile(
            r"draws? (?:a|one|two|three|\w+) cards?|draw cards", re.IGNORECASE
        ),
        "draws cards",
    ),
    (
        re.compile(r"search your library", re.IGNORECASE),
        "searches your library",
    ),
    (re.compile(r"into your hand", re.IGNORECASE), "puts cards into your hand"),
    (
        re.compile(r"additional land|explores?\b", re.IGNORECASE),
        "extra lands / explore",
    ),
    (
        re.compile(r"\bscry\b|surveil|look at the top", re.IGNORECASE),
        "card selection",
    ),
]


def mana_value(card: Card, x: int) -> int:
    """Returns a card's mana value, with x for each {X}."""
    value = int(card["cmc"])
    if "{X}" in card["mana_cost"]:
        value += x * card["mana_cost"].count("{X}")
    return value


def sort_land(text: str) -> tuple[str, int, str]:
    """Sorts a land by its rules text (lowercase)."""
    if "when this land enters, sacrifice it" in text:
        return (
            TAPLAND,
            0,
            "sacrifices itself for a tapped basic: counted as a tapped land",
        )
    if re.search(
        r"sacrifice [^:]*: search your library for [^.]*onto the battlefield",
        text,
    ):
        if "battlefield tapped" not in text:
            return FETCH, 0, ""
        return TAPLAND, 0, "fetches a tapped basic: counted as a tapped land"
    if (
        re.search(r"enters (?:the battlefield )?tapped", text)
        and "unless" not in text
        and "if you don't" not in text
        and "you may pay" not in text
    ):
        return TAPLAND, 0, ""
    return LAND, 0, ""


def rounded(value: int, counted: int, as_what: str) -> str:
    """Notes a card the sim plays at another cost, or "" if it doesn't."""
    if value == counted:
        return ""
    return f"costs {value}: counted as {as_what}"


def sort_card(card: Card, x: int = 2) -> tuple[str, int, str]:
    """Sorts a card into the sim's kinds.

    Args:
        card: The card's data (slim).
        x: The value of X in its cost.

    Returns:
        (kind, mana value, note); the note says how the sim rounds the card,
        if it does.
    """
    type_line, text = card["type_line"], card["oracle_text"]
    value, low = mana_value(card, x), text.lower()
    if "Land" in type_line.split("//")[0] and "Creature" not in type_line:
        return sort_land(low)
    is_creature = "Creature" in type_line
    is_spell = "Instant" in type_line or "Sorcery" in type_line
    if MANA_TAP.search(text) and "Artifact" in type_line and not is_creature:
        if re.search(r"\{T\}: Add \{C\}\{C\}", text) and value <= 1:
            return curve.SOL, value, ""
        if value <= 3:
            return curve.ROCK, value, rounded(value, 2, "a 2-mana rock")
    if MANA_TAP.search(text) and is_creature and value <= 2:
        return curve.DORK, value, rounded(value, 1, "a 1-mana creature")
    if is_spell and SEARCH_LAND.search(text):
        to_hand = "into your hand" in low
        if value <= 2 and not to_hand:
            untapped = "battlefield tapped" not in low
            note = "land enters untapped: counted as tapped" if untapped else ""
            return curve.GROWTH, value, note
        if value <= 4:
            return curve.CULT, value, rounded(value, 3, "a 3-mana Cultivate")
    if is_spell and not LOOT.search(text):
        if re.search(r"draw (?:three|3) cards", low):
            return curve.DRAW3, value, rounded(value, 4, "a 4-mana draw three")
        if re.search(r"draw (?:two|2) cards", low):
            return curve.DRAW2, value, rounded(value, 2, "a 2-mana draw two")
        if re.search(r"draw a card", low) and value <= 1:
            return curve.CANTRIP, value, ""
        match = IMPULSE.search(text)
        if match:
            kind = (
                curve.DRAW3 if match.group(1).lower() != "two" else curve.DRAW2
            )
            return (
                kind,
                value,
                f"exile and play this turn, costs {value}: counted as {kind} "
                f"({curve.COST[kind]} mana)",
            )
    if (
        "draw" in low
        and not LOOT.search(text)
        and re.search(r"\bdraws? (?:a|one|an additional) card", low)
    ):
        if is_creature and value <= 3:
            return (
                curve.VALUE,
                value,
                rounded(value, 2, "a 2-mana creature that draws once"),
            )
        if (
            not is_creature
            and not is_spell
            and ("Enchantment" in type_line or "Artifact" in type_line)
            and re.search(r"at the beginning of|whenever", low)
        ):
            return (
                curve.ENGINE,
                value,
                rounded(value, 3, "a 3-mana extra card every turn"),
            )
    note = ""
    if "Land" in card.get("back_type", ""):
        note = (
            'back face is a land: counted as a spell (try --as "Name=tapland")'
        )
    return SPELL, max(value, 1), note


def hints(card: Card) -> list[str]:
    """Lists what a card's text suggests it does beyond a plain spell."""
    return [
        hint for pattern, hint in HINTS if pattern.search(card["oracle_text"])
    ]


def parse_override(text: str) -> Override:
    """Reads 'Name=kind' or 'Name=spell 5'. Stops with a message if wrong."""
    if "=" not in text:
        sys.exit(f"--as needs Name=kind, got '{text}'")
    name, kind_text = (part.strip() for part in text.rsplit("=", 1))
    parts = kind_text.lower().replace(":", " ").split()
    kind = parts[0]
    value = int(parts[1]) if len(parts) > 1 else None
    if kind not in KINDS:
        sys.exit(f"unknown kind '{kind}' for {name}. Kinds: {', '.join(KINDS)}")
    return name, kind, value


def sort_deck(
    library: list[Listed],
    data: dict[str, Card],
    overrides: list[Override],
    x: int = 2,
) -> list[Row]:
    """Sorts every card in the library, hand fixes first.

    Returns:
        One row per card (copies included): name, real_name, kind, mv, note
        and flags (hints for plain spells).
    """
    fixed = {name.lower(): (kind, value) for name, kind, value in overrides}
    in_deck = {name.lower() for name, _, _ in library}
    for name in fixed:
        if name not in in_deck:
            sys.exit(f"--as names '{name}', which isn't in the deck")
    rows = []
    for name, _, _ in library:
        card = data[name]
        kind, value, note = sort_card(card, x)
        if name.lower() in fixed:
            kind, fixed_value = fixed[name.lower()]
            if fixed_value is not None:
                value = fixed_value
            else:
                value = 0 if kind in LAND_KINDS else mana_value(card, x)
            note = "set with --as"
        flags = (
            hints(card) if kind == SPELL and name.lower() not in fixed else []
        )
        rows.append(
            {
                "name": name,
                "real_name": card["name"],
                "kind": kind,
                "mv": value,
                "note": note,
                "flags": flags,
            }
        )
    return rows


def deck_parts(rows: list[Row]) -> Parts:
    """Counts the sorted deck in the sim's terms.

    Returns:
        (lands, tapped lands, fetches, {ramp kind: count}, {draw kind:
        count}, other spells by mana value, 8+ together).
    """
    lands = sum(row["kind"] in LAND_KINDS for row in rows)
    tapped = sum(row["kind"] == TAPLAND for row in rows)
    fetches = sum(row["kind"] == FETCH for row in rows)
    ramp = {
        kind: sum(row["kind"] == kind for row in rows) for kind in curve.RAMP
    }
    draw = {
        kind: sum(row["kind"] == kind for row in rows) for kind in curve.DRAWS
    }
    spells = collections.Counter(
        min(row["mv"], 8) for row in rows if row["kind"] == SPELL
    )
    return lands, tapped, fetches, ramp, draw, spells


# ------------------------------------------------------------ games


def play_games(
    lands: int,
    tapped: int,
    fetches: int,
    ramp: dict[str, int],
    draw: dict[str, int],
    spells: collections.Counter[int],
    commander: int,
    games: int = 20000,
    seed: int = 1,
    turns: int = 12,
) -> dict[str, Any]:
    """Plays a deck with curve.py's engine and averages the games."""
    deck = curve.build_deck(
        lands, ramp, draw, dict(spells), tapped=tapped, fetches=fetches
    )
    return _play(deck, commander, games, seed, turns)


def play_typical(commander: int, games: int, seed: int) -> dict[str, Any]:
    """Plays the videos' typical deck: 36 lands, 8 ramp, 10 draw."""
    deck = curve.build_deck(36, curve.ramp_mix(8), curve.draw_mix(10))
    return _play(deck, commander, games, seed, 12)


def _play(
    deck: list[Any], commander: int, games: int, seed: int, turns: int
) -> dict[str, Any]:
    """Plays games of a built deck, with a random land search."""
    shuffle_rng = random.Random(seed)
    search_rng = random.Random(seed + 1_000_003)
    tally = curve.Tally(turns, commander)
    for _ in range(games):
        hand, library, mulligans = curve.mulligan(deck, shuffle_rng)
        tally.game(
            curve.play(hand, library, commander, turns, search_rng=search_rng),
            mulligans,
        )
    result: dict[str, Any] = tally.result()
    return result


# The game results to print: (key, label, format).
ROWS = [
    ("cmdr_turn", "Commander cast on turn", "{:.2f}"),
    ("no_spell_t1_t4", "No spell cast, turns 1-4", "{:.1%}"),
    ("stuck_t4", "Still on 2 lands, turn 4", "{:.1%}"),
    ("missed_t1_t6", "Missed land drops, turns 1-6", "{:.2f}"),
    ("spent_t1_t6", "Mana on spells, turns 1-6", "{:.1f}"),
    ("spent_t1_t8", "Mana on spells, turns 1-8", "{:.1f}"),
    ("spent_t1_t10", "Mana on spells, turns 1-10", "{:.1f}"),
    ("spent_t1_t12", "Mana on spells, turns 1-12", "{:.1f}"),
    ("wasted_t1_t8", "Mana left unused, turns 1-8", "{:.1f}"),
    ("empty_t8", "Empty hand, end of turn 8", "{:.1%}"),
    ("mulls", "Average mulligans", "{:.2f}"),
]


# ------------------------------------------------------------ report


def show_sort(
    commanders: list[Listed],
    data: dict[str, Card],
    rows: list[Row],
    parts: Parts,
) -> None:
    """Prints the sorted deck, and the plain spells that might do more."""
    lands, tapped, fetches, ramp, draw, spells = parts
    names = ", ".join(data[c[0]]["name"] for c in commanders) or "none found"
    print(f"Commander: {names}")
    print(
        f"Library: {len(rows)} cards. {lands} lands ({tapped} enter tapped, "
        f"{fetches} fetchlands), {sum(ramp.values())} ramp, "
        f"{sum(draw.values())} draw, {sum(spells.values())} other spells."
    )
    if spells:
        average = sum(k * v for k, v in spells.items()) / sum(spells.values())
        print(
            "Other spells by mana value: "
            + "  ".join(
                f"{cost}{'+' if cost == 8 else ''}: {count}"
                for cost, count in sorted(spells.items())
            )
            + f"  (average {average:.2f})"
        )
    print()
    for kind in KINDS:
        group = [row for row in rows if row["kind"] == kind]
        if not group or kind == SPELL:
            continue
        print(f"{kind} ({len(group)}):")
        counts = collections.Counter(row["name"] for row in group)
        for row in group:
            if row["name"] not in counts:
                continue
            copies = counts.pop(row["name"])
            real = (
                f" ({row['real_name']})"
                if row["real_name"].lower() != row["name"].lower()
                else ""
            )
            print(
                f"    {row['name']}{real}"
                + (f" x{copies}" if copies > 1 else "")
                + (f"  [{row['note']}]" if row["note"] else "")
            )
    odd = list(
        {
            row["name"]: row
            for row in rows
            if row["kind"] == SPELL and (row["flags"] or row["note"])
        }.values()
    )
    if odd:
        print(
            "\nCounted as plain spells, but their text suggests they might do "
            'more (fix with --as "Name=kind"):'
        )
        for row in odd:
            print(
                f"    {row['name']} (MV {row['mv']}): "
                + "; ".join(
                    row["flags"] + ([row["note"]] if row["note"] else [])
                )
            )


def show_games(results: list[dict[str, Any]], labels: list[str]) -> None:
    """Prints game results side by side, one column per deck."""
    print(f"\n{'':32}" + "".join(f"{label:>16}" for label in labels))
    for key, label, spec in ROWS:
        print(
            f"{label:32}"
            + "".join(f"{spec.format(result[key]):>16}" for result in results)
        )


def show_sweep(parts: Parts, commander: int, games: int, seed: int) -> None:
    """Prints the deck with 3 fewer to 3 more lands.

    Lands are swapped for spells of the deck's most common cost.
    """
    lands, tapped, fetches, ramp, draw, spells = parts
    cost = max(spells, key=lambda k: (spells[k], -k))
    print(f"\nLand count (adding or cutting {cost}-drops to make room):")
    print(
        f"{'':12}{'T1-8':>8}{'T1-12':>8}{'2 lands T4':>12}{'missed T1-6':>13}"
    )
    for change in range(-3, 4):
        changed = collections.Counter(spells)
        changed[cost] -= change
        if changed[cost] < 0 or lands + change <= tapped + fetches:
            continue
        result = play_games(
            lands + change,
            tapped,
            fetches,
            ramp,
            draw,
            changed,
            commander,
            games,
            seed,
        )
        mark = "*" if change == 0 else " "
        print(
            f"{lands + change:>3} lands{mark}  "
            f"{result['spent_t1_t8']:>8.1f}{result['spent_t1_t12']:>8.1f}"
            f"{result['stuck_t4']:>12.1%}{result['missed_t1_t6']:>13.2f}"
        )
    print("(* your deck. Mana on spells by turn 8 and turn 12.)")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Reads the command line."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("deck", help="deck list text file")
    parser.add_argument(
        "--as",
        dest="as_",
        action="append",
        default=[],
        metavar="NAME=KIND",
        help='sort a card yourself, e.g. --as "Welcoming Vampire=value" or '
        '--as "Exsanguinate=spell 6" (repeat as needed)',
    )
    parser.add_argument(
        "--overrides",
        dest="overrides_file",
        metavar="FILE",
        help="a file of Name=kind lines, same as --as",
    )
    parser.add_argument(
        "--commander",
        type=int,
        default=None,
        help="commander's mana value (default: from the list, else 4)",
    )
    parser.add_argument(
        "--x", type=int, default=2, help="value of X for X spells (default 2)"
    )
    parser.add_argument(
        "--sort-only", action="store_true", help="sort the cards, play no games"
    )
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="also try 3 fewer to 3 more lands (swapping spells of your most "
        "common cost)",
    )
    parser.add_argument("--games", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--offline", action="store_true", help="use card_cache.json only"
    )
    parser.add_argument(
        "--json", action="store_true", help="print the results as JSON"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Reads the list, sorts it, plays it and prints the report."""
    args = parse_args(argv)
    commanders, library = read_list(args.deck)
    if not library:
        sys.exit("no cards found in " + args.deck)
    data = lookup(commanders + library, args.offline)
    lines = list(args.as_)
    if args.overrides_file:
        with open(args.overrides_file, encoding="utf-8-sig") as overrides:
            lines += [
                line.strip()
                for line in overrides
                if line.strip() and not line.lstrip().startswith("#")
            ]
    rows = sort_deck(
        library, data, [parse_override(line) for line in lines], args.x
    )
    parts = deck_parts(rows)
    lands, tapped, fetches, ramp, draw, spells = parts
    commander = args.commander
    if commander is None:
        commander = min(
            (mana_value(data[c[0]], args.x) for c in commanders), default=4
        )
    if not args.json:
        show_sort(commanders, data, rows, parts)
        total = len(library) + len(commanders)
        if total != 100:
            print(
                f"\nNote: {total} cards in all, not 100. The sim plays a "
                "99-card library and fills or trims spells to fit."
            )
        if not commanders and args.commander is None:
            print(
                "\nNote: no commander found (put it in its own first block or "
                "under 'Commander'). Using a 4-mana commander; set it with "
                "--commander."
            )
    if args.sort_only:
        if args.json:
            print(json.dumps({"rows": rows}, indent=2))
        return
    results = [
        play_games(
            lands,
            tapped,
            fetches,
            ramp,
            draw,
            spells,
            commander,
            args.games,
            args.seed,
        ),
        play_typical(commander, args.games, args.seed),
    ]
    if args.json:
        print(
            json.dumps(
                {"rows": rows, "deck": results[0], "typical": results[1]},
                indent=2,
            )
        )
        return
    print(
        f"\n{args.games:,} games each, 12 turns, commander costs {commander}. "
        "Typical deck: 36 lands, 8 ramp, 10 draw, the videos' curve."
    )
    show_games(results, ["Your deck", "Typical deck"])
    if args.sweep and spells:
        show_sweep(parts, commander, args.games, args.seed)


if __name__ == "__main__":
    main()
