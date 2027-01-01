#!/usr/bin/env python3
"""Finds the cards the sorter may have misread, without needing a deck.

It reads every Commander card (every_card.py's download) and lists the
ones that look wrong:

    python tests/misreads.py              # the ones nobody has listed yet
    python tests/misreads.py --unread     # the ones listed but not read yet
    python tests/misreads.py --update     # save the list as it is now
    python tests/misreads.py --download   # fetch the cards and tags again

A card looks wrong in one of five ways:

    Its own text. A plain spell with no note, whose text has words for
    something the sims count (explain.LOOKS_LIKE): "draw", "into your hand",
    "add {G}", "without paying". Either no rule knows that wording, or it's
    left out on purpose.

    Its abilities, one at a time. If one of them alone gets you mana or cards
    and the whole card's note doesn't say it, it was lost behind another:
    Oracle of Mul Daya's note said that she plays extra lands, and not that
    she plays cards from the top of your library.

    Scryfall's community tags (Scryfall Tagger), a second opinion on every
    card. A card tagged as ramp that has no note, or one the sims count as
    card draw that nobody tagged as card advantage. The tags aren't an answer
    key: they count looting, wheels and an opponent's draws as draw, and
    stealing a land as ramp, which the sims don't.

    Its two readings. A card that can be a commander is read twice, by rules
    of their own: as one of the 99, and in the command zone. If only one of
    them counts its mana or its draw, or says it gets cards back, one is
    likely wrong: Jaheira, Friend of the Forest was a mana rock in a deck,
    while the commander's rules knew that only your tokens make the mana.

    Where it is. A commander waits in the command zone, never in your hand or
    graveyard, and it is "your commander". If a line that works only from
    somewhere else changes what's said of it, or its note waits for your
    commander, the line was read as if the card were one of the 99: Ith, High
    Arcanist was said to be castable with suspend, which takes a card in hand.

misreads.tsv lists every card found so far, and why the sorter is right about
each one that has been read. The rest say nothing there yet. So a new set's
cards, and any a sorter change leaves without a note, stand out as new. To go
through some: read the card (analyze.py --explain "Card"), then fix the rule
if it's wrong (never the one card), or write why it's right in the last
column. check.py misreads fails if a popular card is found and has no reason.

The first run downloads the cards and the tags (needs internet, a few
minutes) into tests/every_card/, which git ignores. Tags older than the cards
are downloaded again. CI runs it every week on
fresh ones and lists what's new on the run's page.
"""

import argparse
import functools
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(HERE))
from modules import (  # noqa: E402
    abilities,
    cardsort,
    cardtext,
    commanders,
    console,
    draw_needs,
    explain,
    finds,
    free_cards,
    notes,
    safe_write,
    scryfall,
    wording,
)
from tests import card_rows, every_card  # noqa: E402
from tests.checks import support  # noqa: E402

LIST = os.path.join(HERE, "misreads.tsv")
SAVED_TAGS = os.path.join(every_card.WORK, "tags.json")
HEADING = """\
# Cards the sorter may have misread, and why each one read so far is right.
#
# python tests/misreads.py finds them; its --update adds new ones here and
# drops those that no longer look wrong, and keeps the reasons. A card with no
# reason hasn't been read yet.
#
# Columns, tab-separated: the card; what looks wrong; why it's right.
"""
# The tags that say a card is card draw, or draws again and again.
ANY_DRAW = "card-advantage"
DRAWS_AGAIN = ("repeatable-draw", "impulse-draw")
RAMP = "ramp"
# A plain spell with one of these tags should have a note, and what each says.
NEEDS_NOTE = {
    "repeatable-draw": "draws again and again",
    RAMP: "ramp",
    "cost-reducer": "makes something cheaper",
    "theft-cast": "casts other players' cards",
    "cheat-into-play": "puts cards into play",
}
# The kinds of permanent whose draw the sims play for a commander too.
DRAWS_ON = ("engine", "value")
TAGS = (ANY_DRAW, *DRAWS_AGAIN, *(t for t in NEEDS_NOTE if t != DRAWS_AGAIN[0]))

# A line that works only from your hand or your graveyard: one that says so of
# its own card, and a keyword that does (rules 702) even without its reminder
# text. "Commander ninjutsu" is the one made for the command zone.
WORKS_ELSEWHERE = re.compile(
    r"\b(?:cast|exile|play|put|return|reveal) this card\b[^.]*\bfrom your "
    r"(?:hand|graveyard)\b"
    r"|\bdiscard (?:this card|another card named)\b"
    r"|\bthis card is in your (?:hand|graveyard|opening hand)\b"
    r"|\bif you cast (?:it|this card) from your hand\b"
    r"|^(?:\w+ )*(?:cycling|landcycling)\b"
    r"|^(?:bloodrush|channel|disturb|embalm|encore|escape|eternalize|foretell"
    r"|forecast|madness|mayhem|miracle|ninjutsu|plot|reinforce|scavenge|suspend"
    r"|transmute|unearth|warp)(?: \d+)?(?: \{| ?\u2014)",
    re.I,
)

# {tag: the names of the cards that have it}.
Tags = dict[str, set[str]]
# {card: (what looks wrong, why it's right)}.
Listed = dict[str, tuple[str, str]]


def _tags_outdated() -> bool:
    """Tells whether the saved tags are missing, or older than the cards.

    A card downloaded since then would look like one that nobody tagged: the
    banned cards did (Mana Crypt, Ancestral Recall).
    """
    if not os.path.exists(SAVED_TAGS):
        return True
    _, cards_day, _ = every_card.read_saved()
    return str(support.read_json(SAVED_TAGS)["date"]) < cards_day


def load_tags(fetch: bool = False) -> Tags:
    """Returns each tag's cards, downloading them if needed.

    Call it after every_card.load_cards, whose cards the tags have to cover.

    Args:
        fetch: Download them again even if a good copy is saved.
    """
    if fetch or _tags_outdated():
        print("downloading Scryfall's community tags (a few minutes)...")
        found = {
            tag: [
                card["name"]
                for card in scryfall.search(
                    f"otag:{tag} {every_card.EVERY_CARD}"
                )
            ]
            for tag in TAGS
        }
        safe_write.json_file(
            SAVED_TAGS, {"date": time.strftime("%Y-%m-%d"), "tags": found}
        )
    saved = support.read_json(SAVED_TAGS)
    print(f"{len(saved['tags'])} tags from Scryfall, {saved['date']}")
    return {tag: set(names) for tag, names in saved["tags"].items()}


def looks_wrong(card: scryfall.Card, tags: Tags | None = None) -> str:
    """Says what looks wrong about how a card is sorted, or "".

    Args:
        card: The card.
        tags: Scryfall's tags, or None to go by its own text alone.
    """
    kind = cardsort.classify_card(card)["kind"]
    silent = not notes.not_modeled(card, kind).text
    found = []
    if silent:
        text = cardtext.text_of(card)
        found = [
            f"mentions {label}" for label in explain.looks_counted(kind, text)
        ]
    else:
        found = unsaid(card, kind)
    if commanders.can_command(card):
        found += two_readings(card, kind, silent)
        found += out_of_place(card)
    if tags:
        has = {tag for tag, names in tags.items() if card["name"] in names}
        found += against_tags(kind, silent, has)
    return "; ".join(found)


def unsaid(card: scryfall.Card, kind: str) -> list[str]:
    """Names what a card's abilities do, one at a time, that its note doesn't.

    Args:
        card: The card, which has a note.
        kind: Its kind.
    """
    said = notes.not_modeled(card, kind).text
    if kind == "land":
        return []
    front = cardtext.front_face(card)["type_line"]
    # A rock's other abilities are read as if it weren't one.
    read_as = "spell" if kind in cardsort.RAMP else kind
    found = []
    for ability in cardtext.abilities(
        cardtext.playable_face(card)["oracle_text"]
    ):
        alone: scryfall.Card = card | {
            "oracle_text": ability,
            "type_line": front,
            "layout": "normal",
            "faces": [],
        }
        does = wording.without_unplayed(notes.gets_cards(alone, read_as))
        # One way to make mana is enough to say, a rock's is played, and a
        # card that finds a land is played as that.
        known = ("mana" in does and ("mana" in said or kind != read_as)) or (
            kind in cardsort.LAND_RAMP and re.search(r"\bland", does)
        )
        if does.removeprefix(finds.SURE) not in said and not known:
            found.append(f"an ability {does}, not in its note")
    return list(dict.fromkeys(found))


def two_readings(card: scryfall.Card, kind: str, silent: bool) -> list[str]:
    """Says where a card is read one way as a commander, and another in a deck.

    Args:
        card: A card that can be a commander.
        kind: Its kind in a deck.
        silent: Whether it has no note in a deck.
    """
    ability, said = abilities.card_ability(card, None)
    found = []
    if (kind in cardsort.MANA_RAMP) != bool(ability.get("mana")):
        found.append("makes mana in only one of its readings")
    # A draw you pay for each time counts only in a deck, which says so.
    unpaid = draw_needs.without_paid(card)[1]["kind"]
    paid = kind in DRAWS_ON and unpaid not in DRAWS_ON
    draws = bool(ability.get("draws") or ability.get("cast_draw"))
    if (kind in DRAWS_ON) != draws and not paid:
        found.append("draws in only one of its readings")
    if silent and any(
        gets in note.text
        for note in said
        for gets in (free_cards.CARDS_TO_HAND, free_cards.CARDS_BACK)
    ):
        found.append("gets cards back, which only its commander note says")
    return found


def _said(card: scryfall.Card, without: str = "") -> set[str]:
    """Returns what's said of a commander, read without a line of its text."""

    def kept(text: str) -> str:
        return "\n".join(line for line in text.split("\n") if line != without)

    read = card | {
        "oracle_text": kept(card["oracle_text"]),
        "faces": [
            face | {"oracle_text": kept(face["oracle_text"])}
            for face in card.get("faces") or []
        ],
    }
    return {
        note.text
        for note in abilities.card_ability(read, None)[1]
        # That a line doesn't work from there is right to say.
        if "from the command zone" not in note.text
    }


def out_of_place(card: scryfall.Card) -> list[str]:
    """Names a commander's lines that count, though it's never where they work.

    Args:
        card: A card that can be a commander.
    """
    now = _said(card)
    own_name = re.compile(
        "|".join(
            re.escape(name)
            for side in card["name"].split(" // ")
            for name in (side, side.split(",")[0])
        )
    )
    found = [
        f"counts as a commander: {line.split(' (')[0][:60]}"
        for line in card["oracle_text"].split("\n")
        if WORKS_ELSEWHERE.search(own_name.sub("this card", line))
        and now - _said(card, line)
    ]
    if re.search(r"depends on [^)]*\byour commander\b", "; ".join(now)):
        found.append("waits for your commander, which it is")
    return found


def against_tags(kind: str, silent: bool, has: set[str]) -> list[str]:
    """Says where a card's kind and note disagree with its tags.

    Args:
        kind: Its kind.
        silent: Whether it has no note.
        has: Its tags, of those in TAGS.
    """
    if kind == "spell" and silent:
        return [
            f"tagged: {says}" for tag, says in NEEDS_NOTE.items() if tag in has
        ]
    if kind in cardsort.DRAW and ANY_DRAW not in has:
        return ["counts as card draw, not tagged"]
    if kind == "engine" and not has.intersection(DRAWS_AGAIN):
        return ["counts as drawing every turn, not tagged"]
    if kind in cardsort.RAMP and RAMP not in has:
        return ["counts as ramp, not tagged"]
    return []


def read_list() -> Listed:
    """Reads misreads.tsv."""
    listed = {}
    with open(LIST, encoding="utf-8") as saved:
        for line in saved:
            if line.strip() and not line.startswith("#"):
                name, looks, why = line.rstrip("\n").split("\t")
                listed[name] = (looks, why)
    return listed


def write_list(found: dict[str, str], listed: Listed) -> None:
    """Saves what looks wrong now, keeping the reasons written before."""
    lines = [
        f"{name}\t{looks}\t{listed.get(name, ('', ''))[1]}\n"
        for name, looks in sorted(found.items())
    ]
    with open(LIST, "w", encoding="utf-8", newline="\n") as out:
        out.write(HEADING + "".join(lines))


def find(
    cards: dict[str, scryfall.Card], tags: Tags | None = None
) -> dict[str, str]:
    """Returns {card: what looks wrong}, without the ones judged already.

    A card in judgments.tsv has its reason there.
    """
    judged = {fields[0] for fields in support.read_judgments()}
    unjudged = {
        name: card for name, card in cards.items() if name not in judged
    }
    found = every_card.on_every_core(
        functools.partial(looks_wrong, tags=tags), unjudged
    )
    return {name: looks for name, looks in found.items() if looks}


def _lines(
    title: str,
    names: list[str],
    found: dict[str, str],
    cards: dict[str, scryfall.Card],
) -> list[str]:
    """Lists cards that look wrong, each with how it's sorted."""
    lines = [f"{title}: {len(names)}"]
    for name in names[: card_rows.SHOWN]:
        row = card_rows.show(card_rows.card_row(cards[name]))
        lines.append(f"    {name}: {row} | {found[name]}")
    if len(names) > card_rows.SHOWN:
        lines.append(f"    ... and {len(names) - card_rows.SHOWN} more")
    return lines


def main() -> None:
    """Lists the cards that look wrong and aren't in misreads.tsv."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="fetch every card and tag from Scryfall again",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="save what's found in misreads.tsv, keeping its reasons",
    )
    parser.add_argument(
        "--unread",
        action="store_true",
        help="list the cards in misreads.tsv with no reason yet",
    )
    args = parser.parse_args()
    cards = every_card.load_cards(args.download)
    found = find(cards, load_tags(args.download))
    # A reason holds while the card looks wrong in the same way.
    listed = {
        name: row
        for name, row in read_list().items()
        if row[0] == found.get(name)
    }
    unread = [
        name for name in sorted(found) if not listed.get(name, ("", ""))[1]
    ]
    new = [name for name in unread if name not in listed]
    report = (
        _lines("Listed, not read yet", unread, found, cards)
        if args.unread
        else _lines("Not in misreads.tsv yet", new, found, cards)
    )
    every_card.show_report(
        [
            *report,
            f"misreads: {len(found)} cards look wrong; "
            f"{len(found) - len(unread)} were read and are right, "
            f"{len(unread)} not read yet, {len(new)} of them new",
        ]
    )
    if args.update:
        write_list(found, listed)
        print(f"saved {os.path.relpath(LIST)}")


if __name__ == "__main__":
    main()
