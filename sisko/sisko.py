#!/usr/bin/env python3
"""
Captain Benjamin Sisko: a goldfish sim for one real deck.

The earlier folders play a deck made of card types (lands, ramp, draw, a
spell curve). This one plays an actual 100-card list (decklist.txt), card by
card, with each card's rules text from Scryfall (cards.json). It plays
thousands of games to turn 10 against three goldfish opponents at 40 life
(no blockers, no removal) and tells you how often you kill all three and
when.

Same table rules as every earlier video, taken straight from ../curve/curve.py:
London mulligan, first mulligan free, everyone draws on turn 1, and the curve
video's keep rule.

The deck's engine: Sisko ({1}{W}) makes a 1/1 red Officer at your end step
for each dilemma you faced this turn. You face a dilemma whenever you choose
a mode for a spell or ability: Black Market Connections, the Retreats, Kirk,
Gala Greeters, Lita, Marath, Warren Warleader, the modal instants and so on.
Tokens entering set off Purphoros, Impact Tremors and Molten Gatekeeper;
dilemmas set off Elim Garak and Seven of Nine.

    python3 sisko.py deck                                # the list in decklist.txt
    python3 sisko.py deck --swap "Suture Priest=Warleader's Call" --compare
    python3 sisko.py deck --swap "Mountain=Slash, Reptile Rampager" --compare
    python3 sisko.py deck --swap "Purphoros, God of the Forge=" --compare   # what is it worth?
    python3 sisko.py deck --hold-interaction             # never cast removal for a dilemma
    python3 sisko.py cards                               # how the sim reads each card

--compare plays the original list and the changed list on the same shuffles,
so the difference comes from the swap alone. Cards the sim can swap in are
the ones in cards.json (the deck plus a few candidates).

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (DORK, GROWTH, LAND, ROCK, SOL, SPELL, TAPLAND,  # noqa: E402
                   bottom_cards, keep_rule)

TURNS = 10
OPPS, OPP_LIFE = 3, 40
OPP_HAND = 3          # cards in an opponent's hand for Jeska's Will (an assumption)
HAND_LIMIT = 7
ANY = "WUBRG"
COMMANDER = "Captain Benjamin Sisko"

with open(os.path.join(HERE, "cards.json"), encoding="utf-8") as f:
    CARDS = json.load(f)


def parse_cost(s):
    generic, pips, x = 0, {}, False
    for sym in re.findall(r"\{([^}]+)\}", s or ""):
        if sym.isdigit():
            generic += int(sym)
        elif sym == "X":
            x = True
        elif sym in ANY:
            pips[sym] = pips.get(sym, 0) + 1
        elif sym == "C":
            generic += 1
    return generic, pips, x


BLANK = "Blank"       # a card that does nothing: swap a card for it to see what it's worth
CARDS[BLANK] = {"mana_cost": "", "cmc": 0, "type_line": "", "oracle_text": ""}
COST = {n: parse_cost(c["mana_cost"]) for n, c in CARDS.items()}
MV = {n: int(c["cmc"]) for n, c in CARDS.items()}

# ------------------------------------------------------------------ lands
# name: (colors it makes, enters tapped, basic land types)
PAIN = {"Adarkar Wastes": "WU", "Battlefield Forge": "RW", "Brushland": "GW",
        "Caves of Koilos": "WB", "Karplusan Forest": "RG", "Llanowar Wastes": "BG",
        "Shivan Reef": "UR", "Sulfurous Springs": "BR", "Yavimaya Coast": "GU"}
SHOCK = {"Blood Crypt": ("BR", ("Swamp", "Mountain")),
         "Breeding Pool": ("GU", ("Forest", "Island")),
         "Godless Shrine": ("WB", ("Plains", "Swamp")),
         "Hallowed Fountain": ("WU", ("Plains", "Island")),
         "Overgrown Tomb": ("BG", ("Swamp", "Forest")),
         "Sacred Foundry": ("RW", ("Mountain", "Plains")),
         "Stomping Ground": ("RG", ("Mountain", "Forest")),
         "Temple Garden": ("GW", ("Forest", "Plains")),
         "Watery Grave": ("UB", ("Island", "Swamp"))}
BASIC = {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G"}
LAND_INFO = {n: (c, False, ()) for n, c in PAIN.items()}
LAND_INFO.update({n: (c, False, t) for n, (c, t) in SHOCK.items()})  # always pay 2 life
LAND_INFO.update({n: (c, False, (n,)) for n, c in BASIC.items()})
LAND_INFO.update({
    "Jetmir's Garden": ("RGW", True, ("Mountain", "Forest", "Plains")),
    "Spara's Headquarters": ("GWU", True, ("Forest", "Plains", "Island")),
    "City of Brass": (ANY, False, ()),
    "Command Tower": (ANY, False, ()),
    "Exotic Orchard": (ANY, False, ()),     # goldfish opponents have every color
    "Grand Coliseum": (ANY, True, ()),
    "Path of Ancestry": (ANY, True, ()),
    "Secluded Courtyard": (ANY, False, ()),  # colored mana for Officers only (below)
    "New Planet": (ANY, True, ()),           # Stable Wormhole's token
})
# Streets of New Capenna lands: sacrifice, fetch a basic of these types, tapped.
SAC_LAND = {"Brokers Hideout": ("Forest", "Plains", "Island"),
            "Cabaretti Courtyard": ("Mountain", "Forest", "Plains"),
            "Obscura Storefront": ("Plains", "Island", "Swamp")}
for _n in SAC_LAND:
    LAND_INFO[_n] = ("", True, ())


def is_land(n):
    return n in LAND_INFO


# ------------------------------------------------------------------ creatures
# name: (power, creature types)
CREATURE = {
    COMMANDER: (2, {"Human", "Officer"}),
    "Academy Instructor": (0, {"Bolian", "Officer"}),
    "Arabella, Abandoned Doll": (1, {"Toy"}),
    "Birds of Paradise": (0, {"Bird"}),
    "Captain James T. Kirk": (2, {"Human", "Officer"}),
    "Captain Janeway, Endgame": (3, {"Human", "Officer"}),
    "Captain Jean-Luc Picard": (2, {"Human", "Officer"}),
    "Captain Kathryn Janeway": (2, {"Human", "Officer"}),
    "Dreamshackle Geist": (3, {"Spirit"}),
    "Elim Garak, Simple Tailor": (3, {"Cardassian", "Rogue"}),
    "Gala Greeters": (1, {"Elf", "Druid"}),
    "Lita, Little Orphan Amphibian": (2, {"Mutant", "Ninja", "Turtle"}),
    "M'Ress, Crew Coordinator": (4, {"Caitian", "Officer"}),
    "Marath, Will of the Wild": (0, {"Elemental", "Beast"}),
    "Molten Gatekeeper": (2, {"Golem"}),
    "Ornithopter of Paradise": (0, {"Thopter"}),
    "Seven of Nine": (2, {"Human", "Scientist"}),
    "Soul Warden": (1, {"Human", "Cleric"}),
    "Suture Priest": (1, {"Phyrexian", "Cleric"}),
    "Tetsuko Umezawa, Fugitive": (1, {"Human", "Rogue"}),
    "The Caretaker": (5, {"Elemental"}),
    "Third Path Iconoclast": (2, {"Human", "Monk"}),
    "Warren Warleader": (4, {"Rabbit", "Knight"}),
    "Welcoming Vampire": (2, {"Vampire"}),
    "Xenobotanist": (1, {"Vulcan", "Scientist"}),
    "Mentor of the Meek": (2, {"Human", "Soldier"}),
    "Slash, Reptile Rampager": (7, {"Mutant", "Berserker", "Turtle"}),
}
DORKS = {"Birds of Paradise", "Xenobotanist", "Ornithopter of Paradise"}
ROCKS = {"Sol Ring": "CC", "Arcane Signet": ANY, "S.H.I.E.L.D. Spy Satellite": ANY,
         "Commander's Sphere": ANY, "Chromatic Lantern": ANY}
SPACECRAFT = {"U.S.S. Enterprise-A, Free Spirit": 5, "Shuttlecraft Galileo": 3}
OFFICER_SPELLS = {n for n, (_, t) in CREATURE.items() if "Officer" in t}

# Cards that do nothing in a goldfish game. The sim holds them.
DEAD = {"Counterspell", "Swords to Plowshares", "Heroic Intervention", "Farewell", BLANK}
# Modal instants you can cast with no opposing targets, just to face a dilemma
# (Untimely Malfunction and Collective Resistance target your own creature).
FODDER = {"Collective Resistance": True, "Untimely Malfunction": True,
          "Reverse the Polarity": False, "Final Showdown": True,
          "Witherbloom Charm": False}           # value: needs a creature of yours
# Do-nothing-in-goldfish permanents. Still worth casting: a noncreature spell
# makes an Officer (Academy Instructor) or a Soldier (Iconoclast), a creature
# spell makes an Officer (Picard), and a creature entering sets off the damage cards.
FILLER = {"Ghostly Prison", "Propaganda", "Authority of the Consuls", "Soul Warden",
          "Suture Priest", "Tetsuko Umezawa, Fugitive"}

# Main-phase casting order: higher first, ties go to the pricier card.
PRIORITY = {
    "Sol Ring": 100, "Arcane Signet": 95, "S.H.I.E.L.D. Spy Satellite": 95,
    "Birds of Paradise": 95, "Xenobotanist": 95, "Ornithopter of Paradise": 94,
    "Farseek": 94, "Nature's Lore": 94, "Three Visits": 94,
    COMMANDER: 92, "Black Market Connections": 88,
    "Purphoros, God of the Forge": 84, "Impact Tremors": 84, "Molten Gatekeeper": 84,
    "Elim Garak, Simple Tailor": 84, "Warleader's Call": 84, "Slash, Reptile Rampager": 84,
    "Captain Jean-Luc Picard": 80, "Academy Instructor": 79, "Third Path Iconoclast": 79,
    "Gala Greeters": 78, "Lita, Little Orphan Amphibian": 78, "Seven of Nine": 76,
    "Retreat to Emeria": 74, "Retreat to Hagra": 74, "Retreat to Kazandu": 72,
    "M'Ress, Crew Coordinator": 74, "Shuttlecraft Galileo": 70, "Stable Wormhole": 70,
    "Captain Kathryn Janeway": 72, "Etherwrought Page": 72, "Kindred Discovery": 70,
    "Arabella, Abandoned Doll": 68, "Shared Animosity": 68, "Warren Warleader": 68,
    "Captain Janeway, Endgame": 68, "Captain James T. Kirk": 68,
    "U.S.S. Enterprise-A, Free Spirit": 68, "Kaya, Geist Hunter": 66,
    "The Caretaker": 66, "Marath, Will of the Wild": 66, "Welcoming Vampire": 66,
    "Mentor of the Meek": 64, "Cryptolith Rite": 66, "Springleaf Parade": 60,
    "Skullclamp": 62, "Commander's Sphere": 58, "Chromatic Lantern": 58,
    "Dreamshackle Geist": 56, "Pip-Boy 3000": 56, "Warp Speed": 52,
    "Curse of Opulence": 50, "Jeska's Will": 46,
}
for _n in FILLER:
    PRIORITY[_n] = 30
LANDFALL = {"Retreat to Emeria", "Retreat to Hagra", "Retreat to Kazandu",
            "M'Ress, Crew Coordinator", "Shuttlecraft Galileo"}
# Cards that turn tokens into damage on their own: the chat's goldfish games
# won when one of these showed up by turn 6.
DAMAGE = {"Purphoros, God of the Forge", "Impact Tremors", "Molten Gatekeeper",
          "Arabella, Abandoned Doll", "Shared Animosity", "Elim Garak, Simple Tailor",
          "Warleader's Call", "Slash, Reptile Rampager"}


class Cr:
    __slots__ = ("name", "base", "types", "change", "token", "sick", "tapped", "counters")

    def __init__(self, name, base, types, token=False, change=False):
        self.name, self.base, self.types = name, base, frozenset(types)
        self.token, self.change = token, change
        self.sick, self.tapped, self.counters = True, False, 0

    def officer(self):
        return self.change or "Officer" in self.types


class Src:
    """One mana. kind: land, rock, dork, cre (Cryptolith / Springleaf), treasure,
    gold, temp (Jeska's Will). Spent ones are marked used."""
    __slots__ = ("colors", "rank", "kind", "ref", "used", "officer_only")

    def __init__(self, colors, rank, kind, ref=None, officer_only=False):
        self.colors, self.rank, self.kind, self.ref = colors, rank, kind, ref
        self.used, self.officer_only = False, officer_only


class Game:
    def __init__(self, hand, lib, opts, rng):
        self.hand = list(hand)
        self.lib = list(reversed(lib))       # top of library = end of list
        self.o = opts
        self.rng = rng
        self.opp = [OPP_LIFE] * OPPS
        self.life = 40
        self.lands = []                      # [name, colors, tapped]
        self.perms = {}                      # noncreature permanents: name -> count
        self.crs = []
        self.treasure = 0
        self.gold = 0
        self.kaya = None
        self.sisko = None                    # turn Sisko came down
        self.first_dmg = None                # turn a DAMAGE card first hit the table
        self.pip = None                      # creature Pip-Boy is on
        self.turn = 0
        self.log = []
        self.stats = {"dil": [], "tokens": 0, "drawn": 0, "lands_t4": 0, "dmg": []}

    # ------------------------------------------------------------ helpers
    def has(self, n):
        return self.perms.get(n, 0)

    def say(self, s):
        if self.o.get("verbose"):
            self.log.append(f"T{self.turn}: {s}")

    def draw(self, n=1):
        for _ in range(n):
            if self.lib:
                self.hand.append(self.lib.pop())
                self.stats["drawn"] += 1

    def alive(self):
        return [i for i in range(OPPS) if self.opp[i] > 0]

    def drain(self, n):
        if n <= 0:
            return
        for i in self.alive():
            self.opp[i] -= n

    def combat_damage(self, d):
        """Pour combat damage into the highest life total: killing all three
        is the goal, and drains hit everyone alive, so even them out."""
        while d > 0 and self.alive():
            al = self.alive()
            hi = max(al, key=lambda i: self.opp[i])
            others = [self.opp[i] for i in al if i != hi]
            step = max(1, self.opp[hi] - (max(others) if others else 0))
            step = min(step, d)
            self.opp[hi] -= step
            d -= step

    def officers(self):
        return sum(1 for c in self.crs if c.officer())

    # ------------------------------------------------------------ mana
    def lantern(self):
        return self.has("Chromatic Lantern") > 0

    def add_land_src(self, name, colors):
        officer_only = name == "Secluded Courtyard"
        self.pool.append(Src(ANY if self.lantern() else colors, 0, "land", name, officer_only))

    def build_pool(self):
        self.pool = []
        for ln in self.lands:
            if not ln[2]:
                self.add_land_src(ln[0], ln[1])
        for n, k in self.perms.items():
            if n in ROCKS:
                for _ in range(k):
                    if n == "Sol Ring":
                        self.pool += [Src("", 0, "rock"), Src("", 0, "rock")]
                    else:
                        self.pool.append(Src(ANY, 0, "rock"))
        cre = self.has("Cryptolith Rite")
        parade = self.has("Springleaf Parade")
        for c in self.crs:
            if c.sick or c.tapped:
                continue
            if c.name in DORKS:
                self.pool.append(Src(ANY, 0, "dork", c))
            elif cre or (parade and c.token):
                self.pool.append(Src(ANY, 1, "cre", c))
        for _ in range(self.treasure):
            self.pool.append(Src(ANY, 2, "treasure"))
        for _ in range(self.gold):
            self.pool.append(Src(ANY, 2, "gold"))

    def free(self):
        return [s for s in self.pool if not s.used and not (s.kind == "cre" and s.ref.tapped)]

    def mana(self):
        return len(self.free())

    def plan(self, generic, pips, officer=False):
        srcs = self.free()

        def cols(s):
            if s.officer_only and not officer:
                return ""
            return s.colors

        need = [c for c, k in pips.items() for _ in range(k)]
        need.sort(key=lambda c: sum(1 for s in srcs if c in cols(s)))
        used = set()
        for c in need:
            best = None
            for i, s in enumerate(srcs):
                if i in used or c not in cols(s):
                    continue
                key = (s.rank, len(cols(s)))
                if best is None or key < best[0]:
                    best = (key, i)
            if best is None:
                return None
            used.add(best[1])
        rest = sorted((i for i in range(len(srcs)) if i not in used),
                      key=lambda i: (srcs[i].rank, len(cols(srcs[i]))))
        if len(rest) < generic:
            return None
        used.update(rest[:generic])
        return [srcs[i] for i in used]

    def pay(self, generic, pips, officer=False):
        p = self.plan(generic, pips, officer)
        if p is None:
            return False
        for s in p:
            s.used = True
            if s.kind == "cre":
                s.ref.tapped = True
            elif s.kind == "treasure":
                self.treasure -= 1
            elif s.kind == "gold":
                self.gold -= 1
        return True

    def can(self, name, extra=0):
        g, p, x = COST[name]
        return self.plan(g + extra, p, name in OFFICER_SPELLS) is not None

    # ------------------------------------------------------------ events
    def dilemma(self, n=1):
        for _ in range(n):
            self.dil += 1
            if self.has_cr("Elim Garak, Simple Tailor"):
                self.drain(2 * self.has_cr("Elim Garak, Simple Tailor"))
            if self.has_cr("Seven of Nine"):
                self.draw(self.has_cr("Seven of Nine"))

    def has_cr(self, n):
        return sum(1 for c in self.crs if c.name == n)

    def token(self, kind, n=1, sick=True):
        mult = 2 if self.kaya_double else 1
        made = []
        for _ in range(n * mult):
            if kind == "officer":
                c = Cr("Officer", 1, {"Officer"}, token=True)
            elif kind == "soldier":
                c = Cr("Soldier", 1, {"Soldier"}, token=True)
            elif kind == "kor":
                c = Cr("Kor Ally", 1, {"Kor", "Ally"}, token=True)
            elif kind == "rabbit":
                c = Cr("Rabbit", 1, {"Rabbit"}, token=True)
            elif kind == "mutant":
                c = Cr("Mutant", 2, {"Mutant"}, token=True)
            elif kind == "elemental":
                c = Cr("Elemental", 1, {"Elemental"}, token=True)
            elif kind == "merc":
                c = Cr("Shapeshifter", 3, set(), token=True, change=True)
            elif kind == "shifter":
                c = Cr("Shapeshifter", 1, set(), token=True, change=True)
            else:
                raise ValueError(kind)
            self.stats["tokens"] += 1
            made.append(c)
            self.enter(c)
        return made

    def enter(self, cr):
        """A creature enters: every 'whenever a creature enters' card."""
        self.crs.append(cr)
        others = [c for c in self.crs if c is not cr]
        dmg = 2 * self.has("Purphoros, God of the Forge") + self.has("Impact Tremors")
        dmg += self.has("Warleader's Call")
        dmg += sum(1 for c in others if c.name == "Molten Gatekeeper")
        dmg += sum(2 for c in others if c.name == "Slash, Reptile Rampager")
        self.drain(dmg)
        for c in others:
            if c.name in ("Gala Greeters", "Lita, Little Orphan Amphibian"):
                used = self.alliance.setdefault(id(c), 0)
                if used < 3:
                    # Gala: Treasure (tapped), counter, life. Lita: counter, Food, scry.
                    self.alliance[id(c)] = used + 1
                    if c.name == "Gala Greeters" and used == 0:
                        self.new_treasure_tapped += 1
                    elif (c.name == "Gala Greeters") == (used == 1):
                        c.counters += 1
                    self.dilemma()
        if self.has_cr("Captain Kathryn Janeway"):
            for _ in range(self.has_cr("Captain Kathryn Janeway")):
                if self.lib and is_land(self.lib[-1]):
                    self.hand.append(self.lib.pop())
                else:
                    cr.counters += 1
        power = cr.base + cr.counters
        if power <= 2 and not self.vampire_used and any(
                c.name == "Welcoming Vampire" for c in others):
            self.vampire_used = True
            self.draw()
        if self.has("Kindred Discovery") and cr.officer():
            self.draw(self.has("Kindred Discovery"))
        if self.phase != "main1" and power <= 2:
            for c in others:
                if c.name == "Mentor of the Meek" and len(self.hand) < 6 and self.pay(1, {}):
                    self.draw()

    def landfall(self):
        for _ in range(self.has("Retreat to Emeria")):
            self.dilemma()
            self.token("kor")
        for _ in range(self.has("Retreat to Hagra")):
            self.dilemma()
            self.drain(1)
        for _ in range(self.has("Retreat to Kazandu")):
            self.dilemma()
            tgt = [c for c in self.crs if c.name == "Marath, Will of the Wild"] or self.crs
            if tgt:
                tgt[0].counters += 1
        for c in list(self.crs):
            if c.name == "M'Ress, Crew Coordinator":
                self.token("officer", 2)
        for _ in range(self.has("Shuttlecraft Galileo")):
            self.token("officer")

    def put_land(self, name, tapped=None):
        colors, t, _ = LAND_INFO[name]
        if tapped is None:
            tapped = t
        if self.has("Warp Speed"):
            tapped = False
        if name in SHOCK:
            self.life -= 2
        if name in SAC_LAND:
            self.landfall()                  # the land itself enters first
            want = [b for b in SAC_LAND[name] if b in self.lib]
            if want:
                b = self.pick_basic(want)
                self.lib.remove(b)
                self.put_land(b, tapped=True)
                self.life += 1
            return
        self.lands.append([name, colors, tapped])
        if not tapped:
            self.add_land_src(name, colors)
        self.landfall()

    def pick_basic(self, names):
        have = "".join(ln[1] for ln in self.lands)
        return min(names, key=lambda b: (have.count(BASIC[b]) if b in BASIC else 9, b))

    def search(self, types, tapped):
        """Ramp spell: put the best land with one of these basic types into play."""
        have = "".join(ln[1] for ln in self.lands) + ("W" * 9 if self.lantern() else "")
        cands = [n for n in set(self.lib)
                 if is_land(n) and any(t in LAND_INFO[n][2] for t in types)]
        if not cands:
            return
        # Most new colors first, then lands that don't enter tapped on their own.
        best = max(cands, key=lambda n: (sum(1 for c in LAND_INFO[n][0] if c not in have),
                                        len(LAND_INFO[n][0]), not LAND_INFO[n][1], n))
        self.lib.remove(best)
        self.rng.shuffle(self.lib)
        self.put_land(best, tapped=tapped or LAND_INFO[best][1])

    # ------------------------------------------------------------ casting
    def castable(self, name):
        if name in DEAD or name not in COST or is_land(name):
            return False
        if name in FODDER:
            return False
        if name == "Akroma's Will" or name == "Exsanguinate":
            return False
        if name == "Springleaf Parade":
            return self.can(name, extra=2)
        if name == "Jeska's Will":
            return self.sisko_on() and self.can(name) and len(self.hand) >= 3
        if name in ("Farseek", "Nature's Lore", "Three Visits"):
            types = ("Forest",) if name != "Farseek" else ("Plains", "Island", "Swamp", "Mountain")
            if not any(is_land(n) and any(t in LAND_INFO[n][2] for t in types) for n in self.lib):
                return False
        return self.can(name)

    def prio(self, n):
        if n == COMMANDER and self.o.get("sisko_first"):
            return 99
        return PRIORITY.get(n, 0)

    def sisko_on(self):
        return any(c.name == COMMANDER for c in self.crs)

    def cast_loop(self, only=None, min_prio=0):
        while True:
            opts = [n for n in set(self.hand + self.impulse) if
                    (only is None or n in only) and self.prio(n) >= min_prio
                    and self.castable(n)]
            if not self.sisko_on() and self.sisko is None and (only is None or COMMANDER in only) \
                    and self.can(COMMANDER):
                opts.append(COMMANDER)
            if not opts:
                return
            n = max(opts, key=lambda n: (self.prio(n), MV.get(n, 0), n))
            g, p, x = COST[n]
            extra = 0
            if n == "Springleaf Parade":
                extra = self.mana() - g - sum(p.values())
            if not self.pay(g + extra, p, n in OFFICER_SPELLS):
                return
            if n != COMMANDER:
                (self.impulse if n in self.impulse else self.hand).remove(n)
            self.cast(n, x=extra)

    def cast(self, n, x=0, free=False):
        """Cast triggers, then the card itself."""
        creature = n in CREATURE
        if creature or n in SPACECRAFT:
            for c in list(self.crs):
                if c.name == "Captain Jean-Luc Picard":
                    self.token("officer")
        if not creature:
            for c in list(self.crs):
                if c.name == "Academy Instructor":
                    self.token("officer")
                elif c.name == "Third Path Iconoclast":
                    self.token("soldier")
        self.say(f"cast {n}" + (" (free)" if free else ""))
        self.resolve(n, x)

    def resolve(self, n, x=0):
        if n in CREATURE:
            base, types = CREATURE[n]
            cr = Cr(n, base, types)
            if n == "Marath, Will of the Wild":
                cr.counters = 3
            if n == COMMANDER:
                self.sisko = self.sisko or self.turn
            self.enter(cr)
            if n == "Captain James T. Kirk":
                self.kirk(cr)
            if n == "Warren Warleader" and self.pay(2, {}):
                self.token_copy_warren()
            if n in DAMAGE:
                self.first_dmg = self.first_dmg or self.turn
            return
        if n in ROCKS or n == "Sol Ring":
            self.perms[n] = self.has(n) + 1
            if n == "Sol Ring":
                self.pool += [Src("", 0, "rock"), Src("", 0, "rock")]
            else:
                self.pool.append(Src(ANY, 0, "rock"))
            if n == "Chromatic Lantern":
                for s in self.pool:
                    if s.kind == "land":
                        s.colors = ANY
            return
        if n == "Farseek":
            self.search(("Plains", "Island", "Swamp", "Mountain"), tapped=True)
            return
        if n in ("Nature's Lore", "Three Visits"):
            self.search(("Forest",), tapped=False)
            return
        if n == "Jeska's Will":
            self.dilemma()
            for _ in range(OPP_HAND):
                self.pool.append(Src("R", 0, "temp"))
            for _ in range(3):
                if self.lib:
                    self.impulse.append(self.lib.pop())
            return
        if n == "Springleaf Parade":
            self.perms[n] = self.has(n) + 1
            self.token("shifter", x)
            return
        if n in SPACECRAFT:
            self.perms[n] = self.has(n) + 1
            if n == "U.S.S. Enterprise-A, Free Spirit":
                self.token("officer", 3)
            return
        if n == "Kaya, Geist Hunter":
            self.kaya = 3
            return
        if n in FODDER:
            self.dilemma()
            if n == "Witherbloom Charm":
                tok = [c for c in self.crs if c.token and c.tapped] or [c for c in self.crs if c.token]
                if tok:
                    self.crs.remove(tok[0])
                    self.draw(2)
            return
        if n == "Akroma's Will":
            self.dilemma()
            return
        if n == "Warp Speed":
            self.perms[n] = self.has(n) + 1
            basics = [b for b in BASIC if b in self.lib]
            if basics:
                b = self.pick_basic(basics)
                self.lib.remove(b)
                self.hand.append(b)
            return
        if n == "Skullclamp":
            self.perms[n] = self.has(n) + 1
            return
        # Every other noncreature permanent just sits there and is read by name.
        self.perms[n] = self.has(n) + 1
        if n in DAMAGE:
            self.first_dmg = self.first_dmg or self.turn

    def token_copy_warren(self):
        c = Cr("Warren Warleader", 1, {"Rabbit", "Knight"}, token=True)
        self.stats["tokens"] += 1
        self.enter(c)

    def kirk(self, cr):
        """Kirk enters or attacks: choose a mode (all three with an empty hand)."""
        self.dilemma()
        self.token("officer")
        if not self.hand:
            self.draw()
            self.kirk_pump += 1

    # ------------------------------------------------------------ lands
    def land_drop(self):
        lands = [n for n in self.hand if is_land(n)]
        if not lands:
            return False
        untapped = [n for n in lands if not LAND_INFO[n][1] or self.has("Warp Speed")]
        tapped = [n for n in lands if n not in untapped]
        have = "".join(ln[1] for ln in self.lands)

        def new_colors(n):
            return sum(1 for c in LAND_INFO[n][0] if c not in have)

        pick = None
        if untapped and tapped:
            # Play untapped only if one more mana now lets you cast something.
            self.pool.append(Src(ANY, 0, "probe"))
            now_more = any(self.castable(n) for n in set(self.hand) if PRIORITY.get(n, 0) >= 50) \
                or (self.sisko is None and self.can(COMMANDER))
            self.pool.pop()
            before = any(self.castable(n) for n in set(self.hand) if PRIORITY.get(n, 0) >= 50) \
                or (self.sisko is None and self.can(COMMANDER))
            if now_more and not before:
                pick = max(untapped, key=lambda n: (new_colors(n), len(LAND_INFO[n][0]), n))
        if pick is None:
            pool = tapped or untapped
            pick = max(pool, key=lambda n: (n in SAC_LAND and self.landfall_count() > 0,
                                            new_colors(n), len(LAND_INFO[n][0]), n))
        self.hand.remove(pick)
        self.say(f"land {pick}")
        self.put_land(pick)
        return True

    def landfall_count(self):
        return sum(self.has(n) for n in LANDFALL) + self.has_cr("M'Ress, Crew Coordinator")

    # ------------------------------------------------------------ the turn
    def run(self, turns):
        res = {"win": None}
        for t in range(1, turns + 1):
            self.turn = t
            self.play_turn()
            self.say(f"end: opponents {self.opp}, {len(self.crs)} creatures "
                     f"({self.officers()} Officers), {len(self.lands)} lands, hand {len(self.hand)}")
            dealt = sum(OPP_LIFE - max(0, v) for v in self.opp)
            self.stats["dmg"].append(dealt)
            self.stats["dil"].append(self.dil)
            if t == 4:
                self.stats["lands_t4"] = len(self.lands)
            if not self.alive() and res["win"] is None:
                res["win"] = t
                break
        res.update(self.stats)
        res["sisko"] = self.sisko or 99
        res["first_dmg"] = self.first_dmg or 99
        res["log"] = self.log
        return res

    def play_turn(self):
        self.dil = 0
        self.alliance = {}
        self.vampire_used = False
        self.kaya_double = False
        self.kirk_pump = 0
        self.impulse = []
        self.new_treasure_tapped = 0
        self.phase = "main1"
        for c in self.crs:
            c.sick = False
            c.tapped = False
        for ln in self.lands:
            ln[2] = False
        self.draw()
        self.build_pool()
        # Upkeep: Etherwrought Page drains 1.
        for _ in range(self.has("Etherwrought Page")):
            self.dilemma()
            self.drain(1)
        # First main phase: Black Market Connections.
        for _ in range(self.has("Black Market Connections")):
            self.dilemma()
            self.treasure += 1
            self.pool.append(Src(ANY, 2, "treasure"))
            if self.life > 12:
                self.life -= 3
                self.draw()
            if self.life > 12:
                self.life -= 3
                self.token("merc")
        drops = 1 + self.has_cr("Captain Kathryn Janeway")
        # Landfall cards first if they're castable before the land drop.
        self.cast_loop(only=LANDFALL | {"Captain Kathryn Janeway"})
        for _ in range(drops):
            if self.land_drop():
                drops -= 1
            self.cast_loop()
        for n in list(self.impulse):
            if is_land(n) and drops > 0:
                self.impulse.remove(n)
                self.put_land(n)
                drops -= 1
        self.cast_loop()
        self.combat()
        self.phase = "main2"
        self.main2()
        self.phase = "end"
        self.end_step()

    def combat(self):
        # Dreamshackle Geist: "doesn't untap" on one of your untapped creatures.
        self.dilemma(self.has_cr("Dreamshackle Geist"))
        # Pip-Boy: equip a creature that can attack.
        if self.has("Pip-Boy 3000") and (self.pip is None or self.pip not in self.crs):
            ready = [c for c in self.crs if not c.sick and not c.tapped and c.name != COMMANDER
                     and c.name not in DORKS]
            if ready and self.pay(2, {}):
                self.pip = max(ready, key=lambda c: c.base + c.counters)
        att = [c for c in self.crs if not c.sick and not c.tapped and c.name != COMMANDER
               and c.name not in DORKS and self.power(c) > 0]
        if not att:
            return
        for c in att:
            c.tapped = True                  # attacking taps them: no mana from them now
        # "Whenever you attack" and attack triggers.
        pump = 0
        for c in [c for c in self.crs if c.name == "Warren Warleader"]:
            self.dilemma()
            if len(att) >= 4:
                pump += 1
            else:
                r = self.token("rabbit")
                for t in r:
                    t.tapped = True
                att += r
        for _ in range(self.has("Stable Wormhole")):
            self.put_land("New Planet")
        if self.has("Curse of Opulence"):
            self.gold += 1
            self.pool.append(Src(ANY, 2, "gold"))
        for c in [c for c in att if c.name == "Captain James T. Kirk"]:
            self.kirk(c)
        for c in [c for c in att if c.name == "Slash, Reptile Rampager"]:
            self.token("mutant")
        for c in [c for c in att if c.name == "Arabella, Abandoned Doll"]:
            self.drain(sum(1 for x in self.crs if self.power(x) <= 2))
        if self.pip in att:
            self.dilemma()
            spent = [s for s in self.pool if s.kind == "land" and s.used]
            for s in spent[:2]:                  # Check Map: untap two lands
                s.used = False
        if self.has("Kindred Discovery"):
            self.draw(self.has("Kindred Discovery") * sum(1 for c in att if c.officer()))
        # Purphoros: spare mana into +1/+0.
        if self.has("Purphoros, God of the Forge") and len(att) >= 4:
            while self.pay(2, {"R": 1}):
                pump += 1
        pump += self.kirk_pump
        dmg = self.attack_damage(att, pump)
        self.say(f"attack with {len(att)} for {dmg}")
        if "Akroma's Will" in self.hand and self.can("Akroma's Will"):
            need = sum(max(0, v) for v in self.opp)
            lethal_now = dmg >= need
            if (not lethal_now and 2 * dmg >= need) or (self.turn >= 7 and dmg >= 12):
                self.hand.remove("Akroma's Will")
                g, p, _ = COST["Akroma's Will"]
                self.pay(g, p)
                self.cast("Akroma's Will")
                dmg *= 2
        self.combat_damage(dmg)
        if any(c.name == "Captain Janeway, Endgame" for c in self.crs):
            hits = min(len(self.alive()) or 1, sum(1 for c in att if c.officer()))
            for _ in range(hits * self.has_cr("Captain Janeway, Endgame")):
                self.draw()
                self.token("officer")

    def power(self, c):
        p = c.base + c.counters
        if c.name == "Academy Instructor":
            p += sum(1 for x in self.crs if x.token and x.officer())
        p += sum(1 for x in self.crs if x.name == "Captain Jean-Luc Picard" and x is not c)
        p += self.has("Warleader's Call")
        return p

    def attack_damage(self, att, pump):
        total = sum(self.power(c) + pump for c in att)
        if self.has("Shared Animosity"):
            sig = {}
            for c in att:
                key = "*" if c.change else c.types
                sig[key] = sig.get(key, 0) + 1
            chg = sig.get("*", 0)
            for c in att:
                if c.change:
                    share = len(att) - 1
                elif not c.types:
                    share = chg
                else:
                    share = sum(k for t, k in sig.items() if t != "*" and t & c.types) - 1 + chg
                total += share * self.has("Shared Animosity")
        return total

    def main2(self):
        # Picard: tap seven Officers that didn't attack, fetch a Spacecraft.
        if self.has_cr("Captain Jean-Luc Picard"):
            free_off = [c for c in self.crs if c.officer() and not c.tapped]
            ship = next((s for s in SPACECRAFT if s in self.lib), None)
            if ship and len(free_off) >= 7:
                for c in free_off[:7]:
                    c.tapped = True
                self.lib.remove(ship)
                self.say(f"Picard fetches {ship}")
                if ship == "U.S.S. Enterprise-A, Free Spirit":
                    self.crs.append(Cr(ship, 5, set()))
                    self.token("officer", 3)
                else:
                    self.crs.append(Cr(ship, 3, set()))
                    self.perms[ship] = self.has(ship) + 1
        # Kaya: double the end-step tokens, or a counter on a token.
        if self.kaya is not None:
            if self.kaya >= 2 and self.dil >= 3 and self.sisko_on():
                self.kaya -= 2
                self.kaya_double = True
            else:
                self.kaya += 1
        # Sisko's ability.
        s = next((c for c in self.crs if c.name == COMMANDER and not c.sick and not c.tapped), None)
        if s:
            s.tapped = True                  # {T} is part of the cost: no mana from Sisko himself
            if not (self.officers() >= 2
                    and self.pay(2, {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}, True)):
                s.tapped = False
                s = None
        if s:
            top = [self.lib.pop() for _ in range(min(5, len(self.lib)))]
            k = self.officers()
            hits = [n for n in top if not is_land(n) and n not in DEAD and MV.get(n, 99) <= k
                    and not COST[n][2] and n not in ("Akroma's Will",)]
            self.say(f"Sisko flips {top}, casts {hits}")
            for n in sorted(hits, key=lambda n: -PRIORITY.get(n, 0)):
                self.cast(n, free=True)
        # Marath: X=1 at a time, each one a dilemma and a 1/1.
        for c in [c for c in self.crs if c.name == "Marath, Will of the Wild"]:
            while c.counters > 1 and self.pay(1, {}):
                c.counters -= 1
                self.dilemma()
                self.token("elemental")
        self.cast_loop()
        self.cast_loop(min_prio=0)
        # Exsanguinate: when it kills everyone left, or for 8 or more.
        if "Exsanguinate" in self.hand:
            x = self.mana() - 2
            need = max([self.opp[i] for i in self.alive()] or [0])
            if x >= 1 and (x >= need or x >= 8) and self.pay(x, {"B": 2}):
                self.hand.remove("Exsanguinate")
                self.cast("Exsanguinate")
                self.drain(x)
        # Modal instants for one more dilemma, if something pays off dilemmas.
        if not self.o.get("hold_interaction") and (
                self.sisko_on() or self.has_cr("Elim Garak, Simple Tailor")
                or self.has_cr("Seven of Nine") or self.has_cr("The Caretaker")):
            for n in sorted((n for n in self.hand if n in FODDER), key=lambda n: MV[n]):
                if FODDER[n] and not self.crs:
                    continue
                g, p, _ = COST[n]
                extra = 1 if n == "Final Showdown" else 0
                if self.pay(g + extra, p):
                    self.hand.remove(n)
                    self.cast(n)
        # Skullclamp: a spare token and {1} for two cards.
        if self.has("Skullclamp"):
            while len(self.hand) < 5:
                tok = [c for c in self.crs if c.token and c.base + c.counters <= 1]
                if not tok or not self.pay(1, {}):
                    break
                self.crs.remove(tok[0])
                self.draw(2)

    def end_step(self):
        if self.has_cr("The Caretaker") and self.dil > 0:
            # Free nonland card off an opponent's library: half creatures.
            if self.rng.random() < 0.45:
                self.cast_generic(creature=True)
            else:
                self.cast_generic(creature=False)
        n = self.dil if self.sisko_on() else 0
        if n:
            self.say(f"Sisko end step: {self.dil} dilemmas" + (" x2 (Kaya)" if self.kaya_double else ""))
            self.token("officer", n)
        self.treasure += self.new_treasure_tapped
        # Cleanup: discard down to seven, dead cards and extra lands first.
        while len(self.hand) > HAND_LIMIT:
            nl = sum(1 for n in self.hand if is_land(n))

            def worst(n):
                if n in DEAD:
                    return 0
                if is_land(n) and nl > 2:
                    return 1
                if n in FILLER:
                    return 2
                return 3 + PRIORITY.get(n, 0) / 100

            self.hand.remove(min(self.hand, key=worst))

    def cast_generic(self, creature):
        for c in list(self.crs):
            if creature and c.name == "Captain Jean-Luc Picard":
                self.token("officer")
            if not creature and c.name == "Academy Instructor":
                self.token("officer")
            if not creature and c.name == "Third Path Iconoclast":
                self.token("soldier")
        if creature:
            self.enter(Cr("Stolen creature", 3, {"Stolen"}))


# ------------------------------------------------------------------ deck and mulligans

def read_list(path):
    deck = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        k, name = line.split(" ", 1)
        name = re.sub(r"\s*\(.*$", "", name).strip()    # drop Moxfield set codes
        if name == COMMANDER:
            continue
        deck += [name] * int(k)
    return deck


def proxy(n):
    """What the curve video's keep rule sees: lands, ramp, or a spell."""
    if is_land(n):
        return (TAPLAND if LAND_INFO[n][1] else LAND, 0)
    if n == "Sol Ring":
        return (SOL, 1)
    if n in ("Arcane Signet", "S.H.I.E.L.D. Spy Satellite", "Ornithopter of Paradise"):
        return (ROCK, 2)
    if n in ("Birds of Paradise", "Xenobotanist"):
        return (DORK, 1)
    if n in ("Farseek", "Nature's Lore", "Three Visits"):
        return (GROWTH, 2)
    return (SPELL, MV.get(n, 3))


def mulligan(deck, rng):
    """curve.py's mulligan, with real cards behind its proxies."""
    mulls = 0
    while True:
        lib = deck[:]
        rng.shuffle(lib)
        hand, lib = lib[:7], lib[7:]
        to_bottom = max(0, mulls - 1)
        ph = [proxy(n) for n in hand]
        if to_bottom >= 4 or keep_rule(ph, mulls, to_bottom):
            kept_p = bottom_cards(ph, to_bottom)
            left = list(hand)
            kept = []
            for p in kept_p:
                n = next(n for n in left if proxy(n) == p)
                left.remove(n)
                kept.append(n)
            return kept, lib + left, mulls
        mulls += 1


def check(deck):
    unknown = sorted({n for n in deck if n not in CARDS})
    if unknown:
        raise SystemExit(f"Not in cards.json: {unknown}. Add them with fetch_cards.py.")
    if len(deck) != 99:
        raise SystemExit(f"{len(deck)} cards in the 99, need 99.")


def swap(deck, swaps):
    deck = list(deck)
    for s in swaps or []:
        out, _, inn = s.partition("=")
        out, inn = out.strip(), inn.strip()
        if out not in deck:
            raise SystemExit(f"{out!r} isn't in the deck")
        deck[deck.index(out)] = inn or BLANK   # same slot, so the same shuffles
    return deck


def deck_test(deck, games=20000, seed=1, turns=TURNS, hold_interaction=False,
              sisko_first=False, verbose=False):
    """Whole games of one 99. sisko_first: cast Sisko before 2-mana ramp."""
    check(deck)
    rng = random.Random(seed)
    play_rng = random.Random(seed + 7919)       # searches and the Caretaker's flips
    opts = {"hold_interaction": hold_interaction, "sisko_first": sisko_first,
            "verbose": verbose}
    s = {}
    wins = []
    logs = []

    def add(k, v):
        s[k] = s.get(k, 0) + v

    for g in range(games):
        h, lib, m = mulligan(deck, rng)
        r = Game(h, lib, opts, play_rng).run(turns)
        add("mulls", m)
        w = r["win"]
        if w:
            wins.append(w)
        for t in range(5, turns + 1):
            add(f"win_t{t}", 1 if w and w <= t else 0)
        dmg = r["dmg"] + [OPP_LIFE * OPPS] * (turns - len(r["dmg"]))
        for t in (4, 6, 7, 8, 10):
            if t <= turns:
                add(f"dmg_t{t}", dmg[t - 1])
        dil = r["dil"] + [0] * (turns - len(r["dil"]))
        add("dil_t1_t6", sum(dil[:6]))
        add("sisko_turn", min(r["sisko"], turns + 1))
        add("sisko_by_t3", r["sisko"] <= 3)
        add("dmg_card_by_t6", r["first_dmg"] <= 6)
        add("win_t8_if_dmg_card_t6", (w is not None and w <= 8) if r["first_dmg"] <= 6 else 0)
        add("win_t8_no_dmg_card_t6", (w is not None and w <= 8) if r["first_dmg"] > 6 else 0)
        add("lands_t4", r["lands_t4"])
        add("tokens", r["tokens"])
        add("drawn", r["drawn"])
        if verbose and g < 3:
            logs.append(r["log"])
    n = float(games)
    out = {k: v / n for k, v in s.items()}
    a = s["dmg_card_by_t6"]
    out["win_t8_if_dmg_card_t6"] = s["win_t8_if_dmg_card_t6"] / a if a else 0
    out["win_t8_no_dmg_card_t6"] = s["win_t8_no_dmg_card_t6"] / (games - a) if games - a else 0
    out["avg_win_turn"] = sum(wins) / len(wins) if wins else None
    out["games"] = games
    out["turns"] = turns
    if verbose:
        out["logs"] = logs
    return out


ROWS = [("Win (all 3 dead) by turn 6", "win_t6", "{:.1%}"),
        ("Win by turn 7", "win_t7", "{:.1%}"),
        ("Win by turn 8", "win_t8", "{:.1%}"),
        ("Win by turn 9", "win_t9", "{:.1%}"),
        ("Win by turn 10", "win_t10", "{:.1%}"),
        ("Average winning turn", "avg_win_turn", "{:.2f}"),
        ("Damage dealt by turn 6 (of 120)", "dmg_t6", "{:.0f}"),
        ("Damage dealt by turn 8 (of 120)", "dmg_t8", "{:.0f}"),
        ("Sisko cast on turn", "sisko_turn", "{:.2f}"),
        ("Sisko out by turn 3", "sisko_by_t3", "{:.1%}"),
        ("Dilemmas, turns 1-6", "dil_t1_t6", "{:.1f}"),
        ("Damage card out by turn 6", "dmg_card_by_t6", "{:.1%}"),
        ("  win by T8 when it was", "win_t8_if_dmg_card_t6", "{:.1%}"),
        ("  win by T8 when it wasn't", "win_t8_no_dmg_card_t6", "{:.1%}"),
        ("Lands in play on turn 4", "lands_t4", "{:.2f}"),
        ("Average mulligans", "mulls", "{:.2f}")]


def fmt(f, v):
    return "-" if v is None else f.format(v)


def show(r, label=""):
    print(f"{label}{r['games']:,} games to turn {r['turns']}, 3 goldfish opponents at 40.\n")
    for lab, k, f in ROWS:
        if k in r:
            print(f"{lab:34}{fmt(f, r[k]):>9}")


def show_compare(a, b, la, lb):
    print(f"{a['games']:,} games each, same shuffles, to turn {a['turns']}.\n")
    print(f"{'':34}{la[:12]:>12}{lb[:12]:>12}{'Change':>9}")
    for lab, k, f in ROWS:
        if k not in a:
            continue
        va, vb = a[k], b[k]
        if va is None or vb is None:
            d = "-"
        elif "%" in f:
            d = f"{(vb - va) * 100:+.1f}"
        else:
            d = f"{vb - va:+.2f}"
        print(f"{lab:34}{fmt(f, va):>12}{fmt(f, vb):>12}{d:>9}")


def card_roles():
    """One line per card: how the sim plays it."""
    deck = read_list(os.path.join(HERE, "decklist.txt"))
    seen = []
    for n in [COMMANDER] + deck:
        if n in seen:
            continue
        seen.append(n)
        if is_land(n):
            c, t, ty = LAND_INFO[n]
            role = "land, " + (c or "fetches a basic") + (", enters tapped" if t else "")
        elif n in DEAD:
            role = "held: nothing to do in a goldfish game"
        elif n in FODDER:
            role = "cast in main 2 for a dilemma when something pays off dilemmas"
        elif n in FILLER:
            role = "cast with spare mana for the cast and enter triggers"
        elif n in ROCKS or n in DORKS or n in ("Farseek", "Nature's Lore", "Three Visits"):
            role = "ramp"
        elif n in DAMAGE:
            role = "damage engine"
        elif n == "Akroma's Will":
            role = "finisher: doubles combat damage when that kills, or for 12+ from turn 7"
        elif n == "Exsanguinate":
            role = "finisher: when X kills everyone left, or X is 8+"
        else:
            role = f"engine, priority {PRIORITY.get(n, 0)}"
        print(f"{n:38}{role}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play the list")
    d.add_argument("--list", default=os.path.join(HERE, "decklist.txt"))
    d.add_argument("--swap", action="append", help='"Card out=Card in" (repeatable)')
    d.add_argument("--compare", action="store_true", help="the list with and without the swaps")
    d.add_argument("--hold-interaction", action="store_true",
                   help="never cast modal removal just to face a dilemma")
    d.add_argument("--sisko-first", action="store_true",
                   help="cast Sisko before 2-mana ramp (default: ramp first)")
    d.add_argument("--turns", type=int, default=TURNS)
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--log", action="store_true", help="print the first game turn by turn")
    d.add_argument("--json", action="store_true")
    sub.add_parser("cards", help="how the sim reads each card")
    a = ap.parse_args()
    if a.mode == "cards":
        card_roles()
        sys.exit()
    base = read_list(a.list)
    new = swap(base, a.swap)
    kw = dict(games=a.games, seed=a.seed, turns=a.turns, hold_interaction=a.hold_interaction,
              sisko_first=a.sisko_first, verbose=a.log)
    if a.compare:
        ra, rb = deck_test(base, **kw), deck_test(new, **kw)
        if a.json:
            print(json.dumps({"before": ra, "after": rb}, indent=2))
        else:
            show_compare(ra, rb, "Before", "After")
    else:
        r = deck_test(new, **kw)
        if a.log:
            for line in r.pop("logs")[0]:
                print(line)
            print()
        print(json.dumps(r, indent=2) if a.json else "", end="")
        if not a.json:
            show(r)
