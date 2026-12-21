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
classification.csv; to fix one, add a line to an overrides file:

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

from modules import cardtext, draw_cards, land_cards, ramp_cards, scryfall

Card = scryfall.Card


KINDS = (
    "land",
    "sol",
    "rock",
    "dork",
    "growth",
    "cultivate",
    "cantrip",
    "draw2",
    "draw3",
    "engine",
    "value",
    "spell",
)


RAMP = ("sol", "rock", "dork", "growth", "cultivate")


DRAW = ("cantrip", "draw2", "draw3", "engine", "value")


def two_halves(card: Card) -> cardtext.Sorted:
    """Sorts a creature that comes with a one-shot spell, each half alone.

    An Adventure (Beanstalk Giant // Fertile Footsteps) or a prepare card
    (Studious First-Year // Rampant Growth). The creature's kind wins if it
    has one; otherwise the spell's. A prepare card's spell counts only if the
    creature "enters prepared": one that waits for a trigger (three creatures
    died this turn) may never cast it.
    """
    creature_face, spell_face = card["faces"]

    def half(face: Card, mana_value: float) -> Card:
        return dict(
            card,
            layout="normal",
            faces=[],
            type_line=face["type_line"],
            oracle_text=face["oracle_text"],
            mana_cost=face["mana_cost"],
            cmc=mana_value,
            power=face.get("power"),
        )

    creature = classify_card(half(creature_face, card["cmc"]))
    if creature["kind"] != "spell":
        return creature
    if card[
        "layout"
    ] == "prepare" and "enters prepared" not in cardtext.text_of(
        half(creature_face, 0)
    ):
        return creature
    spell = classify_card(
        half(spell_face, cardtext.cost_value(spell_face["mana_cost"]))
    )
    if spell["kind"] == "spell":
        return creature
    how = "Adventure" if card["layout"] == "adventure" else "prepared"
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
    type_line = card["type_line"]
    front_type = (
        card["faces"][0]["type_line"] if card.get("faces") else type_line
    )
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
    return (
        ramp_cards.sort_ramp(text, front_type, mana_value, result)
        or draw_cards.sort_draw(
            draw_cards.draw_text(text), front_type, mana_value, result
        )
        or result
    )


def apply_override(entry: cardtext.Sorted, spec: str) -> None:
    """Replaces a card's sorting with an override such as "land tapped".

    Args:
        entry: The card's sorting, changed in place.
        spec: The kind, then any land flags ("tapped", "fetch") and, for a
            card whose cost the sims should read differently, a mana value
            ("spell 6" for Exsanguinate cast for 4).

    Raises:
        SystemExit: The kind isn't one of KINDS.
    """
    words = spec.lower().replace(",", " ").split()
    if not words or words[0] not in KINDS:
        raise SystemExit(
            f"Override {spec!r}: kind must be one of {', '.join(KINDS)}"
        )
    entry.update(
        kind=words[0],
        tapped="tapped" in words,
        fetch="fetch" in words,
        why="override",
    )
    # One or two plain digits: no card costs 100, and "²" isn't a number.
    values = [
        word
        for word in words[1:]
        if word.isascii() and word.isdigit() and len(word) <= 2
    ]
    if values:
        entry["mv"] = int(values[0])


def read_overrides(path: str | None) -> dict[str, str]:
    """Reads an overrides file of "Card name = kind flags" lines.

    Args:
        path: The file, or None for no overrides. "#" starts a comment.

    Returns:
        {lowercase card name: "kind flags"}.
    """
    overrides: dict[str, str] = {}
    if not path:
        return overrides
    with open(path, encoding="utf-8-sig") as overrides_file:
        for raw_line in overrides_file:
            line = raw_line.split("#")[0].strip()
            if "=" in line:
                name, spec = line.rsplit("=", 1)
                overrides[name.strip().lower()] = spec.strip()
    return overrides
