"""
Sorts each card into the kinds the earlier sims play with, from its
Scryfall text:

    lands       land (untapped), with "tapped" and "fetch" flags
    ramp        sol, rock, dork, growth (Rampant Growth), cultivate
    draw        cantrip, draw2, draw3, engine (repeatable draw), value (a
                creature that draws when it enters)
    spell       everything else, by mana value

These are plain text rules, so they get some cards wrong. Every card's kind
and the rule that picked it go into classification.csv; to fix one, add a
line to an overrides file:

    Brokers Hideout = land tapped fetch
    Smothering Tithe = rock
    Esper Sentinel = spell

and pass it with --overrides. Kinds: land, sol, rock, dork, growth,
cultivate, cantrip, draw2, draw3, engine, value, spell. Land flags: tapped,
fetch.
"""
import re

KINDS = ("land", "sol", "rock", "dork", "growth", "cultivate", "cantrip", "draw2", "draw3",
         "engine", "value", "spell")
RAMP = ("sol", "rock", "dork", "growth", "cultivate")
DRAW = ("cantrip", "draw2", "draw3", "engine", "value")
PERMANENT = ("Artifact", "Creature", "Enchantment", "Planeswalker", "Battle")

MANA_ABILITY = re.compile(r"\{t\}(?:, [^:\n]*)?:[^\n.]*\badd\b")
LAND_SEARCH = re.compile(r"search your library for [^.]*\b(lands?|forest|plains|island|swamp|mountain)\b")
YOU_DRAW = re.compile(r"(?:\b(?:you|target player|each player) draws|\bdraw) "
                      r"(?:a card|two cards|three cards|x cards|cards|that many|an additional)")


def text_of(card):
    """Oracle text, lowercase, with the card's own name as 'this' and the
    reminder text in parentheses dropped (Dredge's "if you would draw a
    card" isn't card draw)."""
    text = re.sub(r"\s*\([^)]*\)", "", card["oracle_text"].lower())
    for name_part in [card["name"]] + card["name"].split(" // "):
        name_part = name_part.lower().strip()
        if name_part:
            text = text.replace(name_part, "this")
            short_name = name_part.split(",")[0]       # "Kaya" for "Kaya, Geist Hunter"
            if len(short_name) > 3:
                text = text.replace(short_name, "this")
    return text


def sentences(text):
    return [sentence.strip() for sentence in re.split(r"[.\n]", text) if sentence.strip()]


def free_land_search(text):
    """True when a land finds another land for no mana: Evolving Wilds,
    Misty Rainforest, Brokers Hideout. Urza's Cave or Myriad Landscape ({2}
    or {3} to search) are a later mana sink, not a fetch the turn you play it."""
    for line in text.split("\n"):
        search = LAND_SEARCH.search(line)
        if not search:
            continue
        before = line[:search.start()]
        if ":" not in before:
            return True                      # a trigger: "When this land enters, ..."
        cost = before[:before.index(":")]
        return not re.search(r"\{(?!t\})[^}]+\}", cost)   # any mana symbol but {T}
    return False


def abilities(text):
    """One string per ability: a line, with a modal card's bullet choices
    joined to the line that offers them (Black Market Connections)."""
    result = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if line.startswith("\u2022") and result:
            result[-1] += "\n" + line
        else:
            result.append(line)
    return result


def lasting_mana(text):
    """True when a {T} mana ability can be used every turn on most spells.
    Not: sacrificing something for it (Generator Servant, Orcish Lumberjack:
    a one-shot burst), or mana for one kind of spell (Flamebraider: Elementals
    only; Heartwood Crafter: not from your hand). Creature-only mana (Somberwald
    Sage) still counts: most of a deck's spells can use it."""
    for ability in abilities(text):
        if not MANA_ABILITY.search(ability):
            continue
        cost = ability.split(":")[0]
        if "sacrifice" in cost:
            continue
        if re.search(r"spend this mana only to cast (?!creature spells)|"
                     r"can't be spent to cast spells from your hand", ability):
            continue
        return True
    return False


def land_flags(card):
    """(tapped, fetch, why) for a land."""
    text = text_of(card)
    fetch = free_land_search(text)
    tapped = False
    why = "untapped land"
    for sentence in sentences(text):
        if "onto the battlefield tapped" in sentence and not fetch:
            continue                         # a land it finds later, for mana
        if ("enters tapped" in sentence or "enters the battlefield tapped" in sentence
                or "onto the battlefield tapped" in sentence):
            if "unless" in sentence or "if you don't" in sentence or "if you do not" in sentence:
                why = "enters tapped only if a condition fails (counted untapped)"
                continue
            if sentence.startswith(("creatures", "permanents", "artifacts", "lands your opp")):
                continue
            tapped = True
            why = ("enters tapped" if "onto the battlefield" not in sentence
                   else "fetches a land tapped")
    if fetch and not tapped:
        why = "fetchland"
    return tapped, fetch, why


def classify_card(card):
    """{"kind", "tapped", "fetch", "why"} for one card."""
    type_line = card["type_line"]
    front_type = card["faces"][0]["type_line"] if card.get("faces") else type_line
    mana_value = int(card["cmc"])
    text = text_of(card)
    result = {"kind": "spell", "tapped": False, "fetch": False, "why": "other spell"}

    is_land = "Land" in front_type
    if not is_land and card.get("layout") == "modal_dfc" \
            and "Land" in type_line.split(" // ")[-1]:
        is_land = True
        result["why"] = "spell // land, counted as a land"
    if is_land:
        tapped, fetch, why = land_flags(card)
        result.update(kind="land", tapped=tapped, fetch=fetch)
        if result["why"] == "other spell":
            result["why"] = why
        return result

    is_creature = "Creature" in front_type
    is_artifact = "Artifact" in front_type
    is_permanent = any(card_type in front_type for card_type in PERMANENT)
    taps_for_mana = lasting_mana(text)
    is_instant_or_sorcery = "Instant" in front_type or "Sorcery" in front_type

    # Ramp
    if taps_for_mana and is_artifact and not is_creature:
        makes_two = re.search(r"add \{c\}\{c\}|add \{[wubrgc]\}\{[wubrgc]\}|add two", text)
        if mana_value <= 1 and makes_two:
            return dict(result, kind="sol", why="1-mana rock that makes two")
        if mana_value <= 4:
            return dict(result, kind="rock", why="mana rock")
    if taps_for_mana and is_creature and mana_value <= 2:
        return dict(result, kind="dork", why="mana creature")
    if taps_for_mana and is_creature and mana_value <= 4:
        return dict(result, kind="rock", why="3- or 4-mana mana creature (counted like a rock)")
    if re.search(r"enchant (land|forest|plains|island|swamp|mountain)", text) \
            and re.search(r"adds? an additional|additional \{", text):
        return dict(result, kind="dork", why="land aura that adds mana")
    # Land ramp: cheap, and not a swap (Crop Rotation sacrifices a land to cast).
    if is_instant_or_sorcery and LAND_SEARCH.search(text) and "onto the battlefield" in text \
            and mana_value <= 4 \
            and not re.search(r"sacrifice an? (?:\w+ )?land|return [^.]*lands? you control", text):
        if re.search(r"(up to )?two (basic )?land", text) or "two basic" in text:
            return dict(result, kind="cultivate", why="land ramp, two lands")
        return dict(result, kind="growth", why="land ramp")
    if is_instant_or_sorcery and mana_value <= 4 \
            and "put a land card from your hand onto the battlefield" in text:
        return dict(result, kind="growth", why="land ramp (an extra land from your hand)")
    # A permanent that fetches a land when it enters or when you sacrifice it
    # (Sakura-Tribe Elder, Wood Elves); not a later trigger (Kodama of the West Tree).
    fetching = [ability for ability in abilities(text)
                if LAND_SEARCH.search(ability) and "onto the battlefield" in ability
                and (re.match(r"when this (?:\w+ )?enters", ability)
                     or re.match(r"sacrifice this[^:]*:", ability))]
    if is_permanent and mana_value <= 4 and fetching:
        if re.search(r"(up to )?two (basic )?land", fetching[0]):
            return dict(result, kind="cultivate", why="land ramp, two lands (a permanent)")
        return dict(result, kind="growth", why="land ramp (a permanent that fetches a land)")

    # Draw. Looting (draw then discard) and one-shot "sacrifice: draw" don't count,
    # and neither does drawing as a trigger's condition ("Whenever you draw a
    # card, each opponent mills two": Psychic Corrosion).
    # The trigger word stays: Faerie Mastermind's "Whenever an opponent draws
    # their second card each turn, you draw a card" still draws every turn.
    text = re.sub(r"\b(whenever|when|if|each time)\b([^,.\n]*),",
                  lambda clause: clause.group(1) + re.sub(r"\bdraws?\b", "[draw]", clause.group(2))
                  + ",", text)
    text = "".join(sentence for sentence in re.split(r"(?<=[.\n])", text)
                    if not ("discard" in sentence and "draw" in sentence)
                    and not re.search(r"sacrifice (this|it)[^:\n]*:[^\n]*draw", sentence))
    if is_instant_or_sorcery:
        # A draw inside quotes is an ability the spell hands to a creature for
        # a turn (Unnatural Moonrise), not a draw from casting it.
        text = re.sub(r'"[^"]*"', "", text)
        if re.search(r"\bdraws? (three|x|four|five|seven) cards|\bdraws? cards equal to", text):
            return dict(result, kind="draw3", why="draws three or more")
        if re.search(r"\bdraws? two cards", text):
            return dict(result, kind="draw2", why="draws two")
        if re.search(r"\bput (?:three|four) of them into your hand", text):
            return dict(result, kind="draw3", why="puts three cards into your hand")
        if re.search(r"\bput two of them into your hand", text):
            return dict(result, kind="draw2", why="puts two cards into your hand")
        if YOU_DRAW.search(text) and mana_value <= 2:
            return dict(result, kind="cantrip", why="cheap spell that draws a card")
    if is_permanent:
        # Read ability by ability: the trigger and the draw must be the same
        # ability (The Master of Lake-town's "whenever" doesn't draw).
        draw_abilities = [ability for ability in abilities(text) if YOU_DRAW.search(ability)]
        if any(re.search(r"\bwhenever\b|\bat the beginning of\b|\{[^}]+\}[^:]*:", ability)
               for ability in draw_abilities):
            return dict(result, kind="engine", why="draws more than once")
        if is_creature and any(re.search(r"when (this|it)( \w+)? enters", ability)
                               for ability in draw_abilities):
            return dict(result, kind="value", why="creature that draws when it enters")
    return result


def apply_override(entry, spec):
    words = spec.lower().replace(",", " ").split()
    if not words or words[0] not in KINDS:
        raise SystemExit(f"Override {spec!r}: kind must be one of {', '.join(KINDS)}")
    entry.update(kind=words[0], tapped="tapped" in words, fetch="fetch" in words,
                 why="override")


def read_overrides(path):
    overrides = {}
    if not path:
        return overrides
    with open(path, encoding="utf-8-sig") as overrides_file:
        for line in overrides_file:
            line = line.split("#")[0].strip()
            if "=" in line:
                name, spec = line.rsplit("=", 1)
                overrides[name.strip().lower()] = spec.strip()
    return overrides


def can_command(card):
    type_line = card["type_line"]
    return (("Legendary" in type_line and "Creature" in type_line)
            or "can be your commander" in card["oracle_text"])


# Commanders that change the deck-building rules (the Rulebreakers, so far).
# Each sentence that mentions "a deck with this commander", "is your commander"
# or "deck size" is read piece by piece; a piece no pattern explains makes the
# rule "unknown", and then the color check is skipped instead of guessing.
DECK_RULE_SENTENCE = re.compile(
    r"[^.]*\b(?:a deck with this commander|is your commander|deck size)\b[^.]*")
ANY_COLOR_CARDS = re.compile(
    r"can have ((?:[\w-]+ )+?)cards(?: with mana value (\d+) or (greater|less))? "
    r"of any color identity")
EXTRA_COLOR = re.compile(
    r"the color identity of ((?:[\w-]+ )+?)cards in your deck can include (one|two) "
    r"colors? of your choice not in your commander's color identity")
FILLER = {"rulebreaker", "a", "deck", "with", "this", "commander", "can", "have", "and",
          "your", "if", "is", "the", "—", "-", "deck's", "also"}


def card_kinds(words):
    """'artifact creature and equipment' -> [['artifact', 'creature'], ['equipment']]:
    a card fits if every word of one group is in its type line."""
    return [group.split() for group in re.split(r"\s*(?:,|\band\b|\bor\b)\s*", words.strip())
            if group]


def fits(card, kinds):
    type_line = card["type_line"].split(" // ")[0].lower()
    type_words = set(re.findall(r"[\w-]+", type_line))
    singular = {word[:-1] for word in type_words if word.endswith("s")}
    return any(all(word in type_words or word in singular or word.rstrip("s") in type_words
                   for word in group) for group in kinds)


def deck_rules(commander_cards):
    """What the commander(s) change about deck building: {"any_lands",
    "any_basics", "any_color" [(kinds, mana value test)], "extra_color"
    [(kinds, how many)], "no_max_size", "said" [plain-language lines],
    "unknown" [sentences this code can't read]}."""
    rules = {"any_lands": False, "any_basics": False, "any_color": [], "extra_color": [],
             "no_max_size": False, "said": [], "unknown": []}
    for card in commander_cards:
        text = card["oracle_text"].lower().replace(card["name"].lower(), "this commander")
        for sentence in DECK_RULE_SENTENCE.findall(text):
            if "can be your commander" in sentence and "deck" not in sentence:
                continue
            rest = sentence
            if re.search(r"can have any land cards", rest):
                rules["any_lands"] = True
                rules["said"].append(f"{card['name']}: lands of any color are legal")
                rest = re.sub(r"can have any land cards", " ", rest)
            if re.search(r"(?:can have )?any basic land cards", rest):
                rules["any_basics"] = True
                rules["said"].append(f"{card['name']}: basic lands of any color are legal")
                rest = re.sub(r"(?:can have )?any basic land cards", " ", rest)
            for match in ANY_COLOR_CARDS.finditer(rest):
                kinds = card_kinds(match.group(1))
                mana_value = int(match.group(2)) if match.group(2) else None
                at_least = match.group(3) != "less"
                rules["any_color"].append((kinds, mana_value, at_least))
                limit = (f" with mana value {mana_value} or {match.group(3)}"
                         if mana_value is not None else "")
                rules["said"].append(f"{card['name']}: {match.group(1).strip()} cards{limit} "
                                     f"of any color are legal")
            rest = ANY_COLOR_CARDS.sub(" ", rest)
            for match in EXTRA_COLOR.finditer(rest):
                rules["extra_color"].append((card_kinds(match.group(1)),
                                             1 if match.group(2) == "one" else 2))
                more = "one more color" if match.group(2) == "one" else "two more colors"
                rules["said"].append(f"{card['name']}: {match.group(1).strip()} cards may have "
                                     f"{more} of your choice")
            rest = EXTRA_COLOR.sub(" ", rest)
            if "has no maximum deck size" in rest:
                rules["no_max_size"] = True
                rules["said"].append(f"{card['name']}: no maximum deck size")
                rest = rest.replace("has no maximum deck size", " ")
            leftover = [word for word in re.findall(r"[\w'—-]+", rest) if word not in FILLER]
            if leftover:
                rules["unknown"].append(f"{card['name']}: {sentence.strip()}")
    return rules


def outside_colors(entries, cards, commander, rules=None):
    """Names of the cards whose color identity isn't the commander's, after
    any rule the commander adds (see deck_rules). Returns [] when a rule
    can't be read: better no warning than a wrong one."""
    allowed = set()
    for name in commander:
        if name not in cards:
            return []
        allowed |= set(cards[name].get("color_identity", []))
    rules = rules or deck_rules([cards[name] for name in commander])
    if rules["unknown"]:
        return []

    def exempt(entry):
        card = cards[entry["listed_as"]]
        front = card["type_line"].split(" // ")[0]
        if rules["any_lands"] and "Land" in front:
            return True
        if rules["any_basics"] and front.startswith("Basic Land"):
            return True
        for kinds, mana_value, at_least in rules["any_color"]:
            if fits(card, kinds) and (mana_value is None
                                      or (entry["mv"] >= mana_value if at_least
                                          else entry["mv"] <= mana_value)):
                return True
        return False

    outside = [entry for entry in entries
               if not set(entry["card_colors"]) <= allowed and not exempt(entry)]
    # "One color of your choice" for some kinds of cards (Tolabow): choose the
    # extra color(s) most of those cards need, as the deck's builder would have.
    for kinds, how_many in rules["extra_color"]:
        candidates = [entry for entry in outside if fits(cards[entry["listed_as"]], kinds)]
        need = {}
        for entry in candidates:
            for color in set(entry["card_colors"]) - allowed:
                need[color] = need.get(color, 0) + entry["qty"]
        chosen = set(sorted(need, key=lambda color: (-need[color], color))[:how_many])
        outside = [entry for entry in outside if not (
            entry in candidates and set(entry["card_colors"]) <= allowed | chosen)]
    return [entry["name"] for entry in outside]


def find_commander(parsed, cards, named=None):
    """Names of the commander(s): --commander, a Commander header, or a
    block of one or two legendary cards set apart by blank lines (the last
    such block, since Moxfield puts the commander at the end)."""
    if named:
        return named
    if parsed["commander"]:
        return parsed["commander"]
    blocks = parsed["blocks"]
    if len(blocks) > 1:
        for block in reversed(blocks):
            if sum(quantity for quantity, _ in block) <= 2 and all(
                    name in cards and can_command(cards[name]) for _, name in block):
                return [name for _, name in block]
    return []


def build(parsed, cards, commander, overrides=None):
    """Classify the 99 (or 98) and return (entries, profile)."""
    overrides = overrides or {}
    entries = []
    for block in parsed["blocks"]:
        for quantity, name in block:
            if name in commander or name not in cards:
                continue
            card = cards[name]
            entry = {"name": card["name"], "listed_as": name, "qty": quantity,
                     "mv": int(card["cmc"]), "card_colors": card.get("color_identity", [])}
            entry.update(classify_card(card))
            spec = overrides.get(name.lower()) or overrides.get(card["name"].lower())
            if spec:
                apply_override(entry, spec)
            entries.append(entry)
    return entries, profile(entries, [cards[name] for name in commander if name in cards])


def profile(entries, commanders):
    """The deck as counts of each kind: what run_sims.run_all reads."""
    def count(kind):
        return sum(entry["qty"] for entry in entries if entry["kind"] == kind)

    lands = [entry for entry in entries if entry["kind"] == "land"]
    curve = {}
    nonland_values = []
    for entry in entries:
        if entry["kind"] == "land":
            continue
        nonland_values += [entry["mv"]] * entry["qty"]
        if entry["kind"] == "spell":
            mana_value = min(8, max(1, entry["mv"]))
            curve[mana_value] = curve.get(mana_value, 0) + entry["qty"]
    commander_cost = max((int(card["cmc"]) for card in commanders), default=None)
    colored_pips = max((len(re.findall(r"\{[WUBRG](?:/[WUBRGP])?\}", card["mana_cost"]))
                        for card in commanders), default=1)
    deck = {
        "cards": sum(entry["qty"] for entry in entries),
        "lands": sum(entry["qty"] for entry in lands),
        "tapped": sum(entry["qty"] for entry in lands if entry["tapped"]),
        "fetches": sum(entry["qty"] for entry in lands if entry["fetch"]),
        "sol": count("sol"), "rocks": count("rock"), "dorks": count("dork"),
        "growth": count("growth"), "cult": count("cultivate"),
        "cantrip": count("cantrip"), "draw2": count("draw2"), "draw3": count("draw3"),
        "engine": count("engine"), "value": count("value"),
        "avg": sum(nonland_values) / len(nonland_values) if nonland_values else 0.0,
        "curve": curve,
        "commander": commander_cost if commander_cost is not None else 4,
        "commander_known": commander_cost is not None,
        "commander_names": [card["name"] for card in commanders],
        "pips": max(1, colored_pips),
    }
    deck["ramp"] = sum(deck[kind] for kind in ("sol", "rocks", "dorks", "growth", "cult"))
    deck["draw"] = sum(deck[kind] for kind in ("cantrip", "draw2", "draw3", "engine", "value"))
    return deck


def fit_to(deck, size=99):
    """The same deck shrunk to `size` cards, keeping each kind's share (for
    decks bigger than the sims' 99-card library, like Whtz, the
    Bibliophile's 200+). Counts are rounded so they still add up to `size`.
    One card over is left alone: the sims cope with it, and it's usually a
    commander left in the list."""
    if deck["cards"] <= size + 1:
        return deck
    groups = {kind: deck[kind] for kind in ("lands", "sol", "rocks", "dorks", "growth", "cult",
                                             "cantrip", "draw2", "draw3", "engine", "value")}
    groups.update({("curve", mana_value): count for mana_value, count in deck["curve"].items()})
    exact = {key: count * size / deck["cards"] for key, count in groups.items()}
    fitted = {key: int(share) for key, share in exact.items()}
    for key in sorted(exact, key=lambda key: fitted[key] - exact[key])[:size - sum(fitted.values())]:
        fitted[key] += 1                     # largest remainders round up
    small = dict(deck, cards=size, fitted_from=deck["cards"],
                 curve={key[1]: count for key, count in fitted.items()
                        if isinstance(key, tuple) and count},
                 **{key: count for key, count in fitted.items() if not isinstance(key, tuple)})
    for flag in ("tapped", "fetches"):
        small[flag] = min(small["lands"], round(deck[flag] * small["lands"] / deck["lands"])
                          if deck["lands"] else 0)
    small["ramp"] = sum(small[kind] for kind in ("sol", "rocks", "dorks", "growth", "cult"))
    small["draw"] = sum(small[kind] for kind in ("cantrip", "draw2", "draw3", "engine", "value"))
    return small
