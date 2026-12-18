#!/usr/bin/env python3
"""Compares the card sorter with Scryfall's community tags (Scryfall Tagger).

It finds cards the sorter gets wrong without reading 30,000 cards by hand:

    python tools/tests/tag_check.py    # writes tools/tests/tag_check/*.txt

It sorts every card in all_cards.json.gz (see check.py --save-all-cards),
fetches the names under each tag (needs internet, about a minute), and writes
four lists, one card per entry with its text:

    ramp_missed.txt  tagged mana rock, mana dork or land ramp; sorted as
                     neither ramp nor "mana the sims don't play"
    ramp_extra.txt   sorted as ramp; no ramp or mana tag at all
    draw_missed.txt  tagged repeatable, burst or impulse draw; not sorted as
                     draw
    draw_extra.txt   sorted as draw; no draw or card-advantage tag at all

The tags aren't an answer key: they count looting, wheels and an opponent's
draws as draw, and stealing a land as ramp, which the sims don't. Read the
lists for wordings the sorter misses, fix the rule (not one card), and run
check.py, whose every-card check shows what else the fix moved.
"""

import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from tools import classify, console, scryfall  # noqa: E402

OUT = os.path.join(HERE, "tag_check")
TAGS = [
    "ramp",
    "mana-rock",
    "mana-dork",
    "land-ramp",
    "mana-producer",
    "ritual",
    "cost-reducer",
    "extra-land",
    "draw",
    "repeatable-draw",
    "burst-draw",
    "cantrip",
    "impulse-draw",
    "card-advantage",
]
RAMP_KINDS = {"sol", "rock", "dork", "growth", "cultivate"}


def tagged(tag: str) -> set[str]:
    """Returns the names of the Commander-legal cards with a Scryfall tag."""
    return {card["name"] for card in scryfall.search(f"otag:{tag} f:commander")}


def main() -> None:
    """Sorts every card, fetches the tags and writes the four lists."""
    console.utf8_output()
    with gzip.open(
        os.path.join(HERE, "all_cards.json.gz"), "rt", encoding="utf-8"
    ) as packed:
        cards = json.load(packed)["cards"]
    tags = {tag: tagged(tag) for tag in TAGS}
    ours = {}
    for name, card in cards.items():
        kind = classify.classify_card(card)["kind"]
        ours[name] = (kind, classify.not_modeled(card, kind))
    nonland = [
        name
        for name in cards
        if ours[name][0] != "land"
        and "Land" not in cards[name]["type_line"].split("//")[0]
    ]
    mana = tags["mana-rock"] | tags["mana-dork"] | tags["land-ramp"]
    any_mana = mana.union(
        *(
            tags[tag]
            for tag in (
                "ramp",
                "mana-producer",
                "ritual",
                "cost-reducer",
                "extra-land",
            )
        )
    )
    draw = tags["repeatable-draw"] | tags["burst-draw"] | tags["impulse-draw"]
    any_draw = draw.union(
        *(tags[tag] for tag in ("draw", "cantrip", "card-advantage"))
    )
    lists = {
        "ramp_missed": [
            n
            for n in nonland
            if n in mana and ours[n][0] not in RAMP_KINDS and not ours[n][1]
        ],
        "ramp_extra": [
            n for n in nonland if ours[n][0] in RAMP_KINDS and n not in any_mana
        ],
        "draw_missed": [
            n for n in nonland if n in draw and ours[n][0] not in classify.DRAW
        ],
        "draw_extra": [
            n
            for n in nonland
            if ours[n][0] in classify.DRAW and n not in any_draw
        ],
    }
    os.makedirs(OUT, exist_ok=True)
    for list_name, names in lists.items():
        with open(
            os.path.join(OUT, list_name + ".txt"), "w", encoding="utf-8"
        ) as out:
            for name in sorted(names):
                kind, note = ours[name]
                card_tags = " ".join(tag for tag in TAGS if name in tags[tag])
                text = classify.text_of(
                    classify.playable_face(cards[name])
                ).replace("\n", " / ")
                sorted_as = kind + (f" [{note}]" if note else "")
                out.write(
                    f"{name} | sorted: {sorted_as} | tags: {card_tags}\n"
                    f"    {text}\n"
                )
        path = os.path.relpath(os.path.join(OUT, list_name))
        print(f"{list_name}: {len(names)} cards -> {path}.txt")


if __name__ == "__main__":
    main()
