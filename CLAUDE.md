# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Monte Carlo "goldfish" simulators for Magic: The Gathering Commander decks (99-card library, no opponents), one per
YouTube video. Each video gets its own folder with the sim, the experiment runner, the CSV data and the chart PNGs
used in the edit. The root folder is the original land-count video. "bonus-NN-*" folders are the "You asked, we
answered" videos.

Simulators use only the Python standard library. Charts need `matplotlib` (headless, `Agg` backend). There is no test
suite, linter config or build step; verify sim changes by running the CLI with a small `--games`. The exception is
`python tools/tests/check.py` for the decklist reader and card sorter (below).

## Commands

Run everything from inside the folder in question (scripts import their siblings by plain module name). On this
Windows machine use `python` where the docs say `python3`.

```
python landsim.py --lands 36 --rocks 6 --draw 3          # root sim (flags, no subcommand)
cd curve && python curve.py deck --avg 3.6 --lands 37     # later sims: `deck` or `hand` subcommand
python fivelands.py hand --cards 2 3 --games 2000 --json  # quick check, machine-readable output
python run_experiments.py --games 5000                    # quick draft of data/*.csv (default 40,000/run)
python analyze.py mydeck.txt --games 3000                # any decklist through every sim (root folder)
python tools/tests/check.py                               # did a tools/ change re-sort the test decks?
python tools/tests/tag_check.py                           # sorter vs Scryfall's tags: likely misses (online)
cd sisko && python sisko.py deck --games 2000             # the one-real-deck sim (`cards` shows its card rules)
python make_charts.py                                     # data/*.csv -> charts/*.png (--out DIR to redirect)
```

The root `run_experiments.py` writes both `data/` and `charts/`; episode folders split this into
`run_experiments.py` (data) and `make_charts.py` (charts). Full experiment runs take minutes and use every core
(`multiprocessing.Pool`), so run them in the background.

## Architecture

**Two generations of engines.** The early episodes are self-contained, each with its own copy of the deck/mulligan/play
rules: root `landsim.py`, `two-land-hand/twoland.py`, `ramp/ramp.py`, `card-draw/draw.py`. From the mana curve video on,
`curve/curve.py` is the shared engine (`build_deck`, `keep_rule`, `mulligan`, `bottom_cards`, `play`, `Tally`,
`deck_test`, `ramp_mix`/`draw_mix`/`curve_for`). Later folders (`slow-hand`, `solring`, `tapped`, `five-lands`,
`bonus-01-*`, `bonus-04-*`, `missing-color`) import it with `sys.path.insert(0, "../curve")`; `solring` also imports
from `slow-hand/slowhand.py`. These folders must stay side by side. `missing-color/colorsim.py` replays `curve.play` with
real colored mana (`check_same.py` proves it plays the same games with colors off); `web/sim.js` is a JavaScript port
of `curve.py` (`check_against_python.js`, needs Node), so a `curve.py` change that alters default games breaks both.
`deck-check/` is an earlier standalone deck reader (curve engine only); `analyze.py` and `tools/` supersede it.

**Changing `curve.py` affects every later episode's published numbers.** New behavior is added as opt-in parameters
whose defaults reproduce the old results exactly (e.g. `tapped=`/`fetches=` in `build_deck`; `colors`, `tap_policy`,
`ramp_thins`, `search_rng` in `play`). Keep that pattern: a new episode extends `curve.py` with a defaulted option, or
subclasses `Tally` (e.g. `FloodTally`, `SlowTally`) for new stats, rather than changing existing behavior.

**Determinism and "same shuffles".** Every run seeds `random.Random(seed)` (default `seed=1`). Comparisons (keep vs
mulligan, with vs without fetches/tapped lands) replay the same seed on both sides so the gap comes from the change
alone. Land search uses a separate RNG (`seed + 7919`, or `seed + 1_000_003` in `ramp/`) so enabling it does not
perturb the main shuffles. `ramp/` keeps the old "take the next land" search by default so its `data/` stays
byte-identical to the video; `--random-search` writes the corrected run to `data_random_search/`
(see `ramp/random_search_check.md`). `five-lands` and `bonus-04-deck-thinning` pass a `search_rng`; the older
`curve.py`-based folders (card-draw, curve, slow-hand, solring, tapped, bonus-01) take it only with `--random-search`
(`random_search=True`), which writes to `data_random_search/` and leaves their published `data/` unchanged (see
`random_search_check.md`).

**Episode folder pattern.** `<sim>.py` (argparse CLI with `deck`/`hand` subcommands, `--games`, `--seed`, `--json`;
module docstring holds usage and model notes), `run_experiments.py` (a dict of `data/*.csv` filename -> list of
kwargs dicts, flattened and run through `Pool.map`), `make_charts.py` (shared dark palette and `setup_plt()` copied
between folders; some charts are saved as `name_a.png`, `name_b.png`, ... build states so the edit can reveal them
step by step), and a `README.md` with usage, model assumptions and findings.

**`analyze.py` and `tools/` run any decklist through the earlier sims.** `tools/deckfile.py` parses list formats,
`tools/scryfall.py` fetches card data into a gitignored cache (`tools/card_cache.json`), `tools/classify.py` sorts
cards into the earlier sims' kinds with oracle-text regexes (users correct it with an overrides file), and
`tools/run_sims.py` holds one runner per folder, each loaded from its own file by path. A new episode folder should
get a block in `run_sims.py` (and an entry in `SIMS`). The deck's own spell curve reaches the sims through a defaulted
`curve=` option on `deck_test` (ramp, card-draw, tapped, bonus-01, bonus-04); without it they use their typical curve,
as in the videos. The commander's own ability works the same way: `classify.commander_ability` sorts the commander
like any card into `{"draws", "mana", "cast_draw"}`, and a defaulted `cmdr_ability=` on `play` (curve, card-draw,
ramp) and every `deck_test`/`hand_test` that calls it applies it once the commander is cast (off = the videos'
do-nothing commander; `analyze.py --no-commander-ability`). The missing-color sim gets the deck's real lands:
`classify.land_colors` reads each land's colors (Scryfall's `produced_mana`, basic land types, what a fetch can find)
into the profile's `colors`/`land_colors`, and `colorsim.color_deck(land_list=...)` (opt-in) uses them in place of
the video's duals-and-basics split. The classifier's rules are heuristics, and a fix for one card has broken others:
`tools/tests/check.py` replays the test decks in `tools/tests/decks/` offline (card data in `tools/tests/cards.json`)
against `tools/tests/expected/`. After a deliberate change, `--update` and commit the new expected files with it; a
new test deck needs `--save-cards` (uses the Scryfall cache, fetching what it lacks) and an entry in `CASES`. It also
sorts every Commander-legal card (`tools/tests/all_cards.json.gz`, refetched only with `--save-all-cards`) against
`expected/all_cards.tsv` (kind, note, whether it can be a commander and how it pairs, a land's colors), so a rule
fix that moves cards outside the test decks shows up; commander eligibility there matches Scryfall's `is:commander`
(legendary Vehicles and Spacecraft count since 2025; meld results don't). `tag_check.py` lists where
the sorter and Scryfall's community tags disagree; the tags count looting and opponents' draws, so read, don't obey.
Commanders that change deck building (the Rulebreakers) go through `classify.deck_rules`, which reads the rule
generally ("X cards of any color identity", "one color of your choice", "no maximum deck size"). A rule it can't
fully read is reported as unknown and the color/size checks are skipped rather than guessed; `RULE_CASES` in
`check.py` holds made-up future rules. With no commander marked or set apart, `classify.listed_first_or_last` takes a first (or last) line that's out of
A-Z order in an exactly-100-card list whose cards all fit its colors (Moxfield's export with set codes); analyze.py
says so. Arena exports (`parsed["arena"]`) leave out cards not on Arena, and analyze.py notes it when the list is
short. A list holding the whole deck several times over (every card the same count, some 2020 Moxfield decks) is read as
one copy each by `deckfile.one_copy_each`. Decks over 100 or under 98 cards are scaled to 99 by `classify.fit_to`
(under 60 cards, `analyze.py` sorts the cards and skips the sims). `run_sims.run_all` runs each sim on its own: a
sim the deck can't feed (no lands, too few for its sample hand) is skipped with a reason, and one that errors is
reported on its row instead of stopping the run. `classify.duplicates` checks the one-copy rule (basics and "a deck
can have any number" cards aside), and `classify.not_modeled` names mana the sims have no card for (rituals,
Treasure, cost reducers, lands that make 2+ mana). `classify.commander_problem` checks the command zone (front face
only; two commanders need a pairing ability that matches), and `classify.not_legal` uses the cached per-card
legality only for never-legal cards (acorn, Alchemy, playtest), which doesn't go stale like bans do. A previewed
card is also "not legal" until its set comes out, so `classify.unreleased` reports it apart by its `released_at`, and
the card cache re-fetches it until it's out. Reminder text
is dropped before sorting, so keyword actions whose draw lives only there (investigate, the monarch) are spelled out
in `classify.SPELLED_OUT`, and impulse draw ("exile the top card of your library ... you may play it") is read as
drawing (`classify.IMPULSE`); a sweep of every Scryfall keyword and ability word is the `mechanics_sweep` test deck.
`tools/legality.py` flags banned cards and Game Changers. Both lists come from Scryfall searches
(`banned:commander`, `is:gamechanger f:commander`), saved in gitignored `tools/card_lists.json` and re-fetched once a
day; don't use the per-card `game_changer`/`commander_legal` fields in the card cache, which go stale. What Scryfall
can't search (the Permanent Fast Mana category, Game Changers allowed per bracket, cards banned only as a companion
like Lutri, which Scryfall lists as legal) is written in `legality.py` with its source date and needs a hand update
when Wizards changes them. The tests use the snapshot in
`tools/tests/card_lists.json`.

**`sisko/` is different: one real decklist, not card types.** `sisko.py` plays `decklist.txt` card by card, reading
mana costs from `cards.json` (Scryfall data, refreshed with `fetch_cards.py`) and each card's behavior from tables and
name checks in `sisko.py` (`CREATURE_INFO`, `PRIORITY`, `DAMAGE_CARDS`, `DILEMMA_INSTANTS`, `HELD_CARDS`, ...). A card with no rule there is cast
and then does nothing, so adding a card means writing its rule. It borrows only the mulligan (`keep_rule`,
`bottom_cards`) from `curve.py`, through card-to-kind proxies. `swap()` replaces a card in the same slot so
`--compare` runs replay the same shuffles; `Blank` is a do-nothing card for measuring what one card is worth.
`other_sims.py` feeds a hand-checked count of the list to `tools/run_sims.py`.

**Shared table rules** (all episodes): commander in the command zone, 99-card library, London mulligan with the first
mulligan free, everyone draws on turn 1. Departures from these are opt-in flags.

## Conventions

- `data/` and `charts/` are committed and are what the video used. After a model change, rerun the folder's
  experiments and charts at the default game count and commit the regenerated files with the code.
- Adding a video: new folder following the pattern above, plus a "New: ..." (or "Bonus: ...") section with one
  example command in the root `README.md`.
- READMEs and docstrings are written for viewers: plain language, Magic card examples, no jargon.
