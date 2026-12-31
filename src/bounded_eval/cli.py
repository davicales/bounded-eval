"""Command-line interface for bounded-eval."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import BoundedEvalLoop
from .mock import make_mock_scenario
from .schema import Criterion, LoopPolicy, Rubric, load_rubric


def _default_rubric() -> Rubric:
    return Rubric(
        name="multimodal_qa_4layer",
        version="1.0",
        criteria=(
            Criterion(id="fidelity", description="Prompt/spec adherence", weight=0.30, blocking=True, min_score=0.60),
            Criterion(id="integrity", description="Structural/anatomy integrity", weight=0.30, blocking=True, min_score=0.60),
            Criterion(id="sync", description="Temporal/audio-visual alignment", weight=0.20),
            Criterion(id="quality", description="Visual/output clarity", weight=0.20),
        ),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bounded-eval", description="Bounded Iterative Evaluation & Repair CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_demo = sub.add_parser("demo", help="Run a deterministic offline mock scenario")
    p_demo.add_argument(
        "--scenario",
        default="converge",
        choices=["converge", "stagnate", "regress", "repeated_defect", "low_initial", "evaluator_crash"],
    )
    p_demo.add_argument("--rubric", type=Path, default=None)
    p_demo.add_argument("--max-repairs", type=int, default=2)
    p_demo.add_argument("--jsonl", type=Path, default=None)

    p_val = sub.add_parser("validate-rubric", help="Validate a rubric JSON file")
    p_val.add_argument("rubric_json", type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "validate-rubric":
        rubric = load_rubric(args.rubric_json)
        print(json.dumps({
            "valid": True,
            "name": rubric.name,
            "version": rubric.version,
            "criteria_count": len(rubric.criteria),
            "total_weight": round(rubric.total_weight, 4),
        }, indent=2))
        return 0

    rubric = load_rubric(args.rubric) if args.rubric else _default_rubric()
    policy = LoopPolicy(max_repairs=args.max_repairs)
    init, evaluator, repairer = make_mock_scenario(args.scenario)
    loop = BoundedEvalLoop(rubric=rubric, policy=policy, audit_jsonl_path=args.jsonl)
    report = loop.run(init, evaluator, repairer)
    print(json.dumps(report.summary_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
