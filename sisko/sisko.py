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
OPPONENTS, OPPONENT_LIFE = 3, 40
OPPONENT_HAND_SIZE = 3    # cards in an opponent's hand for Jeska's Will (an assumption)
HAND_LIMIT = 7
ANY_COLOR = "WUBRG"
COMMANDER = "Captain Benjamin Sisko"

with open(os.path.join(HERE, "cards.json"), encoding="utf-8") as card_file:
    CARDS = json.load(card_file)


def parse_cost(mana_cost):
    """'{2}{W}{U}' -> (2, {"W": 1, "U": 1}, has_x=False)."""
    generic, colored_pips, has_x = 0, {}, False
    for symbol in re.findall(r"\{([^}]+)\}", mana_cost or ""):
        if symbol.isdigit():
            generic += int(symbol)
        elif symbol == "X":
            has_x = True
        elif symbol in ANY_COLOR:
            colored_pips[symbol] = colored_pips.get(symbol, 0) + 1
        elif symbol == "C":
            generic += 1
    return generic, colored_pips, has_x


BLANK = "Blank"       # a card that does nothing: swap a card for it to see what it's worth
CARDS[BLANK] = {"mana_cost": "", "cmc": 0, "type_line": "", "oracle_text": ""}
COST = {name: parse_cost(card["mana_cost"]) for name, card in CARDS.items()}
MANA_VALUE = {name: int(card["cmc"]) for name, card in CARDS.items()}

# ------------------------------------------------------------------ lands
# name: (colors it makes, enters tapped, basic land types)
PAIN_LANDS = {"Adarkar Wastes": "WU", "Battlefield Forge": "RW", "Brushland": "GW",
              "Caves of Koilos": "WB", "Karplusan Forest": "RG", "Llanowar Wastes": "BG",
              "Shivan Reef": "UR", "Sulfurous Springs": "BR", "Yavimaya Coast": "GU"}
SHOCK_LANDS = {"Blood Crypt": ("BR", ("Swamp", "Mountain")),
               "Breeding Pool": ("GU", ("Forest", "Island")),
               "Godless Shrine": ("WB", ("Plains", "Swamp")),
               "Hallowed Fountain": ("WU", ("Plains", "Island")),
               "Overgrown Tomb": ("BG", ("Swamp", "Forest")),
               "Sacred Foundry": ("RW", ("Mountain", "Plains")),
               "Stomping Ground": ("RG", ("Mountain", "Forest")),
               "Temple Garden": ("GW", ("Forest", "Plains")),
               "Watery Grave": ("UB", ("Island", "Swamp"))}
BASIC_LANDS = {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G"}
LAND_INFO = {name: (colors, False, ()) for name, colors in PAIN_LANDS.items()}
LAND_INFO.update({name: (colors, False, types)              # always pay 2 life
                  for name, (colors, types) in SHOCK_LANDS.items()})
LAND_INFO.update({name: (color, False, (name,)) for name, color in BASIC_LANDS.items()})
LAND_INFO.update({
    "Jetmir's Garden": ("RGW", True, ("Mountain", "Forest", "Plains")),
    "Spara's Headquarters": ("GWU", True, ("Forest", "Plains", "Island")),
    "City of Brass": (ANY_COLOR, False, ()),
    "Command Tower": (ANY_COLOR, False, ()),
    "Exotic Orchard": (ANY_COLOR, False, ()),     # goldfish opponents have every color
    "Grand Coliseum": (ANY_COLOR, True, ()),
    "Path of Ancestry": (ANY_COLOR, True, ()),
    "Secluded Courtyard": (ANY_COLOR, False, ()),  # colored mana for Officers only (below)
    "New Planet": (ANY_COLOR, True, ()),           # Stable Wormhole's token
})
# Streets of New Capenna lands: sacrifice, fetch a basic of these types, tapped.
SACRIFICE_LANDS = {"Brokers Hideout": ("Forest", "Plains", "Island"),
                   "Cabaretti Courtyard": ("Mountain", "Forest", "Plains"),
                   "Obscura Storefront": ("Plains", "Island", "Swamp")}
for _land_name in SACRIFICE_LANDS:
    LAND_INFO[_land_name] = ("", True, ())


def is_land(card_name):
    return card_name in LAND_INFO


# ------------------------------------------------------------------ creatures
# name: (power, creature types)
CREATURE_INFO = {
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
MANA_CREATURES = {"Birds of Paradise", "Xenobotanist", "Ornithopter of Paradise"}
MANA_ROCKS = {"Sol Ring": "CC", "Arcane Signet": ANY_COLOR,
              "S.H.I.E.L.D. Spy Satellite": ANY_COLOR, "Commander's Sphere": ANY_COLOR,
              "Chromatic Lantern": ANY_COLOR}
LAND_RAMP_SPELLS = ("Farseek", "Nature's Lore", "Three Visits")
SPACECRAFT = {"U.S.S. Enterprise-A, Free Spirit": 5, "Shuttlecraft Galileo": 3}
OFFICER_SPELLS = {name for name, (_, types) in CREATURE_INFO.items() if "Officer" in types}

# Cards that do nothing in a goldfish game. The sim holds them.
HELD_CARDS = {"Counterspell", "Swords to Plowshares", "Heroic Intervention", "Farewell", BLANK}
# Modal instants you can cast with no opposing targets, just to face a dilemma.
# Value: True when it needs one of your creatures as a target (Untimely
# Malfunction and Collective Resistance target your own creature).
DILEMMA_INSTANTS = {"Collective Resistance": True, "Untimely Malfunction": True,
                    "Reverse the Polarity": False, "Final Showdown": True,
                    "Witherbloom Charm": False}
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
for _filler_name in FILLER:
    PRIORITY[_filler_name] = 30
LANDFALL_CARDS = {"Retreat to Emeria", "Retreat to Hagra", "Retreat to Kazandu",
                  "M'Ress, Crew Coordinator", "Shuttlecraft Galileo"}
# Cards that turn tokens into damage on their own: the chat's goldfish games
# won when one of these showed up by turn 6.
DAMAGE_CARDS = {"Purphoros, God of the Forge", "Impact Tremors", "Molten Gatekeeper",
                "Arabella, Abandoned Doll", "Shared Animosity", "Elim Garak, Simple Tailor",
                "Warleader's Call", "Slash, Reptile Rampager"}


class Creature:
    __slots__ = ("name", "base_power", "types", "changeling", "is_token", "summoning_sick",
                 "tapped", "counters")

    def __init__(self, name, base_power, types, is_token=False, changeling=False):
        self.name, self.base_power, self.types = name, base_power, frozenset(types)
        self.is_token, self.changeling = is_token, changeling
        self.summoning_sick, self.tapped, self.counters = True, False, 0

    def is_officer(self):
        return self.changeling or "Officer" in self.types


class ManaSource:
    """One mana this turn. kind: land, rock, dork, creature_mana (Cryptolith
    Rite / Springleaf Parade), treasure, gold, temporary (Jeska's Will).
    spend_order: lower is spent first. owner: the creature that taps for it, or
    the land's name. Spent ones are marked spent."""
    __slots__ = ("colors", "spend_order", "kind", "owner", "spent", "officer_only")

    def __init__(self, colors, spend_order, kind, owner=None, officer_only=False):
        self.colors, self.spend_order, self.kind, self.owner = colors, spend_order, kind, owner
        self.spent, self.officer_only = False, officer_only


class Game:
    def __init__(self, hand, library, options, rng):
        self.hand = list(hand)
        self.library = list(reversed(library))  # top of library = end of list
        self.options = options
        self.rng = rng
        self.opponent_life = [OPPONENT_LIFE] * OPPONENTS
        self.life = 40
        self.lands = []                       # [name, colors, tapped]
        self.permanents = {}                  # noncreature permanents: name -> count
        self.creatures = []
        self.treasures = 0
        self.gold_tokens = 0
        self.kaya_loyalty = None
        self.sisko_turn = None                # turn Sisko came down
        self.first_damage_card_turn = None    # turn a DAMAGE_CARDS card first hit the table
        self.pip_boy_holder = None            # creature Pip-Boy is on
        self.turn = 0
        self.log = []
        self.stats = {"dilemmas": [], "tokens": 0, "drawn": 0, "lands_t4": 0, "damage": []}

    # ------------------------------------------------------------ helpers
    def count_permanent(self, card_name):
        return self.permanents.get(card_name, 0)

    def count_creature(self, card_name):
        return sum(1 for creature in self.creatures if creature.name == card_name)

    def note(self, message):
        if self.options.get("verbose"):
            self.log.append(f"T{self.turn}: {message}")

    def draw(self, count=1):
        for _ in range(count):
            if self.library:
                self.hand.append(self.library.pop())
                self.stats["drawn"] += 1

    def living_opponents(self):
        return [index for index in range(OPPONENTS) if self.opponent_life[index] > 0]

    def drain(self, amount):
        if amount <= 0:
            return
        for index in self.living_opponents():
            self.opponent_life[index] -= amount

    def combat_damage(self, damage):
        """Pour combat damage into the highest life total: killing all three
        is the goal, and drains hit everyone alive, so even them out."""
        while damage > 0 and self.living_opponents():
            living = self.living_opponents()
            highest = max(living, key=lambda index: self.opponent_life[index])
            others = [self.opponent_life[index] for index in living if index != highest]
            step = max(1, self.opponent_life[highest] - (max(others) if others else 0))
            step = min(step, damage)
            self.opponent_life[highest] -= step
            damage -= step

    def officer_count(self):
        return sum(1 for creature in self.creatures if creature.is_officer())

    def sisko_in_play(self):
        return any(creature.name == COMMANDER for creature in self.creatures)

    # ------------------------------------------------------------ mana
    def has_lantern(self):
        return self.count_permanent("Chromatic Lantern") > 0

    def add_land_mana(self, land_name, colors):
        officer_only = land_name == "Secluded Courtyard"
        self.mana_pool.append(ManaSource(ANY_COLOR if self.has_lantern() else colors, 0, "land",
                                         land_name, officer_only))

    def build_mana_pool(self):
        self.mana_pool = []
        for land_name, colors, tapped in self.lands:
            if not tapped:
                self.add_land_mana(land_name, colors)
        for card_name, copies in self.permanents.items():
            if card_name in MANA_ROCKS:
                for _ in range(copies):
                    if card_name == "Sol Ring":
                        self.mana_pool += [ManaSource("", 0, "rock"), ManaSource("", 0, "rock")]
                    else:
                        self.mana_pool.append(ManaSource(ANY_COLOR, 0, "rock"))
        all_creatures_tap = self.count_permanent("Cryptolith Rite")
        tokens_tap = self.count_permanent("Springleaf Parade")
        for creature in self.creatures:
            if creature.summoning_sick or creature.tapped:
                continue
            if creature.name in MANA_CREATURES:
                self.mana_pool.append(ManaSource(ANY_COLOR, 0, "dork", creature))
            elif all_creatures_tap or (tokens_tap and creature.is_token):
                self.mana_pool.append(ManaSource(ANY_COLOR, 1, "creature_mana", creature))
        for _ in range(self.treasures):
            self.mana_pool.append(ManaSource(ANY_COLOR, 2, "treasure"))
        for _ in range(self.gold_tokens):
            self.mana_pool.append(ManaSource(ANY_COLOR, 2, "gold"))

    def unspent_mana(self):
        return [source for source in self.mana_pool if not source.spent
                and not (source.kind == "creature_mana" and source.owner.tapped)]

    def mana_available(self):
        return len(self.unspent_mana())

    def plan_payment(self, generic, colored_pips, for_officer=False):
        """The mana sources that would pay this cost, or None if it can't be paid.
        Each colored pip takes the source that can make the fewest colors,
        cheapest spend_order first; generic mana takes what's left."""
        sources = self.unspent_mana()

        def usable_colors(source):
            if source.officer_only and not for_officer:
                return ""
            return source.colors

        pips_needed = [color for color, count in colored_pips.items() for _ in range(count)]
        pips_needed.sort(key=lambda color: sum(1 for source in sources
                                               if color in usable_colors(source)))
        chosen = set()
        for color in pips_needed:
            best = None
            for index, source in enumerate(sources):
                if index in chosen or color not in usable_colors(source):
                    continue
                preference = (source.spend_order, len(usable_colors(source)))
                if best is None or preference < best[0]:
                    best = (preference, index)
            if best is None:
                return None
            chosen.add(best[1])
        leftover = sorted((index for index in range(len(sources)) if index not in chosen),
                          key=lambda index: (sources[index].spend_order,
                                             len(usable_colors(sources[index]))))
        if len(leftover) < generic:
            return None
        chosen.update(leftover[:generic])
        return [sources[index] for index in chosen]

    def pay(self, generic, colored_pips, for_officer=False):
        payment = self.plan_payment(generic, colored_pips, for_officer)
        if payment is None:
            return False
        for source in payment:
            source.spent = True
            if source.kind == "creature_mana":
                source.owner.tapped = True
            elif source.kind == "treasure":
                self.treasures -= 1
            elif source.kind == "gold":
                self.gold_tokens -= 1
        return True

    def can_pay_for(self, card_name, extra_generic=0):
        generic, colored_pips, _ = COST[card_name]
        return self.plan_payment(generic + extra_generic, colored_pips,
                                 card_name in OFFICER_SPELLS) is not None

    # ------------------------------------------------------------ events
    def face_dilemma(self, count=1):
        for _ in range(count):
            self.dilemmas += 1
            if self.count_creature("Elim Garak, Simple Tailor"):
                self.drain(2 * self.count_creature("Elim Garak, Simple Tailor"))
            if self.count_creature("Seven of Nine"):
                self.draw(self.count_creature("Seven of Nine"))

    def make_tokens(self, kind, count=1):
        copies = 2 if self.kaya_doubling else 1
        made = []
        for _ in range(count * copies):
            if kind == "officer":
                token = Creature("Officer", 1, {"Officer"}, is_token=True)
            elif kind == "soldier":
                token = Creature("Soldier", 1, {"Soldier"}, is_token=True)
            elif kind == "kor":
                token = Creature("Kor Ally", 1, {"Kor", "Ally"}, is_token=True)
            elif kind == "rabbit":
                token = Creature("Rabbit", 1, {"Rabbit"}, is_token=True)
            elif kind == "mutant":
                token = Creature("Mutant", 2, {"Mutant"}, is_token=True)
            elif kind == "elemental":
                token = Creature("Elemental", 1, {"Elemental"}, is_token=True)
            elif kind == "mercenary":
                token = Creature("Shapeshifter", 3, set(), is_token=True, changeling=True)
            elif kind == "shapeshifter":
                token = Creature("Shapeshifter", 1, set(), is_token=True, changeling=True)
            else:
                raise ValueError(kind)
            self.stats["tokens"] += 1
            made.append(token)
            self.creature_enters(token)
        return made

    def creature_enters(self, new_creature):
        """A creature enters: every 'whenever a creature enters' card."""
        self.creatures.append(new_creature)
        others = [creature for creature in self.creatures if creature is not new_creature]
        damage = (2 * self.count_permanent("Purphoros, God of the Forge")
                  + self.count_permanent("Impact Tremors"))
        damage += self.count_permanent("Warleader's Call")
        damage += sum(1 for creature in others if creature.name == "Molten Gatekeeper")
        damage += sum(2 for creature in others if creature.name == "Slash, Reptile Rampager")
        self.drain(damage)
        for creature in others:
            if creature.name in ("Gala Greeters", "Lita, Little Orphan Amphibian"):
                modes_used = self.alliance_modes_used.setdefault(id(creature), 0)
                if modes_used < 3:
                    # Gala: Treasure (tapped), counter, life. Lita: counter, Food, scry.
                    self.alliance_modes_used[id(creature)] = modes_used + 1
                    is_gala = creature.name == "Gala Greeters"
                    if is_gala and modes_used == 0:
                        self.tapped_treasures_next_turn += 1
                    elif is_gala == (modes_used == 1):
                        creature.counters += 1
                    self.face_dilemma()
        for _ in range(self.count_creature("Captain Kathryn Janeway")):
            # Explore: a land on top goes to your hand, else a +1/+1 counter.
            if self.library and is_land(self.library[-1]):
                self.hand.append(self.library.pop())
            else:
                new_creature.counters += 1
        power = new_creature.base_power + new_creature.counters
        if power <= 2 and not self.vampire_drew_this_turn and any(
                creature.name == "Welcoming Vampire" for creature in others):
            self.vampire_drew_this_turn = True
            self.draw()
        if self.count_permanent("Kindred Discovery") and new_creature.is_officer():
            self.draw(self.count_permanent("Kindred Discovery"))
        if self.phase != "main1" and power <= 2:
            for creature in others:
                if creature.name == "Mentor of the Meek" and len(self.hand) < 6 \
                        and self.pay(1, {}):
                    self.draw()

    def landfall(self):
        for _ in range(self.count_permanent("Retreat to Emeria")):
            self.face_dilemma()
            self.make_tokens("kor")
        for _ in range(self.count_permanent("Retreat to Hagra")):
            self.face_dilemma()
            self.drain(1)
        for _ in range(self.count_permanent("Retreat to Kazandu")):
            self.face_dilemma()
            targets = ([creature for creature in self.creatures
                        if creature.name == "Marath, Will of the Wild"] or self.creatures)
            if targets:
                targets[0].counters += 1
        for creature in list(self.creatures):
            if creature.name == "M'Ress, Crew Coordinator":
                self.make_tokens("officer", 2)
        for _ in range(self.count_permanent("Shuttlecraft Galileo")):
            self.make_tokens("officer")

    def put_land_into_play(self, land_name, tapped=None):
        colors, enters_tapped, _ = LAND_INFO[land_name]
        if tapped is None:
            tapped = enters_tapped
        if self.count_permanent("Warp Speed"):
            tapped = False
        if land_name in SHOCK_LANDS:
            self.life -= 2
        if land_name in SACRIFICE_LANDS:
            self.landfall()                  # the land itself enters first
            findable = [basic for basic in SACRIFICE_LANDS[land_name] if basic in self.library]
            if findable:
                basic = self.pick_basic(findable)
                self.library.remove(basic)
                self.put_land_into_play(basic, tapped=True)
                self.life += 1
            return
        self.lands.append([land_name, colors, tapped])
        if not tapped:
            self.add_land_mana(land_name, colors)
        self.landfall()

    def colors_in_play(self):
        return "".join(colors for _, colors, _ in self.lands)

    def pick_basic(self, basic_names):
        """The basic whose color you have least of."""
        colors = self.colors_in_play()
        return min(basic_names, key=lambda basic: (
            colors.count(BASIC_LANDS[basic]) if basic in BASIC_LANDS else 9, basic))

    def search_for_land(self, land_types, tapped):
        """Ramp spell: put the best land with one of these basic types into play."""
        colors = self.colors_in_play() + ("W" * 9 if self.has_lantern() else "")
        candidates = [name for name in set(self.library) if is_land(name)
                      and any(land_type in LAND_INFO[name][2] for land_type in land_types)]
        if not candidates:
            return
        # Most new colors first, then lands that don't enter tapped on their own.
        best = max(candidates, key=lambda name: (
            sum(1 for color in LAND_INFO[name][0] if color not in colors),
            len(LAND_INFO[name][0]), not LAND_INFO[name][1], name))
        self.library.remove(best)
        self.rng.shuffle(self.library)
        self.put_land_into_play(best, tapped=tapped or LAND_INFO[best][1])

    # ------------------------------------------------------------ casting
    def castable(self, card_name):
        if card_name in HELD_CARDS or card_name not in COST or is_land(card_name):
            return False
        if card_name in DILEMMA_INSTANTS:
            return False
        if card_name in ("Akroma's Will", "Exsanguinate"):
            return False
        if card_name == "Springleaf Parade":
            return self.can_pay_for(card_name, extra_generic=2)
        if card_name == "Jeska's Will":
            return self.sisko_in_play() and self.can_pay_for(card_name) and len(self.hand) >= 3
        if card_name in LAND_RAMP_SPELLS:
            if card_name == "Farseek":
                land_types = ("Plains", "Island", "Swamp", "Mountain")
            else:
                land_types = ("Forest",)
            if not any(is_land(name) and any(land_type in LAND_INFO[name][2]
                                              for land_type in land_types)
                       for name in self.library):
                return False
        return self.can_pay_for(card_name)

    def priority(self, card_name):
        if card_name == COMMANDER and self.options.get("sisko_first"):
            return 99
        return PRIORITY.get(card_name, 0)

    def cast_loop(self, only=None, min_priority=0):
        """Cast the highest-priority card you can afford, until there's none."""
        while True:
            choices = [name for name in set(self.hand + self.impulse_cards)
                       if (only is None or name in only)
                       and self.priority(name) >= min_priority and self.castable(name)]
            if not self.sisko_in_play() and self.sisko_turn is None \
                    and (only is None or COMMANDER in only) and self.can_pay_for(COMMANDER):
                choices.append(COMMANDER)
            if not choices:
                return
            card_name = max(choices, key=lambda name: (self.priority(name),
                                                       MANA_VALUE.get(name, 0), name))
            generic, colored_pips, _ = COST[card_name]
            x_value = 0
            if card_name == "Springleaf Parade":
                x_value = self.mana_available() - generic - sum(colored_pips.values())
            if not self.pay(generic + x_value, colored_pips, card_name in OFFICER_SPELLS):
                return
            if card_name != COMMANDER:
                zone = self.impulse_cards if card_name in self.impulse_cards else self.hand
                zone.remove(card_name)
            self.cast(card_name, x_value=x_value)

    def cast(self, card_name, x_value=0, free=False):
        """Cast triggers, then the card itself."""
        is_creature = card_name in CREATURE_INFO
        if is_creature or card_name in SPACECRAFT:
            for creature in list(self.creatures):
                if creature.name == "Captain Jean-Luc Picard":
                    self.make_tokens("officer")
        if not is_creature:
            for creature in list(self.creatures):
                if creature.name == "Academy Instructor":
                    self.make_tokens("officer")
                elif creature.name == "Third Path Iconoclast":
                    self.make_tokens("soldier")
        self.note(f"cast {card_name}" + (" (free)" if free else ""))
        self.resolve(card_name, x_value)

    def add_permanent(self, card_name):
        self.permanents[card_name] = self.count_permanent(card_name) + 1

    def resolve(self, card_name, x_value=0):
        if card_name in CREATURE_INFO:
            base_power, types = CREATURE_INFO[card_name]
            creature = Creature(card_name, base_power, types)
            if card_name == "Marath, Will of the Wild":
                creature.counters = 3
            if card_name == COMMANDER:
                self.sisko_turn = self.sisko_turn or self.turn
            self.creature_enters(creature)
            if card_name == "Captain James T. Kirk":
                self.kirk_trigger()
            if card_name == "Warren Warleader" and self.pay(2, {}):
                self.make_warren_offspring()
            if card_name in DAMAGE_CARDS:
                self.first_damage_card_turn = self.first_damage_card_turn or self.turn
            return
        if card_name in MANA_ROCKS:
            self.add_permanent(card_name)
            if card_name == "Sol Ring":
                self.mana_pool += [ManaSource("", 0, "rock"), ManaSource("", 0, "rock")]
            else:
                self.mana_pool.append(ManaSource(ANY_COLOR, 0, "rock"))
            if card_name == "Chromatic Lantern":
                for source in self.mana_pool:
                    if source.kind == "land":
                        source.colors = ANY_COLOR
            return
        if card_name == "Farseek":
            self.search_for_land(("Plains", "Island", "Swamp", "Mountain"), tapped=True)
            return
        if card_name in ("Nature's Lore", "Three Visits"):
            self.search_for_land(("Forest",), tapped=False)
            return
        if card_name == "Jeska's Will":
            self.face_dilemma()
            for _ in range(OPPONENT_HAND_SIZE):
                self.mana_pool.append(ManaSource("R", 0, "temporary"))
            for _ in range(3):
                if self.library:
                    self.impulse_cards.append(self.library.pop())
            return
        if card_name == "Springleaf Parade":
            self.add_permanent(card_name)
            self.make_tokens("shapeshifter", x_value)
            return
        if card_name in SPACECRAFT:
            self.add_permanent(card_name)
            if card_name == "U.S.S. Enterprise-A, Free Spirit":
                self.make_tokens("officer", 3)
            return
        if card_name == "Kaya, Geist Hunter":
            self.kaya_loyalty = 3
            return
        if card_name in DILEMMA_INSTANTS:
            self.face_dilemma()
            if card_name == "Witherbloom Charm":
                tokens = ([creature for creature in self.creatures
                           if creature.is_token and creature.tapped]
                          or [creature for creature in self.creatures if creature.is_token])
                if tokens:
                    self.creatures.remove(tokens[0])
                    self.draw(2)
            return
        if card_name == "Akroma's Will":
            self.face_dilemma()
            return
        if card_name == "Warp Speed":
            self.add_permanent(card_name)
            basics = [basic for basic in BASIC_LANDS if basic in self.library]
            if basics:
                basic = self.pick_basic(basics)
                self.library.remove(basic)
                self.hand.append(basic)
            return
        # Every other noncreature permanent just sits there and is read by name.
        self.add_permanent(card_name)
        if card_name in DAMAGE_CARDS:
            self.first_damage_card_turn = self.first_damage_card_turn or self.turn

    def make_warren_offspring(self):
        offspring = Creature("Warren Warleader", 1, {"Rabbit", "Knight"}, is_token=True)
        self.stats["tokens"] += 1
        self.creature_enters(offspring)

    def kirk_trigger(self):
        """Kirk enters or attacks: choose a mode (all three with an empty hand)."""
        self.face_dilemma()
        self.make_tokens("officer")
        if not self.hand:
            self.draw()
            self.kirk_pump += 1

    # ------------------------------------------------------------ lands
    def play_land_from_hand(self):
        lands_in_hand = [name for name in self.hand if is_land(name)]
        if not lands_in_hand:
            return False
        untapped = [name for name in lands_in_hand
                    if not LAND_INFO[name][1] or self.count_permanent("Warp Speed")]
        tapped = [name for name in lands_in_hand if name not in untapped]
        colors = self.colors_in_play()

        def new_colors(land_name):
            return sum(1 for color in LAND_INFO[land_name][0] if color not in colors)

        def something_to_cast():
            return (any(self.castable(name) for name in set(self.hand)
                        if PRIORITY.get(name, 0) >= 50)
                    or (self.sisko_turn is None and self.can_pay_for(COMMANDER)))

        pick = None
        if untapped and tapped:
            # Play untapped only if one more mana now lets you cast something.
            self.mana_pool.append(ManaSource(ANY_COLOR, 0, "probe"))
            castable_with_one_more = something_to_cast()
            self.mana_pool.pop()
            castable_now = something_to_cast()
            if castable_with_one_more and not castable_now:
                pick = max(untapped, key=lambda name: (new_colors(name),
                                                       len(LAND_INFO[name][0]), name))
        if pick is None:
            options = tapped or untapped
            pick = max(options, key=lambda name: (
                name in SACRIFICE_LANDS and self.landfall_card_count() > 0,
                new_colors(name), len(LAND_INFO[name][0]), name))
        self.hand.remove(pick)
        self.note(f"land {pick}")
        self.put_land_into_play(pick)
        return True

    def landfall_card_count(self):
        return (sum(self.count_permanent(name) for name in LANDFALL_CARDS)
                + self.count_creature("M'Ress, Crew Coordinator"))

    # ------------------------------------------------------------ the turn
    def run(self, turns):
        result = {"win": None}
        for turn in range(1, turns + 1):
            self.turn = turn
            self.play_turn()
            self.note(f"end: opponents {self.opponent_life}, {len(self.creatures)} creatures "
                      f"({self.officer_count()} Officers), {len(self.lands)} lands, "
                      f"hand {len(self.hand)}")
            damage_dealt = sum(OPPONENT_LIFE - max(0, life) for life in self.opponent_life)
            self.stats["damage"].append(damage_dealt)
            self.stats["dilemmas"].append(self.dilemmas)
            if turn == 4:
                self.stats["lands_t4"] = len(self.lands)
            if not self.living_opponents() and result["win"] is None:
                result["win"] = turn
                break
        result.update(self.stats)
        result["sisko"] = self.sisko_turn or 99
        result["first_damage_card"] = self.first_damage_card_turn or 99
        result["log"] = self.log
        return result

    def play_turn(self):
        self.dilemmas = 0
        self.alliance_modes_used = {}
        self.vampire_drew_this_turn = False
        self.kaya_doubling = False
        self.kirk_pump = 0
        self.impulse_cards = []
        self.tapped_treasures_next_turn = 0
        self.phase = "main1"
        for creature in self.creatures:
            creature.summoning_sick = False
            creature.tapped = False
        for land in self.lands:
            land[2] = False
        self.draw()
        self.build_mana_pool()
        # Upkeep: Etherwrought Page drains 1.
        for _ in range(self.count_permanent("Etherwrought Page")):
            self.face_dilemma()
            self.drain(1)
        # First main phase: Black Market Connections.
        for _ in range(self.count_permanent("Black Market Connections")):
            self.face_dilemma()
            self.treasures += 1
            self.mana_pool.append(ManaSource(ANY_COLOR, 2, "treasure"))
            if self.life > 12:
                self.life -= 3
                self.draw()
            if self.life > 12:
                self.life -= 3
                self.make_tokens("mercenary")
        land_drops = 1 + self.count_creature("Captain Kathryn Janeway")
        # Landfall cards first if they're castable before the land drop.
        self.cast_loop(only=LANDFALL_CARDS | {"Captain Kathryn Janeway"})
        for _ in range(land_drops):
            if self.play_land_from_hand():
                land_drops -= 1
            self.cast_loop()
        for card_name in list(self.impulse_cards):
            if is_land(card_name) and land_drops > 0:
                self.impulse_cards.remove(card_name)
                self.put_land_into_play(card_name)
                land_drops -= 1
        self.cast_loop()
        self.combat()
        self.phase = "main2"
        self.second_main_phase()
        self.phase = "end"
        self.end_step()

    def combat(self):
        # Dreamshackle Geist: "doesn't untap" on one of your untapped creatures.
        self.face_dilemma(self.count_creature("Dreamshackle Geist"))
        # Pip-Boy: equip a creature that can attack.
        if self.count_permanent("Pip-Boy 3000") and (
                self.pip_boy_holder is None or self.pip_boy_holder not in self.creatures):
            ready = [creature for creature in self.creatures
                     if not creature.summoning_sick and not creature.tapped
                     and creature.name != COMMANDER and creature.name not in MANA_CREATURES]
            if ready and self.pay(2, {}):
                self.pip_boy_holder = max(ready, key=lambda creature: creature.base_power
                                          + creature.counters)
        attackers = [creature for creature in self.creatures
                     if not creature.summoning_sick and not creature.tapped
                     and creature.name != COMMANDER and creature.name not in MANA_CREATURES
                     and self.power(creature) > 0]
        if not attackers:
            return
        for creature in attackers:
            creature.tapped = True           # attacking taps them: no mana from them now
        # "Whenever you attack" and attack triggers.
        pump = 0
        for creature in [creature for creature in self.creatures
                         if creature.name == "Warren Warleader"]:
            self.face_dilemma()
            if len(attackers) >= 4:
                pump += 1
            else:
                rabbits = self.make_tokens("rabbit")
                for rabbit in rabbits:
                    rabbit.tapped = True
                attackers += rabbits
        for _ in range(self.count_permanent("Stable Wormhole")):
            self.put_land_into_play("New Planet")
        if self.count_permanent("Curse of Opulence"):
            self.gold_tokens += 1
            self.mana_pool.append(ManaSource(ANY_COLOR, 2, "gold"))
        for creature in attackers:
            if creature.name == "Captain James T. Kirk":
                self.kirk_trigger()
        for creature in attackers:
            if creature.name == "Slash, Reptile Rampager":
                self.make_tokens("mutant")
        for creature in attackers:
            if creature.name == "Arabella, Abandoned Doll":
                self.drain(sum(1 for other in self.creatures if self.power(other) <= 2))
        if self.pip_boy_holder in attackers:
            self.face_dilemma()
            spent_lands = [source for source in self.mana_pool
                           if source.kind == "land" and source.spent]
            for source in spent_lands[:2]:   # Check Map: untap two lands
                source.spent = False
        if self.count_permanent("Kindred Discovery"):
            self.draw(self.count_permanent("Kindred Discovery")
                      * sum(1 for creature in attackers if creature.is_officer()))
        # Purphoros: spare mana into +1/+0.
        if self.count_permanent("Purphoros, God of the Forge") and len(attackers) >= 4:
            while self.pay(2, {"R": 1}):
                pump += 1
        pump += self.kirk_pump
        damage = self.attack_damage(attackers, pump)
        self.note(f"attack with {len(attackers)} for {damage}")
        if "Akroma's Will" in self.hand and self.can_pay_for("Akroma's Will"):
            life_left = sum(max(0, life) for life in self.opponent_life)
            lethal_already = damage >= life_left
            if (not lethal_already and 2 * damage >= life_left) or (
                    self.turn >= 7 and damage >= 12):
                self.hand.remove("Akroma's Will")
                generic, colored_pips, _ = COST["Akroma's Will"]
                self.pay(generic, colored_pips)
                self.cast("Akroma's Will")
                damage *= 2
        self.combat_damage(damage)
        if any(creature.name == "Captain Janeway, Endgame" for creature in self.creatures):
            players_hit = min(len(self.living_opponents()) or 1,
                              sum(1 for creature in attackers if creature.is_officer()))
            for _ in range(players_hit * self.count_creature("Captain Janeway, Endgame")):
                self.draw()
                self.make_tokens("officer")

    def power(self, creature):
        power = creature.base_power + creature.counters
        if creature.name == "Academy Instructor":
            power += sum(1 for other in self.creatures if other.is_token and other.is_officer())
        power += sum(1 for other in self.creatures
                     if other.name == "Captain Jean-Luc Picard" and other is not creature)
        power += self.count_permanent("Warleader's Call")
        return power

    def attack_damage(self, attackers, pump):
        total = sum(self.power(creature) + pump for creature in attackers)
        if self.count_permanent("Shared Animosity"):
            # Count attackers by type set; changelings share a type with everyone.
            attackers_by_types = {}
            for creature in attackers:
                key = "changeling" if creature.changeling else creature.types
                attackers_by_types[key] = attackers_by_types.get(key, 0) + 1
            changelings = attackers_by_types.get("changeling", 0)
            for creature in attackers:
                if creature.changeling:
                    sharing = len(attackers) - 1
                elif not creature.types:
                    sharing = changelings
                else:
                    sharing = sum(count for types, count in attackers_by_types.items()
                                  if types != "changeling" and types & creature.types)
                    sharing += changelings - 1
                total += sharing * self.count_permanent("Shared Animosity")
        return total

    def second_main_phase(self):
        # Picard: tap seven Officers that didn't attack, fetch a Spacecraft.
        if self.count_creature("Captain Jean-Luc Picard"):
            untapped_officers = [creature for creature in self.creatures
                                 if creature.is_officer() and not creature.tapped]
            ship = next((name for name in SPACECRAFT if name in self.library), None)
            if ship and len(untapped_officers) >= 7:
                for creature in untapped_officers[:7]:
                    creature.tapped = True
                self.library.remove(ship)
                self.note(f"Picard fetches {ship}")
                if ship == "U.S.S. Enterprise-A, Free Spirit":
                    self.creatures.append(Creature(ship, 5, set()))
                    self.make_tokens("officer", 3)
                else:
                    self.creatures.append(Creature(ship, 3, set()))
                    self.add_permanent(ship)
        # Kaya: double the end-step tokens, or a counter on a token.
        if self.kaya_loyalty is not None:
            if self.kaya_loyalty >= 2 and self.dilemmas >= 3 and self.sisko_in_play():
                self.kaya_loyalty -= 2
                self.kaya_doubling = True
            else:
                self.kaya_loyalty += 1
        # Sisko's ability.
        sisko = next((creature for creature in self.creatures if creature.name == COMMANDER
                      and not creature.summoning_sick and not creature.tapped), None)
        if sisko:
            sisko.tapped = True              # {T} is part of the cost: no mana from Sisko himself
            if not (self.officer_count() >= 2
                    and self.pay(2, {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}, True)):
                sisko.tapped = False
                sisko = None
        if sisko:
            top_five = [self.library.pop() for _ in range(min(5, len(self.library)))]
            officers = self.officer_count()
            free_casts = [name for name in top_five
                          if not is_land(name) and name not in HELD_CARDS
                          and MANA_VALUE.get(name, 99) <= officers
                          and not COST[name][2] and name != "Akroma's Will"]
            self.note(f"Sisko flips {top_five}, casts {free_casts}")
            for name in sorted(free_casts, key=lambda name: -PRIORITY.get(name, 0)):
                self.cast(name, free=True)
        # Marath: X=1 at a time, each one a dilemma and a 1/1.
        for marath in [creature for creature in self.creatures
                       if creature.name == "Marath, Will of the Wild"]:
            while marath.counters > 1 and self.pay(1, {}):
                marath.counters -= 1
                self.face_dilemma()
                self.make_tokens("elemental")
        self.cast_loop()
        self.cast_loop(min_priority=0)
        # Exsanguinate: when it kills everyone left, or for 8 or more.
        if "Exsanguinate" in self.hand:
            x_value = self.mana_available() - 2
            highest_life = max([self.opponent_life[index] for index in self.living_opponents()]
                               or [0])
            if x_value >= 1 and (x_value >= highest_life or x_value >= 8) \
                    and self.pay(x_value, {"B": 2}):
                self.hand.remove("Exsanguinate")
                self.cast("Exsanguinate")
                self.drain(x_value)
        # Modal instants for one more dilemma, if something pays off dilemmas.
        if not self.options.get("hold_interaction") and (
                self.sisko_in_play() or self.count_creature("Elim Garak, Simple Tailor")
                or self.count_creature("Seven of Nine") or self.count_creature("The Caretaker")):
            instants = sorted((name for name in self.hand if name in DILEMMA_INSTANTS),
                              key=lambda name: MANA_VALUE[name])
            for name in instants:
                if DILEMMA_INSTANTS[name] and not self.creatures:
                    continue
                generic, colored_pips, _ = COST[name]
                spree_cost = 1 if name == "Final Showdown" else 0
                if self.pay(generic + spree_cost, colored_pips):
                    self.hand.remove(name)
                    self.cast(name)
        # Skullclamp: a spare token and {1} for two cards.
        if self.count_permanent("Skullclamp"):
            while len(self.hand) < 5:
                small_tokens = [creature for creature in self.creatures if creature.is_token
                                and creature.base_power + creature.counters <= 1]
                if not small_tokens or not self.pay(1, {}):
                    break
                self.creatures.remove(small_tokens[0])
                self.draw(2)

    def end_step(self):
        if self.count_creature("The Caretaker") and self.dilemmas > 0:
            # Free nonland card off an opponent's library: about half are creatures.
            self.cast_stolen_card(is_creature=self.rng.random() < 0.45)
        officers_to_make = self.dilemmas if self.sisko_in_play() else 0
        if officers_to_make:
            self.note(f"Sisko end step: {self.dilemmas} dilemmas"
                      + (" x2 (Kaya)" if self.kaya_doubling else ""))
            self.make_tokens("officer", officers_to_make)
        self.treasures += self.tapped_treasures_next_turn
        # Cleanup: discard down to seven, dead cards and extra lands first.
        while len(self.hand) > HAND_LIMIT:
            lands_in_hand = sum(1 for name in self.hand if is_land(name))

            def keep_value(card_name):
                if card_name in HELD_CARDS:
                    return 0
                if is_land(card_name) and lands_in_hand > 2:
                    return 1
                if card_name in FILLER:
                    return 2
                return 3 + PRIORITY.get(card_name, 0) / 100

            self.hand.remove(min(self.hand, key=keep_value))

    def cast_stolen_card(self, is_creature):
        for creature in list(self.creatures):
            if is_creature and creature.name == "Captain Jean-Luc Picard":
                self.make_tokens("officer")
            if not is_creature and creature.name == "Academy Instructor":
                self.make_tokens("officer")
            if not is_creature and creature.name == "Third Path Iconoclast":
                self.make_tokens("soldier")
        if is_creature:
            self.creature_enters(Creature("Stolen creature", 3, {"Stolen"}))


# ------------------------------------------------------------------ deck and mulligans

def read_list(path):
    deck = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        quantity, card_name = line.split(" ", 1)
        card_name = re.sub(r"\s*\(.*$", "", card_name).strip()    # drop Moxfield set codes
        if card_name == COMMANDER:
            continue
        deck += [card_name] * int(quantity)
    return deck


def proxy(card_name):
    """What the curve video's keep rule sees: lands, ramp, or a spell."""
    if is_land(card_name):
        return (TAPLAND if LAND_INFO[card_name][1] else LAND, 0)
    if card_name == "Sol Ring":
        return (SOL, 1)
    if card_name in ("Arcane Signet", "S.H.I.E.L.D. Spy Satellite", "Ornithopter of Paradise"):
        return (ROCK, 2)
    if card_name in ("Birds of Paradise", "Xenobotanist"):
        return (DORK, 1)
    if card_name in LAND_RAMP_SPELLS:
        return (GROWTH, 2)
    return (SPELL, MANA_VALUE.get(card_name, 3))


def mulligan(deck, rng):
    """curve.py's mulligan, with real cards behind its proxies."""
    mulligans = 0
    while True:
        library = deck[:]
        rng.shuffle(library)
        hand, library = library[:7], library[7:]
        to_bottom = max(0, mulligans - 1)
        proxy_hand = [proxy(name) for name in hand]
        if to_bottom >= 4 or keep_rule(proxy_hand, mulligans, to_bottom):
            kept_proxies = bottom_cards(proxy_hand, to_bottom)
            not_kept = list(hand)
            kept = []
            for kept_proxy in kept_proxies:
                card_name = next(name for name in not_kept if proxy(name) == kept_proxy)
                not_kept.remove(card_name)
                kept.append(card_name)
            return kept, library + not_kept, mulligans
        mulligans += 1


def check(deck):
    unknown = sorted({name for name in deck if name not in CARDS})
    if unknown:
        raise SystemExit(f"Not in cards.json: {unknown}. Add them with fetch_cards.py.")
    if len(deck) != 99:
        raise SystemExit(f"{len(deck)} cards in the 99, need 99.")


def swap(deck, swaps):
    """Apply "Card out=Card in" swaps. An empty "Card in" means a blank card."""
    deck = list(deck)
    for swap_text in swaps or []:
        card_out, _, card_in = swap_text.partition("=")
        card_out, card_in = card_out.strip(), card_in.strip()
        if card_out not in deck:
            raise SystemExit(f"{card_out!r} isn't in the deck")
        deck[deck.index(card_out)] = card_in or BLANK   # same slot, so the same shuffles
    return deck


def deck_test(deck, games=20000, seed=1, turns=TURNS, hold_interaction=False,
              sisko_first=False, verbose=False):
    """Whole games of one 99. sisko_first: cast Sisko before 2-mana ramp."""
    check(deck)
    shuffle_rng = random.Random(seed)
    play_rng = random.Random(seed + 7919)       # searches and the Caretaker's flips
    options = {"hold_interaction": hold_interaction, "sisko_first": sisko_first,
               "verbose": verbose}
    totals = {}
    win_turns = []
    logs = []

    def add(key, value):
        totals[key] = totals.get(key, 0) + value

    for game_number in range(games):
        hand, library, mulligans = mulligan(deck, shuffle_rng)
        game = Game(hand, library, options, play_rng).run(turns)
        add("mulls", mulligans)
        win_turn = game["win"]
        if win_turn:
            win_turns.append(win_turn)
        for turn in range(5, turns + 1):
            add(f"win_t{turn}", 1 if win_turn and win_turn <= turn else 0)
        # A won game stops early: count every later turn as all 120 damage dealt.
        damage = game["damage"] + [OPPONENT_LIFE * OPPONENTS] * (turns - len(game["damage"]))
        for turn in (4, 6, 7, 8, 10):
            if turn <= turns:
                add(f"dmg_t{turn}", damage[turn - 1])
        dilemmas = game["dilemmas"] + [0] * (turns - len(game["dilemmas"]))
        add("dil_t1_t6", sum(dilemmas[:6]))
        add("sisko_turn", min(game["sisko"], turns + 1))
        add("sisko_by_t3", game["sisko"] <= 3)
        damage_card_early = game["first_damage_card"] <= 6
        won_by_t8 = win_turn is not None and win_turn <= 8
        add("dmg_card_by_t6", damage_card_early)
        add("win_t8_if_dmg_card_t6", won_by_t8 if damage_card_early else 0)
        add("win_t8_no_dmg_card_t6", won_by_t8 if not damage_card_early else 0)
        add("lands_t4", game["lands_t4"])
        add("tokens", game["tokens"])
        add("drawn", game["drawn"])
        if verbose and game_number < 3:
            logs.append(game["log"])
    result = {key: value / float(games) for key, value in totals.items()}
    games_with_damage_card = totals["dmg_card_by_t6"]
    games_without = games - games_with_damage_card
    result["win_t8_if_dmg_card_t6"] = (totals["win_t8_if_dmg_card_t6"] / games_with_damage_card
                                       if games_with_damage_card else 0)
    result["win_t8_no_dmg_card_t6"] = (totals["win_t8_no_dmg_card_t6"] / games_without
                                       if games_without else 0)
    result["avg_win_turn"] = sum(win_turns) / len(win_turns) if win_turns else None
    result["games"] = games
    result["turns"] = turns
    if verbose:
        result["logs"] = logs
    return result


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


def format_value(format_spec, value):
    return "-" if value is None else format_spec.format(value)


def show(result, label=""):
    print(f"{label}{result['games']:,} games to turn {result['turns']}, "
          f"3 goldfish opponents at 40.\n")
    for row_label, key, format_spec in ROWS:
        if key in result:
            print(f"{row_label:34}{format_value(format_spec, result[key]):>9}")


def show_compare(before, after, before_label, after_label):
    print(f"{before['games']:,} games each, same shuffles, to turn {before['turns']}.\n")
    print(f"{'':34}{before_label[:12]:>12}{after_label[:12]:>12}{'Change':>9}")
    for row_label, key, format_spec in ROWS:
        if key not in before:
            continue
        value_before, value_after = before[key], after[key]
        if value_before is None or value_after is None:
            change = "-"
        elif "%" in format_spec:
            change = f"{(value_after - value_before) * 100:+.1f}"
        else:
            change = f"{value_after - value_before:+.2f}"
        print(f"{row_label:34}{format_value(format_spec, value_before):>12}"
              f"{format_value(format_spec, value_after):>12}{change:>9}")


def card_roles():
    """One line per card: how the sim plays it."""
    deck = read_list(os.path.join(HERE, "decklist.txt"))
    seen = []
    for card_name in [COMMANDER] + deck:
        if card_name in seen:
            continue
        seen.append(card_name)
        if is_land(card_name):
            colors, enters_tapped, _ = LAND_INFO[card_name]
            role = ("land, " + (colors or "fetches a basic")
                    + (", enters tapped" if enters_tapped else ""))
        elif card_name in HELD_CARDS:
            role = "held: nothing to do in a goldfish game"
        elif card_name in DILEMMA_INSTANTS:
            role = "cast in main 2 for a dilemma when something pays off dilemmas"
        elif card_name in FILLER:
            role = "cast with spare mana for the cast and enter triggers"
        elif card_name in MANA_ROCKS or card_name in MANA_CREATURES \
                or card_name in LAND_RAMP_SPELLS:
            role = "ramp"
        elif card_name in DAMAGE_CARDS:
            role = "damage engine"
        elif card_name == "Akroma's Will":
            role = "finisher: doubles combat damage when that kills, or for 12+ from turn 7"
        elif card_name == "Exsanguinate":
            role = "finisher: when X kills everyone left, or X is 8+"
        else:
            role = f"engine, priority {PRIORITY.get(card_name, 0)}"
        print(f"{card_name:38}{role}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="mode", required=True)
    deck_command = commands.add_parser("deck", help="play the list")
    deck_command.add_argument("--list", default=os.path.join(HERE, "decklist.txt"))
    deck_command.add_argument("--swap", action="append",
                              help='"Card out=Card in" (repeatable)')
    deck_command.add_argument("--compare", action="store_true",
                              help="the list with and without the swaps")
    deck_command.add_argument("--hold-interaction", action="store_true",
                              help="never cast modal removal just to face a dilemma")
    deck_command.add_argument("--sisko-first", action="store_true",
                              help="cast Sisko before 2-mana ramp (default: ramp first)")
    deck_command.add_argument("--turns", type=int, default=TURNS)
    deck_command.add_argument("--games", type=int, default=20000)
    deck_command.add_argument("--seed", type=int, default=1)
    deck_command.add_argument("--log", action="store_true",
                              help="print the first game turn by turn")
    deck_command.add_argument("--json", action="store_true")
    commands.add_parser("cards", help="how the sim reads each card")
    args = parser.parse_args()
    if args.mode == "cards":
        card_roles()
        sys.exit()
    original_deck = read_list(args.list)
    changed_deck = swap(original_deck, args.swap)
    test_options = dict(games=args.games, seed=args.seed, turns=args.turns,
                        hold_interaction=args.hold_interaction, sisko_first=args.sisko_first,
                        verbose=args.log)
    if args.compare:
        before = deck_test(original_deck, **test_options)
        after = deck_test(changed_deck, **test_options)
        if args.json:
            print(json.dumps({"before": before, "after": after}, indent=2))
        else:
            show_compare(before, after, "Before", "After")
    else:
        result = deck_test(changed_deck, **test_options)
        if args.log:
            for line in result.pop("logs")[0]:
                print(line)
            print()
        print(json.dumps(result, indent=2) if args.json else "", end="")
        if not args.json:
            show(result)
