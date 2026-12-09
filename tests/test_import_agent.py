"""The agent loop, the prompt and the backends, without network: a scripted model and fake SDK clients."""

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")
openai = pytest.importorskip("openai")
anthropic = pytest.importorskip("anthropic")

from import_helpers import plan_dict, signal, write_text  # noqa: E402
from timenet_import.agent import run_import  # noqa: E402
from timenet_import.backends import BackendError, make_backend  # noqa: E402
from timenet_import.backends.anthropic_backend import FALLBACK_BETA, AnthropicBackend  # noqa: E402
from timenet_import.backends.base import Backend, Call, parse_plan  # noqa: E402
from timenet_import.backends.openai_compatible import OpenAICompatibleBackend  # noqa: E402
from timenet_import.prompt import EXAMPLE_PLAN, first_message, schema_instructions, system_prompt  # noqa: E402
from timenet_import.schema import ImportPlan  # noqa: E402

CSV = "datum,land,ankuenfte\n" + "".join(f"2024-{m:02d},{land},{m * 7}\n" for m in range(1, 13) for land in ("Belgien", "Chile"))


def good_plan(**changes) -> dict:
    base = {"time": {"columns": ["datum"], "parse": "format", "format": "%Y-%m", "frequency": "monthly"},
            "entity_columns": ["land"], "signals": [signal("arrivals", "ankuenfte")]}
    for key, value in changes.items():
        base[key] = {**base[key], **value} if isinstance(value, dict) and isinstance(base.get(key), dict) else value
    return plan_dict(**base)


class Scripted(Backend):
    """A model that replies with prepared texts, one per call, and records what it was sent."""

    name = "scripted"

    def __init__(self, *replies):
        self.replies = [r if isinstance(r, str) else json.dumps(r) for r in replies]
        self.sent: list[list[dict]] = []

    def _call(self, system, messages):
        self.sent.append(list(messages))
        if not self.replies:
            raise BackendError("no more scripted replies")
        text = self.replies.pop(0)
        return Call(text, {"role": "assistant", "content": text}, {"input_tokens": 100, "output_tokens": 10})


def _user_texts(messages):
    return [m["content"] for m in messages if m["role"] in ("user", "tool")]


# --- prompt -----------------------------------------------------------------------------------------

def test_the_worked_example_is_a_valid_plan_and_the_prompt_renders():
    ImportPlan.model_validate(EXAMPLE_PLAN)
    text = system_prompt()
    assert "Never invent data" in text and '"Stichtag"' in text and "{example" not in text
    assert "$defs" in schema_instructions()


def test_first_message_wraps_the_profile_and_states_the_intent():
    msg = first_message("PROFILE", "Daily revenue per country.")
    assert "Intent of the person importing: Daily revenue per country." in msg and "<profile>\nPROFILE\n</profile>" in msg
    assert "none given" in first_message("P", None)


def test_parse_plan_strips_reasoning_tags_and_fences_and_names_bad_fields():
    plan, error = parse_plan("<think>hmm</think>\n```json\n" + json.dumps(good_plan()) + "\n```")
    assert plan is not None and error is None
    plan, error = parse_plan(json.dumps(good_plan(time={"frequency": "fortnightly"})))
    assert plan is None and "time.frequency" in error


# --- the loop ---------------------------------------------------------------------------------------

def test_a_copy_of_the_plan_pasted_into_the_reasoning_is_cut_off():
    reasoning = "The file is a log of receipts."
    pasted = reasoning + '\n\n<text>\n{"reasoning": "The file is a log'          # as Nemotron did once
    plan, error = parse_plan(json.dumps(good_plan(reasoning=pasted)))
    assert error is None and plan.reasoning == reasoning
    plan, error = parse_plan(json.dumps(good_plan(reasoning='{"reasoning": "x"}')))
    assert plan is None and "copy of the JSON plan" in error
    plan, _ = parse_plan(json.dumps(good_plan(reasoning="Revenue is quantity times price: text and numbers.")))
    assert plan.reasoning.endswith("text and numbers.")                          # the word 'text' alone is fine


def test_format_retry_then_dry_run_feedback_then_a_passing_plan(tmp_path):
    path = write_text(tmp_path, "basel.csv", CSV)
    backend = Scripted("not json at all", good_plan(signals=[signal("arrivals", "ankunft")]), good_plan())
    run = run_import(path, backend)
    assert run.status == "ready" and run.report.ok and len(run.report.records) == 2
    assert [r.kind for r in run.rounds] == ["propose", "fix_errors"] and run.rounds[0].format_attempts == 2
    feedback = _user_texts(backend.sent[2])
    assert "not a valid Import plan" in feedback[1] and "<dry_run>" in feedback[2] and "['ankunft']" in feedback[2]
    assert run.usage == {"input_tokens": 300, "output_tokens": 30}


def test_warnings_are_sent_back_once(tmp_path):
    path = write_text(tmp_path, "basel.csv", CSV.replace("ankuenfte\n", "ankuenfte,extra\n").replace("\n2024", ",x\n2024")
                      .rstrip("\n") + ",x\n")
    backend = Scripted(good_plan(), good_plan())
    run = run_import(path, backend)
    assert run.status == "ready" and [r.kind for r in run.rounds] == ["propose", "review_warnings"]
    assert "passed, with warnings" in _user_texts(backend.sent[1])[-1]


def test_a_later_failing_round_never_replaces_a_plan_that_passed(tmp_path):
    path = write_text(tmp_path, "basel.csv", CSV.replace("ankuenfte\n", "ankuenfte,extra\n").replace("\n2024", ",x\n2024")
                      .rstrip("\n") + ",x\n")
    backend = Scripted(good_plan(), good_plan(signals=[signal("arrivals", "missing_column")]))
    run = run_import(path, backend, max_fix_rounds=0)
    assert run.status == "ready" and run.plan.signals[0].column == "ankuenfte" and run.notes


def test_not_a_time_series(tmp_path):
    path = write_text(tmp_path, "iris.csv", "5.1,3.5,Iris-setosa\n4.9,3.0,Iris-setosa\n")
    run = run_import(path, Scripted(plan_dict(outcome="not_time_series", outcome_reason="No time.", layout=None,
                                              time=None, signals=[], dataset=None)))
    assert run.status == "nothing_to_import" and len(run.rounds) == 1


def test_changed_clarifications_go_back_to_the_model(tmp_path):
    path = write_text(tmp_path, "basel.csv", CSV)
    question = {"question": "Keep both countries?", "options": ["yes", "only Chile"], "assumed": "yes"}
    backend = Scripted(good_plan(clarifications=[question]), good_plan())
    run = run_import(path, backend, answer=lambda cs: {cs[0].question: "only Chile"})
    assert [r.kind for r in run.rounds] == ["propose", "answers"]
    assert "Keep both countries?: only Chile" in _user_texts(backend.sent[1])[-1]


def test_a_backend_error_fails_the_run(tmp_path):
    run = run_import(write_text(tmp_path, "basel.csv", CSV), Scripted())
    assert run.status == "failed" and "no more scripted replies" in run.error


@pytest.mark.parametrize("privacy", ["masked", "schema"])
def test_nothing_from_the_cells_is_sent_at_masked_or_schema(tmp_path, privacy):
    path = write_text(tmp_path, "clientx_revenue.csv", CSV)
    backend = Scripted(good_plan(time={"format": "%Y/%m"}), good_plan())        # the first plan fails on every time
    run = run_import(path, backend, privacy=privacy)
    sent = "\n".join(_user_texts(run.messages))
    assert run.status == "ready" and "<dry_run>" in sent and "a .csv file" in sent
    for value in ("Belgien", "Chile", "2024-01", "'2024", "84", "clientx"):        # values and the file's name
        assert value not in sent, value
    log = json.dumps(run.log())
    assert '"privacy": "%s"' % privacy in log


# --- OpenAI-compatible backend ----------------------------------------------------------------------

class FakeChat:
    def __init__(self, *outcomes):
        self.outcomes, self.requests = list(outcomes), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _response(content=None, tool_args=None):
    tool_calls = None
    if tool_args is not None:
        tool_calls = [SimpleNamespace(id="call_1", function=SimpleNamespace(name="submit_import_plan", arguments=tool_args))]
    message = SimpleNamespace(content=content, tool_calls=tool_calls, model_extra={"reasoning": "thought"})
    return SimpleNamespace(choices=[SimpleNamespace(message=message)],
                           usage=SimpleNamespace(prompt_tokens=50, completion_tokens=5))


def _bad_request():
    import httpx2

    response = httpx2.Response(400, request=httpx2.Request("POST", "http://localhost/v1/chat/completions"))
    return openai.BadRequestError("response_format json_schema is not supported", response=response, body=None)


def test_schema_mode_sends_the_strict_schema_and_openrouter_routing():
    fake = FakeChat(_response(json.dumps(good_plan())))
    backend = OpenAICompatibleBackend(model="m", base_url="https://openrouter.ai/api/v1", api_key="k", client=fake,
                                      modes=["schema", "json", "tool", "text"])
    reply = backend.propose(system_prompt(), [{"role": "user", "content": "hi"}])
    assert reply.plan is not None and reply.reasoning == "thought"
    request = fake.requests[0]
    assert request["response_format"]["json_schema"]["strict"] is True
    assert request["extra_body"] == {"provider": {"require_parameters": True}}
    assert "$defs" not in request["messages"][0]["content"]        # enforced by the server, not repeated in the prompt


def test_a_local_server_that_rejects_the_schema_steps_down_to_json_mode():
    fake = FakeChat(_bad_request(), _response(json.dumps(good_plan())))
    backend = OpenAICompatibleBackend(model="gemma", base_url="http://localhost:11434/v1", client=fake)
    reply = backend.propose(system_prompt(), [{"role": "user", "content": "hi"}])
    assert reply.plan is not None and backend.mode == "json" and backend.describe()["mode_downgrades"]
    assert fake.requests[1]["response_format"] == {"type": "json_object"}
    assert "$defs" in fake.requests[1]["messages"][0]["content"] and "extra_body" not in fake.requests[1]


def test_tool_mode_reads_the_arguments_and_answers_with_a_tool_result():
    fake = FakeChat(_response(tool_args="{broken"), _response(tool_args=json.dumps(good_plan())))
    backend = OpenAICompatibleBackend(model="m", base_url="http://localhost:8000/v1", client=fake, mode="tool")
    reply = backend.propose(system_prompt(), [{"role": "user", "content": "hi"}])
    assert reply.plan is not None and reply.format_attempts == 2
    retry = fake.requests[1]["messages"]
    assert retry[-2]["tool_calls"][0]["id"] == "call_1"
    assert retry[-1]["role"] == "tool" and retry[-1]["tool_call_id"] == "call_1"
    assert fake.requests[0]["tool_choice"]["function"]["name"] == "submit_import_plan"


# --- Claude backend ---------------------------------------------------------------------------------

class FakeAnthropic:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []
        self.messages = SimpleNamespace(create=lambda **kw: self._create("plain", kw))
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: self._create("beta", kw)))

    def _create(self, kind, kwargs):
        self.calls.append((kind, kwargs))
        return self.responses.pop(0)


def _claude(text, stop_reason="end_turn"):
    content = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(stop_reason=stop_reason, stop_details=SimpleNamespace(category="cyber"), content=content,
                           usage=SimpleNamespace(input_tokens=1000, output_tokens=200))


def test_claude_uses_structured_outputs_effort_and_the_fallback():
    fake = FakeAnthropic(_claude(json.dumps(good_plan())))
    reply = AnthropicBackend(client=fake).propose("system", [{"role": "user", "content": "hi"}])
    kind, kwargs = fake.calls[0]
    assert reply.plan is not None and kind == "beta"
    assert kwargs["betas"] == [FALLBACK_BETA] and kwargs["fallbacks"] == "default" and kwargs["model"] == "claude-opus-5-5"
    assert kwargs["output_config"]["effort"] == "high" and kwargs["output_config"]["format"]["type"] == "json_schema"
    assert reply.messages[0]["content"][0].type == "thinking"     # the turn is passed back unchanged


def test_claude_without_fallback_and_a_refusal():
    fake = FakeAnthropic(_claude("", stop_reason="refusal"))
    with pytest.raises(BackendError, match="declined"):
        AnthropicBackend(client=fake, fallback=False).propose("system", [{"role": "user", "content": "hi"}])
    assert fake.calls[0][0] == "plain"


# --- configuration ----------------------------------------------------------------------------------

def test_make_backend_explains_what_is_missing(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LOCAL_LLM_MODEL", raising=False)
    with pytest.raises(BackendError, match="OPENROUTER_API_KEY"):
        make_backend("openrouter")
    with pytest.raises(BackendError, match="LOCAL_LLM_MODEL"):
        make_backend("local")


def test_load_env_sets_only_unset_variables(tmp_path, monkeypatch):
    from timenet_import.__main__ import load_env

    (tmp_path / ".env").write_text("# keys\nexport A_TEST_KEY='from-file'\nB_TEST_KEY=from-file\nC_TEST_KEY=\n",
                                   encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("A_TEST_KEY", raising=False)
    monkeypatch.delenv("C_TEST_KEY", raising=False)
    monkeypatch.setenv("B_TEST_KEY", "already-set")
    load_env()
    import os

    assert os.environ["A_TEST_KEY"] == "from-file" and os.environ["B_TEST_KEY"] == "already-set"
    assert "C_TEST_KEY" not in os.environ          # an empty value in .env is not set
    monkeypatch.delenv("A_TEST_KEY")
