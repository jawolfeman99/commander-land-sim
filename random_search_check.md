# Random land search: a check of videos 4-8 and bonus video 1

The ramp folder's [random_search_check.md](ramp/random_search_check.md) found that the published sims had
Rampant Growth and Cultivate take the *next* land down in the library. A real search takes any basic and
then you shuffle. Taking the next land also removes it as a future draw, so decks with land ramp drew a
spell in its place more often than they really would.

`five-lands/` and `bonus-04-deck-thinning/` already search at random. This check adds an opt-in
`--random-search` to the rest and reruns them:

| Folder | Video |
|---|---|
| `card-draw/` | 4: card draw |
| `curve/` | 5: mana curve |
| `slow-hand/` | 6: slow hand |
| `solring/` | 7: Sol Ring |
| `tapped/` | 8: tapped lands |
| `bonus-01-turn3-commander/` | bonus 1: turn 3 commander |

It is off by default. With it off, every published `data/*.csv` in those six folders, plus `five-lands/`
and `bonus-04-deck-thinning/`, comes out byte-identical. Same shuffles in both runs (the search has its
own random stream), 40,000 games per deck, so the gaps below come from the search alone.

    cd card-draw            # or curve, slow-hand, solring, tapped, bonus-01-turn3-commander
    python3 run_experiments.py --random-search --out data_random_search

One fix came with it: `tapped/`'s "smart" land choice plays the turn both ways and rewinds. The rewind
assumed nothing inside a turn is random. With a random search it is, so `curve.py` now saves and restores
the search's random state too, and the look ahead stays exact.

## Verdict

Every deck with land ramp (the typical 8 ramp has 2 Rampant Growths and a Cultivate) loses about
**0.9 mana on spells by turn 12** and up to 0.3 by turn 8. Early turns barely move (by turn 6 the tapped-lands
decks gain about 0.14). Most of the videos compare decks that all carry the same ramp, so the shift hits both
sides and the conclusions hold. Three places do move:

1. **Curve, lands per average mana value (video 5).** The best land count by turn 8 drops by 1-3 lands
   for curves from 2.8 to 4.2. Near-best ranges (within 0.25 mana of the top) move down by about one land
   at the top end: average 3.6 goes from 37-44 to 36-43, average 3.0 from 34-40 to 34-38. By turn 12 the
   best count mostly holds, but the near-best ranges lose a land or two at the top (average 3.6: 31-36 to
   31-34; average 4.0: 34-38 to 32-36). The top is flat, so the single "best" number is
   noisy, but the direction is the same everywhere: slightly fewer lands.
2. **Slow hand, keep vs mulligan (video 6).** Every gap moves toward *keep*, by 0.2-0.5 mana by turn 8.
   The cold-open hand (3 lands + four 4+ drops, free mulligan) goes from mulligan by 0.50 to mulligan by
   0.27. One verdict flips: average 3.8 with the free mulligan used goes from -0.24 (mulligan) to +0.01, a
   tie. The rule of thumb holds, with a smaller margin.
3. **Bonus 1, land drops.** At 36 lands the fifth land by turn 5 comes 80% of the time (published: 78%),
   and five mana on turn 5 87% (86%). "80% takes 37 lands with lands alone, or 33 lands plus 8 ramp"
   becomes **36 lands alone, or 32 lands plus 8 ramp**.

Unchanged at the precision that matters:

- **Card draw (video 4).** Best draw count by turn 12 is still 21 (near-best 21-24); by turn 8, still 7
  (3-14). Draw kinds keep their order. In the ramp-vs-draw grid the near-best ramp by turn 8 narrows from
  2-10 to 2-8; turns 10 and 12 are unchanged.
- **Sol Ring (video 7).** 1 land + Sol Ring: keep by 5.21, unchanged. No verdict flips. The 1-land,
  no-Sol hands get a bit less bad (up to 0.6), and are still mulligans.
- **Tapped lands (video 8).** The cost of each tapped land is the same: 0 to 20 tapped costs 1.89 mana by
  turn 6 published, 1.92 now. In "cut lands instead" (all untapped), the best turn 12 total moves from
  31 lands to 29, but 28-33 are within about 0.5 of each other in both runs.
- **Bonus 1, turn 3 commander.** Typical deck, 5-drop: 12% / 52% / 87% by turns 3/4/5 becomes
  12% / 53% / 88%. 24 ramp: 25% / 91% becomes 25% / 92%. The dork and hunt builds have no land ramp, so
  they're identical. Mana by turn 10, typical: 36.4 becomes 36.0. More of the typical ramp now costs more:
  24 ramp ends turn 10 at 27.1 (published 29.3).

## Main numbers

| Number | Published | Random land search |
|---|---|---|
| Card draw: typical deck, mana on spells by T8 | 27.02 | 26.96 |
| Card draw: typical deck, mana on spells by T12 | 42.90 | 41.98 |
| Card draw: best draw count by T12 | 21 | 21 |
| Card draw: 10 engines, by T12 | 47.77 | 47.05 |
| Curve: average 3.2, by T8 / T12 | 27.05 / 43.21 | 27.01 / 42.31 |
| Curve: average 4.2, by T8 / T12 | 28.31 / 52.23 | 28.57 / 51.82 |
| Curve: best lands by T8, average 3.6 | 41 (near-best 37-44) | 38 (36-43) |
| Slow hand: cold open, keep minus mulligan by T8 | -0.50 | -0.27 |
| Slow hand: cold open, free mulligan used | +1.56 | +1.94 |
| Slow hand: average 3.8, free mulligan used | -0.24 | +0.01 |
| Sol Ring: 1 land + Sol Ring, keep minus mulligan | +5.21 | +5.21 |
| Sol Ring: 1 land + 2-mana rock | -2.92 | -2.73 |
| Tapped: 0 tapped, by T6 / T12 | 17.18 / 42.90 | 17.32 / 41.98 |
| Tapped: 10 tapped, by T6 / T12 | 16.47 / 42.36 | 16.60 / 41.58 |
| Bonus 1: typical 5-drop by T3 / T4 / T5 | 11.7% / 52.1% / 87.5% | 11.7% / 53.3% / 88.5% |
| Bonus 1: 36 lands, 5th land by T5 | 78.3% | 80.1% |
| Bonus 1: 36 lands, 5 mana on T5 | 85.6% | 86.7% |
| Bonus 1: 24 ramp, mana on spells by T10 | 29.32 | 27.10 |

Every value is in each folder's `data_random_search/`, next to the published `data/`.
