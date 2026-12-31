# Lands in 2 to 5 colors: the 1-mana card check

In some of the video's decks, one or two of the 1-mana spells were given two
colored pips. No Magic card costs 1 and needs two pips, and when the sim cast
one it tapped nearly all of your mana for it. So those decks came out slightly
worse than they should have.

`cap_pips` in `fixing.py` gives such a card one pip. It is off by default, so
`data/` still holds the numbers the video used. Same shuffles in both runs,
40,000 games per deck.

    python3 run_experiments.py --cap-pips --out data_cap_pips --only 1_lands_by_colors.csv
    python3 run_experiments.py --cap-pips --out data_cap_pips --only 7_ur_dragon.csv
    python3 compare_cap_pips.py

## Verdict

- **No advice in the video changes, and no number in the narration or the
  description changes.**
- 58 of the 305 decks had such a card: 16 in the land count test and 42 of the
  Ur-Dragon decks. The decks behind duals, any-color lands, pips, tapped duals,
  the budget segment and rocks had none, so those numbers stand. The rerun
  gives exactly the published numbers for every deck without such a card.
- The fix adds at most 0.22 mana on spells by turn 8 and 0.8 points to the
  Ur-Dragon's odds by turn 7.
- One label on a chart moves by a point: basics with 24 ramp has the Ur-Dragon
  out by turn 7 in 67% of games (chart: 66%). The narration says two thirds.
- The best land counts stay 38 / 39 / 39 / 39 / 41 for one to five colors.

One line was loose before the fix too: the video says the best land count
"moves by a land or two at most". In five colors the best is 41, three more than
in one color. Going from 38 to 41 is worth 0.2 mana with the fix (0.04 without),
next to a color tax of 5.7, so "36 to 38 lands" still holds.

For new work, use `cap_pips=True`.

## Decks and numbers

| File | Decks | Decks with a bad card |
|---|---|---|
| 1_lands_by_colors.csv | 50 | 16 |
| 2_duals.csv | 52 | 0 |
| 3_towers.csv | 28 | 0 |
| 4_pips.csv | 44 | 0 |
| 5_tapped_duals.csv | 52 | 0 |
| 6_rocks_for_lands.csv | 25 | 0 |
| 7_ur_dragon.csv | 54 | 42 |

| Number in the video or its charts | Published | Corrected |
|---|---|---|
| 1 color, 36 lands: mana on spells T1-8 | 27.4 | 27.4 |
| 1 color, 36 lands: commander by T5 | 89% | 89% |
| 1 color, 36 lands: every color by T3 | 100% | 100% |
| 2 colors, 36 lands: mana on spells T1-8 | 26.6 | 26.6 |
| 2 colors, 36 lands: commander by T5 | 86% | 86% |
| 2 colors, 36 lands: every color by T3 | 93% | 93% |
| 3 colors, 36 lands: mana on spells T1-8 | 25.2 | 25.2 |
| 3 colors, 36 lands: commander by T5 | 77% | 77% |
| 3 colors, 36 lands: every color by T3 | 74% | 74% |
| 4 colors, 36 lands: mana on spells T1-8 | 23.5 | 23.5 |
| 4 colors, 36 lands: commander by T5 | 60% | 60% |
| 4 colors, 36 lands: every color by T3 | 44% | 44% |
| 5 colors, 36 lands: mana on spells T1-8 | 21.7 | 21.7 |
| 5 colors, 36 lands: commander by T5 | 38% | 38% |
| 5 colors, 36 lands: every color by T3 | 37% | 37% |
| 1 color: best land count (gold dot) | 38 | 38 |
| 1 color: best count vs 36 lands | +0.07 | +0.07 |
| 1 color: best minus worst, 33 to 42 lands | 0.56 | 0.56 |
| 2 colors: best land count (gold dot) | 39 | 39 |
| 2 colors: best count vs 36 lands | +0.16 | +0.16 |
| 2 colors: best minus worst, 33 to 42 lands | 0.53 | 0.38 * |
| 3 colors: best land count (gold dot) | 39 | 39 |
| 3 colors: best count vs 36 lands | +0.24 | +0.24 |
| 3 colors: best minus worst, 33 to 42 lands | 0.54 | 0.46 * |
| 4 colors: best land count (gold dot) | 39 | 39 |
| 4 colors: best count vs 36 lands | +0.36 | +0.36 |
| 4 colors: best minus worst, 33 to 42 lands | 0.81 | 0.74 * |
| 5 colors: best land count (gold dot) | 41 | 41 |
| 5 colors: best count vs 36 lands | +0.26 | +0.43 * |
| 5 colors: best minus worst, 33 to 42 lands | 0.57 | 0.70 * |
| 5 colors, 36 to 39 lands | +0.24 | +0.24 |
| Ur-Dragon, basics, 8 ramp: out by T7 | 14% | 14% |
| Ur-Dragon, basics, 10 ramp: out by T7 | 21% | 21% |
| Ur-Dragon, basics, 12 ramp: out by T7 | 27% | 27% |
| Ur-Dragon, basics, 14 ramp: out by T7 | 34% | 35% * |
| Ur-Dragon, basics, 16 ramp: out by T7 | 40% | 40% |
| Ur-Dragon, basics, 18 ramp: out by T7 | 48% | 48% |
| Ur-Dragon, basics, 20 ramp: out by T7 | 54% | 55% * |
| Ur-Dragon, basics, 22 ramp: out by T7 | 60% | 61% * |
| Ur-Dragon, basics, 24 ramp: out by T7 | 66% | 67% * |
| Ur-Dragon, some fixing, 8 ramp: out by T7 | 17% | 17% |
| Ur-Dragon, some fixing, 10 ramp: out by T7 | 23% | 23% |
| Ur-Dragon, some fixing, 12 ramp: out by T7 | 29% | 29% |
| Ur-Dragon, some fixing, 14 ramp: out by T7 | 36% | 37% * |
| Ur-Dragon, some fixing, 16 ramp: out by T7 | 43% | 44% * |
| Ur-Dragon, some fixing, 18 ramp: out by T7 | 51% | 51% |
| Ur-Dragon, some fixing, 20 ramp: out by T7 | 57% | 58% * |
| Ur-Dragon, some fixing, 22 ramp: out by T7 | 64% | 64% |
| Ur-Dragon, some fixing, 24 ramp: out by T7 | 70% | 70% |
| Ur-Dragon, lots of fixing, 8 ramp: out by T7 | 18% | 18% |
| Ur-Dragon, lots of fixing, 10 ramp: out by T7 | 25% | 25% |
| Ur-Dragon, lots of fixing, 12 ramp: out by T7 | 30% | 31% * |
| Ur-Dragon, lots of fixing, 14 ramp: out by T7 | 38% | 38% |
| Ur-Dragon, lots of fixing, 16 ramp: out by T7 | 45% | 45% |
| Ur-Dragon, lots of fixing, 18 ramp: out by T7 | 53% | 53% |
| Ur-Dragon, lots of fixing, 20 ramp: out by T7 | 59% | 60% * |
| Ur-Dragon, lots of fixing, 22 ramp: out by T7 | 66% | 66% |
| Ur-Dragon, lots of fixing, 24 ramp: out by T7 | 72% | 72% |
| Ur-Dragon, basics, 18 ramp, 38 lands: out by T7 | 52% | 52% |
| Ur-Dragon, basics, 18 ramp: mana on spells T1-8 | 24.5 | 24.6 * |
| Ur-Dragon, lots of fixing, 18 ramp: mana on spells T1-8 | 26.8 | 26.9 * |
| Ur-Dragon, 18 ramp: lots of fixing vs basics | +2.26 | +2.25 * |

`*` = differs at the precision shown.

Largest change in any deck, per measure (corrected minus published):

- 1_lands_by_colors.csv spent_t1_t6: +0.1321 (3 colors, 41 lands)
- 1_lands_by_colors.csv spent_t1_t8: +0.1635 (5 colors, 41 lands)
- 1_lands_by_colors.csv spent_t1_t10: +0.1868 (5 colors, 42 lands)
- 1_lands_by_colors.csv cmdr_turn: -0.0110 (5 colors, 42 lands)
- 1_lands_by_colors.csv cmdr_by_t7: +0.0021 (5 colors, 41 lands)
- 7_ur_dragon.csv spent_t1_t6: +0.1591 (9-drop, some fixing, 14 ramp, 38 lands)
- 7_ur_dragon.csv spent_t1_t8: +0.2187 (9-drop, some fixing, 14 ramp, 36 lands)
- 7_ur_dragon.csv spent_t1_t10: +0.2371 (9-drop, budget fixing, 14 ramp, 36 lands)
- 7_ur_dragon.csv cmdr_turn: -0.0399 (9-drop, lots fixing, 14 ramp, 36 lands)
- 7_ur_dragon.csv cmdr_by_t7: +0.0082 (9-drop, lots fixing, 16 ramp, 36 lands)
