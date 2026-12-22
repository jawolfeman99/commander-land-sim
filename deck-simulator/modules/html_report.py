"""Writes analyze.py's report as one web page, to open in any browser.

The page is written for someone new to Commander. It opens with a short
answer, the deck's five vital signs (modules/health.py) next to the
benchmark deck, and a plan of card changes the sims tested; then what the
sims can't judge, a one-line finding per topic, each question the sims
answer with a chart and a verdict in plain words, and a glossary. It links
to the rest of the folder: the decklist and every sim's numbers
(modules/result_pages.py). It's a single file with no scripts and nothing
fetched from the web, so it opens offline and can be sent to a friend; the
charts (modules/charts.py) are drawn into it.

Typical use:

    page = html_report.build(
        "mydeck", "mydeck.txt", rows, entries, profile, legal
    )
"""

import functools
import html

from modules import (
    abilities,
    advice,
    charts,
    classify,
    deckfile,
    health,
    legality,
    mana_budget,
    notes,
    page_shell,
    result_pages,
    rule_check,
    sim_rows,
)

# The sims whose verdicts go in "Findings by topic", in report order (the
# health check covers how much your deck gets done).
ADVICE_SIMS = [
    "land-sweep",
    "colors",
    "best-change",
    "ramp",
    "card-draw",
    "bonus-01",
    "tapped",
]
# Each verdict's topic in the "Findings by topic" list, and the section that
# explains it.
TOPICS = {
    "your-deck": ("how much your deck gets done", "How your games go"),
    "land-sweep": ("land count", "Lands"),
    "colors": ("your colors", "Your colors"),
    "best-change": ("one-card swaps", "One-card swaps"),
    "ramp": ("ramp", "Ramp and card draw"),
    "card-draw": ("card draw", "Ramp and card draw"),
    "bonus-01": ("commander timing", "Your commander"),
    "tapped": ("tapped lands", "Ramp and card draw"),
}
HAND_SIMS: list[sim_rows.HandFolder] = [
    "two-land-hand",
    "slow-hand",
    "solring",
    "five-lands",
    "missing-color",
]
# A vital sign's status, as the page's CSS class for its color.
SIGN_CLASS = {
    health.HEALTHY: "good",
    health.WATCH: "look",
    health.WORK: "work",
}
# The swaps chart shows this many, best first.
SHOWN_SWAPS = 8
GLOSSARY = [
    (
        "Goldfish game",
        "A game played alone, with no opponents: how fast your deck sets "
        "up and casts its spells. Removal, combat and blockers aren't in it.",
    ),
    (
        "Turn 4 (T4), turns 1-8 (T1-8)",
        "Your own turns, counting from your first. T1-8 means your first "
        "8 turns added up.",
    ),
    (
        "Mana spent by turn 8",
        "All the mana you used casting spells over your first 8 turns. The "
        "higher it is, the more you got to do: the main measure of how "
        "well a deck runs.",
    ),
    (
        "Land drop",
        "Playing a land from your hand, one per turn. A missed land drop "
        "is a turn you had no land to play.",
    ),
    (
        "Stuck on 2 lands",
        "Still having only 2 lands on turn 4, so most of your spells cost "
        "too much to cast.",
    ),
    (
        "Ramp",
        "Cards that give you extra mana: Sol Ring, mana rocks (Arcane "
        "Signet), mana creatures (Llanowar Elves), and spells that put "
        "lands onto the battlefield (Rampant Growth, Cultivate).",
    ),
    (
        "Card draw",
        "Cards that draw you more cards, once (Night's Whisper) or every "
        "turn (Phyrexian Arena), so your hand doesn't run out.",
    ),
    (
        "Mana value",
        "A card's total mana cost: Cultivate ({2}{G}) has mana value 3.",
    ),
    (
        "Mana budget",
        "What every card you've drawn costs (plus your commander), next to "
        "all the mana you've had. If your mana covers most of it, you run "
        "out of cards; if it covers little, you wait for mana.",
    ),
    (
        "Curve",
        "How many of your spells cost 1, 2, 3 and more. A lower curve "
        "casts sooner; a higher one needs more lands and ramp.",
    ),
    (
        "Mulligan",
        "Shuffling your opening hand away for a new one. Commander uses "
        "the London mulligan: draw 7 again, then put one card on the "
        "bottom for each mulligan. Your first mulligan is free (you keep "
        "7).",
    ),
    (
        "Tapped land",
        "A land that enters the battlefield tapped, so it gives no mana "
        "the turn you play it.",
    ),
    (
        "Fixing",
        "Lands and other cards that give you the right colors of mana: "
        "Command Tower makes all of yours, Breeding Pool green or blue. "
        "Without enough of it, you hold spells you have the mana for but "
        "not the colors.",
    ),
    (
        "Fetch land",
        "A land that searches your library for another land (Evolving "
        "Wilds, Prismatic Vista).",
    ),
    (
        "Benchmark deck",
        "A fixed yardstick, the same for every deck checked: the videos' "
        "standard build of 36 lands, 8 ramp, 10 card draw and 45 other "
        "spells on a middle-of-the-road curve, with your commander (its "
        "cost and ability). It isn't the best deck, or an average of real "
        "decks: it's there so your numbers have something to be measured "
        "against. Beating it means your build gets more done early.",
    ),
    (
        "Margin of error (\u00b1)",
        "The games are random, so every number wobbles a little. "
        "1.36 \u00b1 0.36 means the real number is very likely (95%) "
        "between 1.00 and 1.72. When a difference is smaller than its "
        "margin, the report calls it too close to call.",
    ),
]


def build(
    name: str,
    source: str,
    rows: list[sim_rows.Row] | None,
    entries: list[classify.Entry],
    profile: classify.Profile | None = None,
    legal: legality.Result | None = None,
    url: str = "",
    checked: rule_check.RuleCheck | None = None,
) -> str:
    """Builds the report page.

    Args:
        name: The deck's short name, for the title if it has no commander.
        source: The decklist file or link, for the heading.
        rows: The sims' rows from run_sims.run_all, or None if the sims
            were skipped.
        entries: Every card's sorting (classify.build).
        profile: The deck's counts (classify.profile), for the deck
            summary and charts.
        legal: legality.check's result, for the bracket, or None.
        url: The deck's page on a deck site, or "".
        checked: What rule_check.check found, or None.

    Returns:
        The whole page as HTML.
    """
    by_folder = {row["folder"]: row for row in rows or []}
    commander = " and ".join(
        profile.get("commander_names", []) if profile else []
    )
    parts = [
        *page_shell.head(f"Deck check: {commander or name}"),
        f"<h1>Deck check{': ' + html.escape(commander) if commander else ''}"
        "</h1>",
        f'<p class="sub">{html.escape(source)}</p>',
        *_checked_line(checked),
        result_pages.files_bar(result_pages.REPORT, url, rows is not None),
    ]
    if profile:
        parts += _deck_line(profile, checked, by_folder)
    parts += _problem_boxes(checked)
    parts += _short_answer(by_folder, profile)
    parts += _intro(by_folder)
    if by_folder:
        parts += _health_section(
            by_folder, bool(profile and classify.is_pair(profile))
        )
        parts += _plan_section(by_folder, entries, profile, checked)
        parts += _room_section(by_folder, profile)
        parts += _budget_section(by_folder, profile)
        parts += _limits_box()
        parts += _benchmark_box(by_folder)
        parts += _what_to_try(by_folder)
    parts += _card_checks(entries, profile, legal, checked)
    if profile:
        parts += _deck_section(profile, by_folder)
    if by_folder:
        parts += _games_section(by_folder)
        parts += _lands_section(by_folder)
        parts += _colors_section(by_folder)
        parts += _commander_section(by_folder)
        parts += _swaps_section(by_folder)
        parts += _ramp_draw_section(by_folder, entries, profile)
        parts += _hands_section(by_folder)
    parts += _glossary()
    parts += [
        "</body>",
        "</html>",
        "",
    ]
    return "\n".join(parts)


def _plural(count: int, word: str) -> str:
    """Returns "1 land" or "36 lands"."""
    return f"{count} {word}{'' if count == 1 else 's'}"


def _checked_line(checked: rule_check.RuleCheck | None) -> list[str]:
    """Says when the deck was checked, and whether it was legal then."""
    if not checked:
        return []
    return [
        f'<p class="sub">Checked {rule_check.time_words(checked.when)}: '
        f"<strong>{rule_check.verdict(checked)}</strong> "
        f"{html.escape(rule_check.basis(checked))}</p>"
    ]


def _problem_boxes(checked: rule_check.RuleCheck | None) -> list[str]:
    """Returns the boxes at the top: an illegal deck, and a list to check."""
    if not checked:
        return []
    parts = []
    for css, title, problems in (
        ("work", "\u2715 This deck isn't legal in Commander", checked.illegal),
        ("look", "! Check your list", checked.unsure),
    ):
        if problems:
            parts += [
                f'<div class="answer {css} problems"><strong>{title}</strong>'
                "<ul>",
                *(
                    f"<li>{html.escape(problem.text)} "
                    f"<strong>{html.escape(problem.fix)}</strong></li>"
                    for problem in problems
                ),
                "</ul></div>",
            ]
    return parts


def _size_first(
    checked: rule_check.RuleCheck | None, has_plan: bool
) -> list[str]:
    """Returns the step before the plan: get the deck to 100 cards."""
    if not checked or not checked.extra:
        return []
    cards = rule_check.cards_word(abs(checked.extra))
    step = f"cut {cards}" if checked.extra > 0 else f"add {cards}"
    swaps = (
        " The changes below swap one card for another, so they won't fix that."
        if has_plan
        else ""
    )
    return [
        f"<p><strong>First, {step}</strong> to get to "
        f"{rule_check.DECK_SIZE}: your list has {checked.size}.{swaps}</p>"
    ]


def _spells_line(profile: classify.Profile, rows: sim_rows.Rows) -> list[str]:
    """Says how many cards aren't lands, and what they cost on average."""
    spells = profile["cards"] - profile["lands"]
    if spells <= 0:
        return []
    text = (
        f"Your {_plural(spells, 'spell')} (every card that isn't a land) cost "
        f"<strong>{profile['avg']:.1f} mana</strong> on average."
    )
    whole = sim_rows.details_of(rows).get("your-deck")
    if whole:
        benchmark = whole["typical_deck"]
        text += (
            f' The <a href="#benchmark">benchmark deck</a>\'s '
            f"{deckfile.SIM_LIBRARY - benchmark['lands']} cost "
            f"{benchmark['avg']:.1f}."
        )
    return [f'<p class="sub">{text}</p>']


def _deck_line(
    profile: classify.Profile,
    checked: rule_check.RuleCheck | None,
    rows: sim_rows.Rows,
) -> list[str]:
    """Returns one line on what the deck is made of, commander included."""
    other = profile["cards"] - profile["lands"] - profile["ramp"]
    other -= profile["draw"]
    names = [advice.COLOR_NAMES[color] for color in profile.get("colors", "")]
    colors = (
        ", ".join(names[:-1]) + " and " + names[-1]
        if len(names) > 1
        else "".join(names)
    )
    leaders = len(profile.get("commander_names", []))
    size = checked.size if checked else profile["cards"] + leaders
    kinds = [
        _plural(profile["lands"], "land"),
        f"{profile['ramp']} ramp",
        f"{profile['draw']} card draw",
        _plural(other, "other spell"),
    ]
    if "fitted_from" in profile:
        # Scaled for the sims: the kinds add up to their 99, not to the list.
        makeup = (
            f"{size} cards, your commander included. The sims play "
            f"{profile['cards']} in the same mix: {health.join_words(kinds)}"
        )
    else:
        if leaders:
            one = leaders == 1
            kinds.insert(0, "your commander" if one else "your 2 commanders")
        if checked and checked.not_found:
            kinds.append(f"{checked.not_found} not found")
        makeup = f"{size} cards: {health.join_words(kinds)}"
    return [
        f'<p class="sub">{makeup}'
        f"{'. Colors: ' + colors if colors else ''}. "
        + (
            f"Commanders cost {classify.costs_text(profile)}, cast one at a "
            "time.</p>"
            if classify.is_pair(profile)
            else f"Commander costs {profile['commander']}.</p>"
        ),
        *_spells_line(profile, rows),
    ]


def _intro(rows: sim_rows.Rows) -> list[str]:
    """Returns the "How to read this report" box, for the sections there are."""
    glossary = (
        "<p>Words you might not know are in the "
        '<a href="#glossary">glossary</a> at the end.</p></div>'
    )
    details = sim_rows.details_of(rows)
    if not details:
        return [
            '<div class="intro"><p><strong>How to read this report.</strong> '
            "No sims were played for this deck, so there are no charts: just "
            "what's in it, and how each card was sorted.</p>" + glossary
        ]
    contents = []
    if _vitals(rows) is not None:
        contents.append(
            '<li><a href="#health">Your deck\u2019s health</a>: five vital '
            "signs, each checked against a plain, balanced deck.</li>"
        )
    if "plan" in details:
        contents.append(
            '<li><a href="#plan">What to change</a>: the few card changes '
            "that improve them most, tested by playing the changed deck.</li>"
        )
    if "trade-offs" in details:
        contents.append(
            '<li><a href="#room">Room to play with</a>: what you\'d gain and '
            "give up with bigger spells, cheaper ones or more lands.</li>"
        )
    if "your-deck" in details:
        contents.append(
            '<li><a href="#budget">Fast or big?</a>: whether your deck runs '
            "out of cards or out of mana, and why.</li>"
        )
    contents.append(
        "<li>Everything after that is the detail behind them, topic by "
        "topic, with charts.</li>"
        if contents
        else "<li>What each sim found, topic by topic.</li>"
    )
    games = next((row["games"] for row in rows.values() if row["games"]), None)
    played = f"{games:,} times" if isinstance(games, int) else "many times"
    return [
        '<div class="intro"><p><strong>How to read this report.</strong> '
        f"The sims played your deck {played} on its own, with no opponents "
        "(a goldfish game), shuffled fresh each time. That can't tell "
        "whether your deck wins, but it can tell whether it runs smoothly: "
        "whether you have lands, spells and cards to play when you need "
        "them. Read it top down:</p><ul>"
        + "".join(contents)
        + "</ul>"
        + glossary
    ]


def _vitals(
    rows: sim_rows.Rows,
) -> tuple[sim_rows.GameStats, sim_rows.GameStats] | None:
    """Returns (your deck's, the benchmark deck's) vital signs, if played."""
    details = sim_rows.details_of(rows)
    plan = details.get("plan")
    if plan:
        return plan["yours"], plan["standard"]
    whole = details.get("your-deck")
    if whole:
        return whole["yours"], whole["typical"]
    return None


def _statuses(
    yours: sim_rows.GameStats, benchmark: sim_rows.GameStats
) -> list[tuple[health.Sign, str]]:
    """Returns each vital sign with its status."""
    return [
        (sign, health.status(sign, yours[sign.key], benchmark[sign.key]))
        for sign in health.SIGNS
    ]


def _short_answer(
    rows: sim_rows.Rows, profile: classify.Profile | None
) -> list[str]:
    """Returns the one-paragraph answer at the top of the page."""
    vitals = _vitals(rows)
    if vitals is None:
        return []
    statuses = _statuses(*vitals)
    work = [sign.name.lower() for sign, s in statuses if s == health.WORK]
    look = [sign.name.lower() for sign, s in statuses if s == health.WATCH]
    healthy = len(statuses) - len(work) - len(look)
    if not work and not look:
        css = "good"
        text = (
            f"<strong>Your deck runs smoothly:</strong> all {len(statuses)} "
            "vital signs are healthy. From here, changes are about your own "
            "taste and plan for the game, which these sims can't judge."
        )
    else:
        css = "work" if work else "look"
        text = (
            f"<strong>{healthy} of {len(statuses)} vital signs are "
            "healthy.</strong>"
        )
        if work:
            text += (
                f" {health.join_words(work).capitalize()} "
                f"{'needs' if len(work) == 1 else 'need'} work."
            )
        if look:
            text += f" {health.join_words(look).capitalize()} could be better."
        plan = _best_plan(rows)
        if plan:
            text += (
                f" The plan below changes {plan['cards']} cards, and we "
                "played it to check that it helps."
            )
            if _missed(profile):
                text += (
                    " It may be off, though: the sims don't play everything "
                    "your commander does."
                )
    return [f'<div class="answer {css}">{text}</div>']


def _health_section(rows: sim_rows.Rows, pair: bool = False) -> list[str]:
    """Returns "Your deck's health": each vital sign with its meter.

    Args:
        rows: The sims' rows.
        pair: Whether the deck has two commanders; its commander's turn is
            the turn both are out.
    """
    vitals = _vitals(rows)
    if vitals is None:
        return []
    yours, benchmark = vitals
    # The box that says what the benchmark deck is needs your-deck's row.
    deck = (
        '<a href="#benchmark">benchmark deck</a>'
        if "your-deck" in sim_rows.details_of(rows)
        else "benchmark deck"
    )
    parts = [
        '<h2 id="health">Your deck\u2019s health</h2>',
        '<p class="note">Five things that go wrong in real games. Each '
        f"meter shows your deck (the dot) next to the {deck} (the tick) with "
        "your "
        "commander, on the same shuffles. Lower is better on every one. "
        "Green is healthy, yellow worth a look, red needs work.</p>",
        '<p class="note">Where the colors change is set by how much worse '
        "than the benchmark deck you are, and by how far a few card changes "
        "move each number. That's a judgment, not a rule of the game: a "
        "little yellow is fine if you like what you get for it"
        + (
            ' (see <a href="#room">Room to play with</a>)'
            if "trade-offs" in sim_rows.details_of(rows)
            else ""
        )
        + ".</p>",
    ]
    for sign, status in _statuses(yours, benchmark):
        icon, word = health.STATUS_LABELS[status]
        mine, theirs = yours[sign.key], benchmark[sign.key]
        healthy_to = theirs + sign.healthy
        watch_to = theirs + sign.watch
        # The track starts at zero (or near the benchmark for the
        # commander's turn) and runs past both values.
        start = 0.0 if sign.percent else max(0.0, theirs - 2 * sign.watch)
        end = max(mine, watch_to) + (watch_to - start) * 0.35
        if sign.percent:
            end = min(end, 1.0)
        zones = [
            (start, healthy_to, "z-good"),
            (healthy_to, watch_to, "z-look"),
            (watch_to, max(end, watch_to + 0.01), "z-work"),
        ]
        text = f"<strong>{html.escape(_says(sign, mine, pair))}</strong> "
        text += f"Benchmark deck: {health.show(sign, theirs)}."
        # The bar's own words are too small to read on a phone.
        text += (
            f'<span class="phone"> Green up to {health.show(sign, healthy_to)}'
            f", red past {health.show(sign, watch_to)}.</span>"
        )
        if status != health.HEALTHY:
            text += f" What usually helps: {sign.fix}."
        if sign.key == "empty_t8" and "your-deck" in sim_rows.details_of(rows):
            text += ' <a href="#budget">Why?</a>'
        parts += [
            f'<div class="finding sign {SIGN_CLASS[status]}">'
            f'<span class="badge">{icon} {word}</span>'
            f'<span class="title">{html.escape(sign.name)}</span>'
            f"<p>{text}</p>",
            charts.meter(
                f"{sign.name}: your deck {health.show(sign, mine)}, "
                f"benchmark deck {health.show(sign, theirs)}",
                zones,
                mine,
                theirs,
                functools.partial(health.show, sign),
            ),
            "</div>",
        ]
    return parts


def _best_plan(rows: sim_rows.Rows) -> sim_rows.Plan | None:
    """Returns the plan worth making, or None if none helps enough."""
    details = sim_rows.details_of(rows).get("plan")
    if not details or not details["plans"]:
        return None
    best = details["plans"][0]
    if details["shortfall"] - best["shortfall"] < details["worth"]:
        return None
    return best


def _merged(steps: list[sim_rows.Step]) -> list[list[sim_rows.Step]]:
    """Groups a plan's steps by what they cut, so each cut is said once."""
    groups: dict[str, list[sim_rows.Step]] = {}
    for step in steps:
        key = repr(sorted(step["cut"].items()))
        groups.setdefault(key, []).append(step)
    return list(groups.values())


def _step_words(
    steps: list[sim_rows.Step],
    entries: list[classify.Entry],
    profile: classify.Profile | None,
) -> str:
    """Says one cut of a plan with real card names, and what replaces it.

    Args:
        steps: The plan's steps that cut the same cards (see _merged).
        entries: Every card's sorting, for the names.
        profile: The deck's counts, for its colors.
    """
    cut = steps[0]["cut"]
    count = sum(step["count"] for step in steps)
    gone = health.cut_words(cut, count, entries)
    if cut["what"] == "tapped":
        return f"Swap {gone} for lands that come in untapped, like basic lands."
    have = {str(entry["name"]).lower() for entry in entries}
    colors = profile.get("colors", "") if profile else ""
    added = [
        health.add_words(step["add"], step["count"], colors, have)
        for step in steps
    ]
    return (
        f"Cut {gone}. In {'its' if count == 1 else 'their'} place, add "
        + "; and ".join(added)
        + "."
    )


def _missed(profile: classify.Profile | None) -> list[str]:
    """Returns what your commander does that can put the plan off."""
    return profile.get("commander_missed", []) if profile else []


def _plan_warning(profile: classify.Profile | None) -> list[str]:
    """Returns the box saying the plan may be off, and why, or nothing."""
    missed = _missed(profile)
    if not missed:
        return []
    return [
        page_shell.finding(
            {
                "status": advice.LOOK,
                "title": "This plan may be off for your commander",
                "text": ". ".join(missed) + ". Weigh the plan against how "
                "your games really go.",
            }
        )
    ]


def _plan_section(
    rows: sim_rows.Rows,
    entries: list[classify.Entry],
    profile: classify.Profile | None,
    checked: rule_check.RuleCheck | None = None,
) -> list[str]:
    """Returns "What to change": the tested plan, step by step."""
    details = sim_rows.details_of(rows).get("plan")
    vitals = _vitals(rows)
    if not details or vitals is None:
        return []
    yours, benchmark = vitals
    best = _best_plan(rows)
    parts = [
        '<h2 id="plan">What to change</h2>',
        *_size_first(checked, best is not None),
    ]
    if not details["tried"]:
        return [
            *parts,
            "<p>The sims couldn't try any changes on this deck, so there's "
            "no plan. The health section above says what usually helps each "
            "vital sign.</p>",
        ]
    if best is None:
        if all(s == health.HEALTHY for _, s in _statuses(yours, benchmark)):
            nothing = "Nothing else" if checked and checked.extra else "Nothing"
            return [
                *parts,
                f"<p>{nothing}"
                ": every vital sign is healthy. Of "
                f"{details['tried']} small changes the sims tried, none "
                "made your deck clearly smoother.</p>",
            ]
        return [
            *parts,
            f"<p>The sims tried {details['tried']} changes of up to "
            f"{details['most_cards']} cards, and none helped enough to "
            "recommend. What's off may come from cards the sims can't see "
            '(see <a href="#checks">Card checks</a>), or need a bigger '
            "rebuild. The health section above says what usually helps "
            "each vital sign.</p>",
        ]
    parts += [
        "<p>The sims tried "
        f"{details['tried']} small changes to your deck (up to "
        f"{details['most_cards']} cards each) and played every one. This one "
        "brought your vital signs closest to healthy:</p>",
        *_plan_warning(profile),
        '<ol class="plan">',
        *(
            f"<li>{html.escape(_step_words(steps, entries, profile))}</li>"
            for steps in _merged(best["steps"])
        ),
        "</ol>",
        '<p class="note">The sims see a card\u2019s cost and kind, not what '
        "it does in your games, so pick the cards to cut yourself: keep "
        "the ones your deck is built around. Make the change, then check "
        "the deck again.</p>",
        "<h3>What the plan does</h3>",
    ]
    after = best["result"]
    table_rows = []
    for sign in health.SIGNS:
        cells = [_measure(sign)]
        for values in (yours, after):
            status = health.status(sign, values[sign.key], benchmark[sign.key])
            icon, word = health.STATUS_LABELS[status]
            cells.append(
                f"{health.show(sign, values[sign.key])} ({icon} {word})"
            )
        cells.append(health.show(sign, benchmark[sign.key]))
        table_rows.append(cells)
    table_rows.append(
        [
            "Mana spent by turn 8 (higher is better)",
            f"{yours['spent_t1_t8']:.1f}",
            f"{after['spent_t1_t8']:.1f}",
            f"{benchmark['spent_t1_t8']:.1f}",
        ]
    )
    parts += _table(
        ["Vital sign", "Your deck now", "With the plan", "Benchmark"],
        table_rows,
    )
    others = details["plans"][1:]
    if others:
        parts += [
            '<p class="note">Other changes that work about as well: '
            + "; ".join(
                html.escape(
                    ", and ".join(health.short_step(s) for s in p["steps"])
                )
                for p in others
            )
            + ".</p>"
        ]
    return parts


def _measure(sign: health.Sign) -> str:
    """Names a vital sign with what its number counts, for a table."""
    return f"{sign.name}: {sign.measure[0].lower()}{sign.measure[1:]}"


# Why you'd change a deck each way, before what it gains and gives up.
WAY_REASONS: dict[sim_rows.Way, str] = {
    "bigger": "to do more in the late game",
    "cheaper": "to get going faster",
    "lands": "to make your land drops",
}


def _room_section(
    rows: sim_rows.Rows, profile: classify.Profile | None
) -> list[str]:
    """Returns "Room to play with": what each way to push the deck costs."""
    details = sim_rows.details_of(rows).get("trade-offs")
    if not details:
        return []
    yours, benchmark = details["yours"], details["standard"]
    parts = [
        '<h2 id="room">Room to play with</h2>',
        "<p>Yellow isn't wrong if you choose it: your deck gives up a little "
        "there, and you may like what it gets. To show the trade, the sims "
        "swapped a few of your cards each way and played every version on "
        "the same shuffles.</p>",
    ]
    room = health.roomiest(yours, benchmark)
    if room:
        limit = health.show(room, benchmark[room.key] + room.healthy)
        parts.append(
            f"<p>Your deck has the most room in <strong>{room.name}</strong>. "
            f"{html.escape(_says(room, yours[room.key], pair=False))} That "
            f"stays green up to {limit}, so you can afford {room.afford}.</p>"
        )
    if any(abilities.SINK_UNUSED in note for note in _missed(profile)):
        parts.append(
            "<p>Your commander's own ability can use spare mana, which the "
            "sims don't play, so you may want fewer bigger spells than this "
            "suggests.</p>"
        )
    parts.append('<ul class="ways">')
    for trade in details["ways"]:
        better, worse = health.trade_words(yours, trade["result"], benchmark)
        swaps = health.short_swaps(trade["steps"])
        gains, costs = (
            html.escape("; ".join(words) or "nothing much")
            for words in (better, worse)
        )
        parts.append(
            f"<li><strong>{health.WAY_NAMES[trade['way']]}</strong>, "
            f"{WAY_REASONS[trade['way']]}: swap {html.escape(swaps)}.<br>"
            f"<strong>Better:</strong> {gains}.<br>"
            f"<strong>Worse:</strong> {costs}.</li>"
        )
    parts.append("</ul>")
    decks = [yours, *(trade["result"] for trade in details["ways"])]
    lines = []
    for sign in health.SIGNS:
        cells = [_measure(sign)]
        for deck in decks:
            status = health.status(sign, deck[sign.key], benchmark[sign.key])
            icon = health.STATUS_LABELS[status][0]
            cells.append(f"{icon} {health.show(sign, deck[sign.key])}")
        lines.append(cells)
    for key, name, _ in health.SPENT:
        lines.append(
            [
                f"{name} (higher is better)",
                *(f"{deck[key]:.1f}" for deck in decks),
            ]
        )
    head = [
        "",
        "Your deck now",
        *(health.WAY_NAMES[trade["way"]] for trade in details["ways"]),
    ]
    return [
        *parts,
        *_table(head, lines),
        '<p class="note">\u2713 healthy, ! worth a look, \u2715 needs work. '
        "The sims can't tell how strong a card is, only what it costs, so "
        "which cards to swap is up to you.</p>",
    ]


def _budget_section(
    rows: sim_rows.Rows, profile: classify.Profile | None
) -> list[str]:
    """Returns "Fast or big?": your mana budget, and which way it leans."""
    every = sim_rows.details_of(rows)
    details = every.get("your-deck")
    if not details:
        return []
    yours, benchmark = details["yours"], details["typical"]
    turn = mana_budget.TURN
    need = yours["need_by_turn"][turn - 1]
    had = yours["had_by_turn"][turn - 1]
    side = mana_budget.lean(yours, benchmark)
    parts = [
        '<h2 id="budget">Fast or big?</h2>',
        "<p>A deck slows down in one of two ways: it runs out of cards, or "
        "it runs out of mana. Your <strong>mana budget</strong> shows which. "
        "It adds up what every card you've drawn costs, plus your commander, "
        "and compares that with all the mana you've had.</p>",
        f"<p><strong>{mana_budget.LEAN_WORDS[side]}.</strong> By turn {turn} "
        f"your cards need {need:.0f} mana and you've had {had:.0f}, which "
        f"covers {mana_budget.covered(yours):.0%} of it. The benchmark deck's "
        f"mana covers {mana_budget.covered(benchmark):.0%}. "
        f"{mana_budget.hand_words(yours, benchmark)}</p>",
    ]
    if profile and side != "even":
        faster = side in ("fast", "bit fast")
        causes = mana_budget.causes(profile, details["typical_deck"], faster)
        if causes:
            parts.append(
                f"<p>What makes it {'fast' if faster else 'big'}, next to the "
                f"benchmark deck: {health.join_words(causes)}.</p>"
            )
    if any(abilities.SINK_UNUSED in note for note in _missed(profile)):
        parts.append(
            "<p>Your commander's own ability can use mana your cards don't "
            "need. The sims don't play that, so in real games you're better "
            "off than this shows.</p>"
        )
    trades = every.get("trade-offs")
    decks = [
        ("Your deck", mana_budget.covered(yours)),
        ("Benchmark deck", mana_budget.covered(benchmark)),
        *(
            (
                f"With {health.WAY_NAMES[trade['way']].lower()}",
                mana_budget.covered(trade["result"]),
            )
            for trade in (trades["ways"] if trades else [])
        ),
    ]
    spells, setup, unused = mana_budget.spending(yours)
    head, lines = mana_budget.table(yours, benchmark)
    parts += [
        charts.dots(
            f"How much of your cards' cost you can pay by turn {turn}",
            decks,
            lambda value: f"{value:.0%}",
            ("Big: runs out of mana", "Fast: runs out of cards"),
            mana_budget.SPAN,
        ),
        '<p class="note">How much of your cards\' cost you can pay by turn '
        f"{turn}. Neither end is better: a fast deck gets going early, then "
        "runs out of things to do; a big one has more to do late, but waits "
        "for the mana. Fast means cheap to cast here, not attacking early, "
        "which the sims can't see."
        + (
            " The last rows swap a few of your cards, as in "
            '<a href="#room">Room to play with</a>.'
            if trades
            else ""
        )
        + "</p>",
        "<h3>What your cards need, and the mana you've had</h3>",
        charts.lines(
            "Mana your cards need and mana you've had, by turn",
            [str(number) for number in range(1, sim_rows.TURNS + 1)],
            [
                ("Your cards need", yours["need_by_turn"]),
                ("Mana you've had", yours["had_by_turn"]),
            ],
            lambda value: f"{value:.0f}",
            y_label="Mana so far",
            caption="Turn",
        ),
        f"<p>Of your {had:.0f} mana by turn {turn}, {spells} went to "
        f"spells and your commander, {setup} to ramp and card draw, and "
        f"{unused} went unused. {_catch_up_words(yours)}</p>",
        '<p class="note">Mana you don\'t spend is gone at the end of the '
        "turn, so a hand can run out well before the lines meet. Mana from "
        "rocks, mana creatures and your commander counts; one-time mana "
        "(Treasure, Dark Ritual) doesn't, since the sims don't play it.</p>",
        charts.number_table(head, lines),
    ]
    return parts


def _catch_up_words(yours: sim_rows.GameStats) -> str:
    """Says when your mana catches up with your cards."""
    turn = mana_budget.caught_up(yours)
    if turn is None:
        return (
            f"Even by turn {sim_rows.TURNS} your cards usually need more "
            "mana than you've had, so you'll have something left to cast."
        )
    return (
        f"By turn {turn} you've usually had enough to pay for every card "
        "you've drawn. After that, you mostly cast what you draw each turn."
    )


def _table(head: list[str], lines: list[list[str]]) -> list[str]:
    """Returns a table of words, then numbers."""
    names = "".join(f"<th>{html.escape(name)}</th>" for name in head)
    body = "".join(
        f"<tr><td>{html.escape(cells[0])}</td>"
        + "".join(f'<td class="num">{html.escape(c)}</td>' for c in cells[1:])
        + "</tr>"
        for cells in lines
    )
    return [f"<table><tr>{names}</tr>{body}</table>"]


def _limits_box() -> list[str]:
    """Returns the box on what these sims can't judge."""
    return [
        '<div class="intro"><p><strong>What this report can\u2019t tell '
        "you.</strong> The sims play every card by its cost and kind (a "
        "land, ramp, card draw or another spell), alone, with no "
        "opponents. So they can't judge:</p><ul>"
        "<li>whether your deck <em>wins</em>: its threats, removal, "
        "combos and how they work together;</li>"
        "<li>how strong your deck is next to the decks at your table, or "
        "which bracket it really belongs in;</li>"
        "<li>what a card does beyond its kind: a creature that draws a "
        "card is just \u201ccard draw\u201d here.</li></ul>"
        "<p>A healthy deck here is one that sets up smoothly, which every "
        "good deck needs. Whether it does the right things once it's set "
        "up is for you, your playgroup, or a guide like EDHREC to judge."
        "</p></div>"
    ]


def _benchmark_box(rows: sim_rows.Rows) -> list[str]:
    """Returns the box that says what the benchmark deck is and why."""
    details = sim_rows.details_of(rows).get("your-deck")
    if not details:
        return []
    deck = details["typical_deck"]
    return [
        '<div class="intro" id="benchmark"><p><strong>What is the '
        "benchmark deck?</strong> A number like \u201c28 mana spent by turn "
        "8\u201d means little on its own: is that good? To tell, the sims "
        "play a second deck right next to yours and compare. That second "
        "deck is the benchmark deck:</p><ul>"
        f"<li><strong>A plain, balanced deck:</strong> {deck['lands']} "
        f"lands, {deck['ramp']} ramp cards, {deck['draw']} card draw "
        "spells, and other spells costing about what most decks' do. It's "
        "close to the usual advice for a first Commander deck, and it's "
        "the deck the videos used.</li>"
        "<li><strong>With your commander:</strong> same cost, same "
        "ability, so the commander isn't what's different.</li>"
        "<li><strong>Same luck:</strong> it plays the exact same shuffles "
        "as your deck, so any gap comes from how the decks are built, not "
        "from lucky draws.</li>"
        "<li><strong>Same for everyone:</strong> it doesn't change with "
        "your cards, so it's a fixed yardstick. It isn't the best possible "
        "deck, or an average of real decks.</li></ul>"
        "<p>Beating the benchmark means your deck gets more done in the "
        "first turns; falling behind is a hint to look at the advice "
        "below. Some decks fall behind on purpose (a deck of cheap spells "
        "spends less mana but casts as many), so read the verdicts, not "
        "just the numbers.</p></div>"
    ]


def _anchor(folder: str) -> str:
    """Returns the id of a sim's verdict box in its section."""
    return f"verdict-{folder}"


def _what_to_try(rows: sim_rows.Rows) -> list[str]:
    """Returns the "Findings by topic" checklist.

    Things to change come first, one line each, linked to the section that
    explains them; what looks good, or is too close to call, is one line
    of linked topics each.
    """
    found = [
        (folder, finding)
        for folder in ADVICE_SIMS
        if (finding := advice.verdict(folder, rows)) is not None
    ]
    if not found:
        return []
    act = [
        item for item in found if item[1]["status"] in (advice.TRY, advice.LOOK)
    ]
    act.sort(key=lambda item: advice.STATUS_ORDER.index(item[1]["status"]))
    parts = [
        "<h2>Findings by topic</h2>",
        '<p class="note">What each sim found, in one line. Each links to '
        "its section, which explains it with a chart.</p>",
    ]
    for folder, finding in act:
        icon, word = advice.STATUS_LABELS[finding["status"]]
        section = TOPICS[folder][1]
        parts.append(
            f'<div class="finding item {finding["status"]}">'
            f'<span class="badge">{icon} {word}</span>'
            f'<span class="title">{html.escape(finding["title"])}</span>'
            f'<a class="more" href="#{_anchor(folder)}">'
            f"{html.escape(section)} \u2193</a></div>"
        )
    if not act:
        parts.append(
            "<p>Nothing stands out to change: your deck sets up about as "
            "well as the benchmark deck or better.</p>"
        )
    for status in (advice.GOOD, advice.CLOSE):
        topics = [
            f'<a href="#{_anchor(folder)}">{html.escape(TOPICS[folder][0])}</a>'
            for folder, finding in found
            if finding["status"] == status
        ]
        if topics:
            icon, word = advice.STATUS_LABELS[status]
            parts.append(
                f'<div class="finding item {status}">'
                f'<span class="badge">{icon} {word}</span>'
                f"{', '.join(topics)}</div>"
            )
    return parts


def _note_items(cards: dict[str, list[str]]) -> list[str]:
    """Returns a list line for each note, with the cards it's about."""
    return [
        f"<li><strong>{html.escape(', '.join(names))}</strong>: "
        f"{html.escape(why)}</li>"
        for why, names in cards.items()
    ]


def _pricey_draw(entries: list[classify.Entry]) -> list[str]:
    """Returns the note that some card draw costs more than the sims charge."""
    pricey = [
        str(entry["name"])
        for entry in entries
        if entry.get("kind") in notes.SIM_DRAW
        and notes.flatters(entry.get("not_modeled", ""))
    ]
    if not pricey:
        return []
    one = len(pricey) == 1
    return [
        f'<p class="note">{html.escape("; ".join(pricey))} '
        f"{'costs' if one else 'cost'} more than the sims charge for card "
        "draw, so your real games draw a little less than this (see "
        '<a href="#checks">Card checks</a>).</p>'
    ]


def _card_checks(
    entries: list[classify.Entry],
    profile: classify.Profile | None,
    legal: legality.Result | None,
    checked: rule_check.RuleCheck | None = None,
) -> list[str]:
    """Returns the rules, the bracket and what the sims can't play."""
    parts = []
    if checked and not checked.problems and legal:
        parts.append(
            page_shell.finding(
                {
                    "status": advice.GOOD,
                    "title": "Legal in Commander on "
                    + legality.long_date(checked.when.date()),
                    "text": rule_check.PASSES.format(size=checked.size),
                }
            )
        )
    if legal:
        parts += _legality(legal)
    odd: dict[str, list[str]] = {}
    pricier: dict[str, list[str]] = {}
    for entry in entries:
        why = entry.get("not_modeled")
        if why:
            group = pricier if notes.flatters(why) else odd
            group.setdefault(why, []).append(entry["name"])
    abilities = profile.get("commander_ability_notes", []) if profile else []
    if odd or abilities:
        parts.append("<h3>What the sims can't see</h3>")
        parts.append(
            '<p class="note">The sims only know lands, ramp, card draw and '
            "other spells. These cards do more than that, so a deck with "
            "many of them plays better than its numbers here.</p><ul>"
        )
        parts += _note_items(odd)
        parts += [
            f"<li>Your commander: {html.escape(note)}</li>"
            for note in abilities
        ]
        parts.append("</ul>")
    if pricier:
        parts += [
            "<h3>What the sims play too cheaply</h3>",
            '<p class="note">The sims have one price for each kind of ramp '
            "and card draw. These cards cost more than that, so a deck with "
            "many of them is slower than its numbers here.</p><ul>",
            *_note_items(pricier),
            "</ul>",
        ]
    return ['<h2 id="checks">Card checks</h2>', *parts] if parts else []


def _legality(legal: legality.Result) -> list[str]:
    """Returns Game Changers and the bracket in words."""
    parts = []
    changers = legal["game_changers"]
    bracket = legal["bracket"]
    text = (
        f"{', '.join(changers)}. With {_plural(len(changers), 'Game Changer')}"
        f", the lowest bracket this deck fits is {bracket}."
        if changers
        else "No Game Changers, so card choice alone doesn't push it above "
        "bracket 1-2 (how fast it wins still matters)."
    )
    parts.append(
        page_shell.finding(
            {
                "status": advice.GOOD,
                "title": "Game Changers and bracket",
                "text": text,
            }
        )
    )
    if note := legality.rules_note():
        parts.append(f'<p class="note">{html.escape(note)}</p>')
    return parts


def _verdict(folder: str, rows: sim_rows.Rows) -> list[str]:
    """Returns one sim's verdict and how sure it is, if it has one."""
    finding = advice.verdict(folder, rows)
    if finding is None:
        return []
    sure = advice.how_sure(rows[folder])
    return [page_shell.finding(finding, _anchor(folder))] + (
        [f'<p class="sure">{html.escape(sure)}</p>'] if sure else []
    )


def _deck_section(profile: classify.Profile, rows: sim_rows.Rows) -> list[str]:
    """Returns what the deck is made of: card kinds and its mana curve."""
    whole = sim_rows.details_of(rows).get("your-deck")
    kinds = ["Lands", "Ramp", "Card draw", "Other spells"]
    other = profile["cards"] - profile["lands"] - profile["ramp"]
    other -= profile["draw"]
    yours = [profile["lands"], profile["ramp"], profile["draw"], other]
    parts = ["<h2>Your deck</h2>", '<div class="charts2">', "<div>"]
    parts.append("<h3>What it's made of</h3>")
    if whole:
        typical = whole["typical_deck"]
        typical_counts = [
            typical["lands"],
            typical["ramp"],
            typical["draw"],
            deckfile.SIM_LIBRARY
            - typical["lands"]
            - typical["ramp"]
            - typical["draw"],
        ]
        parts.append(
            charts.grouped_bars(
                "Cards of each kind: your deck and the benchmark deck",
                kinds,
                [("Your deck", yours), ("Benchmark deck", typical_counts)],
                lambda value: f"{value:.0f}",
                y_label="Number of cards",
                caption="Kind of card",
            )
        )
        parts.append(
            charts.number_table(
                ["Kind", "Your deck", "Benchmark deck"],
                [
                    [kind, str(mine), str(theirs)]
                    for kind, mine, theirs in zip(
                        kinds, yours, typical_counts, strict=True
                    )
                ],
            )
        )
    else:
        parts.append(
            charts.bars(
                "Cards of each kind",
                kinds,
                yours,
                lambda value: f"{value:.0f}",
                y_label="Number of cards",
                caption="Kind of card",
            )
        )
    parts += ["</div>", "<div>", "<h3>Its other spells by cost</h3>"]
    curve = profile["curve"]
    costs = list(range(classify.CURVE_TOP + 1))
    counts = [
        curve.get(cost, 0)
        if cost < classify.CURVE_TOP
        else sum(n for mv, n in curve.items() if mv >= classify.CURVE_TOP)
        for cost in costs
    ]
    labels = [str(cost) for cost in costs[:-1]] + [f"{classify.CURVE_TOP}+"]
    parts.append(
        charts.bars(
            "Other spells by mana value",
            labels,
            counts,
            lambda value: f"{value:.0f}",
            y_label="Number of spells",
            caption="Mana value",
            tips=[
                f"{_plural(count, 'spell')} costing {label}"
                for label, count in zip(labels, counts, strict=True)
            ],
        )
    )
    parts.append(
        charts.number_table(
            ["Mana value", "Spells"],
            [
                [label, str(count)]
                for label, count in zip(labels, counts, strict=True)
            ],
        )
    )
    parts += ["</div>", "</div>"]
    parts.append(
        '<p class="note">"Other spells" are the cards that aren\'t lands, '
        "ramp or card draw: your creatures, removal and the rest. All your "
        f"non-land cards average {profile['avg']:.2f} mana; most Commander "
        "decks average 3 to 3.5.</p>"
    )
    return parts


def _games_section(rows: sim_rows.Rows) -> list[str]:
    """Returns how a game goes, turn by turn, next to the benchmark deck."""
    details = sim_rows.details_of(rows).get("your-deck")
    if not details:
        return []
    yours, typical = details["yours"], details["typical"]
    turns = [str(turn) for turn in range(1, sim_rows.TURNS + 1)]
    spent_yours, spent_typical = (
        yours["spent_by_turn"],
        typical["spent_by_turn"],
    )
    empty_yours, empty_typical = (
        yours["empty_by_turn"],
        typical["empty_by_turn"],
    )
    return [
        "<h2>How your games go</h2>",
        *_verdict("your-deck", rows),
        "<h3>Total mana spent on spells, turn by turn</h3>",
        charts.lines(
            "Total mana spent on spells by each turn",
            turns,
            [("Your deck", spent_yours), ("Benchmark deck", spent_typical)],
            lambda value: f"{value:.1f}",
            y_label="Mana spent so far",
            caption="Turn",
            tick_fmt=lambda value: f"{value:.0f}",
        ),
        '<p class="note">Each point is all the mana you\'ve spent on '
        "spells from turn 1 up to that turn. Higher is better: you got "
        "more done.</p>",
        "<h3>Chance your hand is empty</h3>",
        charts.lines(
            "Chance your hand is empty, by turn",
            turns,
            [("Your deck", empty_yours), ("Benchmark deck", empty_typical)],
            lambda value: f"{value:.0%}",
            y_label="% of games, empty hand",
            caption="Turn",
            top=max(*empty_yours, *empty_typical, 0.1),
        ),
        '<p class="note">Lower is better: an empty hand means nothing '
        "left to cast but what you draw.</p>",
        charts.number_table(
            [
                "Turn",
                "Mana spent: yours",
                "benchmark",
                "Empty hand: yours",
                "benchmark",
            ],
            [
                [
                    turn,
                    f"{spent_yours[index]:.2f}",
                    f"{spent_typical[index]:.2f}",
                    f"{empty_yours[index]:.0%}",
                    f"{empty_typical[index]:.0%}",
                ]
                for index, turn in enumerate(turns)
            ],
        ),
    ]


def _lands_section(rows: sim_rows.Rows) -> list[str]:
    """Returns the land count sweep and how often your mana keeps up."""
    parts = []
    every = sim_rows.details_of(rows)
    details = every.get("land-sweep")
    if details:
        counts = sorted(details["by_lands"])
        results = [details["by_lands"][count] for count in counts]
        labels = [
            f"{count}{' (yours)' if count == details['lands'] else ''}"
            for count in counts
        ]
        mine = counts.index(details["lands"])
        parts += [
            "<h2>Lands</h2>",
            *_verdict("land-sweep", rows),
            f'<p class="note">Your deck played with {counts[0]} to '
            f"{counts[-1]} lands. Each land added or cut swaps with one of "
            f"your {details['cost']}-mana spells, your most common cost.</p>",
            '<div class="charts2"><div>',
            "<h3>Mana spent by turn 8</h3>",
            charts.bars(
                "Mana spent by turn 8, by land count",
                labels,
                [result["spent_t1_t8"] for result in results],
                lambda value: f"{value:.1f}",
                highlight=mine,
                y_label="Mana spent, turns 1-8",
                caption="Lands in the deck",
                tick_fmt=lambda value: f"{value:.0f}",
            ),
            "</div><div>",
            "<h3>Stuck on 2 lands on turn 4</h3>",
            charts.bars(
                "Chance of being stuck on 2 lands on turn 4, by land count",
                labels,
                [result["stuck_t4"] for result in results],
                lambda value: f"{value:.0%}",
                highlight=mine,
                y_label="% of games stuck on 2 lands",
                caption="Lands in the deck",
            ),
            "</div></div>",
            '<p class="note">Too few lands and you get stuck; too many and '
            "you draw lands instead of spells. The best count spends the "
            "most mana.</p>",
            charts.number_table(
                [
                    "Lands",
                    "Mana spent T1-8",
                    "T1-12",
                    "Stuck on 2 lands T4",
                    "Missed land drops T1-6",
                ],
                [
                    [
                        str(count),
                        f"{result['spent_t1_t8']:.2f}",
                        f"{result['spent_t1_t12']:.2f}",
                        f"{result['stuck_t4']:.1%}",
                        f"{result['missed_t1_t6']:.2f}",
                    ]
                    for count, result in zip(counts, results, strict=True)
                ],
            ),
        ]
    landsim = every.get("landsim")
    if landsim:
        on_curve = landsim["on_curve"]
        turns = [str(turn) for turn in range(1, len(on_curve) + 1)]
        if not parts:
            parts.append("<h2>Lands</h2>")
        parts += [
            "<h3>Does your mana keep up with the turn number?</h3>",
            charts.lines(
                "Chance you have at least as much mana as the turn number",
                turns,
                [("Your deck", on_curve)],
                lambda value: f"{value:.0%}",
                y_label="% of games with enough mana",
                caption="Turn",
                top=1.0,
            ),
            f'<p class="note">On turn 4 you have 4 or more mana in '
            f"{on_curve[3]:.0%} of games. This early video's sim counts all "
            "ramp as 2-mana rocks.</p>",
            charts.number_table(
                ["Turn", "Games with enough mana"],
                [
                    [turn, f"{chance:.0%}"]
                    for turn, chance in zip(turns, on_curve, strict=True)
                ],
            ),
        ]
    return parts


def _colors_section(rows: sim_rows.Rows) -> list[str]:
    """Returns whether your lands make your colors well enough."""
    details = sim_rows.details_of(rows).get("colors")
    if not details:
        return []
    colors = details["colors"]
    names = [advice.COLOR_NAMES[color].capitalize() for color in colors]
    by_turn = details["colors_by_turn"]
    turns = sorted(by_turn)
    every = "both" if len(colors) == 2 else f"all {len(colors)}"
    yours, perfect = details["yours"], details["perfect"]
    commander = "Both commanders out" if details["pair"] else "Commander out"
    return [
        "<h2>Your colors</h2>",
        *_verdict("colors", rows),
        '<div class="charts2"><div>',
        "<h3>Lands and cards of each color</h3>",
        charts.grouped_bars(
            "Lands that make each of your colors, and cards that need it",
            names,
            [
                (
                    "Lands that make it",
                    [details["lands_by_color"][color] for color in colors],
                ),
                (
                    "Cards that need it",
                    [details["cards_by_color"][color] for color in colors],
                ),
            ],
            lambda value: f"{value:.0f}",
            y_label="Number of cards",
            caption="A land or card of two colors counts for both",
        ),
        "</div><div>",
        f"<h3>Can you make {every} of your colors?</h3>",
        charts.bars(
            f"Chance you can make {every} of your colors, by turn",
            [f"by turn {turn}" for turn in turns],
            [by_turn[turn] for turn in turns],
            lambda value: f"{value:.0%}",
            y_label=f"% of games with {every} colors",
            caption="Counting lands, mana rocks and land ramp",
        ),
        "</div></div>",
        f'<p class="note">{details["every"]} of your '
        f"{_plural(details['lands'], 'land')} make {every} of your colors. "
        "A color with many cards and few lands is the one to add lands for. "
        "A fetch land counts for every color it can find. Lands that enter "
        "tapped count as untapped here, since what that costs is measured "
        "on its own.</p>",
        charts.number_table(
            ["", "Your lands", "If every land made every color"],
            [
                [
                    "Mana spent by turn 8",
                    f"{yours['spent_t1_t8']:.2f}",
                    f"{perfect['spent_t1_t8']:.2f}",
                ],
                [
                    f"{commander}, average turn",
                    f"{yours['cmdr_turn']:.2f}",
                    f"{perfect['cmdr_turn']:.2f}",
                ],
                [
                    "Cards in hand on turn 5 you can't make the colors for",
                    *(f"{stuck:.2f}" for stuck in details["stuck_t5"]),
                ],
            ],
        ),
    ]


def _commander_section(rows: sim_rows.Rows) -> list[str]:
    """Returns when your commander comes down, colors counted."""
    details = sim_rows.details_of(rows).get("bonus-01")
    if not details:
        return []
    by_turn = details["by_turn"]
    turns = sorted(by_turn)
    return [
        "<h2>Your commander</h2>",
        *_verdict("bonus-01", rows),
        charts.bars(
            "Chance your commander has been cast, by turn",
            [f"by turn {turn}" for turn in turns],
            [by_turn[turn] for turn in turns],
            lambda value: f"{value:.0%}",
            y_label="% of games, commander out",
            caption="Counting the colored mana it needs",
        ),
    ]


def _swaps_section(rows: sim_rows.Rows) -> list[str]:
    """Returns the one-card swaps, best first."""
    details = sim_rows.details_of(rows).get("best-change")
    if not details:
        return []
    swaps = details["swaps"]
    shown = swaps[:SHOWN_SWAPS]
    return [
        "<h2>One-card swaps</h2>",
        *_verdict("best-change", rows),
        f"<h3>The best {len(shown)} of {len(swaps)} swaps tried</h3>",
        charts.swaps(
            "Mana spent by turn 8 after each swap, next to your deck",
            [swap["swap"] for swap in shown],
            [swap["t8"] for swap in shown],
            lambda value: f"{value:+.2f}",
        ),
        '<p class="note">Each bar is the change in mana spent by turn 8 '
        "after swapping one card. Right of the line helps, left hurts. "
        "Gains under about 0.1 mana are within luck.</p>",
        charts.number_table(
            ["Swap", "Mana by turn 8", "Mana by turn 12"],
            [
                [swap["swap"], f"{swap['t8']:+.2f}", f"{swap['t12']:+.2f}"]
                for swap in swaps
            ],
        ),
    ]


def _ramp_draw_section(
    rows: sim_rows.Rows,
    entries: list[classify.Entry],
    profile: classify.Profile | None,
) -> list[str]:
    """Returns what your ramp, card draw and tapped lands are worth."""
    parts = []
    every = sim_rows.details_of(rows)
    if "ramp" in every:
        parts += ["<h3>Ramp</h3>", *_verdict("ramp", rows)]
        if _missed(profile):
            parts.append(
                '<p class="note">Your commander does things the sims don\'t '
                'play (see <a href="#checks">Card checks</a>), so this may '
                "be off too.</p>"
            )
    draw = every.get("card-draw")
    if draw:
        turns = [str(turn) for turn in range(1, sim_rows.TURNS + 1)]
        with_draw = draw["with_draw"]["empty_by_turn"]
        no_draw = draw["no_draw"]["empty_by_turn"]
        parts += [
            "<h3>Card draw</h3>",
            *_verdict("card-draw", rows),
            *_pricey_draw(entries),
            '<p class="note">This chart comes from the card draw video\'s '
            "sim, which counts a little differently from the charts above: "
            "compare its two lines with each other.</p>",
            charts.lines(
                "Chance your hand is empty, with and without your card draw",
                turns,
                [
                    (f"With your {draw['draw']} draw", with_draw),
                    ("With none", no_draw),
                ],
                lambda value: f"{value:.0%}",
                y_label="% of games, empty hand",
                caption="Turn",
                top=max(*with_draw, *no_draw, 0.1),
            ),
            charts.number_table(
                ["Turn", "Empty hand: with your draw", "with none"],
                [
                    [turn, f"{drawing:.0%}", f"{none:.0%}"]
                    for turn, drawing, none in zip(
                        turns, with_draw, no_draw, strict=True
                    )
                ],
            ),
        ]
    if "tapped" in every:
        parts += ["<h3>Tapped lands</h3>", *_verdict("tapped", rows)]
    fetch = every.get("bonus-04")
    if fetch:
        parts += [
            "<h3>Fetch lands</h3>",
            "<p>Your "
            f"{_plural(fetch['fetches'], 'land')} that fetch another land "
            "take a land out of your library, so you draw a little more "
            f"often into spells: {fetch['with_fetches']:.2f} spells drawn in "
            f"your first 8 turns, next to {fetch['no_fetches']:.2f} without "
            "them. "
            "That's tiny; play them for their colors, not the thinning.</p>",
        ]
    return ["<h2>Ramp and card draw</h2>", *parts] if parts else []


def _hands_section(rows: sim_rows.Rows) -> list[str]:
    """Returns the opening hands to keep or mulligan, as a table."""
    every = sim_rows.details_of(rows)
    hands = [
        (advice.hand_name(folder, every), every[folder], rows[folder]["margin"])
        for folder in HAND_SIMS
        if folder in every
    ]
    if not hands:
        return []
    table = [
        "<table><tr><th>Opening hand</th><th>Keep or mulligan?</th>"
        "<th>Mana by turn 8 if you keep</th>"
        "<th>after a mulligan</th></tr>"
    ]
    for number, (name, hand, margin) in enumerate(hands, start=1):
        call = advice.keep_or_mulligan(hand, margin)
        word = "Too close to call" if call == "Either" else call
        table.append(
            f"<tr><td>{number}. {html.escape(name)}"
            "</td>"
            f"<td><strong>{word}</strong></td>"
            f'<td class="num">{hand["keep"]:.1f}</td>'
            f'<td class="num">{hand["mulligan"]:.1f}</td></tr>'
        )
    table.append("</table>")
    return [
        "<h2>Opening hands: keep or mulligan?</h2>",
        "<p>Some starting hands look risky. For each, your deck played it "
        "out both ways: keeping it, and taking a mulligan (a new 7, then "
        "a card to the bottom). Keep the hand when keeping spends more "
        "mana by turn 8.</p>",
        *table,
        charts.grouped_bars(
            "Mana spent by turn 8: keep or mulligan each hand",
            [f"Hand {number}" for number in range(1, len(hands) + 1)],
            [
                ("Keep", [hand["keep"] for _, hand, _ in hands]),
                ("Mulligan", [hand["mulligan"] for _, hand, _ in hands]),
            ],
            lambda value: f"{value:.1f}",
            tick_fmt=lambda value: f"{value:.0f}",
            y_label="Mana spent, turns 1-8",
            caption="  ".join(
                f"Hand {number}: {name}"
                for number, (name, _, _) in enumerate(hands, start=1)
            )
            if len(hands) <= 2
            else "Hands in the order of the table above",
        ),
        '<p class="note">Your first mulligan is free (you still keep 7 '
        "cards), which is why many shaky hands are worth sending back.</p>",
    ]


def _glossary() -> list[str]:
    """Returns the glossary of every term the page uses."""
    parts = ['<h2 id="glossary">Glossary</h2>', '<dl class="glossary">']
    for term, meaning in GLOSSARY:
        parts.append(
            f"<dt>{html.escape(term)}</dt><dd>{html.escape(meaning)}</dd>"
        )
    parts.append("</dl>")
    return parts


def _says(sign: health.Sign, value: float, pair: bool) -> str:
    """Says your deck's number for a vital sign as a sentence.

    Args:
        sign: The vital sign.
        value: Your deck's number.
        pair: Whether the deck has two commanders; their turn is then the
            turn both are out.
    """
    says = sign.says
    if pair and sign.key == "cmdr_turn":
        says = "Both your commanders are out by {}, on average."
    return says.format(health.show(sign, value))
