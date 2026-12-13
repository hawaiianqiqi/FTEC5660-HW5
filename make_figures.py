"""Make the two figures for the Homework 5 report.

figures/loop.png         - the loop (matches improve() in hw5.py)
figures/check_score.png  - check score per round from history.csv + test score
"""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path("figures")
OUT.mkdir(exist_ok=True)
INK = "#1f2933"
BLUE = "#2f6db3"
GREY = "#eef2f7"
GREEN = "#2e7d5b"
RED = "#b3423a"


_CHECKS = []


def box(ax, x, y, w, h, text, edge=BLUE, face="white", size=8.6, weight="normal"):
    patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.02",
                           linewidth=1.4, edgecolor=edge, facecolor=face)
    ax.add_patch(patch)
    label = ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
                    fontsize=size, color=INK, linespacing=1.45, fontweight=weight)
    _CHECKS.append((label, patch, text.splitlines()[0][:30]))
    return patch


def check_fit(fig, ax):
    """Objective check: every label must sit inside its box (no overflow)."""
    fig.canvas.draw()
    bad = 0
    for label, patch, name in _CHECKS:
        tb = label.get_window_extent(fig.canvas.get_renderer())
        pb = patch.get_window_extent(fig.canvas.get_renderer())
        if (tb.x0 < pb.x0 - 1 or tb.x1 > pb.x1 + 1
                or tb.y0 < pb.y0 - 1 or tb.y1 > pb.y1 + 1):
            bad += 1
            print(f"  OVERFLOW in box '{name}': text "
                  f"{tb.width:.0f}x{tb.height:.0f} vs box "
                  f"{pb.width:.0f}x{pb.height:.0f}")
    print(f"layout check: {len(_CHECKS) - bad}/{len(_CHECKS)} labels inside their box")
    return bad


def arrow(ax, p, q, color=INK, style="-|>", rad=0.0, lw=1.3, ls="-"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=12,
                                 linewidth=lw, color=color, linestyle=ls,
                                 connectionstyle=f"arc3,rad={rad}",
                                 shrinkA=2, shrinkB=2))


def draw_loop():
    fig, ax = plt.subplots(figsize=(7.6, 9.2), dpi=190)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(0.5, 0.978, "The self-improving analyst loop", ha="center", va="top",
            fontsize=13.5, color=INK, fontweight="bold")
    ax.text(0.5, 0.945, "improve() in hw5.py   |   at most 5 rounds, 1,500 model calls, 20 minutes",
            ha="center", va="top", fontsize=8.4, color="#52606d")

    W, H, X = 0.58, 0.085, 0.10
    ys = [0.815, 0.695, 0.575, 0.455, 0.335, 0.215]

    box(ax, X, ys[0], W, H,
        "learn.json: 80 answered questions        "
        "check.json: 100 answered questions",
        edge="#9aa5b1", face=GREY, size=8.2)
    box(ax, X, ys[1], W, H,
        "1  score the current instructions on learn.json (80 calls)\n"
        "one row per question: the analyst's answer, the desk's answer")
    box(ax, X, ys[2], W, H,
        "2  pick the mistakes\n"
        "<= 8 wrong answers, <= 2 per kind, different tables: not ten of one kind")
    box(ax, X, ys[3], W, H,
        "3  optimizer (temperature 0.8) reads the per-kind score table,\n"
        "the mistakes and the current instructions -> a full rewrite")
    box(ax, X, ys[4], W, H,
        "4  score the rewrite on check.json (100 calls)\n"
        "100 questions the loop never trained on")
    box(ax, X, ys[5], W, H,
        "5  keep it only if check >= best + 1.0 point,\n"
        "then re-score learn.json for fresh mistakes",
        edge=GREEN, face="#f2f8f5")

    # the answer path, on the right
    box(ax, 0.735, 0.235, 0.245, 0.20,
        "best_instructions.txt\n\n answer() on test.json:\n"
        "one call per question ->\n {formula, answer} -> calc()",
        edge=RED, face="#fdf4f3", size=8.0)

    for a, b in zip(ys[:-1], ys[1:]):
        arrow(ax, (0.39, a), (0.39, b + H))

    # the loop: keep/reject -> score the new best on learn.json
    arrow(ax, (X, ys[5] + H / 2), (0.030, ys[5] + H / 2), lw=1.2)
    arrow(ax, (0.030, ys[5] + H / 2), (0.030, ys[1] + H / 2), lw=1.2)
    arrow(ax, (0.030, ys[1] + H / 2), (X, ys[1] + H / 2), lw=1.2)
    ax.text(0.068, 0.50, "next round, kept or not", rotation=90, fontsize=7.2,
            color=GREEN, ha="center", va="center")

    # stop rule, under the loop
    box(ax, X, 0.095, W, 0.075,
        "stop when: 5 rounds are done, or three rounds in a row\n"
        "keep nothing, or check >= 97%",
        edge="#9aa5b1", face=GREY, size=7.8)
    arrow(ax, (0.39, ys[5]), (0.39, 0.17), color="#9aa5b1", lw=1.0, ls="--")

    # keep -> answer test.json
    arrow(ax, (X + W, ys[5] + H / 2), (0.735, 0.335), color=RED, lw=1.2)

    ax.text(0.735, 0.185, "the analyst always writes the\ncomputation as a formula, so\n"
                          "calc() decides the arithmetic",
            fontsize=7.6, color="#52606d", va="top", linespacing=1.5)

    fig.subplots_adjust(left=0.02, right=0.98, top=0.99, bottom=0.01)
    check_fit(fig, ax)
    fig.savefig(OUT / "loop.png", facecolor="white")
    plt.close(fig)
    print("wrote figures/loop.png")


def draw_scores():
    hist = list(csv.DictReader(open("history.csv", encoding="utf-8")))
    rounds, check, kept = [], [], []
    for row in hist:
        rounds.append(int(row["round"]))
        check.append(float(row["best_check_score"]))
        kept.append(row["kept"] == "True")
    test_rows = list(csv.DictReader(open("results.csv", encoding="utf-8")))
    test = 100 * sum(int(r["correct"]) for r in test_rows) / len(test_rows)

    fig, ax = plt.subplots(figsize=(6.6, 3.9), dpi=190)
    ax.plot(rounds, check, color=BLUE, lw=2.2, marker="o", ms=6, zorder=3,
            label="best check score after each round")
    for r, c, k in zip(rounds, check, kept):
        ax.annotate(f"{c:.0f}", (r, c), textcoords="offset points", xytext=(0, 9),
                    ha="center", fontsize=8.4, color=BLUE)
        ax.plot([r], [c], marker="o", ms=10, mfc="none", zorder=4,
                mec=GREEN if k and r > 0 else "none", mew=1.6)
    ax.axhline(test, color=RED, lw=1.6, ls="--", zorder=2)
    ax.annotate(f"test.json: {test:.1f}%", (rounds[-1], test), xytext=(-4, -14),
                textcoords="offset points", ha="right", fontsize=9, color=RED,
                fontweight="bold")
    ax.axhline(54, color="#9aa5b1", lw=1.0, ls=":", zorder=1)
    ax.annotate("plain instructions, no learning (~54%)", (rounds[0], 54),
                xytext=(2, 5), textcoords="offset points", fontsize=7.6, color="#616e7c")

    ax.set_xlabel("round (0 = the starting instructions)")
    ax.set_ylabel("accuracy (%)")
    ax.set_ylim(45, 102)
    ax.set_xticks(rounds)
    ax.grid(axis="y", color="#e4e7eb", lw=0.8, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_title("Check score per round, and the final score on test.json",
                 fontsize=10.5, color=INK, loc="left")
    ax.legend(frameon=False, fontsize=8.2, loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT / "check_score.png", facecolor="white")
    plt.close(fig)
    print(f"wrote figures/check_score.png (test {test:.1f}%)")


if __name__ == "__main__":
    draw_loop()
    draw_scores()
