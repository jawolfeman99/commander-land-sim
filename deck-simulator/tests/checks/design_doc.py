"""Checks the technical design document says what the code does now.

TECHNICAL_DESIGN.docx is built from design/design.md and the code, so a change
to either leaves it out of date until it's built again.
"""

import glob
import os
import re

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
    current = docx.read(build.DOCUMENT) == docx.parts(blocks)
    checks.append(
        ("it's out of date: run python design/build.py", current),
    )
    return support.tally("design", checks)
