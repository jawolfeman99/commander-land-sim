"""Checks the technical design document says what the code does now.

TECHNICAL_DESIGN.docx is built from design/design.md and the code, so a change
to either leaves it out of date until it's built again.
"""

import glob
import os
import re
import tempfile
import zipfile

from design import build, docx
from tests.checks import support

# A file named in a figure, like run_sims.
NAMED = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")


def check_design() -> int:
    """Checks the design document is built from design.md and today's code."""
    blocks, problems = build.read_source()
    checks = [(problem, False) for problem in problems]
    files = {os.path.basename(name) for name in build.code_files()}
    for drawing in glob.glob(os.path.join(build.FIGURES, "*.svg")):
        with open(drawing, encoding="utf-8") as source:
            named = set(NAMED.findall(source.read()))
        checks += [
            (f"{os.path.basename(drawing)}: no file {name}", name in files)
            for name in sorted(named)
        ]
    current = docx.is_current(build.DOCUMENT, blocks)
    checks.append(
        ("it's out of date: run python design/build.py", current),
    )
    return support.tally("design", checks + _written_once())


def _written_once() -> list[tuple[str, bool]]:
    """Checks a document is only written again when its words change."""
    blocks: list[docx.Block] = [docx.Heading(1, "Title")]
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "packed.docx")
        # The same words, packed as another version of Python might.
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as document:
            for name, contents in docx.parts(blocks).items():
                document.writestr(name, contents)
        same = docx.write(path, blocks)
        changed = docx.write(path, [*blocks, docx.Text("More")])
        with open(path, "wb") as broken:
            broken.write(b"not a document")
        repaired = docx.write(path, blocks)
    return [
        ("the same words aren't written again", not same),
        ("new words are", changed),
        ("and so is a damaged document", repaired),
    ]
