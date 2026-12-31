import json
from pathlib import Path

import pytest

from bounded_eval import (
    BoundedEvalLoop,
    Criterion,
    Decision,
    EvalResult,
    LoopPolicy,
    RepairAction,
    Rubric,
    StopReason,
    VerifierResult,
    load_rubric,
    make_mock_scenario,
)
from bounded_eval.cli import main as cli_main


EXAMPLE_RUBRIC = Path(__file__).resolve().parent.parent / "examples" / "rubric_multimodal_qa.json"


def _rubric() -> Rubric:
    return load_rubric(EXAMPLE_RUBRIC)


def test_converge_early_accept_and_jsonl_audit(tmp_path: Path) -> None:
    log_path = tmp_path / "audit.jsonl"
    init, ev, rep = make_mock_scenario("converge")
    report = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=2), audit_jsonl_path=log_path).run(init, ev, rep)
    assert report.decision == Decision.ACCEPT
    assert report.stop_reason == StopReason.EARLY_ACCEPT
    assert report.repairs_attempted == 1
    assert report.best_round == 1
    assert report.best_score >= 0.80
    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    assert lines[0]["event"] == "continue"
    assert lines[1]["event"] == "early_accept"
    assert lines[1]["delta_score"] > 0.03


def test_stagnation_stop() -> None:
    init, ev, rep = make_mock_scenario("stagnate")
    report = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=3, min_delta_score=0.03)).run(init, ev, rep)
    assert report.decision == Decision.QUARANTINE
    assert report.stop_reason == StopReason.STAGNATION_STOP
    assert report.repairs_attempted == 1


def test_regression_stop_preserves_best_artifact() -> None:
    init, ev, rep = make_mock_scenario("regress")
    report = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=3, max_regression=0.05)).run(init, ev, rep)
    assert report.decision == Decision.QUARANTINE
    assert report.stop_reason == StopReason.REGRESSION_STOP
    assert report.best_round == 0
    assert report.best_artifact["artifact_version"] == 0
    assert report.final_score < report.best_score


def test_repeated_defect_triggers_escalation() -> None:
    init, ev, rep = make_mock_scenario("repeated_defect")
    report = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=2, escalation_repeat_count=2)).run(init, ev, rep)
    assert report.decision == Decision.ACCEPT
    assert report.escalation_triggered is True
    assert report.best_artifact["strategies"] == ["targeted_patch", "escalated_asset_swap"]


def test_low_initial_and_evaluator_crash_quarantine() -> None:
    init, ev, rep = make_mock_scenario("low_initial")
    r_low = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=2, min_initial_score=0.45)).run(init, ev, rep)
    assert r_low.decision == Decision.QUARANTINE
    assert r_low.stop_reason == StopReason.LOW_INITIAL_SCORE_QUARANTINE
    assert r_low.repairs_attempted == 0

    init2, ev2, rep2 = make_mock_scenario("evaluator_crash")
    r_err = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=2)).run(init2, ev2, rep2)
    assert r_err.decision == Decision.QUARANTINE
    assert r_err.stop_reason == StopReason.INFRA_OR_EVALUATOR_ERROR


def test_independent_verifier_accept_and_reject() -> None:
    init, ev, rep = make_mock_scenario("converge")
    ok_rep = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=2)).run(
        init, ev, rep, verifier=lambda _a, _e: VerifierResult(passed=True, reason="checks_ok", cost_usd=0.005)
    )
    assert ok_rep.decision == Decision.ACCEPT
    assert ok_rep.verifier_checked is True
    assert ok_rep.verifier_passed is True

    fail_rep = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=2)).run(
        init, ev, rep, verifier=lambda _a, _e: VerifierResult(passed=False, reason="entity_count_mismatch")
    )
    assert fail_rep.decision == Decision.QUARANTINE
    assert fail_rep.stop_reason == StopReason.VERIFIER_REJECTED
    assert fail_rep.verifier_checked is True
    assert fail_rep.verifier_passed is False


def test_cost_and_latency_budgets() -> None:
    init, ev, rep = make_mock_scenario("repeated_defect")
    r_cost = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=3, max_cost_usd=0.025)).run(init, ev, rep)
    assert r_cost.decision == Decision.QUARANTINE
    assert r_cost.stop_reason == StopReason.COST_BUDGET_EXCEEDED

    r_lat = BoundedEvalLoop(_rubric(), LoopPolicy(max_repairs=3, max_latency_ms=250.0)).run(init, ev, rep)
    assert r_lat.decision == Decision.QUARANTINE
    assert r_lat.stop_reason == StopReason.LATENCY_BUDGET_EXCEEDED


def test_blocking_criterion_blocks_accept_even_with_high_average() -> None:
    rubric = _rubric()
    def ev(_a, _r):
        return EvalResult(criterion_scores={"fidelity": 0.99, "integrity": 0.50, "sync": 0.99, "quality": 0.99})
    def rep(a, _e, r, _esc, _rep):
        return RepairAction(artifact=a, strategy=f"try_{r}")
    report = BoundedEvalLoop(rubric, LoopPolicy(max_repairs=0, accept_threshold=0.80)).run({}, ev, rep)
    assert report.best_score > 0.80
    assert report.decision == Decision.QUARANTINE
    assert report.stop_reason == StopReason.MAX_REPAIRS_EXHAUSTED
    assert any("blocking:integrity" in b for b in report.steps[0].blocking_issues)


def test_rubric_validation_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(ValueError, match="unique"):
        Rubric(
            name="dup",
            version="1.0",
            criteria=(Criterion("a", "x"), Criterion("a", "y")),
        )
    with pytest.raises(ValueError, match="Missing criterion scores"):
        _rubric().score_breakdown({"fidelity": 0.9})

    assert cli_main(["validate-rubric", str(EXAMPLE_RUBRIC)]) == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["valid"] is True

    jpath = tmp_path / "cli_trace.jsonl"
    assert cli_main(["demo", "--scenario", "converge", "--jsonl", str(jpath)]) == 0
    demo_out = json.loads(capsys.readouterr().out)
    assert demo_out["decision"] == "accept"
    assert jpath.exists()
