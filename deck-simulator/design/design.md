<!-- The words of TECHNICAL_DESIGN.docx. Edit them here, then run "python design/build.py" from deck-simulator/. What's in
double braces is filled in from the code; build.py says how. The dashes under a table's headings set its columns'
widths. -->

# Deck Simulator: Technical Design and Review

How the program works, how to change it, and how well it’s built.

This describes `deck-simulator/`, the program that reads a Commander decklist, plays thousands of practice games with it and writes a report. It’s written so you can follow the design without reading the code.

**It’s kept up to date.** Sections 2 to 9 and the appendices describe the program as it is now. Their lists and counts are read from the code, and a test fails when this document falls behind it. Sections 1 and 10 are a review done on January 1, 2027, so their measurements are from that day. `ARCHITECTURE.md` is the working guide beside the code: which file to edit for each change, and what to run.

{{contents}}

## 1. The review in brief

**The design is sound, and it isn’t spaghetti.** Each step has its own files, no two files depend on each other in a circle, and most fixes touch one or two code files. There’s nothing here that needs a redesign. I found six things worth tidying, none of them big, and none that made a report wrong. Five are now fixed, with every card and a sample report unchanged. One is left.

### How it does against each of your goals

| Goal | Result | What I found |
|-------------------|----------|-----------------------------------------------------------------|
| Clean | Strong | Style, lint and strict type checks all pass, with no type errors silenced. No unused functions, leftover to-do notes or shared variables that change behind your back. |
| Efficient | Strong | Over 90% of the time goes into playing games, which is the job. Sorting a deck takes about 1.3 seconds. A card’s text used to be prepared about 20 times over; now it’s remembered (finding 2). |
| Modular | Strong | 84 files, no circular dependencies, and no file reaches into another’s private parts. Of the last 100 commits that changed code, 86 touched one or two code files. |
| Easy to understand | Good | Every file says what it’s for, and so does every function but a few tiny ones. The middle-sized function is 14 lines, but 9 of 814 are over 100 lines, and four of those are hard to follow (finding 3). |
| Easy to debug | Strong | `--explain` shows how a card was read and which rule decided. Every number in a report is saved and can be traced. The luck rules, which used to be left out, now show up too (finding 1). |
| No repetition | Strong | No block of five or more lines appears twice. A few labels and one web header were typed in two places; each now has one home (finding 4). |
| Ready for new keywords | Strong | I added three made-up keywords to a copy. One already worked, and the other two took one entry each in one file. |
| Ready for new rulings | Strong | Bans and Game Changers update themselves. I changed a bracket limit in a copy: one number, and a test noticed. |

### The six findings

| # | Finding | Why it matters | Now |
|-----|-------------------------------------|------------------------------------------|----------|
| 1 | Two rule files were missing from the sorter’s own list | `--explain` and the test-card picker skipped their patterns | Fixed |
| 2 | Card text was prepared again and again | About a third of the time spent sorting and noting a card | Fixed |
| 3 | Four long functions do several jobs each | They’re where a future fix is most likely to go wrong | Open |
| 4 | Some labels and a web header were typed twice | Changing one would leave the other behind | Fixed |
| 5 | The guide’s rule about file order wasn’t quite true | It could mislead someone adding a rule | Fixed |
| 6 | Running the sims also printed the answers | Two jobs in one place, though harmless | Fixed |

Section 10 has the evidence, and what was done or is suggested.

## 2. What the program does

It “goldfishes” your deck: it shuffles, mulligans and plays your turns with no opponents, thousands of times, and counts what happened. That answers questions about mana, lands, ramp and card draw. It can’t say whether a deck wins, and it doesn’t play your cards’ real text.

Instead, each card is played as the nearest of {{kinds}} simple kinds. Arcane Signet and Fellwar Stone are both “a 2-mana rock that adds 1”. When a card does more than its kind, the report says so in a note. **This one decision explains most of the design:** the hard part is reading a card’s text and picking the right kind, so that’s where most of the rules and tests are.

### Limits the design accepts

- **Card reading is pattern matching.** The rules look for wording like “draw two cards”. New wording can be misread, so there are several nets to catch it (section 9), and you can overrule any card with `--as`.
- **No opponents and no combat.** A card that waits for either is counted as a guess, and the report says it’s a guess.
- **The videos’ engine is shared.** Its published numbers must never move, so the simulator can only add options to it that are off unless asked for.
- **It runs with Python alone.** Nothing to install, which suits viewers, at the cost of writing the charts and pages by hand.

## 3. One deck, from start to finish

![The eight steps a deck goes through. `analyze.py` only takes them in turn; the work is in the files named.](figures/pipeline.png "Eight steps: find the deck, read the list, look up cards, sort the cards, check the rules, play the games, save the numbers, draw the pages.")

| Step | What goes in, and what comes out |
|--------------------|--------------------------------------------------------------------------|
| 1. Find the deck | Every list in `decks/`, or the file, Archidekt link or paste you name. Each check gets its own results folder, even when two run at the same moment. |
| 2. Read the list | Text becomes names and counts. It knows Moxfield, Archidekt, Arena, MTGO, TappedOut and plain lists. |
| 3. Look up cards | Names become card data. Each card is saved for {{cards kept}}, so most runs barely use the internet. |
| 4. Sort the cards | Each card gets a kind, such as `rock` or `draw2`. The deck becomes a **profile**: counts of each kind, its spell curve, its colors and what its commander does. |
| 5. Check the rules | Size, commander, colors, copies, bans and bracket, each problem with its fix. |
| 6. Play the games | {{questions}} questions are asked of the profile. Each plays its own games and gives back a **row**: an answer, its margin of error and the numbers behind it. |
| 7. Save the numbers | All of it goes into the folder’s `data/`. |
| 8. Draw the pages | The report is drawn only from what was saved. So `--redraw` can draw it again in about a second, without playing a game. |

**Why it’s split this way.** The profile is the border between Magic and math. Everything before it reads cards, and the games after it only see counts. A new keyword can’t break the games, and a new question can’t break card reading.

## 4. How a card is sorted

![The order the rules are tried in. The first that fits decides.](figures/sorting.png "The card's text is put in one plain form, then tested in order: land, ramp, card draw, or a plain spell. Then the whole deck is considered.")

### Putting the text in one form

Magic says the same thing in many ways, so the text is rewritten once, before any rule sees it. This is why a rule about drawing cards doesn’t need to know about Clues or the monarch.

| Card | What’s printed | What the rules read |
|----------------------|----------------------------------------|--------------------------------|
| Tireless Tracker | “…investigate. (Create a Clue token…)” | `draw a card for {2}` |
| Any card | Its own name | `this` |
| Any card | Reminder text in parentheses | Nothing: it’s dropped |

### Four cards, as the program explains them

| Card | Sorted as | Why | What the sims don’t play |
|----------------------|------------|-----------------------------|-------------------------------|
| Sol Ring | `sol` | 1-mana rock that makes two or more | Nothing |
| Rhystic Study | `engine` | Draws more than once | Nothing, but what it draws depends on your opponents: a guess |
| Tireless Tracker | `engine` | Draws more than once | Draws only for 2 mana each time |
| Dockside Extortionist | `spell` | Other spell | Makes Treasure |

You can see this for any card, from the project’s main folder:

```
python deck-simulator/analyze.py --explain "Tireless Tracker"
```

### The {{kinds}} kinds, and what the sims play

{{table kinds}}

### With the whole deck in view

A few cards can’t be judged alone. A draw engine that waits for Vehicles counts only if enough of the deck feeds it. A land that needs certain basics is tapped or untapped depending on what you run. `classify.build` settles these after every card has been sorted.

### Notes: what gets left out

`notes.py` compares each card with the kind it’s played as and says what’s missing. Each note is marked as making your deck **faster** than the sims show (Treasure, free spells) or **slower** (a 4-mana draw engine played as a 3-mana one). Enough of them, or a commander the sims can’t play properly, puts a warning on the plan.

## 5. How the games are played

The shared engine, `curve/curve.py`, builds a 99-card library, mulligans, plays each turn (land, commander, ramp, draw, then the biggest spell that fits) and counts what happened.

### Batches, and how sure a number is

By default each question plays {{games}} games in {{batches}} batches, spread over your processor’s cores. How much the batches disagree gives the margin of error.

Questions don’t know about batches. Each is handed a stand-in for the engine (`sim_run.Plays`) that plays one batch and records the results. The question is then asked again with the recorded results, which plays nothing and takes no time. **The one rule this brings:** a question must play the same games whatever it finds along the way. It can’t stop early at the first good answer.

The batches run in worker processes that share nothing: each gets its own copy of the deck and its own seed, and none has a time limit. So a slow or busy computer gives the same answers, only later. The main program alone hands out batches and collects results, so there’s no lock to wait on. Ctrl+C ends the workers at once, they end by themselves if the program is closed, and a computer without the memory to start them plays everything in one process.

### Fair comparisons

When your deck is compared with a changed one, both play the same shuffles. So a difference comes from the change, not from luck. A difference in mana only becomes advice if it beats both its margin of error and half a mana.

### The {{questions}} questions

{{table questions}}

### The {{signs}} vital signs

These judge your deck against a benchmark: a typical deck with {{typical deck}}, led by your commander.

{{table signs}}

## 6. How the report is made

A question’s file holds everything about it: the games it plays, the numbers it saves, its verdict in words, its tables and its part of the report. A `Question` object ties these together. The pages ask each question for its parts, so most questions need nothing added to a page. The top of the report and its details do know a few by name, such as the plan and the vital signs, because they’re shown first or in a place of their own.

That’s why a new question is one new file and one line in a list. It then shows up on the screen, in `report.txt`, in the saved data and on the sims page by itself.

### What passes between the steps

Each step hands the next a named type, so a misspelled name fails the type check before the program ever runs.

| Type | Defined in | What it holds |
|-----------------|-----------------|------------------------------------------------------------|
| `ParsedList` | `deckfile` | The list as written: names, counts, and which is the commander |
| `Card` | `scryfall` | One card’s data, as Scryfall gives it |
| `Entry` | `classify` | One line of your deck: its kind, why, and its note |
| `Profile` | `classify` | The whole deck in counts. All the sims ever see |
| `SimRun` | `sim_run` | The profile, how many games, and a way to load a video’s sim |
| `Answer` | `question` | What a question found: one line, one number, and its details |
| `Row` | `sim_rows` | That answer with its margin of error, as it’s saved |
| `Finding` | `advice` | A verdict: “Try this”, “Worth a look”, “Looks good” or “Too close to call” |
| `DeckResults` | `deck_results` | Everything one check found. The pages are drawn from this alone |

## 7. How the files fit together

![The layers. A file uses its own layer and the ones below, never one above.](figures/layers.png "Eight layers from the program at the top to the videos' engine at the bottom, each using only those below it.")

`check.py design` reads what every file uses, and fails if one reaches into a layer above its own. Small helpers, such as plurals and safe file writing, sit under everything and aren’t drawn.

**Questions do use each other.** Several of them read the plan’s answer, so that “swap a land” in one place never argues with “add a land” in another. This is the busiest part of the design. I looked hard at it and would leave it alone: the links go one way, and they’re how the report keeps its advice consistent. Appendix A lists every file.

## 8. How to change it

The full table of “to change this, edit that” is in `ARCHITECTURE.md`. These are the ones that come up most.

### A new keyword

`keywords.py` is one table of {{keywords}} keywords and tokens. Each entry says what it does to the sims:

| It’s marked as | Meaning | Examples | Now |
|---------------------|------------------------------------|-----------------------------|--------|
| `SECOND_PRICE` | Can be cast for another price | Warp, Evoke, Overload | {{SECOND_PRICE}} |
| `LOWERS_COST` | Costs less than its mana value | Convoke, Affinity | {{LOWERS_COST}} |
| `FROM_GRAVEYARD` | Cast, or brought back, from there | Flashback, Escape | {{FROM_GRAVEYARD}} |
| `CASTS_ITSELF` | Cast again for nothing | Rebound, Cipher | {{CASTS_ITSELF}} |
| `WORKS_ONCE` | An ability used only once | Exhaust | {{WORKS_ONCE}} |
| `MANA_TOKEN` | A token that makes mana | Powerstone, Gold | {{MANA_TOKEN}} |
| `READ_AS` | The same as other words the rules know | Investigate, the monarch | {{READ_AS}} |
| `OWN_RULE` | Has a rule in another file, which it names | Cascade, Treasure | {{OWN_RULE}} |
| `NOTHING` | Doesn’t matter to the sims, and why | Dredge, Explore | {{NOTHING}} |

**I tried it.** In a copy of the project I invented three mechanics and read a card with each, before and after teaching it:

| Made-up mechanic | Before | What it took | After |
|-------------------------------|-------------------------|-------------------|-------------------|
| “Timeslip {1}{U}”, a cheaper way to cast a 6-drop | Already right: “can be cast for 2 mana” | Nothing | The same |
| “Ponderate twice”, which draws two | Missed: a plain spell | One entry (`READ_AS`) | `draw2` |
| “Battery token”, a token for mana | Missed: no note | One entry (`MANA_TOKEN`) | “Makes Battery tokens for mana” |

You don’t have to spot these yourself. `new_keywords.py` reads every card’s reminder text and lists what the table is missing. Given the made-up “Ponderate”, it reported it, and it runs on GitHub every Monday.

1. When a set comes out, run `python deck-simulator/tests/new_keywords.py --download`.
2. Add one entry to `KEYWORDS` for each it lists. The top of the file shows how.
3. Run `every_card.py` before and after, and read the cards that moved.
4. Run `check.py`, and accept the new results with `--update` once you’ve read them.

### A new ruling

| What changed | What you do |
|----------------------------------------|------------------------------------------------------|
| A card is banned or unbanned | Nothing. The list is fetched from Scryfall each day |
| The Game Changers list | Nothing. The same |
| How many Game Changers a bracket allows, or a bracket’s name | Edit `BRACKET_LIMITS` or `BRACKET_NAMES` in `legality.py`, and its date |
| What counts as Permanent Fast Mana | Edit `FAST_MANA` in the same place. Scryfall has no search for it |
| A card gets new wording | Nothing. Saved cards are fetched again after {{cards kept}}, and Monday’s check says if a test card now sorts differently |
| Who can be a commander, or pair with another | `commanders.py` |
| Colors or copies, or the deck’s size | `deckbuilding.py` for colors and copies, `rule_check.py` for size and the words |
| How a mechanic works | The rule for it, which `--explain` and the keyword table point to |

**I tried this too.** In the copy, I let Bracket 3 have four Game Changers instead of three. It took one number. The verdict changed to match, and the `brackets` test failed until told the new limit, which is what it should do.

The bracket rules are the one thing that can quietly go stale, since they’re typed in by hand. They’re dated {{bracket date}}, and every report starts to warn you once they’re {{bracket age}} old.

### Keeping this document current

Its words are in `design/design.md`. Change them in the same commit as the feature, run `python design/build.py` from `deck-simulator/`, and commit both files. A new file in `modules/` goes in its layer in Appendix A. Run `check.py design` to see if anything is behind.

### A new question

1. Copy the file in `questions/` most like yours. `tapped.py` is a short one.
2. Say what it plays, what it saves and how it words the answer.
3. Add it to the list in `questions/__init__.py`.
4. Run `check.py rows report`.

## 9. Finding and preventing mistakes

### When something looks wrong

| What’s wrong | Where to look |
|------------------------------|----------------------------------------------------------------|
| A card is sorted wrong | `analyze.py --explain "Card"`: the text as the rules read it, the rule that decided, and which patterns matched |
| A number looks off | `data/sims.json` in that deck’s results: every answer, with all the numbers behind it |
| How a card was counted in one deck | `data/deck.json`: every card, its kind and why, and the options you used |
| A sim couldn’t run | `data/errors.txt`: the full error, down to the line of code |
| A page looks wrong | `analyze.py --redraw` with the results folder: draws it again in about a second |

A results folder holds everything, so someone can send you theirs and you can look into it without their deck or their computer.

### What the tests guard

| Test | What it catches |
|------------------------|----------------------------------------------------------------------|
| `check.py` | Checks everything from list reading to charts, on {{test decks}} test decks and {{popular cards}} popular cards that were each checked by hand |
| `check.py stopping` | Worker processes that outlive the check, or don’t stop when asked |
| `engines.py` | Any change to the videos’ published numbers |
| `fuzz.py` | Junk decklists that crash or hang the readers |
| `made_up_decks.py` | Reports that contradict themselves |
| `misreads.py` | Cards in the whole game that look misread and nobody has read |
| `new_keywords.py` | Keywords and tokens the table doesn’t know |
| `every_card.py` | Cards that crash the program, and everything a rule change moved |
| `launcher.py` | The double-click launcher, from menu to open report |

`check.py` alone runs at least 96% of the program’s lines. Most of what it misses is the code that talks to the internet or waits for you to type, which tests can’t easily reach. GitHub runs the tests on every push, on Windows, Linux and Mac.

### Safety

Every word on a page is made safe to show, so a results folder someone sends you can’t run a script in your browser, even if they changed its numbers. The program only contacts Scryfall and Archidekt, at addresses it builds itself. A reply that isn’t theirs, such as a hotel Wi-Fi’s sign-in page, counts as not reaching them. Files it relies on are written to a temporary copy and swapped in, so a crash can’t leave half a file. Saved card data that’s damaged, or dated in the future because the clock was wrong, is fetched again. `--out` only replaces an earlier check’s results, never files of your own. A file that’s open in another program, or a folder that can’t be written to, is named with what to try. A list can be saved as any kind of text file, and one that isn’t text at all gets a message saying so. Pasted lists have limits on line length and counts, so they can’t hang it. A file that isn’t a decklist stops after a few requests, once {{most searched}} of its lines turn out not to be cards. A paste ends at the Enter after it: a line that comes after a pause, with nothing right behind it. So a busy computer that holds a paste up partway doesn’t cut it short.

## 10. The review’s findings in detail

### 1. Two rule files were missing from the sorter’s list

**What I found.** `classify.SORTER` lists the sorter’s files. `luck.py` (10 patterns) and `commander_wants.py` (5) weren’t in it, though both read card text. Fiery Gambit is sorted by its coin flips, yet `--explain` didn’t list the luck pattern that matches it.

**Why it mattered.** `--explain` and the picker that chooses test cards for every pattern both read that list, so those patterns were harder to trace. Five luck rules turned out to have no test card guarding them.

**Fixed.** Both files are in the list, along with `partners.py`. Five cards now guard those luck rules, such as Winter Sky and Cult of Skaro. The `explain` check fails if a file that reads card text is ever left out.

### 2. Card text was prepared again and again

**What I found.** Across 2,046 cards, the step that puts keywords in other words ran 40,564 times on only 3,041 different texts. Remembering its answers cut the time per card from 9.4 to 6.1 thousandths of a second, with identical results.

**Why it mattered.** You’d hardly notice on one deck. It’s worth about a third off the sorting part of the checks that read every card in the game.

**Fixed.** `cardtext.spell_out` remembers its answers. It’s safe because the same text always gives the same answer.

### 3. Four long functions do several jobs each

**What I found.** `cut_words` (108 lines) words four kinds of cut in one go. `card_ability` (159) handles a dozen things a commander can do, one after another. `sort_ramp` (107) and `sort_draw` (128) hold all the rules for their kinds of card. The other five over 100 lines are long but read straight down: a list of options, a list of counts, a run of text rewrites, one verdict and one set of land rules.

**Why it matters.** They work, and their order is deliberate. But you have to hold the whole function in your head to change one part, and card reading is where most fixes land.

**Still open. Suggested fix.** Split each into one small function per job, one commit at a time, with every card and report compared before and after. Start with `cut_words`, the most tangled. I’d do the two sorting functions last, or only when a fix needs it.

### 4. Some labels and a web header were typed twice

**What I found.** Three vital signs’ labels, such as “Stuck on 2 lands on turn 4”, were in both `health.py` and `sim_tables.py`, and so was the phrase about spare mana. What the program tells websites about itself was in both `scryfall.py` and `decklinks.py`.

**Why it mattered.** If one copy changed, the same number would have two names in one report.

**Fixed.** The tables read those labels from `health.py`, and the web header is in `modules/__init__.py`.

### 5. The guide’s rule about file order wasn’t quite true

**What I found.** `classify.py` and `ARCHITECTURE.md` say each sorter file uses only the ones listed before it. But `ramp_cards` uses `draw_cards`, which was listed after it, and one of the two lists left out three files.

**Why it mattered.** Someone following the guide could put a rule in the wrong place.

**Fixed.** There’s one list now, `SORTER`, in the right order, and it says what each file reads. The `explain` check fails if a file comes before one it uses.

### 6. Running the sims also printed the answers

**What I found.** `run_sims.py` played the games, and then also wrote each answer to the screen through `text_report.py`. Its `describe` function was used only by a test tool.

**Why it mattered.** It was the one place where “work it out” and “show it” were mixed.

**Fixed.** `run_sims.py` only plays and hands back the rows. `analyze.py` has `text_report.py` print them, and `describe` moved to the tool that uses it.

### Looked at, and best left alone

- **The time a full check takes.** A sample deck took about five minutes at 20,000 games, while other work was running. Nearly all of it is games played by the shared engine. `--until-sure` already stops once the answers are clear enough.
- **How much card reading relies on patterns.** There are hundreds. That’s the nature of reading Magic cards, and they’re well guarded by tests.
- **Questions reading each other’s answers.** See section 7.
- **The early videos’ copies of the deck and play rules.** They’re how those videos were made, so they stay as published.

## Appendix A. Every file

Grouped by layer, top to bottom. “Used by” counts the other files that use it: the higher the number, the more care a change needs.

### The program

{{files analyze, options, staging}}

### Saving and pages

{{files results, html_report, front_page, result_pages, text_report}}

### Questions

{{files run_sims, questions/*}}

### What questions share

{{files question, sim_run, whole_deck, card_changes, deck_colors, hands, mana_budget, advice, health, sim_tables, charts, page_shell}}

### The sorted deck

{{files classify, decklist, rule_check, deck_results, explain}}

### Card rules

{{files cardsort, land_cards, ramp_cards, draw_cards, draw_needs, draw_waits, luck, finds, free_cards, extra_cards, extra_mana, discounts, mana_sinks, partners, commanders, commander_wants, deckbuilding, notes, abilities}}

### Reading and looking up

{{files deckfile, decklinks, paste, scryfall, legality, cardtext, card_types, keywords, stages, sim_cards, sim_loader}}

### Small helpers

{{files __init__, batch_math, browser, console, plain_text, safe_write, sim_rows, typed_json, wording}}

## Appendix B. Words used here

| Word | Meaning |
|------------------------|----------------------------------------------------------------------|
| Batch | A share of a question’s games, with its own shuffles |
| Benchmark deck | The videos’ typical deck, led by your commander, that yours is judged against |
| Engine | The code that shuffles and plays (`curve.py`). Also a card that keeps drawing: a “draw engine” |
| Goldfishing | Playing your deck with no opponents |
| Kind | Which of the {{kinds}} simple cards the sims play yours as |
| Margin of error | How far luck could have moved a number |
| Module | One Python file in `modules/` |
| Pattern | A description of wording to look for in a card’s text (a “regular expression”) |
| Profile | Your deck boiled down to counts |
| Seed | The number a shuffle starts from. The same seed gives the same games |
