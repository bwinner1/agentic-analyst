"""Small charts for the 'KPIs in detail' slide: one per KPI, drawn at the size they are shown (no model calls).

    python benchmarks/make_slide_panels.py       # writes benchmarks/results/figures/slide_panels/*.png

Each chart fills the lower part of one card in a 2 x 2 grid on a 16:9 slide (about 415 x 140 pt), so its text is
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
SIZE = (415 / 72, 140 / 72)                   # inches: one card's chart area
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
    """Figure 08 at card size: the API bill (measured) and each hosting estimate split into what it includes."""
    options, _ = mf._cost_options()
    spend = json.loads((mf.RESULTS / "api_spend.json").read_text(encoding="utf-8"))
    cloud = (spend["usd_after"] - spend["usd_before"]) / spend["answers"]
    questions = int(float(options[0]["questions_per_year"]))
    names = {"tier1": "Pilot workstation (RTX 5090)", "tier2": "Own server (L40S)", "tier3": "Rented Swiss GPU"}
    machines = {"tier1": "Computer", "tier2": "Server"}

    def contents(o: dict) -> tuple[str, str]:
        hardware, setup = float(o["hardware_chf"]), float(o["setup_chf"])
        running = float(o["running_chf_per_year"])
        once = ([f"{machines[o['option']]} CHF {hardware:,.0f}"] if hardware else []) + [f"setup CHF {setup:,.0f}"]
        first = " · ".join(once)
        second = (f"Rent CHF {running / 12:,.0f} a month" if o["running_kind"] == "rent"
                  else f"CHF {running:,.0f} a year to run")
        return first[0].upper() + first[1:], second

    rows = [("Cloud API", (f"Billed for {spend['answers']} answers", ""),
             [(cloud, mf.NEUTRAL)], f"USD {cloud:.3f}", f"measured, about USD {cloud * questions:,.0f} a year")]
    for o in options:
        parts = [(o["parts"][key], color) for key, _, color in mf.COST_PARTS if o["parts"][key]]
        rows.append((names[o["option"]], contents(o), parts, f"CHF {o['total']:.2f}", f"CHF {o['per_year']:,.0f} a year"))

    width_pt, height_pt = SIZE[0] * 72, SIZE[1] * 72
    fig = _panel()
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.set_xlim(0, width_pt)
    ax.set_ylim(height_pt, 0)                     # laid out in slide points, top down
    small, tiny = TEXT - 1, TEXT - 2
    label_right, bar_left, top, bottom = 150.0, 156.0, 16.0, height_pt - 13
    longest = max(o["total"] for o in options)
    scale = (width_pt - bar_left - 66) / longest  # points per CHF, leaving room for the totals
    step = (bottom - top) / len(rows)
    for tick in range(0, int(longest) + 1):       # recessive grid and the scale under it
        x = bar_left + tick * scale
        ax.plot([x, x], [top, bottom], color="#e2e2e2", linewidth=0.6, zorder=0)
        ax.text(x, bottom + 6, str(tick), ha="center", va="center", fontsize=tiny, color=mf.INK_2)
    ax.plot([bar_left, bar_left + int(longest) * scale], [bottom, bottom], color=mf.AXIS, linewidth=0.6)
    for i, (name, (line1, line2), parts, total, note) in enumerate(rows):
        y = top + (i + 0.5) * step
        ax.text(label_right, y - 1, name, ha="right", va="bottom", fontsize=small, color=mf.INK)
        ax.text(label_right, y, f"{line1}\n{line2}".strip(), ha="right", va="top", fontsize=tiny, color=mf.INK_2,
                linespacing=1.15)
        start = bar_left
        for k, (value, color) in enumerate(parts):
            outer = k == len(parts) - 1
            seg = max(value * scale, 1.5)          # too short to see: drawn as a line
            ax.add_patch(mf.FancyBboxPatch((start, y - 5), seg - (0 if outer else 1), 10,
                                           boxstyle=f"round,pad=0,rounding_size={1.5 if outer and seg > 4 else 0}",
                                           facecolor=color, linewidth=0))
            if outer and seg > 4:                  # square the end at the baseline side
                ax.add_patch(Rectangle((start, y - 5), seg - 1.5, 10, facecolor=color, linewidth=0))
            if seg >= 17:
                ax.text(start + seg / 2, y, f"{value:.2f}", ha="center", va="center", fontsize=tiny,
                        fontweight="bold", color="#0b0b0b" if color in (mf.SERIES[3], mf.NEUTRAL) else "#ffffff")
            start += seg
        ax.text(start + 4, y - 0.5, total, ha="left", va="bottom", fontsize=TEXT, fontweight="bold", color=mf.INK)
        ax.text(start + 4, y + 0.5, note, ha="left", va="top", fontsize=tiny, color=mf.INK_2)
    items = [(color, label.split(",")[0]) for _, label, color in mf.COST_PARTS] + [(mf.NEUTRAL, "API fees")]
    ax.text(4, 6.5, "CHF per answer:", ha="left", va="center", fontsize=tiny, color=mf.INK_2)
    renderer = fig.canvas.get_renderer()
    x = 62.0
    for color, label in items:                     # each item starts after the previous label's measured width
        ax.add_patch(Rectangle((x, 3), 7, 7, facecolor=color, linewidth=0))
        text = ax.text(x + 10, 6.5, label, ha="left", va="center", fontsize=tiny, color=mf.INK)
        box = text.get_window_extent(renderer)
        x = ax.transData.inverted().transform((box.x1, box.y0))[0] + 11
    _save(fig, "cost.png")


def security_panel() -> None:
    """Figure 07's matrix at card size: each attack against no sandbox, each layer alone, and the full sandbox."""
    report = json.loads((mf.RESULTS / "sandbox_redteam.json").read_text(encoding="utf-8"))
    attacks = report["attacks"]
    columns = [("none", "No\nsandbox"), ("static", "Static\ncheck"), ("guards", "Python\nguards"),
               ("appcontainer", "Windows\nAppContainer"), ("full", "Full sandbox\n(as shipped)")]
    width_pt, height_pt = SIZE[0] * 72, SIZE[1] * 72
    fig = _panel()
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.set_xlim(0, width_pt)
    ax.set_ylim(height_pt, 0)                     # laid out in slide points, top down
    label_right, head, foot = 170.0, 20.0, 12.0
    col = (width_pt - label_right - 4) / len(columns)
    row = (height_pt - head - foot) / len(attacks)
    small = TEXT - 1
    for j, (key, name) in enumerate(columns):
        ax.text(label_right + (j + 0.5) * col, head / 2, name, ha="center", va="center", fontsize=small - 0.5,
                color=mf.INK, linespacing=1.1, fontweight="bold" if key == "full" else "normal")
    for i, attack in enumerate(attacks):
        y = head + i * row
        ax.text(label_right - 4, y + row / 2, attack["label"], ha="right", va="center", fontsize=small, color=mf.INK)
        for j, (key, _) in enumerate(columns):
            blocked = attack["layers"][key]["outcome"] == "blocked"
            color, text = (mf.GOOD, "✓ blocked") if blocked else (mf.CRITICAL, "✗ works")
            ax.add_patch(mf.FancyBboxPatch((label_right + j * col + 1.5, y + 1), col - 3, row - 2,
                                           boxstyle="round,pad=0,rounding_size=1.5", facecolor=color, linewidth=0))
            ax.text(label_right + (j + 0.5) * col, y + row / 2, text, ha="center", va="center", fontsize=small - 0.5,
                    color="#ffffff", fontweight="bold")
    total_y = head + len(attacks) * row + foot / 2
    ax.text(label_right - 4, total_y, "Total", ha="right", va="center", fontsize=small, color=mf.INK_2)
    for j, (key, _) in enumerate(columns):
        blocked = sum(a["layers"][key]["outcome"] == "blocked" for a in attacks)
        ax.text(label_right + (j + 0.5) * col, total_y, f"{blocked}/{len(attacks)} blocked", ha="center",
                va="center", fontsize=small, color=mf.INK, fontweight="bold")
    full = [j for j, (key, _) in enumerate(columns) if key == "full"][0]
    ax.add_patch(Rectangle((label_right + full * col + 0.4, 0.6), col - 0.8, height_pt - 1.2, facecolor="none",
                           edgecolor=mf.INK, linewidth=0.9))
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
