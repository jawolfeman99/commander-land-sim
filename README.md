# Commander land-count simulator

How many lands does your Commander deck need? This is the code behind our video.
It plays out tens of thousands of goldfish games of a 99-card Commander library
and tells you how often you hit your land drops and have mana on curve.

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

The [`deck-simulator/`](deck-simulator/) folder reads your own decklist (Moxfield, Archidekt, Arena and more), looks
up every card and plays your deck through every sim below. Put your lists in `deck-simulator/decks` and double-click
`check-decks`, or:

```
cd deck-simulator
python3 analyze.py mydeck.txt
```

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

## New: how many lands in three colors? (And five?)

The [`colors/`](colors/) folder has the code behind our lands-in-2-to-5-colors video. Describe your mana base
(basics, duals, tapped duals, lands that make every color) and it plays your deck in one to five colors:

```
cd colors
python3 fixing.py deck --colors GUR --duals 12
```

## New: what's the best curve shape?

The [`curve-shape/`](curve-shape/) folder has the code behind our curve shape video. Tell it how many spells you play
at each mana cost, 1 to 8 or more, and it plays the deck:

```
cd curve-shape
python3 shape.py deck --curve 6 9 6 0 9 8 7 0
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

## New: are Moxes and rituals worth a land slot?

The [`bonus-02-fast-mana/`](bonus-02-fast-mana/) folder has the code behind bonus video 2. Swap lands for fast mana and
see how much earlier your commander shows up, and what it costs you later:

```
cd bonus-02-fast-mana
python3 fastmana.py deck --add ritual chrome --cut-lands 2
```

## Bonus: should your commander draw cards or make mana?

The [`bonus-09-commander-value/`](bonus-09-commander-value/) folder gives your commander something to do: extra mana
every turn, extra cards every turn, or both. It also tells you whether a ramp commander pays for itself:

```
cd bonus-09-commander-value
python3 cmdrvalue.py deck --draws 1
python3 cmdrvalue.py deck --makes 2 --commander 5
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

## License

MIT
