#!/usr/bin/env python3
"""
Adds cards' rules text from Scryfall to cards.json, so the sim can read them.

    python3 fetch_cards.py decklist.txt               # every card in a list
    python3 fetch_cards.py --name "Warleader's Call"  # one card

A card's text alone doesn't teach the sim to play it: a new card also needs
a line in sisko.py (CREATURE_INFO, PRIORITY, DAMAGE_CARDS...) saying what it does.
Cards the sim has no rule for are cast and then do nothing.

Needs internet access. Only uses the Python standard library.
"""
import argparse
import json
import os
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "cards.json")


def fetch(names):
    cards, missing = {}, []
    for start in range(0, len(names), 70):
        batch = names[start:start + 70]
        body = json.dumps({"identifiers": [{"name": name} for name in batch]}).encode()
        request = urllib.request.Request(
            "https://api.scryfall.com/cards/collection", body,
            {"Content-Type": "application/json", "Accept": "application/json",
             "User-Agent": "commander-land-sim/1.0"})
        response = json.load(urllib.request.urlopen(request))
        for card in response["data"]:
            faces = card.get("card_faces") or [card]
            cards[card["name"]] = {
                "mana_cost": card.get("mana_cost") or faces[0].get("mana_cost", ""),
                "cmc": card["cmc"], "type_line": card["type_line"],
                "oracle_text": card.get("oracle_text") or " // ".join(
                    face.get("oracle_text", "") for face in faces),
                "power": card.get("power"), "toughness": card.get("toughness"),
                "produced_mana": card.get("produced_mana", []),
                "game_changer": card.get("game_changer", False)}
        missing += [entry.get("name") for entry in response.get("not_found", [])]
        time.sleep(0.2)            # Scryfall asks for 50-100 ms between requests
    return cards, missing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("list", nargs="?")
    parser.add_argument("--name", action="append", default=[])
    args = parser.parse_args()
    names = list(args.name)
    if args.list:
        for line in open(args.list, encoding="utf-8"):
            line = line.strip()
            if line:
                names.append(line.split(" ", 1)[1].split(" (")[0].strip())
    with open(PATH, encoding="utf-8") as cards_file:
        known_cards = json.load(cards_file)
    new_names = sorted({name for name in names if name not in known_cards})
    if not new_names:
        print("cards.json already has them all")
        return
    fetched, missing = fetch(new_names)
    known_cards.update(fetched)
    with open(PATH, "w", encoding="utf-8") as cards_file:
        json.dump(known_cards, cards_file, indent=1, ensure_ascii=False, sort_keys=True)
    print(f"added {len(fetched)}: {', '.join(sorted(fetched))}")
    if missing:
        print(f"Scryfall doesn't know {missing}. Printings with another printed name "
              f"(S.H.I.E.L.D. Spy Satellite is Fellwar Stone) need the card's real name.")


if __name__ == "__main__":
    main()
