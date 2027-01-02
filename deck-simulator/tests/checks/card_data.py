"""Checks the card data: the cache, release dates, bans and brackets."""

import datetime
import http.client
import io
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from unittest import mock

import analyze
from modules import deckbuilding, decklinks, legality, scryfall
from tests.checks import support

# Cards as the card cache holds them, for the release date rule: (name,
# commander legality, printing's release date, whether it's unreleased on
# TEST_DAY).
RELEASE_CASES = [
    # Scryfall sends a basic's newest printing, here from a set not out yet.
    ("Forest", "legal", "2027-04-09", False),
    # A previewed card: not legal until its set comes out.
    ("The Darkhold", "not_legal", "2027-04-09", True),
    ("Sol Ring", "legal", "2026-10-02", False),
    # An Alchemy card: never legal, released long ago.
    ("A-Lantern Bearer", "not_legal", "2022-06-02", False),
    # Banned cards are legal-or-not in the banned list, not here.
    ("Mana Crypt", "banned", "2027-01-01", False),
]


def check_release_dates() -> int:
    """Checks which cards count as unreleased."""
    cards = {
        name: {"name": name, "commander_legal": legal, "released_at": day}
        for name, legal, day, _ in RELEASE_CASES
    }
    found = {
        name
        for name, _ in deckbuilding.unreleased(cards, cards, support.TEST_DAY)
    }
    results = support.Results("release dates")
    for name, _, _, expected in RELEASE_CASES:
        if (name in found) != expected:
            results.fail(
                f"{name}: unreleased {name in found}, expected {expected}"
            )
    return results.finish(len(RELEASE_CASES))


# When a saved card is fetched again: (what it is, what differs from a legal
# card released long ago and saved on TEST_DAY, whether it's due).
STALE_CASES: list[tuple[str, dict[str, Any], bool]] = [
    ("saved today", {}, False),
    ("saved 30 days ago", {"fetched_at": "2026-11-17"}, False),
    ("saved 31 days ago", {"fetched_at": "2026-11-16"}, True),
    ("saved before dates were kept", {"fetched_at": ""}, True),
    ("saved with the clock ahead", {"fetched_at": "2031-01-01"}, True),
    (
        "previewed",
        {"commander_legal": "not_legal", "released_at": "2027-02-05"},
        True,
    ),
    (
        "never legal",
        {"commander_legal": "not_legal", "released_at": "2017-12-08"},
        False,
    ),
]


def check_card_cache() -> int:
    """Checks saved cards are refreshed when due.

    An old card gets its new wording, once; without internet, or with
    --offline, the saved copy is used; only a name that was never saved
    stops the run. Plays Scryfall with made-up answers and a cache in a
    temporary folder.
    """
    fresh = {
        "name": "Old Card",
        "commander_legal": "legal",
        "released_at": "2010-01-01",
        "fetched_at": support.TEST_DAY,
    }
    checks = [
        (label, scryfall.stale(fresh | changes, support.TEST_DAY) == due)
        for label, changes, due in STALE_CASES
    ]
    asked: list[str] = []
    known = {"Old Card"}
    online = True

    def answer(url: str, body: Any = None) -> Any:
        """Answers as Scryfall would: the known cards, reworded."""
        asked.append(url)
        if not online:
            raise urllib.error.URLError("no internet")
        if body is None:
            return None
        names = [wanted["name"] for wanted in body["identifiers"]]
        return {
            "data": [
                {"name": name, "oracle_text": "New wording."}
                for name in names
                if name in known
            ]
        }

    def look_up(*names: str, offline: bool = False) -> tuple[str, int]:
        """Returns (Old Card's text, how many requests that took)."""
        asked.clear()
        found = scryfall.lookup(names, offline=offline, log=lines.append)
        return found["Old Card"]["oracle_text"], len(asked)

    lines: list[str] = []
    old = fresh | {"oracle_text": "Old wording.", "fetched_at": "2020-01-01"}
    saved = scryfall.CACHE, scryfall.get_json
    with tempfile.TemporaryDirectory() as folder:
        scryfall.CACHE = os.path.join(folder, "card_cache.json")
        scryfall.get_json = answer
        try:
            scryfall.save_cache({"Old Card": old})
            checks.append(
                (
                    "--offline keeps the saved copy",
                    look_up("Old Card", offline=True) == ("Old wording.", 0),
                )
            )
            online = False
            checks.append(
                (
                    "no internet: the saved copy, and it says so",
                    look_up("Old Card")[0] == "Old wording."
                    and "using the saved copies" in lines[-1],
                )
            )
            try:
                look_up("Old Card", "New Card")
                stopped = False
            except scryfall.UnreachableError:
                stopped = True
            checks.append(("no internet and a card never saved", stopped))
            online = True
            known.clear()
            checks.append(
                (
                    "a name Scryfall dropped keeps its copy",
                    look_up("Old Card")[0] == "Old wording.",
                )
            )
            known.add("Old Card")
            checks.append(
                ("an old card is reworded", look_up("Old Card")
                 == ("New wording.", 1)),
            )  # fmt: skip
            checks.append(
                ("and then kept", look_up("Old Card") == ("New wording.", 0))
            )
            known.add("New Card")
            look_up("Old Card", "New Card")
            checks.append(
                (
                    f"one card is a card, not 1 cards: {lines}",
                    "Checked 1 saved card for new wording." in lines
                    and "Fetched 1 card from Scryfall." in lines,
                )
            )
        finally:
            scryfall.CACHE, scryfall.get_json = saved
    return support.tally("card cache", checks + _shared_names() + _not_cards())


def _not_cards() -> list[tuple[str, bool]]:
    """Checks a long file that isn't a decklist is given up on early.

    Every line of one used to be searched for, four times over: 5,000 lines
    took 20,000 requests.
    """
    asked: list[str] = []

    def answer(url: str, body: Any = None) -> Any:
        """Answers as Scryfall does for words that aren't cards."""
        asked.append(url)
        return {"data": []} if body else None

    lines = [f"Line {number} of a novel" for number in range(5000)]
    with (
        tempfile.TemporaryDirectory() as folder,
        mock.patch.object(scryfall, "CACHE", os.path.join(folder, "cards")),
        mock.patch.object(scryfall, "get_json", answer),
    ):
        try:
            analyze.fetch_cards(lines, False, lambda line: None)
            said = ""
        except SystemExit as error:
            said = str(error.code)
        early = len(asked)
        few = analyze.fetch_cards(lines[:100], False, lambda line: None)
    return [
        (f"a novel isn't a decklist: {said}", "Is it a decklist" in said),
        (f"found out early: {early} requests", early < 10),
        ("a hundred unknown names are still searched for",
         not few and len(asked) > early + 100),
    ]  # fmt: skip


def _shared_names() -> list[tuple[str, bool]]:
    """Checks the names Scryfall's collection lookup gets wrong.

    With both in a deck, it answers Grave Researcher // Reanimate for
    "Reanimate" too, and it doesn't know the other name a card was printed
    with. Only a search for the whole name does.
    """
    both = "Grave Researcher // Reanimate"
    printed, real = "Gloria, the Great Armorer", "Araña, Heart of the Spider"

    def answer(url: str, body: Any = None) -> Any:
        """Answers as Scryfall does."""
        if body is not None:
            return {"data": [{"name": both}]}
        if url.endswith("/cards/named?exact=Reanimate"):
            return {"name": "Reanimate"}
        asked = urllib.parse.unquote(url)
        if printed in asked:
            whole_name = f'?q=!"{printed}"' in asked
            found = {"total_cards": 1, "data": [{"name": real}]}
            return found if whole_name else None
        # The search finds both cards, so it can't tell which.
        return {"total_cards": 2, "data": []} if "search" in url else None

    lines: list[str] = []
    saved = scryfall.CACHE, scryfall.get_json
    with tempfile.TemporaryDirectory() as folder:
        scryfall.CACHE = os.path.join(folder, "card_cache.json")
        scryfall.get_json = answer
        try:
            found = scryfall.lookup(
                ["Grave Researcher", "Reanimate", printed], log=lines.append
            )
        finally:
            scryfall.CACHE, scryfall.get_json = saved
    return [
        (
            f"shared and other printed names are all found: {lines}",
            {name: card["name"] for name, card in found.items()}
            == {
                "Grave Researcher": both,
                "Reanimate": "Reanimate",
                printed: real,
            },
        ),
        (
            "a link leaves out cards with the name as their second half",
            scryfall.card_page("Reanimate").endswith("%22+-is%3Aprepare"),
        ),
        (
            "but not when that's the card",
            "prepare" not in scryfall.card_page(both),
        ),
    ]


# Bracket from Game Changers: (cards in the deck, lowest bracket, counted as
# Game Changers, counted as banned). The lists here are made up: "GC1".."GC7"
# are Game Changers, Mana Vault and Mox Opal are also Permanent Fast Mana,
# "Old Ban" is banned, and "Unbanned" is on both lists as Scryfall shows a
# card on unban day.
FAKE_LISTS = {
    "banned": ["Old Ban", "Unbanned"],
    "game_changers": [
        "GC1",
        "GC2",
        "GC3",
        "GC4",
        "GC5",
        "GC6",
        "GC7",
        "Mana Vault",
        "Mox Opal",
        "Unbanned",
    ],
}


BRACKET_CASES = [
    (["Sol Ring"], 1, 0, 0),
    (["GC1", "GC2", "GC3"], 3, 3, 0),
    (["GC1", "Mana Vault"], 4, 2, 0),  # fast mana: not Bracket 3
    (["GC1", "GC2", "GC3", "GC4"], 4, 4, 0),
    (["GC1", "GC2", "GC3", "GC4", "GC5", "GC6", "GC7"], 5, 7, 0),
    (["GC1", "GC2", "GC3", "GC4", "Mana Vault", "Mox Opal"], 4, 6, 0),
    (["Old Ban", "Sol Ring"], 1, 0, 1),
    (["Unbanned"], 3, 1, 0),  # on both lists: a Game Changer
]


def check_brackets() -> int:
    """Checks brackets, and the note once their rules are old."""
    results = support.Results("brackets")
    for deck, bracket, changers, banned in BRACKET_CASES:
        result = legality.check(deck, FAKE_LISTS)
        got = (
            result["bracket"],
            len(result["game_changers"]),
            len(result["banned"]),
        )
        if got != (bracket, changers, banned):
            results.fail(
                f"{deck}: got {result}; expected Bracket "
                f"{bracket}, {changers} Game Changers, {banned} banned"
            )
    # The report names the cards behind the bracket.
    reasons = legality.check(["GC1", "Mana Vault"], FAKE_LISTS)["reasons"]
    if reasons != [
        "Not Bracket 3: Mana Vault is Permanent Fast Mana, which it doesn't "
        "allow.",
        "Not Brackets 1-2: they allow no Game Changers; you have 2 "
        "(GC1, Mana Vault).",
    ]:
        results.fail(f"reasons: got {reasons}")
    # Rules written here get old: the report says so after a while.
    last_day = legality.RULES_DATE + legality.RULES_AGE
    day_after = last_day + datetime.timedelta(days=1)
    result = legality.check([], FAKE_LISTS)
    if legality.rules_note(last_day) or legality.long_date(
        legality.RULES_DATE
    ) not in " ".join(legality.describe(result, today=day_after)[-1:]):
        results.fail("old bracket rules aren't pointed out, or too soon")
    return results.finish(len(BRACKET_CASES) + 2)


# What a damaged card cache, or saved lists, could hold instead.
BROKEN = ("", "null", "5", "[]", '"text"', "{", '{"Sol Ring": null}',
          '{"fetched": "2026-12-14T00:00:00+00:00"}')  # fmt: skip


def check_broken_saves() -> int:
    """Checks a damaged card cache or saved list is fetched again.

    So is a list whose date can't be read, or is still to come: the
    computer's clock was wrong, and the list would never be refreshed.
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    day = datetime.timedelta(days=1)
    checks = []
    with (
        tempfile.TemporaryDirectory() as folder,
        mock.patch.object(scryfall, "CACHE", os.path.join(folder, "cards")),
        mock.patch.object(legality, "LISTS", os.path.join(folder, "lists")),
        mock.patch.object(legality, "search_names", lambda query: [query]),
    ):

        def save(path: str, text: str) -> None:
            """Saves a damaged file."""
            with open(path, "w", encoding="utf-8") as saved:
                saved.write(text)

        def refreshed() -> bool:
            """Says whether the lists are fetched, not the saved ones."""
            lists = legality.load_lists(log=lambda line: None)
            return bool(lists and lists["banned"] != ["Saved"])

        for text in (*BROKEN, support.TOO_DEEP):
            save(scryfall.CACHE, text)
            cards = scryfall.load_cache()
            checks.append((f"card cache {text[:20]!r}", cards == {}))
            save(legality.LISTS, text)
            checks.append((f"lists {text[:20]!r}", refreshed()))
        for fetched, due in (
            ("yesterday", True),
            ("", True),
            (now.replace(tzinfo=None).isoformat(), True),
            ((now + 2 * day).isoformat(), True),
            ((now - 2 * day).isoformat(), True),
            ((now - day / 2).isoformat(), False),
        ):
            lists = {"fetched": fetched, "banned": ["Saved"],
                     "game_changers": []}  # fmt: skip
            save(legality.LISTS, json.dumps(lists))
            checks.append((f"lists from {fetched!r}", refreshed() == due))
    return support.tally("broken saves", checks)


class _CutOff(io.BytesIO):
    """A reply whose connection drops partway."""

    def read(self, size: int | None = -1, /) -> bytes:
        """Gives what came, as http.client does."""
        raise http.client.IncompleteRead(b'{"data": [')


def check_bad_replies() -> int:
    """Checks a reply that isn't Scryfall's, or Archidekt's, is explained.

    A Wi-Fi sign-in page answers every address, and a download can stop
    partway. Saved cards and lists are used if there are any.
    """
    replies = {
        "a sign-in page": io.BytesIO(b"<html>Sign in</html>"),
        "nothing": io.BytesIO(b""),
        "a garbled one": io.BytesIO(support.TOO_DEEP.encode()),
        "a list": io.BytesIO(b"[1, 2]"),
        "no cards": io.BytesIO(b'{"data": null, "cards": 1}'),
        "other things": io.BytesIO(b'{"data": [1], "cards": [1]}'),
        "cut off": _CutOff(),
    }
    saved = {"name": "Sol Ring", "fetched_at": "2020-01-01"}
    checks = []
    with (
        tempfile.TemporaryDirectory() as folder,
        mock.patch.object(scryfall, "CACHE", os.path.join(folder, "cards")),
        mock.patch.object(legality, "LISTS", os.path.join(folder, "lists")),
        mock.patch.object(time, "sleep"),
    ):
        scryfall.save_cache({"Sol Ring": saved})
        for what, reply in replies.items():

            def answer(
                *_: object, reply: io.BytesIO = reply, **__: object
            ) -> io.BytesIO:
                """Answers every address with this, however often."""
                return type(reply)(reply.getvalue())

            lines: list[str] = []
            with mock.patch.object(urllib.request, "urlopen", answer):
                cards = scryfall.lookup(["Sol Ring"], log=lines.append)
                lists = legality.load_lists(log=lines.append)
                try:
                    analyze.fetch_cards(["Forest"], False, lines.append)
                    said = ""
                except SystemExit as error:
                    said = str(error.code)
                try:
                    decklinks.fetch("https://archidekt.com/decks/1/x")
                    told = ""
                except ValueError as error:
                    told = str(error)
            checks += [
                (f"{what}: the saved card is used", cards["Sol Ring"] == saved),
                (f"{what}: no lists, and it says so", lists is None
                 and "Couldn't update" in lines[1]),
                (f"{what}: a new card stops the check",
                 "Couldn't reach Scryfall" in said),
                (f"{what}: an Archidekt link too",
                 "export the deck as text" in told),
            ]  # fmt: skip
    return support.tally("bad replies", checks)
