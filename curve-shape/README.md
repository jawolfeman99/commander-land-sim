# What's the best curve shape?

Code, data and charts for our curve shape video. The first curve video (`../curve/`) only moved a deck's average
mana value. Here you set the whole curve: how many 1-drops, 2-drops, 3-drops and so on. Run everything from this
folder, and keep `../curve/` next to it.

```
python3 shape.py deck --curve 6 9 6 0 9 8 7 0                 # your 1, 2, 3, 4, 5, 6, 7 and 8+ drops
python3 shape.py deck --curve 6 9 6 0 9 8 7 0 --removed       # your commander gets removed once
python3 shape.py swap --curve 4 10 10 8 6 4 2 1               # which slot wants five more cards?
```

- `--curve`      eight numbers: spells that cost 1, 2, 3, 4, 5, 6, 7 and 8 or more. Leave out lands, ramp, card
                 draw and your commander. They have to add up to 99 minus lands, ramp and draw (45 by default).
- `--lands`, `--ramp`, `--draw`, `--commander`  as in the earlier folders (defaults 36, 8, 10 and 4)
- `--fit`        `best` (default) casts the combination of spells that uses the most mana each turn.
                 `biggest` is the earlier videos' rule: the biggest spell that fits.
- `--removed`    an opponent removes your commander once and you pay 2 more to recast it
- `--games`      number of games, default 20,000

Rebuild the video's data and charts:

```
python3 random_curves.py        # data/1: 2,400 random curves x 8,000 games, about 20 minutes on 4 cores
pip install numpy matplotlib
python3 find_best.py            # data/2: search for the best curves and play them, about 4 minutes
python3 run_experiments.py      # data/3 to 6: head-to-head tests, about 8 minutes
python3 make_charts.py          # charts/*.png
```

### How the search works

1. Play 600 random curves for each commander cost (3, 4, 5 and 6 mana).
2. Fit a smooth function that predicts the result from the number of cards in each slot. On curves it hasn't seen
   it misses mana by turn 8 by about 0.1.
3. Climb to the curve with the best prediction, then play that curve for 40,000 games. The numbers in the video are
   from those games, not from the prediction. Slow starts come out up to a few points above the limit we searched with.

The top is flat: many curves land within 0.1 or 0.2 mana of the best one, so don't read much into a single card.

### What this model assumes

- Same table rules as every earlier video: 99-card library, London mulligan, first mulligan free, everyone draws
  on turn 1. Commander as soon as you can afford it, ramp and draw engines first on turns 1 to 4. Land searches
  take a random basic. Games run 12 turns.
- Score: mana spent on your commander and spells. A 6-drop counts as six mana. It doesn't know that a cheap removal
  spell can be worth more than its cost, or that one 4-drop is better than another.
- `early_T` in the data counts each mana once for every turn since you spent it, so early plays score higher.
- A slow start is a game with no spell cast in turns 1 to 4 (your commander, ramp and draw don't count).
- Goldfish: no opponents, no colors.

`curve.py` got one new option for this video, `play(fit="best")`. It's off by default, so the earlier videos' numbers
don't change.
