"""The top of report.html: how your deck is, why, and what to do next.

It reads like a short essay, for someone who won't read further. The short
answer says how the deck is in a sentence, and the one next step. "Why" shows
the vital signs behind that: what needs work, what's off on purpose, then what
works. "What to do next" is one change, with what it gains and gives up. The
rest of the page (modules/html_report.py) is the detail behind these.

There is one next step, however many sims have advice: the plan if there is
one, since it was played whole, then your colors, then the first topic with
something to try.

Typical use:

    parts += front_page.sections(found)
"""

import html
import re
from collections.abc import Sequence
from typing import NamedTuple

from modules import (
    advice,
    card_changes,
    charts,
    classify,
    deck_results,
    health,
    page_shell,
    question,
    questions,
    wording,
)
from modules.questions import colors, plan, your_deck

# A vital sign's status, as the page's CSS class for its color.
SIGN_CLASS = {
    health.HEALTHY: "good",
    health.WATCH: "look",
    health.WORK: "work",
    health.ON_PURPOSE: "try",
}
IN_BRACKETS = re.compile(r" \([^)]*\)")
# A later turn to give the chance of having your commander's mana by, too.
LATER = 10


class Step(NamedTuple):
    """The next thing to do to a deck.

    Attributes:
        title: What to do, in a few words.
        body: How, as the page's HTML.
        topic: The folder of the question it comes from, or "".
    """

    title: str
    body: list[str]
    topic: str = ""


def sections(found: deck_results.DeckResults) -> list[str]:
    """Returns the top of the page, or [] if your deck wasn't played whole."""
    signs = [*your_deck.vital_signs(found.by_folder).values()]
    if not signs:
        return []
    step = next_step(found, signs)
    return [
        *_short_answer(found, signs, step),
        *_why(found, signs),
        *_next(found, step),
    ]


def next_step(
    found: deck_results.DeckResults, signs: Sequence[health.Comparison]
) -> Step | None:
    """Picks the one thing to do next, or None if nothing was tried.

    Args:
        found: The check.
        signs: Your deck's vital signs.
    """
    rows = found.by_folder
    best = plan.recommended(rows)
    if best:
        # What a draw engine is, say, is explained in the step itself.
        swap = IN_BRACKETS.sub("", card_changes.short_steps(best["steps"]))
        title = f"Swap {swap}"
        return Step(title, plan.section(found), plan.QUESTION.folder)
    for asked in questions.in_order(
        [colors.QUESTION.folder], questions.QUESTIONS.values()
    ):
        verdict = asked.verdict_in(rows)
        if asked.about and verdict and verdict["status"] == advice.TRY:
            text = f"<p>{html.escape(verdict['text'])}</p>"
            return Step(verdict["title"], [text], asked.folder)
    body = plan.section(found)
    if not body:
        return None
    if any(seen.off for seen in signs):
        return Step("No small change fixes this", body)
    return Step("Nothing needs to change", body)


def headline(signs: Sequence[health.Comparison]) -> str:
    """Says how a deck is in one sentence.

    Such as "Your deck starts on time, but runs out of cards."
    """
    bad = [seen.sign.bad for seen in signs if seen.off]
    good = [seen.sign.good for seen in signs if seen.healthy]
    if not bad:
        return "Your deck runs smoothly."
    first = f"{good[0]}, but " if good else ""
    return f"Your deck {first}{wording.join_words(bad)}."


def _short_answer(
    found: deck_results.DeckResults,
    signs: Sequence[health.Comparison],
    step: Step | None,
) -> list[str]:
    """Returns the box at the top: how your deck is, and the next step."""
    fix_colors = colors.to_fix(found.by_folder)
    work = sum(seen.yours.status == health.WORK for seen in signs)
    healthy = sum(seen.healthy for seen in signs)
    css = "look" if fix_colors else "good"
    if any(seen.off for seen in signs):
        # One sign that needs work doesn't make a healthy deck a bad one.
        css = "work" if work >= max(healthy, 1) else "look"
    text = f"<strong>{html.escape(headline(signs))}</strong>"
    if fix_colors:
        text += " Its lands don't make your colors well enough."
    if step:
        text += (
            f'<p>Next step: <a href="#plan">{html.escape(step.title)}</a>.</p>'
        )
    return [f'<div class="answer {css}">{text}</div>']


def _why(
    found: deck_results.DeckResults, signs: Sequence[health.Comparison]
) -> list[str]:
    """Returns the vital signs: what's off first, and what works folded up."""
    whole = your_deck.QUESTION.details_in(found.by_folder)
    # The part that says what the benchmark deck is needs your-deck's row.
    deck = (
        '<a href="#benchmark">benchmark deck</a>' if whole else "benchmark deck"
    )
    healthy = [seen for seen in signs if seen.healthy]
    parts = [
        '<h2 id="health">Why</h2>',
        '<p class="note">The sims played your deck over and over with no '
        f"opponents, next to a {deck}: a plain, balanced deck with your "
        "commander, on the same shuffles. On each bar the dot is your deck "
        "and the tick is the benchmark deck. Lower is better.</p>",
    ]
    parts += [_sign_box(found, seen) for seen in signs if seen.off]
    parts += [
        _sign_box(found, seen)
        for seen in signs
        if seen.yours.status == health.ON_PURPOSE
    ]
    if healthy:
        names = wording.join_words([seen.sign.name.lower() for seen in healthy])
        parts.append(
            page_shell.box(
                "good",
                f"{health.LABELS[health.HEALTHY].icon} Working",
                names[0].upper() + names[1:],
                "<p>About as good as the benchmark deck, or better.</p>"
                '<details class="numbers"><summary>Show the numbers</summary>'
                + "".join(_sign_box(found, seen) for seen in healthy)
                + "</details>",
            )
        )
    return parts + _warning(found)


def _sign_box(found: deck_results.DeckResults, seen: health.Comparison) -> str:
    """Returns a vital sign's box: what it says of your deck, and its bar."""
    text = _sign_words(found, seen)
    if seen.sign.key == "empty_t8" and your_deck.QUESTION.details_in(
        found.by_folder
    ):
        text += ' <a href="#budget">Why?</a>'
    label = seen.yours.label
    return page_shell.box(
        f"sign {SIGN_CLASS[seen.yours.status]}",
        f"{label.icon} {label.word}",
        seen.sign.name,
        f"<p>{text}</p>\n{_sign_meter(seen)}\n",
    )


def _sign_words(
    found: deck_results.DeckResults, seen: health.Comparison
) -> str:
    """Says how your deck does on a vital sign, and what helps if it's off.

    What usually helps isn't said beside a plan: the plan is what helps.
    """
    # For two commanders, its commander's turn is the turn both are out.
    pair = classify.is_pair(found.profile)
    text = (
        f"<strong>{html.escape(seen.says(pair))}</strong> "
        f"Benchmark deck: {seen.show(seen.benchmark)}."
    )
    if seen.yours.status == health.ON_PURPOSE:
        return text + _spare_words(found)
    # The bar's own words are too small to read on a phone.
    text += (
        f'<span class="phone"> Green up to {seen.show(seen.green_to)}'
        f", red past {seen.show(seen.red_past)}.</span>"
    )
    if seen.yours.luck:
        text += f" That's {seen.yours.luck}."
    if (
        seen.off
        and seen.sign.key == "empty_t8"
        and found.profile.get("commander_sink_draws")
    ):
        text += _refill_words(found)
    if seen.off and not plan.recommended(found.by_folder):
        text += f" What usually helps: {seen.fix}."
    return text


def _refill_words(found: deck_results.DeckResults) -> str:
    """Says that a commander's big ability refills your hand, and how often.

    Captain Benjamin Sisko's plays cards from the top of your library, so a
    deck with him runs out less often than the sims show.
    """
    text = (
        " Your commander has an ability that gets you more cards, which the "
        "sims don't play, so you run out less often than this."
    )
    details = your_deck.QUESTION.details_in(found.by_folder)
    if not details or "spare" not in details["yours"]:
        return text
    yours = details["yours"]
    return text + (
        f" You've had {yours['spare']['mana']} mana to spare for it by turn "
        f"{health.SPARE_TURN} in {health.spare_chance(yours):.0%} of games, "
        f"and by turn {LATER} in {health.spare_chance(yours, LATER):.0%}."
    )


def _spare_words(found: deck_results.DeckResults) -> str:
    """Says why unused mana isn't held against you, and how often it's enough.

    Only for a commander with an ability to spend it on, whose games count it.
    """
    details = your_deck.QUESTION.details_in(found.by_folder)
    text = (
        " Your commander has an ability to spend it on, so that isn't held "
        "against you."
    )
    if not details:
        return text
    yours, benchmark = details["yours"], details["typical"]
    return text + (
        f" You've had a turn with {yours['spare']['mana']} mana to spare by "
        f"turn {health.SPARE_TURN} in {health.spare_chance(yours):.0%} of "
        f"games (benchmark deck: {health.spare_chance(benchmark):.0%}), and "
        f"by turn {LATER} in {health.spare_chance(yours, LATER):.0%}."
    )


def _sign_meter(seen: health.Comparison) -> str:
    """Draws a vital sign's meter: green, yellow and red, and your deck."""
    sign, yours, benchmark = seen.sign, seen.yours, seen.benchmark
    if yours.status == health.ON_PURPOSE:
        return ""
    # The track starts at zero (or near the benchmark for the commander's
    # turn) and runs past both values.
    start = 0.0 if sign.percent else max(0.0, benchmark - 2 * sign.watch)
    end = max(yours.value, seen.red_past) + (seen.red_past - start) * 0.35
    if sign.percent:
        end = min(end, 1.0)
    return charts.meter(
        f"{sign.name}: your deck {yours.text}, "
        f"benchmark deck {seen.show(benchmark)}",
        [
            (start, seen.green_to, "z-good"),
            (seen.green_to, seen.red_past, "z-look"),
            (seen.red_past, max(end, seen.red_past + 0.01), "z-work"),
        ],
        yours.value,
        benchmark,
        seen.show,
    )


def _warning(found: deck_results.DeckResults) -> list[str]:
    """Returns the box on what the sims miss of your deck, or nothing."""
    why = [f"{missed}." for missed in found.missed]
    if found.undersold:
        why.append(found.undersold)
    if not why:
        return []
    whose = "deck" if found.undersold else "commander"
    return [
        page_shell.finding(
            {
                "status": advice.LOOK,
                "title": f"The sims can't play all your {whose} does",
                "text": " ".join(why) + " So weigh the advice here against "
                "how your games really go.",
            }
        )
    ]


def _next(found: deck_results.DeckResults, step: Step | None) -> list[str]:
    """Returns "What to do next": the one step, then what to look at after."""
    if step is None:
        return []
    parts = [
        '<h2 id="plan">What to do next</h2>',
        *plan.size_first(found.checked, step.topic == plan.QUESTION.folder),
        f'<p class="step">{html.escape(step.title)}</p>',
        *step.body,
    ]
    after = _after(found, step)
    if step.topic:
        parts.append(f"<p>Then check the deck again.{after}</p>")
    elif after:
        parts.append(f"<p>{after.strip()}</p>")
    return parts


def _after(found: deck_results.DeckResults, step: Step) -> str:
    """Says to look at your colors next, if they cost you some mana.

    They're the one topic that a change of a few spells leaves as it is.
    """
    asked: question.Question[colors.Details] = colors.QUESTION
    verdict = asked.verdict_in(found.by_folder)
    if (
        step.topic == asked.folder
        or not verdict
        or verdict["status"] not in (advice.TRY, advice.LOOK)
    ):
        return ""
    title = html.escape(verdict["title"][0].lower() + verdict["title"][1:])
    return (
        f' After that, look at your colors: <a href="#{asked.anchor}">'
        f"{title}</a>."
    )
