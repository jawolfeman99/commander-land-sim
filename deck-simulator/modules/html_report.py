"""Writes analyze.py's report as one web page, to open in any browser.

The page is written for someone new to Commander. It opens with the answer
(modules/front_page.py): how the deck is, why, and the one thing to do next.
Everything behind that is folded up under "The details": what's in the deck,
each question the sims answer with a chart and a verdict in plain words, what
the sims can't judge, and a glossary. It links to the rest of the folder: the
decklist and every sim's numbers (modules/result_pages.py). It's a single file
with no scripts and nothing fetched from the web, so it opens offline and can
be sent to a friend; the charts (modules/charts.py) are drawn into it.

A question's own part of the page is drawn in its file (questions/). This
module puts the parts together, with a section for every question that has a
heading.

Typical use:

    page = html_report.build(found)
"""

import html
from typing import Any

from modules import (
    advice,
    card_changes,
    charts,
    classify,
    deck_colors,
    deck_results,
    deckfile,
    draw_needs,
    front_page,
    hands,
    legality,
    page_shell,
    partners,
    question,
    questions,
    result_pages,
    rule_check,
    sim_rows,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import plan, trade_offs, your_deck

# The page's own order for "Findings by topic". A new question's finding comes
# after these, in the order the sims run.
FINDINGS = [
    "land-sweep",
    "colors",
    "best-change",
    "curve-shape",
    "ramp",
    "card-draw",
    "bonus-01",
    "tapped",
]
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
        "standard build of {} lands, {} ramp, {} card draw and {} other "
        "spells on a middle-of-the-road curve, with your commander (its "
        "cost and ability). It isn't the best deck, or an average of real "
        "decks: it's there so your numbers have something to be measured "
        "against. Beating it means your build gets more done early.".format(
            *whole_deck.card_counts(whole_deck.TYPICAL)
        ),
    ),
    (
        "Margin of error (\u00b1)",
        "The games are random, so every number wobbles a little. "
        "1.36 \u00b1 0.36 means the real number is very likely (95%) "
        "between 1.00 and 1.72. When a difference is smaller than its "
        "margin, the report calls it too close to call.",
    ),
]


def build(found: deck_results.DeckResults) -> str:
    """Builds the report page.

    Args:
        found: The check to report.

    Returns:
        The whole page as HTML.
    """
    commander = " and ".join(found.profile.get("commander_names", []))
    parts = [
        f"<h1>Deck check{': ' + html.escape(commander) if commander else ''}"
        "</h1>",
        f'<p class="sub">{html.escape(found.source)}</p>',
        *_checked_line(found.checked),
        result_pages.files_bar(
            result_pages.REPORT, found.listing.url, found.rows is not None
        ),
        *_deck_line(found),
        *_problem_boxes(found.checked),
        *(front_page.sections(found) or _not_played(found)),
        *_details(found),
    ]
    return page_shell.page(
        f"Deck check: {commander or found.short_name}", parts
    )


def _checked_line(checked: rule_check.RuleCheck) -> list[str]:
    """Says when the deck was checked, and whether it was legal then."""
    return [
        f'<p class="sub">Checked {rule_check.time_words(checked.when)}: '
        f"<strong>{rule_check.verdict(checked)}</strong> "
        f"{html.escape(rule_check.basis(checked))}</p>"
    ]


def _problem_boxes(checked: rule_check.RuleCheck) -> list[str]:
    """Returns the boxes at the top: an illegal deck, and a list to check."""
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


def _spells_line(found: deck_results.DeckResults) -> list[str]:
    """Says how many cards aren't lands, and what they cost on average."""
    profile = found.profile
    spells = profile["cards"] - profile["lands"]
    if spells <= 0:
        return []
    text = (
        f"Your {wording.plural(spells, 'spell')} (every card that isn't a "
        f"land) cost <strong>{profile['avg']:.1f} mana</strong> on average."
    )
    whole = your_deck.QUESTION.details_in(found.by_folder)
    if whole:
        benchmark = whole["typical_deck"]
        text += (
            f' The <a href="#benchmark">benchmark deck</a>\'s '
            f"{deckfile.SIM_LIBRARY - benchmark['lands']} cost "
            f"{benchmark['avg']:.1f}."
        )
    return [f'<p class="sub">{text}</p>']


def _deck_line(found: deck_results.DeckResults) -> list[str]:
    """Returns one line on what the deck is made of, commander included."""
    profile, checked = found.profile, found.checked
    colors = wording.join_words(
        [deck_colors.COLOR_NAMES[color] for color in profile.get("colors", "")]
    )
    leaders = len(profile.get("commander_names", []))
    kinds = [
        wording.plural(profile["lands"], "land"),
        f"{profile['ramp']} ramp",
        f"{profile['draw']} card draw",
        wording.plural(classify.other_spells(profile), "other spell"),
    ]
    if "fitted_from" in profile:
        # Scaled for the sims: the kinds add up to their 99, not to the list.
        makeup = (
            f"{checked.size} cards, your commander included. The sims play "
            f"{profile['cards']} in the same mix: {wording.join_words(kinds)}"
        )
    else:
        if leaders:
            one = leaders == 1
            kinds.insert(0, "your commander" if one else "your 2 commanders")
        if checked.not_found:
            kinds.append(f"{checked.not_found} not found")
        makeup = f"{checked.size} cards: {wording.join_words(kinds)}"
    return [
        f'<p class="sub">{makeup}'
        f"{'. Colors: ' + colors if colors else ''}. "
        f"Commander{'s' if classify.is_pair(profile) else ''} "
        f"{classify.cost_words(profile)}.</p>",
        *_spells_line(found),
        *(
            [f'<p class="sub">{html.escape(pairs)}</p>']
            if (pairs := partners.words(len(profile.get("partners", []))))
            else []
        ),
    ]


def _not_played(found: deck_results.DeckResults) -> list[str]:
    """Says what the page has instead, for a deck that wasn't played whole."""
    if any(row["details"] for row in found.by_folder.values()):
        text = (
            "Your whole deck wasn't played, so there's no overall answer: "
            "just what each sim you picked found."
        )
    else:
        why = your_deck.QUESTION.cannot_run(found.profile) if found.rows else ""
        text = (
            f"No sims were played for this deck{f' ({why})' if why else ''}, "
            "so there are no charts: just what's in it, and how each card was "
            "sorted."
        )
    return [f'<div class="intro"><p>{text}</p></div>']


def _limits_section() -> list[str]:
    """Returns the part on what these sims can't judge."""
    parts = [
        "<p>The sims play every card by its cost and kind (a "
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
        "</p>"
    ]
    return [page_shell.topic("What this report can\u2019t tell you", parts)]


def _nothing_to_change(rows: sim_rows.Rows) -> str:
    """Says that no topic has a change to make, and what else to look at.

    It never says a deck keeps up when its health check, or its games next to
    the benchmark deck's, say that it doesn't.
    """
    if any(seen.off for seen in your_deck.vital_signs(rows).values()):
        return (
            "Nothing here stands out on its own: what's worth a look is in "
            '<a href="#health">your deck\u2019s health</a>.'
        )
    whole = your_deck.QUESTION.verdict_in(rows)
    if whole and whole["status"] == advice.LOOK:
        title = whole["title"]
        return (
            "Nothing stands out to change, though "
            f'<a href="#{your_deck.QUESTION.anchor}">'
            f"{html.escape(wording.uncapitalized(title))}</a>."
        )
    return (
        "Nothing stands out to change: your deck sets up about as well as "
        "the benchmark deck or better."
    )


def _findings(rows: sim_rows.Rows) -> list[str]:
    """Returns the "Findings by topic" checklist.

    Things to change come first, one line each, linked to the section that
    explains them; what looks good, or is too close to call, is one line
    of linked topics each.
    """
    found = [
        (asked, finding)
        for asked in questions.in_order(
            FINDINGS,
            (each for each in questions.QUESTIONS.values() if each.about),
        )
        if (finding := asked.verdict_in(rows)) is not None
    ]
    if not found:
        return []
    act = [
        item for item in found if item[1]["status"] in (advice.TRY, advice.LOOK)
    ]
    act.sort(key=lambda item: advice.STATUS_ORDER.index(item[1]["status"]))
    parts = [
        '<p class="note">What each sim found, in one line. Each links to '
        "its section, which explains it with a chart.</p>",
    ]
    for asked, finding in act:
        parts.append(
            page_shell.box(
                f"item {finding['status']}",
                " ".join(advice.STATUS_LABELS[finding["status"]]),
                finding["title"],
                f'<a class="more" href="#{asked.anchor}">'
                f"{html.escape(asked.heading)} \u2193</a>",
            )
        )
    if not act:
        parts.append(f"<p>{_nothing_to_change(rows)}</p>")
    for status in (advice.GOOD, advice.CLOSE):
        topics = [
            f'<a href="#{asked.anchor}">{html.escape(asked.about)}</a>'
            for asked, finding in found
            if finding["status"] == status
        ]
        if topics:
            badge = " ".join(advice.STATUS_LABELS[status])
            parts.append(
                page_shell.box(f"item {status}", badge, "", ", ".join(topics))
            )
    return [page_shell.topic("Findings by topic", parts)]


def _note_items(cards: dict[str, list[str]]) -> list[str]:
    """Returns a list line for each note, with the cards it's about."""
    return [
        f"<li><strong>{html.escape(wording.join_names(names))}</strong>: "
        f"{html.escape(why)}</li>"
        for why, names in cards.items()
    ]


def _card_checks(found: deck_results.DeckResults) -> list[str]:
    """Returns the rules, the bracket and what the sims can't play."""
    checked = found.checked
    parts = []
    if found.legal:
        if not checked.problems:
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
        parts += _legality(found.legal)
    odd = classify.not_modeled(found.entries, too_cheap=False)
    pricier = classify.not_modeled(found.entries, too_cheap=True)
    abilities = found.profile.get("commander_ability_notes", [])
    if abilities:
        # Each note says whether the sims count what it's about.
        parts += [
            "<h3>Your commander in the sims</h3><ul>",
            *(f"<li>{html.escape(note)}</li>" for note in abilities),
            "</ul>",
        ]
    if odd:
        parts += [
            "<h3>What the sims can't see</h3>",
            '<p class="note">The sims only know lands, ramp, card draw and '
            "other spells. These cards do more than that, so a deck with "
            "many of them plays better than its numbers here.</p><ul>",
            *_note_items(odd),
            "</ul>",
        ]
    if pricier:
        parts += [
            "<h3>What the sims make better than it is</h3>",
            '<p class="note">The sims have one price for each kind of ramp '
            "and card draw, and your lands and ramp make mana from the start. "
            "These cards cost more than that or need something first, so a "
            "deck with many of them is slower than its numbers here.</p><ul>",
            *_note_items(pricier),
            "</ul>",
        ]
    if guesses := draw_needs.guesses(found.entries):
        parts += [
            "<h3>What the sims can only guess</h3>",
            f'<p class="note">{draw_needs.GUESS}.</p><ul>',
            *_note_items(guesses),
            "</ul>",
        ]
    return [page_shell.topic("Card checks", parts, "checks")] if parts else []


def _legality(legal: legality.Result) -> list[str]:
    """Returns Game Changers and the bracket in words."""
    parts = []
    changers = legal["game_changers"]
    bracket = legal["bracket"]
    text = (
        f"{wording.join_names(changers)}. With "
        f"{wording.plural(len(changers), 'Game Changer')}"
        f", the lowest bracket this deck fits is {bracket}."
        if changers
        else "No Game Changers, so card choice alone doesn't push it above "
        "bracket 1-2 (how fast it wins still matters)."
    )
    # Two Game Changers alone would fit Bracket 3, but not if one is Mox Amber.
    if legal["fast_mana"] and legal["reasons"]:
        text += f" {legal['reasons'][0]}"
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


def _question_sections(found: deck_results.DeckResults) -> dict[str, str]:
    """Returns every question's own section, by the heading they share."""
    rows = found.by_folder
    under: dict[str, list[str]] = {}
    for asked in questions.QUESTIONS.values():
        if asked.heading and asked.details_in(rows) is not None:
            under.setdefault(asked.heading, []).extend(
                _question_section(asked, found)
            )
    return {
        heading: page_shell.topic(heading, parts)
        for heading, parts in under.items()
    }


def _details(found: deck_results.DeckResults) -> list[str]:
    """Returns "The details": every other part of the page, folded up.

    They're in groups by what you'd look for. A new question's heading comes
    in the last one.
    """
    rows = found.by_folder
    under = _question_sections(found)

    def of(*headings: str) -> list[str]:
        """Takes the questions' sections with these headings."""
        return [under.pop(each) for each in headings if each in under]

    groups = [
        ("What's in your deck", [*_deck_section(found), *_card_checks(found)]),
        ("Your mana", of("Lands", "Your colors", "Ramp and card draw")),
        (
            "How it plays",
            [
                *of("How your games go", "Your commander"),
                *your_deck.budget_section(found),
                *hands.section(questions.QUESTIONS.values(), rows),
            ],
        ),
        (
            "Other changes the sims tried",
            [
                *_findings(rows),
                *trade_offs.section(found),
                *of("One-card swaps", "Your curve", *under),
            ],
        ),
        (
            "About this report",
            [
                *(_limits_section() if rows else []),
                *your_deck.benchmark_section(found),
                *_glossary(),
            ],
        ),
    ]
    parts = ["<h2>The details</h2>"]
    if plan.QUESTION.details_in(rows):
        parts.append(
            '<p class="note">Every test behind the answer above; open the '
            "ones you want. Each looks at one thing alone, so one may point "
            'another way. <a href="#plan">What to do next</a> weighs your '
            "vital signs together, so go by that first.</p>"
        )
    for name, sections in groups:
        if sections:
            parts += [f'<p class="group">{html.escape(name)}</p>', *sections]
    return parts


def _question_section(
    asked: question.Question[Any], found: deck_results.DeckResults
) -> list[str]:
    """Returns one question's part of the page: its verdict, then its section.

    Args:
        asked: The question, which the deck has an answer to.
        found: The check.
    """
    rows = found.by_folder
    parts = [f"<h3>{html.escape(asked.title)}</h3>"] if asked.title else []
    finding = asked.verdict_in(rows)
    if finding:
        parts.append(page_shell.finding(finding, asked.anchor))
        if key := asked.key_number_in(rows):
            sure = html.escape(key.how_sure())
            parts.append(f'<p class="sure">{sure}</p>')
    if asked.section:
        parts += asked.section(asked.details_in(rows), found)
    if counts := asked.counts_in(rows):
        parts.append(f'<p class="note">{html.escape(counts)}</p>')
    return parts


def _deck_section(found: deck_results.DeckResults) -> list[str]:
    """Returns what the deck is made of: card kinds and its mana curve."""
    profile = found.profile
    whole = your_deck.QUESTION.details_in(found.by_folder)
    kinds = ["Lands", "Ramp", "Card draw", "Other spells"]
    yours = [
        profile["lands"],
        profile["ramp"],
        profile["draw"],
        classify.other_spells(profile),
    ]
    parts = ['<div class="charts2">', "<div>"]
    parts.append("<h3>What it's made of</h3>")
    if whole:
        typical_counts = whole_deck.card_counts(whole["typical_deck"])
        parts.append(
            charts.grouped_bars(
                "Cards of each kind: your deck and the benchmark deck",
                kinds,
                [("Your deck", yours), ("Benchmark deck", typical_counts)],
                charts.WHOLE,
                y_label="Number of cards",
                caption="Kind of card",
            )
        )
        parts.append(
            charts.number_table(
                sim_tables.Table(
                    ["Kind", "Your deck", "Benchmark deck"],
                    [
                        [kind, str(mine), str(theirs)]
                        for kind, mine, theirs in zip(
                            kinds, yours, typical_counts, strict=True
                        )
                    ],
                )
            )
        )
    else:
        parts.append(
            charts.bars(
                "Cards of each kind",
                kinds,
                yours,
                charts.WHOLE,
                y_label="Number of cards",
                caption="Kind of card",
            )
        )
    parts += ["</div>", "<div>", "<h3>Its other spells by cost</h3>"]
    curve = profile["curve"]
    costs = range(classify.CURVE_BOTTOM, classify.CURVE_TOP + 1)
    counts = [curve.get(cost, 0) for cost in costs]
    labels = [card_changes.cost_words(cost) for cost in costs]
    parts.append(
        charts.bars(
            "Other spells by mana value",
            labels,
            counts,
            charts.WHOLE,
            y_label="Number of spells",
            caption="Mana value",
            tips=[
                f"{wording.plural(count, 'spell')} costing {label}"
                for label, count in zip(labels, counts, strict=True)
            ],
        )
    )
    parts.append(
        charts.number_table(
            sim_tables.Table(
                ["Mana value", "Spells"],
                [
                    [label, str(count)]
                    for label, count in zip(labels, counts, strict=True)
                ],
            )
        )
    )
    parts += ["</div>", "</div>"]
    parts.append(
        '<p class="note">"Other spells" are the cards that aren\'t lands, '
        "ramp or card draw: your creatures, removal and the rest. All your "
        f"non-land cards average {profile['avg']:.2f} mana; most Commander "
        "decks average 3 to 3.5.</p>"
    )
    return [page_shell.topic("Your deck", parts)]


def _glossary() -> list[str]:
    """Returns the glossary of every term the page uses."""
    parts = ['<dl class="glossary">']
    for term, meaning in GLOSSARY:
        parts.append(
            f"<dt>{html.escape(term)}</dt><dd>{html.escape(meaning)}</dd>"
        )
    parts.append("</dl>")
    return [page_shell.topic("Glossary", parts, "glossary")]
