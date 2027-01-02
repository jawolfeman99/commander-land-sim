"""Card data from Scryfall, cached so most runs need no internet.

The cache is cache/card_cache.json. A card is fetched again after
REFRESH_DAYS, since Wizards rewords old cards; without internet the saved
copy is used. Cards are looked up by name 70 at a time
(Scryfall's /cards/collection). A name Scryfall doesn't know is tried once
more as a text search, which finds printings with another printed name
(S.H.I.E.L.D. Spy Satellite is Fellwar Stone); those are cached under the
name you used. Only the Python standard library.

Typical use:

    cards = scryfall.lookup(["Sol Ring", "Command Tower"])
    cards["Sol Ring"]["mana_cost"]          # "{1}"
"""

import datetime
import http
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from typing import Any

import modules
from modules import safe_write, typed_json, wording

# One card's data as slim() keeps it: name, mana_cost, cmc, type_line,
# oracle_text, faces, layout, power, colors, produced_mana and so on.
Card = dict[str, Any]
Log = Callable[[str], object]

CACHE = os.path.join(modules.CACHE, "card_cache.json")
API = "https://api.scryfall.com"
# Tries after a "too many requests" answer; a dropped connection gets
# CONNECTION_RETRIES, since no internet at all won't come back in seconds.
RETRIES = 5
CONNECTION_RETRIES = 2
# Seconds to wait for an answer.
TIMEOUT = 30
# Longest wait, in seconds, that a "too many requests" answer can ask for: a
# broken Retry-After header mustn't stall a run for hours.
MAX_RETRY_WAIT = 60
# Seconds between requests: Scryfall asks for 50-100 ms.
PAUSE = 0.12
BATCH = 70  # names per /cards/collection request (Scryfall allows 75)
# Days a saved card is used before it's fetched again. A whole deck takes two
# requests, so this can be short.
REFRESH_DAYS = 30


# Names Scryfall's collection lookup doesn't know that are searched for one by
# one, which takes up to four requests each. A whole deck in another language,
# its sideboard and maybeboard too, has fewer.
MOST_SEARCHED = 250


class NotCardsError(Exception):
    """Far too many names aren't cards: it isn't a decklist."""


class UnreachableError(Exception):
    """Scryfall couldn't be reached (no internet, or Scryfall is down)."""


def get_json(url: str, body: object = None) -> Any:
    """Fetches one Scryfall API page.

    Waits and retries when Scryfall says too many requests (429) or the
    connection drops, and waits 120 ms after every request, as Scryfall asks.

    Args:
        url: The full API address.
        body: Sent as JSON with a POST if given.

    Returns:
        The decoded JSON, or None if Scryfall answers 404 (no such card).

    Raises:
        ValueError: url isn't on Scryfall's https API.
        urllib.error.URLError: The connection still fails after the retries,
            or what comes isn't Scryfall's (_read_reply).
    """
    # Only Scryfall's API: a next_page address from a response is followed,
    # so never let one point at a local file or another site.
    if not url.startswith(API + "/"):
        raise ValueError(f"not a Scryfall API address: {url!r}")
    headers = dict(modules.WEB_HEADERS)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    for attempt in range(RETRIES + 1):
        request = urllib.request.Request(url, data, headers)  # noqa: S310
        try:
            with urllib.request.urlopen(  # noqa: S310 (checked above)
                request, timeout=TIMEOUT
            ) as response:
                return _read_reply(response.read())
        except urllib.error.HTTPError as error:
            if error.code == http.HTTPStatus.NOT_FOUND:
                return None
            # Too many requests: wait as long as Scryfall says (or a little
            # longer each time) and try again.
            if (
                error.code != http.HTTPStatus.TOO_MANY_REQUESTS
                or attempt == RETRIES
            ):
                raise
            wait = error.headers.get("Retry-After") if error.headers else None
            if wait and wait.replace(".", "", 1).isdigit():
                time.sleep(min(float(wait), MAX_RETRY_WAIT))
            else:
                time.sleep(2**attempt)
        except (OSError, http.client.HTTPException) as error:
            # A dropped or reset connection is usually gone a moment later;
            # no internet at all still fails after the retries (lookup
            # reports it).
            if attempt >= CONNECTION_RETRIES:
                if isinstance(error, OSError):
                    raise
                # A reply that stopped partway isn't an OSError.
                raise urllib.error.URLError(
                    f"the reply was cut off: {error!r}"
                ) from error
            time.sleep(1 + 2 * attempt)
        finally:
            time.sleep(PAUSE)
    raise AssertionError("unreachable: the last attempt returns or raises")


def _read_reply(text: bytes) -> dict[str, Any]:
    """Reads one of Scryfall's replies: an object, with any cards in "data".

    Raises:
        urllib.error.URLError: It's something else. Hotel and school Wi-Fi
            answer every address with their own sign-in page.
    """
    try:
        reply = typed_json.loads(text)
        if all("name" in card for card in reply.get("data", [])):
            return dict(reply)
    # Not JSON, or not in that form.
    except (AttributeError, TypeError, ValueError):
        pass
    raise urllib.error.URLError(
        "something else answered in its place: if your Wi-Fi has a sign-in "
        "page, sign in first"
    )


def search(query: str) -> Iterator[Card]:
    """Yields every card a Scryfall search finds, page by page, in name order.

    Args:
        query: Scryfall search syntax, such as "banned:commander".

    Yields:
        Each card as Scryfall sends it (not slimmed).
    """
    url: str | None = (
        f"{API}/cards/search?unique=cards&order=name&q="
        + urllib.parse.quote(query)
    )
    while url:
        page = get_json(url) or {}
        yield from page.get("data", [])
        url = page.get("next_page")


def card_page(name: str) -> str:
    """Returns the web address that opens a card's page on scryfall.com.

    It's a search for that exact name: with one card to show, Scryfall goes
    straight to its page. Quotes inside a name (Henzie "Toolbox" Torre) would
    end the search early, and Scryfall finds the card without them. A name
    can also be the second half of another card (Reanimate, on Grave
    Researcher // Reanimate): those are "prepare" cards, left out unless the
    name is the whole card's.
    """
    exact = '!"' + name.replace('"', "") + '"'
    if " // " not in name:
        exact += " -is:prepare"
    return "https://scryfall.com/search?" + urllib.parse.urlencode({"q": exact})


def slim(card: Card) -> Card:
    """Keeps the fields the classifier and sims use.

    Args:
        card: A card as Scryfall sends it.

    Returns:
        The card with only those fields. A Secret Lair reversible printing
        (the same card on both sides) is read as its front face.
    """
    faces = card.get("card_faces") or [card]
    if card.get("layout") == "reversible_card":
        # "Okaun, Eye of Chaos // Okaun, Eye of Chaos": the front face holds
        # the mana value, power and colors.
        front = dict(
            faces[0],
            layout="normal",
            legalities=card.get("legalities"),
            released_at=card.get("released_at"),
            color_identity=card.get("color_identity", []),
            game_changer=card.get("game_changer", False),
            produced_mana=faces[0].get("produced_mana")
            or card.get("produced_mana", []),
        )
        front.pop("card_faces", None)
        return slim(front) | {"layout": "reversible_card"}
    return {
        "name": card["name"],
        "mana_cost": card.get("mana_cost") or faces[0].get("mana_cost", ""),
        "cmc": card.get("cmc", 0),
        "type_line": card.get("type_line")
        or " // ".join(face.get("type_line", "") for face in faces),
        "oracle_text": card.get("oracle_text")
        or " // ".join(face.get("oracle_text", "") for face in faces),
        "faces": [
            {
                "type_line": face.get("type_line", ""),
                "oracle_text": face.get("oracle_text", ""),
                "mana_cost": face.get("mana_cost", ""),
                "power": face.get("power"),
            }
            for face in faces
        ],
        "layout": card.get("layout"),
        "power": card.get("power"),
        "toughness": card.get("toughness"),
        "colors": card.get("colors") or faces[0].get("colors", []),
        "color_identity": card.get("color_identity", []),
        "produced_mana": card.get("produced_mana", []),
        "keywords": card.get("keywords", []),
        # These two go stale here: legality.py's lists, fetched daily, say
        # what's banned and which cards are Game Changers.
        # deckbuilding.not_legal uses the second, for cards never legal.
        "game_changer": card.get("game_changer", False),
        "commander_legal": (card.get("legalities") or {}).get("commander"),
        "released_at": card.get("released_at"),
    }


def load_cache() -> dict[str, Card]:
    """Returns the card cache, {name as looked up: card}.

    A cache broken by a crash is set aside (card_cache.json.broken) and the
    cards are fetched again. So is an entry in it that isn't a card.
    """
    cache = safe_write.read_json(CACHE, default={}, shape=dict[str, Any])
    return {
        name: card
        for name, card in cache.items()
        if isinstance(card, dict) and "name" in card
    }


def save_cache(cache: dict[str, Card]) -> None:
    """Writes the card cache back to cache/card_cache.json, all at once."""
    safe_write.json_file(CACHE, cache, indent=1, sort_keys=True)


def lookup(
    names: Iterable[str], offline: bool = False, log: Log = print
) -> dict[str, Card]:
    """Returns the card data for every name, fetching what the cache lacks.

    Saved cards that are due a refresh (stale) are fetched again too. If
    Scryfall can't be reached and every name is saved, the saved copies are
    used, with a line in the log.

    Args:
        names: Card names as the decklist spells them.
        offline: Use the cache only; names it lacks are reported and skipped.
        log: Where progress and problems are written.

    Returns:
        {name: card} for every name found.

    Raises:
        UnreachableError: Scryfall can't be reached and a name isn't saved.
            Whatever was fetched before that is saved to the cache first.
        NotCardsError: Over MOST_SEARCHED names aren't cards.
    """
    names = list(names)
    cache = load_cache()
    try:
        return _lookup(names, cache, offline, log)
    except OSError as error:  # no internet, DNS failure, Scryfall 5xx
        save_cache(cache)
        reason = getattr(error, "reason", error)
        missing = sorted({name for name in names if name not in cache})
        if not missing:
            log(
                f"  Couldn't reach Scryfall ({reason}) to refresh the saved "
                f"cards: using the saved copies."
            )
            return {name: cache[name] for name in names}
        raise UnreachableError(
            f"Couldn't reach Scryfall ({reason}). {len(missing)} of "
            f"{len(set(names))} cards aren't in the card cache yet."
        ) from None


def stale(card: Card, today: str | None = None) -> bool:
    """Tells whether a cached card should be fetched again.

    A card saved over REFRESH_DAYS ago is, in case Wizards reworded it. So is
    one with no saved date (cached before dates were kept) or a date still to
    come (the computer's clock was wrong).

    A previewed card is "not legal" until its set comes out, then Scryfall
    makes it legal, so a not-legal card released today or later (or cached
    before release dates were kept) is fetched again to catch up. So are
    reversible printings cached before slim() read them as their front face.

    Args:
        card: A card from the cache.
        today: The date as YYYY-MM-DD; today's date if not given.

    Returns:
        True if the card should be fetched again.
    """
    today = today or datetime.date.today().isoformat()
    oldest = datetime.date.fromisoformat(today) - datetime.timedelta(
        days=REFRESH_DAYS
    )
    if not oldest.isoformat() <= card.get("fetched_at", "") <= today:
        return True
    if card.get("layout") == "reversible_card" and " // " in card["name"]:
        return True
    return (
        card.get("commander_legal") == "not_legal"
        and (card.get("released_at") or today) >= today
    )


def _lookup(
    names: list[str], cache: dict[str, Card], offline: bool, log: Log
) -> dict[str, Card]:
    """Does lookup()'s work; the cache is filled in place."""
    to_fetch = sorted(
        {
            name
            for name in names
            if name not in cache or (not offline and stale(cache[name]))
        }
    )
    if to_fetch and offline:
        log(
            "  Not in the card cache, skipped (--offline): "
            + ", ".join(to_fetch)
        )
        to_fetch = []
    today = datetime.date.today().isoformat()
    saved_before = sum(name in cache for name in to_fetch)
    missing = []
    for start in range(0, len(to_fetch), BATCH):
        batch = to_fetch[start : start + BATCH]
        response = get_json(
            f"{API}/cards/collection",
            {"identifiers": [{"name": name} for name in batch]},
        )
        by_name = {}
        # A 404 here is None, not "no such card".
        for found in (response or {}).get("data", []):
            card = slim(found)
            by_name[card["name"].lower()] = card
            front_face = card["name"].split(" // ")[0].lower()
            by_name.setdefault(front_face, card)
        for name in batch:
            match = by_name.get(name.lower()) or by_name.get(
                name.split(" // ")[0].lower()
            )
            if match:
                cache[name] = match | {"fetched_at": today}
            else:
                missing.append(name)
        if len(missing) > MOST_SEARCHED:
            raise NotCardsError(
                f"Scryfall doesn't know {len(missing)} of the first "
                f"{start + len(batch)} names in it, such as "
                f"{missing[0][:40]!r}."
            )
    for name in missing:
        _search_one(name, cache, today, log)
    if to_fetch:
        save_cache(cache)
        still_missing = [name for name in missing if name not in cache]
        new = len(to_fetch) - len(still_missing) - saved_before
        if new or not saved_before:
            log(f"Fetched {wording.plural(new, 'card')} from Scryfall.")
        if saved_before:
            checked = wording.plural(saved_before, "saved card")
            log(f"Checked {checked} for new wording.")
    return {name: cache[name] for name in names if name in cache}


def _search_one(
    name: str, cache: dict[str, Card], today: str, log: Log
) -> None:
    """Finds a name the collection lookup didn't.

    First by its exact name: with both Grave Researcher and Reanimate in a
    deck, the collection lookup answers Grave Researcher // Reanimate for
    both. Then by a search for a card with that name on any printing: Gromp
    is Spore Frog, and Gloria, the Great Armorer is Araña, Heart of the
    Spider. Last, for the one card with those words in its name. A saved card
    Scryfall no longer finds by that name keeps its saved copy.
    """
    same = get_json(f"{API}/cards/named?exact={urllib.parse.quote(name)}")
    if same and slim(same)["name"].lower() == name.lower():
        cache[name] = slim(same) | {"fetched_at": today}
        return
    # MTGO writes split cards "Fire/Ice"; Scryfall names them "Fire // Ice".
    exact = name
    if "/" in name and "//" not in name:
        exact = re.sub(r"\s*/\s*", " // ", name)
    # Only "!" (the whole name) also reads the names cards were printed with.
    for search in (f'!"{exact}"', f'"{exact}"'):
        query = urllib.parse.quote(search)
        response = get_json(f"{API}/cards/search?q={query}&unique=cards")
        if response and response.get("total_cards") == 1:
            cache[name] = slim(response["data"][0]) | {"fetched_at": today}
            return
    if name in cache:
        log(f"  Scryfall no longer finds {name!r}: using the saved copy")
        return
    guess = get_json(f"{API}/cards/named?fuzzy={urllib.parse.quote(name)}")
    hint = f" (did you mean {guess['name']!r}?)" if guess else ""
    log(f"  Scryfall doesn't know {name!r}: check the spelling{hint}")
