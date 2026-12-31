# How many lands do you need in three colors? (And five?)

Code, data and charts for our lands-in-2-to-5-colors video. Run everything from this folder.

`fixing.py` plays whole Commander goldfish games with a deck in one to five colors and the mana base you describe:
basics, lands that make every color, untapped duals and tapped duals. It uses the deck and play rules from the mana
curve video (`../curve/curve.py`) and the colored mana from the missing color video
(`../missing-color/colorsim.py`), so keep the three folders side by side.

```
python3 fixing.py deck --colors GUR                        # 3 colors: basics + 1 Command Tower
python3 fixing.py deck --colors GUR --duals 12             # 12 untapped duals in place of basics
python3 fixing.py deck --colors GUR --tapped-duals 6       # 6 tapped duals (Guildgates)
python3 fixing.py deck --colors GUR --rocks-for-lands 4    # cut 4 basics for 4 Arcane Signets
python3 fixing.py deck --colors WUBRG --tower 8 --duals 10 # 8 lands that make every color
python3 fixing.py deck --colors GU --pips CCC              # lots of triple pips
python3 fixing.py deck --colors WUBRG --commander 9 --ramp 18   # The Ur-Dragon
```

- `--colors`         your colors, like `GU`, `GUR`, `WUBRG`
- `--lands`          lands in the deck (default 36)
- `--tower`          lands that make every color, untapped: Command Tower, Exotic Orchard, City of Brass (default 1)
- `--duals`          untapped lands that make two of your colors: shocklands, painlands, check lands
- `--tapped-duals`   lands that make two of your colors and enter tapped: Guildgates, gain lands
- `--rocks-for-lands` cut that many basics for that many more 2-mana rocks that make any of your colors
- `--pips`           `single` (every one-color spell needs one pip), `normal` (a quarter of those costing 3+
                     need two, like `3GG`), `CC` (half of those costing 2+ need two), `CCC` (half of the 2-drops
                     need two, half of those costing 3+ need three)
- `--ramp`, `--draw`, `--avg`, `--commander`  as in the earlier folders. The commander needs one pip of each color.

You get: when your commander comes down, how often you have every color by turn 3 and 5, whether you could cast a
1G spell (Rampant Growth) on turn 2, cards stuck in hand because of their color, and mana spent on spells by
turns 6, 8 and 10.

Rebuild the video's data and charts:

```
python3 ../missing-color/check_same.py   # colorsim with colors off: same games as curve.py
python3 run_experiments.py               # data/*.csv, 305 decks x 40,000 games, about 45 minutes on 4 cores
pip install matplotlib
python3 make_charts.py                   # charts/*.png
```

Checked after the video: some decks held a 1-mana card with two colored pips, which can't exist. Fixing that changes
none of the video's advice. See `one_mana_card_check.md`.

### What this model assumes

- Same table rules as every earlier video: 99-card library, London mulligan, first mulligan free,
  everyone draws on turn 1. The keep rule counts lands, not colors. Games run 12 turns.
- Basics are split evenly between your colors, topping up the colors that duals cover least.
- Duals spread over your color pairs so every color gets the same share (in five colors: WU, BR, WG, UB, RG, ...).
- 10% of spells need two of your colors (a random pair). The rest need one, spread evenly.
- Ramp is green (Llanowar Elves, Rampant Growth, Cultivate), draw is blue. Sol Ring makes colorless mana, the other
  rocks make any of your colors (Arcane Signet). Land search takes a basic of the color you're shortest on.
  That's generous to rocks and land search in four and five colors: Signets and Talismans make only two.
- Lands that make every color and untapped duals have no drawback here: no life paid, no conditions.
  Tapped duals are played on a turn when entering tapped costs no mana, as in the tapped lands video.
- No triomes, fetchlands or MDFCs in this video.
- Goldfish: no opponents, no removal. Score: mana spent on your commander and real spells.

`colorsim.py` (in `../missing-color/`) got one addition for this video: each game also records your untapped mana
after your land drop, so we can ask "could you cast a 1G spell on turn 2?". It doesn't change any game, and
`check_same.py` still passes.
