"""The Check Gate (Gate 1): a number reaches the manager only if code proves it."""

import pytest

from analyst_agents.agents.verifier import (audit_result, check_claims, claim_sources, code_reference,
                                            entity_phrases)
from analyst_agents.figures import number_tokens, written_date_matches
from analyst_agents.schemas import ExtractedFact, VerifierOutput
from analyst_fakes import CHECKS_PASSED, FACT_CLAIM, FACT_LIMIT, verifier_q01

CODE = '''import pandas as pd
df = pd.read_parquet(DATA_DIR / "tables/production_sensor_s402.parquet")
peak = df["temperature_c"].max()
save_values({"peak_temp_c": float(peak),
             "peak_time": "2026-09-12 14:15:00",
             "readings_above_limit": 0, "limit_c": 85.0, "verdict": "REJECTED"})
'''
VALUES = {"peak_temp_c": 71.4, "peak_time": "2026-09-12 14:15:00", "readings_above_limit": 0, "limit_c": 85.0,
          "verdict": "REJECTED", "_sources": ["tables/production_sensor_s402.parquet"]}
FACTS = [ExtractedFact(**{**FACT_LIMIT, "source_file": "S402_sensor_datasheet.pdf", "page_number": 2}),
         ExtractedFact(**FACT_CLAIM)]
Q01 = "Supplier says the sensor broke because it was too hot. True?"


def gate(output: dict, values=VALUES, question=Q01):
    entities = entity_phrases(question, *(f.verbatim_quote for f in FACTS), labels=["S-402", "Hall_3"])
    return check_claims(VerifierOutput(**output), computed_values=values, facts=FACTS, code=CODE, question=question,
                        source_labels={"tables/production_sensor_s402.parquet": "Production · sensor_S402_logs.txt"},
                        entities=entities)


def test_a_correct_answer_passes_with_full_traceability():
    result = gate(verifier_q01())
    assert result.passed, result.notes
    assert all(c.passed and c.source_file and c.reference for c in result.claims)
    by_key = {c.source_key: c for c in result.claims}
    assert by_key["peak_temp_c"].reference == "analysis.py:L4"
    assert by_key["peak_temp_c"].source_file == "Production · sensor_S402_logs.txt"   # traced to the file read
    assert by_key["fact:max_operating_temp_c"].reference == "page 2"
    assert by_key["fact:max_operating_temp_c"].kind == "document_citation"


def test_a_claim_that_does_not_match_the_computed_value_is_caught():
    result = gate(verifier_q01(peak="72.4 °C"))
    assert not result.passed
    bad = next(c for c in result.claims if c.source_key == "peak_temp_c")
    assert not bad.passed and bad.computed_value == "71.4"
    assert any("72.4" in n for n in result.notes)


@pytest.mark.parametrize("shown", ["71.4 °C", "71 °C", "71.40°C", "about 71.4 degrees"])
def test_rounding_to_the_written_precision_passes(shown):
    out = verifier_q01()
    out["summary_markdown"] = f"S-402 peaked at **{shown}**."
    out["recommended_action"] = None
    out["claims"] = [{"label": "peak", "shown_value": shown, "source_key": "peak_temp_c"}]
    assert gate(out).passed


def test_an_unbacked_number_in_the_summary_is_caught():
    result = gate(verifier_q01(extra_summary=" The sensor ran **12%** hotter than usual."))
    assert not result.passed
    assert any("12" in n and "not backed" in n for n in result.notes)


def test_numbers_quoted_from_the_question_and_identifiers_are_not_claims():
    out = verifier_q01()
    out["summary_markdown"] = "No sensor on Line 3 exceeded **85.0 °C**; order WO-9041 and claim #WC-2026-884 are unrelated."
    out["recommended_action"] = None
    out["claims"] = [{"label": "limit", "shown_value": "85.0 °C", "source_key": "fact:max_operating_temp_c"}]
    result = gate(out, question="Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September?")
    assert result.passed, result.notes


def test_a_wrong_date_is_caught_and_a_right_one_passes():
    out = verifier_q01()
    out["summary_markdown"] = "S-402 peaked at **71.4 °C** on 13 September 2026."
    out["recommended_action"] = None
    out["claims"] = [{"label": "peak", "shown_value": "71.4 °C", "source_key": "peak_temp_c"},
                     {"label": "day", "shown_value": "13 September 2026", "source_key": "peak_time"}]
    assert not gate(out).passed
    out["summary_markdown"] = out["summary_markdown"].replace("13", "12")
    out["claims"][1]["shown_value"] = "12 September 2026"
    assert gate(out).passed


def test_a_claim_without_a_source_fails():
    out = verifier_q01()
    out["claims"].append({"label": "invented", "shown_value": "3", "source_key": "breaches_last_year"})
    out["claims"].append({"label": "invented fact", "shown_value": "95.0 °C", "source_key": "fact:surge_limit_c"})
    result = gate(out)
    assert not result.passed
    assert sum(not c.passed for c in result.claims) == 2


def test_a_badge_that_contradicts_the_computed_verdict_is_caught():
    out = verifier_q01()
    out["verdict_badge"] = "CLAIM CONFIRMED"
    assert not gate(out).passed


def test_the_audit_is_decided_by_its_checks_not_by_the_flag():
    out = VerifierOutput(**{**verifier_q01(), "audit_passed": True,
                            "checks": CHECKS_PASSED[:4] + [{"name": "verdict_logic", "passed": False, "note": "inverted"}]})
    ok, critique = audit_result(out)
    assert not ok and "inverted" in critique
    with pytest.raises(ValueError, match="missing: data_loss, verdict_logic"):
        VerifierOutput(**{**verifier_q01(), "checks": CHECKS_PASSED[:3]})   # re-asked by the client as a format error
    from analyst_agents.schemas import AuditCheck
    incomplete = VerifierOutput.model_construct(**{**verifier_q01(),
                                                   "checks": [AuditCheck(**c) for c in CHECKS_PASSED[:3]]})
    assert audit_result(incomplete) == (False, None)                         # still refused if one gets through
    assert audit_result(VerifierOutput(**verifier_q01())) == (True, None)


def test_number_and_date_reading():
    assert [t.text for t in number_tokens("S-402 at 71.4 °C, CHF 18,500, range 19.4-28.2, −20.0 °C")] == \
        ["71.4", "18,500", "19.4", "28.2", "-20.0"]
    assert number_tokens("on 2026-09-12 14:15 and 12.09.2026") == []
    import pandas as pd
    when = pd.Timestamp("2026-09-12 14:15")
    assert written_date_matches("September 12", when) and written_date_matches("12.09.2026", when)
    assert not written_date_matches("September 13", when) and not written_date_matches("12 September 2025", when)
    assert code_reference(CODE, "missing_key") == "analysis.py:L4"


def test_each_computed_value_is_traced_to_the_files_and_facts_it_used():
    code = """import pandas as pd
TABLES = DATA_DIR / "tables"
s402 = pd.read_parquet(TABLES / "production_sensor_s402.parquet")
hall = pd.read_parquet(DATA_DIR / "tables/facilities_hall_climate.parquet")
s402 = s402[s402["record"] == "S-402"]
peak = float(s402["temperature_c"].max())
LIMIT = FACTS["max_operating_temp_c"]["numeric_value"]
out = {"peak_temp_c": peak, "hall_max_c": float(hall["ambient_temp_c"].max())}
out["margin_c"] = LIMIT - peak
save_values(out)
"""
    labels = {"tables/production_sensor_s402.parquet": "Production · sensor_S402_logs.txt",
              "tables/facilities_hall_climate.parquet": "Facilities · hall_climate_bms.csv"}
    facts = {f.key: f for f in FACTS}
    assert claim_sources(code, "peak_temp_c", labels, facts, "ALL") == "Production · sensor_S402_logs.txt"
    assert claim_sources(code, "hall_max_c", labels, facts, "ALL") == "Facilities · hall_climate_bms.csv"
    assert claim_sources(code, "margin_c", labels, facts, "ALL") ==         "Production · sensor_S402_logs.txt, S402_sensor_datasheet.pdf"
    assert claim_sources(code, "unknown", labels, facts, "ALL") == "ALL"


def test_text_values_match_whole_words_and_dates_as_dates():
    from analyst_agents.agents.verifier import _matches

    table = ("WO-9041 | 2026-09-12 00:00:00 | Corrective | downtime 95 min\n"
             "WO-9048 | 2026-09-14 00:00:00 | Corrective | downtime 210 min")
    assert _matches("2026-09-12", table)[0]                 # live Q01 run 2: a date inside a saved table
    assert _matches("12 September 2026", table)[0]          # written another way
    assert not _matches("13 September 2026", table)[0]
    assert _matches("S-402", "Sensor: S-402")[0]            # a fact stated with its label
    assert not _matches("S", "S-402")[0] and not _matches("S-4", "S-402")[0]
    assert not _matches("WO-904", table)[0]


def test_a_date_fact_keeps_its_text_but_not_a_number():
    from analyst_agents.agents.doc_extractor import _check_fact
    from analyst_agents.schemas import DocumentRecord

    doc = DocumentRecord(doc_id="q/c", filename="claim.pdf", kind="pdf", pages=["Reported failure date: 2026-09-14"],
                         page_count=1, sha256="x", size_bytes=1, added_at="t", stored_path="p")
    fact = ExtractedFact(key="failure_date", value="2026-09-14", numeric_value=20260914, unit=None,
                         verbatim_quote="Reported failure date: 2026-09-14", source_file="?", page_number=1)
    checked, note = _check_fact(fact, doc, set())
    assert note is None and checked.numeric_value is None and checked.source_file == "claim.pdf"
    wrong = fact.model_copy(update={"key": "amount", "value": "CHF 18,500", "numeric_value": 19500.0,
                                    "verbatim_quote": "Reported failure date: 2026-09-14"})
    assert _check_fact(wrong, doc, set())[0] is None       # a number that is not in its quote is dropped



# --- Review Gate B: ways an unchecked number could ride along ---------------------------------------------------

def one_claim(shown, key, summary):
    out = verifier_q01()
    out["summary_markdown"], out["recommended_action"] = summary, None
    out["claims"] = [{"label": "x", "shown_value": shown, "source_key": key}]
    return out


@pytest.mark.parametrize("shown,key", [
    ("71.4 °C (999.9 °C spike, 42 breaches)", "peak_temp_c"),     # extra numbers in a numeric claim
    ("2026-09-12 (999 °C)", "peak_time"),                         # a number riding on a date claim
    ("REJECTED on 2026-10-31", "verdict"),                         # a date riding on a text claim
    ("5.0 °C", "fact:max_operating_temp_c"),                      # a fragment of the fact's text
])
def test_a_claim_holds_its_value_and_nothing_else(shown, key):
    result = gate(one_claim(shown, key, f"Value: **{shown}**."))
    assert not result.passed


@pytest.mark.parametrize("summary", [
    "S-402 peaked at **-71.4 °C**.",                  # sign flipped
    "S-402 peaked at **71.4%**.",                     # percent instead of degrees
    "**3** readings exceeded the limit in Hall 3.",   # a quantity that only looks like the entity's number
    "S-402 peaked at **__99.9__** °C.",               # markdown emphasis
    "S-402 peaked within **.5** °C of 72.",           # leading-dot decimal
    "Rows: 1e9.",                                     # scientific notation
    "The fine is CHF500.",                            # a number glued to a currency
])
def test_narrative_numbers_must_match_a_claim_exactly(summary):
    result = gate(one_claim("71.4 °C", "peak_temp_c", summary))
    assert not result.passed and any("not backed" in n for n in result.notes)


@pytest.mark.parametrize("summary,ok", [
    ("S-402 peaked on 12 September 2026.", True),
    ("S-402 peaked on 2 September 2026.", False),     # a substring of the claim's date
    ("S-402 peaked at 4:15 on 12 September 2026.", False),
    ("S-402 peaked on 30 September 2026.", False),
])
def test_narrative_dates_must_match_a_claim_part_by_part(summary, ok):
    result = gate(one_claim("12 September 2026", "peak_time", summary))
    assert result.passed is ok, result.notes


def test_entity_names_with_numbers_are_not_quantities_but_quantities_are():
    out = one_claim("71.4 °C", "peak_temp_c", "In Hall 3 and on Line 3, S-402 peaked at **71.4 °C**.")
    assert gate(out, question="Was Hall 3 or Line 3 too hot?").passed


def test_an_inconclusive_verdict_cannot_get_a_decisive_badge():
    out = verifier_q01()
    out["verdict_badge"] = "CLAIM REJECTED"
    assert not gate(out, values={**VALUES, "verdict": "INCONCLUSIVE"}).passed
    out["verdict_badge"] = "SPEC EXCEEDED"
    assert gate(out, values={**VALUES, "verdict": "NO"}).passed   # NO's polarity depends on the question


def test_percent_values_use_their_unit():
    values = {**VALUES, "share_over_limit_pct": 12.5, "share_over_limit": 0.125}
    assert gate(one_claim("12.5%", "share_over_limit_pct", "Share: **12.5%**."), values=values).passed
    assert gate(one_claim("12.5%", "share_over_limit", "Share: **12.5%**."), values=values).passed
    assert not gate(one_claim("0.13%", "share_over_limit_pct", "Share: **0.13%**."), values=values).passed


def test_the_reference_is_where_the_value_is_saved_not_its_unit_label():
    code = """vals = {}
units = {"peak_temp_c": "°C"}
vals["peak_temp_c"] = 71.4
save_values({**vals, "_units": units})
"""
    assert code_reference(code, "peak_temp_c") == "analysis.py:L3"


def test_fact_values_must_be_written_in_their_quote():
    from analyst_agents.agents.doc_extractor import _check_fact
    from analyst_agents.schemas import DocumentRecord

    doc = DocumentRecord(doc_id="d/s", filename="sheet.pdf", kind="pdf", page_count=2, sha256="x", size_bytes=1,
                         added_at="t", stored_path="p",
                         pages=["Sensor: S-402", "Continuous Operating Temperature: -20.0 °C to +85.0 °C"])
    base = dict(key="k", unit="°C", source_file="?", page_number=2)
    fake = ExtractedFact(**base, value="60.0 °C", numeric_value=None, verbatim_quote="Sensor: S-402")
    assert _check_fact(fake, doc, set())[0] is None                     # number not in the quote
    flipped = ExtractedFact(**base, value="-20.0 °C", numeric_value=20.0,
                            verbatim_quote="Continuous Operating Temperature: -20.0 °C to +85.0 °C")
    assert _check_fact(flipped, doc, set())[0] is None                  # sign flipped
    invented = ExtractedFact(**base, value="60.0 °C", numeric_value=60.0, verbatim_quote="Max temp 60.0 °C")
    assert _check_fact(invented, doc, {1, 2})[0] is None                 # page 2 has text: no image excuse
    good = ExtractedFact(**base, value="+85.0 °C", numeric_value=85.0,
                         verbatim_quote="Continuous Operating Temperature: -20.0 °C to +85.0 °C")
    assert _check_fact(good, doc, set())[0] is not None


# --- Review Gate B, round 2 ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("summary", [
    "S-402 peaked at **71.4 °C** and failed on __31.10.2026__.",   # a date inside emphasis
    "Peak was **999.9.9** °C.",                                   # malformed number
    "Peak was **999,0 °C**.",                                     # decimal comma: 999 must not vanish
    "NO - Over-500 Breaches",                                     # capitalized word glued to a number
    "Peak-999 °C caused damage.",
    "Max95 °C.",
    "The fine is chf500.",                                        # lower-case glued currency
])
def test_round2_hidden_numbers_and_dates_fail(summary):
    result = gate(one_claim("71.4 °C", "peak_temp_c", summary))
    assert not result.passed


def test_identifiers_and_file_names_are_not_numbers():
    summary = ("S-402 peaked at **71.4 °C** (WO-9041, #WC-2026-884, S402, CO2 sensor; "
               "see sensor_S402_logs.txt and production_sensor_s402.parquet).")
    assert gate(one_claim("71.4 °C", "peak_temp_c", summary)).passed


def test_scientific_notation_keeps_its_precision_and_sign():
    values = {**VALUES, "leak_rate": 0.49, "drift": -0.49}
    assert not gate(one_claim("1e-6", "leak_rate", "Leak **1e-6**."), values=values).passed
    assert not gate(one_claim("0.49", "drift", "Drift **0.49**."), values=values).passed
    assert gate(one_claim("4.9e-1", "leak_rate", "Leak **4.9e-1**."), values=values).passed


def test_entity_names_do_not_hide_quantities():
    ents = entity_phrases("At 85 °C, is it safe? Top 5 sensors on Line 3?", "After 5 minutes the relay trips",
                          labels=["3", "A-1", "Hall_3"])
    assert ents == {"Line 3", "A-1", "Hall_3", "Hall 3"}
    from analyst_agents.figures import number_tokens
    assert [t.value for t in number_tokens("ran at 85 hours, a 1 °C rise; 3 readings", mask=ents)] == [85, 1, 3]


def test_a_text_claim_holds_one_figure_and_a_percent_must_be_written():
    values = {**VALUES, "work_order": "WO-9041 | downtime 95 min"}
    out = one_claim("WO-9041 | downtime 95 min (95%)", "work_order", "Failure rate was **95%**.")
    assert not gate(out, values=values).passed
    assert gate(one_claim("downtime 95 min", "work_order", "Downtime **95 min**."), values=values).passed


def test_document_percent_units_are_recognised():
    from analyst_agents.schemas import ExtractedFact as F
    drift = F(key="drift", value="0.5 percent", numeric_value=0.5, unit="percent", source_file="d.pdf",
              page_number=1, verbatim_quote="Max drift: 0.5 percent")
    out = one_claim("0.5%", "fact:drift", "Drift **0.5%**.")
    result = check_claims(VerifierOutput(**out), computed_values=VALUES, facts=FACTS + [drift], code=CODE,
                          question=Q01, source_labels={})
    assert result.passed, result.notes


def test_the_reference_skips_units_filled_by_subscript():
    code = 'vals = {}\nunits = {}\nunits["peak_temp_c"] = "°C"\nvals["peak_temp_c"] = 71.4\nvals["_units"] = units\n'
    assert code_reference(code, "peak_temp_c") == "analysis.py:L4"


def test_a_list_claim_shows_the_item_it_states():
    values = {**VALUES, "work_orders": ["WO-9040 | 2026-09-11 | adjusted gate", "WO-9041 | 2026-09-12 | shock noted"]}
    result = gate(one_claim("12 September 2026", "work_orders", "A note from **12 September 2026**."), values=values)
    assert result.passed and result.claims[0].computed_value == "WO-9041 | 2026-09-12 | shock noted"


# --- Review Gate B, round 3 ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["Class e2 sensor", "cell e5", "error e-12", "E+5", "e"])
def test_letters_with_digits_never_crash_the_tokenizer(text):
    from analyst_agents.figures import number_tokens
    number_tokens(text)          # must not raise


@pytest.mark.parametrize("shown,value", [("12.5 m3/h", 12.5), ("400 m2", 400), ("9.8 m/s2", 9.8),
                                          ("18.4 t CO2e", 18.4), ("65.5 °C", 65.5)])
def test_units_with_digits_are_not_extra_numbers(shown, value):
    values = {**VALUES, "x_value": value}
    assert gate(one_claim(shown, "x_value", f"The p95 value was **{shown}**."), values=values).passed


def test_honest_q01_phrases_pass():
    summary = ("S-402 on Line 3 (Hall_3) peaked at **71.4 °C** on **12 September 2026**, **13.6 °C** below the "
               "limit; WO-9041 noted shock; the CHF 18,500 claim is unsupported.")
    values = {**VALUES, "margin_c": 13.6}
    out = verifier_q01()
    out["summary_markdown"], out["recommended_action"] = summary, None
    out["claims"] = [{"label": "peak", "shown_value": "71.4 °C", "source_key": "peak_temp_c"},
                     {"label": "when", "shown_value": "12 September 2026", "source_key": "peak_time"},
                     {"label": "margin", "shown_value": "13.6 °C", "source_key": "margin_c"},
                     {"label": "amount", "shown_value": "CHF 18,500", "source_key": "fact:claim_amount_chf"}]
    result = gate(out, values=values, question="Supplier says the S-402 on Line 3 broke because it was too hot.")
    assert result.passed, result.notes


def test_quantities_in_spec_tables_are_not_names():
    assert entity_phrases("Warranty 24 months", "Limit 85 °C", "Humidity 95%", "Line 3 Hydraulic Press") == {"Line 3"}


def test_dates_inside_file_names_are_not_dates():
    from analyst_agents.figures import date_tokens
    assert date_tokens("See sensor_2026-09-14.csv, written 2026-09-15") == ["2026-09-15"]


def test_inline_unit_dicts_are_not_the_reference():
    code = 'vals = {}\nvals["_units"] = {"peak_temp_c": "degC"}\nvals["peak_temp_c"] = 71.4\nsave_values(vals)\n'
    assert code_reference(code, "peak_temp_c") == "analysis.py:L3"


def test_round4_percentile_names_and_articles():
    from analyst_agents.figures import number_tokens
    assert [t.value for t in number_tokens("The p99.9 latency was **42 ms**.")] == [42]
    assert entity_phrases("Is Line 3 a bottleneck?") == {"Line 3"}
    assert entity_phrases("Line 3 draws 5 A", "Pump 2 A") == {"Line 3"}
