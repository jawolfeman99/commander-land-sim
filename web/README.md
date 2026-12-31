# Commander deck simulator (web page)

A web page that runs the sim from the videos in your browser, for anyone who'd rather not
install Python. Type in your lands, ramp, card draw, average mana value and commander's cost,
and if you like your tapped lands, fetchlands, colors, duals, MDFCs, Moxes and rituals, press Simulate, and you get a table
and charts. Instead of an average you can type in your whole curve (how many 1-drops, 2-drops and so on). You can also compare two decks side by side
and copy a link that opens the page with your decks filled in.

The second tab, "Test a hand", answers keep or mulligan: pick your opening seven card by card
(lands, Sol Ring, rocks, draw spells, spells by mana value, or "any nonland card") and it plays
the hand kept and mulliganed, many times over. It's the sim from the hand videos (two lands,
slow hand, Sol Ring, five lands), using [`five-lands/fivelands.py`](../five-lands/fivelands.py).
Tick your colors and you pick lands by color, as in the missing color video
([`missing-color/missingcolor.py`](../missing-color/missingcolor.py)).

It's plain files with no build step, no libraries and no server code:

| File | What it does |
|---|---|
| `index.html` | the page |
| `privacy.html` | privacy policy (the page collects nothing) |
| `style.css` | the dark look from the videos |
| `app.js` | reads the form, draws the table and charts, share links |
| `sim.js` | the sim: a line-by-line port of [`curve/curve.py`](../curve/curve.py), [`missing-color/colorsim.py`](../missing-color/colorsim.py), the mana base from [`colors/fixing.py`](../colors/fixing.py) and the hand tests from [`five-lands/fivelands.py`](../five-lands/fivelands.py) and [`missing-color/missingcolor.py`](../missing-color/missingcolor.py) |
| `websim.py` | the Python behind the "Test a deck" tab and hands with MDFCs, Moxes or rituals, so you can check any number it shows |
| `worker.js` | runs `sim.js` in the background so the page doesn't freeze |
| `check_against_python.js` | checks the port against the Python code |

## Same games as the Python code

`sim.js` uses the same random number generator as Python (Mersenne Twister, seeded and
shuffled the way Python's `random` module does it). With the same deck, game count and seed
it plays the exact same games as the Python and gives the exact same numbers, down to the last
decimal: `websim.py` for decks, `fivelands.py` and `missingcolor.py` for hands. To check:

```
node web/check_against_python.js
```

It runs 41 decks (with and without tapped lands, fetchlands, colors, duals, colorless lands, a typed-in curve,
MDFCs, Moxes and rituals), 13 hands and ten hands with colors through both and compares every number. Ten more
decks go straight against the episode scripts: [`shape.py`](../curve-shape/shape.py), `fixing.py`,
[`mdfc.py`](../bonus-03-mdfc/mdfc.py) and [`fastmana.py`](../bonus-02-fast-mana/fastmana.py).

`websim.py` uses the videos' code: `curve.py` with no colors, and with colors the mana base from `fixing.py`
played by `colorsim.py`. A few things to know:

- Type in a curve and it plays by the curve shape video's rule (each turn, the combination of spells that uses
  the most mana). With an average it casts the biggest spell that fits, as in the earlier videos. If you compare
  two decks and one has a typed-in curve, both use the new rule. That rule also works with colors: only
  combinations your lands can pay for count.
- Before version 5 of the page, decks with colors used the missing color video's recipe, where one spell in ten
  needed all your colors. Now it's two of them, as in the lands in 2 to 5 colors video. Old links still open the
  same deck, but its numbers can move a bit (about 0.1 mana by turn 8 in two or three colors, up to 0.4 in five).
- MDFCs, Moxes and rituals come from bonus videos 3 and 2 and play the same games as their scripts. They only work
  with colors off: `colorsim.py` doesn't know these cards yet. On the page, ticking a color turns them off.
- Colorless lands replace basics and enter untapped. They need colors on, since any land pays for anything without.
- "Test a hand" with colors still uses the missing color video's recipe, plus two-color duals if you add them.

Another difference from `python3 curve/curve.py deck`: land searches (Rampant Growth, Cultivate,
fetchlands) take a random basic, as in the hand videos, so its numbers differ from `curve.py deck`
by a hair.

## Putting it on a website

Upload the files in this folder (`index.html`, `privacy.html`, `style.css`, `app.js`, `sim.js`, `worker.js`)
to any folder on any web host. Nothing runs on the server, so any host that serves plain
files works. You can also open `index.html` straight from your computer.

When you change any of the files, raise the `?v=` number in `index.html` and `privacy.html`
(the `style.css`, `sim.js` and `app.js` links) and in `worker.js`, all to the same new number.
That makes browsers fetch the new files instead of mixing old cached ones with new ones.

## What's not in it yet

MDFCs, Moxes and rituals with colors on, bounce lands, and opponents. "Test a hand" takes an average mana value, not a curve.
