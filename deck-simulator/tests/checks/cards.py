"""Checks sorting single cards: made-up ones, overrides and judgments."""

import contextlib
import io
import json
import os
import tempfile

from modules import (
    card_changes,
    cardsort,
    cardtext,
    classify,
    deckbuilding,
    deckfile,
    decklist,
    explain,
    legality,
    notes,
    scryfall,
)
from tests import card_rows, every_card
from tests.checks import support

# Made-up cards for counts written any way (no list of number words to keep
# up to date): (name, type line, mana value, rules text, expected kind).
CARD_CASES = [
    ("Big Draw", "Sorcery", 4, "Draw 67 cards.", "draw3"),
    # A deck has one copy, so it draws one (Frantic Inventory).
    (
        "Stock Take",
        "Instant",
        2,
        "Draw a card, then draw cards equal to the number of cards named "
        "Stock Take in your graveyard.",
        "cantrip",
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
    # A cheap permanent that draws as it enters is a cantrip (Kenrith's
    # Transformation, Spreading Seas).
    (
        "Drawing Aura",
        "Enchantment \u2014 Aura",
        2,
        "Enchant creature\nWhen this Aura enters, draw a card.",
        "cantrip",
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
    (
        "Their Draw",
        "Instant",
        2,
        "Counter target spell. Its controller may draw up to two cards at the "
        "beginning of the next turn's upkeep. You draw a card at the "
        "beginning of the next turn's upkeep.",
        "cantrip",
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
    (
        "Land Finder",
        "Sorcery",
        3,
        "Search your library for a basic land card. Put it into your hand, "
        "then shuffle. Put a creature card from your hand onto the "
        "battlefield.",
        "",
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
        "brings creatures back from the graveyard",
    ),
    (
        "Shared Exhumation",
        "Sorcery",
        2,
        "Each player puts a creature card from their graveyard onto the "
        "battlefield.",
        "brings creatures back from the graveyard",
    ),
    (
        "Grave Aura",
        "Enchantment \u2014 Aura",
        2,
        "Enchant creature card in a graveyard\nWhen this Aura enters, return "
        "enchanted creature card to the battlefield under your control.",
        "brings creatures back from the graveyard",
    ),
    (
        "Mass Return",
        "Sorcery",
        5,
        "Each player exiles all creature cards from their graveyard, then "
        "sacrifices all creatures they control, then puts all cards they "
        "exiled this way onto the battlefield.",
        "brings creatures back from the graveyard",
    ),
    (
        "Grave Tutor",
        "Instant",
        1,
        "Search your library for a card, put that card into your graveyard, "
        "then shuffle.",
        "puts cards you choose into your graveyard",
    ),
    # Not reanimation: only small creatures (Sun Titan), a gift to an
    # opponent (Jailbreak) or back to your hand (Raise Dead).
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
        "makes mana tokens",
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
        "can cost less than its mana value, which",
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
        "costs 7, played as a 4-mana spell",
    ),
]


# Whether the sims charge too little for a card: (its kind, its mana value,
# its rules text, the answer).
PRICE_CASES = [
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
    for kind, mana_value, text, too_cheap in PRICE_CASES:
        card = support.made_up_card("Priced", "Artifact", mana_value, text)
        said = notes.not_modeled(card, kind)
        if said.too_cheap != too_cheap:
            results.fail(f"too cheap: {said} for a {kind}: {text!r}")
    return results.finish(
        len(CARD_CASES) + len(NOTE_CASES) + len(BACK_CASES) + len(PRICE_CASES),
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
    """Checks when a "two or more basic lands" land is counted tapped.

    Prairie Stream with 7 basics of 36 lands is tapped; with 19 of 36 (more
    than half) it isn't; an override keeps it untapped.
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
    return results.finish(len(cases))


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
    (
        "Slow Grove",
        "Land",
        0,
        "This land enters tapped.\n{T}: Add {G}.",
        ["G"],
        ["Sorted as: land tapped", "Colors it makes: G"],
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
    return results.finish(len(EXPLAIN_CASES))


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
