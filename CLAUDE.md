# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Monte Carlo "goldfish" simulators for Magic: The Gathering Commander decks (99-card library, no opponents), one per
YouTube video. Each video gets its own folder with the sim, the experiment runner, the CSV data and the chart PNGs
used in the edit. The root folder is the original land-count video. "bonus-NN-*" folders are the "You asked, we
answered" videos.

Simulators use only the Python standard library. Charts need `matplotlib` (headless, `Agg` backend). There is no
build step. The deck simulator (`analyze.py` and everything it needs) is its own folder, `deck-simulator/`: run
its commands from there, and keep its files there. Outside it, the project is the original's, except opt-in hooks
in the episode sims, the random-search research (`data_random_search/`, `random_search_check.md`),
`.gitattributes`, `.github/` and this file; keep it that way (a root change only if the simulator can't work
without it). `python -m pip install -e .` in `deck-simulator/` (editable only: analyze.py reads the episode
folders in place) adds a `commander-sim` command for analyze.py. Tests: `tests/check.py` (the simulator: list reader, card sorter, sims, report; `every_card.py` for every card, online),
`tests/engines.py` (every episode's exact numbers), `tests/fuzz.py` (junk input). GitHub Actions
(`.github/workflows/checks.yml`) runs them with the style checks and the web port's check on every push, on Linux
and Windows, Python 3.10 and 3.13; `.github/workflows/every-card.yml` runs `every_card.py --crash-check` and
`--pinned-check` (a pinned test card Scryfall reworded and now sorts differently, or that's gone) every Monday. Lint and type settings are in `deck-simulator/pyproject.toml` (see "Code style").

## Commands

Run everything from inside the folder in question (scripts import their siblings by plain module name). On
Windows use `py` (the Python launcher) where the docs say `python3`: `python` can be the Microsoft
Store's stand-in, which only offers to install Python.

```
python landsim.py --lands 36 --rocks 6 --draw 3          # root sim (flags, no subcommand)
cd curve && python curve.py deck --avg 3.6 --lands 37     # later sims: `deck` or `hand` subcommand
python fivelands.py hand --cards 2 3 --games 2000 --json  # quick check, machine-readable output
python run_experiments.py --games 5000                    # quick draft of data/*.csv (default 40,000/run)
cd deck-simulator                                         # the simulator's commands run from here:
python analyze.py                                         # every decklist in decks/ through every sim
check-decks.bat / ./check-decks.command                   # double-click launchers: find Python 3.10+, menu (decks folder / file path / paste / quit, run with analyze --menu); options skip the menu
python analyze.py mydeck.txt --games 3000                # given files (results next to each file)
python analyze.py https://archidekt.com/decks/123456      # a public Archidekt deck (other sites: export text)
python analyze.py --paste                                 # a pasted list (ends at the Enter after it, or two blank lines; "-" also works)
python tests/check.py                                    # every check; did a modules/ change re-sort the test decks?
python tests/check.py report charts                      # only these checks (--list says what each one checks)
python tests/every_card.py --baseline               # before a sorter change; then without, after (online)
python tests/every_card.py --crash-check            # every card read without a crash (CI: weekly, online)
python tests/every_card.py --pinned-check           # did Scryfall reword a pinned card? (CI: weekly; --refresh-pinned)
python analyze.py --explain "Card Name"              # how the sorter reads one card and why (modules/explain.py)
python analyze.py --redraw results/mydeck            # draw its pages again from data/, no sims (after a change to the pages)
python tests/tag_check.py                           # sorter vs Scryfall's tags: likely misses (online)
python tests/fuzz.py                                # junk decklists: the readers never crash or hang
python tests/engines.py                             # every episode sim still plays the same games?
cd tests/sisko && python sisko.py deck --games 2000       # the one-real-deck sim (`cards` shows its card rules)
python make_charts.py                                     # data/*.csv -> charts/*.png (--out DIR to redirect)
python -m ruff format . && python -m ruff check . && python -m mypy   # style and types (in deck-simulator/)
```

The root `run_experiments.py` writes both `data/` and `charts/`; episode folders split this into
`run_experiments.py` (data) and `make_charts.py` (charts). Full experiment runs take minutes and use every core
(`multiprocessing.Pool`), so run them in the background.

## Architecture

**Two generations of engines.** The early episodes are self-contained, each with its own copy of the deck/mulligan/play
rules: root `landsim.py`, `two-land-hand/twoland.py`, `ramp/ramp.py`, `card-draw/draw.py`. From the mana curve video on,
`curve/curve.py` is the shared engine (`build_deck`, `keep_rule`, `mulligan`, `bottom_cards`, `play`, `Tally`,
`deck_test`, `ramp_mix`/`draw_mix`/`curve_for`). Later folders (`slow-hand`, `solring`, `tapped`, `five-lands`,
`bonus-01-*`, `bonus-03-*`, `bonus-04-*`, `missing-color`, `colors`) import it with `sys.path.insert(0, "../curve")`; `solring` also imports
from `slow-hand/slowhand.py`, and `colors/fixing.py` (episode 11) plays its games with
`missing-color/colorsim.py`. These folders must stay side by side. `missing-color/colorsim.py` replays `curve.play` with
real colored mana (`check_same.py` proves it plays the same games with colors off); `web/sim.js` is a JavaScript port
of `curve.py` (`check_against_python.js`, needs Node), so a `curve.py` change that alters default games breaks both.
`analyze.py`'s first three questions (`your-deck`, `land-sweep` and `best-change` in `modules/questions/`) play the deck
itself on the curve engine (`deck_test(tapped=, fetches=)`): next to the videos' typical deck, with 3 fewer to 3 more
lands, and with every one-card swap in `best_change.ADDS` (the best swap's gain is its value; picking the best of many
adds a little luck). The `plan` question plays every plan of up to 4 card changes (`plan.combinations`) and keeps the one with the
least `health.shortfall`: how far the five vital signs in `modules/health.py` are past healthy, next to the typical
deck with the same commander. A question's calls must not depend on their results (batches are replayed), so the
plan plays every candidate and picks at the end; it plays a quarter of the games (`Question.share`). A plan that adds
`card_changes.BIG`-mana spells is dropped if the deck then spends less mana by turn 8 (`plan.gets_stuck`): an empty-hand rate that
falls because cards can't be cast isn't better. The `trade-offs` question judges nothing: it swaps 4 cards
for bigger spells, cheaper ones or lands, and `trade_offs.trade_words` says what each gains and gives up (the page's "Room to play
with"). `modules/mana_budget.py` (the page's "Fast or big?") reads `need_by_turn` and `had_by_turn`, which every whole-deck play
asks `curve.deck_test(mana_budget=True)` for: what the commander and every card drawn cost, and all the mana there was. Each sign's margins and wording are in `health.SIGNS`; `check.py trade-offs` checks the README's table of the margins against it. `ARCHITECTURE.md` is the guide for human readers; keep it in step with big changes. `check-decks.bat` (Windows,
CRLF, `.gitattributes`) and `check-decks.command` (Mac/Linux, executable) are the README's double-click start: they
find Python 3.10+ (on Windows `py` first, since `python` can be the Microsoft Store stand-in; the Windows one offers a
`winget` install after asking), and `modules/__init__.py` stops an older Python with a plain message (`MIN_PYTHON`).

**Changing `curve.py` affects every later episode's published numbers.** `tests/engines.py` catches it: it
replays each episode's default command (500 games, seed 1) against `tests/expected/engines/`; run `--update`
only for a change meant to alter results, and say so in the commit. New behavior is added as opt-in parameters
whose defaults reproduce the old results exactly (e.g. `tapped=`/`fetches=` in `build_deck`; `mana_budget=` in `deck_test`; `colors`, `tap_policy`,
`ramp_thins`, `search_rng`, `mdfc_land_until`, `exact_lookahead` in `play`). Keep that pattern: a new episode extends `curve.py` with a defaulted option, or
subclasses `Tally` (e.g. `FloodTally`, `SlowTally`) for new stats, rather than changing existing behavior.

**Determinism and "same shuffles".** Every run seeds `random.Random(seed)` (default `seed=1`). Comparisons (keep vs
mulligan, with vs without fetches/tapped lands) replay the same seed on both sides so the gap comes from the change
alone. Land search uses a separate RNG (`seed + 7919`, or `seed + 1_000_003` in `ramp/`) so enabling it does not
perturb the main shuffles. `ramp/` keeps the old "take the next land" search by default so its `data/` stays
byte-identical to the video; `--random-search` writes the corrected run to `data_random_search/`
(see `ramp/random_search_check.md`). `five-lands`, `bonus-03-mdfc` and `bonus-04-deck-thinning` pass a
`search_rng`; the smart tapped-land look-ahead restores that RNG only with `exact_lookahead=True` (bonus 3's data was
made without it; `curve.deck_test` and `tapped.py` turn it on); the older
`curve.py`-based folders (card-draw, curve, slow-hand, solring, tapped, bonus-01) take it only with `--random-search`
(`random_search=True`), which writes to `data_random_search/` and leaves their published `data/` unchanged (see
`random_search_check.md`).

**Episode folder pattern.** `<sim>.py` (argparse CLI with `deck`/`hand` subcommands, `--games`, `--seed`, `--json`;
module docstring holds usage and model notes), `run_experiments.py` (a dict of `data/*.csv` filename -> list of
kwargs dicts, flattened and run through `Pool.map`), `make_charts.py` (shared dark palette and `setup_plt()` copied
between folders; some charts are saved as `name_a.png`, `name_b.png`, ... build states so the edit can reveal them
step by step), and a `README.md` with usage, model assumptions and findings.

**`deck-simulator/`: `analyze.py` and `modules/` run any decklist through the earlier sims.** Inside it,
`decks/` (staging), `results/` and `cache/` (card data, banned list) are gitignored; `modules.SIM_ROOT` is that
folder and `modules.PROJECT_ROOT` the project folder the episode sims are loaded from. `modules/deckfile.py` parses list formats,
`modules/staging.py` finds the decks to check (the gitignored `decks/` staging folder when none is given, files,
links, or `-` for a paste) and names each one's results folder (a paste's or link's starts with the deck's own name, or
its commander's, put there by `analyze.name_folder` once the list is read; names hold only letters, digits and single
underscores, with `staging.SEPARATOR`, two, before the date, deck number or a repeat's number; in `results/`, gitignored, except a named file's,
which go next to it); analyze.py checks them one after another, and one that fails is skipped, not fatal.
`modules/decklinks.py` turns a public Archidekt deck's link into a list (its JSON API; the commander is the
"premier" category, which owners rename; other sites' links get export instructions, since Moxfield and the rest
offer no API), `modules/html_report.py` writes `report.html` (one self-contained page, no scripts: a short answer,
the vital signs (`modules/health.py`) and the tested plan with real card names, then each question's verdict in plain
language and its inline SVG charts (`modules/charts.py`), all from its row's `details`, which `sims.csv` leaves out), and `modules/result_pages.py` the pages it links to:
`decklist.html` (the deck by card type from `modules/decklist.py`, which also writes `decklist.txt`: it must read back as
the same deck, `check.py decklists`; then how the sims count each card; names link to `scryfall.card_page`, an exact-name search) and `sims.html` (each question's verdict
and tables, which the screen and `report.txt` show too, laid out by `modules/text_report.py`). `modules/page_shell.py` holds the pages'
style. `modules/results.py` saves a whole check in the results folder's `data/` (`DeckResults`: `deck.json`, `sims.json`, and
`errors.txt` with a failed sim's traceback) and reads it back by type (`modules/typed_json.py`), which is what `--redraw`
draws from: anything new a page shows must be saved there too (`check.py results`). A web address on a line of its own in a list is the deck's
`url` (`deckfile.WEB_ADDRESS`), linked from every page,
`modules/scryfall.py` fetches card data into a gitignored cache (`cache/card_cache.json`), the sorter sorts
cards into the earlier sims' kinds with oracle-text regexes (users correct it with an overrides file), and
`modules/run_sims.py` plays the questions in `questions.QUESTIONS` (`modules/questions/__init__.py`, in the report's order). Each
question is one file in `modules/questions/`, named after its folder (`land_sweep.py`), with all there is to it: its
`Details` (a TypedDict of the numbers it saves), `_ask` (plays the deck, loading its sim by path), `_verdict`, `_tables` and
`_section` (its part of the report), tied together by the `QUESTION` at the end (`question.Question`). What several share
is in `modules/`: `whole_deck.py` (plays your deck), `card_changes.py` (swaps, and their words), `hands.py` (keep or
mulligan), `deck_colors.py`, `sim_tables.py` and `advice.py`. `batch_math.py` has the averages and margins of error.
The sorter is split by
what it reads, and each module uses only those before it: `cardtext` (a card's text in one form: no reminder text,
its name as "this"; numbers, faces, mana values), `land_cards`, `ramp_cards` and `draw_cards` (the rules for each
kind), `cardsort` (`classify_card`, kinds, overrides), `notes` (what the sims don't play), `commanders` (the command
zone and pairings), `abilities` (what commanders do) and `deckbuilding` (colors, copies, legality); `classify.build`
sorts a deck through them into the profile the sims read (`classify.SORTER` lists them). `run_all` splits each sim's
games into batches (`--batches`, default 10, seeds 1, 2, ...) and plays every batch on its own core; each question
loads its sim with `run.load()`, a stand-in that records each batch's results so the question can be asked again with them,
averaged for the answer and per batch for the 95% margin of error on its row's `value` (`value_label` says what
it measures). `--batches 1` is the single seed-1 run and reproduces the earlier output exactly; `--until-sure`
adds rounds of batches until a sim's margin is under a tenth of its value. Most time goes to `curve.play` and
`missing-color/colorsim.py`'s payment search (profile with `python -m cProfile -s cumtime analyze.py ...`). A new episode folder should
get a file in `modules/questions/` and a line in its list: the screen, the pages and the saved numbers pick it up from there
(`check.py report` proves it with a made-up one), and `check.py rows` checks it's listed and fills in what its class promises. The deck's own spell curve reaches the sims through a defaulted
`curve=` option on `deck_test` (ramp, card-draw, tapped, bonus-01, bonus-04); without it they use their typical curve,
as in the videos. The commander's own ability works the same way: `abilities.commander_ability` sorts the commander
like any card into `{"draws", "mana", "cast_draw"}`, and a defaulted `cmdr_ability=` on `play` (curve, card-draw,
ramp) and every `deck_test`/`hand_test` that calls it applies it once the commander is cast (off = the videos'
do-nothing commander; `analyze.py --no-commander-ability`). Two commanders ride in the same dict: `commander` is the
costlier one's cost, `cmdr_ability["partner"]` the other's `{"cost", ...}` and `cmdr_ability["together"]` what they do
only together (a Background's granted ability, `abilities.pair_ability`); the three engines (curve, card-draw, ramp) cast
each on its own and `cmdr_turn` is the turn both are out, so no episode's signature changes. The dict's shape is
`abilities.CommanderAbility` (a TypedDict: mypy checks every place that builds or reads it), and
`abilities.cast_order` decides which commander is which (costlier first, a commander before its Background at the same
cost). The missing-color sim casts a pair the same way through an opt-in `partner=(cost, colors)` on `colorsim.play`
and `missingcolor.hand_test` (with `cmdr_colors=`). One commander or two, each pays its own colored cost, from the
profile's `commander_pips` (in cast order; `deck_colors.commander_cost` reads it for this sim and the `colors`
question). What a commander does that the sims don't play (Treasure, extra
lands, making spells cheaper, its own affinity, cards back from the graveyard, an ability that costs `abilities.SINK_COST` or more mana, from
`abilities.mana_sink`) is named in the same notes, from `notes.not_modeled` and
`notes.own_discount`, but changes no game. A `Note` about mana or cards the sims miss is marked `missed`; those go in the
profile's `commander_missed`, and the report then warns that the plan may be off. A commander none of the notes is about
gets "ability isn't played". The missing-color sim gets the deck's real lands:
`land_cards.land_colors` reads each land's colors (Scryfall's `produced_mana`, basic land types, what a fetch can find)
into the profile's `colors`/`land_colors`, and `colorsim.color_deck(land_list=...)` (opt-in) uses them in place of
the video's duals-and-basics split. The `colors` question asks whether those lands fix the deck's
colors: `fixing.deck_test` (opt-in `land_list=`, `split=`, `partner=`) plays them next to lands that all make every color.
That perfect deck is played as a one-color deck (`colors._all_one_color`), because `colorsim`'s land search only
takes one-color lands: give every land all the colors and Rampant Growth finds nothing, and the perfect deck loses. It
uses the profile's `spell_colors` (how many cards need each color) and `commander_pips` (the commander's real colored
cost: Sisay needs one white, not one of each color), both read by `cardtext.pips` and `classify.pay_with`. The classifier's rules are heuristics, and a fix for one card has broken others:
`tests/check.py` replays the test decks in `tests/decks/` offline (card data in `tests/cards.json`)
against `tests/expected/decks/`: a file for each topic (`decks.TOPICS`), a line for each fact about a deck, so a new
fact changes one file. After a deliberate change, `--update` and commit the new expected files with it; a
new test deck needs an entry in `CASES` (`tests/checks/decks.py`), `--save-cards` (uses the Scryfall cache, fetching
what it lacks) and `--update`. `check.py` only runs the checks: they're in `tests/checks/`, one module for each part of the
simulator, and a new one goes in `check.py`'s `CHECKS`. It also
sorts the coverage cards (`tests/coverage_cards.json`, a few cards for each way the sorter files a card) against
`expected/coverage.tsv` (kind, note, whether it can be a commander and how it pairs, a land's colors), so a rule
fix that moves cards outside the test decks shows up, and the popular cards (`tests/popular_cards.json`: EDHREC's
1,500 most-played cards, the 1,202 lands and 355 mana artifacts it lists by kind, 2026-12-20, each checked by hand) against `expected/popular.tsv`;
a change that moves a popular card is a fix to read or a bug. No copy of every card is committed (new sets keep coming):
`tests/every_card.py` downloads them into gitignored `tests/every_card/`; run it with `--baseline`
before a sorter change and plain after to see every card it moved, and `--pick-coverage` (then
`check.py --update`) when a new set brings a new kind of card. Cards sorted a certain way on purpose (a judgment
call, not an obvious answer) go in `tests/judgments.tsv` with the reason: `check.py` fails with that reason if one
moves, and `--update` never rewrites it (`every_card.py --save-judged` pins the data of one no other file holds, in
`judged_cards.json`). Commander eligibility matches Scryfall's
`is:commander` (legendary Vehicles and Spacecraft count since 2025; meld results don't). `tag_check.py` lists where
the sorter and Scryfall's community tags disagree; the tags count looting and opponents' draws, so read, don't obey.
Commanders that change deck building (the Rulebreakers) go through `deckbuilding.deck_rules`, which reads the rule
generally ("X cards of any color identity", "one color of your choice", "no maximum deck size"). A rule it can't
fully read is reported as unknown and the color/size checks are skipped rather than guessed; `RULE_CASES` in
`tests/checks/command_zone.py` holds made-up future rules. With no commander marked or set apart, `commanders.listed_first_or_last` takes a first (or last) line that's out of
A-Z order in an exactly-100-card list whose cards all fit its colors (Moxfield's export with set codes); analyze.py
says so. Arena exports (`parsed["arena"]`) leave out cards not on Arena, and analyze.py notes it when the list is
short. A list holding the whole deck several times over (every card the same count, some 2020 Moxfield decks) is read as
one copy each by `deckfile.one_copy_each`. Decks over 100 or under 98 cards are scaled to 99 by `classify.fit_to`
(under 60 cards, `analyze.py` sorts the cards and skips the sims). `run_sims.run_all` runs each sim on its own: a
sim the deck can't feed (no lands, too few for its sample hand) is skipped with a reason, and one that errors is
reported on its row instead of stopping the run. `deckbuilding.duplicates` checks the one-copy rule (basics and "a deck
can have any number" cards aside), and `notes.not_modeled` names mana the sims have no card for (rituals,
Treasure, cost reducers, lands and creatures back from the graveyard, lands that make 2+ mana) and draw cards that cost more than the sims
charge (`notes.SIM_DRAW`; `notes.flatters` tells those from the rest, so the report lists them apart). A plan's spell
cut (`card_changes.cut_words`) says to keep the cards with a note. `rule_check.check` puts every broken rule in one list, each with its fix
(size, commander, banned, colors, copies), and what couldn't be checked (a misspelled card, no commander) as `unsure`; the
screen, report.txt and the boxes at the top of report.html all show it, dated: `RuleCheck.when` and `banned_list` make the
"Checked ...: legal in Commander (banned list from ...)" line (`rule_check.verdict`, `basis`), since bans change. `commanders.commander_problem` checks the command zone (front face
only; two commanders need a pairing ability that matches: `commanders.TYPE_PAIRINGS` holds the ones whose partner the card doesn't name, a new "Choose a ..." or "if both have this ability" is read from its reminder text, and one it can't read is reported rather than called illegal), and `deckbuilding.not_legal` uses the cached per-card
legality only for never-legal cards (acorn, Alchemy, playtest), which doesn't go stale like bans do. A previewed
card is also "not legal" until its set comes out, so `deckbuilding.unreleased` reports it apart by its `released_at`, and
the card cache re-fetches it until it's out. Every saved card is fetched again after `scryfall.REFRESH_DAYS` (30;
`scryfall.stale` reads its `fetched_at`), since Wizards rewords old cards; with Scryfall out of reach the saved copies
are used, and `--offline` never refreshes. Reminder text
is dropped before sorting, so keyword actions whose draw lives only there (investigate, the monarch) are spelled out
in `cardtext.SPELLED_OUT`, and impulse draw ("exile the top card of your library ... you may play it") is read as
drawing (`cardtext.IMPULSE`); a sweep of every Scryfall keyword and ability word is the `mechanics_sweep` test deck.
`modules/legality.py` flags banned cards and Game Changers. Both lists come from Scryfall searches
(`banned:commander`, `is:gamechanger f:commander`), saved in gitignored `cache/card_lists.json` and re-fetched once a
day; don't use the per-card `game_changer`/`commander_legal` fields in the card cache, which go stale. What Scryfall
can't search (the Permanent Fast Mana category, Game Changers allowed per bracket, cards banned only as a companion
like Lutri, which Scryfall lists as legal) is written in `legality.py` with its source date and needs a hand update
when Wizards changes them; once `RULES_DATE` is 180 days old, reports say the bracket rules may be out of date. The tests use the snapshot in
`tests/card_lists.json`.

**`deck-simulator/tests/sisko/` is different: one real decklist, not card types.** `sisko.py` plays `decklist.txt` card by card, reading
mana costs from `cards.json` (Scryfall data, refreshed with `fetch_cards.py`) and each card's behavior from tables and
name checks in `sisko.py` (`CREATURE_INFO`, `PRIORITY`, `DAMAGE_CARDS`, `DILEMMA_INSTANTS`, `HELD_CARDS`, ...). A card with no rule there is cast
and then does nothing, so adding a card means writing its rule. It borrows only the mulligan (`keep_rule`,
`bottom_cards`) from `curve.py`, through card-to-kind proxies. `swap()` replaces a card in the same slot so
`--compare` runs replay the same shuffles; `Blank` is a do-nothing card for measuring what one card is worth.
`other_sims.py` feeds a hand-checked count of the list to `modules/run_sims.py`.

**Shared table rules** (all episodes): commander in the command zone, 99-card library, London mulligan with the first
mulligan free, everyone draws on turn 1. Departures from these are opt-in flags.

## Code style

New code follows the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html), which builds on
PEP 8. `pyproject.toml` holds the settings and says why each ignored rule is ignored. The checks are ruff (format and
lint: pycodestyle, pyflakes, import order, naming, Google-convention docstrings, type-hint presence, bugbear,
pylint and more) and mypy. Neither is needed to run the sims (`python -m pip install ruff mypy`). All three commands
above must pass before a commit.

- **Scope.** The checks cover `deck-simulator/` (`analyze.py`, `modules/`, `tests/`, with `tests/sisko/`), and
  run from there. The episode folders are outside it: they are the code each video was made with, kept as
  published.
  mypy reads `curve.py` for how it's called but doesn't report errors inside it (`[[tool.mypy.overrides]]`).
  mypy runs in `strict` mode; calls into `curve.py`'s unannotated functions are allowed (`untyped_calls_exclude`).
- **Layout.** 80 columns, formatted by `ruff format`. Long strings and regexes are split into adjacent literals.
  A comment goes on its own line above the code it explains, not at the end of a wrapped line.
- **Docstrings.** Every module, class and function has one. A one-line summary in the third person ("Sorts a
  card into the sims' kinds."), a blank line, then `Args:`, `Returns:`, `Raises:` (and `Attributes:` on classes)
  where they add something. A module docstring says what it's for and shows typical use; script docstrings are the
  `--help` text, written for viewers (plain language, card examples).
- **Types.** Every function is annotated (`X | None`, built-in generics, Python 3.10). Card data from Scryfall
  is a plain dict with named aliases: `scryfall.Card`, `classify.Entry`/`Sorted`, `legality.Lists`, `sisko.Result`.
  What the simulator builds itself is a TypedDict, so mypy catches a misspelled key: `classify.Profile`,
  `deckfile.ParsedList`, `legality.Result`, every sim's row (`sim_rows`) and each question's `Details`. `Any` is allowed for raw JSON.
- **Imports.** Import modules, not names (`from modules import classify`, `import curve`; then `classify.build`,
  `curve.keep_rule`), except `typing` and `collections.abc`. Scripts that put a folder on `sys.path` first mark
  the import that follows with `# noqa: E402`.
- **Structure.** A function does one step and is named for it; `main()` reads the arguments and calls the steps
  (see `analyze.py`: look up cards, report legality, report size, report sorting, write files). No module-level
  work besides constants and loading a data file; scripts end with `if __name__ == "__main__": main()`.
  Behavior lives in one place: the Scryfall client is `modules/scryfall.py` (`get_json`, `search`, `lookup`), not
  a copy per script.
- **Safety.** Files that later runs depend on (the card caches, the banned list, `tests/sisko/cards.json`) are written
  with `modules/safe_write.py` (temporary file, then `os.replace`), and a broken one is set aside as `.broken`.
  Network calls go only to Scryfall's https API (`get_json` refuses any other address, since `next_page` comes from
  a response) and Archidekt's deck API (`decklinks.fetch` builds the address from the deck number alone). Decklist readers skip lines over 1,000 characters and cap counts at 999, so pasted text can't make
  a regex crawl or a count fill memory; `tests/fuzz.py` checks this. ruff's `S` (Bandit) rules are on.
- **Refactors keep the numbers.** A style change must not change any output. Record the scripts' output with
  fixed seeds before (check.py, analyze.py on test decks, `sisko.py deck --json`) and
  compare after; a sim's results only change in a commit that says so.

## Conventions

- `data/` and `charts/` are committed and are what the video used. After a model change, rerun the folder's
  experiments and charts at the default game count and commit the regenerated files with the code.
- Adding a video: new folder following the pattern above, plus a "New: ..." (or "Bonus: ...") section with one
  example command in the root `README.md`.
- READMEs and docstrings are written for viewers: plain language, Magic card examples, no jargon.
