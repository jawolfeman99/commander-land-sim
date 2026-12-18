"""
Card data from Scryfall, cached in tools/card_cache.json so a deck only needs
internet the first time. Only the Python standard library.

Cards are looked up by name 70 at a time (Scryfall's /cards/collection). A
name Scryfall doesn't know is tried once more as a text search, which finds
printings with another printed name (S.H.I.E.L.D. Spy Satellite is Fellwar
Stone); those are cached under the name you used.
"""
import datetime
import json
import re
import os
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "card_cache.json")
API = "https://api.scryfall.com"
HEADERS = {"Accept": "application/json", "User-Agent": "commander-land-sim/1.0"}


RETRIES = 5


def _get(url, body=None):
    headers = dict(HEADERS)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    for attempt in range(RETRIES + 1):
        request = urllib.request.Request(url, data, headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            # 429: too many requests. Wait as long as Scryfall says (or a
            # little longer each time) and try again.
            if error.code != 429 or attempt == RETRIES:
                raise
            wait = error.headers.get("Retry-After") if error.headers else None
            time.sleep(float(wait) if wait and wait.replace(".", "", 1).isdigit()
                       else 2 ** attempt)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            # A dropped or reset connection is usually gone a moment later; no
            # internet at all still fails after the retries (lookup reports it).
            if attempt >= 2:
                raise
            time.sleep(1 + 2 * attempt)
        finally:
            time.sleep(0.12)    # Scryfall asks for 50-100 ms between requests


def slim(card):
    """The fields the classifier and sims use."""
    faces = card.get("card_faces") or [card]
    if card.get("layout") == "reversible_card":
        # A Secret Lair printing with the same card on both sides ("Okaun,
        # Eye of Chaos // Okaun, Eye of Chaos"): read it as its front face,
        # which holds the mana value, power and colors.
        front = dict(faces[0], layout="normal",
                     legalities=card.get("legalities"), released_at=card.get("released_at"),
                     color_identity=card.get("color_identity", []),
                     game_changer=card.get("game_changer", False),
                     produced_mana=faces[0].get("produced_mana") or card.get("produced_mana", []))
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
        "faces": [{"type_line": face.get("type_line", ""),
                   "oracle_text": face.get("oracle_text", ""),
                   "mana_cost": face.get("mana_cost", ""),
                   "power": face.get("power")} for face in faces],
        "layout": card.get("layout"),
        "power": card.get("power"), "toughness": card.get("toughness"),
        "colors": card.get("colors") or faces[0].get("colors", []),
        "color_identity": card.get("color_identity", []),
        "produced_mana": card.get("produced_mana", []),
        "keywords": card.get("keywords", []),
        "game_changer": card.get("game_changer", False),
        "commander_legal": (card.get("legalities") or {}).get("commander"),
        "released_at": card.get("released_at"),
    }


def load_cache():
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as cache_file:
            return json.load(cache_file)
    return {}


def save_cache(cache):
    with open(CACHE, "w", encoding="utf-8") as cache_file:
        json.dump(cache, cache_file, indent=1, ensure_ascii=False, sort_keys=True)


class Unreachable(Exception):
    """Scryfall couldn't be reached (no internet, or Scryfall is down)."""


def lookup(names, offline=False, log=print):
    """{name: card} for every name. Fetches what the cache lacks. Raises
    Unreachable, after saving whatever it did fetch, if Scryfall can't be
    reached."""
    cache = load_cache()
    try:
        return _lookup(names, cache, offline, log)
    except OSError as error:                 # no internet, DNS failure, Scryfall 5xx
        save_cache(cache)
        reason = getattr(error, "reason", error)
        missing = sorted({name for name in names if name not in cache})
        raise Unreachable(f"Couldn't reach Scryfall ({reason}). {len(missing)} of "
                          f"{len(set(names))} cards aren't in the card cache yet.") from None


def stale(card, today=None):
    """A cached card that's "not legal" and not yet released (or cached before
    release dates were kept): a previewed card is "not legal" until its set
    comes out, then Scryfall makes it legal. Fetched again so it catches up.
    Never-legal cards (acorn, Alchemy) were released long ago and stay put."""
    today = today or datetime.date.today().isoformat()
    if card.get("layout") == "reversible_card" and " // " in card["name"]:
        return True       # cached before reversible cards were read as their front face
    return card.get("commander_legal") == "not_legal" and (card.get("released_at") or today) >= today


def _lookup(names, cache, offline, log):
    to_fetch = sorted({name for name in names if name not in cache
                       or (not offline and stale(cache[name]))})
    if to_fetch and offline:
        log(f"  Not in the card cache, skipped (--offline): {', '.join(to_fetch)}")
        to_fetch = []
    missing = []
    for start in range(0, len(to_fetch), 70):
        batch = to_fetch[start:start + 70]
        response = _get(f"{API}/cards/collection",
                        {"identifiers": [{"name": name} for name in batch]})
        by_name = {}
        for found in response.get("data", []):
            card = slim(found)
            by_name[card["name"].lower()] = card
            front_face = card["name"].split(" // ")[0].lower()
            by_name.setdefault(front_face, card)
        for name in batch:
            card = by_name.get(name.lower()) or by_name.get(name.split(" // ")[0].lower())
            if card:
                cache[name] = card
            else:
                missing.append(name)
    for name in missing:
        # MTGO writes split cards "Fire/Ice"; Scryfall names them "Fire // Ice".
        exact = re.sub(r"\s*/\s*", " // ", name) if "/" in name and "//" not in name else name
        query = urllib.parse.quote(f'"{exact}"')
        response = _get(f"{API}/cards/search?q={query}&unique=cards")
        if response and response.get("total_cards") == 1:
            card = slim(response["data"][0])
            if card["name"].lower() != name.lower():
                log(f"  {name!r} is read as {card['name']!r}")
            cache[name] = card
        else:
            guess = _get(f"{API}/cards/named?fuzzy={urllib.parse.quote(name)}")
            hint = f" (did you mean {guess['name']!r}?)" if guess else ""
            log(f"  Scryfall doesn't know {name!r}: check the spelling{hint}")
    if to_fetch:
        save_cache(cache)
        still_missing = [name for name in missing if name not in cache]
        log(f"Fetched {len(to_fetch) - len(still_missing)} cards from Scryfall.")
    return {name: cache[name] for name in names if name in cache}
