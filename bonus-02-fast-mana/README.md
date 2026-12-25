# Are Moxes and rituals worth a land slot?

Bonus video 2 in our "You asked, we answered" series. A viewer asked on the land count video: Moxes and rituals make
more mana than they cost, so how do they compare with 2-mana rocks, and do they count as land slots? Code, data and
charts are here. Run everything from this folder, and keep `../curve/` next to it.

`fastmana.py` plays goldfish games of a 99-card Commander deck with fast mana in it and compares it with your deck
before the change.

```
python3 fastmana.py deck --add ritual chrome --cut-lands 2     # 2 lands out, Dark Ritual and Chrome Mox in
python3 fastmana.py deck --add ritual chrome                   # same cards, in spell slots
python3 fastmana.py deck --add mox --cut-lands 1 --removed     # someone removes your commander once
python3 fastmana.py hand --lands 2 --cards ritual              # keep or mulligan?
```

Cards for `--add` and `--cards`:

| name | card | in the sim |
| --- | --- | --- |
| `mox` | Mox Opal once it's on | 0 mana, makes 1 every turn, no drawback |
| `chrome` | Chrome Mox | exile the most expensive spell in your hand, played on turns 1-4 |
| `diamond` | Mox Diamond | discard a land you have to spare |
| `amber` | Mox Amber | makes mana only while your commander is out |
| `ritual` | Dark Ritual | 1 mana for 3, once |
| `song` | Seething Song | 3 mana for 5, once |
| `petal` | Lotus Petal | 0 mana for 1, once |
| `rock` | Arcane Signet | 2 mana, makes 1 every turn |

Rebuild the video's data and charts:

```
python3 run_experiments.py      # data/*.csv, about 10 minutes on 4 cores
pip install matplotlib
python3 make_charts.py          # charts/*.png
```

### What we found (36 lands, 8 ramp, 10 draw, 4-mana commander, 40,000 games each)

We put in up to four copies so the difference shows. In a real deck you run one of each.

| 4 lands cut for | commander by T2 | by T3 | by T4 | missed land drops, T1-6 | mana on spells, T1-10 |
| --- | --- | --- | --- | --- | --- |
| nothing (36 lands) | 8% | 48% | 94% | 0.60 | 35.2 |
| spells | 8% | 46% | 90% | 0.87 | +0.5 |
| 2-mana rocks | 8% | 60% | 94% | 0.89 | -0.7 |
| Moxes, no drawback | 19% | 65% | 95% | 0.86 | +0.3 |
| Chrome Mox | 19% | 65% | 95% | 0.86 | -2.0 |
| Dark Ritual | 35% | 65% | 95% | 0.86 | -0.8 |
| Seething Song | 10% | 63% | 94% | 0.87 | -1.0 |
| Lotus Petal | 13% | 64% | 94% | 0.87 | -1.1 |
| Mox Diamond | 15% | 58% | 90% | 1.17 | -1.1 |
| Mox Amber | 8% | 45% | 89% | 0.88 | -0.3 |

- For getting your commander out on time, a Mox with no drawback, Chrome Mox or a ritual replaces a land one for one.
  So does a 2-mana rock, just slower. Mox Diamond and Mox Amber don't.
- None of them help you hit land drops.
- Keep all 36 lands and swap the deck's three rocks instead: the no-drawback Mox beats the rock on every measure
  above. Dark Ritual is much faster (30% on turn 2 against 8%) and ends up level by turn 10 (35.1 against 35.2).
  Chrome Mox is fast but costs 1.1 mana of spells.
- One each of Chrome Mox, Mox Diamond, Mox Amber and an always-on Mox Opal is worth about two lands, not four:
  commander on turn 4 is 94% with 2 lands cut, 92% with 4.
- Your commander gets removed once: back out by turn 6 78% of the time with 36 lands, 80% with 4 Moxes, 76% with 4
  rocks, 75% with 4 rituals, 68% with 4 spells.
- Opening hands (mana on spells by turn 8, keep against a free mulligan): two lands plus a Mox +3.4, a rock +1.2,
  Chrome Mox +0.5, Dark Ritual -0.2. One land plus a Mox +2.5, Chrome Mox +0.3, a rock -2.6, Dark Ritual -3.7.
- A 6-mana commander (by turn 6, 4 lands cut): 81% before, 83% Moxes, 81% Chrome Mox, 86% rituals, 80% rocks,
  72% spells.

### Added to the shared sim

`../curve/curve.py` gets the fast mana kinds and four `play()` options: `chrome_until`, `diamond_spare`,
`ritual_policy` and `cmdr_removed`. A deck without fast mana plays exactly as before, so every earlier folder's
numbers still match their videos.

### What this model assumes

- Same table rules as every earlier video: 99-card library, London mulligan, first mulligan free, everyone draws on
  turn 1. Land searches take a random basic. Games run 12 turns.
- When you decide whether to keep, a Mox counts like a 2-mana rock and a ritual counts for nothing.
- Rituals are held for your commander. Once it's out, you cast one when all of its extra mana goes into spells.
- Chrome Mox exiles your most expensive spell. Exiling the cheapest one instead saves about 0.8 mana by turn 10 (with
  four of them), and it's still the most expensive Mox to play.
- No colors, no opponents, no combos. A deck that wins on turn 4 cares about speed more than this one does.
