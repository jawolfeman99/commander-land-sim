#!/usr/bin/env python3
"""
Adds cards' rules text from Scryfall to cards.json, so the sim can read them.

    python3 fetch_cards.py decklist.txt               # every card in a list
    python3 fetch_cards.py --name "Warleader's Call"  # one card

A card's text alone doesn't teach the sim to play it: a new card also needs
a line in sisko.py (CREATURE, PRIORITY, DAMAGE...) saying what it does.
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
    for i in range(0, len(names), 70):
        body = json.dumps({"identifiers": [{"name": n} for n in names[i:i + 70]]}).encode()
        req = urllib.request.Request(
            "https://api.scryfall.com/cards/collection", body,
            {"Content-Type": "application/json", "Accept": "application/json",
             "User-Agent": "commander-land-sim/1.0"})
        d = json.load(urllib.request.urlopen(req))
        for c in d["data"]:
            faces = c.get("card_faces") or [c]
            cards[c["name"]] = {
                "mana_cost": c.get("mana_cost") or faces[0].get("mana_cost", ""),
                "cmc": c["cmc"], "type_line": c["type_line"],
                "oracle_text": c.get("oracle_text") or " // ".join(
                    f.get("oracle_text", "") for f in faces),
                "power": c.get("power"), "toughness": c.get("toughness"),
                "produced_mana": c.get("produced_mana", []),
                "game_changer": c.get("game_changer", False)}
        missing += [m.get("name") for m in d.get("not_found", [])]
        time.sleep(0.2)            # Scryfall asks for 50-100 ms between requests
    return cards, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("list", nargs="?")
    ap.add_argument("--name", action="append", default=[])
    a = ap.parse_args()
    names = list(a.name)
    if a.list:
        for line in open(a.list, encoding="utf-8"):
            line = line.strip()
            if line:
                names.append(line.split(" ", 1)[1].split(" (")[0].strip())
    with open(PATH, encoding="utf-8") as f:
        have = json.load(f)
    want = sorted({n for n in names if n not in have})
    if not want:
        print("cards.json already has them all")
        return
    got, missing = fetch(want)
    have.update(got)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(have, f, indent=1, ensure_ascii=False, sort_keys=True)
    print(f"added {len(got)}: {', '.join(sorted(got))}")
    if missing:
        print(f"Scryfall doesn't know {missing}. Printings with another printed name "
              f"(S.H.I.E.L.D. Spy Satellite is Fellwar Stone) need the card's real name.")


if __name__ == "__main__":
    main()
