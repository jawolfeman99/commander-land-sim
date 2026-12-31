# Should your commander draw cards or make mana?

Bonus video 9 in our "You asked, we answered" series. In every earlier video the commander was a blank card that only
cost mana. Here it makes extra mana every turn, draws extra cards every turn, or both. Code, data and charts are here.
Run everything from this folder, and keep `../curve/` and `../bonus-02-fast-mana/` next to it.

```
python3 cmdrvalue.py deck --draws 1                            # one extra card every turn
python3 cmdrvalue.py deck --makes 2 --commander 3 --ramp 4     # a 3-mana commander that makes two mana
python3 cmdrvalue.py deck --makes 1 --draws 1 --removed 2      # both, removed two turns after you cast it
python3 cmdrvalue.py deck --draws 1 --add ritual --cut-lands 1 # Dark Ritual in a land slot
```

You get your commander next to one that does nothing, and next to never casting a commander at all.

Rebuild the video's data and charts:

```
python3 run_experiments.py      # data/*.csv, about 20 minutes on 4 cores
pip install matplotlib
python3 make_charts.py          # charts/*.png
```

### What we found (36 lands, 8 ramp, 10 draw, 4-mana commander, 40,000 games each)

Mana spent on the spells in your 99. The commander's own cost is not counted here (it was in the earlier videos, and
that number is in the data too, as `spent_*`).

| every turn your commander gives you | turns 1-6 | turns 1-8 | turns 1-10 | only lands in hand, end of turn 8 |
| --- | --- | --- | --- | --- |
| nothing | 13.4 | 23.0 | 31.2 | 42% |
| 1 mana | 15.2 | 25.0 | 32.6 | 56% |
| 2 mana | 16.7 | 26.4 | 33.4 | 67% |
| 3 mana | 18.1 | 27.3 | 33.9 | 77% |
| 1 card | 14.9 | 27.8 | 41.0 | 19% |
| 2 cards | 15.7 | 30.8 | 47.3 | 6% |
| 1 mana and 1 card | 16.9 | 30.5 | 43.4 | 30% |
| a card whenever you cast a spell | 14.8 | 28.9 | 45.6 | 6% |
| (you never cast a commander) | 16.0 | 24.9 | 32.5 | 52% |

- Mana is ahead early, cards from about turn 8 on.
- Expensive decks want the mana: above an average mana value of about 3.5, two mana beats one card by turn 8. By turn
  10 the card is ahead again, even at 4.6.
- Is a ramp commander worth casting? Mana on spells by turn 8 against never casting it: a 3-mana commander that makes
  one mana is +0.7, 4 mana +0.1, 5 mana -0.8, 6 mana -1.6. Making two: +2.3, +1.5, +0.3, -0.7. Making three: +3.3,
  +2.5, +1.3, 0.0.
- Ramp under a commander that makes mana: 4 ramp cards beat 8 when it costs 3 or 4. At 5 or 6 there's little in it.
- 18 slots for ramp and draw, by turn 8: a two-mana commander does best with 2 to 4 ramp (27.4 with 4 ramp and 14
  draw, 26.4 with 8 and 10). A one-card commander does best with 10 to 14 ramp (28.3 with 12, 27.8 with 8). By turn 10
  that difference is gone, and 4 to 8 ramp is best.
- Four Dark Rituals instead of four lands, by turn 8: -0.6 with a commander that does nothing, between -0.3 and -0.2
  for anything from one to five extra mana, +0.6 with one extra card, +1.5 with two. With one card a turn they also
  beat four 2-mana rocks and four spells in those slots. If the commander is removed the turn you cast it, the lands
  are better again (-0.3).
- Commander removed two turns after you cast it: two mana leads one card by turn 8 (23.4 against 22.6), one card leads
  by turn 10 (36.5 against 32.0).

### Added to the shared sim

`../curve/curve.py` gets four `play()` options: `cmdr_mana`, `cmdr_draw`, `cmdr_cast_draw` and `removed_after`. They're
all 0 by default, and then every deck plays exactly as before, so the earlier folders' numbers still match their videos.

### What this model assumes

- Same table rules as every earlier video: 99-card library, London mulligan, first mulligan free, everyone draws on
  turn 1. Land searches take a random basic. Games run 12 turns.
- You cast your commander as soon as you can. Its mana and cards start the turn after, and come every turn.
- Real commanders are messier. Queen Marchesa draws only while you're the monarch, Helga's mana only casts big
  creatures, and Prosper's card has to be played by the end of your next turn.
- No opponents, no colors, and nothing to sink extra mana into. X spells and activated abilities would make a mana
  commander better than it looks here.
