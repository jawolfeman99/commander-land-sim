# Deck simulator

Wondering if your Commander deck has enough lands, or why it keeps running out of cards? This plays your deck
thousands of times and tells you: what works, what doesn't, and which cards to swap.

You give it your decklist. It looks up each card on Scryfall, plays practice games with no opponent ("goldfishing"), and
opens a report in your browser. It plays them with the sims (short for simulators: programs that play pretend games)
from our videos, which are in the project folder above this one.

New here? Start with the three steps below. To see how the program is built, read `TECHNICAL_DESIGN.docx`: you don't need
to know how to code.

## Quick start: check your deck in five minutes

1. **Get this project:** the green **Code** button on GitHub, then **Download ZIP**, and unzip it. Everything
   below happens in its `deck-simulator` folder.
2. **Export your deck as text.** From Moxfield, Arena, EDHREC and most other sites, export the deck as text. Either
   copy it, or paste it into Notepad (or TextEdit) and save it as a `.txt` file named after the deck, like
   `Atraxa.txt`, in the `decks` folder or anywhere you like.
3. **Double-click `check-decks`** (Windows: `check-decks.bat`; Mac: `check-decks.command`, and the first time
   right-click it and choose **Open**, since it didn't come from the App Store). It shows a menu:

   ```
    1. Check every deck in the decks folder
    2. Check one deck file (type or drag in its full path)
    3. Paste a decklist
    4. Quit
   ```

   For 2, type the file's full path or drag the file into the window, then press Enter (a public Archidekt deck's
   link works too). For 3, paste the list you copied and press Enter.

Each deck takes one to three minutes (a new deck's first run also looks up its cards), and its report opens in your
browser. Then the menu comes back. The reports stay in `results/`, one folder per check (`Atraxa__2026_12_21_2204`),
or next to a file you named.

**Python.** The sims need Python 3.10 or newer, and nothing else. `check-decks` finds it for you. If it isn't
installed, on Windows it offers to install it (with your OK, using Windows' own `winget`); on a Mac it opens the
download page. To install it yourself, get it from [python.org](https://www.python.org/downloads/) and, on Windows,
tick **Add python.exe to PATH** in the installer. Macs come with an older Python (3.9) that's too old for this.

**From a terminal** (open one in the `deck-simulator` folder: on Windows right-click an empty spot and choose **Open in
Terminal**; on a Mac right-click the folder and choose **New Terminal at Folder**):

```
py analyze.py          # Windows ("python" may only open the Microsoft Store)
python3 analyze.py     # Mac and Linux
```

If Windows says `py` is "not recognized", type `python` in its place, here and in the commands below.

Other ways to give it a deck, without the `decks` folder:

```
py analyze.py "C:\Users\you\Documents\Atraxa.txt"         # any file, or several (results go next to each)
py analyze.py https://archidekt.com/decks/123456/my_deck   # a public Archidekt deck
py analyze.py --paste                                      # paste the list, then press Enter
```

(On a Mac or Linux, `python3` in place of `py`. `check-decks` takes the same options, and skips its menu when given
any.)

## What it does

It looks up every card on Scryfall (then keeps them for 30 days, so a reworded card catches up) and sorts them into lands,
ramp (cards that give you extra mana), card draw and other spells. Then it plays your whole deck in six ways:

1. **Next to a benchmark deck:** a typical deck (36 lands, 8 ramp, 10 draw) with your commander and the same shuffles.
2. **With more or fewer lands:** 3 fewer to 3 more, and every count up to the benchmark deck's if yours is further off.
3. **With every one-card swap it knows:** cut a land, your priciest spell or your most common cost for a land, a rock, a
   draw-two or a draw engine (or in a green deck a mana creature or land ramp). It finds the one that spends the most
   mana by turn 8, like "cut a land for a draw engine: +0.3".
4. **With 50 to 70 small plans** of up to 4 card changes: 2 lands for draw spells, 2 mana rocks for bigger spells, 2
   tapped lands for untapped ones, and so on, alone or two together. It keeps the one that brings your deck's five vital
   signs closest to healthy.
5. **With four cards swapped** for bigger spells, cheaper spells or more lands, to show what each gains and gives up.
6. **With four more spells of each mana cost** in turn, to see which cost your deck would gain from most.

Last, it runs your deck through the videos' sims, each asking the question from its video.

Each check's results go in a folder of their own, in `results/` for decks from the `decks` folder, links and pastes, or
next to a file you name. It's named after the deck, then the date and time: `Captain_Benjamin_Sisko__2026_12_21_2204`.
Checking a deck again after a change keeps the older results, so you can compare the two reports; delete the ones
you're done with. The deck's name is the file's, or the one the pasted list or link gives (Arena exports do), or else
its commander's. If there's a folder by that name already, the new one ends in `__2`.
`--out folder` puts them where you like, but not over files of your own.
Folder names use only letters, digits and underscores, so they work in any path or command: a space or punctuation
becomes one underscore, and two underscores set the deck's name apart from the date.

Start with `report.html`, which opens in your browser. It reads from the top down, and you can stop when you've had
enough:

1. **The answer.** How your deck does in a sentence ("Your deck starts on time, but runs out of cards"), and the next
   step.
2. **Why.** Your deck's five vital signs (a fast start, enough lands, the commander on time, cards to play, mana put to
   use) next to the benchmark deck: what needs work first, then what works. If the sims can't play something your
   commander does, it says so here, before any advice.
3. **What to do next.** One change: the real cards to cut, examples to add, and what you'd gain and give up. Make it,
   check the deck again, and see what comes next.
4. **The details.** Everything behind those, folded up; click one to open it. There's what's in your deck, your lands,
   colors, ramp and draw, your games turn by turn, which opening hands to keep, the other changes the sims tried, what
   they can't judge (whether the deck wins), and a glossary. Each looks at one thing alone, so one may point another way
   than "What to do next". Go by that, since it was played whole.

Links at the top lead to the rest of the folder:

| File | What's in it |
|---|---|
| `report.html` | Start here. |
| `decklist.html` | Your deck by card type (commander, planeswalkers, creatures...), then how the sims count each card and why. Click a card to see it on Scryfall. A card that also goes by another name shows both: "Knuckles's Gloves (The Reaver Cleaver)". |
| `sims.html` | Every question the sims answered: the verdict, then its numbers in a table. |
| `decklist.txt`, `report.txt` | The same deck and answers as plain text. `decklist.txt` can be checked again. |
| `data/` | The raw numbers for spreadsheets (`classification.csv`, `sims.csv`) and programs (`deck.json`, `sims.json`), a pasted or linked list as it came, with its printings and sideboard, and `errors.txt` if a sim failed. |

The files name your decklist but not the folder it's in, so sharing them doesn't show the name you use on your
computer.

The report also links to the deck online if it knows where that is: an Archidekt link you gave, or a web address on a
line of its own in the list (paste a Moxfield deck's address above its cards).

The sorting uses the cards' rules text, so check
`decklist.html` in the deck's folder. To fix a card, write `Card Name = rock` (or `land tapped`, `draw2`, `spell`...) in a
text file and add `--overrides thatfile.txt` (it's used for every deck in the run), or fix one card on the command
line: `--as "Exsanguinate=spell 6"` (one deck at a time).

How cards are sorted (the sims only know these kinds):

| Kind | What the sim does with it | Sorted here when the card... |
|---|---|---|
| `land` (`land tapped`, `land fetch`) | one land drop a turn; tapped ones give no mana that turn | is a land that makes mana. One that needs certain cards to come in untapped (Flamekin Village an Elemental, Sulfur Falls an Island or a Mountain) counts as tapped if your deck has few of them |
| `sol` | costs 1, taps for 2 | is a 1-mana rock that taps for two or more (Sol Ring) |
| `rock` | costs 2, taps for 1 right away | is an artifact that taps for mana and costs 4 or less, or a 3-4 mana creature that does. One that lets only other cards tap for mana (Jaheira, Friend of the Forest: your tokens) is a `spell` |
| `dork` | costs 1, taps for 1 from next turn | is a creature that taps for mana and costs 2 or less |
| `growth` | costs 2, puts a land from your library onto the battlefield tapped | puts one land onto the battlefield and costs 4 or less |
| `cultivate` | costs 3, one land onto the battlefield, one into your hand | finds two lands or more and costs 4 or less |
| `cantrip`, `draw2`, `draw3` | draw one / two / three | is an instant or sorcery that draws that many (a cantrip costs 2 or less), even if you discard a card first to do it. A choice you can make again counts each time (Mystic Confluence draws three). One that needs a coin flip or a die roll counts what it draws on average. A Saga counts all that its chapters are sure to draw |
| `engine` | costs 3, an extra card every turn from next turn | is a permanent that keeps drawing. One whose draw happens once (Demonic Pact, Humble Defector) or costs you a card each time (Merfolk Looter) isn't. One that draws when you do something (play a Vehicle, gain life, make a token) needs at least 1 in 10 of your cards to do it; a card that does it every turn counts as 5. There's one monarch, so cards that make you the monarch share one draw: a deck counts only as many as it takes to see one in a game, and none if its commander is one |
| `value` | a 2-mana creature that draws a card | is a creature that draws when it enters |
| `spell` | cast with spare mana, biggest first | anything else, at its mana value (X counts as 3, Spree adds its cheapest choice, and Prototype is cast at its smaller cost; `spell 6` sets it) |

Some cards do more at a later stage: max speed, a Class's level 2, a solved Case, a Spacecraft with enough counters. That
comes too late to count, so a card is sorted by what it does from the start (Endrider Catalyzer is a `spell`), and the
report names the stage next to it: "but only at max speed". A commander's is named too (Vnwxt,
Verbose Host). So is what a card does once it turns over: Brigid, Clachan's Heart makes mana, "but only on its other
side". Each comes after what the card does from the start: Alchemist's Talent "makes Treasure, and makes mana in a way
the sims don't play, but only at level 2". When a card's own words set a condition, the report quotes them: Temple of the False God makes mana,
"but only if you control five or more lands".

A card with a second, lower price (warp, evoke, dash, suspend) is played at its full cost, and the report names the lower
one: "can be cast for 1 mana (warp)", or "for no mana (evoke)" for Solitude. A spell you can pay for some other way
(Force of Will, Fierce Guardianship) "can cost less than its mana value". It also points out cards that let you play
other players' cards (Stolen Strategy), as there are no other players in the sims, cards you play from the top of your
library or your graveyard (Bolas's Citadel, Muldrotha, Underworld Breach), and cards that throw away your hand to draw a
new one (Wheel of Fortune).

A card with Phyrexian mana in its cost is paid for with 2 life for each of those symbols, whatever kind it is, and so is
your commander: Dismember ({1}{B/P}{B/P}) costs 1 mana, and K'rrik, Son of Yawgmoth 4, not 7. The report says how much
life each takes. A cost like Kin-Tree Severance's {2/W}{2/B}{2/G}, which one mana of the right color or any two can pay,
counts as one mana for each symbol, so it costs 3 and Reaper King 5, not 10.

- `--games 3000` for a quick look, `--games 10000` for half the wait and nearly the same answers (the default is
  20,000), `--sims ramp tapped curve` to run only some
- `--commander "Name"` if it doesn't find your commander (one deck at a time), `--sort-only` to check the sorting first
- `--explain "Card Name"` shows how a card was read: the text the rules see, its kind and the rule that decided, what
  the sims don't play, and a hint when the text looks like draw or mana that wasn't counted
- `--until-sure` stops each sim once its answer is clear, often after a few thousand games

Every answer comes with a margin of error: `1.36 ± 0.36` means the true number is very likely (95%) between 1.00
and 1.72. The games are played in 10 batches on all your computer's cores, and the margin comes from how much the
batches disagree. A margin bigger than the number itself means the two choices are too close to call; play more
games (`--games 100000`) to narrow it. `--batches 1` plays the single run the videos used, without a margin.

The sims play your real spell curve, not the typical one from the videos, so a deck full of cheap spells runs out of
things to cast sooner than the videos' decks would.

To see what your ramp is worth, the sims take half of it out. The half that's left keeps your Sol Ring, since nobody
cuts that first. Ramp counts as pulling its weight if it means more mana spent, or a commander that's out sooner. The
report won't tell you to cut ramp while the plan adds some, or while your commander comes down late, and says so when
the plan cuts ramp that does its job. If your ramp makes little difference and more lands would help, it says that. Nor does it ask for more when the games show your ramp leaves you with less to
cast, or when it makes little difference, your commander is on time and the plan passed ramp over. The plan is
recommended only if it helps clearly, or if it leaves every vital sign healthy.

Your commander keeps working once it's cast. A commander that draws (Selvala, Explorer Returned; Niv-Mizzet) draws an
extra card each turn, one that makes mana (Selvala, Heart of the Wilds) adds it each turn, and one that draws when it
enters draws that many cards once (Kozilek, Butcher of Truth four). One that draws from what your cards do needs at least 1 in 4 of them to do it, or it counts as a
single card: Miles "Tails" Prower draws for each flying Vehicle, so with 9 cards that make one he'd draw two or three
all game, not one a turn. One that draws from combat, your opponents, luck or what you sacrifice (Tovolar, Dire
Overlord; Zndrsplt, Eye of Wisdom; Wilhelt, the Rotcleaver) counts as a card each turn, which is a guess, and the
report says so. "Your commander in the sims" in the report says what it counted. In the videos the commander did nothing once cast; `--no-commander-ability` plays it
that way. A draw that costs mana every time (Kenrith) isn't counted. A Clue is (Alquist Proft, Master Sleuth), and the
report says that it takes 2 mana the sims don't.

The report also says what your commander does that the sims don't play. That matters most for an ability that costs a
lot of mana, like Captain Benjamin Sisko's 7: the sims never use it, but they count how often you'd have the mana for
it, and never tell you to cut lands or ramp (see "On purpose" below). What the ability does for you isn't in the
numbers, so the report warns you before its advice. It warns you too about a commander that makes your spells cheaper
(The Ur-Dragon), makes mana the sims can't play (Kinnan), finds you cards (Captain Sisay), or gets cards into play for
free (Pantlaza's discover, Kaalia's Angels, Demons and Dragons). What only works from your hand or graveyard isn't
said, since a commander waits in neither (Bebop, Warthog Warrior's swampcycling). What works only if
you cast it from your hand doesn't count either, and the report says so, with a warning if that loses you the game
(Phage the Untouchable).

If that ability also gets you cards, as Sisko's does, the report says so beside "Cards to play": your hand runs out less
often than the sims show. And if your commander's text names a type of card, like Sisko's Officers, a plan that cuts
spells tells you which ones of that type to keep. A changeling counts as every creature type.

Two commanders (partners, a commander and its Background, a Doctor and companion) are cast one at a time, each when
you can pay for it, and "commander on time" is the turn both are out. Each keeps its own ability, and what they do
only together counts once both are out: a Background's gift to your commander (Candlekeep Sage's card, Folk Hero's
card a turn), or Pako, Arcane Retriever exiling cards that Haldan, Avid Arcanist lets you cast. A companion (Lurrus,
Lutri) isn't a commander: it waits outside the deck, so the sims leave it out.

For decks of two or more colors it also asks the missing color video's question with your real lands: three lands of
your most common color and none of the others, keep or mulligan? Each land counts with the colors it makes (Command
Tower all of yours, Breeding Pool green and blue, Evolving Wilds whatever it can find). If its colored mana casts only
some cards (Mech Hangar's Pilots and Vehicles, Secluded Courtyard's one creature type), its colors count only when that's
at least half of your cards with a color. Your commander needs the colored mana in its own cost: one white for Sisay,
Weatherlight Captain, though her deck has all five colors. Two commanders are cast one at a time here too, each paying
its own cost (Pako red and green, Haldan blue).

And it asks the lands-in-2-to-5-colors video's question: does your mana base fix your colors well enough? It plays your
deck with your real lands, then with lands that all make every color, on the same shuffles. The gap is what your lands'
colors cost you, with as many cards of two or more colors as you have: how much less mana you spend by turn 8 and how
much later your commander comes down. The report's "Your colors" section shows it, with how many lands make each color
next to how many of your cards need it. Under half a mana is good enough; over a full mana, more lands like Command
Tower or Breeding Pool are the thing to try. Lands that make none of your colors (Rogue's Passage) are the first to swap
for them, then ones that make only one. A land whose colors too few of your cards can use (Cavern of Souls) isn't
counted as making them, and the report says so. It counts your cards' and your commander's own colored costs (a
colorless artifact needs no color), and every land as untapped (tapped lands have their own question).

"Your commander" plays those same games, so its turn counts the colors your lands really make, but not that some enter
tapped. The health check's "Commander on time" is the other way around, for your deck and the benchmark deck alike, so
it's sooner in a deck short on colors and later in one with many tapped lands.

Commanders that bend the deck-building rules are read from their text: Maular's big creatures of any color, Tolabow's
extra spell color, Whtz's 200-card decks (scaled down to the sims' 99 cards, same share of everything), and so on. If
a new commander's rule isn't one it understands, it says so and skips the color and size checks instead of guessing.

If your deck breaks a rule, the report starts with a red box that says what's wrong and how to fix it: the wrong number
of cards (100 with your commander), a commander that can't be one, banned cards, cards outside your commander's
colors, a second copy of a card (basic lands and cards like Relentless Rats aside), or cards never legal in Commander.
A yellow box lists what it couldn't check, like a misspelled card or a list with no commander. The sims still play the
deck, so you can compare a list you're cutting down.

The top of the report says when the deck was checked, whether it was legal then, and how old the banned list it used
was. A ban or a rules change can make a legal deck illegal later (or the other way around), so check an old deck again.

It also lists your Game Changers with the lowest bracket they allow. Both lists are
fetched from Scryfall and refreshed daily, so bans, unbans and Game Changer changes show up without a code change
(`--refresh-lists` fetches them right away). How many Game Changers each bracket allows is written in the code, and the
report says so once those rules are half a year old.

The sims know lands, Sol Ring, mana rocks, mana creatures and land ramp. A spell that's a land on its other side (Bala
Ged Recovery) counts as a land, and the report's Lands section names yours. Rituals (Dark Ritual), Treasure makers
(Smothering Tithe), cost reducers (the Medallions) and lands that make 2 or more mana (Ancient Tomb, Gaea's Cradle)
are played as plain spells or 1-mana lands, and the report names each one, so a deck full of them is faster than
the numbers show. Cards that bring lands (Life from the Loam) or others (Animate Dead, Replenish) back from
the graveyard are named too, and so are the ones that set that up (Entomb), the ones that keep putting cards back in your hand (Palace Siege) and the ones that get cards into play for
free (Sneak Attack, Lurking Predators, Hypergenesis, anything with cascade): the sims pay full price for every card. A
planeswalker that draws with a minus ability (Will Kenrith) is named as well, but not for its last ability, which takes
most of a game to reach (Karn Liberated's new game; 6 loyalty or more, or 4 or more for an emblem). So are lands
found in ways the sims don't play, such as on each attack (The Regalia).
Spells that can cost less than they say (Ghalta, Primal Hunger; Blasphemous Act) are named as well, and so are those that
can start in play (Leyline of the Void). A plan that cuts
spells names the others first, and says to keep these if there are enough others. Land ramp and card draw
go the other way: the sims charge every card of a kind the same price (2 mana for any spell that finds a land, even
Solemn Simulacrum, and 3 for any card that draws every turn, even Archon of Cruelty), so the report lists the ones that
cost more. It also lists the mana rocks and creatures that need something before they make mana (Flywheel Racer has to
be a creature first, and Springleaf Drum taps one of yours), and says what, and card draw you pay for (Spectral Sailor;
a Clue's 2 mana), save up for (Dr. Madison Li's energy, Waterbender Ascension's counters) or only get sometimes
(Sunpearl Kirin, if what it returned was a token). A card you can only
suspend (Ancestral Vision) costs what its Suspend does, and is listed with how many turns later it comes.

Pairs of partners ("Partner with": Sam, Loyal Attendant and Frodo, Adventurous Hobbit) are played: cast one, and the other
comes to your hand if it's still in your library. The report says how many pairs your deck has. This is in the sims that
play your whole deck, not in the ones about one hand, one card or your colors.

Many cards draw only when your creatures get through (Coastal Piracy; Subterfuge, once), when an opponent does something (Rhystic Study)
when you're ahead of them (Padeem, Consul of Innovation) or when luck is with you: a coin flip, a die, a clash, the right
card on top (Domri Rade). Others need a creature of yours to die or be sacrificed (Skullclamp; Krav, the Unredeemed), or
something done twice in a turn (Alphinaud Leveilleur's second spell), counters put on your cards (Danny Pink), or
something else no sim plays (the crimes of Marchesa, Dealer of Death). An
opponent may get to choose (Combustible Gearhulk), or counters set how many you draw (Cosima, God of the Voyage). No sim
plays that, so each still counts as an extra card every turn, and the report lists them as a guess. So is one that draws
by using up tokens you only get that way (Professional Face-Breaker's Treasure), or from any player's spells if your
deck has few of them (Niv-Mizzet, Parun). So is a card that draws for each of something (Shamanic Revelation's creatures, Duskana, the Rage Mother's
2/2s): it counts as three cards, or as one if it's a creature. If one hardly ever draws in your games, check the deck
again with `--as "Coastal Piracy=spell"`. A card that finds you another (Fabricate), or may
(Casey Jones, Jury-Rig Justiciar), counts as a plain spell (so does one that takes the initiative, whose first room
finds a basic land), and the report says so, along with everything else it does
(Stoneforge Mystic; Oracle of Mul Daya plays extra lands, and plays cards from the top of your library). It also says which cards give you an extra turn (Time Warp). Treasure and other mana that takes
luck is marked "sometimes (by luck)" (Setzer, Wandering Gambler).

When a quarter of your spells or more do something the sims don't play, the report says so before its advice and
in "Fast or big?": "41 of your 67 spells do more than the sims count. Most often: “makes Treasure” (38 of them)."
It names what they do most often only when a quarter of them or more do the same thing.

### What green, yellow and red mean

The box at the top is green when no vital sign is off, and red when at least as many need work as are healthy.
Anything between is yellow: 4 of 5 healthy isn't a bad deck, and the box says what's off. The vital signs
leave your colors out, so the box also says when those need work, and is yellow even if all five signs are healthy.

Each vital sign is compared with the benchmark deck, which has your commander and gets the same shuffles. Green means about as good as
that deck or better, yellow a little worse, and red a lot worse. Each bar shows where its colors change:

| Vital sign | What it counts | Green up to | Red past |
|---|---|---|---|
| Fast start | Turns 2-4 with nothing cast | 2 points over the benchmark | 5 points over |
| Enough lands | Games stuck on 2 lands on turn 4 | 2 points over | 5 points over |
| Commander on time | The turn your commander is cast, on average | 0.2 turns later | 0.5 turns later |
| Cards to play | Games with an empty hand by turn 8 | 5 points over | 15 points over |
| Mana put to use | Mana left unused in turns 1-8 | 1 mana more | 2.5 mana more |

A number just past a line keeps the better color when luck alone could have put it there, so yellow and red mean the
sims are sure. The report says so next to a number like that, and puts a star on it in the plan's table. A plan can't use
that to fix a sign, though: it has to bring one that's yellow or red back under the line.

These limits are a judgment, not a rule of Magic. A little yellow is fine if you like what you get for it: bigger spells cost
you some fast starts but give you more to do late. "Room to play with" shows that trade for your own deck, and which
sign has the most room before it turns yellow. If using that room would make worse something that needs a look already
(more ramp, when you leave mana unused), it isn't counted.

**On purpose** (blue) is for a commander with an ability that costs a lot of mana, like Captain Benjamin Sisko's 7, or a
cheap one you can use again and again, like Sliver Queen's (3 mana counts as enough for one of those). Mana you don't
spend on cards can go there, so leaving some isn't held against you. The report says how often you'd have had the mana
for it by turn 8, no plan or swap cuts your lands or ramp, and a change that leaves you with less spare mana says so.

### Your curve

"Your curve" in the report shows what four more spells of each mana cost would do for your deck. If your fast start is yellow or
red, it names the cost that helps that most (often 2-mana spells). If not, it names the one that puts the most extra mana to
use, if that's at least half a mana by turn 8 and makes no vital sign worse. Often no cost stands out, and your curve is fine as
it is. The sims count mana, not how strong a card is, so it never says which cheap cards to cut.

### Fast or big?

A deck slows down in one of two ways: it runs out of cards, or it runs out of mana. Your mana budget shows which. It adds up what
every card you've drawn costs, plus your commander, and compares that with all the mana you've had by turn 8.

- A **fast** deck's mana covers most of its cards or more, so its hand runs out. Captain Benjamin Sisko's cheap spells need 31
  mana and the deck has had 39.
- A **big** deck draws more than it can cast, so it waits for mana. The Ur-Dragon's Dragons need 57 mana and the deck has had 44.

Neither is better, so this scale has no green or red. The report also says what makes your deck fast or big (cheaper or pricier
spells, lands, ramp, card draw) and how far a few bigger or cheaper spells would move it. "Fast" means cheap to cast, not
attacking early, which the sims can't see.

## What's in this folder

| Folder or file | What it is |
|---|---|
| `decks/` | Your staging folder: put decklists here. Git ignores everything in it but its README. |
| `results/` | One folder per check, with the report, the decklist and every sim's numbers as pages, and the raw data in `data/`. Made on the first run; git ignores it. |
| `cache/` | Card data from Scryfall and the banned and Game Changer lists, saved so later runs are quick and work with `--offline`. Made on the first run; git ignores it. |
| `analyze.py`, `modules/` | The code. `python analyze.py --help` lists every option. |
| `tests/` | The tests, their decklists and expected results, and `sisko/` (below). |
| `check-decks.bat`, `check-decks.command` | Double-click starters for Windows and Mac/Linux. |
| `ARCHITECTURE.md` | How the code fits together, for anyone changing it. |
| `pyproject.toml` | `python -m pip install -e .` here adds a `commander-sim` command; also the code style settings. |

## One real deck, card by card

The episode sims play a deck made of card types. [`tests/sisko/`](tests/sisko/) plays one real 100-card list, a
Captain Benjamin Sisko deck, card by card with each card's own rules, against three goldfish opponents at 40 life.
It tells you how often you win and by when, and what swapping one card is worth, on the same shuffles:

```
cd tests/sisko
python3 sisko.py deck --swap "Suture Priest=Warleader's Call" --compare
```

## Changing the code

[ARCHITECTURE.md](ARCHITECTURE.md) follows one deck through the code, and says which file to edit for each kind of
change, how to test it and where to look when something's wrong.
