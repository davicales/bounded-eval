"""Data models and rubric validation for bounded-eval."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Decision(str, Enum):
    ACCEPT = "accept"
    QUARANTINE = "quarantine"


class StopReason(str, Enum):
    EARLY_ACCEPT = "early_accept"
    VERIFIER_REJECTED = "verifier_rejected"
    MAX_REPAIRS_EXHAUSTED = "max_repairs_exhausted"
    STAGNATION_STOP = "stagnation_stop"
    REGRESSION_STOP = "regression_stop"
    COST_BUDGET_EXCEEDED = "cost_budget_exceeded"
    LATENCY_BUDGET_EXCEEDED = "latency_budget_exceeded"
    INFRA_OR_EVALUATOR_ERROR = "infra_or_evaluator_error"
    LOW_INITIAL_SCORE_QUARANTINE = "low_initial_score_quarantine"


@dataclass(frozen=True)
class Criterion:
    """Single rubric dimension scored in [0.0, 1.0]."""

    id: str
    description: str
    weight: float = 1.0
    blocking: bool = False
    min_score: float = 0.0

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("Criterion id must be non-empty")
        if self.weight <= 0:
            raise ValueError(f"Criterion '{self.id}' weight must be > 0")
        if not (0.0 <= self.min_score <= 1.0):
            raise ValueError(f"Criterion '{self.id}' min_score must be in [0.0, 1.0]")


@dataclass(frozen=True)
class Rubric:
    """Weighted evaluation rubric loaded from JSON or built in Python."""

    name: str
    version: str
    criteria: tuple[Criterion, ...]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Rubric name must be non-empty")
        if not self.criteria:
            raise ValueError("Rubric must contain at least one criterion")
        ids = [c.id for c in self.criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("Rubric criterion ids must be unique")

    @property
    def total_weight(self) -> float:
        return sum(c.weight for c in self.criteria)

    def score_breakdown(self, scores: dict[str, float]) -> tuple[float, list[str]]:
        """Return (weighted_score, blocking_issues) validated against rubric criteria."""
        missing = [c.id for c in self.criteria if c.id not in scores]
        if missing:
            raise ValueError(f"Missing criterion scores: {missing}")
        weighted = 0.0
        blocking: list[str] = []
        for c in self.criteria:
            val = float(scores[c.id])
            if not (0.0 <= val <= 1.0):
                raise ValueError(f"Score for '{c.id}' must be in [0.0, 1.0], got {val}")
            weighted += val * c.weight
            if c.blocking and val < c.min_score:
                blocking.append(f"blocking:{c.id}<{c.min_score:.2f} (got {val:.2f})")
        return round(weighted / self.total_weight, 4), blocking


def load_rubric(path: str | Path) -> Rubric:
    """Load and strictly validate a Rubric JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Rubric JSON root must be an object")
    raw_criteria = data.get("criteria")
    if not isinstance(raw_criteria, list) or not raw_criteria:
        raise ValueError("Rubric JSON must include non-empty 'criteria' list")
    criteria = tuple(
        Criterion(
            id=str(item["id"]),
            description=str(item.get("description", "")),
            weight=float(item.get("weight", 1.0)),
            blocking=bool(item.get("blocking", False)),
            min_score=float(item.get("min_score", 0.0)),
        )
        for item in raw_criteria
    )
    return Rubric(
        name=str(data["name"]),
        version=str(data.get("version", "1.0")),
        criteria=criteria,
    )


@dataclass(frozen=True)
class LoopPolicy:
    """Hard stopping bounds and escalation thresholds."""

    max_repairs: int = 2
    accept_threshold: float = 0.80
    min_delta_score: float = 0.03
    max_regression: float = 0.05
    min_initial_score: float = 0.45
    escalation_repeat_count: int = 2
    max_cost_usd: float | None = None
    max_latency_ms: float | None = None

    def __post_init__(self) -> None:
        if self.max_repairs < 0:
            raise ValueError("max_repairs must be >= 0")
        if not (0.0 <= self.accept_threshold <= 1.0):
            raise ValueError("accept_threshold must be in [0.0, 1.0]")
        if self.min_delta_score < 0.0:
            raise ValueError("min_delta_score must be >= 0.0")
        if self.max_regression < 0.0:
            raise ValueError("max_regression must be >= 0.0")
        if not (0.0 <= self.min_initial_score <= 1.0):
            raise ValueError("min_initial_score must be in [0.0, 1.0]")
        if self.escalation_repeat_count < 2:
            raise ValueError("escalation_repeat_count must be >= 2")


@dataclass(frozen=True)
class EvalResult:
    """Normalized evaluator output for a single artifact version."""

    criterion_scores: dict[str, float]
    defect_types: tuple[str, ...] = ()
    blocking_issues: tuple[str, ...] = ()
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    tokens_used: int = 0
    notes: str = ""


@dataclass(frozen=True)
class RepairAction:
    """Output returned by a repairer callback."""

    artifact: Any
    strategy: str = "patch"
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    tokens_used: int = 0


@dataclass(frozen=True)
class VerifierResult:
    """Independent verification gate result before accepting an artifact."""

    passed: bool
    reason: str = ""
    cost_usd: float = 0.0
    latency_ms: float = 0.0


@dataclass(frozen=True)
class StepRecord:
    """Audit record for one evaluation round."""

    run_id: str
    round_index: int
    score: float
    delta_score: float | None
    best_score_so_far: float
    criterion_scores: dict[str, float]
    defect_types: list[str]
    blocking_issues: list[str]
    repeated_defects: list[str]
    strategy_escalation: bool
    repair_strategy: str | None
    eval_cost_usd: float
    repair_cost_usd: float
    eval_latency_ms: float
    repair_latency_ms: float
    total_cost_usd: float
    total_latency_ms: float
    total_tokens: int
    event: str
    notes: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


@dataclass(frozen=True)
class RunReport:
    """Final outcome returned by BoundedEvalLoop.run()."""

    run_id: str
    rubric_name: str
    decision: Decision
    stop_reason: StopReason
    best_round: int
    best_score: float
    final_score: float
    best_artifact: Any
    repairs_attempted: int
    total_cost_usd: float
    total_latency_ms: float
    total_tokens: int
    verifier_checked: bool
    verifier_passed: bool | None
    escalation_triggered: bool
    steps: tuple[StepRecord, ...] = field(default_factory=tuple)

    def summary_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "rubric_name": self.rubric_name,
            "decision": self.decision.value,
            "stop_reason": self.stop_reason.value,
            "best_round": self.best_round,
            "best_score": self.best_score,
            "final_score": self.final_score,
            "repairs_attempted": self.repairs_attempted,
            "total_cost_usd": round(self.total_cost_usd, 6),
            "total_latency_ms": round(self.total_latency_ms, 2),
            "total_tokens": self.total_tokens,
            "verifier_checked": self.verifier_checked,
            "verifier_passed": self.verifier_passed,
            "escalation_triggered": self.escalation_triggered,
            "rounds_recorded": len(self.steps),
        }
