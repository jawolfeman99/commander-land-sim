# Commander land-count simulator

How many lands does your Commander deck need? This is the code behind our video.
It plays out tens of thousands of goldfish games of a 99-card Commander library
and tells you how often you hit your land drops and have mana on curve.

## Quick start: check your deck in five minutes

1. **Get this project:** the green **Code** button on GitHub, then **Download ZIP**, and unzip it.
2. **Put your decks in the `decks` folder.** From Moxfield, Arena, EDHREC and most other sites, export the deck as
   text, paste it into Notepad (or TextEdit) and save it in `decks` as a `.txt` file named after the deck, like
   `Atraxa.txt`. Put in as many decks as you like.
3. **Double-click `check-decks`** (Windows: `check-decks.bat`; Mac: `check-decks.command`, and the first time
   right-click it and choose **Open**, since it didn't come from the App Store).

It checks every deck in `decks`, a minute or two each (a new deck's first run also looks up its cards), and opens
each deck's report in your browser. The reports stay in `results/Atraxa/` (one folder per deck).

**Python.** The sims need Python 3.10 or newer, and nothing else. `check-decks` finds it for you. If it isn't
installed, on Windows it offers to install it (with your OK, using Windows' own `winget`); on a Mac it opens the
download page. To install it yourself, get it from [python.org](https://www.python.org/downloads/) and, on Windows,
tick **Add python.exe to PATH** in the installer. Macs come with an older Python (3.9) that's too old for this.

**From a terminal** (open one in the project folder: on Windows right-click an empty spot and choose **Open in
Terminal**; on a Mac right-click the folder and choose **New Terminal at Folder**):

```
py analyze.py          # Windows ("python" may only open the Microsoft Store)
python3 analyze.py     # Mac and Linux
```

Other ways to give it a deck, without the `decks` folder:

```
py analyze.py "C:\Users\you\Documents\Atraxa.txt"         # any file (results go next to it)
py analyze.py https://archidekt.com/decks/123456/my_deck   # a public Archidekt deck
py analyze.py -                                            # paste the list, then press Enter
```

(On a Mac or Linux, `python3` in place of `py`. `check-decks` takes the same options.)

## No Python? Use the web page

The [`web/`](web/) folder is a page that runs the same sim in your browser: type in your lands,
ramp, card draw, average mana value and commander's cost and press Simulate. It plays the exact
same games as the Python code (see [`web/README.md`](web/README.md)).

## Check your own deck

You only need Python 3 (already on macOS and most Linux machines).

```
python3 landsim.py --lands 36 --rocks 6 --draw 3
```

- `--lands`  lands in the 99
- `--rocks`  2-mana rocks that tap for 1 right away (Arcane Signet, Mind Stone, Talismans)
- `--draw`   2-mana "draw two" spells (Night's Whisper, Sign in Blood)
- `--no-free-mull`     turn off the free first mulligan
- `--skip-first-draw`  skip your turn 1 draw (going first in a 1v1 game)
- `--games`  number of games, default 20,000

You get a table for turns 1 to 10: chance your mana is at least the turn number,
chance you hit every land drop, average mana, and spells seen so far.

## New: check your whole deck with every sim

Export your lists from Moxfield, Archidekt or Arena as text, save them in the `decks` folder and run:

```
python3 analyze.py                                              # every deck in decks/
python3 analyze.py mydeck.txt other.txt                         # these files
python3 analyze.py https://archidekt.com/decks/123456/my_deck   # a public Archidekt deck
python3 analyze.py -                                            # paste a list
```

It looks up every card on Scryfall (only the first time; then the cards are cached), sorts them into lands, ramp,
draw and other spells, and plays your whole deck: first next to the videos' typical deck (36 lands, 8 ramp, 10 draw,
same shuffles), then with 3 fewer to 3 more lands, then with every one-card swap it knows (cut a land, your priciest
spell or your most common cost for a land, a rock, a mana creature, land ramp, a draw-two or a draw engine) to find
the one that spends the most mana by turn 8, like "cut a land for a draw engine: +0.3". Then it runs the list through every sim in this project, each
asking the question from its video.
Each deck's results go in its own folder: `results/<deck>/` for decks from the `decks` folder, links and pastes, or
next to a file you name. Each holds `report.html` to open in your browser (the same
report as `report.txt`, with the answers in a table). The sorting uses the cards' rules text, so check
`classification.csv` in the deck's folder. To fix a card, write `Card Name = rock` (or `land tapped`, `draw2`, `spell`...) in a
text file and add `--overrides thatfile.txt` (it's used for every deck in the run), or fix one card on the command
line: `--as "Exsanguinate=spell 6"` (one deck at a time).

How cards are sorted (the sims only know these kinds):

| Kind | What the sim does with it | Sorted here when the card... |
|---|---|---|
| `land` (`land tapped`, `land fetch`) | one land drop a turn; tapped ones give no mana that turn | is a land that makes mana |
| `sol` | costs 1, taps for 2 | is a 1-mana rock that taps for two or more (Sol Ring) |
| `rock` | costs 2, taps for 1 right away | is an artifact that taps for mana and costs 4 or less, or a 3-4 mana creature that does |
| `dork` | costs 1, taps for 1 from next turn | is a creature that taps for mana and costs 2 or less |
| `growth` | costs 2, puts a land from your library onto the battlefield tapped | puts one land onto the battlefield and costs 4 or less |
| `cultivate` | costs 3, one land onto the battlefield, one into your hand | finds two lands or more and costs 4 or less |
| `cantrip`, `draw2`, `draw3` | draw one / two / three | is an instant or sorcery that draws that many (a cantrip costs 2 or less) |
| `engine` | costs 3, an extra card every turn from next turn | is a permanent that keeps drawing |
| `value` | a 2-mana creature that draws a card | is a creature that draws when it enters |
| `spell` | cast with spare mana, biggest first | anything else, at its mana value (X counts as 3; `spell 6` sets it) |

- `--games 3000` for a quick look, `--sims ramp tapped curve` to run only some
- `--commander "Name"` if it doesn't find your commander (one deck at a time), `--classify-only` to check the sorting first
- `--until-sure` stops each sim once its answer is clear, often after a few thousand games

Every answer comes with a margin of error: `1.36 ± 0.36` means the true number is very likely (95%) between 1.00
and 1.72. The games are played in 10 batches on all your computer's cores, and the margin comes from how much the
batches disagree. A margin bigger than the number itself means the two choices are too close to call; play more
games (`--games 100000`) to narrow it. `--batches 1` plays the single run the videos used, without a margin.

The sims play your real spell curve, not the typical one from the videos, so a deck full of cheap spells runs out of
things to cast sooner than the videos' decks would.

Your commander keeps working once it's cast. A commander that draws (Selvala, Explorer Returned; Niv-Mizzet) draws an
extra card each turn, one that makes mana (Selvala, Heart of the Wilds) adds it each turn, and one that draws when it
enters draws once. The report says what it counted. In the videos the commander did nothing once cast;
`--no-commander-ability` plays it that way. A draw that costs mana every time (Kenrith) isn't counted.

For decks of two or more colors it also asks the missing color video's question with your real lands: three lands of
your most common color and none of the others, keep or mulligan? Each land counts with the colors it makes (Command
Tower all of yours, Breeding Pool green and blue, Evolving Wilds whatever it can find).

Commanders that bend the deck-building rules are read from their text: Maular's big creatures of any color, Tolabow's
extra spell color, Whtz's 200-card decks (scaled down to the sims' 99 cards, same share of everything), and so on. If
a new commander's rule isn't one it understands, it says so and skips the color check instead of guessing.

It also warns about banned cards and lists your Game Changers with the lowest bracket they allow. Both lists are
fetched from Scryfall and refreshed daily, so bans, unbans and Game Changer changes show up without a code change
(`--refresh-lists` fetches them right away). It flags a second copy of a card (basic lands and cards like Relentless Rats
aside).

The sims know lands, Sol Ring, mana rocks, mana creatures and land ramp. Rituals (Dark Ritual), Treasure makers
(Smothering Tithe), cost reducers (the Medallions) and lands that make 2 or more mana (Ancient Tomb, Gaea's Cradle)
are played as plain spells or 1-mana lands, and the report names each one, so a deck full of them is faster than
the numbers show.

## New: should you keep a two-land hand?

The [`two-land-hand/`](two-land-hand/) folder has the code behind our second video. Give it an opening hand and it
plays the hand out both ways, kept and mulliganed:

```
cd two-land-hand
python3 twoland.py hand --lands 2 --rocks 1
```

## New: how much ramp?

The [`ramp/`](ramp/) folder has the code behind our ramp video. Tell it your lands, ramp and commander's cost:

```
cd ramp
python3 ramp.py deck --lands 36 --ramp 10 --commander 4
```

## New: is card draw worth a slot?

The [`card-draw/`](card-draw/) folder has the code behind our card draw video. Tell it your lands, ramp and draw:

```
cd card-draw
python3 draw.py deck --lands 36 --ramp 8 --draw 10
```

## New: is your curve too high?

The [`curve/`](curve/) folder has the code behind our mana curve video. Tell it your deck's average mana value
(the number your deckbuilding site shows, not counting lands):

```
cd curve
python3 curve.py deck --avg 3.6 --lands 37
```

## New: three lands, nothing to cast before turn 4?

The [`slow-hand/`](slow-hand/) folder has the code behind our slow hand video. Give it the cards in your hand
and it plays the hand out both ways, kept and mulliganed:

```
cd slow-hand
python3 slowhand.py hand --cards 4 5 6 7
```

## New: one land and a Sol Ring?

The [`solring/`](solring/) folder has the code behind our Sol Ring video. Give it your hand and it plays it
out both ways, kept and mulliganed, with an optional color rule (Sol Ring makes colorless mana):

```
cd solring
python3 solring.py hand --colors
```

## New: how many tapped lands is too many?

The [`tapped/`](tapped/) folder has the code behind our tapped lands video. Tell it how many of your lands enter
tapped and it plays your deck both ways, with the same shuffles:

```
cd tapped
python3 tapped.py deck --tapped 10 --compare
```

## New: five lands in your opening hand?

The [`five-lands/`](five-lands/) folder has the code behind our five lands video. Give it your hand and it plays
it out both ways, kept and mulliganed:

```
cd five-lands
python3 fivelands.py hand --cards 2 3
```

## New: your hand is missing a color?

The [`missing-color/`](missing-color/) folder has the code behind our missing color video. It adds real colored
mana to the sim. Give it your lands by color and it plays the hand out both ways:

```
cd missing-color
python3 missingcolor.py hand --lands G G G --cards on on off off
```

## Bonus: can you cast a 5-drop commander on turn 3?

Our "You asked, we answered" videos take a deck question from the comments and simulate it. The
[`bonus-01-turn3-commander/`](bonus-01-turn3-commander/) folder answers the first one. Tell it your ramp and it
tells you how often your commander comes down on turn 3:

```
cd bonus-01-turn3-commander
python3 t3cmdr.py deck --dorks 10 --rocks 3 --hunt
```

## Bonus: do MDFCs count as a land?

The [`bonus-03-mdfc/`](bonus-03-mdfc/) folder answers whether spell/land modal double-faced cards (Turntimber
Symbiosis, Bala Ged Recovery) count as lands. Swap some basics for MDFCs and it plays your deck next to the same
deck with basics, and with plain spells:

```
cd bonus-03-mdfc
python3 mdfc.py deck --lands 32 --mdfcs 4 --compare
```

## Bonus: do fetchlands thin your deck?

The [`bonus-04-deck-thinning/`](bonus-04-deck-thinning/) folder answers a question we got twice: how much does a
fetchland or Cultivate pulling lands out of your library help you draw spells? Compare your deck with and without
fetches, same shuffles:

```
cd bonus-04-deck-thinning
python3 thin.py deck --fetches 10 --compare
```

## New: one real deck, card by card

The other folders play a deck made of card types. The [`sisko/`](sisko/) folder plays one real 100-card list, a
Captain Benjamin Sisko deck, card by card with each card's own rules, against three goldfish opponents at 40 life.
It tells you how often you win and by when, and what swapping one card is worth, on the same shuffles:

```
cd sisko
python3 sisko.py deck --swap "Suture Priest=Warleader's Call" --compare
```

## Rebuild the video's charts

```
pip install matplotlib
python3 run_experiments.py
```

Writes `charts/*.png` and `data/*.csv`. Takes about 30 seconds on a laptop.

## What the model assumes

- Commander in the command zone, 99-card library.
- London mulligan, first mulligan free (rule 103.5c).
- Every player draws on turn 1 (rule 103.8c, multiplayer).
- Keep 7 with 3 to 5 lands, or 2 lands plus a rock. Keep 6 with 2 to 6 lands. After that, keep anything with a land.
- Goldfish: no opponents, no removal, no colors. Sol Ring, land ramp and mana creatures are in `ramp/`.

Found a bug or want something modeled? Open an issue.

## How the code fits together

[ARCHITECTURE.md](ARCHITECTURE.md) follows one deck through the code and says what each test guards and how to make
common changes.

## License

MIT
