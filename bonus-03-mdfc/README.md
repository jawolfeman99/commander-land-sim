# Do MDFCs count as a land?

Bonus video 3 in our "You asked, we answered" series. A viewer asked on the land count video: modal double-faced
cards with a spell on the front and a land on the back (Turntimber Symbiosis, Bala Ged Recovery, Shatterskull
Smashing, Fell the Profane), do they count as a land? Our land count sim didn't have them. Code, data and charts are
here. Run everything from this folder, and keep `../curve/` next to it.

`mdfc.py` plays goldfish games of a 99-card Commander deck with some MDFCs in it, and compares it with the same deck
where each MDFC is a basic, or a plain spell.

```
python3 mdfc.py deck --lands 32 --mdfcs 4 --compare            # 4 basics swapped for MDFCs
python3 mdfc.py deck --lands 32 --mdfcs 4 --untapped --compare # the pay-3-life kind
python3 mdfc.py deck --lands 36 --mdfcs 4                      # 4 spells swapped for MDFCs instead
```

- `--lands`        real lands (default 36). MDFCs come on top and take spell slots.
- `--mdfcs`        how many MDFCs
- `--mv`           mana value of the spell side (default 3)
- `--untapped`     the land side can come in untapped (the Zendikar Rising mythics, paying 3 life)
- `--land-until`   play MDFCs as lands until you have this many lands (default 6)
- `--keep-as-spell` don't count MDFCs as lands when you decide whether to keep a hand
- `--ramp`, `--draw`, `--commander`   ramp and draw in the earlier videos' typical mix, commander's mana value

Rebuild the video's data and charts:

```
python3 run_experiments.py      # data/*.csv, about 4 minutes on 4 cores
pip install matplotlib
python3 make_charts.py          # charts/*.png
```

### What we found (8 ramp, 10 draw, 4-mana commander, 40,000 games each)

- Land drops: swapping 10 of 36 basics for MDFCs adds 0.05 missed land drops in turns 1-6 (0.60 to 0.65).
  Cutting those 10 basics for spells adds 0.8 (to 1.41). For land drops an MDFC is about nine tenths of a land.
- Commander on turn 4 (94% with 36 basics): untapped MDFCs cost nothing (94% with 10). Tapped ones cost what a
  tapped land costs: 92% with 4, 88% with 10 (4 and 10 plain tapped lands: 92% and 88%).
  Cutting 10 basics: 81%.
- Play a tapped MDFC as your land on a turn you weren't going to use the mana, and keep the basic. With 10 tapped
  MDFCs that's 88% on turn 4. Always playing the basic first: 82%.
- The payoff: mana on spells, turns 1-10, against 36 basics: 10 untapped MDFCs +1.7, 10 tapped +0.9. The best plain
  land count (33) only gets +0.5, and cutting 10 basics is -0.5. By turn 12: +2.9 and +2.1.
- Count them as lands. 4 tapped MDFCs on top of 36 basics play like 40 lands (0.41 missed drops, 34.7 mana by
  turn 10). Swapped for 4 basics: 0.62 and 35.6.
- Play them as lands until you have 5 or 6 lands, then they're spells. Never casting the spell side throws the
  gain away (10 tapped: -0.6 mana by turn 10, 10 untapped: about 0).
- The size of the spell side doesn't change how good it is as a land (missed drops 0.62-0.63 for spell sides of
  1 to 7 mana).
- Mulligans (in `data/6_play.csv`): counting tapped MDFCs as spells when you keep gets your commander out a little
  more often (4: 92% to 93%, 10: 88% to 90%) but costs mulligans and mana later (10: 0.36 to 0.83 mulligans,
  -0.6 mana by turn 10). We count them as lands.

### Added to the shared sim

`../curve/curve.py` gets MDFCs: `build_deck(..., mdfcs=N, mdfc_mv=3, mdfc_tapped=True)` and two options in `play()`:
`mdfc_land_until` and `mdfc_smart`. A deck without MDFCs plays exactly as before, so every earlier folder's numbers
still match their videos.

### What this model assumes

- Same table rules as every earlier video: 99-card library, London mulligan, first mulligan free,
  everyone draws on turn 1. Land searches take a random basic.
- Same play rules as `../curve/`. With no other land to play, an MDFC becomes your land while you have fewer than
  6 lands. You only cast one as a spell once your lands out plus the lands in your hand reach 6. A tapped MDFC can
  also be your land on a turn the tapped land costs you no mana, keeping a basic in hand.
- The spell side is a plain spell of its mana value. No colors, no life (the untapped kind costs 3 life).
- Goldfish: no opponents, no removal.
