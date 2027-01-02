"""Reads a deck from a link: Archidekt's public decks, by their number.

Archidekt shares public decks through its own API, so a link to one is read
straight into a decklist. Other sites (Moxfield, EDHREC, TappedOut and the
rest) don't offer that to other programs, so their links get a message
saying how to export the list as text instead.

Only one address is ever fetched: Archidekt's API for the deck number in the
link. Nothing else in the link is sent anywhere.

Typical use:

    if decklinks.is_link(text):
        listing, name = decklinks.fetch(text)
        parsed = deckfile.parse(listing)
"""

import http
import http.client
import json
import re
import urllib.error
import urllib.request
from typing import Any

import modules
from modules import deckfile

ARCHIDEKT = re.compile(
    r"^https?://(?:www\.)?archidekt\.com/(?:api/)?decks/(\d{1,12})(?:[/?#]|$)",
    re.IGNORECASE,
)
ARCHIDEKT_API = "https://archidekt.com/api/decks/{}/"
# Seconds to wait for Archidekt's answer.
TIMEOUT = 30
# Sites people share decks from that other programs can't read: how to get
# the list out of each by hand.
EXPORT_HOW = {
    "moxfield.com": "open the deck, choose More, then Export, and copy the "
    "text (the MTGO format works)",
    "edhrec.com": "use the deck page's Copy or Download option",
    "tappedout.net": "use the deck's Export option and copy the text",
    "mtggoldfish.com": "use Download, then the text (Arena or MTGO) version",
    "deckstats.net": "use the deck's Export option and copy the text",
    "aetherhub.com": "use the deck's Export option and copy the text",
    "manabox.app": "share the deck as text from the app",
}


def is_link(text: str) -> bool:
    """Says whether the decklist argument is a web address, not a file."""
    return bool(re.match(r"^https?://", text.strip(), re.IGNORECASE))


def archidekt_id(link: str) -> int | None:
    """Returns the deck number in an Archidekt deck link, or None."""
    match = ARCHIDEKT.match(link.strip())
    return int(match.group(1)) if match else None


def cannot_read(link: str) -> str:
    """Explains how to give the deck when its link can't be read.

    Returns:
        One paragraph for the person running the tool.
    """
    host = re.sub(r"^https?://(?:www\.)?", "", link.strip(), flags=re.I)
    host = host.split("/")[0].lower()
    how = next(
        (how for site, how in EXPORT_HOW.items() if host.endswith(site)),
        "export the deck as text from the site",
    )
    return (
        f"Can't read decks from {host or 'that address'} directly (only "
        f"public Archidekt decks). Instead, {how}, and paste the list in "
        f"(check-decks menu choice 3, or analyze.py --paste), or save it "
        f"as a .txt file and check that file."
    )


def fetch(link: str) -> tuple[str, str]:
    """Downloads an Archidekt deck and writes it out as a decklist.

    Args:
        link: An Archidekt deck link (archidekt.com/decks/<number>/...).

    Returns:
        (the decklist as text, the deck's own name, "" if it has none).

    Raises:
        ValueError: The link isn't an Archidekt deck, or the deck is private,
            missing or can't be fetched; the message says what to do.
    """
    deck_id = archidekt_id(link)
    if deck_id is None:
        raise ValueError(cannot_read(link))
    # Built from the number alone, so the address is always Archidekt's.
    url = ARCHIDEKT_API.format(deck_id)
    request = urllib.request.Request(url, headers=modules.WEB_HEADERS)  # noqa: S310
    try:
        with urllib.request.urlopen(  # noqa: S310 (fixed https address)
            request, timeout=TIMEOUT
        ) as response:
            deck = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code in (
            http.HTTPStatus.UNAUTHORIZED,
            http.HTTPStatus.FORBIDDEN,
            http.HTTPStatus.NOT_FOUND,
        ):
            raise ValueError(
                f"Archidekt deck {deck_id} is private or doesn't exist. Make "
                f"it public (or unlisted), or export it as text."
            ) from error
        raise ValueError(
            f"Archidekt answered {error.code} for deck {deck_id}; try again "
            f"later or export the deck as text."
        ) from error
    # A reply that's cut off is an HTTPException, and one that isn't JSON a
    # ValueError.
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise ValueError(
            f"Couldn't read Archidekt deck {deck_id} ({error}); check the "
            f"connection or export the deck as text."
        ) from error
    try:
        text = archidekt_text(deck)
    except (AttributeError, TypeError) as error:
        # The reply isn't shaped like a deck: Archidekt changed its API.
        raise ValueError(
            f"Archidekt's reply for deck {deck_id} isn't in the form this "
            f"reader knows ({error}); export the deck as text instead."
        ) from error
    return text, str(deck.get("name") or "")


def archidekt_text(deck: dict[str, Any]) -> str:
    """Writes an Archidekt deck (its API's JSON) as a plain decklist.

    Cards in a category left out of the deck (Maybeboard, Sideboard) are
    dropped, going by each card's first category as Archidekt does. The
    commander category (Archidekt's "premier" one, which its owner may have
    renamed: one Radha deck calls it "Turn 2 ramp") becomes a "Commander"
    section and a card marked as the companion a "Companion" section, which
    deckfile.parse reads.

    Args:
        deck: The JSON for one deck.

    Returns:
        The list: Commander, Companion and Deck sections, one card a line.
    """
    categories_used = deck.get("categories") or []
    left_out = {
        str(category.get("name", "")).lower()
        for category in categories_used
        if not category.get("includedInDeck", True)
    }
    command_zone = {"commander"} | {
        str(category.get("name", "")).lower()
        for category in categories_used
        if category.get("isPremier")
    }
    sections: dict[str, list[str]] = {
        "Commander": [],
        "Companion": [],
        "Deck": [],
    }
    for entry in deck.get("cards") or []:
        if entry.get("deletedAt"):
            continue
        card = (entry.get("card") or {}).get("oracleCard") or {}
        # One line whatever the name holds, so it can't start a section.
        name = " ".join(str(card.get("name") or "").split())
        categories = [str(c).lower() for c in entry.get("categories") or []]
        if not name or (categories and categories[0] in left_out):
            continue
        quantity = entry.get("quantity")
        if not isinstance(quantity, int) or isinstance(quantity, bool):
            quantity = 1
        quantity = max(1, min(quantity, deckfile.MAX_COPIES))
        if command_zone & set(categories):
            section = "Commander"
        elif entry.get("companion"):
            section = "Companion"
        else:
            section = "Deck"
        sections[section].append(f"{quantity} {name}")
    lines = []
    for header, cards in sections.items():
        if cards:
            lines += [header, *cards, ""]
    return "\n".join(lines)
