"""Checks the guides: every file, check and page they point to is there.

ARCHITECTURE.md is where to look up which file to edit for a change, and what
to run to check it. So renaming a file or a check fails here until the guides
say so too.
"""

import os
import re
from collections.abc import Collection, Iterator

import modules
from tests.checks import support

# The guides, from the simulator's folder.
GUIDES = ("ARCHITECTURE.md", "README.md", "../CLAUDE.md", "design/design.md")
# `code` within a line (a block of commands has three marks, not one).
CODE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
LINK = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
# Folders with no code of this project in them.
NOT_OURS = {"cache", "results", "node_modules", "build"}


def check(names: Collection[str]) -> int:
    """Checks that what the guides name is there.

    Args:
        names: Every check there is, as check.py takes them.

    Returns:
        How many failed.
    """
    code = _python_files()
    checks = []
    for guide in GUIDES:
        path = os.path.normpath(os.path.join(modules.SIM_ROOT, guide))
        text = _read(path)
        for said in sorted(set(CODE.findall(text))):
            checks += [
                (f"{guide}: no file {word}", _is_there(word, code))
                for word in said.split()
                if re.fullmatch(r"[\w./-]+\.py", word)
            ]
            checks += [
                (f"{guide}: check.py has no check {name}", name in names)
                for name in _checks_run(said)
            ]
        checks += [
            (f"{guide}: nothing at {target}", _leads_somewhere(target, path))
            for target in sorted(set(LINK.findall(text)))
            if "://" not in target
        ]
    table = _table_checks(_read(os.path.join(modules.SIM_ROOT, GUIDES[0])))
    checks += [
        (f"{GUIDES[0]}'s table: no check {name}", name in names)
        for name in table
    ]
    checks.append(("the table of where to make a change is read", table != []))
    return support.tally("guides", checks)


def _read(path: str) -> str:
    """Returns a guide's text."""
    with open(path, encoding="utf-8") as guide_file:
        return guide_file.read()


def _python_files() -> list[str]:
    """Lists the project's Python files, as "/curve/curve.py"."""
    found = []
    for folder, inside, files in os.walk(modules.PROJECT_ROOT):
        inside[:] = [
            name
            for name in inside
            if name not in NOT_OURS and not name.startswith(".")
        ]
        where = os.path.relpath(folder, modules.PROJECT_ROOT)
        found += [
            "/" + os.path.join(where, name).replace(os.sep, "/")
            for name in files
            if name.endswith(".py")
        ]
    return found


def _is_there(name: str, code: list[str]) -> bool:
    """Says whether a file is there, named by all or the end of its path."""
    return any(path.endswith("/" + name.lstrip("./")) for path in code)


def _checks_run(said: str) -> Iterator[str]:
    """Yields the checks a command runs: "check.py report charts"."""
    words = said.split()
    for number, word in enumerate(words):
        if word.endswith("check.py") and "_" not in word:
            for name in words[number + 1 :]:
                if not re.fullmatch(r"[a-z][a-z-]*", name):
                    return
                yield name


def _table_checks(text: str) -> list[str]:
    """Lists the checks in the table that says where to make a change."""
    part = text.partition("## Where to make a change")[2].partition("\n#")[0]
    rows = [line.strip("| ").split("|") for line in part.splitlines()]
    return [
        word
        for row in rows
        if len(row) == 3
        for said in CODE.findall(row[2])
        for word in said.split()
        if not word.endswith(".py")
    ]


def _leads_somewhere(target: str, guide: str) -> bool:
    """Says whether a link's file and heading are there."""
    name, _, heading = target.partition("#")
    path = os.path.join(os.path.dirname(guide), name) if name else guide
    if not os.path.exists(path):
        return False
    if not heading:
        return True
    # GitHub's own way of naming a heading in a link.
    slugs = {
        re.sub(r"[^\w\- ]", "", line.lstrip("# ").lower()).replace(" ", "-")
        for line in _read(path).splitlines()
        if line.startswith("#")
    }
    return heading in slugs
