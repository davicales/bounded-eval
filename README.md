# bounded-eval

**When should an iterative AI evaluation-and-repair loop stop?**

`bounded-eval` is a zero-dependency, model-agnostic Python framework (MIT) for running **bounded iterative evaluation and repair** with deterministic stopping rules, independent verification, cost/latency budgets, fail-closed quarantine, and append-only JSONL audit trails.

- **Zero runtime dependencies:** pure Python `>=3.10` standard library (CPU-only, offline-ready).
- **Model-agnostic:** plug in any evaluator, repairer, or independent verifier callback (LLM judge, VLM, deterministic linter, unit-test runner).
- **Fail-closed by design:** errors, stagnation, regressions, budget overruns, and failed verifiers route cleanly to `quarantine` — never silent pass-through.

## Stopping Rules Implemented
- `early_accept`: score `>= accept_threshold`, zero blocking issues, and optional `verifier` passed.
- `low_initial_score_quarantine`: baseline round 0 falls below `min_initial_score`.
- `stagnation_stop`: `delta_score <= min_delta_score` after a repair attempt.
- `regression_stop`: score drops below `best_score - max_regression` (best artifact preserved).
- `cost_budget_exceeded` / `latency_budget_exceeded`: hard cumulative budget guards.
- `verifier_rejected`: independent verifier rejects an otherwise high-scoring candidate.
- `infra_or_evaluator_error`: evaluator/repairer/verifier exceptions quarantine immediately.
- `strategy_escalation`: signals `escalate=True` when the same `defect_type` repeats `>= escalation_repeat_count` times so callers switch strategies instead of blindly retrying the same patch.

## Quickstart
```bash
pip install -e ".[dev]"
pytest -v

# Run deterministic offline demos
bounded-eval demo --scenario converge --jsonl trace.jsonl
bounded-eval demo --scenario stagnate
bounded-eval demo --scenario regress
bounded-eval validate-rubric examples/rubric_multimodal_qa.json
```

## Minimal Python Example
```python
from bounded_eval import BoundedEvalLoop, LoopPolicy, load_rubric, make_mock_scenario

rubric = load_rubric("examples/rubric_multimodal_qa.json")
artifact, evaluator, repairer = make_mock_scenario("converge")

loop = BoundedEvalLoop(rubric, LoopPolicy(max_repairs=2), audit_jsonl_path="audit.jsonl")
report = loop.run(artifact, evaluator, repairer)
print(report.summary_dict())
```

## Scope & Safety
This repository contains only generic evaluation loop primitives, synthetic offline mock scenarios, and unit tests. It ships no API credentials, private routing configs, or proprietary production logs.

## License
MIT License — Copyright (c) 2027 Hieu Nguyen ([ORCID: `0009-0002-1370-0658`](https://orcid.org/0009-0002-1370-0658)).
