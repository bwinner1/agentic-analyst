Implemented both benchmark runners, the shared reporting helpers, and the local privacy check.

- [benchmark_common.py](C:/Hackathons/agentic-analyst/benchmarks/benchmark_common.py)
- [run_kpi_eval.py](C:/Hackathons/agentic-analyst/benchmarks/run_kpi_eval.py)
- [run_dabstep_eval.py](C:/Hackathons/agentic-analyst/benchmarks/run_dabstep_eval.py)
- [verify_local_privacy.py](C:/Hackathons/agentic-analyst/benchmarks/verify_local_privacy.py)
- [test_benchmark_runners.py](C:/Hackathons/agentic-analyst/tests/test_benchmark_runners.py)

**Verification.** All 25 benchmark tests passed. The full suite finished with 341 passed and 22 skipped. Pytest used a workspace-local temporary directory because Windows denied access to its default location. The loopback mock exercised all four agents and recorded **0 external calls**.

- **Track A dry run** loaded 5 datasets and 2 documents and listed Q01–Q10.
- **Track B dry run** loaded 7 documents and selected 10 dev-gold tasks and 5 leaderboard-verified easy tasks. Windows blocked the live listing, so the runner used 25 cached score files. Those covered 249 tasks with verified answers, including 5 dev tasks. All 5 dev answers agreed with the published gold. [DABStep dataset](https://huggingface.co/datasets/adyen/DABstep)

**Engine follow-up.** Cloud responses still carry `est_local_cost_chf` in their raw audit JSON. Make that field nullable and populate it only for local inference. The privacy check verifies the engine’s URL-based telemetry. Transport-level proof would require measuring actual request destinations.