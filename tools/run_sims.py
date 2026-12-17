"""
Runs a deck profile (counts of lands, ramp, draw and a spell curve; see
classify.profile) through every earlier folder's sim, each asked the question
its video asked. Each folder is loaded from its own file, the way it runs on
its own.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIMS = ["landsim", "two-land-hand", "ramp", "card-draw", "curve", "slow-hand", "solring",
        "tapped", "five-lands", "bonus-01", "bonus-04", "missing-color"]


def load(folder, module_name):
    """Import <folder>/<module_name>.py (once), with its folder on the path."""
    if module_name in sys.modules:
        return sys.modules[module_name]
    sys.path.insert(0, os.path.join(ROOT, folder))
    spec = importlib.util.spec_from_file_location(
        module_name, os.path.join(ROOT, folder, module_name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def describe(deck):
    """One paragraph: the deck as the earlier sims see it."""
    commander = ", ".join(deck.get("commander_names") or []) or "no commander found"
    other_spells = deck["cards"] - deck["lands"] - deck["ramp"] - deck["draw"]
    assumed = "" if deck.get("commander_known", True) else ", assumed"
    return (f"{deck['lands']} lands ({deck['tapped']} enter tapped, {deck['fetches']} fetch a "
            f"land), {deck['ramp']} ramp (Sol Ring {deck['sol']}, rocks {deck['rocks']}, dorks "
            f"{deck['dorks']}, land ramp {deck['growth']}, Cultivates {deck['cult']}), "
            f"{deck['draw']} draw (cantrips {deck['cantrip']}, draw-twos {deck['draw2']}, "
            f"draw-threes {deck['draw3']}, engines {deck['engine']}, value creatures "
            f"{deck['value']}), {other_spells} other spells, nonland average mana value "
            f"{deck['avg']:.2f}. Commander: {commander} "
            f"(mana value {deck['commander']}{assumed}).")


# Each sim's question, for rows that are skipped or fail.
QUESTIONS = {
    "landsim": "How often is your mana at least the turn number?",
    "two-land-hand": "Two lands and a rock: keep or mulligan?",
    "ramp": "Is your ramp right for your commander?",
    "card-draw": "What are your draw cards worth?",
    "curve": "Your curve: one land more or less?",
    "slow-hand": "Three lands and nothing to cast before turn 4: keep?",
    "solring": "One land and Sol Ring: keep?",
    "tapped": "What do your tapped lands cost?",
    "five-lands": "Five lands and two spells: keep?",
    "bonus-01": "When does your commander come down (colors counted)?",
    "bonus-04": "Do your land-fetching lands thin the deck enough to matter?",
    "missing-color": "Three lands of one color, none of your other: keep?",
}
# The sample hand each hand sim deals: (lands, other cards) it takes from the deck.
HANDS = {"two-land-hand": (2, 5), "slow-hand": (3, 4), "solring": (1, 6), "five-lands": (5, 2),
         "missing-color": (3, 4)}


def cannot_run(folder, deck):
    """Why this sim can't play this deck, or "" if it can."""
    lands, spells = deck["lands"], deck["cards"] - deck["lands"]
    if not lands:
        return "your deck has no lands"
    if not spells:
        return "your deck is all lands"
    if folder in HANDS:
        hand_lands, hand_spells = HANDS[folder]
        if lands < hand_lands:
            return f"the hand needs {hand_lands} lands and your deck has {lands}"
        if spells < hand_spells:
            return f"the hand needs {hand_spells} nonland cards and your deck has {spells}"
    if folder == "two-land-hand" and not deck["ramp"]:
        return "the hand needs a mana rock and your deck has no ramp"
    if folder == "missing-color":
        if len(deck.get("colors", "")) < 2:
            return "your commander has fewer than two colors, so no color can be missing"
        if missing_color_deck(deck)["main_lands"] < 3:
            return "your deck has fewer than 3 lands that make only your main color"
    return ""


def missing_color_deck(deck):
    """The deck's lands in the missing color sim's terms: one string per land
    of the colors it makes (classify.land_colors), scaled to the deck's land
    count (the sims play 99 cards). The main color is the one the most lands
    make; the spells' colors are split the same way."""
    colors, counts = deck["colors"], deck.get("land_colors") or {}
    listed = sum(counts.values()) or 1
    exact = {made: count * deck["lands"] / listed for made, count in counts.items()}
    scaled = {made: int(share) for made, share in exact.items()}
    for made in sorted(exact, key=lambda made: scaled[made] - exact[made])[
            :deck["lands"] - sum(scaled.values())]:
        scaled[made] += 1                    # largest remainders round up
    land_list = [made for made, count in sorted(scaled.items()) for _ in range(count)]
    weight = {color: sum(count for made, count in scaled.items() if color in made)
              for color in colors}
    main = max(colors, key=lambda color: weight[color])
    return {"colors": colors, "land_list": land_list, "main": main,
            "main_lands": scaled.get(main, 0), "duals": scaled.get(colors, 0),
            "split": [max(weight[color], 0.01) for color in colors]}


def run_all(deck, games=20000, which=None, log=print):
    """deck: a profile from classify.profile. Returns a list of
    {"folder", "question", "answer", "value"} rows."""
    which = set(which or SIMS)
    unknown = which - set(SIMS)
    if unknown:
        raise SystemExit(f"Unknown sims {sorted(unknown)}. Choose from: {', '.join(SIMS)}")
    commander_cost = deck["commander"]
    # Your other spells by mana value. Sims given it build their library from
    # it instead of their typical curve (they stretch or shrink it to fit).
    spell_curve = dict(deck["curve"]) or None
    # Land ramp (Rampant Growth, Cultivate) takes a random land from the
    # library, not the next one down: random_search=True in every sim that has
    # it. The videos' published numbers used the old "next land" search (see
    # random_search_check.md); five-lands and bonus-04 search at random already.
    # What your commander does once cast (classify.commander_ability): a
    # card a turn, mana a turn, a card when cast. Every sim with a commander
    # that keeps playing after it's cast counts it; landsim and two-land-hand
    # have no commander, and bonus-01 only asks when it's cast.
    cmdr_ability = deck.get("commander_ability") or None
    # slow-hand, solring, tapped, five-lands and missing-color take your ramp
    # and draw as counts and play the videos' typical mix of them, which goes
    # up to 24 of each (curve.RAMP_ORDER). A deck with more (Ovika's 32 mana
    # rocks) plays 24 there.
    curve = load("curve", "curve")
    mix_ramp = min(deck["ramp"], len(curve.RAMP_ORDER))
    mix_draw = min(deck["draw"], len(curve.DRAW_ORDER))
    if (mix_ramp, mix_draw) != (deck["ramp"], deck["draw"]):
        log(f"Note: slow-hand, solring, tapped, five-lands and missing-color play at most "
            f"{len(curve.RAMP_ORDER)} ramp and {len(curve.DRAW_ORDER)} draw cards; your deck "
            f"has {deck['ramp']} and {deck['draw']}, so they play {mix_ramp} and {mix_draw}.")
    rows = []

    def add_row(folder, question, answer, value=""):
        rows.append({"folder": folder, "question": question, "answer": answer,
                     "value": round(value, 4) if isinstance(value, float) else value})
        log(f"[{folder}] {question}\n    {answer}")

    def ramp_counts(sim):
        """The deck's ramp in the sim's own card kinds."""
        return {sim.SOL: deck["sol"], sim.ROCK: deck["rocks"], sim.DORK: deck["dorks"],
                sim.GROWTH: deck["growth"], sim.CULT: deck["cult"]}

    def draw_counts(sim):
        return {sim.ENGINE: deck["engine"], sim.DRAW2: deck["draw2"], sim.DRAW3: deck["draw3"],
                sim.CANTRIP: deck["cantrip"], sim.VALUE: deck["value"]}

    def run_landsim():
        sim = load(".", "landsim")
        # This sim's only ramp is a 2-mana rock that adds 1 mana. Sol Ring,
        # dorks and land ramp (Rampant Growth, Cultivate) all add mana that
        # stays, so they count as rocks here, as in the two-land-hand sim.
        result = sim.simulate(deck["lands"], rocks=deck["ramp"],
                              draw=deck["draw2"], games=games)
        add_row("landsim", "How often is your mana at least the turn number?",
                "  ".join(f"T{turn}: {result['p_on_curve'][turn - 1]:.0%}"
                          for turn in (2, 3, 4, 5, 6))
                + f"; every land drop through T4: {result['p_all_land_drops'][3]:.0%}",
                result["p_on_curve"][3])

    def run_two_land_hand():
        sim = load("two-land-hand", "twoland")
        result = sim.hand_test(lands=2, rocks=1, deck_lands=deck["lands"],
                               deck_rocks=deck["ramp"], deck_draw=deck["draw"], games=games)
        keep, mulligan = result["keep"], result["mulligan"]
        add_row("two-land-hand", "Two lands and a rock: keep or mulligan?",
                f"keep: mana spent T1-8 {keep['mana_spent_t1_t8']:.1f}, stuck on 2 lands T4 "
                f"{keep['p_stuck_on_2_t4']:.0%}; mulligan: {mulligan['mana_spent_t1_t8']:.1f}, "
                f"{mulligan['p_stuck_on_2_t4']:.0%}",
                keep["mana_spent_t1_t8"] - mulligan["mana_spent_t1_t8"])

    def run_ramp():
        sim = load("ramp", "ramp")
        ramp = ramp_counts(sim)
        half_ramp = {kind: count // 2 for kind, count in ramp.items()}
        yours = sim.deck_test(lands=deck["lands"], ramp=ramp, draw=deck["draw"],
                              commander=commander_cost, games=games, random_search=True,
                              curve=spell_curve, cmdr_ability=cmdr_ability)
        half = sim.deck_test(lands=deck["lands"], ramp=half_ramp, draw=deck["draw"],
                             commander=commander_cost, games=games, random_search=True,
                             curve=spell_curve, cmdr_ability=cmdr_ability)
        add_row("ramp", f"Is {deck['ramp']} ramp right for a {commander_cost}-mana commander?",
                f"{deck['ramp']} ramp: commander turn {yours['cmdr_turn']:.2f}, 5 mana on T4 "
                f"{yours['p_5_mana_t4']:.0%}, mana spent T1-8 {yours['spent_t1_t8']:.1f}, T1-10 "
                f"{yours['spent_t1_t10']:.1f}. Half the ramp: {half['cmdr_turn']:.2f}, "
                f"{half['p_5_mana_t4']:.0%}, {half['spent_t1_t8']:.1f}, "
                f"{half['spent_t1_t10']:.1f}",
                yours["spent_t1_t8"] - half["spent_t1_t8"])

    def run_card_draw():
        sim = load("card-draw", "draw")
        ramp, draw = ramp_counts(sim), draw_counts(sim)
        with_draw = sim.deck_test(lands=deck["lands"], ramp=ramp, draw=draw,
                                  commander=commander_cost, games=games, curve=spell_curve,
                                  random_search=True, cmdr_ability=cmdr_ability)
        # The draw cards' slots go to more of your other spells, not blanks.
        no_draw = sim.deck_test(lands=deck["lands"], ramp=ramp, draw={kind: 0 for kind in draw},
                                commander=commander_cost, games=games, curve=spell_curve,
                                random_search=True, cmdr_ability=cmdr_ability)
        add_row("card-draw", f"What are your {deck['draw']} draw cards worth?",
                f"empty hand by T8: {with_draw['empty_t8']:.0%} (with no draw: "
                f"{no_draw['empty_t8']:.0%}); mana spent T1-10 "
                f"{with_draw['spent_t1_t10']:.1f} vs {no_draw['spent_t1_t10']:.1f}",
                with_draw["empty_t8"])

    def run_curve():
        sim = load("curve", "curve")
        ramp, draw = ramp_counts(sim), draw_counts(sim)
        by_land_count = {}
        for land_count in (deck["lands"] - 1, deck["lands"], deck["lands"] + 1):
            curve = dict(deck["curve"]) or {3: 1}
            if land_count < deck["lands"]:
                curve[3] = curve.get(3, 0) + 1       # the cut land becomes a 3-drop
            elif land_count > deck["lands"]:
                priciest = max(cost for cost, count in curve.items() if count)
                curve[priciest] -= 1                 # the new land replaces your priciest spell
            by_land_count[land_count] = sim.deck_test(lands=land_count, ramp=ramp, draw=draw,
                                                      commander=commander_cost, games=games,
                                                      curve=curve, random_search=True,
                                                      cmdr_ability=cmdr_ability)
        add_row("curve", f"Your curve (average {deck['avg']:.2f}): one land more or less?",
                "  ".join(f"{land_count} lands: spent T1-8 "
                          f"{by_land_count[land_count]['spent_t1_t8']:.1f}, missed drops T1-6 "
                          f"{by_land_count[land_count]['missed_t1_t6']:.2f};"
                          for land_count in sorted(by_land_count)),
                by_land_count[deck["lands"] - 1]["spent_t1_t8"]
                - by_land_count[deck["lands"]]["spent_t1_t8"])

    deck_settings = dict(deck_lands=deck["lands"], ramp=mix_ramp, draw=mix_draw,
                         avg=deck["avg"], commander=commander_cost, games=games,
                         cmdr_ability=cmdr_ability)

    def run_slow_hand():
        sim = load("slow-hand", "slowhand")
        hand = [sim.parse_card(cost) for cost in ("4", "5", "6", "7")]
        result = sim.hand_test(lands=3, cards=hand, random_search=True, **deck_settings)
        add_row("slow-hand", "Three lands and nothing to cast before turn 4: keep?",
                f"keep: spent T1-8 {result['keep']['spent_t1_t8']:.1f}; mulligan: "
                f"{result['mulligan']['spent_t1_t8']:.1f}",
                result["keep"]["spent_t1_t8"] - result["mulligan"]["spent_t1_t8"])

    def run_solring():
        sim = load("solring", "solring")
        result = sim.hand_test(lands=1, colors=True, pips=deck["pips"], random_search=True,
                               **deck_settings)
        keep, mulligan = result["keep"], result["mulligan"]
        add_row("solring", "One land and Sol Ring: keep?",
                f"keep: spent T1-8 {keep['spent_t1_t8']:.1f}, stuck T4 {keep['stuck_t4']:.0%}; "
                f"mulligan: {mulligan['spent_t1_t8']:.1f}, {mulligan['stuck_t4']:.0%}",
                keep["spent_t1_t8"] - mulligan["spent_t1_t8"])

    def run_tapped():
        if not deck["tapped"]:
            add_row("tapped", "What do your tapped lands cost?",
                    "none of your lands enter tapped: nothing to measure")
            return
        sim = load("tapped", "tapped")
        settings = dict(lands=deck["lands"], ramp=mix_ramp, draw=mix_draw,
                        avg=deck["avg"], curve=spell_curve, commander=commander_cost,
                        games=games, random_search=True, cmdr_ability=cmdr_ability)
        with_tapped = sim.deck_test(tapped=min(deck["tapped"], deck["lands"]), **settings)
        all_untapped = sim.deck_test(tapped=0, **settings)
        add_row("tapped", f"What do your {deck['tapped']} tapped lands cost?",
                f"mana spent T1-6 {with_tapped['spent_t1_t6']:.1f} vs "
                f"{all_untapped['spent_t1_t6']:.1f} all untapped; commander turn "
                f"{with_tapped['cmdr_turn']:.2f} vs {all_untapped['cmdr_turn']:.2f}",
                with_tapped["spent_t1_t6"] - all_untapped["spent_t1_t6"])

    def run_five_lands():
        sim = load("five-lands", "fivelands")
        result = sim.hand_test(lands=5, **deck_settings)
        add_row("five-lands", "Five lands and two spells: keep?",
                f"keep: spent T1-8 {result['keep']['spent_t1_t8']:.1f}; mulligan: "
                f"{result['mulligan']['spent_t1_t8']:.1f}",
                result["keep"]["spent_t1_t8"] - result["mulligan"]["spent_t1_t8"])

    def run_bonus_01():
        sim = load("bonus-01-turn3-commander", "t3cmdr")
        ramp = sim.ramp_custom(sol=deck["sol"], dorks=deck["dorks"], rocks=deck["rocks"],
                               growth=deck["growth"], cult=deck["cult"])
        result = sim.deck_test(lands=deck["lands"], ramp=ramp, draw=deck["draw"],
                               commander=commander_cost, pips=deck["pips"], colors=True,
                               games=games, curve=spell_curve, random_search=True)
        add_row("bonus-01",
                f"When does your {commander_cost}-mana commander come down (colors counted)?",
                "  ".join(f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (3, 4, 5, 6))
                + f"; average turn {result['cmdr_turn']:.2f}", result["cmdr_turn"])

    def run_bonus_04():
        if not deck["fetches"]:
            add_row("bonus-04", "Do your land-fetching lands thin the deck enough to matter?",
                    "you have no lands that fetch a land: nothing to measure")
            return
        sim = load("bonus-04-deck-thinning", "thin")
        ramp = sim.ramp_custom(sol=deck["sol"], rocks=deck["rocks"], dorks=deck["dorks"],
                               growth=deck["growth"], cult=deck["cult"])
        settings = dict(lands=deck["lands"], ramp=ramp, draw=deck["draw"],
                        commander=commander_cost, games=games, curve=spell_curve,
                        cmdr_ability=cmdr_ability)
        with_fetches = sim.deck_test(fetches=min(deck["fetches"], deck["lands"]), **settings)
        no_fetches = sim.deck_test(fetches=0, **settings)
        add_row("bonus-04",
                f"Do your {deck['fetches']} land-fetching lands thin the deck enough to matter?",
                f"spells drawn T1-8 {with_fetches['spell_draws_t1_t8']:.2f} vs "
                f"{no_fetches['spell_draws_t1_t8']:.2f} without them",
                with_fetches["spell_draws_t1_t8"] - no_fetches["spell_draws_t1_t8"])
    def run_missing_color():
        # Video 10's sim: real colored mana, with your lands' real colors.
        # Three lands that make only your main color and four random spells. It plays
        # the typical ramp and draw mix (as slow-hand does) and colored pips
        # spread like the video's deck; your commander's ability isn't in it.
        sim = load("missing-color", "missingcolor")
        setup = missing_color_deck(deck)
        colors, main = setup["colors"], setup["main"]
        missing = "".join(color for color in colors if color != main)
        result = sim.hand_test(lands=(main,) * 3, deck_lands=deck["lands"], ramp=mix_ramp,
                               draw=mix_draw, avg=deck["avg"], commander=commander_cost,
                               colors=colors, duals=0, split=setup["split"],
                               land_list=setup["land_list"], games=games)
        keep, mulligan = result["keep"], result["mulligan"]
        add_row("missing-color",
                f"Three {main} lands, no {missing} ({setup['duals']} of your lands make every "
                f"color): keep?",
                f"keep: all colors by T4 {keep['colors_by_t4']:.0%}, commander turn "
                f"{keep['cmdr_turn']:.2f}, spent T1-8 {keep['spent_t1_t8']:.1f}; mulligan: "
                f"{mulligan['colors_by_t4']:.0%}, {mulligan['cmdr_turn']:.2f}, "
                f"{mulligan['spent_t1_t8']:.1f}",
                keep["spent_t1_t8"] - mulligan["spent_t1_t8"])

    runners = {"missing-color": run_missing_color, "landsim": run_landsim, "two-land-hand": run_two_land_hand, "ramp": run_ramp,
               "card-draw": run_card_draw, "curve": run_curve, "slow-hand": run_slow_hand,
               "solring": run_solring, "tapped": run_tapped, "five-lands": run_five_lands,
               "bonus-01": run_bonus_01, "bonus-04": run_bonus_04}
    for folder in SIMS:
        if folder not in which:
            continue
        reason = cannot_run(folder, deck)
        if reason:
            add_row(folder, QUESTIONS[folder], f"skipped: {reason}")
            continue
        try:
            runners[folder]()
        except Exception as error:          # one odd deck shouldn't stop the other sims
            add_row(folder, QUESTIONS[folder],
                    f"couldn't run on this deck ({type(error).__name__}: {error})")
    return rows
