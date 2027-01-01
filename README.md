# bounded-eval

[![CI](https://github.com/davicales/bounded-eval/actions/workflows/ci.yml/badge.svg)](https://github.com/davicales/bounded-eval/actions/workflows/ci.yml)

Small Python library (no dependencies, MIT) for eval-and-repair loops with explicit stopping criteria: max rounds, no improvement, score drop, budget exhaustion, or a failed check. Every step is logged to JSONL.

## Example Output (`regression_stop`)
```bash
bounded-eval demo --scenario regress --jsonl trace.jsonl
```
```json
{
  "run_id": "beval_90b27580f9",
  "decision": "quarantine",
  "stop_reason": "regression_stop",
  "best_round": 0,
  "best_score": 0.72,
  "final_score": 0.553,
  "repairs_attempted": 1,
  "total_cost_usd": 0.03,
  "escalation_triggered": true,
  "rounds_recorded": 2
}
```
Last line of `trace.jsonl`:
```json
{"run_id": "beval_90b27580f9", "round_index": 1, "score": 0.553, "delta_score": -0.167, "best_score_so_far": 0.72, "defect_types": ["anatomy_glitch", "sync_drift"], "blocking_issues": ["blocking:fidelity<0.60 (got 0.55)", "blocking:integrity<0.60 (got 0.58)"], "repeated_defects": ["sync_drift"], "strategy_escalation": true, "event": "regression_stop"}
```

## Design Notes
- Pure Python `>=3.10` standard library (CPU-only, offline, zero runtime dependencies).
- Bring any evaluator, repairer, and optional independent verifier callback (LLM/VLM judge, linter, tests).
- Repeat-defect signal sets `escalate=True` after `escalation_repeat_count` identical `defect_type` hits so callers switch strategy instead of looping.
- Append-only JSONL round logs.

## Stop Reasons
| Reason | Trigger |
| :--- | :--- |
| `early_accept` | Score `>= accept_threshold`, zero blocking issues, verifier passed (if set). |
| `low_initial_score_quarantine` | Round 0 score falls below `min_initial_score`. |
| `stagnation_stop` | `delta_score <= min_delta_score` after a repair attempt. |
| `regression_stop` | Score drops below `best_score - max_regression` (keeps `best_artifact`). |
| `cost_budget_exceeded` / `latency_budget_exceeded` | Cumulative budget cap crossed. |
| `verifier_rejected` | Independent verifier rejected a passing score. |
| `infra_or_evaluator_error` | Callback raised an exception (quarantines immediately). |
| `max_repairs_exhausted` | Round cap hit without passing. |

## Quickstart
```bash
pip install -e ".[dev]"
ruff check src tests
pytest -v --cov=bounded_eval
```

```python
from bounded_eval import BoundedEvalLoop, LoopPolicy, load_rubric, make_mock_scenario

rubric = load_rubric("examples/rubric_multimodal_qa.json")
artifact, evaluator, repairer = make_mock_scenario("converge")

loop = BoundedEvalLoop(rubric, LoopPolicy(max_repairs=2), audit_jsonl_path="audit.jsonl")
report = loop.run(artifact, evaluator, repairer)
print(report.summary_dict())
```

## Scope & License
Generic loop primitives, synthetic offline scenarios, and unit tests only. No credentials, internal routing configs, or private logs. MIT License, Copyright (c) 2027 Hieu Nguyen ([ORCID: `0009-0002-1370-0658`](https://orcid.org/0009-0002-1370-0658)).
