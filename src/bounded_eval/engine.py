"""Core bounded iterative evaluation and repair controller."""

from __future__ import annotations

import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from .schema import (
    Decision,
    EvalResult,
    LoopPolicy,
    RepairAction,
    Rubric,
    RunReport,
    StepRecord,
    StopReason,
    VerifierResult,
)

EvaluatorFn = Callable[[Any, int], EvalResult]
RepairFn = Callable[[Any, EvalResult, int, bool, list[str]], RepairAction]
VerifierFn = Callable[[Any, EvalResult], VerifierResult]


class BoundedEvalLoop:
    """
    Executes round 0 (baseline evaluation) plus at most ``policy.max_repairs``
    repair-and-reevaluate iterations with strict fail-closed stopping rules.
    """

    def __init__(
        self,
        rubric: Rubric,
        policy: LoopPolicy | None = None,
        audit_jsonl_path: str | Path | None = None,
    ) -> None:
        self.rubric = rubric
        self.policy = policy or LoopPolicy()
        self.audit_jsonl_path = Path(audit_jsonl_path) if audit_jsonl_path else None

    def _append_audit(self, record: StepRecord) -> None:
        if self.audit_jsonl_path is None:
            return
        self.audit_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(record.to_json() + "\n")

    def run(
        self,
        initial_artifact: Any,
        evaluator: EvaluatorFn,
        repairer: RepairFn,
        *,
        verifier: VerifierFn | None = None,
        run_id: str | None = None,
    ) -> RunReport:
        rid = run_id or f"beval_{uuid.uuid4().hex[:10]}"
        policy = self.policy

        artifact = initial_artifact
        best_artifact = initial_artifact
        best_score = -1.0
        best_round = 0
        prev_score: float | None = None
        final_score = 0.0

        total_cost = 0.0
        total_latency = 0.0
        total_tokens = 0
        repairs_attempted = 0
        defect_counts: Counter[str] = Counter()
        escalation_triggered = False

        verifier_checked = False
        verifier_passed: bool | None = None
        pending_repair_strategy: str | None = None
        pending_repair_cost = 0.0
        pending_repair_latency = 0.0
        steps: list[StepRecord] = []

        def finish(decision: Decision, reason: StopReason) -> RunReport:
            return RunReport(
                run_id=rid,
                rubric_name=self.rubric.name,
                decision=decision,
                stop_reason=reason,
                best_round=best_round,
                best_score=max(0.0, best_score),
                final_score=final_score,
                best_artifact=best_artifact,
                repairs_attempted=repairs_attempted,
                total_cost_usd=round(total_cost, 6),
                total_latency_ms=round(total_latency, 2),
                total_tokens=total_tokens,
                verifier_checked=verifier_checked,
                verifier_passed=verifier_passed,
                escalation_triggered=escalation_triggered,
                steps=tuple(steps),
            )

        for rnd in range(policy.max_repairs + 1):
            try:
                ev = evaluator(artifact, rnd)
                score, rubric_blocking = self.rubric.score_breakdown(ev.criterion_scores)
            except Exception as exc:
                rec = StepRecord(
                    run_id=rid,
                    round_index=rnd,
                    score=0.0,
                    delta_score=None,
                    best_score_so_far=max(0.0, best_score),
                    criterion_scores={},
                    defect_types=["evaluator_error"],
                    blocking_issues=[f"evaluator_error:{type(exc).__name__}"],
                    repeated_defects=[],
                    strategy_escalation=False,
                    repair_strategy=pending_repair_strategy,
                    eval_cost_usd=0.0,
                    repair_cost_usd=pending_repair_cost,
                    eval_latency_ms=0.0,
                    repair_latency_ms=pending_repair_latency,
                    total_cost_usd=round(total_cost, 6),
                    total_latency_ms=round(total_latency, 2),
                    total_tokens=total_tokens,
                    event=StopReason.INFRA_OR_EVALUATOR_ERROR.value,
                    notes=str(exc)[:240],
                )
                steps.append(rec)
                self._append_audit(rec)
                return finish(Decision.QUARANTINE, StopReason.INFRA_OR_EVALUATOR_ERROR)

            total_cost += max(0.0, ev.cost_usd)
            total_latency += max(0.0, ev.latency_ms)
            total_tokens += max(0, ev.tokens_used)

            all_blocking = sorted(set(rubric_blocking) | set(ev.blocking_issues))
            defects = sorted({d.strip() for d in ev.defect_types if d.strip()})
            for d in defects:
                defect_counts[d] += 1
            repeated = sorted(d for d in defects if defect_counts[d] >= policy.escalation_repeat_count)
            should_escalate = bool(repeated)
            if should_escalate:
                escalation_triggered = True

            delta = None if prev_score is None else round(score - prev_score, 4)
            final_score = score
            if score > best_score:
                best_score = score
                best_artifact = artifact
                best_round = rnd

            # Determine terminal event (if any) for this round
            event = "continue"
            decision: Decision | None = None
            stop_reason: StopReason | None = None

            if score >= policy.accept_threshold and not all_blocking:
                if verifier is not None:
                    verifier_checked = True
                    try:
                        vres = verifier(artifact, ev)
                        total_cost += max(0.0, vres.cost_usd)
                        total_latency += max(0.0, vres.latency_ms)
                    except Exception as exc:
                        verifier_passed = False
                        event = StopReason.INFRA_OR_EVALUATOR_ERROR.value
                        decision, stop_reason = Decision.QUARANTINE, StopReason.INFRA_OR_EVALUATOR_ERROR
                        ev = EvalResult(
                            criterion_scores=ev.criterion_scores,
                            defect_types=ev.defect_types,
                            blocking_issues=tuple(all_blocking + [f"verifier_error:{type(exc).__name__}"]),
                            notes=str(exc)[:240],
                        )
                    else:
                        verifier_passed = bool(vres.passed)
                        if verifier_passed:
                            event = StopReason.EARLY_ACCEPT.value
                            decision, stop_reason = Decision.ACCEPT, StopReason.EARLY_ACCEPT
                        else:
                            event = StopReason.VERIFIER_REJECTED.value
                            decision, stop_reason = Decision.QUARANTINE, StopReason.VERIFIER_REJECTED
                            all_blocking = sorted(set(all_blocking) | {f"verifier_rejected:{vres.reason or 'failed'}"})
                else:
                    event = StopReason.EARLY_ACCEPT.value
                    decision, stop_reason = Decision.ACCEPT, StopReason.EARLY_ACCEPT
            elif rnd == 0 and score < policy.min_initial_score:
                event = StopReason.LOW_INITIAL_SCORE_QUARANTINE.value
                decision, stop_reason = Decision.QUARANTINE, StopReason.LOW_INITIAL_SCORE_QUARANTINE
            elif rnd > 0 and prev_score is not None and score < (best_score - policy.max_regression):
                event = StopReason.REGRESSION_STOP.value
                decision, stop_reason = Decision.QUARANTINE, StopReason.REGRESSION_STOP
            elif rnd > 0 and delta is not None and delta <= policy.min_delta_score:
                event = StopReason.STAGNATION_STOP.value
                decision, stop_reason = Decision.QUARANTINE, StopReason.STAGNATION_STOP
            elif policy.max_cost_usd is not None and total_cost > policy.max_cost_usd:
                event = StopReason.COST_BUDGET_EXCEEDED.value
                decision, stop_reason = Decision.QUARANTINE, StopReason.COST_BUDGET_EXCEEDED
            elif policy.max_latency_ms is not None and total_latency > policy.max_latency_ms:
                event = StopReason.LATENCY_BUDGET_EXCEEDED.value
                decision, stop_reason = Decision.QUARANTINE, StopReason.LATENCY_BUDGET_EXCEEDED
            elif rnd >= policy.max_repairs:
                event = StopReason.MAX_REPAIRS_EXHAUSTED.value
                decision, stop_reason = Decision.QUARANTINE, StopReason.MAX_REPAIRS_EXHAUSTED

            rec = StepRecord(
                run_id=rid,
                round_index=rnd,
                score=score,
                delta_score=delta,
                best_score_so_far=best_score,
                criterion_scores={k: round(float(v), 4) for k, v in ev.criterion_scores.items()},
                defect_types=defects,
                blocking_issues=all_blocking,
                repeated_defects=repeated,
                strategy_escalation=should_escalate,
                repair_strategy=pending_repair_strategy,
                eval_cost_usd=round(ev.cost_usd, 6),
                repair_cost_usd=round(pending_repair_cost, 6),
                eval_latency_ms=round(ev.latency_ms, 2),
                repair_latency_ms=round(pending_repair_latency, 2),
                total_cost_usd=round(total_cost, 6),
                total_latency_ms=round(total_latency, 2),
                total_tokens=total_tokens,
                event=event,
                notes=ev.notes,
            )
            steps.append(rec)
            self._append_audit(rec)

            if decision is not None and stop_reason is not None:
                return finish(decision, stop_reason)

            # Prepare next repair step
            prev_score = score
            try:
                action = repairer(artifact, ev, rnd, should_escalate, repeated)
            except Exception as exc:
                err_rec = StepRecord(
                    run_id=rid,
                    round_index=rnd + 1,
                    score=score,
                    delta_score=0.0,
                    best_score_so_far=best_score,
                    criterion_scores={k: round(float(v), 4) for k, v in ev.criterion_scores.items()},
                    defect_types=["repairer_error"],
                    blocking_issues=[f"repairer_error:{type(exc).__name__}"],
                    repeated_defects=[],
                    strategy_escalation=should_escalate,
                    repair_strategy="failed",
                    eval_cost_usd=0.0,
                    repair_cost_usd=0.0,
                    eval_latency_ms=0.0,
                    repair_latency_ms=0.0,
                    total_cost_usd=round(total_cost, 6),
                    total_latency_ms=round(total_latency, 2),
                    total_tokens=total_tokens,
                    event=StopReason.INFRA_OR_EVALUATOR_ERROR.value,
                    notes=str(exc)[:240],
                )
                steps.append(err_rec)
                self._append_audit(err_rec)
                return finish(Decision.QUARANTINE, StopReason.INFRA_OR_EVALUATOR_ERROR)

            repairs_attempted += 1
            artifact = action.artifact
            pending_repair_strategy = action.strategy
            pending_repair_cost = max(0.0, action.cost_usd)
            pending_repair_latency = max(0.0, action.latency_ms)
            total_cost += pending_repair_cost
            total_latency += pending_repair_latency
            total_tokens += max(0, action.tokens_used)

        return finish(Decision.QUARANTINE, StopReason.MAX_REPAIRS_EXHAUSTED)
