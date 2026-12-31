"""bounded-eval: Model-agnostic bounded iterative evaluation and repair framework."""

from .engine import BoundedEvalLoop, EvaluatorFn, RepairFn, VerifierFn
from .mock import make_mock_scenario
from .schema import (
    Criterion,
    Decision,
    EvalResult,
    LoopPolicy,
    RepairAction,
    Rubric,
    RunReport,
    StepRecord,
    StopReason,
    VerifierResult,
    load_rubric,
)

__all__ = [
    "BoundedEvalLoop",
    "Criterion",
    "Decision",
    "EvalResult",
    "EvaluatorFn",
    "LoopPolicy",
    "RepairAction",
    "RepairFn",
    "Rubric",
    "RunReport",
    "StepRecord",
    "StopReason",
    "VerifierFn",
    "VerifierResult",
    "load_rubric",
    "make_mock_scenario",
]

__version__ = "0.1.0"
