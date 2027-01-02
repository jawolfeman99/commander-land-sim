"""Checks a results folder: what's saved, and that its pages draw again."""

import dataclasses
import html.parser
import json
import os
import tempfile
from typing import Any, Literal

from modules import (
    classify,
    commanders,
    deck_results,
    deckbuilding,
    deckfile,
    decklist,
    legality,
    options,
    result_pages,
    results,
    rule_check,
    scryfall,
    sim_rows,
    staging,
    typed_json,
)
from tests.checks import decks, sims, support

PAGES = (result_pages.REPORT, result_pages.DECKLIST, result_pages.SIMS)


def found_in(
    case: str,
) -> tuple[deck_results.DeckResults, dict[str, scryfall.Card]]:
    """Returns what a check of a test deck finds, and its cards.

    The sims' rows are the made-up deck's (sims.played_rows): real numbers,
    without playing every sim again.
    """
    list_file, options = decks.CASES[case]
    parsed = deckfile.read(os.path.join(support.DECKS, list_file))
    cards = support.read_json(support.CARDS)
    commander = commanders.find_commander(
        parsed, cards, options.get("commander")
    )
    entries, profile = classify.build(parsed, cards, commander)
    companion = commanders.find_companion(parsed, cards, commander)
    legal = legality.check(
        [entry["name"] for entry in entries], support.read_json(support.LISTS)
    )
    checked = rule_check.check(
        parsed,
        cards,
        commander,
        entries,
        deckbuilding.deck_rules(
            [cards[name] for name in commander if name in cards]
        ),
        legal,
        banned_list=support.CHECKED.date(),
        when=support.CHECKED,
    )
    found = deck_results.DeckResults(
        source="pasted list",
        short_name="pasted list",
        commander=commander,
        listing=decklist.build(parsed, cards, commander, companion, entries),
        entries=entries,
        profile=profile,
        checked=checked,
        legal=legal,
        rows=list(sims.played_rows().values()),
    )
    return found, cards


def _pages(folder: str) -> dict[str, bytes]:
    """Returns the pages in a results folder, removing them."""
    pages = {}
    for name in PAGES:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            with open(path, "rb") as page:
                pages[name] = page.read()
            os.remove(path)
    return pages


def _refused(folder: str) -> str:
    """Returns why a folder's results can't be read back, or ""."""
    try:
        results.load(folder)
    except results.LoadError as error:
        return str(error)
    return ""


def check_results() -> int:
    """Checks a results folder holds a whole check, and draws again from it.

    What's read back is what was saved and gives the very same pages, a check
    without the sims leaves none of the last one's numbers, a sim that failed
    leaves its full error, and a folder that can't be read says why.
    """
    checks = []
    # A deck with a companion, one with a card that isn't found and extra
    # copies, one with cards that aren't out yet, and one with no commander.
    for case in (
        "lutri_companion_block",
        "edge_copies",
        "not_legal_cards",
        "jasper_no_commander",
    ):
        found, cards = found_in(case)
        with tempfile.TemporaryDirectory() as folder:
            results.save_deck(folder, found, cards, "1 Forest\n", ["a.txt"])
            results.save_sims(folder, found.rows or [])
            results.write_pages(folder, found)
            pages = _pages(folder)
            again = results.load(folder)
            results.write_pages(folder, again)
            checks += [
                (f"{case}: read back as it was saved", again == found),
                (f"{case}: three pages", len(pages) == len(PAGES)),
                (f"{case}: the same pages again", _pages(folder) == pages),
            ]
            found.rows = None
            results.save_deck(folder, found, cards)
            left = set(os.listdir(os.path.join(folder, results.DATA)))
            checks += [
                (
                    f"{case}: no old numbers left without the sims: {left}",
                    left
                    == {
                        results.CLASSIFICATION,
                        results.AS_GIVEN,
                        results.DECK,
                    },
                ),
                (
                    f"{case}: read back without the sims",
                    results.load(folder) == found,
                ),
            ]
    return support.tally(
        "results folder",
        checks + _failed_sim() + _unreadable() + _misfits() + _in_the_way(),
    )


def _in_the_way() -> list[tuple[str, bool]]:
    """Checks --out never replaces files that aren't an earlier check's."""
    found, cards = found_in("edge_copies")
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        deck = os.path.join(folder, result_pages.LIST_FILE)
        results.write_text(deck, "1 Sol Ring\n")
        mine = os.path.join(folder, "deck.json")
        results.write_text(mine, "mine")

        def ask(source: str) -> str:
            """Returns why --out can't be this folder, or ""."""
            words = [source, "--out", folder]
            try:
                staging.decks_to_check(options.read(None, words))
            except SystemExit as error:
                return str(error.code)
            return ""

        checks += [
            ("--out in the list's own folder", not ask(deck)),
            ("but not over another list", "decklist.txt" in ask("other.txt")),
        ]
        results.save_deck(folder, found, cards, list_file=deck)
        with open(deck, encoding="utf-8") as kept:
            checks.append(
                ("the list itself is kept", kept.read() == "1 Sol Ring\n")
            )
        os.remove(deck)
        results.save_deck(folder, found, cards)
        results.save_sims(folder, found.rows or [])
        results.write_pages(folder, found)
        results.save_text(folder, found, [])
        checks += [
            ("--out over an earlier check's results", not ask("other.txt")),
            ("a file of yours beside them stays", os.path.isfile(mine)),
        ]
        os.remove(os.path.join(folder, results.DATA, results.DECK))
        said = ask("other.txt")
        missed = [
            name
            for name in _written(folder) - {"deck.json"}
            if name not in said
        ]
        checks.append((f"every file it writes is looked for: {missed}",
                       not missed))  # fmt: skip
    return checks


def _written(folder: str) -> set[str]:
    """Lists every file in a folder, those in its own folders too."""
    return {
        os.path.relpath(os.path.join(where, name), folder)
        for where, _, names in os.walk(folder)
        for name in names
    }


def _failed_sim() -> list[tuple[str, bool]]:
    """Checks a sim that failed leaves its full error."""
    found, cards = found_in("edge_copies")
    row: sim_rows.Row = {
        "folder": "ramp",
        "question": "Is 8 ramp right?",
        "answer": "couldn't run on this deck (KeyError: 'x')",
        "value": "",
        "value_label": "",
        "margin": "",
        "games": "",
        "details": None,
        "error": "Traceback: in my_function\nKeyError: 'x'\n",
    }
    found.rows = [row]
    with tempfile.TemporaryDirectory() as folder:
        results.save_deck(folder, found, cards)
        results.save_sims(folder, found.rows)
        path = os.path.join(folder, results.DATA, results.ERRORS)
        with open(path, encoding="utf-8") as errors:
            text = errors.read()
        again = results.load(folder)
    return [
        ("a failed sim's full error is kept", row["error"] in text),
        ("and which sim it was", "ramp: Is 8 ramp right?" in text),
        ("and it reads back", again == found),
    ]


def _unreadable() -> list[tuple[str, bool]]:
    """Checks a folder that can't be read back says why."""
    found, cards = found_in("edge_copies")
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        checks.append(("an empty folder", "no saved check" in _refused(folder)))
        results.save_deck(folder, found, cards)
        results.save_sims(folder, found.rows or [])
        data = os.path.join(folder, results.DATA)
        changes: list[tuple[str, str, Any]] = [
            # From before the report said what the benchmark deck is.
            (
                results.SIMS,
                "your-deck: no 'typical_deck'",
                lambda saved: saved[0]["details"].pop("typical_deck"),
            ),
            (results.DECK, "no 'groups'", lambda saved: saved.pop("groups")),
            # From before it said which cards the sims charge too little for.
            (
                results.DECK,
                "no 'too_cheap'",
                lambda saved: saved["cards"][0].pop("too_cheap"),
            ),
        ]
        for name, why, change in changes:
            path = os.path.join(data, name)
            with open(path, encoding="utf-8") as saved_file:
                text = saved_file.read()
            saved = json.loads(text)
            change(saved)
            results.write_text(path, json.dumps(saved))
            said = _refused(folder)
            checks.append((f"an older {name}: {said}", why in said))
            results.write_text(path, text[:-20])
            said = _refused(folder)
            checks.append((f"a cut-off {name}: {said}", "damaged" in said))
            results.write_text(path, support.TOO_DEEP)
            said = _refused(folder)
            checks.append((f"a garbled {name}: {said}", "damaged" in said))
            results.write_text(path, text)
        checks.append(("and as it was, it reads", not _refused(folder)))
        path = os.path.join(data, results.DECK)
        with open(path, encoding="utf-8") as saved_file:
            text = saved_file.read()
        for other in ("[]", "5", "null", '{"cards": null}', '{"cards": [1]}'):
            results.write_text(path, other)
            checks.append(
                (f"deck.json with {other}", "damaged" in _refused(folder))
            )
        results.write_text(path, text)
        path = os.path.join(data, results.SIMS)
        with open(path, encoding="utf-8") as saved_file:
            rows = json.load(saved_file)
        once = rows[0] | {"folder": "asked-once", "details": {"old": 1}}
        results.write_text(path, json.dumps([once, *rows]))
        checks.append(
            (
                "a question that's gone since is left out",
                results.load(folder) == found,
            )
        )
    return checks


def _misfits() -> list[tuple[str, bool]]:
    """Checks what typed_json reads back, and what it refuses."""
    fits: list[tuple[Any, Any]] = [
        ({2: 1.5, 10: 3}, dict[int, float]),
        ({"G": 3}, dict[str, int]),
        ((0.25, 1), tuple[float, float]),
        ([(1, "a"), (2, "b")], list[tuple[int, str]]),
        ("", float | str),
        (None, dict[int, int] | None),
        (support.CHECKED, type(support.CHECKED)),
        (rule_check.Problem("Too big.", "Cut 1."), rule_check.Problem),
    ]
    refused: list[tuple[Any, Any, str]] = [
        ({"a": 1}, dict[int, float], "data's key: 'a' isn't a number"),
        ([1, 2, 3], tuple[float, float], "data: [1, 2, 3] isn't"),
        ({"x": ["a"]}, dict[str, list[float]], "data[x][0]: 'a' isn't"),
        (True, float, "data: True isn't"),
        ("up", Literal["yes", "no"], "data: 'up' isn't"),
        ({"text": "Too big."}, rule_check.Problem, "data: no 'fix'"),
        (7, rule_check.Problem, "data: 7 isn't Problem"),
        ([], float | None, "data: [] isn't"),
    ]
    checks = [
        (
            f"{value!r} comes back from JSON",
            support.save_problem(value, shape, "data") == "",
        )
        for value, shape in fits
    ]
    for data, shape, why in refused:
        try:
            typed_json.restore(data, shape)
            said = ""
        except typed_json.MisfitError as error:
            said = str(error)
        checks.append((f"{data!r} refused: {said!r}", said.startswith(why)))
    for text in ("NaN", '{"a": [-Infinity]}', "[1e999]", support.TOO_DEEP):
        try:
            typed_json.loads(text)
            refuses = False
        except ValueError:
            refuses = True
        checks.append((f"{text[:20]} isn't read", refuses))
    return checks


# A script put in someone's saved results, where a page might show it.
SCRIPT = "\"><script>alert(1)</script><img src=x onerror=alert(1)>'"


class _Scripts(html.parser.HTMLParser):
    """Finds whatever in a page would run as a script."""

    def __init__(self, page: str) -> None:
        """Reads the page."""
        super().__init__()
        self.found: list[str] = []
        self.feed(page)

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Notes a script, a handler such as onerror, or a javascript link."""
        if tag == "script" or any(
            name.startswith("on") or (value or "").startswith("javascript:")
            for name, value in attrs
        ):
            self.found.append(self.get_starttag_text() or tag)


def _texts(value: Any, name: str = "") -> set[str]:
    """Names the fields that hold text, all the way down."""
    if isinstance(value, dict):
        return {key for k, part in value.items() for key in _texts(part, k)}
    if isinstance(value, list):
        return {key for part in value for key in _texts(part, name)}
    return {name} if isinstance(value, str) else set()


def _poisoned(value: Any, field: str, text: str, name: str = "") -> Any:
    """Returns saved data with this put in every text a field holds."""
    if isinstance(value, dict):
        return {k: _poisoned(part, field, text, k) for k, part in value.items()}
    if isinstance(value, list):
        return [_poisoned(part, field, text, name) for part in value]
    if name == field and isinstance(value, str):
        return text if text.startswith("javascript:") else value + text
    return value


def check_hostile() -> int:
    """Checks a results folder someone sends can't run a script.

    Each field that holds text has one put in it, in turn, and the pages are
    drawn from that. A folder that's refused is safe too.
    """
    found, cards = found_in("edge_copies")
    # So every field that holds a list of words has one.
    for row in found.rows or []:
        if row["folder"] == "your-deck" and row["details"]:
            row["details"]["causes"] = ["cheaper spells"]
    found.listing = dataclasses.replace(
        found.listing, url="https://archidekt.com/decks/1"
    )
    ran: dict[str, list[str]] = {}
    drawn = 0
    with tempfile.TemporaryDirectory() as folder:
        results.save_deck(folder, found, cards)
        results.save_sims(folder, found.rows or [])
        saved = {}
        for name in (results.DECK, results.SIMS):
            path = os.path.join(folder, results.DATA, name)
            with open(path, encoding="utf-8") as data:
                saved[path] = json.load(data)
        fields = {key for data in saved.values() for key in _texts(data)}
        tries = [(field, SCRIPT) for field in sorted(fields)]
        tries.append(("url", "javascript:alert(1)"))
        for field, text in tries:
            for path, data in saved.items():
                results.write_text(
                    path, json.dumps(_poisoned(data, field, text))
                )
            try:
                pages = results.write_pages(folder, results.load(folder))
            except (results.LoadError, KeyError):
                continue
            drawn += 1
            for page in pages:
                with open(
                    os.path.join(folder, page), encoding="utf-8"
                ) as drawn_page:
                    scripts = _Scripts(drawn_page.read()).found
                if scripts:
                    ran[f"{field} in {page}"] = scripts[:1]
    return support.tally(
        "hostile results",
        [
            (f"no script runs: {ran}", not ran),
            (f"most fields were drawn: {drawn} of {len(tries)}",
             drawn > len(tries) / 2),
        ],
    )  # fmt: skip
