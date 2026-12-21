#!/usr/bin/env python3
"""
Draws the lands-in-2-to-5-colors episode charts from data/*.csv, in the same
dark style as the earlier videos. Some charts are saved in several build
states (name_a.png, name_b.png) so the edit can reveal them one step at a time.

    pip install matplotlib
    python3 make_charts.py              # writes charts/
    python3 make_charts.py --out DIR
"""
import argparse
import csv
import math
import os

BG, TEXT, TEXT2, GRID = "#191919", "#efefef", "#9c9c9c", "#383838"
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"]
HIGHLIGHT = "#f5b83f"
HERE = os.path.dirname(os.path.abspath(__file__))
# One color per color count, used on every chart.
BY_N = {1: "#9c9c9c", 2: SERIES[0], 3: SERIES[2], 4: SERIES[1], 5: SERIES[4]}
NAME = {1: "1 color", 2: "2 colors", 3: "3 colors", 4: "4 colors", 5: "5 colors"}
DECK = ("Deck: 36 lands (basics + Command Tower), 8 ramp, 10 draw, avg 3.2, "
        "5-mana commander needing one pip of each color.")
NOTE = "Simulated, 40,000 games per deck. " + DECK


def r1(v):
    return math.floor(v * 10 + 0.5) / 10


def fmt(v, sign=True):
    v = r1(v)
    if not sign:
        return f"{v:.1f}"
    return f"{v:+.1f}" if v else "0.0"


def setup_plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    family = next((f for f in ("Inter", "Helvetica Neue", "Helvetica", "DejaVu Sans")
                   if f in names), "sans-serif")
    plt.rcParams.update({
        "font.family": family,
        "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG,
        "text.color": TEXT, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
        "ytick.color": TEXT2, "axes.edgecolor": GRID, "font.size": 22,
        "axes.titlesize": 34, "axes.titleweight": "bold", "axes.titlepad": 24,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 1,
        "axes.axisbelow": True, "legend.frameon": False,
    })
    return plt


def read(name):
    with open(os.path.join(HERE, "data", name)) as f:
        return list(csv.DictReader(f))


def pick(rows, **match):
    out = [r for r in rows if all(r[k] == str(v) for k, v in match.items())]
    if not out:
        raise KeyError(match)
    return out


def one(rows, **match):
    return pick(rows, **match)[0]


def f(r, key="spent_t1_t8"):
    return float(r[key])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "charts"))
    out = ap.parse_args().out
    os.makedirs(out, exist_ok=True)
    plt = setup_plt()

    def new_fig(left=0.1, right=0.84, bottom=0.16):
        fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=left, right=right, top=0.86, bottom=bottom)
        return fig, ax

    def save(fig, name, note=NOTE):
        fig.text(0.02, 0.02, note, color=TEXT2, fontsize=15 if len(note) < 150 else 13)
        fig.savefig(os.path.join(out, name))
        plt.close(fig)
        print("wrote", name)

    def end_label(ax, x, y, text, color, dy=0):
        ax.annotate(text, (x, y), xytext=(14, dy), textcoords="offset points", va="center",
                    color=color, fontsize=22, weight="bold", annotation_clip=False)

    def end_labels(ax, items, gap):
        """items: (x, y, text, color). Labels at the line ends, pushed apart
        so they're at least `gap` (data units) from each other."""
        items = sorted(items, key=lambda t: t[1])
        ys = [t[1] for t in items]
        for i in range(1, len(ys)):
            ys[i] = max(ys[i], ys[i - 1] + gap)
        dx = (ax.get_xlim()[1] - ax.get_xlim()[0]) * 0.015
        for (x, y, text, color), ly in zip(items, ys):
            ax.text(x + dx, ly, text, va="center", color=color, fontsize=22, weight="bold",
                    clip_on=False)

    lands = read("1_lands_by_colors.csv")
    duals = read("2_duals.csv")
    towers = read("3_towers.csv")
    pips = read("4_pips.csv")
    tapped = read("5_tapped_duals.csv")
    rocks = read("6_rocks_for_lands.csv")
    urd = read("7_ur_dragon.csv")
    base = {n: one(lands, n_colors=n, lands=36) for n in range(1, 6)}
    mono = f(base[1])

    # 1. The color tax: mana on spells by turn 8, 1 to 5 colors ----------------------
    for state, show in (("a", (1, 2)), ("b", (1, 2, 3, 4, 5))):
        fig, ax = new_fig(left=0.08, right=0.97)
        for n in range(1, 6):
            if n not in show:
                continue
            v = f(base[n])
            ax.bar(n, v, color=BY_N[n] if n > 1 else TEXT2, width=0.6)
            ax.text(n, v + 0.4, fmt(v, False), ha="center", color=TEXT, fontsize=30,
                    weight="bold")
            if n > 1:
                ax.text(n, v - 1.4, fmt(v - mono), ha="center", color=BG, fontsize=24,
                        weight="bold")
        ax.set_xticks(range(1, 6), [NAME[n] for n in range(1, 6)])
        ax.set_xlim(0.4, 5.6)
        ax.set_ylim(15, 30)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("Mana spent on spells, turns 1-8")
        ax.set_title("Same 36 lands, more colors", loc="left")
        save(fig, f"1_color_tax_{state}.png",
             "Simulated, 40,000 games per deck. Basics split evenly + 1 Command Tower. "
             "8 ramp, 10 draw, avg 3.2, 5-mana commander needing one pip of each color.")

    # 2. Commander on curve and every color by turn 3 ---------------------------------
    fig, ax = new_fig(left=0.08, right=0.97)
    w = 0.38
    for j, (key, lab, c) in enumerate((("cmdr_by_t5", "Commander out by turn 5", HIGHLIGHT),
                                        ("colors_by_t3", "Every color by turn 3", SERIES[0]))):
        for n in range(1, 6):
            v = f(base[n], key) * 100
            x = n + (j - 0.5) * w
            ax.bar(x, v, width=w * 0.92, color=c)
            ax.text(x, v + 1.5, f"{v:.0f}%", ha="center", color=TEXT, fontsize=20,
                    weight="bold")
        ax.bar(0, 0, color=c, label=lab)
    ax.set_xticks(range(1, 6), [NAME[n] for n in range(1, 6)])
    ax.set_xlim(0.4, 5.6)
    ax.set_ylim(0, 118)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Games, %")
    ax.legend(loc="upper right", fontsize=20, ncol=2)
    ax.set_title("Basics only: colors arrive late", loc="left")
    save(fig, "2_on_time.png", NOTE)

    # 3. Does the land count change? ------------------------------------------------
    for state, show in (("a", (1,)), ("b", (1, 2, 3, 4, 5))):
        fig, ax = new_fig()
        for n in show:
            rs = sorted(pick(lands, n_colors=n), key=lambda r: int(r["lands"]))
            xs = [int(r["lands"]) for r in rs]
            ys = [f(r) for r in rs]
            ax.plot(xs, ys, color=BY_N[n], lw=4, marker="o", ms=8)
            best = max(range(len(xs)), key=lambda i: ys[i])
            ax.plot(xs[best], ys[best], "o", color=HIGHLIGHT, ms=16, zorder=5)
            end_label(ax, xs[-1], ys[-1], NAME[n], BY_N[n])
        ax.set_xlim(32.6, 42.4)
        ax.set_ylim(20, 29)
        ax.set_xticks(range(33, 43))
        ax.set_xlabel("Lands in the deck")
        ax.set_ylabel("Mana spent on spells, turns 1-8")
        ax.set_title("More lands don't buy back the colors", loc="left")
        save(fig, f"3_land_count_{state}.png",
             "Simulated, 40,000 games per deck. Basics + 1 Command Tower. Gold dot: best count. "
             "8 ramp, 10 draw, 5-mana commander.")

    # 4. Untapped duals by color count ---------------------------------------------------
    for state, show in (("a", (2, 3)), ("b", (2, 3, 4, 5))):
        fig, ax = new_fig(right=0.82)
        ax.axhline(mono, color=TEXT2, lw=2, ls="--")
        ax.text(0.3, mono + 0.15, "One color", color=TEXT2, fontsize=20, va="bottom")
        ax.set_xlim(-0.5, 24.5)
        labs = []
        for n in show:
            rs = sorted(pick(duals, n_colors=n), key=lambda r: int(r["duals"]))
            xs = [int(r["duals"]) for r in rs]
            ys = [f(r) for r in rs]
            ax.plot(xs, ys, color=BY_N[n], lw=4, marker="o", ms=8)
            labs.append((xs[-1], ys[-1], f"{NAME[n]} {fmt(ys[-1] - mono)}", BY_N[n]))
        end_labels(ax, labs, 0.45)
        ax.set_ylim(21, 28.5)
        ax.set_xticks(range(0, 25, 4))
        ax.set_xlabel("Untapped duals in place of basics (each makes two of your colors)")
        ax.set_ylabel("Mana spent on spells, turns 1-8")
        ax.set_title("How much fixing pays the tax?", loc="left")
        save(fig, f"4_duals_{state}.png")

    # 5. Lands that make every color, four and five colors -------------------------------
    fig, ax = new_fig(right=0.8)
    ax.axhline(mono, color=TEXT2, lw=2, ls="--")
    ax.text(1, mono + 0.15, "One color", color=TEXT2, fontsize=20, va="bottom")
    ax.set_xlim(0.5, 12.5)
    labs = []
    for n, d, ls, c in ((5, 0, "-", BY_N[5]), (5, 10, "--", SERIES[3])):
        rs = sorted(pick(towers, n_colors=n, duals=d), key=lambda r: int(r["tower"]))
        xs = [int(r["tower"]) for r in rs]
        ys = [f(r) for r in rs]
        ax.plot(xs, ys, color=c, lw=4, marker="o", ms=8, ls=ls)
        labs.append((xs[-1], ys[-1], f"{'+ 10 duals' if d else 'no duals'} {fmt(ys[-1] - mono)}", c))
    end_labels(ax, labs, 0.5)
    ax.set_ylim(21, 28.5)
    ax.set_xticks([1, 2, 4, 6, 8, 10, 12])
    ax.set_xlabel("Lands that make every color (Command Tower, Exotic Orchard, City of Brass)")
    ax.set_ylabel("Mana spent on spells, turns 1-8")
    ax.set_title("Five colors: lands that make everything", loc="left")
    save(fig, "5_any_color.png",
         "Simulated, 40,000 games per deck. Five colors, 36 lands, rest basics. 8 ramp, 10 draw, "
         "5-mana commander needing WUBRG.")

    # 6. Pips: single, normal, CC, CCC -------------------------------------------------
    labels = {"single": "One pip\n(2G, 4U)", "normal": "A few CC\n(our deck)",
              "CC": "Lots of CC\n(1GG, 3UU)", "CCC": "CCC too\n(GGG, 2UUU)"}
    for state, ds in (("a", (0,)), ("b", (0, 12))):
        fig, ax = new_fig(left=0.08, right=0.97, bottom=0.2)
        groups = [(n, d) for n in (2, 3) for d in ds]
        w = 0.8 / len(groups)
        for j, (n, d) in enumerate(groups):
            for i, p in enumerate(labels):
                v = f(one(pips, n_colors=n, pips=p, duals=d)) - mono
                x = i + (j - (len(groups) - 1) / 2) * w
                c = BY_N[n]
                ax.bar(x, v, width=w * 0.9, color=c, alpha=1.0 if d == 0 else 0.55,
                       hatch=None if d == 0 else "//", edgecolor=BG)
                ax.text(x, v - 0.12, fmt(v), ha="center", va="top", color=TEXT, fontsize=18,
                        weight="bold")
            ax.bar(0, 0, color=BY_N[n], alpha=1.0 if d == 0 else 0.55,
                   hatch=None if d == 0 else "//", edgecolor=BG,
                   label=f"{NAME[n]}, " + ("basics" if d == 0 else f"{d} duals"))
        ax.axhline(0, color=TEXT2, lw=2)
        ax.set_xticks(range(4), list(labels.values()))
        ax.set_ylim(-5, 0.8)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("Mana on spells, turns 1-8,\nvs a one-color deck")
        ax.legend(loc="lower left", fontsize=18, ncol=2)
        ax.set_title("Double and triple pips", loc="left")
        save(fig, f"6_pips_{state}.png",
             "Simulated, 40,000 games per deck. 'Lots of CC': half the one-color spells costing 2+. "
             "'CCC': half of those costing 3+ need three. 36 lands, 8 ramp, 10 draw.")

    # 7. Tapped duals vs basics, colors on ----------------------------------------------
    for state, show in (("a", (2, 3)), ("b", (2, 3, 4, 5))):
        fig, ax = new_fig(right=0.82)
        for n in show:
            rs = sorted(pick(tapped, n_colors=n), key=lambda r: int(r["tapped_duals"]))
            xs = [int(r["tapped_duals"]) for r in rs]
            ys = [f(r) - f(rs[0]) for r in rs]
            ax.plot(xs, ys, color=BY_N[n], lw=4, marker="o", ms=8)
            best = max(range(len(xs)), key=lambda i: ys[i])
            if ys[best] >= 0.05:
                ax.plot(xs[best], ys[best], "o", color=HIGHLIGHT, ms=16, zorder=5)
            end_label(ax, xs[-1], ys[-1], NAME[n], BY_N[n])
        ax.axhline(0, color=TEXT2, lw=2)
        ax.text(17.5, 0.04, "All basics", color=TEXT2, fontsize=20, va="bottom")
        ax.set_xlim(-0.5, 24.5)
        ax.set_ylim(-2, 1.5)
        ax.set_xticks(range(0, 25, 4))
        ax.set_xlabel("Tapped duals in place of basics (Guildgates, gain lands)")
        ax.set_ylabel("Mana on spells, turns 1-8,\nvs all basics")
        ax.set_title("Tapped duals: worth it with colors on?", loc="left")
        save(fig, f"7_tapped_{state}.png",
             "Simulated, 40,000 games per deck. Gold dot: best count. 36 lands, 8 ramp, 10 draw, "
             "5-mana commander. A tapped land is played on a turn it costs no mana.")

    # 8. Rampant Growth on turn 2, three colors -----------------------------------------
    fig, ax = new_fig(right=0.8)
    for rows_, key, lab, c in ((duals, "duals", "Untapped duals", SERIES[0]),
                               (tapped, "tapped_duals", "Tapped duals", SERIES[1])):
        rs = sorted(pick(rows_, n_colors=3), key=lambda r: int(r[key]))
        xs = [int(r[key]) for r in rs]
        ys = [f(r, "green_t2") * 100 for r in rs]
        ax.plot(xs, ys, color=c, lw=4, marker="o", ms=8)
        end_label(ax, xs[-1], ys[-1], f"{lab}\n{ys[-1]:.0f}%", c)
    ax.set_xlim(-0.5, 24.5)
    ax.set_ylim(30, 100)
    ax.set_xticks(range(0, 25, 4))
    ax.set_xlabel("Duals in place of basics")
    ax.set_ylabel("Games, %")
    ax.set_title("Three colors: can you cast a 1G spell on turn 2?", loc="left")
    save(fig, "8_green_turn2.png",
         "Simulated, 40,000 games per deck. Two untapped mana with green among them on turn 2. "
         "Three colors, 36 lands, 8 ramp, 10 draw.")

    # 9. Three colors on a budget ---------------------------------------------------------
    b0 = f(one(tapped, n_colors=3, tapped_duals=0))
    items = [("All basics", 0.0, True)]
    for d in (2, 4, 6, 8):
        items.append((f"{d} tapped duals", f(one(tapped, n_colors=3, tapped_duals=d)) - b0, False))
    items.append(("4 Signets for 4 basics", f(one(rocks, n_colors=3, rocks_for_lands=4)) - b0, False))
    items.append(("8 untapped duals", f(one(duals, n_colors=3, duals=8)) - b0, False))
    for state, show in (("a", 5), ("b", 7)):
        fig, ax = new_fig(left=0.3, right=0.95, bottom=0.2)
        for i, (lab, v, me) in enumerate(items[:show]):
            c = HIGHLIGHT if me else SERIES[0] if i < 5 else SERIES[2]
            ax.barh(i, v, color=c, height=0.62)
            ax.text(max(v, 0) + 0.03, i, fmt(v), va="center", ha="left", color=TEXT,
                    fontsize=22, weight="bold")
        ax.axvline(0, color=TEXT2, lw=2)
        ax.set_yticks(range(len(items)), [lab if i < show else "" for i, (lab, _, _) in enumerate(items)])
        ax.set_xlim(-0.2, 1.4)
        ax.set_ylim(-0.6, len(items) - 0.4)
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Mana on spells, turns 1-8, vs all basics")
        ax.set_title("Three colors on a budget", loc="left")
        save(fig, f"9_budget_{state}.png",
             "Simulated, 40,000 games per deck. Three colors, 36 lands (basics + Command Tower), "
             "8 ramp, 10 draw, 5-mana commander.")

    # 10. Rocks vs lands, one for one, as colors go up ---------------------------------
    fig, ax = new_fig(left=0.11, right=0.97)
    w = 0.38
    for j, (k, c) in enumerate(((4, SERIES[0]), (8, SERIES[2]))):
        for n in range(1, 6):
            v = f(one(rocks, n_colors=n, rocks_for_lands=k)) - f(one(rocks, n_colors=n, rocks_for_lands=0))
            x = n + (j - 0.5) * w
            ax.bar(x, v, width=w * 0.92, color=c if v >= 0 else SERIES[1])
            ax.text(x, v + (0.08 if v >= 0 else -0.08), fmt(v), ha="center",
                    va="bottom" if v >= 0 else "top", color=TEXT, fontsize=20, weight="bold")
        ax.bar(0, 0, color=c, label=f"{k} basics swapped for {k} Signets")
    ax.axhline(0, color=TEXT2, lw=2)
    ax.set_xticks(range(1, 6), [NAME[n] for n in range(1, 6)])
    ax.set_xlim(0.4, 5.6)
    ax.set_ylim(-1.5, 3)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Mana on spells, turns 1-8,\nvs keeping the basics")
    ax.legend(loc="upper left", fontsize=20)
    ax.set_title("Rocks or lands, one for one?", loc="left")
    save(fig, "10_rocks_vs_lands.png",
         "Simulated, 40,000 games per deck. Arcane Signet style rocks: 2 mana, make any of your "
         "colors. 36 lands to start, 8 ramp, 10 draw.")

    # 11. A 9-mana five-color commander ---------------------------------------------------
    fx = (("budget", "Basics + Tower", SERIES[1]),
          ("some", "Some fixing", SERIES[0]),
          ("lots", "Lots of fixing", SERIES[2]))
    for state, show in (("a", ("budget",)), ("b", ("budget", "some", "lots"))):
        fig, ax = new_fig(right=0.76)
        ax.set_xlim(7.5, 24.5)
        labs = []
        for key, lab, c in fx:
            if key not in show:
                continue
            rs = sorted([r for r in urd if r["tag"].startswith(f"9-drop, {key} fixing")
                         and r["lands"] == "36"], key=lambda r: int(r["ramp"]))
            xs = [int(r["ramp"]) for r in rs]
            ys = [f(r, "cmdr_by_t7") * 100 for r in rs]
            ax.plot(xs, ys, color=c, lw=4, marker="o", ms=8)
            labs.append((xs[-1], ys[-1], f"{lab} {ys[-1]:.0f}%", c))
        end_labels(ax, labs, 6)
        ax.axvline(18, color=TEXT2, lw=2, ls="--")
        ax.text(18.2, 4, "2 x commander's\nmana value", color=TEXT2, fontsize=18)
        ax.set_xlim(7.5, 24.5)
        ax.set_ylim(0, 100)
        ax.set_xticks(range(8, 25, 2))
        ax.set_xlabel("Ramp cards")
        ax.set_ylabel("Commander out by turn 7, %")
        ax.set_title("A 9-mana, five-color commander", loc="left")
        save(fig, f"11_ur_dragon_{state}.png",
             "Simulated, 40,000 games per deck. Commander costs 4WUBRG. 36 lands, 10 draw. "
             "Some fixing: 4 any-color lands + 10 duals. Lots: 8 + 20.")


if __name__ == "__main__":
    main()
