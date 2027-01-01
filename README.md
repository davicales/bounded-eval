# bounded-eval

Zero-dependency Python library (MIT) for running bounded iterative evaluation and repair loops with explicit stopping conditions and JSONL audit trails.

Built to stop wasted retries when automated evaluators stall, regress, hit budget caps, or fail verification.

## Features
- **Pure standard library (`>=3.10`):** CPU-only, offline-ready, zero external runtime dependencies.
- **Model-agnostic callbacks:** bring any evaluator, repairer, and optional independent verifier (LLM/VLM judge, linter, unit tests).
- **Explicit stopping rules:** `early_accept`, `low_initial_score_quarantine`, `stagnation_stop`, `regression_stop` (keeps `best_artifact`), `cost_budget_exceeded`, `latency_budget_exceeded`, `verifier_rejected`, and `infra_or_evaluator_error`.
- **Repeat-defect signal:** sets `escalate=True` once the same `defect_type` repeats `>= escalation_repeat_count` times so callers can switch repair strategy instead of looping.
- **Append-only audit trail:** writes one JSON record per evaluation round.

## Quickstart
```bash
pip install -e ".[dev]"
pytest -v

# Offline mock demos (no network or API keys)
bounded-eval demo --scenario converge --jsonl trace.jsonl
bounded-eval demo --scenario stagnate
bounded-eval demo --scenario regress
bounded-eval validate-rubric examples/rubric_multimodal_qa.json
```

## Minimal Example
```python
from bounded_eval import BoundedEvalLoop, LoopPolicy, load_rubric, make_mock_scenario

rubric = load_rubric("examples/rubric_multimodal_qa.json")
artifact, evaluator, repairer = make_mock_scenario("converge")

loop = BoundedEvalLoop(rubric, LoopPolicy(max_repairs=2), audit_jsonl_path="audit.jsonl")
report = loop.run(artifact, evaluator, repairer)
print(report.summary_dict())
```

## Scope
Ships only generic loop primitives, synthetic offline scenarios, and unit tests. No credentials, internal routing configs, or private logs.

## License
MIT License. Copyright (c) 2027 Hieu Nguyen ([ORCID: `0009-0002-1370-0658`](https://orcid.org/0009-0002-1370-0658)).
