"""The Expected plans of the import test files: valid, and right on the real files.

Run `python evaluation/import/fetch.py` first; cases whose file is not downloaded are skipped.
The checks in cases.json were computed with plain pandas, not with timenet_import.
"""

import json
import re
from pathlib import Path

import pytest

pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")

from timenet.reader import TimeFReader  # noqa: E402
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402
from timenet_import.dry_run import dry_run  # noqa: E402
from timenet_import.schema import ImportPlan  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "import"
CASES = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))["cases"]
WITH_PLAN = [c for c in CASES if c["expected_plan"]]


def test_cases_are_well_formed():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))
    for case in CASES:
        assert re.fullmatch(r"[0-9a-f]{64}", case["sha256"]), case["id"]
        assert case["split"] in ("development", "test")
        assert case["file"].startswith(case["id"] + "/")
        assert (case["expected_plan"] is None) == (case["checks"] is None), case["id"]


@pytest.mark.parametrize("case", WITH_PLAN, ids=[c["id"] for c in WITH_PLAN])
def test_expected_plan_is_valid(case):
    ImportPlan.model_validate_json((ROOT / case["expected_plan"]).read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", WITH_PLAN, ids=[c["id"] for c in WITH_PLAN])
def test_expected_plan_on_the_real_file(case, tmp_path):
    path = ROOT / "data" / case["file"]
    if not path.exists():
        pytest.skip(f"{path} not downloaded; run evaluation/import/fetch.py {case['id']}")
    plan = ImportPlan.model_validate_json((ROOT / case["expected_plan"]).read_text(encoding="utf-8"))
    report = dry_run(plan, path)
    assert report.ok, report.summary()
    assert not report.warnings, report.summary()

    checks = case["checks"]
    recs = report.records
    assert len(recs) == checks["records"]
    assert report.rows_kept == checks["rows_kept"]
    assert str(min(r.times[0] for r in recs))[:16].replace("T", " ") == checks["first_time"]
    assert str(max(r.times[-1] for r in recs))[:16].replace("T", " ") == checks["last_time"]
    assert sum(len(r.times) for r in recs) == checks["total_times"]
    assert sum(r.n_gaps for r in recs) == checks["total_gaps"]

    version = write_dataset(to_dataset(report), tmp_path / "registry")
    with TimeFReader.open(version) as reader:
        back = reader.read()
    assert len(back.records) == checks["records"]
    assert back.metadata.dataset_id == plan.dataset.dataset_id
