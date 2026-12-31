"""Deterministic offline mock evaluator/repairer scenarios for demos and tests."""

from __future__ import annotations

from typing import Any

from .engine import EvaluatorFn, RepairFn
from .schema import EvalResult, RepairAction


def make_mock_scenario(scenario: str) -> tuple[dict[str, Any], EvaluatorFn, RepairFn]:
    """
    Build a deterministic offline scenario with zero network or API calls.

    Supported scenarios:
      - converge: improves across 1 repair and hits EARLY_ACCEPT.
      - stagnate: delta <= min_delta_score triggers STAGNATION_STOP.
      - regress: repair lowers score beyond max_regression -> REGRESSION_STOP (best artifact preserved).
      - repeated_defect: triggers strategy_escalation=True on round 1.
      - evaluator_crash: raises RuntimeError -> fail-closed QUARANTINE.
      - low_initial: baseline score < min_initial_score -> immediate QUARANTINE.
    """
    init = {"artifact_version": 0, "scenario": scenario, "strategies": []}

    schedules: dict[str, list[EvalResult]] = {
        "converge": [
            EvalResult(
                criterion_scores={"fidelity": 0.70, "integrity": 0.68, "sync": 0.62, "quality": 0.72},
                defect_types=("text_overlap",),
                cost_usd=0.01,
                latency_ms=120.0,
                tokens_used=320,
                notes="Initial draft has minor label overlap.",
            ),
            EvalResult(
                criterion_scores={"fidelity": 0.88, "integrity": 0.90, "sync": 0.85, "quality": 0.87},
                defect_types=(),
                cost_usd=0.01,
                latency_ms=110.0,
                tokens_used=290,
                notes="All rubric criteria cleared.",
            ),
        ],
        "stagnate": [
            EvalResult(
                criterion_scores={"fidelity": 0.65, "integrity": 0.65, "sync": 0.65, "quality": 0.65},
                defect_types=("static_frame",),
                cost_usd=0.01,
                latency_ms=100.0,
                tokens_used=250,
            ),
            EvalResult(
                criterion_scores={"fidelity": 0.66, "integrity": 0.66, "sync": 0.66, "quality": 0.66},
                defect_types=("static_frame",),
                cost_usd=0.01,
                latency_ms=105.0,
                tokens_used=260,
                notes="Only +0.01 improvement after repair.",
            ),
        ],
        "regress": [
            EvalResult(
                criterion_scores={"fidelity": 0.72, "integrity": 0.72, "sync": 0.72, "quality": 0.72},
                defect_types=("sync_drift",),
                cost_usd=0.01,
                latency_ms=95.0,
                tokens_used=200,
            ),
            EvalResult(
                criterion_scores={"fidelity": 0.55, "integrity": 0.58, "sync": 0.52, "quality": 0.55},
                defect_types=("sync_drift", "anatomy_glitch"),
                cost_usd=0.01,
                latency_ms=115.0,
                tokens_used=280,
                notes="Patch caused severe regression.",
            ),
        ],
        "repeated_defect": [
            EvalResult(
                criterion_scores={"fidelity": 0.60, "integrity": 0.60, "sync": 0.60, "quality": 0.60},
                defect_types=("wrong_style",),
                cost_usd=0.01,
                latency_ms=100.0,
                tokens_used=240,
            ),
            EvalResult(
                criterion_scores={"fidelity": 0.68, "integrity": 0.68, "sync": 0.68, "quality": 0.68},
                defect_types=("wrong_style",),
                cost_usd=0.01,
                latency_ms=110.0,
                tokens_used=250,
                notes="Same defect repeated twice; escalate strategy.",
            ),
            EvalResult(
                criterion_scores={"fidelity": 0.86, "integrity": 0.86, "sync": 0.86, "quality": 0.86},
                defect_types=(),
                cost_usd=0.02,
                latency_ms=140.0,
                tokens_used=400,
                notes="Escalated strategy resolved defect.",
            ),
        ],
        "low_initial": [
            EvalResult(
                criterion_scores={"fidelity": 0.30, "integrity": 0.35, "sync": 0.30, "quality": 0.35},
                defect_types=("story_mismatch",),
                cost_usd=0.01,
                latency_ms=90.0,
                tokens_used=210,
                notes="Below minimum initial threshold.",
            ),
        ],
    }

    if scenario not in schedules and scenario != "evaluator_crash":
        raise ValueError(f"Unknown scenario: {scenario}")

    def evaluator(artifact: Any, round_idx: int) -> EvalResult:
        if scenario == "evaluator_crash":
            raise RuntimeError("Simulated evaluator timeout")
        seq = schedules[scenario]
        return seq[min(round_idx, len(seq) - 1)]

    def repairer(
        artifact: Any,
        ev: EvalResult,
        round_idx: int,
        escalate: bool,
        repeated: list[str],
    ) -> RepairAction:
        strategy = "escalated_asset_swap" if escalate else "targeted_patch"
        nxt = {
            **artifact,
            "artifact_version": round_idx + 1,
            "strategies": [*artifact.get("strategies", []), strategy],
            "repeated_seen": repeated,
        }
        return RepairAction(
            artifact=nxt,
            strategy=strategy,
            cost_usd=0.03 if escalate else 0.01,
            latency_ms=180.0 if escalate else 80.0,
            tokens_used=500 if escalate else 220,
        )

    return init, evaluator, repairer
