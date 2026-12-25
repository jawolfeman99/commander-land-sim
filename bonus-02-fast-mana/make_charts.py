#!/usr/bin/env python3
"""
Draws bonus video 2's charts from data/*.csv, in the same dark style as the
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
NOTE = "Simulated, 40,000 games each. 36 lands, 8 ramp, 10 draw, 4-mana commander."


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

    cut = read("1_cut_lands.csv")
    base = cut["base"]
    rocks = read("3_swap_rocks.csv")
    removed = read("4_removed.csv")
    packs = read("6_packages.csv")
    hands = read("7_hands.csv")
    BASE, SPELLS, ROCKS, MOXC, RIT = GREY, SERIES[1], SERIES[0], SERIES[2], SERIES[3]
    CHR, OTHER = SERIES[4], "#9b7bea"          # Chrome Mox; Mox Diamond and Mox Amber

    def save(fig, name, note=NOTE):
        fig.text(0.02, 0.02, note, color=TEXT2, fontsize=15)
        fig.savefig(os.path.join(out, name))
        plt.close(fig)
        print("wrote", name)

    def new_fig(left=0.1, right=0.97, bottom=0.2):
        fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=left, right=right, top=0.86, bottom=bottom)
        return fig, ax

    def bars(ax, items, show, fmt, lo, hi, size=28, ticks=19, inside=False):
        """items: (label, value, color). The first `show` are drawn, the rest
        keep their space so build states line up. inside: labels go in the bars,
        clear of a reference line just above them."""
        for i, (_, v, c) in enumerate(items[:show]):
            ax.bar(i, v - lo, bottom=lo, color=c, width=0.64)
            if inside:
                ax.text(i, v - (hi - lo) * 0.03, fmt.format(v), ha="center", va="top", color=TEXT,
                        fontsize=size, weight="bold")
                continue
            ax.text(i, v + (hi - lo) * 0.012, fmt.format(v), ha="center", va="bottom", color=TEXT,
                    fontsize=size, weight="bold", bbox=dict(facecolor=BG, edgecolor="none", pad=2))
        ax.set_xticks(range(show), [i[0] for i in items[:show]], fontsize=ticks)
        ax.set_xlim(-0.6, len(items) - 0.4)
        ax.set_ylim(lo, hi)
        ax.grid(axis="x", visible=False)

    # 1. Commander on turn 4 with 4 lands cut
    k = "cmdr_by_t4"
    items = [("36 lands", f(base, k) * 100, BASE)] + [
        (lab, f(cut[f"4 {t}"], k) * 100, c) for lab, t, c in (
            ("4 spells", "spell", SPELLS), ("4 two-mana\nrocks", "rock", ROCKS),
            ("4 Moxes\n(no drawback)", "mox", MOXC), ("4 Chrome\nMox", "chrome", CHR),
            ("4 Dark\nRituals", "ritual", RIT), ("4 Mox\nDiamond", "diamond", OTHER),
            ("4 Mox\nAmber", "amber", OTHER))]
    for stage, n in (("a", 3), ("b", 6), ("c", 8)):
        fig, ax = new_fig()
        bars(ax, items, n, "{:.0f}%", 70, 100)
        ax.axhline(items[0][1], color=GREY, lw=2, ls="--", zorder=0)
        ax.yaxis.set_major_formatter(pct)
        ax.set_ylabel("Commander out by turn 4")
        ax.set_title("Cut 4 lands. What goes in?", loc="left")
        save(fig, f"1_commander_{stage}.png", NOTE + " All bars but the first: 32 lands. Axis starts at 70%.")

    # 2. How early your commander shows up
    names = [("36 lands", base, BASE), ("4 rocks", cut["4 rock"], ROCKS),
             ("4 Moxes\n(no drawback)", cut["4 mox"], MOXC), ("4 Dark\nRituals", cut["4 ritual"], RIT)]
    fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120)
    fig.subplots_adjust(left=0.06, right=0.98, top=0.78, bottom=0.2, wspace=0.16)
    for ax, t in zip(axes, (2, 3)):
        bars(ax, [(n, f(r, f"cmdr_by_t{t}") * 100, c) for n, r, c in names], 4, "{:.0f}%", 0, 80,
             ticks=17)
        ax.yaxis.set_major_formatter(pct)
        ax.set_title(f"By turn {t}", loc="left", fontsize=26)
    fig.suptitle("How early is your commander out?", x=0.06, ha="left", fontsize=34, weight="bold", y=0.95)
    save(fig, "2_early.png", NOTE + " Rocks, Moxes and rituals: 4 lands cut for them.")

    # 3. Land drops: nothing here is a land
    k = "missed_t1_t6"
    items = [("36 lands", f(base, k), BASE)] + [
        (lab, f(cut[f"4 {t}"], k), c) for lab, t, c in (
            ("4 spells", "spell", SPELLS), ("4 rocks", "rock", ROCKS),
            ("4 Moxes\n(no drawback)", "mox", MOXC), ("4 Dark\nRituals", "ritual", RIT),
            ("4 Mox\nDiamond", "diamond", OTHER))]
    fig, ax = new_fig()
    bars(ax, items, 6, "{:.2f}", 0, 1.35)
    ax.set_ylabel("Missed land drops, turns 1-6")
    ax.set_title("They don't fix your land drops", loc="left")
    save(fig, "3_land_drops.png", NOTE + " All bars but the first: 32 lands.")

    # 4. The long game: mana on spells, turns 1-10, against 36 lands
    k = "spent_t1_t10"
    rows = [("4 spells", "spell", SPELLS), ("4 Moxes (no drawback)", "mox", MOXC),
            ("4 Mox Amber", "amber", OTHER), ("4 rocks", "rock", ROCKS), ("4 Dark Rituals", "ritual", RIT),
            ("4 Mox Diamond", "diamond", OTHER), ("4 Chrome Mox", "chrome", CHR)]
    for stage, on in (("a", ("spell", "rock", "ritual")), ("b", None)):
        fig, ax = new_fig(left=0.27, bottom=0.15)
        for i, (lab, t, c) in enumerate(rows):
            if on and t not in on:
                continue
            v = f(cut[f"4 {t}"], k) - f(base, k)
            ax.barh(i, v, color=c, height=0.62)
            ax.text(v + (0.05 if v > 0 else -0.05), i, f"{v:+.1f}", va="center",
                    ha="left" if v > 0 else "right", color=TEXT, fontsize=26, weight="bold")
        ax.set_yticks(range(len(rows)), [r[0] if not on or r[1] in on else "" for r in rows],
                      fontsize=21, color=TEXT)
        ax.invert_yaxis()
        ax.set_xlim(-2.5, 1.2)
        ax.axvline(0, color=TEXT2, lw=2)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Mana on spells, turns 1-10, against 36 lands")
        ax.set_title("What it costs you later", loc="left")
        save(fig, f"4_later_{stage}.png", NOTE + " Every row: 4 lands cut.")

    # 5. Your commander gets removed once
    k = "cmdr_back_by_t6"
    items = [("36 lands", f(removed["base"], k) * 100, BASE)] + [
        (lab, f(removed[t], k) * 100, c) for lab, t, c in (
            ("4 spells", "spell", SPELLS), ("4 rocks", "rock", ROCKS),
            ("4 Moxes\n(no drawback)", "mox", MOXC), ("4 Dark\nRituals", "ritual", RIT))]
    fig, ax = new_fig()
    bars(ax, items, 5, "{:.0f}%", 0, 100)
    ax.yaxis.set_major_formatter(pct)
    ax.set_ylabel("Commander back out by turn 6")
    ax.set_title("Someone removes your commander", loc="left")
    save(fig, "5_removed.png", NOTE + " Removed once, right after you cast it. All bars but the first: 32 lands.")

    # 6. The other slot: swap the rocks, keep the lands
    names = [("3 rocks", base, ROCKS), ("3 Moxes\n(no drawback)", rocks["mox"], MOXC),
             ("3 Dark\nRituals", rocks["ritual"], RIT), ("3 Chrome\nMox", rocks["chrome"], CHR)]
    for stage, n in (("a", 1), ("b", 4)):
        fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=0.06, right=0.98, top=0.78, bottom=0.2, wspace=0.16)
        bars(axes[0], [(lab, f(r, "cmdr_by_t2") * 100, c) for lab, r, c in names], n, "{:.0f}%", 0, 40,
             ticks=17)
        axes[0].yaxis.set_major_formatter(pct)
        axes[0].set_title("Commander out by turn 2", loc="left", fontsize=26)
        bars(axes[1], [(lab, f(r, "spent_t1_t10"), c) for lab, r, c in names], n, "{:.1f}", 0, 42, ticks=17)
        axes[1].set_title("Mana on spells, turns 1-10", loc="left", fontsize=26)
        fig.suptitle("Keep all 36 lands, swap the rocks", x=0.06, ha="left", fontsize=34, weight="bold",
                     y=0.95)
        save(fig, f"6_swap_rocks_{stage}.png")

    # 7. One of each Mox: how many lands can you cut?
    k = "cmdr_by_t4"
    items = [("36 lands,\nno Moxes", f(base, k) * 100, BASE),
             ("Cut 2 lands,\nadd the 4 Moxes", f(packs["moxes, cut 2 lands"], k) * 100, MOXC),
             ("Cut 4 lands,\nadd the 4 Moxes", f(packs["moxes, cut 4 lands"], k) * 100, SPELLS)]
    fig, ax = new_fig()
    bars(ax, items, 3, "{:.0f}%", 70, 100, size=32, ticks=22, inside=True)
    ax.axhline(items[0][1], color=GREY, lw=2, ls="--", zorder=0)
    ax.yaxis.set_major_formatter(pct)
    ax.set_ylabel("Commander out by turn 4")
    ax.set_title("One each: Chrome, Diamond, Amber, Opal", loc="left")
    save(fig, "7_four_moxes.png", NOTE + " Mox Opal counted as always on. Axis starts at 70%.")

    # 8. Opening hands: keep or mulligan?
    order = [("Mox (no drawback)", "mox", MOXC), ("2-mana rock", "rock", ROCKS),
             ("Chrome Mox", "chrome", CHR), ("Dark Ritual", "ritual", RIT)]
    for stage, n in (("a", 1), ("b", 2)):
        fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120, sharey=True)
        fig.subplots_adjust(left=0.19, right=0.98, top=0.78, bottom=0.16, wspace=0.08)
        for j, (ax, lands) in enumerate(zip(axes, (2, 1))):
            ax.set_xlim(-5.2, 5.2)
            ax.set_yticks(range(len(order)), [o[0] for o in order], fontsize=21, color=TEXT)
            ax.set_ylim(len(order) - 0.5, -0.5)
            if j >= n:
                ax.set_visible(False)
                continue
            for i, (_, t, c) in enumerate(order):
                r = hands[f"{lands} lands + {t}"]
                v = f(r, "keep_spent_t1_t8") - f(r, "mull_spent_t1_t8")
                ax.barh(i, v, color=c, height=0.6)
                ax.text(v + (0.12 if v > 0 else -0.12), i, f"{v:+.1f}", va="center",
                        ha="left" if v > 0 else "right", color=TEXT, fontsize=26, weight="bold")
            ax.axvline(0, color=TEXT2, lw=2)
            ax.grid(axis="y", visible=False)
            ax.set_xlabel("Mulligan is better  |  Keep is better")
            ax.set_title(("Two lands" if lands == 2 else "One land") + " plus...", loc="left", fontsize=26)
        fig.suptitle("Is it a land in your opening hand?", x=0.02, ha="left", fontsize=34, weight="bold",
                     y=0.95)
        save(fig, f"8_hands_{stage}.png",
             NOTE + " Extra mana on spells, turns 1-8, keep against a free mulligan.")


if __name__ == "__main__":
    main()
