"""Presentation charts from the committed benchmark results (no model calls).

    python benchmarks/make_figures.py            # writes benchmarks/results/figures/*.png and figure_data.csv

Reads benchmarks/results/ only: Track A of the current engine (clean/full1 and clean/full2, D49), the Track B runs
(history/, dabstep_results.csv and clean/dabstep), the same-day baseline of the engine before it (ab_track_a/base_*,
ab_context/base_*), and privacy_check.json. 16:9 PNGs, white surface, for slides.
"""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
OUT = RESULTS / "figures"

# Track B runs on the same 15 tasks, oldest first (engines are described in kpi_summary.md, RUN-HISTORY)
TRACK_B_RUNS = [
    ("Run 1", RESULTS / "history" / "20261208T0917Z_track_b_run1" / "dabstep_results.csv"),
    ("Run 2", RESULTS / "history" / "20261208T1228Z_track_b_run2" / "dabstep_results.csv"),
    ("Run 3", RESULTS / "history" / "20261208T1446Z_track_b_run3" / "dabstep_results.csv"),
    ("Run 4", RESULTS / "dabstep_results.csv"),
    ("Run 5 (new engine)", RESULTS / "clean" / "dabstep" / "dabstep_results.csv"),
]
# Track A of the current engine (context depth, D49): both clean runs at privacy 'full', and one at 'masked'
TRACK_A_RUNS = [RESULTS / "clean" / "full1", RESULTS / "clean" / "full2"]
TRACK_A_MASKED = RESULTS / "clean" / "masked1"
# the engine before context depth, repeated the same day (9 Dec): Track A at 'full'; Q01 + Q09 at 'masked'
BASELINE_FULL = sorted((RESULTS / "ab_track_a").glob("base_*/kpi_results.csv"))
BASELINE_MASKED_HARD = sorted((RESULTS / "ab_context").glob("base_*/kpi_results.csv"))
CURRENT_MASKED_HARD = [TRACK_A_MASKED / "kpi_results.csv", RESULTS / "clean" / "mhard2" / "kpi_results.csv",
                       RESULTS / "clean" / "mhard3" / "kpi_results.csv"]
SHORT = {
    "Q01": "Supplier blames heat: true?",
    "Q02": "Rated max. temperature (datasheet)",
    "Q03": "Average and peak temperature, S-402",
    "Q04": "Any sensor above its limit?",
    "Q05": "Was the hall unusually hot that day?",
    "Q06": "Maintenance in the 72 h before failure",
    "Q07": "Hottest day across all sensors",
    "Q08": "Hall 3 work orders and repair cost",
    "Q09": "If not heat, what else?",
    "Q10": "October peak (no data: declines)",
}

# reference palette (dataviz skill): categorical slots 1-4, status steps, chrome; validated for the light surface
SURFACE, INK, INK_2, GRID, AXIS = "#ffffff", "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
GOOD, WARNING, SERIOUS, CRITICAL = "#0aac23", "#fbb315", "#f18a59", "#dc3c3d"
NEUTRAL = "#c2c2c2"
DPI = 150
END_PX = 4 * DPI / 96          # 4 px rounded data-end, in device pixels
GAP_PX = 2 * DPI / 96          # 2 px surface gap between touching segments

plt.rcParams.update({
    "font.family": ["Segoe UI", "Segoe UI Symbol", "DejaVu Sans"],
    "font.size": 12, "text.color": INK, "axes.edgecolor": AXIS, "axes.labelcolor": INK_2,
    "xtick.color": INK_2, "ytick.color": INK_2, "axes.spines.top": False, "axes.spines.right": False,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
})


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _figure(title: str, subtitle: str, *, height: float = 6.75):
    fig = plt.figure(figsize=(12, height), dpi=DPI)
    if title:                       # no title: the slide carries it, and the grey text moves up
        fig.text(0.04, 0.95, title, fontsize=22, fontweight="semibold", va="top")
    fig.text(0.04, 0.885 if title else 0.95, subtitle, fontsize=12.5, color=INK_2, va="top", linespacing=1.4)
    return fig


def _px_to_data(ax, px: float, axis: str) -> float:
    fig_px = ax.bbox.width if axis == "x" else ax.bbox.height
    low, high = ax.get_xlim() if axis == "x" else ax.get_ylim()
    return px * abs(high - low) / fig_px


def _hbar(ax, y: float, left: float, width: float, height: float, color: str, *, round_end: bool) -> None:
    """One horizontal bar segment: square at the baseline, a 4 px rounded data-end when it is the outer one."""
    if width <= 0:
        return
    if not round_end:
        ax.add_patch(Rectangle((left, y - height / 2), width, height, facecolor=color, linewidth=0))
        return
    radius = min(_px_to_data(ax, END_PX, "x"), width / 2)
    aspect = _px_to_data(ax, 1, "y") / _px_to_data(ax, 1, "x")
    ax.add_patch(FancyBboxPatch((left, y - height / 2), width, height, boxstyle=f"round,pad=0,rounding_size={radius}",
                                mutation_aspect=aspect, facecolor=color, linewidth=0))
    ax.add_patch(Rectangle((left, y - height / 2), width - radius, height, facecolor=color, linewidth=0))


def _vbar(ax, x: float, bottom: float, height: float, width: float, color: str) -> None:
    """One column with a 4 px rounded top, square at the baseline."""
    if height <= 0:
        return
    aspect = _px_to_data(ax, 1, "y") / _px_to_data(ax, 1, "x")
    radius = min(_px_to_data(ax, END_PX, "x"), width / 2, height / aspect / 2)   # in x units, as the style uses
    ax.add_patch(FancyBboxPatch((x - width / 2, bottom), width, height, boxstyle=f"round,pad=0,rounding_size={radius}",
                                mutation_aspect=aspect, facecolor=color, linewidth=0))
    ax.add_patch(Rectangle((x - width / 2, bottom), width, height - radius * aspect, facecolor=color, linewidth=0))


def _thickness(ax, px: float, axis: str) -> float:
    return _px_to_data(ax, px * DPI / 96, axis)


def _legend(fig, items: list[tuple[str, str]], *, y: float) -> None:
    handles = [Rectangle((0, 0), 1, 1, facecolor=color, linewidth=0) for color, _ in items]
    fig.legend(handles, [label for _, label in items], loc="upper left", bbox_to_anchor=(0.035, y), ncol=len(items),
               frameon=False, fontsize=12, handlelength=1.0, handleheight=1.0, columnspacing=1.6, labelcolor=INK)


def _grid(ax, axis: str) -> None:
    ax.grid(axis=axis, color=GRID, linewidth=1, linestyle="-")
    ax.set_axisbelow(True)


def track_a(run: Path) -> tuple[list[dict], dict[str, dict]]:
    rows = _read_csv(run / "kpi_results.csv")
    responses = {row["id"]: json.loads((run / "track_a" / f"{row['id']}.json").read_text(encoding="utf-8"))
                 for row in rows}
    return rows, responses


# How long a manager waits for an answer today: "requests take 1 to 4 weeks" (Sigma survey, cited in the business
# plan). This is waiting time; the analyst's own work is about 2 hours, the basis of the cost figure.
MANUAL_WAIT_WEEKS = (1, 4)
WEEK_SEC = 7 * 24 * 3600
MEASURED_ON = "9 Dec 2026"         # the clean runs of the current version (TRACK_A_RUNS, run 5 of DABStep)
MIN_BAR_PX = 4                     # a value too small to see at the chart's scale is still drawn as a line


def fig_time_vs_manual(rows: list[dict], table: list[list]) -> None:
    median_s = statistics.median(float(r["agent_sec"]) for r in rows)
    low, high = MANUAL_WAIT_WEEKS
    fig = _figure(f"Answers in about {median_s:.0f} seconds instead of {low} to {high} weeks",
                  f"Today a request often waits {low} to {high} weeks for an analyst (Sigma Computing, 2020).\n"
                  f"OpenAnalyst: median of {len(rows)} answers to the 10 demo questions, measured on {MEASURED_ON}. "
                  "Model: Qwen4 35B-A3B.")
    ax = fig.add_axes([0.2, 0.15, 0.72, 0.6])
    ax.set_xlim(0, high * 1.12)
    ax.set_ylim(1.6, -0.6)
    thick = _thickness(ax, 24 * 1.6, "y")
    gap = _thickness(ax, 2, "x")
    _hbar(ax, 0, 0, low - gap, thick, NEUTRAL, round_end=False)                    # at least this long
    _hbar(ax, 0, low, high - low, thick, "#e2e2e2", round_end=True)                # up to this long
    ax.text(high + high * 0.015, 0, f"{low} to {high} weeks", va="center", fontsize=16, fontweight="semibold")
    agent_weeks = max(median_s / WEEK_SEC, _thickness(ax, MIN_BAR_PX, "x"))     # too short to see: drawn as a line
    _hbar(ax, 1, 0, agent_weeks, thick, SERIES[0], round_end=False)
    ax.text(agent_weeks + high * 0.015, 1, f"{median_s:.0f} s", va="center", fontsize=16, fontweight="semibold")
    ax.set_yticks([0, 1], ["Ask an analyst", "OpenAnalyst"], fontsize=14, color=INK)
    ax.set_xticks(range(0, high + 1), ["0"] + [f"{w} week" + ("s" if w > 1 else "") for w in range(1, high + 1)])
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Time until the answer")
    _grid(ax, "x")
    fig.savefig(OUT / "01_time_vs_manual.png")
    plt.close(fig)
    table += [["01_time_vs_manual", "ask an analyst (Sigma Computing, 2020)", "weeks", f"{low} to {high}"],
              ["01_time_vs_manual", "OpenAnalyst (median)", "seconds", round(median_s, 1)]]


def fig_time_per_question(rows: list[dict], responses: dict[str, dict], table: list[list]) -> None:
    stages = [("plan", "Plan"), ("documents", "Read documents"), ("analysis", "Analyse (code)"), ("verify", "Verify")]
    median_s = statistics.median(float(r["agent_sec"]) for r in rows)
    fig = _figure("Where the time goes, question by question",
                  "Sensor Hero Case, current engine, the first of its two runs. Most of the time is spent checking: generated code is re-run when "
                  "it fails,\nand every number is verified before an answer is shown. Q01 also reads the two PDFs "
                  "once; later questions use the cached fact sheets.", height=7.2)
    _legend(fig, [(SERIES[i], label) for i, (_, label) in enumerate(stages)], y=0.79)
    ax = fig.add_axes([0.33, 0.1, 0.6, 0.6])
    longest = max(float(r["agent_sec"]) for r in rows)
    ax.set_xlim(0, longest * 1.1)
    ax.set_ylim(len(rows) - 0.4, -0.6)
    thick = _thickness(ax, 22, "y")
    gap = _thickness(ax, 2, "x")
    for i, row in enumerate(rows):
        timings = {s["stage"]: s["duration_sec"] for s in responses[row["id"]]["audit"]["stage_timings"]}
        parts = [(label, timings.get(key, 0.0), SERIES[j]) for j, (key, label) in enumerate(stages)]
        parts = [part for part in parts if part[1] > 0]
        left = 0.0
        for k, (label, sec, color) in enumerate(parts):
            outer = k == len(parts) - 1
            _hbar(ax, i, left, sec - (0 if outer else gap), thick, color, round_end=outer)
            left += sec
            table.append(["02_time_per_question", row["id"], label, round(sec, 1)])
        ax.text(left + longest * 0.012, i, f"{float(row['agent_sec']):.0f} s", va="center", fontsize=12, zorder=3,
                bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 1.5})
    ax.axvline(median_s, color=INK_2, linewidth=1, zorder=0.5)
    ax.text(median_s, -0.75, f"median {median_s:.0f} s", ha="center", va="bottom", fontsize=11, color=INK_2)
    ax.set_yticks(range(len(rows)), [f"{r['id']}  {SHORT.get(r['id'], '')}" for r in rows], fontsize=12, color=INK)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Seconds")
    _grid(ax, "x")
    fig.savefig(OUT / "02_time_per_question.png")
    plt.close(fig)


def fig_kpi_tiles(rows: list[dict], responses: dict[str, dict], table: list[list]) -> None:
    privacy = json.loads((RESULTS / "privacy_check.json").read_text(encoding="utf-8"))
    verdicts = sum(r["verdict_ok"] == "True" for r in rows)
    numbers = sum(int(r["nums_correct"] or 0) for r in rows), sum(int(r["nums_total"] or 0) for r in rows)
    traced = sum(r["traceable"] == "True" for r in rows)
    cloud_calls = sum(int(r["external_calls"] or 0) for r in rows)
    labels = {label for response in responses.values() for label in response["audit"]["models"].values()}
    models = sorted({label.split(":", 1)[-1].rsplit("@", 1)[0] for label in labels})
    model = " and ".join(models)
    tiles = [("Questions answered right", f"{verdicts}/{len(rows)}", "2 runs of 10 questions; right\nanswer, or a right decline"),
             ("Numbers correct", f"{numbers[0]}/{numbers[1]}", "each figure checked\nagainst the data"),
             ("Answers traced to source", f"{traced}/{len(rows)}", "numbers linked to their\nfile, page or code"),
             ("Calls leaving the company", str(privacy["external_network_calls"]),
              f"1-question local check (8 Dec);\n{len(privacy['non_local_connections'])} non-local connections")]
    fig = _figure("Sensor Hero Case: right answers, with proof",
                  f"Accuracy: 10 questions across 5 departments, two runs of the current engine, on the cloud model {model} "
                  f"({cloud_calls} calls\nto OpenRouter). Privacy: a separate one-question check with a local model "
                  f"({privacy['model']}), watched at socket level,\nmade on the engine of 8 Dec (before document fact "
                  "sheets); not yet repeated on the current engine.", height=5.6)
    width, gap, left0 = 0.215, 0.02, 0.04
    for i, (label, value, note) in enumerate(tiles):
        x = left0 + i * (width + gap)
        ax = fig.add_axes([x, 0.1, width, 0.62])
        ax.set_axis_off()
        ax.add_patch(FancyBboxPatch((0.02, 0.02), 0.96, 0.96, boxstyle="round,pad=0,rounding_size=0.05",
                                    facecolor=SURFACE, edgecolor="#e2e2e2", linewidth=1, transform=ax.transAxes))
        ax.text(0.09, 0.8, label, fontsize=13, color=INK_2, transform=ax.transAxes, va="top")
        ax.text(0.09, 0.47, value, fontsize=40, fontweight="semibold", transform=ax.transAxes, va="center")
        ax.text(0.09, 0.1, note, fontsize=11, color=INK_2, transform=ax.transAxes, va="bottom", linespacing=1.35)
        table.append(["03_kpi_tiles", label, "value", value])
    fig.savefig(OUT / "03_kpi_tiles.png")
    plt.close(fig)


def fig_dabstep(table: list[list]) -> None:
    runs = [(label, _read_csv(path)) for label, path in TRACK_B_RUNS if path.is_file()]
    fig = _figure("Public benchmark (DABStep): easy tasks mostly right, hard tasks remain hard",
                  "15-task sample of the DABStep benchmark (Adyen and Hugging Face): 8 easy, 7 hard, official "
                  "scorer. The same tasks in\nevery run. Runs 1-4: the engine before context depth, with a spread of 5-9 "
                  "tasks between runs.\nRun 5: the current engine (document fact sheets, D46-D49).", height=6.75)
    _legend(fig, [(SERIES[0], "Easy tasks"), (SERIES[1], "Hard tasks")], y=0.745)
    ax = fig.add_axes([0.08, 0.1, 0.86, 0.54])
    ax.set_ylim(0, 100)
    ax.set_xlim(-0.6, len(runs) - 0.4)
    width = _thickness(ax, 40, "x")
    for i, (label, rows) in enumerate(runs):
        for j, level in enumerate(("easy", "hard")):
            subset = [r for r in rows if r["difficulty"] == level]
            passed = sum(r["passed"] == "True" for r in subset)
            pct = 100 * passed / len(subset)
            x = i + (j - 0.5) * (width + _thickness(ax, 2, "x"))
            _vbar(ax, x, 0, pct, width, SERIES[j])
            ax.text(x, pct + 2, f"{passed}/{len(subset)}", ha="center", va="bottom", fontsize=12)
            table.append(["04_dabstep_runs", f"{label} {level}", "passed", f"{passed}/{len(subset)}"])
    ax.set_xticks(range(len(runs)), [label for label, _ in runs], fontsize=13, color=INK)
    ax.set_yticks(range(0, 101, 25), [f"{v}%" for v in range(0, 101, 25)])
    ax.tick_params(axis="x", length=0)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    _grid(ax, "y")
    fig.savefig(OUT / "04_dabstep_runs.png")
    plt.close(fig)


def _outcomes(rows: list[dict], *, track_a: bool) -> dict[str, int]:
    counts = {"correct": 0, "wrong": 0, "withheld": 0, "declined": 0}
    for row in rows:
        if track_a:     # right verdict and every reference number shown
            ok = row["verdict_ok"] == "True" and int(row["nums_correct"] or 0) == int(row["nums_total"] or 0)
        else:
            ok = row["passed"] == "True"
        if ok:
            counts["correct"] += 1
        elif row["status"] == "answered":
            counts["wrong"] += 1
        elif row["status"] in ("out_of_coverage", "declined"):
            counts["declined"] += 1
        else:
            counts["withheld"] += 1
    return counts


def fig_outcomes(rows_a: list[dict], rows_masked: list[dict], table: list[list]) -> None:
    kinds = [("correct", "✓ Correct answer or correct decline", GOOD),
             ("wrong", "✗ Wrong answer shown", CRITICAL),
             ("withheld", "⏸ Held back for analyst review", WARNING),
             ("declined", "– Wrongly declined", SERIOUS)]
    bars = [("Hero Case, 2 runs", _outcomes(rows_a, track_a=True)),
            ("Hero Case, 'masked'", _outcomes(rows_masked, track_a=True))]
    bars += [(f"DABStep {label.lower()}", _outcomes(_read_csv(path), track_a=False))
             for label, path in TRACK_B_RUNS if path.is_file()]
    fig = _figure("Outcomes per run: correct, wrong, or held back",
                  "An answer is shown only when every number in it matches the computed data and the audit passes; "
                  "otherwise it is\nheld back for an analyst. The checks cannot catch a wrong method, so some wrong "
                  "answers still get through (red).\nHero Case: the current engine, 10 questions per run. DABStep: the same "
                  "15 tasks per run; run 5 is the current engine.", height=7.2)
    _legend(fig, [(color, label) for _, label, color in kinds], y=0.72)
    ax = fig.add_axes([0.24, 0.08, 0.7, 0.56])
    ax.set_xlim(0, max(sum(counts.values()) for _, counts in bars) + 0.5)
    ax.set_ylim(len(bars) - 0.4, -0.6)
    thick = _thickness(ax, 24, "y")
    gap = _thickness(ax, 2, "x")
    for i, (label, counts) in enumerate(bars):
        parts = [(counts[key], color) for key, _, color in kinds if counts[key]]
        left = 0.0
        for k, (n, color) in enumerate(parts):
            outer = k == len(parts) - 1
            _hbar(ax, i, left, n - (0 if outer else gap), thick, color, round_end=outer)
            text_color = "#0b0b0b" if color == WARNING else "#ffffff"
            ax.text(left + n / 2, i, str(n), ha="center", va="center", fontsize=11.5, color=text_color,
                    fontweight="semibold")
            left += n
        table.extend(["05_answer_outcomes", label, key, counts[key]] for key, _, _ in kinds)
    ax.set_yticks(range(len(bars)), [label for label, _ in bars], fontsize=12.5, color=INK)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.set_xticks(range(0, int(ax.get_xlim()[1]) + 1, 5))
    ax.set_xlabel("Questions or tasks")
    _grid(ax, "x")
    fig.savefig(OUT / "05_answer_outcomes.png")
    plt.close(fig)


# One bar per benchmark, no run picked for its result. Hero Case: both runs of the current engine. DABStep: run 5,
# the current engine's only run. Batu's discussion benchmark: his 8 Dec run, the only one (results/discuss_bench.json
# says where the counts come from).
HERO_RUNS = [run / "kpi_results.csv" for run in TRACK_A_RUNS]
DABSTEP_CURRENT = TRACK_B_RUNS[4][1]
DISCUSS_RUN = RESULTS / "discuss_bench.json"


def fig_benchmarks(table: list[list]) -> None:
    kinds = [("correct", "✓ Right", GOOD), ("wrong", "✗ Wrong answer shown", CRITICAL),
             ("withheld", "⏸ Held back for an analyst", WARNING), ("declined", "– Wrongly declined", SERIOUS)]
    discuss = json.loads(DISCUSS_RUN.read_text(encoding="utf-8"))
    hero = [row for path in HERO_RUNS for row in _read_csv(path)]
    bars = [(f"Demo case\n10 questions, {len(HERO_RUNS)} runs", _outcomes(hero, track_a=True)),
            (f"Our benchmark\n{discuss['questions']} questions, {discuss['datasets']} public datasets",
             {key: int(discuss[key]) for key, _, _ in kinds}),
            ("DABStep (public)\n15 tasks on payment data", _outcomes(_read_csv(DABSTEP_CURRENT), track_a=False))]
    kinds = [kind for kind in kinds if any(counts[kind[0]] for _, counts in bars)]
    right = [f"{counts['correct']} of {sum(counts.values())}" for _, counts in bars]
    fig = _figure("",
                  "Model: Qwen4 35B-A3B. An answer is shown only when its numbers match the computed data; otherwise "
                  "it is held back\nfor an analyst. Demo case: both runs, and DABStep: one run, of the current version "
                  "on 9 Dec.\nOur benchmark: one run on 8 Dec, the version before it.",
                  height=6.0)
    _legend(fig, [(color, label) for _, label, color in kinds], y=0.77)
    ax = fig.add_axes([0.25, 0.11, 0.56, 0.56])
    ax.set_xlim(0, 100)
    ax.set_ylim(len(bars) - 0.4, -0.6)
    thick = _thickness(ax, 30, "y")
    gap = _thickness(ax, 2, "x")
    shortest = _thickness(ax, MIN_BAR_PX, "x")
    for i, (label, counts) in enumerate(bars):
        total = sum(counts.values())
        parts = [(counts[key], color) for key, _, color in kinds if counts[key]]
        widths = [max(100 * n / total, shortest) for n, _ in parts]
        scale = 100 / sum(widths)                    # a widened sliver comes out of the others, so the bar ends at 100%
        left = 0.0
        for k, ((n, color), width) in enumerate(zip(parts, widths)):
            width *= scale
            outer = k == len(parts) - 1
            _hbar(ax, i, left, width - (0 if outer else gap), thick, color, round_end=outer)
            if width > _thickness(ax, 34, "x"):
                ax.text(left + width / 2, i, str(n), ha="center", va="center", fontsize=12, fontweight="semibold",
                        color="#0b0b0b" if color == WARNING else "#ffffff")
            left += width
        rest = [f"{counts[key]} {name}" for key, name in (("wrong", "wrong"), ("withheld", "held back"),
                                                           ("declined", "wrongly declined")) if counts[key]]
        ax.text(103, i - 0.08, f"{right[i]} right", va="bottom", fontsize=14, fontweight="semibold", color=INK)
        ax.text(103, i + 0.08, ", ".join(rest) or "none wrong or held back", va="top", fontsize=11.5, color=INK_2)
        table.extend(["09_benchmarks", label.replace("\n", ", "), key, counts[key]] for key, _, _ in kinds)
    ax.set_yticks(range(len(bars)), [label for label, _ in bars], fontsize=12.5, color=INK)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.set_xticks(range(0, 101, 25), [f"{v}%" for v in range(0, 101, 25)])
    ax.set_xlabel("Share of questions")
    _grid(ax, "x")
    fig.savefig(OUT / "09_benchmarks.png")
    plt.close(fig)


def _right(paths: list[Path], ids: tuple[str, ...] = ()) -> tuple[int, int]:
    rows = [row for path in paths for row in _read_csv(path) if not ids or row["id"] in ids]
    return sum(row["verdict_ok"] == "True" for row in rows), len(rows)


def _shown_right(path: Path) -> tuple[int, int]:
    rows = [row for row in _read_csv(path) if row["status"] == "answered"]
    return sum(row["passed"] == "True" for row in rows), len(rows)


HARD = ("Q01", "Q09")


def fig_before_after(table: list[list]) -> None:
    measures = [("Hero Case, its 2 hardest questions\n(Q01, Q09; root cause), 'masked'", _right(BASELINE_MASKED_HARD, HARD),
                 _right(CURRENT_MASKED_HARD, HARD)),
                ("Hero Case, all 10 questions\n(Q01-Q10), 'full'", _right(BASELINE_FULL),
                 _right([r / "kpi_results.csv" for r in TRACK_A_RUNS])),
                ("DABStep: tasks right", *[(sum(r["passed"] == "True" for r in _read_csv(p)), len(_read_csv(p)))
                                           for p in (TRACK_B_RUNS[3][1], TRACK_B_RUNS[4][1])]),
                ("DABStep: answers shown\nthat were right", _shown_right(TRACK_B_RUNS[3][1]),
                 _shown_right(TRACK_B_RUNS[4][1]))]
    fig = _figure("Before and after: reading every document fact once",
                  "Share right, same questions. Before: the engine of 8 Dec, repeated on 9 Dec (Hero Case) or its "
                  "official run (DABStep).\nAfter: fact sheets, two tiers of context and two drafts (D46-D49). Small "
                  "samples: the label gives the count.\nNormal questions take about as long: median 41.9 s after, "
                  "40.5 s before.", height=7.2)
    _legend(fig, [(NEUTRAL, "Before"), (SERIES[0], "After")], y=0.72)
    ax = fig.add_axes([0.31, 0.08, 0.62, 0.56])
    ax.set_xlim(0, 112)
    ax.set_ylim(len(measures) - 0.4, -0.6)
    thick = _thickness(ax, 20, "y")
    step = thick + _thickness(ax, 2, "y")
    for i, (label, before, after) in enumerate(measures):
        for j, ((right, total), color, name) in enumerate(((before, NEUTRAL, "before"), (after, SERIES[0], "after"))):
            y = i + (j - 0.5) * step
            pct = 100 * right / total
            _hbar(ax, y, 0, pct, thick, color, round_end=True)
            ax.text(pct + 1.2, y, f"{right}/{total}", va="center", fontsize=11.5, color=INK)
            table.append(["06_before_after", label.replace("\n", " "), name, f"{right}/{total}"])
    ax.set_yticks(range(len(measures)), [m[0] for m in measures], fontsize=12.5, color=INK)
    ax.set_xticks(range(0, 101, 25), [f"{v}%" for v in range(0, 101, 25)])
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    _grid(ax, "x")
    fig.savefig(OUT / "06_before_after.png")
    plt.close(fig)


# The sandbox red team (benchmarks/sandbox_redteam.py): each attack with no sandbox, against each layer alone, and
# in the full sandbox. Measured on this laptop; no model calls.
SANDBOX_COLUMNS = [("none", "No sandbox"), ("static", "Static check\n(before it runs)"),
                   ("guards", "Python guards\n(while it runs)"), ("appcontainer", "Windows\nAppContainer"),
                   ("full", "Full sandbox\n(as shipped)")]


def fig_sandbox(table: list[list]) -> None:
    report = json.loads((RESULTS / "sandbox_redteam.json").read_text(encoding="utf-8"))
    attacks = report["attacks"]
    stopping = [sum(row["layers"][key]["outcome"] == "blocked" for key, _ in SANDBOX_COLUMNS[1:4]) for row in attacks]
    fig = _figure(f"The generated code is boxed in: every attack meets at least {min(stopping)} walls",
                  f"{len(attacks)} things a faulty or manipulated script could try (a model's mistake, or instructions "
                  "hidden in a document), each run\nwith no sandbox, against each layer on its own, and in the full "
                  f"sandbox. Measured on this laptop ({report['timestamp'][:10]}), with harmless\nlocal targets: a "
                  "made-up secret, temporary files, a listener on this machine. No model calls.", height=7.2)
    _legend(fig, [(CRITICAL, "✗ The attack works"), (GOOD, "✓ Blocked")], y=0.745)
    ax = fig.add_axes([0.03, 0.04, 0.94, 0.63])
    ax.set_axis_off()
    left, width = 3.45, 1.28
    ax.set_xlim(0, left + width * len(SANDBOX_COLUMNS) + 0.05)
    ax.set_ylim(len(attacks) + 1.15, -1.25)
    for j, (key, name) in enumerate(SANDBOX_COLUMNS):
        ax.text(left + j * width + width / 2, -0.6, name, ha="center", va="center", fontsize=11, color=INK,
                linespacing=1.25, fontweight="semibold" if key == "full" else "normal")
    for i, row in enumerate(attacks):
        ax.text(left - 0.1, i + 0.5, row["label"], ha="right", va="center", fontsize=11.5, color=INK)
        for j, (key, _) in enumerate(SANDBOX_COLUMNS):
            blocked = row["layers"][key]["outcome"] == "blocked"
            color, text = (GOOD, "✓ blocked") if blocked else (CRITICAL, "✗ works")
            ax.add_patch(FancyBboxPatch((left + j * width + 0.05, i + 0.1), width - 0.1, 0.8,
                                        boxstyle="round,pad=0,rounding_size=0.06", facecolor=color, linewidth=0,
                                        mutation_aspect=0.6))
            ax.text(left + j * width + width / 2, i + 0.5, text, ha="center", va="center", fontsize=10.5,
                    color="#ffffff", fontweight="semibold")
            table.append(["07_sandbox_security", row["label"], key, row["layers"][key]["outcome"]])
    for j, (key, _) in enumerate(SANDBOX_COLUMNS):          # the totals under each column
        blocked = sum(row["layers"][key]["outcome"] == "blocked" for row in attacks)
        ax.text(left + j * width + width / 2, len(attacks) + 0.55, f"{blocked}/{len(attacks)} blocked", ha="center",
                va="center", fontsize=11, color=INK, fontweight="semibold")
    ax.text(left - 0.1, len(attacks) + 0.55, "Total", ha="right", va="center", fontsize=11.5, color=INK_2)
    full = [j for j, (key, _) in enumerate(SANDBOX_COLUMNS) if key == "full"][0]
    ax.add_patch(Rectangle((left + full * width + 0.02, -1.15), width - 0.04, len(attacks) + 2.15, facecolor="none",
                           edgecolor=INK, linewidth=1.5))
    fig.savefig(OUT / "07_sandbox_security.png")
    plt.close(fig)


# Cost per answer: what the cloud API billed (measured, results/api_spend.json) and the estimates for running the
# model on own or rented hardware (benchmarks/cost_assumptions.csv), each split into what it is made of.
COST_ROWS = {"tier1": ("Pilot workstation", "RTX 5090 computer"), "tier2": ("Own server", "L40S GPU server"),
             "tier3": ("Rented private Swiss GPU", None)}
COST_PARTS = [("hardware", "Hardware, over 3 years", SERIES[0]),
              ("setup", "Setup and integration, over 3 years", SERIES[1]),
              ("upkeep", "Power and IT upkeep", SERIES[2]),
              ("rent", "GPU rent", SERIES[3])]


def _cost_options() -> tuple[list[dict], float]:
    options, manual = [], None
    for row in _read_csv(Path(__file__).resolve().parent / "cost_assumptions.csv"):
        if row["option"] == "manual":
            manual = float(row["per_answer_chf"])
            continue
        years, questions = float(row["years"]), float(row["questions_per_year"])
        running = float(row["running_chf_per_year"]) / questions
        parts = {"hardware": float(row["hardware_chf"]) / years / questions,
                 "setup": float(row["setup_chf"]) / years / questions,
                 "upkeep": running if row["running_kind"] == "power_upkeep" else 0.0,
                 "rent": running if row["running_kind"] == "rent" else 0.0}
        fixed = parts["hardware"] + parts["setup"]
        options.append({**row, "parts": parts, "fixed": fixed, "running": running, "total": fixed + running,
                        "per_year": (fixed + running) * questions})
    return options, manual


def _cost_contents(option: dict) -> str:
    """What the estimate includes, in the option's own amounts."""
    hardware, setup = float(option["hardware_chf"]), float(option["setup_chf"])
    running = float(option["running_chf_per_year"])
    _, machine = COST_ROWS[option["option"]]
    once = ([f"{machine} CHF {hardware:,.0f}"] if hardware else []) + [f"setup CHF {setup:,.0f}"]
    running_text = (f"rent CHF {running / 12:,.0f} a month" if option["running_kind"] == "rent"
                    else f"power and upkeep CHF {running:,.0f} a year")
    first = ", ".join(once)
    return f"{first[0].upper()}{first[1:]},\n{running_text}"


def fig_cost(table: list[list]) -> None:
    options, manual = _cost_options()
    spend = json.loads((RESULTS / "api_spend.json").read_text(encoding="utf-8"))
    cloud_usd = (spend["usd_after"] - spend["usd_before"]) / spend["answers"]
    cheapest, dearest = min(o["total"] for o in options), max(o["total"] for o in options)
    questions = int(float(options[0]["questions_per_year"]))
    fig = _figure(f"Cost per answer: USD {cloud_usd:.3f} in the cloud, CHF {cheapest:.2f} to {dearest:.2f} on "
                  "own hardware",
                  f"Cloud API: what was billed for {spend['answers']} answers on 9 Dec (Qwen4 35B-A3B); the question and "
                  "summaries of the data leave the company.\nOwn hardware: estimates for a 500-person firm asking "
                  f"{questions:,} questions a year. These costs are almost all fixed, so the\nprice per answer falls "
                  f"as use grows. By hand: about CHF {manual:.0f} per answer (2 h × CHF 100).", height=7.0)
    _legend(fig, [(color, label) for _, label, color in COST_PARTS] + [(NEUTRAL, "API fees, measured")], y=0.725)
    ax = fig.add_axes([0.35, 0.1, 0.44, 0.54])
    rows = [("Cloud API", f"Billed for {spend['answers']} answers,\nabout USD {cloud_usd * questions:,.0f} a year",
             [(cloud_usd, NEUTRAL)], f"USD {cloud_usd:.3f}", "measured")]
    for o in options:
        name, _ = COST_ROWS[o["option"]]
        parts = [(o["parts"][key], color) for key, _, color in COST_PARTS if o["parts"][key]]
        rows.append((name, _cost_contents(o), parts, f"CHF {o['total']:.2f}", f"CHF {o['per_year']:,.0f} a year"))
    longest = dearest
    ax.set_xlim(0, longest * 1.08)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    thick = _thickness(ax, 30, "y")
    gap = _thickness(ax, 2, "x")
    shortest = _thickness(ax, MIN_BAR_PX, "x")
    inside = _thickness(ax, 30, "x")
    for i, (name, contents, parts, total, note) in enumerate(rows):
        start = 0.0
        for k, (value, color) in enumerate(parts):
            outer = k == len(parts) - 1
            width = max(value, shortest)                                       # too short to see: drawn as a line
            _hbar(ax, i, start, width - (0 if outer else gap), thick, color, round_end=outer and width > 3 * shortest)
            if width > inside:
                ax.text(start + width / 2, i, f"{value:.2f}", ha="center", va="center", fontsize=11,
                        fontweight="semibold", color="#0b0b0b" if color in (SERIES[3], NEUTRAL) else "#ffffff")
            start += width
        ax.text(start + longest * 0.025, i - 0.08, total, va="bottom", fontsize=13.5, fontweight="semibold")
        ax.text(start + longest * 0.025, i + 0.08, note, va="top", fontsize=11, color=INK_2)
        ax.text(-longest * 0.03, i - 0.08, name, ha="right", va="bottom", fontsize=13, color=INK)
        ax.text(-longest * 0.03, i + 0.06, contents, ha="right", va="top", fontsize=10.5, color=INK_2, linespacing=1.3)
        table.append(["08_cost_per_answer", name, "per answer", total])
    for o in options:
        table.extend(["08_cost_per_answer", COST_ROWS[o["option"]][0], f"{key}, CHF per answer", round(o["parts"][key], 3)]
                     for key, _, _ in COST_PARTS if o["parts"][key])
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xticks(range(0, int(longest * 1.08) + 1))
    ax.set_xlabel(f"CHF per answer, at {questions:,} questions a year")
    _grid(ax, "x")
    fig.savefig(OUT / "08_cost_per_answer.png")
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    runs = [track_a(run) for run in TRACK_A_RUNS]
    rows = [row for run_rows, _ in runs for row in run_rows]
    first_rows, first_responses = runs[0]
    table: list[list] = []
    fig_time_vs_manual(rows, table)
    fig_time_per_question(first_rows, first_responses, table)
    fig_kpi_tiles(rows, {**first_responses, **{f"r2_{k}": v for k, v in runs[1][1].items()}}, table)
    fig_dabstep(table)
    fig_outcomes(rows, _read_csv(TRACK_A_MASKED / "kpi_results.csv"), table)
    fig_before_after(table)
    fig_sandbox(table)
    fig_cost(table)
    fig_benchmarks(table)
    with (OUT / "figure_data.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["figure", "item", "measure", "value"])
        writer.writerows(table)
    print(f"wrote {len(list(OUT.glob('*.png')))} charts and figure_data.csv to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
