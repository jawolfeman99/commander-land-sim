"""Reads a Commander decklist in the usual text formats.

    Moxfield            1 Sol Ring (FDC) 286 *F*
    Archidekt           1x Sol Ring (FDC) 286 [Ramp] ^Have,#37d67a^
    MTG Arena           About / Commander / Deck headers, 1 Sol Ring (FDC) 286
    TappedOut           1x Sol Ring, the commander marked *CMDR*
    Marked at the end   1 Kratos, God of War (SLD) 2207 (Commander)
    MTGO / plain        1 Sol Ring, 1x Sol Ring, or just Sol Ring
    MTGO .dek           XML: <Cards Quantity="1" Sideboard="false" ... />

Set codes, collector numbers and foil tags are dropped. The commander comes
from a "Commander" header, an Archidekt [Commander] category, TappedOut's
*CMDR*, a "(Commander)" at the end of the line, or from a block of one or two
cards set apart by blank lines (Moxfield puts it first or last); commanders.py
checks that it's legendary once it has the card data. Sideboard and
maybeboard sections are skipped up to the next blank line or header: Moxfield
puts the commander in its own block right after the sideboard.

Typical use:

    parsed = deckfile.read("mydeck.txt")
    names = deckfile.all_names(parsed)
"""

import html
import math
import re
from typing import TypedDict

from modules import plain_text


class ParsedList(TypedDict, total=False):
    """A decklist as read, before any card is looked up.

    Attributes:
        blocks: Runs of (quantity, name) between blank lines, in file order.
        commander: The commander(s) the list marks, or None if it marks none.
        companion: Cards listed under a "Companion" header.
        arena: True for an MTG Arena export (it has an "About" header).
        copies: Set only when the list held the whole deck several times
            over; how many times (see one_copy_each).
        commander_from: Set by commanders.listed_first_or_last when it took the
            first or last line as the commander: "first" or "last".
        name: The deck's own name, only there if the list gives one (see
            DECK_NAME).
        url: The deck's page on a deck site, only there if a line of the list
            is a web address.
    """

    blocks: list[list[tuple[int, str]]]
    commander: list[str] | None
    companion: list[str]
    arena: bool
    copies: int
    commander_from: str
    name: str
    url: str


# A Commander deck by the standard rules: the commander and 99 others. Some
# commanders change it (deckbuilding.deck_rules reads those).
STANDARD_DECK_SIZE = 100
# The library every sim plays, whatever the deck's size: a bigger or smaller
# deck is scaled to it (classify.fit_to).
SIM_LIBRARY = STANDARD_DECK_SIZE - 1
# Longer than any card line can be (the longest card name is 141
# characters): a longer line is skipped, which also keeps every regex below
# fast whatever text is pasted.
MAX_LINE = 1000
# More copies than a deck can hold; a bigger count is read as this.
MAX_COPIES = 999
# "4 Island", "4x Island" or "Island".
LINE = re.compile(r"^\s*(?:(\d+)\s*x?\s+)?(.+?)\s*$", re.IGNORECASE)
# "1" on a line of its own, with the name on the next line.
COUNT_ONLY = re.compile(r"^(\d+)\s*x?$", re.IGNORECASE)
# A set code and collector number: (TRK) 6, (PLST) CMR-3.
SET_TAG = re.compile(r"\s+\([A-Za-z0-9]{2,6}\)(\s+\S+)?")
FOIL = re.compile(r"(\s+\*[A-Za-z]+\*)+$")  # *F*, *E*
CMDR = re.compile(r"\s+\*CMDR\*", re.IGNORECASE)  # TappedOut's commander mark
# "(Commander)" or "(Sideboard)" after the set and number. Only these words:
# an Un-card's name can end in brackets ("Erase (Not the Urza's Legacy One)").
ROLE_TAG = re.compile(
    r"\s+\((commander|cmdr|sideboard|maybeboard|considering)\)\s*$",
    re.IGNORECASE,
)
CARET_TAG = re.compile(r"\s+\^[^^]*\^")  # Archidekt: ^Have,#37d67a^
CATEGORY = re.compile(r"\s+\[([^\]]*)\]\s*$")  # Archidekt: [Ramp]
# Archidekt categories that keep a card out of the deck.
OUT_OF_DECK = ("maybeboard", "sideboard", "considering", "{nodeck}")
DEK_CARD = re.compile(r"<Cards\b([^>]*)/?>", re.IGNORECASE)
DEK_FIELD = re.compile(r'(\w+)="([^"]*)"')
# Section headers and what they hold. MTG Arena starts with "About", then
# "Name My Deck", which isn't a card.
HEADERS = {
    "commander": "commander",
    "commanders": "commander",
    "deck": "deck",
    "mainboard": "deck",
    "main": "deck",
    "companion": "companion",
    # Moxfield's piles that aren't shuffled in: what's in one is cards that
    # deckbuilding.set_aside takes out, as it does in a list without headers.
    "attractions": "deck",
    "contraptions": "deck",
    "stickers": "deck",
    "sticker sheets": "deck",
    "planes": "deck",
    "schemes": "deck",
    "sideboard": "skip",
    "maybeboard": "skip",
    "considering": "skip",
    "tokens": "skip",
    "about": "about",
}


def clean_name(text: str) -> str:
    """Returns the card name in a line, without set code or foil marks."""
    text = FOIL.sub("", text)
    text = SET_TAG.sub("", text)
    text = re.sub(r"\s+\*[A-Za-z]+\*", "", text)
    # Double spaces and a curly apostrophe (Praetors’ Voice) from a word
    # processor or a web page.
    text = re.sub(r"\s+", " ", text.replace("’", "'")).strip()
    # A CSV cell in quotes ("Sol Ring"), but not a name that ends in one
    # (Kongming, "Sleeping Dragon").
    if len(text) > 1 and text[0] == text[-1] == '"':
        text = text[1:-1]
    return text


def parse_dek(text: str) -> ParsedList:
    """Reads MTGO's .dek XML.

    Its sideboard holds the commander (and a companion), so it becomes a
    block of its own after the deck, as in MTGO's text export.

    Args:
        text: The whole .dek file.

    Returns:
        The list, with the deck and the sideboard as its blocks.
    """
    deck: list[tuple[int, str]] = []
    sideboard: list[tuple[int, str]] = []
    for match in DEK_CARD.finditer(text):
        fields = dict(DEK_FIELD.findall(match.group(1)))
        name = html.unescape(fields.get("Name", "")).strip()
        quantity_text = fields.get("Quantity", "")
        quantity = read_count(quantity_text) if quantity_text.isdecimal() else 1
        if not name or not quantity:
            continue
        in_sideboard = fields.get("Sideboard", "").lower() == "true"
        (sideboard if in_sideboard else deck).append((quantity, name))
    return {
        "blocks": [block for block in (deck, sideboard) if block],
        "commander": None,
        "companion": [],
    }


# The deck's own name: Arena's "Name My Deck", under "About", and the comment
# "//NAME: My Deck" some sites export.
DECK_NAME = re.compile(r"^name\s+(.+)$", re.IGNORECASE)
NAME_COMMENT = re.compile(r"^//\s*(?:deck\s*)?name\s*:\s*(.+)$", re.IGNORECASE)


# A web address on a line of its own, maybe as a comment.
WEB_ADDRESS = re.compile(r"^(?://|#)?\s*(https?://[^\s/]+/\S*)$", re.I)


def read_count(digits: str) -> int:
    """Reads a card count, capped at MAX_COPIES ("10000000000" is 999)."""
    return MAX_COPIES if len(digits) > 3 else min(int(digits), MAX_COPIES)


def read_tags(line: str) -> tuple[str, bool] | None:
    """Takes a card line's tags off and reads what they say.

    Archidekt's ^color tags^ are dropped; TappedOut's *CMDR*, a
    "(Commander)" role and an Archidekt [Commander] category mark the
    commander.

    Returns:
        (the line without tags, whether it's marked as the commander), or
        None for a card tagged as outside the deck (Maybeboard, Sideboard,
        a role other than commander).
    """
    line = CARET_TAG.sub("", line)
    marked_commander = bool(CMDR.search(line))
    line = CMDR.sub("", line)
    role = ROLE_TAG.search(line)
    if role:
        line = line[: role.start()]
        if role.group(1).lower() not in ("commander", "cmdr"):
            return None
        marked_commander = True
    category = CATEGORY.search(line)
    if category:
        line = line[: category.start()]
        labels = category.group(1).lower()
        if any(word in labels for word in OUT_OF_DECK):
            return None
        marked_commander = marked_commander or any(
            label.split("{")[0].strip() == "commander"
            for label in labels.split(",")
        )
    return line, marked_commander


def parse(text: str) -> ParsedList:
    """Reads a decklist in any of the formats in this module's docstring.

    Args:
        text: The whole list, as pasted or exported.

    Returns:
        The list's blocks of cards and any commander or companion it marks.
    """
    if text.lstrip().startswith(("<?xml", "<Deck")):
        return parse_dek(text)
    blocks: list[list[tuple[int, str]]] = []
    current_block: list[tuple[int, str]] = []
    section = "deck"
    named_commanders: list[str] = []
    companions: list[str] = []
    arena = False  # an MTG Arena export ("About" header)
    deck_name = url = ""
    count_waiting = None  # a count on a line of its own, for the next card
    for raw_line in text.lstrip("﻿").splitlines():
        line = raw_line.strip()
        if len(line) > MAX_LINE:
            continue
        # A pasted bulleted list: "- 1 Sol Ring", "* Sol Ring", "• Sol Ring".
        line = re.sub(r"^[-*•]\s+(?=\S)", "", line)
        count_only = COUNT_ONLY.match(line)
        if count_only:
            count_waiting = read_count(count_only.group(1))
            continue
        named = (DECK_NAME if section == "about" else NAME_COMMENT).match(line)
        if named:
            deck_name = deck_name or named.group(1)
        address = WEB_ADDRESS.match(line)
        if address:
            url = url or address.group(1)
        if not line or address or line.startswith(("//", "#")):
            count_waiting = None
            if current_block:
                blocks.append(current_block)
                current_block = []
            if not line and section != "deck":
                # A blank line ends a Sideboard or Commander list.
                section = "deck"
            continue
        header = line.rstrip(":").strip().lower()
        if header in HEADERS:
            if current_block:
                blocks.append(current_block)
                current_block = []
            section = HEADERS[header]
            arena = arena or section == "about"
            continue
        if line.upper().startswith("SB:") or section in ("skip", "about"):
            continue
        tagged = read_tags(line)
        if tagged is None:
            continue
        line, marked_commander = tagged
        match = LINE.match(line)
        if match is None:  # LINE matches any line that has text
            continue
        if match.group(1) is not None:
            quantity = read_count(match.group(1))
        else:
            quantity = 1 if count_waiting is None else count_waiting
        count_waiting = None
        name = clean_name(match.group(2))
        # "0 Sol Ring" is a card the deck doesn't play.
        if not name or not quantity:
            continue
        if section == "companion":
            companions.append(name)
        elif section == "commander" or marked_commander:
            named_commanders.append(name)
        else:
            current_block.append((quantity, name))
    if current_block:
        blocks.append(current_block)
    parsed: ParsedList = {
        "blocks": blocks,
        "commander": named_commanders or None,
        "companion": companions,
        "arena": arena,
    }
    if deck_name:
        parsed["name"] = deck_name
    if url:
        parsed["url"] = url
    return parsed


def read(path: str) -> ParsedList:
    """Reads a decklist file (see parse), one copy of each card."""
    return one_copy_each(parse(plain_text.read(path)))


def one_copy_each(parsed: ParsedList) -> ParsedList:
    """Reads a list that holds the whole deck several times as one copy.

    Some 2020 Moxfield decks list every card the same number of times (6 Sol
    Ring, 6 Thrasios, 588 cards in all). A real deck's basics (30 Island
    beside 1 Sol Ring) never share a count with every other card, so it's
    left alone.

    Args:
        parsed: The list as parse() read it.

    Returns:
        The same list, or one copy of each card with "copies" saying how many
        times the list held the deck.
    """
    quantities = [
        quantity for block in parsed["blocks"] for quantity, _ in block
    ]
    copies = math.gcd(*quantities) if quantities else 1
    # A whole deck, with or without its commander, give or take a card.
    one_deck = range(STANDARD_DECK_SIZE - 2, STANDARD_DECK_SIZE + 2)
    if copies < 2 or sum(quantities) // copies not in one_deck:
        return parsed
    result = parsed.copy()
    result["copies"] = copies
    result["blocks"] = [
        [(quantity // copies, name) for quantity, name in block]
        for block in parsed["blocks"]
    ]
    return result


def all_names(parsed: ParsedList) -> list[str]:
    """Returns every card name in the list: commanders, companions, deck."""
    names = list(parsed["commander"] or []) + list(
        parsed.get("companion") or []
    )
    for block in parsed["blocks"]:
        names += [name for _, name in block]
    return names
