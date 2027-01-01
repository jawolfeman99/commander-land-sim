"""Names the mana a card makes that the sims have no card for.

Those are rituals and Treasure, lands that make two or more mana, extra land
drops, lands from the graveyard, and mana you keep. The sims play such cards
as plain spells or plain lands, and the notes say so (see notes.py).

Typical use:

    extra_mana.one_shot_mana(text, front_type)     # "" if it makes none
    extra_mana.land_mana(text)
"""

import re

from modules import (
    cardtext,
    discounts,
    free_cards,
    keywords,
    mana_sinks,
    ramp_cards,
)

# Tokens someone else gets: "Its controller creates two Treasure tokens" (An
# Offer You Can't Refuse), "Target opponent creates", "destroy target permanent
# an opponent controls. They create" (Vraska, the Cutting Glare). Not "that
# player", who can be you.
THEIR_TOKENS = re.compile(
    r"\b(?:its controller|opponent|opponent controls\. they) (?:may )?"
    r"creates? [^.\n]*"
)


TREASURE = re.compile(r"\bcreates? [^.]*\btreasure tokens?\b")


MANA_TOKENS = re.compile(
    r"\bcreates? [^.]*"
    rf"\b({keywords.one_of(keywords.Does.MANA_TOKEN)}) tokens?\b"
)


LANDER = re.compile(r"\bcreate \w+ lander tokens?")


LANDCYCLING = re.compile(
    r"\b(?:basic )?(?:land|plains|island|swamp|mountain|forest|desert)"
    r"cycling\b"
)


ONE_SHOT_TYPES = ("Instant", "Sorcery")


# "You don't lose unspent green mana as steps and phases end" (Omnath, Locus of
# Mana), "If you would lose unspent mana, that mana becomes colorless instead"
# (Kruphix, God of Horizons). For one turn, it's no more to spend later (The
# Last Agni Kai).
KEEPS_MANA = re.compile(
    r"(?<!until end of turn, )\b(?:you|players) (?:don't|would) lose unspent\b"
)


def kept_mana(text: str) -> str:
    """Names mana you can save up: the sims lose what a turn leaves unused."""
    if KEEPS_MANA.search(text):
        return "keeps the mana you don't spend, which the sims lose"
    return ""


# Amulet of Vigor, Spelunking, Gond Gate. Lands that enter tapped cost their
# mana that turn in the sims.
UNTAPS_LANDS = re.compile(
    r"\bwhenever a (?:permanent|land) you control enters tapped, "
    # Tiller Engine has you choose between that and tapping theirs.
    r"(?:untap it|choose one \u2014\n\u2022 untap that land)"
    r"|\b(?:(?:lands|gates) you control|other permanents) enter untapped"
)


LANDCYCLES = "can be cycled for a land"


# What a spell leaves behind to make mana turn after turn: Genesis Effect's land
# "with "{T}: Add one mana of any color"", Fire Nation Attacks's firebending
# Soldiers. An Eldrazi Spawn is used up.
_LASTING_MANA = re.compile(
    r"\"\{t\}: add [^\"]*\""
    r"|\bcreates? [^.\n]*\btokens? [^.\n]*\bwhenever [^.\n]*\badd [^.\n]*"
)


# As much as something else: Sacrifice's "add an amount of {B} equal to the
# sacrificed creature's mana value", Mana Seism's "add that much {C}".
_ADDS_AS_MUCH = re.compile(r"\badd (?:an amount of|that much) \{")


def one_shot_mana(text: str, front_type: str) -> str:
    """Names mana the sims can't spend: rituals, Treasure, cost reducers."""
    if any(word in front_type for word in ONE_SHOT_TYPES):
        once = _LASTING_MANA.sub("", text)
        if cardtext.mana_made(once) or _ADDS_AS_MUCH.search(once):
            return "makes one-shot mana (a ritual)"
    text = THEIR_TOKENS.sub("", text)
    if TREASURE.search(text):
        return "makes Treasure"
    if token := MANA_TOKENS.search(text):
        return f"makes {token[1].title()} tokens for mana"
    if LANDCYCLING.search(text):
        return LANDCYCLES
    if discounts.makes_cheaper(text):
        return CHEAPER_SPELLS
    return ""


# Lands from the graveyard: back onto the battlefield (Splendid Reclamation),
# to your hand (Life from the Loam) or played from there (Crucible of Worlds).
LANDS_BACK = re.compile(
    r"\breturns? [^.]*\bland cards?\b[^.]*\bfrom (?:your|their) graveyard"
    rf"|\bplay {free_cards.ONLY_LANDS} from your graveyard"
)


CHEAPER_SPELLS = "makes spells cheaper"
EXTRA_LANDS = "plays extra lands, which the sims don't"
FINDS_LANDS = "finds lands in a way the sims don't play"


# Everyone finds some, you too: New Frontiers, Veteran Explorer.
EVERYONE_FINDS_LANDS = re.compile(
    r"\b(?:each (?:player|friend)|target players)\b[^.\n]*"
    r"\bsearch(?:es)? their library for [^.\n]*"
    rf"{free_cards.LAND_CARD.pattern}"
    r"[^.\n]*\bonto the battlefield"
)


# Another land each turn, from your hand: Walking Atlas, Terrain Generator.
LAND_FROM_HAND = re.compile(
    r"\bput a (?:basic )?land card from your hand onto the battlefield"
)


# A land named first and put into play after: "Reveal cards ... until you
# reveal a land card. Put that card onto the battlefield tapped" (The
# Regalia), "If it's a land card, you may put it onto the battlefield"
# (Thrasios, Triton Hero). "Puts all land cards revealed this way onto the
# battlefield" (Clear the Land) is everyone, you included.
LAND_THEN_PLAYED = re.compile(
    r"\b(?:reveal|exile)s? an? (?:basic )?land card\. "
    r"(?:if you do, )?(?:you may )?put (?:that card|it) onto the battlefield"
    # Omenpath Journey exiles five of them first, and has one a turn.
    r"|\bsearch your library for [^.]*\bland cards?\b[^.]*, exile them\b"
    r"(?s:.)*\bexiled with this\b[^.]*\bput it onto the battlefield"
    r"|\beach player reveals [^.]*\bputs all land cards revealed this way onto "
    r"the battlefield"
    r"|\bif (?:it's|that card is) an? (?:basic )?land(?: card)?, "
    r"(?:you may )?put (?:it|that card) onto the battlefield"
    # Every land you mill (Hedge Shredder).
    r"|\bland cards are put into your graveyard from your library, put them "
    r"onto the battlefield"
    # Galadriel of Lothl\u00f3rien.
    r"|\bif a land card is revealed this way, put it onto the battlefield"
)


# The same from someone else's library (Sm\u00e9agol, Helpful Guide).
THEIR_LAND_PLAYED = re.compile(
    r"\breveal a land card\. put that card onto the battlefield "
    r"(?:tapped )?under your control\b"
)


def plays_found_land(text: str) -> str:
    """Says if some rules text puts a land it comes across into play."""
    if THEIR_LAND_PLAYED.search(text):
        return FINDS_LANDS
    found = LAND_THEN_PLAYED.search(text)
    if found and not cardtext.someone_else(text, found.start()):
        return FINDS_LANDS
    return ""


# An untap you get again and again for no mana: Kiora's Follower's "{T}: Untap
# another target permanent", Ral Zarek's "+1: Tap target permanent, then untap
# another". Not Twiddle or Captain of the Mists, which spend the mana they make,
# nor what another player untaps (Curse of Inertia).
UNTAPS_AGAIN = (
    r"(?:^[^:{\n]*\{t\}[^:{\n]*:|^(?:\+\d+|0):|\bwhenever|\bat the )"
    r"(?:(?!\bplayer may\b)[^.\n])*\buntap "
)


# Everything but your lands, on your own turn: Dramatic Reversal, Paradox
# Engine, Blinkmoth Infusion, or one at a time (Tezzeret the Seeker, Thistledown
# Players). Not at your turn's end (Unstoppable Plan) or in someone else's
# (Unwinding Clock, Stinging Lionfish), when there's no mana to spend.
UNTAPS_ROCKS = re.compile(
    r"^(?!at the beginning of your end step\b"
    r"|[^\n]*\bduring each opponent's turn\b)[^\n]*"
    r"\buntap all (?:nonland permanents|artifacts)\b"
    r"(?![^.\n]*\bduring each other player's untap step\b)"
    r"|^(?!at the beginning of your end step\b"
    r"|[^\n]*\bduring each opponent's turn\b)[^\n]*?"
    rf"{UNTAPS_AGAIN}(?:up to )?(?:{cardtext.COUNT} )?(?:other )?target "
    r"(?:nonland permanents?|artifacts?)\b(?! creature| an opponent controls)",
    re.M,
)


def rock_mana(text: str) -> str:
    """Says if some rules text makes mana by untapping your mana rocks."""
    if UNTAPS_ROCKS.search(text):
        return "makes mana by untapping your mana rocks"
    return ""


UNTAPS_ONE_LAND = re.compile(r"\buntap target land\b")


def land_mana(text: str) -> str:
    """Names mana from lands the sims don't play: found, untapped, extra."""
    # Lands found some other way: Sword of the Animist on each attack,
    # Knight of the White Orchid when behind. Land ramp the sims play already
    # (Rampant Growth) was sorted as such before this. Sword of Hearth and Home
    # finds one, then says "Put both cards onto the battlefield"; Elemental
    # Teachings has an opponent choose first.
    if re.search(
        rf"search your library for [^.\n]*{free_cards.LAND_CARD.pattern}"
        r"(?:[^.\n]*\.(?: an opponent chooses [^.\n]*\.)? put\b)?"
        r"[^.\n]*onto the battlefield",
        text,
    ):
        return FINDS_LANDS
    if EVERYONE_FINDS_LANDS.search(text):
        return FINDS_LANDS
    # Wakeroot Elemental pays five mana to untap one land, and make it a 5/5.
    text = "\n".join(
        line
        for line in text.split("\n")
        if not (UNTAPS_ONE_LAND.search(line) and mana_sinks.sink(line))
    )
    # Garruk Wildspeaker's "+1: Untap two target lands" is two mana a turn, and
    # so is Nissa, Genesis Mage's "up to two target creatures and up to two
    # target lands".
    # Frantic Search's "Untap up to three lands" pays for itself.
    if re.search(
        r"\buntap (?:[^.,\n]*\btarget creatures? and )?(?:up to )?(?:"
        + cardtext.COUNT
        + r" )?target (?:basic |snow )?(?:lands?|forests?|plains|"
        r"islands?|swamps?|mountains?)\b|\buntap all lands you control\b"
        # Teferi, Temporal Archmage's four permanents can all be lands.
        rf"|\buntap up to {cardtext.COUNT} (?:lands?|target permanents)\b",
        text,
    ):
        return "makes mana by untapping lands"
    if re.search(
        UNTAPS_AGAIN + r"(?:"
        # Avatar Kyoshi: "earthbend 8, then untap that land".
        r"that land\b"
        # Estrid, the Masked's "+2: Untap each enchanted permanent you control",
        # Jorn, God of Winter's snow ones: lands, in a deck built for it.
        r"|each (?:enchanted|snow) permanent you control\b"
        r"|(?:up to )?(?:"
        + cardtext.COUNT
        + r" )?(?:other )?target (?:(?:artifact|creature|enchantment|snow"
        r"|tapped)(?:, or |, | or | ))*"
        r"(?:permanents?|lands?|forests?|plains|islands?|swamps?|mountains?"
        r"|gates?)\b)"
        # Early Harvest, Llanowar Druid, Awakening. Not only in someone else's
        # turn, when there's little to spend it on (Prophet of Kruphix).
        r"|\buntaps? all (?:[a-z]+ (?:and )?)*?"
        r"(?:lands|forests|plains|islands|swamps|mountains)\b"
        r"(?![^.\n]*\bduring each other player's untap step\b)"
        # Turnabout.
        r"|\bchoose [^.\n]*\bland\b[^\n]*\buntap all tapped permanents of "
        r"that type\b",
        text,
        re.M,
    ):
        return "makes mana by untapping lands"
    # More land drops (Azusa, Burgeoning, Sakura-Tribe Scout) and Lander
    # tokens (a basic land later, for {2}).
    if re.search(
        r"\bplay an additional land"
        rf"|\bplay (?:up to )?(?!x\b){cardtext.COUNT} additional lands"
        # Fastbond. Not X more, for the X you sacrificed (Nahiri's
        # Lithoforming).
        r"|\bplay any number of (?:additional )?lands"
        rf"|{LAND_FROM_HAND.pattern}",
        text,
    ):
        return EXTRA_LANDS
    if LANDER.search(text):
        return "makes Lander tokens (a land later)"
    # Overlord of the Hauntwoods' Everywhere, Jyoti's Forest Dryads.
    # Rebuild the City copies a land three times.
    if re.search(
        r"\bcreates? [^.\n]*\bland (?:creature )?tokens?\b"
        r"|\bchoose target land\. create [^.\n]*\btokens? [^.\n]*"
        r"\bcop(?:y|ies) of it\b",
        text,
    ):
        return "makes land tokens"
    # Copy Land. A land that does (Vesuva) is one already.
    if re.search(r"\benter as a copy of any land\b", text):
        return "becomes a copy of a land"
    if UNTAPS_LANDS.search(text):
        return "untaps lands that enter tapped, which the sims don't"
    for sentence in cardtext.sentences(text):
        found = re.search(
            # Any kind of land: Nine-Fingers Keene puts a Gate card.
            r"\bput (?:any number of|up to \w+|\w+) "
            rf"{free_cards.LAND_CARD.pattern}[^.]* onto the battlefield",
            sentence,
        )
        if found and not cardtext.someone_else(sentence, found.start()):
            # From your hand, they're lands you have (Patron of the Moon).
            return EXTRA_LANDS if " hand" in found[0] else FINDS_LANDS
    if LANDS_BACK.search(text):
        return "gets lands back from your graveyard, which the sims don't play"
    return ""


# "Enchanted permanent is a colorless land with "{T}: Add {C}" and loses all
# other card types and abilities" (Imprisoned in the Moon): it's removal, and
# the mana goes to whoever has the permanent, seldom you. Alpine Moon does that
# to "lands your opponents control".
TAKES_ABILITIES = re.compile(
    r"^.*\b(?:enchanted|target|your opponents control) [^.\n]*"
    r"\bloses? all\b[^.\n]*\babilities\b.*$",
    re.M,
)


def other_mana(text: str) -> str:
    """Names any other mana a card makes that the sims don't play."""
    text = TAKES_ABILITIES.sub("", text)
    # Any other mana: an ability (Lotus Petal, Lion's Eye Diamond, a Spirit
    # Guide from your hand) or a trigger (Carpet of Flowers). Not a filter
    # or a land that taps for another color: no more mana than before.
    if not ramp_cards.only_fixes_colors(text) and re.search(
        # "Adds" too: Gauntlet of Power's "its controller adds an additional
        # one mana", Tangleroot's "that player adds {G}".
        r"\badds? (?:\{|(?:"
        + cardtext.COUNT
        + r" )?(?:mana\b|\{)|an amount of|an additional"
        # Avatar Roku's "add six {R}"; Sakiko's "add that much {G}".
        r"|(?:twice )?that much (?:mana\b|\{))"
        # Your creatures tap for mana too: Ashaya, Life and Limb.
        r"|\bare (?:[^.\n]* )?forest lands in addition to\b"
        # Doubling Cube.
        r"|\bdouble the amount of [^.\n]*\bmana\b"
        # Nyxbloom Ancient: "it produces three times as much of that mana
        # instead".
        r"|\bproduces? (?:twice|\w+ times) as much\b",
        text,
    ):
        return "makes mana in a way the sims don't play"
    return ""
