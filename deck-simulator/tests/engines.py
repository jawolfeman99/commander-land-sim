#!/usr/bin/env python3
"""Checks that every episode's sim still plays exactly the same games.

The published videos' numbers must never change by accident: a change to
curve/curve.py, which most episodes share, could shift all of them. This
runs each episode's default command with a small game count and the default
seed, and compares the exact results with tests/expected/engines/.

    python tests/engines.py            # compare (about 30 seconds)
    python tests/engines.py --update   # accept new results

Use --update only for a change meant to alter results, and say so in the
commit. A new episode folder gets a line in RUNS. Needs no internet.
"""

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# The project folder, holding the episode folders.
ROOT = os.path.dirname(os.path.dirname(HERE))
EXPECTED = os.path.join(HERE, "expected", "engines")
GAMES = "500"
# name: (folder, command). Every command gets --games GAMES --json.
RUNS = {
    "landsim": (".", ["landsim.py"]),
    "landsim_rocks": (".", ["landsim.py", "--lands", "36", "--rocks", "6"]),
    "two_land_hand": ("two-land-hand", ["twoland.py", "hand"]),
    "ramp": ("ramp", ["ramp.py", "deck"]),
    "card_draw": ("card-draw", ["draw.py", "deck"]),
    "curve": ("curve", ["curve.py", "deck"]),
    "curve_37": (
        "curve",
        ["curve.py", "deck", "--avg", "3.6", "--lands", "37"],
    ),
    "slow_hand": ("slow-hand", ["slowhand.py", "hand"]),
    "solring": ("solring", ["solring.py", "hand"]),
    "tapped": ("tapped", ["tapped.py", "deck"]),
    "five_lands": ("five-lands", ["fivelands.py", "hand"]),
    "five_lands_cards": (
        "five-lands",
        ["fivelands.py", "hand", "--cards", "2", "3"],
    ),
    "turn3_commander": ("bonus-01-turn3-commander", ["t3cmdr.py", "deck"]),
    "fast_mana": (
        "bonus-02-fast-mana",
        [
            "fastmana.py",
            "deck",
            "--cut-lands",
            "4",
            "--add",
            *("chrome", "diamond", "amber", "mox", "petal", "ritual", "song"),
        ],
    ),
    "mdfc": ("bonus-03-mdfc", ["mdfc.py", "deck"]),
    "deck_thinning": ("bonus-04-deck-thinning", ["thin.py", "deck"]),
    "commander_value": (
        "bonus-09-commander-value",
        ["cmdrvalue.py", "deck", "--makes", "1", "--draws", "1"],
    ),
    "missing_color": ("missing-color", ["missingcolor.py", "hand"]),
    "colors": ("colors", ["fixing.py", "deck", "--colors", "GUR"]),
    "colors_duals": (
        "colors",
        ["fixing.py", "deck", "--colors", "WUBRG", "--duals", "9"],
    ),
    "curve_shape": (
        "curve-shape",
        ["shape.py", "deck", "--curve", *"69609870"],
    ),
    "sisko": (os.path.join(HERE, "sisko"), ["sisko.py", "deck"]),
}
# The same commands with --random-search (land searches take a random land):
# each must match its own saved numbers and differ from the run without it,
# so a command line that drops the flag shows up.
RANDOM_SEARCH = {
    "card_draw": "card_draw_random_search",
    "curve": "curve_random_search",
    "slow_hand": "slow_hand_random_search",
    "solring": "solring_random_search",
    "tapped": "tapped_random_search",
    "turn3_commander": "turn3_commander_random_search",
}
RUNS |= {
    random_search: (RUNS[plain][0], [*RUNS[plain][1], "--random-search"])
    for plain, random_search in RANDOM_SEARCH.items()
}


def run(name: str) -> tuple[str, object]:
    """Runs one command and returns (name, its JSON result).

    Raises:
        RuntimeError: The command failed.
    """
    folder, command = RUNS[name]
    finished = subprocess.run(  # noqa: S603 (fixed commands, no shell)
        [sys.executable, *command, "--games", GAMES, "--json"],
        cwd=os.path.join(ROOT, folder),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        check=False,
    )
    if finished.returncode:
        raise RuntimeError(f"{name} failed:\n{finished.stderr[-2000:]}")
    return name, json.loads(finished.stdout)


def differences(expected: object, actual: object, path: str = "") -> list[str]:
    """Lists every value that changed, as "path: before -> after"."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        lines = []
        for key in sorted(set(expected) | set(actual), key=str):
            lines += differences(
                expected.get(key), actual.get(key), f"{path}.{key}"
            )
        return lines
    if expected != actual:
        return [f"{path.lstrip('.')}: {expected!r} -> {actual!r}"]
    return []


def main() -> None:
    """Runs every command; exits with 1 if any result changed."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--update", action="store_true", help="save the current results"
    )
    args = parser.parse_args()
    os.makedirs(EXPECTED, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        results = dict(pool.map(run, RUNS))
    failures = 0
    for name in RUNS:
        path = os.path.join(EXPECTED, name + ".json")
        if args.update or not os.path.exists(path):
            with open(path, "w", encoding="utf-8", newline="\n") as saved:
                json.dump(results[name], saved, indent=1, sort_keys=True)
                saved.write("\n")
            print(f"saved  {name}")
            continue
        with open(path, encoding="utf-8") as saved:
            changes = differences(json.load(saved), results[name])
        if changes:
            failures += 1
            print(f"FAIL   {name}: {len(changes)} numbers changed")
            for line in changes[:10]:
                print("    " + line)
        else:
            print(f"ok     {name}")
    for plain, random_search in RANDOM_SEARCH.items():
        if results[plain] == results[random_search]:
            failures += 1
            print(f"FAIL   {random_search}: --random-search changed nothing")
    if failures:
        print(
            f"\n{failures} sims play differently. If that's meant: "
            "python tests/engines.py --update (and say so in the commit)"
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
