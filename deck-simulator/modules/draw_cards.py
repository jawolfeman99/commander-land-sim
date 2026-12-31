"""Sorts card draw: cantrips, draw spells, draw engines and value creatures.

classify_card (cardsort) asks these rules after the ramp rules. draw_text
first rewrites the text so only real card draw is left (looting, drawing as
a trigger's condition, put-backs and "sacrifice this: draw" are netted out);
then sort_draw counts what's left: a spell that draws two or three, a
permanent that keeps drawing (an engine), a creature that draws when it
enters (value).

Typical use:

    draw_cards.cards_drawn("draw two cards.")  # 2
"""

import re

from modules import card_types, cardtext, keywords, luck

# The top card of your library put into your hand: a draw in all but name
# (Necropotence, Ad Nauseam, Dark Confidant).
TOP_TO_HAND = re.compile(
    r"top card of your library[^.]*\.?[^.]*\binto your hand"
    # Teferi, Temporal Archmage: "Look at the top two cards of your
    # library. Put one of them into your hand and the other on the bottom"
    # Pillage the Bog's "look at the top X cards of your library, where X is
    # twice the number of lands you control", too.
    # Court Hussar says it in one sentence: "of your library, then put one".
    # Browse has only a comma: "of your library, put one of them".
    # Symbiote Spider-Man: "look at that many cards from the top of your
    # library. Put one of them into your hand".
    r"|(?:top \w+ cards|that many cards from the top) of your library"
    r"(?:, where x is [^.]*)?(?:\. |, (?:then )?)"
    # Polygraph Orb puts two there, The Mana Rig up to two, and Codecracker
    # Hound "one into your hand and the other into your graveyard". Choco,
    # Seeker of Paradise says "you may put one of them".
    rf"(?:you may )?put (?:a card|(?:up to )?{cardtext.COUNT})(?: of them)? "
    r"into your hand"
    # Coiling Oracle: "Reveal the top card of your library. If it's a land
    # card, put it onto the battlefield. Otherwise, put that card into your
    # hand." Either way you get a card.
    r"|top card of your library\. if it's a land card,[^.]*\. [^.]*"
    r"\binto your hand"
    # So does any other way to use it at once, if it's your hand otherwise:
    # Rashmi, Eternities Crafter's "You may cast it ... If you don't cast it,
    # put it into your hand". Not when it can be lost: Sin Prodder's "any
    # opponent may have you put that card into your graveyard".
    # So does digging for one: Songbirds' Blessing's "until you reveal an Aura
    # card. You may put that card onto the battlefield. If you don't, put it
    # into your hand".
    r"|(?:top card of your library"
    r"|\bfrom the top of your library until you (?:reveal|exile) an? "
    r"[^.\n]*\bcard)\."
    r"(?: (?![^.\n]*\b(?:(?:opponent|player) may|graveyard)\b)[^.\n]*\.){1,3}"
    r" (?:otherwise|if you don't[^,.\n]*), "
    r"put (?:it|that card|the card) into your hand"
    # Planar Genesis: a land into play, or any card from among them.
    r"|top \w+ cards of your library\. you may put a land card from among them "
    r"onto the battlefield[^.\n]*\. if you don't, put a card from among them "
    r"into your hand"
    # Keen Duelist: "You and target opponent each reveal the top card of your
    # library. ... You each put the card you revealed into your hand." Not a
    # card you get only if it's a land, or the one you named.
    r"|\beach (?:player )?reveals? the top card of (?:your|their) library"
    r"(?![^\n]*\bif )[^\n]*\bputs? (?:it|the card (?:you|they) revealed) "
    r"into (?:your|their) hand"
)


# An ability you can use again and again: "cost: effect", where the cost is
# mana, tapping, life or the like (Griselbrand's "Pay 7 life: Draw seven
# cards"), tapping your creatures (Kumena's "Tap three untapped Merfolk you
# control:") or a planeswalker's plus or zero ability (Ob Nixilis
# Reignited's "+1: You draw a card", Vraska, Betrayal's Sting's "0: You draw
# a card").
ACTIVATED = re.compile(
    r"^[^:\n\"]*(?:\{[^}]+\}|\bpay\b|\bremove\b|\bexile\b|\bdiscard\b"
    r"|\bsacrifice\b|\btap [^:\n\"]*\buntapped\b|^\+\d+|^0)[^:\n\"]*:"
)


# An ability given to all your cards of a kind: Senator Peacock's 'Artifacts you
# control are Clues ... and have "{2}, Sacrifice this artifact: Draw a card."'
# One of them is used up each time, not the card that gives it.
GIVES_MANY = re.compile(
    r"^(?:all \w+|[^\"\n:.]*\byou control\b[^\"\n:.]*) have \""
)
# The same, given to what an Aura enchants: Underworld Connections' 'Enchanted
# land has "{T}, Pay 1 life: Draw a card."'
GIVES_ACTIVATED = re.compile(
    r"^(?:enchanted (?:land|creature)\b[^\"\n]*\bhas"
    r'|commander creatures you own have) "'
    rf"|{GIVES_MANY.pattern}"
)


def cards_drawn(text: str) -> int:
    """The most cards one "draw N cards" in text draws (0 if none)."""
    return max(
        cardtext.counts(
            rf"\bdraws? (?:up to )?({cardtext.COUNT}) (?:additional )?cards?\b",
            text,
            yours=True,
        ),
        default=0,
    )


# A card from each opponent: Manifold Insights' "each opponent chooses a
# different nonland card from among them. Put the chosen cards into your hand".
ONE_FROM_EACH = re.compile(
    r"\beach opponent chooses an? [^.\n]*\bcard\b[^.\n]*\. "
    r"put the chosen cards into your hand"
)
# How many opponents you have in a game of Commander.
OPPONENTS = 3


def cards_kept(text: str) -> int:
    """The most cards one "put N of them into your hand" keeps (0 if none).

    A card chosen by each opponent is one for each of them. Not the "put two
    of them into your hand instead" you pay more for (Consult the Star Charts,
    kicked) or that waits for a full graveyard ("instead put two", Flow State).
    """
    from_each = [OPPONENTS] if ONE_FROM_EACH.search(text) else []
    return max(
        cardtext.counts(
            rf"(?<!\binstead )\bput (?:up to )?({cardtext.COUNT}) of them "
            r"into your hand(?! instead)",
            text,
        )
        + from_each,
        default=0,
    )


YOU_DRAW_WORDS = (
    r"(?:\b(?:you|(?:target|each) player)(?: (?:gains|loses) \d+ life and)?"
    r" draws"
    r"|\bdraw) "
)


YOU_DRAW_FIXED = re.compile(
    YOU_DRAW_WORDS + r"(?:a card|cards|that many|an additional)"
)


def net_draw(words: str, drawn: int | None, discarded: int | None) -> str:
    """Rewrites drawing more than you discard as the cards you're ahead.

    "Draw three cards, then discard a card" becomes "draw 2 cards". Looting,
    which discards as many as it draws or more, is returned as written.

    Args:
        words: The matched text.
        drawn: Cards it draws.
        discarded: Cards it discards.

    Returns:
        The text the draw rules read.
    """
    if drawn is None or discarded is None or drawn <= discarded:
        return words
    ahead = drawn - discarded
    draw = "draws" if words.startswith("draws") else "draw"
    return f"{draw} a card" if ahead == 1 else f"{draw} {ahead} cards"


def paid_draw(words: str, drawn: int | None, discarded: int | None) -> str:
    """Rewrites a discard that gets you more cards as the cards it draws.

    "Discard a card. If you do, draw two cards" (Bitter Reunion) becomes
    "draw 2 cards", and so does "discard a card at random, then draw two
    cards" (Ring of Renewal), as if the discard were part of the cost (Thrill
    of Possibility): the sims have no card worth less than a draw. Trading one
    card for one is returned as written.

    Args:
        words: The matched text.
        drawn: Cards it draws.
        discarded: Cards it discards.

    Returns:
        The text the draw rules read.
    """
    if drawn is None or discarded is None or drawn <= discarded:
        return words
    return f"draw {drawn} cards"


def put_back(drawn: int | None, returned: int | None) -> str:
    """Rewrites a draw that puts cards back as the cards it keeps.

    "Draw three cards, then put two back" becomes "draw a card"; keeping
    nothing becomes "look at cards" (no draw).

    Args:
        drawn: Cards it draws.
        returned: Cards it puts back.

    Returns:
        The text the draw rules read.
    """
    kept = (drawn or 0) - (returned or 0)
    if kept < 1:
        return "look at cards"
    if kept == 1:
        return "draw a card"
    return f"draw {kept} cards"


def you_draw(text: str) -> bool:
    """Tells whether the text has you (or a player you choose) draw.

    "Draw a card", "draw cards equal to" and "draw 67 cards" all count;
    "draw those cards" isn't a count.
    """
    return bool(
        any(
            not cardtext.someone_else(text, match.start())
            for match in YOU_DRAW_FIXED.finditer(text)
        )
        or cardtext.counts(
            YOU_DRAW_WORDS
            + rf"(?:up to )?({cardtext.COUNT}) (?:additional )?cards?\b",
            text,
            yours=True,
        )
    )


def gets_you_cards(text: str) -> bool:
    """Tells whether the text draws you cards, or puts top cards in hand."""
    return you_draw(text) or bool(TOP_TO_HAND.search(text))


# A card gotten without drawing it: put into your hand, or a land into play.
GETS_CARD = re.compile(
    r"\bput [^.\n]*\b(?:into your hand|onto the battlefield)"
)


def only_by_luck(text: str) -> bool:
    """Tells whether luck decides if rules text gets you a card.

    Args:
        text: Rules text as cardtext.text_of gives it, or one ability's.
    """
    ways = []
    for way in luck.outcomes(text):
        # "If you don't draw a card this way, ..." draws none.
        does = re.sub(r"\bif [^,.\n]*,", "", way.text)
        ways.append(you_draw(does) or bool(GETS_CARD.search(does)))
    return any(ways) and not all(ways)


def lucky_draw(text: str) -> float | None:
    """Returns how many cards a spell draws, if luck decides how many.

    That's the average. With no chances to read off the card, it's the fewest
    it draws: Predict's one, not the two for naming the right card.

    Returns:
        The number, or None if luck doesn't change it, or if it may draw
        none and the card doesn't say how likely that is.
    """
    drawn = [cards_drawn(way.text) for way in luck.outcomes(text)]
    if len(set(drawn)) == 1:
        return None
    return luck.average(text, cards_drawn) or min(drawn) or None


# A spell drawing one card counts as a cantrip only this cheap.
CANTRIP_COST = 2


# A Saga's chapter happens once. What it starts is over that turn: "Whenever
# a Berserker attacks this turn, you draw a card" (The Bloodsky Massacre). All
# but the monarch's draw every turn (Oath of Eorl).
CHAPTER = re.compile(r"^([ivx]+(?:, [ivx]+)*) \u2014(?![^\n]*\bthe monarch\b)")


# A sentence that does something only if or when something else happens. Not
# "if you do", which is up to you.
ON_CONDITION = re.compile(r"\b(?:if|when|whenever)\b(?! you do\b)")


# As many as you have of something, counted like "draw X cards". Not as many as
# the creature you've stopped has beside it (Observed Stasis): the sims play
# without opponents.
DRAWS_FOR_EACH = re.compile(
    r"\bdraws? (?:cards (?:and (?:loses?|gains?) life )?equal to"
    r"|a card for each(?![^.\n]*\bits controller controls\b))"
)
# How many that counts as.
MANY = 3


def sure_draw(ability: str) -> int:
    """Returns how many cards an ability draws, whatever else happens.

    Nightmares and Daydreams draws one, though it's three with a full
    graveyard. What it gives another card (in quotes) isn't its own draw.
    """
    sentences = re.split(r"(?<=[.\n])", re.sub(r'"[^"]*"', "", ability))
    sure = "".join(s for s in sentences if not ON_CONDITION.search(s))
    if not gets_you_cards(sure):
        return 0
    # The Legend of Kyoshi: "I \u2014 Draw cards equal to the greatest power".
    least = MANY if DRAWS_FOR_EACH.search(sure) else 1
    return max(cards_drawn(sure), least)


def chapters_draw(text: str) -> int:
    """Returns how many cards a Saga's chapters are sure to draw in all.

    Showdown of the Skalds draws four in its first, and Love Song of Night and
    Day two.

    Args:
        text: The card's text, as draw_text rewrote it.
    """
    return sum(
        len(chapter[1].split(", ")) * sure_draw(ability)
        for ability in cardtext.abilities(text)
        if (chapter := CHAPTER.match(ability))
    )


# An ability that gets you cards once, however long the card stays.
DRAWS_ONCE = re.compile(
    # It uses the card up: Relic of Progenitus's "Exile this artifact:", Waker
    # of Waves's "Discard this card: ... Put one of them into your hand". The
    # die's table under Treasure Chest's "Sacrifice this artifact: Roll a d20"
    # is part of it.
    r"^[^\n]*\b(?:sacrifice|exile|discard) (?:this|it)\b[^:\n]*:"
    r"(?!(?s:.)*\bthe monarch\b)(?s:.)*\b(?:draw|into your hand)"
    # So does making you the monarch, if it has to be in your graveyard first
    # (T'Chaka, Venerable King): nothing of yours dies in the sims.
    r"|^[^:\n]*\bexile this(?: \w+)? from your graveyard:(?s:.)*\bdraw"
    # Silent Gravestone's "exile this artifact and all cards from all
    # graveyards. Draw a card" is one too.
    r"|^[^\n:]*:[^\n]*\bexile this(?: \w+)? and\b[^\n]*\bdraw"
    r"|^[^\n]*\bsacrifice this(?: \w+)? and draw\b"
    # Its other side doesn't draw: Ecstatic Awakener's "draw a card, then
    # transform this creature".
    r"|^[^\n]*\b(?:draw a card, then|into your hand this way,[^\n]*\band) "
    r"transform this\b"
    # So does "you may sacrifice this creature. If you do, draw a card"
    # (Dreamcatcher), or "it" (Impaler Shrike). Not when "it" is another card:
    # the creature that wears a Foot Chopper.
    r"|^(?:(?!whenever equipped creature\b)[^\n]*\bsacrifice it"
    r"|[^\n]*\bsacrifice this(?: \w+)?)\. "
    r"if you do, [^.\n]*\bdraws?\b"
    # It says it works once: "Exhaust \u2014", "Activate only once" (but not
    # "only once each turn").
    rf"|^{keywords.one_of(keywords.Does.WORKS_ONCE)} \u2014 "
    r"|^(?=[^\n]*\bdraws?\b)[^\n]*\bactivate only (?:[^.\n]* )?once\."
    # What it starts as it arrives is over that turn: T'Pring's "whenever a
    # creature that fought this way dies this turn, you draw a card".
    r"|^(?:[^.\n]* \u2014 )?when this\b[^\n]*(?:\buntil end of turn, whenever\b"
    r"|\bwhenever [^,\n]*\bthis turn,)"
    # You never draw with it: Oft-Nabbed Goat.
    r"|^[^\n]*\bonly your opponents may activate this ability\b"
    # You give the card away: Humble Defector's "{T}: Draw two cards. Target
    # opponent gains control of this creature."
    r"|^(?=[^\n]*\bdraws?\b)[^\n]*\bgains control of this\b"
    # Each choice happens once: Demonic Pact's "choose one that hasn't been
    # chosen". Not "this turn", and not for a card that comes back to you and
    # starts over (Kimoyo Beads).
    r"|^[^\n]*\bchoose one that hasn't been chosen\b(?! this turn)"
    r"(?!(?s:.)*\breturn it [^.]*\bunder its owner's control)"
)
# So does what a card does whenever something happens, if it's gone at the end
# of the turn (Frostbite Pyromental).
GONE_THIS_TURN = re.compile(
    r"^at the beginning of the end step, sacrifice this\b", re.M
)
# The counters it comes with: one (Myojin of Seeing Winds), or five (Etched
# Monstrosity).
COMES_WITH = re.compile(
    rf"\bthis(?: \w+)? enters with ({cardtext.COUNT}) ([^ \n]+) counters? on it"
    r"\b(?! for each| equal to)"
)
# Or one for each color of mana you paid (Etched Oracle), so five at most.
SUNBURST = re.compile(r"^sunburst\b", re.M)
TAKES_COUNTERS = re.compile(
    rf"^[^:\n]*\bremove ({cardtext.COUNT}) (?:([^ :\n]+) )?counters? "
    r"from this\b"
)
# A card in your upkeep in place of the one you'd draw (Taigam, Sidisi's Hand).
SKIPS_DRAW = re.compile(r"^skip your draw step\.", re.M)
IN_UPKEEP = re.compile(r"^at the beginning of your upkeep, ")


def spends_counters_once(ability: str, text: str) -> bool:
    """Tells whether an ability uses up the counters its card comes with.

    Args:
        ability: One of the card's abilities.
        text: The card's whole text, which says how many it comes with.
    """
    takes = TAKES_COUNTERS.search(ability)
    if not takes:
        return False
    if comes := COMES_WITH.search(text):
        starts_with, kind = cardtext.number(comes[1]), comes[2]
    elif SUNBURST.search(text):
        starts_with, kind = len(card_types.COLORS), takes[2]
    else:
        return False
    each_time = cardtext.number(takes[1])
    if not starts_with or not each_time or starts_with // each_time != 1:
        return False
    # Tome of Legends gets another each time your commander attacks. Mindless
    # Automaton pays a card for each one, so it's no cards ahead.
    return not any(
        f"put a {kind} counter on this" in other
        and not COSTS_A_CARD.search(other)
        for other in cardtext.abilities(text)
    )


def draws_once(ability: str, text: str) -> bool:
    """Tells whether an ability gets you cards once, or none more than usual.

    Args:
        ability: One of the card's abilities.
        text: The card's whole text, which can say why.
    """
    if GIVES_MANY.search(ability):
        return False
    if DRAWS_ONCE.search(ability):
        return True
    if spends_counters_once(ability, text):
        return True
    if GONE_THIS_TURN.search(text):
        return "whenever" in ability
    return bool(
        SKIPS_DRAW.search(text)
        and IN_UPKEEP.search(ability)
        # Wild Wasteland gets you two.
        and sure_draw(ability) == 1
    )


# An aftermath half is cast only from your graveyard, after the first half:
# Commit costs 4 and draws nothing, and Memory costs 6 more.
AFTERMATH = re.compile(r"// aftermath\n(?s:.)*")
# A draw in place of losing the game (Stunning Reversal): no sim loses one.
INSTEAD_OF_LOSING = re.compile(r"[^.\n]*\bwould lose the game\b[^.\n]*")
# A discard that taps a card, and a draw as it untaps (Key to the City).
DISCARDS_TO_TAP = re.compile(
    r"^[^:\n]*\{t\}[^:\n]*\bdiscard a card\b[^:\n]*:", re.M
)
DRAWS_TO_UNTAP = re.compile(
    r"^whenever this \w+ becomes untapped,[^\n]*\bdraw a card\b[^\n]*", re.M
)
# A discard as an ability's cost, for a card drawn later in what it does:
# Jaxis, the Troublemaker's "{R}, {T}, Discard a card: Create a token ... with
# 'When this token dies, draw a card'".
COSTS_A_CARD = re.compile(r"^[^:\n\"]*\bdiscard a card\b[^:\n\"]*:")


# Someone else's discard costs you nothing: Dimir Cutpurse's "that player
# discards a card and you draw a card", Geth's Grimoire's "whenever an opponent
# discards a card, you may draw a card".
OTHERS_DISCARD = re.compile(
    r"\b(?:that player|(?:that|target|each|an) opponent|defending player"
    # Garruk, Veiled Butcher's "each opponent who didn't discard two".
    r"|each other player) (?:discard(?:s|ed)|who didn't discard)\b"
)


# "Each player discards a card. Then you draw a card for each card type among
# cards discarded this way" (Kefka, Court Mage): one card is yours, and you
# draw for your opponents' too, so you're ahead.
EVERYONES_DISCARDS = re.compile(
    r"(?<=\beach player discards a card\. )then you draw a card for each "
    r"[^.\n]*\bdiscarded this way\b"
)


# What sets off a draw isn't its cost: Rielle, the Everwise's "whenever you
# discard one or more cards ..., draw that many cards" is a card more each time
# you loot, and Hostile Investigator's is for anyone's discard.
WATCHES_DISCARDS = re.compile(
    r"^whenever (?:you|a player|one or more players) discards?\b[^,\n]*,", re.M
)
# Unless the card has you discard for nothing else (Inti, Seneschal of the
# Sun): then its draw is that card's replacement.
DISCARDS_UNPAID = re.compile(r"\byou may discard a card\. when you do\b")

# A discard you can get out of, right after the draw: Oblivious Bookworm's "if
# you do, discard a card unless a permanent entered the battlefield face down",
# or Borborygmos and Fblthp's "then you may discard any number of land cards".
# Muse Seeker's "Draw a card. Then discard a card unless" is two sentences, and
# needs no rule. Not Moon-Circuit Hacker's "unless this creature entered this
# turn", which is true once.
DISCARD_AVOIDED = re.compile(
    r"(?<=\bdraw a card), then you may discard [^.\n]*"
    r"|(?<=\bdraw a card)(?:, then|\. if you do,) "
    rf"discard {cardtext.COUNT} cards? "
    r"unless (?!this \w+ entered\b)[^.\n]*"
)


# When a sentence happens, if it says. A card that loots, "If you have a full
# party, instead draw three cards" (The Destined Thief), says it only once.
TRIGGER = re.compile(r"^(?:when|whenever|at the beginning of)\b[^,\n]*,")


def swaps_a_card(ability: str) -> bool:
    """Tells whether an ability costs a card and draws you one: looting."""
    return (
        bool(COSTS_A_CARD.search(ability))
        and cards_drawn(ability) == 1
        and not DRAWS_FOR_EACH.search(ability)
    )


# "Each player discards their hand, then draws seven cards" (Wheel of
# Fortune): not card draw, since the hand it throws away can be as big. Nor is
# a hand shuffled away (Timetwister), said in one sentence or more: Diminishing
# Returns exiles ten cards before you draw. Wheel and Deal's is your opponents'
# hands.
NEW_HAND = re.compile(
    r"(?<!\bopponents each )\b(?:discards? (?:their|your) hands?\b"
    r"(?:: |[^.:\n]*\b)"
    # "You may discard your hand. If you do, draw four cards" (Sauron, the
    # Dark Lord) says it in two sentences, and so does "Discard your hand.
    # Then draw X cards" (Peer Past the Veil).
    r"|discard your hand\. (?:if you do, |then )?"
    # Sway of the Stars shuffles in all your permanents too.
    r"|shuffles? (?:their|your) hands?\b[^.\n]* into (?:their|your) library\b"
    r"[^\n]*?\b)draws?\b"
)


# As many cards gone as you draw, said in words the other rules can't count.
SAME_NUMBER = re.compile(
    r"\bput the cards in your hand on the bottom of your library in any "
    r"order, then draw that many cards"
    r"|\bshuffles? the cards from (?:your|their) hand into (?:your|their) "
    r"library, then draws? that many cards"
    r"|\bdraw (?:cards equal to|a card for each) [^.\n]*\. (?:if you do, "
    r"discard that many cards"
    r"|for each card drawn this way, discard a card(?! unless\b))"
    r"|\btarget player draws a card, then exiles a card from their hand"
    # Fire Prophecy.
    r"|\bput a card from your hand on the bottom of your library\. if you do, "
    r"draw a card\b"
    # Nantuko Cultivator, and Channeled Force's cost.
    r"|\bdiscard any number of [^.\n]*\. [^.\n]*\bdraw that many cards\b"
    r"|\bdiscard x cards\.\s+target player draws x cards\b"
    # Sphinx of Lost Truths, for its printed cost.
    rf"|\bdraw ({cardtext.COUNT}) cards\. then if it wasn't kicked, discard "
    r"\1 cards\b"
    # Sensei's Divining Top is the next card you draw.
    r"|\bdraw a card, then put this(?: \w+)? on top of its owner's library"
)


def trades_hand(text: str) -> bool:
    """Tells whether rules text trades your hand for a new one."""
    text = INSTEAD_OF_LOSING.sub("", text)
    return any(
        not cardtext.someone_else(text, found.start())
        for found in NEW_HAND.finditer(text)
    )


# Modes you can choose again: Mystic Confluence's "Choose three", or the "five
# {P} worth of modes" of Season of Weaving, where each says its price.
_MODES_AGAIN = re.compile(
    rf"\bchoose (?:up to )?({cardtext.COUNT})(?: \{{p\}} worth of modes)?\. "
    r"you may choose the same mode more than once\.((?:\n(?:\u2022|\{p\}).*)+)"
)


def modes_again(text: str) -> str:
    """Adds up the draws of a mode you can choose more than once.

    Mystic Confluence's "Draw a card", chosen three times, draws three. Not a
    draw that counts something (Season of Loss): that can be any number.
    """

    def added_up(modes: re.Match[str]) -> str:
        """Returns the modes, each drawing all it can."""
        choices = cardtext.number(modes[1]) or 1
        lines = []
        for mode in modes[2].split("\n"):
            each = cards_drawn(mode)
            times = choices // max(1, mode.count("{p}"))
            lines.append(
                re.sub(
                    rf"\b(draws?) {cardtext.COUNT} cards?\b",
                    rf"\1 {each * times} cards",
                    mode,
                )
                if each and not DRAWS_FOR_EACH.search(mode)
                else mode
            )
        return "\n".join(lines)

    return _MODES_AGAIN.sub(added_up, text)


def draw_text(text: str) -> str:
    """Rewrites a card's text so the draw rules see only real card draw.

    Returns:
        The text with looting, conditions and put-backs netted out.
    """
    text = modes_again(text)
    text = INSTEAD_OF_LOSING.sub("", AFTERMATH.sub("", text))
    text = NEW_HAND.sub("", text)
    if DISCARDS_TO_TAP.search(text):
        # One card for one, so it's looting.
        text = DRAWS_TO_UNTAP.sub("", text)
    # Draw. Looting (draw then discard) and one-shot "sacrifice: draw" don't
    # count, and neither does drawing as a trigger's condition ("Whenever you
    # draw a card, each opponent mills two": Psychic Corrosion).
    # The trigger word stays: Faerie Mastermind's "Whenever an opponent draws
    # their second card each turn, you draw a card" still draws every turn.
    # "The next time you would draw a card this turn, ... instead" (Words of
    # Wind, Mangara's Tome) replaces a draw; it doesn't add one.
    text = re.sub(
        r"\b(whenever|when|if|each time|the next time)\b([^,.\n]*),",
        lambda clause: (
            clause.group(1)
            + re.sub(r"\bdraws?\b", "[draw]", clause.group(2))
            + ","
        ),
        text,
    )
    # An Aura that draws for a creature's controller goes on your own (Super
    # Intelligence, Righteous Authority).
    text = re.sub(
        r"\b(at the beginning of) the (upkeep|draw step) of enchanted "
        r"\w+'s controller, that player draws\b",
        r"\1 your \2, you draw",
        text,
    )
    # A hand for another of the same size is no more cards (Mindmoil).
    # Nor is shuffling it in first (Whirlpool Rider), or discarding or exiling
    # one for each card you drew (Hordewing Skaab, Messenger Jays, Arcane
    # Artisan).
    text = SAME_NUMBER.sub("look at cards", text)
    # The draw at the end of Aladdin's Lamp's "the next time you would draw a
    # card this turn, instead look at the top X cards" is the one it replaces.
    text = re.sub(
        r"\bthe next time you would \[draw\] a card this turn, instead "
        r"[^.\n]*",
        "",
        text,
    )
    # A Commander deck has one copy, so "draw cards equal to the number of
    # cards named Frantic Inventory in your graveyard" draws none.
    text = re.sub(
        r",? then draw cards equal to the number of cards named this in "
        r"[^.\n]*",
        "",
        text,
    )
    # A discard that pays for more cards. "Discard a card or sacrifice a land.
    # If you do, draw two cards" (Highway Robbery) is one too.
    text = re.sub(
        rf"\bdiscard ({cardtext.COUNT}) cards?(?: at random| or [^.\n]*)?"
        rf"(?:\. if you do, (?:you )?|, then )draw ({cardtext.COUNT}) cards?",
        lambda m: paid_draw(
            m.group(0), cardtext.number(m.group(2)), cardtext.number(m.group(1))
        ),
        text,
    )
    text = DISCARD_AVOIDED.sub("", text)
    if not DISCARDS_UNPAID.search(text):
        text = WATCHES_DISCARDS.sub("whenever that happens,", text)
    # Drawing more than you discard is still card draw: Focus the Mind's
    # "draw three cards, then discard a card" nets two.
    # Rummaging is looting too: "you may discard a card. If you do, draw a
    # card" (Artist's Talent, Veronica) is one sentence for the check below.
    text = re.sub(
        r"\b(discard [^.\n]*)\. (if you do, (?:you )?draw)", r"\1, \2", text
    )
    # So is "you may draw a card. If you do, discard a card" (Smuggler's
    # Copter), read as "draw a card, then discard a card".
    text = re.sub(
        rf"\b(draw {cardtext.COUNT} cards?)\. if you do, (discard)",
        r"\1, then \2",
        text,
    )
    # Others discarding isn't looting: Syphon Mind's "Each other player
    # discards a card. You draw a card for each card discarded this way"
    # draws one for each opponent.
    text = re.sub(
        r"\b(each (?:other player|opponent) discards [^.\n]*\. "
        r"you draw a card for each) card discarded this way",
        r"\1 opponent",
        text,
    )
    # Something may come between them: Pore Over the Pages' "draw three cards,
    # untap up to two lands, then discard a card".
    text = re.sub(
        rf"\bdraws? ({cardtext.COUNT}) cards?, (?:[^,.\n]*, )?"
        rf"then discards? ({cardtext.COUNT}) cards?",
        lambda m: net_draw(
            m.group(0), cardtext.number(m.group(1)), cardtext.number(m.group(2))
        ),
        text,
    )
    # April, Reporter of the Weird draws two for her power, and discards one.
    # Tom, Bert, and William draw a creature's power.
    text = re.sub(
        r"\b(draw (?:that many cards|cards equal to [^.\n]*)), then discard a "
        r"card\b(?! for each)",
        r"\1",
        text,
    )
    # Brilliant Spectrum says it in two sentences. Not a discard you can get
    # out of (Thirst for Knowledge).
    text = re.sub(
        rf"\bdraw ({cardtext.COUNT}) cards?(?:, where [^.\n]*)?\. "
        rf"then discard ({cardtext.COUNT}) cards?\b"
        r"(?! at random unless| unless)",
        lambda m: net_draw(
            m.group(0), cardtext.number(m.group(1)), cardtext.number(m.group(2))
        ),
        text,
    )
    # Putting cards back is the same: Brainstorm's "draw three cards, then put
    # two cards from your hand on top of your library" nets one, Aminatou's
    # "draw a card, then put a card from your hand on top" nets none. A card
    # exiled from your hand is as gone (Bane Alley Broker), unless you cast it
    # later (Ethereal Valkyrie's foretold card).
    text = re.sub(
        rf"\bdraw ({cardtext.COUNT}) cards?, "
        rf"then (?:put|exile|shuffle) ({cardtext.COUNT}) cards? from your hand"
        # See Beyond shuffles it in, and Dream Cache has you choose for both.
        r"(?: (?:both )?on (?:top|the bottom) of your library"
        r"(?: or both on the bottom of your library)?| into your library"
        r"|(?: face down)?(?=\.(?! it becomes foretold)))",
        lambda m: put_back(
            cardtext.number(m.group(1)), cardtext.number(m.group(2))
        ),
        text,
    )
    text = EVERYONES_DISCARDS.sub("you draw a card", text)
    # A "sacrifice this: draw" ability is read whole, not by sentence:
    # Chromatic Sphere's "{1}, {T}, Sacrifice this artifact: Add one mana of
    # any color. Draw a card." draws once, and so do Relic of Progenitus's
    # "Exile this artifact:" and a channel's "Discard this card:". Unless it
    # makes you the monarch, a draw every turn (Denethor, Stone Seer).
    # DRAWS_ONCE has the rest too, one that goes as it draws: Sorcerer's
    # Strongbox's "{2}, {T}: Flip
    # a coin. If you win the flip, sacrifice this artifact and draw three".
    text = "\n".join(
        ability
        for ability in cardtext.abilities(text)
        if not draws_once(ability, text) and not swaps_a_card(ability)
    )
    return "".join(
        sentence
        if not (
            "discard" in OTHERS_DISCARD.sub("", sentence) and "draw" in sentence
        )
        else "".join(TRIGGER.findall(sentence))
        for sentence in re.split(r"(?<=[.\n])", text)
    )


# A spell that makes you the monarch (Feast of Succession) draws every turn.
# Not one that waits for "the creature an opponent controls" to die (Fight for
# the Throne).
CROWNS_YOU = re.compile(
    r"(?:^|(?<=\. ))(?![^.\n]*\bopponent controls\b)[^.\n]*"
    r"\byou become the monarch\. at the beginning of your end step, draw\b",
    re.M,
)


def crowns_you(ability: str) -> bool:
    """Tells whether an ability, as text_of gives it, makes you the monarch."""
    return "you become the monarch" in ability


# What a permanent does as it arrives: when it enters, when you cast it
# (Kozilek, Butcher of Truth), when you unlock its door (Painter's Studio, a
# Room, whose first one unlocks as you cast it) or when it exploits a creature,
# which can be itself (Fell Stinger).
ARRIVING = re.compile(
    r"\bwhen (?:(?:this|it)(?: \w+)? enters(?! from a graveyard)"
    r"|you cast this spell"
    r"|you unlock this door|this \w+ exploits a creature)\b"
)


# A way to draw that lasts one turn, from a permanent that gives it once:
# Subterfuge's "When this creature enters, target creature gains flying and
# 'Whenever this creature deals combat damage to a player, draw that many
# cards' until end of turn".
FOR_ONE_TURN = re.compile(
    r"^when this \w+ enters, [^\n\"]*\bgains? [^\n\"]*\"[^\n\"]*\" "
    r"until end of turn"
)


# More cards on a condition: "draw a card. If a graveyard has twenty or more
# cards in it, draw three cards instead." Or for more mana: "If this spell's
# additional cost was paid, instead shuffle your graveyard into your library,
# draw seven cards" (Spirit Water Revival).
MORE_IF = re.compile(
    r"(?<=\. )(?:[^.\n]* \u2014 )?if [^.\n]*, (?:you )?draw [^.\n]* "
    r"cards instead\b[^.\n]*"
    r"|(?<=\. )if [^.\n]*, instead [^.\n]*\bdraw [^.\n]*\bcards\b[^.\n]*"
    r"|(?<=\n)[^.\n]*\bif [^.\n]*, (?:you )?draw [^.\n]* cards instead\b"
    r"[^.\n]*"
    # Teachings of the Archaics.
    r"|(?<=\. )(?:you )?draw [^.\n]* cards instead if [^.\n]*"
    # Advice from the Fae.
    rf"|\bif [^.\n]*, put {cardtext.COUNT} of them into your hand\. "
    r"(?=otherwise, put )"
)


# "Draw X cards, where X is" what you have (Liliana's Standard Bearer), "for
# each" of something (Regal Force) or "draw two cards instead" (Fblthp, the
# Lost). An X with no such words is one you pay for (Gadwick, the Wizened), and
# counts like any other. Nor when you lose cards for
# them: Casey Jones, Vigilante discards three a turn later, and Herigast,
# Erupting Nullkite exiles your hand. (net_draw has taken off a sure discard.)
NO_SET_NUMBER = re.compile(
    r"\b(?:where x|equal to|for each|cards instead|discards?|exile your hand)\b"
)


def arrival_draw(text: str) -> int:
    """Counts the cards a creature gets you as it arrives, if it's a set number.

    Args:
        text: The card's text as draw_text rewrote it.

    Returns:
        How many, or 0 if that depends, or if it takes cards from you too.
    """
    return max(
        (
            max(cards_drawn(ability), cards_kept(ability))
            for ability in cardtext.abilities(text)
            if ARRIVING.search(ability) and not NO_SET_NUMBER.search(ability)
        ),
        default=0,
    )


def sort_draw(
    text: str, front_type: str, mana_value: int, result: cardtext.Sorted
) -> cardtext.Sorted | None:
    """Sorts a draw spell or a permanent that draws; None if it doesn't.

    Args:
        text: The card's text as _draw_text rewrote it.
        front_type: The front face's type line.
        mana_value: The card's mana value.
        result: The base result to fill in.
    """
    is_creature = "Creature" in front_type
    is_permanent = any(
        card_type in front_type for card_type in cardtext.PERMANENT
    )
    is_instant_or_sorcery = "Instant" in front_type or "Sorcery" in front_type
    if is_instant_or_sorcery:
        # Only what it always draws: Visions of Beyond draws one, though it's
        # three once a graveyard has twenty cards.
        text = MORE_IF.sub("", text)
        # A draw inside quotes is an ability the spell hands to a creature for
        # a turn (Unnatural Moonrise), not a draw from casting it.
        text = re.sub(r'"[^"]*"', "", text)
        if CROWNS_YOU.search(text):
            return dict(
                result, kind="engine", why="makes you the monarch, who draws"
            )
        # A draw that hangs on a flip or a roll counts as what it comes to on
        # average, in whole cards: Fiery Gambit's nine cards, one time in
        # eight, are about one.
        counted = lucky_draw(text)
        if counted is not None and round(counted) < 1:
            return dict(
                result,
                why=f"draws {counted:.1f} cards on average, by luck: not "
                "counted as card draw",
            )
        if counted is not None:
            text = f"draw {round(counted)} cards"
        # "Draw a card for each creature you control" (Collective Unconscious)
        # is counted like "draw X cards".
        if (
            cards_drawn(text) >= 3
            or any(
                not cardtext.someone_else(text, match.start())
                for match in DRAWS_FOR_EACH.finditer(text)
            )
            or (
                TOP_TO_HAND.search(text)
                and "repeat this process any number of times" in text
            )
        ):
            return dict(result, kind="draw3", why="draws three or more")
        if cards_drawn(text) == 2:
            return dict(result, kind="draw2", why="draws two")
        if cards_kept(text) >= 3:
            return dict(
                result,
                kind="draw3",
                why="puts three or more cards into your hand",
            )
        if cards_kept(text) == 2:
            return dict(
                result, kind="draw2", why="puts two cards into your hand"
            )
        # A choice you pay more for is no cheap draw.
        cheap = cardtext.EXTRA_COST.sub("", text)
        if (
            you_draw(cheap) or TOP_TO_HAND.search(cheap)
        ) and mana_value <= CANTRIP_COST:
            return dict(
                result, kind="cantrip", why="cheap spell that draws a card"
            )
    if is_permanent:
        # Read ability by ability: the trigger and the draw must be the same
        # ability (The Master of Lake-town's "whenever" doesn't draw).
        draw_abilities = [
            ability
            for ability in cardtext.abilities(text)
            if you_draw(ability) or TOP_TO_HAND.search(ability)
        ]
        if any(
            re.search(
                # Not "draw a card at the beginning of the next turn's upkeep"
                # (Carrier Pigeons), which is one card, a little later.
                r"\bwhenever\b|\bat the beginning of\b(?! (?:your|the) next)",
                FOR_ONE_TURN.sub("", ability),
            )
            or ACTIVATED.match(GIVES_ACTIVATED.sub("", ability))
            for ability in draw_abilities
            if not CHAPTER.match(ability)
        ):
            return dict(result, kind="engine", why="draws more than once")
        from_chapters = chapters_draw(text)
        entering = [
            ability for ability in draw_abilities if ARRIVING.search(ability)
        ]
        if is_creature and (entering or from_chapters == 1):
            when = "when it enters" if entering else "in its chapters"
            return dict(result, kind="value", why=f"creature that draws {when}")
        # A noncreature permanent that draws as it enters is a draw spell that
        # stays around (Demonic Lore, Greed's Gambit), and so is a Saga.
        drawn = max(
            (
                max(
                    cards_drawn(ability),
                    cards_kept(ability),
                    # Swordsman's Steel, like Collective Unconscious.
                    MANY if DRAWS_FOR_EACH.search(ability) else 0,
                )
                for ability in entering
            ),
            default=0,
        )
        when = "as it enters"
        if from_chapters:
            drawn, when = from_chapters, "in its chapters"
        if drawn >= 3:
            return dict(result, kind="draw3", why=f"draws three or more {when}")
        if drawn == 2:
            return dict(result, kind="draw2", why=f"draws two {when}")
        if drawn == 1 and mana_value <= CANTRIP_COST:
            return dict(
                result,
                kind="cantrip",
                why=f"cheap permanent that draws a card {when}",
            )
    return None
