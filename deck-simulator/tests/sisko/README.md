# Captain Benjamin Sisko: goldfishing one real deck

The other folders play a deck built from card types: lands, ramp, draw and a spell curve. This folder plays one
real 100-card list, card by card: a Bracket 3 (Clash) Sisko deck built around dilemmas, Officer tokens and
landfall. Run everything from this folder.

`sisko.py` plays `decklist.txt` tens of thousands of times against three goldfish opponents at 40 life (no blockers,
no removal) and tells you how often you kill all three, and by when. It uses the same table rules as every
video, the mulligan rule included, from `../../../curve/curve.py` (the project's `curve` folder), so keep the folders where they are.

```
python3 sisko.py deck                                               # the list in decklist.txt
python3 sisko.py deck --swap "Suture Priest=Warleader's Call" --compare
python3 sisko.py deck --swap "Purphoros, God of the Forge=" --compare   # what is one card worth?
python3 sisko.py deck --log --games 1 --seed 7                      # watch one game turn by turn
python3 sisko.py cards                                              # how the sim plays each card
```

- `--swap "Out=In"`  replace a card (repeatable). Leave `In` empty to replace it with a blank card
- `--compare`         play the list with and without your swaps, on the same shuffles
- `--hold-interaction` never cast modal removal (Untimely Malfunction, Witherbloom Charm...) just to face a dilemma
- `--sisko-first`     cast Sisko before 2-mana ramp on turn 2
- `--list FILE`       another Moxfield export (set codes are fine)

`python3 other_sims.py` plays this list whole (next to a typical deck, with more and fewer lands, and with a few cards
changed) and runs it through every other folder's sim (land count, two-land hands, ramp, card draw, curve, slow hands,
Sol Ring, tapped lands, five lands, a turn-3 commander, deck thinning, color fixing), with this deck's numbers. It
counts the deck by hand-checked lists of cards; `../../analyze.py` does the same for any decklist, sorting the cards
automatically.

To swap in a card that isn't in `cards.json` yet, run `python3 fetch_cards.py --name "Card Name"` (needs internet)
and give it a rule in `sisko.py`: a card the sim has no rule for is cast and then does nothing.

Rebuild the data:

```
python3 run_experiments.py      # data/1_baseline.csv, 2_card_value.csv, 3_swaps.csv
python3 other_sims.py           # data/other_sims.csv
```

## What the data says (December 14, 2026 list)

All numbers are from `data/`, 20,000 games per run (10,000 for card values), same shuffles throughout.

**The list:** kills all three opponents by turn 7 in 14% of games, by turn 8 in 46%, by turn 9 in 75% and by turn 10
in 90%. The average winning turn is 8.5. That's a bit more optimistic than the 30 hand-played games in the chat
(18 wins, about 60%, around turn 8.4). The sim never misplays, but it also never plans ahead.

**Damage cards decide the game.** One of Purphoros, Impact Tremors, Molten Gatekeeper, Arabella, Shared Animosity
or Garak is out by turn 6 in 57% of games. Those games win by turn 8 58% of the time; the rest win 30% of the time.

**The most valuable cards** (win by turn 8 lost when the card is replaced by a blank): Arabella −5.5, Warren
Warleader −5.4, Shared Animosity −5.1, Gala Greeters −4.8, Purphoros −4.7, Black Market Connections −4.5, Sol Ring
−4.3, Kirk −4.1, Lita −3.8.

**The least valuable in a goldfish game** (within ±0.3, which is noise): Propaganda, Kaya, Shuttlecraft Galileo,
The Caretaker, Ghostly Prison, Warp Speed, Farewell, Tetsuko, Authority of the Consuls, Seven of Nine. Counterspell,
Swords and Heroic Intervention show 0 because goldfish opponents give them nothing to do. They earn their slots
against real opponents, and so do the pillowfort cards.

**Every land is worth about 2 points.** Going to 35 lands costs about 2 points of turn-8 wins whatever you add, and a
37th land (for Suture Priest) gains 1. The mana-only sims in the other folders say 35 lands is free. This deck's
landfall cards are why the land matters more here.

**Best swaps tested** (change in wins by turn 8):

| Swap | Win by T8 |
|---|---|
| Suture Priest and Ghostly Prison → Warleader's Call and Slash, Reptile Rampager | +8.9 |
| Ghostly Prison → Slash, Reptile Rampager | +6.2 |
| Suture Priest → Slash, Reptile Rampager | +5.6 |
| Ghostly Prison → Warleader's Call | +3.8 |
| Suture Priest → Warleader's Call | +2.9 |
| Mountain → Slash (35 lands) | +3.8 |
| Any draw card (Kindred Discovery, Skullclamp, Mentor of the Meek, Etherwrought Page) | −2.0 to +0.9 |

**How you play it:** casting the modal instants just for a dilemma, once Sisko or Garak is out, is worth 3.4 points
over holding them. On turn 2, a 2-mana rock before Sisko beats Sisko first by 1.8 points, even though Sisko then comes
down half a turn later.

**The other folders, with this deck's numbers** (`data/other_sims.csv`): your 7 tapped lands cost 0.3 mana over 6
turns. The three Capenna lands don't thin the deck enough to matter. Keep a 1-land Sol Ring hand, a 2-land hand with
a rock, and a 3-land hand with nothing before turn 4. Mulligan a 5-land hand (19.8 vs 22.0 mana spent by turn 8). On
average Sisko's 7-mana, five-color ability is first payable around turn 7 (27% by turn 5, 52% by turn 6). With a 2-mana
commander and this deck's cheap spells, half your ramp would actually spend a little more mana by turn 8 (25.2 vs
23.7): the extra spells give the mana somewhere to go. Ramp here is for speed and colors, not size. The lands fix
five colors well: if every one of them made every color, you'd spend only 0.4 more mana by turn 8 (22.5 vs 22.1), and
you can make all five colors by turn 4 in 92% of games.

## What this model assumes

- Three goldfish opponents at 40 life. They never block, remove anything or attack you. A win means all three are
  dead. Combat damage is spread so that all three die as soon as possible.
- Same table rules as every video: London mulligan, first mulligan free, everyone draws on turn 1, and the curve
  video's keep rule (lands, ramp and a cheap draw card are what it counts).
- Colors are real: every land, rock and dork makes the colors it makes. Exotic Orchard and S.H.I.E.L.D. Spy Satellite
  (Fellwar Stone) make any color. Secluded Courtyard names Officer. Shocks always pay 2 life.
- Dilemmas are counted the way the chat checked them: one per mode choice, on your own turn only. Sisko's end step
  makes one Officer per dilemma that turn, even ones from before he came down.
- Cards held because they do nothing in a goldfish game: Counterspell, Swords to Plowshares, Heroic Intervention,
  Farewell. Modal instants you can cast on your own creature (Untimely Malfunction, Collective Resistance, Final
  Showdown, Reverse the Polarity, Witherbloom Charm) are cast in the second main phase for a dilemma, when Sisko,
  Garak, Seven of Nine or the Caretaker is out. `--hold-interaction` turns that off.
- Choices the sim makes for you:
  - Black Market Connections: all three modes while your life is above 12.
  - Kirk: a token. Warren Warleader: a Rabbit, or +1/+1 with 4 or more attackers.
  - Pip-Boy: untap two lands. Kaya: −2 (double tokens) once you've faced 3 dilemmas, else +1.
  - Marath: X=1 at a time for 1/1s. Picard taps seven Officers that didn't attack for the Enterprise.
  - Sisko's ability whenever you have the 7 mana and 2 Officers. Akroma's Will when it makes the attack lethal,
    or for 12+ damage from turn 7. Exsanguinate when it kills everyone left, or for 8+.
  - Jeska's Will assumes each opponent holds 3 cards. The Caretaker's free card is a 3-power creature 45% of the
    time, otherwise a noncreature spell that does nothing for you.
- Life gain and life totals other than the life Black Market Connections spends are ignored. Sisko is never
  removed, so there's no commander tax.

This is still a model of a pilot. It plays the same way every game and doesn't plan a turn ahead. Use it to
compare lists on the same shuffles, more than for the exact win rate.
