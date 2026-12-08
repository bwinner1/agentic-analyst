"""Demo Replay Cache: one real, verified run, saved with its chart and evidence packs, replayed without a network.

    python -m analyst_agents.replay save analysis_runs/<run_id>      # writes demo/replay_q01/

The Discuss page offers it as "Demo replay (offline)" in the sidebar, for when the venue's Wi-Fi fails. A replay is
always labelled as one: it shows the recorded answer, the recorded step times and when the run was recorded. Only an
answered run whose every number passed the Check Gate can be saved.
"""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .orchestrator import STEP_LABELS
from .schemas import AnalystResponse

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "demo" / "replay_q01"
EVIDENCE = ("evidence_pack.pdf", "evidence_pack.html")


@dataclass(frozen=True)
class Step:
    label: str
    seconds: float
    retries: int


@dataclass(frozen=True)
class Replay:
    question: str
    response: AnalystResponse
    recorded_at: datetime
    folder: Path

    @property
    def steps(self) -> list[Step]:
        """The run's stages with the seconds they took, in order (an instant final write-up is left out)."""
        return [Step(STEP_LABELS.get(t.stage, t.stage), t.duration_sec, t.retries)
                for t in self.response.audit.stage_timings if t.stage != "finalize" or t.duration_sec >= 0.05]

    def matches(self, question: str) -> bool:
        return _normal(question) == _normal(self.question)


def _normal(text: str) -> str:
    return " ".join(text.casefold().replace("°", " ").split()).rstrip("?.! ")


def save(run_dir: Path, dest: Path = DEFAULT_DIR) -> Path:
    """Copy a finished run into `dest`: its response (with paths made relative), chart and evidence packs."""
    run_dir = Path(run_dir)
    trace = json.loads((run_dir / "trace.json").read_text(encoding="utf-8"))
    response = AnalystResponse.model_validate({"audit": trace["audit"], **trace["response"]})   # the trace keeps them apart
    audit = response.audit
    if response.status != "answered" or audit.claims_total == 0 or audit.claims_passed != audit.claims_total:
        raise ValueError("only an answered run whose every number was verified can be replayed "
                         f"(status {response.status}, {audit.claims_passed}/{audit.claims_total} verified)")
    chart = Path(response.chart_path) if response.chart_path else None
    if chart is None or not chart.is_file():
        raise ValueError("the run has no chart to replay")
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(chart, dest / "chart.png")
    for name in EVIDENCE:
        if (run_dir / name).is_file():
            shutil.copyfile(run_dir / name, dest / name)
    saved = response.model_copy(update={"chart_path": "chart.png", "run_dir": None})
    record = {"question": trace["question"], "run_id": trace["run_id"], "recorded_at": audit.timestamp_utc,
              "response": saved.model_dump(mode="json")}
    (dest / "replay.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return dest


def load(folder: Path = DEFAULT_DIR) -> Replay | None:
    """The saved replay, or None when there is none (or it is unreadable)."""
    folder = Path(folder)
    try:
        record = json.loads((folder / "replay.json").read_text(encoding="utf-8"))
        response = AnalystResponse.model_validate(record["response"])
        recorded = datetime.fromisoformat(record["recorded_at"])
    except (OSError, ValueError, KeyError):
        return None
    if recorded.tzinfo is None:
        recorded = recorded.replace(tzinfo=timezone.utc)
    # the page reads the chart from chart_path and the evidence packs from run_dir
    response = response.model_copy(update={"chart_path": str(folder / "chart.png"), "run_dir": str(folder)})
    return Replay(record["question"], response, recorded, folder)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m analyst_agents.replay", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    keep = sub.add_parser("save", help="save a verified run as the demo replay")
    keep.add_argument("run_dir", type=Path)
    keep.add_argument("--to", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args(argv)
    folder = save(args.run_dir, args.to)
    replay = load(folder)
    print(f"saved {folder}: {replay.question!r}, recorded {replay.recorded_at:%Y-%m-%d %H:%M} UTC, "
          f"{replay.response.audit.claims_passed}/{replay.response.audit.claims_total} numbers verified")


if __name__ == "__main__":
    main()
