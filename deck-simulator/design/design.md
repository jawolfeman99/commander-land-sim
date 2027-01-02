<!-- The words of TECHNICAL_DESIGN.docx. Edit them here, then run "python design/build.py" from deck-simulator/. What's in
double braces is filled in from the code; build.py says how. The dashes under a table's headings set its columns'
widths. -->

# Deck Simulator: Technical Design

How the program is built, and why it’s built that way.

This is an overview of `deck-simulator/`, a program that tests a Magic deck by playing thousands of practice games with it. You don’t need to know the project, or how to code, to follow it. Words that may be new are explained where they first come up, and again in Appendix B.

To use the program, read `README.md`. To change its code, read `ARCHITECTURE.md`, which says which file to edit. The lists and counts here are read from the code itself, so they match the program as it is now.

{{contents}}

## 1. The big idea

### Magic in one minute

Magic: The Gathering is a card game. You pay for cards with **mana**, and most mana comes from cards called **lands**. You can put down one land each turn, so you can afford bigger cards as the game goes on. Each turn you also draw a card.

In the **Commander** format, your deck is 99 cards plus a **commander**: a special card that starts beside your deck, so you can always play it once you have the mana.

Building a deck is a balancing act. With too few lands, you can’t pay for your cards. With too many, you run out of things to play.

### What the program does

Say you wonder whether your deck has enough lands. You could shuffle and play it a thousand times and keep count. That would take weeks. The program does it in a few minutes:

1. You give it a list of the cards in your deck.
2. It plays that deck thousands of times and counts what happens.
3. It gives you a report: what works, what doesn’t, and which cards to swap.

There’s no opponent in these games. Players call this **goldfishing**: you practice against someone who does nothing, like a goldfish.

### The choice behind the whole design

Magic has over 30,000 different cards, and teaching a computer to play every one would take years. So the program doesn’t try. **It treats each card as the nearest of {{kinds}} simple kinds.** Arcane Signet and Fellwar Stone are different cards, but both cost 2 mana and give you 1 more each turn, so both are played as a “rock”.

That makes the games simple and fast. The hard part is reading a card and picking the right kind, so that’s where most of the program’s rules are.

### What it can’t do

- **It can’t say if your deck wins.** There’s no opponent and no fighting.
- **It can misread a card.** It looks for wording it knows, like “draw two cards”. You can correct any card yourself.
- **It simplifies.** When a card does more than its kind, the report says so, to keep the numbers honest.

## 2. One deck, from start to finish

![The eight steps a deck goes through. The small words at the bottom of each box are the files that do the work.](figures/pipeline.png "Eight steps: find the deck, read the list, look up cards, sort the cards, check the rules, play the games, save the numbers, draw the pages.")

| Step | What happens |
|--------------------|--------------------------------------------------------------------------|
| 1. Find the deck | You give it a file, a link or a pasted list. |
| 2. Read the list | The text becomes card names and how many of each. Every deck website writes its lists a little differently, and it knows the common ones. |
| 3. Look up cards | It asks Scryfall, a free website that knows every Magic card, what each one says. It keeps the answers for {{cards kept}}, so it rarely has to ask twice. |
| 4. Sort the cards | Each card gets its kind. The deck becomes a **profile**: a short list of counts, such as “36 lands, 8 rocks”. |
| 5. Check the rules | Is the deck allowed? It checks the size, the colors and the banned cards, and says how to fix any problem. |
| 6. Play the games | It asks {{questions}} questions, such as “Would more lands help?”, and plays games to answer each one. |
| 7. Save the numbers | Every answer goes in the deck’s results folder, with the numbers behind it. |
| 8. Draw the pages | The report is drawn from the saved numbers, and opens in your browser. |

**Why it’s split this way.** Think of an assembly line: each step does one job and hands its work to the next. The profile, in step 4, is the most important handoff. The steps before it are about Magic cards, and the games after it only need counts. So a new card can’t break the games, and a new question can’t break the card reading.

Saving before drawing helps too. The pages can be drawn again in about a second, without playing the games again.

## 3. How it reads a card

![The program asks these questions in order. The first “yes” decides the kind.](figures/sorting.png "The card's text is put in one plain form, then tested in order: land, ramp, card draw, or a plain spell. Then the whole deck is considered.")

Two words in the picture may be new. **Ramp** is any card that gives you extra mana. A **spell** is any card that isn’t a land.

### First, say everything one way

Magic has many ways to say the same thing. So before any rule looks at a card, its text is rewritten in one plain form. Then each rule only has to know one wording.

| What’s on the card | What the rules see |
|------------------------------------------|------------------------------------------|
| “Investigate” | “Draw a card for 2 mana”, which is what it comes to |
| The card’s own name | “this” |
| A reminder in parentheses | Nothing: it only repeats the rules |

### Then, pick a kind

| Card | Kind | Why |
|------------------------|------------|----------------------------------------------------|
| Sol Ring | `sol` | It costs 1 mana and gives 2 every turn |
| Rhystic Study | `engine` | It can draw you cards again and again |
| Dockside Extortionist | `spell` | It makes mana only once, so it’s a plain spell, and the report mentions the mana |

These are all {{kinds}} kinds:

{{table kinds}}

### Last, look at the whole deck

A few cards depend on the cards around them. A card that says “draw a card when you play a Vehicle” is no use in a deck without Vehicles. So these are settled at the end, once the program has seen everything.

## 4. How it plays the games

One file, called the **engine** (`curve.py`), plays the games. It shuffles the 99 cards and draws an opening hand, which it can swap for a new one if it’s bad (a **mulligan**). Then it plays turn by turn: put down a land, play the commander if it can, and spend the rest of the mana as well as possible. Along the way it counts things, such as how much mana went unused.

### Why so many games?

One game is mostly luck. Flip a coin 10 times and you might get 7 heads; flip it 10,000 times and you’ll get very close to half. In the same way, each question plays at least {{games}} games, so luck nearly cancels out.

The games are split into {{batches}} groups called **batches**. If every batch gives nearly the same answer, the answer is solid. If they disagree, luck still matters. The report shows this as a **margin of error**: “1.4 ± 0.3” means the true number is very likely between 1.1 and 1.7.

### Many games at once

A computer’s processor has several **cores**, which work like several people at several tables. The program gives each core its own batches. They don’t share cards or wait for each other, so a slow computer gets the same answers as a fast one. It only takes longer.

### A fair test

To see whether a change helps, the program plays your deck with and without it, **using the same shuffles both times**. So if one does better, it’s because of the change and not a lucky hand.

It can do this because a computer’s shuffle starts from a number, called a **seed**. The same seed always gives the same shuffle.

### The {{questions}} questions

Each question has its own file. Most come from the YouTube videos this project was made for.

{{table questions}}

## 5. How it judges a deck

Is running out of cards in 30% of your games good or bad? You can’t tell without something to compare it with. So the program also plays a **benchmark deck**: a typical deck with {{typical deck}}, led by your commander.

Like a doctor taking your temperature and your pulse, it compares {{signs}} **vital signs**. A little worse than the benchmark is a warning, and a lot worse needs work.

{{table signs}}

It also tries dozens of small changes, such as swapping a land for a card that draws more, and suggests the one that helps most. It only suggests a change when the gain is too big to be luck.

## 6. How the report is made

Each question’s file holds everything about that question: the games to play, the numbers to save, and the words, tables and charts that explain the answer. The report collects these and puts them on a page.

Think of a class poster where each student makes one piece. To add a topic, you add a student, and nobody else has to redo their part. In the same way, a new question is one new file, and its name added to a list.

The pages can’t run programs of their own, so opening a report someone sends you is safe. Sharing your own is safe too: it names your decklist, but not where it is on your computer.

## 7. How the files fit together

The program is {{file count}} small files, each with one job. They’re stacked in layers, like a cake:

![The layers. A file can use its own layer and the ones below it, never one above.](figures/layers.png "Eight layers from the program at the top to the videos' engine at the bottom, each using only those below it.")

**One rule holds the stack together: a file can use the files below it, but never the ones above.** The part that reads cards doesn’t know the report exists, so changing the report can’t break card reading. And when something goes wrong, you only have to look down, never in circles. A test checks this rule.

A few small helpers, such as the one that saves files safely, sit under everything and aren’t in the picture.

### What gets handed from step to step

Each step passes the next one a labeled box, and the label says exactly what’s inside. If a step asks for something that isn’t there, a check catches it before the program ever runs.

| Box | What’s in it |
|------------------|----------------------------------------------------------------------|
| `ParsedList` | The deck as you wrote it: names and counts |
| `Card` | What Scryfall says about one card |
| `Entry` | One card of your deck, with its kind and the reason |
| `Profile` | The whole deck as counts. This is all the games see |
| `Answer` | What one question found |
| `Row` | That answer with its margin of error, ready to save |
| `DeckResults` | Everything found about the deck. The pages are drawn from this |

### The engine is shared

The engine also made the numbers in the videos, and those must never change. So nobody edits how it plays. Anything new is added as a switch that’s off unless the simulator turns it on.

## 8. How it stays correct

Magic gets new cards all year, and a fix for one card can break another. So the program checks itself in three ways.

**Tests.** A test is a small program that checks another one. These sort {{test decks}} real decks and {{popular cards}} popular cards and compare the results with answers that were checked before. Others feed it nonsense, to be sure it never crashes, or look for reports that contradict themselves. They all run each time the code changes, on Windows, Mac and Linux.

**Keeping up with Magic.** The lists of banned cards come from Scryfall, and are checked again each day. New keywords are looked for every week. A few rules have to be typed in by hand, and those carry a date ({{bracket date}}). After {{bracket age}}, the report warns you that they may be old.

**Showing its work.** You can ask why any card got its kind, and every number in a report is saved where you can look it up. So when something looks wrong, you can trace it back to the rule that caused it.

It’s also careful with your computer. It only contacts Scryfall and, if you give it a link, Archidekt, a website for decks. It never writes over files of yours. And when something goes wrong, such as no internet or a damaged file, it says what happened and what to try.

## Appendix A. Every file

Each layer from section 7, top to bottom, with what each file says it’s for.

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
| Batch | A share of a question’s games, used to see how much luck matters |
| Benchmark deck | The typical deck yours is compared with |
| Cantrip | A cheap card that replaces itself by drawing you another |
| Commander | The special card that leads your deck. Also the name of this way to play |
| Core | One of the workers inside a computer’s processor |
| Curve | How many of your cards cost 1 mana, 2 mana, 3 mana and so on |
| Engine | The file that shuffles and plays (`curve.py`). Also a card that keeps drawing you cards: a “draw engine” |
| Goldfishing | Playing your deck with no opponent |
| Keyword | One word on a card that stands for a longer rule, like “Flying” |
| Kind | Which of the {{kinds}} simple cards a card is played as |
| Land | A card that gives you mana each turn |
| Mana | What you pay for cards with |
| Mana value | How much mana a card costs in total |
| Margin of error | How far luck could have moved a number |
| Mulligan | Swapping a bad opening hand for a new one |
| Profile | Your deck boiled down to counts |
| Ramp | Cards that give you extra mana |
| Seed | The number a shuffle starts from. The same seed gives the same shuffle |
| Sim | Short for simulator: a program that plays pretend games |
| Spell | Any card that isn’t a land |
| Tapped | Turned sideways, which means used for this turn. A land that “enters tapped” can’t pay for anything until your next turn |
