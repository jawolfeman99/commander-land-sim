#!/usr/bin/env python3
"""
Check your own Commander deck: read a deck list, sort the cards into the
sim's card kinds, and play it out.

Reads a plain text deck list, the kind Moxfield, Archidekt and most deck
sites export ("1 Sol Ring (TRC) 499"). Card types, costs and rules text come
from Scryfall (https://scryfall.com) and are kept in card_cache.json next to
this file, so each card is looked up once. The games use the mana curve
episode's engine (../curve/curve.py) with a random land search.

    python3 deckcheck.py mydeck.txt
    python3 deckcheck.py mydeck.txt --sweep
    python3 deckcheck.py mydeck.txt --as "Welcoming Vampire=value" --as "Exsanguinate=spell 6"
    python3 deckcheck.py mydeck.txt --sort-only

How cards are sorted (the sim only knows these kinds):
  land / tapland / fetch   lands; tapped if they always enter tapped
  sol, rock, dork          mana rocks and creatures that tap for mana
  growth, cultivate        spells that put a land from your library onto the battlefield
  cantrip, draw2, draw3    one-shot draw spells
  engine, value            permanents that keep drawing / creatures that draw
  spell N                  everything else, at its mana value

The rules read each card's text, and they miss things: Treasure makers,
cards that draw on a condition, mana from tokens. The report lists every card
it rounded or counted as a plain spell but looks like it might do more. Fix
any card with --as "Name=kind" (or a file of such lines with --overrides).

Requires only the Python standard library (and an internet connection the
first time each card is looked up).
"""
import argparse
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (CANTRIP, COST, CULT, DORK, DRAW2, DRAW3, DRAWS, ENGINE, GROWTH,  # noqa: E402
                   RAMP, ROCK, SOL, VALUE, Tally, build_deck, draw_mix, mulligan, play,
                   ramp_mix)

CACHE = os.path.join(HERE, "card_cache.json")
API = "https://api.scryfall.com"
HEADERS = {"User-Agent": "commander-land-sim-deckcheck/1.0", "Accept": "application/json"}
LAND, TAPLAND, FETCH, SPELL = "land", "tapland", "fetch", "spell"
KINDS = (LAND, TAPLAND, FETCH) + RAMP + DRAWS + (SPELL,)
SECTIONS_SKIP = ("sideboard", "maybeboard", "considering", "tokens")


# ---------------------------------------------------------------- reading the list

LINE = re.compile(r"^(\d+)x?\s+(.+?)(?:\s+\(([A-Za-z0-9]+)\)\s*([^\s*]+)?)?(?:\s+\*[A-Z]+\*)*\s*$")


def read_list(path):
    """Returns (commanders, library) as lists of (name, set, number).
    The commander is a "Commander" section, or else a first block of one or
    two cards followed by a blank line (how Moxfield exports)."""
    blocks, block, section = [], [], "deck"
    named = {}
    with open(path, encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("//") or line.startswith("#"):
                if block:
                    blocks.append(block)
                    block = []
                continue
            m = LINE.match(line)
            if not m:
                head = line.rstrip(":").strip().lower()
                if block:
                    blocks.append(block)
                    block = []
                section = head
                continue
            if section.startswith(SECTIONS_SKIP):
                continue
            n, name, st, num = int(m.group(1)), m.group(2).strip(), m.group(3), m.group(4)
            entry = [(name, st.lower() if st else None, num)] * n
            if section.startswith("commander"):
                named.setdefault("commander", []).extend(entry)
            else:
                block.extend(entry)
    if block:
        blocks.append(block)
    if "commander" in named:
        return named["commander"], [c for b in blocks for c in b]
    if len(blocks) > 1 and len(blocks[0]) <= 2:
        return blocks[0], [c for b in blocks[1:] for c in b]
    return [], [c for b in blocks for c in b]


# ---------------------------------------------------------------- card data

def _get(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    hdr = dict(HEADERS, **({"Content-Type": "application/json"} if data else {}))
    req = urllib.request.Request(url, data=data, headers=hdr)
    with urllib.request.urlopen(req, timeout=30) as r:
        out = json.load(r)
    time.sleep(0.1)                    # Scryfall asks for 50-100 ms between requests
    return out


def _slim(c):
    face = (c.get("card_faces") or [{}])[0]
    return {"name": c["name"], "cmc": c.get("cmc", 0),
            "mana_cost": c.get("mana_cost") or face.get("mana_cost", ""),
            "type_line": face.get("type_line") or c.get("type_line", ""),
            "back_type": (c.get("card_faces") or [{}, {}])[-1].get("type_line", "")
            if len(c.get("card_faces") or []) > 1 else "",
            "oracle_text": c.get("oracle_text") or face.get("oracle_text", "")}


def lookup(entries, offline=False):
    """{list name: card data} for every distinct card. Uses the cache first,
    then Scryfall by name, then by set and collector number (for cards
    printed under another name, like Secret Lair or Universes Within
    printings)."""
    cache = {}
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    want = {}
    for name, st, num in entries:
        want.setdefault(name, (st, num))
    missing = [n for n in want if n.lower() not in cache]
    if missing and offline:
        sys.exit("not in card_cache.json (run once without --offline): " + ", ".join(missing))
    unfound = []
    for i in range(0, len(missing), 75):
        chunk = missing[i:i + 75]
        r = _get(API + "/cards/collection",
                 {"identifiers": [{"name": n.split(" // ")[0]} for n in chunk]})
        got = {}
        for c in r.get("data", []):
            got[c["name"].lower()] = c
            got[c["name"].split(" // ")[0].lower()] = c
        for n in chunk:
            front = n.split(" // ")[0].lower()
            if front in got:
                cache[n.lower()] = _slim(got[front])
            else:
                unfound.append(n)
    for n in unfound:
        st, num = want[n]
        c = None
        if st and num:
            try:
                c = _get(f"{API}/cards/{st}/{urllib.parse.quote(num)}")
            except urllib.error.HTTPError:
                c = None
        if c is None:
            sys.exit(f"couldn't find '{n}' on Scryfall. Check the spelling, or add its set "
                     f"and collector number: 1 {n} (SET) 123")
        cache[n.lower()] = dict(_slim(c), listed_as=n)
    if missing:
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
    return {n: cache[n.lower()] for n in want}


# ---------------------------------------------------------------- sorting

MANA_TAP = re.compile(r"\{T\}(?:, [^:\n]*)?: Add ", re.I)
SEARCH_LAND = re.compile(r"search your library for (?:up to \w+ )?(?:a |an |two |\w+ )?"
                         r"(?:basic )?(?:land|forest|plains|island|swamp|mountain)[^.]*"
                         r"onto the battlefield", re.I)
LOOT = re.compile(r"draw (?:a|one) card,? then discard|discard (?:a|one) card,? then draw", re.I)
IMPULSE = re.compile(r"exile the top (two|three|four) cards of your library\. "
                     r"(?:until end of turn, )?you may play", re.I)
HINTS = [(re.compile(r"treasure|gold token", re.I), "makes Treasure/Gold"),
         (re.compile(r"add \{|add one mana|adds? (?:one|two|three)? ?mana", re.I), "makes mana"),
         (re.compile(r"draws? (?:a|one|two|three|\w+) cards?|draw cards", re.I), "draws cards"),
         (re.compile(r"search your library", re.I), "searches your library"),
         (re.compile(r"into your hand", re.I), "puts cards into your hand"),
         (re.compile(r"additional land|explores?\b", re.I), "extra lands / explore"),
         (re.compile(r"\bscry\b|surveil|look at the top", re.I), "card selection")]


def mana_value(card, x):
    mv = int(card["cmc"])
    if "{X}" in card["mana_cost"]:
        mv += x * card["mana_cost"].count("{X}")
    return mv


def sort_card(card, x=2):
    """(kind, mana value, note). note says how the sim rounds the card, if it does."""
    t, text, mv = card["type_line"], card["oracle_text"], mana_value(card, x)
    low = text.lower()
    if "Land" in t.split("//")[0] and "Creature" not in t:
        if "when this land enters, sacrifice it" in low:
            return TAPLAND, 0, "sacrifices itself for a tapped basic: counted as a tapped land"
        if re.search(r"sacrifice [^:]*: search your library for [^.]*onto the battlefield", low):
            if "battlefield tapped" not in low:
                return FETCH, 0, ""
            return TAPLAND, 0, "fetches a tapped basic: counted as a tapped land"
        if re.search(r"enters (?:the battlefield )?tapped", low) and "unless" not in low \
                and "if you don't" not in low and "you may pay" not in low:
            return TAPLAND, 0, ""
        return LAND, 0, ""
    is_creature = "Creature" in t
    is_spell = "Instant" in t or "Sorcery" in t
    note = ""
    if MANA_TAP.search(text) and "Artifact" in t and not is_creature:
        if re.search(r"\{T\}: Add \{C\}\{C\}", text) and mv <= 1:
            return SOL, mv, ""
        if mv <= 3:
            return ROCK, mv, "" if mv == 2 else f"costs {mv}: counted as a 2-mana rock"
    if MANA_TAP.search(text) and is_creature and mv <= 2:
        return DORK, mv, "" if mv == 1 else f"costs {mv}: counted as a 1-mana creature"
    if is_spell and SEARCH_LAND.search(text):
        hand = "into your hand" in low
        if mv <= 2 and not hand:
            return GROWTH, mv, ("" if "battlefield tapped" in low
                                else "land enters untapped: counted as tapped")
        if mv <= 4:
            return CULT, mv, "" if mv == 3 else f"costs {mv}: counted as a 3-mana Cultivate"
    if is_spell and not LOOT.search(text):
        if re.search(r"draw (?:three|3) cards", low):
            return DRAW3, mv, "" if mv == 4 else f"costs {mv}: counted as a 4-mana draw three"
        if re.search(r"draw (?:two|2) cards", low):
            return DRAW2, mv, "" if mv == 2 else f"costs {mv}: counted as a 2-mana draw two"
        if re.search(r"draw a card", low) and mv <= 1:
            return CANTRIP, mv, ""
        m = IMPULSE.search(text)
        if m:
            k = DRAW3 if m.group(1).lower() != "two" else DRAW2
            return k, mv, f"exile and play this turn, costs {mv}: counted as {k} ({COST[k]} mana)"
    if "draw" in low and not LOOT.search(text) and re.search(r"\bdraws? (?:a|one|an additional) card", low):
        if is_creature and mv <= 3:
            return VALUE, mv, ("" if mv == 2 else f"costs {mv}: counted as a 2-mana creature "
                               "that draws once")
        if not is_creature and not is_spell and ("Enchantment" in t or "Artifact" in t) \
                and re.search(r"at the beginning of|whenever", low):
            return ENGINE, mv, ("" if mv == 3 else
                                f"costs {mv}: counted as a 3-mana extra card every turn")
    if "Land" in card.get("back_type", ""):
        note = "back face is a land: counted as a spell (try --as \"Name=tapland\")"
    return SPELL, max(mv, 1), note


def hints(card):
    return [h for rx, h in HINTS if rx.search(card["oracle_text"])]


def parse_override(s):
    """'Name=kind' or 'Name=spell 5'. Returns (name, kind, mv or None)."""
    if "=" not in s:
        sys.exit(f"--as needs Name=kind, got '{s}'")
    name, kind = (p.strip() for p in s.rsplit("=", 1))
    parts = kind.lower().replace(":", " ").split()
    k, mv = parts[0], (int(parts[1]) if len(parts) > 1 else None)
    if k not in KINDS:
        sys.exit(f"unknown kind '{k}' for {name}. Kinds: {', '.join(KINDS)}")
    return name, k, mv


def sort_deck(library, data, overrides, x=2):
    """Sorts every card. Returns a list of dicts, one per card in the library."""
    ov = {n.lower(): (k, mv) for n, k, mv in overrides}
    seen = {n.lower() for n, _, _ in library}
    for n in ov:
        if n not in seen:
            sys.exit(f"--as names '{n}', which isn't in the deck")
    rows = []
    for name, _, _ in library:
        card = data[name]
        kind, mv, note = sort_card(card, x)
        if name.lower() in ov:
            k, omv = ov[name.lower()]
            kind = k
            mv = omv if omv is not None else (0 if k in (LAND, TAPLAND, FETCH) else mana_value(card, x))
            note = "set with --as"
        flags = hints(card) if kind == SPELL and name.lower() not in ov else []
        rows.append({"name": name, "real_name": card["name"], "kind": kind, "mv": mv,
                     "note": note, "flags": flags})
    return rows


def deck_parts(rows):
    lands = sum(r["kind"] in (LAND, TAPLAND, FETCH) for r in rows)
    tapped = sum(r["kind"] == TAPLAND for r in rows)
    fetches = sum(r["kind"] == FETCH for r in rows)
    ramp = {k: sum(r["kind"] == k for r in rows) for k in RAMP}
    draw = {k: sum(r["kind"] == k for r in rows) for k in DRAWS}
    curve = Counter(min(r["mv"], 8) for r in rows if r["kind"] == SPELL)
    return lands, tapped, fetches, ramp, draw, curve


# ---------------------------------------------------------------- games

def games(lands, tapped, fetches, ramp, draw, curve, commander, n=20000, seed=1, turns=12):
    deck = build_deck(lands, ramp, draw, dict(curve), tapped=tapped, fetches=fetches)
    rng, srng = random.Random(seed), random.Random(seed + 1_000_003)
    t = Tally(turns, commander)
    for _ in range(n):
        h, lib, m = mulligan(deck, rng)
        t.game(play(h, lib, commander, turns, search_rng=srng), m)
    return t.result()


def typical(commander, n, seed):
    """The videos' typical deck: 36 lands, 8 ramp, 10 draw, typical curve."""
    deck = build_deck(36, ramp_mix(8), draw_mix(10))
    rng, srng = random.Random(seed), random.Random(seed + 1_000_003)
    t = Tally(12, commander)
    for _ in range(n):
        h, lib, m = mulligan(deck, rng)
        t.game(play(h, lib, commander, 12, search_rng=srng), m)
    return t.result()


ROWS = [("cmdr_turn", "Commander cast on turn", "{:.2f}"),
        ("no_spell_t1_t4", "No spell cast, turns 1-4", "{:.1%}"),
        ("stuck_t4", "Still on 2 lands, turn 4", "{:.1%}"),
        ("missed_t1_t6", "Missed land drops, turns 1-6", "{:.2f}"),
        ("spent_t1_t6", "Mana on spells, turns 1-6", "{:.1f}"),
        ("spent_t1_t8", "Mana on spells, turns 1-8", "{:.1f}"),
        ("spent_t1_t10", "Mana on spells, turns 1-10", "{:.1f}"),
        ("spent_t1_t12", "Mana on spells, turns 1-12", "{:.1f}"),
        ("wasted_t1_t8", "Mana left unused, turns 1-8", "{:.1f}"),
        ("empty_t8", "Empty hand, end of turn 8", "{:.1%}"),
        ("mulls", "Average mulligans", "{:.2f}")]


# ---------------------------------------------------------------- report

def show_sort(commanders, data, rows, parts):
    lands, tapped, fetches, ramp, draw, curve = parts
    names = ", ".join(data[c[0]]["name"] for c in commanders) or "none found"
    print(f"Commander: {names}")
    print(f"Library: {len(rows)} cards. {lands} lands ({tapped} enter tapped, {fetches} fetchlands), "
          f"{sum(ramp.values())} ramp, {sum(draw.values())} draw, "
          f"{sum(curve.values())} other spells.")
    if curve:
        avg = sum(k * v for k, v in curve.items()) / sum(curve.values())
        print("Other spells by mana value: " +
              "  ".join(f"{k}{'+' if k == 8 else ''}: {v}" for k, v in sorted(curve.items())) +
              f"  (average {avg:.2f})")
    print()
    for kind in KINDS:
        group = [r for r in rows if r["kind"] == kind]
        if not group or kind == SPELL:
            continue
        print(f"{kind} ({len(group)}):")
        counts = Counter(r["name"] for r in group)
        for r in group:
            if r["name"] not in counts:
                continue
            n = counts.pop(r["name"])
            real = f" ({r['real_name']})" if r["real_name"].lower() != r["name"].lower() else ""
            print(f"    {r['name']}{real}" + (f" x{n}" if n > 1 else "") +
                  (f"  [{r['note']}]" if r["note"] else ""))
    odd = list({r["name"]: r for r in rows
                 if r["kind"] == SPELL and (r["flags"] or r["note"])}.values())
    if odd:
        print("\nCounted as plain spells, but their text suggests they might do more "
              "(fix with --as \"Name=kind\"):")
        for r in odd:
            print(f"    {r['name']} (MV {r['mv']}): " +
                  "; ".join(r["flags"] + ([r["note"]] if r["note"] else [])))


def show_games(res, labels):
    print(f"\n{'':32}" + "".join(f"{lab:>16}" for lab in labels))
    for key, label, fmt in ROWS:
        print(f"{label:32}" + "".join(f"{fmt.format(r[key]):>16}" for r in res))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck", help="deck list text file")
    ap.add_argument("--as", dest="as_", action="append", default=[], metavar="NAME=KIND",
                    help='sort a card yourself, e.g. --as "Welcoming Vampire=value" or '
                         '--as "Exsanguinate=spell 6" (repeat as needed)')
    ap.add_argument("--overrides", dest="overrides_file", metavar="FILE",
                    help="a file of Name=kind lines, same as --as")
    ap.add_argument("--commander", type=int, default=None,
                    help="commander's mana value (default: from the list, else 4)")
    ap.add_argument("--x", type=int, default=2, help="value of X for X spells (default 2)")
    ap.add_argument("--sort-only", action="store_true", help="sort the cards, play no games")
    ap.add_argument("--sweep", action="store_true",
                    help="also try 3 fewer to 3 more lands (swapping spells of your most common cost)")
    ap.add_argument("--games", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--offline", action="store_true", help="use card_cache.json only")
    ap.add_argument("--json", action="store_true", help="print the results as JSON")
    a = ap.parse_args(argv)

    commanders, library = read_list(a.deck)
    if not library:
        sys.exit("no cards found in " + a.deck)
    data = lookup(commanders + library, a.offline)
    lines = list(a.as_)
    if a.overrides_file:
        with open(a.overrides_file, encoding="utf-8-sig") as f:
            lines += [ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    ov = [parse_override(s) for s in lines]
    rows = sort_deck(library, data, ov, a.x)
    parts = deck_parts(rows)
    lands, tapped, fetches, ramp, draw, curve = parts
    cmdr = a.commander
    if cmdr is None:
        cmdr = min((mana_value(data[c[0]], a.x) for c in commanders), default=4)
    if not a.json:
        show_sort(commanders, data, rows, parts)
        if len(library) + len(commanders) != 100:
            print(f"\nNote: {len(library) + len(commanders)} cards in all, not 100. "
                  "The sim plays a 99-card library and fills or trims spells to fit.")
        if not commanders and a.commander is None:
            print("\nNote: no commander found (put it in its own first block or under "
                  "'Commander'). Using a 4-mana commander; set it with --commander.")
    if a.sort_only:
        if a.json:
            print(json.dumps({"rows": rows}, indent=2))
        return
    res = [games(lands, tapped, fetches, ramp, draw, curve, cmdr, a.games, a.seed),
           typical(cmdr, a.games, a.seed)]
    labels = ["Your deck", "Typical deck"]
    if a.json:
        print(json.dumps({"rows": rows, "deck": res[0], "typical": res[1]}, indent=2))
        return
    print(f"\n{a.games:,} games each, 12 turns, commander costs {cmdr}. "
          "Typical deck: 36 lands, 8 ramp, 10 draw, the videos' curve.")
    show_games(res, labels)
    if a.sweep and curve:
        mv = max(curve, key=lambda k: (curve[k], -k))
        print(f"\nLand count (adding or cutting {mv}-drops to make room):")
        print(f"{'':12}{'T1-8':>8}{'T1-12':>8}{'2 lands T4':>12}{'missed T1-6':>13}")
        for d in range(-3, 4):
            c = Counter(curve)
            c[mv] -= d
            if c[mv] < 0 or lands + d <= tapped + fetches:
                continue
            r = games(lands + d, tapped, fetches, ramp, draw, c, cmdr, a.games, a.seed)
            print(f"{lands + d:>3} lands{'*' if d == 0 else ' '}  {r['spent_t1_t8']:>8.1f}"
                  f"{r['spent_t1_t12']:>8.1f}{r['stuck_t4']:>12.1%}{r['missed_t1_t6']:>13.2f}")
        print("(* your deck. Mana on spells by turn 8 and turn 12.)")


if __name__ == "__main__":
    main()
