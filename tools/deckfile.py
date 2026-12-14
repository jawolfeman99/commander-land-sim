"""
Reads a Commander decklist in the usual text formats:

    Moxfield / Archidekt   1 Sol Ring (FDC) 286 *F*
    MTG Arena              Commander / Deck headers, 1 Sol Ring (FDC) 286
    MTGO / plain           1 Sol Ring, 1x Sol Ring, or just Sol Ring

Set codes, collector numbers and foil tags are dropped. The commander comes
from a "Commander" header, or from a block of one or two cards set apart by
blank lines (Moxfield puts it first or last); classify.py checks that it's
legendary once it has the card data. Sideboard and maybeboard sections are
skipped up to the next blank line or header: Moxfield puts the commander in
its own block right after the sideboard.
"""
import re

LINE = re.compile(r"^\s*(?:(\d+)\s*x?\s+)?(.+?)\s*$", re.I)
COUNT_ONLY = re.compile(r"^(\d+)\s*x?$", re.I)                  # "1" with the name on the next line
SET_TAG = re.compile(r"\s+\([A-Za-z0-9]{2,6}\)(\s+\S+)?")      # (TRK) 6, (PLST) CMR-3
FOIL = re.compile(r"(\s+\*[A-Za-z]+\*)+$")                     # *F*, *E*
HEADERS = {"commander": "commander", "commanders": "commander", "deck": "deck",
           "mainboard": "deck", "main": "deck", "companion": "skip", "sideboard": "skip",
           "maybeboard": "skip", "considering": "skip", "tokens": "skip"}


def clean_name(text):
    text = FOIL.sub("", text)
    text = SET_TAG.sub("", text)
    text = re.sub(r"\s+\*[A-Za-z]+\*", "", text)
    return text.strip().strip('"')


def parse(text):
    """Returns {"blocks": [[(quantity, name), ...], ...], "commander": [names] or None}.
    blocks are runs of cards between blank lines, in file order."""
    blocks, current_block = [], []
    section = "deck"
    named_commanders = []
    count_waiting = None              # a count on a line of its own, for the next card
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if COUNT_ONLY.match(line):
            count_waiting = int(COUNT_ONLY.match(line).group(1))
            continue
        if not line or line.startswith(("//", "#")):
            count_waiting = None
            if current_block:
                blocks.append(current_block)
                current_block = []
            if not line and section != "deck":
                section = "deck"             # a blank line ends a Sideboard or Commander list
            continue
        header = line.rstrip(":").strip().lower()
        if header in HEADERS:
            if current_block:
                blocks.append(current_block)
                current_block = []
            section = HEADERS[header]
            continue
        if line.upper().startswith("SB:"):
            continue
        if section == "skip":
            continue
        match = LINE.match(line)
        quantity = int(match.group(1) or count_waiting or 1)
        count_waiting = None
        name = clean_name(match.group(2))
        if not name:
            continue
        if section == "commander":
            named_commanders.append(name)
        else:
            current_block.append((quantity, name))
    if current_block:
        blocks.append(current_block)
    return {"blocks": blocks, "commander": named_commanders or None}


def read(path):
    with open(path, encoding="utf-8-sig") as list_file:
        return parse(list_file.read())


def all_names(parsed):
    names = list(parsed["commander"] or [])
    for block in parsed["blocks"]:
        names += [name for _, name in block]
    return names
