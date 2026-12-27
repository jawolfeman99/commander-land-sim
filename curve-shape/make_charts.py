#!/usr/bin/env python3
"""
Draws the curve shape episode charts from data/*.csv, in the same dark style as
the earlier videos. Some charts are saved in several build states (name_a.png,
name_b.png) so the edit can reveal them one step at a time.

    pip install matplotlib
    python3 make_charts.py              # writes charts/
    python3 make_charts.py --out DIR
"""
import argparse
import csv
import os

BG, TEXT, TEXT2, GRID = "#191919", "#efefef", "#9c9c9c", "#383838"
BLUE, ORANGE, GREEN = "#338ced", "#e76624", "#00a888"
HIGHLIGHT = "#f5b83f"
HERE = os.path.dirname(os.path.abspath(__file__))
SLOTS = range(1, 9)
SLOT_NAMES = ["1", "2", "3", "4", "5", "6", "7", "8+"]
DECK = "36 lands, 8 ramp, 10 draw, 45 spells, 4-mana commander."
NOTE = "Simulated, 40,000 games per deck. " + DECK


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


def one(rows, **match):
    out = [r for r in rows if all(r[k] == str(v) for k, v in match.items())]
    if not out:
        raise KeyError(match)
    return out[0]


def curve(r):
    return [int(r[f"mv{i}"]) for i in SLOTS]


def f(r, key="spent_8"):
    return float(r[key])


def pct(r):
    return f"{f(r, 'slow') * 100:.0f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "charts"))
    out = ap.parse_args().out
    os.makedirs(out, exist_ok=True)
    plt = setup_plt()

    def new_fig(left=0.09, right=0.96, bottom=0.16):
        fig, ax = plt.subplots(figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=left, right=right, top=0.86, bottom=bottom)
        return fig, ax

    def save(fig, name, note=NOTE):
        fig.text(0.02, 0.02, note, color=TEXT2, fontsize=15 if len(note) < 150 else 13)
        fig.savefig(os.path.join(out, name))
        plt.close(fig)
        print("wrote", name)

    def histogram(ax, c, color, top, title=None, hole=None, size=22):
        """One curve: how many spells in each slot."""
        ax.bar(SLOTS, c, color=color, width=0.72)
        for mv, n in zip(SLOTS, c):
            if n:
                ax.text(mv, n + top * 0.015, str(n), ha="center", color=TEXT, fontsize=size,
                        weight="bold")
        if hole:
            ax.text(hole, top * 0.015, "0", ha="center", color=HIGHLIGHT, fontsize=size + 6,
                    weight="bold")
        ax.set_xticks(SLOTS, SLOT_NAMES)
        ax.set_ylim(0, top)
        ax.set_yticks([])
        ax.grid(False)
        ax.spines["left"].set_visible(False)
        if title:
            ax.set_title(title, loc="left", fontsize=size + 2, pad=12)

    def side_by_side(name, title, panels, note, top, show=2):
        fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=0.04, right=0.97, top=0.74, bottom=0.16, wspace=0.1)
        fig.text(0.04, 0.91, title, color=TEXT, fontsize=34, weight="bold")
        for i, (ax, (head, c, color, hole)) in enumerate(zip(axes, panels)):
            if i >= show:
                ax.set_visible(False)
                continue
            histogram(ax, c, color, top, head, hole)
            ax.set_xlabel("Mana value")
        save(fig, name, note)

    same = read("3_same_average.csv")
    best = read("2_best_curves.csv")
    empty = read("4_empty_slot.csv")
    slot = read("5_one_slot.csv")
    rec = read("6_recommended.csv")
    typ = one(same, tag="typical")

    # 0. Two decks, one average -----------------------------------------------------------
    ends = one(same, tag="all ends")
    assert typ["deck_avg"] == ends["deck_avg"]
    for state, show in (("a", 1), ("b", 2)):
        side_by_side(f"0_same_number_{state}.png", "Both decks: average mana value 3.2",
                     [("Deck A", curve(typ), BLUE, None), ("Deck B", curve(ends), ORANGE, None)],
                     "Spells by mana value. 45 spells in each deck. The average counts ramp and "
                     "draw too, like deckbuilding sites do.", 16.5, show)

    # 1. Same average, different shapes ------------------------------------------------------
    found = one(best, commander=4, goal="spent_8", search="same avg, best")
    rows = [("The usual\ncurve", typ, BLUE), ("All ends\n(1-2s, 6-8s)", ends, ORANGE),
            ("All middle\n(3s, 4s, 5s)", one(same, tag="all middle"), ORANGE),
            ("No\n1-drops", one(same, tag="no 1-drops"), BLUE),
            ("No\n4-drops", one(same, tag="no 4-drops"), BLUE),
            ("The best\nwe found", found, HIGHLIGHT)]
    for state, show in (("a", 2), ("b", 6)):
        fig, ax = new_fig(bottom=0.24)
        for i, (lab, r, c) in enumerate(rows[:show]):
            ax.bar(i, f(r), color=c, width=0.62)
            ax.text(i, f(r) + 0.15, f"{f(r):.1f}", ha="center", fontsize=30, weight="bold")
            ax.text(i, 20.35, f"{pct(r)}\nslow starts", ha="center", color=BG, fontsize=19,
                    weight="bold")
        ax.set_xticks(range(6), [r[0] for r in rows[:show]] + [""] * (6 - show))
        ax.set_xlim(-0.5, 5.5)
        ax.set_ylim(20, 29)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("Mana spent on spells, turns 1-8")
        ax.set_title("Same average, different shapes", loc="left")
        save(fig, f"1_shapes_{state}.png", NOTE + " Average 3.2. Slow start: no spell cast in "
             "turns 1-4. Axis starts at 20.")

    # 2. Empty one slot ----------------------------------------------------------------------
    def change(cmdr, mv, key="spent_8", removed=""):
        return (f(one(empty, tag=f"no {mv}-drops{removed}", commander=cmdr), key)
                - f(one(empty, tag=f"flat{removed}", commander=cmdr), key))
    enote = ("Simulated, 120,000 games per deck. Even curve, one slot emptied: half its cards move one "
             "slot down, half one slot up. 36 lands, 8 ramp, 10 draw.")
    fig, ax = new_fig(left=0.11)
    for mv in range(2, 8):
        v = change(4, mv)
        c = HIGHLIGHT if mv == 4 else ORANGE
        ax.bar(mv, v, color=c, width=0.62)
        if mv == 4:
            ax.plot([mv - 0.31, mv + 0.31], [0, 0], color=HIGHLIGHT, lw=8, zorder=5)
        ax.text(mv, min(v, 0) - 0.012, f"{v:+.2f}" if abs(v) >= 0.005 else "0.00", ha="center",
                va="top", fontsize=26, weight="bold", color=HIGHLIGHT if mv == 4 else TEXT)
    ax.axhline(0, color=TEXT2, lw=2)
    ax.set_xticks(range(2, 8), [f"No {mv}-drops" for mv in range(2, 8)])
    ax.set_ylim(-0.42, 0.06)
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Change in mana on spells,\nturns 1-8")
    ax.set_title("4-mana commander: which slot can you empty?", loc="left")
    save(fig, "2_empty_slot_a.png", enote)

    fig, ax = new_fig(left=0.24, right=0.97, bottom=0.18)
    for y, cmdr in enumerate((3, 4, 5, 6)):
        for mv in range(2, 8):
            v = change(cmdr, mv)
            free = v > -0.05
            ax.add_patch(plt.Rectangle((mv - 0.47, y - 0.44), 0.94, 0.88,
                                       color=HIGHLIGHT if free else "#2b2b2b"))
            ax.text(mv, y, f"{v:+.2f}" if abs(v) >= 0.005 else "0.00", ha="center", va="center",
                    fontsize=28, weight="bold", color=BG if free else TEXT)
    ax.set_xlim(1.5, 7.5)
    ax.set_ylim(3.5, -0.5)
    ax.set_xticks(range(2, 8), [f"No {mv}s" for mv in range(2, 8)])
    ax.set_yticks(range(4), [f"{c}-mana commander" for c in (3, 4, 5, 6)])
    ax.tick_params(length=0, labelsize=22)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("The free slot is your commander's", loc="left")
    save(fig, "2_empty_slot_b.png", "Change in mana on spells, turns 1-8. " + enote)

    # 3. The best curve by game length ---------------------------------------------------------
    for state, show in (("a", 2), ("b", 4)):
        fig, axes = plt.subplots(2, 2, figsize=(16, 9), dpi=120)
        fig.subplots_adjust(left=0.04, right=0.97, top=0.8, bottom=0.11, hspace=0.5, wspace=0.08)
        fig.text(0.04, 0.92, "Most mana spent, by game length", fontsize=34, weight="bold")
        for i, (ax, T) in enumerate(zip(axes.flat, (6, 8, 10, 12))):
            if i >= show:
                ax.set_visible(False)
                continue
            r = one(best, commander=4, goal=f"spent_{T}", search="any")
            histogram(ax, curve(r), BLUE, 18,
                      f"{T} turns: average {float(r['deck_avg']):.1f}, slow starts {pct(r)}", size=19)
        save(fig, f"3_game_length_{state}.png", "Best curve found from 600 random curves, then "
             "played 40,000 times. " + DECK)

    # 4. Five more cards in one slot -------------------------------------------------------------
    base = one(slot, tag="typical")
    for state, show in (("a", (8,)), ("b", (6, 8, 12))):
        fig, ax = new_fig(right=0.84)
        for T, c in ((6, GREEN), (8, BLUE), (12, ORANGE)):
            if T not in show:
                continue
            ys = [f(one(slot, tag=f"+5 {mv}-drops"), f"spent_{T}") - f(base, f"spent_{T}")
                  for mv in SLOTS]
            ax.plot(SLOTS, ys, color=c, lw=4, marker="o", ms=10)
            ax.text(8.15, ys[-1], f"By turn {T}", color=c, fontsize=22, weight="bold", va="center")
            if state == "a":
                for mv, y in zip(SLOTS, ys):
                    ax.text(mv, y + 0.1, f"{y:+.1f}", ha="center", fontsize=22, weight="bold")
        ax.axhline(0, color=TEXT2, lw=2)
        ax.set_xlim(0.6, 8.1)
        ax.set_ylim(*((-1.5, 1) if state == "a" else (-3.5, 3.7)))
        ax.set_xticks(SLOTS, SLOT_NAMES)
        ax.set_xlabel("Add five cards at this mana value (cut five from across the curve)")
        ax.set_ylabel("Change in mana on spells")
        ax.set_title("What are five more cards in each slot worth?", loc="left")
        save(fig, f"4_one_slot_{state}.png", "Simulated, 80,000 games per deck. Starts from the "
             "usual curve, average 3.2. " + DECK)

    # 5. Slow starts against mana ------------------------------------------------------------------
    usual = [one(rec, tag=f"typical {a}") for a in ("3.0", "3.2", "3.4", "3.6", "3.8", "4.0")]
    searched = [one(best, commander=4, goal="spent_8", search=s) for s in
                ("slow <= 6%", "slow <= 8%", "capped", "slow <= 12%", "slow <= 15%", "slow <= 20%")]
    pick = one(rec, tag="recommended")
    for state in ("a", "b"):
        fig, ax = new_fig()
        ax.plot([f(r, "slow") * 100 for r in usual], [f(r) for r in usual], color=BLUE, lw=4,
                marker="o", ms=10)
        for r in usual:
            ax.annotate(r["tag"].split()[1], (f(r, "slow") * 100, f(r)), xytext=(8, -26),
                        textcoords="offset points", color=BLUE, fontsize=20, weight="bold")
        ax.text(18.6, 28.1, "The usual curve,\nby average", color=BLUE, fontsize=22, weight="bold")
        if state == "b":
            ax.plot([f(r, "slow") * 100 for r in searched], [f(r) for r in searched],
                    color=HIGHLIGHT, lw=4, marker="o", ms=10)
            ax.text(11.2, 28.62, "The best shapes\nwe found", color=HIGHLIGHT, fontsize=22,
                    weight="bold", ha="right")
            ax.plot(f(pick, "slow") * 100, f(pick), "o", ms=22, mfc="none", mec=TEXT, mew=3)
        ax.set_xlim(6, 23)
        ax.set_ylim(26, 29.2)
        ax.set_xlabel("Slow starts: games with no spell cast in turns 1-4, %")
        ax.set_ylabel("Mana spent on spells, turns 1-8")
        ax.set_title("More mana, or fewer slow starts?", loc="left")
        save(fig, f"5_tradeoff_{state}.png")

    # 6. The recommended curve ------------------------------------------------------------------------
    plain = one(rec, tag="same average, usual shape")
    for state, show in (("a", 1), ("b", 2)):
        side_by_side(
            f"6_recommended_{state}.png", "Average 3.6, two ways",
            [(f"The usual curve\n{f(plain):.1f} mana by turn 8, {pct(plain)} slow starts",
              curve(plain), BLUE, None),
             (f"Leave out your commander's slot\n{f(pick):.1f} mana by turn 8, {pct(pick)} slow starts",
              curve(pick), HIGHLIGHT, 4)], NOTE + " Slow start: no spell cast in turns 1-4.", 11, show)


if __name__ == "__main__":
    main()
