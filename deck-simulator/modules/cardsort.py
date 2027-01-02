"""Sorts each card into the kinds the earlier sims play with.

The sort reads each card's Scryfall text:

    lands       land (untapped), with "tapped" and "fetch" flags
    ramp        sol, rock, dork, growth (Rampant Growth), cultivate
    draw        cantrip, draw2, draw3, engine (repeatable draw), value (a
                creature that draws when it enters)
    spell       everything else, by mana value

classify_card tries the land rules (land_cards), then ramp (ramp_cards),
then card draw (draw_cards). These are plain text rules, so they get some
cards wrong. Every card's kind and the rule that picked it go into
decklist.html; to fix one, add a line to an overrides file:

    Brokers Hideout = land tapped fetch
    Smothering Tithe = rock
    Esper Sentinel = spell

and pass it with --overrides. Kinds: land, sol, rock, dork, growth,
cultivate, cantrip, draw2, draw3, engine, value, spell. Land flags: tapped,
fetch.

Typical use:

    result = cardsort.classify_card(card)      # card from scryfall.lookup
    result["kind"], result["why"]              # "rock", "mana rock"
"""

from typing import TypedDict

from modules import (
    cardtext,
    draw_cards,
    land_cards,
    plain_text,
    ramp_cards,
    scryfall,
)

Card = scryfall.Card


# Ramp that taps for mana, and ramp that finds a land.
MANA_RAMP = ("sol", "rock", "dork")
LAND_RAMP = ("growth", "cultivate")
RAMP = MANA_RAMP + LAND_RAMP


DRAW = ("cantrip", "draw2", "draw3", "engine", "value")


KINDS = ("land", *RAMP, *DRAW, "spell")
LAND_FLAGS = ("tapped", "fetch")
# No card costs 100.
MOST_MANA = 99


class Fix(TypedDict, total=False):
    """What an override says a card is, as its entry holds it."""

    kind: str
    tapped: bool
    fetch: bool
    why: str
    mv: int


def two_halves(card: Card) -> cardtext.Sorted:
    """Sorts a creature that comes with a one-shot spell, each half alone.

    An Adventure (Beanstalk Giant // Fertile Footsteps) or a prepare card
    (Studious First-Year // Rampant Growth). The creature's kind wins if it
    has one; otherwise the spell's. A prepare card's spell counts only if the
    creature "enters prepared": one that waits for a trigger (three creatures
    died this turn) may never cast it.
    """
    creature_half, spell_half = cardtext.halves(card)
    creature = classify_card(creature_half)
    if creature["kind"] != "spell":
        return creature
    waits = "enters prepared" not in cardtext.text_of(creature_half)
    if card["layout"] == "prepare" and waits:
        return creature
    spell = classify_card(spell_half)
    if spell["kind"] == "spell":
        return creature
    # "Sorcery \u2014 Adventure" or "\u2014 Omen"; a prepare card's has neither.
    how = spell_half["type_line"].partition(" \u2014 ")[2] or "prepared"
    return dict(spell, why=f"its {how} spell: {spell['why']}")


def classify_card(card: Card) -> cardtext.Sorted:
    """Sorts one card into the sims' kinds.

    Args:
        card: The card's data, as scryfall.lookup gives it.

    Returns:
        {"kind": one of KINDS, "tapped": bool, "fetch": bool (for lands),
        "why": the rule that decided, in words}.
    """
    if (
        card.get("layout") in ("adventure", "prepare")
        and len(card.get("faces") or []) == 2
    ):
        return two_halves(card)
    card = cardtext.playable_face(card)
    front_type = cardtext.front_face(card)["type_line"]
    mana_value = cardtext.card_mana_value(card)
    text = cardtext.text_of(card)
    result: cardtext.Sorted = {
        "kind": "spell",
        "tapped": False,
        "fetch": False,
        "why": "other spell",
    }

    land = land_cards.sort_land(card, front_type, text, result)
    if land is not None:
        return land
    if "playing for ante" in text:
        return dict(result, why="ante card (only in games played for ante)")
    found = (
        ramp_cards.sort_ramp(
            cardtext.text_of(ramp_cards.own_mana(card)),
            front_type,
            mana_value,
            result,
        )
        or draw_cards.sort_draw(
            draw_cards.draw_text(text), front_type, mana_value, result
        )
        or result
    )
    # You cast one half of a split card, for its own cost: Development's one
    # card takes 5 mana, not the 2 of Research.
    if card.get("layout") == "split" and all(
        classify_card(half)["kind"] != found["kind"]
        for half in cardtext.halves(card)
    ):
        return result
    return found


def read_spec(spec: str) -> Fix:
    """Reads an override such as "land tapped".

    Args:
        spec: The kind, then any land flags ("tapped", "fetch") and, for a
            card whose cost the sims should read differently, a mana value
            ("spell 6" for Exsanguinate cast for 4).

    Raises:
        ValueError: The kind isn't one of KINDS, or a word after it isn't a
            flag or a mana value. It says which.
    """
    words = spec.lower().replace(",", " ").split()
    if not words or words[0] not in KINDS:
        raise ValueError(f"the kind must be one of {', '.join(KINDS)}")
    fix: Fix = {
        "kind": words[0],
        "tapped": "tapped" in words,
        "fetch": "fetch" in words,
        "why": "override",
    }
    for word in words[1:]:
        # "²" is a digit, but not a number.
        if (
            word.isascii()
            and word.isdigit()
            and len(word) <= len(str(MOST_MANA))
        ):
            fix["mv"] = int(word)
        elif word not in LAND_FLAGS or words[0] != "land":
            raise ValueError(
                f"{word[:20]!r} can't come after {words[0]!r}: only a mana "
                f"value (0 to {MOST_MANA}) can, and {' or '.join(LAND_FLAGS)} "
                "after land"
            )
    return fix


def apply_override(entry: cardtext.Sorted, spec: str) -> None:
    """Replaces a card's sorting, in place, with an override (read_spec)."""
    entry.update(read_spec(spec))


def read_fix(line: str) -> tuple[str, str]:
    """Reads "Card name = kind flags" as (lowercase name, "kind flags").

    Raises:
        ValueError: It isn't that, or read_spec can't read what the card is.
    """
    name, _, spec = (part.strip() for part in line.rpartition("="))
    if not name:
        raise ValueError(f"{line[:80]!r} isn't a fix like 'Sol Ring = sol'")
    try:
        read_spec(spec)
    except ValueError as error:
        raise ValueError(f"{line[:80]!r}: {error}") from None
    return name.lower(), spec


def read_overrides(path: str | None) -> dict[str, str]:
    """Reads an overrides file of "Card name = kind flags" lines.

    Args:
        path: The file, or None for no overrides. "#" starts a comment.

    Returns:
        {lowercase card name: "kind flags"}.

    Raises:
        SystemExit: A line isn't an override; the message says which.
    """
    overrides: dict[str, str] = {}
    if not path:
        return overrides
    for raw_line in plain_text.read(path).splitlines():
        line = raw_line.split("#")[0].strip()
        if line:
            try:
                name, spec = read_fix(line)
            except ValueError as error:
                raise SystemExit(f"{path}: {error}") from None
            overrides[name] = spec
    return overrides
