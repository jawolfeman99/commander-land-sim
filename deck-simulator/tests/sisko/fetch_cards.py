#!/usr/bin/env python3
"""Adds cards' rules text from Scryfall to cards.json, so the sim can read them.

    python3 fetch_cards.py decklist.txt               # every card in a list
    python3 fetch_cards.py --name "Warleader's Call"  # one card

A card's text alone doesn't teach the sim to play it: a new card also needs
a line in sisko.py (CREATURE_INFO, PRIORITY, DAMAGE_CARDS...) saying what it
does. Cards the sim has no rule for are cast and then do nothing.

Needs internet access. Only uses the Python standard library.
"""

import argparse
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder (two up), so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from modules import console, safe_write, scryfall  # noqa: E402

PATH = os.path.join(HERE, "cards.json")


def card_entry(card: scryfall.Card) -> dict[str, Any]:
    """Returns the fields sisko.py reads from a card as Scryfall sends it."""
    faces = card.get("card_faces") or [card]
    return {
        "mana_cost": card.get("mana_cost") or faces[0].get("mana_cost", ""),
        "cmc": card["cmc"],
        "type_line": card["type_line"],
        "oracle_text": card.get("oracle_text")
        or " // ".join(face.get("oracle_text", "") for face in faces),
        "power": card.get("power"),
        "toughness": card.get("toughness"),
        "produced_mana": card.get("produced_mana", []),
        "game_changer": card.get("game_changer", False),
    }


def fetch(
    names: list[str],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Fetches cards from Scryfall by exact name, scryfall.BATCH at a time.

    Returns:
        ({card name: its cards.json entry}, the names Scryfall doesn't know).
    """
    cards, missing = {}, []
    for start in range(0, len(names), scryfall.BATCH):
        batch = names[start : start + scryfall.BATCH]
        response = scryfall.get_json(
            f"{scryfall.API}/cards/collection",
            {"identifiers": [{"name": name} for name in batch]},
        )
        for card in response["data"]:
            cards[card["name"]] = card_entry(card)
        missing += [
            entry.get("name") for entry in response.get("not_found", [])
        ]
    return cards, missing


def list_names(path: str) -> list[str]:
    """Returns the card names in a list of "1 Card Name (SET) 123" lines."""
    with open(path, encoding="utf-8") as list_file:
        lines = [line.strip() for line in list_file]
    return [
        line.split(" ", 1)[1].split(" (")[0].strip() for line in lines if line
    ]


def main() -> None:
    """Fetches the named cards that cards.json doesn't have yet."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("list", nargs="?", help="a decklist file")
    parser.add_argument(
        "--name", action="append", default=[], help="one card's exact name"
    )
    args = parser.parse_args()
    names = list(args.name) + (list_names(args.list) if args.list else [])
    with open(PATH, encoding="utf-8") as cards_file:
        known_cards = json.load(cards_file)
    new_names = sorted({name for name in names if name not in known_cards})
    if not new_names:
        print("cards.json already has them all")
        return
    fetched, missing = fetch(new_names)
    known_cards.update(fetched)
    # All at once, so a Ctrl-C can't leave cards.json half written.
    safe_write.text_file(
        PATH,
        json.dumps(known_cards, indent=1, ensure_ascii=False, sort_keys=True),
    )
    print(f"added {len(fetched)}: {', '.join(sorted(fetched))}")
    if missing:
        print(
            f"Scryfall doesn't know {missing}. Printings with another printed "
            f"name (S.H.I.E.L.D. Spy Satellite is Fellwar Stone) need the "
            f"card's real name."
        )


if __name__ == "__main__":
    main()
