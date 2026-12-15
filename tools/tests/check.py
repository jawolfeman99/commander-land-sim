#!/usr/bin/env python3
"""
Checks that the decklist reader and the card sorter still read the test
decks the way they did. Run it after any change to tools/deckfile.py or
tools/classify.py:

    python tools/tests/check.py              # compare with expected/
    python tools/tests/check.py --update     # accept the new results
    python tools/tests/check.py --save-cards # refresh cards.json from the cache

Needs no internet: tools/tests/cards.json holds the Scryfall data of every
card in decks/ (just the fields the sorter reads). Each test deck was sent in
to catch a bug: the comments in CASES say which. When a check fails, read the
diff: if the new sorting is right, run --update and commit expected/ with the
code change.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from tools import classify, deckfile, scryfall  # noqa: E402

DECKS = os.path.join(HERE, "decks")
EXPECTED = os.path.join(HERE, "expected")
CARDS = os.path.join(HERE, "cards.json")
CARD_FIELDS = ("name", "mana_cost", "cmc", "type_line", "oracle_text", "faces", "layout",
               "color_identity")

# case name: (decklist, options). Options: "commander" (like --commander),
# "overrides" (an overrides file in decks/).
CASES = {
    # Arena format: Commander/Deck headers, set codes, foil tags.
    "atraxa_arena": ("atraxa_arena.txt", {}),
    # Moxfield export with the commander last, and an overrides file.
    "sisko_moxfield": ("sisko_moxfield.txt", {"overrides": "sisko_overrides.txt"}),
    # 84 lands: paid fetches (Urza's Cave), reminder text (Dredge, Transmute),
    # land swaps that aren't ramp (Crop Rotation), a 9-mana "ramp" spell.
    "lands_arixmethes": ("lands_arixmethes.txt", {}),
    # Commander after a SIDEBOARD section, a made-up card name, draw as a
    # trigger's condition (Psychic Corrosion), Master of Lake-town.
    "mothman_sideboard": ("mothman_sideboard.txt", {}),
    # A count on its own line ("1" then "Counterspell"), no commander set apart.
    "jasper_no_commander": ("jasper_counterspell.txt", {}),
    # The same list with a commander named: Counterspell is off-color.
    "jasper_off_color": ("jasper_counterspell.txt", {"commander": ["Prosper, Tome-Bound"]}),
    # The real list: Laughing Jasper Flint found from the last block.
    "jasper_flint": ("jasper_flint.txt", {}),
    # "Each player draws", Faerie Mastermind, Stock Up, Growth Spiral, 3-mana dorks.
    "bumbleflower": ("bumbleflower.txt", {}),
    # Alternate printed names (NOT A WOLF is Tovolar), a spell that grants a
    # draw (Unnatural Moonrise), "draw cards equal to".
    "tovolar_flavor_name": ("tovolar_flavor_name.txt", {}),
}

# Reader-only cases: list text -> (blocks, commander header) it must give.
PARSE_CASES = [
    ("2\nForest\n1 Sol Ring\n3x\n\nIsland\n4x Swamp",
     [[[2, "Forest"], [1, "Sol Ring"]], [[1, "Island"], [4, "Swamp"]]], None),
    ("1 Sol Ring\n\nSIDEBOARD:\n1 Duress\n\n1 Atraxa, Praetors' Voice",
     [[[1, "Sol Ring"]], [[1, "Atraxa, Praetors' Voice"]]], None),
    ("Commander\n1 Atraxa, Praetors' Voice\n\nDeck\n1 Sol Ring (C21) 263 *F*\nSB: 1 Duress",
     [[[1, "Sol Ring"]]], ["Atraxa, Praetors' Voice"]),
    ("1x Sol Ring\nCommand Tower\n// comment\n1 Arcane Signet",
     [[[1, "Sol Ring"], [1, "Command Tower"]], [[1, "Arcane Signet"]]], None),
]


def deck_names():
    names = set()
    for list_file, options in CASES.values():
        parsed = deckfile.read(os.path.join(DECKS, list_file))
        names.update(deckfile.all_names(parsed), options.get("commander", []))
    return sorted(names)


def save_cards():
    """Copy every test deck's cards from the Scryfall cache (fetching any it lacks)."""
    found = scryfall.lookup(deck_names())
    slim = {name: {field: card.get(field) for field in CARD_FIELDS}
            for name, card in sorted(found.items())}
    with open(CARDS, "w", encoding="utf-8", newline="\n") as cards_file:
        json.dump(slim, cards_file, indent=1, ensure_ascii=False, sort_keys=True)
        cards_file.write("\n")
    print(f"wrote {len(slim)} cards to {os.path.relpath(CARDS)}")


def read_case(list_file, options, cards):
    """What analyze.py would make of this list, as plain data."""
    parsed = deckfile.read(os.path.join(DECKS, list_file))
    named = options.get("commander")
    commander = classify.find_commander(parsed, cards, named)
    overrides = classify.read_overrides(
        os.path.join(DECKS, options["overrides"]) if "overrides" in options else None)
    entries, profile = classify.build(parsed, cards, commander, overrides)
    names = deckfile.all_names(parsed) + list(named or [])
    return {
        "commander": commander,
        "not_found": sorted({name for name in names if name not in cards}),
        "off_color": classify.outside_colors(entries, cards, commander) if commander else [],
        "profile": profile,
        "cards": {entry["listed_as"]: " ".join(
            [entry["kind"]] + [flag for flag in ("tapped", "fetch") if entry[flag]])
            + f" x{entry['qty']}" * (entry["qty"] > 1) for entry in entries},
    }


def differences(expected, actual):
    lines = []
    for key in ("commander", "not_found", "off_color"):
        if expected[key] != actual[key]:
            lines.append(f"{key}: {expected[key]} -> {actual[key]}")
    for key in sorted(set(expected["profile"]) | set(actual["profile"])):
        before, after = expected["profile"].get(key), actual["profile"].get(key)
        if isinstance(before, float) or isinstance(after, float):
            same = before is not None and after is not None and abs(before - after) < 1e-9
        else:
            same = before == after
        if not same:
            if isinstance(before, dict) and isinstance(after, dict):   # the curve
                before = {cost: before[cost] for cost in sorted(before, key=int)}
                after = {cost: after[cost] for cost in sorted(after, key=int)}
            lines.append(f"profile {key}: {before} -> {after}")
    for name in sorted(set(expected["cards"]) | set(actual["cards"])):
        before, after = expected["cards"].get(name), actual["cards"].get(name)
        if before != after:
            lines.append(f"{name}: {before or 'not in deck'} -> {after or 'not in deck'}")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--update", action="store_true", help="accept the current results")
    parser.add_argument("--save-cards", action="store_true",
                        help="rebuild cards.json from the Scryfall cache")
    args = parser.parse_args()
    if args.save_cards:
        save_cards()
    with open(CARDS, encoding="utf-8") as cards_file:
        cards = json.load(cards_file)

    failures = 0
    for text, blocks, commander in PARSE_CASES:
        parsed = json.loads(json.dumps(deckfile.parse(text)))      # tuples -> lists
        if parsed["blocks"] != blocks or parsed["commander"] != commander:
            failures += 1
            print(f"FAIL reading {text!r}:\n    got {parsed}\n    expected blocks {blocks}, "
                  f"commander {commander}")
    print(f"reader: {len(PARSE_CASES) - failures} of {len(PARSE_CASES)} lists read right")

    os.makedirs(EXPECTED, exist_ok=True)
    for case, (list_file, options) in CASES.items():
        actual = json.loads(json.dumps(read_case(list_file, options, cards)))
        path = os.path.join(EXPECTED, case + ".json")
        if args.update or not os.path.exists(path):
            with open(path, "w", encoding="utf-8", newline="\n") as expected_file:
                json.dump(actual, expected_file, indent=1, ensure_ascii=False, sort_keys=True)
                expected_file.write("\n")
            print(f"saved  {case}")
            continue
        with open(path, encoding="utf-8") as expected_file:
            expected = json.load(expected_file)
        changes = differences(expected, actual)
        if changes:
            failures += 1
            print(f"FAIL   {case}:")
            for line in changes:
                print("    " + line)
        else:
            print(f"ok     {case}")
    if failures:
        print(f"\n{failures} failed. If the new results are right: "
              f"python tools/tests/check.py --update")
        sys.exit(1)


if __name__ == "__main__":
    main()
