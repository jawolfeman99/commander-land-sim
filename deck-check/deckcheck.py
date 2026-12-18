#!/usr/bin/env python3
"""Checks your own Commander deck: sorts its cards and plays it out.

Reads a plain text deck list, the kind Moxfield, Archidekt and most deck
sites export ("1 Sol Ring (TRC) 499"), the same way ../analyze.py does
(../tools/): card data from Scryfall (https://scryfall.com), kept in
../tools/card_cache.json so each card is looked up once, and the same card
sorting. The games use the mana curve episode's engine (../curve/curve.py)
with a random land search, next to the videos' typical deck.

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
the sims play differently from how it works. Fix any card with --as
"Name=kind" (or a file of such lines with --overrides).

../analyze.py runs the deck through every sim and checks bans and colors;
this is the curve engine alone, with a side-by-side table and a land sweep.

Requires only the Python standard library (and an internet connection the
first time each card is looked up).
"""

import argparse
import collections
import json
import os
import random
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
sys.path.insert(0, os.path.join(HERE, ".."))
import curve  # noqa: E402
from tools import classify, console, deckfile, scryfall  # noqa: E402

# A deck in the sim's terms: lands, tapped, fetches, ramp, draw, curve.
Parts = tuple[
    int, int, int, dict[str, int], dict[str, int], collections.Counter[int]
]

LAND, TAPLAND, FETCH, SPELL = "land", "tapland", "fetch", "spell"
KINDS = (LAND, TAPLAND, FETCH, *curve.RAMP, *curve.DRAWS, SPELL)
# deck-check's own land kinds, as the classifier's overrides spell them.
LAND_OVERRIDES = {TAPLAND: "land tapped", FETCH: "land fetch"}
# The curve's top bucket: spells costing this or more play as this.
CURVE_TOP = classify.CURVE_TOP
# Turns each game is played for.
TURNS = 12
# The videos' typical deck: lands, ramp and draw.
TYPICAL_LANDS, TYPICAL_RAMP, TYPICAL_DRAW = 36, 8, 10
# --sweep tries this many lands fewer and more than the deck has.
SWEEP = 3


# ------------------------------------------------------------ the deck


def read_deck(path: str) -> deckfile.ParsedList:
    """Reads the list, stopping with a message if there's no such file."""
    if not os.path.isfile(path):
        sys.exit(f"There's no file '{path}' (looked in {os.getcwd()}).")
    parsed = deckfile.read(path)
    if not deckfile.all_names(parsed):
        sys.exit("no cards found in " + path)
    return parsed


def overrides_from(
    lines: list[str], path: str | None, names: list[str]
) -> dict[str, str]:
    """Reads --as lines and an --overrides file into classify's overrides.

    Args:
        lines: "Name=kind" or "Name=spell 6" from --as.
        path: A file of such lines, or None.
        names: The deck's card names, to catch a misspelled --as.

    Returns:
        {lowercase card name: "kind flags"}, as classify.build takes them.
    """
    overrides = classify.read_overrides(path)
    in_deck = {name.lower() for name in names}
    for line in lines:
        if "=" not in line:
            sys.exit(f"--as needs Name=kind, got '{line}'")
        name, spec = (part.strip() for part in line.rsplit("=", 1))
        if name.lower() not in in_deck:
            sys.exit(f"--as names '{name}', which isn't in the deck")
        overrides[name.lower()] = spec
    for name, spec in overrides.items():
        words = spec.lower().replace(":", " ").split()
        if not words or words[0] not in KINDS:
            sys.exit(
                f"unknown kind '{spec}' for {name}. Kinds: {', '.join(KINDS)}"
            )
        if words[0] in LAND_OVERRIDES:
            overrides[name] = " ".join([LAND_OVERRIDES[words[0]], *words[1:]])
        else:
            overrides[name] = " ".join(words)
    return overrides


def shown_kind(entry: classify.Entry) -> str:
    """Names a card's kind the way this report groups them."""
    if entry["kind"] != LAND:
        return str(entry["kind"])
    if entry["fetch"]:
        return FETCH
    return TAPLAND if entry["tapped"] else LAND


def deck_parts(profile: classify.Profile) -> Parts:
    """Counts the sorted deck in the sim's terms.

    Returns:
        (lands, tapped lands, fetches, {ramp kind: count}, {draw kind:
        count}, other spells by mana value, CURVE_TOP and up together).
    """
    ramp = {
        curve.SOL: profile["sol"],
        curve.DORK: profile["dorks"],
        curve.ROCK: profile["rocks"],
        curve.GROWTH: profile["growth"],
        curve.CULT: profile["cult"],
    }
    draw = {kind: profile[kind] for kind in curve.DRAWS}
    spells: collections.Counter[int] = collections.Counter(profile["curve"])
    return (
        profile["lands"],
        profile["tapped"],
        profile["fetches"],
        ramp,
        draw,
        spells,
    )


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
    turns: int = TURNS,
) -> dict[str, Any]:
    """Plays a deck with curve.py's engine and averages the games."""
    deck = curve.build_deck(
        lands, ramp, draw, dict(spells), tapped=tapped, fetches=fetches
    )
    return _play(deck, commander, games, seed, turns)


def play_typical(commander: int, games: int, seed: int) -> dict[str, Any]:
    """Plays the videos' typical deck: 36 lands, 8 ramp, 10 draw."""
    deck = curve.build_deck(
        TYPICAL_LANDS,
        curve.ramp_mix(TYPICAL_RAMP),
        curve.draw_mix(TYPICAL_DRAW),
    )
    return _play(deck, commander, games, seed, TURNS)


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
    commander: list[str],
    cards: dict[str, scryfall.Card],
    entries: list[classify.Entry],
    parts: Parts,
) -> None:
    """Prints the sorted deck, and the cards the sims play differently."""
    lands, tapped, fetches, ramp, draw, spells = parts
    names = ", ".join(
        cards[name]["name"] if name in cards else name for name in commander
    )
    print(f"Commander: {names or 'none found'}")
    print(
        f"Library: {sum(entry['qty'] for entry in entries)} cards. {lands} "
        f"lands ({tapped} enter tapped, {fetches} fetchlands), "
        f"{sum(ramp.values())} ramp, {sum(draw.values())} draw, "
        f"{sum(spells.values())} other spells."
    )
    if spells:
        average = sum(k * v for k, v in spells.items()) / sum(spells.values())
        print(
            "Other spells by mana value: "
            + "  ".join(
                f"{cost}{'+' if cost == CURVE_TOP else ''}: {count}"
                for cost, count in sorted(spells.items())
            )
            + f"  (average {average:.2f})"
        )
    print()
    for kind in KINDS:
        group = [entry for entry in entries if shown_kind(entry) == kind]
        if not group or kind == SPELL:
            continue
        print(f"{kind} ({sum(entry['qty'] for entry in group)}):")
        for entry in group:
            real = (
                f" ({entry['name']})"
                if entry["name"].lower() != entry["listed_as"].lower()
                else ""
            )
            print(
                f"    {entry['listed_as']}{real}"
                + (f" x{entry['qty']}" if entry["qty"] > 1 else "")
                + (
                    f"  [{entry['not_modeled']}]"
                    if entry["not_modeled"]
                    else ""
                )
            )
    odd = [
        entry
        for entry in entries
        if entry["kind"] == SPELL and entry["not_modeled"]
    ]
    if odd:
        print(
            "\nCounted as plain spells, but they do more than the sim plays "
            '(fix with --as "Name=kind"):'
        )
        for entry in odd:
            print(
                f"    {entry['listed_as']} (MV {entry['mv']}): "
                f"{entry['not_modeled']}"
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
    for change in range(-SWEEP, SWEEP + 1):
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
        help="commander's mana value (default: from the list, else "
        f"{classify.TYPICAL_COMMANDER})",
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
        "--offline",
        action="store_true",
        help="use the card cache only (../tools/card_cache.json)",
    )
    parser.add_argument(
        "--json", action="store_true", help="print the results as JSON"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Reads the list, sorts it, plays it and prints the report."""
    console.utf8_output()
    args = parse_args(argv)
    parsed = read_deck(args.deck)
    names = deckfile.all_names(parsed)
    log = (lambda _: None) if args.json else print
    try:
        cards = scryfall.lookup(names, offline=args.offline, log=log)
    except scryfall.UnreachableError as error:
        sys.exit(f"{error}\n(--offline runs with the cached cards only.)")
    commander = classify.find_commander(parsed, cards, None)
    overrides = overrides_from(args.as_, args.overrides_file, names)
    entries, profile = classify.build(parsed, cards, commander, overrides)
    if not entries:
        sys.exit("none of the cards were found")
    parts = deck_parts(profile)
    lands, tapped, fetches, ramp, draw, spells = parts
    cost = args.commander or profile["commander"]
    if not args.json:
        show_sort(commander, cards, entries, parts)
        missing = sorted({name for name in names if name not in cards})
        if missing:
            print(f"\nSkipped, not found: {', '.join(missing)}")
        total = profile["cards"] + len(commander)
        if total != deckfile.STANDARD_DECK_SIZE:
            print(
                f"\nNote: {total} cards in all, not "
                f"{deckfile.STANDARD_DECK_SIZE}. The sim plays a "
                f"{deckfile.SIM_LIBRARY}-card library and fills or trims "
                f"spells to fit."
            )
        if not commander and args.commander is None:
            print(
                "\nNote: no commander found (mark it in the list, or put it "
                "under 'Commander'). Using a "
                f"{classify.TYPICAL_COMMANDER}-mana commander; set its cost "
                "with --commander."
            )
    if args.sort_only:
        if args.json:
            print(json.dumps({"rows": entries}, indent=2))
        return
    results = [
        play_games(
            lands,
            tapped,
            fetches,
            ramp,
            draw,
            spells,
            cost,
            args.games,
            args.seed,
        ),
        play_typical(cost, args.games, args.seed),
    ]
    if args.json:
        print(
            json.dumps(
                {"rows": entries, "deck": results[0], "typical": results[1]},
                indent=2,
            )
        )
        return
    print(
        f"\n{args.games:,} games each, {TURNS} turns, commander costs {cost}. "
        f"Typical deck: {TYPICAL_LANDS} lands, {TYPICAL_RAMP} ramp, "
        f"{TYPICAL_DRAW} draw, the videos' curve."
    )
    show_games(results, ["Your deck", "Typical deck"])
    if args.sweep and spells:
        show_sweep(parts, cost, args.games, args.seed)


if __name__ == "__main__":
    main()
