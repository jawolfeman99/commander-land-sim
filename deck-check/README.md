# Check your own deck

The other folders answer one question each with a made-up typical deck. This one reads *your* deck list,
sorts every card into the kinds the sim knows, and plays it out next to the typical deck.

```
python3 deckcheck.py mydeck.txt
python3 deckcheck.py mydeck.txt --sweep              # also try 3 fewer to 3 more lands
python3 deckcheck.py mydeck.txt --sort-only          # just show how the cards were sorted
```

The deck list is the plain text export from Moxfield, Archidekt, MTG Arena, MTGO, TappedOut and most deck sites,
read the same way as `../analyze.py` reads it:

```
1 Captain Benjamin Sisko (TRK) 6

1 Sol Ring (TRC) 499
1 Arcane Signet
...
```

The commander is anything under a `Commander` heading or marked as one (`*CMDR*`, `[Commander]`), a block of
one or two cards that can lead the deck, or Moxfield's out-of-order first line. Sideboard and Maybeboard cards
are skipped.

Card types, costs and rules text come from [Scryfall](https://scryfall.com). The first run looks each card up
and saves it in `../tools/card_cache.json`, shared with `analyze.py`, so later runs are instant and work with
`--offline`.

## How cards are sorted

The sim only knows these kinds, so every card becomes one of them:

The cards are sorted by the same rules as `../analyze.py` (`../tools/classify.py`), so both tools agree:

| Kind | What the sim does with it | Sorted here when the card... |
|---|---|---|
| `land`, `tapland`, `fetch` | one land drop a turn; tapped ones give no mana that turn | is a land that makes mana; `tapland` if it always enters tapped |
| `sol` | costs 1, taps for 2 | is a 1-mana rock that taps for two or more (Sol Ring) |
| `rock` | costs 2, taps for 1 right away | is an artifact that taps for mana and costs 4 or less, or a 3-4 mana creature that does |
| `dork` | costs 1, taps for 1 from next turn | is a creature that taps for mana and costs 2 or less |
| `growth` | costs 2, puts a land from your library onto the battlefield tapped | puts one land onto the battlefield and costs 4 or less |
| `cultivate` | costs 3, one land onto the battlefield, one into your hand | finds two lands or more and costs 4 or less |
| `cantrip`, `draw2`, `draw3` | draw one / two / three | is an instant or sorcery that draws that many (a cantrip costs 2 or less) |
| `engine` | costs 3, an extra card every turn from next turn | is a permanent that keeps drawing |
| `value` | a 2-mana creature that draws a card | is a creature that draws when it enters |
| `spell N` | cast with spare mana, biggest first | anything else, at its mana value (X counts as 3) |

Every card the sim plays differently from how it works is shown with a note (a 3-mana rock played as a 2-mana
rock, a Treasure maker played as a plain spell, say). Look the notes over, then fix any card yourself:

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
