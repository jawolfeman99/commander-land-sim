"""Writes analyze.py's report as one web page, to open in any browser.

The page is written for someone new to Commander: what the deck is made of,
how its games go next to the benchmark deck, a short "What to try" list, each
question the sims answer with a chart and a verdict in plain words, a
glossary, and every card's kind. The sims' exact answers and the whole text
report are there too, folded away. It's a single file with no scripts and
nothing fetched from the web, so it opens offline and can be sent to a
friend; the charts (modules/charts.py) are drawn into it.

Typical use:

    page = html_report.build(
        "mydeck", "mydeck.txt", log.lines, rows, entries, profile, legal
    )
"""

import html
from collections.abc import Iterable
from typing import Any

from modules import advice, charts, classify

STYLE = """
/* Always dark (night mode), whatever the computer's setting. */
:root { color-scheme: dark; --bg: #191919; --text: #efefef;
  --text-2: #9c9c9c; --line: #383838; --soft: #232323;
  --series-1: #338ced; --series-2: #e76624; --muted: #4c5157;
  --good: #0aac23; --look: #fbb315; --try: #338ced; --close: #8a8a8a; }
html { background: var(--bg); }
a { color: var(--series-1); }
body { background: var(--bg); color: var(--text);
  font: 16px/1.55 system-ui, sans-serif; margin: 0 auto;
  max-width: 60rem; padding: 1.5rem; }
h1 { font-size: 1.8rem; margin: 0.5rem 0 0.2rem; }
h2 { font-size: 1.35rem; margin: 2.6rem 0 0.4rem;
  border-bottom: 1px solid var(--line); padding-bottom: 0.3rem; }
h3 { font-size: 1.05rem; margin: 1.6rem 0 0.3rem; }
p { margin: 0.4rem 0 0.8rem; }
.sub, .note, .sure { color: var(--text-2); }
.sub { margin-top: 0; overflow-wrap: anywhere; }
.note, .sure { font-size: 0.9rem; }
.intro { background: var(--soft); border-radius: 8px; margin: 1rem 0;
  padding: 0.8rem 1rem; }
.intro ul { margin: 0.3rem 0 0.6rem; padding-left: 1.3rem; }
.intro li { margin: 0.3rem 0; }
.tiles { display: grid; gap: 0.8rem;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); }
.tile { border: 1px solid var(--line); border-radius: 8px;
  padding: 0.7rem 0.9rem; }
.tile .big { font-size: 1.9rem; font-weight: 650;
  font-variant-numeric: tabular-nums; }
.tile .what { font-weight: 600; }
.tile .vs { color: var(--text-2); font-size: 0.9rem; }
.finding { border-left: 4px solid var(--close); border-radius: 4px;
  background: var(--soft); margin: 0.6rem 0; padding: 0.55rem 0.9rem; }
.finding.try { border-color: var(--try); }
.finding.look { border-color: var(--look); }
.finding.good { border-color: var(--good); }
.finding p { margin: 0.2rem 0 0; }
.finding.item { margin: 0.4rem 0; padding: 0.4rem 0.9rem; }
.finding .more { margin-left: 0.6rem; white-space: nowrap; }
.finding[id] { scroll-margin-top: 1rem; }
.badge { font-size: 0.8rem; font-weight: 700; letter-spacing: 0.02em;
  margin-right: 0.5rem; text-transform: uppercase; }
.try .badge { color: var(--try); }
.look .badge { color: var(--look); }
.good .badge { color: var(--good); }
.close .badge { color: var(--close); }
.title { font-weight: 650; }
svg.chart { display: block; height: auto; margin: 0.6rem 0 0.2rem;
  max-width: 100%; width: 100%; }
svg.chart text { fill: var(--text-2); font: 12px system-ui, sans-serif; }
svg.chart .value { fill: var(--text); }
svg.chart .strong { font-weight: 700; }
svg.chart .legend { fill: var(--text); font-size: 13px; }
svg.chart .caption { font-size: 12.5px; }
svg.chart .grid { stroke: var(--line); stroke-width: 1; }
svg.chart .axis { stroke: var(--text-2); stroke-width: 1; }
svg.chart .s1 { fill: var(--series-1); }
svg.chart .s2 { fill: var(--series-2); }
svg.chart .muted { fill: var(--muted); }
svg.chart .line { fill: none; stroke-width: 2; }
svg.chart .line.s1 { stroke: var(--series-1); }
svg.chart .line.s2 { stroke: var(--series-2); }
svg.chart .dot { stroke: var(--bg); stroke-width: 2; }
.charts2 { display: grid; gap: 1rem;
  grid-template-columns: repeat(auto-fit, minmax(22rem, 1fr)); }
.charts2 h3 { margin-top: 0.8rem; }
table { border-collapse: collapse; width: 100%; }
th, td { border-bottom: 1px solid var(--line); padding: 0.4rem 0.6rem;
  text-align: left; vertical-align: top; }
th { background: var(--soft); }
td.num { font-variant-numeric: tabular-nums; white-space: nowrap; }
details { margin: 0.8rem 0; }
details.numbers { font-size: 0.9rem; margin-top: 0; }
summary { cursor: pointer; font-weight: 600; }
details.numbers summary { color: var(--text-2); font-weight: 500; }
dl.glossary dt { font-weight: 650; margin-top: 0.6rem; }
dl.glossary dd { margin: 0 0 0 1.2rem; }
pre { background: var(--soft); border-radius: 6px; overflow-x: auto;
  padding: 1rem; white-space: pre-wrap; }
"""

# The sims whose verdicts go in "What to try", in report order.
ADVICE_SIMS = [
    "land-sweep",
    "best-change",
    "your-deck",
    "ramp",
    "card-draw",
    "bonus-01",
    "tapped",
]
# Each verdict's topic in the "What to try" list, and the section that
# explains it.
TOPICS = {
    "your-deck": ("how much your deck gets done", "How your games go"),
    "land-sweep": ("land count", "Lands"),
    "best-change": ("one-card swaps", "One-card swaps"),
    "ramp": ("ramp", "Ramp and card draw"),
    "card-draw": ("card draw", "Ramp and card draw"),
    "bonus-01": ("commander timing", "Your commander"),
    "tapped": ("tapped lands", "Ramp and card draw"),
}
HAND_SIMS = [
    "two-land-hand",
    "slow-hand",
    "solring",
    "five-lands",
    "missing-color",
]
# The swaps chart shows this many, best first.
SHOWN_SWAPS = 8
# Turns on the turn-by-turn charts.
TURNS = 12
# Mana values on the curve chart; the last bar holds this and more.
CURVE_TOP = 8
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
    lines: Iterable[str],
    rows: list[dict[str, Any]] | None,
    entries: list[classify.Entry],
    profile: classify.Profile | None = None,
    legality: dict[str, Any] | None = None,
) -> str:
    """Builds the report page.

    Args:
        name: The deck's short name (its output folder), for the title.
        source: The decklist file or link, for the heading.
        lines: The text report, line by line (what report.txt holds).
        rows: The sims' rows from run_sims.run_all, or None if the sims
            were skipped.
        entries: Every card's sorting (classify.build).
        profile: The deck's counts (classify.profile), for the deck
            summary and charts.
        legality: legality.check's result, for banned cards and the
            bracket, or None.

    Returns:
        The whole page as HTML.
    """
    by_folder = {str(row["folder"]): row for row in rows or []}
    commander = " and ".join((profile or {}).get("commander_names") or [])
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Deck check: {html.escape(commander or name)}</title>",
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>Deck check{': ' + html.escape(commander) if commander else ''}"
        "</h1>",
        f'<p class="sub">{html.escape(source)}</p>',
    ]
    if profile:
        parts += _deck_line(profile)
    parts += _intro(by_folder)
    if by_folder:
        parts += _benchmark_box(by_folder)
        parts += _tiles(by_folder)
        parts += _what_to_try(by_folder)
    parts += _card_checks(entries, profile, legality)
    if profile:
        parts += _deck_section(profile, by_folder)
    if by_folder:
        parts += _games_section(by_folder)
        parts += _lands_section(by_folder)
        parts += _commander_section(by_folder)
        parts += _swaps_section(by_folder)
        parts += _ramp_draw_section(by_folder)
        parts += _hands_section(by_folder)
        parts += _every_sim(rows or [])
    parts += _glossary()
    parts += [
        *_cards_table(entries),
        "<details><summary>The whole text report</summary>",
        f"<pre>{html.escape(chr(10).join(lines))}</pre>",
        "</details>",
        "</body>",
        "</html>",
        "",
    ]
    return "\n".join(parts)


def _plural(count: int, word: str) -> str:
    """Returns "1 land" or "36 lands"."""
    return f"{count} {word}{'' if count == 1 else 's'}"


def _deck_line(profile: classify.Profile) -> list[str]:
    """Returns one line on what the deck is made of."""
    other = profile["cards"] - profile["lands"] - profile["ramp"]
    other -= profile["draw"]
    names = [advice.COLOR_NAMES[color] for color in profile.get("colors", "")]
    colors = (
        ", ".join(names[:-1]) + " and " + names[-1]
        if len(names) > 1
        else "".join(names)
    )
    return [
        f'<p class="sub">{profile["cards"]} cards: '
        f"{_plural(profile['lands'], 'land')}, {profile['ramp']} ramp, "
        f"{profile['draw']} card draw, {_plural(other, 'other spell')}"
        f"{'. Colors: ' + colors if colors else ''}. "
        f"Commander costs {profile['commander']}.</p>"
    ]


def _intro(rows: advice.Rows) -> list[str]:
    """Returns the "How to read this report" box."""
    games = next(
        (row["games"] for row in rows.values() if row.get("games")), None
    )
    played = f"{games:,} times" if isinstance(games, int) else "many times"
    return [
        '<div class="intro"><p><strong>How to read this report.</strong> '
        f"Each question below was answered by playing your deck {played} "
        "on its own, with no opponents (a goldfish game), shuffled fresh "
        "each time. The numbers are averages over those games. The main "
        "measure is <em>mana spent by turn 8</em>: how much mana you used "
        "casting spells in your first 8 turns. More means your deck got "
        "more done. Words you might not know are in the "
        '<a href="#glossary">glossary</a> at the end.</p></div>'
    ]


def _benchmark_box(rows: advice.Rows) -> list[str]:
    """Returns the box that says what the benchmark deck is and why."""
    details = rows.get("your-deck", {}).get("details")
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


def _tile(what: str, big: str, versus: str) -> str:
    """Returns one headline number."""
    return (
        f'<div class="tile"><div class="what">{html.escape(what)}</div>'
        f'<div class="big">{html.escape(big)}</div>'
        f'<div class="vs">{html.escape(versus)}</div></div>'
    )


def _tiles(rows: advice.Rows) -> list[str]:
    """Returns the "At a glance" numbers: yours next to the benchmark deck."""
    details = rows.get("your-deck", {}).get("details")
    if not details:
        return []
    yours, typical = details["yours"], details["typical"]
    return [
        "<h2>At a glance</h2>",
        '<div class="tiles">',
        _tile(
            "Commander comes down",
            f"turn {yours['cmdr_turn']:.1f}",
            f"benchmark: turn {typical['cmdr_turn']:.1f}",
        ),
        _tile(
            "Mana spent by turn 8",
            f"{yours['spent_t1_t8']:.1f}",
            f"benchmark: {typical['spent_t1_t8']:.1f}",
        ),
        _tile(
            "Stuck on 2 lands on turn 4",
            f"{yours['stuck_t4']:.0%}",
            f"of games; benchmark: {typical['stuck_t4']:.0%}",
        ),
        _tile(
            "Empty hand by turn 8",
            f"{yours['empty_t8']:.0%}",
            f"of games; benchmark: {typical['empty_t8']:.0%}",
        ),
        "</div>",
        '<p class="note">Averages over every game played. '
        '"Benchmark" is the <a href="#benchmark">benchmark deck</a> '
        "explained above.</p>",
    ]


def _finding(finding: advice.Finding, anchor: str = "") -> str:
    """Returns one verdict: its status (icon and word), title and text.

    Args:
        finding: The verdict.
        anchor: The box's id, for the "What to try" list to link to.
    """
    icon, word = advice.STATUS_LABELS[finding["status"]]
    id_ = f' id="{anchor}"' if anchor else ""
    return (
        f'<div class="finding {finding["status"]}"{id_}>'
        f'<span class="badge">{icon} {word}</span>'
        f'<span class="title">{html.escape(finding["title"])}</span>'
        f"<p>{html.escape(finding['text'])}</p></div>"
    )


def _anchor(folder: str) -> str:
    """Returns the id of a sim's verdict box in its section."""
    return f"verdict-{folder}"


def _what_to_try(rows: advice.Rows) -> list[str]:
    """Returns the "What to try" checklist.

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
        "<h2>What to try</h2>",
        '<p class="note">The short list. Each links to its section, which '
        "explains it with a chart. Change one thing at a time and check the "
        "deck again.</p>",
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


def _card_checks(
    entries: list[classify.Entry],
    profile: classify.Profile | None,
    legality: dict[str, Any] | None,
) -> list[str]:
    """Returns banned cards, the bracket and what the sims can't play."""
    parts = []
    if legality:
        parts += _legality(legality)
    odd: dict[str, list[str]] = {}
    for entry in entries:
        if entry.get("not_modeled"):
            odd.setdefault(entry["not_modeled"], []).append(entry["name"])
    notes = list((profile or {}).get("commander_ability_notes") or [])
    if odd or notes:
        parts.append("<h3>What the sims can't see</h3>")
        parts.append(
            '<p class="note">The sims only know lands, ramp, card draw and '
            "other spells. These cards do more than that, so a deck with "
            "many of them plays better than its numbers here.</p><ul>"
        )
        parts += [
            f"<li><strong>{html.escape(', '.join(names))}</strong>: "
            f"{html.escape(why)}</li>"
            for why, names in odd.items()
        ]
        parts += [
            f"<li>Your commander: {html.escape(note)}</li>" for note in notes
        ]
        parts.append("</ul>")
    return ["<h2>Card checks</h2>", *parts] if parts else []


def _legality(legal: dict[str, Any]) -> list[str]:
    """Returns banned cards, Game Changers and the bracket in words."""
    parts = []
    banned = legal.get("banned", []) + legal.get("banned_companion", [])
    if banned:
        parts.append(
            _finding(
                {
                    "status": advice.LOOK,
                    "title": "Banned in Commander",
                    "text": ", ".join(banned) + ". Take these out to play "
                    "the deck in Commander games.",
                }
            )
        )
    changers = legal.get("game_changers", [])
    bracket = legal.get("bracket")
    text = (
        f"{', '.join(changers)}. With {_plural(len(changers), 'Game Changer')}"
        f", the lowest bracket this deck fits is {bracket}."
        if changers
        else "No Game Changers, so card choice alone doesn't push it above "
        "bracket 1-2 (how fast it wins still matters)."
    )
    parts.append(
        _finding(
            {
                "status": advice.GOOD,
                "title": "Game Changers and bracket",
                "text": text,
            }
        )
    )
    return parts


def _verdict(folder: str, rows: advice.Rows) -> list[str]:
    """Returns one sim's verdict and how sure it is, if it has one."""
    finding = advice.verdict(folder, rows)
    if finding is None:
        return []
    sure = advice.how_sure(rows[folder])
    return [_finding(finding, _anchor(folder))] + (
        [f'<p class="sure">{html.escape(sure)}</p>'] if sure else []
    )


def _deck_section(profile: classify.Profile, rows: advice.Rows) -> list[str]:
    """Returns what the deck is made of: card kinds and its mana curve."""
    typical = rows.get("your-deck", {}).get("details", {}).get("typical_deck")
    kinds = ["Lands", "Ramp", "Card draw", "Other spells"]
    other = profile["cards"] - profile["lands"] - profile["ramp"]
    other -= profile["draw"]
    yours = [profile["lands"], profile["ramp"], profile["draw"], other]
    parts = ["<h2>Your deck</h2>", '<div class="charts2">', "<div>"]
    parts.append("<h3>What it's made of</h3>")
    if typical:
        typical_counts = [
            typical["lands"],
            typical["ramp"],
            typical["draw"],
            profile["cards"]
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
    curve = {int(cost): count for cost, count in profile["curve"].items()}
    costs = list(range(CURVE_TOP + 1))
    counts = [
        curve.get(cost, 0)
        if cost < CURVE_TOP
        else sum(n for mv, n in curve.items() if mv >= CURVE_TOP)
        for cost in costs
    ]
    labels = [str(cost) for cost in costs[:-1]] + [f"{CURVE_TOP}+"]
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


def _per_turn(
    details: dict[str, Any], key: str
) -> tuple[list[float], list[float]]:
    """Returns yours and the benchmark deck's numbers for each turn."""
    return (
        [details["yours"][f"{key}_t{turn}"] for turn in range(1, TURNS + 1)],
        [details["typical"][f"{key}_t{turn}"] for turn in range(1, TURNS + 1)],
    )


def _games_section(rows: advice.Rows) -> list[str]:
    """Returns how a game goes, turn by turn, next to the benchmark deck."""
    row = rows.get("your-deck")
    if not row or not row.get("details"):
        return []
    details = row["details"]
    turns = [str(turn) for turn in range(1, TURNS + 1)]
    spent_yours, spent_typical = _per_turn(details, "spent")
    empty_yours, empty_typical = _per_turn(details, "empty")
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


def _lands_section(rows: advice.Rows) -> list[str]:
    """Returns the land count sweep and how often your mana keeps up."""
    parts = []
    sweep = rows.get("land-sweep")
    if sweep and sweep.get("details"):
        details = sweep["details"]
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
    landsim = rows.get("landsim")
    if landsim and landsim.get("details"):
        on_curve = landsim["details"]["on_curve"]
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
        ]
    return parts


def _commander_section(rows: advice.Rows) -> list[str]:
    """Returns when your commander comes down, colors counted."""
    row = rows.get("bonus-01")
    if not row or not row.get("details"):
        return []
    by_turn = row["details"]["by_turn"]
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


def _swaps_section(rows: advice.Rows) -> list[str]:
    """Returns the one-card swaps, best first."""
    row = rows.get("best-change")
    if not row or not row.get("details"):
        return []
    shown = row["details"]["swaps"][:SHOWN_SWAPS]
    return [
        "<h2>One-card swaps</h2>",
        *_verdict("best-change", rows),
        f"<h3>The best {len(shown)} of "
        f"{len(row['details']['swaps'])} swaps tried</h3>",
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
                for swap in row["details"]["swaps"]
            ],
        ),
    ]


def _ramp_draw_section(rows: advice.Rows) -> list[str]:
    """Returns what your ramp, card draw and tapped lands are worth."""
    parts = []
    ramp = rows.get("ramp")
    if ramp and ramp.get("details"):
        parts += ["<h3>Ramp</h3>", *_verdict("ramp", rows)]
    draw = rows.get("card-draw")
    if draw and draw.get("details"):
        details = draw["details"]
        turns = [str(turn) for turn in range(1, TURNS + 1)]
        with_draw = [
            details["with_draw"][f"empty_t{turn}"]
            for turn in range(1, TURNS + 1)
        ]
        no_draw = [
            details["no_draw"][f"empty_t{turn}"] for turn in range(1, TURNS + 1)
        ]
        parts += [
            "<h3>Card draw</h3>",
            *_verdict("card-draw", rows),
            '<p class="note">This chart comes from the card draw video\'s '
            "sim, which counts a little differently from the charts above: "
            "compare its two lines with each other.</p>",
            charts.lines(
                "Chance your hand is empty, with and without your card draw",
                turns,
                [
                    (f"With your {details['draw']} draw", with_draw),
                    ("With none", no_draw),
                ],
                lambda value: f"{value:.0%}",
                y_label="% of games, empty hand",
                caption="Turn",
                top=max(*with_draw, *no_draw, 0.1),
            ),
        ]
    tapped = rows.get("tapped")
    if tapped and tapped.get("details"):
        parts += ["<h3>Tapped lands</h3>", *_verdict("tapped", rows)]
    fetch = rows.get("bonus-04")
    if fetch and fetch.get("details"):
        details = fetch["details"]
        parts += [
            "<h3>Fetch lands</h3>",
            "<p>Your "
            f"{_plural(details['fetches'], 'land')} that fetch another land "
            "take a land out of your library, so you draw a little more "
            f"often into spells: {details['with']:.2f} spells drawn in your "
            f"first 8 turns, next to {details['without']:.2f} without them. "
            "That's tiny; play them for their colors, not the thinning.</p>",
        ]
    return ["<h2>Ramp and card draw</h2>", *parts] if parts else []


def _hands_section(rows: advice.Rows) -> list[str]:
    """Returns the opening hands to keep or mulligan, as a table."""
    hands = [
        folder for folder in HAND_SIMS if rows.get(folder, {}).get("details")
    ]
    if not hands:
        return []
    table = [
        "<table><tr><th>Opening hand</th><th>Keep or mulligan?</th>"
        "<th>Mana by turn 8 if you keep</th>"
        "<th>after a mulligan</th></tr>"
    ]
    for number, folder in enumerate(hands, start=1):
        row = rows[folder]
        details = row["details"]
        call = advice.keep_or_mulligan(row)
        word = "Too close to call" if call == "Either" else call
        table.append(
            f"<tr><td>{number}. {html.escape(advice.hand_name(folder, row))}"
            "</td>"
            f"<td><strong>{word}</strong></td>"
            f'<td class="num">{details["keep"]:.1f}</td>'
            f'<td class="num">{details["mulligan"]:.1f}</td></tr>'
        )
    table.append("</table>")
    names = [advice.hand_name(folder, rows[folder]) for folder in hands]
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
                ("Keep", [rows[folder]["details"]["keep"] for folder in hands]),
                (
                    "Mulligan",
                    [rows[folder]["details"]["mulligan"] for folder in hands],
                ),
            ],
            lambda value: f"{value:.1f}",
            tick_fmt=lambda value: f"{value:.0f}",
            y_label="Mana spent, turns 1-8",
            caption="  ".join(
                f"Hand {number}: {name}"
                for number, name in enumerate(names, start=1)
            )
            if len(hands) <= 2
            else "Hands in the order of the table above",
        ),
        '<p class="note">Your first mulligan is free (you still keep 7 '
        "cards), which is why many shaky hands are worth sending back.</p>",
    ]


def _every_sim(rows: list[dict[str, Any]]) -> list[str]:
    """Returns every sim's question and exact answer, folded away."""
    parts = [
        "<details><summary>Every question's exact answer</summary>",
        "<table><tr><th>Question</th><th>Answer</th><th>Key number</th></tr>",
    ]
    for row in rows:
        value, margin = row.get("value"), row.get("margin")
        key = ""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            key = f"{value:.3g}"
            if isinstance(margin, (int, float)) and not isinstance(
                margin, bool
            ):
                key += f" \u00b1 {margin:.2g}"
            if row.get("value_label"):
                key += f" ({row['value_label']})"
        cells = [str(row["question"]), str(row["answer"]), key]
        parts.append(
            "<tr>"
            + "".join(
                f"<td>{html.escape(_benchmark(cell))}</td>" for cell in cells
            )
            + "</tr>"
        )
    parts += ["</table>", "</details>"]
    return parts


def _benchmark(text: str) -> str:
    """Returns a sim's text with its "typical deck" called the benchmark."""
    return (
        text.replace("videos' typical deck", "benchmark deck")
        .replace("typical deck", "benchmark deck")
        .replace("yours / typical", "yours / benchmark")
    )


def _glossary() -> list[str]:
    """Returns the glossary of every term the page uses."""
    parts = ['<h2 id="glossary">Glossary</h2>', '<dl class="glossary">']
    for term, meaning in GLOSSARY:
        parts.append(
            f"<dt>{html.escape(term)}</dt><dd>{html.escape(meaning)}</dd>"
        )
    parts.append("</dl>")
    return parts


def _cards_table(entries: list[classify.Entry]) -> list[str]:
    """Returns every card's kind and why, in a list that folds out."""
    parts = [
        "<details>",
        f"<summary>Every card and how the sims count it ({len(entries)} "
        "cards)</summary>",
        "<table>",
        "<tr><th>Card</th><th>Copies</th><th>Mana value</th><th>Counted as"
        "</th><th>Why</th></tr>",
    ]
    for entry in entries:
        cells = [
            entry.get("name", ""),
            entry.get("qty", ""),
            entry.get("mv", ""),
            entry.get("kind", ""),
            entry.get("why", ""),
        ]
        parts.append(
            "<tr>"
            + "".join(f"<td>{html.escape(str(cell))}</td>" for cell in cells)
            + "</tr>"
        )
    parts += ["</table>", "</details>"]
    return parts
