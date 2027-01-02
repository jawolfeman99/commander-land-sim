"""Writes a Word document with Python alone: headings, lists, tables, figures.

A .docx file is a zip of XML files. This writes the few that Word needs, for
the blocks build.py reads from design.md. The same blocks always give the same
file contents, so check.py design can tell whether the document is current.

Typical use:

    docx.write("out.docx", [docx.Heading(1, "Title"), docx.Text("Words")])
"""

import dataclasses
import re
import struct
import zipfile
from xml.sax import saxutils

# Word measures in twentieths of a point: the page is US Letter, and WIDTH is
# what's left between its margins.
PAGE = (12240, 15840)
MARGIN = 1440
WIDTH = PAGE[0] - 2 * MARGIN
# Pictures are measured in EMU, 635 to a twentieth of a point.
EMU = 635
BLUE, INK, GRAY, PALE, LINE = "1F4E79", "222222", "595959", "F3F5F8", "BFC7D1"
# A table's cell that says only this gets a color.
CELL_COLORS = {"Strong": "DDEFE0", "Good": "FFF3D1"}
# The bold and `code` within a line.
MARKS = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")
# A zip keeps each file's time. One fixed time keeps the document the same.
ZIP_TIME = (2027, 1, 1, 0, 0, 0)

_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_DRAWING = "http://schemas.openxmlformats.org/drawingml/2006"
_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_NAMES = (
    f'xmlns:w="{_WORD}" xmlns:r="{_OFFICE}" '
    f'xmlns:wp="{_DRAWING}/wordprocessingDrawing"'
)


@dataclasses.dataclass(frozen=True)
class Heading:
    """A heading: level 1 is the title, 2 a section, 3 a part of one."""

    level: int
    text: str


@dataclasses.dataclass(frozen=True)
class Text:
    """A paragraph."""

    text: str


@dataclasses.dataclass(frozen=True)
class Items:
    """A list, with numbers or bullets."""

    items: list[str]
    numbered: bool


@dataclasses.dataclass(frozen=True)
class Code:
    """Lines to type or read as they are."""

    lines: list[str]


@dataclasses.dataclass(frozen=True)
class Table:
    """A table, with each column's share of the width."""

    head: list[str]
    rows: list[list[str]]
    shares: list[int]


@dataclasses.dataclass(frozen=True)
class Figure:
    """A picture (a PNG), what it shows in words, and its caption."""

    png: bytes
    shows: str
    caption: str


@dataclasses.dataclass(frozen=True)
class Contents:
    """Links to the document's sections."""


Block = Heading | Text | Items | Code | Table | Figure | Contents


def _runs(text: str) -> str:
    """Writes a line's words, with its **bold** and `code`."""
    written = []
    for part in MARKS.split(text):
        look = ""
        words = part
        if part.startswith("**"):
            words, look = part[2:-2], "<w:b/>"
        elif part.startswith("`"):
            words, look = part[1:-1], '<w:rStyle w:val="Code"/>'
        if words:
            written.append(_run(words, look))
    return "".join(written)


def _run(words: str, look: str = "") -> str:
    """Writes words that all look the same."""
    styled = f"<w:rPr>{look}</w:rPr>" if look else ""
    return (
        f'<w:r>{styled}<w:t xml:space="preserve">'
        f"{saxutils.escape(words)}</w:t></w:r>"
    )


def _paragraph(style: str, inside: str, settings: str = "") -> str:
    """Writes one paragraph."""
    return (
        f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{settings}</w:pPr>'
        f"{inside}</w:p>"
    )


def _gap(height: int) -> str:
    """Writes the space after a table or some code."""
    return _paragraph(
        "BodyText",
        "",
        f'<w:spacing w:before="0" w:after="0" w:line="{height}" '
        'w:lineRule="exact"/>',
    )


def _table(table: Table) -> str:
    """Writes a table whose head repeats on each page it runs to."""
    total = sum(table.shares)
    widths = [WIDTH * share // total for share in table.shares]
    widths[-1] += WIDTH - sum(widths)
    edges = "".join(
        f'<w:{edge} w:val="single" w:sz="4" w:space="0" w:color="{LINE}"/>'
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    margins = "".join(
        f'<w:{edge} w:w="{room}" w:type="dxa"/>'
        for edge, room in (
            ("top", 60),
            ("left", 100),
            ("bottom", 60),
            ("right", 100),
        )
    )
    columns = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    head = "".join(
        _cell(
            _run(words, '<w:b/><w:color w:val="FFFFFF"/>'),
            width,
            BLUE,
            "<w:keepNext/>",
        )
        for words, width in zip(table.head, widths, strict=True)
    )
    rows = "".join(
        "<w:tr><w:trPr><w:cantSplit/></w:trPr>"
        + "".join(
            _cell(_runs(words), width, CELL_COLORS.get(words, ""))
            for words, width in zip(row, widths, strict=True)
        )
        + "</w:tr>"
        for row in table.rows
    )
    return (
        f'<w:tbl><w:tblPr><w:tblW w:w="{WIDTH}" w:type="dxa"/>'
        f'<w:tblBorders>{edges}</w:tblBorders><w:tblLayout w:type="fixed"/>'
        f"<w:tblCellMar>{margins}</w:tblCellMar></w:tblPr>"
        f"<w:tblGrid>{columns}</w:tblGrid>"
        f"<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>{head}</w:tr>"
        f"{rows}</w:tbl>{_gap(160)}"
    )


def _cell(inside: str, width: int, color: str, settings: str = "") -> str:
    """Writes one cell of a table."""
    shade = (
        f'<w:shd w:val="clear" w:color="auto" w:fill="{color}"/>'
        if color
        else ""
    )
    return (
        f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}</w:tcPr>'
        f"{_paragraph('TableText', inside, settings)}</w:tc>"
    )


def _figure(figure: Figure, number: int) -> str:
    """Writes a picture as wide as the page's text, and its caption."""
    # A PNG says its size in its first bytes.
    across, down = struct.unpack(">II", figure.png[16:24])
    wide = WIDTH * EMU
    high = wide * down // across
    shows = saxutils.quoteattr(figure.shows)
    picture = f"{_DRAWING}/picture"
    drawn = (
        '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{wide}" cy="{high}"/>'
        f'<wp:docPr id="{number}" name="Figure {number}" descr={shows}/>'
        f'<a:graphic xmlns:a="{_DRAWING}/main"><a:graphicData uri="{picture}">'
        f'<pic:pic xmlns:pic="{picture}"><pic:nvPicPr>'
        f'<pic:cNvPr id="{number}" name="figure{number}.png"/><pic:cNvPicPr/>'
        f'</pic:nvPicPr><pic:blipFill><a:blip r:embed="figure{number}"/>'
        "<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm>"
        f'<a:off x="0" y="0"/><a:ext cx="{wide}" cy="{high}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )
    return _paragraph("BodyText", drawn, "<w:keepNext/>") + _paragraph(
        "Caption", _runs(f"Figure {number}. {figure.caption}")
    )


def _contents(sections: list[tuple[str, str]]) -> str:
    """Writes the links to the sections, as Word's own table of contents.

    Args:
        sections: Each one's bookmark and name.
    """
    start = (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r>'
        '<w:instrText xml:space="preserve"> TOC \\o "1-1" \\n \\h '
        '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    )
    end = '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    last = len(sections) - 1
    return "".join(
        _paragraph(
            "TOC1",
            (start if place == 0 else "")
            + f'<w:hyperlink w:anchor="{mark}">{_run(name)}</w:hyperlink>'
            + (end if place == last else ""),
        )
        for place, (mark, name) in enumerate(sections)
    )


def _heading(heading: Heading, number: int) -> str:
    """Writes a heading, with the bookmark the contents link to."""
    if heading.level == 1:
        return _paragraph("Title", _runs(heading.text))
    return _paragraph(
        f"Heading{heading.level - 1}",
        f'<w:bookmarkStart w:id="{number}" w:name="_Toc{number}"/>'
        f'{_runs(heading.text)}<w:bookmarkEnd w:id="{number}"/>',
    )


def _body(blocks: list[Block]) -> str:
    """Writes every block in order."""
    sections = [
        (f"_Toc{number}", block.text)
        for number, block in enumerate(blocks)
        if isinstance(block, Heading) and block.level == 2
    ]
    written = []
    figures = numbered = 0
    for number, block in enumerate(blocks):
        if isinstance(block, Heading):
            written.append(_heading(block, number))
        elif isinstance(block, Contents):
            written.append(_contents(sections))
        elif isinstance(block, Table):
            written.append(_table(block))
        elif isinstance(block, Figure):
            figures += 1
            written.append(_figure(block, figures))
        elif isinstance(block, Items):
            numbered += block.numbered
            # List 1 has the bullets; each numbered list starts again at 1.
            which = numbered + 1 if block.numbered else 1
            settings = (
                '<w:numPr><w:ilvl w:val="0"/>'
                f'<w:numId w:val="{which}"/></w:numPr>'
            )
            written += [
                _paragraph("ListParagraph", _runs(item), settings)
                for item in block.items
            ]
        elif isinstance(block, Code):
            written += [
                _paragraph("CodeBlock", _run(line)) for line in block.lines
            ]
            written.append(_gap(120))
        else:
            # The line under the title says what the document is.
            first = number == 1 and isinstance(blocks[0], Heading)
            written.append(
                _paragraph(
                    "Subtitle" if first else "BodyText", _runs(block.text)
                )
            )
    return "".join(written)


def _style(name: str, title: str, layout: str, look: str) -> str:
    """Writes how one kind of paragraph looks."""
    return (
        f'<w:style w:type="paragraph" w:styleId="{name}">'
        f'<w:name w:val="{title}"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        f"<w:pPr>{layout}</w:pPr><w:rPr>{look}</w:rPr></w:style>"
    )


def _space(before: int, after: int, line: int = 240) -> str:
    """Writes the room around a paragraph, and between its lines."""
    return (
        f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" '
        'w:lineRule="auto"/>'
    )


def _look(font: str, size: float, color: str = INK, bold: bool = False) -> str:
    """Writes a font, its size in points and its color."""
    return (
        f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>'
        + ("<w:b/>" if bold else "")
        + f'<w:color w:val="{color}"/><w:sz w:val="{round(size * 2)}"/>'
    )


def _styles() -> str:
    """Writes the looks the paragraphs name."""
    body, code = "Calibri", "Consolas"
    keep = "<w:keepNext/><w:keepLines/>"
    shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{PALE}"/>'
    styles = [
        _style("BodyText", "Body Text", _space(0, 120, 269), _look(body, 11)),
        _style(
            "Title", "Title", keep + _space(0, 60), _look(body, 22, BLUE, True)
        ),
        _style(
            "Subtitle", "Subtitle", keep + _space(0, 240), _look(body, 12, GRAY)
        ),
        _style(
            "Heading1",
            "heading 1",
            keep + _space(360, 120) + '<w:outlineLvl w:val="0"/>',
            _look(body, 17, BLUE, True),
        ),
        _style(
            "Heading2",
            "heading 2",
            keep + _space(240, 80) + '<w:outlineLvl w:val="1"/>',
            _look(body, 13, BLUE, True),
        ),
        _style(
            "ListParagraph",
            "List Paragraph",
            _space(0, 70, 264),
            _look(body, 11),
        ),
        _style("TableText", "Table Text", _space(0, 0), _look(body, 10)),
        _style("Caption", "caption", _space(40, 200), _look(body, 10, GRAY)),
        _style(
            "CodeBlock",
            "Code Block",
            "<w:keepLines/>"
            + shade
            + _space(0, 0)
            + '<w:ind w:left="120" w:right="120"/>',
            _look(code, 9),
        ),
        _style("TOC1", "toc 1", _space(0, 50), _look(body, 11, BLUE)),
        _style("Footer", "footer", _space(0, 0), _look(body, 9, GRAY)),
    ]
    return (
        f"{_HEAD}<w:styles {_NAMES}><w:docDefaults><w:rPrDefault><w:rPr>"
        f'{_look(body, 11)}<w:lang w:val="en-US"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault/></w:docDefaults><w:style w:type="paragraph" '
        'w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        + "".join(styles)
        + '<w:style w:type="character" w:styleId="Code"><w:name w:val="Code"/>'
        f'<w:rPr><w:rFonts w:ascii="{code}" w:hAnsi="{code}" w:cs="{code}"/>'
        '<w:sz w:val="19"/></w:rPr></w:style></w:styles>'
    )


def _lists(numbered: int) -> str:
    """Writes the bullets, and a count from 1 for each numbered list."""
    kinds = "".join(
        f'<w:abstractNum w:abstractNumId="{number}"><w:lvl w:ilvl="0">'
        f'<w:start w:val="1"/><w:numFmt w:val="{kind}"/>'
        f'<w:lvlText w:val="{mark}"/><w:lvlJc w:val="left"/><w:pPr>'
        '<w:ind w:left="500" w:hanging="280"/></w:pPr></w:lvl></w:abstractNum>'
        for number, (kind, mark) in enumerate(
            (("bullet", "\u2022"), ("decimal", "%1."))
        )
    )
    counts = "".join(
        f'<w:num w:numId="{number}"><w:abstractNumId w:val="1"/>'
        '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/>'
        "</w:lvlOverride></w:num>"
        for number in range(2, numbered + 2)
    )
    return (
        f'{_HEAD}<w:numbering {_NAMES}>{kinds}<w:num w:numId="1">'
        f'<w:abstractNumId w:val="0"/></w:num>{counts}</w:numbering>'
    )


def _footer(words: str) -> str:
    """Writes the line at the foot of each page, with its number."""
    return (
        f"{_HEAD}<w:ftr {_NAMES}>"
        + _paragraph(
            "Footer",
            f"{_run(words)}<w:r><w:tab/></w:r>{_run('Page ')}"
            '<w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r>'
            "</w:fldSimple>",
            f'<w:tabs><w:tab w:val="right" w:pos="{WIDTH}"/></w:tabs>',
        )
        + "</w:ftr>"
    )


def _links(links: list[tuple[str, str, str]]) -> str:
    """Writes which files go together: (name, kind, file) each."""
    return (
        f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
        + "".join(
            f'<Relationship Id="{name}" Type="{_OFFICE}/{kind}" '
            f'Target="{file}"/>'
            for name, kind, file in links
        )
        + "</Relationships>"
    )


def parts(blocks: list[Block]) -> dict[str, bytes]:
    """Returns the files inside a document: {name: contents}."""
    figures = [block.png for block in blocks if isinstance(block, Figure)]
    title = next(
        (block.text for block in blocks if isinstance(block, Heading)), ""
    )
    page = (
        '<w:sectPr><w:footerReference w:type="default" r:id="footer"/>'
        f'<w:pgSz w:w="{PAGE[0]}" w:h="{PAGE[1]}"/><w:pgMar w:top="1300" '
        f'w:right="{MARGIN}" w:bottom="1200" w:left="{MARGIN}" '
        'w:header="720" w:footer="600" w:gutter="0"/></w:sectPr>'
    )
    kinds = "".join(
        f'<Override PartName="/word/{file}.xml" '
        f'ContentType="{_TYPE}.{kind}+xml"/>'
        for file, kind in (
            ("document", "document.main"),
            ("styles", "styles"),
            ("numbering", "numbering"),
            ("footer", "footer"),
        )
    )
    numbered = sum(isinstance(b, Items) and b.numbered for b in blocks)
    written = {
        "[Content_Types].xml": f"{_HEAD}<Types "
        f'xmlns="{_PACKAGE}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-'
        'package.relationships+xml"/><Default Extension="png" '
        f'ContentType="image/png"/>{kinds}</Types>',
        "_rels/.rels": _links(
            [("document", "officeDocument", "word/document.xml")]
        ),
        "word/document.xml": f"{_HEAD}<w:document {_NAMES}><w:body>"
        f"{_body(blocks)}{page}</w:body></w:document>",
        "word/_rels/document.xml.rels": _links(
            [
                (name, name, f"{name}.xml")
                for name in ("styles", "numbering", "footer")
            ]
            + [
                (f"figure{number}", "image", f"media/figure{number}.png")
                for number in range(1, len(figures) + 1)
            ]
        ),
        "word/styles.xml": _styles(),
        "word/numbering.xml": _lists(numbered),
        "word/footer.xml": _footer(title),
    }
    return {name: text.encode("utf-8") for name, text in written.items()} | {
        f"word/media/figure{number}.png": png
        for number, png in enumerate(figures, start=1)
    }


def is_current(path: str, blocks: list[Block]) -> bool:
    """Says whether a file is already the document of these blocks."""
    try:
        return read(path) == parts(blocks)
    except (FileNotFoundError, zipfile.BadZipFile):
        return False


def write(path: str, blocks: list[Block]) -> bool:
    """Writes a document, unless the file holds it already.

    Another version of Python can pack the same words into other bytes, and
    git would take that for a change.

    Returns:
        Whether it was written.
    """
    if is_current(path, blocks):
        return False
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as document:
        for name, contents in parts(blocks).items():
            inside = zipfile.ZipInfo(name, ZIP_TIME)
            inside.compress_type = zipfile.ZIP_DEFLATED
            document.writestr(inside, contents)
    return True


def read(path: str) -> dict[str, bytes]:
    """Returns the files inside a document that's been written."""
    with zipfile.ZipFile(path) as document:
        return {name: document.read(name) for name in document.namelist()}
