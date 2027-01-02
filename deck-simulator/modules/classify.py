"""Sorts a whole deck into what the sims read.

build sorts every card (cardsort.classify_card, with your overrides) and
counts the deck into a profile: lands, ramp and draw by kind, the spell
curve, the commanders' costs and abilities, and the deck's colors.
run_sims.run_all plays the profile.

The sorter's rules are split by what they read, a module for each. SORTER, at
the end of this file, lists them and says what each one reads.

Typical use:

    entries, deck = classify.build(parsed, cards, commander, overrides)
"""

from collections.abc import Collection, Iterable, Mapping
from typing import Any, Literal, TypedDict, TypeVar

from modules import (
    abilities,
    card_types,
    cardsort,
    cardtext,
    commander_wants,
    commanders,
    deckbuilding,
    deckfile,
    discounts,
    draw_cards,
    draw_needs,
    draw_waits,
    extra_cards,
    extra_mana,
    finds,
    free_cards,
    keywords,
    land_cards,
    luck,
    mana_sinks,
    notes,
    partners,
    ramp_cards,
    scryfall,
    stages,
)

# The deck data's shapes, as callers know them. Sorted and Entry are named
# in cardtext, where the sorter's rules first pass them around.
Card = scryfall.Card
Sorted = cardtext.Sorted
Entry = cardtext.Entry
# The profile's counts of ramp and draw cards, one per kind, and all of the
# counts that fit_to scales.
RampCount = Literal["sol", "rocks", "dorks", "growth", "cult"]
DrawCount = Literal["cantrip", "draw2", "draw3", "engine", "value"]
KindCount = Literal[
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
]
RAMP_COUNTS: tuple[RampCount, ...] = ("sol", "rocks", "dorks", "growth", "cult")
DRAW_COUNTS: tuple[DrawCount, ...] = (
    "cantrip",
    "draw2",
    "draw3",
    "engine",
    "value",
)


class _Counts(TypedDict):
    """What every profile has, even one counted by hand (see Profile)."""

    cards: int
    lands: int
    tapped: int
    fetches: int
    untapped_fetches: int
    sol: int
    rocks: int
    dorks: int
    growth: int
    cult: int
    cantrip: int
    draw2: int
    draw3: int
    engine: int
    value: int
    avg: float
    curve: dict[int, int]
    commander: int
    pips: int
    ramp: int
    draw: int


class Profile(_Counts, total=False):
    """The deck as counts of each kind: what the sims read.

    Attributes:
        cards: Cards in the deck, without the commander.
        lands: Its lands; tapped and fetches are how many of them enter
            tapped and fetch a land.
        untapped_fetches: The fetches that don't enter tapped (Misty
            Rainforest). Evolving Wilds is in both counts above, so the sims
            that play both play it as a tapped land, once.
        sol: Sol Ring and the like; the other kinds of ramp are rocks,
            dorks (mana creatures), growth (Rampant Growth) and cult
            (Cultivate).
        cantrip: Spells that draw 1; the other kinds of draw are draw2,
            draw3, engine (draws every turn) and value (creatures that draw).
        avg: The nonland cards' average mana value.
        curve: The other spells, {mana value: count}.
        commander: The mana your commander costs (the costlier one, for two).
        pips: How much colored mana it needs (the most either one does, for
            two), and at least 1.
        ramp: All the ramp (count_totals adds it up), and draw all the draw.
        commander_known: False if the cost is only assumed.
        commander_names: The commanders' names, as the report says them
            (cardtext.shown_name).
        commander_costs: The mana each costs, in the same order.
        commander_colors: Their color identities, in the order they're cast
            (costlier first).
        commander_pips: The colored mana each one's cost asks for, in the
            same order: ["WUBRG"] for The Ur-Dragon, ["W"] for Sisay,
            Weatherlight Captain (see pay_with). It's what they pay in the
            sims with real colors (missing-color and colors).
        commander_ability: What they do once cast.
        commander_ability_notes: The same in words, for the report, with
            what they do that the sims don't play.
        commander_missed: The notes about mana or cards the sims miss or
            guess at, which can put their plan off. Only there if there are
            any.
        commander_sink: What an ability of theirs that uses up a lot of mana
            costs (mana_sinks.sink_mana). The sims never pay for it, but
            count how often you could. Only there if one has such an
            ability.
        commander_sink_draws: That an ability like that gets you cards
            (free_cards.sink_gets_cards) and the sims don't play it, so
            your hand runs out less often than they show. Only there if one
            does.
        commander_untaps: The commander whose lands enter untapped (The
            Wandering Minstrel), by name, so tapped lands cost you less than
            the sims show. Only there if one does.
        colors: Your colors, such as "GU": the commanders' color identity, and
            the colors of cards their own rules let in (Maular, the Next
            Evolution's big creatures).
        limited_lands: How many lands make their colors for too few of your
            cards to count (land_cards.limit_colors).
        land_colors: How many lands make which of them:
            {"GU": 6, "G": 15, "U": 14, "": 1}.
        spell_colors: How many nonland cards need each of your colors:
            {"G": 30, "U": 21}. A gold card counts for each of its colors.
        spell_needs: How many of its other spells need each set of colors:
            {"G": 20, "GU": 3}. One that needs none isn't in it.
        ramp_colors: The same for its ramp alone, and draw_colors for its
            card draw.
        colorless: The share that needs none of your colors (Solemn
            Simulacrum) of its other spells ("spell"), of its ramp that
            isn't a rock ("ramp") and of its card draw ("draw").
        partners: The pairs of "Partner with" cards, each card as the sims
            play it: its mana value in the curve, or its kind if it's ramp or
            card draw. Only there if there are any.
        fitted_from: The deck's own card count, if fit_to scaled it.
    """

    commander_known: bool
    commander_names: list[str]
    commander_costs: list[int]
    commander_colors: list[str]
    commander_pips: list[str]
    commander_ability: abilities.CommanderAbility
    commander_ability_notes: list[str]
    commander_missed: list[str]
    commander_sink: int
    commander_sink_draws: bool
    commander_untaps: str
    colors: str
    limited_lands: int
    land_colors: dict[str, int]
    spell_colors: dict[str, int]
    spell_needs: dict[str, int]
    ramp_colors: dict[str, int]
    draw_colors: dict[str, int]
    colorless: dict[str, float]
    partners: list[tuple[int | str, int | str]]
    fitted_from: int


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
    for quantity, name in commanders.library(parsed, cards, commander):
        if name not in cards:
            continue
        card = cards[name]
        entry: Entry = {
            "name": card["name"],
            "listed_as": name,
            "qty": quantity,
            "mv": cardtext.card_mana_value(card),
            "card_colors": card.get("color_identity", []),
            "pips": cardtext.pips(card),
        }
        entry.update(cardsort.classify_card(card))
        spec = overrides.get(name.lower()) or overrides.get(
            card["name"].lower()
        )
        if spec:
            cardsort.apply_override(entry, spec)
            overridden.add(name)
        entries.append(entry)
    # What depends on the rest of the deck.
    leaders = cardtext.known(commander, cards)
    deck = cardtext.DeckCards(
        [(cards[entry["listed_as"]], entry["qty"]) for entry in entries]
        + [(leader, 1) for leader in leaders],
        leaders,
    )
    land_cards.tap_by_the_deck(entries, cards, deck, overridden)
    draw_needs.check_draws(entries, cards, deck, overridden)
    partners.mark(entries, cards)
    for entry in entries:
        card = cards[entry["listed_as"]]
        note = notes.not_modeled(
            ramp_cards.within_reach(card, deck), entry["kind"]
        )
        entry["not_modeled"] = note.text
        entry["does"] = note.does
        entry["too_cheap"] = note.too_cheap
        if entry["kind"] == "land":
            entry["makes"] = land_cards.land_colors(card, leaders)
    land_cards.fetch_colors(entries, cards)
    land_cards.limit_colors(entries, cards, deck, overridden)
    commander_wants.mark(entries, cards, leaders)
    totals = profile(
        entries,
        leaders,
        deck,
        deckbuilding.colors_let_in(entries, cards, commander),
    )
    # Chun-Li, Countless Kicks is Zethi, Arcane Blademaster.
    totals["commander_names"] = [
        cardtext.shown_name(cards[name]["name"], name)
        for name in commander
        if name in cards
    ]
    return entries, totals


# Spells costing this or more share the curve's top bucket, as in the curve
# video; a commander whose cost is unknown costs the videos' typical 4.
CURVE_TOP = 8
# The least the sims charge for a spell: a free one (Lotus Petal) counts as
# this, and so does one whose cost is all X (Walking Ballista).
CURVE_BOTTOM = 1


TYPICAL_COMMANDER = 4


def curve_cost(entry: Entry) -> int:
    """Returns what the sims charge for a plain spell.

    Free spells count as CURVE_BOTTOM, and CURVE_TOP or more as CURVE_TOP.
    """
    return min(CURVE_TOP, max(CURVE_BOTTOM, int(entry["mv"])))


def _played_as(entry: Entry) -> int | str:
    """Returns how the engine's partners= names a card: cost, or kind."""
    kind: str = entry["kind"]
    return curve_cost(entry) if kind == "spell" else kind


def spell_curve(entries: list[Entry]) -> dict[int, int]:
    """Counts the plain spells by their curve_cost: {mana value: count}."""
    curve: dict[int, int] = {}
    for entry in entries:
        if entry["kind"] == "spell":
            mana_value = curve_cost(entry)
            curve[mana_value] = curve.get(mana_value, 0) + entry["qty"]
    return curve


def new_card_colors(deck: Profile) -> str:
    """Returns the colors a card you add to a deck can be, such as "GU".

    The commanders' own: a rule that lets in others (Maular, the Next
    Evolution) does so only for some cards.
    """
    theirs = deck.get("commander_colors")
    if theirs is None:
        return deck.get("colors", "")
    return "".join(
        color
        for color in land_cards.WUBRG
        if any(color in one for one in theirs)
    )


def colors_made(land: Entry, colors: str) -> str:
    """Returns which of a deck's colors a land makes, such as "GU" or ""."""
    return "".join(color for color in land.get("makes", "") if color in colors)


def lands_by_color(lands: list[Entry], colors: str) -> dict[str, int]:
    """Counts lands by the deck colors they make: {"GU": 6, "G": 15, "": 1}.

    Args:
        lands: The deck's land entries.
        colors: The deck's colors, such as "GU".
    """
    counts: dict[str, int] = {}
    for entry in lands:
        key = colors_made(entry, colors)
        counts[key] = counts.get(key, 0) + entry["qty"]
    return counts


def pay_with(pips: list[str], colors: str, land_colors: dict[str, int]) -> str:
    """Picks the color of yours that pays for each colored symbol.

    Args:
        pips: The colors that pay for each symbol (cardtext.pips).
        colors: The deck's colors. A symbol of another color is left out.
        land_colors: The deck's lands by the colors they make
            (lands_by_color). A hybrid symbol is paid with whichever of its
            colors more of them make.
    """
    lands_for = {
        color: sum(n for made, n in land_colors.items() if color in made)
        for color in colors
    }
    choices = [[color for color in pip if color in colors] for pip in pips]
    return "".join(
        max(choice, key=lambda color: lands_for[color])
        for choice in choices
        if choice
    )


def spells_by_color(
    spells: list[Entry], colors: str, land_colors: dict[str, int]
) -> dict[str, int]:
    """Counts the cards that need each of the deck's colors.

    Args:
        spells: The deck's nonland entries.
        colors: The deck's colors.
        land_colors: Its lands by the colors they make (see pay_with).
    """
    counts = dict.fromkeys(colors, 0)
    for entry in spells:
        for color in set(pay_with(entry.get("pips", []), colors, land_colors)):
            counts[color] += entry["qty"]
    return counts


def spell_needs(
    spells: list[Entry], colors: str, land_colors: dict[str, int]
) -> dict[str, int]:
    """Counts cards by all the colors they need: {"R": 55, "RW": 1}.

    Args:
        spells: The cards to count. Those that need no color are left out.
        colors: The deck's colors.
        land_colors: Its lands by the colors they make (see pay_with).
    """
    counts: dict[str, int] = {}
    for entry in spells:
        paid = pay_with(entry.get("pips", []), colors, land_colors)
        needs = "".join(color for color in colors if color in paid)
        if needs:
            counts[needs] = counts.get(needs, 0) + entry["qty"]
    return counts


def colorless_share(
    entries: list[Entry], kinds: Collection[str], colors: str
) -> float:
    """Returns the share of a deck's cards that need none of its colors.

    Args:
        entries: The deck's cards.
        kinds: The kinds of card to count.
        colors: The deck's colors.
    """
    needs = [
        any(set(pip) & set(colors) for pip in entry.get("pips", []))
        for entry in entries
        if entry["kind"] in kinds
        for _ in range(entry["qty"])
    ]
    return needs.count(False) / len(needs) if needs else 0.0


def profile(
    entries: list[Entry],
    commander_cards: list[Card],
    cards: cardtext.DeckCards | None = None,
    let_in: Collection[str] = (),
) -> Profile:
    """Counts the deck by kind: what run_sims.run_all reads.

    Args:
        entries: The deck as build() sorted it.
        commander_cards: The commander card(s).
        cards: The deck's cards, for what a commander draws from them.
        let_in: Colors outside the commanders' that their own rules let in
            (deckbuilding.colors_let_in).

    Returns:
        The profile.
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
        map(cardtext.least_mana, commander_cards), default=None
    )
    colors = "".join(
        color
        for color in land_cards.WUBRG
        if color in let_in
        or any(color in card["color_identity"] for card in commander_cards)
    )
    land_colors = lands_by_color(lands, colors)
    spells = [entry for entry in entries if entry["kind"] != "land"]
    ability, ability_notes = abilities.commander_ability(commander_cards, cards)
    commander_pips = [
        pay_with(cardtext.pips(card), colors, land_colors)
        for card in abilities.cast_order(commander_cards)
    ]
    deck: Profile = {
        "cards": sum(entry["qty"] for entry in entries),
        "lands": sum(entry["qty"] for entry in lands),
        "tapped": sum(entry["qty"] for entry in lands if entry["tapped"]),
        "fetches": sum(entry["qty"] for entry in lands if entry["fetch"]),
        "untapped_fetches": sum(
            entry["qty"]
            for entry in lands
            if entry["fetch"] and not entry["tapped"]
        ),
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
        "commander_costs": list(map(cardtext.least_mana, commander_cards)),
        "commander_colors": [
            "".join(
                color
                for color in land_cards.WUBRG
                if color in card["color_identity"]
            )
            for card in abilities.cast_order(commander_cards)
        ],
        "commander_pips": commander_pips,
        "pips": max([1, *(len(colored) for colored in commander_pips)]),
        "commander_ability": ability,
        "commander_ability_notes": [note.text for note in ability_notes],
        "colors": colors,
        "land_colors": land_colors,
        "limited_lands": sum(
            entry["qty"]
            for entry in lands
            if entry.get("limited") and not colors_made(entry, colors)
        ),
        "spell_colors": spells_by_color(spells, colors, land_colors),
        "spell_needs": spell_needs(
            [entry for entry in spells if entry["kind"] == "spell"],
            colors,
            land_colors,
        ),
        "ramp_colors": spells_by_color(
            [entry for entry in spells if entry["kind"] in cardsort.RAMP],
            colors,
            land_colors,
        ),
        "draw_colors": spells_by_color(
            [entry for entry in spells if entry["kind"] in cardsort.DRAW],
            colors,
            land_colors,
        ),
        "colorless": {
            "spell": colorless_share(entries, ["spell"], colors),
            "ramp": colorless_share(
                entries, ["dork", *cardsort.LAND_RAMP], colors
            ),
            "draw": colorless_share(entries, cardsort.DRAW, colors),
        },
        "ramp": 0,
        "draw": 0,
    }
    missed = [note.text for note in ability_notes if note.missed]
    if missed:
        deck["commander_missed"] = missed
    if sink := max(map(mana_sinks.sink_mana, commander_cards), default=0):
        deck["commander_sink"] = sink
    if "draws" not in ability and any(
        map(free_cards.sink_gets_cards, commander_cards)
    ):
        deck["commander_sink_draws"] = True
    for card in commander_cards:
        if extra_mana.UNTAPS_LANDS.search(cardtext.text_of(card)):
            deck["commander_untaps"] = card["name"]
    pairs = [
        (_played_as(one), _played_as(other))
        for one, other in partners.pairs(entries)
    ]
    if pairs:
        deck["partners"] = pairs
    count_totals(deck)
    return deck


def count_totals(deck: Profile) -> None:
    """Adds up the profile's ramp and draw from the counts of each kind."""
    deck["ramp"] = sum(deck[kind] for kind in RAMP_COUNTS)
    deck["draw"] = sum(deck[kind] for kind in DRAW_COUNTS)


def other_spells(deck: Profile) -> int:
    """Counts the cards that aren't lands, ramp or card draw."""
    return sum(deck["curve"].values())


def not_modeled(
    entries: Iterable[Entry], too_cheap: bool
) -> dict[str, list[str]]:
    """Groups the cards the sims can't play as they work: {note: names}.

    Args:
        entries: The deck's cards, as build sorted them.
        too_cheap: Whether to return the cards the sims make better than they
            are, or the ones that do something they leave out.
    """
    groups: dict[str, list[str]] = {}
    for entry in entries:
        note = entry.get("not_modeled")
        if note and entry.get("too_cheap", False) == too_cheap:
            groups.setdefault(note, []).append(cardtext.called(entry))
    return groups


def costs_text(deck: Profile) -> str:
    """Says what the commander costs: "5", or "3 and 5" for two.

    They're in the order of the names, which are often said first.
    """
    costs = deck.get("commander_costs") or [deck["commander"]]
    return " and ".join(str(cost) for cost in costs)


def cost_words(deck: Profile) -> str:
    """Says it in full: "costs 5", "cost 3 and 5, cast one at a time"."""
    if is_pair(deck):
        return f"cost {costs_text(deck)}, cast one at a time"
    assumed = "" if deck.get("commander_known", True) else ", assumed"
    return f"costs {deck['commander']}{assumed}"


def is_pair(deck: Profile) -> bool:
    """Tells whether the deck has two commanders (partners, a Background)."""
    return len(deck.get("commander_costs") or []) > 1


MIN_CARDS = 60  # fewer than this isn't a Commander deck to simulate
# A deck one card off is played as it is if it has at least this many spells
# that aren't ramp or draw. The engine leaves out one of those, or adds one, and
# a question swaps up to four for other cards (plan.SIZES, trade_offs.SWAP).
ENOUGH_SPELLS = 5
# The counts fit_to scales; with the spell curve, they add up to the deck.
SCALED_COUNTS: tuple[KindCount, ...] = ("lands", *RAMP_COUNTS, *DRAW_COUNTS)


def turn_off_ability(deck: Profile) -> None:
    """Makes your commander do nothing once it's cast, as in the videos.

    Two commanders are still cast one at a time.
    """
    partner = deck["commander_ability"].get("partner")
    deck["commander_ability"] = (
        {"partner": {"cost": partner["cost"]}} if partner else {}
    )


_Key = TypeVar("_Key")


def share_out(counts: Mapping[_Key, int], size: int) -> dict[_Key, int]:
    """Scales counts to add up to size, keeping each one's share.

    Each is rounded down, then the largest remainders round up until the
    total is right.
    """
    listed = sum(counts.values()) or 1
    exact = {key: count * size / listed for key, count in counts.items()}
    shares = {key: int(share) for key, share in exact.items()}
    by_remainder = sorted(exact, key=lambda key: shares[key] - exact[key])
    for key in by_remainder[: size - sum(shares.values())]:
        shares[key] += 1
    return shares


def fit_to(deck: Profile, size: int = deckfile.SIM_LIBRARY) -> Profile:
    """Scales a deck to a number of cards, keeping each kind's share.

    Shrunk for decks bigger than the sims' 99-card library (Whtz, the
    Bibliophile's 200+), grown for short lists (a 90-card list plays like 99
    cards in the same mix). Counts are rounded so they still add up to size.
    One card over or under is left alone: the sims cope with it, and it's
    usually a commander left in the list or a partner pair. They can't if the
    deck has hardly a spell besides ramp and draw (ENOUGH_SPELLS). Lists
    under MIN_CARDS are left alone too; analyze.py doesn't simulate them.

    Args:
        deck: The deck's profile.
        size: Cards to scale to.

    Returns:
        The scaled profile, with "fitted_from" set to the old count, or the
        same profile if it's left alone.
    """
    one_off = abs(deck["cards"] - size) == 1
    enough = sum(deck["curve"].values()) >= ENOUGH_SPELLS
    if (
        deck["cards"] == size
        or (one_off and enough)
        or deck["cards"] < MIN_CARDS
    ):
        return deck
    groups: dict[Any, int] = {kind: deck[kind] for kind in SCALED_COUNTS}
    groups.update(
        {
            ("curve", mana_value): count
            for mana_value, count in deck["curve"].items()
        }
    )
    fitted = share_out(groups, size)
    small = deck.copy()
    small["cards"] = size
    small["fitted_from"] = deck["cards"]
    small["curve"] = {
        key[1]: count
        for key, count in fitted.items()
        if isinstance(key, tuple) and count
    }
    for kind in SCALED_COUNTS:
        small[kind] = fitted[kind]
    flags: tuple[Literal["tapped", "fetches", "untapped_fetches"], ...] = (
        "tapped",
        "fetches",
        "untapped_fetches",
    )
    for flag in flags:
        small[flag] = min(
            small["lands"],
            round(deck[flag] * small["lands"] / deck["lands"])
            if deck["lands"]
            else 0,
        )
    # Rounding both up can't make more of them than there are lands.
    small["untapped_fetches"] = min(
        small["untapped_fetches"], small["lands"] - small["tapped"]
    )
    if "partners" in deck:
        kept = round(len(deck["partners"]) * size / deck["cards"])
        small["partners"] = deck["partners"][:kept]
    count_totals(small)
    return small


# The sorter's modules. Each uses only the ones before it, so a fix to one kind
# of card stays in its file. explain.py and every_card.py read their patterns;
# "check.py explain" fails if one is missing here, or out of order.
SORTER = (
    # When a card does what it says: from the start, or only later.
    stages,
    # What each keyword and token means to the sims.
    keywords,
    # A card's text in one form; numbers, faces, mana values.
    cardtext,
    # The types of card a rule's words cover: "a noncreature spell".
    card_types,
    # Coin flips, dice and the other ways a card can turn out.
    luck,
    # Lands: tapped, fetch, colors.
    land_cards,
    # Card draw.
    draw_cards,
    # Sol Ring, rocks, mana creatures, land ramp.
    ramp_cards,
    # classify_card: each card's kind, and overrides.
    cardsort,
    # Colors, copies, cards never legal.
    deckbuilding,
    # Who can be your commander, and with whom.
    commanders,
    # The pairs of "Partner with" cards.
    partners,
    # What costs less than its mana value.
    discounts,
    # Abilities that use up spare mana.
    mana_sinks,
    # Cards put into play, or brought back, for free.
    free_cards,
    # Cards you get that aren't in the sims' card draw.
    extra_cards,
    # Mana you get that the sims have no card for.
    extra_mana,
    # What a card needs before it draws.
    draw_waits,
    # What a draw engine waits for, and whether your deck gives it that.
    draw_needs,
    # The types of card your commander's text works with.
    commander_wants,
    # Cards found in your library.
    finds,
    # What the sims don't play, put together from those.
    notes,
    # What your commanders do once cast.
    abilities,
)
