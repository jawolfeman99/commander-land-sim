"""The videos' questions about whole games, asked of your deck.

One function per video: it turns the deck into that video's sim's settings,
plays it next to a changed one (half the ramp, no draw, no tapped lands), and
says what the change is worth. The opening-hand videos are in video_hands.py.

Land ramp (Rampant Growth, Cultivate) takes a random land from the library,
not the next one down: random_search=True in every sim that has it. The
videos' published numbers used the old "next land" search (see
random_search_check.md); five-lands and bonus-04 search at random already.
"""

from modules import classify, sim_rows, sim_run, video_hands


def _run_landsim(run: sim_run.SimRun) -> None:
    """Video 1: how often your mana keeps up with the turn number."""
    deck = run.deck
    sim = run.load(".", "landsim")
    # This sim's only ramp is a 2-mana rock that adds 1 mana. Sol Ring, dorks
    # and land ramp (Rampant Growth, Cultivate) all add mana that stays, so
    # they count as rocks here, as in the two-land-hand sim.
    result = sim.simulate(
        deck["lands"], rocks=deck["ramp"], draw=deck["draw2"], games=run.games
    )
    on_curve = "  ".join(
        f"T{turn}: {result['p_on_curve'][turn - 1]:.0%}"
        for turn in (2, 3, 4, 5, 6)
    )
    all_drops = result["p_all_land_drops"][3]
    run.add_row(
        "landsim",
        "How often is your mana at least the turn number?",
        f"{on_curve}; every land drop through T4: {all_drops:.0%}",
        result["p_on_curve"][3],
        value_label="chance your mana is at least the turn number on turn 4",
        details=sim_rows.LandsimDetails(
            on_curve=list(result["p_on_curve"]),
            all_drops=list(result["p_all_land_drops"]),
        ),
    )


LANDSIM = sim_run.Question(
    "landsim",
    "How often is your mana at least the turn number?",
    _run_landsim,
)


def _run_ramp(run: sim_run.SimRun) -> None:
    """Video 3: your ramp against half as much."""
    deck = run.deck
    sim = run.load("ramp", "ramp")
    ramp = run.ramp_counts(sim)
    settings = {
        "lands": deck["lands"],
        "draw": deck["draw"],
        "commander": deck["commander"],
        "games": run.games,
        "random_search": True,
        "curve": run.spell_curve,
        "cmdr_ability": run.cmdr_ability,
    }
    yours = sim.deck_test(ramp=ramp, **settings)
    half = sim.deck_test(
        ramp={kind: count // 2 for kind, count in ramp.items()}, **settings
    )
    run.add_row(
        "ramp",
        f"Is {deck['ramp']} ramp right for "
        + (
            f"commanders costing {classify.costs_text(deck)}?"
            if classify.is_pair(deck)
            else f"a {deck['commander']}-mana commander?"
        ),
        f"{deck['ramp']} ramp: commander turn {yours['cmdr_turn']:.2f}, 5 "
        f"mana on T4 {yours['p_5_mana_t4']:.0%}, mana spent T1-8 "
        f"{yours['spent_t1_t8']:.1f}, T1-10 {yours['spent_t1_t10']:.1f}. Half "
        f"the ramp: {half['cmdr_turn']:.2f}, {half['p_5_mana_t4']:.0%}, "
        f"{half['spent_t1_t8']:.1f}, {half['spent_t1_t10']:.1f}",
        yours["spent_t1_t8"] - half["spent_t1_t8"],
        value_label="mana spent T1-8, your ramp minus half of it",
        details=sim_rows.RampDetails(
            ramp=deck["ramp"],
            half=sum(count // 2 for count in ramp.values()),
            yours=sim_rows.game_stats(yours),
            with_half=sim_rows.game_stats(half),
        ),
    )


RAMP = sim_run.Question(
    "ramp",
    "Is your ramp right for your commander?",
    _run_ramp,
)


def _run_card_draw(run: sim_run.SimRun) -> None:
    """Video 4: your draw against none."""
    deck = run.deck
    sim = run.load("card-draw", "draw")
    draw = run.draw_counts(sim)
    settings = {
        "lands": deck["lands"],
        "ramp": run.ramp_counts(sim),
        "commander": deck["commander"],
        "games": run.games,
        "curve": run.spell_curve,
        "random_search": True,
        "cmdr_ability": run.cmdr_ability,
    }
    with_draw = sim.deck_test(draw=draw, **settings)
    # The draw cards' slots go to more of your other spells, not blanks.
    no_draw = sim.deck_test(draw=dict.fromkeys(draw, 0), **settings)
    run.add_row(
        "card-draw",
        f"What are your {deck['draw']} draw cards worth?",
        f"empty hand by T8: {with_draw['empty_t8']:.0%} (with no draw: "
        f"{no_draw['empty_t8']:.0%}); mana spent T1-10 "
        f"{with_draw['spent_t1_t10']:.1f} vs {no_draw['spent_t1_t10']:.1f}",
        with_draw["empty_t8"],
        value_label="chance of an empty hand by turn 8",
        details=sim_rows.CardDrawDetails(
            draw=deck["draw"],
            with_draw=sim_rows.game_stats(with_draw),
            no_draw=sim_rows.game_stats(no_draw),
        ),
    )


CARD_DRAW = sim_run.Question(
    "card-draw",
    "What are your draw cards worth?",
    _run_card_draw,
)


def _run_curve(run: sim_run.SimRun) -> None:
    """Video 5: your land count against one more and one fewer."""
    deck = run.deck
    sim = run.load("curve", "curve")
    by_land_count = {}
    for land_count in (deck["lands"] - 1, deck["lands"], deck["lands"] + 1):
        curve = dict(deck["curve"]) or {3: 1}
        if land_count < deck["lands"]:
            # The cut land becomes a 3-drop.
            curve[3] = curve.get(3, 0) + 1
        elif land_count > deck["lands"]:
            # The new land replaces your priciest spell.
            priciest = max(cost for cost, count in curve.items() if count)
            curve[priciest] -= 1
        by_land_count[land_count] = sim.deck_test(
            lands=land_count,
            ramp=run.ramp_counts(sim),
            draw=run.draw_counts(sim),
            commander=deck["commander"],
            games=run.games,
            curve=curve,
            random_search=True,
            cmdr_ability=run.cmdr_ability,
        )
    run.add_row(
        "curve",
        f"Your curve (average {deck['avg']:.2f}): one land more or less?",
        "  ".join(
            f"{land_count} lands: spent T1-8 "
            f"{by_land_count[land_count]['spent_t1_t8']:.1f}, missed drops "
            f"T1-6 {by_land_count[land_count]['missed_t1_t6']:.2f};"
            for land_count in sorted(by_land_count)
        ),
        by_land_count[deck["lands"] - 1]["spent_t1_t8"]
        - by_land_count[deck["lands"]]["spent_t1_t8"],
        value_label="mana spent T1-8, one land fewer minus your count",
        details=sim_rows.CurveDetails(
            lands=deck["lands"],
            by_lands={
                land_count: sim_rows.game_stats(result)
                for land_count, result in by_land_count.items()
            },
        ),
    )


CURVE = sim_run.Question(
    "curve",
    "Your curve: one land more or less?",
    _run_curve,
)


def _run_tapped(run: sim_run.SimRun) -> None:
    """Video 8: your tapped lands against all untapped."""
    deck = run.deck
    if not deck["tapped"]:
        run.add_row(
            "tapped",
            "What do your tapped lands cost?",
            "none of your lands enter tapped: nothing to measure",
        )
        return
    sim = run.load("tapped", "tapped")
    settings = {
        "lands": deck["lands"],
        "ramp": run.mix_ramp,
        "draw": run.mix_draw,
        "avg": deck["avg"],
        "curve": run.spell_curve,
        "commander": deck["commander"],
        "games": run.games,
        "random_search": True,
        "cmdr_ability": run.cmdr_ability,
    }
    with_tapped = sim.deck_test(
        tapped=min(deck["tapped"], deck["lands"]), **settings
    )
    all_untapped = sim.deck_test(tapped=0, **settings)
    run.add_row(
        "tapped",
        f"What do your {deck['tapped']} tapped lands cost?",
        f"mana spent T1-6 {with_tapped['spent_t1_t6']:.1f} vs "
        f"{all_untapped['spent_t1_t6']:.1f} all untapped; commander turn "
        f"{with_tapped['cmdr_turn']:.2f} vs {all_untapped['cmdr_turn']:.2f}",
        with_tapped["spent_t1_t6"] - all_untapped["spent_t1_t6"],
        value_label="mana spent T1-6, your lands minus all untapped",
        details=sim_rows.TappedDetails(
            tapped=deck["tapped"],
            with_tapped=sim_rows.game_stats(with_tapped),
            all_untapped=sim_rows.game_stats(all_untapped),
        ),
    )


TAPPED = sim_run.Question(
    "tapped",
    "What do your tapped lands cost?",
    _run_tapped,
)


def _run_commander_turn(run: sim_run.SimRun) -> None:
    """Bonus 1: the turn your commander comes down, colors counted."""
    deck = run.deck
    sim = run.load("bonus-01-turn3-commander", "t3cmdr")
    ramp = sim.ramp_custom(
        sol=deck["sol"],
        dorks=deck["dorks"],
        rocks=deck["rocks"],
        growth=deck["growth"],
        cult=deck["cult"],
    )
    result = sim.deck_test(
        lands=deck["lands"],
        ramp=ramp,
        draw=deck["draw"],
        commander=deck["commander"],
        pips=deck["pips"],
        colors=True,
        games=run.games,
        curve=run.spell_curve,
        random_search=True,
        # Two commanders are cast one at a time; abilities aren't in it.
        cmdr_ability=(
            {"partner": run.cmdr_ability["partner"]}
            if run.cmdr_ability and "partner" in run.cmdr_ability
            else None
        ),
    )
    by_turn = "  ".join(
        f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (3, 4, 5, 6)
    )
    run.add_row(
        "bonus-01",
        (
            f"When are both your commanders ({classify.costs_text(deck)} "
            "mana) out (colors counted)?"
            if classify.is_pair(deck)
            else f"When does your {deck['commander']}-mana commander come "
            "down (colors counted)?"
        ),
        f"{by_turn}; average turn {result['cmdr_turn']:.2f}",
        result["cmdr_turn"],
        value_label="average turn your commander comes down",
        details=sim_rows.CommanderDetails(
            commander=deck["commander"],
            turn=result["cmdr_turn"],
            by_turn={turn: result[f"cmdr_by_t{turn}"] for turn in (3, 4, 5, 6)},
        ),
    )


COMMANDER_TURN = sim_run.Question(
    "bonus-01",
    "When does your commander come down (colors counted)?",
    _run_commander_turn,
)


def _run_thinning(run: sim_run.SimRun) -> None:
    """Bonus 4: whether your land-fetching lands thin the deck."""
    deck = run.deck
    if not deck["fetches"]:
        run.add_row(
            "bonus-04",
            "Do your land-fetching lands thin the deck enough to matter?",
            "you have no lands that fetch a land: nothing to measure",
        )
        return
    sim = run.load("bonus-04-deck-thinning", "thin")
    ramp = sim.ramp_custom(
        sol=deck["sol"],
        rocks=deck["rocks"],
        dorks=deck["dorks"],
        growth=deck["growth"],
        cult=deck["cult"],
    )
    settings = {
        "lands": deck["lands"],
        "ramp": ramp,
        "draw": deck["draw"],
        "commander": deck["commander"],
        "games": run.games,
        "curve": run.spell_curve,
        "cmdr_ability": run.cmdr_ability,
    }
    with_fetches = sim.deck_test(
        fetches=min(deck["fetches"], deck["lands"]), **settings
    )
    no_fetches = sim.deck_test(fetches=0, **settings)
    run.add_row(
        "bonus-04",
        f"Do your {deck['fetches']} land-fetching lands thin the deck enough "
        f"to matter?",
        f"spells drawn T1-8 {with_fetches['spell_draws_t1_t8']:.2f} vs "
        f"{no_fetches['spell_draws_t1_t8']:.2f} without them",
        with_fetches["spell_draws_t1_t8"] - no_fetches["spell_draws_t1_t8"],
        value_label="spells drawn T1-8, with your fetch lands minus without",
        details=sim_rows.ThinningDetails(
            fetches=deck["fetches"],
            with_fetches=with_fetches["spell_draws_t1_t8"],
            no_fetches=no_fetches["spell_draws_t1_t8"],
        ),
    )


THINNING = sim_run.Question(
    "bonus-04",
    "Do your land-fetching lands thin the deck enough to matter?",
    _run_thinning,
)


def _all_one_color(land_list: list[str]) -> list[str]:
    """Turns a deck's lands into ones that all make every color.

    When any land pays for anything, a deck plays like a one-color deck, so
    every land here makes "G" and the deck is all green. Land search
    (Rampant Growth) only takes lands that make one color, the basics: "GG"
    is a land that makes green too but that it can't find, so it finds a
    land exactly as often as in your deck. With every land making every
    color outright it would find none, and the perfect deck would lose.
    """
    return ["G" if len(made) == 1 else "GG" for made in land_list]


def _run_fixing(run: sim_run.SimRun) -> None:
    """Video 11: your lands' colors against lands that all make every color.

    Both decks play the same shuffles with your spells' colors (how many
    cards need each) and your commander's own cost. Every land counts as
    untapped in both, so the gap is what the colors alone cost: the tapped
    question has the rest. As in the missing color sim, a fetch land makes
    any color it can find, your commander's ability isn't in it, and draw and
    a green deck's ramp are the typical mix. A deck without green has no
    Rampant Growth to find its colors: its ramp is all mana rocks.
    """
    deck = run.deck
    sim = run.load("colors", "fixing")
    colors = deck["colors"]
    setup = video_hands.colored_lands(deck)
    land_list = setup["land_list"]
    needs = deck.get("spell_colors") or {}
    split: list[float] = [needs.get(color, 0) for color in colors]
    if not any(split):
        split = setup["split"]
    main = colors[split.index(max(split))]
    # Without real costs, one mana of each color as in the video.
    pips = deck.get("commander_pips") or [colors[: deck["commander"]]]
    pair = classify.is_pair(deck) and len(pips) > 1
    partner_cost = min(deck["commander_costs"]) if pair else 0
    sol = min(1, deck["sol"], run.mix_ramp)
    # The video's rocks_for_lands takes them out of the lands it's given.
    rocks = 0 if "G" in colors else run.mix_ramp - sol
    settings = {
        "lands": deck["lands"] + rocks,
        "rocks_for_lands": rocks,
        "ramp": run.mix_ramp if "G" in colors else sol,
        "draw": run.mix_draw,
        "avg": deck["avg"],
        "commander": deck["commander"],
        "games": run.games,
    }
    yours = sim.deck_test(
        colors=colors,
        land_list=land_list,
        split=split,
        # The video's draw is blue; a deck without blue draws in its main
        # color.
        draw_color="U" if "U" in colors else main,
        cmdr_colors=pips[0],
        partner=(partner_cost, pips[1]) if pair else None,
        **settings,
    )
    perfect = sim.deck_test(
        colors="G",
        land_list=_all_one_color(land_list),
        cmdr_colors="G" * len(pips[0]),
        partner=(partner_cost, "G" * len(pips[1])) if pair else None,
        **settings,
    )
    lands_by_color = {
        color: sum(color in made for made in land_list) for color in colors
    }
    run.add_row(
        "colors",
        "Does your mana base fix your colors well enough?",
        f"mana spent T1-8 {yours['spent_t1_t8']:.1f} vs "
        f"{perfect['spent_t1_t8']:.1f} if every land made every color; "
        f"{'both commanders out' if pair else 'commander'} turn "
        f"{yours['cmdr_turn']:.2f} vs {perfect['cmdr_turn']:.2f}; "
        f"{'both' if len(colors) == 2 else f'all {len(colors)}'} colors by T4 "
        f"{yours['colors_by_t4']:.0%}; lands that make each color: "
        + ", ".join(
            f"{color} {count}" for color, count in lands_by_color.items()
        ),
        yours["spent_t1_t8"] - perfect["spent_t1_t8"],
        value_label="mana spent T1-8, your lands minus lands that make "
        "every color",
        details=sim_rows.FixingDetails(
            colors=colors,
            lands=deck["lands"],
            every=setup["duals"],
            lands_by_color=lands_by_color,
            cards_by_color={color: needs.get(color, 0) for color in colors},
            pair=pair,
            yours=sim_rows.game_stats(yours),
            perfect=sim_rows.game_stats(perfect),
            stuck_t5=(yours["color_stuck_t5"], perfect["color_stuck_t5"]),
            colors_by_turn={
                turn: yours[f"colors_by_t{turn}"] for turn in (2, 3, 4, 5, 6)
            },
        ),
    )


def _needs_two_colors(deck: classify.Profile) -> str:
    """Says why there are no colors to fix, or ""."""
    if len(deck.get("colors", "")) < 2:
        return (
            "your commander has fewer than two colors, so there are no "
            "colors to fix"
        )
    return ""


FIXING = sim_run.Question(
    "colors",
    "Does your mana base fix your colors well enough?",
    _run_fixing,
    needs=_needs_two_colors,
)
