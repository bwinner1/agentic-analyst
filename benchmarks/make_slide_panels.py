"""Small charts for the 'KPIs in detail' slide: one per KPI, drawn at the size they are shown (no model calls).

    python benchmarks/make_slide_panels.py       # writes benchmarks/results/figures/slide_panels/*.png

Each chart fills the lower part of one card in a 2 x 2 grid on a 16:9 slide (about 415 x 128 pt), so its text is
set in slide points (Arial, as the deck) and the card's surface colour. The card's own text says what it shows.
Reads the same committed results as make_figures.py.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_figures as mf  # noqa: E402  (palette, helpers, result paths)
from make_figures import plt, Rectangle  # noqa: E402

OUT = mf.OUT / "slide_panels"
CARD = "#f5f5f5"                              # the deck's card fill
SIZE = (415 / 72, 128 / 72)                   # inches: one card's chart area
TEXT = 8.5                                    # pt, as the deck's small text

plt.rcParams.update({"font.family": ["Arial", "Segoe UI Symbol", "DejaVu Sans"], "font.size": TEXT,
                     "figure.facecolor": CARD, "axes.facecolor": CARD, "savefig.facecolor": CARD,
                     "xtick.labelsize": TEXT, "ytick.labelsize": TEXT, "axes.labelsize": TEXT})


def _panel():
    return plt.figure(figsize=SIZE, dpi=mf.DPI)


def _save(fig, name: str) -> None:
    fig.savefig(OUT / name, dpi=300)
    plt.close(fig)


def _quiet(ax, grid: str) -> None:
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.grid(axis=grid, color="#e2e2e2", linewidth=0.8)
    ax.set_axisbelow(True)


def _key(fig, items: list[tuple[str, str]], x: float, y: float, step: float) -> None:
    for i, (color, label) in enumerate(items):
        fig.patches.append(Rectangle((x, y - i * step - 0.035), 0.018, 0.07, facecolor=color, linewidth=0,
                                     transform=fig.transFigure, figure=fig))
        fig.text(x + 0.03, y - i * step, label, va="center", fontsize=TEXT, color=mf.INK)


def time_panel() -> None:
    times = sorted(float(r["agent_sec"]) for run in mf.TRACK_A_RUNS for r in mf._read_csv(run / "kpi_results.csv"))
    median = statistics.median(times)
    fig = _panel()
    ax = fig.add_axes([0.03, 0.27, 0.94, 0.6])
    top = 30 * (int(max(times) // 30) + 1)
    ax.set_xlim(0, top)
    ax.set_ylim(-1, 1)
    lanes = [-0.45, 0.0, 0.45]
    for i, t in enumerate(times):                 # three lanes so close answers do not hide each other
        ax.plot(t, lanes[i % 3], "o", markersize=7, color=mf.SERIES[0], markeredgecolor=CARD, markeredgewidth=1.2)
    ax.axvline(median, color=mf.INK, linewidth=1.2, ymin=0.02, ymax=0.98)
    ax.text(median + top * 0.01, 0.95, f"median {median:.0f} s", va="top", fontsize=TEXT + 0.5,
            fontweight="bold", color=mf.INK)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xticks(range(0, top + 1, 30))
    ax.set_xlabel(f"Seconds per answer ({len(times)} answers)", labelpad=2)
    ax.grid(axis="x", color="#e2e2e2", linewidth=0.8)
    ax.set_axisbelow(True)
    _save(fig, "time.png")


def accuracy_panel() -> None:
    share = json.loads((mf.RESULTS / "discuss_bench.json").read_text(encoding="utf-8"))["share_right_pct"]
    systems = [("plain_chat_free", "Plain chat, free model", mf.SERIES[1]),
               ("agent_free", "Agent, free model", mf.SERIES[2]),
               ("agent_paid", "Agent, paid model", mf.SERIES[0])]
    groups = [("simple_71", "Simple questions (71)"), ("multi_step_71", "Multi-step questions (71)")]
    fig = _panel()
    ax = fig.add_axes([0.02, 0.17, 0.6, 0.78])
    ax.set_xlim(-0.55, len(groups) - 0.45)
    ax.set_ylim(0, 112)
    width = 0.26
    for g, (key, _) in enumerate(groups):
        for s, (system, _, color) in enumerate(systems):
            x = g + (s - 1) * (width + 0.03)
            value = share[key][system]
            mf._vbar(ax, x, 0, value, width, color)
            ax.text(x, value + 3, f"{value}%", ha="center", va="bottom", fontsize=TEXT, color=mf.INK)
    ax.set_xticks(range(len(groups)), [label for _, label in groups])
    ax.tick_params(axis="x", length=0)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    _key(fig, [(color, label) for _, label, color in systems], 0.67, 0.72, 0.2)
    _save(fig, "accuracy.png")


def cost_panel() -> None:
    options, _ = mf._cost_options()
    labels = {"tier1": "Pilot workstation (RTX 5090)", "tier2": "Own server (L40S)",
              "tier3": "Rented private Swiss GPU"}
    fig = _panel()
    ax = fig.add_axes([0.37, 0.2, 0.55, 0.56])
    longest = max(o["total"] for o in options)
    ax.set_xlim(0, longest * 1.25)
    ax.set_ylim(len(options) - 0.5, -0.5)
    thick = mf._thickness(ax, 13, "y")
    gap = mf._thickness(ax, 2, "x")
    for i, o in enumerate(options):              # the same parts as figure 08
        parts = [(o["parts"][key], color) for key, _, color in mf.COST_PARTS if o["parts"][key]]
        start = 0.0
        for k, (value, color) in enumerate(parts):
            outer = k == len(parts) - 1
            mf._hbar(ax, i, start, value - (0 if outer else gap), thick, color, round_end=outer)
            start += value
        ax.text(o["total"] + longest * 0.03, i, f"CHF {o['total']:.2f}", va="center", fontsize=TEXT + 0.5,
                fontweight="bold", color=mf.INK)
    ax.set_yticks(range(len(options)), [labels[o["option"]] for o in options], color=mf.INK)
    ax.set_xticks(range(0, int(longest * 1.25) + 1))
    ax.set_xlabel("CHF per answer (estimate; hardware and setup spread over 3 years)", labelpad=2)
    _quiet(ax, "x")
    items = [(mf.SERIES[0], "Hardware"), (mf.SERIES[1], "Setup"), (mf.SERIES[2], "Power and upkeep"),
             (mf.SERIES[3], "GPU rent")]
    starts = [0.03, 0.18, 0.31, 0.56]          # each after the previous label's width
    for i, (color, label) in enumerate(items):
        x = starts[i]
        fig.patches.append(Rectangle((x, 0.875), 0.018, 0.07, facecolor=color, linewidth=0,
                                     transform=fig.transFigure, figure=fig))
        fig.text(x + 0.03, 0.91, label, va="center", fontsize=TEXT, color=mf.INK)
    _save(fig, "cost.png")


def security_panel() -> None:
    report = json.loads((mf.RESULTS / "sandbox_redteam.json").read_text(encoding="utf-8"))
    attacks = report["attacks"]
    layers = [("none", "No sandbox"), ("static", "Static code check"), ("guards", "Python guards"),
              ("appcontainer", "Windows AppContainer"), ("full", "Full sandbox, as shipped")]
    fig = _panel()
    ax = fig.add_axes([0.33, 0.06, 0.5, 0.74])
    total = len(attacks)
    ax.set_xlim(0, total)
    ax.set_ylim(len(layers) - 0.5, -0.5)
    thick = mf._thickness(ax, 11, "y")
    gap = mf._thickness(ax, 2, "x")
    for i, (key, _) in enumerate(layers):
        blocked = sum(a["layers"][key]["outcome"] == "blocked" for a in attacks)
        works = total - blocked
        if blocked:
            mf._hbar(ax, i, 0, blocked - (gap if works else 0), thick, mf.GOOD, round_end=not works)
        if works:
            mf._hbar(ax, i, blocked, works, thick, mf.CRITICAL, round_end=True)
        ax.text(total * 1.03, i, f"{blocked} of {total} blocked", va="center", fontsize=TEXT,
                fontweight="bold" if key == "full" else "normal", color=mf.INK)
    ax.set_yticks(range(len(layers)), [label for _, label in layers], color=mf.INK)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    for i, (color, label) in enumerate([(mf.GOOD, "✓ Blocked"), (mf.CRITICAL, "✗ The attack works")]):
        x = 0.03 + i * 0.22
        fig.patches.append(Rectangle((x, 0.875), 0.018, 0.07, facecolor=color, linewidth=0,
                                     transform=fig.transFigure, figure=fig))
        fig.text(x + 0.03, 0.91, label, va="center", fontsize=TEXT, color=mf.INK)
    _save(fig, "security.png")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    time_panel()
    accuracy_panel()
    cost_panel()
    security_panel()
    print(f"wrote 4 panels to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
