#!/usr/bin/env python3
"""Checks that the decklist reader and the card sorter still work as they did.

Run it after any change to modules/deckfile.py, the sorter
(classify.SORTER) or modules/legality.py:

    python tests/check.py                 # compare with expected/
    python tests/check.py --update        # accept the new results
    python tests/check.py --save-cards    # refresh cards.json

Needs no internet: tests/cards.json holds the Scryfall data of every
card in decks/ (just the fields the sorter reads). Each test deck was sent in
to catch a bug: the comments in CASES say which. When a check fails, read the
diff: if the new sorting is right, run --update and commit expected/ with the
code change.

It also sorts the coverage cards (coverage_cards.json: a few cards for each
way the sorter files a card, chosen by every_card.py --pick-coverage) and
compares with expected/coverage.tsv, one line per card that isn't a plain
spell, so a rule change that re-sorts cards outside the test decks shows up
here too. The popular cards (popular_cards.json: 2,973 cards, EDHREC's
most-played cards and every land and mana artifact it lists) are compared
with expected/popular.tsv the same way; their sorting was checked by hand,
so a change that moves one is either a fix or a new bug. The cards in
judgments.tsv were sorted a certain way on purpose: one that moves fails with
the reason it was decided, and --update leaves that file alone. To check
every card in the game, use every_card.py.
"""

import argparse
import contextlib
import datetime
import io
import json
import os
import random
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(HERE))
import analyze  # noqa: E402
from modules import (  # noqa: E402
    abilities,
    advice,
    cardsort,
    classify,
    commanders,
    console,
    deckbuilding,
    deckfile,
    decklinks,
    explain,
    health,
    html_report,
    legality,
    notes,
    run_sims,
    safe_write,
    scryfall,
    staging,
)
from tests import card_rows, every_card  # noqa: E402

DECKS = os.path.join(HERE, "decks")
EXPECTED = os.path.join(HERE, "expected")
CARDS = os.path.join(HERE, "cards.json")
# The banned and Game Changer lists as of the date inside, so results don't
# change when Wizards updates them. To test a newer list, copy
# cache/card_lists.json here and --update.
LISTS = os.path.join(HERE, "card_lists.json")
# A few cards for each way the sorter files a card, and their sorting.
COVERAGE = os.path.join(HERE, "coverage_cards.json")
COVERAGE_EXPECTED = os.path.join(EXPECTED, "coverage.tsv")
# The cards most decks play, checked by hand once: EDHREC's 1,500 most-played
# cards and 300 most-played lands of the past two years, and the lands and
# mana artifacts it lists (2026-12-20). A land's line names its flags:
# "land tapped fetch".
POPULAR = os.path.join(HERE, "popular_cards.json")
# Cards sorted a certain way on purpose, with the reason (judgments.tsv), and
# the data of those no other pinned file holds.
JUDGMENTS = os.path.join(HERE, "judgments.tsv")
JUDGED = os.path.join(HERE, "judged_cards.json")
POPULAR_EXPECTED = os.path.join(EXPECTED, "popular.tsv")
# "Today" for the tests, so a previewed card stays unreleased in them after
# its real release day.
TEST_DAY = "2026-12-17"
CARD_FIELDS = (
    "name",
    "mana_cost",
    "cmc",
    "type_line",
    "oracle_text",
    "faces",
    "layout",
    "power",
    "color_identity",
    "commander_legal",
    "produced_mana",
    "released_at",
)

# case name: (decklist, options). Options: "commander" (like --commander),
# "overrides" (an overrides file in decks/).
CASES: dict[str, tuple[str, dict[str, Any]]] = {
    # Arena format: Commander/Deck headers, set codes, foil tags.
    "atraxa_arena": ("atraxa_arena.txt", {}),
    # Moxfield export with the commander last, and an overrides file.
    "sisko_moxfield": (
        "sisko_moxfield.txt",
        {"overrides": "sisko_overrides.txt"},
    ),
    # 84 lands: paid fetches (Urza's Cave), reminder text (Dredge, Transmute),
    # land swaps that aren't ramp (Crop Rotation), a 9-mana "ramp" spell.
    "lands_arixmethes": ("lands_arixmethes.txt", {}),
    # Commander after a SIDEBOARD section, a made-up card name, draw as a
    # trigger's condition (Psychic Corrosion), Master of Lake-town.
    "mothman_sideboard": ("mothman_sideboard.txt", {}),
    # A count on its own line ("1" then "Counterspell"), no commander set apart.
    "jasper_no_commander": ("jasper_counterspell.txt", {}),
    # The same list with a commander named: Counterspell is off-color.
    "jasper_off_color": (
        "jasper_counterspell.txt",
        {"commander": ["Prosper, Tome-Bound"]},
    ),
    # The real list: Laughing Jasper Flint found from the last block.
    "jasper_flint": ("jasper_flint.txt", {}),
    # "Each player draws", Faerie Mastermind, Stock Up, Growth Spiral, 3-mana
    # dorks.
    "bumbleflower": ("bumbleflower.txt", {}),
    # Alternate printed names (NOT A WOLF is Tovolar), a spell that grants a
    # draw (Unnatural Moonrise), "draw cards equal to".
    "tovolar_flavor_name": ("tovolar_flavor_name.txt", {}),
    # Two partner commanders in the last block; mana that isn't ramp:
    # sacrifice for mana (Generator Servant, Orcish Lumberjack), Elemental-only
    # mana (Flamebraider), mana that can't cast spells from your hand
    # (Heartwood Crafter).
    "haldan_pako_partners": ("haldan_pako_partners.txt", {}),
    # A commander that changes the color rule (creatures of mana value 7+ and
    # basics of any color are legal); land-fetching permanents (Sakura-Tribe
    # Elder, Encroaching Dragonstorm's two basics).
    "maular_rulebreaker": ("maular_rulebreaker.txt", {}),
    # The other Rulebreakers. Each list has cards their rule makes legal and
    # one card that is still off-color (it must stay in "off_color").
    "rulebreaker_grizzlegom": ("rulebreaker_grizzlegom.txt", {}),  # any lands
    "rulebreaker_seluma": (
        "rulebreaker_seluma.txt",
        {},
    ),  # Angels; not nonbasic lands
    "rulebreaker_everforger": (
        "rulebreaker_everforger.txt",
        {},
    ),  # artifact creatures, Equipment
    "rulebreaker_unluckiest": (
        "rulebreaker_unluckiest.txt",
        {},
    ),  # Auras; a planeswalker commander
    # One extra color (red here), as errata'd: Mystic Retrieval (blue, red
    # flashback) is legal, Ancient Grudge (red, green flashback) isn't.
    "rulebreaker_tolabow": ("rulebreaker_tolabow.txt", {}),
    # Phyrexian cards; also a banned card (Yawgmoth's Bargain) and one Scryfall
    # listed as both banned and a Game Changer on unban day (Griselbrand).
    "rulebreaker_valko": ("rulebreaker_valko.txt", {}),
    "rulebreaker_whtz_250": (
        "rulebreaker_whtz_250.txt",
        {},
    ),  # 250 cards, fitted to 99
    # Every banned card and Game Changer as of tests/card_lists.json (not a
    # real deck). Caught: Griselbrand's "Pay 7 life: Draw seven", Necropotence
    # and Ad Nauseam (top card into your hand), Mana Vault and Grim Monolith
    # (don't untap: one burst, not ramp), lands that make no mana (Tabernacle,
    # Glacial Chasm), ante cards (Jeweled Bird).
    "banned_and_game_changers": ("banned_and_game_changers.txt", {}),
    # Commander pairs that aren't Partner: a creature and its Background (an
    # enchantment), a Doctor and a Doctor's companion, Friends forever, and a
    # "Partner—" group (the Turtles).
    "pairing_background": ("pairing_background.txt", {}),
    "pairing_doctor": ("pairing_doctor.txt", {}),
    "pairing_friends_forever": ("pairing_friends_forever.txt", {}),
    "pairing_partner_variant": ("pairing_partner_variant.txt", {}),
    # A companion outside the 100: under Arena's Companion header, and as a
    # block of its own after the commander's (it must not become a commander).
    "companion_arena": ("companion_arena.txt", {}),
    "companion_last_block": ("companion_last_block.txt", {}),
    # Two-faced and split cards, named each way lists write them: modal
    # spell // land cards (and a tapped one), Pathways, split cards ("Fire //
    # Ice" and MTGO's "Fire/Ice"), adventures, transforming cards.
    "card_layouts": ("card_layouts.txt", {}),
    # Fast mana the sims have no card for (Moxen, rituals, Lotus Petal, Ancient
    # Tomb), banned fast mana (Mana Crypt, Jeweled Lotus), fetchlands.
    "cedh_fast_mana": ("cedh_fast_mana.txt", {}),
    # Colorless big mana: lands that make 2+ (Temple, Eldrazi Temple) or more
    # as the game goes on (Cabal Coffers, Nykthos), X costs (Everflowing
    # Chalice, Walking Ballista), Treasure, Wastes; two off-color cards.
    "big_mana_eldrazi": ("big_mana_eldrazi.txt", {}),
    # The same Atraxa list in four export formats; all four must read alike.
    "format_archidekt": ("format_archidekt.txt", {}),  # [Category] tags, ^tags^
    "format_tappedout": ("format_tappedout.txt", {}),  # *CMDR*, *f*
    "format_mtgo": ("format_mtgo.txt", {}),  # commander in the sideboard
    "format_mtgo_dek": ("format_mtgo.dek", {}),  # MTGO's XML .dek file
    # The one-copy rule: Sol Ring twice (spelled two ways), two Arcane Signets,
    # the commander again in the 99, eight Seven Dwarves (seven allowed);
    # Relentless Rats and basics exempt. Plus a misspelled card (Sol Rnig).
    "edge_copies": ("edge_copies.txt", {}),
    # Lutri is banned only as a companion (February 9, 2026), which Scryfall
    # can't show: warned as a companion (under a header or in a block of its
    # own), legal in the 99 and as the commander.
    "lutri_companion_arena": ("lutri_companion_arena.txt", {}),
    "lutri_companion_block": ("lutri_companion_block.txt", {}),
    "lutri_in_deck": ("lutri_in_deck.txt", {}),
    "lutri_commander": ("lutri_commander.txt", {}),
    # From a sweep of every Scryfall keyword and ability word: draw only in
    # reminder text (investigate, the monarch), land ramp on cast or in a
    # Saga's chapter I, landcycling, Gold and Powerstone tokens, "add an
    # additional" mana, mana only for abilities (The Enigma Jewel), and cards
    # that were already right (Mulldrifter, Ledger Shredder's loot, Preordain).
    "mechanics_sweep": ("mechanics_sweep.txt", {}),
    # Commander rules: only the front face counts (Westvale Abbey starts as a
    # land), two commanders need a pairing ability, a Background needs a
    # creature that chooses one, and some cards are never legal (acorn,
    # Alchemy).
    "commander_back_face": (
        "commander_back_face.txt",
        {"commander": ["Westvale Abbey"]},
    ),
    "pairing_invalid": ("pairing_invalid.txt", {}),
    "pairing_partner_with": ("pairing_partner_with.txt", {}),
    "background_alone": ("background_alone.txt", {}),
    "not_legal_cards": ("not_legal_cards.txt", {}),
    # Every Selvala card in one green-white deck: Heart of the Wilds' "{G},
    # {T}: Add X mana" and Eager Trailblazer's "{T}: Choose a color. Add ..."
    # are mana that grows; Explorer Returned's parley is a draw engine first.
    # Also Howling Mine-style "that player draws" (you too), a banned card
    # (Rofellos), Itlimoc listed by its back face's name, and three off-color
    # cards (Kessig Wolf Run, Jungle Shrine, Kami of the Crescent Moon).
    "selvala_parley": ("selvala_parley.txt", {}),
    # Cards from Moxfield's 64 most-liked decks that were sorted wrong: net
    # draw from "draw three, then discard one", noncreature enters-draws,
    # "tap three untapped Merfolk:" and "+1:" engines; an unreleased card;
    # rummaging ("discard a card. If you do, draw a card") isn't draw.
    "top64_finds": ("top64_finds.txt", {}),
    # Planeswalkers from EDHREC's planeswalkers tag: Grist, the Hunger Tide is
    # a creature off the battlefield, so it can be a commander; Aminatou's
    # "draw a card, then put a card back" nets nothing; Teferi, Temporal
    # Archmage's "look at the top two, put one into your hand" draws; Garruk
    # Wildspeaker's "untap two target lands" is mana the sims don't play.
    "planeswalkers": ("planeswalkers.txt", {}),
    # Found by sorting every Commander card against Scryfall's tags: mana
    # filters and land-color granters aren't ramp, Ether is one-shot, Scapeshift
    # gains no lands (Planar Engineering does), draws that go to an opponent or
    # replace a draw, "draw a card for each", impulse with a choice or "that
    # many", Junk tokens, untapping a Forest, extra land drops, Lander tokens,
    # lands put onto the battlefield (Cavalier of Thorns; not Erode's, for
    # them).
    "all_cards_finds": ("all_cards_finds.txt", {}),
    # Command zone rules checked against Scryfall's is:commander for every
    # card: a legendary Vehicle with power and toughness can be a commander
    # (Edge of Eternities, 2025); Amy Pond pairs with a Doctor as well as with
    # Rory Williams; a meld result never starts in the command zone.
    "commander_vehicle": ("commander_vehicle.txt", {}),
    "pairing_two_ways": ("pairing_two_ways.txt", {}),
    "commander_meld_result": ("commander_meld_result.txt", {}),
    # Found running all 206 official precons (MTGJSON): Secret Lair's
    # reversible printings ("Okaun, Eye of Chaos // Okaun, Eye of Chaos")
    # had mana value 0 and failed Partner with; Kongming, "Sleeping Dragon"
    # lost its closing quote.
    "reversible_partners": ("reversible_partners.txt", {}),
    # One card from each layout card_layouts doesn't have: saga, prepare,
    # Adventure (each half read on its own: Beanstalk Giant's Fertile
    # Footsteps is land ramp), class, mutate, leveler, meld, flip, prototype,
    # case, battle (read by its front face: no opponent defeats it).
    "card_layouts_more": ("card_layouts_more.txt", {}),
    # A list that marks the commander with "(Commander)" after the set and
    # number; Universes Beyond names (Black Panther's Claws is Hammer of
    # Nazahn, Donnie's Bo is Shadowspear, Volcano of Roku's Island is
    # Valakut); red's impulse draw ("exile the top card, you may play it")
    # and Sword of the Animist's land on each attack.
    "kratos_commander_tag": ("kratos_commander_tag.txt", {}),
    # Moxfield's export with set codes: the commander on the first line, not
    # set apart, then the 99 in A-Z order; filter lands with hybrid costs
    # (Flooded Grove) and creature-only mana (Herd Heirloom).
    "bumble_moxfield_first_line": ("bumble_moxfield_first_line.txt", {}),
    # MTG Arena export: an "About" block, and only the cards that are on
    # Arena (64, no commander).
    "bumble_arena_about": ("bumble_arena_about.txt", {}),
}

# Deck-building rules a future commander might print. Each: rules text, how
# many rules it should read, whether it should be "unknown" (color and size
# checks skipped). A new kind of rule should land in "unknown", never be
# misread.
RULE_CASES = [
    # Clara Oswald's wording, behind an ability word: one color of your
    # choice joins the commander's colors.
    (
        "Impossible Girl — If Testcard is your commander, choose a color "
        "before the game begins. Testcard is the chosen color.",
        1,
        False,
    ),
    # Yorion's companion condition says nothing about a commander's deck.
    (
        "Companion — Your starting deck contains at least twenty cards more "
        "than the minimum deck size.",
        0,
        False,
    ),
    # An ability word doesn't make an unreadable rule readable.
    (
        "Strange Pact — If Testcard is your commander, your deck can't have "
        "cards named Island.",
        0,
        True,
    ),
    (
        "Rulebreaker — A deck with this commander can have Dragon cards of any "
        "color identity and any basic land cards.",
        2,
        False,
    ),
    (
        "Rulebreaker — A deck with this commander can have creature cards with "
        "mana value 2 or less of any color identity.",
        1,
        False,
    ),
    (
        "Rulebreaker — If Testcard is your commander, the color identity of "
        "artifact cards in your deck can include two colors of your choice not "
        "in your commander's color identity.",
        1,
        False,
    ),
    (
        "Rulebreaker — A deck with this commander can have up to four copies "
        "of each nonland card.",
        0,
        True,
    ),
    ("Rulebreaker — Your minimum deck size is reduced by ten.", 0, True),
    (
        "Rulebreaker — A deck with this commander can have Dragon cards of any "
        "color identity and any number of cards named Testcard.",
        1,
        True,
    ),
    ("Partner\nFlying\nTestcard can be your commander.", 0, False),
    # Tolabow as printed, before its day-zero errata (Aug 3, 2026): a stale
    # card cache could still have it. It must be skipped, not read as the new
    # rule.
    (
        "Rulebreaker — A deck with this commander can have instant and sorcery "
        "cards of one additional color not in this commander's color identity "
        "and any basic land cards.",
        1,
        True,
    ),
]

# Reader-only cases: list text -> (blocks, commander header) it must give.
PARSE_CASES = [
    (
        "2\nForest\n1 Sol Ring\n3x\n\nIsland\n4x Swamp",
        [[[2, "Forest"], [1, "Sol Ring"]], [[1, "Island"], [4, "Swamp"]]],
        None,
    ),
    (
        "1 Sol Ring\n\nSIDEBOARD:\n1 Duress\n\n1 Atraxa, Praetors' Voice",
        [[[1, "Sol Ring"]], [[1, "Atraxa, Praetors' Voice"]]],
        None,
    ),
    (
        "Commander\n1 Atraxa, Praetors' Voice\n\n"
        "Deck\n1 Sol Ring (C21) 263 *F*\nSB: 1 Duress",
        [[[1, "Sol Ring"]]],
        ["Atraxa, Praetors' Voice"],
    ),
    (
        "1x Sol Ring\nCommand Tower\n// comment\n1 Arcane Signet",
        [[[1, "Sol Ring"], [1, "Command Tower"]], [[1, "Arcane Signet"]]],
        None,
    ),
    # Pasted from a word processor or a web page: a byte-order mark, bullets,
    # doubled spaces, a curly apostrophe; a quoted CSV cell and a name that
    # ends in a quote (Kongming, "Sleeping Dragon").
    (
        "\ufeffCommander\n\u2022 1 Atraxa, Praetors\u2019 Voice\n\n"
        "Deck\n- 1 Sol  Ring\n* 1x Arcane Signet\n"
        '"Command Tower"\n1 Kongming, "Sleeping Dragon"',
        [
            [
                [1, "Sol Ring"],
                [1, "Arcane Signet"],
                [1, "Command Tower"],
                [1, 'Kongming, "Sleeping Dragon"'],
            ]
        ],
        ["Atraxa, Praetors' Voice"],
    ),
    # The whole deck six times over (2020 Moxfield decks): one copy each.
    (
        "Commander\n6 Thrasios, Triton Hero\n\nDeck\n"
        + "".join(f"6 Card {number}\n" for number in range(98)),
        [[[1, f"Card {number}"] for number in range(98)]],
        ["Thrasios, Triton Hero"],
    ),
    # Two of everything in a short list is left as written.
    (
        "2 Sol Ring\n2 Arcane Signet",
        [[[2, "Sol Ring"], [2, "Arcane Signet"]]],
        None,
    ),
]


def deck_names() -> list[str]:
    """Returns every card name in the test decks, sorted."""
    names: set[str] = set()
    for list_file, options in CASES.values():
        parsed = deckfile.read(os.path.join(DECKS, list_file))
        names.update(deckfile.all_names(parsed), options.get("commander", []))
    return sorted(names)


def save_cards() -> None:
    """Copies every test deck's cards from the card cache into cards.json.

    Cards the cache lacks are fetched from Scryfall.
    """
    found = scryfall.lookup(deck_names())
    slim = {
        name: {field: card.get(field) for field in CARD_FIELDS}
        for name, card in sorted(found.items())
    }
    with open(CARDS, "w", encoding="utf-8", newline="\n") as cards_file:
        json.dump(
            slim, cards_file, indent=1, ensure_ascii=False, sort_keys=True
        )
        cards_file.write("\n")
    print(f"wrote {len(slim)} cards to {os.path.relpath(CARDS)}")


# Made-up cards for counts written any way (no list of number words to keep
# up to date): (name, type line, mana value, rules text, expected kind).
CARD_CASES = [
    ("Big Draw", "Sorcery", 4, "Draw 67 cards.", "draw3"),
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

# Made-up commanders for pairing abilities: (first, second, how the
# commander_problem answer starts: "" when they may lead together). Each is
# (name, type line, rules text).
LEGEND = "Legendary Creature \u2014 Human Wizard"
PAIRING_CASES = [
    # A future "Choose a ..." is read from its reminder text.
    (
        (
            "Sidekick Seeker",
            LEGEND,
            "Choose a Sidekick (You can have a Sidekick as a second "
            "commander.)",
        ),
        ("Loyal Sidekick", "Legendary Enchantment \u2014 Sidekick", ""),
        "",
    ),
    (
        (
            "Sidekick Seeker",
            LEGEND,
            "Choose a Sidekick (You can have a Sidekick as a second "
            "commander.)",
        ),
        ("Some Background", "Legendary Enchantment \u2014 Background", ""),
        "Sidekick Seeker and Some Background can't be commanders",
    ),
    # So is a future "if both have this ability" keyword.
    (
        (
            "Best Friend A",
            LEGEND,
            "Best friends (You can have two commanders if both have this "
            "ability.)",
        ),
        (
            "Best Friend B",
            LEGEND,
            "Best friends (You can have two commanders if both have this "
            "ability.)",
        ),
        "",
    ),
    (
        (
            "Best Friend A",
            LEGEND,
            "Best friends (You can have two commanders if both have this "
            "ability.)",
        ),
        ("Plain Partner", LEGEND, "Partner"),
        "Best Friend A and Plain Partner can't be commanders",
    ),
    # A pairing this code can't read is reported, not called illegal.
    (
        (
            "Rival One",
            LEGEND,
            "Rivalry (You can have two commanders if the other is your rival.)",
        ),
        ("Anyone", LEGEND, ""),
        "can't check that Rival One and Anyone",
    ),
    # A Doctor's companion needs a Time Lord Doctor with no other creature
    # types: not a Star Trek doctor, not a Human Time Lord Doctor.
    (
        ("Companion", LEGEND, "Doctor's companion"),
        ("Star Doctor", "Legendary Creature \u2014 Denobulan Doctor", ""),
        "Companion and Star Doctor can't be commanders",
    ),
    (
        ("Companion", LEGEND, "Doctor's companion"),
        (
            "Half Human",
            "Legendary Creature \u2014 Human Time Lord Doctor",
            "",
        ),
        "Companion and Half Human can't be commanders",
    ),
    (
        ("Companion", LEGEND, "Doctor's companion"),
        ("The Doctor", "Legendary Creature \u2014 Time Lord Doctor", ""),
        "",
    ),
    # Two Backgrounds can't lead together.
    (
        ("Background A", "Legendary Enchantment \u2014 Background", ""),
        ("Background B", "Legendary Enchantment \u2014 Background", ""),
        "Background A and Background B can't be commanders",
    ),
]

# Made-up cards for the "played as" notes: (name, type line, mana value,
# rules text, how the note starts).
NOTE_CASES = [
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
]

# Bracket from Game Changers: (cards in the deck, lowest bracket, counted as
# Game Changers, counted as banned). The lists here are made up: "GC1".."GC7"
# are Game Changers, Mana Vault and Mox Opal are also Permanent Fast Mana,
# "Old Ban" is banned, and "Unbanned" is on both lists as Scryfall shows a
# card on unban day.
FAKE_LISTS = {
    "banned": ["Old Ban", "Unbanned"],
    "game_changers": [
        "GC1",
        "GC2",
        "GC3",
        "GC4",
        "GC5",
        "GC6",
        "GC7",
        "Mana Vault",
        "Mox Opal",
        "Unbanned",
    ],
}
BRACKET_CASES = [
    (["Sol Ring"], 1, 0, 0),
    (["GC1", "GC2", "GC3"], 3, 3, 0),
    (["GC1", "Mana Vault"], 4, 2, 0),  # fast mana: not Bracket 3
    (["GC1", "GC2", "GC3", "GC4"], 4, 4, 0),
    (["GC1", "GC2", "GC3", "GC4", "GC5", "GC6", "GC7"], 5, 7, 0),
    (["GC1", "GC2", "GC3", "GC4", "Mana Vault", "Mox Opal"], 4, 6, 0),
    (["Old Ban", "Sol Ring"], 1, 0, 1),
    (["Unbanned"], 3, 1, 0),  # on both lists: a Game Changer
]


def read_case(
    list_file: str,
    options: dict[str, Any],
    cards: dict[str, scryfall.Card],
    lists: legality.Lists,
) -> dict[str, Any]:
    """Returns what analyze.py would make of a test deck, as plain data."""
    parsed = deckfile.read(os.path.join(DECKS, list_file))
    named = options.get("commander")
    commander = commanders.find_commander(parsed, cards, named)
    overrides = cardsort.read_overrides(
        os.path.join(DECKS, options["overrides"])
        if "overrides" in options
        else None
    )
    entries, profile = classify.build(parsed, cards, commander, overrides)
    names = deckfile.all_names(parsed) + list(named or [])
    companion = commanders.find_companion(parsed, cards, commander)
    return {
        "commander": commander,
        "commander_problem": commanders.commander_problem(
            [cards[name] for name in commander if name in cards]
        ),
        "not_legal": deckbuilding.not_legal(names, cards, TEST_DAY),
        "unreleased": deckbuilding.unreleased(names, cards, TEST_DAY),
        "companion": companion,
        "not_found": sorted({name for name in names if name not in cards}),
        "off_color": deckbuilding.outside_colors(entries, cards, commander)
        if commander
        else [],
        "rules": deckbuilding.deck_rules(
            [cards[name] for name in commander if name in cards]
        )["said"],
        "duplicates": [
            list(found)
            for found in deckbuilding.duplicates(
                entries, cards, commander, parsed
            )
        ],
        "not_modeled": {
            entry["listed_as"]: entry["not_modeled"]
            for entry in entries
            if entry["not_modeled"]
        },
        "legality": legality.check(
            [
                cards[name]["name"]
                for name in names
                if name in cards and name not in companion
            ],
            lists,
            [cards[name]["name"] for name in companion],
        ),
        "profile": classify.fit_to(profile),
        "cards": {
            entry["listed_as"]: " ".join(
                [entry["kind"]]
                + [flag for flag in ("tapped", "fetch") if entry[flag]]
            )
            + f" x{entry['qty']}" * (entry["qty"] > 1)
            for entry in entries
        },
    }


def differences(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Lists what changed in a test deck's results, one line per change."""
    lines = []
    for key in (
        "commander",
        "commander_problem",
        "not_legal",
        "unreleased",
        "companion",
        "not_found",
        "off_color",
        "rules",
        "duplicates",
        "legality",
    ):
        was = expected.get(key, type(actual[key])())
        if was != actual[key]:
            lines.append(f"{key}: {was!r} -> {actual[key]!r}")
    before, after = expected.get("not_modeled", {}), actual["not_modeled"]
    lines += [
        f"{name} not modeled: {before.get(name) or '-'} -> "
        f"{after.get(name) or '-'}"
        for name in sorted(set(before) | set(after))
        if before.get(name) != after.get(name)
    ]
    for key in sorted(set(expected["profile"]) | set(actual["profile"])):
        before, after = expected["profile"].get(key), actual["profile"].get(key)
        if isinstance(before, float) or isinstance(after, float):
            same = (
                before is not None
                and after is not None
                and abs(before - after) < 1e-9
            )
        else:
            same = before == after
        if not same:
            if (
                key == "curve"
                and isinstance(before, dict)
                and isinstance(after, dict)
            ):
                before = {
                    cost: before[cost] for cost in sorted(before, key=int)
                }
                after = {cost: after[cost] for cost in sorted(after, key=int)}
            lines.append(f"profile {key}: {before} -> {after}")
    for name in sorted(set(expected["cards"]) | set(actual["cards"])):
        was, now = expected["cards"].get(name), actual["cards"].get(name)
        if was != now:
            lines.append(
                f"{name}: {was or 'not in deck'} -> {now or 'not in deck'}"
            )
    return lines


def check_card_list(
    label: str, cards_path: str, expected_path: str, update: bool
) -> int:
    """Compares a saved list of cards' sorting with its expected file.

    Args:
        label: The list's name ("coverage", "popular").
        cards_path: Its cards (coverage_cards.json, popular_cards.json).
        expected_path: Its sorting (expected/coverage.tsv, ...).
        update: Save the current sorting as the expected one.

    Returns:
        1 if any card is sorted differently, else 0.
    """
    with open(cards_path, encoding="utf-8") as cards_file:
        cards = json.load(cards_file)
    actual = card_rows.sort_cards(cards)
    if update or not os.path.exists(expected_path):
        card_rows.write_rows(expected_path, actual)
        print(f"saved  {label} ({len(cards)} cards)")
        return 0
    expected = card_rows.read_rows(expected_path)
    lines = card_rows.compare(expected, actual, label, len(cards))
    if not lines:
        print(f"ok     {label}: {len(cards)} cards sorted as before")
        return 0
    print("FAIL   " + lines[0])
    for line in lines[1:]:
        print(line)
    print(
        "    (every_card.py shows what the change does to every card in "
        "the game)"
    )
    return 1


def check_reader() -> int:
    """Checks the reader-only cases. Returns how many failed."""
    failures = 0
    for text, blocks, commander in PARSE_CASES:
        parsed = json.loads(
            json.dumps(deckfile.one_copy_each(deckfile.parse(text)))
        )
        if parsed["blocks"] != blocks or parsed["commander"] != commander:
            failures += 1
            print(
                f"FAIL reading {text!r}:\n    got {parsed}\n    expected "
                f"blocks {blocks}, commander {commander}"
            )
    total = len(PARSE_CASES)
    print(f"reader: {total - failures} of {total} lists read right")
    return failures


# A made-up Archidekt deck (its API's JSON, cut down) with each case the
# link reader handles, and the list it should become.
ARCHIDEKT_DECK = {
    "categories": [
        {"name": "Turn 2 ramp", "includedInDeck": True, "isPremier": True},
        {"name": "Maybeboard", "includedInDeck": False, "isPremier": False},
        {"name": "Ramp", "includedInDeck": True, "isPremier": False},
    ],
    "cards": [
        {"card": {"oracleCard": {"name": "Radha, Heir to Keld"}},
         "categories": ["Turn 2 ramp"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Sol Ring"}},
         "categories": ["Ramp"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Forest"}},
         "categories": None, "quantity": 30},
        {"card": {"oracleCard": {"name": "Cultivate"}},
         "categories": ["Maybeboard", "Ramp"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Kodama's Reach"}},
         "categories": ["Ramp", "Maybeboard"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Lutri, the Spellchaser"}},
         "categories": ["Creature"], "companion": True, "quantity": 1},
        {"card": {"oracleCard": {"name": "Llanowar Elves"}},
         "categories": ["Ramp"], "deletedAt": "2024-01-01", "quantity": 1},
        {"card": {"oracleCard": {"name": "Delver of Secrets // "
                                         "Insectile Aberration"}},
         "categories": ["Commander"], "quantity": "two"},
        {"card": {"oracleCard": {"name": "Mountain\nCommander"}},
         "quantity": 2},
    ],
}  # fmt: skip
ARCHIDEKT_TEXT = (
    "Commander\n1 Radha, Heir to Keld\n"
    "1 Delver of Secrets // Insectile Aberration\n\n"
    "Companion\n1 Lutri, the Spellchaser\n\n"
    "Deck\n1 Sol Ring\n30 Forest\n1 Kodama's Reach\n2 Mountain Commander\n"
)
# Links: (link, the Archidekt deck number in it or None).
LINK_CASES = [
    ("https://archidekt.com/decks/6780851/radhas_explosive", 6780851),
    ("http://www.archidekt.com/decks/42", 42),
    ("https://archidekt.com/api/decks/42/", 42),
    ("https://archidekt.com/decks/42?tab=stats", 42),
    ("https://archidekt.com/decks/42abc", None),
    ("https://archidekt.com.evil.example/decks/42", None),
    ("https://www.moxfield.com/decks/abcDEF", None),
    ("archidekt.com/decks/42", None),
]


# Cards as the card cache holds them, for the release date rule: (name,
# commander legality, printing's release date, whether it's unreleased on
# TEST_DAY).
RELEASE_CASES = [
    # Scryfall sends a basic's newest printing, here from a set not out yet.
    ("Forest", "legal", "2027-04-09", False),
    # A previewed card: not legal until its set comes out.
    ("The Darkhold", "not_legal", "2027-04-09", True),
    ("Sol Ring", "legal", "2026-10-02", False),
    # An Alchemy card: never legal, released long ago.
    ("A-Lantern Bearer", "not_legal", "2022-06-02", False),
    # Banned cards are legal-or-not in the banned list, not here.
    ("Mana Crypt", "banned", "2027-01-01", False),
]


def check_release_dates() -> int:
    """Checks which cards count as unreleased. Returns how many failed."""
    cards = {
        name: {"name": name, "commander_legal": legal, "released_at": day}
        for name, legal, day, _ in RELEASE_CASES
    }
    found = {
        name for name, _ in deckbuilding.unreleased(cards, cards, TEST_DAY)
    }
    failures = 0
    for name, _, _, expected in RELEASE_CASES:
        if (name in found) != expected:
            failures += 1
            print(
                f"FAIL {name}: unreleased {name in found}, expected {expected}"
            )
    total = len(RELEASE_CASES)
    print(f"release dates: {total - failures} of {total} right")
    return failures


def check_console() -> int:
    """Checks a card name prints on a Windows code page. Returns 1 if not.

    Windows sends output that isn't going to a console window (a file, a
    pipe, an IDE) through cp1252, which has no star: "46\u2605" in a
    Moxfield line used to stop a whole run.
    """
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252")
    saved = sys.stdout
    sys.stdout = stream
    try:
        console.utf8_output()
        print("Welcoming Vampire (PVOW) 46\u2605")
        stream.flush()
    except UnicodeEncodeError as error:
        sys.stdout = saved
        print(f"FAIL console: {error}")
        return 1
    finally:
        sys.stdout = saved
    if "\u2605" not in raw.getvalue().decode("utf-8"):
        print("FAIL console: the star didn't come out as UTF-8")
        return 1
    print("console: a star prints on a cp1252 stream")
    return 0


def check_replay_guard() -> int:
    """Checks a runner that fails on averaged results gets its own row.

    The averaged results of several batches are replayed through each sim's
    runner in this process; a runner failing there must leave a "couldn't
    run" row, not stop the run. Returns how many failed.
    """
    deck = {
        "lands": 36,
        "cards": 99,
        "ramp": 0,
        "draw": 0,
        "curve": {},
        "avg": 3.0,
        "commander": 4,
    }

    def fails_on_replay(run: run_sims.SimRun) -> None:
        """Plays like a sim but can't read averaged results."""
        if run.replay is not None:
            raise KeyError("a key averaging dropped")
        run.calls.append({"value": 1.0})

    saved = run_sims.RUNNERS["landsim"]
    run_sims.RUNNERS["landsim"] = fails_on_replay
    try:
        rows = run_sims.run_all(
            deck, games=200, which=["landsim"], log=lambda _: None,
            batches=2, workers=1,
        )  # fmt: skip
    except Exception as error:
        print(f"FAIL replay guard: the run stopped ({error!r})")
        return 1
    finally:
        run_sims.RUNNERS["landsim"] = saved
    if len(rows) != 1 or not rows[0]["answer"].startswith("couldn't run"):
        print(f"FAIL replay guard: got {rows}")
        return 1
    print("replay guard: 1 of 1 right")
    return 0


# Pastes: (the lines typed or piped in, the list read from them).
PASTE_CASES = [
    # Enter twice after the list ends it; what comes after isn't read.
    (["1 Sol Ring\n", "1 Forest\n", "\n", "\n", "1 Island\n"],
     "1 Sol Ring\n1 Forest\n"),
    # One blank line (between the commander and the deck) doesn't.
    (["Commander\n", "1 Atraxa\n", "\n", "1 Sol Ring\n"],
     "Commander\n1 Atraxa\n\n1 Sol Ring\n"),
    # Blank lines before the paste starts are skipped.
    (["\n", "\n", "\n", "1 Sol Ring\n", "\n", "\n"], "1 Sol Ring\n"),
    # Windows line ends, and the end of the input without a blank line.
    (["1 Sol Ring\r\n", "1 Forest"], "1 Sol Ring\n1 Forest\n"),
    ([], ""),
    (["\n", "\n"], ""),
]  # fmt: skip
# Results folder names: (decks given, the folder each one's results go in).
FOLDER_CASES = [
    (["decks/Atraxa.txt", "C:/lists/Atraxa.dek", "Kratos deck.txt"],
     ["Atraxa", "Atraxa_2", "Kratos deck"]),
    (["https://archidekt.com/decks/42/x", "https://moxfield.com/decks/a",
      staging.PASTE], ["archidekt_42", "link", "pasted_2026-12-18_1405"]),
    (["what?.txt", " .txt", "x" * 200 + ".txt"],
     ["what_", "deck", "x" * staging.MAX_NAME]),
]  # fmt: skip


def whole_deck_profile(**changes: Any) -> dict[str, Any]:
    """Returns a made-up deck profile for the whole-deck rows."""
    profile: dict[str, Any] = {
        "lands": 36, "tapped": 4, "fetches": 2, "cards": 99, "ramp": 8,
        "draw": 6, "sol": 1, "rocks": 4, "dorks": 1, "growth": 2, "cult": 0,
        "engine": 2, "draw2": 2, "draw3": 1, "cantrip": 1, "value": 0,
        "curve": {2: 15, 3: 20, 4: 10}, "avg": 3.0, "commander": 4,
        "commander_ability": {},
    }  # fmt: skip
    profile.update(changes)
    return profile


def check_whole_deck() -> int:
    """Checks the whole-deck rows and --as. Returns how many failed.

    The sweep plays 3 fewer to 3 more lands and always the deck itself, even
    when every land enters tapped; a deck with no other spells skips it.
    best-change cuts a land from a flooded deck, and never a tapped land or
    a fetch.
    """
    checks = []
    sims = ["your-deck", "land-sweep"]
    rows = {
        row["folder"]: row
        for row in run_sims.run_all(
            whole_deck_profile(), 200, sims, lambda _: None, batches=1
        )
    }
    checks.append(
        (
            "your deck and the typical deck",
            "/ typical" in rows["your-deck"]["answer"],
        )
    )
    sweep = rows["land-sweep"]["answer"]
    checks.append(
        (
            "33 to 39 lands, yours marked",
            all(f"{lands} lands" in sweep for lands in (33, 34, 35, 37, 38, 39))
            and "36* lands" in sweep,
        )
    )
    tapped = run_sims.run_all(
        whole_deck_profile(lands=12, tapped=10, fetches=2, cards=99),
        200,
        ["land-sweep"],
        lambda _: None,
        batches=1,
    )[0]["answer"]
    checks.append(
        ("every land tapped: the deck still plays", "12* lands" in tapped)
    )
    no_spells = run_sims.run_all(
        whole_deck_profile(curve={}), 200, ["land-sweep"], lambda _: None,
        batches=1,
    )[0]["answer"]  # fmt: skip
    checks.append(("no other spells: skipped", no_spells.startswith("skipped")))
    flooded = run_sims.run_all(
        whole_deck_profile(lands=50, tapped=0, fetches=0, curve={3: 35}),
        400,
        ["best-change"],
        lambda _: None,
        batches=1,
    )[0]
    checks.append(
        (
            "50 lands: the best swap cuts a land",
            flooded["answer"].startswith("cut a land for")
            and float(flooded["value"]) > 0,
        )
    )
    no_basics = run_sims._cuts(
        run_sims.new_run(
            whole_deck_profile(lands=6, tapped=4, fetches=2),
            100,
            lambda _: None,
        )
    )
    checks.append(
        (
            "no basic land: none cut",
            [cut[1] for cut in no_basics] == ["spell", "spell"],
        )
    )
    names = ["Sol Ring", "Exsanguinate"]
    checks.append(
        (
            "--as read",
            analyze.as_overrides(["exsanguinate = spell 6"], names)
            == {"exsanguinate": "spell 6"},
        )
    )
    for bad in ("Nope=rock", "Sol Ring=wizard", "Sol Ring"):
        try:
            analyze.as_overrides([bad], names)
            refused = False
        except SystemExit:
            refused = True
        checks.append((f"--as {bad!r} refused", refused))
    failures = 0
    for name, passed in checks:
        if not passed:
            failures += 1
            print(f"FAIL whole deck: {name}")
    print(f"whole deck: {len(checks) - failures} of {len(checks)} right")
    return failures


# When a saved card is fetched again: (what it is, what differs from a legal
# card released long ago and saved on TEST_DAY, whether it's due).
STALE_CASES: list[tuple[str, dict[str, Any], bool]] = [
    ("saved today", {}, False),
    ("saved 30 days ago", {"fetched_at": "2026-11-17"}, False),
    ("saved 31 days ago", {"fetched_at": "2026-11-16"}, True),
    ("saved before dates were kept", {"fetched_at": ""}, True),
    ("saved with the clock ahead", {"fetched_at": "2031-01-01"}, True),
    (
        "previewed",
        {"commander_legal": "not_legal", "released_at": "2027-02-05"},
        True,
    ),
    (
        "never legal",
        {"commander_legal": "not_legal", "released_at": "2017-12-08"},
        False,
    ),
]


def check_card_cache() -> int:
    """Checks saved cards are refreshed when due. Returns how many failed.

    An old card gets its new wording, once; without internet, or with
    --offline, the saved copy is used; only a name that was never saved
    stops the run. Plays Scryfall with made-up answers and a cache in a
    temporary folder.
    """
    fresh = {
        "name": "Old Card",
        "commander_legal": "legal",
        "released_at": "2010-01-01",
        "fetched_at": TEST_DAY,
    }
    checks = [
        (label, scryfall.stale(fresh | changes, TEST_DAY) == due)
        for label, changes, due in STALE_CASES
    ]
    asked: list[str] = []
    known = {"Old Card"}
    online = True

    def answer(url: str, body: Any = None) -> Any:
        """Answers as Scryfall would: the known cards, reworded."""
        asked.append(url)
        if not online:
            raise urllib.error.URLError("no internet")
        if body is None:
            return None
        names = [wanted["name"] for wanted in body["identifiers"]]
        return {
            "data": [
                {"name": name, "oracle_text": "New wording."}
                for name in names
                if name in known
            ]
        }

    def look_up(*names: str, offline: bool = False) -> tuple[str, int]:
        """Returns (Old Card's text, how many requests that took)."""
        asked.clear()
        found = scryfall.lookup(names, offline=offline, log=lines.append)
        return found["Old Card"]["oracle_text"], len(asked)

    lines: list[str] = []
    old = fresh | {"oracle_text": "Old wording.", "fetched_at": "2020-01-01"}
    saved = scryfall.CACHE, scryfall.get_json
    with tempfile.TemporaryDirectory() as folder:
        scryfall.CACHE = os.path.join(folder, "card_cache.json")
        scryfall.get_json = answer
        try:
            scryfall.save_cache({"Old Card": old})
            checks.append(
                (
                    "--offline keeps the saved copy",
                    look_up("Old Card", offline=True) == ("Old wording.", 0),
                )
            )
            online = False
            checks.append(
                (
                    "no internet: the saved copy, and it says so",
                    look_up("Old Card")[0] == "Old wording."
                    and "using the saved copies" in lines[-1],
                )
            )
            try:
                look_up("Old Card", "New Card")
                stopped = False
            except scryfall.UnreachableError:
                stopped = True
            checks.append(("no internet and a card never saved", stopped))
            online = True
            known.clear()
            checks.append(
                (
                    "a name Scryfall dropped keeps its copy",
                    look_up("Old Card")[0] == "Old wording.",
                )
            )
            known.add("Old Card")
            checks.append(
                ("an old card is reworded", look_up("Old Card")
                 == ("New wording.", 1)),
            )  # fmt: skip
            checks.append(
                ("and then kept", look_up("Old Card") == ("New wording.", 0))
            )
        finally:
            scryfall.CACHE, scryfall.get_json = saved
    failures = 0
    for name, passed in checks:
        if not passed:
            failures += 1
            print(f"FAIL card cache: {name}")
    print(f"card cache: {len(checks) - failures} of {len(checks)} right")
    return failures


def check_failure_paths() -> int:
    """Checks the ways a run fails cleanly. Returns how many failed.

    A sim file that errors while loading isn't kept half-loaded; an
    Archidekt reply of the wrong shape gives a message, not a traceback;
    one deck that hits a bug is skipped and the next one still checked;
    --commander and --as are refused with several decks.
    """
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "broken_sim.py"), "w") as sim_file:
            sim_file.write("raise RuntimeError('half-written sim')\n")
        with contextlib.suppress(RuntimeError):
            run_sims.load(folder, "broken_sim")
        checks.append(("broken sim unloaded", "broken_sim" not in sys.modules))

    def odd_reply(*_: Any, **__: Any) -> io.BytesIO:
        """Stands in for Archidekt answering with a list, not a deck."""
        return io.BytesIO(b"[1, 2]")

    saved_urlopen = urllib.request.urlopen
    urllib.request.urlopen = odd_reply
    try:
        decklinks.fetch("https://archidekt.com/decks/1/x")
        message = ""
    except ValueError as error:
        message = str(error)
    finally:
        urllib.request.urlopen = saved_urlopen
    checks.append(("odd Archidekt reply", "export the deck as text" in message))

    checked: list[str] = []

    def plan_decks(args: argparse.Namespace) -> list[analyze.Deck]:
        """Gives two decks whatever was asked."""
        del args
        return [analyze.Deck("a.txt", "a"), analyze.Deck("b.txt", "b")]

    def check_deck(deck: analyze.Deck, args: argparse.Namespace) -> None:
        """Hits a bug on the first deck, checks the second."""
        del args
        if not checked:
            checked.append(deck.source)
            raise KeyError("a bug")
        checked.append(deck.source)

    saved = analyze.parse_args, analyze.plan_decks, analyze.check_deck
    analyze.parse_args = lambda: argparse.Namespace(explain=[])
    analyze.plan_decks = plan_decks
    analyze.check_deck = check_deck
    output = io.StringIO()
    code: str | int | None = 0
    try:
        with contextlib.redirect_stdout(output):
            analyze.main()
    except SystemExit as error:
        code = error.code
    finally:
        analyze.parse_args, analyze.plan_decks, analyze.check_deck = saved
    checks.append(
        (
            "bug skips one deck",
            checked == ["a.txt", "b.txt"]
            and code == 1
            and "Checked 1 of 2" in output.getvalue(),
        )
    )
    for option, settings in (
        ("--commander", {"commander": ["Atraxa"], "as_": []}),
        ("--as", {"commander": None, "as_": ["Sol Ring=rock"]}),
    ):
        options = argparse.Namespace(overrides=None, **settings)
        try:
            analyze.check_options(options, 2)
            refused = False
        except SystemExit:
            refused = True
        analyze.check_options(options, 1)
        checks.append((f"{option} with two decks", refused))
    failures = 0
    for name, passed in checks:
        if not passed:
            failures += 1
            print(f"FAIL failure paths: {name}")
    print(f"failure paths: {len(checks) - failures} of {len(checks)} right")
    return failures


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
    failures = 0
    for spec, kind, mana_value, tapped in OVERRIDE_CASES:
        entry: classify.Sorted = {"kind": "spell", "mv": 3, "tapped": False}
        try:
            cardsort.apply_override(entry, spec)
            got = (entry["kind"], entry["mv"], entry["tapped"])
        except SystemExit:
            got = (None, None, None)
        if got != (kind, mana_value, tapped):
            failures += 1
            print(f"FAIL override {spec!r}: got {got}")
    total = len(OVERRIDE_CASES)
    print(f"overrides: {total - failures} of {total} right")
    return failures


def check_same_everywhere() -> int:
    """Checks what could differ between machines. Returns how many failed.

    A save waits out a file another program has open (Windows refuses to
    replace it; an antivirus scan or a second run can hold it); batches are
    averaged in seed order whichever finishes first; a sim is only taken
    from sys.modules if it's the right file.
    """
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "cache.json")
        safe_write.json_file(path, {"old": 1})
        with open(path, encoding="utf-8") as held:
            threading.Timer(0.3, held.close).start()
            with contextlib.suppress(PermissionError):
                safe_write.json_file(path, {"new": 1})
        checks.append(
            (
                "save waits out an open file",
                safe_write.read_json(path, {}) == {"new": 1},
            )
        )
    deck = {"lands": 36, "cards": 99, "ramp": 0, "draw": 0, "curve": {},
            "avg": 3.0, "commander": 4}  # fmt: skip
    run = run_sims.new_run(deck, 300, lambda _: None)
    schedule = run_sims._Schedule(
        run, ["landsim"], (3, 100), seeded=True, until_sure=False,
        progress=None,
    )  # fmt: skip
    jobs = schedule.first_jobs()
    for job in reversed(jobs):
        schedule.take(job, [job[4]])
    checks.append(
        (
            "batches in seed order",
            schedule.in_seed_order("landsim") == [[1], [2], [3]],
        )
    )
    curve = run_sims.load("curve", "curve")
    checks.append(("same sim twice", run_sims.load("curve", "curve") is curve))
    sys.modules["landsim"], saved = (
        types.ModuleType("landsim"),
        sys.modules.get("landsim"),
    )
    try:
        run_sims.load(".", "landsim")
        refused = False
    except ImportError:
        refused = True
    finally:
        if saved is None:
            del sys.modules["landsim"]
        else:
            sys.modules["landsim"] = saved
    checks.append(("a different module of the name refused", refused))
    failures = 0
    for name, passed in checks:
        if not passed:
            failures += 1
            print(f"FAIL same everywhere: {name}")
    print(f"same everywhere: {len(checks) - failures} of {len(checks)} right")
    return failures


def timed_paste(bursts: list[tuple[float, str]]) -> tuple[list[str], int]:
    """Feeds text into until_enter through a pipe, as a terminal would.

    Args:
        bursts: (seconds to wait first, text to send), in order; the pipe
            closes after the last.

    Returns:
        The lines until_enter gave, and how many times it hinted.
    """
    read_end, write_end = os.pipe()
    hints: list[int] = []

    def write() -> None:
        """Sends each burst after its wait, then closes the pipe."""
        with os.fdopen(write_end, "w", encoding="utf-8") as pipe:
            for wait, text in bursts:
                time.sleep(wait)
                pipe.write(text)
                pipe.flush()

    writer = threading.Thread(target=write)
    writer.start()
    with os.fdopen(read_end, encoding="utf-8") as stream:
        got = list(
            staging.until_enter(
                stream,
                hint=lambda: hints.append(1),
                enter_pause=0.2,
                min_lines=5,
                quiet=0.5,
            )
        )
        writer.join()
    return got, len(hints)


def check_paste_enter() -> int:
    """Checks that a terminal paste ends at the Enter after it.

    A paste is one burst of lines (a blank line before the commander
    included). A paste with no newline at its end holds its last line back
    until Enter sends it, after a pause: that line is read, and nothing
    after. Slow typing isn't a paste. Returns how many failed.
    """
    cards = "".join(f"1 Card {n}\n" for n in range(6)) + "\n"
    lines = cards.splitlines(keepends=True)
    late = (0.3, "1 Too Late\n")
    slow = [(0.25, "1 A\n"), (0.25, "1 B\n"), (0.25, "1 C\n")]
    checks = [
        (
            "no newline at the end: Enter sends the commander",
            timed_paste([(0, cards), (0.3, "1 Commander\n"), late])
            == ([*lines, "1 Commander\n"], 0),
        ),
        (
            "a newline at the end: Enter sends an empty line",
            timed_paste([(0, cards + "1 Commander\n"), (0.3, "\n"), late])
            == ([*lines, "1 Commander\n", "\n"], 0),
        ),
        (
            "a slow Enter: a reminder, then the commander",
            timed_paste([(0, cards), (0.8, "1 Commander\n"), late])
            == ([*lines, "1 Commander\n"], 1),
        ),
        (
            "slow typing isn't a paste",
            timed_paste(slow * 2) == ([line for _, line in slow * 2], 0),
        ),
    ]
    failures = 0
    for name, passed in checks:
        if not passed:
            failures += 1
            print(f"FAIL paste Enter: {name}")
    print(f"paste Enter: {len(checks) - failures} of {len(checks)} right")
    return failures


def check_staging() -> int:
    """Checks the staging folder, pastes and results folder names.

    Returns:
        How many failed.
    """
    failures = 0
    for lines, expected in PASTE_CASES:
        got = staging.read_paste(lines)
        if got != expected:
            failures += 1
            print(f"FAIL paste {lines!r}: got {got!r}, expected {expected!r}")
    when = datetime.datetime(2026, 12, 18, 14, 5)
    for sources, expected_names in FOLDER_CASES:
        got_names = staging.folder_names(sources, when)
        if got_names != expected_names:
            failures += 1
            print(f"FAIL folders {sources}: got {got_names}")
    with tempfile.TemporaryDirectory() as folder:
        for name in ("b.txt", "A.dek", "c.csv", "README.txt", "notes.md"):
            with open(os.path.join(folder, name), "w") as staged_file:
                staged_file.write("1 Sol Ring\n")
        os.mkdir(os.path.join(folder, "old results.txt"))
        found = [os.path.basename(path) for path in staging.staged(folder)]
        if found != ["A.dek", "b.txt", "c.csv"]:
            failures += 1
            print(f"FAIL staging folder: found {found}")
        if staging.staged(os.path.join(folder, "missing")):
            failures += 1
            print("FAIL a missing staging folder holds decks")
    total = len(PASTE_CASES) + len(FOLDER_CASES) + 2
    print(f"staging: {total - failures} of {total} right")
    return failures


def check_links() -> int:
    """Checks the deck link reader offline. Returns how many failed."""
    failures = 0
    text = decklinks.archidekt_text(ARCHIDEKT_DECK)
    if text != ARCHIDEKT_TEXT:
        failures += 1
        print(f"FAIL Archidekt deck:\n{text}\nexpected:\n{ARCHIDEKT_TEXT}")
    for link, deck_id in LINK_CASES:
        if decklinks.archidekt_id(link) != deck_id:
            failures += 1
            print(f"FAIL link {link}: expected deck {deck_id}")
    if "More, then Export" not in decklinks.cannot_read(LINK_CASES[6][0]):
        failures += 1
        print("FAIL the Moxfield link doesn't say how to export")
    total = len(LINK_CASES) + 2
    print(f"links: {total - failures} of {total} read right")
    return failures


def check_rules() -> int:
    """Checks the made-up deck-building rules. Returns how many failed."""
    failures = 0
    for text, read, unknown in RULE_CASES:
        rules = deckbuilding.deck_rules(
            [{"name": "Testcard", "oracle_text": text}]
        )
        if len(rules["said"]) != read or bool(rules["unknown"]) != unknown:
            failures += 1
            print(
                f"FAIL deck rule {text!r}:\n    read {rules['said']}, unknown "
                f"{rules['unknown']}; expected {read} read, unknown {unknown}"
            )
    failures += check_chosen_color()
    total = len(RULE_CASES) + 1
    print(f"deck rules: {total - failures} of {total} read right")
    return failures


def check_chosen_color() -> int:
    """Checks that a chosen color allows one more color, not two.

    A colorless commander that chooses a color, with two green cards and a
    red one: green is chosen (most cards need it), so only the red card is
    outside the colors. Returns 1 if that's wrong, else 0.
    """
    cards = {
        "Testcard": {
            "name": "Testcard",
            "type_line": "Legendary Creature \u2014 Shapeshifter",
            "oracle_text": "If Testcard is your commander, choose a color "
            "before the game begins. Testcard is the chosen color.",
            "color_identity": [],
        },
    }
    entries = []
    for name, color in (("Elf A", "G"), ("Elf B", "G"), ("Goblin", "R")):
        cards[name] = {"name": name, "type_line": "Creature", "oracle_text": ""}
        entries.append(
            {"listed_as": name, "name": name, "card_colors": [color], "qty": 1,
             "mv": 1}
        )  # fmt: skip
    outside = deckbuilding.outside_colors(entries, cards, ["Testcard"])
    if outside != ["Goblin"]:
        print(f"FAIL chosen color: outside {outside}, expected ['Goblin']")
        return 1
    return 0


def check_few_basics() -> int:
    """Checks when a "two or more basic lands" land is counted tapped.

    Prairie Stream with 7 basics of 36 lands is tapped; with 19 of 36 (more
    than half) it isn't; an override keeps it untapped. Returns how many
    failed.
    """
    with open(CARDS, encoding="utf-8") as cards_file:
        saved = json.load(cards_file)
    names = ("Prairie Stream", "Plains", "Island", "Command Tower")
    cards = {name: saved[name] for name in names}
    cases = [
        ("7 basics of 36", 7, None, True),
        ("19 basics of 36", 19, None, False),
        ("7 basics, overridden", 7, "land", False),
    ]
    failures = 0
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
            failures += 1
            print(f"FAIL few basics, {label}: tapped {stream['tapped']}")
    print(f"few basics: {len(cases) - failures} of {len(cases)} right")
    return failures


def made_up_card(
    name: str, type_line: str, mana_value: int, text: str
) -> scryfall.Card:
    """Returns a made-up card as Scryfall would send it."""
    return {
        "name": name,
        "type_line": type_line,
        "cmc": mana_value,
        "mana_cost": "",
        "oracle_text": text,
        "faces": [],
        "layout": "normal",
    }


def check_made_up_cards() -> int:
    """Checks the made-up cards. Returns how many failed."""
    failures = 0
    for name, type_line, mana_value, text, kind in CARD_CASES:
        result = cardsort.classify_card(
            made_up_card(name, type_line, mana_value, text)
        )
        # A land's kind names its flags too: "land tapped fetch"; "land" is
        # untapped and finds nothing.
        got = result["kind"]
        if kind.split()[0] == "land":
            got += "".join(
                f" {flag}" for flag in ("tapped", "fetch") if result[flag]
            )
        if got != kind:
            failures += 1
            print(
                f"FAIL card {name!r}: {got} ({result['why']}), expected {kind}"
            )
    for name, type_line, mana_value, text, note in NOTE_CASES:
        card = made_up_card(name, type_line, mana_value, text)
        got = notes.not_modeled(card, cardsort.classify_card(card)["kind"])
        if not got.startswith(note):
            failures += 1
            print(f"FAIL note for {name!r}: {got!r}, expected {note!r}...")
    failures += check_commander_notes()
    total = len(CARD_CASES) + len(NOTE_CASES) + len(COMMANDER_CASES)
    print(f"made-up cards: {total - failures} of {total} sorted right")
    return failures


# Made-up commanders: (name, rules text, keywords, the ability read, how the
# last note starts).
COMMANDER_CASES = [
    # Mana as big as its power starts at 1 (Helga, Skittish Seer).
    (
        "Growing Mana",
        "{T}: Add X mana of any one color, where X is this creature's power.",
        [],
        {"mana": 1},
        "Growing Mana adds 1 mana",
    ),
    # Its own affinity: the sims cast it at full cost (Witherbloom).
    (
        "Cheap Dragon",
        "Affinity for creatures\nFlying",
        ["Affinity", "Flying"],
        {},
        "Cheap Dragon can cost less than its mana value (affinity)",
    ),
    # Mana the sims have no card for (Vivi Ornitier, Kinnan).
    (
        "Odd Mana",
        "{0}: Add X mana of any one color, where X is this creature's "
        "power. Activate only during your turn.",
        [],
        {},
        "Odd Mana makes mana in a way the sims don't play",
    ),
]


def check_commander_notes() -> int:
    """Checks the made-up commanders' abilities. Returns how many failed."""
    failures = 0
    for name, text, keywords, ability, note in COMMANDER_CASES:
        card = made_up_card(name, "Legendary Creature \u2014 Elf", 4, text)
        card["keywords"] = keywords
        got, lines = abilities.commander_ability([card])
        if got != ability or not (lines and lines[-1].startswith(note)):
            failures += 1
            print(f"FAIL commander {name!r}: {got} {lines}")
    return failures


# Made-up commander pairs and what they do: (first, second, the ability
# read), each card (name, type line, mana value, rules text).
PAIR_ABILITY_CASES = [
    # One exiles cards the other lets you play (Pako and Haldan): a card a
    # turn once both are out.
    (
        (
            "Top Exiler",
            "Legendary Creature \u2014 Dog",
            5,
            "Partner with Card Friend\nWhenever this creature attacks, "
            "exile the top card of each player's library.",
        ),
        (
            "Card Friend",
            "Legendary Creature \u2014 Human",
            3,
            "Partner with Top Exiler\nYou may cast spells from among cards "
            "exiled with Top Exiler.",
        ),
        {"partner": {"cost": 3}, "together": {"draws": 1}},
    ),
    # A Background's gift is the commander's (Folk Hero, Candlekeep Sage).
    (
        (
            "Plain Hero",
            "Legendary Creature \u2014 Human",
            4,
            "Choose a Background",
        ),
        (
            "Bookish Past",
            "Legendary Enchantment \u2014 Background",
            2,
            'Commander creatures you own have "Whenever this creature '
            'attacks, draw a card."',
        ),
        {"partner": {"cost": 2}, "together": {"draws": 1}},
    ),
    # A Background costlier than its commander: the commander (and its own
    # ability) is the cheaper one, cast at its own cost.
    (
        (
            "Cheap Hero",
            "Legendary Creature \u2014 Elf",
            2,
            "Choose a Background\n{T}: Add {G}.",
        ),
        (
            "Pricey Past",
            "Legendary Enchantment \u2014 Background",
            3,
            "Commander creatures you own get +1/+1.",
        ),
        {"partner": {"mana": 1, "cost": 2}},
    ),
    # Plain partners keep their own: the costlier one's, then the other's.
    (
        (
            "Draws A",
            "Legendary Creature \u2014 Elf",
            4,
            "Partner\nAt the beginning of your upkeep, draw a card.",
        ),
        (
            "Mana B",
            "Legendary Creature \u2014 Elf",
            2,
            "Partner\n{T}: Add {G}.",
        ),
        {"draws": 1, "partner": {"cost": 2, "mana": 1}},
    ),
]


def check_pair_abilities() -> int:
    """Checks what made-up pairs do, and that the engine casts each.

    Returns:
        How many failed.
    """
    failures = 0
    for first, second, ability in PAIR_ABILITY_CASES:
        got, lines = abilities.commander_ability(
            [made_up_card(*first), made_up_card(*second)]
        )
        if got != ability:
            failures += 1
            print(f"FAIL pair {first[0]} + {second[0]}: {got} {lines}")
    # Seven lands in hand, lands below: the 3-mana partner comes down on
    # turn 3, the 5-mana one on turn 5, which is the pair's turn.
    curve = run_sims.load("curve", "curve")
    land = (curve.LAND, 0)
    game = curve.play(
        [land] * 7, [land] * 30, 5, cmdr_ability={"partner": {"cost": 3}}
    )
    if game["cmdr_turn"] != 5 or game["spent"][2] != 3:
        failures += 1
        print(
            f"FAIL pair in curve.play: turn {game['cmdr_turn']}, spent "
            f"{game['spent'][:5]}"
        )
    failures += check_pair_in_colorsim(curve)
    total = len(PAIR_ABILITY_CASES) + 3
    print(f"commander pairs: {total - failures} of {total} right")
    return failures


# Games the missing color sim plays against curve.play with a partner.
PAIR_GAMES = 500
# The results colorsim.play and curve.play share (check_same.py's).
SAME_KEYS = (
    "lands",
    "mana",
    "spent",
    "wasted",
    "drawn",
    "gas",
    "discards",
    "missed",
    "empty",
    "cast",
    "idle",
    "dead",
    "land_draws",
    "cmdr_turn",
    "thinned",
)


def check_pair_in_colorsim(curve: types.ModuleType) -> int:
    """Checks the missing color sim's two commanders.

    With no colors it plays the same games as curve.play with the same
    partner (as check_same.py does for one commander); with colors, a
    partner whose color your lands can't make is never cast.

    Args:
        curve: The curve engine, loaded.

    Returns:
        How many failed (of 2).
    """
    colorsim = run_sims.load("missing-color", "colorsim")
    failures = 0
    base = curve.build_deck(36, curve.ramp_mix(8), curve.draw_mix(10))
    plain = colorsim.plain_deck(base)
    deal, deal_again = random.Random(5), random.Random(5)
    search, search_again = random.Random(9), random.Random(9)
    for number in range(PAIR_GAMES):
        hand, library, _ = curve.mulligan(base, deal)
        one = curve.play(
            hand,
            library,
            5,
            search_rng=search,
            cmdr_ability={"partner": {"cost": 3}},
        )
        hand, library, _ = colorsim.mulligan(plain, deal_again, 0)
        other = colorsim.play(
            hand,
            library,
            5,
            cmdr_colors="",
            deck_colors="*",
            search_rng=search_again,
            partner=(3, ""),
        )
        different = [key for key in SAME_KEYS if one[key] != other[key]]
        if different:
            failures += 1
            print(f"FAIL colorsim pair, game {number}: {different} differ")
            break
    forest = (colorsim.LAND, 0, "G")
    game = colorsim.play(
        [forest] * 7, [forest] * 30, 3, cmdr_colors="G", partner=(2, "U")
    )
    if game["cmdr_turn"] != colorsim.TURNS + 1:
        failures += 1
        print("FAIL colorsim pair: a blue partner cast with only Forests")
    return failures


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
    """Checks what --explain says about made-up cards. Returns failures."""
    failures = 0
    for name, type_line, mana_value, text, colors, wanted in EXPLAIN_CASES:
        card = made_up_card(name, type_line, mana_value, text)
        card["produced_mana"] = colors
        lines = [line.strip() for line in explain.card_lines(card)]
        missing = [
            want
            for want in wanted
            if not any(line.startswith(want) for line in lines)
        ]
        if missing:
            failures += 1
            print(f"FAIL explain {name!r}: no line starting {missing}")
    print(
        f"explain: {len(EXPLAIN_CASES) - failures} of {len(EXPLAIN_CASES)} "
        "right"
    )
    return failures


def check_pinned_check() -> int:
    """Checks every_card.py's weekly rewording check on made-up cards.

    A card reworded the same way passes, one whose new wording sorts
    differently fails, and so does a pinned card that's gone.

    Returns:
        1 if the check got any of them wrong, else 0.
    """
    land = made_up_card(
        "Grove", "Land", 0, "This land enters tapped.\n{T}: Add {G}."
    )
    land["produced_mana"] = ["G"]
    value = made_up_card(
        "Scout",
        "Creature \u2014 Elf",
        3,
        "When this creature enters the battlefield, draw a card.",
    )
    gone = made_up_card("Old Name", "Instant", 1, "Draw a card.")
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


def read_judgments() -> list[list[str]]:
    """Reads judgments.tsv: [card, how it sorts, note, why] for each line."""
    with open(JUDGMENTS, encoding="utf-8") as judged:
        return [
            line.rstrip("\n").split("\t")
            for line in judged
            if line.strip() and not line.startswith("#")
        ]


def check_judgments() -> int:
    """Checks the cards sorted a certain way on purpose (judgments.tsv).

    A card that sorts differently fails with the reason it was decided, so
    a rule fix can't quietly undo a judgment call.

    Returns:
        How many failed.
    """
    cards: dict[str, scryfall.Card] = {}
    for path in (COVERAGE, POPULAR, JUDGED):
        with open(path, encoding="utf-8") as saved:
            cards.update(json.load(saved))
    judgments = read_judgments()
    failures = 0
    for fields in judgments:
        if len(fields) != 4:
            failures += 1
            print(f"FAIL judgments.tsv: not 4 tab-separated columns: {fields}")
            continue
        name, decided, note, why = fields
        if name not in cards:
            failures += 1
            print(
                f"FAIL judgment {name!r}: no card data; run python "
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
            failures += 1
            print(
                f"FAIL judgment {name!r}: {'; '.join(wrong)}. Decided on "
                f"purpose: {why}"
            )
    print(
        f"judgments: {len(judgments) - failures} of {len(judgments)} sorted "
        "as decided"
    )
    return failures


def check_pairings() -> int:
    """Checks the made-up commander pairs. Returns how many failed."""
    failures = 0
    for first, second, answer in PAIRING_CASES:
        cards = [
            made_up_card(name, type_line, 3, text)
            for name, type_line, text in (first, second)
        ]
        got = commanders.commander_problem(cards)
        if not got.startswith(answer) or (not answer and got):
            failures += 1
            print(
                f"FAIL pairing {first[0]} + {second[0]}: {got!r}, expected "
                f"{answer or 'no problem'!r}"
            )
    total = len(PAIRING_CASES)
    print(f"pairings: {total - failures} of {total} right")
    return failures


def check_brackets() -> int:
    """Checks brackets from the made-up lists. Returns how many failed."""
    failures = 0
    for deck, bracket, changers, banned in BRACKET_CASES:
        result = legality.check(deck, FAKE_LISTS)
        got = (
            result["bracket"],
            len(result["game_changers"]),
            len(result["banned"]),
        )
        if got != (bracket, changers, banned):
            failures += 1
            print(
                f"FAIL bracket for {deck}: got {result}; expected Bracket "
                f"{bracket}, {changers} Game Changers, {banned} banned"
            )
    # The report names the cards behind the bracket.
    reasons = legality.check(["GC1", "Mana Vault"], FAKE_LISTS)["reasons"]
    if reasons != [
        "Not Bracket 3: Mana Vault is Permanent Fast Mana, which it doesn't "
        "allow.",
        "Not Brackets 1-2: they allow no Game Changers; you have 2 "
        "(GC1, Mana Vault).",
    ]:
        failures += 1
        print(f"FAIL bracket reasons: got {reasons}")
    total = len(BRACKET_CASES) + 1
    print(f"brackets: {total - failures} of {total} right")
    return failures


def sim_row(folder: str, details: dict[str, Any], **row: Any) -> dict[str, Any]:
    """Returns a made-up sim row, as run_sims.run_all gives it."""
    return {
        "folder": folder,
        "question": f"the {folder} question",
        "answer": f"the {folder} answer",
        "value": row.get("value", ""),
        "value_label": row.get("value_label", ""),
        "margin": row.get("margin", ""),
        "games": row.get("games", ""),
        "details": details,
    }


def plan_cards(changes: dict[str, Any]) -> int:
    """Returns how many cards a plan's deck has, lands to spells."""
    return int(
        changes["lands"]
        + sum(changes["ramp"].values())
        + sum(changes["draw"].values())
        + sum(changes["curve"].values())
    )


def check_plan() -> int:
    """Checks the plan sim and the vital signs. Returns how many failed.

    Every plan keeps the deck's size and never cuts more of a kind than the
    deck has; green ramp is tried only in a green deck; the plan's row
    survives batches; and the vital signs' verdicts and the plan's card
    names follow the rules in health.py.
    """
    checks: list[tuple[str, bool]] = []
    # The last deck has more fetches than tapped lands (Ur-Dragon's).
    for colors, tapped, fetches in (("G", 4, 2), ("WU", 4, 2), ("G", 2, 10)):
        deck = whole_deck_profile(colors=colors, tapped=tapped, fetches=fetches)
        run = run_sims.new_run(deck, 100, lambda _: None)
        sim = run.load("curve", "curve")
        moves = run_sims._plan_moves(run, sim)
        size = plan_cards(
            {
                "lands": deck["lands"],
                "ramp": run.ramp_counts(sim),
                "draw": run.draw_counts(sim),
                "curve": run.spell_curve or {},
            }
        )
        made = [
            changes
            for plan in run_sims._plans(moves)
            if (changes := run_sims._planned(run, sim, plan)) is not None
        ]
        checks += [
            (
                f"{colors}, {fetches} fetches: every plan keeps {size} cards",
                bool(made)
                and all(plan_cards(changes) == size for changes in made),
            ),
            (
                f"{colors}, {fetches} fetches: green ramp only in green",
                any(move["add"] == "dork" for move in moves) == (colors == "G"),
            ),
        ]
    rows = run_sims.run_all(
        whole_deck_profile(colors="G"),
        games=400,
        which=["plan"],
        log=lambda _: None,
        batches=2,
        workers=1,
    )
    details = rows[0]["details"]
    checks.append(
        (
            "the plan row survives batches",
            bool(details.get("plans"))
            and "idle_t2_t4" in details["yours"]
            and isinstance(rows[0]["value"], float),
        )
    )
    empty_hand = health.SIGNS[[s.key for s in health.SIGNS].index("empty_t8")]
    entries: list[classify.Entry] = [
        {"name": "Forest", "kind": "land", "mv": 0},
        {"name": "Temple of Plenty", "kind": "land", "mv": 0, "tapped": True},
        {"name": "Chromatic Lantern", "kind": "rock", "mv": 3},
        {"name": "Arcane Signet", "kind": "rock", "mv": 2},
    ]
    benchmark = dict.fromkeys(health.SIGN_KEYS, 0.3)
    checks += [
        ("same as the benchmark is healthy",
         health.status(empty_hand, 0.3, 0.3) == health.HEALTHY),
        ("a little worse is worth a look",
         health.status(empty_hand, 0.4, 0.3) == health.WATCH),
        ("much worse needs work",
         health.status(empty_hand, 0.6, 0.3) == health.WORK),
        ("no shortfall at the benchmark",
         health.shortfall(benchmark, benchmark) == 0.0),
        ("a land cut names the basic",
         health.cut_words({"what": "land"}, 2, entries)
         == "2 basic lands (Forest)"),
        ("a ramp cut names the priciest",
         health.cut_words({"what": "ramp", "kind": "rock"}, 1, entries)
         == "Chromatic Lantern (your priciest mana rock)"),
        ("a ramp cut of the whole kind says so",
         health.cut_words({"what": "ramp", "kind": "rock"}, 2, entries)
         == "Arcane Signet and Chromatic Lantern (all your mana rocks)"),
        ("examples leave out cards in the deck",
         "Arcane Signet" not in health.add_words(
             "rock", 2, "G", {"arcane signet"})),
    ]  # fmt: skip
    failures = 0
    for label, passed in checks:
        if not passed:
            failures += 1
            print(f"FAIL plan: {label}")
    print(f"plan: {len(checks) - failures} of {len(checks)} right")
    return failures


def plan_row(worth: float) -> dict[str, Any]:
    """Returns a made-up plan row: a deck that runs out of cards."""
    benchmark = dict.fromkeys(run_sims.GAME_STATS, 0.2)
    yours = {**benchmark, "empty_t8": 0.7}
    after = {**benchmark, "empty_t8": 0.3}
    steps = [
        {"cut": {"what": "land"}, "add": "draw2", "count": 2},
        {"cut": {"what": "tapped"}, "add": "lands", "count": 2},
    ]
    return sim_row(
        "plan",
        {
            "standard": benchmark,
            "yours": yours,
            "shortfall": 4.0,
            "worth": worth,
            "most_cards": 4,
            "tried": 10,
            "plans": [
                {"steps": steps, "cards": 4, "shortfall": 1.0, "result": after}
            ],
        },
    )


def check_report() -> int:
    """Checks report.html builds from any rows, with the right verdicts.

    The page must build with the sims skipped, with every sim's row empty
    (it couldn't run), and with one --sims pick; a card name is escaped;
    and a hand's verdict follows its numbers and margin.

    Returns:
        How many checks failed.
    """
    profile = whole_deck_profile(commander_names=["<Odd> Name"])
    entries: list[classify.Entry] = [
        {"name": "<Odd> Name", "qty": 1, "mv": 4, "kind": "other"}
    ]
    empty = [sim_row(folder, {}) for folder in run_sims.SIMS]
    hand = sim_row(
        "two-land-hand", {"keep": 30.0, "mulligan": 28.0}, margin=0.4
    )
    close = sim_row("two-land-hand", {"keep": 30.0, "mulligan": 29.9})
    unsure = sim_row(
        "two-land-hand", {"keep": 30.0, "mulligan": 29.0}, margin=1.5
    )
    checks: list[tuple[str, bool]] = []
    for label, rows in [
        ("sims skipped", None),
        ("every sim empty", empty),
        ("one hand sim", [hand]),
    ]:
        try:
            page = html_report.build(
                "deck", "deck.txt", ["a line"], rows, entries, profile, None
            )
        except Exception as error:
            checks.append((f"builds with {label}: {error!r}", False))
            continue
        checks.append((f"builds with {label}", page.endswith("</html>\n")))
        checks.append(
            (
                f"no script or raw name with {label}",
                "<script" not in page and "<Odd>" not in page,
            )
        )
    plan_page, no_plan_page = (
        html_report.build(
            "deck",
            "deck.txt",
            ["a line"],
            [plan_row(worth)],
            [*entries, {"name": "Forest", "kind": "land", "mv": 0}],
            profile,
            None,
        )
        for worth in (0.3, 9.0)
    )
    checks += [
        ("the plan names a basic land", "basic lands (Forest)" in plan_page),
        ("a sign that's off needs work", "Needs work" in plan_page),
        ("a plan that helps little isn't made",
         'id="plan"' in no_plan_page and "Forest)" not in no_plan_page),
    ]  # fmt: skip
    checks += [
        ("a clear gain keeps", advice.keep_or_mulligan(hand) == "Keep"),
        ("a tiny gain is close", advice.keep_or_mulligan(close) == "Either"),
        (
            "a gain inside its margin is too close",
            advice.keep_or_mulligan(unsure) == "Either",
        ),
        ("no verdict for an empty row", advice.findings(
            {row["folder"]: row for row in empty}, list(run_sims.SIMS)
        ) == []),
    ]  # fmt: skip
    failures = 0
    for label, passed in checks:
        if not passed:
            failures += 1
            print(f"FAIL report: {label}")
    print(f"report: {len(checks) - failures} of {len(checks)} right")
    return failures


def check_decks(
    cards: dict[str, scryfall.Card], lists: legality.Lists, update: bool
) -> int:
    """Checks every test deck against expected/. Returns how many changed."""
    failures = 0
    os.makedirs(EXPECTED, exist_ok=True)
    for case, (list_file, options) in CASES.items():
        actual = json.loads(
            json.dumps(read_case(list_file, options, cards, lists))
        )
        path = os.path.join(EXPECTED, case + ".json")
        if update or not os.path.exists(path):
            with open(
                path, "w", encoding="utf-8", newline="\n"
            ) as expected_file:
                json.dump(
                    actual,
                    expected_file,
                    indent=1,
                    ensure_ascii=False,
                    sort_keys=True,
                )
                expected_file.write("\n")
            print(f"saved  {case}")
            continue
        with open(path, encoding="utf-8") as expected_file:
            expected = json.load(expected_file)
        changes = differences(expected, actual)
        if changes:
            failures += 1
            print(f"FAIL   {case}:")
            for line in changes:
                print("    " + line)
        else:
            print(f"ok     {case}")
    return failures


def main() -> None:
    """Runs every check; exits with 1 if any failed."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--update", action="store_true", help="accept the current results"
    )
    parser.add_argument(
        "--save-cards",
        action="store_true",
        help="rebuild cards.json from the Scryfall cache",
    )
    args = parser.parse_args()
    if args.save_cards:
        save_cards()
    with open(CARDS, encoding="utf-8") as cards_file:
        cards = json.load(cards_file)
    with open(LISTS, encoding="utf-8") as lists_file:
        lists = json.load(lists_file)

    failures = (
        check_reader()
        + check_links()
        + check_staging()
        + check_paste_enter()
        + check_few_basics()
        + check_failure_paths()
        + check_whole_deck()
        + check_same_everywhere()
        + check_overrides()
        + check_release_dates()
        + check_card_cache()
        + check_console()
        + check_replay_guard()
        + check_rules()
        + check_made_up_cards()
        + check_pairings()
        + check_pair_abilities()
        + check_explain()
        + check_pinned_check()
        + check_judgments()
        + check_brackets()
        + check_plan()
        + check_report()
        + check_decks(cards, lists, args.update)
    )
    failures += check_card_list(
        "coverage", COVERAGE, COVERAGE_EXPECTED, args.update
    )
    failures += check_card_list(
        "popular", POPULAR, POPULAR_EXPECTED, args.update
    )
    if failures:
        print(
            f"\n{failures} failed. If the new results are right: "
            f"python tests/check.py --update"
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
