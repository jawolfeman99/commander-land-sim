# Your hand is missing a color: keep or mulligan?

Code, data and charts for our missing color video. Run everything from this folder.

`missingcolor.py` deals you a specific opening seven from a green-blue Commander deck, then plays it out tens of
thousands of times twice: once kept, once after taking the mulligan. It uses the deck and play rules from the mana
curve video (`../curve/curve.py`), so keep the two folders side by side.

```
python3 missingcolor.py hand                        # 3 Forests + 4 random cards
python3 missingcolor.py hand --lands U U U          # 3 Islands instead
python3 missingcolor.py hand --lands G G G G        # 4 Forests + 3 random cards
python3 missingcolor.py hand --cards on on off off  # 2 cards you can cast, 2 you can't
python3 missingcolor.py hand --cards rock           # one of the cards is a Signet
python3 missingcolor.py hand --cards growth         # ... or Rampant Growth
python3 missingcolor.py hand --cards 2G 3U 4GU      # name cards by mana value and pips
python3 missingcolor.py hand --duals 12             # your deck has 12 lands that make both colors
python3 missingcolor.py hand --split 2 1            # mostly green, blue splash
python3 missingcolor.py hand --already-mulled       # your free mulligan is used up
```

- `--lands`          your lands by color: `G` Forest, `U` Island, `GU` a land that makes both
- `--cards`          nonland cards you name: `on` (a random card you can cast with those lands), `off` (one you
                     can't), `rock`, `sol`, `growth`, `cultivate`, `draw2`, `engine`..., or a mana value with its
                     pips like `2G` or `4UU`. The rest are random nonland cards, never a rock or land search
- `--colors`         the deck's colors (default `GU`). Other colors work too, like `WB`
- `--duals`          lands in the deck that make every color (default 6)
- `--split`          weight of each color among basics and spells (default even)
- `--already-mulled` mulliganing goes to six cards
- `--deck-lands`, `--ramp`, `--draw`, `--avg`, `--commander`  as in the earlier folders

You get keep vs mulligan side by side: when your commander comes down, how often you have both colors by turns 3,
4 and 6, cards stuck in hand because of their color, and mana spent on spells by turns 4 to 12. The verdict uses
mana spent by turn 8, like the slow hand and five lands videos.

Rebuild the video's data and charts:

```
python3 check_same.py           # colors off: same games as curve.py, about 30 seconds
python3 run_experiments.py      # data/*.csv, about 10 minutes on 4 cores
pip install matplotlib
python3 make_charts.py          # charts/*.png
```

### Colored mana (`colorsim.py`)

This folder adds real colors to the sim, written so later videos can reuse it with three or five colors.

- Every land makes one color (a basic) or every color (duals, Command Tower). Default deck: 15 Forest,
  15 Island, 6 that make both.
- Every spell has colored pips. The spells split evenly between green and blue, 10% need both, and a quarter
  of the one-color spells costing 3 or more need two pips. Your commander needs one green and one blue.
- Ramp is green (Llanowar Elves, Rampant Growth, Cultivate), draw is blue (draw spells, Rhystic Study).
  Sol Ring and the other rocks cost generic mana. Sol Ring makes colorless; the other rocks make either color
  (Arcane Signet, Talismans).
- Land search takes a random basic of the color you're shortest on.
- Paying: pips are matched to your sources exactly, then generic costs use colorless mana first and your most
  plentiful color next, so the sim doesn't waste your only blue source.
- You play the land that lets you cast the most cards in hand.
- With no colors (every pip removed) it plays exactly the same games as `curve.py`. `check_same.py` checks that.
- Added after the video, for the web page: tapped lands and fetchlands (`color_deck(..., tapped=, fetches=)`).
  Tapped lands are duals first, then basics taking turns between colors; you play one on a turn it costs you
  nothing. Fetchlands come out of the basics and find a basic of the color you're shortest on. With colors off,
  these play the same games as `curve.py`'s tapped lands and fetchlands (`check_same.py` checks that too).
  The episode's numbers don't change: no deck in it has tapped lands or fetchlands.
- Added for the web page's second round: two-color duals (`color_deck(..., pairs=)`, `missingcolor.py hand --pairs`) and the
  curve shape video's casting rule with colors (`play(fit="best")`). Both off by default, so the video's numbers don't change.

### What this model assumes

- Same table rules as every earlier video: 99-card library, London mulligan, first mulligan free,
  everyone draws on turn 1.
- When you mulligan, the new seven follows the curve video's keep rule, which counts lands, not colors. So the
  mulligan side sometimes keeps a hand that's missing a color too, as many players would.
- The random cards in a test hand never include a rock, Rampant Growth or Cultivate, since any of those
  fixes the missing color by itself. The fixers chart tests them one at a time.
- Lands that make both colors enter untapped.
- We score mana spent on your commander and real spells, by turn 8.
- Goldfish: no opponents, no removal.
