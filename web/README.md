# Commander deck simulator (web page)

A web page that runs the sim from the videos in your browser, for anyone who'd rather not
install Python. Type in your lands, ramp, card draw, average mana value and commander's cost,
and if you like your tapped lands, fetchlands and colors, press Simulate, and you get a table
and charts. You can also compare two decks side by side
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
| `sim.js` | the sim: a line-by-line port of [`curve/curve.py`](../curve/curve.py), [`missing-color/colorsim.py`](../missing-color/colorsim.py) and the hand tests from [`five-lands/fivelands.py`](../five-lands/fivelands.py) and [`missing-color/missingcolor.py`](../missing-color/missingcolor.py) |
| `websim.py` | the Python behind the "Test a deck" tab, so you can check any number it shows |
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

It runs 16 decks (with and without tapped lands, fetchlands and colors), eight hands and six
hands with colors through both and compares every number.

`websim.py` uses the videos' code: `curve.py` with no colors, `colorsim.py` with colors. One
difference from `python3 curve/curve.py deck`: land searches (Rampant Growth, Cultivate,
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

MDFCs, bounce lands, and opponents. Colors use one fixed recipe (see "How it plays" on the page).
