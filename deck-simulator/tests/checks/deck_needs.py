"""Checks the cards whose sorting depends on the rest of the deck.

A draw engine that needs Vehicles needs a deck of them, and a land that makes
mana only for creature spells needs creatures.
"""

import re

from modules import (
    card_types,
    classify,
    deckfile,
    draw_needs,
    land_cards,
)
from tests.checks import support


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
    # Altar of the Wretched does something else with the same X in between.
    (
        "Artifact",
        "When this artifact enters, you may sacrifice a creature. If you do, "
        "draw X cards, then mill X cards, where X is that creature's power.",
        'how many it counts ("X cards, then mill X cards, where X is that '
        "creature's power\")",
    ),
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
    # Subterfuge's gift, and raid (Storm Fleet Spy).
    (
        "Creature",
        "When this creature enters, target creature gains flying and "
        '"Whenever this creature deals combat damage to a player, draw that '
        'many cards" until end of turn.',
        "combat",
    ),
    (
        "Creature",
        "When this creature enters, if you attacked this turn, draw a card.",
        "combat",
    ),
    # Uro, Titan of Nature's Wrath draws as it enters.
    (
        "Creature",
        "When Counter enters, sacrifice it unless it escaped.\nWhenever "
        "Counter enters or attacks, draw a card.",
        "",
    ),
    # Combustible Gearhulk.
    (
        "Creature",
        "When this creature enters, target opponent may have you draw three "
        "cards. If the player doesn't, you mill three cards.",
        "an opponent's choice",
    ),
    # Fatal Lore, but not Library of Lat-Nam: both its choices get you cards.
    (
        "Sorcery",
        "An opponent chooses one \u2014\n\u2022 You draw three cards.\n\u2022 "
        "You destroy up to two target creatures that player controls.",
        "an opponent's choice",
    ),
    (
        "Sorcery",
        "An opponent chooses one \u2014\n\u2022 You draw three cards.\n\u2022 "
        "You search your library for a card, put that card into your hand, "
        "then shuffle.",
        "",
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
    # Trouble in Pairs and Isperia, Supreme Judge wait for others to attack,
    # not for your own creatures to.
    (
        "Whenever an opponent attacks you with two or more creatures, draws "
        "their second card each turn, or casts their second spell each turn, "
        "you draw a card.",
        "your opponents",
    ),
    (
        "Whenever a creature attacks you or a planeswalker you control, you "
        "may draw a card.",
        "your opponents",
    ),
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
        "dealing noncombat damage",
    ),
    # What the sims have no name for is quoted (Marchesa, the Fantastic Four),
    # but not what every deck does each turn (Moderation, Rashmi).
    (
        "Whenever you commit a crime, draw a card.",
        "how often you commit a crime",
    ),
    (
        "Whenever you cast a spell with power, toughness, or mana value 4, "
        "draw a card.",
        "how often you cast a spell with power, toughness, or mana value 4",
    ),
    (
        "Whenever a nontoken creature you control enters during combat, draw "
        "a card.",
        "how often a nontoken creature you control enters during combat",
    ),
    ("Whenever you cast a spell, draw a card.", ""),
    ("Whenever you cast your first spell each turn, draw a card.", ""),
    # A condition can come after what it's for (Fool's Tome), or before
    # another sentence draws (Furious Rise).
    (
        "{2}, {T}: Draw a card. Activate only if you have no cards in hand.",
        "whether you have no cards in hand",
    ),
    (
        "At the beginning of your end step, if you control a creature with "
        "power 4 or greater, exile the top card of your library. You may play "
        "that card until you exile another card with this creature.",
        "whether you control a creature with power 4 or greater",
    ),
    # The sentence that draws says it best (\u00c9owyn, Shieldmaiden).
    (
        "At the beginning of combat on your turn, if another Human entered "
        "the battlefield under your control this turn, create two 2/2 red "
        "Human Knight creature tokens. Then if you control six or more "
        "Humans, draw a card.",
        "whether you control six or more Humans",
    ),
    # Someone else's choice (Rakdos, Patron of Chaos; Missy).
    (
        "At the beginning of your end step, target opponent may sacrifice two "
        "nonland, nontoken permanents of their choice. If they don't, you "
        "draw two cards.",
        "an opponent's choice",
    ),
    (
        "At the beginning of your end step, each opponent faces a villainous "
        "choice \u2014 That player discards a card, or you draw a card.",
        "an opponent's choice",
    ),
    (
        "At the beginning of each player's end step, that player may draw a "
        "card if a player other than you lost life this turn.",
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
    # What they do comes first (Cmdr. Troi, Outgoing Empath).
    (
        "{T}: Target opponent whose turn it is may cast a spell from their "
        "hand without paying its mana cost. If they do, you copy that spell. "
        "If they don't, you draw a card.",
        "an opponent's choice",
    ),
    # Shelob, Dread Weaver has to have taken one.
    (
        "{2}{B}, Put a creature card exiled with this creature into its "
        "owner's graveyard: Put two +1/+1 counters on this creature. Draw a "
        "card.",
        "your opponents",
    ),
    # Struggle for Project Purity.
    (
        "At the beginning of your upkeep, each opponent draws a card. You "
        "draw a card for each card drawn this way.",
        "your opponents",
    ),
    # There's no opponent's graveyard to take it from (Negative Zone Portal).
    (
        "{2}, {T}: Exile target card from an opponent's graveyard. If it's a "
        "creature card, draw a card.",
        "your opponents",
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
    # Ceta Sanctuary and The Destined Thief only loot without theirs.
    (
        "At the beginning of your upkeep, if you control a red or green "
        "permanent, draw a card, then discard a card. If you control a red "
        "permanent and a green permanent, instead draw two cards, then discard "
        "a card.",
        "whether you control a red permanent and a green permanent",
    ),
    (
        "Whenever a creature you control deals combat damage to a player, draw "
        "a card, then discard a card. If you have a full party, instead draw "
        "three cards.",
        "whether you have a full party",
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
    checks += _changelings()
    return support.tally("unfed engines", checks)


def _changelings() -> list[tuple[str, bool]]:
    """Checks a changeling is every creature type, and nothing else.

    Uugguu, the Omniplasm's plan could cut his Chomping Changeling, an Ooze.
    """
    shifter = support.made_up_card(
        "Shifter", "Creature \u2014 Shapeshifter", 3, "Changeling"
    ) | {"keywords": ["Changeling"]}
    maker = support.made_up_card(
        "Maker",
        "Sorcery",
        3,
        "Create a 1/1 colorless Shapeshifter creature token with changeling.",
    )
    checks = []
    for types, wanted in (
        ("Ooze", True),
        ("nontoken Ooze creature", True),
        ("Elves", True),
        ("Equipment or Dog", True),
        ("non-Human creature", False),
        ("Vehicle", False),
        ("Auras", False),
        ("artifact", False),
        ("Elf planeswalker", False),
    ):
        got = card_types.fits(types, shifter, shifter)
        checks.append((f"a changeling as {types}: {got}", got == wanted))
        # Its token is one too, except that it's a token.
        need = draw_needs.Need(types, "enters", types)
        made = bool(draw_needs.feeds(maker, need))
        checks.append(
            (
                f"its token as {types}: {made}",
                made == (wanted and "nontoken" not in types),
            )
        )
    # Every type the popular cards have is known to be a creature's or not.
    wrong: list[str] = []
    for card in support.read_json(support.POPULAR).values():
        for face in card.get("faces") or [card]:
            main, _, subtypes = face["type_line"].partition(" — ")
            kinds = set(subtypes.lower().split())
            other = kinds & card_types.NOT_CREATURE_TYPES
            if main.removeprefix("Legendary ") == "Creature":
                wrong += other
            elif not re.search("Creature|Kindred|Planeswalker", main):
                wrong += kinds - other
    checks.append((f"wrong in NOT_CREATURE_TYPES: {wrong}", not wrong))
    return checks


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
