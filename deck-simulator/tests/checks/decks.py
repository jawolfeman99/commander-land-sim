"""Checks the test decks and pinned cards against what they sorted as before.

The expected results are in tests/expected/: check.py --update saves the
current ones, to read in the diff and commit with the change that moved them.

The test decks' are in expected/decks/, a file for each topic (TOPICS), with
a line for each thing known about a deck:

    atraxa_arena<TAB>Arcane Signet<TAB>rock

They're grouped by topic, not by deck, so teaching the simulator something
new about decks changes one file, and each line of the diff names its deck.
Facts a deck has nothing for (no banned cards, no fetch lands) are left out.
"""

import json
import os
from typing import Any

from modules import (
    cardsort,
    classify,
    commanders,
    deckbuilding,
    deckfile,
    decklist,
    legality,
    scryfall,
)
from tests import card_rows
from tests.checks import support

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

# Each file in expected/decks/, and what it says about a deck.
TOPICS = {
    "cards": "the kind each card is sorted as",
    "notes": "what the sims don't play of each card",
    "commanders": "who leads the deck, what they do and what they change",
    "counts": "the numbers the sims read (classify.Profile)",
    "rules": "the rules it breaks, and its bracket",
}
# A deck's facts on one topic: {what: value}, before they're written as text.
Facts = dict[str, Any]
# A topic's file: {(deck, what): value as text}.
Lines = dict[tuple[str, str], str]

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


def deck_names() -> list[str]:
    """Returns every card name in the test decks, sorted."""
    names: set[str] = set()
    for list_file, options in CASES.values():
        parsed = deckfile.read(os.path.join(support.DECKS, list_file))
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
    with open(support.CARDS, "w", encoding="utf-8", newline="\n") as cards_file:
        json.dump(
            slim, cards_file, indent=1, ensure_ascii=False, sort_keys=True
        )
        cards_file.write("\n")
    print(f"wrote {len(slim)} cards to {os.path.relpath(support.CARDS)}")


def read_case(
    list_file: str,
    options: dict[str, Any],
    cards: dict[str, scryfall.Card],
    lists: legality.Lists,
) -> dict[str, Facts]:
    """Returns what analyze.py would make of a test deck, by topic."""
    parsed = deckfile.read(os.path.join(support.DECKS, list_file))
    named = options.get("commander")
    commander = commanders.find_commander(parsed, cards, named)
    overrides = cardsort.read_overrides(
        os.path.join(support.DECKS, options["overrides"])
        if "overrides" in options
        else None
    )
    entries, profile = classify.build(parsed, cards, commander, overrides)
    names = deckfile.all_names(parsed) + list(named or [])
    companion = commanders.find_companion(parsed, cards, commander)
    leaders = [cards[name] for name in commander if name in cards]
    problem = commanders.commander_problem(leaders)
    counts = classify.fit_to(profile)
    legal = legality.check(
        [
            cards[name]["name"]
            for name in names
            if name in cards and name not in companion
        ],
        lists,
        [cards[name]["name"] for name in companion],
    )
    return {
        "cards": {
            entry["listed_as"]: " ".join(
                [entry["kind"]]
                + [flag for flag in ("tapped", "fetch") if entry[flag]]
            )
            + f" x{entry['qty']}" * (entry["qty"] > 1)
            for entry in entries
        },
        "notes": {
            entry["listed_as"]: entry["not_modeled"] for entry in entries
        },
        "commanders": {
            "commander": commander,
            "commander_problem": problem.text if problem else "",
            "companion": companion,
            "deck_rules": deckbuilding.deck_rules(leaders)["said"],
            **{
                key: value
                for key, value in counts.items()
                if key.startswith("commander_")
            },
        },
        "counts": {
            key: value
            for key, value in counts.items()
            if not key.startswith("commander_")
        },
        "rules": {
            "not_found": sorted({name for name in names if name not in cards}),
            "not_legal": deckbuilding.not_legal(names, cards, support.TEST_DAY),
            "unreleased": deckbuilding.unreleased(
                names, cards, support.TEST_DAY
            ),
            "off_color": deckbuilding.outside_colors(entries, cards, commander)
            if commander
            else [],
            "duplicates": deckbuilding.duplicates(
                entries, cards, commander, parsed
            ),
            **legal,
        },
    }


def as_text(value: Any) -> str:
    """Writes a fact for its line: a word as it is, anything else as JSON."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _topic_file(topic: str) -> str:
    """Returns the path of a topic's expected results."""
    return os.path.join(support.EXPECTED_DECKS, topic + ".tsv")


def _read_lines(path: str) -> Lines:
    """Reads a topic's file; one that isn't there yet has no lines."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as saved:
        cells = [line.rstrip("\n").split("\t") for line in saved]
    return {(deck, what): value for deck, what, value in cells}


def _write_lines(path: str, lines: Lines) -> None:
    """Writes a topic's file, a deck's lines together."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as saved:
        for (deck, what), value in sorted(lines.items()):
            saved.write(f"{deck}\t{what}\t{value}\n")


def differences(expected: Lines, actual: Lines) -> dict[str, list[str]]:
    """Lists what changed on one topic: {deck: a line for each change}."""
    changes: dict[str, list[str]] = {}
    for deck, what in sorted(expected.keys() | actual.keys()):
        was, now = expected.get((deck, what)), actual.get((deck, what))
        if was != now:
            changes.setdefault(deck, []).append(
                f"{what}: {was or '-'} -> {now or '-'}"
            )
    return changes


def check_decklists() -> int:
    """Checks decklist.txt, grouped by card type, reads back as the same deck.

    Every test deck is written out that way and read again: the commander,
    the companion and every card's count must come back.
    """
    cards = support.read_json(support.CARDS)
    results = support.Results("decklists by type")
    for case, (list_file, options) in CASES.items():
        parsed = deckfile.read(os.path.join(support.DECKS, list_file))
        parsed["name"] = "My Deck"
        parsed["url"] = "https://moxfield.com/decks/a"
        commander = commanders.find_commander(
            parsed, cards, options.get("commander")
        )
        companion = commanders.find_companion(parsed, cards, commander)
        entries, _ = classify.build(parsed, cards, commander)
        deck = decklist.build(parsed, cards, commander, companion, entries)
        again = deckfile.parse(decklist.as_text(deck))
        got = (
            again.get("name"),
            again.get("url"),
            commanders.find_commander(again, cards),
            sorted(set(again["companion"])),
            _counts(again, set()),
        )
        wanted = (
            parsed["name"],
            parsed["url"],
            commander,
            sorted(set(companion)),
            _counts(parsed, {*commander, *companion}),
        )
        for was, now in zip(wanted, got, strict=True):
            if was != now:
                results.fail(f"{case}: {was} came back as {now}")
    titles = {
        "Legendary Planeswalker \u2014 Grist": "Planeswalkers",
        "Artifact Land": "Lands",
        "Artifact Creature \u2014 Golem": "Creatures",
        "Creature \u2014 Elf // Land": "Creatures",
        "Tribal Instant \u2014 Goblin": "Instants",
        "Stickers": decklist.OTHER,
    }
    for type_line, title in titles.items():
        got_title = decklist.heading(
            support.made_up_card("Card", type_line, 1, "")
        )
        if got_title != title:
            results.fail(f"{type_line} is under {got_title}")
    return results.finish(len(CASES) + len(titles))


def _counts(parsed: deckfile.ParsedList, left_out: set[str]) -> dict[str, int]:
    """Counts a list's copies of each card, but for the ones left out."""
    counts: dict[str, int] = {}
    for block in parsed["blocks"]:
        for count, name in block:
            if name not in left_out:
                counts[name] = counts.get(name, 0) + count
    return counts


def check_decks(update: bool) -> int:
    """Checks every test deck reads, sorts and counts as in expected/decks/."""
    actual = _all_lines()
    if update:
        for topic, lines in actual.items():
            _write_lines(_topic_file(topic), lines)
        print(f"saved  decks ({len(CASES)} decks)")
        return 0
    expected = {topic: _read_lines(_topic_file(topic)) for topic in TOPICS}
    saved = {deck for lines in expected.values() for deck, _ in lines}
    failed = saved ^ set(CASES)
    for deck in sorted(failed):
        why = "no results saved yet" if deck in CASES else "isn't in CASES"
        print(f"FAIL   {deck}: {why} (--update)")
    for topic, lines in actual.items():
        for deck, changes in differences(expected[topic], lines).items():
            if deck not in saved or deck not in CASES:
                continue
            failed.add(deck)
            print(f"FAIL   {deck}, {topic}:")
            for change in changes:
                print("    " + change)
    if not failed:
        print(f"ok     decks: {len(CASES)} decks sorted as before")
    return len(failed)


def _all_lines() -> dict[str, Lines]:
    """Reads and sorts every test deck: {topic: its lines}."""
    cards = support.read_json(support.CARDS)
    lists = support.read_json(support.LISTS)
    lines: dict[str, Lines] = {topic: {} for topic in TOPICS}
    for deck, (list_file, options) in CASES.items():
        for topic, facts in read_case(list_file, options, cards, lists).items():
            for what, value in facts.items():
                if value:
                    lines[topic][deck, what] = as_text(value)
    return lines


def _check_card_list(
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
    cards = support.read_json(cards_path)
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


def check_coverage(update: bool) -> int:
    """Checks a few cards for each way the sorter files a card."""
    return _check_card_list(
        "coverage", support.COVERAGE, support.COVERAGE_EXPECTED, update
    )


def check_popular(update: bool) -> int:
    """Checks the cards most decks play, each sorted by hand once."""
    return _check_card_list(
        "popular", support.POPULAR, support.POPULAR_EXPECTED, update
    )
