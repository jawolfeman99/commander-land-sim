# Check your own deck

The other folders answer one question each with a made-up typical deck. This one reads *your* deck list,
sorts every card into the kinds the sim knows, and plays it out next to the typical deck.

```
python3 deckcheck.py mydeck.txt
python3 deckcheck.py mydeck.txt --sweep              # also try 3 fewer to 3 more lands
python3 deckcheck.py mydeck.txt --sort-only          # just show how the cards were sorted
```

The deck list is the plain text export from Moxfield, Archidekt and most deck sites:

```
1 Captain Benjamin Sisko (TRK) 6

1 Sol Ring (TRC) 499
1 Arcane Signet
...
```

The commander is a first block of one or two cards followed by a blank line (how Moxfield exports), or
anything under a `Commander` heading. Lines under `Sideboard` or `Maybeboard` are skipped. Set codes and
collector numbers are optional, but they let it find cards printed under another name (a Secret Lair or
Universes Within printing, say).

Card types, costs and rules text come from [Scryfall](https://scryfall.com). The first run looks each card up
and saves it in `card_cache.json` here, so later runs are instant and work with `--offline`.

## How cards are sorted

The sim only knows these kinds, so every card becomes one of them:

| Kind | What the sim does with it | Sorted here when the card... |
|---|---|---|
| `land`, `tapland`, `fetch` | one land drop a turn; tapped ones give no mana that turn | is a land; `tapland` if it always enters tapped |
| `sol` | costs 1, taps for 2 | is Sol Ring (or a 1-mana rock that taps for two) |
| `rock` | costs 2, taps for 1 right away | is an artifact, not a creature, that taps for mana and costs 3 or less |
| `dork` | costs 1, taps for 1 from next turn | is a creature that taps for mana and costs 2 or less |
| `growth` | costs 2, puts a land from your library onto the battlefield tapped | is a 1-2 mana spell that does that |
| `cultivate` | costs 3, one land onto the battlefield, one into your hand | is a 3-4 mana land search spell |
| `cantrip`, `draw2`, `draw3` | draw one / two / three | is an instant or sorcery that says so |
| `engine` | costs 3, an extra card every turn from next turn | is an artifact or enchantment that keeps drawing |
| `value` | a 2-mana creature that draws a card | is a creature costing 3 or less that draws |
| `spell N` | cast with spare mana, biggest first | anything else, at its mana value (X counts as 2) |

Every card that doesn't fit its kind exactly is shown with a note (a 3-mana rock counted as a 2-mana rock,
say). Cards counted as plain spells whose text mentions mana, Treasure, drawing or searching are listed
separately, because the rules can't tell how often they really help. Look over both lists, then fix any card
yourself:

```
python3 deckcheck.py mydeck.txt --as "Welcoming Vampire=value" --as "Exsanguinate=spell 6"
python3 deckcheck.py mydeck.txt --overrides fixes.txt   # one Name=kind per line
```

## What you get

When your commander comes down, how often you cast nothing in turns 1-4, how often you're stuck on two
lands, mana spent on spells by turns 6, 8, 10 and 12, mana left unused, and how often your hand is empty by
turn 8, for your deck and the typical deck (36 lands, 8 ramp, 10 draw), with the same shuffles. `--sweep`
adds the same numbers for 3 fewer to 3 more lands, swapping spells of your most common cost.

## What the model assumes

- The mana curve video's engine (`../curve/curve.py`), so keep the folders side by side: London mulligan,
  first mulligan free, everyone draws on turn 1, 12 turns. Commander as soon as you can afford it, ramp and
  draw engines first on turns 1-4, then the biggest spell that fits. Land searches take a random basic.
- Goldfish: no opponents, no colors, no combat. Removal and counterspells count as spells you cast on
  your own turn. Tokens, Treasure, landfall and your commander's abilities aren't modeled, so a deck built
  around them plays better than its numbers here. Mana it leaves unused might really go to an activated
  ability.
