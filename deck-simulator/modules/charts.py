"""Draws report.html's charts as inline SVG, with no scripts or libraries.

Each function returns one chart as an SVG string that scales to the page's
width. Colors come from CSS variables the page defines (page_shell.STYLE),
so the charts follow the page into dark mode: --series-1 (blue) is always
your deck and --series-2 (orange) what it's compared with, --muted the other
bars. Every mark has a tooltip (an SVG <title>, shown on hover), and each
bar shows its number; a line's are in a table under it (number_table), so
nothing is told by color alone.

Typical use:

    svg = charts.bars(
        "Mana spent by turn 8", ["35", "36", "37"], [26.1, 26.3, 26.0],
        fmt=charts.ONE_PLACE, highlight=1,
    )
"""

import html
import math
from collections.abc import Callable, Sequence

from modules import page_shell, sim_tables

# The drawing's size in SVG units; the page scales it to fit.
WIDTH = 640
HEIGHT = 280
# Room for the axis labels around the plot.
# LEFT holds the axis's label (turned on its side) and its numbers; TOP
# holds the legend.
LEFT, RIGHT, TOP, BOTTOM = 62, 16, 30, 44
# Each bar's share of its slot, and the gap between a group's bars.
BAR_SHARE = 0.62
GROUP_GAP = 2
# Gridlines on the value axis (about this many).
TICKS = 4

Format = Callable[[float], str]
# How a chart's numbers are written: "42%", "26" or "26.1".
PERCENT: Format = "{:.0%}".format
WHOLE: Format = "{:.0f}".format
ONE_PLACE: Format = "{:.1f}".format


def _nice_step(top: float) -> float:
    """Returns a round gridline step (1, 2, 2.5 or 5 times ten to a power)."""
    if top <= 0:
        return 1.0
    rough = top / TICKS
    power = 10.0 ** math.floor(math.log10(rough))
    for multiple in (1, 2, 2.5, 5, 10):
        if multiple * power >= rough:
            return multiple * power
    return 10 * power


def _scale(low: float, high: float) -> tuple[float, float, float]:
    """Returns the axis's (bottom, top, step), taking in zero and the data."""
    low, high = min(low, 0.0), max(high, 0.0)
    step = _nice_step(high - low or 1.0)
    return (
        math.floor(low / step) * step,
        math.ceil(high / step) * step or step,
        step,
    )


def _open(title: str, height: int = HEIGHT) -> list[str]:
    """Returns the SVG's opening tags, with its title for screen readers."""
    return [
        f'<svg class="chart" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-label="{html.escape(title)}">',
        f"<title>{html.escape(title)}</title>",
    ]


def _frame(
    title: str, low: float, high: float, fmt: Format, y_label: str
) -> tuple[list[str], Callable[[float], float]]:
    """Opens a chart that has numbers up its side; _close ends it.

    Args:
        title: What the chart shows.
        low: The smallest number to show.
        high: The largest. The axis takes in both, and zero.
        fmt: Formats the axis's numbers.
        y_label: What those numbers measure, or "".

    Returns:
        (the SVG so far: its title, gridlines and axis; a value-to-y
        function).
    """
    bottom, top, step = _scale(low, high)
    plot_height = HEIGHT - TOP - BOTTOM

    def y_of(value: float) -> float:
        return TOP + plot_height * (top - value) / (top - bottom)

    parts = _open(title)
    tick = bottom
    while tick <= top + step / 2:
        y = y_of(tick)
        css = "axis" if abs(tick) < step / 1000 else "grid"
        parts.append(
            f'<line class="{css}" x1="{LEFT}" x2="{WIDTH - RIGHT}" '
            f'y1="{y:.1f}" y2="{y:.1f}"/>'
            f'<text class="tick" x="{LEFT - 6}" y="{y + 4:.1f}" '
            f'text-anchor="end">{html.escape(fmt(tick))}</text>'
        )
        tick += step
    if y_label:
        # Turned to read up the left side.
        middle = TOP + plot_height / 2
        parts.append(
            f'<text class="caption" x="14" y="{middle:.1f}" '
            f'text-anchor="middle" transform="rotate(-90 14 {middle:.1f})">'
            f"{html.escape(y_label)}</text>"
        )
    return parts, y_of


def _slots(count: int) -> tuple[float, list[float]]:
    """Shares the plot's width out among bars: (each one's room, middles)."""
    room = (WIDTH - LEFT - RIGHT) / max(count, 1)
    return room, [LEFT + room * (index + 0.5) for index in range(count)]


def _close(
    parts: list[str],
    labels: Sequence[str],
    centers: Sequence[float],
    caption: str,
) -> str:
    """Ends a chart _frame opened, with the labels under it and its caption."""
    parts += [
        f'<text class="tick" x="{x:.1f}" y="{HEIGHT - BOTTOM + 16}" '
        f'text-anchor="middle">{html.escape(label)}</text>'
        for label, x in zip(labels, centers, strict=True)
    ]
    if caption:
        middle = (LEFT + WIDTH - RIGHT) / 2
        parts.append(
            f'<text class="caption" x="{middle:.1f}" y="{HEIGHT - 6}" '
            f'text-anchor="middle">{html.escape(caption)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _bar(
    x: float, width: float, y_value: float, y_zero: float, css: str, tip: str
) -> str:
    """Returns one bar, rounded at its data end, with its tooltip."""
    top, bottom = sorted((y_value, y_zero))
    height = max(bottom - top, 1.0)
    radius = min(4.0, width / 2, height)
    # A path, so only the data end is rounded.
    if y_value <= y_zero:
        shape = (
            f"M{x:.1f},{bottom:.1f} V{top + radius:.1f} "
            f"Q{x:.1f},{top:.1f} {x + radius:.1f},{top:.1f} "
            f"H{x + width - radius:.1f} "
            f"Q{x + width:.1f},{top:.1f} {x + width:.1f},{top + radius:.1f} "
            f"V{bottom:.1f} Z"
        )
    else:
        shape = (
            f"M{x:.1f},{top:.1f} V{bottom - radius:.1f} "
            f"Q{x:.1f},{bottom:.1f} {x + radius:.1f},{bottom:.1f} "
            f"H{x + width - radius:.1f} "
            f"Q{x + width:.1f},{bottom:.1f} {x + width:.1f},"
            f"{bottom - radius:.1f} V{top:.1f} Z"
        )
    return (
        f'<path class="{css}" d="{shape}"><title>{html.escape(tip)}</title>'
        "</path>"
    )


def bars(
    title: str,
    labels: Sequence[str],
    values: Sequence[float],
    fmt: Format,
    highlight: int | None = None,
    caption: str = "",
    tips: Sequence[str] | None = None,
    tick_fmt: Format | None = None,
    y_label: str = "",
) -> str:
    """Draws one bar per label, each with its value on top.

    Args:
        title: What the chart shows, for screen readers and the tooltip.
        labels: Each bar's label, under it.
        values: Each bar's height.
        fmt: Formats a value for its label and the axis.
        highlight: The bar that is your deck, drawn in --series-1; the
            others are muted. None draws them all in --series-1.
        caption: The axis caption under the labels.
        tips: Each bar's tooltip (default: its label and value).
        tick_fmt: Formats the axis's numbers (default: fmt).
        y_label: What the numbers up the side measure, over the axis.

    Returns:
        The SVG.
    """
    low, high = min(values, default=0), max(values, default=0)
    parts, y_of = _frame(title, low, high, tick_fmt or fmt, y_label)
    slot, centers = _slots(len(values))
    width = slot * BAR_SHARE
    for index, (center, value) in enumerate(zip(centers, values, strict=True)):
        mine = highlight is None or index == highlight
        tip = tips[index] if tips else f"{labels[index]}: {fmt(value)}"
        parts.append(
            _bar(
                center - width / 2,
                width,
                y_of(value),
                y_of(0),
                "s1" if mine else "muted",
                tip,
            )
        )
        label_y = y_of(value) - 6 if value >= 0 else y_of(value) + 14
        parts.append(
            f'<text class="{"value strong" if mine else "value"}" '
            f'x="{center:.1f}" y="{label_y:.1f}" text-anchor="middle">'
            f"{html.escape(fmt(value))}</text>"
        )
    return _close(parts, labels, centers, caption)


def grouped_bars(
    title: str,
    labels: Sequence[str],
    series: Sequence[tuple[str, Sequence[float]]],
    fmt: Format,
    caption: str = "",
    tick_fmt: Format | None = None,
    y_label: str = "",
) -> str:
    """Draws two series side by side for each label: yours, then the other.

    Args:
        title: What the chart shows.
        labels: Each group's label.
        series: (name, values) for --series-1, then --series-2.
        fmt: Formats a value.
        caption: The axis caption.
        tick_fmt: Formats the axis's numbers (default: fmt).
        y_label: What the numbers up the side measure, over the axis.

    Returns:
        The SVG, with a legend above the plot.
    """
    every = [value for _, values in series for value in values]
    low, high = min(every, default=0), max(every, default=0)
    parts, y_of = _frame(title, low, high, tick_fmt or fmt, y_label)
    parts += _legend([name for name, _ in series])
    slot, centers = _slots(len(labels))
    width = (slot * BAR_SHARE - GROUP_GAP) / len(series)
    for index, (center, label) in enumerate(zip(centers, labels, strict=True)):
        start = center - slot * BAR_SHARE / 2
        for number, (name, values) in enumerate(series):
            value = values[index]
            x = start + number * (width + GROUP_GAP)
            parts.append(
                _bar(
                    x,
                    width,
                    y_of(value),
                    y_of(0),
                    f"s{number + 1}",
                    f"{name}, {label}: {fmt(value)}",
                )
            )
            parts.append(
                f'<text class="value" x="{x + width / 2:.1f}" '
                f'y="{y_of(value) - 6:.1f}" text-anchor="middle">'
                f"{html.escape(fmt(value))}</text>"
            )
    return _close(parts, labels, centers, caption)


def lines(
    title: str,
    labels: Sequence[str],
    series: Sequence[tuple[str, Sequence[float]]],
    fmt: Format,
    caption: str = "",
    top: float | None = None,
    tick_fmt: Format | None = None,
    y_label: str = "",
) -> str:
    """Draws one line per series across the labels (turns, usually).

    Each line ends with its last value; every point has a tooltip. Two or
    more lines get a legend; a lone line also has its name at its end.

    Args:
        title: What the chart shows.
        labels: The x-axis labels, one per point.
        series: (name, values) for --series-1, then --series-2.
        fmt: Formats a value.
        caption: The axis caption.
        top: The value axis's top (1.0 for a chance); default from the data.
        tick_fmt: Formats the axis's numbers (default: fmt).
        y_label: What the numbers up the side measure, over the axis.

    Returns:
        The SVG.
    """
    every = [value for _, values in series for value in values]
    high = top or max(every, default=1.0)
    parts, y_of = _frame(title, 0.0, high, tick_fmt or fmt, y_label)
    if len(series) > 1:
        parts += _legend([name for name, _ in series])
    # Room at the right for the end labels (a rough width per character).
    # With a legend, the colors name the lines; the ends show just numbers.
    named = len(series) == 1
    longest = max(
        (
            len(f"{name} {fmt(values[-1])}" if named else fmt(values[-1]))
            for name, values in series
        ),
        default=0,
    )
    right = WIDTH - RIGHT - 8 - 7 * longest
    gap = (right - LEFT) / max(len(labels) - 1, 1)
    centers = [LEFT + gap * index for index in range(len(labels))]
    ends: list[tuple[float, str, str]] = []
    for number, (name, values) in enumerate(series):
        css = f"s{number + 1}"
        points = " ".join(
            f"{x:.1f},{y_of(value):.1f}"
            for x, value in zip(centers, values, strict=True)
        )
        parts.append(f'<polyline class="line {css}" points="{points}"/>')
        for x, value, label in zip(centers, values, labels, strict=True):
            parts.append(
                f'<circle class="dot {css}" cx="{x:.1f}" '
                f'cy="{y_of(value):.1f}" r="3.5"><title>'
                f"{html.escape(f'{name}, {label}: {fmt(value)}')}</title>"
                "</circle>"
            )
        ends.append((y_of(values[-1]), name, fmt(values[-1])))
    # Nudge end labels apart so they don't overlap.
    placed: list[tuple[float, str, str]] = []
    for end_y, end_name, end_text in sorted(ends):
        lowest = max(end_y, placed[-1][0] + 15) if placed else end_y
        placed.append((lowest, end_name, end_text))
    for end_y, end_name, end_text in placed:
        parts.append(
            f'<text class="value" x="{right + 8:.1f}" y="{end_y + 4:.1f}">'
            f"{html.escape(f'{end_name} {end_text}' if named else end_text)}"
            "</text>"
        )
    return _close(parts, labels, centers, caption)


def swaps(
    title: str, labels: Sequence[str], values: Sequence[float], fmt: Format
) -> str:
    """Draws gains and losses as bars left and right of zero, one per row.

    Args:
        title: What the chart shows.
        labels: Each row's label, on its left.
        values: Each row's gain (right, --series-1) or loss (left, muted).
        fmt: Formats a value (with its sign).

    Returns:
        The SVG, as tall as its rows need.
    """
    row_height = 26
    # Room for the longest label (a rough width per character), as long as
    # the bars keep some.
    longest = max((len(label) for label in labels), default=0)
    label_width = min(max(6 * longest, 120), WIDTH - 200)
    height = TOP + row_height * len(values) + 16
    low = min(min(values, default=0.0), 0.0)
    high = max(max(values, default=0.0), 0.0)
    span = (high - low) or 1.0
    plot_left, plot_right = label_width + 8, WIDTH - 60

    def x_of(value: float) -> float:
        return plot_left + (plot_right - plot_left) * (value - low) / span

    parts = _open(title, height)
    zero = x_of(0.0)
    parts.append(
        f'<line class="axis" x1="{zero:.1f}" x2="{zero:.1f}" y1="{TOP - 8}" '
        f'y2="{height - 12}"/>'
    )
    for index, (label, value) in enumerate(zip(labels, values, strict=True)):
        y = TOP + row_height * index
        start, end = sorted((zero, x_of(value)))
        css = "s1" if value > 0 else "muted"
        parts.append(
            f'<text class="tick" x="{label_width}" y="{y + 15}" '
            f'text-anchor="end">{html.escape(label)}</text>'
            f'<rect class="{css}" x="{start:.1f}" y="{y + 3}" '
            f'width="{max(end - start, 1.0):.1f}" height="{row_height - 8}" '
            f'rx="3"><title>{html.escape(f"{label}: {fmt(value)}")}</title>'
            "</rect>"
        )
        # Every number sits right of its bar's end or of the zero line, clear
        # of the row labels on the left.
        parts.append(
            f'<text class="value" x="{max(end, zero) + 6:.1f}" y="{y + 15}">'
            f"{html.escape(fmt(value))}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def meter(
    title: str,
    zones: Sequence[tuple[float, float, str]],
    yours: float,
    benchmark: float,
    fmt: Format,
) -> str:
    """Draws one vital sign: a track of zones, your deck and the benchmark.

    Under the track, words say where green ends and where red starts.

    Args:
        title: What the meter shows.
        zones: (from, to, CSS class) for the green, yellow and red stretches
            of the track, left to right; the classes are the page's z-good,
            z-look and z-work.
        yours: Your deck's value: a dot, labeled above the track.
        benchmark: The benchmark deck's: a tick, labeled below it.
        fmt: Formats a value.

    Returns:
        The SVG.
    """
    height, track_y, track_h, pad = 80, 26, 12, 70
    low, high = zones[0][0], zones[-1][1]
    span = (high - low) or 1.0

    def x_of(value: float) -> float:
        share = min(max((value - low) / span, 0.0), 1.0)
        return pad + (WIDTH - 2 * pad) * share

    def label(
        x: float, y: int, text: str, css: str, anchor: str = "middle"
    ) -> str:
        return (
            f'<text class="{css}" x="{x:.1f}" y="{y}" text-anchor="{anchor}">'
            f"{html.escape(text)}</text>"
        )

    parts = _open(title, height)
    for start, end, css in zones:
        left, right = x_of(start), x_of(end)
        parts.append(
            f'<rect class="{css}" x="{left:.1f}" y="{track_y}" '
            f'width="{max(right - left - 2, 1.0):.1f}" height="{track_h}" '
            'rx="4"/>'
        )
    # One ends at its limit and the other starts there, so they can't overlap.
    green_to, red_from = zones[0][1], zones[-1][0]
    limits_y = track_y + track_h + 16
    parts += [
        label(x_of(green_to), limits_y, f"green to {fmt(green_to)}", "", "end"),
        label(
            x_of(red_from), limits_y, f"red past {fmt(red_from)}", "", "start"
        ),
    ]
    bench_x, your_x = x_of(benchmark), x_of(yours)
    # Turns 1.94 and 1.92 both read 1.9, so they're in the same place.
    if fmt(yours) == fmt(benchmark):
        your_x = bench_x
    parts.append(
        f'<line class="axis" x1="{bench_x:.1f}" x2="{bench_x:.1f}" '
        f'y1="{track_y - 4}" y2="{track_y + track_h + 4}">'
        f"<title>{html.escape(f'Benchmark deck: {fmt(benchmark)}')}</title>"
        "</line>",
    )
    parts.append(label(bench_x, height - 4, f"benchmark {fmt(benchmark)}", ""))
    parts.append(
        f'<circle class="s1 dot" cx="{your_x:.1f}" '
        f'cy="{track_y + track_h / 2}" r="8">'
        f"<title>{html.escape(f'Your deck: {fmt(yours)}')}</title></circle>"
    )
    parts.append(label(your_x, 16, f"you {fmt(yours)}", "value strong"))
    parts.append("</svg>")
    return "".join(parts)


def dots(
    title: str,
    rows: Sequence[tuple[str, float]],
    fmt: Format,
    ends: tuple[str, str],
    span: tuple[float, float],
) -> str:
    """Draws one dot per row on a shared scale that has no good or bad end.

    A line runs down from the second row's dot through the rest, to compare
    them with.

    Args:
        title: What the chart shows.
        rows: (name, value): your deck, highlighted, then the benchmark deck,
            then any others.
        fmt: Formats a value.
        ends: What the scale's left and right ends mean.
        span: The scale's ends; a value past one stretches it.

    Returns:
        The SVG, as tall as its rows need.
    """
    row_height, top = 26, 30
    longest = max(len(name) for name, _ in rows)
    left, right = 7 * longest + 16, WIDTH - 60
    values = [value for _, value in rows]
    low, high = min(span[0], *values), max(span[1], *values)
    height = top + row_height * len(rows) + 8

    def x_of(value: float) -> float:
        return left + (right - left) * (value - low) / (high - low)

    parts = _open(title, height)
    parts += [
        f'<text class="caption" x="{left}" y="14">{html.escape(ends[0])}'
        "</text>",
        f'<text class="caption" x="{right}" y="14" text-anchor="end">'
        f"{html.escape(ends[1])}</text>",
    ]
    guide = x_of(rows[1][1]) if len(rows) > 1 else left
    if len(rows) > 1:
        parts.append(
            f'<line class="axis" x1="{guide:.1f}" x2="{guide:.1f}" '
            f'y1="{top - 6}" y2="{height - 6}"/>'
        )
    for index, (name, value) in enumerate(rows):
        y = top + row_height * index + row_height / 2 - 4
        x = x_of(value)
        mine = index == 0
        # The number goes right of its dot, or left where the line down from
        # the second row would run through it.
        crossed = x < guide < x + 18 + 8 * len(fmt(value))
        side, anchor = (-13, "end") if crossed else (13, "start")
        parts += [
            f'<text class="{"value strong" if mine else "tick"}" '
            f'x="{left - 12}" y="{y + 4:.1f}" text-anchor="end">'
            f"{html.escape(name)}</text>",
            f'<line class="grid" x1="{left}" x2="{right}" y1="{y:.1f}" '
            f'y2="{y:.1f}"/>',
            f'<circle class="dot {"s1" if mine else "mark"}" cx="{x:.1f}" '
            f'cy="{y:.1f}" r="{8 if mine else 6}"><title>'
            f"{html.escape(f'{name}: {fmt(value)}')}</title></circle>",
            f'<text class="{"value strong" if mine else "value"}" '
            f'x="{x + side:.1f}" y="{y + 4:.1f}" text-anchor="{anchor}">'
            f"{html.escape(fmt(value))}"
            "</text>",
        ]
    parts.append("</svg>")
    return "".join(parts)


def _legend(names: Sequence[str]) -> list[str]:
    """Returns a legend in the top left: a swatch and a name per series."""
    parts = []
    x = LEFT
    for number, name in enumerate(names):
        parts.append(
            f'<rect class="s{number + 1}" x="{x}" y="6" width="12" '
            f'height="12" rx="3"/><text class="legend" x="{x + 18}" '
            f'y="16">{html.escape(name)}</text>'
        )
        # Room for the name (a rough width per character).
        x += 18 + 7 * len(name) + 22
    return parts


def number_table(numbers: sim_tables.Table) -> str:
    """Returns a chart's numbers as a table that folds out under it."""
    return (
        '<details class="numbers"><summary>Show the numbers</summary>'
        f"{page_shell.sim_table(numbers)}</details>"
    )
