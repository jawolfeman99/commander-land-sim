"""Checks commanders: who may pair, what they do, and their deck rules."""

import random
import types

from modules import (
    abilities,
    classify,
    commander_wants,
    commanders,
    deckbuilding,
    deckfile,
    free_cards,
    mana_sinks,
    scryfall,
    sim_loader,
)
from tests.checks import support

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


def check_rules() -> int:
    """Checks the made-up deck-building rules."""
    results = support.Results("deck rules")
    for text, read, unknown in RULE_CASES:
        rules = deckbuilding.deck_rules(
            [{"name": "Testcard", "oracle_text": text}]
        )
        if len(rules["said"]) != read or bool(rules["unknown"]) != unknown:
            results.fail(
                f"{text!r}:\n    read {rules['said']}, unknown "
                f"{rules['unknown']}; expected {read} read, unknown {unknown}"
            )
    outside = _outside_chosen_color()
    if outside != ["Goblin"]:
        results.fail(f"chosen color: outside {outside}, expected ['Goblin']")
    let_in = _let_in()
    for problem in let_in:
        results.fail(problem)
    return results.finish(len(RULE_CASES) + 2, "read right")


def _let_in() -> list[str]:
    """Says what's wrong with the colors a commander's rule lets in.

    Maular, the Next Evolution's deck, with 7-mana creatures of every color,
    was checked as if it needed only green mana. Seluma, Light of Aysen's list
    was told a changeling, which is an Angel, was outside her colors.
    """
    maular = support.made_up_card(
        "Maular",
        "Legendary Creature \u2014 Dinosaur",
        7,
        "Rulebreaker \u2014 A deck with this commander can have Dragon cards "
        "of any color identity and any basic land cards.",
    )
    maular["color_identity"] = ["G"]
    cards = {"Maular": maular}
    for name, line, color in (
        ("Blue Dragon", "Creature \u2014 Dragon", "U"),
        ("Black Changeling", "Creature \u2014 Shapeshifter", "B"),
        ("Red Goblin", "Creature \u2014 Goblin", "R"),
        ("Command Tower", "Land", ""),
    ):
        cards[name] = support.made_up_card(name, line, 0, "")
        if "Changeling" in name:
            cards[name]["keywords"] = ["Changeling"]
        cards[name]["color_identity"] = list(color)
    cards["Command Tower"]["oracle_text"] = (
        "{T}: Add one mana of any color in your commander's color identity."
    )
    cards["Command Tower"]["produced_mana"] = list("WUBRG")
    entries, deck = classify.build(
        deckfile.parse("".join(f"1 {name}\n" for name in cards)),
        cards,
        ["Maular"],
    )
    tower = next(entry for entry in entries if entry["kind"] == "land")
    return [
        f"colors a rule lets in: {what} {got!r}, expected {wanted!r}"
        for what, got, wanted in (
            ("the deck's colors", deck["colors"], "UBG"),
            ("cards to add", classify.new_card_colors(deck), "G"),
            ("Command Tower makes", tower["makes"], "G"),
        )
        if got != wanted
    ]


def _outside_chosen_color() -> list[str]:
    """Returns the cards outside the colors when one color is chosen.

    A colorless commander that chooses a color, with two green cards and a
    red one: green is chosen (most cards need it), so only the red card is
    outside the colors: a chosen color allows one more color, not two.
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
    return deckbuilding.outside_colors(entries, cards, ["Testcard"])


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


def check_pairings() -> int:
    """Checks the made-up commander pairs."""
    results = support.Results("pairings")
    for first, second, answer in PAIRING_CASES:
        cards = [
            support.made_up_card(name, type_line, 3, text)
            for name, type_line, text in (first, second)
        ]
        problem = commanders.commander_problem(cards)
        got = problem.text if problem else ""
        if not got.startswith(answer) or (not answer and got):
            results.fail(
                f"{first[0]} + {second[0]}: {got!r}, expected "
                f"{answer or 'no problem'!r}"
            )
        if problem and problem.sure == answer.startswith("can't check"):
            results.fail(f"{first[0]} + {second[0]}: sure? {problem}")
    return results.finish(len(PAIRING_CASES))


# Made-up commanders: (name, rules text, keywords, the ability read, how the
# last note starts).
COMMANDER_CASES = [
    # What it does at a later stage is said, with the stage (Vnwxt, Verbose
    # Host), but not what it costs from the start (U.S.S. Voyager, whose
    # land ramp is said once).
    (
        "Vnwxt",
        "Start your engines! (If you have no speed, it starts at 1. Max speed "
        "is 4.)\nMax speed \u2014 If you would draw a card, draw two cards "
        "instead.",
        ["Start your engines!"],
        {},
        "Vnwxt draws more each time you draw, but only at max speed",
    ),
    (
        "Voyager",
        "When Voyager enters, search your library for up to two basic land "
        "cards, put them onto the battlefield tapped, then shuffle.\nStation "
        "(Tap another creature you control: Put charge counters equal to its "
        "power on this Spacecraft.)\n8+ | Flying",
        ["Station"],
        {},
        "Voyager's land ramp isn't counted",
    ),
    # As much mana as you have tokens starts at 1 (Hazel of the Rootbloom).
    (
        "Hazel",
        "{T}, Pay 2 life, Tap X untapped tokens you control: Add X mana in any "
        "combination of colors.",
        [],
        {"mana": 1},
        "Hazel adds 1 mana each turn after it's cast (it can make more",
    ),
    # The X you pay for (Gadwick, the Wizened).
    (
        "Gadwick",
        "When Gadwick enters, draw X cards.",
        [],
        {"cast_draw": 3},
        "Gadwick draws three cards when it's cast",
    ),
    # One that gives Elves a mana ability and is an Elf has it too (Clement,
    # the Worrywort, a Frog; Sachi, Daughter of Seshiro, a Shaman), and so does
    # one that puts the counter on itself (Rishkar, Peema Renegade), but not
    # one that gives it to other Elves, or to tokens (Jaheira, Friend of the
    # Forest).
    (
        "Sachi",
        'Elves you control have "{T}: Add {G}{G}."',
        [],
        {"mana": 2},
        "Sachi adds 2 mana each turn after it's cast",
    ),
    (
        "Rishkar",
        "When Rishkar enters, put a +1/+1 counter on each of up to two target "
        "creatures.\nEach creature you control with a counter on it has "
        '"{T}: Add {G}."',
        [],
        {"mana": 1},
        "Rishkar adds 1 mana each turn after it's cast",
    ),
    (
        "Elder",
        'Other Elves you control have "{T}: Add {G}."',
        [],
        {},
        "Elder makes mana in a way the sims don't play",
    ),
    (
        "Jaheira",
        'Tokens you control have "{T}: Add {G}."',
        [],
        {},
        "Jaheira makes mana in a way the sims don't play",
    ),
    # What's free is counted apart from what costs mana: a Clue as he enters,
    # not the cards he draws for X (Alquist Proft, Master Sleuth), and nothing
    # for a line that draws you no card (Asmodeus the Archfiend).
    (
        "Alquist",
        "When this creature enters, draw a card.\n{U}, {T}, Sacrifice a Clue: "
        "Draw two cards.",
        [],
        {"cast_draw": 1},
        "Alquist draws a card when it's cast",
    ),
    (
        "Asmodeus",
        "If you would draw a card, exile the top card of your library face "
        "down instead.\n{B}, {T}: Draw seven cards.",
        [],
        {},
        "Asmodeus's draw costs mana each time, so it isn't counted",
    ),
    # It pays once to be the monarch, not each time it draws.
    (
        "Denethor",
        "{1}{R}, {T}, Sacrifice this creature: You become the monarch.",
        [],
        {},
        "Denethor's draw comes only after you pay mana, so it isn't counted",
    ),
    # The Clues of Alquist Proft, Master Sleuth and Wernog, Rider's Chaplain
    # take 2 mana each.
    (
        "Alquist",
        "At the beginning of your upkeep, investigate.",
        [],
        {"draws": 1},
        "Alquist draws an extra card each turn after it's cast, but really "
        "only for 2 mana each time, which the sims don't take",
    ),
    (
        "Wernog",
        "When this creature enters, investigate.",
        [],
        {"cast_draw": 1},
        "Wernog draws a card when it's cast, but really only for 2 mana more",
    ),
    # Mana as big as its power starts at 1 (Helga, Skittish Seer).
    (
        "Growing Mana",
        "{T}: Add X mana of any one color, where X is this creature's power.",
        [],
        {"mana": 1},
        "Growing Mana adds 1 mana",
    ),
    # Mana that draws too (Helga again).
    (
        "Drawing Mana",
        "Whenever you cast a creature spell, draw a card.\n{T}: Add {G}.",
        [],
        {"mana": 1},
        "Drawing Mana can draw cards too, which the sims don't play",
    ),
    # Mana with a condition says so. Mana you can't have on your own turn
    # (Lavinia, Foil to Conspiracy) isn't counted.
    (
        "Artifact Mana",
        "{T}: Add {C}{C}. Activate only if you control an artifact.",
        [],
        {"mana": 2},
        "Artifact Mana adds 2 mana each turn after it's cast, but really only "
        "if you control an artifact",
    ),
    (
        "Late Mana",
        "{T}: Add {C}{C}. Activate only during an opponent's turn.",
        [],
        {},
        "Late Mana makes mana in a way the sims don't play",
    ),
    # Its own affinity: the sims cast it at full cost (Witherbloom).
    (
        "Cheap Dragon",
        "Affinity for creatures\nFlying",
        ["Affinity", "Flying"],
        {},
        "Cheap Dragon can cost less than its mana value (affinity)",
    ),
    # So does its own text (Ghalta, Primal Hunger).
    (
        "Shrinking Elder",
        "This spell costs {X} less to cast, where X is the total power of "
        "creatures you control.\nTrample",
        ["Trample"],
        {},
        "Shrinking Elder can cost less than its mana value, which",
    ),
    # Cards in play without paying for them: discover (Pantlaza), cascade
    # (The First Sliver), a free spell (Etali) or a creature (Kaalia).
    (
        "Free Finder",
        "Whenever this creature or another Dinosaur you control enters, you "
        "may discover X, where X is that creature's toughness.",
        ["Discover"],
        {},
        "Free Finder can get cards into play for free",
    ),
    (
        "Cascade Giver",
        "Cascade\nSliver spells you cast have cascade.",
        ["Cascade"],
        {},
        "Cascade Giver can get cards into play for free",
    ),
    (
        "Free Caster",
        "Whenever this creature attacks, exile the top card of each player's "
        "library, then you may cast any number of spells from among those "
        "cards without paying their mana costs.",
        [],
        {},
        "Free Caster can get cards into play for free",
    ),
    (
        "Angel Bringer",
        "Whenever this creature attacks an opponent, you may put an Angel "
        "creature card from your hand onto the battlefield tapped.",
        [],
        {},
        "Angel Bringer can get cards into play for free",
    ),
    # Not a land, an opponent's card or a small one, and not a card that only
    # watches for cascade (The First Doctor).
    (
        "Gate Finder",
        "Whenever this creature deals combat damage to a player, look at the "
        "top nine cards of your library. You may put a Gate card from among "
        "them onto the battlefield.",
        [],
        {},
        "Gate Finder's ability isn't played",
    ),
    (
        "Kind Host",
        "When this creature enters, each opponent may put a legendary "
        "creature card from their hand onto the battlefield.",
        [],
        {},
        "Kind Host's ability isn't played",
    ),
    (
        "Small Bringer",
        "When this creature enters, you may put a creature card with mana "
        "value 3 or less from your hand onto the battlefield.",
        [],
        {},
        "Small Bringer's ability isn't played",
    ),
    # Cards that come back, in other words: Storrev, Devkarin Lich, Feather,
    # the Redeemed, Neyam Shai Murad and Gyrus, Waker of Corpses. Not what died
    # this turn (Garna, the Bloodflame).
    (
        "Storrev",
        "Whenever Storrev deals combat damage to a player, return to your hand "
        "target creature card in your graveyard.",
        [],
        {},
        "Storrev gets cards back from your graveyard",
    ),
    (
        "Feather",
        "Whenever you cast an instant spell that targets a creature you "
        "control, exile that card instead of putting it into your graveyard as "
        "it resolves. If you do, return it to your hand at the beginning of "
        "the next end step.",
        [],
        {},
        "Feather gets cards back from your graveyard",
    ),
    (
        "Neyam",
        "Whenever this creature deals combat damage to a player, that player "
        "chooses a permanent card in your graveyard, then you put it onto the "
        "battlefield under your control.",
        [],
        {},
        "Neyam brings cards back from the graveyard",
    ),
    (
        "Gyrus",
        "Whenever this creature attacks, you may exile target creature card "
        "with lesser power from your graveyard. If you do, create a token "
        "that's a copy of that card.",
        [],
        {},
        "Gyrus brings cards back from the graveyard",
    ),
    (
        "Garna",
        "When this creature enters, return to your hand all creature cards in "
        "your graveyard that were put there from anywhere this turn.",
        [],
        {},
        "Garna's ability isn't played",
    ),
    # The Fifteenth Doctor: cheaper spells don't hide what it finds.
    (
        "Fifteenth",
        "Whenever this creature attacks, mill three cards. You may put an "
        "artifact card with mana value 2 or 3 from among them into your "
        "hand.\nArtifact spells you cast cost {1} less to cast.",
        [],
        {},
        "Fifteenth makes your spells cheaper, and may find you an artifact "
        "card with mana value 2 or 3, which the sims don't play",
    ),
    # Nor does its mana (Kolvori, God of Kinship).
    (
        "Kolvori",
        "{T}: Add {G}.\n{1}{G}, {T}: Look at the top six cards of your "
        "library. You may reveal a legendary creature card from among them and "
        "put it into your hand. Put the rest on the bottom of your library in "
        "a random order.",
        [],
        {"mana": 1},
        "Kolvori may find you a legendary creature card, which the sims don't "
        "play",
    ),
    # One every turn adds up (Zur the Enchanter).
    (
        "Steady Bringer",
        "Whenever this creature attacks, you may put a creature card with "
        "mana value 3 or less from your hand onto the battlefield.",
        [],
        {},
        "Steady Bringer can get cards into play for free",
    ),
    (
        "Cascade Watcher",
        "Whenever you cast a spell with cascade, put a +1/+1 counter on "
        "target creature.",
        [],
        {},
        "Cascade Watcher's ability isn't played",
    ),
    # Free cards for a lot of mana (Mayael): the note on that mana says it.
    (
        "Paid Bringer",
        "{3}{R}{G}{W}, {T}: Look at the top five cards of your library. You "
        "may put a creature card from among them onto the battlefield.",
        [],
        {},
        "Paid Bringer has an ability that costs 6 mana",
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
    # Only lands from there: said once, as lands. Kagha's cards are in the
    # graveyard, though the library is where they were.
    (
        "Desert Shaper",
        "You may play Desert lands from your graveyard.",
        [],
        {},
        "Desert Shaper gets lands back from your graveyard",
    ),
    (
        "Forest Force",
        "You may play Forests from your graveyard.",
        [],
        {},
        "Forest Force gets lands back from your graveyard",
    ),
    (
        "Shadow Archdruid",
        "Once during each of your turns, you may play a land or cast a "
        "permanent spell from among cards in your graveyard that were put "
        "there from your library this turn.",
        [],
        {},
        "Shadow Archdruid gets cards back from your graveyard",
    ),
    # The graveyard as a second hand (Muldrotha; Lier; Meren), but not a
    # commander that only comes back itself.
    (
        "Grave Caster",
        "During each of your turns, you may play a land and cast a permanent "
        "spell of each permanent type from your graveyard.",
        [],
        {},
        "Grave Caster gets cards back from your graveyard",
    ),
    (
        "Flashback Giver",
        "Each instant and sorcery card in your graveyard has flashback.",
        [],
        {},
        "Flashback Giver gets cards back from your graveyard",
    ),
    (
        "Raiser",
        "At the beginning of your end step, return target creature card from "
        "your graveyard to your hand.",
        [],
        {},
        "Raiser gets cards back from your graveyard",
    ),
    # Ratchet, Field Medic's goes straight into play: no card to cast.
    (
        "Medic",
        "At the beginning of your end step, return target artifact card from "
        "your graveyard to the battlefield tapped.",
        [],
        {},
        "Medic brings cards back from the graveyard, which the sims don't "
        "play (your deck gets more done",
    ),
    (
        "Comes Back",
        "You may cast this card from your graveyard.",
        [],
        {},
        "Comes Back's ability isn't played",
    ),
    (
        "Grave Watcher",
        "Whenever you cast a spell from your graveyard, create a 1/1 white "
        "Spirit creature token.",
        [],
        {},
        "Grave Watcher's ability isn't played",
    ),
    (
        "Type Checker",
        "Whenever you cast a creature spell that doesn't share a type with a "
        "creature card in your graveyard, copy that spell.",
        [],
        {},
        "Type Checker's ability isn't played",
    ),
    # A commander is never in your opening hand (Quicksilver, Brash Blur).
    (
        "Quicksilver",
        "If this creature is in your opening hand, you may begin the game "
        "with him on the battlefield.",
        [],
        {},
        "Quicksilver's ability isn't played",
    ),
    # A card it finds (Captain Sisay) or may find (Terra, Magical Adept).
    (
        "Sure Finder",
        "{T}: Search your library for a legendary card, reveal that card, "
        "put it into your hand, then shuffle.",
        [],
        {},
        "Sure Finder finds you a legendary card, which the sims don't play",
    ),
    (
        "Lucky Finder",
        "When this creature enters, mill five cards. Put up to one "
        "enchantment card milled this way into your hand.",
        [],
        {},
        "Lucky Finder may find you one enchantment card",
    ),
    # Tokens change no mana or cards (Krenko, Mob Boss).
    (
        "Token Maker",
        "{T}: Create a 1/1 red Goblin creature token.",
        [],
        {},
        "Token Maker's ability isn't played",
    ),
    # All it does comes at a later stage (Dawnsire, Sunstar Dreadnought).
    (
        "Flagship",
        "Station (Tap another creature you control: Put charge counters equal "
        "to its power on this Spacecraft.)\n10+ | Whenever you attack, this "
        "deals 100 damage to target creature.\n20+ | Flying",
        [],
        {},
        "Flagship's ability isn't played",
    ),
]


def check_commander_notes() -> int:
    """Checks the made-up commanders' abilities."""
    results = support.Results("commander abilities")
    for name, text, keywords, ability, note in COMMANDER_CASES:
        card = support.made_up_card(
            name, "Legendary Creature \u2014 Elf", 4, text
        )
        card["keywords"] = keywords
        got, found = abilities.commander_ability([card])
        if got != ability or not (found and found[-1].text.startswith(note)):
            results.fail(f"{name!r}: {got} {found}")
        # What it plays from the graveyard has a note of its own.
        if sum("your graveyard" in said.text for said in found) > 1:
            results.fail(f"{name!r} says it twice: {found}")
    checks = len(COMMANDER_CASES) + _check_sinks(results)
    checks += _check_wants(results) + _check_notes(results)
    checks += _check_every_note(results)
    checks += _check_sides(results)
    return results.finish(checks + _check_two_gains(results), "read right")


# A commander's text, and which of some cards it works with: an Officer, a
# card that makes one, an Elf, an artifact, a creature that makes a Clue and one
# with a prepared spell.
WANTS_CASES = {
    "You may cast spells with mana value less than or equal to the number of "
    "Officers you control.": ["Officer", "Recruiter"],
    "Other Elves you control get +1/+1.": ["Elf"],
    "At the beginning of combat on your turn, if another Elf entered the "
    "battlefield under your control this turn, scry 1.": ["Elf"],
    "Target Elf gains trample until end of turn.": [],
    "Whenever an opponent casts an Elf spell, draw a card.": [],
    "Whenever you cast an artifact spell, you gain 1 life.": ["Rock"],
    # A Clue is an artifact you control, though not one you cast.
    "Artifacts you control have ward {1}.": ["Rock", "Sleuth"],
    # Codie, Ravenous Codex's plan cut its prepared creatures.
    "Whenever you cast a prepared spell, copy it.": ["Emeritus"],
    # "And" lists types as "or" does: Melek, Izzet Paragon's plan could cut
    # his instants, and Danitha Capashen, Paragon's her Auras.
    "Instant and artifact spells you cast cost {1} less to cast.": [
        "Rock",
        "Emeritus",
    ],
    "Elves, Officers, and/or Dogs you control have haste.": [
        "Officer",
        "Recruiter",
        "Elf",
    ],
    # Invisible Woman's plan could cut the spells she needs.
    "At the beginning of combat on your turn, if you've cast a noncreature "
    "spell this turn, scry 1.": ["Recruiter", "Rock", "Emeritus"],
    # Callaphe, Beloved of the Sea's enchantments, next to what's too broad.
    "Creatures and artifacts you control have ward {1}.": ["Rock", "Sleuth"],
    "Sacrifice an artifact or creature you control: Scry 1.": [],
    "Hunt \u2014 Other Elves you control get +1/+1.": ["Elf"],
    # Dralnu, Lich Lord's plan could cut his instants.
    "{T}: Target artifact or sorcery card in your graveyard gains flashback "
    "until end of turn.": ["Recruiter", "Rock"],
    # Winota, Joiner of Forces is built on them: a plan must not offer her
    # Ornithopter as a cut.
    "Whenever a non-Human creature you control attacks, you gain 1 life.": [
        "Elf",
        "Emeritus",
        "Recruiter",
    ],
    # Nearly every deck is full of these.
    "Creatures you control have haste.": [],
    "Each nontoken creature you control has haste.": [],
    # What a reminder says is no part of it.
    "Convoke (Tap Elves you control.)": [],
}


# How a commander's types are said: Tam, the Possibility's plan had cards to
# keep for its "planeswalker" and others for its "planeswalkers".
WANTS_WORDS = {
    "Whenever you cast a planeswalker spell, draw a card.\nPlaneswalkers you "
    "control have ward {1}.": {"planeswalker"},
    "Elves you control get +1/+1.\nWhenever you cast an Elf spell, you gain 1 "
    "life.": {"Elves"},
    "Whenever you cast an artifact spell, draw a card.\nArtifact creatures "
    "you control have haste.": {"artifact", "artifact creatures"},
}


def _check_wants(results: support.Results) -> int:
    """Checks which cards a commander's text works with.

    Captain Benjamin Sisko's plan said to cut two of his six Officers.

    Returns:
        How many cases it checked.
    """
    cards = {
        name: support.made_up_card(name, type_line, 3, text)
        for name, type_line, text in (
            ("Officer", "Creature \u2014 Human Officer", ""),
            ("Recruiter", "Sorcery", "Create a 1/1 red Officer creature "
             "token."),
            ("Elf", "Creature \u2014 Elf Druid", ""),
            ("Rock", "Artifact", ""),
            ("Sleuth", "Creature \u2014 Human", "When this enters, "
             "investigate."),
        )
    }  # fmt: skip
    cards["Emeritus"] = support.made_up_card("Emeritus", "Creature", 3, "") | {
        "layout": "prepare",
        "faces": [
            support.made_up_card(
                "Emeritus", "Creature", 3, "This creature enters prepared."
            ),
            support.made_up_card("Bolt", "Instant", 1, "Scry 1."),
        ],
    }
    listed = deckfile.parse("".join(f"1 {name}\n" for name in cards))
    for text, wanted in WANTS_CASES.items():
        leader: scryfall.Card = support.made_up_card(
            "Leader", "Legendary Creature \u2014 Human", 4, text
        ) | {"color_identity": []}
        entries, _ = classify.build(
            listed, cards | {"Leader": leader}, ["Leader"], {}
        )
        got = [entry["name"] for entry in entries if entry.get("wanted")]
        if sorted(got) != sorted(wanted):
            results.fail(f"{text!r} works with {got}, not {wanted}")
    for text, words in WANTS_WORDS.items():
        said = {
            need.words
            for need in commander_wants.needs(
                support.made_up_card("Leader", "Legendary Creature", 4, text)
            )
        }
        if said != words:
            results.fail(f"{text!r} names {said}, not {words}")
    return len(WANTS_CASES) + len(WANTS_WORDS)


# What a commander's two sides do (each: rules text, mana cost), and what the
# note says of it.
SIDE_CASES = [
    # Gwen Stacy draws once. It's Ghost-Spider who keeps drawing.
    (
        ("When this creature enters, draw a card.", "{1}{R}"),
        ("At the beginning of your upkeep, draw a card.", "{2}{U}{R}{W}"),
        "draws an extra card each turn after it's cast, but only as Back "
        "(5 mana)",
    ),
    (
        ("At the beginning of your upkeep, draw a card.", "{1}{R}"),
        ("Flying", "{2}{U}{R}{W}"),
        "draws an extra card each turn after it's cast",
    ),
    # Kolvori, God of Kinship // The Ringhart Crest.
    (
        ("Vigilance", "{2}{G}{G}"),
        ("{T}: Add {G}.", "{1}{G}"),
        "adds 1 mana each turn after it's cast, but only as Back (2 mana)",
    ),
    # Blex, Vexing Pest // Search for Blex.
    (
        ("Vigilance", "{2}{G}"),
        (
            "Look at the top five cards of your library. You may put any "
            "number of them into your hand and the rest into your graveyard. "
            "You lose 3 life for each card you put into your hand this way.",
            "{2}{B}{B}",
        ),
        "draws cards, but only as Back (4 mana), which the sims don't play "
        "(you'll run out of cards less often than they show)",
    ),
    # Gandalf, Goblins' Bane // Flameshape said that he does nothing.
    (
        ("Vigilance", "{2}{R}"),
        ("Draw two cards.", "{1}{R}"),
        "draws cards, but only as Back (2 mana), which the sims don't play "
        "(you'll run out of cards less often than they show)",
    ),
]


def _check_sides(results: support.Results) -> int:
    """Checks that a commander's note names the side that does it.

    Returns:
        How many cases it checked.
    """
    for front, back, wanted in SIDE_CASES:
        faces = [
            {
                "type_line": "Sorcery"
                if words.startswith(("Draw", "Look"))
                else "Legendary Creature \u2014 Human",
                "oracle_text": words,
                "mana_cost": cost,
            }
            for words, cost in (front, back)
        ]
        card = support.made_up_card(
            "Front // Back",
            " // ".join(face["type_line"] for face in faces),
            2,
            f"{front[0]} // {back[0]}",
        )
        card["layout"] = (
            "adventure" if back[0].startswith("Draw") else "modal_dfc"
        )
        card["mana_cost"] = front[1]
        card["faces"] = faces
        said = [note.text for note in abilities.commander_ability([card])[1]]
        if said != [f"Front // Back {wanted}"]:
            results.fail(f"{front[0]} // {back[0]}: {said}")
    return len(SIDE_CASES)


def _check_two_gains(results: support.Results) -> int:
    """Checks a commander that finds a card and plays one free says both once.

    Tony Stark's report left out the artifact card he may find.

    Returns:
        How many cases it checked.
    """
    card = support.made_up_card(
        "Tony",
        "Legendary Creature \u2014 Human Hero",
        4,
        "{1}, {T}: Look at the top four cards of your library. You may reveal "
        "an artifact card from among them and put it into your hand. Put the "
        "rest on the bottom of your library in a random order.\nWhenever this "
        "creature attacks, you may put an artifact card from your hand onto "
        "the battlefield.",
    )
    said = " ".join(
        note.text for note in abilities.commander_ability([card])[1]
    )
    if (
        said.count("Tony may find you an artifact card") != 1
        or said.count("get cards into play for free") != 1
    ):
        results.fail(f"finds a card and plays one free: {said!r}")
    return 1


# Made-up commanders' rules text, and the ability that uses up their deck's
# mana as mana_sink says it ("" for none).
SINK_CASES = {
    # Captain Benjamin Sisko: seven mana, five of them colored.
    "{2}{W}{U}{B}{R}{G}, {T}: Exile the top five cards of your library.": (
        "an ability that costs 7 mana"
    ),
    # Several abilities say the priciest (Kenrith).
    "{R}: This creature gains haste.\n{2}{W}: Gain 5 life.\n"
    "{4}{B}: Return target creature.": "abilities that cost up to 5 mana",
    # Any amount (Marath).
    "{X}, Remove X +1/+1 counters from this creature: It deals X damage.": (
        "an ability that costs as much mana as you like"
    ),
    # Paid as a trigger resolves (Lorthos).
    "Whenever this creature attacks, you may pay {8}. If you do, tap eight.": (
        "an ability that costs 8 mana"
    ),
    # Another way to pay for a spell, not one more thing to spend mana on
    # (Kentaro, the Smiling Cat; Jodah, Archmage Eternal).
    "You may pay {X} rather than pay the mana cost for Samurai spells you "
    "cast, where X is that spell's mana value.": "",
    # Given to your other cards.
    'Creatures you control have "{3}, {T}: Draw a card."': (
        "an ability that costs 3 mana"
    ),
    # Hybrid and Phyrexian mana, and energy that isn't mana.
    "{2/W}{G/U}{B/P}, {E}{E}: Untap this creature.": (
        "an ability that costs 4 mana"
    ),
    # Cheap, but one you can use as often as you have mana: Scion of the
    # Ur-Dragon's 29 ramp cards were called mana wasted, and cut.
    "{2}: Create a 1/1 colorless Sliver creature token.": (
        "an ability you can use again and again"
    ),
    "{2}: Search your library for a Dragon card, put it into your graveyard, "
    "then shuffle.": "an ability you can use again and again",
    # Not one that's soon over, asks for more than mana, has its own time, or
    # is paid as something happens.
    "{1}{B}: Regenerate this creature.": "",
    "{2}, {T}: Create a 1/1 colorless Sliver creature token.": "",
    "{1}: Create a 1/1 colorless Sliver creature token. Activate only during "
    "your upkeep.": "",
    "Whenever you attack, you may pay {1}. If you do, create a 1/1 colorless "
    "Sliver creature token.": "",
    # Too cheap to matter, no mana at all, or mana for mana.
    "{B}: This creature gets +1/+0 until end of turn.": "",
    "{T}, Discard a card: Draw a card.": "",
    "{3}, {T}: Add {W}{U}{B}{R}{G}.": "",
    # Used from the command zone or the graveyard, not once it's out.
    "{1}{G}{W}{U}: Put this creature onto the battlefield from the command "
    "zone.": "",
    "{4}{B}: Return this card from your graveyard to your hand.": "",
    "Whenever you attack, you may pay {3}. If you do, return this card from "
    "your graveyard to your hand.": "",
}


# What the notes say of a commander, by its rules text, and nothing if "".
NOTE_CASES = {
    # Codie, Vociferous Codex: his plan added mana creatures, with no word that
    # he stops you from casting them.
    "You can't cast permanent spells.\nVigilance": (
        "stops you from casting permanent spells"
    ),
    "You can't cast this spell unless an opponent lost life this turn.": "",
    # Gaddock Teeg and Hokori, Dust Drinker stop everyone, you too.
    "Noncreature spells with mana value 4 or greater can't be cast.": (
        "stops you from casting noncreature spells with mana value 4 or greater"
    ),
    "Lands don't untap during their controllers' untap steps.": (
        "keeps your lands from untapping"
    ),
    # Your commander is never in your hand (Bebop, Warthog Warrior; The Balrog
    # of Moria; Altanak, the Thrice-Called), or in your graveyard (Tocasia,
    # Dig Site Mentor).
    "Swampcycling {2} ({2}, Discard this card: Search your library for a "
    "Swamp card, reveal it, put it into your hand, then shuffle.)": "",
    "Landcycling {2}": "",
    "Cycling {3}{R} ({3}{R}, Discard this card: Draw a card.)\n"
    "When you cycle this card, create two Treasure tokens.": "",
    "{1}{G}, Discard this card: Return target land card from your graveyard "
    "to the battlefield tapped.": "",
    "{2}{G}, Exile this card from your graveyard: Return any number of target "
    "artifact cards from your graveyard to the battlefield.": "",
    "Ninjutsu {1}{U} ({1}{U}, Return an unblocked attacker you control to "
    "hand: Put this card onto the battlefield from your hand tapped and "
    "attacking.)": "",
    # What happens as you cast it does count (Bruna, the Fading Light).
    "When you cast this spell, you may return target Angel or Human creature "
    "card from your graveyard to the battlefield.": (
        "brings cards back from the graveyard"
    ),
    # General Tazri: a card in hand doesn't make a deck faster.
    "When this creature enters, you may search your library for an Ally "
    "creature card, reveal it, put it into your hand, then shuffle.": (
        "(you'll run out of cards less often than they show)"
    ),
}


# {a commander's text: every note it gets}. It's cast from the command zone, so
# what needs your hand is one of them.
NOT_FROM_HAND = "has an ability that works only if you cast it from your hand"
EVERY_NOTE_CASES = {
    # Myojin of Life's Web has no counter to remove.
    "Leader enters with a divinity counter on it if you cast it from your "
    "hand.\nRemove a divinity counter from Leader: Put any number of creature "
    "cards from your hand onto the battlefield.": [NOT_FROM_HAND],
    # Iname as One finds no Spirit.
    "When Leader enters, if you cast it from your hand, you may search your "
    "library for a Spirit permanent card, put it onto the battlefield, then "
    "shuffle.\nWhen Leader dies, return target Spirit permanent card from "
    "your graveyard to the battlefield.": [
        NOT_FROM_HAND,
        "brings cards back from the graveyard",
    ],
    # Gonti, Canny Acquisitor does two things.
    "Spells you cast but don't own cost {1} less to cast.\nWhenever one or "
    "more creatures you control deal combat damage to a player, exile the top "
    "card of that player's library. You may play that card for as long as it "
    "remains exiled.": [
        "makes your spells cheaper",
        "can play other players' cards",
    ],
    # Phage the Untouchable.
    "When Leader enters, if you didn't cast it from your hand, you lose the "
    "game.": ["makes you lose the game when it enters"],
    # Haakon, Stromgald Scourge.
    "You may cast this card from your graveyard, but not from anywhere else.": [
        "can be cast only from your graveyard, not from the command"
    ],
    # Ith, High Arcanist's, which has no reminder text, works from your hand.
    # Noctis, Heir Apparent's only starts with the word.
    "{T}: Untap target attacking creature.\nSuspend 4\u2014{W}": [
        "isn't played"
    ],
    "Warp-Strike \u2014 {3}: Exile Leader. Return it to the battlefield under "
    "its owner's control at the beginning of the next end step.": [
        "has an ability that costs 3 mana"
    ],
    # Nakia, Wakandan Operative is the commander that enters, so that's no
    # guess.
    "Whenever your commander enters, you become the monarch.": [
        "Leader draws an extra card each turn after it's cast"
    ],
    # Queen's Diamond has nothing left to cast.
    "{T}: Add one mana of any color. Spend this mana only to cast your "
    "commander.": ["isn't played"],
    # Korlash, Heir to Blackblade: you have only one.
    "Grandeur \u2014 Discard another card named Leader: Search your "
    "library for up to two Swamp cards, put them onto the battlefield tapped, "
    "then shuffle.": [],
    # Another card can come from your hand (Chainer, Nightmare Adept).
    "Whenever a nontoken creature you control enters, if you cast it from "
    "your hand, create a Treasure token.": ["makes Treasure"],
    "Whenever a nontoken creature you control enters, if you didn't cast it "
    "from your hand, it gains haste until your next turn.": ["isn't played"],
}


def _check_every_note(results: support.Results) -> int:
    """Checks that a commander gets these notes and no others.

    Returns:
        How many cases it checked.
    """
    for text, wanted in EVERY_NOTE_CASES.items():
        card = support.made_up_card("Leader", "Legendary Creature", 4, text)
        said = [note.text for note in abilities.commander_ability([card])[1]]
        if len(said) != len(wanted) or not all(
            words in note for words, note in zip(wanted, said, strict=True)
        ):
            results.fail(f"{text!r}: the notes say {said}, not {wanted}")
    return len(EVERY_NOTE_CASES)


def _check_notes(results: support.Results) -> int:
    """Checks what the notes say of made-up commanders.

    Returns:
        How many cases it checked.
    """
    for text, wanted in NOTE_CASES.items():
        card = support.made_up_card("Leader", "Legendary Creature", 4, text)
        missed = [
            note.text
            for note in abilities.commander_ability([card])[1]
            if note.missed
        ]
        if (
            not any(wanted in said for said in missed) if wanted else missed
        ) or any("faster" in said for said in missed):
            results.fail(f"{text!r}: the notes say {missed}, not {wanted!r}")
    return len(NOTE_CASES)


# Whether such an ability also gets you cards to play.
SINK_CARD_CASES = {
    # Captain Benjamin Sisko, whose report said that he runs out of cards.
    "{2}{W}{U}{B}{R}{G}, {T}: Exile the top five cards of your library. You "
    "may cast any number of spells with mana value less than or equal to the "
    "number of Officers you control from among those cards without paying "
    "their mana costs.": True,
    "{3}: Draw a card.": True,
    "{3}: Search your library for a Sliver card, reveal that card, put it "
    "into your hand, then shuffle.": True,
    "{4}{B}: Return target creature card from your graveyard to the "
    "battlefield.": True,
    "{2}{U}{R}: Draw a card, then discard a card.": False,
    "{4}: Return target creature you control to its owner's hand.": False,
    "{4}: Exile the top card of each opponent's library. You may play one of "
    "those cards without paying its mana cost.": False,
    # Too cheap to need spare mana, so it isn't what the sims leave out here.
    "{1}: Draw a card.\n{5}: You gain 5 life.": False,
}


def _check_sinks(results: support.Results) -> int:
    """Checks which abilities count as somewhere to spend mana.

    Returns:
        How many cases it checked.
    """
    for text, sink in SINK_CASES.items():
        card = support.made_up_card(
            "Sink", "Legendary Creature \u2014 Elf", 4, text
        )
        got = mana_sinks.mana_sink(card)
        # "Abilities that cost up to 5 mana ... mana you'd spend on it".
        if sink and not any(
            "which the sims never use" in note.text
            for note in abilities.commander_ability([card])[1]
        ):
            results.fail(f"{text!r}: no note on the mana it uses")
        # Only what changes your mana or cards puts the plan off.
        missed = [
            note
            for note in abilities.commander_ability([card])[1]
            if note.missed
        ]
        if got != sink or bool(missed) != bool(sink):
            results.fail(f"{text!r}: {got!r}, {missed}")
    # The priciest ability is the one to have the mana for.
    for text, mana in (
        ("{2}{W}{U}{B}{R}{G}, {T}: Exile the top five cards of your library.",
         7),
        ("{2}{W}: Gain 5 life.\n{4}{B}: Return target creature.", 5),
        ("{B}: This creature gets +1/+0 until end of turn.", 0),
        ("{2}: Create a 1/1 colorless Sliver creature token.",
         mana_sinks.SINK_COST),
    ):  # fmt: skip
        card = support.made_up_card(
            "Sink", "Legendary Creature \u2014 Elf", 4, text
        )
        if (got_mana := mana_sinks.sink_mana(card)) != mana:
            results.fail(f"{text!r}: {got_mana} mana to have, not {mana}")
    for text, gets_cards in SINK_CARD_CASES.items():
        card = support.made_up_card(
            "Sink", "Legendary Creature \u2014 Elf", 4, text
        )
        if free_cards.sink_gets_cards(card) != gets_cards:
            results.fail(f"{text!r}: gets you cards should be {gets_cards}")
    return len(SINK_CASES) + len(SINK_CARD_CASES)


# Made-up commander pairs and what they do: (first, second, the ability
# read, whose ability the notes say isn't played), each card (name, type
# line, mana value, rules text).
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
        [],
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
        [],
    ),
    # A commander that's a Background itself, and takes another one (Faceless
    # One): the gift is still the other one's.
    (
        (
            "Faceless Hero",
            "Legendary Enchantment Creature \u2014 Background",
            5,
            "If this creature is your commander, choose a color before the "
            "game begins.\nChoose a Background",
        ),
        (
            "Bookish Past",
            "Legendary Enchantment \u2014 Background",
            2,
            'Commander creatures you own have "Whenever this creature '
            'attacks, draw a card."',
        ),
        {"partner": {"cost": 2}, "together": {"draws": 1}},
        ["Faceless Hero"],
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
        ["Pricey Past"],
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
        [],
    ),
]


def check_pair_abilities() -> int:
    """Checks what made-up pairs do, and that the engine casts each.

    Returns:
        How many failed.
    """
    results = support.Results("commander pairs")
    for first, second, ability, unplayed in PAIR_ABILITY_CASES:
        got, found = abilities.commander_ability(
            [support.made_up_card(*first), support.made_up_card(*second)]
        )
        said = [
            name
            for name in (first[0], second[0])
            for note in found
            if note.text.startswith(f"{name}'s ability isn't played")
        ]
        if got != ability or said != unplayed:
            results.fail(f"{first[0]} + {second[0]}: {got} {found}")
    # Phyrexian mana is life, not mana, so the 6-mana one is cast second.
    horror = support.made_up_card("Horror", "Creature", 7, "Lifelink")
    horror["mana_cost"] = "{4}{B/P}{B/P}{B/P}"
    giant = support.made_up_card("Giant", "Creature", 6, "Trample")
    got, found = abilities.commander_ability([horror, giant])
    if got != {"partner": {"cost": 4}} or "4 mana and 6 life" not in str(found):
        results.fail(f"a commander paid with life: {got} {found}")
    alone = [note.text for note in abilities.commander_ability([horror])[1]]
    if not any("4 mana and 6 life" in text for text in alone):
        results.fail(f"one commander paid with life: {alone}")
    for leaders, words in (
        ([horror], "costs 4"),
        ([horror, giant], "cost 4 and 6, cast one at a time"),
        # In the order of their names: "Ravos, Soultender and Tormod, the
        # Desecrator" cost 5 and 4.
        ([giant, horror], "cost 6 and 4, cast one at a time"),
        ([], "costs 4, assumed"),
    ):
        for leader in leaders:
            leader["color_identity"] = []
        price = classify.cost_words(classify.profile([], leaders))
        if price != words:
            results.fail(f"what a commander costs: {price!r}, not {words!r}")
    # Seven lands in hand, lands below: the 3-mana partner comes down on
    # turn 3, the 5-mana one on turn 5, which is the pair's turn.
    curve = sim_loader.load("curve", "curve")
    land = (curve.LAND, 0)
    game = curve.play(
        [land] * 7, [land] * 30, 5, cmdr_ability={"partner": {"cost": 3}}
    )
    if game["cmdr_turn"] != 5 or game["spent"][2] != 3:
        results.fail(
            f"in curve.play: turn {game['cmdr_turn']}, spent "
            f"{game['spent'][:5]}"
        )
    # What the engine doesn't model together is refused, not played wrong.
    for card, options in (
        (land, {"cmdr_ability": {"draws": 1}, "cmdr_removed": True}),
        ((curve.AMBER, 0), {"cmdr_ability": {"partner": {"cost": 3}}}),
    ):
        try:
            curve.play([card], [land] * 30, 5, **options)
        except ValueError:
            continue
        results.fail(f"in curve.play: {card[0]} with {options} was played")
    for problem in _pair_in_colorsim(curve):
        results.fail(problem)
    return results.finish(len(PAIR_ABILITY_CASES) + 10)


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


def _pair_in_colorsim(curve: types.ModuleType) -> list[str]:
    """Checks the missing color sim's two commanders.

    With no colors it plays the same games as curve.play with the same
    partner (as check_same.py does for one commander); with colors, a
    partner whose color your lands can't make is never cast.

    Args:
        curve: The curve engine, loaded.

    Returns:
        What's wrong, of those two.
    """
    colorsim = sim_loader.load("missing-color", "colorsim")
    problems = []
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
            problems.append(f"in colorsim, game {number}: {different} differ")
            break
    forest = (colorsim.LAND, 0, "G")
    game = colorsim.play(
        [forest] * 7, [forest] * 30, 3, cmdr_colors="G", partner=(2, "U")
    )
    if game["cmdr_turn"] != colorsim.TURNS + 1:
        problems.append("in colorsim: a blue partner cast with only Forests")
    return problems
