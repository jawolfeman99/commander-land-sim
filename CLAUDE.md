# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Monte Carlo "goldfish" simulators for Magic: The Gathering Commander decks (99-card library, no opponents), one per
YouTube video. Each video gets its own folder with the sim, the experiment runner, the CSV data and the chart PNGs
used in the edit. The root folder is the original land-count video. "bonus-NN-*" folders are the "You asked, we
answered" videos. `deck-simulator/` runs any decklist through all of them.

The code uses only the Python standard library. Charts need `matplotlib` (headless, `Agg` backend). There is no build
step.

## Where things are written down

Each fact has one home. Read it there before you change the code, keep it right when you do, and don't copy it here:
this file is only the rules for working on the project.

| What | Where |
|---|---|
| **How the whole simulator is designed, and why** (the technical design document) | `deck-simulator/TECHNICAL_DESIGN.docx`, built from `deck-simulator/design/design.md`: read and edit that one |
| How the simulator fits together, **which file to edit for each kind of change**, the tests, what to do when something looks wrong | `deck-simulator/ARCHITECTURE.md` |
| What a module, class or function does, and why a rule is the way it is | its docstring, or a comment beside it |
| How to use the simulator, and what its report means | `deck-simulator/README.md` (for players) |
| A video's sim: how to use it, what it assumes, what it found | its folder's `README.md` and the top of the sim |
| What the videos' old land search changed in their numbers | `random_search_check.md`, `ramp/random_search_check.md` |
| Style settings, and why a check is off | `deck-simulator/pyproject.toml` |

## Commands

Run everything from inside the folder in question (scripts import their siblings by plain module name). On
Windows use `py` (the Python launcher) where the docs say `python3`: `python` can be the Microsoft
Store's stand-in, which only offers to install Python.

```
python landsim.py --lands 36 --rocks 6 --draw 3           # root sim (flags, no subcommand)
cd curve && python curve.py deck --avg 3.6 --lands 37     # later sims: `deck` or `hand` subcommand
python fivelands.py hand --cards 2 3 --games 2000 --json  # quick check, machine-readable output
python run_experiments.py --games 5000                    # quick draft of data/*.csv (default 40,000/run)
python make_charts.py                                     # data/*.csv -> charts/*.png (--out DIR to redirect)

cd deck-simulator                                         # the simulator's commands run from here:
python analyze.py mydeck.txt --games 3000                 # one deck, quickly (results next to the file)
python analyze.py --explain "Card Name"                   # how the sorter reads one card, and why
python analyze.py --redraw results/mydeck__2026_12_21_2204  # draw its pages again, after a change to them
python tests/check.py                                     # every check of the simulator
python tests/check.py report charts                       # only these (--list says what each one checks)
python tests/engines.py                                   # every episode sim still plays the same games?
python tests/fuzz.py                                      # junk decklists: the readers never crash or hang
python tests/made_up_decks.py                             # made-up decks: no report contradicts itself
python tests/new_keywords.py                              # a new set's keywords the sorter hasn't been taught
python tests/misreads.py                                  # cards that look misread, and nobody has read yet
python design/build.py                                    # the design document, from design.md and the code
python -m ruff format . && python -m ruff check . && python -m mypy   # style and types
```

Full experiment runs take minutes and use every core (`multiprocessing.Pool`), so run them in the background.

## Rules

- **Read the design first, and keep it right.** Before you change the simulator, read the parts of
  `deck-simulator/design/design.md` the change touches. It's the text of the technical design document,
  `TECHNICAL_DESIGN.docx`. When a feature, a rule or a step changes, update `design.md` in the same commit, run
  `python design/build.py` and commit the new `.docx` with it. It's an overview of the architecture that a kid who has
  never seen the project can follow: explain each new word, and leave out how-to steps (they go in `ARCHITECTURE.md`),
  review notes and recent fixes. Never edit the `.docx` itself. Its counts and lists come
  from the code, and `check.py design` fails while it's out of date. But a test can't tell when a sentence has stopped
  being true: read it and check. If a change goes against the design, say so before you build it.
- **The videos' numbers never move by accident.** `curve/curve.py` is shared by every video after the mana curve one,
  by the web page and by the simulator. Don't edit what it does: add an option that's off unless it's asked for, or
  subclass `Tally` (see "The engine and its one rule" in `ARCHITECTURE.md`). `tests/engines.py` catches a slip. Run its
  `--update` only for a change meant to alter results, and say so in the commit.
- **The simulator stays in `deck-simulator/`.** Outside it, the project is the original's, except opt-in options in the
  episode sims, the random-search research (`data_random_search/`, `random_search_check.md`), `.gitattributes`,
  `.github/` and this file. Keep it that way: a change out there only if the simulator can't work without it.
- **The cleanest fix, not the quickest.** Before editing, find the one file the change belongs in ("Where to make a
  change" in `ARCHITECTURE.md`). A feature should take one code file, plus its test, its expected results, its line
  in the guides and its part of the design document. If the same edit is needed in a second code file, the fact has
  two homes: give it one first, in a
  commit of its own that changes no output, then make the change there. Never get around that by copying a step into
  each caller or passing a new argument through them. A second file is fine when it has its own part in the change (a
  rule, and the page that shows it). If a change still isn't clean, say so before offering to commit it.
- **Easy to debug.** One function works out a result and hands it back finished, in a named type (`health.Comparison`
  has each number's text and color), so callers only show it. Work out a number, a limit or a rule once: two ways to
  get it will disagree one day. Keep every decision traceable: a card's with `--explain`, a number's in `data/`. Every
  fix has a test that fails without it.
- **Nothing hard-coded, not even to keep it simple or make it pass.** Never type in a number, a name or a list that the
  code can read or work out: what a sim's card costs comes from the engine (`sim_cards.py`), a limit from its constant.
  Never add a special case for one card or deck, or a value whose only job is to turn a test green: fix the cause. A
  fact that can't be read (it's inside a sim's play rules) is typed once, as a named constant that says where it comes
  from, with a check that fails if it's wrong. `python tests/check.py sim-cards` also fails on a price typed into the
  report's words. If there's no way around typing something twice, say so before offering to commit it.
- **One feature per commit**, with its tests, its new expected results, its line in the guides and the design document
  brought up to date.
- **Refactors keep the numbers.** A change to the code's shape must not change any output. Record the scripts' output
  with fixed seeds before (`check.py`, `analyze.py` on the test decks, `sisko.py deck --json`) and compare after. A
  sim's results only change in a commit that says so.
- **Compare on the same shuffles.** With and without a change, replay the same seed, so the difference comes from the
  change alone.
- **Fix the rule, not the card.** The card sorter's rules are heuristics, and a fix for one card has broken others.
  Run `every_card.py` before and after, read every card that moved, and only then `check.py --update`.
- **No new places on the internet.** Network calls go only to Scryfall's API (`modules/scryfall.py`) and Archidekt's
  deck API (`modules/decklinks.py`), at addresses the code builds itself.
- **A sim's model changed?** `data/` and `charts/` are committed and are what the video used. Rerun the folder's
  experiments and charts at the default game count, and commit the new files with the code.

## Code style

New code follows the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html), which builds on
PEP 8. The checks are ruff (format and lint) and mypy (strict types); neither is needed to run the sims
(`python -m pip install ruff mypy`). All three style commands above must pass before a commit. They cover
`deck-simulator/`. The episode folders are the code each video was made with, kept as published: don't restyle them.

- **Layout.** 80 columns, formatted by `ruff format`. Long strings and regexes are split into adjacent literals.
  A comment goes on its own line above the code it explains, not at the end of a wrapped line.
- **Docstrings.** Every module, class and function has one. A one-line summary in the third person ("Sorts a
  card into the sims' kinds."), a blank line, then `Args:`, `Returns:`, `Raises:` (and `Attributes:` on classes)
  where they add something. A module docstring says what it's for and shows typical use; script docstrings are the
  `--help` text.
- **Types.** Every function is annotated (`X | None`, built-in generics, Python 3.10). Card data from Scryfall
  is a plain dict with named aliases (`scryfall.Card`, `classify.Entry`, `legality.Lists`). What the simulator builds
  itself is a TypedDict or a dataclass, so mypy catches a misspelled key: `classify.Profile`, `deckfile.ParsedList`,
  `options.Options`, each question's `Details`. `Any` is allowed for raw JSON.
- **Imports.** Import modules, not names (`from modules import classify`, `import curve`; then `classify.build`,
  `curve.keep_rule`), except `typing` and `collections.abc`. Scripts that put a folder on `sys.path` first mark
  the import that follows with `# noqa: E402`.
- **Structure.** A function does one step and is named for it; `main()` reads the arguments and calls the steps
  (see `analyze.py`). No module-level work besides constants and loading a data file; scripts end with
  `if __name__ == "__main__": main()`. Behavior lives in one place: the Scryfall client is `modules/scryfall.py`
  (`get_json`, `search`, `lookup`), not a copy per script.
- **Safety.** Files that later runs depend on are written with `modules/safe_write.py`. Anything read from a decklist
  has a limit on its length and counts, so pasted text can't make a regex crawl or a count fill memory;
  `tests/fuzz.py` checks this. ruff's `S` (Bandit) rules are on.
- **Words.** READMEs, reports and docstrings are written for viewers: plain language, Magic card examples, no jargon.
