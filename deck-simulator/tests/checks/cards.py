"""Checks sorting single cards: made-up ones, overrides and judgments."""

import contextlib
import io
import json
import os
import tempfile
from unittest import mock

from modules import (
    card_changes,
    cardsort,
    cardtext,
    classify,
    deckbuilding,
    deckfile,
    decklist,
    discounts,
    draw_needs,
    explain,
    free_cards,
    keywords,
    land_cards,
    legality,
    notes,
    ramp_cards,
    scryfall,
    stages,
    wording,
)
from tests import card_rows, every_card, misreads, new_keywords
from tests.checks import support

# Fiery Gambit: nine cards, one time in eight.
STREAK = (
    "Flip a coin until you lose a flip or choose to stop flipping. If you win "
    "one or more flips, this deals 3 damage to target creature. If you win "
    "three or more flips, draw nine cards and untap all lands you control."
)
# Made-up cards for counts written any way (no list of number words to keep
# up to date): (name, type line, mana value, rules text, expected kind).
CARD_CASES = [
    # Browse looks and takes in one sentence, as often as you pay for it.
    (
        "Browse Again",
        "Enchantment",
        4,
        "{2}{U}{U}: Look at the top five cards of your library, put one of "
        "them into your hand, and exile the rest.",
        "engine",
    ),
    (
        "Shared Memories",
        "Sorcery",
        4,
        "Reveal the top five cards of your library. Put one of them into your "
        "hand. Then choose an opponent. They put one on the bottom of your "
        "library. Then you put one into your hand. Then they put one on the "
        "bottom of your library. Put the other into your hand.",
        "draw3",
    ),
    ("Big Draw", "Sorcery", 4, "Draw 67 cards.", "draw3"),
    # The Warring Triad: the player you choose is you.
    (
        "Triad",
        "Artifact Creature \u2014 God",
        3,
        "{T}, Mill a card: Target player adds one mana of any color.",
        "rock",
    ),
    # Gix, Yawgmoth Praetor: the creature that hits is yours.
    (
        "Praetor",
        "Creature",
        3,
        "Whenever a creature deals combat damage to one of your opponents, "
        "its controller may pay 1 life. If they do, they draw a card.",
        "engine",
    ),
    # A deck has one copy, so it draws one (Frantic Inventory).
    (
        "Stock Take",
        "Instant",
        2,
        "Draw a card, then draw cards equal to the number of cards named "
        "Stock Take in your graveyard.",
        "cantrip",
    ),
    # Looking at some and taking one or two, in any of the words cards use
    # (Telling Time, Pillage the Bog, Scattered Thoughts).
    (
        "Tell the Time",
        "Instant",
        2,
        "Look at the top three cards of your library. Put one of those cards "
        "into your hand, one on top of your library, and one on the bottom of "
        "your library.",
        "cantrip",
    ),
    (
        "Loot the Bog",
        "Sorcery",
        2,
        "Look at the top X cards of your library, where X is twice the number "
        "of lands you control. Put one of them into your hand and the rest on "
        "the bottom of your library in a random order.",
        "cantrip",
    ),
    (
        "Strewn Thoughts",
        "Instant",
        4,
        "Look at the top four cards of your library. Put two of those cards "
        "into your hand and the rest into your graveyard.",
        "draw2",
    ),
    # The second card costs more (Consult the Star Charts).
    (
        "Ask the Stars",
        "Instant",
        2,
        "Kicker {1}{U}\nLook at the top four cards of your library. Put one of "
        "those cards into your hand. If this spell was kicked, put two of "
        "those cards into your hand instead. Put the rest on the bottom of "
        "your library in a random order.",
        "cantrip",
    ),
    # Whoever does it draws, you included (Edric, Horn of Greed), unless it's
    # what an opponent does.
    (
        "Spy Chief",
        "Creature",
        3,
        "Whenever a creature deals combat damage to one of your opponents, "
        "its controller may draw a card.",
        "engine",
    ),
    (
        "Horn of Want",
        "Artifact",
        3,
        "Whenever a player plays a land, that player draws a card.",
        "engine",
    ),
    (
        "Gift Horse",
        "Creature",
        3,
        "Whenever a creature an opponent controls dies, its controller draws "
        "a card.",
        "spell",
    ),
    (
        "Lore Keeper",
        "Creature",
        3,
        "At the beginning of each player's draw step, that player may draw an "
        "additional card.",
        "engine",
    ),
    # Someone else discards, so it isn't looting (Dimir Cutpurse, Geth's
    # Grimoire). "Target player draws two cards, then discards two" is.
    (
        "Cutpurse",
        "Creature",
        3,
        "Whenever this creature deals combat damage to a player, that player "
        "discards a card and you draw a card.",
        "engine",
    ),
    (
        "Grim Tome",
        "Artifact",
        4,
        "Whenever an opponent discards a card, you may draw a card.",
        "engine",
    ),
    (
        "Broker",
        "Creature",
        4,
        "{T}: Target player draws two cards, then discards two cards.",
        "spell",
    ),
    # An Aura that gives a land the ability to draw (Underworld Connections).
    (
        "Deep Connections",
        "Enchantment \u2014 Aura",
        3,
        'Enchant land\nEnchanted land has "{T}, Pay 1 life: Draw a card."',
        "engine",
    ),
    (
        "Street Market",
        "Enchantment \u2014 Aura",
        3,
        'Enchant land\nEnchanted land has "{T}, Discard a card: Draw a card."',
        "spell",
    ),
    # Each player's own draw, after something else they do (Seizan).
    (
        "Truth Twister",
        "Creature",
        5,
        "At the beginning of each player's upkeep, that player loses 2 life "
        "and draws two cards.",
        "engine",
    ),
    # A Saga that draws for each of something (The Legend of Kyoshi).
    (
        "Legend of the Fan",
        "Enchantment \u2014 Saga",
        6,
        "I \u2014 Draw cards equal to the greatest power among creatures you "
        "control.\nII \u2014 Put a +1/+1 counter on target creature.",
        "draw3",
    ),
    # A name for several takes "enter" (Donnie & April, The
    # Sackville-Bagginses).
    (
        "Tom & Bert, Tall Trolls",
        "Creature",
        4,
        "When Tom & Bert enter, target player draws two cards.",
        "value",
    ),
    (
        "Bill & Tom",
        "Creature",
        4,
        "Whenever Bill & Tom enter or attack, draw a card.",
        "engine",
    ),
    # A permanent that draws as you cast it, unlock it or sacrifice to it
    # (Kozilek, Derelict Attic, Fell Stinger).
    (
        "Great Old One",
        "Creature",
        8,
        "When you cast this spell, draw four cards.",
        "value",
    ),
    (
        "Dusty Attic",
        "Enchantment \u2014 Room",
        3,
        "When you unlock this door, you draw two cards and you lose 2 life.",
        "draw2",
    ),
    (
        "Stinging Thing",
        "Creature",
        3,
        "Exploit\nWhen this creature exploits a creature, target player draws "
        "two cards and loses 2 life.",
        "value",
    ),
    # A draw told together with life (Eventide's Shadow, Cease).
    (
        "Evening Shadow",
        "Sorcery",
        5,
        "Remove any number of counters from among permanents on the "
        "battlefield. You draw cards and lose life equal to the number of "
        "counters removed this way.",
        "draw3",
    ),
    (
        "Stop",
        "Instant",
        2,
        "Target player gains 2 life and draws a card.",
        "cantrip",
    ),
    # "Up to two of them" is two (Shadow Prophecy), but not the two a full
    # graveyard gives "instead" (Flow State). A permanent keeps them as well
    # (Polygraph Orb, The Mana Rig).
    (
        "Shady Prophecy",
        "Instant",
        3,
        "Look at the top X cards of your library, where X is the number of "
        "basic land types among lands you control. Put up to two of them into "
        "your hand and the rest into your graveyard. You lose 2 life.",
        "draw2",
    ),
    (
        "Flowing State",
        "Sorcery",
        2,
        "Look at the top three cards of your library. Put one of them into "
        "your hand and the rest on the bottom of your library in any order. "
        "If there is an instant card and a sorcery card in your graveyard, "
        "instead put two of them into your hand and the rest on the bottom of "
        "your library in any order.",
        "cantrip",
    ),
    (
        "Lie Detector",
        "Artifact",
        5,
        "When this artifact enters, look at the top four cards of your "
        "library. Put two of them into your hand and the rest into your "
        "graveyard. You lose 2 life.",
        "draw2",
    ),
    (
        "The Thran Rig",
        "Artifact",
        3,
        "{X}{X}{X}, {T}: Look at the top X cards of your library. Put up to "
        "two of them into your hand and the rest on the bottom of your "
        "library in a random order.",
        "engine",
    ),
    # An Aura that draws for its creature's controller goes on your own.
    (
        "Super Wits",
        "Enchantment \u2014 Aura",
        1,
        "Enchant creature\nAt the beginning of the upkeep of enchanted "
        "creature's controller, that player draws a card.",
        "engine",
    ),
    # A land drop is the extra when you draw three (Lessons from Life), and
    # the point when you draw one (Growth Spiral).
    (
        "Life Lessons",
        "Sorcery",
        4,
        "Draw three cards. You may put a land card from your hand onto the "
        "battlefield tapped.",
        "draw3",
    ),
    (
        "Spiral of Growth",
        "Instant",
        2,
        "Draw a card. You may put a land card from your hand onto the "
        "battlefield.",
        "growth",
    ),
    (
        "Flame Shape",
        "Sorcery",
        2,
        "Look at the top two cards of your library and exile them face down. "
        "For as long as they remain exiled, you may play them if you control "
        "a Wizard.",
        "draw2",
    ),
    # Everyone draws after a look at everyone's top card.
    (
        "Ship's Parley",
        "Creature \u2014 Human",
        3,
        "At the beginning of combat on your turn, each player reveals the top "
        "card of their library, then draws a card.",
        "engine",
    ),
    # Cards in place of life are cards each time you'd gain some.
    (
        "Lich's Bargain",
        "Enchantment",
        4,
        "If you would gain life, draw that many cards instead.",
        "engine",
    ),
    # A Background's ability is your commander's to use.
    (
        "Guild Crafter",
        "Legendary Enchantment \u2014 Background",
        2,
        'Commander creatures you own have "{2}, Sacrifice an artifact: Draw a '
        'card."',
        "engine",
    ),
    # Court Hussar and Codecracker Hound get you a card, as Sea Gate Oracle
    # does. Underrealm Lich only changes the draws you have.
    (
        "Hallway Hussar",
        "Creature \u2014 Vedalken Knight",
        3,
        "When this creature enters, look at the top three cards of your "
        "library, then put one of them into your hand and the rest on the "
        "bottom of your library in any order.",
        "value",
    ),
    (
        "Codebreaker Hound",
        "Creature \u2014 Dog",
        3,
        "When this creature enters, look at the top two cards of your "
        "library. Put one into your hand and the other into your graveyard.",
        "value",
    ),
    (
        "Overrealm Lich",
        "Creature \u2014 Zombie Elf Shaman",
        5,
        "If you would draw a card, instead look at the top three cards of "
        "your library, then put one into your hand and the rest into your "
        "graveyard.",
        "spell",
    ),
    # A Clue is one card, whether the card says "investigate" or makes it.
    (
        "Fortune Finder",
        "Creature \u2014 Human Advisor",
        2,
        "When this creature enters, create a Clue token. (It's an artifact "
        'with "{2}, Sacrifice this token: Draw a card.")',
        "value",
    ),
    (
        "The Machinist",
        "Legendary Creature \u2014 Human Artificer",
        3,
        "Whenever you cast a noncreature spell, create a Clue token.",
        "engine",
    ),
    # It gives a creature a way to draw once, for one turn.
    (
        "Subterfugitive",
        "Creature \u2014 Elemental Incarnation",
        5,
        "When this creature enters, target creature gains flying and "
        '"Whenever this creature deals combat damage to a player, draw that '
        'many cards" until end of turn.',
        "value",
    ),
    # One card in hand, and one to play this turn (Expressive Iteration).
    (
        "Impressive Iteration",
        "Sorcery",
        2,
        "Look at the top three cards of your library. Put one of them into "
        "your hand, put one of them on the bottom of your library, and exile "
        "one of them. You may play the exiled card this turn.",
        "draw2",
    ),
    (
        "Half Hydra",
        "Creature \u2014 Jellyfish Hydra Beast",
        5,
        "When you cast this spell, you gain half X life and draw half X "
        "cards. Round down each time.",
        "value",
    ),
    # It can draw each time it attacks (Watchful Naga, Anep).
    (
        "Wakeful Naga",
        "Creature \u2014 Snake Wizard",
        3,
        "You may exert Wakeful Naga as it attacks. When you do, draw a card. "
        "(An exerted creature won't untap during your next untap step.)",
        "engine",
    ),
    # Only what a spell always draws counts: Visions of Beyond is no Ancestral
    # Recall until late in the game.
    (
        "Visions of Within",
        "Instant",
        1,
        "Draw a card. If a graveyard has twenty or more cards in it, draw "
        "three cards instead.",
        "cantrip",
    ),
    (
        "Mysteries of the Shore",
        "Instant",
        5,
        "Draw two cards.\nLandfall \u2014 If you had a land enter the "
        "battlefield under your control this turn, draw three cards instead.",
        "draw2",
    ),
    # Exiling cards you may play is drawing them, however it says how many
    # (Loot, the Key to Everything; Dream Pillager; Shadow Urchin). Another
    # player's library isn't yours to draw from.
    (
        "Key Lemur",
        "Creature",
        4,
        "At the beginning of your upkeep, exile the top X cards of your "
        "library, where X is the number of card types among other nonland "
        "permanents you control. You may play those cards this turn.",
        "engine",
    ),
    (
        "Dream Raider",
        "Creature",
        7,
        "Whenever this creature deals combat damage to a player, exile that "
        "many cards from the top of your library. Until end of turn, you may "
        "cast spells from among those exiled cards.",
        "engine",
    ),
    (
        "Last Words",
        "Instant",
        3,
        "Exile a number of cards from the top of your library equal to the "
        "number of creatures you control. You may play those cards this turn.",
        "draw3",
    ),
    (
        "Dream Thief",
        "Creature",
        7,
        "Whenever this creature deals combat damage to a player, exile the "
        "top X cards of that player's library, where X is this creature's "
        "power. You may play those cards this turn.",
        "spell",
    ),
    # Restorative Technique is Rampant Growth for a player you choose.
    (
        "Restoring",
        "Sorcery",
        3,
        "Target player gains 2 life, then searches their library for a basic "
        "land card, puts it onto the battlefield tapped, then shuffles.",
        "growth",
    ),
    # Nexos's lands pay only for X.
    (
        "Coordinator",
        "Creature",
        2,
        'Basic lands you control have "{T}: Add {C}{C}. Spend this mana only '
        'on costs that contain {X}."',
        "spell",
    ),
    # Revealing until you find a card gets you one (Treasure Hunt, Abundant
    # Harvest, Fathom Trawl). A land is a land drop, and one in place of a
    # draw (Abundance) is no extra card.
    (
        "Dig Down",
        "Sorcery",
        1,
        "Reveal cards from the top of your library until you reveal a "
        "nonland card. Put that card into your hand and the rest on the "
        "bottom of your library in a random order.",
        "cantrip",
    ),
    (
        "Dig Deep",
        "Sorcery",
        5,
        "Reveal cards from the top of your library until you reveal three "
        "nonland cards. Put the nonland cards revealed this way into your "
        "hand, then put the rest on the bottom of your library.",
        "draw3",
    ),
    (
        "Dig for Land",
        "Sorcery",
        1,
        "Reveal cards from the top of your library until you reveal a land "
        "card. Put that card into your hand and the rest on the bottom of "
        "your library in a random order.",
        "spell",
    ),
    (
        "Dig Instead",
        "Enchantment",
        4,
        "If you would draw a card, you may instead choose land or nonland "
        "and reveal cards from the top of your library until you reveal a "
        "card of the chosen kind. Put that card into your hand.",
        "spell",
    ),
    # What luck gives you counts as it comes out on average: half a card
    # (Winter Sky), about one of nine (Fiery Gambit), two (Contact Other
    # Plane), one of two (Predict).
    (
        "Winter Flip",
        "Sorcery",
        1,
        "Flip a coin. If you win the flip, Winter Flip deals 1 damage to each "
        "player. If you lose the flip, each player draws a card.",
        "spell",
    ),
    (
        "Sure Flip",
        "Sorcery",
        1,
        "Flip a coin. If you win the flip, you gain 1 life.\nDraw a card.",
        "cantrip",
    ),
    ("Streak", "Sorcery", 3, STREAK, "spell"),
    ("Cheap Streak", "Sorcery", 2, STREAK, "cantrip"),
    (
        "All Flips",
        "Sorcery",
        3,
        "Choose a number. Flip a coin that many times. If you win all the "
        "flips, draw two cards for each flip.",
        "spell",
    ),
    (
        "Other Roll",
        "Sorcery",
        4,
        "Roll a d20.\n1\u20149 | Draw two cards.\n10\u201419 | Scry 2, then "
        "draw two cards.\n20 | Scry 3, then draw three cards.",
        "draw2",
    ),
    (
        "Name It",
        "Instant",
        2,
        "Choose a card name, then target player mills a card. If a card with "
        "the chosen name was milled this way, you draw two cards. Otherwise, "
        "you draw a card.",
        "cantrip",
    ),
    # The table goes with its roll: this keeps drawing.
    (
        "Surge",
        "Creature",
        3,
        "Whenever you cast an instant spell, roll a d20.\n1-9 | Each player "
        "draws a card.\n10-20 | You draw a card.",
        "engine",
    ),
    # A draw that uses the card up is once, also after a flip or a roll.
    (
        "Strongbox",
        "Artifact",
        4,
        "{2}, {T}: Flip a coin. If you win the flip, sacrifice this artifact "
        "and draw three cards.",
        "spell",
    ),
    (
        "Chest",
        "Artifact",
        3,
        "{4}, Sacrifice this artifact: Roll a d20.\n1 | You lose 3 life.\n"
        "2\u201420 | Draw three cards.",
        "spell",
    ),
    # "Your next upkeep" comes once (Casey Jones, Vigilante).
    (
        "Hothead",
        "Creature",
        3,
        "When this creature enters, draw three cards. At the beginning of your "
        "next upkeep, discard three cards at random.",
        "value",
    ),
    # Sacrificing itself to draw is once, even as its own sentence
    # (Chromatic Sphere, the Eggs).
    (
        "Egg",
        "Artifact",
        1,
        "{2}, {T}, Sacrifice this artifact: Add {W}{U}. Draw a card.",
        "spell",
    ),
    # Unless it makes you the monarch (Denethor, Stone Seer).
    (
        "Crown Stone",
        "Artifact",
        2,
        "{3}, {T}, Sacrifice this artifact: You become the monarch.",
        "engine",
    ),
    # Mana for a player you choose is yours (Victory Chimes).
    (
        "Chimes",
        "Artifact",
        3,
        "{T}: A player of your choice adds {C}.",
        "rock",
    ),
    # Three mana only after three paid activations isn't a Sol Ring
    # (Pyramid of the Pantheon).
    (
        "Slow Pyramid",
        "Artifact",
        1,
        "{2}, {T}: Add one mana of any color. Put a brick counter on this "
        "artifact.\n{T}: Add three mana of any one color. Activate only if "
        "there are three or more brick counters on this artifact.",
        "rock",
    ),
    # Two lands back to your hand pay for the mana (Khalni Gem); an
    # alternative cost doesn't (the Borderposts).
    (
        "Land Gem",
        "Artifact",
        4,
        "When this artifact enters, return two lands you control to their "
        "owner's hand.\n{T}: Add two mana of any one color.",
        "spell",
    ),
    (
        "Borderpost",
        "Artifact",
        3,
        "You may pay {1} and return a basic land you control to its owner's "
        "hand rather than pay this spell's mana cost.\nThis artifact enters "
        "tapped.\n{T}: Add {W} or {U}.",
        "rock",
    ),
    # "If you control two or more other lands, this land enters tapped" is
    # a condition (Hall of Storm Giants), like "unless".
    (
        "Late Tower",
        "Land",
        0,
        "If you control two or more other lands, this land enters tapped.\n"
        "{T}: Add {U}.",
        "land",
    ),
    # A land found as this one dies is no fetch (Flagstones of Trokair).
    (
        "Old Stones",
        "Land \u2014 Plains",
        0,
        "When this land is put into a graveyard from the battlefield, you "
        "may search your library for a Plains card, put it onto the "
        "battlefield tapped, then shuffle.",
        "land",
    ),
    # A land that becomes the basic land type you choose makes mana
    # (Multiversal Passage).
    (
        "Any Passage",
        "Land",
        0,
        "As this land enters, choose a basic land type. Then you may pay 2 "
        "life. If you don't, it enters tapped.\nThis land is the chosen "
        "type.",
        "land",
    ),
    # Sacrificing one land of the two found gains one (Harrow).
    (
        "Trade Up",
        "Instant",
        3,
        "As an additional cost to cast this spell, sacrifice a land.\n"
        "Search your library for up to two basic land cards, put them onto "
        "the battlefield, then shuffle.",
        "growth",
    ),
    # Spirit Water Revival draws seven only if you pay six more mana.
    (
        "Water Revival",
        "Sorcery",
        3,
        "As an additional cost to cast this spell, you may waterbend {6}.\n"
        "Draw two cards. If this spell's additional cost was paid, instead "
        "shuffle your graveyard into your library, draw seven cards, and you "
        "have no maximum hand size for the rest of the game.\nExile this "
        "spell.",
        "draw2",
    ),
    # Grow from the Ashes finds two only if you pay two more mana.
    (
        "Regrowing Ashes",
        "Sorcery",
        3,
        "Kicker {2}\nSearch your library for a basic land card, put it onto "
        "the battlefield, then shuffle. If this spell was kicked, instead "
        "search your library for two basic land cards, put them onto the "
        "battlefield, then shuffle.",
        "growth",
    ),
    # A discard you may make for more cards (Bitter Reunion, Highway
    # Robbery) counts like one that's a cost; one card for one doesn't.
    (
        "Reunion",
        "Enchantment",
        2,
        "When this enchantment enters, you may discard a card. If you do, "
        "draw two cards.",
        "draw2",
    ),
    (
        "Robbery",
        "Sorcery",
        2,
        "You may discard a card or sacrifice a land. If you do, draw two "
        "cards.",
        "draw2",
    ),
    (
        "Trade",
        "Sorcery",
        2,
        "You may discard two cards. If you do, draw two cards.",
        "spell",
    ),
    # Looting either way it's worded (Smuggler's Copter).
    (
        "Copter",
        "Artifact \u2014 Vehicle",
        2,
        "Whenever this Vehicle attacks or blocks, you may draw a card. If you "
        "do, discard a card.",
        "spell",
    ),
    (
        "Shipwreck",
        "Creature \u2014 Human Pirate",
        3,
        "When this creature enters, you may draw a card. If you do, discard "
        "a card.",
        "spell",
    ),
    # Drawing two and discarding one leaves you a card ahead, every turn
    # (Shorikai), as it enters (Master of Winds) or for a cheap spell
    # (Desperate Ravings). A Spree choice isn't cheap (Three Steps Ahead).
    (
        "Genesis",
        "Legendary Artifact \u2014 Vehicle",
        4,
        "{1}, {T}: Draw two cards, then discard a card. Create a 1/1 "
        "colorless Pilot creature token.",
        "engine",
    ),
    (
        "Mask",
        "Artifact \u2014 Equipment",
        2,
        "Whenever equipped creature deals combat damage to a player, you may "
        "draw two cards. If you do, discard a card.",
        "engine",
    ),
    (
        "Winds",
        "Creature \u2014 Sphinx Wizard",
        4,
        "When this creature enters, draw two cards, then discard a card.",
        "value",
    ),
    # Shadow of the Second Sun and Sphinx of the Second Sun draw each turn.
    (
        "Second Dawn",
        "Creature",
        6,
        "At the beginning of each of your postcombat main phases, there is an "
        "additional beginning phase after this phase.",
        "engine",
    ),
    # Ark of Hunger and Exploratory Mission were plain spells.
    (
        "Ark of Thirst",
        "Artifact",
        4,
        "{T}: Mill a card. You may play that card this turn.",
        "engine",
    ),
    (
        "Exploring",
        "Enchantment",
        4,
        "Landfall \u2014 Whenever a land you control enters, exile cards from "
        "the top of your library until you exile a nonland card. You may play "
        "that card this turn.",
        "engine",
    ),
    (
        "Clawed",
        "Creature",
        3,
        "Whenever this creature deals combat damage to a player, exile cards "
        "from the top of your library until you exile a nonland card. You may "
        "cast that card by discarding a card rather than paying its mana cost.",
        "spell",
    ),
    # Headliner Scarlett and Daredevil, Man Without Fear play the top card.
    (
        "Headliner",
        "Creature",
        4,
        "At the beginning of your upkeep, exile the top card of your library "
        "face down. You may look at and play that card this turn.",
        "engine",
    ),
    (
        "Devil",
        "Creature",
        4,
        "Whenever you attack, you may exile the top card of your library. If "
        "that card is a Hero card, this creature gets +2/+1 until end of "
        "turn. You may play that card this turn.",
        "engine",
    ),
    (
        "Pages",
        "Sorcery",
        5,
        "Draw three cards, untap up to two lands, then discard a card.",
        "draw2",
    ),
    (
        "Ravings",
        "Instant",
        2,
        "Draw two cards, then discard a card at random.",
        "cantrip",
    ),
    (
        "Steps",
        "Instant",
        1,
        "Spree\n+ {3} \u2014 Counter target spell.\n"
        "+ {2} \u2014 Draw two cards, then discard a card.",
        "spell",
    ),
    # Draws you get once: one of a list's choices (Demonic Pact), before you
    # give the card away (Humble Defector), or for discarding the card (Waker
    # of Waves). Choices that start over each turn (Gala Greeters), or as the
    # card comes back to you (Kimoyo Beads), keep drawing.
    (
        "Pact",
        "Enchantment",
        4,
        "At the beginning of your upkeep, choose one that hasn't been chosen "
        "\u2014\n\u2022 Target opponent discards two cards.\n\u2022 Draw two "
        "cards.\n\u2022 You lose the game.",
        "spell",
    ),
    (
        "Greeters",
        "Creature \u2014 Elf Druid",
        2,
        "Whenever another creature you control enters, choose one that hasn't "
        "been chosen this turn \u2014\n\u2022 Draw a card.\n\u2022 You gain 2 "
        "life.",
        "engine",
    ),
    (
        "Beads",
        "Legendary Artifact",
        3,
        "At the beginning of your end step, choose one that hasn't been "
        "chosen \u2014\n\u2022 Draw a card.\n\u2022 You gain 3 life. Exile "
        "this artifact, then return it to the battlefield under its owner's "
        "control.",
        "engine",
    ),
    (
        "Defector",
        "Creature \u2014 Human Knight",
        2,
        "{T}: Draw two cards. Target opponent gains control of this creature. "
        "Activate only during your turn.",
        "spell",
    ),
    (
        "Waker",
        "Creature \u2014 Whale",
        7,
        "{1}{U}, Discard this card: Look at the top two cards of your "
        "library. Put one of them into your hand and the other into your "
        "graveyard.",
        "spell",
    ),
    # A draw you never get in the sims, which can't lose (Stunning Reversal),
    # or only from the graveyard, for more mana (Commit // Memory).
    (
        "Reversal",
        "Instant",
        4,
        "The next time you would lose the game this turn, instead draw seven "
        "cards and your life total becomes 1.\nExile this card.",
        "spell",
    ),
    (
        "Commit",
        "Instant // Sorcery",
        4,
        "Put target spell into its owner's library second from the top. // "
        "Aftermath (Cast this spell only from your graveyard. Then exile "
        "it.)\nEach player shuffles their hand and graveyard into their "
        "library, then draws seven cards.",
        "spell",
    ),
    # Giving up a card for each one drawn is looting, exiled (Jacob Hauken) or
    # discarded to tap the card that draws as it untaps (Key to the City). A
    # foretold card isn't given up (Ethereal Valkyrie).
    (
        "Inspector",
        "Legendary Creature \u2014 Human Advisor",
        2,
        "{T}: Draw a card, then exile a card from your hand face down. You "
        "may look at that card for as long as it remains exiled.",
        "spell",
    ),
    (
        "Valkyrie",
        "Creature \u2014 Spirit Angel",
        6,
        "Whenever this creature enters or attacks, draw a card, then exile a "
        "card from your hand face down. It becomes foretold.",
        "engine",
    ),
    (
        "Key",
        "Artifact",
        2,
        "{T}, Discard a card: Up to one target creature can't be blocked this "
        "turn.\nWhenever this artifact becomes untapped, you may pay {2}. If "
        "you do, draw a card.",
        "spell",
    ),
    (
        "Pilferer",
        "Creature \u2014 Human Rogue",
        2,
        "Whenever this creature becomes untapped, you may pay {2}. If you do, "
        "draw a card.\nDiscard a card: This creature can't be blocked this "
        "turn.",
        "engine",
    ),
    # Or its ability costs you a card, and the draw is in a later sentence
    # (Jaxis, the Troublemaker). Two cards for one are still card draw.
    (
        "Troublemaker",
        "Legendary Creature \u2014 Human Warrior",
        4,
        "{R}, {T}, Discard a card: Create a token that's a copy of another "
        'target creature you control. It gains haste and "When this token '
        'dies, draw a card." Sacrifice it at the beginning of the next end '
        "step.",
        "spell",
    ),
    (
        "Trader",
        "Legendary Creature \u2014 Human Warrior",
        4,
        "{R}, {T}, Discard a card: This creature gets +1/+0 until end of "
        "turn. Draw two cards.",
        "engine",
    ),
    # A card that uses itself up draws once (Relic of Progenitus, the
    # Surveyors, a channel), and so does a Saga's chapter; the monarch draws
    # every turn.
    (
        "Relic",
        "Artifact",
        1,
        "{T}: Target player exiles a card from their graveyard.\n"
        "{1}, Exile this artifact: Exile all graveyards. Draw a card.",
        "spell",
    ),
    (
        "Surveyor",
        "Creature \u2014 Scout",
        2,
        "{3}, Exile this card from your graveyard: Draw a card.",
        "spell",
    ),
    (
        "Channeler",
        "Creature \u2014 Human Citizen",
        2,
        "Channel \u2014 {6}, Discard this card: Draw a card.",
        "spell",
    ),
    (
        "Massacre",
        "Enchantment \u2014 Saga",
        3,
        "I \u2014 Create a 2/3 red Demon Berserker creature token.\n"
        "II, III \u2014 Whenever a Berserker attacks this turn, you draw a "
        "card.",
        "spell",
    ),
    (
        "Oath",
        "Enchantment \u2014 Saga",
        5,
        "I \u2014 Create two 1/1 white Human creature tokens.\n"
        "III \u2014 You become the monarch.",
        "engine",
    ),
    # What a Saga's chapters are sure to draw, in all (Showdown of the Skalds,
    # The Legend of Kuruk, Nightmares and Daydreams, Fall of Gil-galad).
    (
        "Showdown",
        "Enchantment \u2014 Saga",
        4,
        "I \u2014 Draw four cards.\nII, III \u2014 Target creature gets +1/+1 "
        "until end of turn.",
        "draw3",
    ),
    (
        "Two Chapters",
        "Enchantment \u2014 Saga",
        4,
        "I, II \u2014 Scry 2, then draw a card.\nIII \u2014 Take a break.",
        "draw2",
    ),
    (
        "Daydreams",
        "Enchantment \u2014 Saga",
        3,
        "IV \u2014 Draw a card. If a graveyard has twenty or more cards in "
        "it, draw three cards instead.",
        "spell",
    ),
    (
        "Fall",
        "Enchantment \u2014 Saga",
        2,
        "III \u2014 Until end of turn, target creature you control gains "
        '"When this creature dies, draw two cards."',
        "spell",
    ),
    (
        "Summon",
        "Enchantment Creature \u2014 Saga Knight",
        2,
        "I \u2014 Draw a card.\nII \u2014 You gain 1 life.",
        "value",
    ),
    # The top card for each of you (Keen Duelist), unless it has to be a land
    # (Goblin Guide's, for the other player).
    (
        "Duelist",
        "Creature \u2014 Human Wizard",
        2,
        "At the beginning of your upkeep, you and target opponent each reveal "
        "the top card of your library. You each lose life equal to the mana "
        "value of the card revealed by the other player. You each put the "
        "card you revealed into your hand.",
        "engine",
    ),
    (
        "Guide",
        "Creature \u2014 Goblin Scout",
        1,
        "Whenever this creature attacks, each player reveals the top card of "
        "their library. If it's a land card, that player puts it into their "
        "hand.",
        "spell",
    ),
    # A card from each opponent (Manifold Insights).
    (
        "Insights",
        "Sorcery",
        3,
        "Reveal the top ten cards of your library. Starting with the next "
        "opponent in turn order, each opponent chooses a different nonland "
        "card from among them. Put the chosen cards into your hand and the "
        "rest on the bottom of your library in a random order.",
        "draw3",
    ),
    # Opponents discarding isn't looting (Syphon Mind).
    (
        "Their Loss",
        "Sorcery",
        4,
        "Each other player discards a card. You draw a card for each card "
        "discarded this way.",
        "draw3",
    ),
    # A land goes onto the battlefield, anything else to your hand: a card
    # either way (Coiling Oracle).
    (
        "Top Deck",
        "Creature \u2014 Snake",
        2,
        "When this creature enters, reveal the top card of your library. If "
        "it's a land card, put it onto the battlefield. Otherwise, put that "
        "card into your hand.",
        "value",
    ),
    # So does any other way to use it at once (Rashmi, Eternities Crafter),
    # unless you can lose it (Sin Prodder).
    (
        "Crafter",
        "Legendary Creature \u2014 Elf Druid",
        4,
        "Whenever you cast your first spell each turn, reveal the top card of "
        "your library. You may cast it without paying its mana cost if it's a "
        "spell with lesser mana value. If you don't cast it, put it into your "
        "hand.",
        "engine",
    ),
    (
        "Prodder",
        "Creature \u2014 Devil",
        3,
        "At the beginning of your upkeep, reveal the top card of your "
        "library. Any opponent may have you put that card into your "
        "graveyard. If a player does, this creature deals damage to that "
        "player equal to that card's mana value. Otherwise, put that card "
        "into your hand.",
        "spell",
    ),
    # Draws that happen once were read as one every turn (Carrier Pigeons,
    # Bold Biochemist, Surge Engine, Dreamcatcher, Silent Gravestone, T'Pring),
    # and so were Oft-Nabbed Goat's, Mindmoil's and Aladdin's Lamp's, which are
    # no more cards. "Only once each turn" is still every turn.
    (
        "Late Pigeon",
        "Creature \u2014 Fox",
        4,
        "When this creature enters, draw a card at the beginning of the "
        "next turn's upkeep.",
        "value",
    ),
    (
        "Powered Up",
        "Creature \u2014 Fox",
        2,
        "Power-up \u2014 {5}{U}: Put a +1/+1 counter on this creature and "
        "draw two cards.",
        "spell",
    ),
    (
        "Exhausted",
        "Creature \u2014 Fox",
        2,
        "Exhaust \u2014 {U}, {T}: Draw three cards.",
        "spell",
    ),
    (
        "One Time",
        "Creature \u2014 Fox",
        2,
        "{4}{U}{U}: Draw three cards. Activate only if this creature is "
        "blue and only once.",
        "spell",
    ),
    (
        "One a Turn",
        "Creature \u2014 Fox",
        2,
        "{1}: Draw a card. Activate only once each turn.",
        "engine",
    ),
    (
        "Given Up",
        "Creature \u2014 Fox",
        1,
        "Whenever you cast a Spirit spell, you may sacrifice this "
        "creature. If you do, draw a card.",
        "spell",
    ),
    (
        "Swept Away",
        "Artifact",
        1,
        "{4}, {T}: Exile this artifact and all cards from all graveyards. "
        "Draw a card.",
        "spell",
    ),
    (
        "One Fight",
        "Creature \u2014 Fox",
        5,
        "Rage \u2014 When this creature enters, choose target creature. "
        "Whenever that creature dies this turn, you draw a card.",
        "spell",
    ),
    (
        "Their Goat",
        "Creature \u2014 Fox",
        2,
        "{1}: Draw a card. Only your opponents may activate this ability "
        "and only as a sorcery.",
        "spell",
    ),
    (
        "Same Hand",
        "Enchantment",
        5,
        "Whenever you cast a spell, put the cards in your hand on the "
        "bottom of your library in any order, then draw that many cards.",
        "spell",
    ),
    (
        "Better Draw",
        "Artifact",
        10,
        "{X}, {T}: The next time you would draw a card this turn, instead "
        "look at the top X cards of your library, put all but one of them "
        "on the bottom of your library in a random order, then draw a "
        "card. X can't be 0.",
        "spell",
    ),
    # Card draw in words the sorter didn't know: Bruse Tarl, Synth Eradicator,
    # Three Wishes, Unifying Theory, Ring of Renewal, Mathemagics, Feast of
    # Succession and Swordsman's Steel were plain spells.
    (
        "Roving Fox",
        "Creature \u2014 Fox",
        4,
        "Whenever this creature attacks, exile the top card of your "
        "library. If it's a land card, create a 2/2 white Ox creature "
        "token. Otherwise, you may cast it until the end of your next turn.",
        "engine",
    ),
    (
        "Synth",
        "Creature \u2014 Fox",
        3,
        "Whenever this creature attacks, exile the top card of your "
        "library. You may get {E}{E}. If you don't, you may play that card "
        "this turn.",
        "engine",
    ),
    (
        "Wishes",
        "Instant",
        3,
        "Exile the top three cards of your library face down. You may look "
        "at those cards for as long as they remain exiled. Until your next "
        "turn, you may play those cards.",
        "draw3",
    ),
    (
        "Theory",
        "Enchantment",
        2,
        "Whenever a player casts a spell, that player may pay {2}. If the "
        "player does, they draw a card.",
        "engine",
    ),
    (
        "Renewal",
        "Artifact",
        5,
        "{5}, {T}: Discard a card at random, then draw two cards.",
        "engine",
    ),
    (
        "Swap",
        "Artifact",
        5,
        "{5}, {T}: Discard a card at random, then draw a card.",
        "spell",
    ),
    (
        "Powers",
        "Sorcery",
        5,
        "Target player draws 2\u02e3 cards.",
        "draw3",
    ),
    (
        "Crowning",
        "Sorcery",
        6,
        "All creatures get -4/-4 until end of turn. You become the monarch.",
        "engine",
    ),
    (
        "Crowning Fight",
        "Sorcery",
        3,
        "Target creature you control fights target creature an opponent "
        "controls. When the creature an opponent controls dies this turn, "
        "if you control your commander, you become the monarch.",
        "spell",
    ),
    (
        "Steel",
        "Artifact \u2014 Equipment",
        4,
        "When this Equipment enters, draw a card for each Equipment you "
        "control.\nEquip {3}",
        "draw3",
    ),
    # Observed Stasis counts an opponent's creatures.
    (
        "Stasis",
        "Enchantment \u2014 Aura",
        4,
        "When this Aura enters, draw a card for each tapped creature its "
        "controller controls.",
        "spell",
    ),
    # More that draw once, or no more than you would: Lim-Dul's Paladin,
    # Ecstatic Awakener, Sidequest: Catch a Fish, Frostbite Pyromental, Myojin
    # of Seeing Winds and Taigam, Sidisi's Hand.
    (
        "Paladin",
        "Creature \u2014 Fox",
        4,
        "At the beginning of your upkeep, you may discard a card. If you "
        "don't, sacrifice this creature and draw a card.",
        "spell",
    ),
    (
        "Awakener",
        "Creature \u2014 Fox",
        1,
        "{2}{B}, Sacrifice another creature: Draw a card, then transform "
        "this creature. Activate only once each turn.",
        "spell",
    ),
    (
        "Side Trip",
        "Enchantment",
        3,
        "At the beginning of your upkeep, look at the top card of your "
        "library. If it's an artifact or creature card, you may reveal it "
        "and put it into your hand. If you put a card into your hand this "
        "way, create a Food token and transform this enchantment.",
        "spell",
    ),
    (
        "One Turn",
        "Creature \u2014 Fox",
        3,
        "Trample, haste\nWhenever this creature deals combat damage to a "
        "player, draw two cards.\nAt the beginning of the end step, "
        "sacrifice this creature.",
        "spell",
    ),
    (
        "One Counter",
        "Creature \u2014 Fox",
        10,
        "This creature enters with a divinity counter on it.\nRemove a "
        "divinity counter from this creature: Draw a card for each "
        "permanent you control.",
        "spell",
    ),
    (
        "Skipper",
        "Creature \u2014 Fox",
        5,
        "Skip your draw step.\nAt the beginning of your upkeep, look at "
        "the top three cards of your library. Put one of them into your "
        "hand and the rest into your graveyard.",
        "spell",
    ),
    (
        "Bargainer",
        "Enchantment",
        6,
        "Skip your draw step.\nPay 1 life: Draw a card.",
        "engine",
    ),
    # Not Tome of Legends, Damia, Sage of Stone, Wild Wasteland or Dress Down.
    (
        "Legends",
        "Artifact",
        2,
        "This artifact enters with a page counter on it.\nWhenever your "
        "commander enters or attacks, put a page counter on this "
        "artifact.\n{1}, {T}, Remove a page counter from this artifact: "
        "Draw a card.",
        "engine",
    ),
    (
        "Sage",
        "Creature \u2014 Fox",
        7,
        "Skip your draw step.\nAt the beginning of your upkeep, if you "
        "have fewer than seven cards in hand, draw cards equal to the "
        "difference.",
        "engine",
    ),
    (
        "Wasteland",
        "Enchantment",
        3,
        "Skip your draw step.\nAt the beginning of your upkeep, exile the "
        "top two cards of your library. You may play those cards this turn.",
        "engine",
    ),
    (
        "Undress",
        "Enchantment",
        2,
        "When this enchantment enters, draw a card.\nAt the beginning of "
        "the end step, sacrifice this enchantment.",
        "cantrip",
    ),
    # Symbiote Spider-Man, Phyrexian Portal, Leader, Super-Genius and Soulfire
    # Eruption were plain spells.
    (
        "Symbiote",
        "Creature \u2014 Fox",
        3,
        "Whenever this creature deals combat damage to a player, look at "
        "that many cards from the top of your library. Put one of them "
        "into your hand and the rest into your graveyard.",
        "engine",
    ),
    (
        "Portal Piles",
        "Artifact",
        3,
        "{3}: If your library has ten or more cards in it, target opponent "
        "looks at the top ten cards of your library and separates them "
        "into two face-down piles. Exile one of those piles. Search the "
        "other pile for a card, put it into your hand, then shuffle the "
        "rest of that pile into your library.",
        "engine",
    ),
    (
        "Genius",
        "Creature \u2014 Fox",
        4,
        "If a creature you control would connive, instead you draw a card, "
        "then that creature connives.",
        "engine",
    ),
    (
        "Eruption",
        "Sorcery",
        9,
        "Choose any number of target creatures, planeswalkers, and/or "
        "players. For each of them, exile the top card of your library, "
        "then Eruption deals damage equal to that card's mana value to "
        "that permanent or player. You may play the exiled cards until the "
        "end of your next turn.",
        "draw3",
    ),
    # A cheap permanent that draws as it enters is a cantrip (Kenrith's
    # Transformation, Spreading Seas).
    (
        "Drawing Aura",
        "Enchantment \u2014 Aura",
        2,
        "Enchant creature\nWhen this Aura enters, draw a card.",
        "cantrip",
    ),
    # Riddles in the Dark was a plain spell: an opponent picks your pile.
    (
        "Their Pick",
        "Instant",
        3,
        "Look at the top four cards of your library and separate them into a "
        "face-down pile and a face-up pile. An opponent chooses one of the "
        "piles. Put that pile into your hand and the other into your "
        "graveyard.",
        "draw2",
    ),
    (
        "Graveyard Piles",
        "Sorcery",
        3,
        "Exile up to five target permanent cards from your graveyard and "
        "separate them into two piles. An opponent chooses one of those piles. "
        "Put that pile into your hand and the other into your graveyard.",
        "spell",
    ),
    # Sphinx of Uthuun, Murmurs from Beyond, Guided Passage, Stargaze, Karn,
    # Scion of Urza, Itazura, Lingering Wick and Demonlord Belzenlok.
    (
        "Pile Sphinx",
        "Creature — Sphinx",
        7,
        "When this creature enters, reveal the top five cards of your "
        "library. An opponent separates those cards into two piles. Put one"
        " pile into your hand and the other into your graveyard.",
        "value",
    ),
    (
        "Murmurs",
        "Instant",
        3,
        "Reveal the top three cards of your library. An opponent chooses "
        "one of them. Put that card into your graveyard and the rest into "
        "your hand.",
        "draw2",
    ),
    (
        "Guided Walk",
        "Sorcery",
        3,
        "Reveal the cards in your library. An opponent chooses from among "
        "them a creature card, a land card, and a noncreature, nonland "
        "card. You put the chosen cards into your hand. Then shuffle.",
        "draw3",
    ),
    (
        "Star Watch",
        "Sorcery",
        3,
        "Look at twice X cards from the top of your library. Put X cards "
        "from among them into your hand and the rest into your graveyard. "
        "You lose X life.",
        "draw3",
    ),
    (
        "Scion Walker",
        "Legendary Planeswalker — Zed",
        4,
        "+1: Reveal the top two cards of your library. An opponent chooses "
        "one of them. Put that card into your hand and exile the other with"
        " a silver counter on it.",
        "engine",
    ),
    (
        "Lingering Flame",
        "Creature — Spirit",
        4,
        "At the beginning of your upkeep, exile the top three cards of your"
        " library. Each opponent may cast a spell from among those cards "
        "without paying its mana cost. You put a card from among them that "
        "wasn't cast this way into your hand.",
        "engine",
    ),
    (
        "Demonlord",
        "Creature — Demon",
        6,
        "When this creature enters, exile cards from the top of your "
        "library until you exile a nonland card, then put that card into "
        "your hand.",
        "value",
    ),
    # One pile of five cards is about two (Fact or Fiction).
    (
        "Piles",
        "Instant",
        4,
        "Reveal the top five cards of your library. An opponent separates "
        "those cards into two piles. Put one pile into your hand and the "
        "other into your graveyard.",
        "draw2",
    ),
    # A planeswalker's 0 ability repeats like its +1 (Vraska, Betrayal's
    # Sting); naming a player the monarch names you (Eomer, King of Rohan).
    (
        "Zero Walker",
        "Legendary Planeswalker \u2014 Zed",
        4,
        "0: You draw a card and lose 1 life.\n"
        "\u22122: Destroy target creature.",
        "engine",
    ),
    (
        "Crowned",
        "Creature \u2014 Human",
        4,
        "When this creature enters, target player becomes the monarch.",
        "engine",
    ),
    ("Word Draw", "Instant", 6, "Draw sixty-seven cards.", "draw3"),
    # The name is in the text ("one hundred").
    (
        "Hundred",
        "Sorcery",
        9,
        "Target player draws one hundred cards.",
        "draw3",
    ),
    ("Up To", "Sorcery", 5, "You draw up to twenty cards.", "draw3"),
    ("Two", "Instant", 3, "Draw two cards.", "draw2"),
    (
        "Upkeep Twelve",
        "Enchantment",
        5,
        "At the beginning of your upkeep, draw twelve cards.",
        "engine",
    ),
    (
        "Keep Five",
        "Sorcery",
        4,
        "Look at the top ten cards of your library. Put five of them into "
        "your hand and the rest on the bottom of your library in any order.",
        "draw3",
    ),
    (
        "Three Lands",
        "Sorcery",
        4,
        "Search your library for up to three basic land cards, put "
        "them onto the battlefield tapped, then shuffle.",
        "cultivate",
    ),
    (
        "Three Mana Rock",
        "Artifact",
        1,
        "{T}: Add three mana of any one color.",
        "sol",
    ),
    (
        "Not A Count",
        "Sorcery",
        1,
        "Exile the top two cards of your library. Draw those cards.",
        "spell",
    ),
    # Hex Magic, Allure of the Unknown and Monastery Raid.
    (
        "Second Hand",
        "Sorcery",
        3,
        "Exile all the cards from your hand, then draw that many cards. Until "
        "the end of your next turn, you may play cards exiled this way.",
        "draw3",
    ),
    (
        "Allure",
        "Sorcery",
        5,
        "Reveal the top six cards of your library. An opponent exiles a "
        "nonland card from among them, then you put the rest into your hand.",
        "draw3",
    ),
    (
        "Raid",
        "Sorcery",
        3,
        "Exile the top two cards of your library. You may play the exiled "
        "cards until the end of your next turn.",
        "draw2",
    ),
    (
        "Their Draw",
        "Instant",
        2,
        "Counter target spell. Its controller may draw up to two cards at the "
        "beginning of the next turn's upkeep. You draw a card at the "
        "beginning of the next turn's upkeep.",
        "cantrip",
    ),
    # A legend's text calls it by its first name, or by its title and last
    # name.
    (
        "Oona Moss",
        "Legendary Creature \u2014 Faerie",
        3,
        "When Oona enters, draw a card.",
        "value",
    ),
    (
        "Captain Oona R. Moss",
        "Legendary Creature \u2014 Faerie",
        3,
        "When Captain Moss enters, draw a card.",
        "value",
    ),
    # But not by its type.
    (
        "Faerie Queen",
        "Legendary Creature \u2014 Faerie",
        3,
        "When Faerie enters, draw a card.",
        "spell",
    ),
    # A land search that returns one of your lands is a swap, not ramp (no
    # real instant or sorcery says this yet).
    (
        "Land Swap",
        "Sorcery",
        2,
        "Search your library for a basic land card, put it onto the "
        "battlefield tapped, then shuffle. Return a land you control to its "
        "owner's hand.",
        "spell",
    ),
]


# Made-up cards for the "played as" notes: (name, type line, mana value,
# rules text, how the note starts).
NOTE_CASES = [
    # A Clue is a card for {2}, however you get it.
    (
        "Trail",
        "Enchantment",
        3,
        "Whenever you cast an instant or sorcery spell, investigate. (Create "
        "a Clue token. It's an artifact with \"{2}, Sacrifice this token: "
        'Draw a card.")',
        "draws only for 2 mana each time, played as a 3-mana card that draws",
    ),
    (
        "Thraben Inspector",
        "Creature \u2014 Human Soldier",
        1,
        "When this creature enters, investigate.",
        "draws only for 2 mana more, played as",
    ),
    (
        "Free Clue",
        "Creature \u2014 Human Soldier",
        1,
        "When this creature enters, investigate and draw a card.",
        "",
    ),
    (
        "Sunpearl Kirin",
        "Creature \u2014 Kirin",
        2,
        "Flash\nFlying\nWhen this creature enters, return up to one other "
        "target nonland permanent you control to its owner's hand. If it was "
        "a token, draw a card.",
        "draws only sometimes (if it was a token), played as",
    ),
    (
        "Unagi's Spray",
        "Instant",
        1,
        "Target creature gets -4/-0 until end of turn. If you control a Fish, "
        "Octopus, Otter, Seal, Serpent, or Whale, draw a card.",
        "draws only if you control a Fish, Octopus, Otter, Seal, Serpent, or "
        "Whale, played as",
    ),
    # "Then if" starts a condition too (Collector's Cage).
    (
        "Three Kinds",
        "Instant",
        2,
        "Target creature gets +1/+1 until end of turn. Then if you control "
        "three or more creatures with different powers, draw a card.",
        "costs 2 and draws only if you control three or more creatures with "
        "different powers",
    ),
    # A condition can end the sentence (Veil of Summer). Not one for only
    # part of it (Tevesh Szat, Doom of Fools).
    (
        "Late Spring",
        "Instant",
        1,
        "Draw a card if an opponent has cast a blue or black spell this "
        "turn. Spells you control can't be countered this turn.",
        "draws only if an opponent has cast a blue or black spell this turn",
    ),
    (
        "Grave Bird",
        "Creature \u2014 Bird",
        2,
        "When this creature enters, draw a card if a creature died this turn.",
        "draws only if a creature died this turn",
    ),
    (
        "More If Not",
        "Instant",
        1,
        "Draw a card, then draw another card if a creature died this turn.",
        "",
    ),
    # Your opponent has a say in it (Intuition, Gifts Ungiven).
    (
        "Three to Choose",
        "Instant",
        3,
        "Search your library for three cards and reveal them. Target opponent "
        "chooses one. Put that card into your hand and the rest into your "
        "graveyard. Then shuffle.",
        "finds you cards an opponent picks from, which the sims don't play",
    ),
    # The card you name is the one you want (Demonic Consultation).
    (
        "Name It",
        "Instant",
        1,
        "Choose a card name. Reveal cards from the top of your library until "
        "you reveal a card with the chosen name. Put that card into your hand "
        "and exile all other cards revealed this way.",
        "finds you a card, which the sims don't play",
    ),
    (
        "Sure Spray",
        "Instant",
        1,
        "Draw a card. If you control a Fish, draw a card.",
        "",
    ),
    # Hazezon, Shaper of Sand gets back lands, not any card.
    (
        "Shaper",
        "Creature",
        3,
        "You may play Desert lands from your graveyard.",
        "gets lands back from your graveyard",
    ),
    # Colossal Grave-Reaver plays a creature you mill; Hedge Shredder's lands
    # are ramp, and Narcomoeba plays only itself.
    (
        "Reaver",
        "Creature",
        8,
        "Whenever one or more creature cards are put into your graveyard from "
        "your library, put one of them onto the battlefield.",
        "brings cards back from the graveyard",
    ),
    (
        "Milled",
        "Creature",
        2,
        "When this card is put into your graveyard from your library, you may "
        "put it onto the battlefield.",
        "",
    ),
    # Thrilling Encore names the battlefield before the graveyards.
    (
        "Encore",
        "Instant",
        5,
        "Put onto the battlefield under your control all creature cards in "
        "all graveyards that were put there from the battlefield this turn.",
        "brings cards back from the graveyard",
    ),
    # Scrap Mastery does with artifacts what Living Death does.
    (
        "Scrap",
        "Sorcery",
        5,
        "Each player exiles all artifact cards from their graveyard, then "
        "sacrifices all artifacts they control, then puts all cards they "
        "exiled this way onto the battlefield.",
        "brings cards back from the graveyard",
    ),
    # God-Pharaoh's Gift and Feldon of the Third Path bring back a copy.
    (
        "Pharaoh",
        "Artifact",
        7,
        "At the beginning of combat on your turn, you may exile a creature "
        "card from your graveyard. If you do, create a token that's a copy of "
        "that card, except it's a 4/4 black Zombie.",
        "brings cards back from the graveyard",
    ),
    (
        "Feldon",
        "Creature",
        3,
        "{2}{R}, {T}: Create a token that's a copy of target creature card in "
        "your graveyard. It gains haste.",
        "brings cards back from the graveyard",
    ),
    # Foggy Swamp Visions copies cards from any graveyards.
    (
        "Visions",
        "Sorcery",
        3,
        "Exile X target creature cards from graveyards. For each creature "
        "card exiled this way, create a token that's a copy of it.",
        "brings cards back from the graveyard",
    ),
    # Back from the Brink makes you pay for it.
    (
        "Brink",
        "Enchantment",
        6,
        "Exile a creature card from your graveyard and pay its mana cost: "
        "Create a token that's a copy of that card.",
        "",
    ),
    # Oblivion's Hunger says when it draws last.
    (
        "Hunger",
        "Instant",
        1,
        "Target creature you control gains indestructible until end of turn. "
        "Draw a card if that creature has a +1/+1 counter on it.",
        "draws only sometimes (if that creature has a +1/+1 counter on it)",
    ),
    # Stormshriek Feral's ability isn't what its other half's draw costs.
    (
        "Feral",
        "Sorcery",
        2,
        "{1}{R}: This creature gets +1/+0 until end of turn. // Discard a "
        "card. If you do, draw two cards.",
        "",
    ),
    # A Good Day to Die and Desperate Measures draw only if it dies.
    (
        "Good Day",
        "Instant",
        1,
        "Target creature gets +2/+0 until end of turn. When that creature dies "
        "this turn, you draw a card.",
        "draws only sometimes (when that creature dies this turn)",
    ),
    (
        "Measures",
        "Instant",
        1,
        "Target creature gets +1/-1 until end of turn. When it dies under your "
        "control this turn, draw two cards.",
        "draws only sometimes (when it dies under your control this turn)",
    ),
    # Denethor, Stone Seer pays once, and the monarch draws every turn.
    (
        "Steward",
        "Creature",
        2,
        "{3}{R}, {T}, Sacrifice this creature: You become the monarch.",
        "draws only after you pay 4 mana, played as a 3-mana card that draws",
    ),
    (
        "Spectral Sailor",
        "Creature — Spirit Pirate",
        1,
        "Flash\nFlying\n{3}{U}: Draw a card.",
        "draws only for 4 mana each time, played as a 3-mana card that draws",
    ),
    (
        "Free Sailor",
        "Creature — Spirit Pirate",
        1,
        "{3}{U}: Draw a card.\nWhenever this creature deals combat damage to "
        "a player, draw a card.",
        "",
    ),
    # Arcane Investigator pays for the roll, whatever the die says.
    (
        "Investigator",
        "Creature",
        2,
        "{5}{U}: Roll a d20.\n1\u20149 | Draw a card.\n10\u201420 | Look at "
        "the top three cards of your library. Put one of them into your hand.",
        "draws only for 6 mana each time, played as a 3-mana card that draws",
    ),
    # A list of types has commas in it, and Fabricate's doesn't.
    (
        "Jeskai Monument",
        "Artifact",
        2,
        "When this artifact enters, search your library for a basic Island, "
        "Mountain, or Plains card, reveal it, put it into your hand, then "
        "shuffle.",
        "finds you a basic Island, Mountain, or Plains card, which",
    ),
    (
        "Three Dreams",
        "Sorcery",
        5,
        "Search your library for up to three Aura cards with different names, "
        "reveal them, put them into your hand, then shuffle.",
        "finds you up to three Aura cards with different names, which",
    ),
    # Spinerock Knoll.
    (
        "Knoll",
        "Land",
        0,
        "Hideaway 4\nThis land enters tapped.\n{T}: Add {R}.\n{R}, {T}: You "
        "may play the exiled card without paying its mana cost if an opponent "
        "was dealt 7 or more damage this turn.",
        "can get cards into play for free",
    ),
    # Cavern-Hoard Dragon's note was about its Treasure only, not its 9 mana.
    (
        "Hoard",
        "Creature \u2014 Dragon",
        9,
        "This spell costs {X} less to cast, where X is the greatest number of "
        "artifacts an opponent controls.\nWhenever this creature deals combat "
        "damage to a player, create a Treasure token.",
        "makes Treasure, and can cost less than its mana value, played as a "
        "plain spell",
    ),
    # Search for Glory's note named only the first of its three.
    (
        "Search for Fame",
        "Sorcery",
        3,
        "Search your library for a snow permanent card, a legendary card, or "
        "a Saga card, reveal it, put it into your hand, then shuffle.",
        "finds you a snow permanent card, a legendary card, or a Saga card, "
        "which",
    ),
    # Beseech the Mirror exiles the card first, a Saga's come one by one, and
    # Scholar of New Horizons may put its Plains into play.
    (
        "Beseech the Pool",
        "Sorcery",
        4,
        "Search your library for a card, exile it face down, then shuffle. "
        "Put the exiled card into your hand if it wasn't cast this way.",
        "finds you a card, which",
    ),
    (
        "Roads to Fame",
        "Enchantment \u2014 Saga",
        2,
        "I \u2014 Search your library for up to two basic Plains cards, exile "
        "them, then shuffle.\nII, III \u2014 Put a card exiled with this Saga "
        "into its owner's hand.",
        "finds you up to two basic Plains cards, which",
    ),
    (
        "Scholar of Maps",
        "Creature",
        2,
        "{T}: Search your library for a Plains card and reveal it. If an "
        "opponent controls more lands than you, you may put that card onto "
        "the battlefield tapped. If you don't put the card onto the "
        "battlefield, put it into your hand. Then shuffle.",
        "finds you a Plains card, which",
    ),
    # Aang's Journey finds the second card only if it's kicked.
    (
        "Kicked Journey",
        "Sorcery",
        2,
        "Kicker {2}\nSearch your library for a basic land card. If this spell "
        "was kicked, instead search your library for a basic land card and a "
        "Shrine card. Reveal those cards, put them into your hand, then "
        "shuffle.",
        "finds you a basic land card, which",
    ),
    # Goblin Ringleader and Lead the Stampede may find several.
    (
        "Goblin Ringmaster",
        "Creature \u2014 Goblin",
        4,
        "When this creature enters, reveal the top four cards of your "
        "library. Put all Goblin cards revealed this way into your hand and "
        "the rest on the bottom of your library in any order.",
        "may find you Goblin cards, which",
    ),
    (
        "Lead the Charge",
        "Sorcery",
        3,
        "Look at the top five cards of your library. You may reveal any "
        "number of creature cards from among them and put the revealed cards "
        "into your hand. Put the rest on the bottom of your library in any "
        "order.",
        "may find you creature cards, which",
    ),
    # Conflux shows its cards in a sentence of its own, and had no note.
    (
        "Confluence of Two",
        "Sorcery",
        8,
        "Search your library for a white card and a blue card. Reveal those "
        "cards, put them into your hand, then shuffle.",
        "finds you a white card and a blue card, which",
    ),
    (
        "Conflation",
        "Sorcery",
        8,
        "Search your library for a white card, a blue card, and a black card. "
        "Reveal those cards, put them into your hand, then shuffle.",
        "finds you a white card, a blue card, and a black card, which",
    ),
    # Niv-Mizzet, Supreme gives only two-color cards jump-start, and Wire
    # Surgeons gives encore.
    (
        "Supreme Dragon",
        "Legendary Creature",
        5,
        "Each instant and sorcery card in your graveyard that's exactly two "
        "colors has jump-start.",
        "can play cards from your graveyard",
    ),
    (
        "Wire Doctors",
        "Creature",
        5,
        "Each artifact creature card in your graveyard has encore. Its encore "
        "cost is equal to its mana cost.",
        "can play cards from your graveyard",
    ),
    # Rebound and the like cast a spell a second time.
    (
        "Shock Again",
        "Instant",
        4,
        "This spell deals 2 damage to any target.\nRebound (If you cast this "
        "spell from your hand, exile it as it resolves.)",
        "can be cast again for free, which the sims don't play",
    ),
    (
        "Cast in Time",
        "Enchantment",
        7,
        "Instant and sorcery spells you control have rebound.",
        "can get cards into play for free",
    ),
    # A plotted card is free later (Kellan Joins Up).
    (
        "Plotting Along",
        "Enchantment",
        3,
        "When this enchantment enters, you may exile a nonland card with mana "
        "value 3 or less from your hand. If you do, it becomes plotted.",
        "can get cards into play for free",
    ),
    # Omenpath Journey sets its lands aside, and then plays them.
    (
        "Omen Journey",
        "Enchantment",
        4,
        "When this enchantment enters, search your library for up to five "
        "land cards that have different names, exile them, then shuffle.\n"
        "At the beginning of your end step, choose a card at random exiled "
        "with this enchantment and put it onto the battlefield tapped.",
        "finds lands in a way the sims don't play",
    ),
    # Victimize had no note: it sacrifices a creature in between.
    (
        "Victimizer",
        "Sorcery",
        3,
        "Choose two target creature cards in your graveyard. Sacrifice a "
        "creature. If you do, return the chosen cards to the battlefield "
        "tapped.",
        "brings cards back from the graveyard",
    ),
    # Draw that's saved up for had no note: Aetherflux Conduit's energy, in
    # words or in symbols (Dr. Madison Li), and Waterbender Ascension's
    # counters. One counter it comes with is no wait (Ingenious Prodigy).
    (
        "Conduit",
        "Artifact",
        6,
        "Whenever you cast a spell, you get {E}.\n{T}, Pay fifty {E}: Draw "
        "seven cards.",
        "costs 6 and draws only for 50 energy each time, played as",
    ),
    (
        "Madison",
        "Creature",
        3,
        "Whenever you cast an artifact spell, you get {E}.\n{T}, Pay "
        "{E}{E}{E}: Draw a card.",
        "draws only for 3 energy each time, played as",
    ),
    (
        "Ascension",
        "Enchantment",
        2,
        "Whenever a creature you control deals combat damage to a player, put "
        "a quest counter on this enchantment. Then if it has four or more "
        "quest counters on it, draw a card.",
        "draws only once it has four quest counters, played as",
    ),
    (
        "Prodigy",
        "Creature",
        3,
        "At the beginning of your upkeep, if this creature has one or more "
        "+1/+1 counters on it, you may remove a +1/+1 counter from it. If you "
        "do, draw a card.",
        "",
    ),
    # A deck of Leylines was told nothing of the ones that start in play.
    (
        "Leyline",
        "Enchantment",
        4,
        "If this card is in your opening hand, you may begin the game with it "
        "on the battlefield.\nYou have hexproof.",
        "can start in play for free, but only if it's in your opening hand, "
        "which the sims don't play, played as a plain spell",
    ),
    # Fabricate had no note, and Casey Jones, who only may find one, did.
    (
        "Fabricate",
        "Sorcery",
        3,
        "Search your library for an artifact card, reveal it, put it into "
        "your hand, then shuffle.",
        "finds you an artifact card, which the sims don't play, played as a "
        "plain spell",
    ),
    # A card that finds one and does more had only the rest in its note:
    # Instrument of the Bards, Beseech the Mirror, Thunderous Debut.
    (
        "Bard's Instrument",
        "Artifact",
        1,
        "{3}{G}, {T}: Search your library for a creature card, reveal it, and "
        "put it into your hand. If that card is legendary, create a Treasure "
        "token. Then shuffle.",
        "finds you a creature card, and makes Treasure, played as a plain "
        "spell",
    ),
    (
        "Mirror",
        "Sorcery",
        4,
        "Bargain\nSearch your library for a card, exile it face down, then "
        "shuffle. If this spell was bargained, you may cast the exiled card "
        "without paying its mana cost if that spell's mana value is 4 or "
        "less. Put the exiled card into your hand if it wasn't cast this way.",
        "finds you a card, and can get cards into play for free, but only if "
        "this spell was bargained, which the sims don't play",
    ),
    (
        "Debut",
        "Sorcery",
        8,
        "Bargain\nLook at the top twenty cards of your library. You may "
        "reveal up to two creature cards from among them. If this spell was "
        "bargained, put the revealed cards onto the battlefield. Otherwise, "
        "put the revealed cards into your hand. Then shuffle.",
        "may find you creature cards, and can get cards into play for free, "
        "but only if this spell was bargained, which the sims don't play",
    ),
    (
        "Mystic",
        "Instant",
        1,
        "Search your library for an instant or sorcery card, reveal it, then "
        "shuffle and put that card on top.",
        "",
    ),
    # Knight of the White Orchid finds a land only when you're behind; a kicked
    # spell that finds one either way needs nothing.
    (
        "Orchid",
        "Creature \u2014 Knight",
        2,
        "When this creature enters, if an opponent controls more lands than "
        "you, you may search your library for a Plains card, put it onto the "
        "battlefield, then shuffle.",
        "puts a land into play only if an opponent controls more lands than "
        "you, played as a 2-mana spell that finds a land",
    ),
    (
        "Kicked",
        "Sorcery",
        2,
        "Search your library for a basic land card, put it onto the "
        "battlefield, then shuffle. If this spell was kicked, untap all lands "
        "put onto the battlefield this way.",
        "",
    ),
    # An Offer You Can't Refuse gives its Treasure to an opponent; Generous
    # Plunderer gives one and keeps one.
    (
        "Offer",
        "Instant",
        1,
        "Counter target noncreature spell. Its controller creates two "
        "Treasure tokens.",
        "",
    ),
    (
        "Plunderer",
        "Creature \u2014 Human",
        2,
        "At the beginning of your upkeep, you may create a tapped Treasure "
        "token. When you do, target opponent creates a tapped Treasure token.",
        "makes Treasure, played as a plain spell",
    ),
    # Casey Jones, Jury-Rig Justiciar had no note. Minimus Containment turns
    # what's usually an opponent's into a Treasure; Drain Power's mana is yours.
    (
        "Casey",
        "Creature \u2014 Human",
        2,
        "When this creature enters, look at the top four cards of your "
        "library. You may reveal an Equipment card from among them and put it "
        "into your hand. Put the rest on the bottom of your library.",
        "may find you an Equipment card, which the sims don't play, played as "
        "a plain spell",
    ),
    (
        "Containment",
        "Enchantment \u2014 Aura",
        3,
        "Enchant nonland permanent\nEnchanted permanent is a Treasure "
        'artifact with "{T}, Sacrifice this artifact: Add one mana of any '
        'color," and it loses all other abilities.',
        "",
    ),
    (
        "Drain",
        "Sorcery",
        2,
        "Target player activates a mana ability of each land they control. "
        "Then that player loses all unspent mana and you add the mana lost "
        "this way.",
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    # Underworld Breach, Snapcaster Mage, Goblin Welder and Wheel of Fortune
    # had no note; Wheel and Deal's opponents throw away their hands, not you.
    (
        "Breach",
        "Enchantment",
        2,
        "Each nonland card in your graveyard has escape.",
        "can play cards from your graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Locker",
        "Artifact",
        4,
        "{T}: Until end of turn, each creature card in your graveyard gains "
        '"Escape\u2014{3}{B}, Exile four other cards from your graveyard."',
        "can play cards from your graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Snap Mage",
        "Creature \u2014 Wizard",
        2,
        "When this creature enters, target instant or sorcery card in your "
        "graveyard gains flashback until end of turn.",
        "can play cards from your graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Welder",
        "Creature \u2014 Goblin Artificer",
        1,
        "{T}: Choose target artifact a player controls and target artifact "
        "card in that player's graveyard. If both targets are still legal as "
        "this ability resolves, that player simultaneously sacrifices the "
        "artifact and returns the artifact card to the battlefield.",
        "brings cards back from the graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Wheel",
        "Sorcery",
        3,
        "Each player discards their hand, then draws seven cards.",
        "throws away your hand to draw a new one, which the sims don't play, "
        "played as a plain spell",
    ),
    # A hand shuffled away is as gone (Timetwister), however many sentences come
    # before the draw (Diminishing Returns) and whatever else goes with it (Sway
    # of the Stars): all three counted as drawing three.
    (
        "Twister",
        "Sorcery",
        3,
        "Each player shuffles their hand and graveyard into their library, "
        "then draws seven cards.",
        "throws away your hand to draw a new one, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Returns",
        "Sorcery",
        4,
        "Each player shuffles their hand and graveyard into their library. You "
        "exile the top ten cards of your library. Then each player draws up to "
        "seven cards.",
        "throws away your hand to draw a new one, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Sway",
        "Sorcery",
        10,
        "Each player shuffles their hand, graveyard, and all permanents they "
        "own into their library, then draws seven cards.",
        "throws away your hand to draw a new one, which the sims don't play, "
        "played as a plain spell",
    ),
    # Faith's Reward and Moira, Urborg Haunt had no note: where it goes comes
    # first.
    (
        "Reward",
        "Instant",
        4,
        "Return to the battlefield all permanent cards in your graveyard that "
        "were put there from the battlefield this turn.",
        "brings cards back from the graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    # Sauron, the Dark Lord says it in two sentences.
    (
        "Wheel Lord",
        "Creature",
        6,
        "Whenever the Ring tempts you, you may discard your hand. If you do, "
        "draw four cards.",
        "throws away your hand to draw a new one, which the sims don't play, "
        "played as a plain spell",
    ),
    # Carpet of Flowers: "once a turn" isn't something it needs.
    (
        "Carpet",
        "Enchantment",
        1,
        "At the beginning of each of your main phases, if you haven't added "
        "mana with this ability this turn, you may add {G}{G}.",
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    (
        "Their Wheel",
        "Instant",
        4,
        "Any number of target opponents each discard their hands, then draw "
        "seven cards.",
        "",
    ),
    # Cards like Bolas's Citadel, Force of Will and Nyxbloom Ancient, and what
    # must stay without a note.
    (
        "Top Citadel",
        "Legendary Artifact",
        6,
        "You may play lands and cast spells from the top of your library.",
        "can play cards from the top of your library, which the sims don't "
        "play, played as a plain spell",
    ),
    (
        "Night Whale",
        "Artifact \u2014 Vehicle",
        4,
        "As long as this Vehicle attacked this turn, you may play the top card "
        "of your library.",
        "can play cards from the top of your library, but only as long as this "
        "Vehicle attacked this turn, which the sims don't play, played as a "
        "plain spell",
    ),
    (
        "Dissident",
        "Creature — Human",
        4,
        "Once during each of your turns, you may cast an instant or "
        "sorcery spell from your graveyard.",
        "can play cards from your graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Tide",
        "Creature — Elemental",
        6,
        "During each of your turns, you may play a land and cast a "
        "permanent spell of each permanent type from your graveyard.",
        "can play cards from your graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Only Itself",
        "Creature — Zombie",
        2,
        "You may cast this card from your graveyard.",
        "",
    ),
    # Theater of Horrors.
    (
        "Theater",
        "Enchantment",
        3,
        "At the beginning of your upkeep, exile the top card of your library."
        "\nDuring your turn, if an opponent lost life this turn, you may play "
        "lands and cast spells from among cards exiled with this enchantment.",
        "can play cards it exiles from your library, but only if an opponent",
    ),
    # Raul, Trouble Shooter, and Grolnok, the Omnivore.
    (
        "Trouble Maker",
        "Creature — Human Rogue",
        3,
        "Once during each of your turns, you may cast a spell from among "
        "cards in your graveyard that were milled this turn.",
        "can play cards from your graveyard, which",
    ),
    (
        "Croaker",
        "Creature — Frog",
        4,
        "Whenever a permanent card is put into your graveyard from your "
        "library, exile it with a croak counter on it.\nYou may play lands "
        "and cast spells from among cards you own in exile with croak "
        "counters on them.",
        "can play cards from your graveyard, which",
    ),
    # Mnemonic Betrayal, Hostage Taker and Draugr Necromancer.
    (
        "Betrayal",
        "Sorcery",
        3,
        "Exile all opponents' graveyards. You may cast spells from among "
        "those cards this turn.",
        "can play other players' cards, which",
    ),
    (
        "Hostage Holder",
        "Creature — Human Pirate",
        4,
        "When this creature enters, exile another target creature or artifact "
        "until this creature leaves the battlefield. You may cast that card "
        "for as long as it remains exiled.",
        "can play other players' cards, which",
    ),
    (
        "Ice Necromancer",
        "Creature — Zombie Cleric",
        4,
        "You may cast spells from among cards in exile your opponents own "
        "with ice counters on them.",
        "can play other players' cards, which",
    ),
    # Dream Halls, Spelltwine and Brain in a Jar, whose other ability is the
    # expensive one.
    (
        "Dream Rooms",
        "Enchantment",
        5,
        "Rather than pay the mana cost for a spell, its controller may "
        "discard a card that shares a color with that spell.",
        "can get cards into play for free, which",
    ),
    (
        "Spelltwin",
        "Sorcery",
        6,
        "Exile target instant or sorcery card from your graveyard. Copy that "
        "card. Cast the copy if able without paying its mana cost.",
        "can get cards into play for free, which",
    ),
    (
        "Brain in a Box",
        "Artifact",
        2,
        "{1}, {T}: Put a charge counter on this artifact, then you may cast "
        "an instant or sorcery spell with mana value equal to the number of "
        "charge counters on this artifact from your hand without paying its "
        "mana cost.\n{3}, {T}, Remove X charge counters from this artifact: "
        "Scry X.",
        "can get cards into play for free, which",
    ),
    (
        "Way of the Strong",
        "Enchantment",
        3,
        "When this enchantment enters, empower Jace 5.",
        "makes a Jace that can draw cards, which",
    ),
    # Its Jace has too little loyalty to draw.
    ("Academic Descent", "Instant", 2, "Empower Jace 2.", ""),
    (
        "Run with the Ancestors",
        "Sorcery",
        5,
        "Return up to one target permanent card from your graveyard to your "
        "hand. Discover 4.",
        "can get cards into play for free, which",
    ),
    (
        "Jhoira of the Suspense",
        "Creature — Human Wizard",
        3,
        "{2}, Exile a nonland card from your hand: Put four time counters on "
        "the exiled card. If it doesn't have suspend, it gains suspend.",
        "can get cards into play for free, which",
    ),
    # Their spell comes back, not one of yours (Delay).
    (
        "Postpone",
        "Instant",
        2,
        "Counter target spell. If the spell is countered this way, exile it "
        "with three time counters on it instead of putting it into its "
        "owner's graveyard. If it doesn't have suspend, it gains suspend.",
        "",
    ),
    (
        "Transwarp Hut",
        "Artifact — Spacecraft",
        3,
        "When this Spacecraft enters, mill five cards. You may put up to two "
        "artifact cards from among them into your hand.",
        "may find you artifact cards, which the sims don't play, played as a "
        "plain spell",
    ),
    (
        "Borg Alcove",
        "Enchantment",
        8,
        "At the beginning of your end step, assimilate target creature card "
        "from a graveyard. (Put it onto the battlefield under your control "
        "with a +1/+1 counter.)",
        "brings cards back from the graveyard, which the sims don't play, "
        "played as a plain spell",
    ),
    # The Great Henge seldom costs all 9.
    (
        "The Good Henge",
        "Legendary Artifact",
        9,
        "This spell costs {X} less to cast, where X is the greatest power "
        "among creatures you control.\nWhenever a nontoken creature you "
        "control enters, draw a card.",
        "costs up to 9, played as a 3-mana card that draws an extra card "
        "every turn",
    ),
    (
        "Prophet of Two",
        "Creature — Human Wizard",
        3,
        "If you would draw a card, exile the top two cards of your library "
        "instead. You may play those cards this turn.",
        "draws more each time you draw, which the sims don't play, played "
        "as a plain spell",
    ),
    # Floodhound: 3 to make the Clue, and 2 to draw with it.
    (
        "Bloodhound",
        "Creature — Elemental Dog",
        1,
        "{3}, {T}: Investigate.",
        "draws only for 5 mana each time, played as a 3-mana card that draws "
        "an extra card every turn",
    ),
    (
        "Bright Ultimatum",
        "Sorcery",
        7,
        "Exile the top five cards of your library. An opponent separates "
        "those cards into two piles. You may play lands and cast spells from "
        "one of those piles. If you cast a spell this way, you cast it "
        "without paying its mana cost.",
        "can get cards into play for free, which the sims don't play, played "
        "as a plain spell",
    ),
    (
        "Free for All",
        "Enchantment",
        4,
        "Any player may cast creature spells with mana value 3 or less "
        "without paying their mana costs and as though they had flash.",
        "can get cards into play for free, which the sims don't play, played "
        "as a plain spell",
    ),
    (
        "Flash Giver",
        "Creature — Faerie",
        4,
        "You may cast spells as though they had flash.",
        "",
    ),
    (
        "Ageless",
        "Enchantment",
        4,
        "If you would draw a card except the first one you draw in each of "
        "your draw steps, draw two cards instead.",
        "draws more each time you draw, which the sims don't play, played "
        "as a plain spell",
    ),
    (
        "Lich",
        "Creature — Zombie",
        5,
        "If you would draw a card, instead look at the top three cards of "
        "your library, then put one into your hand and the rest into your "
        "graveyard.",
        "",
    ),
    (
        "Willful",
        "Instant",
        5,
        "You may pay 1 life and exile a blue card from your hand rather "
        "than pay this spell's mana cost.\nCounter target spell.",
        "can cost less than its mana value, which the sims don't play, "
        "played as a plain spell",
    ),
    (
        "Guardian",
        "Instant",
        3,
        "If you control a commander, you may cast this spell without "
        "paying its mana cost.\nCounter target spell.",
        "can cost less than its mana value, but only if you control a "
        "commander, which the sims don't play, played as a plain spell",
    ),
    # A cheaper way to cast your other cards (Ezio Auditore da Firenze,
    # Molecule Man). Not one that costs more (Zinnia, Valley's Voice).
    (
        "Hidden Blades",
        "Enchantment",
        3,
        "Assassin spells you cast have freerunning {B}{B}.",
        "makes spells cheaper, played as a plain spell",
    ),
    (
        "Small Miracles",
        "Enchantment",
        3,
        "Nonland cards in your hand have miracle {0}.",
        "makes spells cheaper, played as a plain spell",
    ),
    (
        "Many Children",
        "Enchantment",
        3,
        "Creature spells you cast gain offspring {2} as you cast them.",
        "",
    ),
    (
        "Five Suns",
        "Artifact",
        3,
        "You may pay {W}{U}{B}{R}{G} rather than pay the mana cost for "
        "spells you cast.",
        "makes spells cheaper, played as a plain spell",
    ),
    (
        "Old Binding",
        "Enchantment — Saga",
        4,
        "II \u2014 Search your library for a Forest card, put it onto the "
        "battlefield tapped, then shuffle.",
        "finds lands in a way the sims don't play, played as a plain spell",
    ),
    (
        "Bloom Ancient",
        "Creature — Elemental",
        7,
        "If you tap a permanent for mana, it produces three times as much "
        "of that mana instead.",
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    # A planeswalker's draw is said next to what else it does (Will Kenrith).
    (
        "Cheap Walker",
        "Legendary Planeswalker",
        6,
        "\u22122: Target player draws two cards. Until your next turn, instant "
        "spells that player casts cost {2} less to cast.",
        "makes spells cheaper, and draws with a minus ability, which the sims "
        "don't play, played as a plain spell",
    ),
    (
        "Their Walker",
        "Legendary Planeswalker",
        4,
        "\u22122: Destroy target creature. Its controller draws two cards.",
        "",
    ),
    # The cards are chosen first, and come back a sentence later (Continue?).
    (
        "Second Chance",
        "Instant",
        2,
        "Choose up to four target creature cards in your graveyard that were "
        "put there from the battlefield this turn. Return them to the "
        "battlefield.",
        "brings cards back from the graveyard",
    ),
    (
        "Blinker",
        "Creature",
        2,
        "{W}, Exile three cards from your graveyard: This creature gains "
        "first strike until end of turn.\nDiscard a card: Exile this creature. "
        "Return it to the battlefield under its owner's control.",
        "",
    ),
    # Suspended, a card comes turns after it's paid for.
    (
        "Late Spell",
        "Sorcery",
        0,
        "Suspend 3\u2014{1}{G}{G}\nDestroy all creatures.",
        "comes 3 turns after you pay for it, played as a plain spell",
    ),
    (
        "Late Draw",
        "Sorcery",
        0,
        "Suspend 4\u2014{U}\nTarget player draws three cards.",
        "comes 4 turns after you pay for it, played as a 4-mana spell that "
        "draws three",
    ),
    (
        "Late Reanimation",
        "Sorcery",
        0,
        "Suspend 2\u2014{1}{W}\nReturn all creature cards from your graveyard "
        "to the battlefield.",
        "brings cards back from the graveyard, which the sims don't play, and "
        "comes 2 turns after you pay for it, played as a plain spell",
    ),
    # Springleaf Drum makes nothing until you have a creature to tap.
    (
        "Camp Drum",
        "Artifact",
        1,
        "{T}, Tap an untapped creature you control: Add one mana of any color.",
        "costs 1 and adds 1, but only if you tap an untapped creature you "
        "control, played as a 2-mana rock",
    ),
    # Helga, Skittish Seer's note said nothing of the cards she draws.
    (
        "Seer of Tests",
        "Creature",
        4,
        "Whenever you cast a creature spell, draw a card.\n{T}: Add {G}.",
        "costs 4 and adds 1, and can draw cards too, which the sims don't "
        "play, played as a 2-mana rock",
    ),
    # Keywords that get a card out for less, each at a price of its own.
    (
        "Webbed Girl",
        "Creature",
        5,
        "Web-slinging {2}{W}\nFlying, vigilance",
        "can be cast for 3 mana (web-slinging), which the sims don't play",
    ),
    (
        "Quiet Ninja",
        "Creature",
        4,
        "Ninjutsu {1}{B}\nMenace",
        "can be put into play for 2 mana (ninjutsu), which the sims don't",
    ),
    # Thousand-Faced Shadow's costs more, for coming in attacking.
    (
        "Loud Ninja",
        "Creature",
        1,
        "Ninjutsu {2}{U}{U}\nFlying",
        "",
    ),
    # Higure, the Still Wind's note says what he finds and what he costs.
    (
        "Still Ninja",
        "Creature",
        5,
        "Ninjutsu {2}{U}{U}\nWhenever this creature deals combat damage to a "
        "player, you may search your library for a Ninja card, reveal it, put "
        "it into your hand, then shuffle.",
        "finds you a Ninja card, which the sims don't play, and can be put "
        "into play for 4 mana (ninjutsu), played as a plain spell",
    ),
    # Vibrance's condition is for the land, not for its price.
    (
        "Vibrant Test",
        "Creature",
        5,
        "When this creature enters, if {G}{G} was spent to cast it, search "
        "your library for a land card, reveal it, put it into your hand, then "
        "shuffle.\nEvoke {R/G}{R/G}",
        "finds you a land card, but only if {G}{G} was spent to cast it, "
        "which the sims don't play, and can be cast for 2 mana (evoke)",
    ),
    # Mulldrifter's note says he draws two, for the sims' creature draws one.
    (
        "Drifter",
        "Creature",
        5,
        "Flying\nWhen this creature enters, draw two cards.",
        "costs 5 and draws two, played as a 2-mana creature that draws a card",
    ),
    # Fblthp, the Lost draws two only if he came from your library.
    (
        "Lost Test",
        "Creature",
        3,
        "When this creature enters, draw a card. If it entered from your "
        "library, draw two cards instead.",
        "costs 3, played as a 2-mana creature that draws a card",
    ),
    # Casey Jones, Vigilante's three cards are gone again a turn later.
    (
        "Borrowing Test",
        "Creature",
        3,
        "When this creature enters, draw three cards. At the beginning of "
        "your next upkeep, discard three cards at random.",
        "costs 3, played as a 2-mana creature that draws a card",
    ),
    # Triarch Praetorian draws nothing when you cast it.
    (
        "Risen Test",
        "Creature",
        2,
        "When this creature enters from a graveyard, you draw two cards.",
        "",
    ),
    # Mox Amber makes nothing until you have one of these out.
    (
        "Mox Ember",
        "Artifact",
        0,
        "{T}: Add one mana of any color among legendary creatures and "
        "planeswalkers you control.",
        "costs 0 and adds 1, but only if you control legendary creatures or "
        "planeswalkers, played as a 2-mana rock",
    ),
    # Mox Jasper's note said "if you control a dragon".
    (
        "Mox Scale",
        "Artifact",
        0,
        "{T}: Add one mana of any color. Activate only if you control a "
        "Dragon.",
        "costs 0 and adds 1, but only if you control a Dragon, played as a "
        "2-mana rock",
    ),
    # Wakeroot Elemental pays more for the land than the land makes.
    (
        "Waker",
        "Creature",
        6,
        "{G}{G}{G}{G}{G}: Untap target land you control. It becomes a 5/5 "
        "Elemental creature with haste. It's still a land.",
        "",
    ),
    # Harness the Storm needs a second copy of a spell.
    (
        "Harness",
        "Enchantment",
        3,
        "Whenever you cast an instant or sorcery spell from your hand, you "
        "may cast target card with the same name as that spell from your "
        "graveyard.",
        "",
    ),
    # Strongbox Raider's draw takes three sentences to say.
    (
        "Boxer",
        "Creature",
        4,
        "Raid \u2014 When this creature enters, if you attacked this turn, "
        "exile the top two cards of your library. Choose one of them. Until "
        "the end of your next turn, you may play that card.",
        "costs 4 and draws only if you attacked this turn, played as a "
        "2-mana creature",
    ),
    # Sculptor of Winter, Arbor Elf for snow lands.
    (
        "Carver of Winter",
        "Snow Creature \u2014 Elf",
        2,
        "{T}: Untap target snow land.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    # Daru Cavalier finds another Daru Cavalier, and a Commander deck has only
    # one. It can have as many as you like of Tempest Hawk.
    (
        "Lone Cavalier",
        "Creature",
        4,
        "When this creature enters, you may search your library for a card "
        "named Lone Cavalier, reveal it, put it into your hand, then shuffle.",
        "",
    ),
    (
        "Mother",
        "Creature",
        7,
        "When this creature enters, search your library for up to five Dragon "
        "cards not named Mother that each have different names, reveal them, "
        "put them into your hand, then shuffle.",
        "finds you up to five Dragon cards not named Mother that each have "
        "different names",
    ),
    (
        "Flock Hawk",
        "Creature",
        3,
        "When this creature enters, you may search your library for a card "
        "named Flock Hawk, reveal it, put it into your hand, then shuffle."
        "\nA deck can have any number of cards named Flock Hawk.",
        "finds you a card named Flock Hawk, which the sims don't play, played "
        "as a plain spell",
    ),
    # Liliana's Influence, whose card has a comma in its name, and looks in
    # more places than your library.
    (
        "Influence",
        "Sorcery",
        6,
        "You may search your library and/or graveyard for a card named Oko, "
        "the Trickster, reveal it, and put it into your hand. If you search "
        "your library this way, shuffle.",
        "finds you a card named Oko, the Trickster, which the sims don't "
        "play, played as a plain spell",
    ),
    # Boonweaver Giant looks in your hand too.
    (
        "Boon Giant",
        "Creature \u2014 Giant",
        7,
        "When this creature enters, you may search your graveyard, hand, "
        "and/or library for an Aura card and put it onto the battlefield "
        "attached to this creature.",
        "can get cards into play for free, which the sims don't play, played "
        "as a plain spell",
    ),
    # Frantic Search, which gives back the mana it costs.
    (
        "Hurried Search",
        "Instant",
        3,
        "Draw two cards, then discard two cards. Untap up to three lands.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    # Mana that isn't the card's own "{T}: Add {G}" (Kiora's Follower, Derevi,
    # Early Harvest), and what only looks like it.
    (
        "Follower",
        "Creature",
        2,
        "{T}: Untap another target permanent.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    (
        "Tactician",
        "Creature",
        3,
        "Whenever a creature you control deals combat damage to a player, you "
        "may tap or untap target permanent.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    (
        "Early Reaping",
        "Instant",
        3,
        "Target player untaps all basic lands they control.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    (
        "Mist Captain",
        "Creature",
        3,
        "{1}{U}, {T}: You may tap or untap target permanent.",
        "",
    ),
    (
        "Curse of Rest",
        "Enchantment",
        3,
        "Whenever a player attacks enchanted player with one or more "
        "creatures, that attacking player may tap or untap target permanent "
        "of their choice.",
        "",
    ),
    # Magus of the Coffers, Avatar Roku, Sakiko, Doubling Cube, Tectonic Split.
    (
        "Coffer Mage",
        "Creature",
        5,
        "{2}, {T}: Add {B} for each Swamp you control.",
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    (
        "Fire Avatar",
        "Creature",
        5,
        "Whenever a player attacks, add six {R}.",
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    (
        "Summer Mother",
        "Creature",
        6,
        "Whenever a creature you control deals combat damage to a player, add "
        "that much {G}.",
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    (
        "Twice Cube",
        "Artifact",
        2,
        "{3}, {T}: Double the amount of each type of unspent mana you have.",
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    # Omnath, Locus of Mana and Kruphix, God of Horizons had no note. The Last
    # Agni Kai keeps mana for a turn, so there's none to save up.
    (
        "Locus",
        "Creature \u2014 Elemental",
        3,
        "You don't lose unspent green mana as steps and phases end.",
        "keeps the mana you don't spend, which the sims lose, played as",
    ),
    (
        "Horizons",
        "Enchantment Creature \u2014 God",
        5,
        "If you would lose unspent mana, that mana becomes colorless instead.",
        "keeps the mana you don't spend, which the sims lose, played as",
    ),
    (
        "Agni Kai",
        "Instant",
        2,
        "Target creature you control fights target creature an opponent "
        "controls. Until end of turn, you don't lose unspent red mana as "
        "steps and phases end.",
        "",
    ),
    (
        "Great Split",
        "Enchantment",
        6,
        'Lands you control have "{T}: Add three mana of any one color."',
        "makes mana in a way the sims don't play, played as a plain spell",
    ),
    (
        "Color Split",
        "Enchantment",
        3,
        'Lands you control have "{T}: Add one mana of any color."',
        "",
    ),
    (
        "Great Feat",
        "Sorcery",
        4,
        "Add seven {R}. You can cast only one more spell this turn.",
        "makes one-shot mana (a ritual), played as a plain spell",
    ),
    # New Frontiers, Fertilid, Elvish Pioneer.
    (
        "Frontiers",
        "Sorcery",
        5,
        "Each player may search their library for up to X basic land cards "
        "and put them onto the battlefield tapped.",
        "finds lands in a way the sims don't play, played as a plain spell",
    ),
    (
        "Fertile Beast",
        "Creature",
        4,
        "{1}{G}, Remove a +1/+1 counter from this creature: Target player "
        "searches their library for a basic land card, puts it onto the "
        "battlefield tapped, then shuffles.",
        "finds lands in a way the sims don't play, played as a plain spell",
    ),
    (
        "Pioneer",
        "Creature",
        1,
        "When this creature enters, you may put a basic land card from your "
        "hand onto the battlefield tapped.",
        "plays extra lands, which the sims don't, played as a plain spell",
    ),
    # A token is called what it is: Curse of Opulence's was "(Gold, Powerstone,
    # Vibranium)".
    (
        "Curse of Riches",
        "Enchantment",
        1,
        "Whenever enchanted player is attacked, create a Gold token.",
        "makes Gold tokens for mana, played as a plain spell",
    ),
    # Winter Orb gives you nothing.
    (
        "Cold Orb",
        "Artifact",
        2,
        "Players can't untap more than one land during their untap steps.",
        "",
    ),
    # The land is named a sentence before it's put into play (The Regalia).
    (
        "Royal Car",
        "Artifact \u2014 Vehicle",
        4,
        "Whenever Royal Car attacks, reveal cards from the top of your library "
        "until you reveal a land card. Put that card onto the battlefield "
        "tapped and the rest on the bottom of your library in a random order.",
        "finds lands in a way the sims don't play, played as a plain spell",
    ),
    (
        "Scope",
        "Artifact",
        1,
        "Whenever equipped creature attacks, look at the top card of your "
        "library. If it's a land card, you may put it onto the battlefield "
        "tapped.",
        "sometimes (by luck) finds lands",
    ),
    (
        "Their Land",
        "Sorcery",
        3,
        "Exile target creature. Its controller reveals cards from the top of "
        "their library until they reveal a land card. Put that card onto the "
        "battlefield under their control.",
        "",
    ),
    # The land comes in place of a card the sims count (Risen Reef).
    (
        "Reef",
        "Creature",
        3,
        "Whenever another creature you control enters, look at the top card of "
        "your library. If it's a land card, you may put it onto the "
        "battlefield. If you don't put the card onto the battlefield, put it "
        "into your hand.",
        "",
    ),
    # Luck decides if you get any (Setzer), not how many (Hoarding Ogre).
    (
        "Gambler",
        "Creature",
        3,
        "Whenever you win a coin flip, create two tapped Treasure tokens.",
        "sometimes (by luck) makes Treasure, played as a plain spell",
    ),
    (
        "Ogre",
        "Creature",
        4,
        "Whenever this creature attacks, roll a d20.\n1\u20149 | Create a "
        "Treasure token.\n10\u201420 | Create two Treasure tokens.",
        "makes Treasure",
    ),
    (
        "Streak",
        "Sorcery",
        3,
        STREAK,
        "sometimes (by luck) makes mana by untapping lands",
    ),
    (
        "Clasher",
        "Instant",
        4,
        "Counter target spell. Clash with an opponent. If you win, at the "
        "beginning of your next main phase, you may add {C}{C}.",
        "sometimes (by luck) makes one-shot mana",
    ),
    (
        "Lucky Familiar",
        "Creature",
        2,
        "When this creature enters, flip a coin. If you win the flip, draw a "
        "card.",
        "draws only with luck, played as a 2-mana creature",
    ),
    (
        "Dear Familiar",
        "Creature",
        5,
        "When this creature enters, flip a coin. If you win the flip, draw a "
        "card.",
        "costs 5 and draws only with luck",
    ),
    (
        "Grove Druid",
        "Creature",
        4,
        "When this creature enters, search your library for up to two basic "
        "land cards and reveal them, then roll a d20.\n1\u20149 | Put those "
        "cards into your hand, then shuffle.\n10\u201420 | Put those cards "
        "onto the battlefield tapped, then shuffle.",
        "costs 4 and puts a land into play only with luck",
    ),
    # The lands it finds are put into play a sentence later (Sword of Hearth
    # and Home).
    (
        "Land Sword",
        "Artifact \u2014 Equipment",
        3,
        "Whenever equipped creature deals combat damage to a player, exile up "
        "to one target creature you own, then search your library for a basic "
        "land card. Put both cards onto the battlefield under your control, "
        "then shuffle.",
        "finds lands in a way",
    ),
    # Too dear to be land ramp, so its text is read for a land put into play.
    (
        "Land Finder",
        "Sorcery",
        5,
        "Search your library for a basic land card. Put it into your hand, "
        "then shuffle. Put a creature token onto the battlefield.",
        "",
    ),
    # One mana of each of your colors (Bloom Tender).
    (
        "Blossom Tender",
        "Creature",
        2,
        "{T}: For each color among permanents you control, add one mana of "
        "that color.",
        "makes more mana as the game goes on, played as a 1-mana creature that "
        "adds 1",
    ),
    # The same from a land (Gond Gate), and one that finds a Gate (Maze's End).
    (
        "Gate Gate",
        "Land \u2014 Gate",
        0,
        "Gates you control enter untapped.\n{T}: Add {C}.",
        "land that has others enter untapped, which the sims don't play, "
        "played as a plain land",
    ),
    (
        "Maze's Exit",
        "Land",
        0,
        "This land enters tapped.\n{T}: Add {C}.\n{3}, {T}, Return this land "
        "to its owner's hand: Search your library for a Gate card, put it "
        "onto the battlefield, then shuffle.",
        "land that finds another land for mana, played as a land that doesn't "
        "fetch",
    ),
    # More ways to put lands from your library into play: "if you do" (Avenging
    # Druid), everyone's top cards (Clear the Land), and an opponent choosing
    # one first (Elemental Teachings).
    (
        "Angry Druid",
        "Creature",
        3,
        "Whenever this creature deals damage to an opponent, you may reveal "
        "cards from the top of your library until you reveal a land card. If "
        "you do, put that card onto the battlefield and put all other cards "
        "revealed this way into your graveyard.",
        "finds lands in a way the sims don't play",
    ),
    (
        "Clear the Field",
        "Sorcery",
        3,
        "Each player reveals the top five cards of their library, puts all "
        "land cards revealed this way onto the battlefield tapped, and exiles "
        "the rest.",
        "finds lands in a way the sims don't play",
    ),
    (
        "Four Teachings",
        "Instant",
        5,
        "Search your library for up to four land cards with different names "
        "and reveal them. An opponent chooses two of those cards. Put the "
        "chosen cards into your graveyard and the rest onto the battlefield "
        "tapped, then shuffle.",
        "finds lands in a way the sims don't play",
    ),
    # Creatures that are Forests tap for mana (Ashaya, Life and Limb).
    (
        "Soul of the Woods",
        "Creature",
        5,
        "Nontoken creatures you control are Forest lands in addition to their "
        "other types.",
        "makes mana in a way the sims don't play",
    ),
    # Lands that enter tapped cost you no mana (Amulet of Vigor, Spelunking).
    (
        "Vigor",
        "Artifact",
        1,
        "Whenever a permanent you control enters tapped, untap it.",
        "untaps lands that enter tapped",
    ),
    (
        "Bright Caves",
        "Enchantment",
        3,
        "Lands you control enter untapped.",
        "untaps lands that enter tapped",
    ),
    # Lands from the graveyard: onto the battlefield (Teval), to your hand
    # (Life from the Loam) or played from there (Crucible of Worlds).
    (
        "Land Returner",
        "Creature — Turtle",
        4,
        "Whenever this creature enters or attacks, mill three cards, then "
        "return a land card from your graveyard to the battlefield tapped.",
        "gets lands back from your graveyard",
    ),
    (
        "Loam",
        "Sorcery",
        2,
        "Return up to three target land cards from your graveyard to your "
        "hand.",
        "gets lands back from your graveyard",
    ),
    (
        "Crucible",
        "Artifact",
        3,
        "You may play lands from your graveyard.",
        "gets lands back from your graveyard",
    ),
    (
        "Nonland Returner",
        "Sorcery",
        2,
        "Return target nonland card from your graveyard to your hand.",
        "",
    ),
    # Reanimation: Dread Return, Exhume, Animate Dead and Living Death; and
    # Entomb, which sets it up.
    (
        "Reanimator",
        "Sorcery",
        4,
        "Return target creature card from your graveyard to the battlefield.",
        "brings cards back from the graveyard",
    ),
    (
        "Shared Exhumation",
        "Sorcery",
        2,
        "Each player puts a creature card from their graveyard onto the "
        "battlefield.",
        "brings cards back from the graveyard",
    ),
    (
        "Grave Aura",
        "Enchantment \u2014 Aura",
        2,
        "Enchant creature card in a graveyard\nWhen this Aura enters, return "
        "enchanted creature card to the battlefield under your control.",
        "brings cards back from the graveyard",
    ),
    (
        "Mass Return",
        "Sorcery",
        5,
        "Each player exiles all creature cards from their graveyard, then "
        "sacrifices all creatures they control, then puts all cards they "
        "exiled this way onto the battlefield.",
        "brings cards back from the graveyard",
    ),
    (
        "Grave Tutor",
        "Instant",
        1,
        "Search your library for a card, put that card into your graveyard, "
        "then shuffle.",
        "puts cards you choose into your graveyard",
    ),
    # Captain Rex Nebula's Trash for Treasure and Salvation Engine: any kind
    # of card, not only creatures.
    (
        "Artifact Returner",
        "Sorcery",
        3,
        "As an additional cost to cast this spell, sacrifice an artifact.\n"
        "Return target artifact card from your graveyard to the battlefield.",
        "brings cards back from the graveyard",
    ),
    (
        "Top Returner",
        "Instant",
        2,
        "Return the top creature card of your graveyard to the battlefield.",
        "brings cards back from the graveyard",
    ),
    (
        "Wrath Returner",
        "Sorcery",
        7,
        "Destroy all creatures, then return a creature card put into a "
        "graveyard this way to the battlefield under your control.",
        "brings cards back from the graveyard",
    ),
    (
        "Itself and Another",
        "Creature \u2014 Fungus",
        3,
        "{4}: Return this card and up to one other target creature card from "
        "your graveyard to the battlefield.",
        "brings cards back from the graveyard",
    ),
    # Not reanimation: only small creatures (Sun Titan), a gift to an
    # opponent (Jailbreak), back to your hand (Raise Dead), only itself
    # (Arclight Phoenix) or others of its name (Demigod of Revenge).
    (
        "Only Itself",
        "Creature \u2014 Phoenix",
        4,
        "At the beginning of combat on your turn, if you've cast three or "
        "more spells this turn, return this card from your graveyard to the "
        "battlefield.",
        "",
    ),
    (
        "Its Namesakes",
        "Creature \u2014 Spirit",
        5,
        "When you cast this spell, return all cards named Its Namesakes from "
        "your graveyard to the battlefield.",
        "",
    ),
    (
        "Small Returner",
        "Creature \u2014 Giant",
        6,
        "When this creature enters, return target permanent card with mana "
        "value 3 or less from your graveyard to the battlefield.",
        "",
    ),
    (
        "Gift",
        "Instant",
        2,
        "Return target permanent card in an opponent's graveyard to the "
        "battlefield under their control.",
        "",
    ),
    (
        "To Hand",
        "Sorcery",
        1,
        "Return target creature card from your graveyard to your hand.",
        "",
    ),
    # An 8-mana draw engine is a 3-mana one to the sims; a 3-mana one is
    # played as it is.
    (
        "Pricey Engine",
        "Enchantment",
        8,
        "At the beginning of your upkeep, draw a card.",
        "costs 8, played as a 3-mana card that draws",
    ),
    (
        "Fair Engine",
        "Enchantment",
        3,
        "At the beginning of your upkeep, draw a card.",
        "",
    ),
    # A Lair takes back a land you have; a Panorama that costs {1} finds
    # its land only for mana.
    (
        "Lair",
        "Land",
        0,
        "When this land enters, sacrifice it unless you return a non-Lair "
        "land you control to its owner's hand.\n{T}: Add {W}, {U}, or {B}.",
        "land that takes one of your lands back",
    ),
    (
        "Slow Panorama",
        "Land",
        0,
        "{T}: Add {C}.\n{1}, {T}, Sacrifice this land: Search your library "
        "for a basic Forest card, put it onto the battlefield tapped, then "
        "shuffle.",
        "land that finds another land for mana",
    ),
    # Mana a land "adds" (Gauntlet of Power), firebending's mana from its
    # reminder text (Tundra Tank) and Vibranium tokens are all mana.
    (
        "More From Lands",
        "Artifact",
        5,
        "Whenever a basic land is tapped for mana of the chosen color, its "
        "controller adds an additional one mana of that color.",
        "makes mana in a way the sims don't play",
    ),
    (
        "Fire Tank",
        "Artifact \u2014 Vehicle",
        3,
        "Firebending 1\nCrew 1",
        "makes mana in a way the sims don't play",
    ),
    (
        "Mining Mech",
        "Artifact \u2014 Vehicle",
        4,
        "Whenever this Vehicle enters or attacks, create a tapped Vibranium "
        "token.\nCrew 2",
        "makes Vibranium tokens",
    ),
    # Spells given affinity, and life paid for mana, are cheaper spells
    # (Tezzeret, Master of the Bridge; K'rrik, Son of Yawgmoth).
    (
        "Affinity Giver",
        "Creature \u2014 Human",
        3,
        "Creature spells you cast have affinity for artifacts.",
        "makes spells cheaper",
    ),
    (
        "Life for Mana",
        "Creature \u2014 Horror",
        7,
        "For each {B} in a cost, you may pay 2 life rather than pay that mana.",
        "makes spells cheaper",
    ),
    # Max speed comes late, so what a card does then is said that way
    # (Endrider Catalyzer, Muraganda Raceway, Racers' Scoreboard).
    (
        "Racer",
        "Creature \u2014 Goblin Warrior",
        2,
        "Start your engines!\nMax speed \u2014 {T}: Add {R}{R}.",
        "makes mana in a way the sims don't play, but only at max speed",
    ),
    (
        "Raceway",
        "Land",
        0,
        "Start your engines!\n{T}: Add {C}.\nMax speed \u2014 {T}: Add {C}{C}.",
        "land that makes 2 or more mana, but only at max speed",
    ),
    (
        "Scoreboard",
        "Artifact",
        4,
        "Start your engines!\nMax speed \u2014 Spells you cast cost {1} less "
        "to cast.",
        "makes spells cheaper, but only at max speed",
    ),
    # The other ways a stage is printed: a Class, a creature that levels up
    # (Joraga Treespeaker), a Case and a Spacecraft.
    (
        "Discount Class",
        "Enchantment \u2014 Class",
        2,
        "(Gain the next level as a sorcery to add its ability.)\nWhen this "
        "Class enters, you gain 2 life.\n{1}{G}: Level 2\nSpells you cast "
        "cost {1} less to cast.\n{3}{G}: Level 3\nCreatures you control get "
        "+1/+1.",
        "makes spells cheaper, but only at level 2",
    ),
    (
        "Cool Class",
        "Enchantment \u2014 Class",
        2,
        "(Gain the next level as a sorcery to add its ability.)\nCreatures "
        "you control have haste.\n{1}{R}: Level 2\nWhen this Class becomes "
        "level 2, search your library for a card, put it into your hand, then "
        "shuffle.",
        "finds you a card, but only at level 2",
    ),
    (
        "Leveler",
        "Creature \u2014 Elf Druid",
        1,
        "Level up {1}{G}\nLEVEL 1-4\n1/2\n{T}: Add {G}{G}.\nLEVEL 5+\n1/4\n"
        'Elves you control have "{T}: Add {G}{G}."',
        "makes mana in a way the sims don't play, but only at level 1",
    ),
    (
        "Case",
        "Enchantment \u2014 Case",
        2,
        "When this Case enters, you gain 2 life.\nTo solve \u2014 You control "
        "no creatures.\nSolved \u2014 Whenever you attack, draw a card.",
        "draws cards, but only once solved, which the sims don't play",
    ),
    (
        "Spacecraft",
        "Artifact \u2014 Spacecraft",
        3,
        "Station (Tap another creature you control: Put charge counters equal "
        "to its power on this Spacecraft.)\n3+ | Whenever you cast an "
        "artifact spell, draw a card.\n12+ | Flying",
        "draws cards, but only with 3 or more charge counters",
    ),
    # A stage this code has never heard of, explained like max speed.
    (
        "New Stage",
        "Artifact",
        4,
        "Warm up! (It goes up once each turn. Boiling point is 6.)\n"
        "Boiling point \u2014 Spells you cast cost {1} less to cast.",
        "makes spells cheaper, but only at boiling point",
    ),
    # A named ability that's only used once isn't a stage.
    (
        "Exhaust",
        "Artifact",
        4,
        "Exhaust \u2014 {3}: Create a Treasure token. (Activate each exhaust "
        "ability only once.)",
        "makes Treasure, played as",
    ),
    # A condition in the card's own words is quoted (Temple of the False God,
    # Centaur Omenreader, Bolt Bend).
    (
        "False Temple",
        "Land",
        0,
        "{T}: Add {C}{C}. Activate only if you control five or more lands.",
        "land that makes mana, but only if you control five or more lands, "
        "played as 1 mana from the start",
    ),
    # Skycloud Expanse makes none on its own, and Urza's Mine does.
    (
        "Filter",
        "Land",
        0,
        "{1}, {T}: Add {W}{U}.",
        "land that makes mana, but only with mana from another card, played "
        "as 1 mana from the start",
    ),
    (
        "Mine",
        "Land",
        0,
        "{T}: Add {C}. If you control an Urza's Tower, add {C}{C} instead.",
        "land that makes 2 or more mana, played as 1 mana",
    ),
    (
        "Omenreader",
        "Creature \u2014 Centaur",
        4,
        "As long as this creature is tapped, creature spells you cast cost "
        "{2} less to cast.",
        "makes spells cheaper, but only as long as this creature is tapped",
    ),
    (
        "Bend",
        "Instant",
        4,
        "This spell costs {3} less to cast if you control a creature with "
        "power 4 or greater.\nChange the target of target spell.",
        "can cost less than its mana value, but only if you control a "
        "creature with power 4 or greater, which the sims don't play",
    ),
    # Cards you play that someone else owns: named and played in one ability
    # (Stolen Strategy), in two (Nightveil Specter), straight from where they
    # are (Tinybones, the Pickpocket), or only at a later stage (Rogue Class).
    (
        "Strategy",
        "Enchantment",
        5,
        "At the beginning of your upkeep, exile the top card of each "
        "opponent's library. Until end of turn, you may cast spells from "
        "among those exiled cards.",
        "can play other players' cards, which the sims don't play",
    ),
    (
        "Specter",
        "Creature \u2014 Specter",
        3,
        "Whenever this creature deals combat damage to a player, that player "
        "exiles the top card of their library.\nYou may play lands and cast "
        "spells from among cards exiled with this creature.",
        "can play other players' cards",
    ),
    (
        "Pickpocket",
        "Creature \u2014 Skeleton Rogue",
        1,
        "Whenever this creature deals combat damage to a player, you may cast "
        "target nonland permanent card from that player's graveyard.",
        "can play other players' cards",
    ),
    (
        "Thief Class",
        "Enchantment \u2014 Class",
        2,
        "Whenever a creature you control deals combat damage to a player, "
        "exile the top card of that player's library face down.\n{1}{U}{B}: "
        "Level 2\nCreatures you control have menace.\n{2}{U}{B}: Level 3\n"
        "You may play cards exiled with this Class.",
        "can play other players' cards, but only at level 3",
    ),
    # Your own graveyard (Silas Renn), and your own hand (Wheel of Potential).
    (
        "Seeker",
        "Creature \u2014 Human",
        3,
        "Whenever this creature deals combat damage to a player, choose target "
        "artifact card in your graveyard. You may cast that card this turn.",
        "can play cards from your graveyard, which",
    ),
    (
        "Potential",
        "Sorcery",
        3,
        "Each player may exile their hand. You may play cards you own exiled "
        "this way until the end of your next turn.",
        "",
    ),
    # Oblivion Sower.
    (
        "Sower",
        "Creature \u2014 Eldrazi",
        6,
        "When you cast this spell, target opponent exiles the top four cards "
        "of their library, then you may put any number of land cards that "
        "player owns from exile onto the battlefield under your control.",
        "finds lands in a way the sims don't play",
    ),
    # A second, lower price, whatever the keyword (Pinnacle Emissary's warp).
    # Not a higher one, or one to cast it again from the graveyard.
    (
        "Emissary",
        "Artifact Creature \u2014 Robot",
        3,
        "Flying\nWarp {U/R} (You may cast this card from your hand for its "
        "warp cost. Exile this creature at the beginning of the next end "
        "step.)",
        "can be cast for 1 mana (warp), which the sims don't play",
    ),
    # Quantum Riddler's has no reminder text, Solitude's costs no mana, and
    # Overlord of the Balemurk's comes with a number.
    (
        "Riddler",
        "Creature \u2014 Sphinx",
        5,
        "Flying\nWarp {1}{U}",
        "can be cast for 2 mana (warp), which the sims don't play",
    ),
    (
        "Alone",
        "Creature \u2014 Elemental Incarnation",
        5,
        "Lifelink\nEvoke\u2014Exile a white card from your hand.",
        "can be cast for no mana (evoke), which the sims don't play",
    ),
    # Slicer, Hired Muscle.
    (
        "Hired Robot",
        "Artifact Creature \u2014 Robot",
        5,
        "More Than Meets the Eye {2}{R} (You may cast this card converted for "
        "{2}{R}.)\nHaste",
        "can be cast for 3 mana (more than meets the eye), which",
    ),
    (
        "Overlord",
        "Enchantment Creature \u2014 Avatar Horror",
        5,
        "Impending 5\u2014{1}{B} (If you cast this spell for its impending "
        "cost, it enters with five time counters.)",
        "can be cast for 2 mana (impending), which the sims don't play",
    ),
    # Overlord of the Hauntwoods, which is ramp too.
    (
        "Haunt",
        "Enchantment Creature \u2014 Avatar Horror",
        5,
        "Impending 4\u2014{1}{G}{G}\nWhenever this permanent enters or "
        "attacks, create a tapped colorless land token named Everywhere that "
        "is every basic land type.",
        "makes land tokens, and can be cast for 3 mana (impending), played",
    ),
    # Anticausal Vestige: what else it does, and its lower price.
    (
        "Vestige",
        "Creature \u2014 Eldrazi",
        6,
        "When this creature leaves the battlefield, create a Treasure token.\n"
        "Warp {4} (You may cast this card from your hand for its warp cost.)",
        "makes Treasure, and can be cast for 4 mana (warp), played as a plain",
    ),
    (
        "New Price",
        "Creature \u2014 Elemental",
        6,
        "Hasten {1}{R} (You may cast this spell for its hasten cost.)",
        "can be cast for 2 mana (hasten)",
    ),
    (
        "Overloader",
        "Instant",
        2,
        "Destroy target artifact.\nOverload {4}{R} (You may cast this spell "
        "for its overload cost.)",
        "",
    ),
    (
        "Entreaty",
        "Sorcery",
        5,
        "Destroy X target creatures.\nMiracle {X}{B}{B} (You may cast this "
        "card for its miracle cost when you draw it.)",
        "",
    ),
    (
        "Harvest",
        "Sorcery",
        4,
        "Create two 1/1 green Squirrel creature tokens.\nFlashback {1}{G} "
        "(You may cast this card from your graveyard for its flashback "
        "cost.)",
        "",
    ),
    # Card draw that does more, but costs more too: both are said (Great
    # Intelligence's Plan), the price after any condition (Emergency Powers).
    (
        "Plan",
        "Sorcery",
        6,
        "Draw three cards. Create a Treasure token.",
        "makes Treasure, and costs 6, played as a 4-mana spell that draws "
        "three",
    ),
    (
        "Powers",
        "Sorcery",
        7,
        "Draw three cards. If you control a Wizard, create a Treasure token.",
        "makes Treasure, but only if you control a Wizard, and costs 7, "
        "played as",
    ),
    # No price where a discount is the news (Thought Monitor).
    (
        "Monitor",
        "Artifact Creature \u2014 Construct",
        7,
        "This spell costs {1} less to cast for each artifact you control.\n"
        "When this creature enters, draw a card.",
        "costs up to 7, played as",
    ),
    # Not when it does it anyway, or the words lean on what comes before them
    # or say what happens in place of something.
    (
        "Anyway",
        "Sorcery",
        3,
        "Create a Treasure token. If you control a Pirate, create two "
        "Treasure tokens instead.",
        "makes Treasure, played as",
    ),
    (
        "Leaning",
        "Sorcery",
        3,
        "You may sacrifice a creature. If you do, create a Treasure token.",
        "makes Treasure, played as",
    ),
    (
        "Manufactor",
        "Creature \u2014 Assembly-Worker",
        3,
        "If you would create a Clue, instead create a Clue and a Treasure "
        "token.",
        "makes Treasure, played as",
    ),
    # One that does it from the start as well needs no such words.
    (
        "Head Start",
        "Artifact",
        4,
        "Spells you cast cost {1} less to cast.\nMax speed \u2014 Spells you "
        "cast cost {1} less to cast.",
        "makes spells cheaper, played as",
    ),
    # Each sentence is read on its own: the opponent's land in the first
    # doesn't hide yours in the second.
    (
        "Shared Lands",
        "Sorcery",
        3,
        "Each opponent may put a land card from their hand onto the "
        "battlefield. Then you may put up to two land cards from your hand "
        "onto the battlefield.",
        "finds lands in a way the sims don't play",
    ),
    # A spell that lowers its own cost (Ghalta, Primal Hunger; Embercleave;
    # Avatar of Might, whose "if" comes first), not other spells' cost.
    (
        "Big Hunger",
        "Creature \u2014 Dinosaur",
        12,
        "This spell costs {X} less to cast, where X is the total power of "
        "creatures you control.",
        "can cost less than its mana value, which",
    ),
    (
        "Attack Sword",
        "Artifact \u2014 Equipment",
        6,
        "This spell costs {1} less to cast for each attacking creature you "
        "control.",
        "can cost less than its mana value, which",
    ),
    (
        "Late Avatar",
        "Creature \u2014 Avatar",
        8,
        "If an opponent controls at least four more creatures than you, this "
        "spell costs {6} less to cast.",
        "can cost less than its mana value, but only if an opponent controls "
        "at least four more creatures than you, which",
    ),
    # What it needs can be about your library (Mul Daya Channelers).
    (
        "Channelers",
        "Creature \u2014 Elf Druid Shaman",
        3,
        "As long as the top card of your library is a land card, this creature "
        'has "{T}: Add two mana of any one color."',
        "costs 3 and adds 2, but only as long as the top card of your library",
    ),
    # Too little to matter, or only when cast again from the graveyard.
    (
        "Small Discount",
        "Creature \u2014 Bird",
        4,
        "If you attacked this turn, this spell costs {1} less to cast.",
        "",
    ),
    (
        "Cheap Flashback",
        "Sorcery",
        3,
        "Flashback {8}{R}{R}. This spell costs {X} less to cast this way, "
        "where X is the greatest mana value among your commanders.",
        "",
    ),
    # Card draw has one low price already, whatever it costs.
    (
        "Shrinking Draw",
        "Sorcery",
        7,
        "This spell costs {1} less to cast for each creature that attacked "
        "this turn.\nDraw three cards.",
        "costs up to 7, played as a 4-mana spell",
    ),
    # Cards found or played from elsewhere, in words with no note before:
    # Final Parting, Signal the Clans, Demonic Bargain, Central Elevator,
    # Durnan, Niv-Mizzet Reborn, Radiant Scrollwielder, Kaervek, Rona, Braids,
    # Arbiter of the Ideal, Gate to the Aether and Galadriel.
    (
        "Parting",
        "Sorcery",
        5,
        "Search your library for two cards. Put one into your hand and the "
        "other into your graveyard. Then shuffle.",
        "finds you one of two cards, which",
    ),
    (
        "Clans",
        "Instant",
        2,
        "Search your library for three creature cards and reveal them. If "
        "you reveal three cards with different names, choose one of them "
        "at random and put that card into your hand. Shuffle the rest into "
        "your library.",
        "finds you one of three creature cards, which",
    ),
    (
        "Bargain",
        "Sorcery",
        3,
        "Exile the top thirteen cards of your library, then search your "
        "library for a card. Put that card into your hand, then shuffle.",
        "finds you a card, which",
    ),
    (
        "Elevator",
        "Enchantment \u2014 Room",
        4,
        "When you unlock this door, search your library for a Room card "
        "that doesn't have the same name as a Room you control, reveal it, "
        "put it into your hand, then shuffle.",
        "finds you a Room card",
    ),
    (
        "Portal",
        "Creature \u2014 Fox",
        4,
        "Whenever this creature attacks, look at the top four cards of "
        "your library. You may exile a creature card from among them. Put "
        "the rest on the bottom of your library in any order. For as long "
        "as that card remains exiled, you may cast it.",
        "may find you a creature card, which",
    ),
    (
        "Pairs",
        "Creature \u2014 Fox",
        5,
        "When this creature enters, reveal the top ten cards of your "
        "library. For each color pair, choose a card that's exactly those "
        "colors from among them. Put the chosen cards into your hand and "
        "the rest on the bottom of your library in a random order.",
        "may find you a card of each color pair, which",
    ),
    (
        "Scroll",
        "Creature \u2014 Fox",
        4,
        "At the beginning of your upkeep, exile an instant or sorcery card "
        "at random from your graveyard. You may cast it this turn.",
        "can play cards from your graveyard, which",
    ),
    (
        "Punisher",
        "Creature \u2014 Fox",
        3,
        "Whenever you commit a crime, exile up to one target black card "
        "from your graveyard and copy it. You may cast the copy.",
        "can play cards from your graveyard, which",
    ),
    (
        "Disciple",
        "Creature \u2014 Fox",
        3,
        "You may cast spells from among cards exiled with this "
        "creature.\n{4}, {T}: Exile the top card of your library.",
        "can play cards it exiles from your library, which",
    ),
    (
        "Adept",
        "Creature \u2014 Fox",
        4,
        "At the beginning of each player's upkeep, that player may put an "
        "artifact, creature, or land card from their hand onto the "
        "battlefield.",
        "can get cards into play for free",
    ),
    (
        "Ideal",
        "Creature \u2014 Fox",
        6,
        "Whenever this creature becomes untapped, reveal the top card of "
        "your library. If it's an artifact, creature, or land card, you "
        "may put it onto the battlefield with a manifestation counter on "
        "it.",
        "can get cards into play for free",
    ),
    (
        "Gate",
        "Artifact",
        6,
        "At the beginning of each player's upkeep, that player reveals the "
        "top card of their library. If it's an artifact, creature, "
        "enchantment, or land card, the player may put it onto the "
        "battlefield.",
        "can get cards into play for free",
    ),
    (
        "Seer of Woods",
        "Creature \u2014 Fox",
        3,
        "Whenever you scry, you may reveal the top card of your library. "
        "If a land card is revealed this way, put it onto the battlefield "
        "tapped.",
        "sometimes (by luck) finds lands in a way the sims don't play",
    ),
    # Outrageous Robbery, Breeches, Havengul Lich, Hurl Through Hell, Kayla's
    # Music Box, Sanar, Terra, Jace, Reality Sculptor, Ral Zarek, Bruna and
    # Marshland Bloodcaster had none either.
    (
        "Robbery",
        "Instant",
        3,
        "Target opponent exiles the top X cards of their library face "
        "down. You may look at and play those cards for as long as they "
        "remain exiled.",
        "can play other players' cards, which",
    ),
    (
        "Plunderer",
        "Creature \u2014 Fox",
        4,
        "Whenever one or more Pirates you control deal damage to your "
        "opponents, exile the top card of each of those opponents' "
        "libraries. You may play those cards this turn.",
        "can play other players' cards, which",
    ),
    (
        "Lich",
        "Creature \u2014 Fox",
        5,
        "{1}: You may cast target creature card in a graveyard this turn.",
        "can play other players' cards, which",
    ),
    (
        "Hurled",
        "Instant",
        4,
        "Exile target creature. Until the end of your next turn, you may "
        "cast that card and you may spend mana as though it were mana of "
        "any color to cast that spell.",
        "can play other players' cards, which",
    ),
    (
        "Music Box",
        "Artifact",
        2,
        "{W}, {T}: Look at the top card of your library, then exile it "
        "face down.\n{T}: Until end of turn, you may play cards you own "
        "exiled with this artifact.",
        "can play cards it exiles from your library, which",
    ),
    (
        "First-Year",
        "Creature \u2014 Fox",
        3,
        "At the beginning of your first main phase, reveal cards from the "
        "top of your library until you reveal X nonland cards, where X is "
        "the number of colors among permanents you control. For each of "
        "those colors, you may exile a card of that color from among the "
        "revealed cards. Then shuffle. You may cast the exiled cards this "
        "turn.",
        "may find you a card of each color, which",
    ),
    (
        "Magical Adept",
        "Creature \u2014 Fox",
        3,
        "When this creature enters, mill five cards. Put up to one "
        "enchantment card milled this way into your hand.",
        "may find you one enchantment card, which",
    ),
    (
        "Jace, Test Sculptor",
        "Legendary Planeswalker \u2014 Jace",
        5,
        "+1: Empower Jace X, where X is the number of Islands you control.",
        "makes a Jace that can draw cards",
    ),
    (
        "Zarek",
        "Legendary Planeswalker \u2014 Ral",
        4,
        "+1: Tap target permanent, then untap another target permanent.",
        "makes mana by untapping lands",
    ),
    (
        "Light",
        "Creature \u2014 Fox",
        6,
        "Whenever this creature attacks or blocks, you may put onto the "
        "battlefield attached to it any number of Aura cards that could "
        "enchant it from your graveyard and/or hand.",
        "brings cards back from the graveyard, which",
    ),
    (
        "Bloodcaster",
        "Creature \u2014 Fox",
        5,
        "{1}{B}, {T}: Rather than pay the mana cost of the next spell you "
        "cast this turn, you may pay life equal to that spell's mana value.",
        "can get cards into play for free",
    ),
    # Looking through some cards, in the other words cards use: Cache Grab,
    # Atraxa, Grand Unifier, Garruk's Harbinger, Rip, Spawn Hunter and Leyline
    # Dowser.
    (
        "Grab",
        "Instant",
        2,
        "Mill four cards. You may put a permanent card from among the cards "
        "milled this way into your hand.",
        "may find you a permanent card, which",
    ),
    (
        "Unifier",
        "Creature \u2014 Phyrexian Angel",
        7,
        "When this creature enters, reveal the top ten cards of your library. "
        "For each card type, you may put a card of that type from among the "
        "revealed cards into your hand. Put the rest on the bottom.",
        "may find you a card of each type, which",
    ),
    # Hurkyl, Master Wizard.
    (
        "Master Wizard",
        "Creature \u2014 Human Wizard",
        3,
        "At the beginning of your end step, reveal the top five cards of your "
        "library. For each card type among noncreature spells you've cast "
        "this turn, you may put a card of that type from among the revealed "
        "cards into your hand.",
        "may find you a card of each type, which",
    ),
    # Dig Up was said to find "a [basic land] card".
    (
        "Digger",
        "Sorcery",
        1,
        "Cleave {1}{B}{B}{G}\nSearch your library for a [basic land] card, "
        "[reveal it,] put it into your hand, then shuffle.",
        "finds you a basic land card, which",
    ),
    (
        "Harbinger",
        "Creature \u2014 Beast",
        3,
        "Whenever this creature deals combat damage to a player, look at that "
        "many cards from the top of your library. You may reveal a creature "
        "card from among them and put it into your hand.",
        "may find you a creature card, which",
    ),
    (
        "Spawn Hunter",
        "Creature \u2014 Human",
        4,
        "At the beginning of your second main phase, reveal the top X cards of "
        "your library. Put any number of creature cards with different powers "
        "from among them into your hand.",
        "may find you creature cards, which",
    ),
    (
        "Dowser",
        "Artifact",
        2,
        "{1}, {T}: Mill a card. You may put an instant card milled this way "
        "into your hand.",
        "may find you an instant card, which",
    ),
    # A land that's sure to come (Hermit Druid), and Tithe's one Plains.
    (
        "Druid",
        "Creature \u2014 Human Druid",
        2,
        "{G}, {T}: Reveal cards from the top of your library until you reveal "
        "a basic land card. Put that card into your hand and all other cards "
        "revealed this way into your graveyard.",
        "finds you a basic land card, which",
    ),
    (
        "Tenth",
        "Instant",
        1,
        "Search your library for a Plains card. If target opponent controls "
        "more lands than you, you may search your library for an additional "
        "Plains card. Reveal those cards, put them into your hand, then "
        "shuffle.",
        "finds you a Plains card, which",
    ),
    # Dovin, Grand Arbiter: three cards, not in the word "draw".
    (
        "Arbiter",
        "Planeswalker \u2014 Dovin",
        3,
        "\u22127: Look at the top ten cards of your library. Put three of them "
        "into your hand and the rest on the bottom of your library.",
        "draws with a minus ability",
    ),
    # Plotted for less than it costs (Railway Brawler), and cards plotted off
    # your library (Fblthp, Lost on the Range).
    (
        "Brawler",
        "Creature \u2014 Rhino Warrior",
        5,
        "Reach, trample\nPlot {3}{G}",
        "can be cast for 4 mana (plot)",
    ),
    (
        "Lost",
        "Creature \u2014 Homunculus",
        3,
        "You may plot nonland cards from the top of your library.",
        "can play cards from the top of your library",
    ),
    # Scotty, Miracle Worker.
    (
        "Transporter Chief",
        "Creature \u2014 Human",
        3,
        "Each card in your graveyard has beam me up.",
        "can play cards from your graveyard",
    ),
    # Amazing Spider-Man.
    (
        "Webs for All",
        "Creature \u2014 Spider Hero",
        4,
        "Each legendary spell you cast has web-slinging {G}{W}{U}.",
        "makes spells cheaper",
    ),
    (
        "Lotus Maker",
        "Creature \u2014 Djinn",
        5,
        "When this creature enters, create a Black Lotus token.",
        "makes Black Lotus tokens for mana",
    ),
    # Niko, Light of Hope's Shards are Clues that scry.
    (
        "Shard Maker",
        "Creature \u2014 Human",
        4,
        "When this creature enters, create two Shard tokens.",
        "costs 4 and draws only for 2 mana more",
    ),
    # Mutable Explorer.
    (
        "Vault Maker",
        "Creature \u2014 Shapeshifter",
        3,
        "When this creature enters, create a tapped Mutavault token.",
        "costs 3, played as a 2-mana spell that finds a land",
    ),
]


# Blitz Automaton's, which costs 7 or, as its smaller self, 3.
PROTOTYPE_TEXT = (
    "Prototype {2}{R} \u2014 3/2 (You may cast this spell with different mana "
    "cost, color, and size.)\nHaste"
)


# What you pay for a card: (its cost, its mana value, its rules text, the
# answer).
ALSO_PAY = "As an additional cost to cast this spell,"
COST_CASES = [
    ("{2}{G}", 3, "", 3),
    ("{X}{G}", 1, "", 4),
    # Great Train Heist: Spree makes you pay for a choice, 1 mana at least.
    (
        "{R}",
        1,
        "Spree\n+ {2}{R} \u2014 Untap all creatures you control.\n"
        "+ {2} \u2014 Creatures you control get +1/+0 until end of turn.\n"
        "+ {R} \u2014 Create a Treasure token.",
        2,
    ),
    # Fire Magic: the cheapest choice of a Tiered card is free.
    (
        "{R}",
        1,
        "Tiered\n\u2022 Fire \u2014 {0} \u2014 It deals 1 damage.\n"
        "\u2022 Fira \u2014 {2} \u2014 It deals 2 damage.",
        1,
    ),
    ("{7}", 7, PROTOTYPE_TEXT, 3),
    # With no mana cost, Suspend is the only way to pay for a card.
    ("", 0, "Suspend 3\u2014{1}{G}{G}\nDestroy all creatures.", 3),
    ("", 0, "Suspend 3\u2014{0}\n{T}: Add one mana of any color.", 0),
    ("{2}{R}", 3, "Suspend 1\u2014{R}\nIt deals 3 damage.", 3),
    # Phyrexian mana is paid with life: Dismember, Tamiyo's hybrid kind,
    # Corrosive Gale's with an X, and Gitaxian Probe for no mana at all.
    ("{1}{B/P}{B/P}", 3, "", 1),
    ("{2}{G}{G/U/P}{U}", 5, "", 4),
    ("{X}{G/P}", 1, "", 3),
    ("{U/P}", 1, "", 0),
    ("{7}", 7, "Prototype {2}{R/P} \u2014 3/2", 2),
    # {2/W} is paid with one white: Kin-Tree Severance and Reaper King.
    ("{2/W}{2/B}{2/G}", 6, "", 3),
    ("{2/W}{2/U}{2/B}{2/R}{2/G}", 10, "", 5),
    # Water Whip's extra cost, with an X (Crashing Wave), and one you can pay
    # another way (Bayou Groff).
    ("{U}{U}", 2, f"{ALSO_PAY} waterbend {{5}}.\nDraw two cards.", 7),
    ("{U}{U}", 2, f"{ALSO_PAY} waterbend {{X}}.\nTap X creatures.", 5),
    ("{1}{G}", 2, f"{ALSO_PAY} sacrifice a creature or pay {{3}}.", 2),
]


# What's said about a card paid for partly with life: (its cost, its mana
# value, its rules text, its kind, the note).
LIFE_CASES = [
    (
        "{1}{B/P}{B/P}",
        3,
        "Target creature gets -5/-5 until end of turn.",
        "spell",
        "takes 4 life for part of its cost, played as if the life were free",
    ),
    (
        "{3}{U/P}",
        4,
        "Draw two cards, then proliferate.",
        "draw2",
        "costs 3, and takes 2 life for part of its cost, played as a 2-mana "
        "spell that draws two",
    ),
    # A mana rock's life is said, and so is what else makes it differ.
    (
        "{2}{G/P}",
        3,
        "{T}: Add {G}.",
        "rock",
        "takes 2 life for part of its cost, played as if the life were free",
    ),
    ("{2}{G}", 3, "", "spell", ""),
]


FINDS_LAND = (
    "Search your library for a basic land card, put it onto the battlefield "
    "tapped, then shuffle."
)


# What the most mana an ability makes needs first: (the card's rules text, that
# mana, what it needs).
MANA_CASES = [
    ("{T}: Add {C}{C}.", 2, ""),
    (
        "{T}: Add one mana of any color. Activate only if this Vehicle is a "
        "creature.\nCrew 1",
        1,
        "if this vehicle is a creature",
    ),
    (
        "{T}: Add {C}{C}. Activate only during an opponent's turn.",
        2,
        "during an opponent's turn",
    ),
    # A Phyrexian symbol is paid with life, so this makes two; a mana that's
    # spent to make two makes one, as any land does.
    ("{G/P}, {T}: Add {G}{G}.", 2, ""),
    # Honored Hierarch.
    (
        "As long as this creature is renowned, it has vigilance and "
        '"{T}: Add one mana of any color."',
        1,
        "as long as this creature is renowned",
    ),
    # Leafkin Druid, and Whisperer of the Wilds.
    (
        "{T}: Add {G}. If you control four or more creatures, add {G}{G} "
        "instead.",
        2,
        "if you control four or more creatures",
    ),
    (
        "{T}: Add {G}.\nFerocious \u2014 {T}: Add {G}{G}. Activate only if you "
        "control a creature with power 4 or greater.",
        2,
        "if you control a creature with power 4 or greater",
    ),
    # The same mana with no strings attached.
    (
        "{T}: Add {C}. Activate only if you control a Dragon.\n{T}: Add {G}.",
        1,
        "",
    ),
    # Altar of the Pantheon: what it needs is for the life, not the mana.
    (
        "{T}: Add one mana of any color. If you control a God, you gain 1 "
        "life.",
        1,
        "",
    ),
]


# Whether the sims make a card better than it is: (its kind, its mana value,
# its rules text, the answer).
PRICE_CASES = [
    # Captain Rex Nebula's Flywheel Racer makes mana only once it's crewed.
    (
        "rock",
        2,
        "{T}: Add one mana of any color. Activate only if this Vehicle is a "
        "creature.",
        True,
    ),
    # Loam Dryad makes mana only with another creature to tap.
    (
        "dork",
        2,
        "{T}, Tap an untapped creature you control: Add one mana of any color.",
        True,
    ),
    # Mox Opal costs nothing, so it's no worse than the sims' 2-mana rock.
    (
        "rock",
        0,
        "Metalcraft \u2014 {T}: Add one mana of any color. Activate only if "
        "you control three or more artifacts.",
        False,
    ),
    ("engine", 8, "At the beginning of your upkeep, draw a card.", True),
    ("rock", 3, "{T}: Add {G}.", True),
    # Sorted with --as: 3 mana for what Sol Ring makes for 1.
    ("sol", 3, "{T}: Add {C}{C}.", True),
    # It makes more mana for its cost, or costs less.
    ("rock", 3, "{T}: Add {C}{C}{C}.", False),
    ("rock", 0, "{T}: Add {G}.", False),
    # The note is about something they leave out, whatever the card costs.
    ("spell", 8, "When this artifact enters, create a Treasure token.", False),
    ("engine", 8, "Whenever you draw a card, create a Treasure token.", False),
    # Played as it works.
    ("rock", 2, "{T}: Add {G}.", False),
    # Summon: Fenrir's 3 mana for Rampant Growth's land, and Explosive
    # Vegetation's 4 for Cultivate's two.
    ("growth", 3, FINDS_LAND, True),
    ("growth", 2, FINDS_LAND, False),
    ("cultivate", 4, FINDS_LAND, True),
    ("cultivate", 3, FINDS_LAND, False),
]


# Whether a card gets others into play for free: (its cost, its rules text, the
# answer). notes.not_modeled then says so, for a card in the deck, and
# abilities.commander_ability for a commander.
FREE_CARD_CASES = [
    # Polymorph turns your token into your best creature; Wild Magic Surge is
    # removal.
    (
        "{3}{U}",
        "Destroy target creature. Its controller reveals cards from the top "
        "of their library until they reveal a creature card. The player puts "
        "that card onto the battlefield.",
        True,
    ),
    (
        "{1}{R}",
        "Destroy target permanent an opponent controls. Its controller "
        "reveals cards from the top of their library until they reveal a "
        "permanent card. They put that card onto the battlefield.",
        False,
    ),
    # Zara, Renegade Recruiter's creature is yours for a turn.
    (
        "{3}{U}{R}",
        "Whenever this creature attacks, look at defending player's hand. You "
        "may put a creature card from it onto the battlefield under your "
        "control tapped and attacking that player or a planeswalker they "
        "control.",
        True,
    ),
    # Boldwyr Heavyweights' creatures go to your opponents.
    (
        "{2}{R}{R}",
        "When this creature enters, each opponent may search their library "
        "for a creature card and put it onto the battlefield.",
        False,
    ),
    # Thrumming Stone, in a deck with 30 of one card.
    ("{5}", "Spells you cast have ripple 4.", True),
    # Only small ones go into play (Guidelight Pathmaker).
    (
        "{4}{W}{U}",
        "When this Vehicle enters, you may search your library for an artifact "
        "card and reveal it. Put it onto the battlefield if its mana value is "
        "2 or less. Otherwise, put it into your hand.",
        False,
    ),
    # A Commander deck has no second copy to find (Doubling Chant).
    (
        "{5}{G}",
        "For each creature you control, you may search your library for a "
        "creature card with the same name as that creature. Put those cards "
        "onto the battlefield, then shuffle.",
        False,
    ),
    # Gamekeeper, and Animal Magnetism's "and the rest": only what you don't
    # put into play goes to the graveyard.
    (
        "{3}{G}",
        "When this creature dies, reveal cards from the top of your library "
        "until you reveal a creature card. Put that card onto the battlefield "
        "and put all other cards revealed this way into your graveyard.",
        True,
    ),
    (
        "{4}{G}",
        "Reveal the top five cards of your library. An opponent chooses a "
        "creature card from among them. Put that card onto the battlefield and "
        "the rest into your graveyard.",
        True,
    ),
    # Weftwalking, which lets the others do it too.
    (
        "{4}{U}{U}",
        "The first spell each player casts during each of their turns may be "
        "cast without paying its mana cost.",
        True,
    ),
    # You're one of "each player" (Hypergenesis), but lands are ramp.
    (
        "{2}{U}",
        "Each player may put an artifact, creature, enchantment, or land card "
        "from their hand onto the battlefield.",
        True,
    ),
    (
        "{2}{U}",
        "Each player may put a land card from their hand onto the battlefield.",
        False,
    ),
    # Lurking Predators and Howlpack Piper, which Tovolar's report left out.
    (
        "{4}{G}{G}",
        "Whenever an opponent casts a spell, reveal the top card of your "
        "library. If it's a creature card, put it onto the battlefield.",
        True,
    ),
    (
        "{3}{G}",
        "{1}{G}, {T}: You may put a creature card from your hand onto the "
        "battlefield.",
        True,
    ),
    ("{3}{R}", "Cascade", True),
    (
        "{5}{U}",
        "You may pay {0} rather than pay the mana cost for Zombie creature "
        "spells you cast.",
        True,
    ),
    # Its own name is in what it costs, not in what it finds.
    (
        "{B}",
        "{B}, Sacrifice six creatures named Free Card: Search your library "
        "for a Demon creature card, put it onto the battlefield.",
        True,
    ),
    # Another player gets it (Chaos Warp, Polymorph).
    (
        "{2}{R}",
        "The owner of target permanent shuffles it into their library, then "
        "reveals the top card of their library. If it's a permanent card, "
        "they put it onto the battlefield.",
        False,
    ),
    (
        "{3}{U}",
        "Its controller reveals cards until they reveal a creature card. The "
        "player puts that card onto the battlefield.",
        False,
    ),
    # You pay for it with X (Green Sun's Zenith).
    (
        "{X}{G}",
        "Search your library for a green creature card with mana value X or "
        "less, put it onto the battlefield, then shuffle.",
        False,
    ),
    # It's a land (Sand Scout), however the card says it (Jadzi, Omenpath
    # Journey).
    (
        "{1}{W}",
        "When this creature enters, search your library for a Desert card, "
        "put it onto the battlefield tapped, then shuffle.",
        False,
    ),
    (
        "{2}{G}",
        "Reveal the top card. If it's a creature card, draw a card. If it's a "
        "land card, put that card onto the battlefield.",
        False,
    ),
    (
        "{3}{G}",
        "Exile up to five land cards.\nChoose a card at random exiled with "
        "this enchantment and put it onto the battlefield tapped.",
        False,
    ),
    # Only itself (Once Upon a Time), or a second copy (Llanowar Sentinel).
    (
        "{1}{G}",
        "If this spell is the first spell you've cast this game, you may cast "
        "it without paying its mana cost.",
        False,
    ),
    (
        "{2}{G}",
        "Search your library for a card named Free Card, put that card onto "
        "the battlefield, then shuffle.",
        False,
    ),
    # Back to its owner (Savior of Ollenbock).
    (
        "{1}{W}",
        "When this creature leaves the battlefield, put the exiled cards onto "
        "the battlefield under their owners' control.",
        False,
    ),
]


# What a card can turn into: (layout, its back's type line, mana value, how
# its note starts). Dowsing Dagger's back is Lost Vale; a draw engine that
# costs more than the sims charge says that first (Aclazotz).
BACK_CASES = [
    ("transform", "Land", 2, "can turn into a land"),
    ("transform", "Creature", 2, ""),
    ("transform", "Land", 5, "costs 5"),
    ("modal_dfc", "Land", 2, ""),
]


def check_made_up_cards() -> int:
    """Checks the made-up cards."""
    results = support.Results("made-up cards")
    for name, type_line, mana_value, text, kind in CARD_CASES:
        result = cardsort.classify_card(
            support.made_up_card(name, type_line, mana_value, text)
        )
        # A land's kind names its flags too: "land tapped fetch"; "land" is
        # untapped and finds nothing.
        got = result["kind"]
        if kind.split()[0] == "land":
            got += "".join(
                f" {flag}" for flag in ("tapped", "fetch") if result[flag]
            )
        if got != kind:
            results.fail(f"{name!r}: {got} ({result['why']}), expected {kind}")
    for name, type_line, mana_value, text, note in NOTE_CASES:
        card = support.made_up_card(name, type_line, mana_value, text)
        got = notes.not_modeled(card, cardsort.classify_card(card)["kind"]).text
        if not got.startswith(note) or (got and not note):
            results.fail(f"note for {name!r}: {got!r}, expected {note!r}...")
    for layout, back, mana_value, note in BACK_CASES:
        dagger = support.made_up_card("Dagger", "Artifact", mana_value, "")
        dagger["layout"] = layout
        dagger["faces"] = [
            {"type_line": line, "oracle_text": words, "mana_cost": ""}
            for line, words in (("Artifact", ""), (back, "{T}: Add {G}."))
        ]
        kind = "engine" if mana_value > 3 else "spell"
        got = notes.not_modeled(dagger, kind).text
        if not got.startswith(note) or (got and not note):
            results.fail(f"{layout} // {back}: {got!r}, expected {note!r}")
    # Beanstalk Giant costs 7, and Fertile Footsteps, which finds the land, 3.
    giant = support.made_up_card("Giant", "Creature", 7, "")
    giant["faces"] = [
        {"type_line": "Creature", "oracle_text": "", "mana_cost": "{6}{G}"},
        {"type_line": "Sorcery", "oracle_text": FINDS_LAND,
         "mana_cost": "{2}{G}"},
    ]  # fmt: skip
    got = notes.not_modeled(giant, "growth").text
    if got != "costs 3, played as a 2-mana spell that finds a land":
        results.fail(f"a land found by the cheaper half: {got!r}")
    # Gwen Stacy costs 2 and draws once. Ghost-Spider, who keeps drawing, 5.
    stacy = giant | {"layout": "modal_dfc", "cmc": 2}
    stacy["faces"] = [
        {"type_line": "Creature", "oracle_text": words, "mana_cost": cost}
        for words, cost in (
            ("When this creature enters, draw a card.", "{1}{R}"),
            ("At the beginning of your upkeep, draw a card.", "{2}{U}{R}{W}"),
        )
    ]
    got = notes.not_modeled(stacy, "engine").text
    if not got.startswith("costs 5"):
        results.fail(f"card draw on the pricier half: {got!r}")
    for mana_cost, text, free in FREE_CARD_CASES:
        card = support.made_up_card("Free Card", "Enchantment", 5, text)
        card["mana_cost"] = mana_cost
        said = notes.not_modeled(card, "spell")
        if (said.does == free_cards.FREE_CARDS) != free:
            results.fail(f"free cards: {said.does!r} for {text!r}")
    for mana_cost, mana_value, text, cost in COST_CASES:
        card = support.made_up_card("Cost", "Sorcery", mana_value, text)
        card["mana_cost"] = mana_cost
        paid = cardtext.card_mana_value(card)
        if paid != cost:
            results.fail(f"{mana_cost} costs {paid}, not {cost}: {text!r}")
    for mana_cost, mana_value, text, kind, note in LIFE_CASES:
        card = support.made_up_card("Life", "Artifact", mana_value, text)
        card["mana_cost"] = mana_cost
        said = notes.not_modeled(card, kind)
        if said.text != note or (note and not said.too_cheap):
            results.fail(f"{mana_cost} {kind}: {said}, expected {note!r}")
        if cardtext.full_value(card) != mana_value:
            results.fail(f"{mana_cost}'s mana value is {mana_value}")
    # Water Whip's extra cost isn't in its mana value, and it can cost less.
    whip = support.made_up_card(
        "Whip", "Sorcery", 2, f"{ALSO_PAY} waterbend {{5}}."
    ) | {"mana_cost": "{U}{U}", "keywords": ["Waterbend"]}
    if cardtext.full_value(whip) != 2:
        results.fail(f"Water Whip's value: {cardtext.full_value(whip)}")
    said = notes.not_modeled(whip, "spell")
    if said.does != f"{discounts.COSTS_LESS} (waterbend){wording.UNPLAYED}":
        results.fail(f"Water Whip can cost less: {said.does!r}")
    card = support.made_up_card("Cost", "Artifact", 7, PROTOTYPE_TEXT)
    if cardtext.pips(card) != ["R"]:
        results.fail(f"Prototype needs its own colors: {cardtext.pips(card)}")
    for text, most, needs in MANA_CASES:
        card = support.made_up_card("Mana Maker", "Artifact", 2, text)
        taps = ramp_cards.tap_mana(cardtext.text_of(card))
        if (taps.most, taps.needs) != (most, needs):
            results.fail(f"makes {taps}, not {most} {needs!r}: {text!r}")
        said = notes.not_modeled(card, "rock")
        if needs.lower() not in said.text.lower():
            results.fail(f"it needs {needs!r}, not said: {said.text!r}")
    for kind, mana_value, text, too_cheap in PRICE_CASES:
        card = support.made_up_card("Priced", "Artifact", mana_value, text)
        said = notes.not_modeled(card, kind)
        if said.too_cheap != too_cheap:
            results.fail(f"too cheap: {said} for a {kind}: {text!r}")
    # Caretaker's Talent in a deck with no tokens is a plain spell, and it's
    # not a later stage that would make it draw.
    talent = support.made_up_card(
        "Talent",
        "Enchantment \u2014 Class",
        3,
        "Whenever a token you control enters, draw a card.\n{W}: Level 2\n"
        "Creature tokens you control get +2/+2.",
    )
    claim = notes.not_modeled(talent, "spell").text
    if claim:
        results.fail(f"a draw from the start isn't a later one: {claim}")
    # A stage typed in stages.UNEXPLAINED is one real cards explain.
    pinned = support.read_json(support.POPULAR).values()
    with mock.patch.object(stages, "UNEXPLAINED", ()):
        explained = {
            stage.when
            for card in pinned
            for stage in stages.split(card["oracle_text"] or "")[1]
        }
    for name in stages.UNEXPLAINED:
        if f"at {name.lower()}" not in explained:
            results.fail(f"no saved card explains {name!r}: {explained}")
    return results.finish(
        len(CARD_CASES)
        + len(NOTE_CASES)
        + len(stages.UNEXPLAINED)
        + 1
        + len(BACK_CASES)
        + 1
        + len(FREE_CARD_CASES)
        + len(COST_CASES)
        + 1
        + len(MANA_CASES)
        + len(PRICE_CASES),
        "sorted right",
    )


# Overrides: (spec, the entry's kind, mana value, tapped after it), or None
# for a spec that must be refused. The card starts as a 3-mana spell.
OVERRIDE_CASES = [
    ("rock", "rock", 3, False),
    ("land tapped", "land", 3, True),
    ("spell 6", "spell", 6, False),
    ("spell, 0", "spell", 0, False),
    ("spell ²", "spell", 3, False),
    ("spell 123", "spell", 3, False),
    ("wizard 6", None, None, None),
    ("", None, None, None),
]


def check_overrides() -> int:
    """Checks overrides set the kind, land flags and mana value."""
    results = support.Results("overrides")
    for spec, kind, mana_value, tapped in OVERRIDE_CASES:
        entry: classify.Sorted = {"kind": "spell", "mv": 3, "tapped": False}
        try:
            cardsort.apply_override(entry, spec)
            got = (entry["kind"], entry["mv"], entry["tapped"])
        except SystemExit:
            got = (None, None, None)
        if got != (kind, mana_value, tapped):
            results.fail(f"{spec!r}: got {got}")
    return results.finish(len(OVERRIDE_CASES))


# (Scryfall's name, the list's, what the report calls the card).
NAME_CASES = [
    ("Sol Ring", "sol ring", "Sol Ring"),
    (
        "The Reaver Cleaver",
        "Knuckles's Gloves",
        "Knuckles's Gloves (The Reaver Cleaver)",
    ),
    # Only its front face, or spelled another way.
    (
        "Witch Enchanter // Witch-Blessed Meadow",
        "Witch Enchanter",
        "Witch Enchanter // Witch-Blessed Meadow",
    ),
    ("Fire // Ice", "Fire/Ice", "Fire // Ice"),
    ("Éomer, King of Rohan", "Eomer King of Rohan",
     "Éomer, King of Rohan"),
    # Both sides of a reversible printing, which is read as its front.
    ("Okaun, Eye of Chaos", "Okaun, Eye of Chaos // Okaun, Eye of Chaos",
     "Okaun, Eye of Chaos"),
]  # fmt: skip


def check_names() -> int:
    """Checks the report calls cards what their list does.

    Sonic the Hedgehog's report said to keep The Reaver Cleaver, which the
    list has as Knuckles's Gloves.
    """
    real, listed, shown = NAME_CASES[1]
    checks = [
        (f"{theirs!r} is called {called!r}",
         cardtext.shown_name(name, theirs) == called)
        for name, theirs, called in NAME_CASES
    ]  # fmt: skip
    legal = {"color_identity": ["R"], "commander_legal": "legal"}
    boss = support.made_up_card("Boss", "Legendary Creature", 2, "") | legal
    gloves = (
        support.made_up_card(
            real, "Artifact", 3, "Create that many Treasure tokens."
        )
        | legal
        | {"commander_legal": "not_legal", "released_at": "2017-12-08"}
    )
    cards = {"Boss": boss | {"color_identity": ["G"]}, listed: gloves}
    # Listed again by its real name, it's a second copy.
    cards[real] = gloves
    parsed = deckfile.parse(f"Commander\n1 Boss\n\nDeck\n1 {listed}\n1 {real}")
    entries, _ = classify.build(parsed, cards, ["Boss"])
    entry = entries[0]
    line = (
        decklist.build(parsed, cards, ["Boss"], [], entries).groups[1].lines[0]
    )
    lists: legality.Lists = {
        "fetched": "", "banned": [], "game_changers": [real],
    }  # fmt: skip
    cut: card_changes.Cut = {"what": "ramp", "kind": entry["kind"]}
    places = {
        "the decklist": line.called,
        "Card checks": classify.not_modeled([entry], False).popitem()[1][0],
        "the plan": card_changes.cut_words(cut, 1, [entry]),
        "a card outside your colors": deckbuilding.outside_colors(
            [entry], cards, ["Boss"]
        )[0],
        "a second copy": deckbuilding.duplicates(entries, cards)[0][0],
        "a card that's never legal": deckbuilding.not_legal([listed], cards)[0],
        "a card not out yet": deckbuilding.unreleased(
            [listed], cards, "2017-12-01"
        )[0][0],
        "a Game Changer": legality.check(
            [real], lists, called={real: cardtext.called(entry)}
        )["game_changers"][0],
    }
    checks += [
        (f"{place}: {name}", name.startswith(shown))
        for place, name in places.items()
    ]
    checks.append(("its link is to the real card", line.name == real))
    return support.tally("names", checks)


def check_few_basics() -> int:
    """Checks when a land that needs certain cards is counted tapped.

    Prairie Stream with 7 basics of 36 lands is tapped; with 19 of 36 (more
    than half) it isn't; an override keeps it untapped. Flamekin Village needs
    an Elemental in your hand and Sulfur Falls an Island in play, so it takes
    more Elementals than Islands.
    """
    saved = support.read_json(support.CARDS)
    names = ("Prairie Stream", "Plains", "Island", "Command Tower")
    cards = {name: saved[name] for name in names}
    cases = [
        ("7 basics of 36", 7, None, True),
        ("19 basics of 36", 19, None, False),
        ("7 basics, overridden", 7, "land", False),
    ]
    results = support.Results("few basics")
    for label, basics, spec, expected in cases:
        others = 35 - basics
        text = (
            f"1 Prairie Stream\n{basics - basics // 2} Plains\n"
            f"{basics // 2} Island\n{others} Command Tower\n"
        )
        overrides = {"prairie stream": spec} if spec else None
        entries, _ = classify.build(deckfile.parse(text), cards, [], overrides)
        stream = next(e for e in entries if e["name"] == "Prairie Stream")
        if stream["tapped"] != expected:
            results.fail(f"{label}: tapped {stream['tapped']}")
    village = support.made_up_card(
        "Village",
        "Land",
        0,
        "As this land enters, you may reveal an Elemental card from your "
        "hand. If you don't, this land enters tapped.\n{T}: Add {R}.",
    )
    falls = support.made_up_card(
        "Falls",
        "Land",
        0,
        "This land enters tapped unless you control an Elemental or a Bear."
        "\n{T}: Add {R}.",
    )
    spark = support.made_up_card("Spark", "Creature \u2014 Elemental", 1, "")
    wall = support.made_up_card("Wall", "Creature \u2014 Wall", 1, "")
    by_type = [
        ("no Elementals to reveal", village, 0, True),
        ("8 to reveal", village, 8, True),
        ("12 to reveal", village, 12, False),
        ("4 to control", falls, 4, True),
        ("8 to control", falls, 8, False),
    ]
    for label, land, sparks, expected in by_type:
        text = f"1 {land['name']}\n{sparks} Spark\n{98 - sparks} Wall\n"
        made_up = {str(c["name"]): c for c in (land, spark, wall)}
        entries, _ = classify.build(deckfile.parse(text), made_up, [], None)
        tapped = next(e for e in entries if e["kind"] == "land")["tapped"]
        if tapped != expected:
            results.fail(f"{label}: tapped {tapped}")
    return results.finish(len(cases) + len(by_type))


# Draw engines a deck may be short of cards for: (what the case is, the
# engine's text, the other card's type line and text, how many the deck plays
# of it, the commander's type line and text, an override, the kind it's sorted
# as).
FLYING_DRAW = (
    "Whenever a Vehicle you control enters, draw a card if it has flying. "
    "Otherwise, put a flying counter on it."
)
VEHICLE_DRAW = "Whenever a Vehicle you control enters, draw a card."
EQUIPMENT_DRAW = (
    "Whenever you cast an Aura, Equipment, or Vehicle spell, draw a card."
)
ARTIFACT_DRAW = "Whenever another artifact you control enters, draw a card."
# Half the cards that make Treasure don't say it's an artifact.
TREASURE = "Create a Treasure token."
MAKE_AN_ELF = "Create a 1/1 green Elf creature token."
SMALL_DRAW = (
    "Whenever one or more other creatures you control with power 2 or less "
    "enter, draw a card."
)
HISTORIC_DRAW = "Whenever you cast a historic spell, draw a card."
LIFE_DRAW = "Whenever you gain life, draw a card."
HEAL = "You gain 3 life."
# Idol of Oblivion counted as a card a turn in a deck that made few tokens.
CREATED_DRAW = (
    "{T}: Draw a card. Activate only if you created a token this turn."
)
DILEMMA_DRAW = "Whenever you face a dilemma, draw a card."
# Riku of Many Paths.
MODAL_DRAW = "Whenever you cast a modal spell, draw a card."
# The choices go with the ability that offers them.
DISCARD_DRAW = (
    "Whenever you discard a card, choose one that hasn't been chosen this "
    "turn \u2014\n\u2022 Draw a card.\n\u2022 Each opponent loses 3 life."
)
SACRIFICE_DRAW = "Whenever you sacrifice a creature, draw a card."
SAGA_DRAW = "Whenever you sacrifice an enchantment, draw a card."
SAGA = (
    "(As this Saga enters and after your draw step, add a lore counter.{})\n"
    "I, II, III \u2014 You gain 1 life."
)
SHIP = "Legendary Artifact \u2014 Vehicle"
FOX = ("Legendary Creature \u2014 Fox", "")
UNFED_CASES = [
    ("1 Vehicle", VEHICLE_DRAW, SHIP, "", 1, FOX, "", "spell"),
    ("no Vehicles", VEHICLE_DRAW, "Instant", "", 1, FOX, "", "spell"),
    ("9 Vehicles", VEHICLE_DRAW, SHIP, "", 9, FOX, "", "spell"),
    ("12 Vehicles", VEHICLE_DRAW, SHIP, "", 12, FOX, "", "engine"),
    (
        "9 Vehicles and a commander that's one",
        VEHICLE_DRAW, SHIP, "", 9, (SHIP, ""), "", "engine",
    ),
    (
        "Sagas are sacrificed (Narci, Fable Singer)",
        SAGA_DRAW, "Enchantment \u2014 Saga",
        SAGA.format(" Sacrifice after III."), 12, FOX, "", "engine",
    ),
    (
        "ones that turn into creatures aren't",
        SAGA_DRAW, "Enchantment \u2014 Saga", SAGA.format(""), 12, FOX, "",
        "spell",
    ),
    (
        "a creature commander is one creature",
        "Whenever you cast a creature spell, draw a card.",
        "Instant", "", 1, FOX, "", "spell",
    ),
    (
        "its commander keeps making them",
        ARTIFACT_DRAW, "Instant", "", 1,
        (FOX[0], "Whenever you attack, create a Treasure token."), "", "engine",
    ),
    (
        "its commander makes one",
        ARTIFACT_DRAW, "Instant", "", 1,
        (FOX[0], "When this creature enters, create a Treasure token."),
        "", "spell",
    ),
    ("sorted by hand", VEHICLE_DRAW, SHIP, "", 1, FOX, "engine", "engine"),
    ("flying ones only", FLYING_DRAW, SHIP, "", 12, FOX, "", "spell"),
    ("12 that fly", FLYING_DRAW, SHIP, "Flying", 12, FOX, "", "engine"),
    (
        "tokens that fly",
        FLYING_DRAW, "Instant",
        "Create a 5/5 Vehicle artifact token named Zeppelin with flying.",
        12, FOX, "", "engine",
    ),
    (
        "a size after the draw",
        "Whenever a creature you control enters, draw a card if its power is "
        "3 or greater.",
        "Instant", MAKE_AN_ELF, 12, FOX, "", "spell",
    ),
    ("any of three types", EQUIPMENT_DRAW, SHIP, "", 12, FOX, "", "engine"),
    ("tokens", ARTIFACT_DRAW, "Instant", TREASURE, 12, FOX, "", "engine"),
    ("a Clue", ARTIFACT_DRAW, "Instant", "Investigate.", 12, FOX, "", "engine"),
    (
        "tokens aren't cast",
        "Whenever you cast an artifact spell, draw a card.",
        "Instant", TREASURE, 12, FOX, "", "spell",
    ),
    (
        "a token of another type",
        ARTIFACT_DRAW, "Instant",
        "Create a 1/1 green Elf creature token. Destroy target artifact.",
        12, FOX, "", "spell",
    ),
    (
        "both words of a type",
        "Whenever an artifact creature you control enters, draw a card.",
        SHIP, "", 12, FOX, "", "spell",
    ),
    (
        "a plural",
        "Whenever one or more Elves you control enter, draw a card.",
        "Creature \u2014 Elf Druid", "", 12, FOX, "", "engine",
    ),
    (
        "one creature can hit every turn",
        "Whenever a creature you control deals combat damage to a player, "
        "draw a card.",
        "Creature \u2014 Elf", "", 1, FOX, "", "engine",
    ),
    (
        "what it does besides",
        f"When this creature enters, draw a card.\n{VEHICLE_DRAW}",
        SHIP, "", 1, FOX, "", "value",
    ),
    (
        "a token isn't nontoken",
        "Whenever a nontoken creature you control enters, draw a card.",
        "Instant", MAKE_AN_ELF, 12, FOX, "", "spell",
    ),
    (
        "two tokens aren't nontoken",
        "Whenever a nontoken creature you control enters, draw a card.",
        "Instant", "Create two 1/1 green Elf creature tokens.",
        12, FOX, "", "spell",
    ),
    (
        "any token",
        "Whenever a token you control enters, draw a card.",
        "Instant", "Create two Food tokens.", 12, FOX, "", "engine",
    ),
    (
        "small creatures",
        SMALL_DRAW, "Instant", MAKE_AN_ELF, 12, FOX, "", "engine",
    ),
    (
        "creatures too big",
        SMALL_DRAW, "Instant",
        "Create a 4/4 green Beast creature token.", 12, FOX, "", "spell",
    ),
    (
        "their tokens",
        SMALL_DRAW, "Instant",
        "Destroy target artifact. Its controller creates a 1/1 red Goblin "
        "creature token.", 12, FOX, "", "spell",
    ),
    (
        "creature spells of the chosen type",
        "Whenever you cast a creature spell of the chosen type, draw a card.",
        "Instant", "", 12, FOX, "", "spell",
    ),
    (
        "noncreature spells",
        "Whenever you cast a noncreature spell, draw a card.",
        "Creature \u2014 Elf", "", 98, FOX, "", "spell",
    ),
    ("historic", HISTORIC_DRAW, "Artifact", "", 12, FOX, "", "engine"),
    (
        "you don't cast a land",
        HISTORIC_DRAW, "Legendary Land", "", 12, FOX, "", "spell",
    ),
    (
        "spells that cost too little",
        "Whenever you cast a spell with mana value 5 or greater, draw a card.",
        "Instant", "", 12, FOX, "", "spell",
    ),
    ("12 heal once", LIFE_DRAW, "Instant", HEAL, 12, FOX, "", "engine"),
    ("3 heal once", LIFE_DRAW, "Instant", HEAL, 3, FOX, "", "spell"),
    # A card that heals every turn counts as five that do it once.
    ("3 keep healing", LIFE_DRAW, FOX[0], "Lifelink", 3, FOX, "", "engine"),
    ("1 keeps healing", LIFE_DRAW, FOX[0], "Lifelink", 1, FOX, "", "spell"),
    (
        "its commander keeps healing",
        LIFE_DRAW, "Instant", "", 1, (FOX[0], "Lifelink"), "", "engine",
    ),
    (
        "heals by itself",
        f"Lifelink\n{LIFE_DRAW}", "Instant", "", 1, FOX, "", "engine",
    ),
    (
        "waits for life too",
        LIFE_DRAW, "Enchantment",
        "Whenever you gain life, put a +1/+1 counter on target creature.",
        12, FOX, "", "spell",
    ),
    (
        "doubles the life you gain",
        LIFE_DRAW, "Enchantment",
        "If you would gain life, you gain twice that much life instead.",
        12, FOX, "", "spell",
    ),
    (
        "their life",
        LIFE_DRAW, "Instant", "Its controller gains 4 life.",
        12, FOX, "", "spell",
    ),
    (
        "tokens every turn",
        CREATED_DRAW, "Enchantment",
        "At the beginning of combat on your turn, create a Treasure token.",
        3, FOX, "", "engine",
    ),
    (
        "one token",
        CREATED_DRAW, "Instant", "Create a Food token.",
        1, FOX, "", "spell",
    ),
    (
        "their tokens",
        CREATED_DRAW, "Instant",
        "Its controller creates a 3/3 green Elk token.",
        12, FOX, "", "spell",
    ),
    (
        "dilemmas",
        DILEMMA_DRAW, "Instant",
        "Choose one \u2014\n\u2022 Scry 1.\n\u2022 Destroy target land.",
        12, FOX, "", "engine",
    ),
    (
        "modal spells",
        MODAL_DRAW, "Instant",
        "Choose one \u2014\n\u2022 Scry 1.\n\u2022 Destroy target land.",
        12, FOX, "", "engine",
    ),
    (
        "a creature's modes don't make its spell modal",
        MODAL_DRAW, "Creature \u2014 Fox",
        "When this creature enters, choose one \u2014\n\u2022 Scry 1.\n\u2022 "
        "You gain 2 life.",
        12, FOX, "", "spell",
    ),
    (
        "a choice of targets isn't a dilemma",
        DILEMMA_DRAW, "Instant", "Choose two target creatures. Tap them.",
        12, FOX, "", "spell",
    ),
    (
        "cycling",
        DISCARD_DRAW, "Land",
        "Cycling {2} ({2}, Discard this card: Draw a card.)",
        12, FOX, "", "engine",
    ),
    (
        "their discards",
        DISCARD_DRAW, "Sorcery", "Each opponent discards a card.",
        12, FOX, "", "spell",
    ),
    (
        "sacrifice every turn",
        SACRIFICE_DRAW, "Enchantment", "Sacrifice a creature: Scry 1.",
        3, FOX, "", "engine",
    ),
    (
        "sacrifice something else",
        SACRIFICE_DRAW, "Creature \u2014 Human Pirate",
        "When this creature enters, create a Treasure token. (It's an "
        "artifact with \"{T}, Sacrifice this token: Add one mana of any "
        "color.\")",
        12, FOX, "", "spell",
    ),
    (
        "sacrifice Treasure",
        "Whenever you sacrifice an artifact, draw a card.",
        "Instant", TREASURE, 12, FOX, "", "engine",
    ),
]  # fmt: skip

# Card draw that counts something: (its type, what it says, what the report
# says its draw depends on). X alone is mana, and you know your opponents.
COUNT_CASES = [
    (
        "Sorcery",
        "Draw a card for each creature you control.\nFerocious \u2014 You "
        "gain 4 life for each creature you control.",
        'how many it counts ("a card for each creature you control")',
    ),
    # Only if a creature dies (A Good Day to Die), not when it may add one.
    (
        "Instant",
        "Target creature gets +2/+0 until end of turn. When that creature "
        "dies this turn, draw two cards.",
        "a creature dying",
    ),
    (
        "Instant",
        "Draw two cards. If a creature died this turn, draw two cards.",
        "",
    ),
    # Combustible Gearhulk.
    (
        "Creature",
        "When this creature enters, target opponent may have you draw three "
        "cards. If the player doesn't, you mill three cards.",
        "an opponent's choice",
    ),
    (
        "Creature",
        "When this creature enters, draw cards equal to its power.",
        'how many it counts ("cards equal to its power")',
    ),
    (
        "Creature",
        "When this creature enters, you draw X cards and you lose X life, "
        "where X is the number of Vampires you control.",
        'how many it counts ("X cards and you lose X life, where X is the '
        'number of Vampires you control")',
    ),
    (
        "Sorcery",
        "Draw a card for each opponent who lost life this turn.",
        'how many it counts ("a card for each opponent who lost life this '
        'turn")',
    ),
    (
        "Creature",
        "When this creature enters, draw cards equal to the number of "
        "opponents you have.",
        "",
    ),
    ("Sorcery", "Target player draws X cards.", ""),
    ("Sorcery", "Draw three cards.", ""),
    ("Sorcery", "Destroy each creature.", ""),
]
# What a draw engine says, and what the report says its draw depends on.
GUESS_CASES = [
    # Technodrome and Vraska, Golgari Queen use up a card for each they draw,
    # which nothing said. A Clue the card makes itself isn't one.
    (
        "{T}, Sacrifice another artifact: Draw a card.",
        "what you sacrifice",
    ),
    (
        "+2: You may sacrifice another permanent. If you do, you gain 1 life "
        "and draw a card.",
        "what you sacrifice",
    ),
    (
        "At the beginning of your upkeep, investigate.\nSacrifice a Clue: "
        "Draw a card.",
        "",
    ),
    # Rat King, Pale Piper.
    (
        "Whenever another creature you control dies, create a 1/1 black Rat "
        "creature token.\nSacrifice a token: Draw a card.",
        "your creatures dying",
    ),
    # Taii Wakeen and Keranos, God of Storms.
    (
        "Whenever a source you control deals noncombat damage to a creature "
        "equal to that creature's toughness, draw a card.",
        "dealing noncombat damage",
    ),
    (
        "Reveal the first card you draw on each of your turns. Whenever you "
        "reveal a land card this way, draw a card.",
        "which card you reveal",
    ),
    # Season of Growth and Stormchaser Drake were counted as a card a turn,
    # with no word that it depends on what you target.
    (
        "Whenever you cast a spell that targets a creature you control, draw "
        "a card.",
        "what your spells target",
    ),
    (
        "Whenever this creature becomes the target of a spell you control, "
        "draw a card.",
        "what your spells target",
    ),
    (
        "Whenever this creature becomes the target of a spell or ability an "
        "opponent controls, draw a card.",
        "your opponents",
    ),
    # Professional Face-Breaker's Treasure comes from combat; one that also
    # makes them without it doesn't depend on it.
    (
        "Whenever one or more creatures you control deal combat damage to a "
        "player, create a Treasure token.\nSacrifice a Treasure: Draw a card.",
        "combat",
    ),
    (
        "Whenever Engine, Prince of Tests attacks, create a Food token.\n"
        "Sacrifice two Foods: Draw a card.",
        "combat",
    ),
    (
        "Whenever this creature attacks, create a Treasure token.\nAt the "
        "beginning of your upkeep, create a Treasure token.\nSacrifice a "
        "Treasure: Draw a card.",
        "",
    ),
    # Nissa, Resurgent Animist.
    (
        "Whenever a land you control enters, add one mana of any color. Then "
        "if this is the second time this ability has resolved this turn, "
        "reveal cards from the top of your library until you reveal an Elf or "
        "Elemental card. Put that card into your hand.",
        "doing something twice in a turn",
    ),
    # Toxrill, the Corrosive.
    (
        "Whenever a creature you don't control dies, create a 1/1 black Slug "
        "creature token.\n{U}{B}, Sacrifice a Slug: Draw a card.",
        "your opponents",
    ),
    (
        "Whenever a creature you control deals combat damage to a player, "
        "draw a card.",
        "combat",
    ),
    (
        "Whenever an opponent casts a spell, you may draw a card unless that "
        "player pays {1}.",
        "your opponents",
    ),
    (
        "Whenever a source you control deals noncombat damage to an "
        "opponent, you draw that many cards.",
        "your opponents",
    ),
    (
        "At the beginning of your upkeep, if you have 5 or less life, draw a "
        "card.",
        "life totals",
    ),
    # Next to everyone's (Padeem), or among your own.
    (
        "At the beginning of your upkeep, if you control the artifact with "
        "the greatest mana value or tied for the greatest mana value, draw a "
        "card.",
        "your opponents",
    ),
    (
        "At the beginning of your upkeep, draw X cards, where X is the "
        "greatest power among creatures you control.",
        "",
    ),
    (
        "Whenever this creature attacks, draw a card.\n"
        "Whenever an opponent draws a card, draw a card.",
        "combat and your opponents",
    ),
    # No creature of yours dies in the sims, and they don't count your spells
    # of a turn (Krav, Nikara and Alphinaud were each a sure card a turn).
    (
        "{B}, Sacrifice X creatures: Target player draws X cards.",
        "your creatures dying",
    ),
    (
        "Whenever another creature you control leaves the battlefield, if it "
        "had one or more counters on it, you draw a card.",
        "your creatures dying",
    ),
    (
        "Whenever a creature you control dies, draw a card.",
        "your creatures dying",
    ),
    ("Whenever another creature you control enters or dies, draw a card.", ""),
    # Each new creature draws; this one enters only once.
    (
        "Whenever a creature you control of the chosen type enters or "
        "attacks, draw a card.",
        "",
    ),
    ("Whenever this creature enters or attacks, draw a card.", "combat"),
    (
        "At the beginning of your end step, if a creature died under your "
        "control this turn, draw a card.",
        "your creatures dying",
    ),
    (
        "Whenever a source you control deals 5 or more damage to a player, "
        "draw a card.",
        "combat",
    ),
    (
        "Whenever a creature deals combat damage to one of your opponents, "
        "its controller may draw a card.",
        "combat",
    ),
    # Any other condition is quoted (Betor, Smaug). Not one for drawing more
    # than it's counted for (Zimone), or that holds unless someone breaks it
    # (Howling Mine).
    (
        "At the beginning of your end step, if creatures you control have "
        "total toughness 10 or greater, draw a card.",
        "whether creatures you control have total toughness 10 or greater",
    ),
    (
        "Whenever you cast a spell, if mana from a Treasure was spent to "
        "cast it, you draw a card and lose 1 life.",
        "whether mana from a Treasure was spent to cast it",
    ),
    (
        "{T}: Draw a card. If you control eight or more lands, draw two "
        "cards instead.",
        "",
    ),
    (
        "At the beginning of your draw step, if this artifact is untapped, "
        "you draw an additional card.",
        "",
    ),
    ("{2}, Sacrifice an artifact: Draw a card.", "what you sacrifice"),
    (
        "Whenever you cast your second spell each turn, draw a card.",
        "doing something twice in a turn",
    ),
    # The condition or the amount is what no sim plays.
    (
        "At the beginning of your end step, draw a card if your life total "
        "is greater than your starting life total.",
        "life totals",
    ),
    (
        "At the beginning of your end step, put a counter on this creature. "
        "If you attacked with two or more creatures this turn, draw a card.",
        "combat",
    ),
    (
        "At the beginning of your second main phase, you may pay X life, "
        "where X is the number of opponents that were dealt combat damage "
        "this turn. If you do, draw X cards.",
        "combat",
    ),
    (
        "At the beginning of your draw step, draw an additional card for "
        "each opponent who has one or fewer cards in hand.",
        "your opponents",
    ),
    (
        "Whenever one or more nontoken creatures you control enter, if none "
        "of them were cast or no mana was spent to cast them, draw a card.",
        "getting creatures into play without casting them",
    ),
    # Commas that don't end what it waits for.
    ("Whenever Engine, Prince of Tests attacks, draw a card.", "combat"),
    (
        "Whenever one or more Mutants, Ninjas, and/or Turtles you control "
        "deal combat damage to a player, draw a card.",
        "combat",
    ),
    # Only the choice that draws counts.
    (
        "As this enchantment enters, choose Sultai or Abzan.\n"
        "\u2022 Sultai \u2014 Whenever a counter is put on a creature you "
        "control, draw a card.\n"
        "\u2022 Abzan \u2014 Whenever you attack, you gain 1 life.",
        "putting counters on your cards",
    ),
    # It draws whatever happens, or from what the deck does.
    (
        "At the beginning of your upkeep, draw a card.\n"
        "Whenever this creature attacks, draw a card.",
        "",
    ),
    # A draw you pay for isn't a sure one (Faerie Mastermind), but it doesn't
    # wait for anything (Azure Mage).
    (
        "Whenever an opponent draws their second card each turn, you draw a "
        "card.\n{3}{U}: Each player draws a card.",
        "your opponents",
    ),
    ("{3}{U}: Draw a card.", ""),
    ("Whenever you cast a creature spell, draw a card.", ""),
    ("{T}: Flip a coin. If you win the flip, draw a card.", "luck"),
    ("Whenever a player wins a coin flip, draw a card.", "luck"),
    ("Whenever you clash and win, you may draw a card.", "luck"),
    (
        "Whenever you roll one or more dice, this gains flying. If any of "
        "those results was 10 or higher, draw a card.",
        "luck",
    ),
    (
        "At the beginning of your upkeep, choose a number. An opponent "
        "guesses which. If they guessed wrong, you draw a card.",
        "luck",
    ),
    (
        "Whenever this creature attacks, choose one at random \u2014\n"
        "\u2022 Draw two cards.\n\u2022 Each opponent loses 4 life.",
        "combat and luck",
    ),
    # Your top card: a creature or nothing (Domri Rade), but a land into play
    # or a card in hand is a card either way (Coiling Oracle).
    (
        "At the beginning of your upkeep, look at the top card of your "
        "library. If it's a creature card, you may reveal it and put it into "
        "your hand. If you don't put the card into your hand, you may put it "
        "into your graveyard.",
        "luck",
    ),
    (
        "At the beginning of your upkeep, reveal the top card of your "
        "library. If it's a land card, put it onto the battlefield. "
        "Otherwise, put that card into your hand.",
        "",
    ),
    (
        "{2}, {T}: Reveal the top card of your library. If an artifact card "
        "is revealed this way, draw a card. If you don't draw a card this "
        "way, put a +1/+1 counter on this creature.",
        "luck",
    ),
    # Someone else decides (Palant\u00edr of Orthanc), which matters less than
    # what comes first (Bane, Lord of Darkness).
    (
        "At the beginning of your end step, scry 2. Then target opponent may "
        "have you draw a card.",
        "an opponent's choice",
    ),
    (
        "Whenever another creature you control dies, target opponent may have "
        "you draw a card.",
        "your creatures dying",
    ),
    # Danny Pink and Terrasymbiosis wait for counters, whichever way it's said.
    (
        'Creatures you control have "Whenever one or more counters are put on '
        'this creature for the first time each turn, draw a card."',
        "putting counters on your cards",
    ),
    (
        "Whenever you put one or more +1/+1 counters on a creature you "
        "control, you may draw that many cards. Do this only once each turn.",
        "putting counters on your cards",
    ),
    # Cosima, God of the Voyage draws for her counters, and the other side of
    # the card has nothing to do with it.
    (
        "At the beginning of your upkeep, draw X cards, where X is the number "
        "of voyage counters on this creature. // Whenever a Vehicle you "
        "control deals combat damage to a player, you gain 2 life.",
        "how many counters you have",
    ),
    # Gwen Stacy's other side.
    (
        "Remove two counters from this creature: Draw a card.",
        "how many counters you have",
    ),
    # What it does besides drawing doesn't count.
    (
        "Whenever this creature attacks, you gain 1 life.\n"
        "At the beginning of your upkeep, draw a card.",
        "",
    ),
]


# A commander's draw, what its deck has for it, and how the sims count it:
# (label, its rules text, the other cards' type line and rules text, how many
# of them, the ability read, words its note must have).
FED_COMMANDER_CASES: list[
    tuple[str, str, str, str, int, dict[str, int], str]
] = [
    ("1 Vehicle", VEHICLE_DRAW, SHIP, "", 1, {},
     "your deck has 1 card for that: too few to count"),
    ("no Vehicles", VEHICLE_DRAW, "Instant", "", 9, {}, "has 0 cards"),
    # A draw engine among your cards needs 10 of them.
    ("12 Vehicles", VEHICLE_DRAW, SHIP, "", 12, {"cast_draw": 1},
     "has 12 cards for that: too few for a card each turn, so it counts as "
     "one card when it's cast"),
    ("24 Vehicles", VEHICLE_DRAW, SHIP, "", 24, {"cast_draw": 1}, "one card"),
    ("25 Vehicles", VEHICLE_DRAW, SHIP, "", 25, {"draws": 1},
     "draws an extra card each turn after it's cast"),
    ("30 that don't fly", FLYING_DRAW, SHIP, "", 30, {}, "if it has flying"),
    ("30 that fly", FLYING_DRAW, SHIP, "Flying", 30, {"draws": 1}, ""),
    # Kozilek, Butcher of Truth draws four.
    ("several as it's cast",
     "When you cast this spell, draw four cards.",
     "Instant", "", 1, {"cast_draw": 4}, "draws four cards when it's cast"),
    # Duskana, the Rage Mother: none without a 2/2.
    ("one for each 2/2",
     "When this creature enters, draw a card for each creature you control "
     "with base power and toughness 2/2.",
     "Instant", "", 1, {"cast_draw": 1},
     "draws a card when it's cast (a guess: what it really draws depends on "
     "how many it counts"),
    ("two things it draws from",
     "Whenever a Vehicle or Elf you control enters, draw a card.",
     "Creature \u2014 Elf", "", 30, {"draws": 1}, ""),
    ("one that feeds itself",
     "Lifelink\nWhenever you gain life, draw a card.",
     "Instant", "", 1, {"draws": 1}, ""),
    # Coins and dice come from your other cards, or its own (Zndrsplt).
    ("no dice", "Whenever you roll one or more dice, draw a card.",
     "Instant", "", 30, {}, "you roll dice, and your deck has 0 cards"),
    ("30 dice", "Whenever you roll one or more dice, draw a card.",
     "Instant", "Roll a d20.", 30, {"draws": 1}, ""),
    ("its own coins",
     "At the beginning of combat on your turn, flip a coin.\n"
     "Whenever a player wins a coin flip, draw a card.",
     "Instant", "", 1, {"draws": 1}, "depends on luck"),
    ("a guess", "Whenever this creature attacks, draw a card.",
     "Instant", "", 1, {"draws": 1},
     "(a guess: what it really draws depends on combat)"),
]  # fmt: skip


def _fed_commanders() -> list[tuple[str, bool]]:
    """Checks a commander that draws from your cards is counted by them.

    Miles "Tails" Prower was a card every turn in a deck with 8 flying
    Vehicles: five cards by turn 8, where he draws one or two.
    """
    checks = []
    for (
        label,
        text,
        type_line,
        does,
        count,
        ability,
        said,
    ) in FED_COMMANDER_CASES:
        for given in (False, True):
            leader = support.made_up_card("Leader", FOX[0], 3, text)
            leaders = ["Leader"]
            if given:
                # The same from a Background, on a commander with no draw.
                leader["oracle_text"] = "Choose a Background"
                leaders.append("Past")
            cards = {
                "Leader": leader,
                "Past": support.made_up_card(
                    "Past",
                    "Legendary Enchantment \u2014 Background",
                    2,
                    f'Commander creatures you own have "{text}"',
                ),
                "Other": support.made_up_card("Other", type_line, 3, does),
                "Plains": support.made_up_card(
                    "Plains", "Basic Land \u2014 Plains", 0, "({T}: Add {W}.)"
                ),
            }
            for card in cards.values():
                card["color_identity"] = []
                card["keywords"] = ["Flying"] if does == "Flying" else []
            rest = 100 - len(leaders) - count
            parsed = deckfile.parse(
                "".join(f"1 {name}\n" for name in leaders)
                + f"{count} Other\n{rest} Plains\n"
            )
            _, deck = classify.build(parsed, cards, leaders)
            got = deck["commander_ability"]
            if given and "\n" not in text:
                own = got.get("together", {})
            elif not given:
                own = got
            else:
                continue
            notes = "; ".join(deck["commander_ability_notes"])
            # Tovolar's plan rested on a guess, and didn't say so.
            warned = bool(deck.get("commander_missed"))
            checks.append(
                (
                    f"{label}{' from a Background' * given}: {own}, {notes}, "
                    f"warned: {warned}",
                    own == ability
                    and said in notes
                    and warned == ("a guess" in notes),
                )
            )
    return checks


def check_unfed_engines() -> int:
    """Checks a card that draws for each Vehicle needs a deck of Vehicles.

    Sonic the Hedgehog's deck counted Miles "Tails" Prower as a card every
    turn, with one Vehicle to draw from. One that draws in combat, say, stays
    a draw engine, and the report has to say that's a guess.
    """
    checks = []
    for text, wanted in GUESS_CASES:
        got = draw_needs.unseen(
            support.made_up_card("Engine, Prince of Tests", FOX[0], 3, text)
        )
        checks.append((f"{text[:60]}: depends on {got!r}", got == wanted))
    for type_line, text, wanted in COUNT_CASES:
        cards = {"Counter": support.made_up_card("Counter", type_line, 3, text)}
        specs: list[tuple[dict[str, str], str]] = [
            ({}, wanted),
            ({"counter": "draw3"}, ""),
        ]
        for fix, says in specs:
            entries, _ = classify.build(
                deckfile.parse("1 Counter\n"), cards, [], fix
            )
            got = entries[0].get("waits_on", "")
            checks.append(
                (f"{text[:60]}, {fix}: depends on {got!r}", got == says)
            )
    for need, colors, wanted_times in (
        ("multicolored", ["U", "W"], 1),
        ("multicolored", ["U"], 0),
        ("blue", ["U", "W"], 1),
        ("blue", ["W"], 0),
        ("colorless", [], 1),
    ):
        spell = support.made_up_card("Other", "Instant", 3, "")
        spell["colors"] = colors
        times = draw_needs.feeds(
            spell, draw_needs.Need(f"you cast a {need} spell", "cast", need)
        )
        checks.append((f"{need} {colors}: {times}", times == wanted_times))
    for (
        label,
        text,
        type_line,
        does,
        count,
        leader,
        spec,
        wanted,
    ) in UNFED_CASES:
        cards = {
            name: support.made_up_card(name, line, 3, words)
            for name, line, words in (
                ("Engine", FOX[0], text),
                ("Other", type_line, does),
                ("Plains", "Basic Land \u2014 Plains", "({T}: Add {W}.)"),
                ("Leader", *leader),
            )
        }
        for card in cards.values():
            card["color_identity"] = []
        cards["Other"]["keywords"] = ["Flying"] if does == "Flying" else []
        parsed = deckfile.parse(
            f"1 Leader\n1 Engine\n{count} Other\n{98 - count} Plains\n"
        )
        entries, deck = classify.build(
            parsed, cards, ["Leader"], {"engine": spec} if spec else None
        )
        engine = next(entry for entry in entries if entry["name"] == "Engine")
        checks.append(
            (
                f"{label}: {engine['kind']}, {engine['why']}",
                (engine["kind"], deck["engine"])
                == (wanted, int(wanted == "engine")),
            )
        )
    checks += _fed_commanders() + _fed_by_anyone() + _one_monarch()
    return support.tally("unfed engines", checks)


def _one_monarch() -> list[tuple[str, bool]]:
    """Checks a deck full of monarch cards draws one card a turn from them.

    There's one monarch: 23 cards that make you the monarch were 23 draw
    engines, and the hand never ran out.
    """
    crown = "When this creature enters, you become the monarch."
    more = f"{crown}\nWhenever this creature attacks, draw a card."
    checks = []
    for label, text, leads, count, wanted in (
        ("a few monarch cards all count", crown, "", 3, 3),
        ("many count as enough to see one", crown, "", 20, 5),
        ("none more with a monarch commander", crown, crown, 20, 0),
        ("one that draws otherwise too still does", more, "", 20, 20),
    ):
        cards = {
            f"Crown {number}": support.made_up_card(
                f"Crown {number}", FOX[0], 3 + number % 3, text
            )
            for number in range(count)
        }
        listed = "".join(f"1 {name}\n" for name in cards)
        cards["Leader"] = support.made_up_card("Leader", FOX[0], 3, leads)
        cards["Plains"] = support.made_up_card(
            "Plains", "Basic Land \u2014 Plains", 0, "({T}: Add {W}.)"
        )
        for card in cards.values():
            card["color_identity"] = []
        parsed = deckfile.parse(f"1 Leader\n{listed}{99 - count} Plains\n")
        entries, deck = classify.build(parsed, cards, ["Leader"])
        kept = [each["mv"] for each in entries if each["kind"] == "engine"]
        others = [each["mv"] for each in entries if each["kind"] == "spell"]
        checks.append(
            (
                f"{label}: {deck['engine']} of {count}",
                deck["engine"] == wanted
                and (not kept or not others or max(kept) <= min(others)),
            )
        )
    return checks


def _fed_by_anyone() -> list[tuple[str, bool]]:
    """Checks a card that draws from anyone's spells is held to your deck's.

    Niv-Mizzet, Parun stays a draw engine with few instants and sorceries,
    since your opponents cast them too, but the report says it's a guess.
    """
    text = "Whenever a player casts an instant or sorcery spell, draw a card."
    checks = []
    for count, sure in ((1, False), (12, False), (30, True)):
        cards = {
            name: support.made_up_card(name, type_line, 3, words)
            for name, type_line, words in (
                ("Niv", FOX[0], text),
                ("Engine", "Enchantment", text),
                ("Other", "Instant", ""),
                ("Plains", "Basic Land \u2014 Plains", "({T}: Add {W}.)"),
            )
        }
        for card in cards.values():
            card["color_identity"] = []
        parsed = deckfile.parse(
            f"1 Niv\n1 Engine\n{count} Other\n{98 - count} Plains\n"
        )
        entries, deck = classify.build(parsed, cards, ["Niv"])
        engine = next(entry for entry in entries if entry["name"] == "Engine")
        waits_on = engine.get("waits_on", "")
        ability = deck["commander_ability"]
        enough = count * draw_needs.CARDS_PER_FEEDER >= 100
        checks += [
            (
                f"{count} instants for anyone's: {engine['kind']}, {waits_on}",
                (engine["kind"], waits_on)
                == ("engine", "" if enough else draw_needs.OPPONENTS),
            ),
            (
                f"{count} instants for a commander: {ability}",
                ability == {"draws": 1}
                and bool(deck.get("commander_missed")) != sure,
            ),
        ]
    return checks


# Lands whose colored mana casts only some spells: (what the case is, the
# land's text, another card's type line, how many of the deck's 50 cards with
# a color are that card, an override, the colors the land counts as making).
HANGAR = (
    "{T}: Add {C}.\n{T}: Add one mana of any color. Spend this mana only to "
    "cast a Pilot or Vehicle spell."
)
COURTYARD = (
    "As this land enters, choose a creature type.\n{T}: Add {C}.\n{T}: Add "
    "one mana of any color. Spend this mana only to cast a creature spell of "
    "the chosen type or activate an ability of a creature source of the "
    "chosen type."
)
VILLAGE = (
    "{T}: Add {C}.\n{T}: Add {U}. Spend this mana only to cast a creature "
    "spell."
)
KICKED = (
    "{T}: Add {C}.\n{T}: Add one mana of any color. Spend this mana only to "
    "cast kicked spells."
)
ANY_COLOR = "{1}, {T}: Add one mana of any color.\n"
LIMITED_CASES = [
    ("few Vehicles", HANGAR, SHIP, 13, "", ""),
    ("not quite half", HANGAR, SHIP, 24, "", ""),
    ("half are Vehicles", HANGAR, SHIP, 25, "", "WUBRG"),
    ("overridden", HANGAR, SHIP, 13, "land", "WUBRG"),
    ("another way to make it", ANY_COLOR + HANGAR, SHIP, 13, "", "WUBRG"),
    ("many of a creature type", COURTYARD, FOX[0], 30, "", "WUBRG"),
    ("few of a creature type", COURTYARD, FOX[0], 20, "", ""),
    ("no creatures", COURTYARD, SHIP, 30, "", ""),
    ("one color, few creatures", VILLAGE, FOX[0], 10, "", ""),
    ("one color, many creatures", VILLAGE, FOX[0], 40, "", "U"),
    ("not a type of card", KICKED, SHIP, 1, "", "WUBRG"),
]


# A land and a creature that make more mana next to two more: (the other cards
# in the deck, by name and type, and whether they make it).
TOWER = (
    "{T}: Add {C}. If you control an Urza's Mine and an Urza's Power-Plant, "
    "add {C}{C}{C} instead."
)
TOWER_WORKER = (
    "{T}: Add {C}. If you control creatures named Mine Worker and Power Plant "
    "Worker, add {C}{C}{C} instead."
)
MINE = ("Urza's Mine", "Land \u2014 Urza's Mine")
PLANT = ("Urza's Power Plant", "Land \u2014 Urza's Power-Plant")
WORKERS = [(f"{name} Worker", "Creature") for name in ("Mine", "Power Plant")]
REACH_CASES = [
    ("Land", TOWER, [], False),
    ("Land", TOWER, [MINE], False),
    ("Land", TOWER, [MINE, PLANT], True),
    ("Artifact Creature", TOWER_WORKER, WORKERS[:1], False),
    ("Artifact Creature", TOWER_WORKER, WORKERS, True),
    # What the sims can't tell stays: any land might be out.
    ("Land", "{T}: Add {C}.\n{T}: Add {C}{C}. Activate only if you control "
     "five or more lands.", [], True),
]  # fmt: skip


def _mana_within_reach() -> list[tuple[str, bool]]:
    """Checks a card isn't called better for mana its deck can't make.

    Urza's Tower was listed as making a deck without the other two faster.
    """
    checks = []
    for type_line, text, others, reached in REACH_CASES:
        cards = {
            name: support.made_up_card(name, line, 3, words)
            for name, line, words in (
                ("Tower", type_line, text),
                *((name, line, "") for name, line in others),
            )
        }
        entries, _ = classify.build(
            deckfile.parse("".join(f"1 {name}\n" for name in cards)), cards, []
        )
        note = entries[0]["not_modeled"]
        faster = bool(note) and not entries[0]["too_cheap"]
        checks.append(
            (
                f"{type_line} with {[name for name, _ in others]}: {note!r}",
                faster == reached,
            )
        )
    return checks


# Lands that find others, in a black and red deck: (name, its text, the other
# lands by type, the colors it makes there).
MESA = (
    "{T}, Pay 1 life, Sacrifice this land: Search your library for a Mountain "
    "or Plains card, put it onto the battlefield, then shuffle."
)
WILDS = (
    "{T}, Sacrifice this land: Search your library for a basic land card, put "
    "it onto the battlefield tapped, then shuffle."
)
DUAL = "Land \u2014 Swamp Mountain"
FETCH_CASES = [
    ("a dual's other color", MESA, [DUAL], "BR"),
    ("only what it names", MESA, ["Basic Land \u2014 Swamp"], ""),
    ("basics only", WILDS, [DUAL, "Basic Land \u2014 Mountain"], "R"),
    ("no land on a spell's back", MESA, ["Sorcery"], ""),
]
CAVERNS = (
    "{T}: Add {C}. If Caverns has a luck counter on it, instead add one mana "
    "of any color."
)


def _found_colors() -> list[tuple[str, bool]]:
    """Checks a land that fetches makes the colors of what it can find.

    Shadow the Hedgehog's Arid Mesa counted as red only, next to a Badlands,
    and his Gemstone Caverns as every color, which takes a counter it seldom
    has.
    """
    checks = []
    for label, text, others, wanted in FETCH_CASES:
        cards = {
            name: support.made_up_card(name, line, 0, words)
            for name, line, words in (
                ("Fetch", "Land", text),
                *((f"Other {n}", line, "") for n, line in enumerate(others)),
            )
        }
        entries, _ = classify.build(
            deckfile.parse("".join(f"1 {name}\n" for name in cards)), cards, []
        )
        made = entries[0]["makes"]
        checks.append((f"{label}: {made!r}", made == wanted))
    caverns = support.made_up_card("Caverns", "Land", 0, CAVERNS)
    caverns["produced_mana"] = list("WUBRGC")
    made = land_cards.land_colors(caverns)
    return [*checks, (f"no color only a counter gives: {made!r}", not made)]


def check_limited_colors() -> int:
    """Checks a land's colors count only if most of the deck can use them.

    Tails' Mech Hangar counted as making both his colors for all 50 of his
    cards with a color. It makes them for 13, his Pilots and Vehicles.
    """
    checks = []
    for label, text, type_line, count, spec, wanted in LIMITED_CASES:
        cards = {
            name: support.made_up_card(name, line, 2, words)
            for name, line, words in (
                ("Hangar", "Land", text),
                ("Some", type_line, ""),
                ("Others", "Instant", ""),
                # It costs no colored mana, so it isn't one of the 50.
                ("Colorless", "Artifact", ""),
            )
        }
        cards["Hangar"]["produced_mana"] = (
            ["C", "U"] if text == VILLAGE else list("WUBRGC")
        )
        for name in ("Some", "Others"):
            cards[name]["mana_cost"] = "{1}{U}"
        parsed = deckfile.parse(
            f"1 Hangar\n{count} Some\n{50 - count} Others\n40 Colorless\n"
        )
        entries, _ = classify.build(
            parsed, cards, [], {"hangar": spec} if spec else None
        )
        land = next(entry for entry in entries if entry["name"] == "Hangar")
        says = "of your 50 cards with a color (not counted)" in land["why"]
        checks.append(
            (
                f"{label}: makes {land['makes']!r}, {land['why']}",
                land["makes"] == wanted and says == (not wanted),
            )
        )
    return support.tally(
        "limited colors", checks + _mana_within_reach() + _found_colors()
    )


# Made-up cards and what analyze.py --explain must say about each:
# (name, type line, mana value, rules text, colors it makes, lines it must
# have, each the start of a line once stripped).
EXPLAIN_CASES = [
    (
        "Draw Two",
        "Instant",
        2,
        "Draw two cards.",
        [],
        ["Sorted as: draw2", "What the sims don't play: nothing"],
    ),
    # What was set aside for a later stage is shown.
    (
        "Late Rock",
        "Artifact",
        2,
        "Start your engines!\nMax speed \u2014 {T}: Add {R}{R}.",
        ["R"],
        [
            "Left out, as it comes only at max speed: {T}: Add {R}{R}.",
            "Sorted as: spell",
        ],
    ),
    # A one-shot draw in combat isn't counted, and --explain points at it.
    (
        "Combat Insight",
        "Instant",
        3,
        "Whenever target creature deals combat damage to a player this turn, "
        "draw that many cards.",
        [],
        ["Sorted as: spell", "Its text mentions card draw"],
    ),
    # One your opponents feed too, whatever deck it's in.
    (
        "Niv",
        "Creature \u2014 Dragon",
        3,
        "Whenever a player casts an instant or sorcery spell, draw a card.",
        [],
        [
            "Sorted as: engine",
            "It draws when a player casts an instant or sorcery spell: a "
            "guess, since your opponents can do that too, in a deck where "
            "fewer than 1 card in 10 does that",
        ],
    ),
    # A draw engine in the right deck only.
    (
        "Tails",
        "Creature \u2014 Fox",
        3,
        VEHICLE_DRAW,
        [],
        [
            "Sorted as: engine",
            "It draws when a Vehicle you control enters: spell in a deck "
            "where fewer than 1 card in 10 does that",
            "What the sims don't play: nothing",
        ],
    ),
    (
        "Coastal Raider",
        "Creature \u2014 Human Pirate",
        3,
        "Whenever this creature deals combat damage to a player, draw a card.",
        [],
        ["Sorted as: engine", "What it draws depends on combat"],
    ),
    (
        "Slow Grove",
        "Land",
        0,
        "This land enters tapped.\n{T}: Add {G}.",
        ["G"],
        ["Sorted as: land tapped", "Colors it makes: G"],
    ),
    (
        "Hangar",
        "Land",
        0,
        HANGAR,
        ["C", "U"],
        [
            "Colors it makes: U",
            "Only to cast a Pilot or Vehicle spell: if that's fewer than half "
            "of a deck's cards with a color, it counts as colorless only",
        ],
    ),
    (
        "Lone Partner",
        "Legendary Creature \u2014 Elf",
        3,
        "Partner\nAt the beginning of your upkeep, draw a card.",
        [],
        ["As a commander:", "pairs with: partner", "ability the sims play:"],
    ),
]


# How a card's kind and note look next to Scryfall's tags: (case, its kind,
# whether it has no note, its tags, whether that looks wrong).
MISREAD_CASES: list[tuple[str, str, bool, set[str], bool]] = [
    ("ramp with no note", "spell", True, {"ramp"}, True),
    ("ramp with a note", "spell", False, {"ramp"}, False),
    ("draw nobody tagged", "draw2", True, set(), True),
    ("draw", "draw2", True, {"card-advantage"}, False),
    ("one draw counted every turn", "engine", True, {"card-advantage"}, True),
    (
        "draw every turn",
        "engine",
        True,
        {"card-advantage", "repeatable-draw"},
        False,
    ),
    ("ramp nobody tagged", "rock", True, set(), True),
    ("a plain spell", "spell", True, set(), False),
]


def check_explain() -> int:
    """Checks what --explain says about made-up cards."""
    results = support.Results("explain")
    for name, type_line, mana_value, text, colors, wanted in EXPLAIN_CASES:
        card = support.made_up_card(name, type_line, mana_value, text)
        card["produced_mana"] = colors
        lines = [line.strip() for line in explain.card_lines(card)]
        missing = [
            want
            for want in wanted
            if not any(line.startswith(want) for line in lines)
        ]
        if missing:
            results.fail(f"{name!r}: no line starting {missing}")
    # Bloomvine Regent's Omen was called "its Adventure spell".
    for layout, type_line, called in (
        ("adventure", "Sorcery \u2014 Omen", "Omen"),
        ("adventure", "Sorcery \u2014 Adventure", "Adventure"),
        ("prepare", "Sorcery", "prepared"),
    ):
        halves = [
            support.made_up_card(
                "Regent", "Creature", 5, "This creature enters prepared."
            ),
            support.made_up_card("Claim", type_line, 3, "Draw two cards."),
        ]
        whole = support.made_up_card("Regent // Claim", "Creature", 5, "")
        why = cardsort.classify_card(
            whole | {"layout": layout, "faces": halves}
        )["why"]
        if not why.startswith(f"its {called} spell: "):
            results.fail(f"a {called} spell: sorted as {why!r}")
    _check_prepared(results)
    return results.finish(len(EXPLAIN_CASES) + 5)


def _check_prepared(results: support.Results) -> None:
    """Checks the note for a creature whose spell draws once it's prepared.

    Tam, Observant Sequencer // Deep Sight had none.
    """
    for spell, expected in (
        (
            "You draw a card and gain 1 life.",
            "draws cards, but only once it's prepared, which the sims don't "
            "play, played as a plain spell",
        ),
        ("Destroy target creature.", ""),
    ):
        halves = [
            support.made_up_card(
                "Tam",
                "Creature",
                4,
                "Whenever a land you control enters, Tam becomes prepared.",
            ),
            support.made_up_card("Sight", "Sorcery", 2, spell),
        ]
        whole = support.made_up_card("Tam // Sight", "Creature", 4, "")
        card = whole | {"layout": "prepare", "faces": halves}
        kind = cardsort.classify_card(card)["kind"]
        got = notes.not_modeled(card, kind).text
        if (kind, got) != ("spell", expected):
            results.fail(f"prepared for {spell!r}: {kind}, note {got!r}")


def check_misreads() -> int:
    """Checks each popular card that looks misread has a reason it's right.

    So a rule that stops matching one says so here, and not in a deck's
    report. Goes by the cards' own text: Scryfall's tags aren't saved.
    """
    listed = misreads.read_list()
    popular = support.read_json(support.POPULAR)
    results = support.Results("misreads")
    for name, looks in misreads.find(popular).items():
        if not listed.get(name, ("", ""))[1]:
            results.fail(
                f"{name}: a plain spell with no note, but it {looks}. Fix the "
                "rule, or say in misreads.tsv why it's right"
            )
    for case, kind, silent, tags, expected in MISREAD_CASES:
        found = misreads.against_tags(kind, silent, tags)
        if bool(found) != expected:
            results.fail(f"{case}: {found}")
    return results.finish(len(popular) + len(MISREAD_CASES))


# Made-up cards with a keyword or token no set has, the same words on two cards:
# (its keywords, its text, whether new_keywords.untaught should name it).
KEYWORD_CASES = [
    (["Overbook"], "Overbook (Draw a card, then draw a card.)", "overbook"),
    # It's the last thing named that a reminder explains.
    (
        ["Landfall", "Overbook"],
        "Landfall \u2014 Whenever a land you control enters, overbook. (Draw "
        "two cards.)",
        "overbook",
    ),
    (
        [],
        "Create X Library Card tokens. (They're artifacts with "
        '"{T}, Sacrifice this token: Draw a card.")',
        "library card token",
    ),
    (["Overbook"], "Overbook (You may cast this for {1}.)", "overbook"),
    # Nothing the sims count, a keyword they know, and nothing explained.
    (["Overbook"], "Overbook (It can't be blocked.)", ""),
    (["Investigate"], "Investigate. (Create a Clue token. Draw.)", ""),
    (["Overbook"], "Overbook\nDraw a card.", ""),
    ([], "Create a Human token. (It's a creature.)", ""),
]


def check_keywords() -> int:
    """Checks the test cards' keywords are in keywords.py, with a reason."""
    results = support.Results("keywords")
    cards = [
        card
        for path in (support.CARDS, support.POPULAR, support.COVERAGE)
        for card in support.read_json(path).values()
    ]
    for name, what in new_keywords.untaught(cards).items():
        results.fail(f"{name} isn't in keywords.py: {what}")
    for has, text, wanted in KEYWORD_CASES:
        pair = [
            support.made_up_card(name, "Sorcery", 2, text) | {"keywords": has}
            for name in ("One", "Other")
        ]
        found = list(new_keywords.untaught(pair))
        if found != [wanted] * bool(wanted):
            results.fail(f"{text!r}: found {found}, not {wanted!r}")
        if new_keywords.untaught(pair[:1]):
            results.fail(f"{text!r}: found on one card alone")
    sorter = {
        module.__name__.split(".")[-1]: module for module in classify.SORTER
    }
    for keyword in keywords.KEYWORDS:
        does = keyword.does
        read_as = does is keywords.Does.READ_AS
        explained = does in (keywords.Does.OWN_RULE, keywords.Does.NOTHING)
        if bool(keyword.pattern and keyword.meaning) != read_as:
            results.fail(f"{keyword.name}: only READ_AS has a pattern")
        if bool(keyword.why) != explained:
            results.fail(f"{keyword.name}: why is for OWN_RULE and NOTHING")
        if does is keywords.Does.OWN_RULE:
            module, _, rule = keyword.why.partition(".")
            if not hasattr(sorter.get(module), rule):
                results.fail(f"{keyword.name}: there's no {keyword.why}")
    if len({keyword.name for keyword in keywords.KEYWORDS}) != len(
        keywords.KEYWORDS
    ):
        results.fail("a keyword is in KEYWORDS twice")
    return results.finish(len(KEYWORD_CASES) + len(keywords.KEYWORDS) + 1)


def check_second_prices() -> int:
    """Checks that keywords.py has each second price the cards explain."""
    results = support.Results("second-prices")
    second_prices = keywords.named(keywords.Does.SECOND_PRICE)
    cards = support.read_json(support.POPULAR) | support.read_json(
        support.COVERAGE
    )
    for name, card in cards.items():
        text = cardtext.front_face(card)["oracle_text"]
        named = discounts.SECOND_PRICE.search(text)
        if named and named[1].lower() not in second_prices:
            results.fail(
                f"{name}: {named[1]} isn't a SECOND_PRICE in keywords.py"
            )
    # Greater Gargadon costs 10, or {R}. Its reminder text doesn't name the
    # price, and with no mana cost Suspend would be the only one.
    gargadon = support.made_up_card(
        "Gargadon", "Creature — Beast", 10, "Suspend 10—{R}"
    ) | {"mana_cost": "{9}{R}"}
    said = notes.not_modeled(gargadon, "spell").does
    if not said.startswith("can be cast for 1 mana (suspend)"):
        results.fail(f"a 10-mana card with Suspend for {{R}}: {said!r}")
    return results.finish(len(cards) + 1)


def check_pinned_check() -> int:
    """Checks every_card.py's weekly rewording check on made-up cards.

    A card reworded the same way passes, one whose new wording sorts
    differently fails, and so does a pinned card that's gone.

    Returns:
        1 if the check got any of them wrong, else 0.
    """
    land = support.made_up_card(
        "Grove", "Land", 0, "This land enters tapped.\n{T}: Add {G}."
    )
    land["produced_mana"] = ["G"]
    value = support.made_up_card(
        "Scout",
        "Creature \u2014 Elf",
        3,
        "When this creature enters the battlefield, draw a card.",
    )
    gone = support.made_up_card("Old Name", "Instant", 1, "Draw a card.")
    fresh = {
        "Grove": dict(land, oracle_text="{T}: Add {G}."),
        "Scout": dict(
            value, oracle_text="When this creature enters, draw a card."
        ),
    }
    pinned = {
        name: every_card.pinned_copy(card)
        for name, card in (
            ("Grove", land),
            ("Scout", value),
            ("Old Name", gone),
        )
    }
    saved_pinned = every_card.PINNED
    summary = os.environ.pop("GITHUB_STEP_SUMMARY", None)
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "pinned.json")
        with open(path, "w", encoding="utf-8") as saved:
            json.dump(pinned, saved)
        every_card.PINNED = (path,)
        try:
            with contextlib.redirect_stdout(out):
                failed = every_card.pinned_check(
                    {
                        name: every_card.pinned_copy(card)
                        for name, card in fresh.items()
                    }
                )
        finally:
            every_card.PINNED = saved_pinned
            if summary is not None:
                os.environ["GITHUB_STEP_SUMMARY"] = summary
    report = out.getvalue()
    expected = [
        "Grove (pinned.json): land tapped G -> land G",
        "Not in the download",
        "Old Name (pinned.json)",
        "sorted the same (1)",
        "Scout (pinned.json)",
        "1 sorted differently, 1 reworded the same way, 1 gone",
    ]
    missing = [part for part in expected if part not in report]
    if failed != 1 or missing:
        print(f"FAIL pinned check: exit {failed}, missing {missing}")
        print(report)
        return 1
    print("pinned check: a rewording, a move and a gone card all caught")
    return 0


def check_judgments() -> int:
    """Checks the cards sorted a certain way on purpose (judgments.tsv).

    A card that sorts differently fails with the reason it was decided, so
    a rule fix can't quietly undo a judgment call.

    Returns:
        How many failed.
    """
    cards: dict[str, scryfall.Card] = {}
    for path in every_card.PINNED:
        cards.update(support.read_json(path))
    judgments = support.read_judgments()
    results = support.Results("judgments")
    for fields in judgments:
        if len(fields) != 4:
            results.fail(f"not 4 tab-separated columns: {fields}")
            continue
        name, decided, note, why = fields
        if name not in cards:
            results.fail(
                f"{name!r}: no card data; run python "
                "tests/every_card.py --save-judged"
            )
            continue
        row = card_rows.card_row(cards[name])
        got_note = row.split("\t")[1]
        wrong = []
        if card_rows.short(row) != decided:
            wrong.append(f"sorts as {card_rows.short(row)}, not {decided}")
        if note == "none" and got_note:
            wrong.append(f"has a note ({got_note})")
        elif note not in ("", "none") and not got_note.startswith(note):
            wrong.append(f"note is {got_note or 'none'!r}, not {note!r}...")
        if wrong:
            results.fail(
                f"{name!r}: {'; '.join(wrong)}. Decided on purpose: {why}"
            )
    return results.finish(len(judgments), "sorted as decided")
