"""Checks the sims' rows: their numbers' shape, your whole deck, the plan."""

import collections
import dataclasses
import functools
import itertools
import os
import re
from collections.abc import Sequence
from typing import Any
from unittest import mock

import modules
from modules import (
    card_changes,
    cardsort,
    cardtext,
    classify,
    deck_colors,
    deckfile,
    health,
    mana_budget,
    options,
    partners,
    question,
    questions,
    run_sims,
    scryfall,
    sim_loader,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
)
from modules.questions import (
    best_change,
    bonus_01,
    land_sweep,
    landsim,
    missing_color,
    plan,
    ramp,
    trade_offs,
    your_deck,
)
from tests.checks import support


@functools.cache
def played_rows() -> dict[str, sim_rows.Row]:
    """Plays a made-up two-color deck through every sim, by folder.

    A few games in two batches, so the numbers are averaged ones as in a
    real run. Played once, for every check that reads them.
    """
    deck = support.deck_profile(
        colors="GU",
        commander_colors=["GU"],
        commander_pips=["GU"],
        land_colors={"GU": 6, "G": 15, "U": 14, "": 1},
        spell_colors={"G": 40, "U": 20},
        cards=99,
    )
    rows = run_sims.run_all(deck, games=200, batches=2, workers=1)
    return {row["folder"]: row for row in rows}


def check_rows() -> int:
    """Checks every question is listed, and saves the numbers it promises.

    A file in questions/ that isn't in its list would never be asked. A table
    of words has to say so, or the sims page lines them up like numbers.
    """
    rows = played_rows()
    here = os.listdir(os.path.dirname(questions.__file__))
    files = {
        name.removesuffix(".py").replace("_", "-")
        for name in here
        if name.endswith(".py") and name != "__init__.py"
    }
    listed = questions.QUESTIONS.keys()
    checks = [
        (
            "each file in questions/ is one listed question, named after its "
            f"folder: {sorted(files ^ listed)}",
            files == listed,
        ),
        ("one row per question", list(rows) == list(listed)),
    ]
    for folder, asked in questions.QUESTIONS.items():
        found = asked.details_in(rows)
        problem = (
            support.save_problem(found, asked.shape, folder)
            if found
            else f"no details: {rows[folder]['answer']}"
        )
        checks += [
            (f"{folder}: {problem}", not problem),
            (
                f"{folder}: a finding needs a verdict, and a section to link",
                not asked.about
                or (asked.verdict is not None and asked.heading != ""),
            ),
            (
                f"{folder}: its number is a percentage only if it's a chance",
                asked.percent
                == rows[folder]["value_label"].startswith("chance"),
            ),
        ]
        checks += [
            (f"{folder}: {table.head} is marked as words", table.words)
            for table in asked.tables_in(rows)
            # No number, with its unit, is this long ("turn 3.5").
            if any(len(cell) > 16 for line in table.lines for cell in line[1:])
        ]
    # Only a commander with a use for spare mana has "spare" (_check_sink).
    wanted = sim_rows.GameStats.__annotations__.keys() - {"spare"}
    yours = rows["your-deck"]["details"]["yours"]
    missing = wanted - yours.keys()
    checks.append((f"every stat is saved: no {sorted(missing)}", not missing))
    checks += [
        (
            f"{folder} has the same numbers for your deck as your-deck",
            rows[folder]["details"][name] == yours,
        )
        for folder, name in (
            ("plan", "yours"),
            ("trade-offs", "yours"),
            ("tapped", "with_tapped"),
            ("ramp", "yours"),
            ("card-draw", "with_draw"),
        )
    ]
    swept = rows["land-sweep"]["details"]["by_lands"]
    checks += [
        (
            f"{lands} lands play the same in curve as in land-sweep",
            played == swept[lands],
        )
        for lands, played in rows["curve"]["details"]["by_lands"].items()
    ]
    return support.tally("sim rows", checks)


def _few_spells(saved: dict[str, scryfall.Card]) -> list[tuple[str, bool]]:
    """Checks every sim plays a deck with hardly a spell, or says why not.

    The engine plays 99 cards. A deck one card off loses a spell or gets one
    more, which one with only ramp, draw and lands can't.
    """
    checks = []
    for cards, spells in itertools.product((98, 99, 100), (0, 1, 3, 4, 5)):
        listed = classify.build(
            deckfile.parse(
                f"37 Forest\n20 Harmonize\n{spells} Beast Within\n"
                f"{cards - spells - 57} Sol Ring"
            ),
            saved,
            [],
        )[1]
        rows = run_sims.run_all(
            classify.fit_to(listed), games=4, batches=1, workers=1
        )
        failed = [row["folder"] for row in rows if row.get("error")]
        checks.append(
            (f"{cards} cards, {spells} other spells: {failed}", not failed)
        )
    return checks


def check_whole_deck() -> int:
    """Checks the whole-deck rows and --as.

    The sweep plays 3 fewer to 3 more lands and always the deck itself, even
    when every land enters tapped; a deck with no other spells skips it. A
    deck far from the benchmark deck's lands gets every count up to those:
    one with 50 was told to try 47, the lowest that was played.
    best-change cuts a land from a flooded deck, and never a tapped land or
    a fetch. It only adds what the deck's colors have: mana creatures and land
    ramp in green, and no draw-two spell in a colorless deck. A deck whose
    commander wasn't found isn't a colorless one.
    """

    def play(folder: str, games: int = 200, **changes: Any) -> sim_rows.Row:
        """Runs a changed deck through one sim."""
        return run_sims.run_all(
            support.deck_profile(**changes),
            games,
            [folder],
            batches=1,
        )[0]

    sweep = play("land-sweep")["answer"]
    # One land that doesn't enter tapped or fetch.
    one_plain = play("land-sweep", lands=36, tapped=30, fetches=5)["answer"]
    flooded = play(
        "best-change", 400, lands=50, tapped=0, fetches=0, curve={3: 35}
    )
    usual = whole_deck.TYPICAL["lands"]
    far_off = {
        lands: set(
            play("land-sweep", 20, lands=lands, curve={2: 40})["details"][
                "by_lands"
            ]
        )
        for lands in (usual - 10, usual + 14)
    }
    # What the swaps put in: with green, without, colorless, and not known.
    green, not_green, colorless, unknown = (
        {
            swap["swap"].partition(" for ")[2]
            for swap in play(
                "best-change", 20, colors=colors, commander_known=known
            )["details"]["swaps"]
        }
        for colors, known in (
            ("WUG", True),
            ("WUR", True),
            ("", True),
            ("", False),
        )
    )
    no_basics = best_change.cuts(
        sim_run.new_run(support.deck_profile(lands=6, tapped=4, fetches=2), 100)
    )
    # Evolving Wilds enters tapped and fetches, and it's still one land: these
    # 36 have 30 that enter tapped and 12 that fetch.
    saved = support.read_json(support.CARDS)
    wilds = classify.build(
        deckfile.parse(
            "10 Evolving Wilds\n20 Simic Guildgate\n2 Misty Rainforest\n"
            "4 Forest\n63 Beast Within"
        ),
        saved,
        [],
    )[1]
    # Half tapped, half fetches, scaled to 39 lands: 19.5 of each.
    halves = classify.fit_to(
        support.deck_profile(
            cards=66, lands=26, tapped=13, fetches=13, curve={3: 26}
        )
    )
    checks = [
        (
            "scaled up, no more tapped lands and fetches than lands",
            halves["lands"] == 39 and card_changes.plain_lands(halves) == 0,
        ),
        (
            f"a land that enters tapped and fetches is one land: {wilds}",
            (wilds["lands"], wilds["tapped"], wilds["fetches"]) == (36, 30, 12)
            and card_changes.plain_lands(wilds) == 4,
        ),
        *(
            (
                f"a deck full of them plays, {folder}",
                bool(play(folder, 20, **wilds)["details"]),
            )
            for folder in ("your-deck", "land-sweep", "best-change", "plan")
        ),
        (
            "your deck and the typical deck",
            "/ typical" in play("your-deck")["answer"],
        ),
        (
            "33 to 39 lands, yours marked",
            all(f"{lands} lands" in sweep for lands in (33, 34, 35, 37, 38, 39))
            and "36* lands" in sweep,
        ),
        (
            f"far too many or few lands: up to {usual} are tried: {far_off}",
            far_off
            == {
                usual - 10: {*range(usual - 13, usual + 1)},
                usual + 14: {*range(usual, usual + 18)},
            },
        ),
        (
            "every land tapped: the deck still plays",
            "12* lands"
            in play("land-sweep", lands=12, tapped=10, fetches=2)["answer"],
        ),
        (
            f"the last land it can cut is cut, and no more: {one_plain}",
            "35 lands" in one_plain and "34 lands" not in one_plain,
        ),
        (
            "no other spells: skipped",
            play("land-sweep", curve={})["answer"].startswith("skipped"),
        ),
        *(
            (
                f"{folder} with {changes}: skipped, {skipped}",
                play(folder, 20, **changes)["answer"].startswith("skipped")
                == skipped,
            )
            for folder, changes, skipped in (
                # A hand is only asked about if the deck can be dealt it.
                ("solring", {"sol": 0}, True),
                ("solring", {"sol": 1}, False),
                ("two-land-hand", {"ramp": 0}, True),
                # A deck of 1-mana spells was told to keep four pricey ones.
                ("slow-hand", {"curve": {1: 40}}, True),
                ("slow-hand", {"curve": {1: 40, 4: 2, 8: 1}}, True),
                ("slow-hand", {"curve": {1: 40, 4: 2, 8: 2}}, False),
            )
        ),
        (
            "50 lands: the best swap cuts a land",
            flooded["answer"].startswith("cut a land for")
            and float(flooded["value"]) > 0,
        ),
        (
            f"only green adds mana creatures and land ramp: {not_green}",
            green - not_green
            == {
                "a 1-mana mana creature",
                "a land ramp spell (Rampant Growth)",
            }
            and "a 2-mana rock" in not_green,
        ),
        (
            f"no cheap colorless card draws two: {colorless}",
            not_green - colorless == {"a draw-two spell"},
        ),
        (
            f"colors not known: only what every color has: {unknown}",
            unknown == not_green,
        ),
        (
            "no basic land: none cut",
            [cut["what"] for _, cut in no_basics] == ["spell", "spell"],
        ),
    ]
    names = ["Sol Ring", "Exsanguinate"]
    checks.append(
        (
            "--as read",
            options.card_fixes(["exsanguinate = spell 6"], names)
            == {"exsanguinate": "spell 6"},
        )
    )
    for bad in ("Nope=rock", "Sol Ring=wizard", "Sol Ring", "Sol Ring=rock x"):
        try:
            options.card_fixes([bad], names)
            refused = False
        except SystemExit:
            refused = True
        checks.append((f"--as {bad!r} refused", refused))
    return support.tally("whole deck", checks + _few_spells(saved))


def _planned(
    step: tuple[card_changes.Cut, Any] | None,
    yours: sim_rows.GameStats,
    standard: sim_rows.GameStats,
) -> plan.Details:
    """Returns the plan question's details, recommending one step or none.

    Args:
        step: What it cuts and the kind it adds.
        yours: How the deck plays.
        standard: How the benchmark deck plays.
    """
    plans = [
        plan.Plan(
            steps=[{"cut": cut, "add": add, "count": 2}],
            cards=2,
            shortfall=0.0,
            result=support.game_stats(5.0),
        )
        for cut, add in ([step] if step else [])
    ]
    return plan.Details(
        standard=standard,
        yours=yours,
        shortfall=2.0,
        worth=plan.WORTH,
        most_cards=2,
        plans=plans,
        tried=1,
    )


def check_partners() -> int:
    """Checks that casting one of a pair of partners finds the other.

    A deck of 16 pairs was told that it runs out of cards: "Partner with"
    counted for nothing.
    """

    def card(
        name: str, partner: str, mana_value: int, does: str = ""
    ) -> scryfall.Card:
        """Returns a creature with "Partner with" another."""
        text = f"Partner with {partner}" if partner else ""
        return support.made_up_card(
            name, "Legendary Creature", mana_value, f"{text}\n{does}"
        ) | {"color_identity": []}

    draws = "Whenever this creature attacks, draw a card."
    cards = {
        each["name"]: each
        for each in (
            card("Sam", "Frodo", 3),
            card("Frodo", "Sam", 2, draws),
            card("Regna", "Krav", 6),
            card("Krav", "Regna", 5),
            card("Alone", "Missing", 1),
            card("Boss", "Friend", 4),
            card("Friend", "Boss", 3),
            card("Filler", "", 3),
        )
    }
    listing = "\n".join(f"1 {name}" for name in cards if name != "Filler")

    def build(
        leaders: list[str], copies: int = 91
    ) -> tuple[list[str], classify.Profile]:
        """Returns the cards marked as partners, and the deck's profile."""
        entries, deck = classify.build(
            deckfile.parse(listing + f"\n{copies} Filler"), cards, leaders
        )
        return [
            entry["name"] for entry in entries if entry.get("partner")
        ], deck

    marked, deck = build(["Boss"])
    curve = sim_loader.load("curve", "curve")
    spell, engine = curve.SPELL, curve.ENGINE
    library = curve.build_deck(
        curve={2: 30, 3: 1, 6: 32}, partners=[(3, 6), (2, engine), (3, 7)]
    )

    def drawn(first: tuple[object, ...], *others: tuple[object, ...]) -> int:
        """Counts the cards seen by turn 2, casting one 1-mana card."""
        lands = [(curve.LAND, 0)] * 30
        game = curve.play([lands[0], first], [*lands, *others], 9, 2)
        return int(game["drawn"][-1])

    same = {"curve": {3: 40, 6: 5}, "games": 300}
    plain = curve.deck_test(**same)
    paired = curve.deck_test(**same, partners=[(3, 6)] * 5)
    alone, together = (
        build(leaders)[1]["commander_ability"]
        for leaders in (["Boss"], ["Boss", "Friend"])
    )
    fitted = classify.fit_to(build(["Boss"], 191)[1])
    runs = [
        sim_run.new_run(support.deck_profile(partners=[(3, 4)] * pairs), 300)
        for pairs in (10, 0)
    ]
    with_pairs, without = (
        whole_deck.play(run, run.load("curve", "curve"))["empty_t8"]
        for run in runs
    )
    checks = [
        (
            f"cards whose partner is in the deck: {marked}",
            marked == ["Sam", "Frodo", "Regna", "Krav"],
        ),
        (
            f"the whole deck is played with them: {with_pairs}, {without}",
            with_pairs < without,
        ),
        (
            f"played by cost, or by kind: {deck.get('partners')}",
            deck.get("partners") == [("engine", 3), (5, 6)],
        ),
        (
            "a deck cut to 99 cards keeps its share of them",
            len(fitted["partners"]) == 1,
        ),
        (
            f"a commander brings its own: {alone}",
            alone == {"cast_draw": 1}
            and "brings Friend" in deck["commander_ability_notes"][0],
        ),
        (
            f"not one that leads the deck with it: {together}",
            together == {"partner": {"cost": 3}},
        ),
        (
            "the report counts them",
            "2 pairs" in partners.words(2) and not partners.words(0),
        ),
        (
            "in the library, a pair shares its number",
            [each for each in library if len(each) > 2]
            == [(spell, 2, engine), (spell, 3, 0), (spell, 6, 0)],
        ),
        (
            "cast one, and the other is in your hand",
            drawn((spell, 1, 0), (spell, 6, 0)) == 3,
        ),
        (
            "a draw engine is found by its kind",
            drawn((spell, 1, engine), (engine, 3)) == 3,
        ),
        (
            "nothing comes if it's no longer in your library",
            drawn((spell, 1, 0), (spell, 6, 1), (engine, 3)) == 2,
        ),
        (
            "off, the games are the same",
            plain == curve.deck_test(**same, partners=[]),
        ),
        (
            "on, more cards for the same curve",
            paired["drawn_t1_t8"] > plain["drawn_t1_t8"]
            and paired["curve"] == plain["curve"],
        ),
    ]
    return support.tally("partners", checks)


def check_ramp() -> int:
    """Checks the ramp question: your ramp against half of it.

    The half is exactly half, and keeps the Sol Ring: Sonic the Hedgehog's 6
    ramp cards were compared with 2 and no Sol Ring, and most of what ramp
    seemed to be worth was that one card. Ramp that only gets the commander
    out sooner is still worth having. And ramp isn't the place to cut when the
    plan adds some, as Amy Rose's report said, or the commander is late.
    """
    checks: list[tuple[str, bool]] = []
    for owned, half in (
        ({"sol": 1, "rock": 5}, {"sol": 1, "rock": 2}),
        ({"sol": 1, "rock": 6}, {"sol": 1, "rock": 2}),
        ({"sol": 0, "rock": 3, "dork": 4}, {"sol": 0, "rock": 1, "dork": 2}),
        ({"sol": 1, "rock": 1}, {"sol": 1, "rock": 0}),
        ({"sol": 1, "rock": 0}, {"sol": 0, "rock": 0}),
    ):
        left = ramp.halved(owned, "sol")
        checks.append((f"half of {owned} is {left}", left == half))
    more = "Your deck could use more cheap ramp"
    too_much = "You may have more ramp than your deck can use"
    spell: card_changes.Cut = {"what": "spell", "cost": 4}
    rock: card_changes.Cut = {"what": "ramp", "kind": "rock"}
    on_time: dict[health.SignKey, float] = {}
    late: dict[health.SignKey, float] = {"cmdr_turn": 1.0}
    stuck: dict[health.SignKey, float] = {"stuck_t4": 0.3}
    idle: dict[health.SignKey, float] = {"idle_t2_t4": 0.3, "wasted_t1_t8": 3.0}
    adds_ramp = best_change.Details(
        yours=5.0,
        smallest_gain=0.1,
        swaps=[
            {
                "swap": "cut a land for a 2-mana rock",
                "step": {"cut": {"what": "land"}, "add": "rock", "count": 1},
                "t8": 1.0,
                "t12": 1.0,
            }
        ],
    )
    for mana, turns, behind, plan_step, wanted in (
        (2.0, 0.0, on_time, None, "Your ramp pulls its weight"),
        (-2.0, 0.5, on_time, None, too_much),
        (0.0, 0.3, on_time, None, "Your ramp gets your commander out sooner"),
        (0.0, 0.1, on_time, None, "Your ramp makes little difference"),
        (
            0.0,
            0.1,
            on_time,
            (spell, "engine"),
            "Your ramp makes little difference",
        ),
        (0.0, 0.1, on_time, (spell, "rock"), more),
        (-2.0, 0.5, on_time, (spell, "rock"), more),
        (0.0, 0.1, late, None, more),
        (-2.0, 0.5, late, (rock, "engine"), too_much),
        # Muldrotha's cheap deck, out of cards, was told to add ramp.
        (-2.0, 0.5, late, None, "Your ramp is there for your commander"),
        (-2.0, 0.1, late, None, "Ramp isn't what your deck is short of"),
        # Codie's was short of lands, and more ramp made it slower.
        (0.4, 0.1, stuck, None, "Ramp isn't what your deck is short of"),
        (-0.4, 0.1, stuck, None, "Ramp isn't what your deck is short of"),
        (-0.4, 0.1, stuck, (spell, "rock"), more),
        (2.0, 0.0, late, (spell, "rock"), "Your ramp pulls its weight"),
        # One was told to add ramp here, and to play less for the mana it
        # left unused, with nothing to say why.
        (0.0, 0.1, idle, None, more),
        # Sisay, Weatherlight Captain's looked good, and the plan cut four.
        (2.0, 0.0, on_time, (rock, "engine"), "Your ramp pulls its weight"),
    ):
        yours, less = support.game_stats(5.0), support.game_stats(5.0)
        yours["spent_t1_t8"] += mana
        less["cmdr_turn"] += turns
        benchmark = support.game_stats(5.0)
        for sign, worse in behind.items():
            benchmark[sign] -= worse
        rows = {
            folder: sim_rows.Row(
                folder=folder,
                question="",
                answer="",
                value="",
                value_label="",
                margin=0.1,
                games="",
                details=details,
            )
            for folder, details in (
                (
                    "ramp",
                    ramp.Details(
                        ramp=6,
                        half=3,
                        yours=yours,
                        with_half=less,
                        sol_kept=True,
                        pair=False,
                    ),
                ),
                ("your-deck", {"yours": yours, "typical": benchmark}),
                ("plan", _planned(plan_step, yours, benchmark)),
                *([("best-change", adds_ramp)] if behind is idle else []),
            )
        }
        finding = ramp.QUESTION.verdict_in(rows)
        said = f"{finding['title']}. {finding['text']}" if finding else ""
        checks.append(
            (
                f"{mana} more mana, {turns} turns sooner, behind {behind}, "
                f"plan {plan_step}: {said}",
                said.startswith(f"{wanted}. ")
                and "half as many (3, Sol Ring included)" in said
                and "0.0" not in said
                and ("The plan still cuts" in said)
                == (mana > 0 and plan_step == (rock, "engine"))
                and ("asks for less ramp instead" in said) == (behind is idle),
            )
        )
    # Two commanders were "your commander", out by the turn both are.
    fast, slow = support.game_stats(5.0), support.game_stats(5.0)
    slow["cmdr_turn"] += 1.0
    for pair, said_so in (
        (
            True,
            ("both your commanders are out 1.0", "Both your commanders are"),
        ),
        (False, ("your commander comes out 1.0", "Your commander comes down")),
    ):
        two = ramp.Details(
            ramp=6, half=3, yours=fast, with_half=slow, sol_kept=True, pair=pair
        )
        whole = your_deck.Details(
            yours=fast,
            typical=slow,
            typical_deck=whole_deck.TYPICAL,
            causes=[],
            pair=pair,
        )
        assert ramp.QUESTION.verdict
        assert your_deck.QUESTION.verdict
        texts = (
            ramp.QUESTION.verdict(two, 0.1, {})["text"],
            your_deck.QUESTION.verdict(whole, 0.1, {})["text"],
        )
        checks += [
            (f"pair {pair}: {text}", said in text)
            for text, said in zip(texts, said_so, strict=True)
        ]
    # A deck with one ramp card was told "half as many (0)".
    for count, words in (
        (1, "With your 1 ramp card instead of none, you spend"),
        (2, "With your 2 ramp cards instead of half as many (1), you spend"),
    ):
        few = ramp.Details(
            ramp=count,
            half=count // 2,
            yours=support.game_stats(5.0),
            with_half=support.game_stats(5.0),
            sol_kept=False,
            pair=False,
        )
        assert ramp.QUESTION.verdict
        said = ramp.QUESTION.verdict(few, 0.1, {})["text"]
        checks.append((f"{count} ramp: {said}", said.startswith(words)))
    # Francisco and Thrasios's deck, told to play 3 more lands, was told to
    # cut its one ramp card first.
    with mock.patch.object(land_sweep, "advised") as advised_lands:
        for lands, words in (
            (3, "It's more lands that help your deck."),
            (0, "look at your ramp first."),
            (-3, "look at your ramp first."),
        ):
            advised_lands.return_value = collections.Counter(lands=lands)
            assert ramp.QUESTION.verdict
            said = ramp.QUESTION.verdict(few, 0.1, {})["text"]
            checks.append((f"{lands} lands: {said}", said.endswith(words)))
    # Q's deck has none, and "your ramp minus half of it" was "0.00, give or
    # take 0.00".
    none = support.deck_profile(ramp=0, sol=0, rocks=0, dorks=0, growth=0)
    for deck in (none, support.deck_profile()):
        (row,) = run_sims.run_all(deck, 200, ["ramp"])
        note = ramp.QUESTION.note_in({"ramp": row})
        checks.append(
            (f"{deck['ramp']} ramp: {note!r}", bool(note) == bool(deck["ramp"]))
        )
    # Sonic the Hedgehog, who isn't green, was told to play Llanowar Elves.
    one_color = {
        name
        for by_color in card_changes.EXAMPLES.values()
        for color, names in by_color.items()
        if color
        for name in names
    }
    advised = " ".join(sign.fix for sign in health.SIGNS)
    named = [name for name in one_color if name in advised]
    checks.append((f"advice every deck can take: not {named}", not named))
    return support.tally("ramp", checks)


def check_fixing() -> int:
    """Checks the colors question: your lands against perfect ones.

    The video's own lands, listed one by one, play the video's own games.
    Your deck plays its own kinds of ramp and card draw, not the video's mix.
    Lands that all make every color cost nothing, and fewer of them cost
    more. The perfect deck's Rampant Growths still find a land, so it never
    loses to a deck of basics. A commander pays its own cost, not one mana
    of each of its colors, which a 3-mana five-color one couldn't.
    """
    engine = sim_loader.load("curve", "curve")
    fixing = sim_loader.load("colors", "fixing")
    listed = [
        card[2]
        for card in fixing.make_deck(colors="GUR", duals=6)
        if fixing.is_land(card)
    ]
    video, same = (
        fixing.deck_test(colors="GUR", duals=6, games=150, land_list=lands)
        for lands in (None, listed)
    )
    counted, by_kind = (
        fixing.deck_test(colors="GUR", games=150, ramp=ramp, draw=draw)
        for ramp, draw in (
            (8, 10),
            (engine.ramp_mix(8), engine.draw_mix(10)),
        )
    )

    def play(**changes: Any) -> sim_rows.Row:
        """Asks the question of a changed deck."""
        return run_sims.run_all(
            support.deck_profile(**changes),
            400,
            ["colors"],
            batches=1,
        )[0]

    def cost(lands: dict[str, int], **changes: Any) -> float:
        """Returns the mana by turn 8 these lands' colors cost."""
        colors = "".join(color for color in "WUBRG" if color in "".join(lands))
        row = play(
            **{
                "colors": colors,
                "commander_pips": [colors],
                "land_colors": lands,
                "spell_colors": dict.fromkeys(colors, 20),
                "commander": 5,
            }
            | changes
        )
        return -float(row["value"])

    perfect = cost({"UG": 36})
    some, none = cost({"UG": 12, "U": 12, "G": 12}), cost({"U": 18, "G": 18})
    ramped = cost({"U": 18, "G": 18}, growth=8, cult=6, ramp=20)
    no_green = cost({"W": 18, "B": 18})
    # Captain Rex Nebula's deck is half colorless artifacts, which were all
    # charged a color.
    artifacts = cost(
        {"U": 18, "G": 18}, colorless={"spell": 0.9, "ramp": 0, "draw": 0.5}
    )
    half = fixing.make_deck(
        colors="GU", no_color={"spell": 0.5, "ramp": 1.0, "draw": 0}
    )
    needs_none = {
        kind: [card[2] == "" for card in half if card[0] == kind]
        for kind in (engine.SPELL, engine.GROWTH, engine.DRAW2)
    }
    # Six cards that draw every turn, or six that draw once: the videos'
    # typical mix of six is the same cards for both.
    none_drawn = dict.fromkeys(("cantrip", "draw2", "draw3", "engine"), 0)
    drawn = [
        play(
            colors="GU",
            commander_pips=["GU"],
            land_colors={"UG": 36},
            **none_drawn | {kind: 6},
        )["details"]["yours"]["spent_t1_t12"]
        for kind in ("engine", "cantrip")
    ]
    # A mostly red deck, with card draw that's all red or all blue. (Sonic the
    # Hedgehog's is mostly red, and was paid for in blue.)
    red_draw, blue_draw = (
        play(
            colors="UR",
            commander_pips=["R"],
            land_colors={"R": 30, "U": 6},
            spell_colors={"U": 5, "R": 40},
            draw_colors={color: 6},
        )["details"]["yours"]["spent_t1_t12"]
        for color in "RU"
    )
    # Plargg, Dean of Chaos's deck has 35 Mountains and 1 white card.
    one_gold, all_gold = (
        cost(
            {"R": 35, "WR": 1},
            spell_needs=needs,
            commander_pips=["R"],
            draw_colors={"R": 1},
            ramp_colors={"R": 1},
        )
        for needs in ({"R": 52, "WR": 1}, {"WR": 53})
    )
    three = support.deck_profile(
        colors="WUB", land_colors={"WUB": 36}, spell_needs={"W": 2, "WU": 2}
    )
    # Two five-color decks were told their lands held them back more than they
    # do: a 1-mana spell that needed two colors tapped nearly every land. Half
    # of these spells are gold, and the cheapest cost 1.
    needs_five = support.deck_profile(
        colors="WUBRG",
        land_colors={"WUBRG": 36},
        spell_needs={"WUBRG": 1, "W": 1},
    )
    colored = {
        folder: [
            card
            for card in sim_loader.load(folder, sim).make_deck(
                colors="WUBRG",
                **{"curve": {1: 20, 2: 10, 3: 10}}
                if folder == "colors"
                else {"avg": 1.5},
                **deck_colors.spell_colors(needs_five, gold_colors),
            )
            if card[0] == engine.SPELL
        ]
        for folder, sim, gold_colors in (
            ("colors", "fixing", deck_colors.PAIR),
            ("missing-color", "colorsim", 5),
        )
    }
    too_colored = {
        folder: [card for card in spells if len(card[2]) > card[1]]
        for folder, spells in colored.items()
    }
    # Cutting those down to one color left fewer gold cards, none of them green.
    pairs = [card[2] for card in colored["colors"] if len(set(card[2])) > 1]
    five = dict.fromkeys("WUBRG", 7) | {"WUBRG": 1}
    cheap = play(
        colors="WUBRG", commander_pips=["W"], land_colors=five, commander=3
    )
    pair = play(
        colors="URG",
        commander=5,
        commander_costs=[3, 5],
        commander_pips=["RG", "U"],
        land_colors={"U": 12, "R": 12, "G": 12},
    )
    # 33 lands, which the sims' 99 cards make 36.
    limited = play(
        colors="UG",
        land_colors={"U": 11, "G": 10, "": 12},
        limited_lands=12,
    )
    cards = {
        "{2}{G}{G}": ["G", "G"],
        "{1}{W/U}": ["WU"],
        # One white is the cheapest way to pay {2/W}.
        "{2/W}{G}": ["W", "G"],
        # Phyrexian mana is paid with life, so it needs no color.
        "{2}{B/P}{G/U/P}": [],
        "{5}": [],
    }
    checks = [
        ("the video's lands, listed, play its games", video == same),
        ("and its ramp and draw, by kind, do too", counted == by_kind),
        (
            f"your own kind of card draw is played: {drawn}",
            drawn[0] > drawn[1] + 0.5,
        ),
        (
            f"and paid for in its own color: {red_draw}, {blue_draw}",
            red_draw > blue_draw + 0.2,
        ),
        (
            "spells split by weight",
            fixing.weighted_split(5, "GU", [3, 1]) == list("GGGGU"),
        ),
        (f"perfect lands cost nothing: {perfect:.2f}", abs(perfect) < 0.05),
        (
            f"fewer lands of two colors cost more: {some:.2f}, {none:.2f}",
            0 < some < none,
        ),
        (f"land search finds lands in both: {ramped:.2f}", ramped > 0),
        (f"a deck without green: {no_green:.2f}", no_green > 0),
        (
            f"colorless cards don't wait for a color: {artifacts:.2f}",
            artifacts < none / 2,
        ),
        (
            f"half the spells need no color, all the ramp and no draw: "
            f"{needs_none}",
            sum(needs_none[engine.SPELL]) == len(needs_none[engine.SPELL]) // 2
            and all(needs_none[engine.GROWTH])
            and not any(needs_none[engine.DRAW2]),
        ),
        (
            "an artifact and a card of another color need none of yours",
            classify.colorless_share(
                [
                    {"kind": "spell", "qty": 2, "pips": []},
                    {"kind": "spell", "qty": 1, "pips": ["B"]},
                    {"kind": "spell", "qty": 3, "pips": ["GB"]},
                    {"kind": "rock", "qty": 9, "pips": []},
                ],
                ["spell"],
                "GU",
            )
            == 0.5,
        ),
        (
            f"a cheap five-color commander: {cheap['answer']}",
            "commander turn" in cheap["answer"],
        ),
        (
            f"two commanders: {pair['answer']}",
            "both commanders out turn" in pair["answer"],
        ),
        (
            "the lands it names are counted in your deck, not the sims' 99",
            limited["details"]["colorless"] == limited["details"]["limited"],
        ),
        ("one color: skipped", "skipped" in play(colors="G")["answer"]),
        (
            f"one gold card in a red deck costs little: {one_gold:.2f}, "
            f"{all_gold:.2f}",
            one_gold < 0.3 < all_gold,
        ),
        (
            "cards counted by all the colors they need",
            classify.spell_needs(
                [
                    {"kind": "spell", "qty": 2, "pips": ["G", "W"]},
                    {"kind": "spell", "qty": 1, "pips": ["WU", "G"]},
                    {"kind": "spell", "qty": 4, "pips": []},
                ],
                "WUG",
                {"WG": 9, "U": 8},
            )
            == {"WG": 3},
        ),
        (
            "a card of two colors out of three is gold where a pair is",
            deck_colors.spell_colors(three, 2)
            == {"split": [2, 0, 0], "gold": 0.5, "gold_fits": True}
            and deck_colors.spell_colors(three, 3)
            == {"split": [4, 2, 0], "gold": 0.0, "gold_fits": True},
        ),
        (
            f"no card needs more colored mana than it costs: {too_colored}",
            not any(too_colored.values()),
        ),
        (
            f"and the deck keeps its gold cards, in every color: {pairs}",
            len(pairs) == len(colored["colors"]) // 2
            and set("".join(pairs)) == set("WUBRG"),
        ),
        (
            "a hybrid symbol is paid by the color more lands make",
            classify.pay_with(["WU", "G"], "WUG", {"WG": 9, "U": 8}) == "WG",
        ),
        (
            "a color that isn't the deck's is left out",
            classify.pay_with(["R", "G"], "UG", {"UG": 36}) == "G",
        ),
    ]
    checks += [
        (
            f"{mana_cost} needs {needs}",
            cardtext.pips(
                support.made_up_card("Cost", "Sorcery", 0, "")
                | {"mana_cost": mana_cost}
            )
            == needs,
        )
        for mana_cost, needs in cards.items()
    ]
    # Beluna Grandsquall // Seek Thrills: her Adventure is a spell of its own,
    # so its colors aren't part of what she costs.
    adventurer = support.made_up_card("Beluna", "Creature", 3, "Trample.") | {
        "mana_cost": "{G}{U}{R} // {2}{G}{U}{R}",
        "color_identity": ["G", "R", "U"],
        "layout": "adventure",
        "faces": [
            {
                "name": name,
                "type_line": type_line,
                "mana_cost": mana_cost,
                "oracle_text": "Trample.",
            }
            for name, type_line, mana_cost in (
                ("Beluna", "Creature", "{G}{U}{R}"),
                ("Seek Thrills", "Sorcery", "{2}{G}{U}{R}"),
            )
        ],
    }
    needs = classify.profile([], [adventurer])["pips"]
    checks.append(
        (
            f"an Adventure commander needs only her own colors: {needs}",
            needs == 3,
        )
    )
    return support.tally("fixing", checks)


def check_timing() -> int:
    """Checks commander timing counts the colors your lands really make.

    Sonic the Hedgehog's report said turn 3.8 and "colors counted", with every
    land making every color. With his lands it's turn 4.2.
    """
    colors = {"colors": "WUR", "commander_pips": ["WUR"], "commander": 4}

    def timed(**changes: Any) -> sim_rows.Rows:
        """Asks both questions about when a changed deck's commander is out."""
        deck = support.deck_profile(**colors | changes)
        asked = ["bonus-01", "colors"][: 1 + (len(deck["colors"]) > 1)]
        rows = run_sims.run_all(deck, 400, asked, batches=1)
        return {row["folder"]: row for row in rows}

    basics = timed(land_colors={"W": 12, "U": 12, "R": 12})
    perfect = timed(land_colors={"WUR": 36})
    red = {"colors": "R", "commander_pips": ["RR"]}
    mountains = timed(**red, land_colors={"R": 36})
    wastes = timed(**red, land_colors={"R": 24, "": 12})
    colorless = timed(colors="", commander_pips=[""], land_colors={"": 36})
    turns = [
        rows["bonus-01"]["details"]["turn"]
        for rows in (perfect, basics, mountains, wastes, colorless)
    ]
    saying = [
        bonus_01.QUESTION.verdict_in(rows) or {"text": ""}
        for rows in (basics, colorless)
    ]
    whole = {
        "yours": support.game_stats(4.0), "typical": support.game_stats(4.0),
        "typical_deck": {"lands": 36, "ramp": 8, "draw": 10, "avg": 3.2},
    }  # fmt: skip
    row = basics["bonus-01"]
    late = row["details"] | {"turn": 5.0, "by_turn": {4: 0.3}}
    # The health check's turn 4.0 is another sim's: it isn't what decides.
    fixes = [
        bonus_01.QUESTION.verdict_in(
            {
                "bonus-01": row | {"details": late | {"perfect_turn": turn}},
                "your-deck": row | {"folder": "your-deck", "details": whole},
            }
        )
        or {"text": ""}
        for turn in (4.7, 4.9)
    ]
    # The Second Doctor and Vislor Turlough, who cost 4 each, are both out on
    # turn 5 at best: 59% by turn 4 isn't late.
    dues = [
        bonus_01.QUESTION.verdict_in(
            {
                "bonus-01": row
                | {
                    "details": row["details"]
                    | {"costs": costs, "commander": costs[-1], "turn": 4.5}
                    | {"by_turn": {4: 0.55, 5: 0.9}}
                }
            }
        )
        or {"title": "", "text": ""}
        for costs in ([4, 4], [3, 4], [4])
    ]
    return support.tally(
        "timing",
        [
            (f"two that cost 4 are due on turn 5: {dues[0]['text']}",
             dues[0]["title"] == "Your commanders are usually out on time"
             and "both out" in dues[0]["text"]
             and "by turn 5 in 90%" in dues[0]["text"]),
            (f"3 and 4 are due on turn 4: {dues[1]['title']}",
             dues[1]["title"] == "Your commanders are often out late"),
            (f"and so is one that costs 4: {dues[2]['title']}",
             dues[2]["title"] == "Your commander often comes down late"),
            (f"one-color lands are later than perfect ones: {turns}",
             turns[0] + 0.2 < turns[1]),
            (f"colorless lands hold back a one-color deck: {turns}",
             turns[2] + 0.05 < turns[3]),
            (f"a colorless commander needs no colors: {turns}",
             turns[4] < turns[3]),
            (
                "the colors question has the same turn",
                basics["colors"]["details"]["yours"]["cmdr_turn"] == turns[1],
            ),
            (
                "and the same one for perfect lands",
                basics["colors"]["details"]["perfect"]["cmdr_turn"]
                == basics["bonus-01"]["details"]["perfect_turn"],
            ),
            (f"it says it counts them: {saying[0]['text']}",
             "the colors your lands make" in saying[0]["text"]),
            (f"or not, with none: {saying[1]['text']}",
             "color" not in saying[1]["text"]),
            (f"held back by colors, fix the lands: {fixes[0]['text']}",
             "Lands that make more of your colors" in fixes[0]["text"]),
            (f"if not, play ramp: {fixes[1]['text']}",
             "Lands that make" not in fixes[1]["text"]
             and "ramp" in fixes[1]["text"]),
        ],
    )  # fmt: skip


def check_missing_color() -> int:
    """Checks the missing-color question charges a commander's own cost.

    Sisay, Weatherlight Captain costs {2}{W} in a five-color deck: she needs
    one white, not one mana of each color, which 3 mana can't pay. Two
    commanders each pay their own cost too, not their color identity.
    """

    def play(**changes: Any) -> sim_rows.Row:
        """Asks the question of a changed deck."""
        return run_sims.run_all(
            support.deck_profile(**changes),
            400,
            ["missing-color"],
            batches=1,
        )[0]

    def turns(**changes: Any) -> tuple[float, float]:
        """Returns the commander's turn, keeping and after a mulligan."""
        answer = play(**changes)["answer"]
        found = re.search(r" turn ([\d.]+),.*mulligan: \d+%, ([\d.]+)", answer)
        if not found:
            raise ValueError(f"no commander turns in {answer!r}")
        return float(found[1]), float(found[2])

    five: dict[str, Any] = {
        "colors": "WUBRG",
        "commander_colors": ["WUBRG"],
        "land_colors": dict.fromkeys("WUBRG", 7) | {"WUBRG": 1},
    }
    sisay = turns(commander=3, commander_pips=["W"], **five)
    golos = turns(commander=5, commander_pips=[""], **five)
    jodah = turns(commander=5, commander_pips=["WUBRG"], **five)
    two: dict[str, Any] = {
        "colors": "URG",
        "commander": 5,
        "commander_costs": [3, 5],
        "commander_colors": ["RG", "UG"],
        "land_colors": {"U": 12, "R": 12, "G": 12},
    }
    one_each = turns(commander_pips=["R", "U"], **two)
    three_each = turns(commander_pips=["RRR", "UUU"], **two)
    rex: dict[str, Any] = {
        "colors": "WR",
        "commander": 3,
        "commander_pips": ["RW"],
        "land_colors": {"R": 18, "W": 18},
    }
    colored, artifacts = (
        float(play(colorless={"spell": share}, **rex)["value"])
        for share in (0.0, 0.6)
    )
    costs = {
        "one commander": (
            {"commander_pips": ["W"], **five},
            {"cmdr_colors": "W", "partner": None},
        ),
        "two commanders": (
            {"commander_pips": ["R", "U"], **two},
            {"cmdr_colors": "R", "partner": (3, "U")},
        ),
        "no real cost, 4 mana": (
            {"commander": 4, **five},
            {"cmdr_colors": "WUBR", "partner": None},
        ),
    }
    row = play(**five)
    asked = row["question"]
    details = missing_color.QUESTION.details_in({"missing-color": row})
    assert details and missing_color.QUESTION.hand_name
    hand = missing_color.QUESTION.hand_name(details)
    checks = [
        (
            f"its hand, in words: {hand}",
            hand == "3 white lands, no blue, black, red or green",
        ),
        (
            f"one land makes every color, not make: {asked}",
            "(1 of your lands makes every color)" in asked,
        ),
        (
            f"a 3-mana five-color commander comes down on time: {sisay}",
            sisay[0] < 6 and sisay[1] < 5,
        ),
        (
            f"one that needs no colors beats one that needs all five: "
            f"{golos}, {jodah}",
            golos[0] < jodah[0] and golos[1] < jodah[1],
        ),
        (
            f"two commanders with more colored mana in their costs come "
            f"down later: {one_each}, {three_each}",
            one_each[0] < three_each[0] and one_each[1] < three_each[1],
        ),
        (
            f"three lands of one color are a better keep with colorless "
            f"cards: {artifacts:.1f}, {colored:.1f}",
            artifacts > colored + 0.5,
        ),
    ]
    checks += [
        (
            f"{label}: pays {pays}",
            deck_colors.commander_cost(support.deck_profile(**changes)) == pays,
        )
        for label, (changes, pays) in costs.items()
    ]
    return support.tally("missing-color", checks)


def plan_cards(changes: whole_deck.Changes) -> int:
    """Returns how many cards a plan's deck has, lands to spells."""
    return (
        changes["lands"]
        + sum(changes["ramp"].values())
        + sum(changes["draw"].values())
        + sum(changes["curve"].values())
    )


def check_plan() -> int:
    """Checks the plan sim and the vital signs.

    Every plan keeps the deck's size and never cuts more of a kind than the
    deck has; green ramp is tried only in a green deck; and the vital signs'
    verdicts (health.py) and the plan's card names (card_changes.py) follow
    their rules.
    """
    checks: list[tuple[str, bool]] = []
    # The last deck has more fetches than tapped lands (Ur-Dragon's).
    for colors, tapped, fetches in (("G", 4, 2), ("WU", 4, 2), ("G", 2, 10)):
        deck = support.deck_profile(
            colors=colors, tapped=tapped, fetches=fetches
        )
        run = sim_run.new_run(deck, 100)
        sim = run.load("curve", "curve")
        moves = plan.moves(run, sim)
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
            for steps in plan.combinations(moves)
            if (changes := card_changes.changes(run, sim, steps)) is not None
        ]
        checks += [
            (
                f"{colors}, {fetches} fetches: every plan keeps {size} cards",
                bool(made)
                and all(plan_cards(changes) == size for changes in made),
            ),
            (
                f"{colors}, {fetches} fetches: green ramp only in green",
                any(add == "dork" for _, add in moves) == (colors == "G"),
            ),
            (
                f"{colors}, {fetches} fetches: big spells for cheap ones and "
                "for rocks",
                sorted(cut["what"] for cut, add in moves if add == "big")
                == ["ramp", "spell"],
            ),
            (
                f"{colors}, {fetches} fetches: no plan adds big spells and "
                "cuts them for cheap ones",
                all(
                    not {"big", "spell"} <= {step["add"] for step in steps}
                    for steps in plan.combinations(moves)
                ),
            ),
            (
                f"{colors}, {fetches} fetches: no plan cuts what it adds",
                not any(
                    card_changes.adds_back(step["add"], other["cut"])
                    for steps in plan.combinations(moves)
                    for step in steps
                    for other in steps
                ),
            ),
        ]
    # The Wandering Minstrel's lands enter untapped, and its plan was to swap
    # four tapped ones.
    for untaps, swaps in ((False, True), (True, False)):
        deck = support.deck_profile(tapped=4)
        if untaps:
            deck["commander_untaps"] = "The Wandering Piper"
        run = sim_run.new_run(deck, 100)
        cuts = {
            cut["what"]
            for cut, _ in plan.moves(run, run.load("curve", "curve"))
        }
        checks.append(
            (
                f"commander untaps {untaps}: tapped lands swapped {swaps}",
                ("tapped" in cuts) == swaps,
            )
        )
    # A Sonic deck was told to cut 8-mana spells for 2-mana ones, and then
    # 2-mana spells for lands.
    top: card_changes.Cut = {"what": "spell", "cost": 8}
    two: card_changes.Cut = {"what": "spell", "cost": 2}
    checks.append(
        (
            "two changes that meet are one",
            plan.combinations([(top, "spell"), (two, "lands")])[-1]
            == [{"cut": top, "add": "lands", "count": plan.PAIR}],
        )
    )
    entries: list[classify.Entry] = [
        {"name": "Forest", "kind": "land", "mv": 0},
        {"name": "Temple of Plenty", "kind": "land", "mv": 0, "tapped": True},
        {"name": "Chromatic Lantern", "kind": "rock", "mv": 3},
        {"name": "Arcane Signet", "kind": "rock", "mv": 2},
    ]
    spells: list[classify.Entry] = [
        {"name": "Hulking Raptor", "kind": "spell", "mv": 4,
         "not_modeled": "makes mana"},
        {"name": "Notion Thief", "kind": "spell", "mv": 4, "not_modeled": ""},
        {"name": "Wonder", "kind": "spell", "mv": 4, "not_modeled": ""},
        {"name": "Archfiend", "kind": "spell", "mv": 8, "not_modeled": ""},
        {"name": "Omniscience", "kind": "spell", "mv": 10, "not_modeled": ""},
    ]  # fmt: skip
    good_rocks: list[classify.Entry] = [
        {"name": name, "kind": "rock", "mv": mv,
         "not_modeled": "makes more mana"}
        for name, mv in (("Dynamo", 4), ("Torque", 2))
    ]  # fmt: skip
    benchmark = support.game_stats(0.3)
    checks += [
        ("same as the benchmark is healthy",
         judged("empty_t8", 0.3, 0.3).yours.status == health.HEALTHY),
        ("a little worse is worth a look",
         judged("empty_t8", 0.4, 0.3).yours.status == health.WATCH),
        ("much worse needs work",
         judged("empty_t8", 0.6, 0.3).yours.status == health.WORK),
        # Subtracting the benchmark first gives 2.500000000000001, not 2.5.
        ("exactly at the yellow limit is still yellow",
         judged("wasted_t1_t8", 7.291666666666667 + 2.5, 7.291666666666667)
         .yours.status == health.WATCH),
        ("no shortfall at the benchmark",
         health.shortfall(benchmark, benchmark) == 0.0),
        ("a sign that was off isn't fixed by a nudge",
         _nudged() == [False, True]),
        ("a land cut names the basic",
         card_changes.cut_words({"what": "land"}, 2, entries)
         == "two basic lands (Forest)"),
        ("a ramp cut names the priciest",
         card_changes.cut_words({"what": "ramp", "kind": "rock"}, 1, entries)
         == "Chromatic Lantern (your priciest mana rock)"),
        ("a ramp cut names all of the priciest",
         card_changes.cut_words(
             {"what": "ramp", "kind": "rock"}, 2,
             [*entries, {"name": "Coalition Relic", "kind": "rock", "mv": 3}])
         == "Chromatic Lantern and Coalition Relic (your priciest mana "
            "rocks)"),
        # A made-up deck's plan cut Thran Dynamo and Mox Diamond as plain
        # rocks, since it had too few others to cut.
        ("a ramp cut with too few plain ones says where the rest come from",
         card_changes.cut_words(
             {"what": "ramp", "kind": "rock"}, 3, [*entries, *good_rocks])
         == "three of your four mana rocks: Arcane Signet and Chromatic "
            "Lantern first, then the one you'd miss least of the rest, which "
            "are worth more here than the sims count (Dynamo and Torque)"),
        ("a ramp cut passes over a pricier rock that's worth more",
         card_changes.cut_words(
             {"what": "ramp", "kind": "rock"}, 1, [*entries, *good_rocks])
         == "one of your mana rocks, the priciest first: Chromatic Lantern, "
            "Arcane Signet; keep Dynamo and Torque if you can, since they do "
            "more or cost less than the sims count"),
        ("a spell cut keeps the ones that make mana",
         card_changes.cut_words({"what": "spell", "cost": 4}, 1, spells)
         == "one of your three spells that cost 4, the ones you like least "
            "(Notion Thief and Wonder); keep Hulking Raptor if you can, "
            "since it does more or costs less than the sims count"),
        # Knuckles the Echidna: one plain 3-mana spell, 12 that make
        # Treasure, and two to cut.
        ("a spell cut with too few plain ones says where the rest come from",
         card_changes.cut_words(
             {"what": "spell", "cost": 4}, 2,
             [spells[0], spells[0] | {"name": "Raptor B"}, spells[1]])
         == "two of your three spells that cost 4: Notion Thief first, then "
            "the one you'd miss least of the rest, which are worth more here "
            "than the sims count (Hulking Raptor and Raptor B)"),
        # Captain Benjamin Sisko's plan named two of his Officers.
        ("a cut keeps the cards your commander works with, and says why",
         card_changes.cut_words(
             {"what": "spell", "cost": 4}, 1,
             [*spells, {"name": "Captain Kirk", "kind": "spell", "mv": 4,
                        "wanted": "Sisko, whose text names Officers"}])
         == "one of your four spells that cost 4, the ones you like least "
            "(Notion Thief and Wonder); keep Captain Kirk for Sisko, whose "
            "text names Officers; keep Hulking Raptor too, if you can, since "
            "it does more or costs less than the sims count"),
        # A made-up deck was told to take out Hymn of the Wilds, which is
        # banned, and to keep it if it could.
        ("a cut doesn't spare a card that has to come out anyway",
         card_changes.cut_words(
             {"what": "spell", "cost": 4}, 1, spells, {"Hulking Raptor"})
         == "one of your three spells that cost 4, the ones you like least "
            "(Hulking Raptor, Notion Thief and Wonder)"),
        ("a spell cut with just enough plain ones keeps the others",
         card_changes.cut_words({"what": "spell", "cost": 4}, 2, spells)
         == "two of your three spells that cost 4, Notion Thief and Wonder "
            "first; keep Hulking Raptor if you can, since it does more or "
            "costs less than the sims count"),
        ("names with commas in them stay apart",
         card_changes.cut_words(
             {"what": "spell", "cost": 4}, 2,
             [spells[1], spells[2] | {"name": "Sidisi, Brood Tyrant"}])
         == "Notion Thief and Sidisi, Brood Tyrant (your spells that cost 4)"),
        # Ashling, the Limitless: nine 2-mana spells that make mana or cost
        # less, and the plan cut four with no word of that.
        ("a spell cut with only such cards names them, and says so",
         card_changes.cut_words({"what": "spell", "cost": 4}, 1,
                          [spells[0], spells[0] | {"name": "Raptor B"}])
         == "one of your two spells that cost 4, the ones you'd miss least, "
            "since all of them are worth more here than the sims count "
            "(Hulking Raptor and Raptor B)"),
        # Scion of the Ur-Dragon's plan cut Animate Dead from a deck full of
        # Dragons to bring back, and said nothing of it.
        ("a cut of every card at a cost says which are worth more",
         card_changes.cut_words({"what": "spell", "cost": 4}, 2, spells[:2])
         == "Hulking Raptor and Notion Thief (your spells that cost 4); "
            "Hulking Raptor is worth more here than the sims count, so losing "
            "it costs you more than the numbers show"),
        ("a cut of the priciest counts 8 or more",
         card_changes.cut_words({"what": "spell", "cost": 8}, 2, spells)
         == "Archfiend and Omniscience (your spells that cost 8 or more)"),
        ("a count next to a cost is a word",
         card_changes.add_words("spell", 2, "", set()) == "two 2-mana spells"),
        ("a ramp cut of the whole kind says so",
         card_changes.cut_words({"what": "ramp", "kind": "rock"}, 2, entries)
         == "Arcane Signet and Chromatic Lantern (all your mana rocks)"),
        # Palladium Myr, which makes two mana, was named as one to cut.
        ("a ramp cut keeps a rock that makes more than the sims count",
         card_changes.cut_words(
             {"what": "ramp", "kind": "rock"}, 2,
             [*entries, {"name": "Commander's Sphere", "kind": "rock",
                         "mv": 3},
              {"name": "Two-Mana Myr", "kind": "rock", "mv": 3,
               "not_modeled": "costs 3 and adds 2, played as less"}])
         == "two of your mana rocks, the priciest first: Chromatic Lantern, "
            "Commander's Sphere, Arcane Signet; keep Two-Mana Myr if you "
            "can, since it does more or costs less than the sims count"),
        # Kami of Whispered Hopes was one of "your priciest mana rocks".
        ("a mana creature isn't called a rock",
         card_changes.cut_words(
             {"what": "ramp", "kind": "rock"}, 1,
             [{"name": "Arcane Signet", "kind": "rock", "mv": 2,
               "why": "mana rock"},
              {"name": "Big Druid", "kind": "rock", "mv": 3,
               "why": "3- or 4-mana mana creature (counted like a rock)"}],
         )
         == "Big Druid (your priciest mana rock or pricier mana creature)"),
        # Tovolar's plan cut "all your mana rocks", and left Sol Ring in.
        ("but not that Sol Ring goes too",
         card_changes.cut_words(
             {"what": "ramp", "kind": "rock"}, 2,
             [*entries, {"name": "Sol Ring", "kind": "sol", "mv": 1}])
         == "Arcane Signet and Chromatic Lantern (all your mana rocks "
            "besides Sol Ring)"),
        ("nor that it's one of those to choose from",
         card_changes.cut_words(
             {"what": "ramp", "kind": "rock"}, 1,
             [{"name": "Arcane Signet", "kind": "rock", "mv": 2},
              {"name": "Fellwar Stone", "kind": "rock", "mv": 2},
              {"name": "Sol Ring", "kind": "sol", "mv": 1}])
         == "one of your two mana rocks besides Sol Ring, the ones you like "
            "least (Arcane Signet and Fellwar Stone)"),
        ("examples leave out cards in the deck",
         "Arcane Signet" not in card_changes.add_words(
             "rock", 2, "G", {"arcane signet"})),
    ]  # fmt: skip
    return support.tally("plan", checks + _examples() + _spare_mana())


def _spare_mana() -> list[tuple[str, bool]]:
    """Checks a commander that wants spare mana isn't told to have less.

    Captain Benjamin Sisko has a 7-mana ability, and its report cut four of
    its seven basic lands because it left mana unused.
    """
    plain = support.deck_profile(cards=99)
    wants = support.deck_profile(cards=99, commander_sink=7)
    without, details = (
        run_sims.run_all(deck, 200, ["your-deck"], batches=2, workers=1)[0][
            "details"
        ]
        for deck in (plain, wants)
    )
    yours = details["yours"]
    by_turn = yours["spare"]["by_turn"]
    wasteful = yours | {"wasted_t1_t8": yours["wasted_t1_t8"] + 9.0}
    judged, plainly = (
        next(
            seen
            for seen in health.compare([stats], benchmark)
            if seen.sign.key == "wasted_t1_t8"
        )
        for stats, benchmark in (
            (wasteful, details["typical"]),
            (without["yours"] | {"wasted_t1_t8": 99.0}, without["typical"]),
        )
    )
    more = yours | {
        "spare": {
            "mana": 7,
            "by_turn": [1.0] * len(by_turn),
        }
    }
    gains, _ = trade_offs.trade_words(yours, more, details["typical"])
    _, losses = trade_offs.trade_words(more, yours, details["typical"])

    def cut(deck: classify.Profile) -> set[str]:
        """Returns what a plan or a swap may cut from a deck."""
        run = sim_run.new_run(deck, 100)
        possible = [
            *(each for each, _ in plan.moves(run, run.load("curve", "curve"))),
            *(each for _, each in best_change.cuts(run)),
        ]
        return {each["what"] for each in possible}

    return [
        ("counting spare mana changes no game",
         {k: v for k, v in yours.items() if k != "spare"} == without["yours"]),
        (f"the chance of it only rises: {by_turn}",
         by_turn == sorted(by_turn) and 0 < by_turn[-1] <= 1),
        ("unused mana is on purpose, not off",
         judged.yours.status == health.ON_PURPOSE and not judged.off),
        ("and for other commanders it still needs work",
         plainly.yours.status == health.WORK),
        (f"no lands or ramp are cut: {cut(wants)}",
         not cut(wants) & {"land", "ramp"} and {"land", "ramp"} <= cut(plain)),
        (f"more spare mana is a gain: {gains}",
         any("more often" in words for words in gains)),
        (f"and less of it a loss: {losses}",
         any("less often" in words for words in losses)),
        ("a cut says how many basics there are",
         card_changes.cut_words(
             {"what": "land"}, 4,
             [{"name": "Forest", "kind": "land", "mv": 0, "qty": 7}])
         == "four of your 7 basic lands (Forest)"),
    ]  # fmt: skip


def check_trade_offs() -> int:
    """Checks the ways trade-offs changes a deck, and what it says of them.

    Every way keeps the deck's size, swaps up to four cards and is left out
    of a deck that can't make it; a trade is put in plain words, small
    changes left out; and the room a deck has is read from its signs.
    """
    curves = {
        "a usual deck": ({2: 15, 3: 20, 4: 10, 6: 3}, "bigger cheaper lands"),
        "few of each cost": ({1: 1, 2: 1, 3: 1, 5: 1, 8: 2}, "bigger cheaper "
                             "lands"),
        "no pricey spells": ({2: 15, 3: 20, 4: 10}, "bigger lands"),
        "no cheap spells": ({4: 10, 7: 9}, "cheaper"),
        "one pricey spell": ({4: 40, 7: 1}, ""),
        "no spells": ({}, ""),
    }  # fmt: skip
    checks: list[tuple[str, bool]] = []
    for label, (curve, wanted) in curves.items():
        found = trade_offs.ways(curve)
        deck = support.deck_profile(curve=curve)
        run = sim_run.new_run(deck, 100)
        sim = run.load("curve", "curve")
        size = (
            deck["lands"]
            + sum(run.ramp_counts(sim).values())
            + sum(run.draw_counts(sim).values())
            + sum(curve.values())
        )
        made = [card_changes.changes(run, sim, steps) for _, steps in found]
        checks += [
            (f"{label}: {wanted or 'none'}",
             [way for way, _ in found] == wanted.split()),
            (f"{label}: every way can be made and keeps {size} cards",
             all(changes is not None and plan_cards(changes) == size
                 for changes in made)),
            (f"{label}: two to four cards each", all(
                2 <= sum(step["count"] for step in steps) <= 4
                for _, steps in found)),
            (f"{label}: skipped only with no way to change it",
             (trade_offs.QUESTION.cannot_run(deck) == "") == bool(found)),
        ]  # fmt: skip
    usual = dict(trade_offs.ways({2: 9, 3: 12, 7: 5, 8: 1}))
    benchmark = support.game_stats(0.1)
    before, after = benchmark.copy(), benchmark.copy()
    before["idle_t2_t4"], after["idle_t2_t4"] = 0.11, 0.13
    before["empty_t8"], after["empty_t8"] = 0.6, 0.5
    before["stuck_t4"], after["stuck_t4"] = 0.05, 0.055
    before["cmdr_turn"], after["cmdr_turn"] = 0.0, 0.05
    before["spent_t1_t12"], after["spent_t1_t12"] = 40.0, 42.0
    better, worse = trade_offs.trade_words(before, after, benchmark)
    # An Ur-Dragon deck's advice turned a sign red and didn't say so: it read
    # 11% before, past yellow's limit by no more than luck, and 11% after.
    near, over, level = benchmark.copy(), benchmark.copy(), benchmark.copy()
    near["idle_t2_t4"], over["idle_t2_t4"] = 0.158, 0.164
    near["by_batch"] = {"idle_t2_t4": [0.1565, 0.1595]}
    over["by_batch"] = {"idle_t2_t4": [0.164, 0.164]}
    level["by_batch"] = {"idle_t2_t4": [0.1, 0.1]}
    rounded = trade_offs.trade_words(near, over, level)[1]
    room = trade_offs.roomiest(before, benchmark)
    tight = benchmark.copy()
    for sign in health.SIGNS:
        tight[sign.key] += sign.healthy
    spare_mana = tight.copy()
    spare_mana["wasted_t1_t8"] = benchmark["wasted_t1_t8"]
    full_hand = tight.copy()
    full_hand["empty_t8"] = benchmark["empty_t8"]
    room_for_cards = trade_offs.roomiest(full_hand, benchmark)
    full_hand["wasted_t1_t8"] += health.sign_for("wasted_t1_t8").healthy
    # Ezio's deck was told "a land or two more, or cheap ramp" and, for its
    # unused mana, "fewer lands or ramp".
    apart = benchmark.copy()
    apart["stuck_t4"] += 1
    apart["wasted_t1_t8"] += 10
    helps = {
        seen.sign.key: seen.fix for seen in health.compare([apart], benchmark)
    }
    planned = {
        seen.sign.key: seen.fix
        for seen in health.compare(
            [apart], benchmark, {"lands": -2, "draw": -1, "big": 3}
        )
    }
    big: list[card_changes.Step] = [
        {"cut": {"what": "spell", "cost": 2}, "add": "big", "count": 4}
    ]
    checks += [
        ("the priciest go first, and one kind of card is named once",
         card_changes.short_swaps(usual["cheaper"])
         == "one spell that costs 8 or more and three 7-mana spells for "
            "2-mana spells"),
        ("the most common cheap cost goes first",
         card_changes.short_swaps(usual["bigger"])
         == "four 3-mana spells for bigger spells (about 6 mana each)"),
        (f"what's better: {better}", better == [
            "your hand runs out less often (60% to 50%)",
            "more mana spent by turn 12 (40.0 to 42.0)"]),
        (f"what's worse, with its color: {worse}", worse == [
            "more early turns with nothing cast (11% to 13%, green to "
            "yellow)"]),
        (f"a new color is told, though both round to 16%: {rounded}",
         rounded == [
            "more early turns with nothing cast (15.8% to 16.4%, yellow to "
            "red)"]),
        ("the most room is in the sign furthest from yellow",
         room is not None and room.sign.key == "stuck_t4"),
        # A deck with 7 mana unused and an empty hand was told that it could
        # afford more ramp, and that it had too much.
        ("unused mana alone is no room for more ramp",
         trade_offs.roomiest(spare_mana, benchmark) is None),
        # The Prismatic Bridge's deck left too much mana unused, and was told
        # that it could afford more lands and more ramp.
        ("a full hand is no room for more ramp with mana unused",
         trade_offs.roomiest(full_hand, benchmark) is None),
        # Five made-up decks in 180 could "afford more ramp", and had "more
        # ramp than your deck can use".
        ("but it is with none, for lands and not for ramp",
         room_for_cards is not None
         and "more lands" in room_for_cards.sign.afford
         and "ramp" not in room_for_cards.sign.afford),
        (f"no sign asks for what another warns of: {helps}",
         helps["stuck_t4"] == "a land or two more"
         and helps["wasted_t1_t8"]
         == "more card draw, a few bigger spells, or less ramp"),
        (f"nor for the opposite of the plan: {planned}",
         planned["stuck_t4"] == health.SEE_PLAN
         and planned["wasted_t1_t8"] == "a few bigger spells, or less ramp"),
        ("and a healthy one asks for nothing", helps["empty_t8"] == ""),
        ("no room at the edge of yellow",
         trade_offs.roomiest(tight, benchmark) is None),
        ("a small share has a decimal",
         health.show(health.SIGNS[0], 0.028) == "2.8%"),
        ("a bigger one doesn't", health.show(health.SIGNS[0], 0.0999) == "10%"),
        *_rounding_checks(),
        *_luck_checks(),
        ("a plan whose big spells sit in hand is dropped",
         plan.gets_stuck(big, before, after | {"spent_t1_t8": 9.0})),
        ("a plan that casts them isn't",
         not plan.gets_stuck(big, after, before)),
    ]  # fmt: skip
    return support.tally("trade-offs", checks + _margins_in_readme())


def _nudged() -> list[bool]:
    """Tells if a nudge fixes a sign that luck can move back over its line.

    Two draw engines took a First Sliver deck from stuck on 2 lands in 3.9% of
    games to 3.8%, which luck could put under its 3.5% line, and the plan
    called that fixed.

    Returns:
        Whether it does for a deck that was past the line, and for one that
        was as close to it before.
    """
    benchmark = support.game_stats(0.015)
    clearly = support.game_stats(0.015)
    close = support.game_stats(0.015)
    clearly["stuck_t4"], close["stuck_t4"] = 0.039, 0.038
    benchmark["by_batch"] = {"stuck_t4": [0.015] * 4}
    clearly["by_batch"] = {"stuck_t4": [0.039] * 4}
    close["by_batch"] = {"stuck_t4": [0.03, 0.046] * 2}
    return [
        health.shortfall(close, benchmark, before) == 0
        for before in (clearly, close)
    ]


def judged(
    key: health.SignKey,
    value: float,
    benchmark: float,
    batches: Sequence[float] = (),
) -> health.Comparison:
    """Judges one vital sign of a made-up deck.

    Args:
        key: Which vital sign.
        value: The deck's number for it.
        benchmark: The benchmark deck's.
        batches: The deck's number in each batch, for how far luck moves it;
            the benchmark deck's is the same in all of them.
    """
    yours, typical = support.game_stats(value), support.game_stats(benchmark)
    if batches:
        yours["by_batch"] = {key: list(batches)}
        typical["by_batch"] = {key: [benchmark] * len(batches)}
    signs = health.compare([yours], typical)
    return next(seen for seen in signs if seen.sign.key == key)


def _luck_checks() -> list[tuple[str, bool]]:
    """Checks that a color only gets worse when luck can't explain it.

    Knuckles the Echidna: the commander is 0.204 turns behind the benchmark
    deck and green goes up to 0.2, but other shuffles make it 0.19 as often.
    """
    # Four batches a tenth of a turn apart: give or take 0.1.
    wide = (-0.05, -0.05, 0.05, 0.05)
    checks = []
    for past, luck, wanted, close in (
        (0.204, wide, health.HEALTHY, True),
        (0.204, (), health.WATCH, False),
        (0.4, wide, health.WATCH, False),
        (0.55, wide, health.WATCH, True),
        (0.8, wide, health.WORK, False),
        (0.15, wide, health.HEALTHY, False),
    ):
        value = 3.56 + past
        seen = judged(
            "cmdr_turn", value, 3.56, [value + moved for moved in luck]
        )
        checks.append(
            (
                f"{past} turns behind, in {len(luck)} batches: "
                f"{seen.yours.status}, close: {seen.yours.close}",
                (seen.yours.status, seen.yours.close) == (wanted, close),
            )
        )
    lucky = judged("cmdr_turn", 3.764, 3.56, [3.714, 3.714, 3.814, 3.814])
    checks.append(
        (
            f"a number luck keeps green has no extra decimals: "
            f"{lucky.yours.text}",
            lucky.yours.text == "turn 3.8",
        )
    )
    # Sonic the Hedgehog's plan: stuck on 2 lands in 3.8% of games is green,
    # though green goes up to 3.6%, so the plan's table has to say why.
    typical, now, planned = (
        support.game_stats(5.0) | {"stuck_t4": stuck}
        for stuck in (0.016, 0.045, 0.038)
    )
    for deck, gaps in (
        (typical, (0, 0)),
        (now, (0.029, 0.029)),
        (planned, (0.021, 0.023)),
    ):
        deck["by_batch"] = {"stuck_t4": [0.016 + gap for gap in gaps]}
    table = sim_tables.signs(
        [("Your deck now", now), ("With the plan", planned)], typical
    )
    cells = next(line for line in table.lines if "stuck on 2 lands" in line[0])
    checks += [
        (f"a star on what luck keeps green: {cells}",
         cells[1:] == ["! 4.5%", "\u2713 3.8%*"]),
        (f"and what it means, once: {table.note}",
         table.note.count("* Past green's limit, but by no more than luck")
         == 1),
        ("no star, nothing to explain",
         "*" not in sim_tables.signs([("Your deck", now)], typical).note),
    ]  # fmt: skip
    return checks


def _rounding_checks() -> list[tuple[str, bool]]:
    """Checks that a yellow number never reads the same as green's limit."""
    checks = []
    for value, wanted in (
        # Pantlaza: turn 4.83 is yellow, and green goes up to turn 4.78.
        (4.826, "turn 4.83"),
        # Told apart only by a third decimal.
        (4.7764, "turn 4.776"),
        # Plainly past it, or not past it at all.
        (4.95, "turn 5.0"),
        (4.77, "turn 4.8"),
    ):
        seen = judged("cmdr_turn", value, 4.575)
        limit = seen.show(seen.green_to)
        off = seen.yours.status != health.HEALTHY
        checks.append(
            (
                f"turn {value} is {seen.yours.text}, green up to {limit}",
                seen.yours.text == wanted
                and not (off and seen.yours.text == limit),
            )
        )
    return checks


def budget_stats(need: float, had: float, empty: float) -> sim_rows.GameStats:
    """Returns a made-up deck's averages with this mana budget.

    Args:
        need: What its cards cost by every turn.
        had: The mana it's had by turn 8, growing evenly from turn 1.
        empty: How often its hand is empty by turn 8.
    """
    stats = support.game_stats(5.0)
    stats["need_by_turn"] = [need] * sim_rows.TURNS
    stats["had_by_turn"] = [
        had * turn / mana_budget.TURN for turn in range(1, sim_rows.TURNS + 1)
    ]
    stats["empty_t8"] = empty
    return stats


def check_mana_budget() -> int:
    """Checks the mana budget: the engine's count, and what's said of it.

    The engine must count what every card drawn costs and all the mana there
    was, without changing the games; a deck is called fast, big or neither by
    how it compares with the benchmark deck; and what makes it so is named
    only when it pushes that way.
    """
    curve = sim_loader.load("curve", "curve")
    pair = {"draws": 1, "partner": {"cost": 3, "mana": 1}}
    checks: list[tuple[str, bool]] = []
    decks: dict[str, dict[str, Any]] = {
        "one commander": {"tapped": 6, "fetches": 4, "random_search": True},
        "two commanders": {"cmdr_ability": pair, "commander": 5},
    }
    for label, settings in decks.items():
        plain = curve.deck_test(games=200, **settings)
        counted = curve.deck_test(games=200, mana_budget=True, **settings)
        extra = counted.keys() - plain.keys()
        checks += [
            (
                f"{label}: counting it doesn't change the games",
                all(counted[key] == plain[key] for key in plain),
            ),
            (
                f"{label}: and is only done when asked",
                extra
                == {
                    f"{name}_t{turn}"
                    for name in ("need", "had")
                    for turn in range(1, sim_rows.TURNS + 1)
                },
            ),
            (
                f"{label}: mana spent and unused is part of the mana had",
                counted["spent_t1_t8"] + counted["wasted_t1_t8"]
                <= counted["had_t8"],
            ),
        ]
    # A library in a known order: a Forest and a 3-mana spell, over and over.
    forest, spell = (curve.LAND, 0), (curve.SPELL, 3)
    game = curve.play([forest, spell] * 3 + [forest], [spell, forest] * 40, 4)
    checks += [
        ("a known deck: 3 spells in hand, 1 drawn, a 4-mana commander",
         game["need"][:3] == [3 * 3 + 3 + 4, 3 * 3 + 3 + 4, 3 * 3 + 6 + 4]),
        ("a known deck: a land a turn makes 1, then 3, then 6 mana in all",
         game["had"][:3] == [1, 3, 6]),
    ]  # fmt: skip
    middle = budget_stats(40, 40, 0.4)
    for wanted, had, empty, words in (
        ("fast", 50, 0.7, "runs out more often"),
        ("bit fast", 44, 0.5, "runs out more often"),
        ("even", 41, 0.4, "Your hand is empty"),
        ("bit big", 36, 0.3, "runs out less often"),
        ("big", 30, 0.1, "runs out less often"),
        ("fast", 50, 0.4, "Your hand is empty"),
        ("big", 30, 0.6, "Your hand is empty"),
    ):
        deck = budget_stats(40, had, empty)
        said = mana_budget.hand_words(deck, middle)
        checks += [
            (f"{had} mana for 40: {wanted}",
             mana_budget.lean(deck, middle) == wanted),
            (f"{had} mana for 40, empty {empty:.0%}: {said}", words in said),
        ]  # fmt: skip
    # Why a deck gets less done early: the reason has to fit the deck.
    # Fifty lands of 3-mana spells were called "a deck of cheaper spells".
    typical = whole_deck.TYPICAL
    landy = support.deck_profile(avg=3.2, lands=50, ramp=8, draw=10)
    cheap = support.deck_profile(avg=2.8, lands=36, ramp=11, draw=6)
    alike = support.deck_profile(avg=3.2, lands=36, ramp=8, draw=10)
    more_lands, big_words = (
        "It has more lands (50 to 36), which leaves",
        "wait longer to cast",
    )
    more_draw = "More card draw helps"
    for counts, had, empty, said_so, not_said in (
        (
            landy,
            50,
            0.6,
            [more_lands, more_draw, "60%"],
            ["cheaper", big_words],
        ),
        (landy, 50, 0.4, [more_lands], ["cheaper", more_draw]),
        (cheap, 50, 0.4, ["cheaper spells (2.8"], [big_words]),
        (landy, 40, 0.6, [more_draw, "60%"], ["more lands", big_words]),
        (landy, 30, 0.4, [big_words], [more_lands, more_draw]),
        # "That's why your hand runs out" came with no reason before it.
        (alike, 50, 0.6, ["125% of what your cards cost", more_draw], []),
    ):
        slow = budget_stats(40, had, empty) | {"spent_t1_t8": 2.0}
        details = your_deck.Details(
            yours=slow,
            typical=middle,
            typical_deck=typical,
            causes=mana_budget.causes(
                counts, typical, mana_budget.lean(slow, middle)
            ),
            pair=False,
        )
        verdict = your_deck.QUESTION.verdict
        said = verdict(details, 0.1, {})["text"] if verdict else ""
        checks.append(
            (
                f"{had} mana for 40, less done early: {said}",
                all(words in said for words in said_so)
                # The results it points to may all say nothing helps much.
                and not any(
                    words in said for words in [*not_said, "below show"]
                ),
            )
        )
    pricey = support.deck_profile(avg=3.9, lands=34, ramp=4, draw=6)
    checks += [
        ("what makes a cheap deck fast",
         mana_budget.causes(cheap, typical, "fast") == [
             "cheaper spells (2.8 mana on average, to 3.2)",
             "more ramp (11 cards to 8)",
             "less card draw (6 cards to 10)"]),
        ("each pair of partners is one more card you draw",
         mana_budget.causes(
             cheap | {"partners": [(2, 3)] * 4}, typical, "fast") == [
                 "cheaper spells (2.8 mana on average, to 3.2)",
                 "more ramp (11 cards to 8)"]),
        ("nothing makes it big",
         mana_budget.causes(cheap, typical, "big") == []),
        ("nor does anything make it average",
         mana_budget.causes(cheap, typical, "even") == []),
        ("what makes a pricey deck big, not its few draw spells",
         mana_budget.causes(pricey, typical, "big") == [
             "pricier spells (3.9 mana on average, to 3.2)",
             "fewer lands (34 to 36)",
             "less ramp (4 cards to 8)"]),
        ("one card is a card",
         mana_budget.causes(pricey | {"ramp": 1}, typical, "big")[-1]
         == "less ramp (1 card to 8)"),
        ("the turn your mana catches up",
         mana_budget.caught_up(middle) == mana_budget.TURN),
        ("a deck whose mana never does",
         mana_budget.caught_up(budget_stats(90, 40, 0.0)) is None),
        ("a deck of free cards needs no mana",
         mana_budget.covered(budget_stats(0, 40, 0.0)) == 1.0),
    ]  # fmt: skip
    split = middle | {"spent_t1_t8": 23.4, "wasted_t1_t8": 10.6}
    split["had_by_turn"] = [39.4] * sim_rows.TURNS
    checks.append(
        (
            "the parts of your mana add up, rounded",
            mana_budget.spending(split) == (23, 5, 11),
        )
    )
    return support.tally("mana budget", checks)


def _margins_in_readme() -> list[tuple[str, bool]]:
    """Checks the README's table says where each sign's colors change."""
    path = os.path.join(modules.SIM_ROOT, "README.md")
    with open(path, encoding="utf-8") as file:
        rows = [
            [cell.strip() for cell in line.strip(" |\n").split("|")]
            for line in file
            if line.startswith("|")
        ]
    table = {row[0]: row[2:] for row in rows if len(row) == 4}
    checks = []
    for sign in health.SIGNS:
        scale = 100 if sign.percent else 1
        wanted = [f"{limit * scale:g}" for limit in (sign.healthy, sign.watch)]
        found = [cell.split()[0] for cell in table.get(sign.name, [])]
        checks.append(
            (f"README: {sign.name} is {wanted}, not {found}", found == wanted)
        )
    return checks


def _examples() -> list[tuple[str, bool]]:
    """Checks each card a plan suggests does what it's suggested for."""
    cards = support.read_json(support.POPULAR)
    lists = support.read_json(support.LISTS)
    # A card that draws three is as good a suggestion as one that draws two.
    fits = {"draw2": {"draw2", "draw3"}}
    checks = []
    for kind, by_color in card_changes.EXAMPLES.items():
        for color, names in by_color.items():
            for name in names:
                card = cards.get(name)
                if card is None:
                    checks.append((f"{name}: not in popular_cards.json", False))
                    continue
                sorted_as = cardsort.classify_card(card)["kind"]
                checks += [
                    (
                        f"{name} is suggested as {kind} but sorts as "
                        f"{sorted_as}",
                        sorted_as in fits.get(kind, {kind}),
                    ),
                    (
                        f"{name} is {color or 'colorless'}",
                        set(re.findall("[WUBRG]", card["mana_cost"]))
                        == set(color),
                    ),
                    (
                        f"{name} is legal and not a Game Changer",
                        name not in lists["banned"] + lists["game_changers"],
                    ),
                ]
    return checks


def check_replay_guard() -> int:
    """Checks a sim that fails gets a row of its own, and the rest go on.

    Each question is asked again with the averaged results of its batches, in
    this process; one that fails there must leave a "couldn't run" row, not
    stop the run. So must a sim whose worker process is stopped by the
    computer (out of memory, say).
    """

    def fails_on_replay(
        run: sim_run.SimRun,
    ) -> question.Answer[landsim.Details]:
        """Plays like a sim but can't read averaged results."""
        if run.replay is not None:
            raise KeyError("a key averaging dropped")
        run.calls.append({"value": 1.0})
        return question.Answer("played")

    def couldnt_run(sims: list[str], workers: int) -> str:
        """Runs the sims; says what went wrong if any row has an answer."""
        try:
            rows = run_sims.run_all(
                support.deck_profile(),
                games=200,
                which=sims,
                batches=2,
                workers=workers,
            )
        except Exception as error:
            return f"the run stopped ({error!r})"
        answers = [row["answer"] for row in rows]
        if len(rows) == len(sims) and all(
            answer.startswith("couldn't run") for answer in answers
        ):
            return ""
        return f"got {answers}"

    broken = dataclasses.replace(landsim.QUESTION, ask=fails_on_replay)
    with mock.patch.dict(questions.QUESTIONS, {"landsim": broken}):
        replayed = couldnt_run(["landsim"], workers=1)
    with mock.patch.object(run_sims, "_play_batch", stopped_batch):
        stopped = couldnt_run(["landsim", "curve"], workers=2)
    return support.tally(
        "replay guard",
        [
            (f"a failing replay: {replayed}", not replayed),
            (f"a stopped worker: {stopped}", not stopped),
        ],
    )


def stopped_batch(job: run_sims.Job) -> run_sims.Outcome:
    """Stands in for _play_batch in a process the computer stops."""
    del job
    os._exit(1)
