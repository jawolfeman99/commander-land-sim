"""
Reads a Commander decklist in the usual text formats:

    Moxfield               1 Sol Ring (FDC) 286 *F*
    Archidekt              1x Sol Ring (FDC) 286 [Ramp] ^Have,#37d67a^
    MTG Arena              About / Commander / Deck headers, 1 Sol Ring (FDC) 286
    TappedOut              1x Sol Ring, the commander marked *CMDR*
    Marked at the end      1 Kratos, God of War (SLD) 2207 (Commander)
    MTGO / plain           1 Sol Ring, 1x Sol Ring, or just Sol Ring
    MTGO .dek              XML: <Cards Quantity="1" Sideboard="false" Name="Sol Ring" />

Set codes, collector numbers and foil tags are dropped. The commander comes
from a "Commander" header, an Archidekt [Commander] category, TappedOut's
*CMDR*, a "(Commander)" at the end of the line, or from a block of one or two cards set apart by
blank lines (Moxfield puts it first or last); classify.py checks that it's
legendary once it has the card data. Sideboard and maybeboard sections are
skipped up to the next blank line or header: Moxfield puts the commander in
its own block right after the sideboard.
"""
import html
import math
import re

LINE = re.compile(r"^\s*(?:(\d+)\s*x?\s+)?(.+?)\s*$", re.I)
COUNT_ONLY = re.compile(r"^(\d+)\s*x?$", re.I)                  # "1" with the name on the next line
SET_TAG = re.compile(r"\s+\([A-Za-z0-9]{2,6}\)(\s+\S+)?")      # (TRK) 6, (PLST) CMR-3
FOIL = re.compile(r"(\s+\*[A-Za-z]+\*)+$")                     # *F*, *E*
CMDR = re.compile(r"\s+\*CMDR\*", re.I)                          # TappedOut's commander mark
# "(Commander)" or "(Sideboard)" after the set and number. Only these words:
# an Un-card's name can end in brackets ("Erase (Not the Urza's Legacy One)").
ROLE_TAG = re.compile(r"\s+\((commander|cmdr|sideboard|maybeboard|considering)\)\s*$", re.I)
CARET_TAG = re.compile(r"\s+\^[^^]*\^")                           # Archidekt: ^Have,#37d67a^
CATEGORY = re.compile(r"\s+\[([^\]]*)\]\s*$")                     # Archidekt: [Ramp], [Commander{top}]
# Archidekt categories that keep a card out of the deck.
OUT_OF_DECK = ("maybeboard", "sideboard", "considering", "{nodeck}")
DEK_CARD = re.compile(r"<Cards\b([^>]*)/?>", re.I)
DEK_FIELD = re.compile(r'(\w+)="([^"]*)"')
HEADERS = {"commander": "commander", "commanders": "commander", "deck": "deck",
           "mainboard": "deck", "main": "deck", "companion": "companion", "sideboard": "skip",
           "maybeboard": "skip", "considering": "skip", "tokens": "skip",
           "about": "about"}       # MTG Arena: "About", then "Name My Deck"


def clean_name(text):
    text = FOIL.sub("", text)
    text = SET_TAG.sub("", text)
    text = re.sub(r"\s+\*[A-Za-z]+\*", "", text)
    # Double spaces and a curly apostrophe (Praetors\u2019 Voice) from a word
    # processor or a web page.
    text = re.sub(r"\s+", " ", text.replace("\u2019", "'")).strip()
    # A CSV cell in quotes ("Sol Ring"), but not a name that ends in one
    # (Kongming, "Sleeping Dragon").
    if len(text) > 1 and text[0] == text[-1] == '"':
        text = text[1:-1]
    return text


def parse_dek(text):
    """MTGO's .dek XML. Its sideboard holds the commander (and a companion),
    so it becomes a block of its own after the deck, as in MTGO's text export."""
    deck, sideboard = [], []
    for match in DEK_CARD.finditer(text):
        fields = dict(DEK_FIELD.findall(match.group(1)))
        name = html.unescape(fields.get("Name", "")).strip()
        if not name:
            continue
        quantity = int(fields.get("Quantity") or 1)
        (sideboard if fields.get("Sideboard", "").lower() == "true" else deck).append(
            (quantity, name))
    return {"blocks": [block for block in (deck, sideboard) if block], "commander": None,
            "companion": []}


def parse(text):
    """Returns {"blocks": [[(quantity, name), ...], ...], "commander": [names] or None}.
    blocks are runs of cards between blank lines, in file order."""
    if text.lstrip().startswith(("<?xml", "<Deck")):
        return parse_dek(text)
    blocks, current_block = [], []
    section = "deck"
    named_commanders, companions = [], []
    arena = False                     # an MTG Arena export ("About" header)
    count_waiting = None              # a count on a line of its own, for the next card
    for raw_line in text.lstrip("\ufeff").splitlines():
        line = raw_line.strip()
        # A pasted bulleted list: "- 1 Sol Ring", "* Sol Ring", "• Sol Ring".
        line = re.sub(r"^[-*\u2022]\s+(?=\S)", "", line)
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
            arena = arena or section == "about"
            continue
        if line.upper().startswith("SB:"):
            continue
        if section in ("skip", "about"):
            continue
        line = CARET_TAG.sub("", line)
        marked_commander = bool(CMDR.search(line))
        line = CMDR.sub("", line)
        role = ROLE_TAG.search(line)
        if role:
            line = line[:role.start()]
            if role.group(1).lower() not in ("commander", "cmdr"):
                continue
            marked_commander = True
        category = CATEGORY.search(line)
        if category:
            line = line[:category.start()]
            labels = category.group(1).lower()
            if any(word in labels for word in OUT_OF_DECK):
                continue
            marked_commander = marked_commander or any(
                label.split("{")[0].strip() == "commander" for label in labels.split(","))
        match = LINE.match(line)
        quantity = int(match.group(1) or count_waiting or 1)
        count_waiting = None
        name = clean_name(match.group(2))
        if not name:
            continue
        if section == "companion":
            companions.append(name)
        elif section == "commander" or marked_commander:
            named_commanders.append(name)
        else:
            current_block.append((quantity, name))
    if current_block:
        blocks.append(current_block)
    return {"blocks": blocks, "commander": named_commanders or None, "companion": companions,
            "arena": arena}


def read(path):
    with open(path, encoding="utf-8-sig") as list_file:
        return one_copy_each(parse(list_file.read()))


def one_copy_each(parsed):
    """A list that holds the whole deck several times over, every card the
    same number of times (some 2020 Moxfield decks: 6 Sol Ring, 6 Thrasios,
    588 cards in all), read as one copy of each. parsed["copies"] says how
    many it held. A real deck's basics (30 Island beside 1 Sol Ring) never
    share a count with every other card, so it's left alone."""
    quantities = [quantity for block in parsed["blocks"] for quantity, _ in block]
    copies = math.gcd(*quantities) if quantities else 1
    if copies < 2 or not 98 <= sum(quantities) // copies <= 101:
        return parsed
    return dict(parsed, copies=copies,
                blocks=[[(quantity // copies, name) for quantity, name in block]
                        for block in parsed["blocks"]])


def all_names(parsed):
    names = list(parsed["commander"] or []) + list(parsed.get("companion") or [])
    for block in parsed["blocks"]:
        names += [name for _, name in block]
    return names
