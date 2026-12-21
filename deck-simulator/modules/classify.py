"""Sorts a whole deck into what the sims read.

build sorts every card (cardsort.classify_card, with your overrides) and
counts the deck into a profile: lands, ramp and draw by kind, the spell
curve, the commanders' costs and abilities, and the deck's colors.
run_sims.run_all plays the profile.

The sorter's rules are split by what they read. Each module uses only the
ones listed before it:

    cardtext      a card's text in one form; numbers, faces, mana values
    land_cards    lands: tapped, fetch, colors
    ramp_cards    Sol Ring, rocks, mana creatures, land ramp
    draw_cards    card draw
    cardsort      classify_card: each card's kind, and overrides
    notes         what the sims don't play
    commanders    who can be your commander, and with whom
    abilities     what your commanders do once cast
    deckbuilding  colors, copies, cards never legal

Typical use:

    entries, deck = classify.build(parsed, cards, commander, overrides)
"""

import re
from typing import Any

from modules import (
    abilities,
    cardsort,
    cardtext,
    commanders,
    deckbuilding,
    deckfile,
    draw_cards,
    land_cards,
    notes,
    ramp_cards,
    scryfall,
)

# The deck data's shapes, as callers know them. Sorted and Entry are named
# in cardtext, where the sorter's rules first pass them around.
Card = scryfall.Card
Sorted = cardtext.Sorted
Entry = cardtext.Entry
# The deck as counts of each kind, what the sims read (see profile).
Profile = dict[str, Any]


def build(
    parsed: deckfile.ParsedList,
    cards: dict[str, Card],
    commander: list[str],
    overrides: dict[str, str] | None = None,
) -> tuple[list[Entry], Profile]:
    """Sorts the 99 (or 98) and counts them up.

    Args:
        parsed: The list as deckfile read it.
        cards: {name as listed: card}.
        commander: The commander name(s) as listed; left out of the deck.
        overrides: From read_overrides.

    Returns:
        (one entry per line of the deck, the deck's profile).
    """
    overrides = overrides or {}
    entries = []
    overridden: set[str] = set()
    companion = commanders.find_companion(parsed, cards, commander)
    for block in parsed["blocks"]:
        for quantity, name in block:
            if name in commander or name in companion or name not in cards:
                continue
            card = cards[name]
            entry: Entry = {
                "name": card["name"],
                "listed_as": name,
                "qty": quantity,
                "mv": cardtext.card_mana_value(card),
                "card_colors": card.get("color_identity", []),
            }
            entry.update(cardsort.classify_card(card))
            spec = overrides.get(name.lower()) or overrides.get(
                card["name"].lower()
            )
            if spec:
                cardsort.apply_override(entry, spec)
                overridden.add(name)
            entry["not_modeled"] = notes.not_modeled(card, entry["kind"])
            if entry["kind"] == "land":
                entry["makes"] = land_cards.land_colors(card)
            entries.append(entry)
    land_cards.tap_for_few_basics(entries, cards, overridden)
    return entries, profile(
        entries, [cards[name] for name in commander if name in cards]
    )


# Spells costing this or more share the curve's top bucket, as in the curve
# video; a commander whose cost is unknown costs the videos' typical 4.
CURVE_TOP = 8


TYPICAL_COMMANDER = 4


def spell_curve(entries: list[Entry]) -> dict[int, int]:
    """Counts the plain spells by mana value: {mana value: count}.

    Free spells count as 1, and CURVE_TOP or more as CURVE_TOP.
    """
    curve: dict[int, int] = {}
    for entry in entries:
        if entry["kind"] == "spell":
            mana_value = min(CURVE_TOP, max(1, entry["mv"]))
            curve[mana_value] = curve.get(mana_value, 0) + entry["qty"]
    return curve


def lands_by_color(lands: list[Entry], colors: str) -> dict[str, int]:
    """Counts lands by the deck colors they make: {"GU": 6, "G": 15, "": 1}.

    Args:
        lands: The deck's land entries.
        colors: The deck's colors, such as "GU".
    """
    counts: dict[str, int] = {}
    for entry in lands:
        key = "".join(
            color for color in entry.get("makes", "") if color in colors
        )
        counts[key] = counts.get(key, 0) + entry["qty"]
    return counts


def profile(entries: list[Entry], commander_cards: list[Card]) -> Profile:
    """Counts the deck by kind: what run_sims.run_all reads.

    Args:
        entries: The deck as build() sorted it.
        commander_cards: The commander card(s).

    Returns:
        Counts of each kind ("lands", "rocks", "draw2"...), the spell curve
        ({mana value: count}), the commander's cost and ability, the deck's
        colors and how many lands make each of them.
    """

    def count(kind: str) -> int:
        return sum(entry["qty"] for entry in entries if entry["kind"] == kind)

    lands = [entry for entry in entries if entry["kind"] == "land"]
    nonland_values = [
        entry["mv"]
        for entry in entries
        if entry["kind"] != "land"
        for _ in range(entry["qty"])
    ]
    commander_cost = max(
        (int(card["cmc"]) for card in commander_cards), default=None
    )
    colored_pips = max(
        (
            len(re.findall(r"\{[WUBRG](?:/[WUBRGP])?\}", card["mana_cost"]))
            for card in commander_cards
        ),
        default=1,
    )
    deck: Profile = {
        "cards": sum(entry["qty"] for entry in entries),
        "lands": sum(entry["qty"] for entry in lands),
        "tapped": sum(entry["qty"] for entry in lands if entry["tapped"]),
        "fetches": sum(entry["qty"] for entry in lands if entry["fetch"]),
        "sol": count("sol"),
        "rocks": count("rock"),
        "dorks": count("dork"),
        "growth": count("growth"),
        "cult": count("cultivate"),
        "cantrip": count("cantrip"),
        "draw2": count("draw2"),
        "draw3": count("draw3"),
        "engine": count("engine"),
        "value": count("value"),
        "avg": sum(nonland_values) / len(nonland_values)
        if nonland_values
        else 0.0,
        "curve": spell_curve(entries),
        "commander": (
            commander_cost if commander_cost is not None else TYPICAL_COMMANDER
        ),
        "commander_known": commander_cost is not None,
        "commander_names": [card["name"] for card in commander_cards],
        "commander_costs": sorted(int(card["cmc"]) for card in commander_cards),
        # Each commander's colors, in the order they're cast (costlier
        # first): the missing color sim pays one pip of each.
        "commander_colors": [
            "".join(
                color
                for color in land_cards.WUBRG
                if color in card["color_identity"]
            )
            for card in abilities.cast_order(commander_cards)
        ],
        "pips": max(1, colored_pips),
    }
    deck["commander_ability"], deck["commander_ability_notes"] = (
        abilities.commander_ability(commander_cards)
    )
    # Your colors (the commander's color identity) and how many lands make
    # which of them: {"GU": 6, "G": 15, "U": 14, "": 1}. For the missing
    # color sim.
    deck["colors"] = "".join(
        color
        for color in land_cards.WUBRG
        if any(color in card["color_identity"] for card in commander_cards)
    )
    deck["land_colors"] = lands_by_color(lands, deck["colors"])
    deck["ramp"] = sum(
        deck[kind] for kind in ("sol", "rocks", "dorks", "growth", "cult")
    )
    deck["draw"] = sum(
        deck[kind] for kind in ("cantrip", "draw2", "draw3", "engine", "value")
    )
    return deck


def costs_text(deck: Profile) -> str:
    """Says what the commander costs: "5", or "3 and 5" for two."""
    costs = deck.get("commander_costs") or [deck["commander"]]
    return " and ".join(str(cost) for cost in costs)


def is_pair(deck: Profile) -> bool:
    """Tells whether the deck has two commanders (partners, a Background)."""
    return len(deck.get("commander_costs") or []) > 1


MIN_CARDS = 60  # fewer than this isn't a Commander deck to simulate


def fit_to(deck: Profile, size: int = deckfile.SIM_LIBRARY) -> Profile:
    """Scales a deck to a number of cards, keeping each kind's share.

    Shrunk for decks bigger than the sims' 99-card library (Whtz, the
    Bibliophile's 200+), grown for short lists (a 90-card list plays like 99
    cards in the same mix). Counts are rounded so they still add up to size.
    One card over or under is left alone: the sims cope with it, and it's
    usually a commander left in the list or a partner pair. Lists under
    MIN_CARDS are left alone too; analyze.py doesn't simulate them.

    Args:
        deck: The deck's profile.
        size: Cards to scale to.

    Returns:
        The scaled profile, with "fitted_from" set to the old count, or the
        same profile if it's left alone.
    """
    if size - 1 <= deck["cards"] <= size + 1 or deck["cards"] < MIN_CARDS:
        return deck
    groups: dict[Any, int] = {
        kind: deck[kind]
        for kind in (
            "lands",
            "sol",
            "rocks",
            "dorks",
            "growth",
            "cult",
            "cantrip",
            "draw2",
            "draw3",
            "engine",
            "value",
        )
    }
    groups.update(
        {
            ("curve", mana_value): count
            for mana_value, count in deck["curve"].items()
        }
    )
    exact = {key: count * size / deck["cards"] for key, count in groups.items()}
    fitted = {key: int(share) for key, share in exact.items()}
    # The largest remainders round up.
    by_remainder = sorted(exact, key=lambda key: fitted[key] - exact[key])
    for key in by_remainder[: size - sum(fitted.values())]:
        fitted[key] += 1
    small: Profile = dict(
        deck,
        cards=size,
        fitted_from=deck["cards"],
        curve={
            key[1]: count
            for key, count in fitted.items()
            if isinstance(key, tuple) and count
        },
        **{
            key: count
            for key, count in fitted.items()
            if not isinstance(key, tuple)
        },
    )
    for flag in ("tapped", "fetches"):
        small[flag] = min(
            small["lands"],
            round(deck[flag] * small["lands"] / deck["lands"])
            if deck["lands"]
            else 0,
        )
    small["ramp"] = sum(
        small[kind] for kind in ("sol", "rocks", "dorks", "growth", "cult")
    )
    small["draw"] = sum(
        small[kind] for kind in ("cantrip", "draw2", "draw3", "engine", "value")
    )
    return small


# The sorter's modules, bottom first. explain.py and every_card.py read
# their patterns.
SORTER = (
    cardtext,
    land_cards,
    ramp_cards,
    draw_cards,
    cardsort,
    notes,
    commanders,
    abilities,
    deckbuilding,
)
