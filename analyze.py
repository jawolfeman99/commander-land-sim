#!/usr/bin/env python3
"""
Check any Commander deck with every sim in this project.

Give it a decklist as text (a Moxfield, Archidekt, Arena or MTGO export).
It looks up every card on Scryfall (once: after that the cards are cached),
sorts them into lands, ramp, draw and other spells, and runs the list through
every folder's sim, each asking the question from its video.

    python3 analyze.py mydeck.txt
    python3 analyze.py mydeck.txt --games 3000                 # quick look
    python3 analyze.py mydeck.txt --sims ramp tapped curve     # just these
    python3 analyze.py mydeck.txt --commander "Atraxa, Praetors' Voice"
    python3 analyze.py mydeck.txt --overrides fixes.txt        # correct the sorting
    python3 analyze.py mydeck.txt --classify-only              # check the sorting first
    python3 analyze.py mydeck.txt --refresh-lists              # re-fetch banned/Game Changers

It also flags banned cards and lists your Game Changers, with the lowest
Commander bracket they allow. Those two lists come from Scryfall and are
re-fetched daily, so bans, unbans and Game Changer changes show up on their own.

Writes a folder next to your list (mydeck/) with:
    deck.json            every card's Scryfall data, its kind and the deck's counts
    classification.csv   each card's kind and the rule that picked it
    sims.csv             each sim's question and answer
    report.txt           what's printed on screen

The sorting is done by text rules, so check classification.csv. To fix a
card, put a line like "Smothering Tithe = rock" in a text file and pass it
with --overrides (see tools/classify.py for the kinds).

Only the first run of a new deck needs internet. Python standard library only.
"""
import argparse
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from tools import classify, deckfile, legality, scryfall  # noqa: E402
from tools.run_sims import SIMS, describe, run_all  # noqa: E402


class Tee:
    """Prints a line and keeps it for report.txt."""

    """Prints a line and keeps it for report.txt."""
    def __init__(self):
        self.lines = []

    def __call__(self, line=""):
        print(line)
        self.lines.append(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("decklist")
    parser.add_argument("--commander", action="append",
                        help="your commander's exact name (twice for partners)")
    parser.add_argument("--overrides", help="file of 'Card Name = kind' lines")
    parser.add_argument("--sims", nargs="+", choices=SIMS, help="run only these (default: all)")
    parser.add_argument("--games", type=int, default=20000)
    parser.add_argument("--out", help="output folder (default: next to the list, named after it)")
    parser.add_argument("--classify-only", action="store_true",
                        help="sort the cards, run no sims")
    parser.add_argument("--offline", action="store_true",
                        help="use cached cards and the saved banned/Game Changer lists only")
    parser.add_argument("--no-commander-ability", action="store_true",
                        help="the commander does nothing once cast, as in the videos")
    parser.add_argument("--refresh-lists", action="store_true",
                        help="fetch the banned and Game Changer lists now, even if a day hasn't passed")
    args = parser.parse_args()

    log = Tee()
    parsed = deckfile.read(args.decklist)
    if parsed.get("copies"):
        log(f"Note: every card in this list is there {parsed['copies']} times (the whole deck "
            f"{parsed['copies']} times over), so it's read as one copy of each.")
    names = deckfile.all_names(parsed) + list(args.commander or [])
    try:
        cards = scryfall.lookup(names, offline=args.offline, log=log)
    except scryfall.Unreachable as error:
        raise SystemExit(f"{error}\nCheck your internet connection and run it again. "
                         f"(--offline runs with the cached cards only, skipping the rest.)")
    unknown = sorted({name for name in names if name not in cards})
    if args.offline and unknown and len(unknown) * 2 > len(set(names)):
        raise SystemExit(f"{len(unknown)} of {len(set(names))} cards aren't in the card cache "
                         f"yet, too many to check the deck without them. Run once without "
                         f"--offline to fetch them from Scryfall.")
    if not set(names) - set(unknown):
        raise SystemExit("None of the cards in this list were found on Scryfall. Is it a "
                         "decklist (one card per line, like \"1 Sol Ring\")?")
    commander = classify.find_commander(parsed, cards, args.commander)
    if parsed.get("commander_from"):
        log(f"Commander: {commander[0]}, taken from the {parsed['commander_from']} line (it's out "
            f"of A-Z order and every card fits its colors). If that's wrong, use --commander.")
    commander_cards = [cards[name] for name in commander if name in cards]
    problem = classify.commander_problem(commander_cards)
    companion = classify.find_companion(parsed, cards, commander)
    entries, deck_profile = classify.build(parsed, cards, commander,
                                           classify.read_overrides(args.overrides))

    stem = os.path.splitext(os.path.basename(args.decklist))[0]
    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.decklist)), stem)
    os.makedirs(out_dir, exist_ok=True)

    log(f"Deck: {args.decklist}")
    if problem:
        log(f"Warning: {problem}.")
    for name, release in classify.unreleased(names, cards):
        log(f"Note: {name} isn't out until {release}, so it isn't legal yet (Scryfall lists "
            f"previewed cards as not legal until their set comes out).")
    never_legal = classify.not_legal(names, cards)
    if never_legal:
        log(f"Warning: not Commander cards at all (Un-set acorn, Alchemy or playtest "
            f"cards): {', '.join(never_legal)}")
    if companion:
        log(f"Companion (outside the deck, not played by the sims): {', '.join(companion)}")
    if unknown:
        where = "not in the card cache (--offline)" if args.offline else "not found on Scryfall"
        log(f"Skipped, {where}: {', '.join(unknown)}")
    rules = classify.deck_rules([cards[name] for name in commander if name in cards])
    if not commander:
        log("No commander found (use --commander \"Name\"); the sims assume a 4-mana commander.")
    else:
        for line in rules["said"]:
            log(f"Deck-building rule from your commander: {line}.")
        if rules["unknown"]:
            # A new Rulebreaker-style card this code can't read yet: say so and
            # skip the checks it could change, rather than give wrong warnings.
            log("Note: your commander changes the deck-building rules in a way this tool "
                "doesn't read yet, so the color and deck-size checks are skipped: "
                + "; ".join(f'"{line}"' for line in rules["unknown"]))
        off_color = classify.outside_colors(entries, cards, commander, rules)
        if off_color:
            log(f"Warning: not in your commander's colors, so not legal in this deck: "
                f"{', '.join(off_color)}")
    for name, copies, allowed in classify.duplicates(entries, cards, commander, parsed):
        log(f"Warning: {copies} copies of {name}; "
            + ("Commander decks allow one of each card (basic lands aside)." if allowed == 1
               else f"its text allows up to {allowed}."))
    lists = legality.load_lists(offline=args.offline, refresh=args.refresh_lists, log=log)
    if lists:
        in_deck = [cards[name]["name"] for name in commander if name in cards] \
            + [entry["name"] for entry in entries]
        legal = legality.check(in_deck, lists, [cards[name]["name"] for name in companion])
        for line in legality.describe(legal, lists["fetched"]):
            log(line)
    else:
        legal = None
        log("Note: no banned or Game Changer lists saved yet, and --offline: skipped.")
    expected = 100 - max(1, len(commander))
    if not commander and deck_profile["cards"] == 100:
        log("Note: 100 cards and no commander set apart. If your commander is one of them, "
            "name it with --commander so it isn't shuffled into the library.")
    elif deck_profile["cards"] != expected and not rules["unknown"] \
            and not (rules["no_max_size"] and deck_profile["cards"] > expected):
        log(f"Note: {deck_profile['cards']} cards besides the commander (expected {expected})."
            + ("" if classify.fit_to(deck_profile, 99) is not deck_profile
               or deck_profile["cards"] < classify.MIN_CARDS
               else " The sims always play a 99-card library."))
    if parsed.get("arena") and deck_profile["cards"] < expected - 1:
        log("Note: this is an MTG Arena export, which leaves out cards that aren't on Arena "
            "(often the commander too). Export as text or MTGO for the whole deck.")
    too_few = deck_profile["cards"] < classify.MIN_CARDS
    if too_few and not args.classify_only:
        log(f"Note: only {deck_profile['cards']} cards, too few to play as a Commander deck "
            f"(the sims need at least {classify.MIN_CARDS}). The cards are sorted below; "
            f"the sims are skipped.")
    fitted = classify.fit_to(deck_profile, 99)
    if fitted is not deck_profile:
        deck_profile = fitted
        log(f"Note: the sims play a 99-card library, so your {deck_profile['fitted_from']} cards "
            f"are scaled {'down' if deck_profile['fitted_from'] > 99 else 'up'} to 99 with the "
            f"same share of lands, ramp, draw and spells. Chances per draw stay the same.")
    log(f"As the sims see it: {describe(deck_profile)}")
    if args.no_commander_ability:
        deck_profile["commander_ability"] = {}
        log("  Your commander does nothing once it's cast (--no-commander-ability).")
    elif deck_profile.get("commander_ability_notes"):
        log("  Your commander's own ability: "
            + "; ".join(deck_profile["commander_ability_notes"]) + ".")
    odd_mana = {}
    for entry in entries:
        if entry["not_modeled"]:
            odd_mana.setdefault(entry["not_modeled"], []).append(entry["name"])
    if odd_mana:
        log("  The sims have no card for these, so your deck is a bit faster than they show:")
        for why, names in odd_mana.items():
            log(f"    {', '.join(names)}: {why}")
    for kind in classify.KINDS:
        if kind == "spell":
            continue
        group = [entry for entry in entries if entry["kind"] == kind]
        if not group:
            continue
        label = {"land": "Lands that enter tapped or fetch"}.get(kind, kind.capitalize())
        if kind == "land":
            group = [entry for entry in group if entry["tapped"] or entry["fetch"]]
            if not group:
                continue
        log(f"  {label}: " + ", ".join(
            entry["name"] + (f" x{entry['qty']}" if entry["qty"] > 1 else "")
            + (" (tapped, fetch)" if kind == "land" and entry["tapped"] and entry["fetch"]
               else " (fetch)" if kind == "land" and entry["fetch"] else "")
            for entry in group))
    log()

    with open(os.path.join(out_dir, "classification.csv"), "w", newline="",
              encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=["name", "listed_as", "qty", "mv", "kind",
                                                      "tapped", "fetch", "why",
                                                      "not_modeled"],
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(entries)
    deck_json = {"decklist": os.path.abspath(args.decklist), "commander": commander,
                 "profile": deck_profile, "legality": legal,
                 "cards": [dict(entry, card=cards.get(entry["listed_as"])) for entry in entries],
                 "commander_cards": [cards[name] for name in commander if name in cards]}
    with open(os.path.join(out_dir, "deck.json"), "w", encoding="utf-8") as json_file:
        json.dump(deck_json, json_file, indent=1, ensure_ascii=False)

    if not args.classify_only and not too_few:
        log(f"{args.games:,} games per run.\n")
        rows = run_all(deck_profile, args.games, args.sims, log=log)
        with open(os.path.join(out_dir, "sims.csv"), "w", newline="",
                  encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    with open(os.path.join(out_dir, "report.txt"), "w", encoding="utf-8") as report_file:
        report_file.write("\n".join(log.lines) + "\n")
    print(f"\nWrote {out_dir}{os.sep}")


if __name__ == "__main__":
    main()
