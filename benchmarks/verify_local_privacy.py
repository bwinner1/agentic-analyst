"""Check the analyst's external-call telemetry against a local OpenAI-compatible server."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analyst_agents.config import LOCAL_DEFAULT_URL, AnalystSettings, is_local_url
from analyst_agents.schemas import AUDIT_CHECKS
from timenet_import.__main__ import load_env

from benchmarks import benchmark_common as common
from benchmarks.run_kpi_eval import hero_workspace
from benchmarks.sensor_questions import QUESTIONS

MOCK_MODEL = "mock-privacy-telemetry"
MOCK_DOC = "quality/supplier_claim_letter"
MOCK_REPLIES = {
    "InvestigationPlan": {
        "needs_clarification": False, "clarification_question": None,
        "selected_datasets": [], "selected_documents": [MOCK_DOC],
        "doc_tasks": [{"doc_id": MOCK_DOC, "questions": ["Read the source for the mock telemetry check."],
                       "target_keys": []}],
        "analysis_goal": "Exercise the local telemetry path.", "analysis_steps": ["Save a mock completion message."],
        "expected_verdict_type": "metric_lookup", "question_period_start": None, "question_period_end": None,
    },
    "DocExtractionResult": {"facts": []},
    "VerifierOutput": {
        "checks": [{"name": name, "passed": True, "note": "Mock check"} for name in AUDIT_CHECKS],
        "audit_passed": True, "critique": None, "verdict_badge": "ANSWERED",
        "verdict_title": "Mock telemetry check complete", "summary_markdown": "The mock pipeline ran locally.",
        "recommended_action": None, "claims": [],
    },
}
MOCK_CODE = 'save_values({"final_answer": "Mock telemetry check complete"})'


class _MockHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _reply(self, document: dict, status: int = 200) -> None:
        body = json.dumps(document).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/v1/models":
            self._reply({"object": "list", "data": [{"id": MOCK_MODEL, "object": "model"}]})
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        schema = request.get("response_format", {}).get("json_schema", {}).get("name")
        if schema is not None and schema not in MOCK_REPLIES:
            self._reply({"error": {"message": f"Unknown mock schema {schema}"}}, 400)
            return
        content = MOCK_CODE if schema is None else json.dumps(MOCK_REPLIES[schema])
        self._reply({"id": "chatcmpl-mock-privacy", "object": "chat.completion", "created": 0,
                     "model": request["model"], "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content}}],
                     "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})


@contextmanager
def mock_server() -> Iterator[str]:
    with ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()


_CONNECTIONS: list[tuple[str, int | None]] = []


def _watch_sockets(event: str, args: tuple) -> None:
    """Audit hook: note the destination of every socket.connect in this process (the analyst process; the
    analysis code runs in a separate sandbox process whose import allowlist has no networking)."""
    if event == "socket.connect" and len(args) > 1 and isinstance(args[1], tuple) and args[1]:
        address = args[1]
        _CONNECTIONS.append((str(address[0]), address[1] if len(address) > 1 else None))


def is_local_address(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return host.lower() in {"localhost"}
    return ip.is_loopback or (ip.is_private and not ip.is_link_local)


def first_model(base_url: str, api_key: str | None) -> str:
    url = urlsplit(base_url)
    connection_cls = HTTPSConnection if url.scheme == "https" else HTTPConnection
    connection = connection_cls(url.hostname, url.port, timeout=15)
    try:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        connection.request("GET", f"{url.path.rstrip('/')}/models", headers=headers)
        reply = connection.getresponse()
        if reply.status != 200:
            raise ValueError(f"GET /models returned HTTP {reply.status}")
        models = json.load(reply).get("data") or []
        if not models or not models[0].get("id"):
            raise ValueError("GET /models listed no model IDs")
        return models[0]["id"]
    finally:
        connection.close()


def main(argv: list[str] | None = None) -> int:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("LOCAL_LLM_BASE_URL") or LOCAL_DEFAULT_URL)
    parser.add_argument("--model", default=os.environ.get("LOCAL_LLM_MODEL"))
    parser.add_argument("--question", default=QUESTIONS[0].question)
    parser.add_argument("--mock", action="store_true", help="exercise the telemetry with an in-process mock server")
    args = parser.parse_args(argv)
    mode = "mock" if args.mock else "real"
    sys.addaudithook(_watch_sockets)
    server = mock_server() if args.mock else nullcontext(args.base_url)
    with server as url:
        base_url = url.rstrip("/")
        if urlsplit(base_url).scheme not in {"http", "https"} or not is_local_url(base_url):
            parser.error("--base-url must be an HTTP(S) URL on this machine or the private LAN")
        api_key = None if args.mock else os.environ.get("LOCAL_LLM_API_KEY")
        try:
            model = args.model or first_model(base_url, api_key)
        except (OSError, ValueError) as exc:
            parser.exit(1, f"Could not discover a local model at {base_url}: {exc}\n")

        print(f"{mode.upper()} privacy check | {base_url} | {model}", flush=True)
        settings = AnalystSettings.from_env(backend="local", base_url=base_url, model=model)
        # Exercise only the selected server, even when .env configures individual agents for cloud use.
        settings.agents = {role: replace(agent, backend="local", base_url=base_url, model=model, api_key=api_key)
                           for role, agent in settings.agents.items()}
        workspace = hero_workspace()
        settings.registry = workspace.registry
        watched_from = len(_CONNECTIONS)
        timed = common.ask(args.question, workspace, settings, "privacy-check")
        observed = _CONNECTIONS[watched_from:]

    audit = timed.response.audit if timed.response else None
    report = {"question": args.question, "base_url": base_url, "is_local_url": is_local_url(base_url),
              "model": model,
              "status": timed.response.status if timed.response else "error",
              "external_network_calls": audit.external_network_calls if audit else None,
              "llm_calls": audit.llm_calls if audit else None,
              "total_duration_sec": audit.total_duration_sec if audit else None, "mode": mode,
              "socket_connections_observed": len(observed),
              "non_local_connections": sorted({f"{host}:{port}" for host, port in observed
                                               if not is_local_address(host)}),
              "observer_scope": "socket.connect audit hook in the analyst process during the question",
              "timestamp": common.utc_now()}
    passed = (report["external_network_calls"] == 0 and (report["llm_calls"] or 0) > 0
              and not report["non_local_connections"] and report["socket_connections_observed"] > 0)
    common.progress("privacy-check", report["status"], report["total_duration_sec"], timed.wall_sec, f"passed {passed}")
    if timed.error:
        print(timed.error, file=sys.stderr)
    result = json.dumps(report, indent=2) + "\n"
    print(result, end="")
    out = common.RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    common.atomic_write(out / "privacy_check.json", result)
    section = (f"## Local Privacy Check ({mode.upper()})\n\n"
               f"{report['timestamp']} UTC · `{base_url}` · `{model}`\n\n"
               f"Status `{report['status']}`. External network calls {report['external_network_calls']}. "
               f"LLM calls {report['llm_calls']}. Wall time {timed.wall_sec:.2f} s. "
               f"Socket-level check: {report['socket_connections_observed']} connections opened by the analyst "
               f"process during the question, {len(report['non_local_connections'])} to a non-local address "
               f"(audit hook on socket.connect; the sandboxed analysis process has no network imports). "
               f"Check {'passed' if passed else 'failed'}. This counts connections made by this machine's "
               "analyst process; it is not a packet capture of the whole machine.")
    common.write_summary_section(out / common.SUMMARY_NAME, "PRIVACY", section)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
