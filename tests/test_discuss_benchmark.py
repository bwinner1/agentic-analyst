"""The discussion benchmark (evaluation/discuss): answer parsing, ground truth on planted data, the runner."""

import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("pandas")
pytest.importorskip("timenet")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

BENCH = Path(__file__).resolve().parents[1] / "evaluation" / "discuss"
sys.path.insert(0, str(BENCH))

import benchmark  # noqa: E402
from discuss_bench import specs  # noqa: E402
from discuss_bench.answers import final_answer, parse_date, parse_number, prompt, score  # noqa: E402
from discuss_bench.questions import Question, make_questions  # noqa: E402
from discuss_bench.systems import Oracle, data_table  # noqa: E402
from timenet_import.catalog import DatasetInfo, LoadedDataset  # noqa: E402

SPEC = specs.BenchDataset(key="shop", case="-", dataset_id="local/shop", title="Shop", step="day",
                          signals={"revenue": specs.SignalWords("revenue", additive=True)},
                          entity="branch", entity_plural="branches", record_phrase=" at the {} branch")


def _shop() -> LoadedDataset:
    """Two branches, 8 weeks from Mon 6 Jan 2025. Nord: rises by 1 a day, a spike on 2025-02-14, open daily.
    Sued: opens on 2025-01-20, closed (zero) on Sundays, otherwise 50 plus a little noise."""
    days = pd.date_range("2025-01-06", periods=56, freq="D")
    nord = pd.Series(100.0 + np.arange(56), index=days)
    nord[pd.Timestamp("2025-02-14")] = 400.0
    sued_days = days[days >= "2025-01-20"]
    rng = np.random.default_rng(1)
    sued = pd.Series(50 + rng.uniform(0, 1, len(sued_days)), index=sued_days)
    sued[sued.index.day_of_week == 6] = 0.0
    info = DatasetInfo("local/shop", "0.1.0", "Shop", "Daily revenue per branch.", "NONE", Path("."), None)
    data = LoadedDataset(info, records={"Nord": nord.to_frame("revenue"), "Sued": sued.to_frame("revenue")},
                         units={"revenue": None})
    for frame in data.records.values():
        frame.index.name = "time"
    return data


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setitem(specs.BY_KEY, "shop", SPEC)
    return _shop()


# --- reading answers --------------------------------------------------------------------------------------

def test_the_last_answer_line_is_read_without_markdown():
    assert final_answer("I think 5.\nANSWER: 4\n\n**Answer:** `12`") == "12"
    assert final_answer("no answer line here") is None


@pytest.mark.parametrize("text, value", [("1,234,567.5", 1234567.5), ("−37.63", -37.63), ("12,5", 12.5),
                                         ("1'234", 1234), ("about 40.6 %", 40.6), ("2.5e3", 2500)])
def test_numbers_in_the_forms_models_write(text, value):
    assert parse_number(text) == pytest.approx(value)


@pytest.mark.parametrize("text, granularity, value", [("2020-04-20", "day", "2020-04-20"), ("2020-04-20", "month", "2020-04"),
                                                      ("April 2020", "month", "2020-04"), ("20 April 2020", "day", "2020-04-20"),
                                                      ("2020-04", "day", "2020-04-01"), ("sometime", "day", None)])
def test_dates_are_cut_to_the_question(text, granularity, value):
    assert parse_date(text, granularity) == value


def _q(answer_type, answer, dataset="shop", **kw) -> Question:
    return Question(id="x", dataset=dataset, dataset_id=f"local/{dataset}", template="t", level="easy", text="?",
                    answer_type=answer_type, answer=answer, **kw)


def test_scoring_each_kind_of_answer():
    number = _q("number", 1000.0, tolerance={"rel": 0.005, "abs": 0.5})
    assert score(number, "ANSWER: 1,004").correct and not score(number, "ANSWER: 1006").correct
    label = _q("label", "Deutschland", options=["Deutschland", "Frankreich", "Oesterreich"])
    assert score(label, "ANSWER: Deutschland (Germany)").correct
    assert not score(label, "ANSWER: Deutschland or Frankreich").format_ok          # two named: not read
    assert score(_q("yes_no", "no"), "ANSWER: No.").correct
    missing = score(_q("date", "2025-02-14", granularity="day"), "It was in February.")
    assert not missing.correct and not missing.format_ok


def test_the_prompt_states_the_answer_form():
    assert prompt(_q("date", "2025-02", granularity="month")).endswith("where <answer> is a month as YYYY-MM.")
    assert "one of: Monday" in prompt(_q("label", "Sunday", options=["Monday", "Sunday"]))


# --- ground truth ------------------------------------------------------------------------------------------

def test_questions_on_planted_data_have_the_planted_answers(shop):
    questions = {q.text: q for q in make_questions(SPEC, shop, per_template=3)}
    first = next(q for t, q in questions.items() if q.template == "first_activity")
    assert first.answer == "2025-01-20" and "Sued" in first.text
    assert questions["How many branches are in the data?"].answer == 2
    for q in questions.values():
        if q.template == "extreme_time" and "Nord" in q.text and "highest" in q.text and " in 2025" not in q.text:
            assert q.answer == "2025-02-14"
        if q.template == "seasonal" and "Sued" in q.text and "lowest" in q.text:
            assert q.answer == "Sunday"
        if q.template == "count_threshold" and "Sued" in q.text and q.text.endswith("zero?"):
            month = pd.Period(q.how.rsplit(" in ", 1)[1])
            expected = int(((shop.records["Sued"].index.to_period("M") == month) & (shop.records["Sued"]["revenue"] == 0)).sum())
            assert q.answer == expected
    assert all(q.answer_type in ("number", "date", "label", "yes_no") for q in questions.values())


def test_a_tie_for_the_highest_value_is_not_asked(shop):
    shop.records["Nord"].loc[pd.Timestamp("2025-02-15"), "revenue"] = 400.0            # two days share the peak
    asked = [q for q in make_questions(SPEC, shop, per_template=5) if q.template == "extreme_time"]
    assert not any(q.answer == "2025-02-14" for q in asked)


def test_the_llm_gets_only_the_columns_the_question_is_about(shop):
    q = _q("number", 1.0, records=["Sued"], signals=["revenue"])
    table = data_table(shop, q).splitlines()
    assert table[0] == "time,Sued" and table[1].startswith("2025-01-20,")
    both = data_table(shop, _q("label", "Nord", signals=["revenue"])).splitlines()
    assert both[0] == "time,Nord,Sued" and both[1] == "2025-01-06,100,"            # Sued has no value yet


# --- the runner --------------------------------------------------------------------------------------------

def test_run_and_score_with_the_oracle(shop, tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark, "load", lambda dataset_id, registry: shop)
    questions = make_questions(SPEC, shop)
    out = tmp_path / "runs" / "oracle" / "answers.jsonl"
    assert benchmark.run(Oracle(), questions, tmp_path, out, log=lambda *_: None)["answered"] == len(questions)
    assert benchmark.run(Oracle(), questions, tmp_path, out, log=lambda *_: None)["skipped"] == len(questions)
    results = benchmark.score_runs(questions, tmp_path / "runs")
    assert results["oracle"]["groups"]["all"] == {"correct": len(questions), "total": len(questions)}
    assert "| oracle |" in benchmark.results_markdown(results, questions)


def test_questions_file_matches_a_fresh_build(tmp_path):
    """questions.jsonl is what `benchmark.py build` makes from the pinned import test files."""
    if not all((BENCH.parent / "import" / "data" / benchmark.build.__globals__["import_case"](d.case)["file"]).is_file()
               for d in specs.DATASETS):
        pytest.skip("the import test files are not downloaded (python evaluation/import/fetch.py)")
    benchmark.build(tmp_path / "registry")
    fresh = benchmark.write_questions(tmp_path / "registry", tmp_path / "questions.jsonl")
    committed = [json.loads(line) for line in (BENCH / "questions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [q.to_json() for q in fresh] == committed


# --- version 2: harder questions on planted hourly data ------------------------------------------------------

HOURLY = specs.BenchDataset(
    key="plant", case="-", dataset_id="local/plant", title="Plant", step="hour", version=2,
    signals={"load": specs.SignalWords("the load", additive=True), "x1": specs.SignalWords("the first sensor", additive=False),
             "x2": specs.SignalWords("the second sensor", additive=False)},
    correlate={"load": ["x1", "x2"]}, categories={"mode": {"A": "morning", "B": "afternoon"}},
    conditions=[("load", "mode")], time_note="UTC")
STREAK = pd.date_range("2025-01-10", periods=6, freq="D")       # daily factor 1.1 ... 1.6: six rises in a row
HIGH_WEEK = pd.date_range("2025-01-20", periods=7, freq="D")    # daily factor 3: the highest seven days
GAPS = {"2025-02-03 05:00", "2025-02-04 06:00", "2025-02-05 07:00"}   # load missing; plus 2 hours with no row


def _plant() -> LoadedDataset:
    hours = pd.date_range("2025-01-01", "2025-02-28 23:00", freq="h")
    profile = 10.0 + 5.0 * np.exp(-((hours.hour - 18) ** 2) / 4.0)          # peaks at 18:00 every day
    factor = pd.Series(1.0, index=hours)
    for i, day in enumerate(STREAK, start=1):
        factor[hours.normalize() == day] = 1 + i / 10
    factor[hours.normalize().isin(HIGH_WEEK)] = 3.0
    load = pd.Series(profile * factor.to_numpy(), index=hours)
    frame = pd.DataFrame({"load": load, "x1": load * 0.5 + np.sin(np.arange(len(hours))) * 0.01,
                          "x2": np.cos(np.arange(len(hours)) * 0.37), "mode": np.where(hours.hour < 12, "A", "B")},
                         index=hours)
    frame.loc[pd.to_datetime(sorted(GAPS)), "load"] = np.nan
    frame = frame.drop(pd.to_datetime(["2025-02-10 01:00", "2025-02-10 02:00"]))
    frame.index.name = "time"
    info = DatasetInfo("local/plant", "0.1.0", "Plant", "Hourly load of a plant.", "NONE", Path("."), None)
    return LoadedDataset(info, records={"Plant": frame}, units={"load": "kW", "x1": None, "x2": None, "mode": None})


@pytest.fixture
def plant(monkeypatch):
    monkeypatch.setitem(specs.BY_KEY, "plant", HOURLY)
    return _plant()


def test_harder_questions_on_planted_hourly_data(plant):
    questions = make_questions(HOURLY, plant, per_template=4)
    assert questions and all(q.version == 2 for q in questions)          # an hourly dataset gets only version 2
    by = {}
    for q in questions:
        by.setdefault(q.template, []).append(q)
    assert by["rolling_peak"] and all(q.answer == f"{HIGH_WEEK[-1]:%Y-%m-%d}" for q in by["rolling_peak"])
    rises = [q for q in by["rise_streak"] if "first sensor rise" in q.text]   # x1 follows the load
    assert rises and all(q.answer == 6 for q in rises)
    assert [q.answer for q in by["hour_profile"] if "the load" in q.text and "highest" in q.text] == [18]
    assert all(q.answer == "x1" for q in by["correlation_rank"])
    assert [q.answer for q in by["missing_count"] if "February 2025" in q.text] == [len(GAPS) + 2]
    frame = plant.records["Plant"]
    for q in by["conditional_mean"]:                                     # no complete year: the whole data
        code = "A" if "was A" in q.text else "B"
        assert q.answer == pytest.approx(frame.loc[frame["mode"] == code, "load"].mean(), rel=1e-6)
    assert all("UTC" in q.text for q in by["hour_profile"] + by.get("daily_extreme", []))


def test_the_oracle_answers_every_harder_question(plant):
    questions = make_questions(HOURLY, plant, per_template=3)
    assert all(score(q, Oracle().answer(q, plant).text).correct for q in questions)


def test_the_llm_gets_hourly_rows_of_the_question_span_only(plant):
    q = _q("number", 1.0, dataset="plant", records=["Plant"], signals=["load"], start="2025-02-01 00:00",
           end="2025-02-01 23:00")
    table = data_table(plant, q).splitlines()
    assert table[0] == "time,load" and table[1].startswith("2025-02-01 00:00,") and len(table) == 25


def test_a_request_the_model_refuses_counts_as_no_answer(monkeypatch):
    from discuss_bench.systems import PlainLLM

    class TooLong(Exception):
        status_code = 400

    class Completions:
        def create(self, **kwargs):
            raise TooLong("This model's maximum context length is 1000000 tokens")

    llm = PlainLLM.__new__(PlainLLM)
    llm.kind, llm.max_tokens = "openrouter", 100
    llm.backend = type("B", (), {"model": "m", "client": type("C", (), {"chat": type("Ch", (), {"completions": Completions()})()})()})()
    monkeypatch.setattr("discuss_bench.systems.context", lambda data, q: "table")
    reply = llm.answer(_q("number", 1.0), None)
    assert reply.error is None and "not answered" in reply.text and not score(_q("number", 1.0), reply.text).correct
