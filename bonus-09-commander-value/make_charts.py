#!/usr/bin/env python3
"""
Draws bonus video 9's charts from data/*.csv, in the same dark style as the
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
GREY = "#6b6b6b"
# One color per job, in every chart: orange makes mana, blue draws cards.
MANA, MANA2, CARDS, BOTH, RIT = "#e76624", "#f0985f", "#338ced", "#00a888", "#d28e05"
HERE = os.path.dirname(os.path.abspath(__file__))
NOTE = "Simulated, 40,000 games each. 36 lands, 8 ramp, 10 draw, 4-mana commander."
OWN = " Commander's own cost not counted."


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

    fx = read("1_effects.csv")
    curve = read("2_curve.csv")
    split = read("3_split.csv")
    worth = read("4_worth_it.csv")
    into = read("5_ramp_into.csv")
    gone = read("6_removed.csv")
    rit = read("7_rituals.csv")
    T8 = "spells_t1_t8"

    def save(fig, name, note=NOTE + OWN):
        fig.text(0.02, 0.02, note, color=TEXT2, fontsize=15)
        fig.savefig(os.path.join(out, name))
        plt.close(fig)
        print("wrote", name)

    def new_fig(left=0.1, right=0.97, bottom=0.2):
        fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=left, right=right, top=0.86, bottom=bottom)
        return fig, ax

    def bars(ax, items, show, fmt, lo, hi, size=28, ticks=19):
        """items: (label, value, color). show: how many are drawn. The rest
        keep their space so build states line up."""
        for i, (_, v, c) in enumerate(items[:show]):
            ax.bar(i, v - lo, bottom=lo, color=c, width=0.64)
            ax.text(i, v + (hi - lo) * 0.012, fmt.format(v), ha="center", va="bottom", color=TEXT,
                    fontsize=size, weight="bold", bbox=dict(facecolor=BG, edgecolor="none", pad=2))
        ax.set_xticks(range(show), [i[0] for i in items[:show]], fontsize=ticks)
        ax.set_xlim(-0.6, len(items) - 0.4)
        ax.set_ylim(lo, hi)
        ax.grid(axis="x", visible=False)

    def line(ax, xs, ys, color, **kw):
        ax.plot(xs, ys, color=color, lw=5, marker="o", ms=11, **kw)

    def tag(ax, x, y, s, color, **kw):
        ax.annotate(s, (x, y), xytext=(16, 0), textcoords="offset points", color=color,
                    fontsize=23, weight="bold", va="center", **kw)

    # 1. The race: extra mana on spells, turn by turn, over a blank commander
    ts = list(range(4, 11))
    race = [("+2 mana\na turn", "M2", MANA), ("+1 card\na turn", "D1", CARDS)]
    for stage, n in (("a", 1), ("b", 2)):
        fig, ax = new_fig(right=0.86)
        for lab, k, c in race[:n]:
            ys = [f(fx[k], f"spells_t{t}") - f(fx["nothing"], f"spells_t{t}") for t in ts]
            line(ax, ts, ys, c)
            tag(ax, ts[-1], ys[-1], lab, c)
        ax.axhline(0, color=GREY, lw=3)
        ax.set_xlim(3.8, 10.15)
        ax.set_ylim(-0.5, 11)
        ax.set_xticks(ts, [str(t) for t in ts])
        ax.set_xlabel("Turn")
        ax.set_ylabel("Extra mana on spells so far")
        ax.set_title("Two mana or one card, every turn?", loc="left")
        save(fig, f"1_race_{stage}.png", NOTE + " Compared with a commander that does nothing.")

    # 2. Every version by turn 8
    items = [("Does\nnothing", f(fx["nothing"], T8), GREY)] + [
        (lab, f(fx[k], T8), c) for lab, k, c in (
            ("+1 mana", "M1", MANA), ("+2 mana", "M2", MANA), ("+3 mana", "M3", MANA),
            ("+1 card", "D1", CARDS), ("+2 cards", "D2", CARDS), ("+1 mana\n+1 card", "M1D1", BOTH))]
    for stage, n in (("a", 4), ("b", 5), ("c", 7)):
        fig, ax = new_fig()
        bars(ax, items, n, "{:.1f}", 0, 35)
        ax.set_ylabel("Mana on spells, turns 1-8")
        ax.set_title("What does your commander do every turn?", loc="left")
        save(fig, f"2_effects_{stage}.png")

    # 3. Why: an empty hand
    items = [(lab, f(fx[k], "empty_t8") * 100, c) for lab, k, c in (
        ("Does\nnothing", "nothing", GREY), ("+1 mana", "M1", MANA), ("+2 mana", "M2", MANA),
        ("+3 mana", "M3", MANA), ("+1 card", "D1", CARDS))]
    for stage, n in (("a", 4), ("b", 5)):
        fig, ax = new_fig()
        bars(ax, items, n, "{:.0f}%", 0, 100)
        ax.yaxis.set_major_formatter(pct)
        ax.set_ylabel("Nothing but lands in hand, end of turn 8")
        ax.set_title("More mana, but nothing left to cast", loc="left")
        save(fig, f"3_empty_hand_{stage}.png", NOTE)

    # 4. Cheap and expensive decks
    avgs = ["2.2", "2.6", "3.0", "3.4", "3.8", "4.2", "4.6"]
    xs = [float(a) for a in avgs]
    for stage, n in (("a", 1), ("b", 2)):
        fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=0.07, right=0.98, top=0.78, bottom=0.2, wspace=0.16)
        for j, (ax, T) in enumerate(zip(axes, (8, 10))):
            if j >= n:
                ax.set_visible(False)
                continue
            k = f"spells_t1_t{T}"
            for lab, e, c in (("+2 mana", "M2", MANA), ("+1 card", "D1", CARDS)):
                line(ax, xs, [f(curve[f"{a} {e}"], k) for a in avgs], c, label=lab)
            ax.set_ylim(15, 50)
            ax.set_xticks(xs, avgs)
            ax.set_xlabel("Average mana value of your deck")
            ax.set_title(f"Mana on spells, turns 1-{T}", loc="left", fontsize=26)
            ax.legend(loc="upper left", fontsize=22, labelcolor=TEXT)
        fig.suptitle("Expensive decks want the mana", x=0.07, ha="left", fontsize=34, weight="bold", y=0.95)
        save(fig, f"4_curve_{stage}.png")

    # 5. Is a ramp commander worth casting at all?
    mvs = (3, 4, 5, 6)
    never = f(worth["never"], T8)
    cols = [("+1 mana", "M1", MANA2), ("+2 mana", "M2", MANA), ("+3 mana", "M3", "#a8430f")]
    for stage, n in (("a", 1), ("b", 3)):
        fig, ax = new_fig()
        for j, (lab, k, c) in enumerate(cols[:n]):
            for i, mv in enumerate(mvs):
                v = f(worth[f"{mv} {k}"], T8) - never
                x = i + (j - 1) * 0.27
                ax.bar(x, v, width=0.25, color=c, label=lab if i == 0 else None)
                ax.text(x, v + (0.06 if v >= 0 else -0.06), f"{v:+.1f}".replace("-0.0", "0.0").replace("+0.0", "0.0"),
                        ha="center", va="bottom" if v >= 0 else "top", color=TEXT, fontsize=22, weight="bold")
        ax.axhline(0, color=TEXT2, lw=2)
        ax.set_xticks(range(4), [f"{mv}-mana commander" for mv in mvs], fontsize=20)
        ax.set_xlim(-0.6, 3.6)
        ax.set_ylim(-2.2, 4)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("Mana on spells, turns 1-8,\nagainst never casting it")
        ax.set_title("Does a ramp commander pay for itself?", loc="left")
        ax.legend(loc="upper right", fontsize=22, labelcolor=TEXT)
        save(fig, f"5_worth_casting_{stage}.png",
             "Simulated, 40,000 games each. 36 lands, 8 ramp, 10 draw." + OWN)

    # 6. How much ramp under a commander that makes one mana?
    fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120, sharey=True)
    fig.subplots_adjust(left=0.07, right=0.98, top=0.78, bottom=0.2, wspace=0.08)
    for ax, mv in zip(axes, (3, 4)):
        bars(ax, [(f"{r} ramp", f(into[f"{mv} {r} M1"], T8), MANA if r == 4 else MANA2) for r in (0, 4, 8, 12)],
             4, "{:.1f}", 0, 32)
        ax.set_title(f"{mv}-mana commander, +1 mana a turn", loc="left", fontsize=26)
    axes[0].set_ylabel("Mana on spells, turns 1-8")
    fig.suptitle("Your commander is the ramp", x=0.07, ha="left", fontsize=34, weight="bold", y=0.95)
    save(fig, "6_ramp_into.png", "Simulated, 40,000 games each. 36 lands, 10 draw. Ramp takes spell slots." + OWN)

    # 7. 18 slots for ramp and draw
    rs = list(range(0, 19, 2))
    rows = [("+2 mana a turn", "M2", MANA), ("+1 card a turn", "D1", CARDS)]
    for stage, n in (("a", 1), ("b", 2)):
        fig, ax = new_fig(right=0.82)
        for lab, k, c in rows[:n]:
            ys = [f(split[f"{r} {k}"], T8) for r in rs]
            line(ax, rs, ys, c)
            tag(ax, rs[-1], ys[-1], lab, c)
        ax.set_xlim(-0.6, 18.4)
        ax.set_ylim(20, 30)
        ax.set_xticks(rs, [f"{r}\n{18 - r}" for r in rs])
        ax.set_xlabel("Ramp cards (top) and draw cards (bottom)")
        ax.set_ylabel("Mana on spells, turns 1-8")
        ax.set_title("18 slots for ramp and draw", loc="left")
        save(fig, f"7_split_{stage}.png",
             "Simulated, 40,000 games each. 36 lands, 4-mana commander. Axis starts at 20." + OWN)

    # 8. Four rituals in land slots
    rows = [("Does nothing", "nothing", GREY), ("+1 mana", "M1", MANA), ("+2 mana", "M2", MANA),
            ("+3 mana", "M3", MANA), ("+5 mana", "M5", MANA), ("+1 card", "D1", CARDS), ("+2 cards", "D2", CARDS)]
    for stage, n in (("a", 1), ("b", 5), ("c", 7)):
        fig, ax = new_fig(left=0.2, bottom=0.15)
        for i, (lab, k, c) in enumerate(rows[:n]):
            v = f(rit[f"4 rituals {k}"], T8) - f(rit[f"4 lands {k}"], T8)
            ax.barh(i, v, color=c, height=0.62)
            ax.text(v + (0.04 if v > 0 else -0.04), i, f"{v:+.1f}", va="center",
                    ha="left" if v > 0 else "right", color=TEXT, fontsize=26, weight="bold")
        ax.set_yticks(range(len(rows)), [r[0] if i < n else "" for i, r in enumerate(rows)], fontsize=21, color=TEXT)
        ax.set_ylim(len(rows) - 0.5, -0.5)
        ax.set_xlim(-1.2, 2)
        ax.axvline(0, color=TEXT2, lw=2)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Lands are better  |  Rituals are better")
        ax.set_title("4 Dark Rituals instead of 4 lands", loc="left")
        save(fig, f"8_rituals_{stage}.png", NOTE + " Difference in mana on spells, turns 1-8.")

    # 9. Your commander gets removed two turns after you cast it
    fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120)
    fig.subplots_adjust(left=0.07, right=0.98, top=0.78, bottom=0.2, wspace=0.16)
    for ax, T, hi in zip(axes, (8, 10), (42, 42)):
        k = f"spells_t1_t{T}"
        bars(ax, [("Does\nnothing", f(gone["2 nothing"], k), GREY), ("+2 mana", f(gone["2 M2"], k), MANA),
                  ("+1 card", f(gone["2 D1"], k), CARDS)], 3, "{:.1f}", 0, hi, ticks=21)
        ax.set_title(f"Mana on spells, turns 1-{T}", loc="left", fontsize=26)
    fig.suptitle("Someone removes your commander", x=0.07, ha="left", fontsize=34, weight="bold", y=0.95)
    save(fig, "9_removed.png", NOTE + " Removed once, two turns after you cast it.")


if __name__ == "__main__":
    main()
