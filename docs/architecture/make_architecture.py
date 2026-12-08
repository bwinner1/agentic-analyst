"""Draw the architecture diagram (docs/architecture/architecture.svg) and, with Microsoft Edge, its PNG.

    python docs/architecture/make_architecture.py          # SVG, plus PNG when Edge is installed

The picture shows the mechanism a judge or a manager asks about: which steps are a language model and which are
plain code, where every number is checked, how the bounded repair loops run, what each model call may carry, and
which part stays on the company's computer.
"""

from __future__ import annotations

import shutil
import subprocess
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
W, H = 1600, 830

INK, MUTED, LINE = "#1f2328", "#57606a", "#8c959f"
MODEL, MODEL_FILL = "#257de0", "#eaf2fd"        # a language-model step
CODE, CODE_FILL = "#3a3f47", "#f3f4f6"          # deterministic Python
LOCAL, LOCAL_FILL, LOCAL_TEXT = "#00b894", "#e9f8f3", "#00805f"
CLOUD, CLOUD_FILL, CLOUD_TEXT = "#f47230", "#fff3ec", "#b4501b"
GOOD = "#0aac23"
FONT = "Segoe UI, Helvetica Neue, Arial, sans-serif"

parts: list[str] = []


def text(x, y, value, size=14, weight="normal", fill=INK, anchor="start", italic=False):
    style = ' font-style="italic"' if italic else ""
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
                 f'text-anchor="{anchor}"{style}>{escape(value)}</text>')


def rect(x, y, w, h, fill, stroke, rx=10, width=1.5, dash=None):
    dashed = f' stroke-dasharray="{dash}"' if dash else ""
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" '
                 f'stroke-width="{width}"{dashed}/>')


def path(d, stroke=MUTED, width=1.8, dash=None, arrow=True, marker="arrow"):
    dashed = f' stroke-dasharray="{dash}"' if dash else ""
    end = f' marker-end="url(#{marker})"' if arrow else ""
    parts.append(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{width}"{dashed}{end}/>')


def pill(x, y, label, color):
    w = 9 + 7.1 * len(label)
    rect(x, y, w, 22, color, color, rx=11, width=0)
    text(x + w / 2, y + 15.5, label, size=12, weight="600", fill="#ffffff", anchor="middle")


# --- frame ------------------------------------------------------------------------------------------------------
text(30, 44, "How the Agentic Analyst answers a question", size=26, weight="700")
text(30, 72, "Language models plan, read and write code. Plain Python runs that code offline, checks every number, "
     "keeps the clock and caps the retries.", size=15, fill=MUTED)

# what stays on the company's computer: everything but the cloud API
parts.append(f'<path d="M15,92 H1585 V605 H832 V720 H15 Z" fill="{LOCAL}" fill-opacity="0.045" stroke="{LOCAL}" '
             f'stroke-width="2" stroke-dasharray="9 6"/>')
text(30, 114, "ON YOUR COMPUTER", size=13, weight="700", fill=LOCAL_TEXT)

# control plane bar
rect(280, 106, 1060, 36, CODE, CODE, rx=8, width=0)
text(810, 129, "CONTROL PLANE  ·  a Python state machine, not a model  ·  times every step  ·  caps the repairs  ·  "
     "logs every run", size=13.5, weight="600", fill="#ffffff", anchor="middle")

# --- the six steps ----------------------------------------------------------------------------------------------
BOX_Y, BOX_H, BOX_W = 250, 150, 160
STEPS = [
    ("1  Plan", "Agent 1 · Planner", ["Which files, which", "steps? At most one", "question back."], "model · low effort", "model"),
    ("2  Read documents", "Agent 2 · Reader", ["Facts with a quote", "and a page number,", "PDFs in parallel."], "model · low · vision", "model"),
    ("3  Write the code", "Agent 3 · Analyst", ["Python and DuckDB", "for this question;", "repairs its errors."], "model · low → high", "model"),
    ("4  Run it offline", "Sandbox", ["Windows AppContainer:", "no network, data", "read-only."], "Python code", "code"),
    ("5  Audit and write", "Agent 4 · Verifier", ["5 checks: entity,", "units, dates, lost", "rows, verdict logic."], "model · high effort", "model"),
    ("6  Check Gate", "code, not a model", ["Every number shown =", "a computed value or", "a quoted PDF page."], "Python code", "code"),
]
xs = [280 + i * 180 for i in range(len(STEPS))]
for x, (title, who, lines, tag, kind) in zip(xs, STEPS):
    color, fill = (MODEL, MODEL_FILL) if kind == "model" else (CODE, CODE_FILL)
    rect(x, BOX_Y, BOX_W, BOX_H, fill, color, width=2)
    text(x + 12, BOX_Y + 26, title, size=15.5, weight="700")
    text(x + 12, BOX_Y + 45, who, size=12.5, weight="600", fill=color if kind == "model" else MUTED)
    for n, line in enumerate(lines):
        text(x + 12, BOX_Y + 68 + n * 17, line, size=13)
    pill(x + 10, BOX_Y + BOX_H - 30, tag, color)
for a, b in zip(xs, xs[1:]):
    path(f"M{a + BOX_W},{BOX_Y + 75} H{b - 3}")

# bounded loops back (above the boxes)
def loop(x_from, x_to, y, label, label_x):
    path(f"M{x_from},{BOX_Y} V{y} H{x_to} V{BOX_Y - 3}", stroke=MUTED, width=1.6, dash="5 4")
    text(label_x, y - 7, label, size=12.5, weight="600", fill=MUTED, anchor="middle")

loop(xs[3] + 50, xs[2] + 110, 222, "error → repair (≤ 3)", (xs[3] + 50 + xs[2] + 110) / 2)
loop(xs[4] + 45, xs[2] + 55, 186, "audit fails → fix the code (≤ 2, shared)", (xs[4] + 45 + xs[2] + 55) / 2)
loop(xs[5] + 60, xs[4] + 110, 222, "a number fails → rewrite (same ≤ 2)", (xs[5] + 60 + xs[4] + 110) / 2)

# --- left: the question and the sources -------------------------------------------------------------------------
rect(30, 250, 222, 92, "#ffffff", LINE, rx=14)
text(44, 273, "A manager asks", size=13, weight="700", fill=MUTED)
for n, line in enumerate(["“Supplier says the sensor", "broke because it was too", "hot. True?”"]):
    text(44, 293 + n * 17, line, size=13.5, italic=True)
path(f"M252,{BOX_Y + 45} H{xs[0] - 3}")

text(30, 372, "Your files, 5 departments", size=13, weight="700", fill=MUTED)
for n, (dept, what) in enumerate([("Quality", "claim letter · PDF"), ("Production", "sensor logs · TXT"),
                                  ("Facilities", "hall climate · CSV"), ("Maintenance", "work orders · XLSX"),
                                  ("Procurement", "datasheet · PDF")]):
    y = 382 + n * 36
    rect(30, y, 222, 29, "#ffffff", LINE, rx=6, width=1.2)
    text(42, y + 19.5, dept, size=13, weight="600")
    text(240, y + 19.5, what, size=12.5, fill=MUTED, anchor="end")
text(30, 582, "Agent 0 · TimeNet import cleans", size=12.5, fill=MUTED)
text(30, 599, "the tables once, when they arrive", size=12.5, fill=MUTED)

# local reads: the files feed the planner (a catalog), the reader (pages) and the sandbox (copies), all on this computer
LANE_Y = 440
path(f"M252,{LANE_Y} H{xs[3] + 120}", stroke=LOCAL, width=2.2, arrow=False)
for x, label in ((xs[0] + 120, "catalog"), (xs[1] + 120, "pages"), (xs[3] + 120, "read-only copy")):
    path(f"M{x},{LANE_Y} V{BOX_Y + BOX_H + 3}", stroke=LOCAL, width=2.2, marker="arrow_local")
    text(x + 7, LANE_Y - 10, label, size=12, weight="600", fill=LOCAL_TEXT)
text(xs[2] + 60, LANE_Y - 10, "read on this computer", size=12, weight="600", fill=LOCAL_TEXT)

# model calls: what each may carry, gathered into one switch that picks a local server or the cloud
BUS_Y = 520
sent = [(xs[0], "names, columns,", "value shapes"), (xs[1], "document", "pages"),
        (xs[2], "file list, facts,", "the error"), (xs[4], "code and", "computed results")]
for x, first, second in sent:
    path(f"M{x + 40},{BOX_Y + BOX_H} V{BUS_Y}", stroke=MODEL, width=1.8, dash="6 4", arrow=False)
    text(x + 47, 474, first, size=12, fill=MODEL)
    text(x + 47, 489, second, size=12, fill=MODEL)
path(f"M{xs[0] + 40},{BUS_Y} H{xs[4] + 40}", stroke=MODEL, width=1.8, dash="6 4", arrow=False)
text(xs[4] + 52, BUS_Y + 4, "the privacy level (full · masked · schema)", size=12, weight="600", fill=MODEL)
text(xs[4] + 52, BUS_Y + 20, "sets what each model call may carry", size=12, fill=MODEL)

SW_X, SW_Y, SW_W, SW_H = 560, 546, 230, 34
path(f"M{SW_X + SW_W / 2},{BUS_Y} V{SW_Y - 3}", stroke=MODEL, width=1.8, dash="6 4", marker="arrow_model")
rect(SW_X, SW_Y, SW_W, SW_H, "#ffffff", MODEL, rx=17, width=2)
text(SW_X + SW_W / 2, SW_Y + 22, "one switch: local or cloud", size=13.5, weight="700", fill=MODEL, anchor="middle")
path(f"M{SW_X + SW_W / 2},{SW_Y + SW_H} V{617}", stroke=MODEL, width=1.8, dash="6 4", marker="arrow_model")
path(f"M{SW_X + SW_W},{SW_Y + SW_H / 2} H{1010} V{627}", stroke=CLOUD, width=1.8, dash="6 4", marker="arrow_cloud")

rect(280, 620, 520, 82, LOCAL_FILL, LOCAL, width=2)
text(296, 646, "Local model server  ·  vLLM, Ollama or LM Studio", size=15, weight="700")
text(296, 668, "Qwen4-35B-A3B on the company's own GPU.", size=13)
text(296, 688, "Nothing leaves the building: 0 external calls.", size=13, weight="600", fill=LOCAL_TEXT)

rect(852, 630, 488, 72, CLOUD_FILL, CLOUD, width=2, dash="7 5")
text(868, 656, "Cloud API  ·  OpenRouter, during development", size=15, weight="700")
text(868, 678, "Same model and calls; each request is counted on the answer.", size=13)

# --- right: the answer --------------------------------------------------------------------------------------------
AX, AW = 1365, 205
path(f"M{xs[5] + BOX_W},{BOX_Y + 75} H{AX - 3}")
rect(AX, 250, AW, 318, "#ffffff", LINE, rx=12, width=1.5)
parts.append(f'<path d="M{AX},{262} a12,12 0 0 1 12,-12 H{AX + AW - 12} a12,12 0 0 1 12,12 V{290} H{AX} Z" '
             f'fill="{GOOD}"/>')
text(AX + 14, 276, "✓ NO · claim rejected", size=14.5, weight="700", fill="#ffffff")
text(AX + 14, 312, "Peak 71.4 °C: 13.6 °C below", size=13.5, weight="600")
text(AX + 14, 330, "the 85 °C limit. 0 of 1,273", size=13.5, weight="600")
text(AX + 14, 348, "readings above it.", size=13.5, weight="600")
text(AX + 14, 372, "Next: dispute the denial,", size=13)
text(AX + 14, 389, "re-check the press mounting.", size=13)
parts.append(f'<line x1="{AX + 14}" y1="402" x2="{AX + AW - 14}" y2="402" stroke="{LINE}" stroke-width="1"/>')
for n, line in enumerate(["Proof for every number:", "its code line or PDF page", "Chart · evidence pack (PDF)",
                          "Seconds per step", "Privacy badge: cloud calls"]):
    text(AX + 14, 423 + n * 19, line, size=13)
text(AX + 14, 525, "Or it declines honestly:", size=12.5, weight="600", fill=MUTED)
text(AX + 14, 542, "no data for that period, or", size=12.5, fill=MUTED)
text(AX + 14, 558, "needs an analyst's review", size=12.5, fill=MUTED)

# --- legend -------------------------------------------------------------------------------------------------------
LY = 760
pill(30, LY - 16, "model", MODEL)
text(98, LY, "a language-model step with its own role, prompt and effort", size=13, fill=MUTED)
pill(560, LY - 16, "Python code", CODE)
text(668, LY, "deterministic code: same input, same result", size=13, fill=MUTED)
parts.append(f'<rect x="1040" y="{LY - 15}" width="34" height="20" rx="4" fill="{LOCAL}" fill-opacity="0.08" '
             f'stroke="{LOCAL}" stroke-width="2" stroke-dasharray="6 4"/>')
text(1084, LY, "stays on your computer", size=13, fill=MUTED)
text(30, 800, "Every number the manager sees passed the Check Gate; a run that cannot prove its numbers says so instead "
     "of guessing.", size=13, weight="600", fill=INK)

defs = f"""<defs>
  <marker id="arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MUTED}"/></marker>
  <marker id="arrow_local" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{LOCAL}"/></marker>
  <marker id="arrow_cloud" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{CLOUD}"/></marker>
  <marker id="arrow_model" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MODEL}"/></marker>
</defs>"""
label = ("Architecture: a Python control plane runs six steps. Four are language-model agents (plan, read documents, "
         "write code, audit and write); running the code offline in a Windows AppContainer and the Check Gate that "
         "verifies every number are plain code. Bounded loops repair code at most 3 times and fix or rewrite after the checks at most twice. "
         "One switch sends every model call to a local server (nothing leaves) or, in development, a cloud API.")
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
       f'aria-label="{escape(label)}" font-family="{FONT}">\n<title>{escape(label)}</title>\n{defs}\n'
       f'<rect width="{W}" height="{H}" fill="#ffffff"/>\n' + "\n".join(parts) + "\n</svg>\n")


def edge() -> str | None:
    for candidate in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                      r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def main() -> None:
    out = HERE / "architecture.svg"
    out.write_text(svg, encoding="utf-8")
    print(f"wrote {out}")
    browser = edge()
    if browser is None:
        print("Edge not found: open the SVG in a browser and export it, or use the SVG directly")
        return
    png = HERE / "architecture.png"
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                    "--force-device-scale-factor=2", f"--screenshot={png}", out.as_uri()],
                   check=True, capture_output=True, timeout=120)
    print(f"wrote {png} ({W * 2}x{H * 2})")


if __name__ == "__main__":
    main()
