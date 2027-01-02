"""Checks what the notes say the sims don't play of made-up cards."""

from modules import (
    cardsort,
    cardtext,
    discounts,
    free_cards,
    notes,
    ramp_cards,
    wording,
)
from tests.checks import cards, support

# Made-up cards for the "played as" notes: (name, type line, mana value,
# rules text, how the note starts).
NOTE_CASES = [
    # A card back every turn, or many at once, puts you ahead. One for one
    # doesn't (Regrowth, Hana Kami, Tortured Existence, Nostalgic Dreams).
    (
        "Palace Siege",
        "Enchantment",
        5,
        "At the beginning of your upkeep, return target creature card from "
        "your graveyard to your hand.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    (
        "Phyrexian Reclamation",
        "Enchantment",
        1,
        "{1}{B}, Pay 2 life: Return target creature card from your graveyard "
        "to your hand.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    (
        "Praetor's Counsel",
        "Sorcery",
        8,
        "Return all cards from your graveyard to your hand. Exile Praetor's "
        "Counsel.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    # So does one of each of many kinds, said three ways.
    (
        "Rogues' Gallery",
        "Sorcery",
        3,
        "For each color, return up to one target creature card of that color "
        "from your graveyard to your hand.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    (
        "Reconstruct History",
        "Sorcery",
        4,
        "Return up to one target artifact card, up to one target enchantment "
        "card, and up to one target instant card from your graveyard to your "
        "hand.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    (
        "Grim Captain's Call",
        "Sorcery",
        3,
        "Return a Pirate card from your graveyard to your hand, then do the "
        "same for Vampire, Dinosaur, and Merfolk.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    (
        "Empty the Catacombs",
        "Sorcery",
        4,
        "Each player returns all creature cards from their graveyard to their "
        "hand.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    (
        "Grave Sifter",
        "Creature \u2014 Elemental Beast",
        6,
        "When this creature enters, each player chooses a creature type and "
        "returns any number of cards of that type from their graveyard to "
        "their hand.",
        "gets cards back from your graveyard, which the sims don't play",
    ),
    # Small cards save you little mana, but not many of them at once. Patch
    # Up's three cost 3 in all.
    (
        "Raise the Past",
        "Sorcery",
        4,
        "Return all creature cards with mana value 2 or less from your "
        "graveyard to the battlefield.",
        "brings cards back from the graveyard, which the sims don't play",
    ),
    (
        "Collected Company",
        "Instant",
        4,
        "Look at the top six cards of your library. Put up to two creature "
        "cards with mana value 3 or less from among them onto the "
        "battlefield. Put the rest on the bottom of your library in any "
        "order.",
        "can get cards into play for free, which the sims don't play",
    ),
    (
        "Patch Up",
        "Sorcery",
        3,
        "Return up to three target creature cards with total mana value 3 or "
        "less from your graveyard to the battlefield.",
        "",
    ),
    (
        "Regrowth",
        "Sorcery",
        2,
        "Return target card from your graveyard to your hand.",
        "",
    ),
    (
        "Hana Kami",
        "Creature \u2014 Spirit",
        1,
        "{1}{G}, Sacrifice this creature: Return target Arcane card from your "
        "graveyard to your hand.",
        "",
    ),
    (
        "Tortured Existence",
        "Enchantment",
        1,
        "{B}, Discard a creature card: Return target creature card from your "
        "graveyard to your hand.",
        "",
    ),
    (
        "Nostalgic Dreams",
        "Sorcery",
        2,
        "As an additional cost to cast this spell, discard X cards.\nReturn X "
        "target cards from your graveyard to your hand.",
        "",
    ),
    # The lands it chooses go into play, and only the rest to your hand.
    (
        "Nissa, Nature's Artisan",
        "Legendary Planeswalker \u2014 Nissa",
        6,
        "\u22124: Reveal the top two cards of your library. Put all land cards "
        "from among them onto the battlefield and the rest into your hand.",
        # Said once: the sims don't play either.
        "finds lands in a way the sims don't play, and draws with a minus "
        "ability, played as a plain spell",
    ),
    (
        "Spelunking",
        "Enchantment",
        3,
        "When this enchantment enters, draw a card, then you may put a land "
        "card from your hand onto the battlefield.\nLands you control enter "
        "untapped.",
        "plays extra lands, which the sims don't, and untaps lands that enter "
        "tapped, played as a plain spell",
    ),
    (
        "Nine-Fingers Keene",
        "Legendary Creature \u2014 Human Rogue",
        4,
        "Whenever Nine-Fingers Keene deals combat damage to a player, look at "
        "the top nine cards of your library. You may put a Gate card from "
        "among them onto the battlefield. Then if you control nine or more "
        "Gates, put the rest into your hand. Otherwise, put the rest on the "
        "bottom of your library in a random order.",
        "finds lands in a way the sims don't play",
    ),
    # Found to cast for nothing: a free card, not one you hold.
    (
        "Keldon Flamesage",
        "Creature \u2014 Human Shaman",
        3,
        "Whenever this creature attacks, look at the top X cards of your "
        "library, where X is this creature's power. You may exile an instant "
        "or sorcery card with mana value X or less from among them. Put the "
        "rest on the bottom of your library in a random order. You may cast "
        "the exiled card without paying its mana cost.",
        "can get cards into play for free, which the sims don't play",
    ),
    (
        "Knight-Errant of Eos",
        "Creature \u2014 Human Knight",
        5,
        "When this creature enters, look at the top six cards of your library. "
        "You may reveal up to two creature cards with mana value X or less "
        "from among them, where X is the number of creatures that convoked "
        "this creature. Put the revealed cards into your hand, then shuffle.",
        "may find you creature cards with mana value X or less, which the sims "
        "don't play",
    ),
    # A ritual's mana is gone once it's spent, however it's counted. What a
    # spell leaves behind makes more every turn.
    (
        "Sacrifice",
        "Instant",
        1,
        "As an additional cost to cast this spell, sacrifice a creature.\nAdd "
        "an amount of {B} equal to the sacrificed creature's mana value.",
        "makes one-shot mana (a ritual)",
    ),
    (
        "Mana Seism",
        "Sorcery",
        2,
        "Sacrifice any number of lands, then add that much {C}.",
        "makes one-shot mana (a ritual)",
    ),
    (
        "Genesis Effect",
        "Sorcery",
        5,
        "Genesis Effect deals 6 damage to target creature. Destroy target land "
        "you control. Create a tapped Planet land token named New Planet with "
        '"{T}: Add one mana of any color."',
        "makes mana in a way the sims don't play",
    ),
    (
        "Skittering Invasion",
        "Kindred Sorcery \u2014 Eldrazi",
        7,
        "Create five 0/1 colorless Eldrazi Spawn creature tokens. They have "
        '"Sacrifice this token: Add {C}."',
        "makes one-shot mana (a ritual)",
    ),
    # A land that makes another color still makes one mana.
    (
        "Divergent Growth",
        "Instant",
        1,
        'Until end of turn, lands you control gain "{T}: Add one mana of any '
        'color."',
        "",
    ),
    (
        "Unbridled Growth",
        "Enchantment \u2014 Aura",
        1,
        'Enchant land\nEnchanted land has "{T}: Add one mana of any color."\n'
        "Sacrifice this Aura: Draw a card.",
        "",
    ),
    (
        "Gift of Paradise",
        "Enchantment \u2014 Aura",
        3,
        'Enchant land\nEnchanted land has "{T}: Add two mana of any one '
        'color."',
        "makes mana in a way the sims don't play",
    ),
    # A new hand is said beside the mana, and beside a free card that the sims
    # would always get: they cast everything in your main phase.
    (
        "Time Spiral",
        "Sorcery",
        6,
        "Exile Time Spiral. Each player shuffles their hand and graveyard into "
        "their library, then draws seven cards. You untap up to six lands.",
        "makes mana by untapping lands, and throws away your hand to draw a "
        "new one, which the sims don't play",
    ),
    (
        "Emergency Powers",
        "Instant",
        7,
        "Each player shuffles their hand and graveyard into their library, "
        "then draws seven cards. Exile Emergency Powers.\nAddendum \u2014 If "
        "you cast this spell during your main phase, you may put a permanent "
        "card with mana value 7 or less from your hand onto the battlefield.",
        "can get cards into play for free, and throws away your hand to draw "
        "a new one, which the sims don't play",
    ),
    # When you find one, said before what you look through.
    (
        "Star Charter",
        "Creature \u2014 Bat Cleric",
        4,
        "Flying\nAt the beginning of your end step, if you gained or lost life "
        "this turn, look at the top four cards of your library. You may reveal "
        "a creature card with power 3 or less from among them and put it into "
        "your hand. Put the rest on the bottom of your library in a random "
        "order.",
        "may find you a creature card with power 3 or less, but only if you "
        "gained or lost life this turn, which the sims don't play",
    ),
    # It goes on after the sentence with the condition.
    (
        "Servant of the Stinger",
        "Creature \u2014 Scorpion Warlock",
        2,
        "Whenever this creature deals combat damage to a player, if you've "
        "committed a crime this turn, you may sacrifice this creature. If you "
        "do, search your library for a card, put it into your hand, then "
        "shuffle.",
        "finds you a card, but only if you've committed a crime this turn, "
        "which the sims don't play",
    ),
    # The condition is only for its other line.
    (
        "Survival Cache",
        "Sorcery",
        3,
        "You gain 2 life. Then if you have more life than an opponent, draw a "
        "card.\nRebound",
        "can be cast again for free, which the sims don't play",
    ),
    # Lands that do more than make a mana.
    (
        "Field of Ruin",
        "Land",
        0,
        "{T}: Add {C}.\n{2}, {T}, Sacrifice this land: Destroy target nonbasic "
        "land an opponent controls. Each player searches their library for a "
        "basic land card, puts it onto the battlefield, then shuffles.",
        "land that finds another land for mana",
    ),
    (
        "Terrain Generator",
        "Land",
        0,
        "{T}: Add {C}.\n{2}, {T}: You may put a basic land card from your hand "
        "onto the battlefield tapped.",
        "land that plays extra lands, which the sims don't",
    ),
    (
        "Emeria, the Sky Ruin",
        "Land",
        0,
        "This land enters tapped.\nAt the beginning of your upkeep, if you "
        "control seven or more Plains, you may return target creature card "
        "from your graveyard to the battlefield.\n{T}: Add {W}.",
        "land that brings cards back from the graveyard, but only if you "
        "control seven or more Plains, which the sims don't play",
    ),
    # A card set aside to cast if it's the right kind.
    (
        "Vivien, Champion of the Wilds",
        "Legendary Planeswalker \u2014 Vivien",
        3,
        "\u22122: Look at the top three cards of your library. Exile one face "
        "down and put the rest on the bottom of your library in any order. "
        "For as long as it remains exiled, you may look at that card and you "
        "may cast it if it's a creature spell.",
        "may find you a creature spell, which the sims don't play",
    ),
    # A card exiled to play this turn for nothing (Mind's Desire).
    (
        "Mind's Desire",
        "Sorcery",
        6,
        "Shuffle your library. Then exile the top card of your library. Until "
        "end of turn, you may play that card without paying its mana cost.",
        "can get cards into play for free, which the sims don't play",
    ),
    # A pile everyone plays from, in their own turn (Share the Spoils).
    (
        "Share the Spoils",
        "Enchantment",
        2,
        "When this enchantment enters, exile the top card of each player's "
        "library.\nDuring each player's turn, that player may play a land or "
        "cast a spell from among cards exiled with this enchantment.",
        "can play other players' cards, which the sims don't play",
    ),
    # The mana it adds each turn, for any spell: not its bigger mana for few
    # things, nor what it takes to make it.
    (
        "Elfhame Druid",
        "Creature \u2014 Elf Druid",
        2,
        "{T}: Add {G}.\n{T}: Add {G}{G}. Spend this mana only to cast kicked "
        "spells.",
        "costs 2 and adds 1, played as",
    ),
    (
        "Knotvine Mystic",
        "Creature \u2014 Elf Druid",
        3,
        "{1}, {T}: Add {R}{G}{W}.",
        "costs 3 and adds 2, played as",
    ),
    (
        "Conversion Apparatus",
        "Artifact",
        3,
        "{T}: Add {C}.\n{3}, {T}: You get {E}{E}{E}.\n{T}, Pay {E}{E}{E}: Add "
        "three mana in any combination of colors.",
        "costs 3 and adds 3, but only if you pay 3 energy, played as",
    ),
    (
        "Haruspex",
        "Creature \u2014 Tyranid",
        4,
        "Whenever another creature dies, put a +1/+1 counter on this "
        "creature.\n{T}, Remove X +1/+1 counters from this creature: Add X "
        "mana of any one color.",
        "makes more mana as the game goes on",
    ),
    # Eldrazi Temple's bigger mana still says so: a deck can be built for it.
    (
        "Eldrazi Temple",
        "Land",
        0,
        "{T}: Add {C}.\n{T}: Add {C}{C}. Spend this mana only to cast "
        "colorless Eldrazi spells or activate abilities of colorless Eldrazi.",
        "land that makes 2 or more mana",
    ),
    # Auras on a land, by what they add.
    (
        "Market Festival",
        "Enchantment \u2014 Aura",
        4,
        "Enchant land\nWhenever enchanted land is tapped for mana, its "
        "controller adds an additional two mana in any combination of colors.",
        "costs 4 and adds 2, played as",
    ),
    (
        "Elvish Guidance",
        "Enchantment \u2014 Aura",
        3,
        "Enchant land\nWhenever enchanted land is tapped for mana, its "
        "controller adds an additional {G} for each Elf on the battlefield.",
        "makes more mana as the game goes on",
    ),
    # Not what only a planeswalker's last ability does, but one you can use.
    (
        "Saheeli, Filigree Master",
        "Legendary Planeswalker \u2014 Saheeli",
        4,
        "+1: Scry 1. You may tap an untapped artifact you control. If you do, "
        'draw a card.\n\u22124: You get an emblem with "Artifact spells you '
        'cast cost {1} less to cast."',
        "costs 4, played as",
    ),
    (
        "Karn Liberated",
        "Legendary Planeswalker \u2014 Karn",
        7,
        "+4: Target player exiles a card from their hand.\n\u221214: Restart "
        "the game, leaving in exile all non-Aura permanent cards exiled with "
        "Karn. Then put those cards onto the battlefield under your control.",
        "",
    ),
    (
        "Will Kenrith",
        "Legendary Planeswalker \u2014 Will",
        6,
        "\u22122: Target player draws two cards.",
        "draws with a minus ability",
    ),
    # Lands from a hand aren't found, however many, or whoever's hand it is.
    (
        "Patron of the Moon",
        "Legendary Creature \u2014 Spirit",
        7,
        "Flying\n{1}: Put up to two land cards from your hand onto the "
        "battlefield tapped.",
        "plays extra lands, which the sims don't",
    ),
    (
        "Kynaios and Tiro of Meletis",
        "Legendary Creature \u2014 Human Soldier",
        4,
        "At the beginning of your end step, draw a card. Each player may put a "
        "land card from their hand onto the battlefield, then each opponent "
        "who didn't draws a card.",
        "plays extra lands, which the sims don't",
    ),
    # A small discount for one turn, once or each time it attacks.
    (
        "Armor Wars",
        "Enchantment \u2014 Saga",
        3,
        "I \u2014 Scry 1.\nII \u2014 Artifact spells you cast this turn cost "
        "{1} less to cast.",
        "",
    ),
    (
        "Goblin Maskmaker",
        "Creature \u2014 Goblin Citizen",
        2,
        "Whenever this creature attacks, face-down spells you cast this turn "
        "cost {1} less to cast.",
        "makes spells cheaper",
    ),
    # What each draw really costs. X cards for {X}{X}.
    (
        "Folio of Fancies",
        "Artifact",
        2,
        "Players have no maximum hand size.\n{X}{X}, {T}: Each player draws X "
        "cards.",
        "draws only for twice X mana each time",
    ),
    # A draw you pay to give a creature: for a turn, or for good.
    (
        "Blitzball Stadium",
        "Artifact",
        3,
        '{3}, {T}: Until end of turn, target creature gains "Whenever this '
        'creature deals combat damage to a player, draw a card."',
        "draws only for 3 mana each time",
    ),
    (
        "Kellan, Planar Trailblazer",
        "Legendary Creature \u2014 Human Faerie Scout",
        1,
        "{1}{R}: If Kellan is a Scout, it becomes a Human Faerie Detective and "
        'gains "Whenever Kellan deals combat damage to a player, draw a card."',
        "draws only after you pay 2 mana",
    ),
    # How many counters an extra turn takes, by then gone with the card (Lost
    # Isle Calling). What another card had isn't this one's condition.
    (
        "Lost Isle",
        "Enchantment",
        2,
        "Whenever you scry, put a verse counter on this enchantment.\n"
        "{4}{U}{U}, Exile this enchantment: Draw a card for each verse counter "
        "on this enchantment. If it had seven or more verse counters on it, "
        "take an extra turn after this one.",
        "gives you an extra turn, but only if it had seven or more verse "
        "counters on it, which the sims don't play",
    ),
    # Cards to cast this turn "from among them" are drawn, as "those cards"
    # are (Apex of Power).
    (
        "Apex",
        "Sorcery",
        10,
        "Exile the top seven cards of your library. Until end of turn, you may "
        "cast spells from among them.",
        "costs 10, played as a 4-mana spell that draws three",
    ),
    # You pay for a choice as much as for anything else.
    (
        "Hylda of the Icy Crown",
        "Legendary Creature \u2014 Human Warlock",
        3,
        "Whenever you tap an untapped creature an opponent controls, you may "
        "pay {1}. When you do, choose one \u2014\n\u2022 Create a 4/4 blue "
        "Elemental creature token.\n\u2022 Scry 2, then draw a card.",
        "draws only for 1 mana each time",
    ),
    # The free card comes only once, and every upkeep's isn't free.
    (
        "Eye of Vecna",
        "Legendary Artifact",
        2,
        "When Eye of Vecna enters, you draw a card and you lose 2 life.\nAt "
        "the beginning of your upkeep, you may pay {2}. If you do, you draw a "
        "card and you lose 2 life.",
        "draws only for 2 mana each time",
    ),
    (
        "Obsessive Pursuit",
        "Enchantment",
        2,
        "When this enchantment enters and at the beginning of your upkeep, you "
        "lose 1 life and create a Clue token. (It's an artifact with \"{2}, "
        'Sacrifice this token: Draw a card.")',
        "draws only for 2 mana each time",
    ),
    # Its cheaper ability draws a card, then discards one.
    (
        "Raving Visionary",
        "Creature \u2014 Merfolk Wizard",
        2,
        "{U}, {T}: Draw a card, then discard a card.\nDelirium \u2014 {2}{U}, "
        "{T}: Draw a card. Activate only if there are four or more card types "
        "among cards in your graveyard.",
        "draws only for 3 mana each time",
    ),
    # A Spree card costs what its draw does, not its cheapest choice.
    (
        "Metamorphic Blast",
        "Instant",
        1,
        "Spree\n+ {1} \u2014 Until end of turn, target creature becomes a "
        "Rabbit.\n+ {3} \u2014 Target player draws two cards.",
        "costs 4, played as",
    ),
    (
        "Water Whip",
        "Sorcery",
        2,
        "As an additional cost to cast this spell, waterbend {5}.\nReturn up "
        "to two target creatures to their owners' hands. Draw two cards.",
        "costs 7, played as",
    ),
    # A Clue has a price, and what it takes to get one still counts.
    (
        "Funnel-Web Recluse",
        "Creature \u2014 Spider",
        5,
        "Reach\nMorbid \u2014 When this creature enters, if a creature died "
        "this turn, investigate. (Create a Clue token. It's an artifact with "
        '"{2}, Sacrifice this token: Draw a card.")',
        "costs 5 and draws only if a creature died this turn, and for 2 mana "
        "more, played as",
    ),
    (
        "Hotshot Investigators",
        "Creature \u2014 Human Detective",
        6,
        "When this creature enters, return up to one other target creature to "
        "its owner's hand. If you controlled it, investigate. (Create a Clue "
        "token. It's an artifact with \"{2}, Sacrifice this token: Draw a "
        'card.")',
        "costs 6 and draws only sometimes (if you controlled it), and for 2 "
        "mana more, played as",
    ),
    # A look at your library and the card you take from it are one thing.
    (
        "Vineshaper Prodigy",
        "Creature \u2014 Merfolk Druid",
        2,
        "Kicker {1}{U}\nWhen this creature enters, if it was kicked, look at "
        "the top three cards of your library. Put one of them into your hand "
        "and the rest on the bottom of your library in any order.",
        "draws only sometimes (if it was kicked), played as",
    ),
    # You get cards whichever way it goes.
    (
        "Covenant of Minds",
        "Sorcery",
        5,
        "Reveal the top three cards of your library. Target opponent may "
        "choose to put those cards into your hand. If they don't, put those "
        "cards into your graveyard and draw five cards.",
        "costs 5, played as a 4-mana spell that draws three",
    ),
    # Cards that wait face down in play (Primordial Mist).
    (
        "Primordial Mist",
        "Enchantment",
        5,
        "At the beginning of your end step, you may manifest the top card of "
        "your library.\nExile a face-down permanent you control face up: You "
        "may play that card this turn.",
        "can play cards it exiles from your library",
    ),
    # You draw if you find nothing, so it's always a card.
    (
        "Adventure Awaits",
        "Sorcery",
        2,
        "Look at the top five cards of your library. You may reveal a creature "
        "card from among them and put it into your hand. Put the rest on the "
        "bottom of your library in a random order. If you didn't put a card "
        "into your hand this way, draw a card.",
        "costs 2, played as",
    ),
    # A draw that costs you a card is no card draw for a planeswalker either.
    (
        "Kasmina, Enigmatic Mentor",
        "Legendary Planeswalker \u2014 Kasmina",
        4,
        "\u22122: Create a 2/2 blue Wizard creature token. Draw a card, then "
        "discard a card.",
        "",
    ),
    (
        "Garruk, Veiled Butcher",
        "Legendary Planeswalker \u2014 Garruk",
        4,
        "\u22123: Each opponent discards two cards. For each opponent who "
        "didn't discard two nonland cards this way, you draw a card.",
        "draws with a minus ability",
    ),
    # However many more lands it lets you play.
    (
        "Summer Bloom",
        "Sorcery",
        2,
        "You may play up to three additional lands this turn.",
        "plays extra lands, which the sims don't",
    ),
    (
        "Fastbond",
        "Enchantment",
        1,
        "You may play any number of lands on each of your turns.",
        "plays extra lands, which the sims don't",
    ),
    # Mana for someone else's turn, like Seedborn Muse's.
    (
        "Prophet of Kruphix",
        "Creature \u2014 Human Wizard",
        5,
        "Untap all creatures and lands you control during each other player's "
        "untap step.",
        "",
    ),
    # They're in your graveyard, though your library is where they were.
    (
        "Kagha, Shadow Archdruid",
        "Legendary Creature \u2014 Elf Druid",
        4,
        "Once during each of your turns, you may play a land or cast a "
        "permanent spell from among cards in your graveyard that were put "
        "there from your library this turn.",
        "can play cards from your graveyard",
    ),
    # A card you find and may play from exile is as good as in your hand.
    (
        "Hoarding Broodlord",
        "Creature \u2014 Dragon",
        8,
        "When this creature enters, search your library for a card, exile it "
        "face down, then shuffle. For as long as that card remains exiled, you "
        "may play it.",
        "finds you a card",
    ),
    # Any permanents can be lands.
    (
        "Teferi, Temporal Archmage",
        "Legendary Planeswalker \u2014 Teferi",
        6,
        "\u22121: Untap up to four target permanents.",
        "makes mana by untapping lands",
    ),
    # Nonland permanents and artifacts are your mana rocks, not your lands, and
    # there's nothing to spend that mana on in an opponent's turn.
    (
        "Thistledown Players",
        "Creature \u2014 Mouse Bard",
        3,
        "Whenever this creature attacks, untap target nonland permanent.",
        "makes mana by untapping your mana rocks",
    ),
    (
        "Aphetto Alchemist",
        "Creature \u2014 Human Wizard",
        2,
        "{T}: Untap target artifact or creature.",
        "makes mana by untapping your mana rocks",
    ),
    (
        "Tezzeret, Cruel Captain",
        "Legendary Planeswalker \u2014 Tezzeret",
        3,
        "0: Untap target artifact or creature.",
        "makes mana by untapping your mana rocks",
    ),
    (
        "Stinging Lionfish",
        "Creature \u2014 Fish",
        2,
        "Whenever you cast your first spell during each opponent's turn, you "
        "may tap or untap target nonland permanent.",
        "",
    ),
    (
        "Hyperion Blacksmith",
        "Creature \u2014 Human Artificer",
        3,
        "{T}: You may tap or untap target artifact an opponent controls.",
        "",
    ),
    # What it gets into play counts for more.
    (
        "Tezzeret the Seeker",
        "Legendary Planeswalker \u2014 Tezzeret",
        5,
        "+1: Untap up to two target artifacts.\n\u2212X: Search your library "
        "for an artifact card with mana value X or less, put it onto the "
        "battlefield, then shuffle.",
        "can get cards into play for free",
    ),
    # What it makes pays for untapping it.
    (
        "Voltaic Key",
        "Artifact",
        1,
        "{1}, {T}: Untap target artifact.",
        "",
    ),
    # What only an opponent gets is no help to you.
    (
        "Accursed Witch",
        "Creature \u2014 Human Shaman",
        4,
        "Spells your opponents cast that target this creature cost {1} less "
        "to cast.",
        "",
    ),
    (
        "Vraska, the Cutting Glare",
        "Legendary Creature \u2014 Gorgon Assassin",
        5,
        "When this creature enters, destroy target permanent an opponent "
        "controls. They create a Treasure token.",
        "",
    ),
    (
        "Alpine Moon",
        "Enchantment",
        1,
        "Lands your opponents control with the chosen name lose all land "
        'types and abilities, and they gain "{T}: Add one mana of any '
        'color."',
        "",
    ),
    # Another turn is another draw, land and untap (Time Warp), though not an
    # opponent's (Eon Frolicker), the last one before you lose (Final
    # Fortune), one you skipped a turn for (Wormfang Manta) or a
    # planeswalker's last ability (Teferi, Timebender).
    (
        "Time Warp",
        "Sorcery",
        5,
        "Target player takes an extra turn after this one.",
        "gives you an extra turn, which the sims don't play",
    ),
    (
        "Time Sieve",
        "Artifact",
        2,
        "{T}, Sacrifice five artifacts: Take an extra turn after this one.",
        "gives you an extra turn, which the sims don't play",
    ),
    (
        "Medomai the Ageless",
        "Legendary Creature \u2014 Sphinx",
        6,
        "Whenever this creature deals combat damage to a player, take an extra "
        "turn after this one.\nThis creature can't attack during extra turns.",
        "gives you an extra turn, which the sims don't play",
    ),
    (
        "Stitch in Time",
        "Sorcery",
        3,
        "Flip a coin. If you win the flip, take an extra turn after this one.",
        "sometimes (by luck) gives you an extra turn",
    ),
    (
        "Alchemist's Gambit",
        "Sorcery",
        3,
        "Cleave {4}{U}{U}{R}\nTake an extra turn after this one. During that "
        "turn, damage can't be prevented. [At the beginning of that turn's end "
        "step, you lose the game.]",
        "gives you an extra turn, which the sims don't play",
    ),
    (
        "Eon Frolicker",
        "Creature \u2014 Elemental Otter",
        4,
        "When this creature enters, if you cast it, target opponent takes an "
        "extra turn after this one.",
        "",
    ),
    (
        "Final Fortune",
        "Instant",
        2,
        "Take an extra turn after this one. At the beginning of that turn's "
        "end step, you lose the game.",
        "",
    ),
    (
        "Wormfang Manta",
        "Creature \u2014 Nightmare Fish Beast",
        7,
        "When this creature enters, you skip your next turn.\nWhen this "
        "creature leaves the battlefield, you take an extra turn after this "
        "one.",
        "",
    ),
    (
        "Teferi",
        "Legendary Planeswalker \u2014 Teferi",
        6,
        "+2: Untap up to one target creature.\n\u22129: Take an extra turn "
        "after this one.",
        "",
    ),
    # You're "the player who exiled it", or the creature's controller.
    (
        "Vulcan Mind-Meld",
        "Sorcery",
        3,
        "Target opponent looks at the top card of your library, then exiles it "
        "face down. You look at the top two cards of their library, then exile "
        "them face down. For each card exiled this way, the player who exiled "
        "it may play it for as long as it remains exiled.",
        "can play other players' cards, which the sims don't play",
    ),
    (
        "Curse of Hospitality",
        "Enchantment \u2014 Aura Curse",
        3,
        "Whenever a creature deals combat damage to enchanted player, that "
        "player exiles the top card of their library. Until end of turn, that "
        "creature's controller may play that card.",
        "can play other players' cards, which the sims don't play",
    ),
    # The cards that go to their graveyard aren't the one you get.
    (
        "Telemin Performance",
        "Sorcery",
        5,
        "Target opponent reveals cards from the top of their library until "
        "they reveal a creature card. That player puts all noncreature cards "
        "revealed this way into their graveyard, then you put the creature "
        "card onto the battlefield under your control.",
        "can get cards into play for free, which the sims don't play",
    ),
    # Lands untapped along with creatures.
    (
        "Nissa, Genesis Mage",
        "Legendary Planeswalker \u2014 Nissa",
        7,
        "+2: Untap up to two target creatures and up to two target lands.\n"
        "\u22123: Target creature gets +5/+5 until end of turn.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    # So can what's enchanted (Estrid, the Masked) or snow be.
    (
        "Jorn, God of Winter",
        "Legendary Snow Creature \u2014 God",
        3,
        "Whenever Jorn attacks, untap each snow permanent you control.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    # It says "that card" after the find, and "the exiled card" after that.
    (
        "Evolving Door",
        "Artifact",
        3,
        "{1}, {T}, Sacrifice a creature: Count the colors of the sacrificed "
        "creature, then search your library for a creature card that's exactly "
        "that many colors plus one. Exile that card, then shuffle. You may "
        "cast the exiled card. Activate only as a sorcery.",
        "finds you a creature card",
    ),
    # Every land you mill goes into play.
    (
        "Hedge Shredder",
        "Artifact \u2014 Vehicle",
        4,
        "Whenever this Vehicle attacks, you may mill two cards.\nWhenever one "
        "or more land cards are put into your graveyard from your library, "
        "put them onto the battlefield tapped.\nCrew 1",
        "finds lands in a way the sims don't play, played as a plain spell",
    ),
    # Your commander, for a turn, without its cost.
    (
        "Hellkite Courser",
        "Creature \u2014 Dragon",
        6,
        "Flying\nWhen this creature enters, you may put a commander you own "
        "from the command zone onto the battlefield. It gains haste. Return "
        "it to the command zone at the beginning of the next end step.",
        "can get cards into play for free, which the sims don't play, played "
        "as a plain spell",
    ),
    # Untapping your mana rocks is mana, on your own turn.
    (
        "Dramatic Reversal",
        "Instant",
        2,
        "Untap all nonland permanents you control.",
        "makes mana by untapping your mana rocks, played as a plain spell",
    ),
    (
        "Unstoppable Plan",
        "Enchantment",
        3,
        "At the beginning of your end step, untap all nonland permanents you "
        "control.",
        "",
    ),
    (
        "Unwinding Clock",
        "Artifact",
        4,
        "Untap all artifacts you control during each other player's untap "
        "step.",
        "",
    ),
    (
        "Turnabout",
        "Instant",
        4,
        "Choose artifact, creature, or land. Tap all untapped permanents of "
        "the chosen type target player controls, or untap all tapped "
        "permanents of that type that player controls.",
        "makes mana by untapping lands, played as a plain spell",
    ),
    # Lands you get as a copy, or from someone else's library.
    (
        "Rebuild the City",
        "Sorcery",
        6,
        "Choose target land. Create three tokens that are copies of it, except "
        "they're 3/3 creatures in addition to their other types.",
        "makes land tokens, played as a plain spell",
    ),
    (
        "Copy Land",
        "Enchantment",
        3,
        "You may have this enchantment enter as a copy of any land on the "
        "battlefield, except it's an enchantment in addition to its other "
        "types.",
        "becomes a copy of a land, played as a plain spell",
    ),
    (
        "Smeagol",
        "Legendary Creature \u2014 Halfling Horror",
        3,
        "Whenever the Ring tempts you, target opponent reveals cards from the "
        "top of their library until they reveal a land card. Put that card "
        "onto the battlefield tapped under your control and the rest into "
        "their graveyard.",
        "finds lands in a way the sims don't play, played as a plain spell",
    ),
    # The dungeon's first room finds a basic land (Aarakocra Sneak). Having
    # the initiative already finds none.
    (
        "Aarakocra Sneak",
        "Creature \u2014 Bird Rogue",
        4,
        "Flying\nWhen this creature enters, you take the initiative.",
        "finds you a basic land card, which the sims don't play",
    ),
    (
        "From the Catacombs",
        "Sorcery",
        5,
        "Put target creature card from a graveyard onto the battlefield under "
        "your control. You take the initiative.",
        "finds you a basic land card, and brings cards back",
    ),
    # Each player's search is yours too (Jungle Wayfinder), unless it costs you
    # a card (Borderland Explorer).
    (
        "Jungle Wayfinder",
        "Creature \u2014 Elf Warrior",
        3,
        "When this creature enters, each player may search their library for a "
        "basic land card, reveal it, put it into their hand, then shuffle.",
        "finds you a basic land card, which the sims don't play",
    ),
    (
        "Borderland Explorer",
        "Creature \u2014 Elf Scout",
        2,
        "When this creature enters, each player may discard a card. Each "
        "player who discarded a card this way may search their library for a "
        "basic land card, reveal it, put it into their hand, then shuffle.",
        "",
    ),
    # One to cast from among the cards it exiles, for its cost or for nothing.
    (
        "Chiss-Goria",
        "Creature \u2014 Dragon",
        4,
        "Whenever this creature attacks, exile the top five cards of your "
        "library. You may cast an artifact spell from among them this turn.",
        "may find you an artifact spell, which the sims don't play",
    ),
    (
        "Free Caster",
        "Creature \u2014 Dragon",
        4,
        "Whenever this creature attacks, exile the top five cards of your "
        "library. You may cast an artifact spell from among them without "
        "paying its mana cost.",
        "can get cards into play for free",
    ),
    # Named in one sentence and put there in the next (Lotuslight Dancers).
    (
        "Lotuslight Dancers",
        "Creature \u2014 Zombie Bard",
        5,
        "Lifelink\nWhen this creature enters, search your library for a black "
        "card, a green card, and a blue card. Put those cards into your "
        "graveyard, then shuffle.",
        "puts cards you choose into your graveyard",
    ),
    # A land that enters tapped, or that you turned into a creature, untapped.
    (
        "Tiller Engine",
        "Artifact Creature \u2014 Construct",
        2,
        "Whenever a land you control enters tapped, choose one \u2014\n\u2022 "
        "Untap that land.\n\u2022 Tap target nonland permanent an opponent "
        "controls.",
        "untaps lands that enter tapped",
    ),
    (
        "Avatar Kyoshi",
        "Creature \u2014 Human Avatar",
        8,
        "At the beginning of combat on your turn, earthbend 8, then untap that "
        "land.",
        "makes mana by untapping lands",
    ),
    (
        "Undercellar Guard",
        "Creature \u2014 Human Soldier",
        4,
        "Whenever this creature attacks, if you have the initiative, it gets "
        "+2/+2 until end of turn.",
        "",
    ),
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
    # So does Peer Past the Veil.
    (
        "Past the Veil",
        "Instant",
        4,
        "Discard your hand. Then draw X cards, where X is the number of card "
        "types among cards in your graveyard.",
        "throws away your hand to draw a new one, which the sims don't play, "
        "played as a plain spell",
    ),
    # You can be the player who mills (Grub's Command).
    (
        "Command",
        "Sorcery",
        5,
        "Target player mills five cards, then puts each Goblin card milled "
        "this way into their hand.",
        "may find you Goblin cards, which the sims don't play, played as a "
        "plain spell",
    ),
    # Its 3 mana alone draw nothing (Azor, the Lawbringer).
    (
        "Lawbringer",
        "Creature \u2014 Sphinx",
        3,
        "Whenever this creature attacks, you may pay {X}{W}{U}{U}. If you do, "
        "you gain X life and draw X cards.",
        "draws only for 3 mana plus X each time, played as a 3-mana card that "
        "draws an extra card every turn",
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
    # Gadwick, the Wizened draws the X you paid for, Hydroid Krasis half of
    # it, and Liliana's Standard Bearer an X that depends on the game.
    (
        "Gadwick Test",
        "Creature",
        6,
        "When this creature enters, draw X cards.",
        "costs 6 and draws three, played as a 2-mana creature that draws a "
        "card",
    ),
    (
        "Krasis Test",
        "Creature",
        5,
        "When you cast this spell, you gain half X life and draw half X "
        "cards. Round down each time.",
        "costs 5, played as a 2-mana creature that draws a card",
    ),
    (
        "Bearer Test",
        "Creature",
        3,
        "When this creature enters, draw X cards, where X is the number of "
        "creatures that died under your control this turn.",
        "costs 3, played as a 2-mana creature that draws a card",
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
        cards.STREAK,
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
    # Small creatures, but one every turn (Sun Titan).
    (
        "Small Titan",
        "Creature \u2014 Giant",
        6,
        "Whenever this creature enters or attacks, you may return target "
        "permanent card with mana value 3 or less from your graveyard to the "
        "battlefield.",
        "brings cards back from the graveyard",
    ),
    # The half that keeps going isn't the one that brings a card back
    # (Surgical Suite // Hospital Room).
    (
        "Small Suite",
        "Enchantment \u2014 Room",
        2,
        "When you unlock this door, return target creature card with mana "
        "value 3 or less from your graveyard to the battlefield. // Whenever "
        "you attack, put a +1/+1 counter on target attacking creature.",
        "",
    ),
    # Not reanimation: only a small creature once (Unearth), a gift to an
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
    # Every extra is said, each with what it needs.
    (
        "Oracle of Mul Daya",
        "Creature \u2014 Elf Shaman",
        4,
        "You may play an additional land on each of your turns.\nPlay with the "
        "top card of your library revealed.\nYou may play lands from the top "
        "of your library.",
        "plays extra lands, which the sims don't, and can play cards from the "
        "top of your library",
    ),
    (
        "Ruthless Technomancer",
        "Creature \u2014 Human Wizard",
        4,
        "When this creature enters, create two Treasure tokens.\n{2}{B}, "
        "Sacrifice X artifacts: Return target creature card from your "
        "graveyard to the battlefield. Activate only if you control an Elf.",
        "makes Treasure, and brings cards back from the graveyard, but only "
        "if you control an Elf",
    ),
    (
        "Wild Research",
        "Enchantment",
        3,
        "{1}{W}: Search your library for an enchantment card and reveal that "
        "card. Put it into your hand. Then shuffle.\n{1}{U}: Search your "
        "library for an instant card and reveal that card. Put it into your "
        "hand. Then shuffle.",
        "finds you an enchantment card or an instant card",
    ),
    (
        "Crystal Skull, Isu Spyglass",
        "Legendary Artifact",
        4,
        "You may cast historic spells from the top of your library.\n"
        "{T}: Add {U}.",
        "costs 4 and adds 1, and can play cards from the top of your library",
    ),
    # Two sentences of one ability, each on its own (The Belligerent). Kinnan's
    # second ability costs a lot of mana, and Risen Reef's "if you don't" goes
    # on from the sentence before.
    (
        "The Belligerent",
        "Legendary Artifact \u2014 Vehicle",
        4,
        "Whenever The Belligerent attacks, create a Treasure token. Until end "
        "of turn, you may play lands and cast spells from the top of your "
        "library.",
        "makes Treasure, and can play cards from the top of your library",
    ),
    (
        "Kinnan, Bonder Prodigy",
        "Legendary Creature \u2014 Human Druid",
        2,
        "Whenever you tap a nonland permanent for mana, add one mana of any "
        "type that permanent produced.\n{5}{G}{U}: Look at the top five cards "
        "of your library. You may put a non-Human creature card from among "
        "them onto the battlefield.",
        "makes mana in a way the sims don't play",
    ),
    (
        "Risen Reef",
        "Creature \u2014 Elemental",
        3,
        "Whenever this creature or another Elemental you control enters, look "
        "at the top card of your library. If it's a land card, you may put it "
        "onto the battlefield tapped. If you don't put the card onto the "
        "battlefield, put it into your hand.",
        "",
    ),
    # A rock's mana is played, and not the card it draws.
    (
        "Llanowar Visionary",
        "Creature \u2014 Elf Druid",
        3,
        "When this creature enters, draw a card.\n{T}: Add {G}.",
        "costs 3 and adds 1, and can draw cards too",
    ),
    # Growth Spiral's extra land is what it's played as, and another line of
    # Wormfang Manta's takes back the turn.
    (
        "Growth Spiral",
        "Instant",
        2,
        "Draw a card. You may put a land card from your hand onto the "
        "battlefield.\nYou gain 1 life.",
        "",
    ),
    (
        "Wormfang Manta",
        "Creature \u2014 Nightmare Fish Beast",
        7,
        "When this creature enters, you skip your next turn.\nWhen this "
        "creature leaves the battlefield, you take an extra turn after this "
        "one.",
        "",
    ),
    # It goes on from the ability before (Omenpath Journey).
    (
        "Omenpath Journey",
        "Enchantment",
        4,
        "When this enchantment enters, search your library for up to five land "
        "cards, exile them, then shuffle.\nAt the beginning of your end step, "
        "choose a card at random exiled with this enchantment and put it onto "
        "the battlefield tapped.",
        "finds lands in a way the sims don't play",
    ),
    (
        "Hearthhull, the Worldseed",
        "Legendary Artifact \u2014 Spacecraft",
        4,
        "Station (Tap another creature you control: Put charge counters equal "
        "to its power on this Spacecraft.)\n2+ | {1}, {T}, Sacrifice a land: "
        "Draw two cards. You may play an additional land this turn.\n"
        "8+ | Flying, vigilance, haste",
        "draws cards, and plays extra lands, which the sims don't, but only "
        "with 2 or more charge counters",
    ),
    (
        "The Soul Stone",
        "Legendary Artifact \u2014 Infinity Stone",
        2,
        "{6}{B}, {T}, Exile a creature you control: Harness The Soul Stone. "
        "(Once harnessed, its \u221e ability is active.)\n\u221e \u2014 At the "
        "beginning of your upkeep, return target creature card from your "
        "graveyard to the battlefield.",
        "brings cards back from the graveyard, but only once harnessed",
    ),
    # What comes later is said beside what it does from the start.
    (
        "Alchemist's Talent",
        "Enchantment \u2014 Class",
        2,
        "(Gain the next level as a sorcery to add its ability.)\nWhen this "
        "Class enters, create two Treasure tokens.\n{1}{R}: Level 2\n"
        'Creatures you control have "{T}: Add {R}."\n{4}{R}: Level 3\n'
        "Whenever you cast a spell, draw a card.",
        "makes Treasure, and makes mana in a way the sims don't play, but only "
        "at level 2, and draws cards, but only at level 3",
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
        "land that makes 2 or more mana, but only if you control an Urza's "
        "Tower, played as 1 mana",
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
        "plays extra lands, which the sims don't",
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
    # Three cards, not in the word "draw".
    (
        "Arbiter",
        "Planeswalker \u2014 Dovin",
        3,
        "\u22124: Look at the top ten cards of your library. Put three of them "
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
    # Weather Maker.
    (
        "{T}: Add one mana of any color.\n{T}, Remove two charge counters from "
        "this artifact: Add {C}{C}.",
        2,
        "with two charge counters",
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
    # Nexus of Becoming: a token as good as the card in your hand.
    (
        "{6}",
        "At the beginning of combat on your turn, draw a card. Then you may "
        "exile an artifact or creature card from your hand. If you do, create "
        "a token that's a copy of the exiled card, except it's a 3/3 Golem "
        "artifact creature in addition to its other types.",
        True,
    ),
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
    # Small ones too, if it's every turn (Zur the Enchanter).
    (
        "{1}{W}{U}{B}",
        "Whenever this creature attacks, you may search your library for an "
        "enchantment card with mana value 3 or less, put it onto the "
        "battlefield, then shuffle.",
        True,
    ),
    # Not only lands (Eivor, Wolf-Kissed).
    (
        "{3}{R}{G}{W}",
        "Whenever this creature deals combat damage to a player, you mill that "
        "many cards. You may put a Saga card and/or a land card from among "
        "them onto the battlefield.",
        True,
    ),
    # Only a small one goes into play, once (Guidelight Pathmaker).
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


MAKES_GREEN = "{T}: Add {G}."


# What a card can turn into: (layout, its back's type line, its back's text,
# mana value, how its note starts). Dowsing Dagger's back is Lost Vale; a draw
# engine that costs more than the sims charge says that first (Aclazotz).
BACK_CASES = [
    ("transform", "Land", MAKES_GREEN, 2, "can turn into a land"),
    ("transform", "Land", MAKES_GREEN, 5, "costs 5"),
    ("modal_dfc", "Land", MAKES_GREEN, 2, ""),
    # Brigid, Doun's Mind; Dennick, Pious Apparition; and a flip card, Sasaya's
    # Essence.
    (
        "transform",
        "Creature",
        MAKES_GREEN,
        2,
        "makes mana in a way the sims don't play, but only on its other side",
    ),
    (
        "transform",
        "Creature",
        "Whenever this creature attacks, draw a card.",
        2,
        "draws cards, but only on its other side, which the sims don't play",
    ),
    (
        "flip",
        "Enchantment",
        "Whenever you tap a land for mana, add an additional {G}.",
        2,
        "makes mana in a way the sims don't play, but only on its other side",
    ),
    # Nothing the sims count, and a side you can cast from your hand.
    ("transform", "Creature", "Flying", 2, ""),
    ("modal_dfc", "Creature", MAKES_GREEN, 2, ""),
]


def check_card_notes() -> int:
    """Checks the notes on made-up cards."""
    results = support.Results("card notes")
    for name, type_line, mana_value, text, note in NOTE_CASES:
        card = support.made_up_card(name, type_line, mana_value, text)
        got = notes.not_modeled(card, cardsort.classify_card(card)["kind"]).text
        if not got.startswith(note) or (got and not note):
            results.fail(f"note for {name!r}: {got!r}, expected {note!r}...")
    for mana_cost, text, free in FREE_CARD_CASES:
        card = support.made_up_card("Free Card", "Enchantment", 5, text)
        card["mana_cost"] = mana_cost
        said = notes.not_modeled(card, "spell")
        if (said.does == free_cards.FREE_CARDS) != free:
            results.fail(f"free cards: {said.does!r} for {text!r}")
    _check_faces(results)
    _check_costs(results)
    _check_mana(results)
    _check_late_stage(results)
    return results.finish(
        len(NOTE_CASES)
        + len(FREE_CARD_CASES)
        + len(BACK_CASES)
        + 2
        + len(LIFE_CASES)
        + 1
        + len(PRICE_CASES)
        + len(MANA_CASES)
        + 1,
        "said right",
    )


def _check_faces(results: support.Results) -> None:
    """Checks the notes on cards with two halves."""
    for layout, back, does, mana_value, note in BACK_CASES:
        dagger = support.made_up_card("Dagger", "Artifact", mana_value, "")
        dagger["layout"] = layout
        dagger["faces"] = [
            {"type_line": line, "oracle_text": words, "mana_cost": ""}
            for line, words in (("Artifact", ""), (back, does))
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


def _check_costs(results: support.Results) -> None:
    """Checks what the notes say a card really costs."""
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
        "Whip", "Sorcery", 2, f"{cards.ALSO_PAY} waterbend {{5}}."
    ) | {"mana_cost": "{U}{U}", "keywords": ["Waterbend"]}
    if cardtext.full_value(whip) != 2:
        results.fail(f"Water Whip's value: {cardtext.full_value(whip)}")
    said = notes.not_modeled(whip, "spell")
    if said.does != f"{discounts.COSTS_LESS} (waterbend){wording.UNPLAYED}":
        results.fail(f"Water Whip can cost less: {said.does!r}")
    # Landscape Painter's Vibrant Idea is paid for after its creature.
    halves = [
        support.made_up_card(name, type_line, 0, text) | {"mana_cost": cost}
        for name, type_line, cost, text in (
            ("Student", "Creature", "{2}{G}", "This enters prepared."),
            ("Vibrant Idea", "Sorcery", "{4}{U}", "Draw two cards."),
        )
    ]
    student = halves[0] | {"layout": "prepare", "faces": halves}
    said = notes.not_modeled(student, "draw2")
    if not said.does.startswith("costs 8"):
        results.fail(f"a prepared spell's price: {said.does!r}")
    for kind, mana_value, text, too_cheap in PRICE_CASES:
        card = support.made_up_card("Priced", "Artifact", mana_value, text)
        said = notes.not_modeled(card, kind)
        if said.too_cheap != too_cheap:
            results.fail(f"too cheap: {said} for a {kind}: {text!r}")


def _check_mana(results: support.Results) -> None:
    """Checks how much mana a rock makes, and what it needs first."""
    for text, most, needs in MANA_CASES:
        card = support.made_up_card("Mana Maker", "Artifact", 2, text)
        taps = ramp_cards.tap_mana(cardtext.text_of(card))
        if (taps.most, taps.needs) != (most, needs):
            results.fail(f"makes {taps}, not {most} {needs!r}: {text!r}")
        said = notes.not_modeled(card, "rock")
        if needs.lower() not in said.text.lower():
            results.fail(f"it needs {needs!r}, not said: {said.text!r}")


def _check_late_stage(results: support.Results) -> None:
    """Checks a draw from the start isn't said to come later."""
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
