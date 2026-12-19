#!/usr/bin/env python3
"""
Draws bonus video 3's charts from data/*.csv, in the same dark style as the
main videos. Some charts are saved in build states (name_a.png, name_b.png)
so the edit can reveal them one step at a time.

    pip install matplotlib
    python3 make_charts.py              # writes charts/
    python3 make_charts.py --out DIR
"""
import argparse
import csv
import os

BG, TEXT, TEXT2, GRID = "#191919", "#efefef", "#9c9c9c", "#383838"
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"]
HIGHLIGHT = "#f5b83f"
GREY = "#6b6b6b"
HERE = os.path.dirname(os.path.abspath(__file__))
NOTE = ("Simulated, 40,000 games each. 8 ramp, 10 draw, 4-mana commander. "
        "MDFCs: 3-mana spell side, played as lands until you have 6.")


def setup_plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    family = next((f for f in ("Inter", "Helvetica Neue", "Helvetica", "DejaVu Sans") if f in names), "sans-serif")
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
    with open(os.path.join(HERE, "data", name)) as fh:
        return {r["tag"]: r for r in csv.DictReader(fh)}


def f(r, k):
    return float(r[k])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "charts"))
    out = ap.parse_args().out
    os.makedirs(out, exist_ok=True)
    plt = setup_plt()
    from matplotlib.ticker import FuncFormatter
    pct = FuncFormatter(lambda v, _: f"{v:.0f}%")

    def new_fig(left=0.09, right=0.80):
        fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=left, right=right, top=0.86, bottom=0.16)
        return fig, ax

    def save(fig, name, note=NOTE):
        fig.text(0.02, 0.02, note, color=TEXT2, fontsize=15)
        fig.savefig(os.path.join(out, name))
        plt.close(fig)
        print("wrote", name)

    swap = read("1_swap.csv")
    basics = {int(r["lands"]): r for r in read("2_basics.csv").values()}
    ks = list(range(11))
    UNT, TAP, CUT = SERIES[2], SERIES[0], SERIES[1]

    def series(key, scale=1.0, minus=None):
        base = 0 if minus is None else f(basics[36], minus)
        return {
            "cut": [f(basics[36 - k], key) * scale - base for k in ks],
            "untapped": [f(swap[f"{k} untapped"], key) * scale - base for k in ks],
            "tapped": [f(swap[f"{k} tapped"], key) * scale - base for k in ks],
        }

    def lines(ax, ys, which, fmt, dy=None):
        names = {"cut": ("Cut basics for spells", CUT),
                 "untapped": ("Swap basics for MDFCs\n(untapped land side)", UNT),
                 "tapped": ("Swap basics for MDFCs\n(tapped land side)", TAP)}
        for w in which:
            lab, c = names[w]
            ax.plot(ks, ys[w], color=c, lw=4, marker="o", ms=9)
            ax.annotate(f"{lab}\n{fmt.format(ys[w][-1])}", (ks[-1], ys[w][-1]),
                        xytext=(16, (dy or {}).get(w, 0)), textcoords="offset points", va="center",
                        color=c, fontsize=21, weight="bold", annotation_clip=False)

    # 1. Land drops: an MDFC is almost a whole land
    ys = series("missed_t1_t6")
    for stage, which in (("a", ["cut"]), ("b", ["cut", "untapped", "tapped"])):
        fig, ax = new_fig()
        lines(ax, ys, which, "{:.2f}", dy={"untapped": -70, "tapped": 40})
        ax.set_ylim(0.4, 1.5)
        ax.set_xticks(ks)
        ax.set_xlabel("Basics swapped out (of 36)")
        ax.set_ylabel("Missed land drops, turns 1-6")
        ax.set_title("Do MDFCs hit your land drops?", loc="left")
        save(fig, f"1_land_drops_{stage}.png")

    # 2. Commander on turn 4: untapped ones cost nothing, tapped ones do
    ys = series("cmdr_by_t4", 100)
    for stage, which in (("a", ["cut", "untapped"]), ("b", ["cut", "untapped", "tapped"])):
        fig, ax = new_fig()
        lines(ax, ys, which, "{:.0f}%", dy={"cut": -20, "tapped": 20})
        ax.set_ylim(75, 100)
        ax.yaxis.set_major_formatter(pct)
        ax.set_xticks(ks)
        ax.set_xlabel("Basics swapped out (of 36)")
        ax.set_ylabel("Commander out by turn 4")
        ax.set_title("Your commander on turn 4", loc="left")
        save(fig, f"2_commander_{stage}.png")

    # 3. Playing tapped MDFCs well: on a turn you can't use the mana anyway
    play = read("6_play.csv")
    items = [("36 basics", f(basics[36], "cmdr_by_t4") * 100, GREY),
             ("10 tapped MDFCs,\nbasic first", f(play["10 tapped, basic first"], "cmdr_by_t4") * 100, CUT),
             ("10 tapped MDFCs,\nMDFC on a free turn", f(play["10 tapped, normal"], "cmdr_by_t4") * 100, TAP)]
    fig, ax = new_fig(left=0.08, right=0.97)
    for i, (lab, v, c) in enumerate(items):
        ax.bar(i, v, color=c, width=0.6)
        ax.text(i, v + 1, f"{v:.0f}%", ha="center", color=TEXT, fontsize=32, weight="bold")
    ax.set_xticks(range(3), [i[0] for i in items])
    ax.set_ylim(50, 105)
    ax.set_yticks(range(50, 101, 10))
    ax.yaxis.set_major_formatter(pct)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Commander out by turn 4")
    ax.set_title("Play the tapped one when the mana is free", loc="left")
    save(fig, "3_play_tapped.png", NOTE.replace("8 ramp", "26 basics + 10 MDFCs, 8 ramp"))

    # 4. The payoff: mana on spells, turns 1-10, against 36 basics
    ys = series("spent_t1_t10", minus="spent_t1_t10")
    for stage, which in (("a", ["cut"]), ("b", ["cut", "untapped", "tapped"])):
        fig, ax = new_fig()
        lines(ax, ys, which, "{:+.1f}", dy={"tapped": 10, "cut": 0, "untapped": 0})
        ax.axhline(0, color=GREY, lw=2, ls="--")
        ax.set_ylim(-1, 2.2)
        ax.set_xticks(ks)
        ax.set_xlabel("Basics swapped out (of 36)")
        ax.set_ylabel("Extra mana on spells, turns 1-10")
        ax.set_title("What you get back later", loc="left")
        save(fig, f"4_payoff_{stage}.png")

    # 5. Count them as lands or as spells? (4 tapped MDFCs)
    add = read("3_add.csv")
    b36 = basics[36]
    cols = [("36 basics", b36, GREY),
            ("36 basics\n+ 4 as spells", add["36 + 4 tapped"], CUT),
            ("32 basics\n+ 4 as lands", swap["4 tapped"], TAP)]
    panels = [("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}", 0.9),
              ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}", None)]
    for stage in ("a", "b"):
        fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=0.06, right=0.98, top=0.80, bottom=0.2, wspace=0.25)
        for j, (ax, (ttl, key, fmt, top)) in enumerate(zip(axes, panels)):
            n = 2 if stage == "a" else 3
            for i, (lab, r, c) in enumerate(cols[:n]):
                v = f(r, key)
                ax.bar(i, v, color=c, width=0.62)
                ax.text(i, v * 1.01 if top else v + 0.1, fmt.format(v), ha="center", va="bottom",
                        color=TEXT, fontsize=28, weight="bold")
            ax.set_xticks(range(3), [c[0] for c in cols], fontsize=18)
            ax.set_xlim(-0.6, 2.6)
            if top:
                ax.set_ylim(0, top)
            else:
                ax.set_ylim(33, 36.5)
            ax.grid(axis="x", visible=False)
            ax.set_title(ttl, loc="left", fontsize=24)
        fig.suptitle("Four MDFCs (tapped land side): land or spell?", x=0.06, ha="left", fontsize=34,
                     weight="bold", y=0.95)
        save(fig, f"5_land_or_spell_{stage}.png")

    # 6. When to stop playing it as a land
    lu = read("4_land_until.csv")
    us = [3, 4, 5, 6, 7, 8, 9, 99]
    xl = ["3", "4", "5", "6", "7", "8", "9", "Never\ncast"]
    fig, ax = new_fig()
    fig.subplots_adjust(bottom=0.2)
    for k, tp, c in ((10, "untapped", UNT), (10, "tapped", TAP)):
        v = [f(lu[f"{k} {tp}, until {u}"], "spent_t1_t10") - f(b36, "spent_t1_t10") for u in us]
        ax.plot(range(len(us)), v, color=c, lw=4, marker="o", ms=9)
        ax.annotate(f"10 MDFCs\n({tp})", (len(us) - 1, v[-1]), xytext=(16, 0),
                    textcoords="offset points", va="center", color=c, fontsize=21, weight="bold",
                    annotation_clip=False)
    ax.axvspan(1.5, 3.5, color=HIGHLIGHT, alpha=0.12, lw=0)
    ax.text(2.5, 1.95, "Best: 5 or 6", ha="center", color=HIGHLIGHT, fontsize=24, weight="bold")
    ax.axhline(0, color=GREY, lw=2, ls="--")
    ax.set_ylim(-1, 2.2)
    ax.set_xticks(range(len(us)), xl)
    ax.set_xlabel("Play MDFCs as lands until you have this many lands")
    ax.set_ylabel("Extra mana on spells, turns 1-10")
    ax.set_title("When does it stop being a land?", loc="left")
    save(fig, "6_land_until.png", NOTE.replace("played as lands until you have 6", "26 basics + 10 MDFCs"))


if __name__ == "__main__":
    main()
