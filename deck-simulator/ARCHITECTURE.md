# How the deck simulator fits together

A guide for people who want to read or change the code. For running it, see the [README](README.md). The simulator
lives in `deck-simulator/`; the episode sims it plays are in the project folder above it (`..`).

## What's here

| Where | What it is |
|---|---|
| `../landsim.py`, `../two-land-hand/`, `../ramp/`, `../card-draw/` | The first videos. Each folder is self-contained, with its own copy of the deck, mulligan and play rules. |
| `../curve/curve.py` | The shared engine every later video uses: build a 99-card library, mulligan, play a goldfish game, count what happened. |
| `../slow-hand/`, `../solring/`, `../tapped/`, `../five-lands/`, `../missing-color/`, `../colors/`, `../bonus-*/` | Later videos. Each imports `curve.py` (and sometimes another folder's sim) and asks one question. |
| `analyze.py` and `modules/` | Read a real decklist, look its cards up, sort them into the kinds the sims know, and run the deck through every sim. |
| `decks/`, `results/`, `cache/` | Your decklists, their reports, and the saved card data (`cache/card_cache.json`) and banned list. |
| `tests/` | The tests, with their decks and expected results. |
| `tests/sisko/` | One real deck played card by card, with a rule written for each card. |
| `../web/` | A JavaScript copy of `curve.py`, so the sim runs in a browser. |
| `check-decks.bat`, `check-decks.command` | Double-click launchers: find Python 3.10 or newer (or help install it), then a menu (every deck in `decks/`, one file by its full path, a pasted list, or quit) runs `analyze.py --menu` (messages name the menu's choices, and an empty `decks/` doesn't ask for a paste) and opens the reports. Given options, they skip the menu. |

Each video folder follows one pattern: `<sim>.py` (the sim, with a `deck` and a `hand` command), `run_experiments.py`
(writes `data/*.csv`), `make_charts.py` (draws `charts/*.png`) and a `README.md`. `data/` and `charts/` are what the
video showed, so they're committed and never change unless the model does.

## One deck through `analyze.py`

```
decklist ──► staging ──► deckfile ──► scryfall ──► legality
 (file,      (which       (reads the    (card data,   (bans, Game
  link,       decks, and   list's        cached in     Changers,
  paste)      where the    format)       card_cache)   bracket)
              results go)                                  │
                                                           ▼
   report.html ◄── html_report ◄── run_sims ◄──────── classify
   decklist.html    result_pages   (every sim,         (each card's kind,
   sims.html                        in batches,         commander rules,
   report.txt, data/                on every core)      deck size)
```

1. **Finding the decks** (`modules/staging.py`, `modules/decklinks.py`). With no arguments, every list in `decks/`.
   Otherwise files, a public Archidekt link (read through Archidekt's API; other sites only offer text exports) or
   `-` for a paste. Each deck gets a results folder.
2. **Reading the list** (`modules/deckfile.py`). Moxfield, Archidekt, Arena, MTGO (`.dek` too), TappedOut and plain
   "1 Sol Ring" lists, with their commander, companion and sideboard sections. Lines over 1,000 characters are
   skipped and counts are capped at 999, so a pasted mess can't hang it (`fuzz.py` checks this).
3. **Looking up cards** (`modules/scryfall.py`). Each card is fetched from Scryfall and kept in
   `cache/card_cache.json`, then fetched again after 30 days in case Wizards reworded it. Without internet the saved
   copies are used. This is the only code that talks to Scryfall, and it refuses any
   other address.
4. **Legality** (`modules/legality.py`). The banned list and Game Changers come from Scryfall searches, refreshed
   daily. What Scryfall can't search (fast mana, bracket limits) is written in the file with its source date; once
   that's 180 days old, every report says the bracket rules may have changed. `modules/rule_check.py` puts every
   problem in one list, each with its fix: size, commander, banned cards, colors, copies. The screen, `report.txt` and
   the box at the top of `report.html` all show that list, with when the deck was checked and the banned list's date
   (bans change, so a verdict is only good for its day).
5. **Sorting** (`modules/classify.py` and the modules it lists). Every card becomes one kind the sims know: `land` (tapped, fetch), `sol`, `rock`,
   `dork`, `growth`, `cultivate`, `cantrip`, `draw2`, `draw3`, `engine`, `value` or `spell` at its mana value. The
   rules read the card's text, so they're heuristics; users correct them with `--overrides` or `--as`. They're
   split by what they read: `cardtext` puts a card's text in one form, `land_cards`, `ramp_cards` and `draw_cards`
   hold each kind's rules, and `cardsort.classify_card` tries them in that order. `commanders` finds the commander
   and checks the command zone (partners, Backgrounds, Doctors), `abilities` reads what a commander or a pair does
   (a Background's gift, one partner exiling cards the other casts) into a typed `CommanderAbility`, with notes on what the sims miss (an
   expensive ability like Sisko's), which make the report warn that its plan may be off, `deckbuilding` reads deck-building rules (the
   Rulebreakers), copies and legality, and `notes` names mana the sims don't play (Treasure, rituals, lands and creatures from the graveyard) and draw cards they charge too little for.
   `classify.build` puts it together and scales odd-sized decks to 99. Each module uses only those before it in that
   order, so a fix to one kind of card stays in its file. A rule it can't read is reported and its check skipped,
   never guessed.
6. **Running the sims** (`modules/run_sims.py`). It plays every question in the list in `modules/questions/__init__.py`
   and makes a report row of each answer. A question is one file in `modules/questions/`, with all there is to it: how it
   turns the deck's counts into its sim's settings, the numbers it saves, its verdict, its tables and its part of the
   report (see "A new question" below). The first three play the deck itself on `curve.py`: next to the
   videos' typical deck (`your_deck.py`), with 3 fewer to 3 more lands, and every one-card swap (a land, a rock, a draw spell...) to
   find the one that helps most. The fourth, `plan`, plays about 50 to 70 plans of up to 4 card changes and keeps the one
   that brings the deck's vital signs (`modules/health.py`) closest to healthy; it plays a quarter of the games,
   since it plays so many decks. The fifth, `trade-offs`, swaps four cards three ways (bigger
   spells, cheaper ones, more lands) on the same games as the plan, for the page's "Room to play with". The rest ask
   each video's question; what the opening-hand ones share is in `modules/hands.py`. The colors question plays your real lands next to the same
   deck whose lands all make every color; since any land then pays for anything, that second deck is played as a
   one-color deck, with the same basics for Rampant Growth to find.
7. **Writing the report** (`modules/html_report.py`). One self-contained page, no scripts, that links to
   the folder's other pages (`modules/result_pages.py`): the decklist, grouped by card type by `modules/decklist.py`, and
   every question's numbers as tables (`report.txt` shows the same tables, laid out by `modules/text_report.py`).
   `modules/page_shell.py` is their shared look.
   Each sim's row carries its `details` (its numbers for the charts), in a class its question's file defines, so a
   misspelled name fails the type check instead of a report. `modules/results.py` saves all
   of it in the folder's `data/` and can read it back, so the pages can be drawn again without playing a game. The
   pages put the questions' own verdicts, tables and sections together. A verdict (Try this / Worth a look / Looks good / Too close to call)
   counts a difference only when it beats its margin of error and half a mana (`modules/advice.py`), and
   `modules/charts.py` draws the inline SVG charts.
   The page opens with the vital signs and the plan: `modules/health.py` says what each sign measures, when it's
   healthy (next to the benchmark deck, by a set margin), and `modules/card_changes.py` which real cards a plan cuts.
   `modules/mana_budget.py` says whether the deck is fast (its mana covers its cards, so it runs out of them) or big (it runs
   out of mana), from what the cards it drew cost and all the mana it had, which `curve.py` adds up when asked.

### Batches and the margin of error

`run_sims` splits each sim's games into batches (10 by default) with seeds 1, 2, 3... and plays every batch on its
own core. It does this without changing any question: `run.load()` hands the question a stand-in for the sim that plays
the batch and records the results, then the question is asked again with the recorded results, once averaged for the
answer and once per batch for the 95% margin of error (`modules/batch_math.py`). `--batches 1` is the single seed-1 run the videos made.

## The engine and its one rule

`curve.py` holds `build_deck`, `mulligan` (London, first one free), `play` (one goldfish game: land, commander,
ramp, draw, then the biggest spell that fits) and `Tally` (what the report counts).

**Changing `curve.py` changes the numbers of every video after the mana curve one**, and the web page's too. So new
behavior is always a new option whose default plays exactly as before: `tapped=`, `fetches=`, `colors=`,
`search_rng=`, `cmdr_ability=` (and `partner=` in the missing color sim's `colorsim.play`). A new episode adds an option or a `Tally` subclass; it never edits what's there.

Every run is seeded (`random.Random(seed)`, default 1), so the same command gives the same numbers on any machine.
Comparisons replay the same seed on both sides, so the difference comes from the change alone. Land searches draw
from their own random stream (seed + 1,000,003), so turning them on doesn't move the shuffles.

## Tests

| Command | What it guards | When to run it |
|---|---|---|
| `python tests/check.py` | The list reader, the card sorter (55 test decks, each from a real bug, plus 941 coverage cards, 2,973 most-played cards, lands and mana rocks, and made-up cards), legality, links, every sim's numbers, the charts and the report page. The checks are in `tests/checks/`; `--list` names them, and `python tests/check.py report charts` runs only those two | After any change to `modules/` or `analyze.py` |
| `python tests/engines.py` | Every episode's default command still plays the same games | After any change to an engine, especially `curve.py` |
| `python tests/fuzz.py` | Junk lists never crash or hang the readers | After a change to the readers |
| `python tests/every_card.py --baseline`, then without | What a sorter change does to every Commander card (downloads them) | Before and after a change to the sorter |
| `python tests/every_card.py --crash-check` | No card in the game crashes the code | CI runs it every Monday |
| `python tests/every_card.py --pinned-check` | Scryfall didn't reword a pinned test card so that it sorts differently (the tests would pass on the old copy) | CI runs it every Monday; `--refresh-pinned` then `check.py` to take the new wording |
| `python analyze.py --explain "Card"` | Nothing: it shows how the sorter reads one card, the rule that decided and the patterns its text matches | When a card is sorted wrong |
| `python tests/tag_check.py` | Where the sorter and Scryfall's community tags disagree | When hunting for misread cards |
| `python -m ruff format . && python -m ruff check . && python -m mypy` | Style and types (Google style, strict mypy) | Before every commit |

CI (`.github/workflows/checks.yml`) runs the first three and the style checks on Linux and Windows, Python 3.10 and
3.13, plus the web page's check, on every push.

When a check fails, read the diff. If the new result is right, accept it with `--update` and commit the new expected
files with the change that caused it. The test decks' are in `tests/expected/decks/`, a file for each topic (cards,
notes, commanders, counts, rules) and a line for each fact about a deck, so teaching the simulator something new about
decks changes one of them.

## When something looks wrong

A deck's results folder keeps everything its check found, in `data/`.

| What's wrong | Where to look |
|---|---|
| A sim "couldn't run on this deck" | `data/errors.txt`: the full error, down to the line of code. `python analyze.py mydeck.txt --sims ramp` plays only that sim. |
| A number in the report | `data/sims.json`: every sim's answer and all the numbers behind its charts, by turn. `data/deck.json`: every card, how it was sorted and why, and the options the check was run with. |
| How a page looks or reads | Change it, then `python analyze.py --redraw results/mydeck`: that draws the folder's pages again from its saved numbers, in about a second and without playing a game. |
| A card | `python analyze.py --explain "Card"`: the text the rules read, and which rule decided. |

## Common changes

**A card is sorted wrong.** `analyze.py --explain "Card"` shows the text the rules read and which rule decided. Find
the rule in its module (`land_cards`, `ramp_cards`, `draw_cards`, `notes`, ...) and fix the rule, not the one card. Add the card to a test
deck (or a made-up card to `CARD_CASES` in `tests/checks/cards.py`), run `every_card.py` before and after to see what else moved, and
`check.py --update`. The popular cards (`tests/popular_cards.json`, EDHREC's most-played) were each checked by hand:
if a fix moves one, make sure the new sorting is right before you update. A card sorted a certain way on purpose
goes in `tests/judgments.tsv` with the reason; if a fix moves one, `check.py` prints that reason, and the line changes
only if the reason no longer holds.

**A new set brings a new kind of card.** `every_card.py --pick-coverage`, then `check.py --update`, and read what
changed.

**The pages' look or wording.** `--redraw` (above) shows the change on decks you've already checked. `report.txt` stays as
it was printed.

**A new question for `analyze.py`.** One file and one line. Copy the file in `modules/questions/` most like it (`tapped.py`
is a short one; an opening hand's is shorter still, like `five_lands.py`), name it after the question's folder, and add its
`QUESTION` to the list in `modules/questions/__init__.py`. The top of `modules/question.py` shows the least a file needs.
The screen, `report.txt`, `data/` and the sims page then have it. Give it a `heading` and a `verdict` and it's in the
report too, and with an `about` in "Findings by topic". `python tests/check.py rows report` checks all of that.

**The bracket rules change.** Update `RULES_DATE`, `FAST_MANA`, `BRACKET_LIMITS` and `BRACKET_NAMES` in
`modules/legality.py` (the comment there links the announcement), then `python tests/check.py brackets`.

**A new video.** A new folder following the pattern above. If it needs new engine behavior, add a defaulted option
to `curve.py` and check that `engines.py` still passes. Add a section to the README and a question for `analyze.py`
(above).

## Safety

- Network calls go only to Scryfall's API and Archidekt's deck API, at addresses the code builds itself.
- Files later runs depend on (the card cache, the banned list) are written to a temporary file and then swapped in,
  so a crash never leaves half a file. A broken one is set aside as `.broken` and fetched again.
- Decklist readers skip huge lines and cap counts, so pasted text can't hang them.
- ruff's security rules (Bandit) run on every push.
