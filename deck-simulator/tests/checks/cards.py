"""Checks sorting single cards: made-up ones, their names and overrides."""

from unittest import mock

from modules import (
    card_changes,
    cardsort,
    cardtext,
    classify,
    deckbuilding,
    deckfile,
    decklist,
    legality,
    stages,
)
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
    # A card ahead, in words of their own: a hand for one a card bigger, each
    # turn (Chandra, Flamecaller) or once (Celes, Rune Knight).
    (
        "Flamecaller",
        "Legendary Planeswalker \u2014 Chandra",
        6,
        "0: Discard all the cards in your hand, then draw that many cards "
        "plus one.",
        "engine",
    ),
    (
        "Rune Knight",
        "Creature \u2014 Human Knight",
        4,
        "When this creature enters, discard any number of cards, then draw "
        "that many cards plus one.",
        "value",
    ),
    # The sims cast it in your main phase (Careful Consideration).
    (
        "Consideration",
        "Instant",
        4,
        "Target player draws four cards, then discards three cards. If you "
        "cast this spell during your main phase, instead that player draws "
        "four cards, then discards two cards.",
        "draw2",
    ),
    # April draws two for her power each time; Merfolk Looter is no better off.
    (
        "April",
        "Creature \u2014 Human",
        3,
        "Whenever April deals combat damage to a player, draw that many "
        "cards, then discard a card.",
        "engine",
    ),
    (
        "Broker",
        "Creature \u2014 Cephalid",
        4,
        "{T}: Target player draws two cards, then discards two cards.",
        "spell",
    ),
    # Every card they look at is yours: in play, plotted or in your hand.
    (
        "Ultimatum",
        "Sorcery",
        7,
        "Look at the top five cards of your library. Put any number of "
        "permanent cards from among them onto the battlefield and the rest "
        "into your hand. Exile Ultimatum.",
        "draw3",
    ),
    (
        "Own Luck",
        "Sorcery",
        5,
        "Look at the top three cards of your library. You may exile a nonland "
        "card from among them. If you do, it becomes plotted. Put the rest "
        "into your hand.",
        "draw3",
    ),
    # The cards it sets aside come to your hand one at a time.
    (
        "Mourning Wall",
        "Creature \u2014 Wall",
        2,
        "Defender\nWhen this creature enters, exile a card from the top of "
        "your library face down for each opponent you have.\nCoven \u2014 At "
        "the beginning of your end step, if you control three or more "
        "creatures with different powers, put a card exiled with this creature "
        "into its owner's hand.",
        "engine",
    ),
    # Florian's best of a few, each turn.
    (
        "Florian",
        "Creature \u2014 Vampire",
        3,
        "At the beginning of each of your postcombat main phases, look at the "
        "top X cards of your library, where X is the total amount of life "
        "your opponents lost this turn. Exile one of those cards and put the "
        "rest on the bottom of your library in a random order. You may play "
        "the exiled card this turn.",
        "engine",
    ),
    # You're one of a player's opponents (Heartwood Storyteller).
    (
        "Storyteller",
        "Creature \u2014 Treefolk",
        3,
        "Whenever a player casts a noncreature spell, each of that player's "
        "opponents may draw a card.",
        "engine",
    ),
    # A Clue each turn, picked from a list.
    (
        "Transmutation Font",
        "Artifact",
        5,
        "{T}: Create your choice of a Blood token, a Clue token, or a Food "
        "token.",
        "engine",
    ),
    # Mana you have only once it has died (Old-Growth Troll), or only between
    # your turns (Hydro-Man, Fluid Felon).
    (
        "Old-Growth Troll",
        "Creature \u2014 Troll Warrior",
        3,
        "Trample\nWhen this creature dies, if it was a creature, return it to "
        "the battlefield. It's an Aura enchantment with enchant Forest you "
        "control and \"Enchanted Forest has '{T}: Add {G}{G}.'\"",
        "spell",
    ),
    (
        "Hydro-Man",
        "Creature \u2014 Elemental Villain",
        2,
        "At the beginning of your end step, untap this creature. Until your "
        'next turn, he becomes a land and gains "{T}: Add {U}."',
        "spell",
    ),
    (
        "Lavinia",
        "Creature \u2014 Human Wizard",
        3,
        "{T}: Add {C}{C}. Activate only during an opponent's turn.",
        "spell",
    ),
    # Everyone may play the card they exile, you too (Rocco, Street Chef). Not
    # if you can't play your hand meanwhile (Memory Vessel).
    (
        "Rocco",
        "Creature \u2014 Human Rogue Chef",
        3,
        "At the beginning of your end step, each player exiles the top card of "
        "their library. Until your next end step, each player may play the "
        "card they exiled this way.",
        "engine",
    ),
    (
        "Memory Vessel",
        "Artifact",
        5,
        "{T}, Exile this artifact: Each player exiles the top seven cards of "
        "their library. Until your next turn, players may play cards they "
        "exiled this way, and they can't play cards from their hand. Activate "
        "only as a sorcery.",
        "spell",
    ),
    # Digging until you reveal a land is as sure as a search for one.
    (
        "Clifftop Lookout",
        "Creature \u2014 Frog Scout",
        3,
        "When this creature enters, reveal cards from the top of your library "
        "until you reveal a land card. Put that card onto the battlefield "
        "tapped and the rest on the bottom of your library in a random order.",
        "growth",
    ),
    (
        "Voyager",
        "Legendary Artifact \u2014 Spacecraft",
        4,
        "When Voyager enters, reveal cards from the top of your library until "
        "you reveal two land cards. Put those land cards onto the battlefield "
        "tapped and the rest on the bottom of your library in a random order.",
        "cultivate",
    ),
    # Not when each attack does.
    (
        "The Regalia",
        "Legendary Artifact \u2014 Vehicle",
        4,
        "Whenever The Regalia attacks, reveal cards from the top of your "
        "library until you reveal a land card. Put that card onto the "
        "battlefield tapped and the rest on the bottom of your library in a "
        "random order.",
        "spell",
    ),
    # However a card says it arrives, the land it finds then is one.
    (
        "Moldering Gym",
        "Enchantment \u2014 Room",
        3,
        "When you unlock this door, search your library for a basic land card, "
        "put it onto the battlefield tapped, then shuffle.",
        "growth",
    ),
    (
        "Scouting Hawk",
        "Creature \u2014 Bird",
        3,
        "Keen Sight \u2014 When this creature enters, if an opponent controls "
        "more lands than you, search your library for a basic Plains card, put "
        "it onto the battlefield tapped, then shuffle.",
        "growth",
    ),
    (
        "Lumbering Worldwagon",
        "Artifact \u2014 Vehicle",
        3,
        "Whenever this Vehicle enters or attacks, you may search your library "
        "for a basic land card, put it onto the battlefield tapped, then "
        "shuffle.",
        "growth",
    ),
    # A card either way, into play or into your hand, is a draw.
    (
        "Songbirds' Blessing",
        "Enchantment \u2014 Aura",
        4,
        "Enchant creature\nWhenever enchanted creature attacks, reveal cards "
        "from the top of your library until you reveal an Aura card. You may "
        "put that card onto the battlefield. If you don't, put it into your "
        "hand. Put the rest on the bottom of your library in a random order.",
        "engine",
    ),
    (
        "Planar Genesis",
        "Instant",
        2,
        "Look at the top four cards of your library. You may put a land card "
        "from among them onto the battlefield tapped. If you don't, put a card "
        "from among them into your hand. Put the rest on the bottom of your "
        "library in a random order.",
        "cantrip",
    ),
    # As many cards gone as you draw is no card draw, however it's said.
    (
        "Hordewing Skaab",
        "Creature \u2014 Zombie Horror",
        5,
        "Whenever one or more Zombies you control deal combat damage to one or "
        "more of your opponents, you may draw cards equal to the number of "
        "opponents dealt damage this way. If you do, discard that many cards.",
        "spell",
    ),
    (
        "Whirlpool Rider",
        "Creature \u2014 Merfolk",
        2,
        "When this creature enters, shuffle the cards from your hand into your "
        "library, then draw that many cards.",
        "spell",
    ),
    (
        "Arcane Artisan",
        "Creature \u2014 Human Wizard",
        3,
        "{2}{U}, {T}: Target player draws a card, then exiles a card from "
        "their hand. If a creature card is exiled this way, that player "
        "creates a token that's a copy of that card.",
        "spell",
    ),
    # Mana you pay for first is only saved up. Not if the counters are free.
    (
        "Jeweled Amulet",
        "Artifact",
        0,
        "{1}, {T}: Put a charge counter on this artifact.\n{T}, Remove a "
        "charge counter from this artifact: Add one mana of any color.",
        "spell",
    ),
    (
        "Sphere of the Suns",
        "Artifact",
        2,
        "This artifact enters tapped and with three charge counters on it.\n"
        "{T}, Remove a charge counter from this artifact: Add one mana of any "
        "color.",
        "rock",
    ),
    # Mana for few of your cards isn't ramp, however it says so: Rosheen
    # Meanderer, Jasmine Boreal of the Seven, Karfell Harbinger. Mana for any
    # creature is.
    (
        "Rosheen",
        "Legendary Creature \u2014 Giant Shaman",
        4,
        "{T}: Add {C}{C}{C}{C}. Spend this mana only on costs that contain "
        "{X}.",
        "spell",
    ),
    (
        "Jasmine",
        "Legendary Creature \u2014 Human Druid",
        3,
        "{T}: Add {G}{W}. Spend this mana only to cast creature spells with no "
        "abilities.",
        "spell",
    ),
    (
        "Karfell Harbinger",
        "Creature \u2014 Zombie Wizard",
        2,
        "{T}: Add {U}. Spend this mana only to foretell a card from your hand "
        "or cast an instant or sorcery spell.",
        "spell",
    ),
    (
        "Somberwald Sage",
        "Creature \u2014 Human Druid",
        3,
        "{T}: Add three mana of any one color. Spend this mana only to cast "
        "creature spells.",
        "rock",
    ),
    # Gone as it enters, so it draws once, and it calls itself by a name of
    # three letters.
    (
        "Uro, Titan of Nature's Wrath",
        "Legendary Creature \u2014 Elder Giant",
        3,
        "When Uro enters, sacrifice it unless it escaped.\nWhenever Uro "
        "enters or attacks, you gain 3 life and draw a card, then you may put "
        "a land card from your hand onto the battlefield.\n"
        "Escape\u2014{G}{G}{U}{U}, Exile five other cards from your "
        "graveyard.",
        "value",
    ),
    # You may take one, and why wouldn't you.
    (
        "Choco",
        "Legendary Creature \u2014 Bird",
        4,
        "Whenever one or more Birds you control attack, look at that many "
        "cards from the top of your library. You may put one of them into your "
        "hand. Then put any number of land cards from among them onto the "
        "battlefield tapped and the rest into your graveyard.",
        "engine",
    ),
    # A creature's power in cards is more than the one you discard, unless you
    # discard as many.
    (
        "Tom, Bert, and William",
        "Legendary Creature \u2014 Troll",
        5,
        "{1}, Sacrifice another creature: Draw cards equal to the sacrificed "
        "creature's power, then discard a card.",
        "engine",
    ),
    (
        "Ancient Excavation",
        "Instant",
        4,
        "Draw cards equal to the number of cards in your hand, then discard a "
        "card for each card drawn this way.",
        "spell",
    ),
    # As many cards gone as you get, in words of their own.
    (
        "Fire Prophecy",
        "Instant",
        2,
        "Fire Prophecy deals 3 damage to target creature. You may put a card "
        "from your hand on the bottom of your library. If you do, draw a card.",
        "spell",
    ),
    (
        "Channeled Force",
        "Instant",
        4,
        "As an additional cost to cast this spell, discard X cards.\nTarget "
        "player draws X cards. Channeled Force deals X damage to up to one "
        "target creature or planeswalker.",
        "spell",
    ),
    (
        "Nantuko Cultivator",
        "Creature \u2014 Insect Druid",
        4,
        "When this creature enters, you may discard any number of land cards. "
        "Put that many +1/+1 counters on this creature and draw that many "
        "cards.",
        "spell",
    ),
    (
        "Sensei's Divining Top",
        "Artifact",
        1,
        "{1}: Look at the top three cards of your library, then put them back "
        "in any order.\n{T}: Draw a card, then put this artifact on top of its "
        "owner's library.",
        "spell",
    ),
    # One card ahead: too few for 3 mana or more, and a cantrip for 2.
    (
        "Brilliant Spectrum",
        "Sorcery",
        4,
        "Converge \u2014 Draw X cards, where X is the number of colors of mana "
        "spent to cast this spell. Then discard two cards.",
        "spell",
    ),
    (
        "Dream Cache",
        "Sorcery",
        3,
        "Draw three cards, then put two cards from your hand both on top of "
        "your library or both on the bottom of your library.",
        "spell",
    ),
    (
        "See Beyond",
        "Sorcery",
        2,
        "Draw two cards, then shuffle a card from your hand into your library.",
        "cantrip",
    ),
    # You can get out of that discard.
    (
        "Thirst for Knowledge",
        "Instant",
        3,
        "Draw three cards. Then discard two cards unless you discard an "
        "artifact card.",
        "draw3",
    ),
    # The cards you get if the rest of its text doesn't happen.
    (
        "Teachings of the Archaics",
        "Sorcery",
        3,
        "If an opponent has more cards in hand than you, draw two cards. Draw "
        "three cards instead if an opponent has at least four more cards in "
        "hand than you.",
        "draw2",
    ),
    (
        "Advice from the Fae",
        "Sorcery",
        3,
        "Look at the top five cards of your library. If you control more "
        "creatures than each other player, put two of those cards into your "
        "hand. Otherwise, put one of them into your hand. Then put the rest "
        "on the bottom of your library in any order.",
        "spell",
    ),
    (
        "Sphinx of Lost Truths",
        "Creature \u2014 Sphinx",
        5,
        "Kicker {1}{U}\nFlying\nWhen this creature enters, draw three cards. "
        "Then if it wasn't kicked, discard three cards.",
        "spell",
    ),
    # Mana for artifact spells only (Hydraulic Helper).
    (
        "Hydraulic Helper",
        "Artifact Creature \u2014 Robot",
        2,
        "Defender\n{T}: Add {U}. This mana can't be spent to cast a "
        "nonartifact spell.",
        "spell",
    ),
    # Lands you don't keep, or get in your hand unless a creature died.
    (
        "The Naked Time",
        "Enchantment \u2014 Saga",
        2,
        "I \u2014 Search your library for a basic Mountain card, put it onto "
        "the battlefield tapped, then shuffle.\nII \u2014 Scry 1.\n"
        "III \u2014 Sacrifice a land.",
        "spell",
    ),
    (
        "Caravan Vigil",
        "Sorcery",
        1,
        "Search your library for a basic land card, reveal it, put it into "
        "your hand, then shuffle.\nMorbid \u2014 You may put that card onto "
        "the battlefield instead of putting it into your hand if a creature "
        "died this turn.",
        "spell",
    ),
    # A planeswalker's last ability takes most of a game to reach.
    (
        "Huatli, Radiant Champion",
        "Legendary Planeswalker \u2014 Huatli",
        4,
        "+1: Put a loyalty counter on Huatli for each creature you control.\n"
        "\u22121: Target creature gets +X/+X until end of turn, where X is the "
        "number of creatures you control.\n\u22128: You get an emblem with "
        '"Whenever a creature you control enters, you may draw a card."',
        "spell",
    ),
    # The monarch, but only once it's in your graveyard (T'Chaka).
    (
        "T'Chaka, Venerable King",
        "Legendary Creature \u2014 Human Noble Hero",
        2,
        "{3}, Exile this card from your graveyard: You become the monarch. "
        "Activate only if you control your commander.",
        "spell",
    ),
    # Any card it mills, each turn (Ripples of Undeath), not only a land card.
    (
        "Ripples of Undeath",
        "Enchantment",
        2,
        "At the beginning of your first main phase, mill three cards. Then "
        "you may pay {1} and 3 life. If you do, put a card from among those "
        "cards into your hand.",
        "engine",
    ),
    (
        "Ripples of Mud",
        "Enchantment",
        2,
        "At the beginning of your first main phase, mill three cards. You may "
        "put a land card from among those cards into your hand.",
        "spell",
    ),
    # A mana ability counts if the card gets it too: Jaheira, Friend of the
    # Forest is no token, and Clement, the Worrywort is a Frog.
    (
        "Friend of Tokens",
        "Legendary Creature \u2014 Human Elf Druid",
        3,
        'Tokens you control have "{T}: Add {G}."',
        "spell",
    ),
    (
        "Friend of Frogs",
        "Legendary Creature \u2014 Frog Druid",
        3,
        'Frogs you control have "{T}: Add {G}."',
        "rock",
    ),
    # A mode you can choose again draws each time (Mystic Confluence), for as
    # many as its price leaves (Season of Weaving), if the card is yours
    # (Season of the Burrow).
    (
        "Mystic Confluence",
        "Instant",
        5,
        "Choose three. You may choose the same mode more than once.\n\u2022 "
        "Return target creature to its owner's hand.\n\u2022 Draw a card.",
        "draw3",
    ),
    (
        "Season of Two",
        "Sorcery",
        5,
        "Choose up to five {P} worth of modes. You may choose the same mode "
        "more than once.\n{P}{P} \u2014 Draw a card.\n{P}{P}{P} \u2014 You "
        "gain 3 life.",
        "draw2",
    ),
    (
        "Season of the Burrow",
        "Sorcery",
        5,
        "Choose up to five {P} worth of modes. You may choose the same mode "
        "more than once.\n{P} \u2014 Create a 1/1 white Rabbit creature "
        "token.\n{P}{P} \u2014 Exile target nonland permanent. Its controller "
        "draws a card.",
        "spell",
    ),
    # Not when it already draws one for each of something (Season of Loss).
    (
        "Season of Loss",
        "Sorcery",
        5,
        "Choose up to five {P} worth of modes. You may choose the same mode "
        "more than once.\n{P} \u2014 Each player sacrifices a creature of "
        "their choice.\n{P}{P} \u2014 Draw a card for each creature you "
        "controlled that died this turn.",
        "draw3",
    ),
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
    # It draws, and you discard only if you like (Borborygmos and Fblthp), or
    # if you can't get out of it (Oblivious Bookworm). Not one that's true
    # once (Moon-Circuit Hacker).
    (
        "Giant",
        "Legendary Creature \u2014 Cyclops Homunculus",
        5,
        "Whenever this creature enters or attacks, draw a card, then you may "
        "discard any number of land cards.",
        "engine",
    ),
    (
        "Bookworm",
        "Creature \u2014 Human Wizard",
        2,
        "At the beginning of your end step, you may draw a card. If you do, "
        "discard a card unless you turned a permanent face up this turn.",
        "engine",
    ),
    (
        "Hacker",
        "Creature \u2014 Human Ninja",
        2,
        "Whenever this creature deals combat damage to a player, you may draw "
        "a card. If you do, discard a card unless this creature entered this "
        "turn.",
        "spell",
    ),
    # Only its second half is ahead (Ceta Sanctuary).
    (
        "Sanctuary",
        "Enchantment",
        3,
        "At the beginning of your upkeep, if you control a red permanent, draw "
        "a card, then discard a card. If you control a red permanent and a "
        "green permanent, instead draw two cards, then discard a card.",
        "engine",
    ),
    # A discard that sets off a draw isn't its cost (Rielle, the Everwise),
    # unless the card has you discard for nothing else (Inti, Seneschal of
    # the Sun).
    (
        "Everwise",
        "Legendary Creature \u2014 Human Wizard",
        3,
        "Whenever you discard one or more cards for the first time each turn, "
        "draw that many cards.",
        "engine",
    ),
    (
        "Seneschal",
        "Legendary Creature \u2014 Human Knight",
        2,
        "Whenever you attack, you may discard a card. When you do, put a "
        "+1/+1 counter on target attacking creature.\nWhenever you discard one "
        "or more cards, exile the top card of your library. You may play that "
        "card until your next end step.",
        "spell",
    ),
    # Everyone draws, you too (Rankle, Master of Pranks).
    (
        "Prankster",
        "Legendary Creature \u2014 Faerie Rogue",
        4,
        "Whenever this creature deals combat damage to a player, choose any "
        "number \u2014\n\u2022 Each player discards a card.\n"
        "\u2022 Each player loses 1 life and draws a card.",
        "engine",
    ),
    # It taps for what your lands do (Manascape Refractor).
    (
        "Refractor",
        "Artifact",
        3,
        "This artifact enters tapped.\nThis artifact has all activated "
        "abilities of all lands on the battlefield.",
        "rock",
    ),
    # What's used up is another card, one each time: a creature (Foot
    # Chopper), or any of your artifacts (Senator Peacock).
    (
        "Chopper",
        "Artifact \u2014 Equipment",
        2,
        "Whenever equipped creature deals combat damage to a player, you may "
        "sacrifice it. If you do, draw cards equal to its power.",
        "engine",
    ),
    (
        "Shrike",
        "Creature \u2014 Bird",
        4,
        "Whenever this creature deals combat damage to a player, you may "
        "sacrifice it. If you do, draw three cards.",
        "spell",
    ),
    (
        "Senator",
        "Legendary Creature \u2014 Human Advisor",
        5,
        "Artifacts you control are Clues in addition to their other types and "
        'have "{2}, Sacrifice this artifact: Draw a card."',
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
    # Nor is everyone discarding, if you draw for all of it (Kefka, Court Mage).
    (
        "Court Mage",
        "Creature \u2014 Human Wizard",
        5,
        "Whenever this creature enters or attacks, each player discards a "
        "card. Then you draw a card for each card type among cards discarded "
        "this way.",
        "engine",
    ),
    # It uses up the counters it comes with the first time (Etched Monstrosity,
    # Etched Oracle), and Mindless Automaton pays a card for each new one. Loch
    # Mare has enough for three.
    (
        "Monstrosity",
        "Artifact Creature \u2014 Golem",
        5,
        "This creature enters with five -1/-1 counters on it.\n{W}{U}{B}{R}{G}"
        ", Remove five -1/-1 counters from this creature: Target player draws "
        "three cards.",
        "spell",
    ),
    (
        "Oracle",
        "Artifact Creature \u2014 Wizard",
        4,
        "Sunburst\n{1}, Remove four +1/+1 counters from this creature: Target "
        "player draws three cards.",
        "spell",
    ),
    (
        "Automaton",
        "Artifact Creature \u2014 Construct",
        4,
        "This creature enters with two +1/+1 counters on it.\n{1}, Discard a "
        "card: Put a +1/+1 counter on this creature.\nRemove two +1/+1 "
        "counters from this creature: Draw a card.",
        "spell",
    ),
    (
        "Mare",
        "Creature \u2014 Horse",
        2,
        "This creature enters with three -1/-1 counters on it.\n{1}{U}, Remove "
        "a counter from this creature: Draw a card.",
        "engine",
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
    # Abstract Performance: one pile of four is yours, and a card of it's free.
    (
        "Two Piles",
        "Sorcery",
        6,
        "Exile the top four cards of your library in a face-down pile, then "
        "exile the top four cards of your library in a face-up pile. An "
        "opponent chooses one of those piles. Put that pile into your "
        "graveyard. Look at the cards in the other pile. You may cast a spell "
        "from among them without paying its mana cost. Put the rest into your "
        "hand.",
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
    for mana_cost, mana_value, text, cost in COST_CASES:
        card = support.made_up_card("Cost", "Sorcery", mana_value, text)
        card["mana_cost"] = mana_cost
        paid = cardtext.card_mana_value(card)
        if paid != cost:
            results.fail(f"{mana_cost} costs {paid}, not {cost}: {text!r}")
    card = support.made_up_card("Cost", "Artifact", 7, PROTOTYPE_TEXT)
    if cardtext.pips(card) != ["R"]:
        results.fail(f"Prototype needs its own colors: {cardtext.pips(card)}")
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
        len(CARD_CASES) + len(COST_CASES) + 1 + len(stages.UNEXPLAINED),
        "sorted right",
    )


# Overrides: (spec, the entry's kind, mana value, tapped after it), or None
# for a spec that must be refused. The card starts as a 3-mana spell.
OVERRIDE_CASES = [
    ("rock", "rock", 3, False),
    ("land tapped", "land", 3, True),
    ("spell 6", "spell", 6, False),
    ("spell, 0", "spell", 0, False),
    ("land 2", "land", 2, False),
    # What can't be read isn't passed over: the sims would use the old cost.
    ("spell ²", None, None, None),
    ("spell 123", None, None, None),
    ("spell -5", None, None, None),
    ("spell banana", None, None, None),
    ("rock tapped", None, None, None),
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
        except ValueError:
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
    # Chun-Li's report was headed "Zethi, Arcane Blademaster".
    _, deck = classify.build(parsed, cards, [listed])
    checks.append(
        (
            f"your commander: {deck['commander_names']}",
            deck["commander_names"] == [shown],
        )
    )
    return support.tally("names", checks)
