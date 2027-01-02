# How the deck simulator fits together

A guide for people who want to change the code. For running it, see the [README](README.md). **New to the project?** Read
`TECHNICAL_DESIGN.docx` first: an overview of how it's built and why, in plain words. This guide has the details; what one
part does, and how to use it, is at the top of its own file. The simulator
lives in `deck-simulator/`, and the videos' sims it plays are in the project folder above it (`..`).

- **Changing something?** Go to [where to make a change](#where-to-make-a-change).
- **Something wrong?** Go to [when something looks wrong](#when-something-looks-wrong).

## What's here

| Where | What it is |
|---|---|
| `../landsim.py`, `../two-land-hand/`, `../ramp/`, `../card-draw/` | The first videos. Each folder is self-contained, with its own copy of the deck, mulligan and play rules. |
| `../curve/curve.py` | The shared engine every later video uses: build a 99-card library, mulligan, play a goldfish game, count what happened. |
| `../slow-hand/`, `../solring/`, `../tapped/`, `../five-lands/`, `../missing-color/`, `../colors/`, `../curve-shape/`, `../bonus-*/` | Later videos. Each imports `curve.py` (and sometimes another folder's sim) from the folders beside it, so the folders must stay side by side. |
| `analyze.py` and `modules/` | Read a real decklist, look its cards up, sort them into the kinds the sims know, and run the deck through every sim. |
| `decks/`, `results/`, `cache/` | Your decklists, their reports, and the saved card data (`cache/card_cache.json`) and banned list. Git ignores all three. |
| `tests/` | The tests, with their decks and expected results. |
| `TECHNICAL_DESIGN.docx`, `design/` | The design document: an overview of how the program is built and why, for anyone. Its words are in `design/design.md`, and `design/build.py` builds it, reading its lists and counts from the code. |
| `tests/sisko/` | One real deck played card by card, with a rule written for each card. It has [its own README](tests/sisko/README.md). |
| `../web/` | A JavaScript copy of `curve.py`, so the sim runs in a browser. |
| `check-decks.bat`, `check-decks.command` | Double-click launchers: find Python 3.10 or newer (or help install it), then a menu (every deck in `decks/`, one file by its full path, a pasted list, or quit) runs `analyze.py --menu` (messages name the menu's choices, and an empty `decks/` doesn't ask for a paste) and opens the reports. Given options, they skip the menu. |

Each video folder follows one pattern:

- `<sim>.py`: the sim, with a `deck` and a `hand` command (`--games`, `--seed`, `--json`). How to use it and what it
  assumes are at its top.
- `run_experiments.py`: the settings behind each `data/*.csv`, played on every core.
- `make_charts.py`: draws `charts/*.png` from them, in a dark palette every folder has its own copy of. `name_a.png`,
  `name_b.png`, ... build one chart up a step at a time, for the video's edit. (In the root folder,
  `run_experiments.py` does this too.)
- `README.md`: how to run it, what it assumes and what it found.

`data/` and `charts/` are what the video showed, so they're committed and never change unless the model does.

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

`analyze.py` only takes the steps in turn. The work is in `modules/`:

1. **Finding the decks** (`options.py`, `staging.py`, `paste.py`, `decklinks.py`). With no arguments, every list in
   `decks/`. Otherwise files, a public Archidekt link (read through Archidekt's API; other sites only offer text
   exports) or a pasted list. Each check gets a results folder. They're checked one after another, and one that can't be
   read is skipped.
2. **Reading the list** (`deckfile.py`). Moxfield, Archidekt, Arena, MTGO (`.dek` too), TappedOut and plain
   "1 Sol Ring" lists, with their commander, companion and sideboard sections.
3. **Looking up cards** (`scryfall.py`). Each card is fetched from Scryfall and kept in `cache/card_cache.json`, then
   fetched again after 30 days in case Wizards reworded it. Without internet the saved copies are used. Cards that have
   a pile of their own (Attractions, stickers, planes) are then taken out of the list (`deckbuilding.set_aside`).
4. **Legality** (`rule_check.py`, `deckbuilding.py`, `legality.py`). Every problem goes in one list, each with its fix:
   size, commander, banned cards, colors, copies. The screen, `report.txt` and the box at the top of `report.html` all
   show that list, with when the deck was checked and the banned list's date (bans change, so a verdict is only good
   for its day). The banned list and Game Changers come from Scryfall searches, refreshed daily. What Scryfall can't
   search (fast mana, bracket limits) is written in `legality.py` with its source date; once that's 180 days old, every
   report says the bracket rules may have changed.
5. **Sorting** (`classify.py` and the modules in its `SORTER` list). Every card becomes one kind the sims know: `land` (tapped,
   fetch), `sol`, `rock`, `dork`, `growth`, `cultivate`, `cantrip`, `draw2`, `draw3`, `engine`, `value` or `spell` at
   its mana value. The rules read the card's text, so they're heuristics; users correct them with `--overrides` or
   `--as`. Each module uses only those before it in that list, so a fix to one kind of card stays in its
   file. `build` sorts the cards one by one, then settles the few that depend on the rest of the deck (a land that needs
   certain cards or whose colors pay only for Vehicles, a draw engine or a commander that needs Vehicles). What a card or
   commander does that the sims don't play is said in a note, and a note about mana or cards a commander makes, or that
   its draw is a guess, puts a warning on the plan. A rule the code can't read is reported and its check skipped, never
   guessed. A deck of another size is scaled to 99 cards (one card off is left
   alone unless the deck has hardly a spell besides ramp and draw); one under 60 is sorted, but not played.
6. **Running the sims** (`run_sims.py`). It asks every question in the list in `questions/__init__.py` and makes a row
   of each answer. A question is one file in `questions/`, with all there is to it: how it turns the deck's counts into
   its sim's settings, the numbers it saves, its verdict, its tables and its part of the report. The first six play the
   deck itself (`whole_deck.py`): next to the benchmark deck, with more or fewer lands, with every one-card swap,
   with 50 to 70 plans of up to 4 card changes, with four cards swapped for bigger ones, cheaper ones or lands, and with
   four more spells of each mana cost. The rest each ask a video's question (all but bonus 3's, on double-faced lands). A question the deck can't feed (no
   lands, say) is skipped with a reason, and one that fails says so on its row while the others go on.
7. **Writing the report** (`results.py`). It saves everything the check found in the folder's `data/` and draws the
   pages from that: `report.html` (`html_report.py`, its top by `front_page.py`), and `decklist.html` and `sims.html` (`result_pages.py`). Each is
   one file with no scripts, sharing a look (`page_shell.py`) and charts drawn as inline SVG (`charts.py`). The pages
   put the questions' own verdicts, tables and sections together. A question lays each table out once, so the report,
   `sims.html` and `report.txt` show the same numbers. A verdict (Try this / Worth a look / Looks good / Too close to
   call) counts a difference in mana only when it beats both its margin of error and half a mana (`advice.py`).

Every card and rule passes from step to step as a typed dictionary or class, so a misspelled name fails the type check
(`mypy`) instead of a report.

## What the sims are told about your deck

The videos' sims play a typical deck. To play yours, each takes options that are off unless `analyze.py` gives them, so
the videos' own numbers never move. The ones most of them share come from `deck_settings()` in `sim_run.py`, or
`mix_settings()` for the opening hands:

| About your deck | How the sims take it |
|---|---|
| Its spell curve | `curve=` in the sims that play whole games; without it they play their typical one. The opening-hand sims take its average cost (`avg=`). `fixing.py` takes its ramp and card draw by kind too. |
| Its tapped lands, and the ones that find a land | `tapped=` and `fetches=` in `curve.py`. A land that does both (Evolving Wilds) is played as a tapped one. |
| What its commander does once cast | `cmdr_ability=` in the engines (`curve.py`, `draw.py`, `ramp.py`) and the sims that play on them, but not the two with real colors: cards and mana each turn, and cards when it's cast (`abilities.CommanderAbility`) |
| Its second commander | `partner` in the same dictionary, and `together` for what the two do only as a pair. Each is cast on its own, the costlier first, and the commander's turn is the turn both are out. |
| The colors of its lands | `land_list=` in the two sims with real colors (`missingcolor.py`, `fixing.py`), in place of the video's duals and basics |
| How many cards need each color, and how many need none | `split=`, `gold=` and `no_color=` in the same two, with `gold_fits=` on: only spells that cost enough are gold, where the videos' decks can hold a 1-mana card in two colors |
| The colored mana in its commanders' own costs | `cmdr_colors=` and `partner=` in the same two: one white for Sisay, Weatherlight Captain, not one of each color |
| Pairs of partners ("Partner with") | `partners=` in `curve.py`: casting one of a pair (`partners.py`) puts the other into your hand |
| What its cards cost next to its mana | `mana_budget=` in `curve.py`, which adds both up for "Fast or big?" |

### Batches and the margin of error

`run_sims` splits each sim's games into batches (10 by default) with seeds 1, 2, 3... and plays every batch on its own
core. It does this without changing any question: `run.load()` hands the question a stand-in for the sim that plays the
batch and records the results, then the question is asked again with the recorded results, once averaged for the answer
and once per batch for the 95% margin of error (`batch_math.py`). `--batches 1` is the single seed-1 run the videos
made.

Ctrl+C ends those processes at once (`_worker_pool`), and they end by themselves if the program is closed or killed
(`_follow_main`). A computer that can't start any plays every batch in the one process.

That's why **a question must make the same calls whatever their results are.** The plan can't stop at the first good
one: it plays them all and picks at the end.

## The engine and its one rule

`curve.py` holds `build_deck`, `mulligan`, `play` (one goldfish game: land, commander, ramp, draw, then the biggest
spell that fits) and `Tally` (what the report counts). Every video plays by the same table rules: your commander in
the command zone, a 99-card library, a London mulligan with the first one free, and everyone draws on turn 1. Anything
else is an option that's off.

**Changing `curve.py` changes the numbers of every video after the mana curve one.** The web page is a line-by-line
copy of it, and `missing-color/colorsim.py` replays its games with real colored mana, so both would stop matching too
(`web/check_against_python.js`, which needs Node, and `missing-color/check_same.py` check them). So new behavior is
always a new option whose default plays exactly as before, like `tapped=`, `search_rng=` or `cmdr_ability=`
(`play`'s own notes explain each), or a `Tally` subclass that counts something more, like `five-lands`' `FloodTally`.
It never edits what's there.

Every run is seeded (`random.Random(seed)`, default 1), so the same command gives the same numbers on any machine.
Comparisons replay the same seed on both sides, so the difference comes from the change alone. Land searches draw from
their own random stream (the seed plus 1,000,003, or plus 7,919 in `five-lands/`, `missing-color/`, `colors/` and the
web page), so what a search finds never moves the shuffles.

In the videos from `ramp/` to `tapped/`, and in `bonus-01`, Rampant Growth took the next land down in the library, not
a random basic. Their published numbers stay that way. `--random-search` in those folders plays it the real way: what
that changes is in their `data_random_search/` and in [random_search_check.md](../random_search_check.md). `analyze.py`
always searches at random.

## Where to make a change

Most changes are one file, plus the test that covers it. The files are in `modules/`, and the last column is what to
run as you go (`python tests/check.py report`, say).

| To change | Edit | Check |
|---|---|---|
| A question: what it plays, its numbers, verdict, table, chart or words | its file in `questions/` | `rows report` |
| What questions share: playing your deck, playing it with its lands' real colors, swapping cards, keep or mulligan | `whole_deck.py`, `deck_colors.py`, `card_changes.py`, `hands.py` | `rows fixing timing plan trade-offs report` |
| The top of the report: the answer, why, and what to do next | `front_page.py` | `report`, then `tests/made_up_decks.py` |
| The report's details: which there are, their order, the glossary | `html_report.py` | `report` |
| The vital signs, "Fast or big?" | `health.py`, `mana_budget.py` | `plan trade-offs budget report` |
| `decklist.html` and `sims.html` | `result_pages.py` | `report` |
| What a number is called in the questions' tables, its decimals, and how sure it is | `sim_tables.py` | `report` |
| The pages' colors, boxes and tables, or how a kind of chart is drawn | `page_shell.py`, `charts.py` | `charts report` |
| What a card is called, if the list has it under another name | `shown_name` in `cardtext.py` | `names` |
| What's printed on the screen and in `report.txt` | `text_report.py` | `run` |
| How the report opens in your browser | `browser.py` | `browser` |
| What's saved in `data/` | `deck_results.py`, `results.py` | `results` |
| An option | `options.py`, and wherever it's used | `run failures` |
| The steps a deck goes through | `analyze.py` | `run` |
| Where decks come from, their results folders, pasting | `staging.py`, `decklinks.py`, `paste.py`, `plain_text.py` | `staging links files paste failures` |
| The formats a list can be in | `deckfile.py` | `reader decks`, then `tests/fuzz.py` |
| How cards are sorted | `land_cards.py`, `ramp_cards.py`, `draw_cards.py` | everything |
| Extra mana for having certain cards (Urza's Tower), only if the deck has them | `within_reach` in `ramp_cards.py` | `limited` |
| Coin flips, dice and other luck: the ways a card can turn out | `luck.py` | `cards notes unfed coverage` |
| What a card does only later (max speed, a Class's levels) or on a condition its text states | `stages.py` | `cards notes coverage` |
| What a card does once it turns over (Brigid, Doun's Mind) | `later_on` in `notes.py` | `notes commanders coverage` |
| What a keyword or a token means to the sims ("Warp", "a Junk token") | `keywords.py` | `keywords cards notes second-prices coverage` |
| Which planeswalker abilities are too far off to count | `without_ultimates` in `cardtext.py` | `cards notes coverage` |
| What a card costs to cast (X, Spree, Prototype, Suspend, split cards) | `card_mana_value` in `cardtext.py` | `cards decks` |
| What a type of card in a rule covers ("a noncreature spell", a changeling) | `card_types.py` | `unfed limited rules` |
| What a draw engine or a drawing commander waits for, and how many of a deck's cards have to feed it, and how many monarch cards count | `draw_needs.py` | `unfed explain coverage decks report` |
| Which cards your commander's text works with ("Officers you control") | `commander_wants.py` | `commanders plan` |
| "Partner with": the card a pair brings you | `partners.py` | `partners commanders` |
| What the sims don't play: a card's note, put together from the modules below | `notes.py` | `notes decks` |
| The mana a note names (rituals, Treasure, lands that make two), and the cards (played from exile, a new hand, an extra turn) | `extra_mana.py`, `extra_cards.py` | `notes decks` |
| What costs less, or gets into play for free or from the graveyard | `discounts.py`, `free_cards.py` | `notes decks` |
| Which card a card finds, and what it needs before it draws | `finds.py`, `draw_waits.py` | `notes decks` |
| Commanders' abilities, and the ones that use up spare mana | `abilities.py`, `mana_sinks.py` | `commanders pairs decks` |
| What the sims' own cards add, and how the report describes them (their costs are read from `curve.py`) | `sim_cards.py` | `sim-cards cards report` |
| Who can lead a deck, the deck-building rules, how a broken one is worded | `commanders.py`, `deckbuilding.py`, `rule_check.py` | `pairings rules legal decks` |
| Bans, Game Changers and brackets | `legality.py` | `brackets legal` |
| The design document | `design/design.md`, then `python design/build.py` | `design` |

### Common changes, step by step

**A new question.** One file and its entry in the list. Copy the file in `questions/` most like it (`tapped.py` is a
short one; an opening hand's is shorter still, like `five_lands.py`), name it after the question's folder, and add its
`QUESTION` to the list in `questions/__init__.py`. The top of `question.py` shows the least a file needs. The screen,
`report.txt`, `data/` and the sims page then have it. Give it a `heading` and a `verdict` and it's in the report too,
and with an `about` in "Findings by topic". Its section is folded up under "The details", and if nothing comes before
it, something to try becomes the page's next step.

**A new fact on the pages.** A number the games give goes in its question's `Details`, and a count of the deck's cards
in `classify.Profile`: both are saved in `data/` and read back with no other change. Anything else goes in
`deck_results.py`, and `results.py` saves it and reads it back. `check.py results` fails if a page can't be drawn again
from what's saved.

**The pages' look or wording.** `python analyze.py --redraw results/mydeck__2026_12_21_2204` draws a deck's pages again
from its saved numbers, in about a second and without playing a game. `report.txt` stays as it was printed.

**A card is sorted wrong.** `python analyze.py --explain "Card"` shows the text the rules read and which rule decided.
Fix the rule, not the one card. Add the card to a test deck (or a made-up card to `CARD_CASES` in
`tests/checks/cards.py`, or `NOTE_CASES` in `card_notes.py` for its note), run `every_card.py` before and after to see
what else moved, and `check.py --update`. If a fix moves one of the popular cards, which were checked by hand, make sure
the new sorting is right before you update. A card sorted a certain way on purpose goes in `tests/judgments.tsv` with
the reason; if a fix moves one, `check.py` prints that reason, and the line changes only if the reason no longer holds.

**Finding cards that are sorted wrong.** `python tests/misreads.py --unread` lists cards that look misread and that
nobody has read yet; no deck is needed. For each, fix the rule, or write in `tests/misreads.tsv` why the sorter is
right. It reads each ability of a card alone too, and lists the card if its note leaves out what one of them gets you.
It also reads every card that can be a commander both ways, in a deck and in the command zone, and lists it if only one
of the two counts its mana or its draw, or if a line counts there that works only from your hand or graveyard. A popular
card can't be left out: `check.py misreads` fails until it has a reason, and if a reason names a rule that has moved.

**A report contradicts itself.** Add the mistake to `PROBLEMS` in `tests/made_up_decks.py`, which then looks for it in
every made-up deck, and see it fail before you fix it. If it takes a kind of deck they don't make, add that to `THEMES`
there. `conflicting_advice` there already compares every piece of
advice in a report with every other, reading each by the words in `ASKS`: advice worded in a new way needs its words
there. Advice that may go against the plan or a vital sign adds `plan.other_way`, which says so when it does.

**A new set brings a new keyword or token.** `python tests/new_keywords.py --download` lists the ones the sorter
doesn't know and that matter to the sims, each with a card that explains it. Each takes one line in `KEYWORDS` in
`keywords.py`, whose top says how to write it: a price, a discount, a mana token, card draw in other words, or nothing
and why. Then run `every_card.py` to read which cards moved.

**A new set brings a new kind of card.** `every_card.py --pick-coverage`, then `check.py --update`, and read what
changed.

**A new test deck.** Put the list in `tests/decks/` and an entry in `CASES` (`tests/checks/decks.py`) that says which
bug it's for. Then `check.py --save-cards` (looks its cards up) and `check.py --update`.

**A vital sign's limits.** `SIGNS` in `health.py`, and the README's table of them (`check.py trade-offs` fails if the
two differ).

**What the next step is.** `next_step` in `front_page.py`: the plan if there is one, then your colors, then the first
topic with something to try. It's the only advice the top of the report gives.

**A commander that wants spare mana.** `sink_mana` in `mana_sinks.py` reads what its ability costs (`_again_and_again`
finds the cheap ones worth using over and over), and `commander_sink` in the
profile holds it. The engine then counts the turns with that much unused (`spare` in `curve.py`'s `deck_test`, off for
the videos), `health.compare` calls unused mana "on purpose", and `card_changes.needs_mana` keeps lands and ramp out of
the cuts. If the ability also gets you cards (`sink_gets_cards` in `free_cards.py`), `front_page.py` says so beside "Cards to
play".

**What your commander works with.** `commander_wants.py` reads the types its text names ("Officers you control") and
marks the deck's cards that fit as `wanted`. `_keep` in `card_changes.py` tells you to keep those when a plan cuts.

**How a vital sign is judged or written.** `health.compare`, and nowhere else: it gives each deck's number its text,
status and color together, and the limits beside it. The meters, the plan and the trade-offs only print what it says.
A color only gets worse when a number is past its limit by more than luck can move it, which `_luck` works out from the
batches each deck's numbers keep (`by_batch` in `sim_rows.GameStats`). A question's verdict that touches on a vital sign
(the land count, card draw, the commander's turn) reads it from `your_deck.vital_signs`, as the top of the report does,
so the two never disagree.

**A card is banned, unbanned, reworded or made a Game Changer.** Nothing to do: the lists are fetched each day, and a
saved card after 30.

**The bracket rules change.** Update `RULES_DATE`, `FAST_MANA`, `BRACKET_LIMITS` and `BRACKET_NAMES` in `legality.py`
(the comment there links the announcement).

**A new video.** A new folder following the pattern above, a "New: ..." (or "Bonus: ...") section in the root README with
one example command, a line in `RUNS` in `tests/engines.py`, and a question here (above). If it needs new engine
behavior, add an option to `curve.py` that's off unless it's asked for.

## Tests

| Command | What it guards | When to run it |
|---|---|---|
| `python tests/check.py` | The list reader, the card sorter, legality, links, every sim's numbers, the charts and the pages. The checks are in `tests/checks/`; `--list` names them, and `python tests/check.py report charts` runs only those two | After any change to `modules/` or `analyze.py` |
| `python tests/engines.py` | Every episode's default command still plays the same games | After any change to an engine, especially `curve.py` |
| `python tests/fuzz.py` | Junk lists never crash or hang the readers | After a change to the readers |
| `python tests/launcher.py` | `check-decks` as people use it: each choice in its menu ends with that deck's report open in the browser (a stand-in for one), from a folder with an awkward name | After a change to the launchers, `browser.py`, or where files are kept |
| `python tests/every_card.py --baseline`, then without | What a sorter change does to every Commander card, banned ones too (downloads them) | Before and after a change to the sorter |
| `python tests/every_card.py --crash-check` | No card in the game crashes the code | CI runs it every Monday |
| `python tests/every_card.py --pinned-check` | Scryfall didn't reword a test card so that it sorts differently (the tests would pass on the old copy) | CI runs it every Monday; `--refresh-pinned` then `check.py` to take the new wording |
| `python tests/misreads.py` | Every card in the game that looks misread, by its own text, its abilities one at a time, its reading as a commander or Scryfall's community tags, and isn't in `tests/misreads.tsv` yet | CI runs it every Monday, and lists what's new on the run's page; after a change to the sorter |
| `python tests/new_keywords.py` | Every keyword and token explained with something the sims count is in `keywords.py` | CI runs it every Monday, and lists what's new on the run's page; run it when a set comes out |
| `python tests/made_up_decks.py` | Reports that contradict themselves, on made-up decks: each is full of something in `THEMES` (Sagas, two commanders...). With `--every-card` they come from every card in the game | CI runs a few on every push, and more from every card every Monday; run more after a change to the questions or the pages |
| `python -m ruff format . && python -m ruff check . && python -m mypy` | Style and types (Google style, strict mypy) | Before every commit |

On every push, CI (`.github/workflows/checks.yml`) runs the first four, and a few made-up decks, on Linux and
Windows with Python 3.10, 3.13 and 3.14, the style checks, and the web page's check. The same tests on a Mac
(`mac.yml`) are a run of their own: GitHub often has no Mac free, and fails the run when that happens.

The tests need no internet: the Scryfall data of every card they sort is saved in `tests/`, and so is the banned list
they go by. What the sorter made of those cards is in `tests/expected/`:

- **55 test decks** (`tests/decks/`), each sent in to catch a bug. `expected/decks/` has a file for each topic (cards,
  notes, commanders, counts, rules) and a line for each fact about a deck, so teaching the simulator something new
  about decks changes one of them.
- **Over 900 coverage cards**, a few for each way the sorter files a card (`expected/coverage.tsv`).
- **2,973 popular cards**: EDHREC's most-played cards, and the lands and mana artifacts it lists
  (`expected/popular.tsv`). Each was checked by hand.

When one of these fails, read the diff. If the new result is right, accept it with `--update` and commit the new
expected files with the change that caused it.

A new check goes in the file in `tests/checks/` for its part of the simulator, and in the list in `check.py`. One of
them (`check.py guides`) checks this guide: every file, check and link it names must be there.

## When something looks wrong

A deck's results folder keeps everything its check found, in `data/`. That's enough to look into someone else's report
too, if they send you the folder.

| What's wrong | Where to look |
|---|---|
| A sim "couldn't run on this deck" | `data/errors.txt`: the full error, down to the line of code. `python analyze.py mydeck.txt --sims ramp` plays only that sim. |
| A number in the report | `data/sims.json`: every sim's answer and all the numbers behind its charts, by turn. `data/deck.json`: every card, how it was sorted and why, and the options the check was run with. |
| How a page looks or reads | Change it, then `python analyze.py --redraw results/mydeck__2026_12_21_2204`. |
| A card | `python analyze.py --explain "Card"`: the text the rules read, and which rule decided. |
| It's slow | `python -m cProfile -s cumtime analyze.py mydeck.txt --workers 1 --batches 1 --games 200` lists where the time goes, in about half a minute. Most of it is `curve.play`, then the search for a way to pay in `colorsim.py`. |

## Safety

- Network calls go only to Scryfall's API and Archidekt's deck API, at addresses the code builds itself.
- Files later runs depend on (the card cache, the banned list) are written to a temporary file and then swapped in,
  so a crash never leaves half a file. A broken one is set aside as `.broken` and fetched again.
- Decklist readers skip lines over 1,000 characters and cap counts at 999, so pasted text can't hang them.
- A file that isn't a decklist stops after a few requests, once 250 of its lines turn out not to be cards
  (`MOST_SEARCHED` in `scryfall.py`). A reply that isn't Scryfall's (a Wi-Fi sign-in page) counts as not reaching it.
- `--out` replaces an earlier check's results, never files of your own (`in_the_way` in `results.py`).
- Every saved word is escaped on the pages, so a results folder someone sends can't run a script (`check.py hostile`).
- ruff's security rules (Bandit) run on every push.
