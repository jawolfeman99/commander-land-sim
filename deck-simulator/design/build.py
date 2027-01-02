"""Builds TECHNICAL_DESIGN.docx from design.md and the code.

design.md holds the document's words. What the code already says is filled in
from it here, so the document can't disagree: {{kinds}} is a count, and a line
with {{table questions}} or {{files options, staging}} is a whole table. To
change the document, edit design.md (never the .docx), then, from
deck-simulator/:

    python design/build.py

"python tests/check.py design" fails until that's done, and when a file in
modules/ isn't in the document's list of files, or uses one in a layer above
its own.

The figures are drawn from the .svg files in figures/. After changing one,
name a Chrome or Edge browser to draw the pictures again with:

    python design/build.py --figures "C:/.../msedge.exe"
"""

import argparse
import ast
import collections
import glob
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator

# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import modules
from design import docx
from modules import (
    cardsort,
    health,
    keywords,
    legality,
    options,
    questions,
    result_pages,
    scryfall,
    whole_deck,
)
from tests.checks import support

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "design.md")
FIGURES = os.path.join(HERE, "figures")
DOCUMENT = os.path.join(modules.SIM_ROOT, "TECHNICAL_DESIGN.docx")

FILLED = re.compile(r"\{\{([^{}]+)\}\}")
FIGURE = re.compile(r'!\[(?P<caption>.+)\]\((?P<file>\S+) "(?P<shows>.+)"\)')
NUMBERED = re.compile(r"\d+\. ")
# A picture has this many dots for each of its drawing's, to stay sharp.
SHARPNESS = 2


def values() -> dict[str, str]:
    """Returns the facts design.md names within a line: {name: words}."""
    typical = whole_deck.TYPICAL
    usual = options.read("", [])
    marked = collections.Counter(each.does for each in keywords.KEYWORDS)
    return {
        "kinds": str(len(cardsort.KINDS)),
        "questions": str(len(questions.QUESTIONS)),
        "signs": str(len(health.SIGNS)),
        "keywords": str(len(keywords.KEYWORDS)),
        "games": f"{usual.games:,}",
        "batches": str(usual.batches),
        "typical deck": f"{typical['lands']} lands, {typical['ramp']} ramp "
        f"and {typical['draw']} card draw",
        "cards kept": f"{scryfall.REFRESH_DAYS} days",
        "most searched": str(scryfall.MOST_SEARCHED),
        "bracket date": legality.long_date(legality.RULES_DATE),
        "bracket age": f"{legality.RULES_AGE.days} days",
        "test decks": str(len(os.listdir(support.DECKS))),
        "popular cards": f"{len(support.read_json(support.POPULAR)):,}",
    } | {does.name: str(marked[does]) for does in keywords.Does}


def _kinds() -> docx.Table:
    """Lists the kinds a card can be, and what each is played as."""
    return docx.Table(
        ["Kind", "On the decklist page", "How the sims play it"],
        [
            [f"`{kind}`", *result_pages.KINDS[kind][:2]]
            for kind in cardsort.KINDS
        ],
        [15, 25, 54],
    )


def _questions() -> docx.Table:
    """Lists the questions in the order they're asked."""
    return docx.Table(
        ["File", "What it asks"],
        [
            [f"`{asked.folder.replace('-', '_')}`", asked.text]
            for asked in questions.QUESTIONS.values()
        ],
        [23, 71],
    )


def _signs() -> docx.Table:
    """Lists the vital signs and their limits."""

    def limit(sign: health.Sign, worse: float) -> str:
        if sign.percent:
            return f"{worse * 100:.0f} percentage points"
        # "Mana" has no plural.
        return f"{worse:g} {'turns' if sign.unit == 'turn' else sign.unit}"

    return docx.Table(
        [
            "Sign",
            "Measured by",
            "Healthy if no worse by",
            "Needs work if worse by over",
        ],
        [
            [
                sign.name,
                sign.measure,
                limit(sign, sign.healthy),
                limit(sign, sign.watch),
            ]
            for sign in health.SIGNS
        ],
        [22, 32, 19, 21],
    )


TABLES = {"kinds": _kinds, "questions": _questions, "signs": _signs}


def code_files() -> dict[str, str]:
    """Returns the program's files: {"questions/plan": its code}."""
    root = os.path.join(modules.SIM_ROOT, "modules")
    paths = {
        os.path.relpath(path, root)[:-3].replace(os.sep, "/"): path
        for path in glob.glob(f"{root}/**/*.py", recursive=True)
    }
    paths["analyze"] = os.path.join(modules.SIM_ROOT, "analyze.py")
    found = {}
    for name, path in sorted(paths.items()):
        with open(path, encoding="utf-8") as code:
            found[name] = code.read()
    return found


def _uses(code: str) -> set[str]:
    """Returns the program's files that one imports."""
    used = set()
    for line in ast.walk(ast.parse(code)):
        if isinstance(line, ast.Import):
            names = [each.name for each in line.names]
        elif isinstance(line, ast.ImportFrom):
            names = [f"{line.module}.{each.name}" for each in line.names]
        else:
            continue
        for name in names:
            package, _, inside = name.partition(".")
            if package == "modules":
                used.add(inside.replace(".", "/") or "__init__")
    return {"questions/__init__" if n == "questions" else n for n in used}


class Files:
    """The program's files, and the layers design.md puts them in.

    Attributes:
        problems: What's wrong with the layers, each in a sentence.
    """

    def __init__(self) -> None:
        """Reads every file."""
        self._code = code_files()
        self._uses = {name: _uses(code) for name, code in self._code.items()}
        self._layers: list[list[str]] = []
        self.problems: list[str] = []

    def layer(self, said: str) -> docx.Table:
        """Lists one layer's files, named as "run_sims, questions/*"."""
        names: list[str] = []
        for word in said.split(", "):
            matching = [
                name
                for name in self._code
                if name == word
                or (word.endswith("/*") and name.startswith(word[:-1]))
            ]
            if not matching:
                self.problems.append(f"design.md lists {word}, which is gone")
            names += matching
        self._layers.append(names)
        return docx.Table(
            ["File", "What it's for", "Used by"],
            [
                [
                    f"`{name}`",
                    self._purpose(name),
                    str(sum(name in used for used in self._uses.values())),
                ]
                for name in names
            ],
            [26, 58, 10],
        )

    def _purpose(self, name: str) -> str:
        """Returns the first line a file says about itself."""
        said = ast.get_docstring(ast.parse(self._code[name])) or ""
        return said.partition("\n")[0]

    def check(self) -> None:
        """Notes the files in no layer or two, and links to a layer above."""
        listed = collections.Counter(
            name for layer in self._layers for name in layer
        )
        self.problems += [
            f"design.md lists {name} {listed[name]} times, not once"
            for name in self._code
            if listed[name] != 1
        ]
        above: set[str] = set()
        for layer in self._layers:
            self.problems += [
                f"{name} uses {used}, in a layer above it"
                for name in layer
                for used in sorted(self._uses[name] & above)
            ]
            above |= set(layer)


def _pieces(text: str) -> Iterator[str]:
    """Yields design.md's blocks: what's between its blank lines."""
    # A note to whoever edits it isn't part of the document.
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    for piece in re.split(r"\n\s*\n", text.strip()):
        yield piece.strip()


def _cells(line: str) -> list[str]:
    """Splits a table's line into its cells."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _block(piece: str) -> docx.Block:
    """Reads one block, once the facts in it are filled in."""
    lines = piece.split("\n")
    if heading := re.fullmatch(r"(#+) (.+)", piece):
        return docx.Heading(len(heading[1]), heading[2])
    if figure := FIGURE.fullmatch(piece):
        with open(os.path.join(HERE, figure["file"]), "rb") as picture:
            return docx.Figure(
                picture.read(), figure["shows"], figure["caption"]
            )
    if piece.startswith("```"):
        return docx.Code(lines[1:-1])
    if piece.startswith("|"):
        head, rule, *rows = lines
        # The dashes under each heading are its column's share of the width.
        return docx.Table(
            _cells(head),
            [_cells(row) for row in rows],
            [len(dashes) for dashes in _cells(rule)],
        )
    # A line that doesn't start an item goes on with the one before it.
    if piece.startswith("- "):
        return docx.Items(_items(r"\n- ", "\n" + piece), numbered=False)
    if NUMBERED.match(piece):
        return docx.Items(_items(r"\n\d+\. ", "\n" + piece), numbered=True)
    return docx.Text(" ".join(lines))


def _items(start: str, text: str) -> list[str]:
    """Splits a list into its items."""
    return [" ".join(item.split()) for item in re.split(start, text)[1:]]


def read_source() -> tuple[list[docx.Block], list[str]]:
    """Reads design.md, filled in from the code.

    Returns:
        The document's blocks, and what in design.md no longer fits the code.
    """
    with open(SOURCE, encoding="utf-8") as source:
        text = source.read()
    facts = values()
    files = Files()
    blocks: list[docx.Block] = []
    problems = []
    for piece in _pieces(text):
        whole = FILLED.fullmatch(piece)
        what, _, which = (whole[1] if whole else "").partition(" ")
        if what == "contents":
            blocks.append(docx.Contents())
        elif what == "table" and which in TABLES:
            blocks.append(TABLES[which]())
        elif what == "files":
            blocks.append(files.layer(which))
        else:
            problems += [
                f"design.md asks for {{{{{name}}}}}, which build.py can't fill"
                for name in FILLED.findall(piece)
                if name not in facts
            ]
            filled = FILLED.sub(lambda m: facts.get(m[1], m[0]), piece)
            blocks.append(_block(filled))
    files.check()
    asked = set(FILLED.findall(text))
    # A new way to mark a keyword, say, which the document should explain.
    problems += [
        f"design.md never says {{{{{name}}}}}"
        for name in [*facts, *(f"table {name}" for name in TABLES)]
        if name not in asked
    ]
    return blocks, problems + files.problems


def draw_figures(browser: str) -> None:
    """Draws each .svg in figures/ as a picture, with a browser."""
    for drawing in sorted(glob.glob(os.path.join(FIGURES, "*.svg"))):
        with open(drawing, encoding="utf-8") as source:
            svg = source.read()
        size = re.search(r'width="(\d+)" height="(\d+)"', svg)
        if not size:
            sys.exit(f"{drawing} doesn't say its width and height.")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            page = os.path.join(folder, "page.html")
            with open(page, "w", encoding="utf-8") as out:
                out.write(f'<meta charset="utf-8"><body style="margin:0">{svg}')
            subprocess.run(  # noqa: S603  (the browser you named)
                [
                    browser,
                    "--headless=new",
                    f"--user-data-dir={folder}",
                    "--hide-scrollbars",
                    f"--force-device-scale-factor={SHARPNESS}",
                    f"--window-size={size[1]},{size[2]}",
                    f"--screenshot={drawing[:-4]}.png",
                    "file:///" + page.replace(os.sep, "/"),
                ],
                check=True,
                capture_output=True,
                timeout=60,
            )


def main() -> None:
    """Builds the document; exits with 1 if design.md needs a change first."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--figures",
        metavar="BROWSER",
        help="draw the pictures again first, with this browser's program",
    )
    args = parser.parse_args()
    if args.figures:
        draw_figures(args.figures)
    blocks, problems = read_source()
    if problems:
        sys.exit("\n".join(problems))
    docx.write(DOCUMENT, blocks)
    print(f"Saved {DOCUMENT}")


if __name__ == "__main__":
    main()
