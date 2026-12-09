"""The LLM client: plug and play across servers, validated replies, honest request counting."""

import httpx
import openai
import pytest

from analyst_agents.config import AgentModelConfig, openrouter_routing
from analyst_agents.llm import LLMClient, LLMError, UsageMeter
from analyst_agents.schemas import InvestigationPlan
from analyst_fakes import CLOUD_URL, LOCAL_URL, PLAN_Q01, FakeServer


def cfg(url=LOCAL_URL, role="planner"):
    return AgentModelConfig(role=role, backend="local", base_url=url, model="m", effort="low")


def bad_request(text):
    request = httpx.Request("POST", "http://x/chat/completions")
    return openai.BadRequestError(text, response=httpx.Response(400, request=request), body=None)


def test_a_server_without_strict_schemas_steps_down_to_json_mode():
    server = FakeServer([bad_request("response_format json_schema is not supported"), PLAN_Q01])
    meter = UsageMeter()
    plan = LLMClient(cfg(), meter, client=server).structured("plan it", [{"role": "user", "content": "q"}],
                                                            InvestigationPlan)
    assert plan.selected_datasets == PLAN_Q01["selected_datasets"]
    first, second = server.requests
    assert first["response_format"]["type"] == "json_schema"
    assert first["response_format"]["json_schema"]["strict"] is True
    assert second["response_format"] == {"type": "json_object"}
    assert "matches this JSON schema" in second["messages"][0]["content"]   # schema moved into the prompt
    assert meter.http_requests == 2 and meter.llm_calls == 1 and meter.external_network_calls == 0


def test_a_reply_that_does_not_validate_is_sent_back_with_the_reason():
    server = FakeServer(['{"needs_clarification": "maybe"}', PLAN_Q01])
    plan = LLMClient(cfg(), client=server).structured("s", [{"role": "user", "content": "q"}], InvestigationPlan)
    assert plan.analysis_goal
    retry = server.requests[1]["messages"][-1]["content"]
    assert "did not match the required JSON format" in retry and "needs_clarification" in retry


def test_three_invalid_replies_raise_an_error_for_a_person():
    server = FakeServer(["no json here"] * 3)
    with pytest.raises(LLMError, match="no valid InvestigationPlan"):
        LLMClient(cfg(), client=server).structured("s", [{"role": "user", "content": "q"}], InvestigationPlan)


def test_effort_is_sent_the_way_each_server_expects_and_cloud_requests_are_counted():
    meter = UsageMeter()
    cloud = FakeServer(["ok"])
    LLMClient(cfg(CLOUD_URL), meter, client=cloud).text("s", [{"role": "user", "content": "q"}], effort="high")
    assert cloud.requests[0]["extra_body"]["reasoning"] == {"effort": "high"}
    local = FakeServer(["<think>hmm</think>ok"])
    assert LLMClient(cfg(), meter, client=local).text("s", [{"role": "user", "content": "q"}]) == "ok"
    assert local.requests[0]["reasoning_effort"] == "low"
    assert meter.external_network_calls == 1 and meter.http_requests == 2


def test_a_server_that_rejects_reasoning_effort_is_asked_again_without_it():
    server = FakeServer([bad_request("unknown parameter: reasoning_effort"), "ok"])
    client = LLMClient(cfg(), client=server)
    assert client.text("s", [{"role": "user", "content": "q"}]) == "ok"
    assert "reasoning_effort" not in server.requests[1]


def test_transient_failures_are_retried_and_every_attempt_is_counted(monkeypatch):
    import analyst_agents.llm as llm

    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    server = FakeServer([openai.APITimeoutError(request=request), openai.APIConnectionError(request=request), "ok"])
    meter = UsageMeter()
    assert LLMClient(cfg(CLOUD_URL), meter, client=server).text("s", [{"role": "user", "content": "q"}]) == "ok"
    assert meter.http_requests == meter.external_network_calls == 3 and meter.llm_calls == 1
    server = FakeServer([openai.APITimeoutError(request=request)] * 3)
    with pytest.raises(LLMError, match="could not be reached"):
        LLMClient(cfg(CLOUD_URL), meter, client=server).text("s", [{"role": "user", "content": "q"}])
    assert meter.external_network_calls == 6


def test_the_openai_client_makes_no_hidden_retries():
    client = LLMClient(cfg(CLOUD_URL)).client
    assert client.max_retries == 0


def test_mixed_local_and_cloud_agents_are_not_local_inference(monkeypatch):
    from analyst_agents.config import AnalystSettings

    monkeypatch.setenv("AGENT_VERIFIER_BACKEND", "openrouter")
    settings = AnalystSettings.from_env(backend="local")
    assert settings.agents["planner"].is_local and not settings.agents["verifier"].is_local
    assert not settings.is_local_inference and settings.backend == "local+openrouter"


def test_a_cloud_reply_without_usage_makes_the_cost_unknown():
    from types import SimpleNamespace

    class NoUsage(FakeServer):
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            return SimpleNamespace(choices=reply.choices, usage=None)

    meter = UsageMeter()
    LLMClient(AgentModelConfig(role="planner", backend="openrouter", base_url=CLOUD_URL, model="qwen/qwen4-35b-a3b",
                               effort="low"), meter, client=NoUsage(["ok"])).text("s", [{"role": "user", "content": "q"}])
    assert meter.cost_usd is None


def test_parallel_rejections_step_down_only_once():
    import threading

    gate = threading.Barrier(2)

    def reply(request):
        if request.get("response_format", {}).get("type") == "json_schema":
            gate.wait(timeout=5)          # both requests are in flight before either is rejected
            return bad_request("json_schema not supported")
        return PLAN_Q01

    client = LLMClient(cfg(), client=FakeServer(reply))
    out = []
    threads = [threading.Thread(target=lambda: out.append(client.structured("s", [{"role": "user", "content": "q"}],
                                                                           InvestigationPlan))) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(out) == 2 and client.mode == "json" and len(client.downgrades) == 1


def test_a_reply_cut_off_by_the_token_cap_is_asked_again_with_less_reasoning():
    from types import SimpleNamespace

    class CutOff(FakeServer):
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            if len(self.requests) == 1:      # the first reply spent the budget on reasoning
                choice = SimpleNamespace(message=SimpleNamespace(content=""), finish_reason="length")
                return SimpleNamespace(choices=[choice], usage=reply.usage)
            return reply

    server = CutOff(["unused", "ok"])
    client = LLMClient(AgentModelConfig(role="verifier", backend="local", base_url=LOCAL_URL, model="m",
                                        effort="high"), client=server)
    assert client.text("s", [{"role": "user", "content": "q"}]) == "ok"
    assert [r["reasoning_effort"] for r in server.requests] == ["high", "medium"]
    assert client.downgrades and "cut off" in client.downgrades[0]


def test_a_reply_no_longer_needed_is_not_retried(monkeypatch):
    """A spare code draft: once another draft has run, its call is not retried or asked again."""
    import threading
    from types import SimpleNamespace

    import analyst_agents.llm as llm

    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    cancel = threading.Event()
    cancel.set()
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    server = FakeServer([openai.APIConnectionError(request=request), "ok"])
    with pytest.raises(LLMError, match="could not be reached"):
        LLMClient(cfg(CLOUD_URL, role="coder"), client=server).text("s", [{"role": "user", "content": "q"}],
                                                                   cancel=cancel)
    assert len(server.requests) == 1

    class CutOff(FakeServer):
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            choice = SimpleNamespace(message=SimpleNamespace(content=""), finish_reason="length")
            return SimpleNamespace(choices=[choice], usage=reply.usage)

    cut = CutOff(["x", "x"])
    client = LLMClient(AgentModelConfig(role="coder", backend="local", base_url=LOCAL_URL, model="m",
                                        effort="medium"), client=cut)
    with pytest.raises(LLMError, match="cut off"):
        client.text("s", [{"role": "user", "content": "q"}], cancel=cancel)
    assert len(cut.requests) == 1 and not client.downgrades


def test_a_cut_off_at_low_effort_is_reported():
    from types import SimpleNamespace

    class CutOff(FakeServer):
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            choice = SimpleNamespace(message=SimpleNamespace(content=""), finish_reason="length")
            return SimpleNamespace(choices=[choice], usage=reply.usage)

    client = LLMClient(AgentModelConfig(role="coder", backend="local", base_url=LOCAL_URL, model="m", effort="low"),
                       client=CutOff(["x"]))
    with pytest.raises(LLMError, match="cut off"):
        client.text("s", [{"role": "user", "content": "q"}])


def test_an_audit_without_all_five_checks_is_asked_again_in_the_same_call():
    from analyst_agents.schemas import VerifierOutput
    from analyst_fakes import verifier_q01

    incomplete = {**verifier_q01(), "checks": verifier_q01()["checks"][:2]}
    server = FakeServer([incomplete, verifier_q01()])
    out = LLMClient(cfg(role="verifier"), client=server).structured("s", [{"role": "user", "content": "q"}],
                                                                    VerifierOutput)
    assert len(out.checks) == 5 and len(server.requests) == 2
    assert "missing: date_window" in server.requests[1]["messages"][-1]["content"]


def test_openrouter_calls_go_to_fast_non_4bit_providers_and_record_who_served(monkeypatch):
    from types import SimpleNamespace

    from analyst_agents.schemas import InvestigationPlan

    monkeypatch.delenv("OPENROUTER_PROVIDER_SORT", raising=False)
    monkeypatch.delenv("OPENROUTER_QUANTIZATIONS", raising=False)

    class Served(FakeServer):
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            return SimpleNamespace(choices=reply.choices, usage=reply.usage, provider="Io Net")

    cloud = AgentModelConfig(role="planner", backend="openrouter", base_url=CLOUD_URL, model="qwen/qwen4-35b-a3b",
                             effort="low")
    meter, server = UsageMeter(), Served(["ok"])
    LLMClient(cloud, meter, client=server).text("s", [{"role": "user", "content": "q"}])
    routing = server.requests[0]["extra_body"]["provider"]
    assert routing["sort"] == "throughput" and "fp4" not in routing["quantizations"]
    assert "fp8" in routing["quantizations"] and "require_parameters" not in routing      # plain text call
    assert meter.calls[0].provider == "Io Net"

    class ServedExtra(FakeServer):              # the OpenAI SDK keeps unknown response fields in model_extra
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            return SimpleNamespace(choices=reply.choices, usage=reply.usage, model_extra={"provider": "Venice"})

    meter = UsageMeter()
    LLMClient(cloud, meter, client=ServedExtra(["ok"])).text("s", [{"role": "user", "content": "q"}])
    assert meter.calls[0].provider == "Venice"

    schema_server = FakeServer([{"x": 1}])
    try:
        LLMClient(cloud, UsageMeter(), client=schema_server).structured("s", [{"role": "user", "content": "q"}],
                                                                       InvestigationPlan)
    except Exception:
        pass                                    # only the request matters here
    assert schema_server.requests[0]["extra_body"]["provider"]["require_parameters"] is True

    monkeypatch.setenv("OPENROUTER_PROVIDER_SORT", "default")
    monkeypatch.setenv("OPENROUTER_QUANTIZATIONS", "")
    assert openrouter_routing() == {}
    monkeypatch.setenv("OPENROUTER_QUANTIZATIONS", " FP8, BF16 ")
    assert openrouter_routing() == {"quantizations": ["fp8", "bf16"]}

    local = FakeServer(["ok"])
    LLMClient(cfg(), UsageMeter(), client=local).text("s", [{"role": "user", "content": "q"}])
    assert "provider" not in local.requests[0].get("extra_body", {})                      # local servers: none
